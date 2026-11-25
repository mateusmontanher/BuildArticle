"""G4 — final annotation closure: quarantine recovery, semantic-alert adjudication and versioned record revisions.

    python -m buildarticle.data.c064.scale.recovery {baseline,forensics,repair,prepare,ingest,resume,alerts,status}

Everything is append-only on top of the production store:

* the production ``attempts`` history is never modified; G4 inference attempts live in ``g4_attempts`` with their own
  ceiling (16 recovery primaries + 16 retries + 2 alert primaries + 2 retries, absolute 36), separate from the
  10,628-output production ceiling;
* a recovered unit moves QUARANTINED -> VALIDATED in ONE transaction together with its cache entry and its
  ``g4_recovery`` record (idempotent: re-applying the same recovery is a no-op, a different one is refused);
* a semantic correction of an already validated record is a numbered ``record_revisions`` row that keeps the previous
  record and fingerprint; the cache then serves the latest revision;
* the frozen validator (``g3.protocol.validate_item``) is the only acceptance test. It is never relaxed.

Deterministic repair is limited to ONE rule (``SPLIT_RULE``): an evidence string that joins the words of a
discontinuous construction (typically subject-auxiliary inversion: "has she been" -> "has been") is split into its own
words when every word occurs exactly once in the prompt. No fuzzy matching, no subject change, no ID rewriting.
"""

import argparse
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import protocol as p2
from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import protocol as pr
from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import inventory, offline, runner
from buildarticle.data.c064.scale import store as st

G4_DIR = c.OUT / "g4"
RUN_ROOT = c.OUT / "runs" / "G4"
LANG = {"A1": "es", "A2": "en"}
BUDGET = {
    "recovery_primary": 16,
    "recovery_retry": 16,
    "alert_primary": 2,
    "alert_retry": 2,
    "absolute": 36,
}
MAX_G4_ATTEMPTS_PER_PROMPT = 2
SPLIT_RULE = (
    "discontinuous-evidence-split-v1: an evidence text that is not a verbatim substring of the NFC prompt is split on "
    "whitespace into its words; it is repaired only when it has at least two distinct words and EVERY word occurs "
    "exactly once in the NFC prompt, both as a whole word and as a substring. The words replace that evidence item, in "
    "the model's order, as separate evidence items (the protocol's noncontiguous-support form). Status, subject IDs and "
    "all other evidence are unchanged; the raw output stays immutable; the result must pass the frozen validator."
)
METHODS = ("deterministic_evidence_split", "haiku_reclassification")
VERDICTS = ("CONFIRMED_VALID", "CONFIRMED_ERROR", "INCONCLUSIVE")

G4_SCHEMA = """
CREATE TABLE IF NOT EXISTS g4_recovery(
  recovery_id TEXT PRIMARY KEY, prompt_key TEXT NOT NULL UNIQUE, phase TEXT NOT NULL, unit_id TEXT NOT NULL,
  original_status TEXT NOT NULL, original_error_type TEXT, original_output_fingerprint TEXT,
  original_attempt_count INTEGER NOT NULL, recovery_method TEXT NOT NULL, source_attempt TEXT NOT NULL,
  source_raw_sha256 TEXT, repaired_output TEXT, evidence_changes TEXT, new_attempt_count INTEGER NOT NULL,
  recovered_output_fingerprint TEXT NOT NULL, validation_result TEXT NOT NULL, semantic_review_result TEXT NOT NULL,
  decision_reason TEXT NOT NULL, review_provenance TEXT NOT NULL, recovery_timestamp TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS g4_attempts(
  g4_attempt_id TEXT PRIMARY KEY, prompt_key TEXT NOT NULL, phase TEXT NOT NULL, purpose TEXT NOT NULL,
  attempt_no INTEGER NOT NULL, batch_id TEXT NOT NULL, item_id TEXT NOT NULL, outcome TEXT, error_type TEXT,
  errors TEXT, raw_output TEXT, observable_model TEXT, started_at TEXT NOT NULL, finished_at TEXT,
  UNIQUE(prompt_key, purpose, attempt_no));
CREATE TABLE IF NOT EXISTS record_revisions(
  revision_id TEXT PRIMARY KEY, prompt_key TEXT NOT NULL, phase TEXT NOT NULL, revision_no INTEGER NOT NULL,
  previous_record TEXT NOT NULL, previous_fingerprint TEXT NOT NULL, new_record TEXT NOT NULL,
  new_fingerprint TEXT NOT NULL, original_subjects TEXT NOT NULL, corrected_subjects TEXT NOT NULL,
  reason TEXT NOT NULL, review_provenance TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(prompt_key, revision_no));
CREATE TABLE IF NOT EXISTS semantic_alerts(
  alert_id TEXT PRIMARY KEY, prompt_key TEXT NOT NULL, phase TEXT NOT NULL, source_batch_id TEXT NOT NULL,
  worker_item_id TEXT NOT NULL, issue TEXT NOT NULL, subjects_concerned TEXT NOT NULL, in_quarantine INTEGER NOT NULL,
  verdict TEXT, rationale TEXT, review_provenance TEXT, action TEXT, created_at TEXT NOT NULL, decided_at TEXT);
"""


