"""Production execution ledger + versioned classification cache in ONE SQLite database (single transactional store).

Ledger states: PENDING -> INFLIGHT -> VALIDATED | PENDING (retry) | QUARANTINED. A validated result and its ledger
state are committed in the same transaction, so a crash can never leave "validated in the cache but PENDING in the
ledger" (or the reverse). Claims use ``BEGIN IMMEDIATE`` (SQLite single-writer lock), so concurrent workers can never
claim the same unit twice. External inference cannot be exactly-once: an INFLIGHT unit found after an interruption is
*uncertain*; it is reclassified as an interrupted attempt (counted against the item's two attempts and the budget)
and never silently treated as validated.

The cache identity is the established ``source-label-cache-v1`` six-field contract (prompt_key, taxonomy, protocol,
output schema, model identifier, schema version) with the PRODUCTION protocol fingerprint.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale.protocol import MAX_ATTEMPTS_PER_UNIT

STATES = ("PENDING", "INFLIGHT", "VALIDATED", "QUARANTINED")
PASS_KINDS = ("primary", "monitor")
UNSENDABLE = ("missing_input", "unsupported_language")
FAILURE_TYPES = (
    "missing_input",
    "unsupported_language",
    "invalid_schema",
    "invalid_evidence",
    "execution_failure",
)
ROLLING_WINDOW = 10
ROLLING_FLOOR = 0.90


class BudgetExhausted(RuntimeError):
    """Dispatching these outputs would exceed a frozen per-phase ceiling."""


class NotClaimable(RuntimeError):
    """A unit (or batch) is not PENDING / already claimed: duplicate dispatch refused."""


class DuplicateCompletion(RuntimeError):
    """A response arrived for an attempt that is not the unit's current INFLIGHT attempt."""


class IdentityMismatch(RuntimeError):
    """Taxonomy, protocol, schema, model or cache-key identity does not match the frozen production identity."""


class CacheConflict(RuntimeError):
    """A different record already exists under the same cache key."""


class Halted(RuntimeError):
    """The phase was halted by an operational interruption condition."""


@dataclass(frozen=True)
class Identity:
    """Frozen production identity: every field that can change an answer."""

    taxonomy_sha256: str
    protocol_fingerprint: str
    output_schema_sha256: str
    model_identifier: str

    def cache_identity(self, prompt_key: str) -> dict[str, str]:
        return ch.cache_identity(
            prompt_key,
            self.taxonomy_sha256,
            self.protocol_fingerprint,
            self.output_schema_sha256,
            self.model_identifier,
        )

    def cache_key(self, prompt_key: str) -> str:
        return ch.cache_key(self.cache_identity(prompt_key))


