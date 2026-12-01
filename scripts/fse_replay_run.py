"""FSE-2 replay driver CLI: commit | evaluate | status | export.

Paid replay runs only against an explicitly passed replay freeze (addendum) manifest and its
independently retained SHA-256; neither is hardcoded. ``commit --dry-run`` makes no provider call.
Credentials are read from the environment (or ``.env``) only for a real ``commit`` and are never
printed. See ``buildarticle.fse.replay.runner`` for the on-disk layout and fail-closed rules.

Exit codes: 0 ok; 1 some unit failed / trajectory refused; 2 preflight or integrity error;
3 stopped on a budget refusal (or dry-run projects the Jev cap as insufficient).
"""

from buildarticle.fse.replay.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