class G4BudgetExhausted(RuntimeError):
    """Dispatching would exceed the separate G4 inference ceiling."""


class NotRecoverable(RuntimeError):
    """The unit is not in a state this recovery may change (or a different recovery already exists)."""


# ---------------------------------------------------------------------------------------------- pure repair rule
def whole_word_count(prompt: str, word: str) -> int:
    return len(re.findall(r"(?<!\w)" + re.escape(word) + r"(?!\w)", prompt))


def split_discontinuous_evidence(
    raw: Any, prompt: str
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str | None]:
    """Apply ``SPLIT_RULE``. Returns (repaired copy, changes, refusal_code). Exactly one of copy/refusal is set."""
    if not isinstance(raw, dict) or not isinstance(raw.get("subjects"), list):
        return None, [], "not_a_structured_record"
    p = p2.nfc(prompt)
    out: dict[str, Any] = json.loads(json.dumps(raw))
    changes: list[dict[str, Any]] = []
    for sub in out["subjects"]:
        if not isinstance(sub, dict) or not isinstance(sub.get("evidence"), list):
            return None, [], "malformed_subject_entry"
        new_ev: list[Any] = []
        for e in sub["evidence"]:
            text = e.get("text") if isinstance(e, dict) else None
            if not isinstance(text, str) or set(e) != {"text"}:
                return None, [], "malformed_evidence_item"
            t = p2.nfc(text)
            if t in p:
                new_ev.append(e)
                continue
            words = t.split()
            if len(words) < 2:
                return None, [], "single_word_not_in_prompt"
            if len(set(words)) != len(words):
                return None, [], "repeated_word_ambiguous"
            for w in words:
                if whole_word_count(p, w) != 1 or p.count(w) != 1:
                    return None, [], "word_absent_or_not_unique"
            changes.append({"subject_id": sub.get("subject_id"), "before": t, "after": words})
            new_ev.extend({"text": w} for w in words)
        sub["evidence"] = new_ev
    if not changes:
        return None, [], "nothing_to_repair"
    return out, changes, None


def normalisation_would_match(text: str, prompt: str) -> dict[str, bool]:
    """Diagnostic only: would NFC/whitespace/case/punctuation normalisation have located the evidence?"""
    p, t = p2.nfc(prompt), p2.nfc(text)

    def ws(s: str) -> str:
        return " ".join(s.split())

    def punct(s: str) -> str:
        return re.sub(r"[^\w\s]", "", s)

    return {
        "nfc": t in p,
        "whitespace": ws(t) in ws(p),
        "casefold": t.casefold() in p.casefold(),
        "punctuation": punct(t) in punct(p),
    }