def fingerprint(obj: Any) -> str:
    return c.sha256_text(canonical_json(obj))


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS units(
  unit_id TEXT PRIMARY KEY, phase TEXT NOT NULL, pass_kind TEXT NOT NULL, prompt_key TEXT NOT NULL,
  language TEXT NOT NULL, ordinal INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PENDING','INFLIGHT','VALIDATED','QUARANTINED')),
  cache_key TEXT NOT NULL, batch_id TEXT, attempt_id TEXT, attempt_count INTEGER NOT NULL DEFAULT 0,
  taxonomy_fingerprint TEXT NOT NULL, protocol_fingerprint TEXT NOT NULL, model_configuration TEXT NOT NULL,
  validation_status TEXT, error_type TEXT, output_fingerprint TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(
  attempt_id TEXT PRIMARY KEY, unit_id TEXT NOT NULL REFERENCES units(unit_id), batch_id TEXT NOT NULL,
  attempt_no INTEGER NOT NULL, phase TEXT NOT NULL, pass_kind TEXT NOT NULL, outcome TEXT, error_type TEXT,
  strict_ok INTEGER, canonicalized INTEGER, raw_output TEXT, validated_record TEXT, observable_model TEXT,
  started_at TEXT NOT NULL, finished_at TEXT);
CREATE TABLE IF NOT EXISTS batches(
  batch_id TEXT PRIMARY KEY, phase TEXT NOT NULL, pass_kind TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL, members TEXT NOT NULL, run_id TEXT, observable_model TEXT, usage TEXT,
  created_at TEXT NOT NULL, completed_at TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS cache(
  cache_key TEXT PRIMARY KEY, identity TEXT NOT NULL, record TEXT NOT NULL, output_fingerprint TEXT NOT NULL,
  created_at TEXT NOT NULL);
"""


class ProductionStore:
    def __init__(
        self,
        path: Path,
        identity: Identity,
        budgets: dict[str, dict[str, int]],
        *,
        model_configuration: str = "haiku-alias-native-agent",
    ) -> None:
        lowered = str(path).replace("\\", "/").lower()
        if any(m in lowered for m in ch.PROTECTED_MARKERS) and "m1_1_c064_scale" not in lowered:
            raise ValueError(f"{path} is inside a protected historical cache location")
        self.path = path
        self.identity = identity
        self.budgets = budgets
        self.model_configuration = model_configuration
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._raw() as cx:
            cx.executescript(SCHEMA)
        with self._tx() as cx:
            for k, v in (
                ("taxonomy_sha256", identity.taxonomy_sha256),
                ("protocol_fingerprint", identity.protocol_fingerprint),
                ("output_schema_sha256", identity.output_schema_sha256),
                ("model_identifier", identity.model_identifier),
            ):
                row = cx.execute("SELECT value FROM meta WHERE key=?", (k,)).fetchone()
                if row is None:
                    cx.execute("INSERT INTO meta VALUES(?,?)", (k, v))
                elif row[0] != v:
                    raise IdentityMismatch(f"store was created with {k}={row[0]!r}, not {v!r}")

    # ------------------------------------------------------------------ connections
    @contextmanager
    def _raw(self) -> Iterator[sqlite3.Connection]:
        cx = sqlite3.connect(self.path, timeout=60, isolation_level=None)
        try:
            cx.execute("PRAGMA journal_mode=WAL")
            cx.execute("PRAGMA foreign_keys=ON")
            yield cx
        finally:
            cx.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._raw() as cx:
            cx.execute("BEGIN IMMEDIATE")
            try:
                yield cx
            except BaseException:
                cx.execute("ROLLBACK")
                raise
            else:
                cx.execute("COMMIT")

    # ------------------------------------------------------------------ meta / halt
    def get_meta(self, key: str) -> str | None:
        with self._raw() as cx:
            row = cx.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if row is None else str(row[0])

    def set_meta(self, key: str, value: str) -> None:
        with self._tx() as cx:
            cx.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))

    def halted(self, phase: str) -> str | None:
        return self.get_meta(f"halt:{phase}")

    def halt(self, phase: str, reason: str) -> None:
        self.set_meta(f"halt:{phase}", reason)

    # ------------------------------------------------------------------ units
    def seed_units(self, phase: str, pass_kind: str, units: list[dict[str, Any]]) -> int:
        """Idempotent: existing units are untouched. ``units``: prompt_key, language, ordinal."""
        if pass_kind not in PASS_KINDS:
            raise ValueError(pass_kind)
        now = c.utc_now()
        added = 0
        with self._tx() as cx:
            for u in units:
                uid = f"{phase}:{pass_kind}:{u['prompt_key']}"
                cur = cx.execute(
                    "INSERT OR IGNORE INTO units(unit_id,phase,pass_kind,prompt_key,language,ordinal,status,"
                    "cache_key,attempt_count,taxonomy_fingerprint,protocol_fingerprint,model_configuration,"
                    "created_at,updated_at) VALUES(?,?,?,?,?,?,'PENDING',?,0,?,?,?,?,?)",
                    (
                        uid,
                        phase,
                        pass_kind,
                        u["prompt_key"],
                        u["language"],
                        u["ordinal"],
                        self.identity.cache_key(u["prompt_key"]),
                        self.identity.taxonomy_sha256,
                        self.identity.protocol_fingerprint,
                        self.model_configuration,
                        now,
                        now,
                    ),
                )
                added += cur.rowcount
        return added

    def status_of(self, phase: str, pass_kind: str, prompt_key: str) -> str | None:
        with self._raw() as cx:
            row = cx.execute(
                "SELECT status FROM units WHERE unit_id=?", (f"{phase}:{pass_kind}:{prompt_key}",)
            ).fetchone()
        return None if row is None else str(row[0])

    def attempt_counts(self, phase: str, pass_kind: str, status: str) -> dict[str, int]:
        with self._raw() as cx:
            rows = cx.execute(
                "SELECT prompt_key, attempt_count FROM units WHERE phase=? AND pass_kind=? AND status=? "
                "ORDER BY ordinal, prompt_key",
                (phase, pass_kind, status),
            ).fetchall()
        return {r[0]: int(r[1]) for r in rows}

    def prompt_keys_in(self, phase: str, pass_kind: str, status: str) -> list[str]:
        with self._raw() as cx:
            rows = cx.execute(
                "SELECT prompt_key FROM units WHERE phase=? AND pass_kind=? AND status=? ORDER BY ordinal,prompt_key",
                (phase, pass_kind, status),
            ).fetchall()
        return [r[0] for r in rows]

    # ------------------------------------------------------------------ budget
    def usage(self, phase: str) -> dict[str, int]:
        with self._raw() as cx:
            return self._usage(cx, phase)

    @staticmethod
    def _usage(cx: sqlite3.Connection, phase: str) -> dict[str, int]:
        def n(sql: str) -> int:
            return int(cx.execute(sql, (phase,)).fetchone()[0])

        return {
            "requested_outputs": n("SELECT COUNT(*) FROM attempts WHERE phase=?"),
            "primary_first_attempts": n(
                "SELECT COUNT(*) FROM attempts WHERE phase=? AND pass_kind='primary' AND attempt_no=1"
            ),
            "monitoring_first_attempts": n(
                "SELECT COUNT(*) FROM attempts WHERE phase=? AND pass_kind='monitor' AND attempt_no=1"
            ),
            "technical_retry_outputs": n(
                "SELECT COUNT(*) FROM attempts WHERE phase=? AND attempt_no>=2"
            ),
        }

    def _check_budget(
        self, cx: sqlite3.Connection, phase: str, first: dict[str, int], retry: int
    ) -> None:
        b = self.budgets[phase]
        u = self._usage(cx, phase)
        problems = []
        if u["primary_first_attempts"] + first.get("primary", 0) > b["primary_outputs"]:
            problems.append("primary outputs")
        if u["monitoring_first_attempts"] + first.get("monitor", 0) > b["monitoring_outputs"]:
            problems.append("monitoring outputs")
        if u["technical_retry_outputs"] + retry > b["maximum_technical_retry_outputs"]:
            problems.append("technical retries")
        if u["requested_outputs"] + sum(first.values()) + retry > b["maximum_requested_outputs"]:
            problems.append("total requested outputs")
        if problems:
            raise BudgetExhausted(f"phase {phase}: ceiling exceeded for {', '.join(problems)}: {u}")

    # ------------------------------------------------------------------ claim / complete
    def claim(
        self,
        phase: str,
        pass_kind: str,
        prompt_keys: list[str],
        batch_id: str,
        *,
        kind: str = "primary",
    ) -> dict[str, str]:
        """Atomically move PENDING units to INFLIGHT, count their requested outputs, return attempt ids."""
        if self.halted(phase):
            raise Halted(f"phase {phase} is halted: {self.halted(phase)}")
        now = c.utc_now()
        out: dict[str, str] = {}
        with self._tx() as cx:
            if cx.execute("SELECT 1 FROM batches WHERE batch_id=?", (batch_id,)).fetchone():
                raise NotClaimable(f"batch {batch_id} already exists")
            first = {pass_kind: 0}
            retry = 0
            rows = []
            for pk in prompt_keys:
                uid = f"{phase}:{pass_kind}:{pk}"
                row = cx.execute(
                    "SELECT status, attempt_count FROM units WHERE unit_id=?", (uid,)
                ).fetchone()
                if row is None or row[0] != "PENDING":
                    raise NotClaimable(
                        f"unit {uid[:24]} is {None if row is None else row[0]}, not PENDING"
                    )
                if row[1] >= MAX_ATTEMPTS_PER_UNIT:
                    raise NotClaimable(f"unit {uid[:24]} has no attempts left")
                rows.append((uid, pk, row[1] + 1))
                if row[1] == 0:
                    first[pass_kind] += 1
                else:
                    retry += 1
            self._check_budget(cx, phase, first, retry)
            seq = int(cx.execute("SELECT COALESCE(MAX(seq),0)+1 FROM batches").fetchone()[0])
            cx.execute(
                "INSERT INTO batches(batch_id,phase,pass_kind,kind,status,members,created_at,seq) "
                "VALUES(?,?,?,?,'INFLIGHT',?,?,?)",
                (batch_id, phase, pass_kind, kind, json.dumps(prompt_keys), now, seq),
            )
            for uid, pk, no in rows:
                att = "att-" + c.h(batch_id, uid, str(no))[:16]
                cx.execute(
                    "INSERT INTO attempts(attempt_id,unit_id,batch_id,attempt_no,phase,pass_kind,started_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (att, uid, batch_id, no, phase, pass_kind, now),
                )
                cx.execute(
                    "UPDATE units SET status='INFLIGHT', batch_id=?, attempt_id=?, attempt_count=?, updated_at=? "
                    "WHERE unit_id=?",
                    (batch_id, att, no, now, uid),
                )
                out[pk] = att
        return out

    def complete(
        self,
        attempt_id: str,
        *,
        ok: bool,
        strict_ok: bool,
        kind: str | None,
        record: dict[str, Any] | None,
        raw_output: str | None,
        canonicalized: bool = False,
        observable_model: str | None = None,
    ) -> str:
        """Commit ONE unit's outcome (validated result + ledger state atomically). Returns the new unit status."""
        now = c.utc_now()
        with self._tx() as cx:
            att = cx.execute(
                "SELECT unit_id, outcome, pass_kind FROM attempts WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            if att is None:
                raise DuplicateCompletion(f"unknown attempt {attempt_id}")
            uid, outcome, pass_kind = att
            unit = cx.execute(
                "SELECT status, attempt_id, attempt_count, cache_key, prompt_key FROM units WHERE unit_id=?",
                (uid,),
            ).fetchone()
            if outcome is not None or unit[0] != "INFLIGHT" or unit[1] != attempt_id:
                raise DuplicateCompletion(
                    f"attempt {attempt_id} was already completed or superseded"
                )
            if ok:
                if record is None:
                    raise ValueError("a valid outcome needs a record")
                if record.get("taxonomy_sha256") != self.identity.taxonomy_sha256:
                    raise IdentityMismatch(
                        "record taxonomy hash differs from the frozen production taxonomy"
                    )
                if self.identity.cache_key(unit[4]) != unit[3]:
                    raise IdentityMismatch("unit cache key does not match the production identity")
                fp = fingerprint(record)
                if pass_kind == "primary":
                    self._put_cache(cx, unit[4], unit[3], record, fp, now)
                vstatus = "valid_none" if record["status"] == "none" else "valid_classified"
                cx.execute(
                    "UPDATE attempts SET outcome='validated', strict_ok=?, canonicalized=?, raw_output=?, "
                    "validated_record=?, observable_model=?, finished_at=? WHERE attempt_id=?",
                    (
                        int(strict_ok),
                        int(canonicalized),
                        raw_output,
                        json.dumps(record, sort_keys=True),
                        observable_model,
                        now,
                        attempt_id,
                    ),
                )
                cx.execute(
                    "UPDATE units SET status='VALIDATED', validation_status=?, error_type=NULL, output_fingerprint=?, "
                    "updated_at=? WHERE unit_id=?",
                    (vstatus + ("_canonicalized" if canonicalized else ""), fp, now, uid),
                )
                return "VALIDATED"
            etype = kind if kind in FAILURE_TYPES else "execution_failure"
            new = "PENDING" if unit[2] < MAX_ATTEMPTS_PER_UNIT else "QUARANTINED"
            cx.execute(
                "UPDATE attempts SET outcome='failed', error_type=?, strict_ok=0, canonicalized=?, raw_output=?, "
                "observable_model=?, finished_at=? WHERE attempt_id=?",
                (etype, int(canonicalized), raw_output, observable_model, now, attempt_id),
            )
            cx.execute(
                "UPDATE units SET status=?, validation_status='invalid', error_type=?, updated_at=? WHERE unit_id=?",
                (new, etype, now, uid),
            )
            return new

    def quarantine_unsendable(self, phase: str, pass_kind: str, prompt_key: str, kind: str) -> None:
        """A prompt that cannot legitimately be sent (missing text / unsupported language): never retried."""
        if kind not in UNSENDABLE:
            raise ValueError(kind)
        with self._tx() as cx:
            cx.execute(
                "UPDATE units SET status='QUARANTINED', validation_status='invalid', error_type=?, updated_at=? "
                "WHERE unit_id=? AND status='PENDING'",
                (kind, c.utc_now(), f"{phase}:{pass_kind}:{prompt_key}"),
            )

    def complete_batch(
        self,
        batch_id: str,
        *,
        run_id: str | None,
        observable_model: str | None,
        usage: dict[str, Any],
    ) -> None:
        with self._tx() as cx:
            cx.execute(
                "UPDATE batches SET status='COMPLETED', run_id=?, observable_model=?, usage=?, completed_at=? "
                "WHERE batch_id=? AND status='INFLIGHT'",
                (
                    run_id,
                    observable_model,
                    json.dumps(usage, sort_keys=True),
                    c.utc_now(),
                    batch_id,
                ),
            )

    def recover_interrupted(self, phase: str) -> int:
        """Uncertain INFLIGHT units become interrupted attempts (counted); they retry once or are quarantined."""
        now = c.utc_now()
        n = 0
        with self._tx() as cx:
            rows = cx.execute(
                "SELECT unit_id, attempt_id, attempt_count FROM units WHERE phase=? AND status='INFLIGHT'",
                (phase,),
            ).fetchall()
            for uid, att, count in rows:
                new = "PENDING" if count < MAX_ATTEMPTS_PER_UNIT else "QUARANTINED"
                cx.execute(
                    "UPDATE attempts SET outcome='interrupted', error_type='execution_failure', finished_at=? "
                    "WHERE attempt_id=? AND outcome IS NULL",
                    (now, att),
                )
                cx.execute(
                    "UPDATE units SET status=?, validation_status='invalid', error_type='execution_failure', "
                    "updated_at=? WHERE unit_id=?",
                    (new, now, uid),
                )
                n += 1
            cx.execute(
                "UPDATE batches SET status='INTERRUPTED', completed_at=? WHERE phase=? AND status='INFLIGHT'",
                (now, phase),
            )
        return n

    # ------------------------------------------------------------------ cache
    def _put_cache(
        self,
        cx: sqlite3.Connection,
        prompt_key: str,
        key: str,
        record: dict[str, Any],
        fp: str,
        now: str,
    ) -> None:
        ident = self.identity.cache_identity(prompt_key)
        row = cx.execute(
            "SELECT output_fingerprint FROM cache WHERE cache_key=?", (key,)
        ).fetchone()
        if row is not None:
            if row[0] != fp:
                raise CacheConflict(
                    f"cache entry {key[:12]} already exists with a different record"
                )
            return
        cx.execute(
            "INSERT INTO cache VALUES(?,?,?,?,?)",
            (key, json.dumps(ident, sort_keys=True), json.dumps(record, sort_keys=True), fp, now),
        )

    def cache_get(self, prompt_key: str) -> dict[str, Any] | None:
        """Verified read: key, identity, fingerprint and taxonomy of the entry are re-checked before reuse."""
        key = self.identity.cache_key(prompt_key)
        with self._raw() as cx:
            row = cx.execute(
                "SELECT identity, record, output_fingerprint FROM cache WHERE cache_key=?", (key,)
            ).fetchone()
        if row is None:
            return None
        ident, record, fp = json.loads(row[0]), json.loads(row[1]), row[2]
        if ident != self.identity.cache_identity(prompt_key) or fingerprint(record) != fp:
            raise IdentityMismatch(
                f"cache entry {key[:12]} failed verification (corrupt or foreign)"
            )
        if record.get("taxonomy_sha256") != self.identity.taxonomy_sha256:
            raise IdentityMismatch(f"cache entry {key[:12]} has a different taxonomy")
        out: dict[str, Any] = record
        return out

    # ------------------------------------------------------------------ audit
    def reconcile(self, phase: str) -> dict[str, Any]:
        """Cross-check ledger and cache; every discrepancy is listed (never auto-repaired)."""
        problems: list[str] = []
        with self._raw() as cx:
            validated = cx.execute(
                "SELECT prompt_key, cache_key, output_fingerprint FROM units "
                "WHERE phase=? AND pass_kind='primary' AND status='VALIDATED'",
                (phase,),
            ).fetchall()
            phase_keys = {
                r[0]
                for r in cx.execute(
                    "SELECT prompt_key FROM units WHERE phase=? AND pass_kind='primary'", (phase,)
                )
            }
            cache_rows = {
                r[0]: (r[1], r[2], r[3])
                for r in cx.execute(
                    "SELECT cache_key, identity, record, output_fingerprint FROM cache"
                )
            }
        by_key = {v[1]: v[0] for v in validated}
        for pk, key, fp in validated:
            entry = cache_rows.get(key)
            if entry is None:
                problems.append(f"validated unit without cache entry: {pk[:12]}")
                continue
            ident, record, cfp = json.loads(entry[0]), json.loads(entry[1]), entry[2]
            if ident != self.identity.cache_identity(pk):
                problems.append(f"cache identity mismatch: {pk[:12]}")
            if cfp != fp or fingerprint(record) != fp:
                problems.append(f"output fingerprint mismatch: {pk[:12]}")
        for key, (ident_s, _record, _fp) in cache_rows.items():
            ident = json.loads(ident_s)
            if ident["prompt_key"] in phase_keys and key not in by_key:
                problems.append(f"cache entry without validated unit: {ident['prompt_key'][:12]}")
        per_prompt: dict[str, int] = {}
        for _key, (ident_s, _r, _f) in cache_rows.items():
            ident = json.loads(ident_s)
            if ident["prompt_key"] in phase_keys:
                per_prompt[ident["prompt_key"]] = per_prompt.get(ident["prompt_key"], 0) + 1
        duplicates = sum(1 for n in per_prompt.values() if n > 1)
        return {
            "problems": problems,
            "duplicate_records": duplicates,
            "ok": not problems and duplicates == 0,
        }

    def summary(self, phase: str, pass_kind: str = "primary") -> dict[str, Any]:
        with self._raw() as cx:
            counts = dict.fromkeys(STATES, 0)
            for st, n in cx.execute(
                "SELECT status, COUNT(*) FROM units WHERE phase=? AND pass_kind=? GROUP BY status",
                (phase, pass_kind),
            ):
                counts[st] = n
            vs = dict(
                cx.execute(
                    "SELECT validation_status, COUNT(*) FROM units WHERE phase=? AND pass_kind=? AND status='VALIDATED' "
                    "GROUP BY validation_status",
                    (phase, pass_kind),
                ).fetchall()
            )
            batches = int(
                cx.execute(
                    "SELECT COUNT(*) FROM batches WHERE phase=? AND pass_kind=? AND kind='primary' AND status='COMPLETED'",
                    (phase, pass_kind),
                ).fetchone()[0]
            )
            usage = self._usage(cx, phase)
        classified = sum(n for k, n in vs.items() if k.startswith("valid_classified"))
        none = sum(n for k, n in vs.items() if k.startswith("valid_none"))
        return {
            "units": sum(counts.values()),
            "pending": counts["PENDING"],
            "inflight": counts["INFLIGHT"],
            "validated": counts["VALIDATED"],
            "quarantined": counts["QUARANTINED"],
            "valid_classified": classified,
            "valid_none": none,
            "completed_primary_batches": batches,
            "usage": usage,
            "budget": self.budgets[phase],
        }

    def rolling_validity(self, phase: str, window: int = ROLLING_WINDOW) -> dict[str, Any]:
        """First-attempt validity over the latest ``window`` completed PRIMARY batches (item-level denominators)."""
        with self._raw() as cx:
            ids = [
                r[0]
                for r in cx.execute(
                    "SELECT batch_id FROM batches WHERE phase=? AND pass_kind='primary' AND kind='primary' "
                    "AND status='COMPLETED' ORDER BY seq DESC LIMIT ?",
                    (phase, window),
                )
            ]
            total = strict = canonical = 0
            for bid in ids:
                for outcome, s in cx.execute(
                    "SELECT outcome, strict_ok FROM attempts WHERE batch_id=? AND attempt_no=1",
                    (bid,),
                ):
                    total += 1
                    strict += int(s == 1)
                    canonical += int(outcome == "validated")
        return {
            "batches": len(ids),
            "items": total,
            "strict_valid_items": strict,
            "canonical_valid_items": canonical,
            "strict_validity": (strict / total) if total else None,
            "canonical_validity": (canonical / total) if total else None,
            "window_full": len(ids) >= window,
        }

    def evaluate_halt(self, phase: str) -> str | None:
        """Apply the rolling first-attempt validity floor; records and returns the halt reason when breached."""
        rv = self.rolling_validity(phase)
        if (
            rv["window_full"]
            and rv["strict_validity"] is not None
            and rv["strict_validity"] < ROLLING_FLOOR
        ):
            reason = (
                f"rolling first-attempt strict validity {rv['strict_valid_items']}/{rv['items']} "
                f"= {rv['strict_validity']:.3f} < {ROLLING_FLOOR} over the latest {rv['batches']} primary batches"
            )
            self.halt(phase, reason)
            return reason
        return None

    def checkpoint(self, phase: str, manifest_fingerprint: str, path: Path) -> dict[str, Any]:
        """Atomic checkpoint after a completed batch (tmp + replace)."""
        with self._raw() as cx:
            batches = [
                r[0]
                for r in cx.execute(
                    "SELECT batch_id FROM batches WHERE phase=? AND status='COMPLETED' ORDER BY seq",
                    (phase,),
                )
            ]
            by_status: dict[str, list[str]] = {s: [] for s in STATES}
            for pk, st in cx.execute(
                "SELECT prompt_key, status FROM units WHERE phase=? AND pass_kind='primary' ORDER BY ordinal, prompt_key",
                (phase,),
            ):
                by_status[st].append(pk)
        doc = {
            "phase": phase,
            "production_manifest_fingerprint": manifest_fingerprint,
            "written_at": c.utc_now(),
            "completed_batch_ids": batches,
            "validated_prompt_keys": by_status["VALIDATED"],
            "remaining_prompt_keys": by_status["PENDING"] + by_status["INFLIGHT"],
            "quarantined_prompt_keys": by_status["QUARANTINED"],
            "usage": self.usage(phase),
            "budget": self.budgets[phase],
            "rolling_validity": self.rolling_validity(phase),
            "halted": self.halted(phase),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
        tmp.replace(path)
        return doc

    def validated_records(
        self, phase: str, pass_kind: str = "primary"
    ) -> dict[str, dict[str, Any]]:
        """prompt_key -> verified validated record (cache for primary, attempts for monitor)."""
        out: dict[str, dict[str, Any]] = {}
        if pass_kind == "primary":
            for pk in self.prompt_keys_in(phase, "primary", "VALIDATED"):
                rec = self.cache_get(pk)
                if rec is None:
                    raise IdentityMismatch(f"validated unit without cache entry: {pk[:12]}")
                out[pk] = rec
            return out
        with self._raw() as cx:
            for pk, rec in cx.execute(
                "SELECT u.prompt_key, a.validated_record FROM units u JOIN attempts a ON a.attempt_id=u.attempt_id "
                "WHERE u.phase=? AND u.pass_kind='monitor' AND u.status='VALIDATED'",
                (phase,),
            ):
                out[pk] = json.loads(rec)
        return out
