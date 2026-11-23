"""C0.6.3 run orchestration: freeze the sample + protocols, materialise worker runs, claim and ingest.

Every inference unit is a *run* = one (stage, arm, pass, shard). A run has its own opaque directory
``runs/Rnn`` containing byte-identical copies of the frozen instructions, the rendered taxonomy and the
shard input; a worker never sees the arm name, the pass number or any other run's output.
"""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import queue as q
from buildarticle.data.c063 import protocol as pr
from buildarticle.data.c063 import sampling as sm
from buildarticle.data.c063 import taxonomy as tx
from buildarticle.data.identity.canonicalization import canonical_json

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "data/processed/m1_1_c063"
QUEUE = OUT / "c063-queue.sqlite3"
IDENTITY = ROOT / "data/processed/m1_1_c0/identity-v1.sqlite3"
C06_QUEUE = ROOT / "data/processed/m1_1_c06/c06-queue.sqlite3"
SHARD_SIZE_S2 = 40
MODEL_CONFIG = {
    "supervisor": {"model": "claude-sonnet-5-5", "effort": "high"},
    "worker": {"requested_model": "haiku", "requested_effort": "high"},
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pass_id(stage: str, arm: str, n: int) -> str:
    return f"c063-{stage}-{arm}-p{n}"


def worker_item(u: dict[str, Any]) -> dict[str, Any]:
    return {**u["item"], "item_id": u["item_id"]}


def input_text(items: list[dict[str, Any]]) -> str:
    ordered = sorted(items, key=lambda i: i["item_id"])
    return "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in ordered)


def build_sample() -> dict[str, Any]:
    """Select anchors and new keys (deterministic) and assign shards."""
    universe = sm.load_universe(C06_QUEUE)
    stability = sm.historical_stability(C06_QUEUE)
    anchors = sm.select_anchors(universe, stability)
    used = sm.used_hashes(IDENTITY, C06_QUEUE)
    excluded_keys = {u["content_key"] for u in universe if u["content_key"] in stability} | used
    new, summary = sm.select_new(universe, used, excluded_keys)
    assert len({u["content_key"] for u in anchors}) == 20
    assert len({u["content_key"] for u in new}) == 80
    assert not {u["content_key"] for u in anchors} & {u["content_key"] for u in new}
    sm.assign_shards(anchors, 20, "s1")
    sm.assign_shards(new, SHARD_SIZE_S2, "s2")
    return {"anchors": anchors, "new": new, "summary": summary}


def build_runs(sample: dict[str, Any]) -> list[dict[str, Any]]:
    stage1 = ("s1", sample["anchors"], ("B", "C"))
    stage2 = ("s2", sample["new"], ("A", "C"))
    runs: list[dict[str, Any]] = []
    n = 0
    for stage, items, arms in (stage1, stage2):
        shards = sorted({u["shard"] for u in items})
        for p in (1, 2):
            for shard in shards:
                for arm in arms:
                    n += 1
                    runs.append(
                        {
                            "run_id": f"R{n:02d}",
                            "stage": stage,
                            "arm": arm,
                            "pass": p,
                            "shard": shard,
                            "pass_id": pass_id(stage, arm, p),
                            "item_ids": sorted(u["item_id"] for u in items if u["shard"] == shard),
                        }
                    )
    return runs


def prepare(*, force: bool = False) -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    plan_path = OUT / "run-plan.json"
    if plan_path.exists() and not force:
        raise FileExistsError(
            "run-plan.json exists: the protocol/sample are frozen; use --force to rebuild"
        )
    tax_sha = tx.write()
    tax = tx.load()
    tx.write_delta(tax)
    sample = build_sample()
    runs = build_runs(sample)
    taxonomy_text = {"A": tx.render_old(), "B": tx.render_old(), "C": tx.render_presence(tax)}
    instr_bytes = {
        "A": pr.INSTRUCTIONS_OLD.read_bytes(),
        "B": pr.INSTRUCTIONS_PRESENCE.read_bytes(),
        "C": pr.INSTRUCTIONS_PRESENCE.read_bytes(),
    }
    items_by_id = {u["item_id"]: u for u in [*sample["anchors"], *sample["new"]]}
    for r in runs:
        d = OUT / "runs" / r["run_id"]
        d.mkdir(parents=True, exist_ok=True)
        inp = input_text([worker_item(items_by_id[i]) for i in r["item_ids"]])
        (d / "instructions.md").write_bytes(instr_bytes[r["arm"]])
        (d / "taxonomy.md").write_text(taxonomy_text[r["arm"]], encoding="utf-8")
        (d / "input.jsonl").write_text(inp, encoding="utf-8")
        r.update(
            {
                "protocol_version": pr.ARMS[r["arm"]]["protocol"],
                "taxonomy_version": pr.ARMS[r["arm"]]["taxonomy"],
                "instructions_sha256": sha256_bytes(instr_bytes[r["arm"]]),
                "taxonomy_view_sha256": sha256_bytes(taxonomy_text[r["arm"]].encode("utf-8")),
                "input_sha256": sha256_bytes(inp.encode("utf-8")),
                "n_items": len(r["item_ids"]),
            }
        )
    sample_json = {
        stage: [
            {
                "content_key": u["content_key"],
                "item_id": u["item_id"],
                "dataset": u["dataset"],
                "direction": sm.dir_label(sm.direction_of(u["item"])),
                "shard": u["shard"],
                "selection_reason": u.get("selection_reason", ""),
                "worker_input": worker_item(u),
                "canonical_hashes": u["hashes"],
                "stability": u.get("stability"),
                "features": sm.features(u["item"]),
            }
            for u in sorted(items, key=lambda u: u["item_id"])
        ]
        for stage, items in (("anchors", sample["anchors"]), ("new", sample["new"]))
    }
    (OUT / "sample.json").write_text(
        json.dumps({**sample_json, "summary": sample["summary"]}, ensure_ascii=False, indent=1)
        + "\n",
        encoding="utf-8",
    )
    for name, key, stage in (
        ("historical_20_manifest.csv", "anchors", "s1"),
        ("new_80_manifest.csv", "new", "s2"),
    ):
        rows = sm.manifest_rows(sample[key], stage)
        with (OUT / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    plan = {
        "experiment": "C0.6.3 presence-based linguistic labeling",
        "taxonomy_presence_sha256": tax_sha,
        "taxonomy_old_sha256": tx.file_sha256(tx.OLD_PATH),
        "instructions_presence_sha256": sha256_bytes(pr.INSTRUCTIONS_PRESENCE.read_bytes()),
        "instructions_old_sha256": sha256_bytes(pr.INSTRUCTIONS_OLD.read_bytes()),
        "model_configuration": MODEL_CONFIG,
        "sampling": {"salt": sm.SALT, "summary": sample["summary"]},
        "runs": runs,
    }
    plan["plan_fingerprint"] = sha256_bytes(canonical_json(plan).encode("utf-8"))
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    db = q.connect(QUEUE)
    for r in runs:
        items = [
            {
                "item_hash": items_by_id[i]["content_key"],
                "item_id": i,
                "dataset": items_by_id[i]["dataset"],
                "track": "-".join(sm.direction_of(items_by_id[i]["item"])),
                "shard": r["shard"],
            }
            for i in r["item_ids"]
        ]
        q.enqueue(db, r["pass_id"], items)
    db.close()
    return plan


def lf_sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes().replace(b"\r\n", b"\n"))


def write_hash_addendum() -> dict[str, Any]:
    """Raw (on-disk, Windows CRLF for text written by Python) and LF-normalised hashes of every frozen file.

    ``run-plan.json`` hashes the logical LF content; the files the workers actually read were written in
    Windows text mode (CRLF). Both are recorded so neither claim is lost.
    """
    plan = load_plan()
    out: dict[str, Any] = {"runs": {}, "files": {}}
    for r in [*plan["runs"], *_retries()]:
        d = OUT / "runs" / r["run_id"]
        out["runs"][r["run_id"]] = {
            name: {
                "raw_sha256": sha256_bytes((d / name).read_bytes()),
                "lf_sha256": lf_sha256(d / name),
            }
            for name in ("instructions.md", "taxonomy.md", "input.jsonl")
        }
    for label, path in (
        ("taxonomy_old", tx.OLD_PATH),
        ("taxonomy_presence", tx.PRESENCE_PATH),
        ("instructions_presence", pr.INSTRUCTIONS_PRESENCE),
        ("instructions_old_v2", pr.INSTRUCTIONS_OLD),
    ):
        out["files"][label] = {
            "raw_sha256": sha256_bytes(path.read_bytes()),
            "lf_sha256": lf_sha256(path),
        }
    (OUT / "plan-addendum-hashes.json").write_text(
        json.dumps(out, indent=1) + "\n", encoding="utf-8"
    )
    return out


def load_plan() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((OUT / "run-plan.json").read_text(encoding="utf-8"))
    return data


def _retries() -> list[dict[str, Any]]:
    path = OUT / "retries.json"
    if not path.exists():
        return []
    data: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _run(plan: dict[str, Any], run_id: str) -> dict[str, Any]:
    for r in [*plan["runs"], *_retries()]:
        if r["run_id"] == run_id:
            return r  # type: ignore[no-any-return]
    raise KeyError(run_id)


def prepare_retry(parent_id: str) -> dict[str, Any]:
    """One retry run (queue attempt 2) for the items of ``parent_id`` left failed_retryable.

    The retry reuses the frozen instructions, taxonomy view and original input lines of those items; it
    never shows the worker the invalid output or the error message.
    """
    plan = load_plan()
    parent = _run(plan, parent_id)
    db = q.connect(QUEUE)
    failed = {
        r["item_id"]
        for r in db.execute(
            "SELECT item_id FROM queue WHERE pass_id=? AND shard=? AND state='failed_retryable'",
            (parent["pass_id"], parent["shard"]),
        )
    }
    db.close()
    if not failed:
        raise ValueError(f"{parent_id} has no failed_retryable items")
    run_id = f"{parent_id}r1"
    if any(r["run_id"] == run_id for r in _retries()):
        raise FileExistsError(run_id)
    d = OUT / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    src = OUT / "runs" / parent_id
    for name in ("instructions.md", "taxonomy.md"):
        (d / name).write_bytes((src / name).read_bytes())
    lines = [
        ln for ln in (src / "input.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    keep = [ln for ln in lines if json.loads(ln)["item_id"] in failed]
    (d / "input.jsonl").write_text("".join(ln + "\n" for ln in keep), encoding="utf-8")
    rec = {
        **{
            k: parent[k]
            for k in (
                "stage",
                "arm",
                "pass",
                "shard",
                "pass_id",
                "protocol_version",
                "taxonomy_version",
                "instructions_sha256",
                "taxonomy_view_sha256",
            )
        },
        "run_id": run_id,
        "parent_run": parent_id,
        "attempt": 2,
        "item_ids": sorted(failed),
        "n_items": len(failed),
        "input_sha256": sha256_bytes((d / "input.jsonl").read_bytes()),
    }
    (OUT / "retries.json").write_text(
        json.dumps([*_retries(), rec], ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return rec


def _claim_path(run_id: str) -> Path:
    return OUT / "claims" / f"{run_id}.json"


def claim(run_id: str) -> dict[str, Any]:
    """Idempotent: an existing unfinished claim is reused, never doubled."""
    plan = load_plan()
    r = _run(plan, run_id)
    path = _claim_path(run_id)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
    db = q.connect(QUEUE)
    token, hashes = q.claim_shard(db, r["pass_id"], r["shard"])
    db.close()
    info = {
        "run_id": run_id,
        "pass_id": r["pass_id"],
        "shard": r["shard"],
        "token": token,
        "claimed": len(hashes),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info), encoding="utf-8")
    return info


def _usage(text: str) -> dict[str, Any]:
    if text.lstrip().startswith("{"):
        return dict(json.loads(text))
    pairs = (kv.split("=", 1) for kv in text.split(",") if "=" in kv)
    return {k.strip(): int(v) for k, v in pairs}


def ingest(run_id: str, model: str, usage: str = "") -> dict[str, Any]:
    plan = load_plan()
    r = _run(plan, run_id)
    done = OUT / "claims" / f"{run_id}.done.json"
    if done.exists():  # replay: zero inferences AND zero writes (never overwrite batch/usage rows)
        return {"run_id": run_id, "replayed": True, **json.loads(done.read_text(encoding="utf-8"))}
    claim_info = json.loads(_claim_path(run_id).read_text(encoding="utf-8"))
    raw = (OUT / "runs" / run_id / "output.jsonl").read_text(encoding="utf-8")
    sample = json.loads((OUT / "sample.json").read_text(encoding="utf-8"))
    by_id = {s["item_id"]: s for s in [*sample["anchors"], *sample["new"]]}
    items = {by_id[i]["content_key"]: by_id[i]["worker_input"] for i in r["item_ids"]}
    tax = tx.load()
    subjects = tx.subject_ids(tax)
    arm_tax = pr.ARMS[r["arm"]]["taxonomy"]
    validator = pr.validator_for_arm(r["arm"], subjects)
    db = q.connect(QUEUE)
    report = q.ingest_shard_output(
        db,
        pass_id=r["pass_id"],
        shard=r["shard"],
        token=claim_info["token"],
        raw_text=raw,
        items=items,
        subject_ids=subjects,
        provenance="haiku_primary",
        worker_model=model,
        usage=_usage(usage),
        taxonomy_version=arm_tax,
        protocol_version=r["protocol_version"],
        validator=validator,
    )
    q.write_checkpoint(
        db,
        r["pass_id"],
        OUT / f"checkpoint-{r['pass_id']}.json",
        model_configuration=MODEL_CONFIG,
        taxonomy_version=arm_tax,
    )
    db.close()
    done.write_text(
        json.dumps(
            {k: report[k] for k in ("shard", "attempt", "n_items", "valid", "invalid", "missing")}
        ),
        encoding="utf-8",
    )
    return {"run_id": run_id, **report}


def release(run_id: str) -> int:
    plan = load_plan()
    r = _run(plan, run_id)
    claim_info = json.loads(_claim_path(run_id).read_text(encoding="utf-8"))
    db = q.connect(QUEUE)
    n = q.release_claims(db, r["pass_id"], claim_info["token"])
    db.close()
    _claim_path(run_id).unlink(missing_ok=True)
    return n


def status() -> dict[str, Any]:
    db = q.connect(QUEUE)
    out = {}
    for (pid,) in db.execute("SELECT DISTINCT pass_id FROM queue ORDER BY pass_id").fetchall():
        out[pid] = q.counts(db, pid)
    db.close()
    return out