# ---------------------------------------------------------------------------------------------- store-backed engine
class G4:
    def __init__(
        self,
        store: st.ProductionStore,
        taxonomy: dict[str, Any],
        prompts: dict[str, dict[str, str]],
        *,
        run_root: Path = RUN_ROOT,
        reserved: frozenset[str] = frozenset(),
    ) -> None:
        """``prompts``: phase -> prompt_key -> original prompt (restricted, local)."""
        self.store = store
        self.taxonomy = taxonomy
        self.tax_sha = tx.taxonomy_sha256(taxonomy)
        self.all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(taxonomy))
        self.prompts = prompts
        self.run_root = run_root
        self.reserved = reserved
        with store._raw() as cx:
            cx.executescript(G4_SCHEMA)

    # ---------------------------------------------------------------- reading
    def validate(self, phase: str, prompt_key: str, raw: Any, item_id: str) -> pr.Validated:
        item = p2.worker_item(item_id, LANG[phase], self.prompts[phase][prompt_key])
        return pr.validate_item(
            raw,
            item,
            tx.subject_ids_for(self.taxonomy, LANG[phase]),
            self.all_ids,
            taxonomy_version=self.taxonomy["taxonomy_version"],
            taxonomy_sha256=self.tax_sha,
        )

    def quarantined(self) -> list[dict[str, Any]]:
        with self.store._raw() as cx:
            rows = cx.execute(
                "SELECT unit_id, phase, prompt_key, error_type, attempt_count, output_fingerprint FROM units "
                "WHERE status = 'QUARANTINED' AND pass_kind = 'primary' ORDER BY phase, prompt_key"
            ).fetchall()
        keys = (
            "unit_id",
            "phase",
            "prompt_key",
            "error_type",
            "attempt_count",
            "output_fingerprint",
        )
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def production_attempts(self, unit_id: str) -> list[dict[str, Any]]:
        with self.store._raw() as cx:
            rows = cx.execute(
                "SELECT attempt_id, attempt_no, batch_id, outcome, error_type, raw_output FROM attempts "
                "WHERE unit_id = ? ORDER BY attempt_no",
                (unit_id,),
            ).fetchall()
        keys = ("attempt_id", "attempt_no", "batch_id", "outcome", "error_type", "raw_output")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def recovery(self, prompt_key: str) -> dict[str, Any] | None:
        with self.store._raw() as cx:
            cx.row_factory = sqlite3.Row
            row = cx.execute(
                "SELECT * FROM g4_recovery WHERE prompt_key = ?", (prompt_key,)
            ).fetchone()
        return dict(row) if row else None

    # ---------------------------------------------------------------- deterministic repair
    def plan_deterministic(
        self, unit: dict[str, Any], support: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """Latest production attempt that becomes valid under SPLIT_RULE and whose repaired evidence was judged to
        support the subject. Returns (candidate, refusal reasons per attempt)."""
        reasons: list[str] = []
        phase, pk = unit["phase"], unit["prompt_key"]
        for att in sorted(
            self.production_attempts(unit["unit_id"]), key=lambda a: -a["attempt_no"]
        ):
            tag = f"attempt {att['attempt_no']}"
            if att["raw_output"] is None:
                reasons.append(f"{tag}: no_raw_output")
                continue
            raw = json.loads(att["raw_output"])
            item_id = raw.get("item_id") if isinstance(raw, dict) else None
            if not isinstance(item_id, str):
                reasons.append(f"{tag}: no_item_id")
                continue
            v0 = self.validate(phase, pk, raw, item_id)
            if v0.ok:
                reasons.append(f"{tag}: already_valid_unexpected")
                continue
            if v0.kind != "invalid_evidence":
                reasons.append(f"{tag}: not_an_evidence_only_failure ({v0.kind})")
                continue
            repaired, changes, refusal = split_discontinuous_evidence(raw, self.prompts[phase][pk])
            if repaired is None:
                reasons.append(f"{tag}: split_refused ({refusal})")
                continue
            v1 = self.validate(phase, pk, repaired, item_id)
            if not (v1.ok and v1.strict_ok and v1.record is not None):
                reasons.append(f"{tag}: repaired_output_fails_frozen_validator ({v1.kind})")
                continue
            review = support.get(pk)
            if not review or review.get("supported") is not True:
                reasons.append(f"{tag}: evidence_support_not_confirmed")
                continue
            return {
                "phase": phase,
                "prompt_key": pk,
                "source_attempt": att["attempt_id"],
                "source_attempt_no": att["attempt_no"],
                "source_raw_sha256": c.sha256_text(att["raw_output"]),
                "repaired": repaired,
                "changes": changes,
                "record": v1.record,
                "review": review,
            }, reasons
        return None, reasons

    # ---------------------------------------------------------------- transition QUARANTINED -> VALIDATED
    def apply_recovery(
        self,
        *,
        phase: str,
        prompt_key: str,
        method: str,
        record: dict[str, Any],
        source_attempt: str,
        source_raw_sha256: str | None,
        repaired_output: dict[str, Any] | None,
        changes: list[dict[str, Any]],
        new_attempt_count: int,
        semantic_review_result: str,
        decision_reason: str,
        review_provenance: str,
    ) -> str:
        """Atomic, idempotent. Returns 'applied' or 'already_applied'."""
        if method not in METHODS:
            raise ValueError(method)
        if record.get("taxonomy_sha256") != self.store.identity.taxonomy_sha256:
            raise st.IdentityMismatch("recovered record taxonomy differs from the frozen taxonomy")
        rid = "g4r-" + c.h("c064-g4-recovery", prompt_key)[:16]
        rec = dict(record)
        rec["g4_recovery"] = {
            "recovery_id": rid,
            "method": method,
            "rule": SPLIT_RULE if method == "deterministic_evidence_split" else None,
            "source_attempt": source_attempt,
        }
        fp = st.fingerprint(rec)
        now = c.utc_now()
        unit_id = f"{phase}:primary:{prompt_key}"
        with self.store._tx() as cx:
            existing = cx.execute(
                "SELECT recovered_output_fingerprint FROM g4_recovery WHERE prompt_key = ?",
                (prompt_key,),
            ).fetchone()
            unit = cx.execute(
                "SELECT status, error_type, output_fingerprint, attempt_count, cache_key FROM units WHERE unit_id = ?",
                (unit_id,),
            ).fetchone()
            if unit is None:
                raise NotRecoverable(f"no production unit {prompt_key[:12]} in {phase}")
            if existing is not None:
                if existing[0] == fp and unit[0] == "VALIDATED":
                    return "already_applied"
                raise NotRecoverable(f"{prompt_key[:12]} already has a different G4 recovery")
            if unit[0] != "QUARANTINED":
                raise NotRecoverable(f"{prompt_key[:12]} is {unit[0]}, not QUARANTINED")
            if self.store.identity.cache_key(prompt_key) != unit[4]:
                raise st.IdentityMismatch("unit cache key does not match the production identity")
            self.store._put_cache(cx, prompt_key, unit[4], rec, fp, now)
            vstatus = "valid_none" if rec["status"] == "none" else "valid_classified"
            cx.execute(
                "UPDATE units SET status = 'VALIDATED', validation_status = ?, error_type = NULL, "
                "output_fingerprint = ?, updated_at = ? WHERE unit_id = ? AND status = 'QUARANTINED'",
                (vstatus + "_g4_recovered", fp, now, unit_id),
            )
            cx.execute(
                "INSERT INTO g4_recovery VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rid,
                    prompt_key,
                    phase,
                    unit_id,
                    unit[0],
                    unit[1],
                    unit[2],
                    unit[3],
                    method,
                    source_attempt,
                    source_raw_sha256,
                    json.dumps(repaired_output, ensure_ascii=False, sort_keys=True)
                    if repaired_output is not None
                    else None,
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                    new_attempt_count,
                    fp,
                    "valid (frozen validator)",
                    semantic_review_result,
                    decision_reason,
                    review_provenance,
                    now,
                ),
            )
        return "applied"

    # ---------------------------------------------------------------- targeted Haiku inference
    def _g4_usage(self, cx: sqlite3.Connection) -> dict[str, int]:
        def n(sql: str) -> int:
            return int(cx.execute(sql).fetchone()[0])

        return {
            "recovery_primary": n(
                "SELECT COUNT(*) FROM g4_attempts WHERE purpose = 'recovery' AND attempt_no = 1"
            ),
            "recovery_retry": n(
                "SELECT COUNT(*) FROM g4_attempts WHERE purpose = 'recovery' AND attempt_no >= 2"
            ),
            "alert_primary": n(
                "SELECT COUNT(*) FROM g4_attempts WHERE purpose = 'alert' AND attempt_no = 1"
            ),
            "alert_retry": n(
                "SELECT COUNT(*) FROM g4_attempts WHERE purpose = 'alert' AND attempt_no >= 2"
            ),
            "absolute": n("SELECT COUNT(*) FROM g4_attempts"),
        }

    def usage(self) -> dict[str, int]:
        with self.store._raw() as cx:
            return self._g4_usage(cx)

    def prepare(
        self, phase: str, prompt_keys: list[str], *, purpose: str = "recovery"
    ) -> dict[str, Any]:
        """Claim one G4 attempt per prompt and write an opaque run directory (frozen instructions + source-only input)."""
        if purpose != "recovery":
            raise ValueError("only quarantine recovery uses G4 inference in this implementation")
        if not prompt_keys or len(set(prompt_keys)) != len(prompt_keys):
            raise ValueError("prompt keys must be non-empty and distinct")
        if set(prompt_keys) & self.reserved:
            raise NotRecoverable("reserved phase-B prompts are never prepared")
        now = c.utc_now()
        with self.store._tx() as cx:
            used = self._g4_usage(cx)
            claims: list[tuple[str, int]] = []
            for pk in prompt_keys:
                row = cx.execute(
                    "SELECT status FROM units WHERE unit_id = ?", (f"{phase}:primary:{pk}",)
                ).fetchone()
                if row is None or row[0] != "QUARANTINED":
                    raise NotRecoverable(f"{pk[:12]} is not a quarantined {phase} unit")
                prev = cx.execute(
                    "SELECT COUNT(*), SUM(outcome IS NULL) FROM g4_attempts WHERE prompt_key = ? AND purpose = ?",
                    (pk, purpose),
                ).fetchone()
                if prev[1]:
                    raise st.NotClaimable(f"{pk[:12]} already has an in-flight G4 attempt")
                if prev[0] >= MAX_G4_ATTEMPTS_PER_PROMPT:
                    raise NotRecoverable(f"{pk[:12]} exhausted its G4 attempts")
                claims.append((pk, int(prev[0]) + 1))
            prim = sum(1 for _, no in claims if no == 1)
            retry = len(claims) - prim
            if (
                used["recovery_primary"] + prim > BUDGET["recovery_primary"]
                or used["recovery_retry"] + retry > BUDGET["recovery_retry"]
                or used["absolute"] + len(claims) > BUDGET["absolute"]
            ):
                raise G4BudgetExhausted(
                    f"G4 ceiling would be exceeded: used {used}, requested {len(claims)}"
                )
            bid = (
                f"G4-{phase}-"
                + c.h("c064-g4-batch", phase, *sorted(f"{pk}:{no}" for pk, no in claims), now)[:12]
            )
            item_map: dict[str, dict[str, Any]] = {}
            lines: list[str] = []
            for pk, no in claims:
                oid = "g" + c.h("c064-g4-opaque", bid, pk)[:10]
                aid = f"{bid}:{oid}"
                item = p2.worker_item(oid, LANG[phase], self.prompts[phase][pk])
                p2.assert_clean_input(item)
                lines.append(json.dumps(item, ensure_ascii=False) + "\n")
                item_map[oid] = {"prompt_key": pk, "g4_attempt_id": aid, "attempt_no": no}
                cx.execute(
                    "INSERT INTO g4_attempts(g4_attempt_id, prompt_key, phase, purpose, attempt_no, batch_id, "
                    "item_id, started_at) VALUES(?,?,?,?,?,?,?,?)",
                    (aid, pk, phase, purpose, no, bid, oid, now),
                )
            d = self.run_root / bid
            c.write_text(
                d / "instructions.md", runner.instructions_text(LANG[phase], self.taxonomy)
            )
            c.write_text(d / "input.jsonl", "".join(lines))
            c.write_text(
                d / "plan.json",
                json.dumps(
                    {
                        "batch_id": bid,
                        "phase": phase,
                        "language": LANG[phase],
                        "item_map": item_map,
                    },
                    indent=1,
                    sort_keys=True,
                )
                + "\n",
            )
        return {"batch_id": bid, "dir": str(d.resolve()), "size": len(claims)}

    def ingest(self, batch_id: str, *, observable_model: str) -> dict[str, int]:
        """Validate a G4 batch output; valid items are recovered, invalid ones stay QUARANTINED. Idempotent."""
        d = self.run_root / batch_id
        plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
        phase = plan["phase"]
        by_item: dict[str, tuple[Any, str]] = {}
        out = d / "output.jsonl"
        for ln in out.read_text(encoding="utf-8").splitlines() if out.exists() else []:
            try:
                obj = json.loads(ln)
            except json.JSONDecodeError:
                continue
            iid = obj.get("item_id") if isinstance(obj, dict) else None
            if isinstance(iid, str) and iid not in by_item:
                by_item[iid] = (obj, ln)
        counts = {"recovered": 0, "failed": 0, "skipped": 0}
        for oid, meta in plan["item_map"].items():
            pk, aid = meta["prompt_key"], meta["g4_attempt_id"]
            with self.store._raw() as cx:
                done = cx.execute(
                    "SELECT outcome FROM g4_attempts WHERE g4_attempt_id = ?", (aid,)
                ).fetchone()
            if done is None or done[0] is not None:
                counts["skipped"] += 1
                continue
            if oid not in by_item:
                self._finish(aid, "failed", "execution_failure", [], None, observable_model)
                counts["failed"] += 1
                continue
            obj, raw = by_item[oid]
            v = self.validate(phase, pk, obj, oid)
            if not (v.ok and v.record is not None):
                self._finish(aid, "failed", v.kind, list(v.errors), raw, observable_model)
                counts["failed"] += 1
                continue
            self.apply_recovery(
                phase=phase,
                prompt_key=pk,
                method="haiku_reclassification",
                record=v.record,
                source_attempt=aid,
                source_raw_sha256=c.sha256_text(raw),
                repaired_output=None,
                changes=[],
                new_attempt_count=int(meta["attempt_no"]),
                semantic_review_result="not_required (fresh frozen-contract classification; validator only)",
                decision_reason="deterministic repair not defensible; targeted reclassification under the frozen contract",
                review_provenance=f"Haiku via native Agent tool; observable model: {observable_model}",
            )
            self._finish(aid, "validated", None, [], raw, observable_model)
            counts["recovered"] += 1
        return counts

    def _finish(
        self,
        aid: str,
        outcome: str,
        kind: str | None,
        errors: list[str],
        raw: str | None,
        model: str,
    ) -> None:
        with self.store._tx() as cx:
            cx.execute(
                "UPDATE g4_attempts SET outcome = ?, error_type = ?, errors = ?, raw_output = ?, observable_model = ?, "
                "finished_at = ? WHERE g4_attempt_id = ? AND outcome IS NULL",
                (
                    outcome,
                    kind,
                    json.dumps(errors, ensure_ascii=False),
                    raw,
                    model,
                    c.utc_now(),
                    aid,
                ),
            )

    def recover_interrupted(self) -> int:
        """In-flight G4 attempts with no ingestible output become interrupted (counted against the G4 ceiling)."""
        with self.store._tx() as cx:
            cur = cx.execute(
                "UPDATE g4_attempts SET outcome = 'interrupted', error_type = 'execution_failure', finished_at = ? "
                "WHERE outcome IS NULL",
                (c.utc_now(),),
            )
            return int(cur.rowcount)

    # ---------------------------------------------------------------- semantic alerts and versioned revisions
    def record_alert(self, alert: dict[str, Any]) -> None:
        with self.store._tx() as cx:
            cx.execute(
                "INSERT OR IGNORE INTO semantic_alerts(alert_id, prompt_key, phase, source_batch_id, worker_item_id, "
                "issue, subjects_concerned, in_quarantine, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    alert["alert_id"],
                    alert["prompt_key"],
                    alert["phase"],
                    alert["source_batch_id"],
                    alert["worker_item_id"],
                    alert["issue"],
                    json.dumps(alert["subjects_concerned"]),
                    int(alert["in_quarantine"]),
                    c.utc_now(),
                ),
            )

    def decide_alert(
        self, alert_id: str, verdict: str, rationale: str, provenance: str, action: str
    ) -> None:
        if verdict not in VERDICTS:
            raise ValueError(verdict)
        with self.store._tx() as cx:
            cx.execute(
                "UPDATE semantic_alerts SET verdict = ?, rationale = ?, review_provenance = ?, action = ?, "
                "decided_at = ? WHERE alert_id = ?",
                (verdict, rationale, provenance, action, c.utc_now(), alert_id),
            )

    def revise(
        self,
        *,
        phase: str,
        prompt_key: str,
        corrected_raw: dict[str, Any],
        reason: str,
        provenance: str,
    ) -> str:
        """Versioned correction of a VALIDATED record. The corrected output must pass the frozen validator; the
        previous record and fingerprint are kept. Idempotent: re-applying the same correction is a no-op."""
        current = self.store.cache_get(prompt_key)
        if current is None:
            raise NotRecoverable(f"{prompt_key[:12]} has no validated record")
        v = self.validate(phase, prompt_key, corrected_raw, str(current["item_id"]))
        if not (v.ok and v.record is not None):
            raise NotRecoverable(f"corrected output fails the frozen validator: {v.errors}")
        prev_fp = st.fingerprint(current)
        base = {k: v_ for k, v_ in current.items() if k != "revision"}
        new = {**base, "subjects": v.record["subjects"], "status": v.record["status"]}
        now = c.utc_now()
        with self.store._tx() as cx:
            last = cx.execute(
                "SELECT revision_no, new_fingerprint FROM record_revisions WHERE prompt_key = ? "
                "ORDER BY revision_no DESC LIMIT 1",
                (prompt_key,),
            ).fetchone()
            if last is not None and last[1] == prev_fp:
                prior_new = json.loads(
                    cx.execute(
                        "SELECT new_record FROM record_revisions WHERE prompt_key = ? AND revision_no = ?",
                        (prompt_key, last[0]),
                    ).fetchone()[0]
                )
                if prior_new["subjects"] == new["subjects"]:
                    return "already_applied"
            no = (last[0] if last else 0) + 1
            new["revision"] = {
                "revision_no": no,
                "previous_output_fingerprint": prev_fp,
                "reason": reason,
            }
            fp = st.fingerprint(new)
            unit = cx.execute(
                "SELECT status, cache_key FROM units WHERE unit_id = ?",
                (f"{phase}:primary:{prompt_key}",),
            ).fetchone()
            if unit is None or unit[0] != "VALIDATED":
                raise NotRecoverable(f"{prompt_key[:12]} is not a VALIDATED {phase} unit")
            cx.execute(
                "INSERT INTO record_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"rev-{c.h('c064-g4-revision', prompt_key, str(no))[:16]}",
                    prompt_key,
                    phase,
                    no,
                    json.dumps(current, ensure_ascii=False, sort_keys=True),
                    prev_fp,
                    json.dumps(new, ensure_ascii=False, sort_keys=True),
                    fp,
                    json.dumps(sorted(s["subject_id"] for s in current["subjects"])),
                    json.dumps(sorted(s["subject_id"] for s in new["subjects"])),
                    reason,
                    provenance,
                    now,
                ),
            )
            cx.execute(
                "UPDATE cache SET record = ?, output_fingerprint = ? WHERE cache_key = ? AND output_fingerprint = ?",
                (json.dumps(new, sort_keys=True), fp, unit[1], prev_fp),
            )
            cx.execute(
                "UPDATE units SET output_fingerprint = ?, updated_at = ? WHERE unit_id = ?",
                (fp, now, f"{phase}:primary:{prompt_key}"),
            )
        return "applied"


