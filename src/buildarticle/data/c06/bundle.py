"""Self-contained, verifiable C0.6 review bundle (ZIP + manifest with SHA-256 per member)."""

import csv
import hashlib
import io
import json
import sqlite3
import zipfile
from typing import Any

from buildarticle.data.c06.cli import INSTRUCTIONS, OUT, ROOT

REPORTS = ROOT / "data/reports"
ZIP_PATH = REPORTS / "m1_1_c06_REVIEW_BUNDLE.zip"
V2_INSTRUCTIONS = ROOT / "configs/c06/worker-instructions-v2.md"
PASSES = (
    ("v1", "pilot-primary"),
    ("v1_review", "pilot-review"),
    ("v2", "pilot-v2"),
    ("v2_retest", "pilot-v2-retest"),
)
README = """# C0.6 review bundle (Haiku direct labeling) — READ FIRST

Protocol `c0.6-haiku-direct-v1/v2`, taxonomy `pedagogical-hierarchical-c0.5.2-v1` (unchanged,
provisional, not human-validated). **No human gold exists.** Nothing in this bundle is a precision,
recall or F1 against truth; V3/V4 are cached model outputs, not references of correctness.

1. `blind_human_review.csv` — 65 pilot items with NO labels (annotate this BEFORE opening anything
   else; columns to fill are empty).
2. `report.md` and `budget_report.md` — results, limitations, quota, resume instructions.
3. `pilot_item_all_passes.csv` — per item: text, Haiku v1 / v1 review / v2 / v2 retest tags, V3, V4.
4. `pilot-analysis.json` — every number in the report, produced by `python -m
   buildarticle.data.c06.analysis`.
5. `queue_results.jsonl`, `queue_batches.jsonl`, `raw_outputs/` — raw worker outputs with hashes.
6. `worker-instructions-v1.md`, `worker-instructions-v2.md`, `taxonomy-worker-view.md` — the exact
   frozen text the workers saw. `manifest.json` lists SHA-256 for every member.
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _queue_dump(db: sqlite3.Connection) -> tuple[bytes, bytes]:
    res = io.StringIO()
    for r in db.execute("SELECT * FROM results ORDER BY pass_id, item_hash"):
        d = dict(r)
        d["record"] = json.loads(d.pop("record_json"))
        res.write(json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n")
    bat = io.StringIO()
    for r in db.execute("SELECT * FROM batches ORDER BY pass_id, shard, attempt"):
        d = dict(r)
        d["usage"] = json.loads(d.pop("usage_json"))
        bat.write(json.dumps(d, sort_keys=True) + "\n")
    return res.getvalue().encode(), bat.getvalue().encode()


def _all_passes_csv(db: sqlite3.Connection) -> tuple[bytes, bytes]:
    man = json.loads((OUT / "pilot-manifest.json").read_text("utf-8"))
    ref = json.loads((OUT / "reference/pilot-reference-v3-v4.json").read_text("utf-8"))
    inp: dict[str, Any] = {}
    for f in (OUT / "pilot-input").glob("primary-shard-*.input.jsonl"):
        for line in f.read_text("utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                inp[o["item_id"]] = o

    def load(pid: str) -> dict[str, Any]:
        return {
            r[0]: json.loads(r[1])
            for r in db.execute(
                "SELECT item_hash, record_json FROM results WHERE pass_id=?", (pid,)
            )
        }

    runs = {name: load(pid) for name, pid in PASSES}

    def fmt(rec: dict[str, Any] | None) -> str:
        if rec is None:
            return ""
        tags = "|".join(f"{t['subject_id']}[{t['evidence_strength'][0]}]" for t in rec["all_tags"])
        return tags or rec["classification_status"]

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "item_id",
            "dataset",
            "direction",
            "prompt",
            "target_reference",
            "haiku_v1",
            "haiku_v1_review",
            "haiku_v2",
            "haiku_v2_retest",
            "jev_v3",
            "jev_v4",
        ]
    )
    for m in man["items"]:
        h, x = m["item_hash"], inp[m["item_id"]]
        r3, r4 = ref[h]["v3"], ref[h]["v4"]
        w.writerow(
            [
                m["item_id"],
                m["dataset"],
                m["language_direction"],
                x["prompt"],
                x["target_reference"]["text"],
                *(fmt(runs[n].get(h)) for n, _ in PASSES),
                "|".join(r3["subject_ids"]) or r3["status"],
                "|".join(r4["subject_ids"]) or r4["status"],
            ]
        )
    blind = io.StringIO()
    bw = csv.writer(blind)
    bw.writerow(
        [
            "item_id",
            "direction",
            "prompt",
            "target_reference",
            "annotator_subject_ids",
            "annotator_notes",
        ]
    )
    for h in sorted(runs["v2"], key=lambda k: _sha(f"blind|{k}".encode())):
        x = inp[next(m["item_id"] for m in man["items"] if m["item_hash"] == h)]
        bw.writerow(
            [
                x["item_id"],
                f"{x['source_language']}>{x['target_language']}",
                x["prompt"],
                x["target_reference"]["text"],
                "",
                "",
            ]
        )
    return out.getvalue().encode(), blind.getvalue().encode()


def build() -> dict[str, Any]:
    db = sqlite3.connect(f"file:{(OUT / 'c06-queue.sqlite3').as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    members: dict[str, bytes] = {"README_FIRST.md": README.encode()}
    members["queue_results.jsonl"], members["queue_batches.jsonl"] = _queue_dump(db)
    members["pilot_item_all_passes.csv"], members["blind_human_review.csv"] = _all_passes_csv(db)
    for r in db.execute("SELECT pass_id, shard, attempt, raw_text FROM raw_outputs ORDER BY 1,2,3"):
        members[f"raw_outputs/{r[0]}__shard-{r[1]}__attempt-{r[2]}.jsonl"] = r[3].encode()
    files = {
        "worker-instructions-v1.md": INSTRUCTIONS,
        "worker-instructions-v2.md": V2_INSTRUCTIONS,
        "taxonomy-worker-view.md": OUT / "taxonomy-worker-view.md",
        "pilot-manifest.json": OUT / "pilot-manifest.json",
        "pilot-analysis.json": OUT / "pilot-analysis.json",
        "pilot-comparison-v1-vs-v3-v4.json": OUT / "pilot-comparison.json",
        "hash-labels-first-production-batch.jsonl": OUT / "hash-labels.jsonl",
        "report.md": REPORTS / "m1_1_c06_report.md",
        "budget_report.md": REPORTS / "m1_1_c06_budget_report.md",
        "checkpoint-full-v2-pass1.json": OUT / "checkpoint-full-v2-pass1.json",
    }
    for name, path in files.items():
        members[name] = path.read_bytes()
    manifest = {
        "bundle": "m1_1_c06_REVIEW_BUNDLE",
        "protocols": ["c0.6-haiku-direct-v1", "c0.6-haiku-direct-v2"],
        "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
        "human_gold": False,
        "members": {k: {"sha256": _sha(v), "bytes": len(v)} for k, v in sorted(members.items())},
    }
    members["manifest.json"] = (json.dumps(manifest, indent=1) + "\n").encode()
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(members.items()):
            z.writestr(zipfile.ZipInfo(name, (2026, 11, 23, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return verify()


def verify() -> dict[str, Any]:
    with zipfile.ZipFile(ZIP_PATH) as z:
        manifest = json.loads(z.read("manifest.json"))
        bad = [n for n, m in manifest["members"].items() if _sha(z.read(n)) != m["sha256"]]
        names = set(z.namelist()) - {"manifest.json"}
    return {
        "zip": str(ZIP_PATH),
        "zip_sha256": _sha(ZIP_PATH.read_bytes()),
        "zip_bytes": ZIP_PATH.stat().st_size,
        "members": len(names),
        "hash_mismatches": bad,
        "undeclared_members": sorted(names - set(manifest["members"])),
    }


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
