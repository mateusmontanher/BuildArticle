"""Executable entry points: ``python -m buildarticle.data.c064.scale.cli <command>``.

verify | offline | status | authorise | prepare | ingest | resume

``prepare`` is the ONLY command that writes corpus text (to a run directory) and it refuses unless the phase gate passes.
Inference is performed by an external worker on the prepared directory; ``ingest`` validates and commits its output.
"""

import argparse
import json
import sys
from typing import Any

from buildarticle.data.c064.g31 import taxonomy_v21 as t21
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import inventory, offline, runner, verify


def _supervisor(phase: str) -> runner.Supervisor:
    store = offline.open_store()
    manifest = json.loads(
        (c.OUT / "production" / "production_manifest_preexecution.json").read_text(encoding="utf-8")
    )
    units = {u["prompt_key"]: u for u in inventory.phase_units(phase)}
    return runner.Supervisor(
        phase,
        store,
        t21.load_frozen(),
        units,
        run_root=c.OUT / "runs" / phase,
        manifest_fingerprint=manifest["production_manifest_fingerprint"],
        reserved=inventory.reserved_prompt_keys() if phase == "A1" else frozenset(),
        checkpoint_dir=c.OUT / "checkpoints",
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c064-scale")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    sub.add_parser("offline")
    sub.add_parser("status")
    a = sub.add_parser("authorise", help="record an EXPLICIT researcher confirmation for one phase")
    a.add_argument("phase", choices=["A1", "A2"])
    a.add_argument("--source", required=True, help="where the confirmation was given")
    a.add_argument("--statement", required=True, help="the researcher's confirmation, quoted")
    a.add_argument("--authorize", action="store_true")
    a.add_argument("--noncommercial", action="store_true")
    a.add_argument("--attribution", action="store_true")
    a.add_argument("--external-processing", action="store_true")
    p = sub.add_parser("prepare")
    p.add_argument("phase", choices=["A1", "A2"])
    p.add_argument("--pass-kind", choices=["primary", "monitor"], default="primary")
    p.add_argument("--batch-index", type=int, help="1-based index in the frozen batch plan")
    p.add_argument("--next", action="store_true", help="next PENDING batch of the plan")
    i = sub.add_parser("ingest")
    i.add_argument("phase", choices=["A1", "A2"])
    i.add_argument("batch_id")
    i.add_argument("--observable-model", required=True)
    i.add_argument("--usage", default="{}", help="JSON usage object reported by the harness")
    r = sub.add_parser("resume")
    r.add_argument("phase", choices=["A1", "A2"])
    args = ap.parse_args(argv)

    out: Any
    if args.cmd == "verify":
        out = verify.baseline()
    elif args.cmd == "offline":
        out = offline.prepare_offline()
    elif args.cmd == "status":
        s = offline.open_store()
        out = {"authorisation": auth.status(), "A1": s.summary("A1"), "A2": s.summary("A2")}
    elif args.cmd == "authorise":
        out = auth.record_confirmation(
            args.phase,
            authorize=args.authorize,
            noncommercial_academic_purpose=args.noncommercial,
            required_attribution_preserved=args.attribution,
            external_processing_conditions_verified=args.external_processing,
            source=args.source,
            statement=args.statement,
            recorded_at=c.utc_now(),
        )
    elif args.cmd == "prepare":
        sup = _supervisor(args.phase)
        plan_name = {
            "primary": f"{args.phase}_batch_plan.json",
            "monitor": "A2_monitor_pass2_plan.json",
        }[args.pass_kind]
        plan = json.loads((c.OUT / "plans" / plan_name).read_text(encoding="utf-8"))
        if args.next:
            fresh, retry = sup.pending(args.pass_kind)
            todo = set(fresh or retry)
            batch = next(b for b in plan if set(b["members"]) & todo)
            members = [k for k in batch["members"] if k in todo]
        else:
            members = plan[args.batch_index - 1]["members"]
        info = sup.prepare(members, pass_kind=args.pass_kind)
        out = {
            "batch_id": info["batch_id"],
            "size": info["size"],
            "task_message": info["task_message"],
        }
    elif args.cmd == "ingest":
        sup = _supervisor(args.phase)
        out = sup.ingest(
            args.batch_id, observable_model=args.observable_model, usage=json.loads(args.usage)
        )
    else:
        out = _supervisor(args.phase).resume()
    print(json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