# ---------------------------------------------------------------------------------------------- forensics
def attempt_root_causes(e: G4, phase: str, prompt_key: str, raw_output: str | None) -> list[str]:
    """Root-cause categories of one production attempt (A schema, B evidence, C semantic, D operational)."""
    if raw_output is None:
        return ["D.missing_response"]
    try:
        raw = json.loads(raw_output)
    except json.JSONDecodeError:
        return ["A.unparsable_output"]
    item_id = raw.get("item_id") if isinstance(raw, dict) else None
    if not isinstance(item_id, str):
        return ["A.missing_item_id"]
    v = e.validate(phase, prompt_key, raw, item_id)
    causes: set[str] = set()
    for err in v.errors:
        if "unknown subject_id" in err:
            bad = err.split("unknown subject_id: ")[-1].strip("'\"")
            suffix = [s for s in e.all_ids if s.endswith("." + bad)]
            causes.add(
                "A.invalid_subject_identifier:namespace_prefix_omitted"
                if len(suffix) == 1
                else "A.invalid_subject_identifier"
            )
        elif "not applicable to language" in err:
            causes.add("C.language_inapplicable_subject")
        elif "duplicate subject_id" in err:
            causes.add("A.duplicate_subject")
        elif "evidence text not found verbatim" in err:
            pass
        else:
            causes.add("A.schema_other")
    if isinstance(raw, dict) and isinstance(raw.get("subjects"), list):
        prompt = e.prompts[phase][prompt_key]
        for sub in raw["subjects"]:
            for ev in sub.get("evidence", []) if isinstance(sub, dict) else []:
                t = ev.get("text") if isinstance(ev, dict) else None
                if not isinstance(t, str) or p2.nfc(t) in p2.nfc(prompt):
                    continue
                norm = normalisation_would_match(t, prompt)
                if any(norm.values()):
                    causes.add("B.normalisation_mismatch")
                    continue
                _, _, refusal = split_discontinuous_evidence(
                    {"subjects": [{"subject_id": "x", "evidence": [{"text": t}]}]}, prompt
                )
                causes.add(
                    "B.discontinuous_construction_joined"
                    if refusal is None
                    else "B.paraphrase_or_absent_text"
                )
    if v.ok:
        causes.add("none (attempt valid)")
    return sorted(causes)


