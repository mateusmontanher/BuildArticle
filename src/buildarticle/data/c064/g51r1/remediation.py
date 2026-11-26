"""Agent C — residual remediation through the existing G5.1-R / G4 versioned-revision mechanism.

Reused unchanged from ``g51r.remediation``: correction-row construction (``build_manifest``), pre-apply validation
(``validate_manifest``: fingerprints, taxonomy, applicability, reserved prompts, duplicates, stale baselines,
approved records only), consistent SQLite copies, the corrected worker record (``corrected_raw``), the G4 engine and
the diff. G5.1-R.1 only re-stamps the manifest with its own protocol/schema and writes revisions whose reason starts
with ``G5.1-R.1`` so its revisions stay distinguishable from G5.1-R's (``G5.1-R D1/D2``).
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g51r import remediation as g51r_rm
from buildarticle.data.c064.g51r1 import common as c
from buildarticle.data.c064.scale import recovery as rec

PROMOTION_AUTH = c.OUT / "g51r1_promotion_authorisation.json"
REASON_LIKE = c.REVISION_REASON_PREFIX + " %"

sqlite_copy = g51r_rm.sqlite_copy
checkpoint = g51r_rm.checkpoint
effective_records = g51r_rm.effective_records
subjects_of = g51r_rm.subjects_of
diff = g51r_rm.diff
validate_manifest = g51r_rm.validate_manifest
InvalidCorrection = g51r_rm.InvalidCorrection


class PromotionNotAuthorised(PermissionError):
    """Promotion lacks a recorded G5.1-R.1 authorisation or a passing independent QA bound to this manifest."""


def record_promotion_authorisation(statement: str, source: str) -> dict[str, Any]:
    if PROMOTION_AUTH.exists():
        return dict(c.read_json(PROMOTION_AUTH))
    doc = {
        "schema": "c064-g51r1-promotion-authorisation-v1",
        "status": "RECORDED",
        "scope": "Apply QA-verified CONFIRMED G5.1-R.1 residual omissions (additions only) to the production store as "
        "versioned record_revisions; ambiguous/insufficient never applied; no reversal of G5.1-R corrections",
        "conditions": {
            "requires_calibration_gate_pass": True,
            "requires_independent_qa_pass": True,
            "requires_dry_run_diff_match": True,
            "operations_allowed": ["add"],
            "does_not_approve": ["G5.2-R", "G6", "subject eligibility policy", "reversals", "supervised training"],
        },
        "recorded_at": c.utc_now(),
        "source": source,
        "statement": statement,
    }
    c.write_json(PROMOTION_AUTH, doc)
    return doc


def build_manifest(adjudication: dict[str, Any], store: Path = c.STORE) -> dict[str, Any]:
    """Correction manifest from APPROVED Group-A rows only, via ``g51r.remediation.build_manifest``."""
    from buildarticle.data.c064.g51r1 import adjudicate as adj

    base = g51r_rm.build_manifest(adj.as_g51r_adjudication(adjudication), store)
    rows = []
    for x in base["corrections"]:
        if x["operation"] != "add":
            raise InvalidCorrection(f"{x['correction_id']}: only additions are authorised in G5.1-R.1")
        y = {k: v for k, v in x.items() if k != "correction_fingerprint"}
        y["protocol_version"] = c.PROTOCOL_VERSION
        y["correction_fingerprint"] = c.fp(y)
        rows.append(y)
    body = {k: v for k, v in base.items() if k not in ("manifest_fingerprint", "corrections")}
    body.update({"schema": "c064-g51r1-correction-manifest-v1", "protocol_version": c.PROTOCOL_VERSION,
                 "corrections": rows})  # fmt: skip
    return {**body, "manifest_fingerprint": c.fp(body)}


def _chain_contains(store: Path, prompt_key: str, fingerprint: str) -> bool:
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        row = cx.execute(
            "SELECT count(*) FROM record_revisions WHERE prompt_key = ? AND previous_fingerprint = ? AND reason LIKE ?",
            (prompt_key, fingerprint, REASON_LIKE),
        ).fetchone()
    return bool(row[0])


def apply(manifest: dict[str, Any], store: Path, g4: rec.G4 | None = None) -> dict[str, Any]:
    """Idempotent application through ``G4.revise`` (one revision per prompt, reason prefixed ``G5.1-R.1``)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for x in manifest["corrections"]:
        groups[(x["phase"], x["prompt_key"])].append(x)
    keys: dict[str, set[str]] = defaultdict(set)
    for ph, pk in groups:
        keys[ph].add(pk)
    outcomes: dict[str, str] = {}
    if not groups:
        return {"prompts": 0, "outcomes": {}, "per_prompt": outcomes}
    e = g4 or g51r_rm.engine(store, keys)
    if Path(e.store.path).resolve() != Path(store).resolve():
        raise InvalidCorrection("engine is bound to a different store")
    for (ph, pk), xs in sorted(groups.items()):
        cur = e.store.cache_get(pk)
        if cur is None:
            raise InvalidCorrection(f"{pk[:12]} has no validated record")
        if subjects_of(cur) == sorted(set().union(*[set(x["proposed_subjects"]) for x in xs])) and _chain_contains(
            store, pk, xs[0]["baseline_record_fingerprint"]
        ):
            outcomes[pk] = "already_applied"
            continue
        reason = f"{c.REVISION_REASON_PREFIX} {'+'.join(sorted({x['defect'] for x in xs}))}-residual: " + "; ".join(
            f"{x['operation']} {x['subject_id']} ({x['justification']['decision']}, {x['correction_id']})" for x in xs
        )
        prov = json.dumps(
            {"protocol_version": c.PROTOCOL_VERSION, "correction_manifest": manifest["manifest_fingerprint"],
             "corrections": [{"correction_id": x["correction_id"], "correction_fingerprint": x["correction_fingerprint"],
                              "reviewer_provenance": x["reviewer_provenance"]} for x in xs]},
            sort_keys=True,
        )  # fmt: skip
        try:
            outcomes[pk] = e.revise(phase=ph, prompt_key=pk, corrected_raw=g51r_rm.corrected_raw(cur, xs),
                                    reason=reason, provenance=prov)  # fmt: skip
        except rec.NotRecoverable as err:
            raise InvalidCorrection(f"{xs[0]['correction_id']}: {err}") from err
    counts: dict[str, int] = defaultdict(int)
    for v in outcomes.values():
        counts[v] += 1
    return {"prompts": len(outcomes), "outcomes": dict(sorted(counts.items())), "per_prompt": outcomes}


