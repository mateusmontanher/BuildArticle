"""Phase 3/4 — versioned correction manifest, dry-run, idempotent application, diff and rollback reconstruction.

The only write path to annotations is the existing G4 mechanism (``scale.recovery.G4.revise``): a numbered
``record_revisions`` row keeps the previous record and fingerprint, the corrected output must pass the frozen G3
validator, and re-applying the same correction is a no-op. G5.1-R adds, on top of it:

* a correction manifest built ONLY from approved adjudication records (CONFIRMED_* decisions);
* pre-apply validation (unknown/inapplicable subjects, unknown prompts, duplicates, add/remove conflicts, stale
  baseline fingerprints, reserved prompts, non-primary or phase-B units);
* a dry-run that applies the manifest to a fresh SQLite ``backup`` copy of the production store and diffs it;
* reconstruction of the pre-remediation effective state from ``record_revisions.previous_record``;
* promotion to the production store, gated on a recorded promotion authorisation AND a passing independent QA report
  bound to the same manifest and dry-run diff fingerprints.
"""

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g51r import common as c
from buildarticle.data.c064.scale import offline
from buildarticle.data.c064.scale import recovery as rec
from buildarticle.data.c064.scale import store as st

PROMOTION_AUTH = c.OUT / "g51r_promotion_authorisation.json"
REASON_PREFIX = "G5.1-R"


class PromotionNotAuthorised(PermissionError):
    """Production promotion lacks a recorded authorisation or a passing independent QA bound to this manifest."""


class InvalidCorrection(ValueError):
    """The correction manifest fails pre-apply validation."""


def record_promotion_authorisation(statement: str, source: str) -> dict[str, Any]:
    if PROMOTION_AUTH.exists():
        return dict(c.read_json(PROMOTION_AUTH))
    doc = {
        "schema": "c064-g51r-promotion-authorisation-v1",
        "status": "RECORDED",
        "scope": "Apply QA-verified CONFIRMED G5.1-R corrections (D1, D2) to the production store as versioned "
        "record_revisions; ambiguous/unresolved never applied",
        "conditions": {
            "requires_independent_qa_pass": True,
            "requires_dry_run_diff_match": True,
            "does_not_approve": ["G5.2-R", "G6", "subject eligibility policy", "supervised training"],
        },
        "recorded_at": c.utc_now(),
        "source": source,
        "statement": statement,
    }
    c.write_json(PROMOTION_AUTH, doc)
    return doc