def forensic_table(e: G4) -> list[dict[str, Any]]:
    """RESTRICTED rows (raw outputs and validator messages contain corpus text): one row per quarantined prompt."""
    rows = []
    for u in e.quarantined():
        atts = []
        for a in e.production_attempts(u["unit_id"]):
            raw = json.loads(a["raw_output"]) if a["raw_output"] else None
            item_id = raw.get("item_id") if isinstance(raw, dict) else None
            v = (
                e.validate(u["phase"], u["prompt_key"], raw, item_id)
                if isinstance(item_id, str)
                else None
            )
            atts.append(
                {
                    "attempt_id": a["attempt_id"],
                    "attempt_no": a["attempt_no"],
                    "batch_id": a["batch_id"],
                    "outcome": a["outcome"],
                    "error_type": a["error_type"],
                    "raw_output": a["raw_output"],
                    "raw_sha256": c.sha256_text(a["raw_output"]) if a["raw_output"] else None,
                    "validation_errors": list(v.errors) if v else ["no item_id"],
                    "subjects": sorted(s.get("subject_id", "?") for s in raw.get("subjects", []))
                    if isinstance(raw, dict)
                    else [],
                    "root_causes": attempt_root_causes(
                        e, u["phase"], u["prompt_key"], a["raw_output"]
                    ),
                }
            )
        rows.append(
            {
                **u,
                "corpus": "SLAM" if u["phase"] == "A1" else "STAPLE",
                "original_prompt": e.prompts[u["phase"]][u["prompt_key"]],
                "taxonomy_sha256": e.tax_sha,
                "protocol_fingerprint": e.store.identity.protocol_fingerprint,
                "attempts": atts,
            }
        )
    return rows


