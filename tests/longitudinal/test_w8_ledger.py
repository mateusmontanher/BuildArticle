"""W8 - budget ledger, usage aggregation, P equivalent cost, concurrency measurement."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from buildarticle.longitudinal.contracts import BudgetExceeded, Component, UsageRecord
from buildarticle.longitudinal.ledger import (
    ASSUMPTION_UNVERIFIED,
    DEFAULT_INFRA_PRICING,
    ConcurrencyRecorder,
    InfraPricing,
    JsonlBudgetLedger,
    aggregate_usage,
    competitor_vs_shared,
    infra_pricing_from_config,
    p_equivalent_from_usage,
    p_equivalent_infra_cost,
    read_ledger_entries,
)


def _jev(observed: float | None = None, estimated: float | None = None) -> UsageRecord:
    return UsageRecord(
        component="JEV",
        category="COMPETITOR",
        requests=1,
        cost_usd_observed=observed,
        cost_usd_estimated=estimated,
        cost_basis="test",
    )


def _ledger(tmp_path: Path, **caps: float) -> JsonlBudgetLedger:
    glob = caps.pop("glob", 10.0)
    return JsonlBudgetLedger(tmp_path / "ledger", caps, global_cap_usd=glob)


def test_reserve_settle_release_and_remaining(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)
    led.reserve("JEV", 0.4, key="k1")
    assert led.remaining_usd("JEV") == pytest.approx(0.6)
    led.settle("k1", _jev(observed=0.25))
    assert led.remaining_usd("JEV") == pytest.approx(0.75)
    led.reserve("JEV", 0.5, key="k2")
    led.release("k2")
    led.release("k2")  # idempotent
    assert led.remaining_usd("JEV") == pytest.approx(0.75)
    state = json.loads((tmp_path / "ledger" / "budget.json").read_text("utf-8"))
    assert state["components"]["JEV"]["spent_usd"] == pytest.approx(0.25)


def test_unauthorized_component_always_refuses(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)  # QWEN absent -> cap 0
    with pytest.raises(BudgetExceeded):
        led.reserve("QWEN", 0.0, key="q")
    with pytest.raises(BudgetExceeded):
        led.reserve("SIMULATOR", 0.01, key="s")
    assert led.remaining_usd("QWEN") == 0.0
    refused = [e for e in led.entries() if e["op"] == "refused"]
    assert len(refused) == 2


def test_outstanding_reservations_count_against_caps(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0, QWEN=1.0, glob=1.5)
    led.reserve("JEV", 0.9, key="a")
    with pytest.raises(BudgetExceeded):
        led.reserve("JEV", 0.2, key="b")
    led.reserve("QWEN", 0.6, key="c")
    with pytest.raises(BudgetExceeded, match="global"):
        led.reserve("QWEN", 0.1, key="d")


def test_settle_idempotent_and_conflicts(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)
    led.reserve("JEV", 0.3, key="k")
    led.settle("k", _jev(observed=0.1))
    led.settle("k", _jev(observed=0.1))  # same usage: no-op
    with pytest.raises(ValueError):
        led.settle("k", _jev(observed=0.2))
    with pytest.raises(KeyError):
        led.settle("nope", _jev(observed=0.1))
    with pytest.raises(ValueError):
        led.release("k")
    with pytest.raises(ValueError):
        led.reserve("JEV", 0.1, key="k")  # key reuse
    assert sum(1 for e in led.entries() if e["op"] == "settle") == 1


def test_charge_basis_observed_estimated_fallback(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)
    for key, usage in (
        ("o", _jev(observed=0.1, estimated=0.3)),
        ("e", _jev(estimated=0.2)),
        ("f", _jev()),
    ):
        led.reserve("JEV", 0.25, key=key)
        led.settle(key, usage)
    bases = {
        e["key"]: (e["charge_basis"], e["charge_usd"]) for e in led.entries() if e["op"] == "settle"
    }
    assert bases == {
        "o": ("OBSERVED", 0.1),
        "e": ("ESTIMATED", 0.2),
        "f": ("RESERVATION_FALLBACK", 0.25),
    }


def test_crash_reload_orphans_count_as_spent(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)
    led.reserve("JEV", 0.7, key="inflight")
    led.reserve("JEV", 0.1, key="done")
    led.settle("done", _jev(observed=0.05))
    del led  # "crash": the in-flight reservation was never settled nor released
    path = tmp_path / "ledger" / "usage.jsonl"
    with path.open("ab") as h:  # torn half-written line from the crash
        h.write(b'{"op":"settle","key":"inflig')
    led2 = _ledger(tmp_path, JEV=1.0)
    assert led2.orphaned_reservations() == ("inflight",)
    assert led2.remaining_usd("JEV") == pytest.approx(1.0 - 0.7 - 0.05)
    with pytest.raises(BudgetExceeded):
        led2.reserve("JEV", 0.3, key="new")
    led2.settle("inflight", _jev(observed=0.2))  # reconciliation
    assert led2.remaining_usd("JEV") == pytest.approx(0.75)
    assert path.read_bytes().endswith(b"\n")
    opens = [e for e in read_ledger_entries(tmp_path / "ledger") if e["op"] == "open"]
    assert opens[-1]["orphaned_reservations"] == ["inflight"]
    assert opens[-1]["recovered_torn_bytes"] > 0


def test_budget_never_exceeded_under_16_threads(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0, QWEN=1.0, glob=1.5)
    granted: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(16)

    def worker(i: int) -> None:
        barrier.wait()
        for j in range(40):
            comp: Component = "JEV" if (i + j) % 2 else "QWEN"
            key = f"t{i}-{j}"
            try:
                led.reserve(comp, 0.01, key=key)
            except BudgetExceeded:
                continue
            with lock:
                granted.append(key)
            if j % 3 == 0:
                led.release(key)
            else:
                led.settle(
                    key, UsageRecord(component=comp, category="COMPETITOR", cost_usd_observed=0.01)
                )

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    state = led.state()
    spent = sum(c["spent_usd"] + c["outstanding_usd"] for c in state["components"].values())
    assert spent <= 1.5 + 1e-12
    for comp in ("JEV", "QWEN"):
        c = state["components"][comp]
        assert c["spent_usd"] + c["outstanding_usd"] <= 1.0 + 1e-12
        assert c["overrun_usd"] == 0
    refused = sum(1 for e in led.entries() if e["op"] == "refused")
    assert refused > 0 and len(granted) + refused == 640  # demand (6.4 USD) hit the caps
    assert len(granted) >= 150  # at least the global cap's worth of 0.01 reservations granted
    reloaded = _ledger(tmp_path, JEV=1.0, QWEN=1.0, glob=1.5)
    assert reloaded.state()["global_committed_usd"] == pytest.approx(state["global_committed_usd"])


def test_record_usage_refuses_observed_spend(tmp_path: Path) -> None:
    led = _ledger(tmp_path)
    sim = UsageRecord(component="SIMULATOR", category="SHARED", requests=1)
    led.record_usage("sim/d01", sim, meta={"trajectory_id": "lp1-A-r1", "day": 1})
    led.record_usage("sim/d01", sim)  # idempotent
    with pytest.raises(ValueError):
        led.record_usage(
            "x", UsageRecord(component="SIMULATOR", category="SHARED", cost_usd_observed=0.5)
        )


def test_aggregation_keeps_observed_and_estimated_separate(tmp_path: Path) -> None:
    led = _ledger(tmp_path, JEV=1.0)
    led.reserve("JEV", 0.2, key="a")
    led.settle("a", _jev(observed=0.1), meta={"model_id": "jev-x", "trajectory_id": "T1", "day": 3})
    led.reserve("JEV", 0.2, key="b")
    led.settle(
        "b", _jev(estimated=0.05), meta={"model_id": "jev-x", "trajectory_id": "T2", "day": 3}
    )
    led.record_usage(
        "p1", UsageRecord(component="P", category="COMPETITOR", cost_usd_estimated=1e-6)
    )
    led.record_usage("h1", UsageRecord(component="HARNESS", category="SHARED"))
    by_comp = aggregate_usage(led.entries(), ("component",))
    jev = by_comp["JEV"]
    assert jev["cost_usd_observed"] == pytest.approx(0.1)
    assert jev["cost_usd_estimated"] == pytest.approx(0.05)
    assert jev["n_cost_observed"] == 1 and jev["n_cost_estimated"] == 1
    assert not any("total" in k and "cost" in k for k in jev)  # no silent combined figure
    by_traj = aggregate_usage(led.entries(), ("trajectory", "sim_day"))
    assert set(by_traj) == {"T1|3", "T2|3", "-|-"}
    assert set(aggregate_usage(led.entries(), ("model", "utc_date"))) >= {
        f"jev-x|{led.entries()[0]['at_utc'][:10]}"
    }
    split = competitor_vs_shared(led.entries())
    assert split["COMPETITOR"]["n_records"] == 3
    assert split["SHARED"]["n_records"] == 1
    assert split["category_mismatches"] == []


def test_p_equivalent_cost_positive_estimated_and_flagged() -> None:
    est = p_equivalent_infra_cost(cpu_ms=0.0, wall_ms=0.0, peak_memory_bytes=None)
    assert est.cost_usd_estimated > 0
    assert est.kind == "ESTIMATED_EQUIVALENT"
    assert est.pricing_status == ASSUMPTION_UNVERIFIED
    assert est.memory_source == "ASSUMED_DEFAULT"
    usage = est.to_usage()
    assert usage.cost_usd_observed is None and usage.cost_usd_estimated == est.cost_usd_estimated
    assert ASSUMPTION_UNVERIFIED in usage.cost_basis
    big = p_equivalent_infra_cost(cpu_ms=3_600_000.0, wall_ms=1_800_000.0, peak_memory_bytes=2**30)
    expected = 1.0 * DEFAULT_INFRA_PRICING.usd_per_vcpu_hour + 0.5 * (
        DEFAULT_INFRA_PRICING.usd_per_gb_hour
    )
    assert big.cost_usd_estimated == pytest.approx(expected)
    with pytest.raises(ValueError):
        p_equivalent_infra_cost(cpu_ms=None, wall_ms=None, peak_memory_bytes=10)
    assert p_equivalent_from_usage(UsageRecord(component="P", category="COMPETITOR")) is None


def test_pricing_config_validation() -> None:
    cfg = infra_pricing_from_config({"usd_per_vcpu_hour": 0.1, "usd_per_gb_hour": 0.01})
    assert cfg.status == ASSUMPTION_UNVERIFIED and cfg.basis
    with pytest.raises(ValueError):
        InfraPricing(0.0, 0.01, "ASSUMPTION_UNVERIFIED", "x")
    with pytest.raises(ValueError):
        infra_pricing_from_config(
            {"usd_per_vcpu_hour": 1, "usd_per_gb_hour": 1, "status": "OBSERVED"}
        )


def test_concurrency_recorder_shows_overlap() -> None:
    rec = ConcurrencyRecorder()

    def call(name: str) -> None:
        with rec.call(name, "x"):
            time.sleep(0.05)

    with rec.batch("b"):
        threads = [threading.Thread(target=call, args=(n,)) for n in ("P", "JEV", "QWEN", "JEV")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    report = rec.report()
    assert report["n_calls"] == 4
    assert report["per_adapter"]["JEV"]["n"] == 2
    batch = report["batches"][0]
    assert batch["n_calls"] == 4
    assert batch["overlap_factor"] > 1.5  # calls overlapped in wall time
    assert batch["process_cpu_ms"] >= 0
