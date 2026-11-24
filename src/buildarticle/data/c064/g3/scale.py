"""Full-corpus execution preparation (G3.4): idempotent checkpoint ledger, resume, duplicate prevention, plan.

Nothing here classifies anything or writes the production cache. The ledger and planner are exercised with mocks in
the tests; the plan document is a proposal that needs the researcher's separate scale authorisation.
"""

import csv
import gzip
import json
import math
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import common as c

RETRY_LIMIT_PER_UNIT = 2
HALT_VALIDITY_FLOOR = 0.90
HALT_WINDOW_RUNS = 10
CHECKPOINT_SNAPSHOT_EVERY_RUNS = 20


class DuplicateRun(RuntimeError):
    """A run id (or a unit already holding a valid result) was recorded twice."""


def preflight(expected: dict[str, str], root: Path = c.ROOT) -> list[str]:
    """Return the list of frozen files whose SHA-256 differs from the expected fingerprints (empty = safe)."""
    bad = []
    for rel, sha in sorted(expected.items()):
        p = root / rel
        if not p.exists() or c.sha256_lf_file(p) != sha:
            bad.append(rel)
    return bad


def plan_batches(
    unit_ids: list[str],
    done: set[str],
    batch_size: int,
    seed: str,
    *,
    language_of: dict[str, str] | None = None,
) -> list[list[str]]:
    """Deterministic batches of the units still without a valid result (language-homogeneous when given)."""
    pending = sorted((u for u in unit_ids if u not in done), key=lambda u: c.h(seed, u))
    groups: dict[str, list[str]] = {}
    for u in pending:
        groups.setdefault((language_of or {}).get(u, "_"), []).append(u)
    out: list[list[str]] = []
    for lang in sorted(groups):
        g = groups[lang]
        out += [g[i : i + batch_size] for i in range(0, len(g), batch_size)]
    return out


