"""Command line for the G2 pilot: ``python -m buildarticle.data.c064.g2.cli <command>``.

Commands: ``status``, ``ingest-reference``, ``ingest --run RUN``, ``retry --pass N``, ``analyze``.
Preparing runs and dispatching workers is done by the supervisor (see docs/m1_1_c064_g2_implementation.md).
"""

import argparse
import json
from typing import Any

from buildarticle.data.c064.g2 import analysis, audit, reference, runs


def _usage(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for part in filter(None, text.split(",")):
        k, _, v = part.partition("=")
        out[k.strip()] = int(v) if v.strip().lstrip("-").isdigit() else v.strip()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("ingest-reference")
    p.add_argument("--reviewer", required=True)
    p.add_argument("--usage", default="")
    p = sub.add_parser("ingest")
    p.add_argument("--run", required=True)
    p.add_argument("--model", required=True, help="observable (self-reported) model id")
    p.add_argument("--usage", default="", help="k=v,... e.g. total_tokens=123,duration_ms=456")
    p = sub.add_parser("retry")
    p.add_argument("--pass", dest="pass_no", type=int, required=True)
    sub.add_parser("analyze")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        ledger = runs.load_ledger()
        print(
            json.dumps(
                {
                    "runs_ingested": len(ledger),
                    "outputs_used": runs.outputs_used(),
                    "retry_outputs_used": runs.retries_used(),
                    "budget": {
                        "planned": runs.PLANNED_OUTPUTS,
                        "retry": runs.RETRY_BUDGET,
                        "total": runs.TOTAL_BUDGET,
                    },
                },
                indent=1,
            )
        )
    elif a.cmd == "ingest-reference":
        meta = reference.ingest(reviewer_identity=a.reviewer, usage=_usage(a.usage))
        audit.log_event("freeze_reference", reference_sha256=meta["reference_sha256"])
        print(json.dumps(meta, indent=1))
    elif a.cmd == "ingest":
        audit.log_event(f"ingest_{a.run}")
        print(
            json.dumps(
                runs.ingest(a.run, observable_model=a.model, usage=_usage(a.usage)), indent=1
            )
        )
    elif a.cmd == "retry":
        print(
            json.dumps(
                [
                    {k: v for k, v in r.items() if k != "item_map"}
                    for r in runs.plan_retries(a.pass_no)
                ],
                indent=1,
            )
        )
    else:
        print(json.dumps(analysis.run()["diagnostic_summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
