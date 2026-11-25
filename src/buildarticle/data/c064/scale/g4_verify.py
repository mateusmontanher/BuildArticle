"""Independent read-only verification of the G4 annotation closure (stdlib only; shares NO code with the package).

    python g4_verify.py <repo_root> <out.csv>

Opens the production SQLite store and the pre-G4 snapshot READ-ONLY, the frozen taxonomy JSON, the G1 prompt
inventories / SLAM training-events ids / STAPLE bank (no outcome file is opened, no reserved prompt text is read) and
the sanitized analysis tables. It re-derives every reconciliation invariant from those sources and writes one row per
check (metric, expected, observed, ok). Exit code 0 only when every check holds.
"""

import csv
import gzip
import hashlib
import json
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canon(obj: object) -> str:
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def lf_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def csv_rows(path: Path) -> list[dict[str, str]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main(root: Path, out: Path) -> int:
    sc = root / "data/processed/m1_1_c064_scale"
    g1 = root / "data/processed/m1_1_c064_g1"
    g4 = sc / "g4"
    tax_path = root / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
    expected_tax = "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081"
    tax = json.loads(tax_path.read_text(encoding="utf-8"))
    subjects = [s for d in tax["domains"] for s in d["subjects"]]
    all_ids = {s["subject_id"] for s in subjects}
    allowed = {
        lang: {s["subject_id"] for s in subjects if lang in s["applicable_languages"]}
        for lang in ("es", "en")
    }
    lang_of = {"A1": "es", "A2": "en"}

    # ---------------- sources (prompt text is held in memory only to verify evidence offsets)
    slam = csv_rows(g1 / "slam/slam_prompt_inventory.csv.gz")
    a1_item: dict[str, str] = {}
    a1_events: Counter[str] = Counter()
    a1_students: dict[str, set[str]] = {}
    with gzip.open(
        g1 / "slam/events/slam_events_train.csv.gz", "rt", encoding="utf-8", newline=""
    ) as fh:
        for r in csv.DictReader(fh):
            a1_item[r["canonical_item_hash"]] = r["prompt_key"]
            a1_events[r["prompt_key"]] += 1
            a1_students.setdefault(r["prompt_key"], set()).add(r["student_id"])
    a1_keys = set(a1_events)
    reserved = {r["prompt_key"] for r in slam} - a1_keys
    prompts = {
        "A1": {r["prompt_key"]: r["original_prompt"] for r in slam if r["prompt_key"] in a1_keys}
    }
    staple = csv_rows(g1 / "staple/staple_prompt_inventory.csv.gz")
    prompts["A2"] = {r["prompt_key"]: r["original_prompt"] for r in staple}
    a2_item: dict[str, str] = {}
    with gzip.open(g1 / "staple/staple_en_pt_exercise_bank.jsonl.gz", "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            a2_item[d["canonical_exercise_id"]] = d["prompt_key"]
    items = {"A1": a1_item, "A2": a2_item}

    cx = ro(sc / "production/production_store.sqlite")
    pre = ro(g4 / "production_store_pre_g4.sqlite")
    baseline = json.loads((g4 / "baseline.json").read_text(encoding="utf-8"))
    auth = json.loads((g4 / "g4_authorisation.json").read_text(encoding="utf-8"))
    phase_auth = json.loads(
        (sc / "authorisation/phase_authorisation.json").read_text(encoding="utf-8")
    )
    checks: list[tuple[str, object, object]] = []

    def add(name: str, expected: object, observed: object) -> None:
        checks.append((name, expected, observed))

    # ---------------- per-phase inventory, one current validated annotation per eligible prompt
    current: dict[str, dict[str, Any]] = {}
    for ph, n in (("A1", 5098), ("A2", 5000)):
        st = dict(
            cx.execute(
                "SELECT status, COUNT(*) FROM units WHERE phase = ? AND pass_kind = 'primary' GROUP BY status",
                (ph,),
            ).fetchall()
        )
        add(f"{ph} eligible units", n, sum(st.values()))
        add(f"{ph} VALIDATED units", n, st.get("VALIDATED", 0))
        add(
            f"{ph} QUARANTINED/PENDING/INFLIGHT units",
            0,
            sum(v for k, v in st.items() if k != "VALIDATED"),
        )
        unit_keys = {
            r[0]
            for r in cx.execute(
                "SELECT prompt_key FROM units WHERE phase = ? AND pass_kind = 'primary'", (ph,)
            )
        }
        add(f"{ph} unit keys == eligible inventory keys", True, unit_keys == set(prompts[ph]))
        recs: dict[str, Any] = {}
        for pk, rec, fp, ufp in cx.execute(
            "SELECT u.prompt_key, c.record, c.output_fingerprint, u.output_fingerprint FROM units u "
            "JOIN cache c ON c.cache_key = u.cache_key WHERE u.phase = ? AND u.pass_kind = 'primary' "
            "AND u.status = 'VALIDATED'",
            (ph,),
        ):
            r = json.loads(rec)
            recs[pk] = r
            if not (fp == ufp == sha_text(canon(r))):
                add(f"{ph} cache/unit fingerprint agreement {pk[:12]}", True, False)
        current[ph] = recs
        add(f"{ph} validated records with a cache entry", n, len(recs))
        bad_ids = sum(
            1 for r in recs.values() for s in r["subjects"] if s["subject_id"] not in all_ids
        )
        inapplicable = sum(
            1
            for r in recs.values()
            for s in r["subjects"]
            if s["subject_id"] not in allowed[lang_of[ph]]
        )
        add(f"{ph} invalid subject identifiers", 0, bad_ids)
        add(f"{ph} language-inapplicable subjects", 0, inapplicable)
        add(
            f"{ph} records carrying the frozen taxonomy hash",
            n,
            sum(1 for r in recs.values() if r.get("taxonomy_sha256") == expected_tax),
        )
        bad_spans = 0
        for pk, r in recs.items():
            p = unicodedata.normalize("NFC", prompts[ph][pk])
            for s in r["subjects"]:
                for e in s["evidence"]:
                    if p[e["start"] : e["end"]] != e["text"] or not e["text"].strip():
                        bad_spans += 1
            if r["status"] == "none" and r["subjects"]:
                bad_spans += 1
        add(f"{ph} evidence spans failing prompt[start:end]==text", 0, bad_spans)
        missing_assoc = sum(1 for pk in items[ph].values() if pk not in recs)
        add(f"{ph} canonical items without a validated annotation", 0, missing_assoc)
    cache_per_prompt = Counter(
        json.loads(i)["prompt_key"] for (i,) in cx.execute("SELECT identity FROM cache")
    )
    add(
        "duplicate production cache records (prompts with >1 entry)",
        0,
        sum(1 for v in cache_per_prompt.values() if v > 1),
    )
    add("A1 exercises covered", 9581, sum(1 for pk in a1_item.values() if pk in current["A1"]))
    add(
        "A1 training events covered",
        535638,
        sum(n for pk, n in a1_events.items() if pk in current["A1"]),
    )
    add(
        "A1 students represented",
        1815,
        len(set().union(*(a1_students[pk] for pk in current["A1"] if pk in a1_students))),
    )
    add("A2 exercises covered", 5000, sum(1 for pk in a2_item.values() if pk in current["A2"]))

    # ---------------- reserved phase B
    touched = {r[0] for r in cx.execute("SELECT prompt_key FROM units")} | {
        r[0] for r in cx.execute("SELECT prompt_key FROM g4_attempts")
    }
    add("reserved phase-B keys in ledger or G4 attempts", 0, len(touched & reserved))
    add("phase B status in authorisation record", "DEFERRED", phase_auth["phase_B"]["status"])

    # ---------------- preservation of the pre-G4 production layer
    pre_q = {
        r[0]
        for r in pre.execute(
            "SELECT prompt_key FROM units WHERE status = 'QUARANTINED' AND pass_kind = 'primary'"
        )
    }
    add("pre-G4 quarantined prompts", 16, len(pre_q))
    pre_cache = {
        json.loads(i)["prompt_key"]: fp
        for i, fp in pre.execute("SELECT identity, output_fingerprint FROM cache")
    }
    now_cache = {
        json.loads(i)["prompt_key"]: fp
        for i, fp in cx.execute("SELECT identity, output_fingerprint FROM cache")
    }
    revised = {r[0] for r in cx.execute("SELECT prompt_key FROM record_revisions")}
    changed = {k for k, fp in pre_cache.items() if now_cache.get(k) != fp}
    add("pre-G4 cache entries changed outside documented revisions", 0, len(changed - revised))
    add("pre-G4 cache entries removed", 0, len(set(pre_cache) - set(now_cache)))
    add(
        "new cache entries == recovered prompts",
        sorted(pre_q),
        sorted(set(now_cache) - set(pre_cache)),
    )
    pre_att = list(
        pre.execute(
            "SELECT attempt_id, outcome, error_type, raw_output, validated_record FROM attempts ORDER BY attempt_id"
        )
    )
    now_att = list(
        cx.execute(
            "SELECT attempt_id, outcome, error_type, raw_output, validated_record FROM attempts ORDER BY attempt_id"
        )
    )
    add("production attempt history unchanged", True, pre_att == now_att)

    # ---------------- recovery audit records
    rec_rows = list(
        cx.execute(
            "SELECT prompt_key, phase, recovery_method, source_attempt, source_raw_sha256, repaired_output, "
            "recovered_output_fingerprint FROM g4_recovery"
        )
    )
    add(
        "recovery records == pre-G4 quarantined prompts",
        sorted(pre_q),
        sorted(r[0] for r in rec_rows),
    )
    g4_units = {
        r[0]
        for r in cx.execute(
            "SELECT prompt_key FROM units WHERE validation_status LIKE '%_g4_recovered'"
        )
    }
    add(
        "units marked g4_recovered == recovery records",
        sorted(r[0] for r in rec_rows),
        sorted(g4_units),
    )
    raw_ok = 0
    for pk, _ph, method, src, src_sha, repaired, fp in rec_rows:
        if method == "deterministic_evidence_split":
            row = cx.execute(
                "SELECT raw_output FROM attempts WHERE attempt_id = ?", (src,)
            ).fetchone()
            orig = json.loads(row[0]) if row and row[0] else None
            rep = json.loads(repaired) if repaired else None
            same_subjects = (
                orig is not None
                and rep is not None
                and [s["subject_id"] for s in orig["subjects"]]
                == [s["subject_id"] for s in rep["subjects"]]
                and orig["status"] == rep["status"]
            )
            words_preserved = (
                orig is not None
                and rep is not None
                and all(
                    " ".join(e["text"] for e in rs["evidence"]).split()
                    == " ".join(e["text"] for e in os_["evidence"]).split()
                    for os_, rs in zip(orig["subjects"], rep["subjects"], strict=True)
                )
            )
            ok = bool(
                row and row[0] and sha_text(row[0]) == src_sha and same_subjects and words_preserved
            )
        else:
            row = cx.execute(
                "SELECT raw_output, outcome FROM g4_attempts WHERE g4_attempt_id = ?", (src,)
            ).fetchone()
            ok = bool(row and row[0] and row[1] == "validated" and sha_text(row[0]) == src_sha)
        raw_ok += int(ok and now_cache.get(pk) == fp)
    add(
        "recoveries with immutable source output, unchanged subjects/words (split) and matching cache",
        len(rec_rows),
        raw_ok,
    )

    # ---------------- revisions
    rev_ok = 0
    revs = list(
        cx.execute(
            "SELECT prompt_key, previous_record, previous_fingerprint, new_record, new_fingerprint FROM record_revisions"
        )
    )
    for pk, prev, prev_fp, new, new_fp in revs:
        rev_ok += int(
            sha_text(canon(json.loads(prev))) == prev_fp
            and pre_cache.get(pk) == prev_fp
            and sha_text(canon(json.loads(new))) == new_fp
            and now_cache.get(pk) == new_fp
        )
    add("versioned revisions preserving the original record", len(revs), rev_ok)
    alerts = list(cx.execute("SELECT alert_id, verdict FROM semantic_alerts"))
    add(
        "semantic alerts adjudicated",
        2,
        sum(1 for _, v in alerts if v in ("CONFIRMED_VALID", "CONFIRMED_ERROR", "INCONCLUSIVE")),
    )

    # ---------------- G4 inference budget and authorisation
    g4_used = Counter(
        (p, int(n >= 2)) for p, n in cx.execute("SELECT purpose, attempt_no FROM g4_attempts")
    )
    total = sum(g4_used.values())
    authorised = auth["extension"]["authorised_haiku_outputs"]
    add(
        "G4 Haiku outputs within the authorised plan",
        True,
        g4_used[("recovery", 0)] <= authorised["recovery_primary"]
        and g4_used[("recovery", 1)] <= authorised["recovery_retry"]
        and g4_used[("alert", 0)] <= authorised["alert_primary"]
        and g4_used[("alert", 1)] <= authorised["alert_retry"],
    )
    add("G4 Haiku outputs within absolute ceiling 36", True, total <= 36)
    g4_keys = {r[0] for r in cx.execute("SELECT prompt_key FROM g4_attempts")}
    add("G4 inference only on pre-G4 quarantined prompts", True, g4_keys <= pre_q)
    add(
        "G4 attempts per prompt <= 2",
        True,
        all(
            v <= 2
            for v in Counter(
                r[0] for r in cx.execute("SELECT prompt_key FROM g4_attempts")
            ).values()
        ),
    )
    add(
        "G4 attempts left in flight",
        0,
        cx.execute("SELECT COUNT(*) FROM g4_attempts WHERE outcome IS NULL").fetchone()[0],
    )
    pre_req = pre.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    now_req = cx.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    add("production requested outputs unchanged by G4", pre_req, now_req)

    # ---------------- frozen artefacts
    add("taxonomy file hash", expected_tax, lf_sha(tax_path))
    prot = baseline["protected_digests"]
    changed_prot = [k for k, v in prot.items() if not (root / k).exists() or lf_sha(root / k) != v]
    add("protected G1-G3.1-FC artefacts changed since the G4 baseline", 0, len(changed_prot))

    # ---------------- derived statistics reconcile with the database
    an = sc / "final/analysis"
    for ph in ("A1", "A2"):
        with (an / f"subject_frequencies_{ph}.csv").open(encoding="utf-8", newline="") as fh:
            rows = {r["subject_id"]: r for r in csv.DictReader(fh)}
        tags = {pk: {s["subject_id"] for s in r["subjects"]} for pk, r in current[ph].items()}
        per = Counter(items[ph].values())
        mism = 0
        for sid, r in rows.items():
            pks = [pk for pk, t in tags.items() if sid in t]
            mine = {"prompts": len(pks), "exercises": sum(per[pk] for pk in pks)}
            if ph == "A1":
                mine["events"] = sum(a1_events[pk] for pk in pks)
                mine["students"] = len(set().union(*(a1_students[pk] for pk in pks))) if pks else 0
            mism += int(any(int(r[k]) != v for k, v in mine.items()))
        add(f"{ph} subject-frequency rows disagreeing with the database", 0, mism)
        dens = json.loads((an / "label_density.json").read_text(encoding="utf-8"))[ph]
        add(
            f"{ph} label-count distribution",
            {str(k): v for k, v in sorted(Counter(len(t) for t in tags.values()).items())},
            {str(k): v for k, v in dens["distribution"].items()},
        )
        add(f"{ph} valid none", sum(1 for t in tags.values() if not t), dens["valid_none"])

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["check", "expected", "observed", "ok"])
        for name, exp, obs in checks:
            show_e = (
                exp
                if not isinstance(exp, list | dict)
                else f"{type(exp).__name__}[{len(exp)}] sha256={sha_text(canon(exp))[:16]}"
            )
            show_o = (
                obs
                if not isinstance(obs, list | dict)
                else f"{type(obs).__name__}[{len(obs)}] sha256={sha_text(canon(obs))[:16]}"
            )
            w.writerow([name, show_e, show_o, exp == obs])
    bad = [name for name, e, o in checks if e != o]
    print(f"{len(checks) - len(bad)}/{len(checks)} independent G4 checks hold")
    for name in bad:
        print(" FAILED:", name)
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
