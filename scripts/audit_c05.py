"""Independently reconcile the C0.5 exports against SLAM train and the Jev ledger."""

import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from audit_c0 import blocks, require

from buildarticle.data.slam.ids import student_id
from buildarticle.data.splits import student_ref_of


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def source_attempts(
    folder: Path, track: str, split: dict[str, dict[str, str]], trial: list[dict[str, str]]
) -> tuple[set[str], dict[str, list[tuple[float, str, int, str, int]]]]:
    counts: Counter[str] = Counter()
    raw: dict[str, list[tuple[float, str, int, str, int]]] = defaultdict(list)
    train_file = folder / f"{track}.slam.20190204.train"
    for line, block in blocks(train_file):
        idx = int(block[0].startswith("# prompt:"))
        header = dict(field.split(":", 1) for field in block[idx].removeprefix("# ").split())
        user = header["user"]
        counts[user] += 1
        if counts[user] > 120:
            raw.pop(user, None)
            continue
        token_rows = [value.split() for value in block[idx + 1 :]]
        raw[user].append(
            (
                float(header["days"]),
                header["format"],
                max(int(token[-1]) for token in token_rows),
                token_rows[0][0][:10],
                line,
            )
        )
    signatures: dict[tuple[tuple[float, str, int], ...], list[str]] = defaultdict(list)
    for user, history in raw.items():
        signature = tuple(e[:3] for e in sorted(history, key=lambda r: r[0]))
        signatures[signature].append(user)
    per_student: dict[str, list[dict[str, str]]] = defaultdict(list)
    for event in trial:
        per_student[event["student_alias"]].append(event)
    matches = {}
    people: set[str] = set()
    for alias, events in per_student.items():
        signature = tuple(
            (float(e["day_relative"]), e["exercise_type"], int(e["y_exercise"])) for e in events
        )
        candidate = signatures[signature]
        require(len(candidate) == 1, f"{alias}: raw train history not uniquely located")
        user = candidate[0]
        ref = student_ref_of(student_id(track, user))
        require(
            split[ref]["split"] == "train" and split[ref]["track"] == track,
            f"{alias}: outside frozen study train split",
        )
        people.add(split[ref]["group_key"])
        matches[alias] = sorted(raw[user], key=lambda r: r[0])
        for event, source in zip(events, matches[alias], strict=True):
            require(
                user not in event["student_alias"]
                and source[3] not in event["event_id_alias"]
                and source[3] not in event["source_exercise_id_alias"],
                "raw ID exported",
            )
    return people, matches


