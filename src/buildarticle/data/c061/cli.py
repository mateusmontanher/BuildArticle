"""C0.6.1 command line (extends the C0.6 queue; no paid call is possible from here).

    python -m buildarticle.data.c061.cli equivalence
    python -m buildarticle.data.c061.cli prepare-pass2
    python -m buildarticle.data.c061.cli claim  --pass full-v2-pass2 --shard 0000
    python -m buildarticle.data.c061.cli ingest --pass full-v2-pass2 --shard 0000 --token T \
        --output <worker jsonl> --model claude-haiku-5-5 --usage subagent_tokens=N,duration_ms=M
    python -m buildarticle.data.c061.cli release --pass full-v2-pass2 --token T
    python -m buildarticle.data.c061.cli status  --pass full-v2-pass2
"""

import argparse
import json
from pathlib import Path

from buildarticle.data.c06 import protocol as p
from buildarticle.data.c06 import queue as q
from buildarticle.data.c06.cli import IDENTITY, MODEL_CONFIG, OUT, TAXONOMY, _usage
from buildarticle.data.c061 import equivalence, passes

OUT61 = OUT.parent / "m1_1_c061"
QUEUE = OUT / "c06-queue.sqlite3"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c061")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("equivalence")
    sub.add_parser("prepare-pass2")
    for name in ("claim", "ingest", "release", "status"):
        s = sub.add_parser(name)
        s.add_argument("--pass", dest="pass_id", default=passes.PASS2)
        s.add_argument("--shard")
        s.add_argument("--token")
        s.add_argument("--output")
        s.add_argument("--model")
        s.add_argument("--usage", default="")
        s.add_argument("--provenance", default="haiku_independent_review")
    a = ap.parse_args(argv)
    if a.cmd == "equivalence":
        rows, summary = equivalence.build(IDENTITY)
        print(json.dumps({**summary, **equivalence.write(rows, summary, OUT61 / "equivalence")}))
        return 0
    db = q.connect(QUEUE)
    if a.cmd == "prepare-pass2":
        print(json.dumps(passes.prepare_second_pass(db, OUT61 / "pass2-input"), indent=1))
        return 0
    taxonomy = p.load_taxonomy(TAXONOMY)
    if a.cmd == "claim":
        token, hashes = q.claim_shard(db, a.pass_id, a.shard)
        print(json.dumps({"token": token, "claimed": len(hashes)}))
    elif a.cmd == "release":
        print(json.dumps({"released": q.release_claims(db, a.pass_id, a.token)}))
    elif a.cmd == "ingest":
        report = q.ingest_shard_output(
            db,
            pass_id=a.pass_id,
            shard=a.shard,
            token=a.token,
            raw_text=Path(a.output).read_text(encoding="utf-8"),
            items=passes.shard_items(db, a.pass_id, a.shard),
            subject_ids=frozenset(taxonomy.subject_ids),
            provenance=a.provenance,
            worker_model=a.model,
            usage=_usage(a.usage) if a.usage else {},
            taxonomy_version=taxonomy.taxonomy_version,
            protocol_version=p.PROTOCOL_V2,
        )
        print(json.dumps(report, indent=1, ensure_ascii=False))
    cp = q.write_checkpoint(
        db,
        a.pass_id,
        OUT / f"checkpoint-{a.pass_id}.json",
        model_configuration=MODEL_CONFIG,
        taxonomy_version=taxonomy.taxonomy_version,
    )
    if a.cmd == "status":
        print(json.dumps(cp, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
