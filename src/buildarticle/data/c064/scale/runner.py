"""Production supervisor for ONE phase: gate -> claim -> opaque run directory -> ingest -> halt check -> checkpoint.

The classifier input is exactly ``{item_id, prompt_language, original_prompt}`` (plus the frozen instructions that hold
the taxonomy view, prompt and schema). The authorisation gate runs BEFORE any corpus text is written anywhere; a
refused gate creates no run directory. Inference itself is performed by an external worker (the native Agent tool,
model=haiku); this module never calls a model. ``run_with_classifier`` drives the same path with an injected callable
(used by the offline tests) so the real and mocked executions share every validation and persistence step.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import protocol as p2
from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g3 import classifier as clf3
from buildarticle.data.c064.g3 import protocol as pr
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import batching
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import store as st
from buildarticle.data.c064.scale.protocol import BATCH_SIZE

EXECUTION_MECHANISM = "native Claude Code Agent tool (subscription), model=haiku"
REQUESTED_MODEL = "haiku (native Agent tool, model=haiku)"
TASK_TEMPLATE = clf3.TASK_TEMPLATE


class ReservedPromptError(PermissionError):
    """A batch member is not an authorised training/bank prompt of the phase (e.g. a reserved phase-B prompt)."""


class NothingSendable(ValueError):
    """Every member of the batch is an unsendable input (missing text / unsupported language)."""


def instructions_text(language: str, taxonomy: dict[str, Any]) -> str:
    """Byte-identical to the G3.1 validation instructions (frozen prompt + schema + taxonomy language view)."""
    prompt = (c.G31_CONFIG / "source_only_prompt.txt").read_text(encoding="utf-8")
    return (
        f"# Classification task\n\n{prompt}\n\n# Output schema (JSON Schema, informative)\n\n"
        f"```json\n{pr.schema_text()}```\n\n{tx.render_language_view(taxonomy, language)}\n"
    )


def opaque_id(batch_id: str, prompt_key: str) -> str:
    return "x" + c.h("c064-scale-opaque", batch_id, prompt_key)[:10]


class Supervisor:
    def __init__(
        self,
        phase: str,
        store: st.ProductionStore,
        taxonomy: dict[str, Any],
        units: dict[str, dict[str, str]],
        *,
        run_root: Path,
        manifest_fingerprint: str,
        reserved: frozenset[str] = frozenset(),
        preflight: dict[str, Any] | None = None,
        record: dict[str, Any] | None = None,
        checkpoint_dir: Path | None = None,
    ) -> None:
        self.phase = phase
        self.store = store
        self.taxonomy = taxonomy
        self.units = units
        self.run_root = run_root
        self.manifest_fingerprint = manifest_fingerprint
        self.reserved = reserved
        self.preflight = preflight
        self.record = record
        self.checkpoint_dir = checkpoint_dir or run_root.parent / "checkpoints"
        self.all_ids = frozenset(s["subject_id"] for s in tx.all_subjects(taxonomy))
        if tx.taxonomy_sha256(taxonomy) != store.identity.taxonomy_sha256:
            raise st.IdentityMismatch("taxonomy differs from the frozen production taxonomy")
        if reserved & set(units):
            raise ReservedPromptError("reserved prompts are present in the phase inventory")

    # ------------------------------------------------------------------ preparation
    def _kind_for(self, members: list[str], pass_kind: str) -> tuple[str, int]:
        """('primary', 0) for first attempts, ('retry', n) when every member already failed n times (never mixed)."""
        counts = self.store.attempt_counts(self.phase, pass_kind, "PENDING")
        ns = {counts.get(k, -1) for k in members}
        if -1 in ns:
            raise st.NotClaimable("a batch member is not PENDING")
        if len(ns) != 1:
            raise ValueError("a batch must not mix first attempts and technical retries")
        n = ns.pop()
        return ("primary", 0) if n == 0 else ("retry", n)

    def prepare(
        self,
        members: list[str],
        *,
        pass_kind: str = "primary",
        batch_id: str | None = None,
    ) -> dict[str, Any]:
        """Gate, claim and materialise ONE batch. Raises before touching any corpus text if the gate fails."""
        auth.assert_transmission_permitted(self.phase, preflight=self.preflight, record=self.record)
        if self.store.halted(self.phase):
            raise st.Halted(f"phase {self.phase} is halted: {self.store.halted(self.phase)}")
        if pass_kind == "monitor":
            unfinished = [
                k
                for k in members
                if self.store.status_of(self.phase, "primary", k)
                not in ("VALIDATED", "QUARANTINED")
            ]
            if unfinished:
                raise st.NotClaimable(
                    "monitoring pass 2 may start only after pass 1 (the production candidate) has finished for its members"
                )
        if len(members) > BATCH_SIZE:
            raise ValueError(f"a batch holds at most {BATCH_SIZE} prompts")
        stray = [k for k in members if k not in self.units or k in self.reserved]
        if stray:
            raise ReservedPromptError(
                f"{len(stray)} batch member(s) are not authorised prompts of {self.phase}"
            )
        sendable: list[str] = []
        for k in members:
            problem = p2.input_problem(self.units[k]["language"], self.units[k]["original_prompt"])
            if problem:
                self.store.quarantine_unsendable(self.phase, pass_kind, k, problem)
            else:
                sendable.append(k)
        if not sendable:
            raise NothingSendable("no sendable prompt in the batch")
        languages = {self.units[k]["language"] for k in sendable}
        if len(languages) != 1:
            raise ValueError("batch is not language-homogeneous")
        kind, n_prev = self._kind_for(sendable, pass_kind)
        bid = batch_id or batching.batch_id(self.phase, pass_kind, sendable)
        if kind == "retry":
            bid = f"{bid}-retry{n_prev}"
        attempts = self.store.claim(self.phase, pass_kind, sendable, bid, kind=kind)
        language = languages.pop()
        d = self.run_root / bid
        lines, item_map = [], {}
        for k in sendable:
            oid = opaque_id(bid, k)
            item = p2.worker_item(oid, language, self.units[k]["original_prompt"])
            p2.assert_clean_input(item)
            lines.append(json.dumps(item, ensure_ascii=False) + "\n")
            item_map[oid] = {"prompt_key": k, "attempt_id": attempts[k]}
        instr = instructions_text(language, self.taxonomy)
        c.write_text(d / "instructions.md", instr)
        c.write_text(d / "input.jsonl", "".join(lines))
        plan = {
            "batch_id": bid,
            "phase": self.phase,
            "pass_kind": pass_kind,
            "kind": kind,
            "language": language,
            "item_map": item_map,
            "instructions_sha256": c.sha256_text(instr),
            "input_sha256": c.sha256_text("".join(lines)),
        }
        c.write_text(d / "plan.json", json.dumps(plan, indent=1, sort_keys=True) + "\n")
        return {
            "batch_id": bid,
            "dir": d,
            "task_message": TASK_TEMPLATE.format(d=str(d.resolve())),
            "size": len(sendable),
        }

    # ------------------------------------------------------------------ ingestion
    def ingest(
        self, batch_id: str, *, observable_model: str, usage: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        d = self.run_root / batch_id
        out = d / "output.jsonl"
        lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
        return self.ingest_lines(
            batch_id, lines, observable_model=observable_model, usage=usage or {}
        )

    def ingest_lines(
        self,
        batch_id: str,
        raw_lines: list[str],
        *,
        observable_model: str,
        usage: dict[str, Any],
    ) -> dict[str, Any]:
        plan = json.loads((self.run_root / batch_id / "plan.json").read_text(encoding="utf-8"))
        by_item: dict[str, tuple[Any, str]] = {}
        duplicates = unparsable = 0
        for ln in raw_lines:
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except json.JSONDecodeError:
                unparsable += 1
                continue
            iid = obj.get("item_id") if isinstance(obj, dict) else None
            if iid in by_item:
                duplicates += 1  # first response wins; a duplicate never overwrites
                continue
            by_item[str(iid)] = (obj, ln)
        allowed = tx.subject_ids_for(self.taxonomy, plan["language"])
        tax_sha = self.store.identity.taxonomy_sha256
        counts = {"validated": 0, "failed": 0, "strict_valid": 0, "duplicate_completions": 0}
        for oid, meta in plan["item_map"].items():
            pk = meta["prompt_key"]
            item = p2.worker_item(oid, plan["language"], self.units[pk]["original_prompt"])
            if oid not in by_item:
                self.store.complete(
                    meta["attempt_id"], ok=False, strict_ok=False, kind="execution_failure",
                    record=None, raw_output=None, observable_model=observable_model,
                )  # fmt: skip
                counts["failed"] += 1
                continue
            obj, raw = by_item[oid]
            v = pr.validate_item(
                obj, item, allowed, self.all_ids,
                taxonomy_version=self.taxonomy["taxonomy_version"], taxonomy_sha256=tax_sha,
            )  # fmt: skip
            try:
                self.store.complete(
                    meta["attempt_id"], ok=v.ok, strict_ok=v.strict_ok, kind=v.kind, record=v.record,
                    raw_output=raw, canonicalized=v.canonicalized, observable_model=observable_model,
                )  # fmt: skip
            except st.DuplicateCompletion:
                counts["duplicate_completions"] += 1
                continue
            counts["validated" if v.ok else "failed"] += 1
            counts["strict_valid"] += int(v.strict_ok)
        self.store.complete_batch(
            batch_id, run_id=batch_id, observable_model=observable_model, usage=usage
        )
        halt = self.store.evaluate_halt(self.phase)
        cp = self.store.checkpoint(
            self.phase,
            self.manifest_fingerprint,
            self.checkpoint_dir / f"checkpoint_{self.phase}.json",
        )
        return {
            "batch_id": batch_id,
            **counts,
            "items": len(plan["item_map"]),
            "unparsable_lines": unparsable,
            "duplicate_lines": duplicates,
            "halt": halt,
            "remaining": len(cp["remaining_prompt_keys"]),
            "quarantined": len(cp["quarantined_prompt_keys"]),
        }

    # ------------------------------------------------------------------ planning / resume
    def pending(self, pass_kind: str = "primary") -> tuple[list[str], list[str]]:
        """(fresh PENDING prompts, PENDING prompts awaiting their single technical retry)."""
        fresh: list[str] = []
        retry: list[str] = []
        for k, n in self.store.attempt_counts(self.phase, pass_kind, "PENDING").items():
            (retry if n else fresh).append(k)
        return fresh, retry

    def resume(self) -> dict[str, Any]:
        """Reconcile after an interruption: recover uncertain INFLIGHT units, verify records, report what is left."""
        recovered = self.store.recover_interrupted(self.phase)
        rec = self.store.reconcile(self.phase)
        if not rec["ok"]:
            raise st.IdentityMismatch(f"ledger/cache reconciliation failed: {rec['problems'][:3]}")
        self.store.validated_records(self.phase)  # re-verifies every cache entry
        fresh, retry = self.pending()
        return {
            "recovered_inflight": recovered,
            "fresh_pending": len(fresh),
            "retry_pending": len(retry),
            "quarantined": len(self.store.prompt_keys_in(self.phase, "primary", "QUARANTINED")),
            "validated": len(self.store.prompt_keys_in(self.phase, "primary", "VALIDATED")),
            "halted": self.store.halted(self.phase),
        }

    def run_with_classifier(
        self,
        classify: Callable[[list[dict[str, str]]], list[str]],
        *,
        pass_kind: str = "primary",
        max_batches: int | None = None,
    ) -> list[dict[str, Any]]:
        """Drive prepare -> classify -> ingest with an injected callable (mocks/tests; never a real model call here)."""
        results: list[dict[str, Any]] = []
        while max_batches is None or len(results) < max_batches:
            fresh, retry = self.pending(pass_kind)
            members = (fresh or retry)[:BATCH_SIZE]
            if not members:
                break
            try:
                info = self.prepare(members, pass_kind=pass_kind)
            except NothingSendable:
                continue  # every member was an unsendable input and is now quarantined
            except (st.Halted, st.BudgetExhausted):
                break  # preserved partial work; the reason is in the store (halt meta / budget usage)
            items = [
                json.loads(x)
                for x in (info["dir"] / "input.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            try:
                raw = classify(items)
            except (
                Exception
            ):  # failure isolation: a crashed worker is a batch of execution failures
                raw = []
            results.append(
                self.ingest_lines(
                    info["batch_id"], raw, observable_model="mock", usage={"mock": True}
                )
            )
        return results