# ----------------------------------------------------------------------------------------------- store access
def sqlite_copy(src: Path, dest: Path) -> None:
    """Consistent copy (SQLite online backup) of ``src`` to ``dest`` (``dest`` replaced)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    s = sqlite3.connect("file:" + str(src).replace("\\", "/") + "?mode=ro", uri=True)
    d = sqlite3.connect(dest)
    with d:
        s.backup(d)
    s.close()
    d.close()


def checkpoint(store: Path) -> None:
    """Fold the WAL into the main file so a whole-file SHA-256 reflects committed content (no logical change)."""
    with sqlite3.connect(store) as cx:
        cx.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def effective_records(store: Path, phase: str) -> dict[str, dict[str, Any]]:
    """prompt_key -> {record, output_fingerprint, unit_fp, status} for VALIDATED primary units (read only)."""
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        rows = cx.execute(
            "SELECT u.prompt_key, k.record, k.output_fingerprint, u.output_fingerprint FROM units u "
            "JOIN cache k ON k.cache_key = u.cache_key "
            "WHERE u.phase = ? AND u.pass_kind = 'primary' AND u.status = 'VALIDATED'",
            (phase,),
        ).fetchall()
    return {pk: {"record": json.loads(r), "output_fingerprint": f, "unit_fingerprint": uf} for pk, r, f, uf in rows}


def subjects_of(record: dict[str, Any]) -> list[str]:
    return sorted(s["subject_id"] for s in record["subjects"])


# ----------------------------------------------------------------------------------------------- manifest
def build_manifest(adjudication: dict[str, Any], store: Path = c.STORE) -> dict[str, Any]:
    """Correction manifest from APPROVED adjudication rows only (one row per prompt x subject)."""
    recs = {ph: effective_records(store, ph) for ph in ("A1", "A2")}
    out = []
    for r in sorted(adjudication["rows"], key=lambda r: (r["defect"], r["prompt_key"])):
        if not r["approved_for_correction"]:
            continue
        op = c.CORRECTABLE[r["decision"]]
        cur = recs[r["phase"]][r["prompt_key"]]
        prev = subjects_of(cur["record"])
        proposed = sorted(set(prev) | {r["subject_id"]}) if op == "add" else sorted(set(prev) - {r["subject_id"]})
        row = {
            "correction_id": "x51r-" + c.h("c064-g51r-correction", r["candidate_id"], r["subject_id"], op)[:16],
            "candidate_id": r["candidate_id"],
            "defect": r["defect"],
            "corpus": c.CORPUS[r["phase"]],
            "phase": r["phase"],
            "prompt_key": r["prompt_key"],
            "subject_id": r["subject_id"],
            "operation": op,
            "previous_status": cur["record"]["status"],
            "previous_subjects": prev,
            "proposed_subjects": proposed,
            "proposed_status": "classified" if proposed else "none",
            "added": sorted(set(proposed) - set(prev)),
            "removed": sorted(set(prev) - set(proposed)),
            "evidence": r["evidence"],
            "justification": {"decision": r["decision"], "rule": r["rule"], "criterion": r["criterion"],
                              "reason": r["reason"]},
            "reviewer_provenance": r["provenance"],
            "adjudication_provenance": {"rules_version": adjudication["rules_version"],
                                        "adjudication_fingerprint": adjudication["adjudication_fingerprint"],
                                        "decision_fingerprint": r["decision_fingerprint"]},
            "taxonomy_version": c.TAXONOMY_VERSION,
            "taxonomy_sha256": c.TAXONOMY_SHA256,
            "protocol_version": c.PROTOCOL_VERSION,
            "baseline_record_fingerprint": cur["output_fingerprint"],
        }  # fmt: skip
        row["correction_fingerprint"] = c.fp(row)
        out.append(row)
    body = {
        "schema": "c064-g51r-correction-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "taxonomy_version": c.TAXONOMY_VERSION,
        "taxonomy_sha256": c.TAXONOMY_SHA256,
        "candidate_manifest_fingerprint": adjudication["candidate_manifest_fingerprint"],
        "adjudication_fingerprint": adjudication["adjudication_fingerprint"],
        "status": "PROPOSED",
        "corrections": out,
    }
    return {**body, "manifest_fingerprint": c.fp(body)}


def validate_manifest(
    manifest: dict[str, Any],
    taxonomy: dict[str, Any],
    store: Path,
    reserved: frozenset[str] = frozenset(),
    approved: set[str] | None = None,
) -> dict[str, Any]:
    """Pre-apply validation. Raises InvalidCorrection listing every problem. A correction whose baseline fingerprint
    no longer matches is accepted only when the current record is exactly its own already-applied revision."""
    errs: list[str] = []
    body = {k: v for k, v in manifest.items() if k != "manifest_fingerprint"}
    if c.fp(body) != manifest.get("manifest_fingerprint"):
        errs.append("manifest fingerprint mismatch")
    if manifest.get("taxonomy_sha256") != tx.taxonomy_sha256(taxonomy):
        errs.append("taxonomy fingerprint mismatch")
    all_ids = {s["subject_id"] for s in tx.all_subjects(taxonomy)}
    recs = {ph: effective_records(store, ph) for ph in ("A1", "A2")}
    seen: dict[tuple[str, str, str], str] = {}
    state: dict[str, str] = {}
    for x in manifest["corrections"]:
        cid = x.get("correction_id", "?")
        if c.fp({k: v for k, v in x.items() if k != "correction_fingerprint"}) != x.get("correction_fingerprint"):
            errs.append(f"{cid}: correction fingerprint mismatch")
        if approved is not None and x.get("candidate_id") not in approved:
            errs.append(f"{cid}: not an approved adjudication record")
        if x["phase"] not in ("A1", "A2"):
            errs.append(f"{cid}: phase {x['phase']} not correctable (phase B is DEFERRED)")
            continue
        if x["operation"] not in ("add", "remove"):
            errs.append(f"{cid}: bad operation")
        sid = x["subject_id"]
        if sid not in all_ids:
            errs.append(f"{cid}: unknown subject {sid}")
        elif sid not in tx.subject_ids_for(taxonomy, c.LANG[x["phase"]]):
            errs.append(f"{cid}: subject {sid} not applicable to {c.LANG[x['phase']]}")
        if x["prompt_key"] in reserved:
            errs.append(f"{cid}: prompt belongs to a reserved (validation/test) partition")
        cur = recs[x["phase"]].get(x["prompt_key"])
        if cur is None:
            errs.append(f"{cid}: prompt is not a VALIDATED primary {x['phase']} unit")
            continue
        key = (x["phase"], x["prompt_key"], sid)
        if key in seen:
            errs.append(f"{cid}: duplicate or conflicting correction with {seen[key]}")
        seen[key] = cid
        if x["operation"] == "add" and sid in x["previous_subjects"]:
            errs.append(f"{cid}: add of a subject already present")
        if x["operation"] == "remove" and sid not in x["previous_subjects"]:
            errs.append(f"{cid}: remove of an absent subject")
        if x["operation"] == "add" and not x["evidence"]:
            errs.append(f"{cid}: add without verbatim evidence")
        if cur["output_fingerprint"] == x["baseline_record_fingerprint"]:
            if subjects_of(cur["record"]) != x["previous_subjects"]:
                errs.append(f"{cid}: previous subjects do not match the store")
            state[cid] = "pending"
        else:
            rv = cur["record"].get("revision") or {}
            if subjects_of(cur["record"]) == x["proposed_subjects"] and _chain_contains(
                store, x["prompt_key"], x["baseline_record_fingerprint"]
            ):
                state[cid] = "already_applied"
            else:
                errs.append(f"{cid}: stale baseline fingerprint (record changed since the manifest was built; "
                            f"current revision {rv.get('revision_no')})")  # fmt: skip
    if errs:
        raise InvalidCorrection("; ".join(errs[:20]) + (f" (+{len(errs) - 20} more)" if len(errs) > 20 else ""))
    return {"corrections": len(manifest["corrections"]), "state": dict(sorted(state.items()))}


def _chain_contains(store: Path, prompt_key: str, fingerprint: str) -> bool:
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        row = cx.execute(
            "SELECT count(*) FROM record_revisions WHERE prompt_key = ? AND previous_fingerprint = ? AND reason LIKE ?",
            (prompt_key, fingerprint, REASON_PREFIX + "%"),
        ).fetchone()
    return bool(row[0])


# ----------------------------------------------------------------------------------------------- application
def corrected_raw(record: dict[str, Any], corrections: list[dict[str, Any]]) -> dict[str, Any]:
    """Worker-format output = current subjects (unchanged evidence texts) +/- the corrections' subjects."""
    remove = {x["subject_id"] for x in corrections if x["operation"] == "remove"}
    subs = [
        {"subject_id": s["subject_id"], "evidence": [{"text": e["text"]} for e in s["evidence"]]}
        for s in record["subjects"]
        if s["subject_id"] not in remove
    ]
    for x in corrections:
        if x["operation"] == "add":
            subs.append({"subject_id": x["subject_id"], "evidence": [{"text": t} for t in x["evidence"]]})
    subs.sort(key=lambda s: s["subject_id"])
    return {"item_id": record["item_id"], "status": "classified" if subs else "none", "subjects": subs}