def audit_api(
    db: sqlite3.Connection,
    dry: dict[str, Any],
    items: dict[str, dict[str, str]],
    manifest: dict[str, Any],
    valid_subjects: set[str],
) -> None:
    planned = {e["key"]: e["item_hash"] for e in dry["entries"]}
    require(
        len(planned) == len(dry["entries"]) == manifest["canonical_items"], "duplicate planned call"
    )
    keys = set()
    billed = 0
    input_tokens = 0
    output_tokens = 0
    successful = 0
    failed = 0
    for row in db.execute("""
        SELECT u.*, c.item_hash,c.status AS label_status,c.all_tags,c.review_status,c.provenance
        FROM c05_usage u JOIN label_cache c USING (classification_key)
    """):
        key = row["classification_key"]
        require(
            key not in keys and planned[key] == row["item_hash"],
            "duplicate or out-of-scope billing",
        )
        keys.add(key)
        if row["status"] != "success":
            billed += row["reserved_nano_usd"]
            failed += row["status"] == "failed"
            continue
        successful += 1
        require(row["billed_nano_usd"] == 42 * row["input_tokens"], "bad token accounting")
        input_tokens += row["input_tokens"]
        output_tokens += row["output_tokens"]
        billed += row["billed_nano_usd"]
        answers = json.loads(row["validated_answers"])
        require(
            set(answers) == valid_subjects | {"evidence_sufficient"}, "invalid answered question"
        )
        require(all(0 <= value <= 1 for value in answers.values()), "invalid probability")
        tags = sorted(
            s for s in valid_subjects if answers[s] >= 0.7 and answers["evidence_sufficient"] >= 0.7
        )
        subject = sorted(tags, key=lambda t: (-answers[t], t))[0] if tags else ""
        item = items[row["item_hash"]]
        require(
            json.loads(item["all_tags"]) == json.loads(row["all_tags"]) == tags,
            "invalid tag mapping",
        )
        require(
            item["offline_training_subject"] == subject, "non-deterministic operational subject"
        )
        require(
            item["classification_status"]
            == row["label_status"]
            == ("classified" if tags else "abstained"),
            "invalid classification status",
        )
        require(
            row["review_status"] == "unreviewed" and row["provenance"] == f"c05_usage:{key}",
            "provisional result lacks audit",
        )
        require(
            bool(re.fullmatch(r"[a-f0-9]{64}", row["response_sha256"])), "missing response digest"
        )
    usage = manifest["usage"]
    require(len(keys) == usage["reserved_calls"], "missing usage")
    require(
        (successful, failed) == (usage["successful_calls"], usage["failed_calls"]),
        "wrong usage totals",
    )
    require(
        (input_tokens, output_tokens) == (usage["input_tokens"], usage["output_tokens"]),
        "wrong token totals",
    )
    require(0 <= billed == usage["accounted_nano_usd"] <= 10**9, "invalid budget")
    for entry, req in zip(dry["entries"], dry["requests"], strict=True):
        require(
            set(req["state"])
            == {
                "source_language",
                "target_language",
                "exercise_type",
                "prompt_normalized",
                "reference_kind",
                "reference_material_normalized",
                "task_context_normalized",
            },
            "unexpected transmitted field",
        )
        body = json.dumps(req, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        require(
            hashlib.sha256(body).hexdigest() == entry["request_sha256"], "dry-run wire mismatch"
        )


def main() -> None:
    data = Path("data")
    local = data / "processed/m1_1_c0_5"
    sample = json.loads((local / "frozen-sample.json").read_bytes())
    dry = json.loads((local / "dry-run.json").read_bytes())
    manifest = json.loads((local / "manifest.json").read_bytes())
    taxonomy = json.loads((data / "taxonomy/pedagogical-c0_5-provisional-v1.json").read_bytes())
    source_manifest = json.loads((data / "interim/slam/manifest.json").read_bytes())
    subjects = {s["subject_id"] for s in taxonomy["subjects"]}
    events = csv_rows(data / "reports/m1_1_micro_pilot_events.csv")
    items_rows = csv_rows(data / "reports/m1_1_micro_pilot_items.csv")
    items = {row["evidence_hash"]: row for row in items_rows}
    split_path = data / "manifests/split-v1.csv"
    require(
        hashlib.sha256(split_path.read_bytes()).hexdigest() == sample["split_sha256"],
        "split modified",
    )
    split = {row["student_ref"]: row for row in csv_rows(split_path)}
    require(len(items) == len(items_rows), "duplicate items in CSV")
    require(
        sum(int(x["occurrences"]) for x in items_rows) == len(events) == len(sample["events"]),
        "unreconciled occurrence count",
    )
    require(len({e["event_id_alias"] for e in events}) == len(events), "duplicated attempt")
    require(
        events
        == sorted(
            events,
            key=lambda r: (r["student_alias"], float(r["day_relative"]), int(r["sequence_index"])),
        ),
        "wrong chronology",
    )
    require("target_content" not in events[0], "invented historical target_content")
    audit_groups = {}
    people: set[str] = set()
    for track in sorted({e["track"] for e in events}):
        group, matches = source_attempts(
            Path("datasets"), track, split, [e for e in events if e["track"] == track]
        )
        require(len(group) == 5 and not people & group, "duplicate people or wrong per-track count")
        people |= group
        audit_groups.update(matches)
    aliases: Counter[str] = Counter()
    cache = data / "processed/m1_1_c0/identity-v1.sqlite3"
    db = sqlite3.connect(cache.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    for event in events:
        alias = event["student_alias"]
        _, _, _, native, line = audit_groups[alias][aliases[alias]]
        aliases[alias] += 1
        item = items[event["evidence_hash"]]
        source = source_manifest["tracks"][event["track"]]["partitions"]["train"]
        link = db.execute(
            """
            SELECT item_hash,evidence_hash FROM source_item_map
            WHERE dataset='slam' AND track=? AND partition='train'
            AND source_file=? AND source_digest=? AND line_number=? AND source_id=?
        """,
            (event["track"], source["file"], source["sha256"], line, native),
        ).fetchone()
        require(
            link is not None
            and (link["item_hash"] or "") == event["canonical_item_hash"]
            and link["evidence_hash"] == event["evidence_hash"],
            "bad historical link",
        )
        require(
            event["all_tags"] == item["all_tags"]
            and event["offline_training_subject"] == item["offline_training_subject"],
            "bad propagation",
        )
        require(
            not event["canonical_item_hash"]
            or event["canonical_item_hash"] == event["evidence_hash"],
            "canonical payload hash mismatch",
        )
    for key, item in items.items():
        require(
            hashlib.sha256(item["evidence"].encode()).hexdigest() == key, "bad evidence payload"
        )
    audit_api(db, dry, items, manifest, subjects)
    db.close()
    print(
        f"PASS: {len(people)} train students, {len(events)} raw attempts, "
        f"{len(items)} evidence groups, "
        f"{manifest['usage']['reserved_calls']} auditable Jev reservations"
    )


if __name__ == "__main__":
    main()