class RunLedger:
    """Append-only JSON ledger: one entry per ingested run; refuses duplicates; survives interruption."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.rows: list[dict[str, Any]] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        )

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(
            json.dumps(self.rows, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
        tmp.replace(self.path)

    def has_run(self, run_id: str) -> bool:
        return any(r["run_id"] == run_id for r in self.rows)

    def valid_units(self) -> set[str]:
        return {u for r in self.rows for u, ok in r["unit_valid"].items() if ok}

    def attempts(self, unit: str) -> int:
        return sum(1 for r in self.rows if unit in r["unit_valid"])

    def record(
        self, run_id: str, unit_valid: dict[str, bool], *, taxonomy_sha: str, protocol_sha: str
    ) -> None:
        if self.has_run(run_id):
            raise DuplicateRun(f"run {run_id} already ingested")
        already = self.valid_units() & {u for u, ok in unit_valid.items() if ok}
        if already:
            raise DuplicateRun(f"units already hold a valid result: {sorted(already)[:3]}")
        self.rows.append(
            {
                "run_id": run_id,
                "unit_valid": dict(sorted(unit_valid.items())),
                "taxonomy_sha256": taxonomy_sha,
                "protocol_sha256": protocol_sha,
            }
        )
        self._save()

    def failed_units(self) -> dict[str, int]:
        valid = self.valid_units()
        out: dict[str, int] = {}
        for r in self.rows:
            for u, ok in r["unit_valid"].items():
                if not ok and u not in valid:
                    out[u] = self.attempts(u)
        return out

    def quarantined(self) -> list[str]:
        return sorted(u for u, n in self.failed_units().items() if n >= RETRY_LIMIT_PER_UNIT)

    def should_halt(self, window: int = HALT_WINDOW_RUNS) -> bool:
        recent = self.rows[-window:]
        if len(recent) < window:
            return False
        total = sum(len(r["unit_valid"]) for r in recent)
        good = sum(sum(r["unit_valid"].values()) for r in recent)
        return total > 0 and good / total < HALT_VALIDITY_FLOOR


def resume_plan(
    ledger: RunLedger,
    unit_ids: list[str],
    batch_size: int,
    seed: str,
    *,
    language_of: dict[str, str] | None = None,
) -> dict[str, Any]:
    """What a restarted execution would do next: pending batches, retries, quarantined units."""
    done = ledger.valid_units()
    quarantined = set(ledger.quarantined())
    retry = sorted(u for u in ledger.failed_units() if u not in quarantined)
    fresh = [u for u in unit_ids if u not in done and u not in ledger.failed_units()]
    return {
        "halt": ledger.should_halt(),
        "new_batches": plan_batches(fresh, set(), batch_size, seed, language_of=language_of),
        "retry_batches": plan_batches(
            retry, set(), batch_size, seed + "|retry", language_of=language_of
        ),
        "quarantined": sorted(quarantined),
        "valid_units": len(done),
    }


def _inventory(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def token_stats() -> dict[str, Any]:
    rows = []
    for p in (c.G2_PILOT / "ledger.json", c.OUT / "validation/ledger.json"):
        for r in json.loads(p.read_text(encoding="utf-8")):
            if r.get("total_tokens"):
                rows.append((r["batch_size"], r["total_tokens"], r.get("wall_clock_ms") or 0))
    n = len(rows)
    xs = [r[0] for r in rows]
    ys = [r[1] for r in rows]
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum(
        (x - mx) ** 2 for x in xs
    )
    intercept = my - slope * mx
    times = [r[2] for r in rows if r[2]]
    return {
        "observed_invocations": n,
        "batch_sizes_observed": sorted(set(xs)),
        "tokens_per_invocation": {"mean": round(my), "min": min(ys), "max": max(ys)},
        "linear_fit_tokens_per_invocation": {
            "intercept": round(intercept),
            "per_prompt": round(slope),
        },
        "wall_clock_ms": {"mean": round(sum(times) / len(times)), "max": max(times)},
        "caveat": "tokens are the harness-reported subagent totals (context + output); the input/output split is not exposed and no exact API token cost can be derived; the fit uses batches of 2 to 25 prompts only",
    }


def build_plan(fingerprints: dict[str, str], license_status: str) -> dict[str, Any]:
    slam = _inventory(c.G1_OUT / "slam/slam_prompt_inventory.csv.gz")
    staple = _inventory(c.G1_OUT / "staple/staple_prompt_inventory.csv.gz")
    slam_train = sum(int(r["event_count_train"]) > 0 for r in slam)
    slam_held = len(slam) - slam_train
    staple_train = sum("partitions=train" in r["source_provenance"] for r in staple)
    total = len(slam) + len(staple)
    batch = 25
    stats = token_stats()
    per_inv = (
        stats["linear_fit_tokens_per_invocation"]["intercept"]
        + stats["linear_fit_tokens_per_invocation"]["per_prompt"] * batch
    )
    inv = {
        "slam_training_index": math.ceil(slam_train / batch),
        "staple": math.ceil(len(staple) / batch),
        "slam_held_out_only": math.ceil(slam_held / batch),
    }
    first_pass = sum(inv.values())
    retry_units = math.ceil(0.03 * total)
    retry_inv = math.ceil(retry_units / batch)
    ledger_g3 = json.loads((c.OUT / "validation/ledger.json").read_text(encoding="utf-8"))
    return {
        "plan_version": "c064-g3-full-corpus-plan-v1",
        "status": "PROPOSAL ONLY: not executed; requires the researcher's separate scale authorisation",
        "frozen_fingerprints_to_verify_before_every_run": fingerprints,
        "inventories_verified": {
            "slam_unique_prompts": len(slam),
            "slam_in_frozen_training_event_index": slam_train,
            "slam_held_out_only_prompts": slam_held,
            "staple_unique_prompts": len(staple),
            "staple_provider_train_partition": staple_train,
            "source": "data/processed/m1_1_c064_g1 prompt inventories (read-only)",
        },
        "total_unique_prompt_count": total,
        "existing_reusable_valid_predictions": {
            "in_production_cache": 0,
            "promoted_automatically": 0,
            "valid_under_identical_v2_identity_if_promotion_were_approved": {
                "distinct_real_prompts": 24 + 60,
                "targeted_g2_prompts": 24,
                "fresh_prompts": 60,
                "note": "each has two valid outputs under taxonomy v2 + protocol v2 + the same model alias; none is promoted by this plan; the 24 targeted prompts shaped the v2 rules and should not be treated as independent",
            },
        },
        "remaining_classification_units": total,
        "remaining_classification_units_if_pilot_prompts_promoted": total - 84,
        "execution_phases": [
            {
                "phase": "A1",
                "scope": "SLAM prompts in the frozen training event index",
                "units": slam_train,
                "invocations": inv["slam_training_index"],
                "status": "ready_after_researcher_authorisation",
            },
            {
                "phase": "A2",
                "scope": "STAPLE bank prompts (all provider partitions)",
                "units": len(staple),
                "invocations": inv["staple"],
                "status": f"BLOCKED: {license_status}",
            },
            {
                "phase": "B",
                "scope": "SLAM held-out-only prompts (validation/test-exclusive)",
                "units": slam_held,
                "invocations": inv["slam_held_out_only"],
                "status": "needs separate approval; the prompt distribution of validation/test-exclusive items must not drive recommendation criteria",
            },
        ],
        "proposed_batch_size": batch,
        "batch_rule": "language-homogeneous batches of at most 25 prompts (the largest size validated in G2/G3); larger batches are untested and need a small pilot first",
        "expected_invocation_count": {
            **inv,
            "first_pass_total": first_pass,
            "retry_invocations_at_3_percent": retry_inv,
            "total_with_retry_budget": first_pass + retry_inv,
        },
        "estimated_token_usage": {
            "per_invocation_at_batch_25": per_inv,
            "first_pass_total": per_inv * first_pass,
            "with_retry_budget": per_inv * (first_pass + retry_inv),
            "basis": stats,
            "interpretation": "order-of-magnitude planning figure from observed subagent totals; not an API bill",
        },
        "estimated_wall_clock": {
            "mean_seconds_per_invocation": round(stats["wall_clock_ms"]["mean"] / 1000, 1),
            "sequential_hours": round(first_pass * stats["wall_clock_ms"]["mean"] / 3.6e6, 1),
            "note": "parallel dispatch of up to 8 invocations was used in G3; throughput under the subscription's limits is unverified",
        },
        "retry_budget": {
            "units": retry_units,
            "rule": "3% of units (observed retry rate: G2 2.0%, G3 0.0% of outputs); technical failures only; at most 2 attempts per unit; units failing twice are quarantined and reported, never silently dropped",
        },
        "checkpoint_frequency": f"the ledger is written atomically after every ingested run; a manifest snapshot every {CHECKPOINT_SNAPSHOT_EVERY_RUNS} runs",
        "resume_strategy": "run ids are deterministic hashes of the unit list; a restarted execution recomputes pending units from the ledger (units without a valid result), so interrupted runs are re-planned and ingested runs are never repeated (RunLedger refuses duplicates)",
        "failure_isolation_strategy": "failures are per unit and per run; a failed run never affects other runs; technical failures go to typed retry runs; the execution halts if strict first-attempt validity falls below 90% over any window of 10 runs, or if any frozen fingerprint changes",
        "pass_policy": "one pass per prompt (the stability protocol of G2/G3 is not repeated at scale unless the researcher asks for a second pass on a sample)",
        "preparation_in_place": [
            "idempotent checkpoint ledger (RunLedger) with duplicate prevention",
            "deterministic resume planner (resume_plan) with quarantine",
            "preflight verification of taxonomy, protocol, schema and prompt fingerprints",
            "versioned cache identity (six-field key) so a changed taxonomy/protocol/schema/model never reuses an entry",
            "structured failure typing (invalid_schema, invalid_evidence, missing_output, execution_failure)",
            "per-language progress reporting derived from the ledger",
            "canonical item association: several canonical exercises sharing a prompt_key reuse one inference",
        ],
        "not_done": [
            "no production cache entry written or promoted",
            "no pilot prediction promoted",
            "no held-out-only SLAM prompt classified",
            "no full-corpus classification executed",
        ],
        "ledger_g3_runs": len(ledger_g3),
    }


def progress_by_language(
    ledger: RunLedger, language_of: dict[str, str]
) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    valid = ledger.valid_units()
    for u, lang in language_of.items():
        d = out.setdefault(lang, {"units": 0, "valid": 0})
        d["units"] += 1
        d["valid"] += int(u in valid)
    return out