def reconstruct_pre_g51r1(store: Path) -> dict[str, dict[str, list[str]]]:
    """Pre-G5.1-R.1 subject sets from the store alone (first ``G5.1-R.1`` revision's previous_record per prompt)."""
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        first = {
            pk: json.loads(prev)
            for pk, prev in cx.execute(
                "SELECT prompt_key, previous_record FROM record_revisions r WHERE reason LIKE ? AND revision_no = "
                "(SELECT min(revision_no) FROM record_revisions q WHERE q.prompt_key = r.prompt_key AND q.reason LIKE ?)",
                (REASON_LIKE, REASON_LIKE),
            )
        }
    return {ph: {pk: subjects_of(first.get(pk, r["record"])) for pk, r in effective_records(store, ph).items()}
            for ph in ("A1", "A2")}  # fmt: skip


def require_promotion(manifest: dict[str, Any], qa: dict[str, Any], dry_diff_fp: str, adjudication: dict[str, Any]) -> None:
    if not PROMOTION_AUTH.exists() or c.read_json(PROMOTION_AUTH).get("status") != "RECORDED":
        raise PromotionNotAuthorised("no recorded G5.1-R.1 promotion authorisation")
    if qa.get("result") != "PASS":
        raise PromotionNotAuthorised("independent QA did not PASS")
    if qa.get("correction_manifest_fingerprint") != manifest["manifest_fingerprint"]:
        raise PromotionNotAuthorised("QA is bound to a different correction manifest")
    if qa.get("dry_run_diff_fingerprint") != dry_diff_fp:
        raise PromotionNotAuthorised("QA is bound to a different dry-run diff")
    corpora = {x["corpus"] for x in manifest["corrections"]}
    for cp in corpora:
        if adjudication["calibration"][cp]["calibration_gate"] != "PASS" or adjudication["methodological_warnings"][cp]:
            raise PromotionNotAuthorised(f"{cp}: calibration gate / methodological warning blocks promotion")
