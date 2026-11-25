"""G5 driver.

    python -m buildarticle.data.c064.g5.run freeze              # G5.0 baseline + frozen sampling manifest
    python -m buildarticle.data.c064.g5.run prepare-review      # gate + budget, write blinded primary batches
    python -m buildarticle.data.c064.g5.run ingest-review       # validate outputs; write retry batches if needed
    python -m buildarticle.data.c064.g5.run analyze             # G5.1 metrics + G5.2..G5.6 offline analyses
"""

import json
import sys
from typing import Any

from buildarticle.data.c064.g5 import access, baseline, review, sampling
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data, load

PLAN_PATH = c.RESTRICTED / "sampling_manifest_restricted.json"
RESULTS_PATH = c.RESTRICTED / "review_results.json"


def freeze(d: Data) -> dict[str, Any]:
    base: dict[str, Any] = {
        "fingerprints": baseline.fingerprints(),
        "inventory": baseline.inventory(d),
        "partition_audit": baseline.partition_audit(d),
        "boundaries": baseline.boundary_checks(d),
        "config_fingerprint": c.config_fingerprint(),
    }
    c.write_json(c.SANITIZED / "baseline_integrity.json", base)
    plan = sampling.build_plan(d)
    if PLAN_PATH.exists():
        old = c.read_json(PLAN_PATH)
        if old["sampling_manifest_fingerprint"] != plan["sampling_manifest_fingerprint"]:
            raise RuntimeError("a different sampling manifest is already frozen; refusing to replace it")
    else:
        plan["frozen_at"] = c.utc_now()
        c.write_json(PLAN_PATH, plan)
    frozen = c.read_json(PLAN_PATH)
    c.write_json(c.SANITIZED / "sampling_manifest.json", sampling.sanitized_plan(frozen))
    return {
        "sampling_manifest_fingerprint": frozen["sampling_manifest_fingerprint"],
        "unique_review_requests": frozen["unique_review_requests"],
        "all_match": base["inventory"]["all_match"],
        "checks": base["inventory"]["checks"],
    }


def _texts(plan: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for phase in ("A1", "A2"):
        keys = {r["prompt_key"] for r in plan["review_requests"].values() if r["phase"] == phase}
        t = access.prompt_texts(phase, keys)
        out |= {f"{phase}:{k}": t[k] for k in keys}
    return out


def prepare_review(d: Data) -> list[str]:
    plan = c.read_json(PLAN_PATH)
    texts = _texts(plan)
    done = {r["request"] for r in review.ledger_rows() if r["kind"] == "primary"}
    made: list[str] = []
    size = c.CONFIG["review_batch_size"]
    for phase in ("A1", "A2"):
        reqs = sorted(
            (rq for rq, r in plan["review_requests"].items() if r["phase"] == phase and rq not in done),
            key=lambda rq: sampling.rank("review-batch", rq),
        )
        for i in range(0, len(reqs), size):
            members = reqs[i : i + size]
            bid = f"g5-{phase}-pri-{c.h(*members)[:10]}"
            review.prepare_batch(
                bid, "primary", c.LANG[phase], [(rq, texts[rq]) for rq in members], d.tax.raw
            )
            made.append(bid)
    return made


def ingest_review(d: Data, make_retries: bool = True) -> dict[str, Any]:
    plan = c.read_json(PLAN_PATH)
    texts = _texts(plan)
    rows = review.ledger_rows()
    results: dict[str, Any] = c.read_json(RESULTS_PATH) if RESULTS_PATH.exists() else {}
    attempts: dict[str, list[dict[str, Any]]] = {k: v.get("attempts", []) for k, v in results.items()}
    for bid in sorted({r["batch_id"] for r in rows}):
        bdir = c.REVIEW_RUNS / bid
        if not (bdir / "output.jsonl").exists():
            continue
        if any(a["batch_id"] == bid for v in attempts.values() for a in v):
            continue
        for rq, res in review.ingest_batch(bdir, texts, d.tax.applicable).items():
            attempts.setdefault(rq, []).append(res)
    pending = sorted({r["batch_id"] for r in rows if not (c.REVIEW_RUNS / r["batch_id"] / "output.jsonl").exists()})
    final: dict[str, Any] = {}
    need_retry: list[str] = []
    for rq in plan["review_requests"]:
        ats = attempts.get(rq, [])
        ok = [a for a in ats if a["ok"]]
        final[rq] = {
            "phase": plan["review_requests"][rq]["phase"],
            "membership": plan["review_requests"][rq]["membership"],
            "attempts": ats,
            "status": "VALID" if ok else ("FAILED" if len(ats) >= 2 else ("PENDING" if not ats else "RETRY_NEEDED")),
            "record": ok[0]["record"] if ok else None,
        }
        if final[rq]["status"] == "RETRY_NEEDED":
            need_retry.append(rq)
    c.write_json(RESULTS_PATH, final)
    made: list[str] = []
    if make_retries and need_retry and not pending:
        for phase in ("A1", "A2"):
            members = [rq for rq in need_retry if final[rq]["phase"] == phase]
            if members:
                bid = f"g5-{phase}-retry-{c.h(*members)[:10]}"
                if not (c.REVIEW_RUNS / bid).exists():
                    review.prepare_batch(bid, "retry", c.LANG[phase], [(rq, texts[rq]) for rq in members], d.tax.raw)
                    made.append(bid)
    status = {s: sum(1 for v in final.values() if v["status"] == s) for s in ("VALID", "FAILED", "PENDING", "RETRY_NEEDED")}
    return {"status": status, "usage": review.usage(review.ledger_rows()), "pending_batches": pending, "retry_batches": made}


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else "freeze"
    d = load()
    if cmd == "freeze":
        out: Any = freeze(d)
    elif cmd == "prepare-review":
        out = prepare_review(d)
    elif cmd == "ingest-review":
        out = ingest_review(d)
    elif cmd == "analyze":
        from buildarticle.data.c064.g5 import analyze

        out = analyze.run(d)
    else:
        raise SystemExit(f"unknown command {cmd}")
    print(json.dumps(out, indent=1, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
