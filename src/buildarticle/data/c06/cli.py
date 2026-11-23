"""C0.6 command line: prepare-pilot | claim | ingest | release | status.

    python -m buildarticle.data.c06.cli prepare-pilot
    python -m buildarticle.data.c06.cli claim --pass pilot-primary --shard 00
    python -m buildarticle.data.c06.cli ingest --pass pilot-primary --shard 00 --token T \
        --output data/processed/m1_1_c06/pilot-output/primary-shard-00.output.jsonl \
        --model claude-haiku-5-5 --usage-json '{"total_tokens": 0}'
"""

import argparse
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import corpus, pilot
from buildarticle.data.c06 import protocol as p
from buildarticle.data.c06 import queue as q

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "data/processed/m1_1_c06"
TAXONOMY = ROOT / "data/taxonomy/pedagogical-hierarchical-c0.5.2-v1.json"
INSTRUCTIONS = ROOT / "configs/c06/worker-instructions-v1.md"
IDENTITY = ROOT / "data/processed/m1_1_c0/identity-v1.sqlite3"
PAIRED = ROOT / "data/processed/m1_1_c053/paired-sample.json"
MODEL_CONFIG = {
    "supervisor": {"model": "claude-sonnet-5-5", "effort": "high"},
    "worker": {"requested_model": "claude-haiku-5-5", "requested_effort": "high"},
}


def _manifest_items() -> dict[str, dict[str, Any]]:
    manifest = json.loads((OUT / "pilot-manifest.json").read_text(encoding="utf-8"))
    return {m["item_hash"]: m for m in manifest["items"]}


def _worker_items(shard: str, prefix: str) -> dict[str, dict[str, Any]]:
    path = OUT / "pilot-input" / f"{prefix}-shard-{shard}.input.jsonl"
    by_id = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            by_id[obj["item_id"]] = obj
    manifest = _manifest_items()
    return {h: by_id[m["item_id"]] for h, m in manifest.items() if m["item_id"] in by_id}


def _usage(text: str) -> dict[str, Any]:
    """JSON object or ``key=value,key=value`` (shell-quoting-safe on Windows PowerShell)."""
    if text.lstrip().startswith("{"):
        return dict(json.loads(text))
    pairs = (kv.split("=", 1) for kv in text.split(",") if "=" in kv)
    return {k.strip(): int(v) for k, v in pairs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c06")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare-pilot")
    pp = sub.add_parser("prepare-pass")
    pp.add_argument("--pass", dest="pass_id", required=True)
    pp.add_argument("--prefix", required=True)
    pp.add_argument("--subset", choices=["review", "v2set"], required=True)
    pp.add_argument("--shards", type=int, required=True)
    sub.add_parser("prepare-full")
    mz = sub.add_parser("materialize")
    mz.add_argument("--shard", required=True)
    ex = sub.add_parser("export-full")
    ex.add_argument("--passes", nargs="+", required=True)
    for name in ("claim", "ingest", "release", "status"):
        s = sub.add_parser(name)
        s.add_argument("--pass", dest="pass_id", default="pilot-primary")
        s.add_argument("--shard")
        s.add_argument("--token")
        s.add_argument("--output")
        s.add_argument("--model")
        s.add_argument("--usage-json", default="{}")
        s.add_argument("--provenance", default="haiku_primary")
        s.add_argument("--prefix", default="primary")
        s.add_argument("--protocol", default=p.PROTOCOL_VERSION)
    a = ap.parse_args(argv)
    if a.cmd == "prepare-pass":
        manifest = json.loads((OUT / "pilot-manifest.json").read_text(encoding="utf-8"))
        hashes = list(manifest["review_pass"]["item_hashes"])
        if a.subset == "v2set":
            hashes = sorted(
                {*hashes, *(m["item_hash"] for m in manifest["items"] if m["dataset"] == "staple")}
            )
        print(json.dumps(pilot.build_pass(OUT, a.pass_id, a.prefix, hashes, a.shards)))
        return 0
    if a.cmd == "prepare-pilot":
        m = pilot.build_pilot(IDENTITY, PAIRED, TAXONOMY, INSTRUCTIONS, OUT)
        print(json.dumps({k: m[k] for k in m if k != "items"}, indent=1)[:3000])
        return 0
    if a.cmd == "prepare-full":
        print(json.dumps(corpus.prepare_full(IDENTITY, OUT / "c06-queue.sqlite3"), indent=1))
        return 0
    if a.cmd == "export-full":
        print(
            json.dumps(
                corpus.export_hash_labels(
                    OUT / "c06-queue.sqlite3", a.passes, OUT / "hash-labels.jsonl"
                )
            )
        )
        return 0
    db = q.connect(OUT / "c06-queue.sqlite3")
    if a.cmd == "materialize":
        print(corpus.materialize_shard(db, a.shard, OUT / "full-input"))
        return 0
    taxonomy = p.load_taxonomy(TAXONOMY)
    if a.cmd == "claim":
        token, hashes = q.claim_shard(db, a.pass_id, a.shard)
        print(json.dumps({"token": token, "claimed": len(hashes)}))
    elif a.cmd == "release":
        print(json.dumps({"released": q.release_claims(db, a.pass_id, a.token)}))
    elif a.cmd == "ingest":
        raw = Path(a.output).read_text(encoding="utf-8")
        report = q.ingest_shard_output(
            db,
            pass_id=a.pass_id,
            shard=a.shard,
            token=a.token,
            raw_text=raw,
            items=corpus.shard_items(db, a.shard)
            if a.pass_id.startswith("full")
            else _worker_items(a.shard, a.prefix),
            subject_ids=frozenset(taxonomy.subject_ids),
            provenance=a.provenance,
            worker_model=a.model,
            usage=_usage(a.usage_json),
            taxonomy_version=taxonomy.taxonomy_version,
            protocol_version=a.protocol,
        )
        print(json.dumps(report, indent=1, ensure_ascii=False))
    if a.cmd in {"claim", "ingest", "release", "status"}:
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
