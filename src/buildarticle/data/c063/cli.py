"""C0.6.3 command line.

python -m buildarticle.data.c063.cli prepare
python -m buildarticle.data.c063.cli claim --run R01
python -m buildarticle.data.c063.cli ingest --run R01 --model <id> --usage subagent_tokens=N,duration_ms=M
python -m buildarticle.data.c063.cli status
"""

import argparse
import json

from buildarticle.data.c063 import runs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c063")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("prepare")
    pp.add_argument("--force", action="store_true")
    for name in ("claim", "ingest", "release"):
        s = sub.add_parser(name)
        s.add_argument("--run", required=True)
        s.add_argument("--model", default="unverified")
        s.add_argument("--usage", default="")
    rt = sub.add_parser("retry")
    rt.add_argument("--run", required=True)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        plan = runs.prepare(force=a.force)
        print(json.dumps({k: plan[k] for k in plan if k != "runs"}, indent=1)[:2500])
        print(f"runs: {len(plan['runs'])}")
    elif a.cmd == "claim":
        print(json.dumps(runs.claim(a.run)))
    elif a.cmd == "ingest":
        print(json.dumps(runs.ingest(a.run, a.model, a.usage), indent=1, ensure_ascii=False))
    elif a.cmd == "retry":
        print(json.dumps(runs.prepare_retry(a.run), ensure_ascii=False))
    elif a.cmd == "release":
        print(json.dumps({"released": runs.release(a.run)}))
    else:
        print(json.dumps(runs.status(), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