def sanitized_forensics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bundle-safe projection: no prompt text, no raw output, no evidence, no validator messages."""
    return [
        {
            "phase": r["phase"],
            "corpus": r["corpus"],
            "prompt_key_prefix": r["prompt_key"][:12],
            "final_error_type": r["error_type"],
            "attempts": len(r["attempts"]),
            "attempt_error_types": [a["error_type"] for a in r["attempts"]],
            "attempt_root_causes": [a["root_causes"] for a in r["attempts"]],
            "raw_output_sha256": [a["raw_sha256"] for a in r["attempts"]],
        }
        for r in rows
    ]


def run_deterministic(e: G4, support: dict[str, Any], provenance: str) -> list[dict[str, Any]]:
    """Apply SPLIT_RULE wherever it is defensible; returns one outcome row per quarantined prompt (no text)."""
    out = []
    for u in e.quarantined():
        cand, reasons = e.plan_deterministic(u, support)
        if cand is None:
            out.append(
                {
                    "prompt_key_prefix": u["prompt_key"][:12],
                    "phase": u["phase"],
                    "result": "not_repairable",
                    "reasons": reasons,
                }
            )
            continue
        res = e.apply_recovery(
            phase=u["phase"],
            prompt_key=u["prompt_key"],
            method="deterministic_evidence_split",
            record=cand["record"],
            source_attempt=cand["source_attempt"],
            source_raw_sha256=cand["source_raw_sha256"],
            repaired_output=cand["repaired"],
            changes=cand["changes"],
            new_attempt_count=0,
            semantic_review_result="SUPPORTED: " + str(cand["review"].get("reason", "")),
            decision_reason=f"production attempt {cand['source_attempt_no']} is an evidence-only failure; "
            "every word of the joined evidence occurs exactly once in the prompt",
            review_provenance=provenance,
        )
        out.append(
            {
                "prompt_key_prefix": u["prompt_key"][:12],
                "phase": u["phase"],
                "result": res,
                "source_attempt_no": cand["source_attempt_no"],
                "subjects_split": [ch["subject_id"] for ch in cand["changes"]],
                "words_per_split": [len(ch["after"]) for ch in cand["changes"]],
                "reasons_skipped_attempts": reasons,
            }
        )
    return out


# ---------------------------------------------------------------------------------------------- local wiring / CLI
def load_engine() -> G4:
    prompts = {
        ph: {u["prompt_key"]: u["original_prompt"] for u in inventory.phase_units(ph)}
        for ph in ("A1", "A2")
    }
    return G4(
        offline.open_store(),
        t21.load_frozen(),
        prompts,
        reserved=inventory.reserved_prompt_keys(),
    )


def snapshot_baseline() -> dict[str, Any]:
    """Pre-G4 baseline (run once): consistent SQLite copy, analysis tables, protected-file digests."""
    G4_DIR.mkdir(parents=True, exist_ok=True)
    marker = G4_DIR / "baseline.json"
    if marker.exists():
        out: dict[str, Any] = json.loads(marker.read_text(encoding="utf-8"))
        return out
    src = sqlite3.connect(offline.STORE_PATH)
    dst = sqlite3.connect(G4_DIR / "production_store_pre_g4.sqlite")
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    shutil.copytree(c.OUT / "final" / "analysis", G4_DIR / "analysis_pre_g4", dirs_exist_ok=False)
    bundle = c.REPORTS / "m1_1_c064_SCALE_A1_A2_REVIEW_BUNDLE.zip"
    doc = {
        "created_at": c.utc_now(),
        "store_copy_sha256": c.sha256_bytes(
            (G4_DIR / "production_store_pre_g4.sqlite").read_bytes()
        ),
        "scale_bundle_sha256": c.sha256_bytes(bundle.read_bytes()),
        "protected_digests": c.protected_digests(),
    }
    c.write_text(marker, json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c064-g4")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baseline")
    sub.add_parser("status")
    pp = sub.add_parser("prepare")
    pp.add_argument("phase", choices=["A1", "A2"])
    pp.add_argument("prompt_key_prefixes", nargs="+")
    ip = sub.add_parser("ingest")
    ip.add_argument("batch_id")
    ip.add_argument("--observable-model", required=True)
    sub.add_parser("resume")
    a = ap.parse_args(argv)
    out: Any
    if a.cmd == "baseline":
        out = snapshot_baseline()
        out = {k: v for k, v in out.items() if k != "protected_digests"}
    elif a.cmd == "status":
        e = load_engine()
        out = {"usage": e.usage(), "budget": BUDGET, "quarantined": len(e.quarantined())}
    elif a.cmd == "prepare":
        e = load_engine()
        keys = [
            q["prompt_key"]
            for q in e.quarantined()
            if q["phase"] == a.phase
            and any(q["prompt_key"].startswith(p) for p in a.prompt_key_prefixes)
        ]
        out = e.prepare(a.phase, keys)
    elif a.cmd == "ingest":
        e = load_engine()
        out = e.ingest(a.batch_id, observable_model=a.observable_model)
    else:
        out = {"interrupted": load_engine().recover_interrupted()}
    print(json.dumps(out, indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
