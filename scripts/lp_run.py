"""Longitudinal two-profile pilot runner (W6 engine CLI).

    python scripts/lp_run.py [--run-dir DIR] [--providers real|fake] [--wire NAME=mod:attr]
                             [--option KEY=VALUE] [--budget budget.json] COMMAND ...

    schedule --trajectories lp1-A-r1,lp1-B-r1 --seed 20261130
    generate --trajectory lp1-A-r1 --simulator {mock,external} [--max-days K] [--no-seal]
    replay   --models P,JEV,QWEN [--trajectories ...] [--retry-failed]
             [--trajectory-workers N] [--concurrency P=1,JEV=2,QWEN=2]
    status

Components are resolved lazily by import name, so the CLI works as soon as the owning
workstreams land. Every factory receives one ``engine.WiringContext`` argument. Defaults
(``--providers real``) are listed in ``REAL_WIRING``; ``--wire`` overrides any entry.
``--providers fake`` uses the synthetic fakes of ``mock_providers`` (no restricted data).

Budget: without ``--budget`` every component cap is 0 USD (nothing authorized), so any paid
call is refused by the ledger. Exit codes: 0 ok, 1 error, 3 NEEDS_EXTERNAL (a simulator
request file awaits its response).
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import MODEL_KEYS, UsageRecord
from buildarticle.longitudinal.engine import (
    ExternalFileRoute,
    GenerationComponents,
    ReplayConfig,
    RunLayout,
    TrajectorySpec,
    WiringContext,
    build_schedule,
    generate_trajectory,
    load_schedule,
    replay_predictions,
    write_execution_ledger,
    write_schedule,
)
from buildarticle.longitudinal.history import TrajectoryStore, plain
from buildarticle.longitudinal.ledger import JsonlBudgetLedger

DEFAULT_RUN_DIR = Path("runs/longitudinal-pilot-v1")
EXIT_NEEDS_EXTERNAL = 3

REAL_WIRING: dict[str, str] = {
    "bank": "buildarticle.longitudinal.staple:build_bank",
    "sampler": "buildarticle.longitudinal.sampler:build_sampler",
    "corrector": "buildarticle.longitudinal.correction:build_corrector",
    "simulator.mock": "buildarticle.longitudinal.simulator:build_mock_simulator",
    "simulator.external": "buildarticle.longitudinal.simulator:build_external_simulator",
    "initial_state": "buildarticle.longitudinal.simulator:build_initial_state",
    "adapter.P": "buildarticle.longitudinal.adapters.p_adapter:build_adapter",
    "adapter.JEV": "buildarticle.longitudinal.adapters.jev_adapter:build_adapter",
    "adapter.QWEN": "buildarticle.longitudinal.adapters.qwen_adapter:build_adapter",
}
_MP = "buildarticle.longitudinal.mock_providers"
FAKE_WIRING: dict[str, str] = {
    "bank": f"{_MP}:fake_bank",
    "sampler": f"{_MP}:fake_sampler",
    "corrector": f"{_MP}:fake_corrector",
    "simulator.mock": f"{_MP}:fake_mock_simulator",
    "simulator.external": f"{_MP}:fake_external_simulator",
    "initial_state": f"{_MP}:fake_initial_state_factory",
    "adapter.P": f"{_MP}:fake_adapter_p",
    "adapter.JEV": f"{_MP}:fake_adapter_jev",
    "adapter.QWEN": f"{_MP}:fake_adapter_qwen",
}
_TID = re.compile(r"^lp1-(?P<profile>[A-Za-z0-9]+)-r(?P<replica>[1-9][0-9]*)$")


def resolve(spec: str) -> Callable[[WiringContext], Any]:
    module, sep, attr = spec.partition(":")
    if not sep or not attr:
        raise ValueError(f"wiring spec must be 'module:attribute', got {spec!r}")
    try:
        mod = importlib.import_module(module)
    except ImportError as exc:
        raise SystemExit(f"component module not available yet: {module} ({exc})") from exc
    factory = getattr(mod, attr, None)
    if not callable(factory):
        raise SystemExit(f"component factory not found: {spec}")
    result: Callable[[WiringContext], Any] = factory
    return result


class Wiring:
    def __init__(
        self,
        table: Mapping[str, str],
        run_dir: Path,
        options: Mapping[str, Any],
        ledger: JsonlBudgetLedger,
    ) -> None:
        self.table = dict(table)
        self.run_dir = run_dir
        self.options = dict(options)
        self.ledger = ledger

    def build(self, name: str, **ctx: Any) -> Any:
        if name not in self.table:
            raise SystemExit(f"no wiring for component {name!r}")
        context = WiringContext(
            run_dir=self.run_dir, options=self.options, ledger=self.ledger, **ctx
        )
        return resolve(self.table[name])(context)


def profile_of(tid: str) -> str:
    m = _TID.match(tid)
    if not m:
        raise SystemExit(f"invalid trajectory id {tid!r} (expected lp1-<profile>-r<n>)")
    return m.group("profile")


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _kv(items: Sequence[str]) -> dict[str, str]:
    out = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep:
            raise SystemExit(f"expected KEY=VALUE, got {item!r}")
        out[key.strip()] = value.strip()
    return out


def open_ledger(run_dir: Path, budget_path: Path | None) -> JsonlBudgetLedger:
    caps: dict[str, float] = {}
    global_cap = 0.0
    if budget_path is not None:
        cfg = json.loads(budget_path.read_text("utf-8"))
        caps = {str(k): float(v) for k, v in dict(cfg.get("caps_usd", {})).items()}
        global_cap = float(cfg.get("global_cap_usd", 0.0))
    return JsonlBudgetLedger(run_dir / "ledger", caps, global_cap_usd=global_cap)


def _emit(doc: object) -> None:
    sys.stdout.write(json.dumps(plain(doc), indent=2, sort_keys=True, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------------


def cmd_schedule(args: argparse.Namespace, w: Wiring, layout: RunLayout) -> int:
    tids = _csv(args.trajectories)
    for tid in tids:
        profile_of(tid)
    bank = w.build("bank")
    sampler = w.build("sampler", bank=bank)
    plans = build_schedule(sampler, tids, seed=args.seed)
    fp = write_schedule(layout, plans, seed=args.seed)
    _emit({"schedule_sha256": fp, "trajectories": {t: len(p) for t, p in plans.items()}})
    return 0


def cmd_generate(args: argparse.Namespace, w: Wiring, layout: RunLayout) -> int:
    tid = args.trajectory
    profile = profile_of(tid)
    bank = w.build("bank")
    sampler = w.build("sampler", bank=bank)
    plans, _seed, _fp = load_schedule(layout, sampler)
    if tid not in plans:
        raise SystemExit(f"{tid} is not in the frozen schedule")
    ledger = w.ledger

    def sink(key: str, usage: UsageRecord, meta: Mapping[str, Any]) -> None:
        ledger.record_usage(key, usage, meta=meta)

    simulator = w.build(
        f"simulator.{args.simulator}", bank=bank, profile_id=profile, trajectory_id=tid
    )
    if not hasattr(simulator, "simulate") and hasattr(simulator, "write_request"):
        simulator = ExternalFileRoute(simulator, layout)  # W2 ExternalFileSimulator shape
    comps = GenerationComponents(
        bank=bank,
        simulator=simulator,
        corrector=w.build("corrector", bank=bank),
        usage_sink=sink,
    )
    spec = TrajectorySpec(
        trajectory_id=tid,
        profile_id=profile,
        n_days=len(plans[tid]),
        initial_state=w.build("initial_state", bank=bank, profile_id=profile, trajectory_id=tid),
    )
    status = generate_trajectory(
        layout, spec, plans[tid], comps, max_days=args.max_days, seal=not args.no_seal
    )
    write_execution_ledger(layout)
    _emit(status)
    return EXIT_NEEDS_EXTERNAL if status.status == "NEEDS_EXTERNAL" else 0


def _sealed_trajectories(layout: RunLayout) -> list[str]:
    if not layout.trajectories_dir.exists():
        return []
    return sorted(
        p.name
        for p in layout.trajectories_dir.iterdir()
        if p.is_dir() and (p / TrajectoryStore.SEAL).exists()
    )


def cmd_replay(args: argparse.Namespace, w: Wiring, layout: RunLayout) -> int:
    models = _csv(args.models)
    bad = [m for m in models if m not in MODEL_KEYS]
    if bad:
        raise SystemExit(f"unknown models {bad}; expected subset of {MODEL_KEYS}")
    tids = _csv(args.trajectories) if args.trajectories else _sealed_trajectories(layout)
    if not tids:
        raise SystemExit("no sealed trajectory to replay")
    adapters = [w.build(f"adapter.{m}") for m in models]
    concurrency = {k: int(v) for k, v in _kv(_csv(args.concurrency)).items()}
    config = ReplayConfig(
        concurrency=concurrency or ReplayConfig().concurrency,
        trajectory_workers=args.trajectory_workers,
        retry_failed=args.retry_failed,
    )
    summary = replay_predictions(layout, tids, adapters, config)
    write_execution_ledger(layout)
    _emit(
        {
            "mode": summary.mode,
            "trajectories": summary.trajectories,
            "counts": summary.counts,
            "n_associations": summary.n_associations,
        }
    )
    return 0


def cmd_status(args: argparse.Namespace, w: Wiring, layout: RunLayout) -> int:
    doc = write_execution_ledger(layout)
    _emit(
        {
            "execution_ledger": str(layout.execution_ledger_path),
            "trajectories": {
                t: {
                    k: v.get(k)
                    for k in (
                        "checkpoint",
                        "completed_days",
                        "n_days_planned",
                        "valid_outcomes",
                        "integrity_violations",
                    )
                }
                for t, v in doc["trajectories"].items()
            },
            "remaining_budget_usd": doc["remaining_budget_usd"],
            "n_integrity_violations": doc["n_integrity_violations"],
        }
    )
    return 1 if doc["n_integrity_violations"] else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    p.add_argument("--providers", choices=("real", "fake"), default="real")
    p.add_argument("--wire", action="append", default=[], metavar="NAME=module:attr")
    p.add_argument("--option", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--budget", type=Path, default=None)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("schedule")
    s.add_argument("--trajectories", required=True)
    s.add_argument("--seed", type=int, required=True)

    g = sub.add_parser("generate")
    g.add_argument("--trajectory", required=True)
    g.add_argument("--simulator", choices=("mock", "external"), required=True)
    g.add_argument("--max-days", type=int, default=None)
    g.add_argument("--no-seal", action="store_true")

    r = sub.add_parser("replay")
    r.add_argument("--models", default=",".join(MODEL_KEYS))
    r.add_argument("--trajectories", default="")
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--trajectory-workers", type=int, default=1)
    r.add_argument("--concurrency", default="")

    sub.add_parser("status")
    return p


COMMANDS: dict[str, Callable[[argparse.Namespace, Wiring, RunLayout], int]] = {
    "schedule": cmd_schedule,
    "generate": cmd_generate,
    "replay": cmd_replay,
    "status": cmd_status,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    table = dict(FAKE_WIRING if args.providers == "fake" else REAL_WIRING)
    table.update(_kv(args.wire))
    run_dir: Path = args.run_dir
    ledger = open_ledger(run_dir, args.budget)
    wiring = Wiring(table, run_dir, _kv(args.option), ledger)
    return COMMANDS[args.command](args, wiring, RunLayout(run_dir))


if __name__ == "__main__":
    raise SystemExit(main())