def engine(store: Path, keys: dict[str, set[str]]) -> rec.G4:
    from buildarticle.data.c064.g5 import access
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21

    prompts = {ph: access.prompt_texts(ph, keys.get(ph, set())) for ph in ("A1", "A2")}
    return rec.G4(offline.open_store(path=store), t21.load_frozen(), prompts, run_root=c.OUT / "g4_runs_unused")


def apply(manifest: dict[str, Any], store: Path, g4: rec.G4 | None = None) -> dict[str, Any]:
    """Apply every correction to ``store`` through G4.revise (one revision per prompt). Idempotent. ``g4`` (tests)
    must be an engine bound to the same ``store`` path."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for x in manifest["corrections"]:
        groups[(x["phase"], x["prompt_key"])].append(x)
    keys: dict[str, set[str]] = defaultdict(set)
    for ph, pk in groups:
        keys[ph].add(pk)
    e = g4 or engine(store, keys)
    if Path(e.store.path).resolve() != Path(store).resolve():
        raise InvalidCorrection("engine is bound to a different store")
    outcomes: dict[str, str] = {}
    for (ph, pk), xs in sorted(groups.items()):
        cur = e.store.cache_get(pk)
        if cur is None:
            raise InvalidCorrection(f"{pk[:12]} has no validated record")
        if subjects_of(cur) == sorted(set().union(*[set(x["proposed_subjects"]) for x in xs])) and _chain_contains(
            store, pk, xs[0]["baseline_record_fingerprint"]
        ):
            outcomes[pk] = "already_applied"
            continue
        reason = f"{REASON_PREFIX} {'+'.join(sorted({x['defect'] for x in xs}))}: " + "; ".join(
            f"{x['operation']} {x['subject_id']} ({x['justification']['decision']}, {x['correction_id']})" for x in xs
        )
        prov = json.dumps(
            {"protocol_version": c.PROTOCOL_VERSION, "correction_manifest": manifest["manifest_fingerprint"],
             "corrections": [{"correction_id": x["correction_id"], "correction_fingerprint": x["correction_fingerprint"],
                              "reviewer_provenance": x["reviewer_provenance"]} for x in xs]},
            sort_keys=True,
        )  # fmt: skip
        try:
            outcomes[pk] = e.revise(phase=ph, prompt_key=pk, corrected_raw=corrected_raw(cur, xs), reason=reason,
                                    provenance=prov)  # fmt: skip
        except rec.NotRecoverable as err:
            raise InvalidCorrection(f"{xs[0]['correction_id']}: {err}") from err
    counts: dict[str, int] = defaultdict(int)
    for v in outcomes.values():
        counts[v] += 1
    return {"prompts": len(outcomes), "outcomes": dict(sorted(counts.items())), "per_prompt": outcomes}


# ----------------------------------------------------------------------------------------------- diff / rollback
def diff(before: Path, after: Path) -> dict[str, Any]:
    rows = []
    unchanged_ok = True
    for ph in ("A1", "A2"):
        b, a = effective_records(before, ph), effective_records(after, ph)
        if set(b) != set(a):
            unchanged_ok = False
        for pk in sorted(b):
            if pk not in a:
                continue
            if b[pk]["output_fingerprint"] == a[pk]["output_fingerprint"]:
                if b[pk]["record"] != a[pk]["record"]:
                    unchanged_ok = False
                continue
            sb, sa = subjects_of(b[pk]["record"]), subjects_of(a[pk]["record"])
            kept_same = all(
                _evidence(b[pk]["record"], s) == _evidence(a[pk]["record"], s) for s in set(sb) & set(sa)
            )
            rows.append({"phase": ph, "prompt_key": pk, "before": sb, "after": sa,
                         "added": sorted(set(sa) - set(sb)), "removed": sorted(set(sb) - set(sa)),
                         "status_before": b[pk]["record"]["status"], "status_after": a[pk]["record"]["status"],
                         "unrelated_subject_evidence_preserved": kept_same,
                         "revision_no": (a[pk]["record"].get("revision") or {}).get("revision_no"),
                         "before_fingerprint": b[pk]["output_fingerprint"],
                         "after_fingerprint": a[pk]["output_fingerprint"]})  # fmt: skip
    body = {"changed": rows, "key_sets_equal_and_unchanged_records_identical": unchanged_ok}
    return {**body, "diff_fingerprint": c.fp([{k: r[k] for k in ("phase", "prompt_key", "before", "after")}
                                               for r in rows])}  # fmt: skip


def _evidence(record: dict[str, Any], sid: str) -> list[str]:
    for s in record["subjects"]:
        if s["subject_id"] == sid:
            return [e["text"] for e in s["evidence"]]
    return []


def reconstruct_previous(store: Path) -> dict[str, dict[str, list[str]]]:
    """Pre-G5.1-R subject sets rebuilt from the store alone: the effective record, replaced by the
    ``previous_record`` of the FIRST G5.1-R revision of each prompt (later G5.1-R revisions are undone too)."""
    out: dict[str, dict[str, list[str]]] = {}
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        first = {
            pk: json.loads(prev)
            for pk, prev in cx.execute(
                "SELECT prompt_key, previous_record FROM record_revisions r WHERE reason LIKE ? AND revision_no = "
                "(SELECT min(revision_no) FROM record_revisions q WHERE q.prompt_key = r.prompt_key AND q.reason LIKE ?)",
                (REASON_PREFIX + "%", REASON_PREFIX + "%"),
            )
        }
    for ph in ("A1", "A2"):
        recs = effective_records(store, ph)
        out[ph] = {pk: subjects_of(first.get(pk, r["record"])) for pk, r in recs.items()}
    return out


def previous_record_fingerprints(store: Path) -> dict[str, str]:
    """prompt_key -> fingerprint of the pre-G5.1-R record (store-internal reconstruction)."""
    uri = "file:" + str(store).replace("\\", "/") + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as cx:
        rows = cx.execute(
            "SELECT prompt_key, previous_record, previous_fingerprint FROM record_revisions WHERE reason LIKE ?",
            (REASON_PREFIX + "%",),
        ).fetchall()
    out = {}
    for pk, prev, pfp in rows:
        if st.fingerprint(json.loads(prev)) != pfp:
            raise ValueError(f"{pk[:12]}: stored previous_record does not match its fingerprint")
        out[pk] = pfp
    return out


# ----------------------------------------------------------------------------------------------- promotion gate
def require_promotion(manifest: dict[str, Any], qa: dict[str, Any], dry: dict[str, Any]) -> None:
    if not PROMOTION_AUTH.exists() or c.read_json(PROMOTION_AUTH).get("status") != "RECORDED":
        raise PromotionNotAuthorised("no recorded G5.1-R promotion authorisation")
    if qa.get("result") != "PASS":
        raise PromotionNotAuthorised("independent QA did not PASS")
    if qa.get("correction_manifest_fingerprint") != manifest["manifest_fingerprint"]:
        raise PromotionNotAuthorised("QA is bound to a different correction manifest")
    if qa.get("dry_run_diff_fingerprint") != dry["diff"]["diff_fingerprint"]:
        raise PromotionNotAuthorised("QA is bound to a different dry-run diff")
