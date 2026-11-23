"""C0.6.2 command line.

python -m buildarticle.data.c062.cli preflight                     # offline, free
uv run --env-file .env python -m buildarticle.data.c062.cli run --approved-plan <fingerprint>
python -m buildarticle.data.c062.cli status
"""

import argparse
import json
import os
import sqlite3

from buildarticle.data.c062 import execute as ex


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c062")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("preflight")
    run = sub.add_parser("run")
    run.add_argument("--approved-plan", required=True)
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        db = ex.connect_ledger()
        print(json.dumps(ex.totals(db), indent=1))
        return 0
    pre, plan = ex.preflight()
    ex.OUT62.mkdir(parents=True, exist_ok=True)
    (ex.OUT62 / "preflight.json").write_text(
        json.dumps(pre, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    if a.cmd == "preflight":
        print(json.dumps({k: v for k, v in pre.items() if k != "cached_content_keys"}, indent=1))
        return 0
    if a.approved_plan != ex.AUTHORIZED_FINGERPRINT:
        raise ValueError("--approved-plan must equal the authorized fingerprint")
    key = os.environ.get("JEV_API_KEY", "")
    if not key or any(ch.isspace() for ch in key):
        raise ValueError("load JEV_API_KEY through uv --env-file .env")
    summary = ex.run_census(plan, pre)
    print(json.dumps({k: v for k, v in summary.items() if k != "authorization"}, indent=1))
    return 1 if summary["stopped"] else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except sqlite3.Error as error:  # surface ledger problems as a hard stop
        raise SystemExit(f"ledger error: {error}") from error
