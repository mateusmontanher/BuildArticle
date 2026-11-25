"""Independent QA verifier for the C0.6.4 G5.1-R targeted annotation remediation (Agent E).

Standard-library only; imports no ``buildarticle`` module and re-derives every result from the
data contracts. Console output and the JSON report carry only counts, booleans, check names,
whole-file/manifest fingerprints and opaque candidate/control/correction identifiers.

Run: ``python -m buildarticle.data.c064.g51r.verify`` (exit 0 on PASS, 1 on FAIL).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

SCHEMA = "c064-g51r-independent-qa-v1"
VERIFIER = "independent stdlib verifier (Agent E); imports no buildarticle module"
PRODUCTION_SHA256 = "4b996cbb0023aa309f8983a01620523d58fa4a924bddf7b390cf927392ec132d"
G5_BUNDLE_SHA256 = "caa25ee0b234ac8d5b421dad230f528f6a58cbf22d10a9763ebd079dec2ed94f"
D1_SUBJECT = "verb_forms.person_number_agreement"
D2_SUBJECT = "pronouns.formal_informal_address"
DEFECT_SUBJECT = {"D1": D1_SUBJECT, "D2": D2_SUBJECT}
DEFECT_PHASE = {"D1": "A2", "D2": "A1"}
PHASE_LANG = {"A1": "es", "A2": "en"}
PHASE_CORPUS = {"A1": "SLAM", "A2": "STAPLE"}
PHASE_ORDER = {"A1": 0, "A2": 1}
D1_RE = re.compile(
    r"\b(is|are|am|was|were|has|does)\b|\b(he|she|it|there|that|what|who|where|how)'s\b|'re\b|'m\b", re.IGNORECASE
)
D2_RE = re.compile(r"\b(t[uú]|tus|te|ti|contigo)\b", re.IGNORECASE)
EXPECTED_POP = {"D1": (108, 108), "D2": (26, 28)}  # (regex arm, union)
DECISIONS = frozenset(
    {"CONFIRMED_OMISSION", "CONFIRMED_INCORRECT_INCLUSION", "ALREADY_CORRECT", "INSUFFICIENT_EVIDENCE", "AMBIGUOUS"}
)
CONFIRMED = frozenset({"CONFIRMED_OMISSION", "CONFIRMED_INCORRECT_INCLUSION"})
R1_MAP = {
    "production_omission": "CONFIRMED_OMISSION",
    "taxonomy_ambiguity": "AMBIGUOUS",
    "insufficient_evidence": "INSUFFICIENT_EVIDENCE",
    "reviewer_error": "ALREADY_CORRECT",
    "evidence_consistent_false_alarm": "ALREADY_CORRECT",
}
FORBIDDEN_PATH_PARTS = ("outcomes", "slam_events_validation", "slam_events_test")
OUTPUT_NAME = "independent_qa.json"
POST_OUTPUT_NAME = "independent_qa_post_promotion.json"
HEX64 = re.compile(r"[0-9a-fA-F]{64}")
TOL = 1e-9
SLAM_SCALARS = (
    "prompts", "none_prompts", "subject_incidences", "density_mean_subjects_per_prompt", "multilabel_prompts_ge2",
    "multilabel_share", "subjects_observed", "canonical_items", "none_items", "training_events", "none_events",
    "event_density_mean_subjects_per_event", "multilabel_event_share",
)
STAPLE_SCALARS = SLAM_SCALARS[:9]

Key = tuple[str, str]


# --------------------------------------------------------------------------- primitives
def fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def is_forbidden(path: Path) -> bool:
    low = path.as_posix().lower()
    return any(part in low for part in FORBIDDEN_PATH_PARTS)


def guard(path: Path) -> Path:
    if is_forbidden(path):
        raise PermissionError("refusing to open a forbidden (outcome / held-out) path")
    return path


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with guard(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    with guard(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[Any]:
    with guard(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def ro_connect(path: Path) -> sqlite3.Connection:
    if not guard(path).is_file():
        raise FileNotFoundError("store missing")
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def subject_set(record: Any) -> frozenset[str]:
    return frozenset(str(s["subject_id"]) for s in record.get("subjects", []))


def subject_map(record: Any) -> dict[str, Any]:
    return {str(s["subject_id"]): s for s in record.get("subjects", [])}


def close(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= TOL
    return bool(a == b)


# --------------------------------------------------------------------------- stores
class Eff(NamedTuple):
    cache_key: str
    unit_fp: str | None
    text: str
    record: Any
    cache_fp: str


class Revision(NamedTuple):
    revision_id: str
    prompt_key: str
    phase: str
    revision_no: int
    previous_record: str
    previous_fingerprint: str
    new_record: str
    new_fingerprint: str
    original_subjects: str
    corrected_subjects: str
    reason: str
    review_provenance: str
    created_at: str


class Store:
    def __init__(self, path: Path) -> None:
        conn = ro_connect(path)
        try:
            self.phases = sorted(str(r[0]) for r in conn.execute("SELECT DISTINCT phase FROM units"))
            self.status_counts = sorted(
                tuple(r) for r in conn.execute(
                    "SELECT phase, pass_kind, status, COUNT(*) FROM units GROUP BY phase, pass_kind, status"
                )
            )
            self.primary_validated_units = int(conn.execute(
                "SELECT COUNT(*) FROM units WHERE pass_kind='primary' AND status='VALIDATED'"
            ).fetchone()[0])
            rows = conn.execute(
                "SELECT u.phase, u.prompt_key, u.cache_key, u.output_fingerprint, c.record, c.output_fingerprint "
                "FROM units u JOIN cache c ON c.cache_key = u.cache_key "
                "WHERE u.pass_kind='primary' AND u.status='VALIDATED'"
            ).fetchall()
            self.revisions = [
                Revision(*r) for r in conn.execute(
                    "SELECT revision_id, prompt_key, phase, revision_no, previous_record, previous_fingerprint, "
                    "new_record, new_fingerprint, original_subjects, corrected_subjects, reason, review_provenance, "
                    "created_at FROM record_revisions ORDER BY revision_id"
                )
            ]
        finally:
            conn.close()
        self.joined_rows = len(rows)
        self.effective: dict[Key, Eff] = {}
        self.duplicate_keys = 0
        for phase, key, cache_key, unit_fp, text, cache_fp in rows:
            k = (str(phase), str(key))
            if k in self.effective:
                self.duplicate_keys += 1
            self.effective[k] = Eff(str(cache_key), unit_fp, str(text), json.loads(text), str(cache_fp))

    def subjects(self) -> dict[Key, frozenset[str]]:
        return {k: subject_set(e.record) for k, e in self.effective.items()}


# --------------------------------------------------------------------------- QA bookkeeping
class QA:
    def __init__(self) -> None:
        self.checks: dict[str, bool] = {}
        self.details: dict[str, dict[str, int]] = {}
        self.counts: dict[str, Any] = {}
        self.token_of: dict[Key, str] = {}

    def tok(self, key: Key) -> str:
        return self.token_of.get(key, f"{key[0]}:non-candidate-prompt")

    def check(self, name: str, bad: Iterable[str]) -> bool:
        bad_list = [str(b) for b in bad]
        ok = not bad_list
        self.checks[name] = self.checks.get(name, True) and ok
        if bad_list:
            merged = Counter(self.details.get(name, {}))
            merged.update(bad_list)
            self.details[name] = dict(sorted(merged.items())[:60])
        return ok

    def flag(self, name: str, condition: bool, token: str = "condition") -> bool:
        return self.check(name, [] if condition else [token])


# --------------------------------------------------------------------------- loaders
def load_inventory(path: Path) -> tuple[dict[str, str], int]:
    out: dict[str, str] = {}
    duplicates = 0
    with gzip.open(guard(path), "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        ik, it = header.index("prompt_key"), header.index("original_prompt")
        for row in reader:
            if row[ik] in out:
                duplicates += 1
            out[row[ik]] = row[it]
    return out, duplicates


class Events(NamedTuple):
    n_events: int
    not_train: int
    students: int
    items: int
    events_by_prompt: Counter[str]
    items_by_prompt: dict[str, set[str]]
    students_by_prompt: dict[str, set[str]]
    multi_prompt_items: int


def load_events(path: Path) -> Events:
    events_by_prompt: Counter[str] = Counter()
    items_by_prompt: dict[str, set[str]] = {}
    students_by_prompt: dict[str, set[str]] = {}
    hash_prompts: dict[str, set[str]] = {}
    students: set[str] = set()
    n_events = not_train = 0
    with gzip.open(guard(path), "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        i_st, i_h = header.index("student_id"), header.index("canonical_item_hash")
        i_pk, i_sp = header.index("prompt_key"), header.index("frozen_split")
        for row in reader:
            n_events += 1
            student, item, key = row[i_st], row[i_h], row[i_pk]
            if row[i_sp] != "train":
                not_train += 1
            students.add(student)
            events_by_prompt[key] += 1
            items_by_prompt.setdefault(key, set()).add(item)
            students_by_prompt.setdefault(key, set()).add(student)
            hash_prompts.setdefault(item, set()).add(key)
    multi = sum(1 for v in hash_prompts.values() if len(v) != 1)
    return Events(n_events, not_train, len(students), len(hash_prompts), events_by_prompt, items_by_prompt,
                  students_by_prompt, multi)


def load_staple_bank(path: Path) -> tuple[int, Counter[str], int]:
    per_prompt: Counter[str] = Counter()
    ids: set[str] = set()
    rows = 0
    with gzip.open(guard(path), "rt", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            obj = json.loads(line)
            rows += 1
            per_prompt[str(obj["prompt_key"])] += 1
            ids.add(str(obj["canonical_exercise_id"]))
            del obj
    return rows, per_prompt, len(ids)


# --------------------------------------------------------------------------- statistics
def corpus_stats(
    phase: str, subj: dict[Key, frozenset[str]], events: Events, staple_items: Counter[str]
) -> tuple[dict[str, float], dict[str, dict[str, int]], dict[str, int]]:
    keys = sorted(k for k in subj if k[0] == phase)
    n = {k[1]: len(subj[k]) for k in keys}
    prompts = len(keys)
    incid = sum(n.values())
    ml = sum(1 for v in n.values() if v >= 2)
    observed = set().union(*(subj[k] for k in keys)) if keys else set()
    scal: dict[str, float] = {
        "prompts": prompts,
        "none_prompts": sum(1 for v in n.values() if v == 0),
        "subject_incidences": incid,
        "density_mean_subjects_per_prompt": incid / prompts if prompts else 0.0,
        "multilabel_prompts_ge2": ml,
        "multilabel_share": ml / prompts if prompts else 0.0,
        "subjects_observed": len(observed),
    }
    per: dict[str, dict[str, int]] = {}
    if phase == "A1":
        items = {pk: len(events.items_by_prompt.get(pk, ())) for pk in n}
        evs = {pk: events.events_by_prompt.get(pk, 0) for pk in n}
        total_ev = sum(evs.values())
        scal["canonical_items"] = sum(items.values())
        scal["none_items"] = sum(items[pk] for pk, v in n.items() if v == 0)
        scal["training_events"] = total_ev
        scal["none_events"] = sum(evs[pk] for pk, v in n.items() if v == 0)
        scal["event_density_mean_subjects_per_event"] = (
            sum(evs[pk] * v for pk, v in n.items()) / total_ev if total_ev else 0.0
        )
        scal["multilabel_event_share"] = sum(evs[pk] for pk, v in n.items() if v >= 2) / total_ev if total_ev else 0.0
        for sid in sorted(observed):
            carrying = [k[1] for k in keys if sid in subj[k]]
            studs: set[str] = set()
            for pk in carrying:
                studs |= events.students_by_prompt.get(pk, set())
            per[sid] = {
                "prompts": len(carrying),
                "items": sum(items[pk] for pk in carrying),
                "events": sum(evs[pk] for pk in carrying),
                "students": len(studs),
            }
    else:
        items = {pk: staple_items.get(pk, 0) for pk in n}
        scal["canonical_items"] = sum(items.values())
        scal["none_items"] = sum(items[pk] for pk, v in n.items() if v == 0)
        for sid in sorted(observed):
            carrying = [k[1] for k in keys if sid in subj[k]]
            per[sid] = {"prompts": len(carrying), "items": sum(items[pk] for pk in carrying)}
    dist = Counter(str(v) for v in n.values())
    return scal, per, dict(sorted(dist.items(), key=lambda kv: int(kv[0])))


# --------------------------------------------------------------------------- applied-store checks
class Plan(NamedTuple):
    expected_after: dict[Key, set[str]]
    added_by_prompt: dict[Key, set[str]]
    evid_by_prompt: dict[Key, set[str]]
    corr_single: dict[Key, Any]
    corr_by_key: dict[Key, Any]


def verify_applied(
    qa: QA, prefix: str, rollback_prefix: str, store: Store, snap: Store, texts: dict[Key, str], plan: Plan
) -> list[Key]:
    """Check an applied store (dry-run copy or promoted production) against the pre-remediation snapshot."""
    st_subj, snap_subj = store.subjects(), snap.subjects()
    expected_after = plan.expected_after
    qa.flag(f"{prefix}same_prompt_keyset", set(store.effective) == set(snap.effective))
    changed = sorted(
        (k for k in snap.effective if k in store.effective
         and (store.effective[k].text != snap.effective[k].text
              or store.effective[k].cache_fp != snap.effective[k].cache_fp)),
        key=lambda k: (PHASE_ORDER[k[0]], k[1]),
    )
    qa.check(f"{prefix}changed_set_equals_corrections",
             (qa.tok(k) for k in set(changed) ^ set(expected_after)))
    bad_after: list[str] = []
    bad_preserved: list[str] = []
    bad_added_ev: list[str] = []
    bad_other_keys: list[str] = []
    for k in changed:
        if k not in expected_after:
            continue
        before, after = snap.effective[k].record, store.effective[k].record
        if st_subj[k] != frozenset(expected_after[k]) or (
            k in plan.corr_single and st_subj[k] != frozenset(plan.corr_single[k]["proposed_subjects"])
        ):
            bad_after.append(qa.tok(k))
        bmap, amap = subject_map(before), subject_map(after)
        if any(amap.get(sid) != entry for sid, entry in bmap.items() if sid in st_subj[k]):
            bad_preserved.append(qa.tok(k))
        ptext = texts[k]
        ev_texts: set[str] = set()
        for sid in plan.added_by_prompt.get(k, set()):
            evs = (amap.get(sid) or {}).get("evidence") or []
            if not evs:
                bad_added_ev.append(qa.tok(k))
            for e in evs:
                ev_texts.add(str(e["text"]))
                if (ptext[int(e["start"]):int(e["end"])] != e["text"]
                        or ptext.count(str(e["text"])) != e["occurrences_in_prompt"]):
                    bad_added_ev.append(qa.tok(k))
        if ev_texts != plan.evid_by_prompt.get(k, set()):
            bad_added_ev.append(qa.tok(k))
        strip_b = {kk: v for kk, v in before.items() if kk not in ("subjects", "revision")}
        strip_a = {kk: v for kk, v in after.items() if kk not in ("subjects", "revision")}
        rev = after.get("revision") or {}
        if strip_a != strip_b or rev.get("previous_output_fingerprint") != snap.effective[k].cache_fp or not str(
                rev.get("reason", "")).startswith("G5.1-R"):
            bad_other_keys.append(qa.tok(k))
    qa.check(f"{prefix}after_subjects_equal_proposed", bad_after)
    qa.check(f"{prefix}preexisting_subject_evidence_identical", bad_preserved)
    qa.check(f"{prefix}added_subject_evidence_valid_and_matches_manifest", bad_added_ev)
    qa.check(f"{prefix}changed_record_other_fields_preserved", bad_other_keys)
    qa.check(f"{prefix}unchanged_records_byte_identical", (
        qa.tok(k) for k in snap.effective if k not in expected_after and k in store.effective
        and (store.effective[k].text != snap.effective[k].text
             or store.effective[k].cache_fp != snap.effective[k].cache_fp
             or store.effective[k].cache_key != snap.effective[k].cache_key)
    ))
    g51r_revs = [r for r in store.revisions if r.reason.startswith("G5.1-R")]
    rev_count = Counter((r.phase, r.prompt_key) for r in g51r_revs)
    qa.check(f"{prefix}one_g51r_revision_per_corrected_prompt",
             (qa.tok(k) for k in set(rev_count) | set(expected_after) if rev_count.get(k, 0) != 1))
    bad_rev: list[str] = []
    for r in g51r_revs:
        k = (r.phase, r.prompt_key)
        prev_rec, new_rec = json.loads(r.previous_record), json.loads(r.new_record)
        x = plan.corr_by_key.get(k)
        if (x is None or k not in store.effective or k not in snap.effective
                or not (fp(prev_rec) == r.previous_fingerprint == x["baseline_record_fingerprint"])
                or not (fp(new_rec) == r.new_fingerprint == store.effective[k].cache_fp)
                or prev_rec != snap.effective[k].record or new_rec != store.effective[k].record
                or frozenset(json.loads(r.original_subjects)) != snap_subj[k]
                or frozenset(json.loads(r.corrected_subjects)) != st_subj[k]):
            bad_rev.append(qa.tok(k))
    qa.check(f"{prefix}revisions_chain_fingerprints", bad_rev)
    recon = dict(st_subj)
    recon_rec = {k: e.record for k, e in store.effective.items()}
    for r in g51r_revs:
        k = (r.phase, r.prompt_key)
        prev_rec = json.loads(r.previous_record)
        recon[k] = subject_set(prev_rec)
        recon_rec[k] = prev_rec
    qa.flag(f"{rollback_prefix}rollback_reconstruction_equals_snapshot_subjects",
            recon == snap_subj and len(recon) == 10098)
    qa.flag(f"{rollback_prefix}rollback_reconstruction_equals_snapshot_records",
            recon_rec == {k: e.record for k, e in snap.effective.items()})
    return changed


def diff_fingerprint(changed: list[Key], before: dict[Key, frozenset[str]], after: dict[Key, frozenset[str]]) -> str:
    return fp([
        {"phase": k[0], "prompt_key": k[1], "before": sorted(before[k]), "after": sorted(after[k])} for k in changed
    ])


# --------------------------------------------------------------------------- main computation
def compute(root: Path, post_promotion: bool = False) -> dict[str, Any]:
    qa = QA()
    g = root / "data/processed/m1_1_c064_g51r"
    g1 = root / "data/processed/m1_1_c064_g1"
    snap_path = g / "baseline/production_store_pre_g51r.sqlite"
    prod_path = root / "data/processed/m1_1_c064_scale/production/production_store.sqlite"
    dry_path = root / "data/processed/m1_1_c064_scale/g51r/dryrun/production_store_dryrun.sqlite"

    # ---- 1. stores ---------------------------------------------------------------------------
    if post_promotion:
        # WAL checkpoints change the file bytes without changing content: information only.
        qa.counts["production_store_file_sha256_observed"] = sha_file(prod_path)
    else:
        qa.flag("production_store_sha256_unchanged", sha_file(prod_path) == PRODUCTION_SHA256)
    snap, dry, prod = Store(snap_path), Store(dry_path), Store(prod_path)
    dry_report = load_json(g / "sanitized/dry_run_report.json")
    qa.flag("dry_run_store_sha256_matches_report", sha_file(dry_path) == dry_report.get("dry_store_sha256"))
    for name, st in (("snapshot", snap), ("dryrun", dry), ("production", prod)):
        qa.flag(f"store_{name}_phases_subset_A1_A2", set(st.phases) <= {"A1", "A2"})
        per_phase = Counter(k[0] for k in st.effective)
        qa.flag(
            f"store_{name}_effective_prompts_10098",
            per_phase == Counter({"A1": 5098, "A2": 5000}) and st.duplicate_keys == 0
            and st.joined_rows == st.primary_validated_units == len(st.effective),
        )
        qa.check(
            f"store_{name}_record_fingerprints",
            (qa.tok(k) for k, e in st.effective.items() if fp(e.record) != e.cache_fp or e.unit_fp != e.cache_fp),
        )
        bad_status = []
        for k, e in st.effective.items():
            status, subs = e.record.get("status"), e.record.get("subjects", [])
            ids = [s["subject_id"] for s in subs]
            if status not in ("classified", "none") or (status == "none") != (not subs) or len(ids) != len(set(ids)):
                bad_status.append(qa.tok(k))
        qa.check(f"store_{name}_status_subject_consistency", bad_status)
    qa.flag("units_status_counts_identical", snap.status_counts == dry.status_counts == prod.status_counts)
    pre_revs = [[r for r in st.revisions if not r.reason.startswith("G5.1-R")] for st in (snap, dry, prod)]
    qa.flag("preexisting_revision_single_and_identical",
            all(len(x) == 1 for x in pre_revs) and pre_revs[0] == pre_revs[1] == pre_revs[2])
    if post_promotion:
        qa.flag("snapshot_has_no_g51r_revisions", not any(r.reason.startswith("G5.1-R") for r in snap.revisions))
        qa.flag("production_revisions_137_of_which_136_g51r",
                len(prod.revisions) == 137 and sum(r.reason.startswith("G5.1-R") for r in prod.revisions) == 136)
    else:
        qa.flag("snapshot_and_production_have_no_g51r_revisions",
                all(r.reason.startswith("G5.1-R") is False for st in (snap, prod) for r in st.revisions))
    snap_subj, dry_subj, prod_subj = snap.subjects(), dry.subjects(), prod.subjects()

    # ---- 2/4. prompt inventory, taxonomy ------------------------------------------------------
    inv_a1, dup1 = load_inventory(g1 / "slam/slam_prompt_inventory.csv.gz")
    inv_a2, dup2 = load_inventory(g1 / "staple/staple_prompt_inventory.csv.gz")
    texts: dict[Key, str] = {("A1", k): v for k, v in inv_a1.items()}
    texts.update({("A2", k): v for k, v in inv_a2.items()})
    qa.flag("inventory_no_duplicate_keys", dup1 == 0 and dup2 == 0)
    qa.flag("inventory_covers_effective_prompts", all(k in texts for k in snap.effective))
    tax_path = root / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
    tax = load_json(tax_path)
    tax_sha = sha_file(tax_path)
    tax_subjects = [s for d in tax["domains"] for s in d["subjects"]]
    applicable = {str(s["subject_id"]): [str(x) for x in s["applicable_languages"]] for s in tax_subjects}
    qa.flag("taxonomy_38_unique_subjects", len(tax_subjects) == 38 and len(applicable) == 38)
    qa.flag("taxonomy_investigated_subjects", D1_SUBJECT in applicable and "en" in applicable[D1_SUBJECT]
            and applicable.get(D2_SUBJECT) == ["es"])
    qa.flag("store_subjects_known_and_applicable", all(
        sid in applicable and PHASE_LANG[k[0]] in applicable[sid]
        for st in (snap_subj, dry_subj) for k, ss in st.items() for sid in ss
    ))

    # ---- 3. events / STAPLE items -------------------------------------------------------------
    events = load_events(g1 / "slam/events/slam_events_train.csv.gz")
    qa.flag("slam_events_all_train", events.not_train == 0)
    qa.flag("slam_events_expected_totals",
            events.n_events == 535638 and events.students == 1815 and events.items == 9581)
    qa.flag("slam_item_hash_maps_to_one_prompt", events.multi_prompt_items == 0)
    qa.flag("slam_event_prompts_are_effective_A1",
            all(("A1", pk) in snap.effective for pk in events.events_by_prompt))
    bank_rows, staple_items, bank_ids = load_staple_bank(g1 / "staple/staple_en_pt_exercise_bank.jsonl.gz")
    a2_keys = {k[1] for k in snap.effective if k[0] == "A2"}
    qa.flag("staple_bank_5000_one_item_per_prompt",
            bank_rows == 5000 and bank_ids == 5000 and set(staple_items) == a2_keys
            and all(v == 1 for v in staple_items.values()))

    # ---- 5. candidate population --------------------------------------------------------------
    g5_raw = load_json(root / "data/processed/m1_1_c064_g5/restricted/adjudication.json")
    g5cat: dict[tuple[str, str, str], str] = {}
    bad_g5_keys = 0
    for gkey, val in g5_raw.items():
        left, sid = str(gkey).rsplit("|", 1)
        ph, pk = left.split(":", 1)
        if val.get("subject_id", sid) != sid:
            bad_g5_keys += 1
        g5cat[(ph, pk, sid)] = str(val["category"])
    qa.flag("g5_adjudication_keys_consistent", bad_g5_keys == 0)
    population: dict[str, dict[str, set[str]]] = {}
    for defect, rx in (("D1", D1_RE), ("D2", D2_RE)):
        ph, sid = DEFECT_PHASE[defect], DEFECT_SUBJECT[defect]
        lacking = [k for k in snap.effective if k[0] == ph and sid not in snap_subj[k]]
        regex_arm = {k[1] for k in lacking if rx.search(nfc(texts[k]))}
        g5_arm = {k[1] for k in lacking if g5cat.get((ph, k[1], sid)) == "production_omission"}
        population[defect] = {"regex": regex_arm, "g5": g5_arm, "all": regex_arm | g5_arm}
    qa.counts["population"] = {
        d: {"regex_arm": len(p["regex"]), "g5_arm": len(p["g5"]), "g5_arm_only": len(p["g5"] - p["regex"]),
            "union": len(p["all"])} for d, p in population.items()
    }
    qa.flag("population_expected_sizes", all(
        (len(population[d]["regex"]), len(population[d]["all"])) == EXPECTED_POP[d] for d in EXPECTED_POP
    ))
    qa.flag("population_d1_g5_arm_adds_nothing", not (population["D1"]["g5"] - population["D1"]["regex"]))

    cm = load_json(g / "restricted/candidate_manifest.json")
    qa.flag("candidate_manifest_fingerprint",
            fp({k: v for k, v in cm.items() if k not in ("manifest_fingerprint", "frozen_at")})
            == cm["manifest_fingerprint"])
    cands: list[Any] = cm["candidates"]
    controls: list[Any] = cm["controls"]
    for c in cands:
        qa.token_of[(str(c["phase"]), str(c["prompt_key"]))] = str(c["candidate_id"])
    for ct in controls:
        qa.token_of.setdefault((str(ct["phase"]), str(ct["prompt_key"])), str(ct["control_id"]))
    cand_by_id = {str(c["candidate_id"]): c for c in cands}
    qa.flag("candidate_ids_unique", len(cand_by_id) == len(cands))
    qa.flag("candidate_defect_prompt_unique", len({(c["defect"], c["prompt_key"]) for c in cands}) == len(cands))
    qa.check("candidate_population_matches_rederivation", (
        f"{d}:{'missing' if pk not in got else 'extra'}"
        for d in ("D1", "D2")
        for got in [{str(c["prompt_key"]) for c in cands if c["defect"] == d}]
        for pk in got ^ population[d]["all"]
    ))
    qa.check("candidate_fingerprints", (
        str(c["candidate_id"]) for c in cands
        if fp({k: v for k, v in c.items() if k != "candidate_fingerprint"}) != c["candidate_fingerprint"]
    ))
    bad_fields, bad_retr, bad_g5, bad_markers = [], [], [], []
    for c in cands:
        cid, d, ph, pk = str(c["candidate_id"]), str(c["defect"]), str(c["phase"]), str(c["prompt_key"])
        key = (ph, pk)
        sid = DEFECT_SUBJECT.get(d, "")
        if (d not in DEFECT_PHASE or ph != DEFECT_PHASE[d] or c["subject_under_investigation"] != sid
                or key not in snap.effective or c["existing_status"] != snap.effective[key].record.get("status")
                or len(c["existing_subjects"]) != len(set(c["existing_subjects"]))
                or frozenset(c["existing_subjects"]) != snap_subj[key] or sid in snap_subj[key]):
            bad_fields.append(cid)
            continue
        labels = list(c["retrieved_by"])
        in_g5 = pk in population[d]["g5"]
        in_rx = pk in population[d]["regex"]
        has_g5_label = "g5-adjudicated-omission" in labels
        n_rx_labels = len([x for x in labels if x != "g5-adjudicated-omission"])
        if has_g5_label != in_g5 or (n_rx_labels == 1) != in_rx or n_rx_labels > 1:
            bad_retr.append(cid)
        if c["g5"].get("g5_adjudication") != g5cat.get((ph, pk, sid)):
            bad_g5.append(cid)
        text = texts[key]
        for m in c["evidence_markers"]:
            if text[int(m["start"]):int(m["end"])] != m["text"]:
                bad_markers.append(cid)
    qa.check("candidate_fields_match_snapshot", bad_fields)
    qa.check("candidate_retrieved_by_consistent", bad_retr)
    qa.check("candidate_g5_adjudication_matches_g5", bad_g5)
    qa.check("candidate_evidence_marker_spans", bad_markers)
    cand_keys = {(str(c["phase"]), str(c["prompt_key"])) for c in cands}
    ctrl_by_id = {str(ct["control_id"]): ct for ct in controls}
    qa.flag("control_ids_unique", len(ctrl_by_id) == len(controls))
    qa.check("controls_valid", (
        str(ct["control_id"]) for ct in controls
        if ct["control_kind"] not in ("positive", "negative") or ct["defect"] not in DEFECT_PHASE
        or ct["phase"] != DEFECT_PHASE[ct["defect"]] or (ct["phase"], ct["prompt_key"]) not in snap.effective
        or ct.get("subject_under_investigation", DEFECT_SUBJECT[ct["defect"]]) != DEFECT_SUBJECT[ct["defect"]]
    ))
    qa.check("control_never_candidate", (
        str(ct["control_id"]) for ct in controls if (str(ct["phase"]), str(ct["prompt_key"])) in cand_keys
    ))
    qa.counts["controls"] = {
        d: {kind: {
            "n": sum(1 for ct in controls if ct["defect"] == d and ct["control_kind"] == kind),
            "carrying_subject_in_snapshot": sum(
                1 for ct in controls if ct["defect"] == d and ct["control_kind"] == kind
                and DEFECT_SUBJECT[d] in snap_subj.get((ct["phase"], ct["prompt_key"]), frozenset())
            ),
        } for kind in ("positive", "negative")} for d in ("D1", "D2")
    }
    qa.counts["candidates_per_defect"] = dict(sorted(Counter(str(c["defect"]) for c in cands).items()))
    qa.counts["hard_counterexamples"] = sum(1 for c in cands if c["triage"].get("hard_counterexample"))

    # ---- 6. review -----------------------------------------------------------------------------
    ceiling = load_json(g / "g51r_review_authorisation.json")["ceiling"]
    ledger = load_jsonl(g / "review_ledger.jsonl")
    kinds = Counter(str(r["kind"]) for r in ledger)
    expected_req: dict[str, tuple[str, str, str]] = {}
    for c in cands:
        if c["g5"].get("g5_adjudication") is None:
            expected_req[f"cand:{c['candidate_id']}"] = (str(c["phase"]), str(c["prompt_key"]), str(c["defect"]))
    for ct in controls:
        expected_req[f"ctrl:{ct['control_id']}"] = (str(ct["phase"]), str(ct["prompt_key"]), str(ct["defect"]))
    retries_per_req = Counter(str(r["request"]) for r in ledger if r["kind"] == "retry")
    qa.flag("review_ledger_within_ceiling",
            set(kinds) <= {"primary", "retry"} and kinds["primary"] <= int(ceiling["max_primary"])
            and kinds["retry"] <= int(ceiling["max_technical_retries"])
            and len(ledger) <= int(ceiling["absolute_ceiling"])
            and all(v <= int(ceiling.get("max_retries_per_primary", 10**9)) for v in retries_per_req.values()))
    primaries = Counter(str(r["request"]) for r in ledger if r["kind"] == "primary")
    qa.check("review_primary_once_per_request", (
        req.split(":", 1)[1] for req in set(primaries) | set(expected_req)
        if primaries.get(req, 0) != 1 or req not in expected_req
    ))
    qa.check("review_retries_target_known_requests",
             (req.split(":", 1)[1] for req in retries_per_req if req not in primaries))
    qa.check("review_ledger_defect_language", (
        str(r["request"]).split(":", 1)[1] for r in ledger
        if str(r["request"]) not in expected_req or r["defect"] != expected_req[str(r["request"])][2]
        or r["language"] != PHASE_LANG[expected_req[str(r["request"])][0]]
    ))
    results = load_json(g / "restricted/review_results.json")
    qa.check("review_results_cover_expected",
             (req.split(":", 1)[1] for req in set(results) ^ set(expected_req)))
    bad_res = []
    for req, res in results.items():
        rec = res.get("record")
        if res.get("status") not in ("VALID", "FAILED", "PENDING") or res["status"] == "VALID" and (
            not isinstance(rec, dict) or rec.get("decision") not in ("SUPPORTED", "NOT_SUPPORTED", "AMBIGUOUS")
            or not isinstance(rec.get("evidence"), list) or not all(isinstance(x, str) for x in rec["evidence"])
        ):
            bad_res.append(req.split(":", 1)[1])
    qa.check("review_results_well_formed", bad_res)
    ledger_attempts: dict[str, list[tuple[str, str]]] = {}
    for r in ledger:
        ledger_attempts.setdefault(str(r["request"]), []).append((str(r["batch_id"]), str(r["kind"])))
    qa.check("review_attempts_match_ledger", (
        req.split(":", 1)[1] for req, res in results.items()
        if sorted((str(a["batch_id"]), str(a["kind"])) for a in res.get("attempts", []))
        != sorted(ledger_attempts.get(req, []))
    ))
    qa.counts["review"] = {
        "ledger_rows": len(ledger), "primary": kinds["primary"], "retry": kinds["retry"],
        "results_by_status": dict(sorted(Counter(str(v.get("status")) for v in results.values()).items())),
        "ceiling": {k: ceiling[k] for k in ("max_primary", "max_technical_retries", "absolute_ceiling")},
    }
    ledger_by_item = {(str(r["batch_id"]), str(r["item_id"])): r for r in ledger}
    qa.flag("review_ledger_item_ids_unique", len(ledger_by_item) == len(ledger))
    run_root = g / "review_runs"
    run_dirs = sorted(p.name for p in run_root.iterdir() if p.is_dir())
    qa.flag("review_run_dirs_match_ledger_batches", set(run_dirs) == {str(r["batch_id"]) for r in ledger})
    seen_items: Counter[tuple[str, str]] = Counter()
    bad_blind, bad_text, bad_map = [], [], []
    for batch in run_dirs:
        for line in load_jsonl(run_root / batch / "input.jsonl"):
            item = (batch, str(line.get("item_id")))
            seen_items[item] += 1
            if set(line) != {"item_id", "prompt_language", "original_prompt"}:
                bad_blind.append(batch)
            lrow = ledger_by_item.get(item)
            if lrow is None or str(lrow["request"]) not in expected_req:
                bad_map.append(batch)
                continue
            req = str(lrow["request"])
            ph, pk, _ = expected_req[req]
            if line.get("prompt_language") != PHASE_LANG[ph] or nfc(str(line.get("original_prompt"))) != nfc(
                texts.get((ph, pk), "\x00missing")
            ):
                bad_text.append(req.split(":", 1)[1])
    qa.check("review_inputs_blinded_exact_keys", bad_blind)
    qa.check("review_inputs_map_to_ledger", bad_map)
    qa.check("review_inputs_text_equals_inventory", bad_text)
    qa.check("review_inputs_cover_ledger_once", (
        str(r["request"]).split(":", 1)[1] for r in ledger if seen_items[(str(r["batch_id"]), str(r["item_id"]))] != 1
    ))

    # ---- 7. adjudication -----------------------------------------------------------------------
    adj = load_json(g / "restricted/adjudication.json")
    qa.flag("adjudication_self_fingerprint",
            fp({k: v for k, v in adj.items() if k != "adjudication_fingerprint"}) == adj["adjudication_fingerprint"])
    qa.flag("adjudication_refs_candidate_manifest", adj.get("candidate_manifest_fingerprint") == cm["manifest_fingerprint"])
    calibrated: dict[str, bool] = {}
    agreement: dict[str, dict[str, int]] = {}
    bad_cal = []
    for d in ("D1", "D2"):
        my_rows: dict[str, str | None] = {}
        neg_sup = pos_not = agree = 0
        for ct in controls:
            if ct["defect"] != d:
                continue
            res = results.get(f"ctrl:{ct['control_id']}", {})
            dec = res["record"]["decision"] if res.get("status") == "VALID" and res.get("record") else None
            my_rows[str(ct["control_id"])] = dec
            if ct["control_kind"] == "negative" and dec == "SUPPORTED":
                neg_sup += 1
            if ct["control_kind"] == "positive" and dec == "NOT_SUPPORTED":
                pos_not += 1
            expect = "SUPPORTED" if ct["control_kind"] == "positive" else "NOT_SUPPORTED"
            agree += dec == expect
        calibrated[d] = neg_sup == 0 and pos_not < 2
        agreement[d] = {"controls": len(my_rows), "agreeing": agree, "negative_judged_supported": neg_sup,
                        "positive_judged_not_supported": pos_not, "calibrated": int(calibrated[d])}
        theirs = adj["calibration"][d]
        their_rows = {str(r["control_id"]): r.get("decision") for r in theirs["rows"]}
        if theirs.get("calibrated") is not calibrated[d]:
            bad_cal.append(f"{d}:calibrated")
        bad_cal.extend(cid for cid in set(my_rows) | set(their_rows) if my_rows.get(cid) != their_rows.get(cid))
    qa.check("calibration_rederived", bad_cal)
    qa.counts["control_agreement"] = agreement

    rows_by_cand: dict[str, list[Any]] = {}
    for row in adj["rows"]:
        rows_by_cand.setdefault(str(row["candidate_id"]), []).append(row)
    qa.check("adjudication_one_row_per_candidate", (
        cid for cid in set(rows_by_cand) | set(cand_by_id)
        if len(rows_by_cand.get(cid, [])) != 1 or cid not in cand_by_id
    ))
    qa.check("adjudication_decisions_in_vocabulary",
             (str(r["candidate_id"]) for r in adj["rows"] if r["decision"] not in DECISIONS))
    my_decision: dict[str, tuple[str, str, bool]] = {}
    bad_dec, bad_rule, bad_appr, bad_rowfields, bad_evid = [], [], [], [], []
    for cid, c in sorted(cand_by_id.items()):
        g5 = c["g5"]
        cat = g5.get("g5_adjudication")
        res = results.get(f"cand:{cid}")
        review_ev: list[str] | None = None
        if cat is not None:
            decision, rule = R1_MAP.get(str(cat), "AMBIGUOUS"), "R1"
        elif not res or res.get("status") != "VALID" or not res.get("record"):
            decision, rule = "INSUFFICIENT_EVIDENCE", "R2"
        else:
            rd = res["record"]["decision"]
            review_ev = list(res["record"].get("evidence", []))
            if rd == "AMBIGUOUS":
                decision, rule = "AMBIGUOUS", "R3"
            elif rd == "NOT_SUPPORTED":
                decision, rule = ("AMBIGUOUS" if g5.get("g5_reviewer_supported") is True else "ALREADY_CORRECT"), "R4"
            elif rd == "SUPPORTED":
                rule = "R5"
                if c["triage"].get("hard_counterexample") is True or (
                    g5.get("in_g5_review") is True and g5.get("g5_reviewer_supported") is False
                    and g5.get("g5_reviewer_ambiguous") is False
                ):
                    decision = "AMBIGUOUS"
                else:
                    decision = "CONFIRMED_OMISSION"
            else:
                decision, rule = "INSUFFICIENT_EVIDENCE", "R2"
        rows = rows_by_cand.get(cid, [])
        if len(rows) != 1:
            continue
        row = rows[0]
        evidence = [str(x) for x in row.get("evidence") or []]
        approved = decision in CONFIRMED and bool(evidence) and (rule != "R5" or calibrated[str(c["defect"])])
        my_decision[cid] = (decision, rule, approved)
        if row["decision"] != decision:
            bad_dec.append(cid)
        if row.get("rule") != rule:
            bad_rule.append(cid)
        if row.get("approved_for_correction") is not approved:
            bad_appr.append(cid)
        if (row.get("defect") != c["defect"] or row.get("phase", c["phase"]) != c["phase"]
                or row.get("prompt_key", c["prompt_key"]) != c["prompt_key"]
                or row.get("subject_id", DEFECT_SUBJECT[c["defect"]]) != DEFECT_SUBJECT[c["defect"]]):
            bad_rowfields.append(cid)
        if review_ev is not None and evidence != review_ev:
            bad_evid.append(cid)
    qa.check("adjudication_decision_rederived", bad_dec)
    qa.check("adjudication_rule_rederived", bad_rule)
    qa.check("adjudication_approval_rederived", bad_appr)
    qa.check("adjudication_row_fields_match_candidate", bad_rowfields)
    qa.check("adjudication_evidence_equals_review_evidence", bad_evid)
    dec_counts = {
        d: dict(sorted(Counter(v[0] for cid, v in my_decision.items() if cand_by_id[cid]["defect"] == d).items()))
        for d in ("D1", "D2")
    }
    qa.counts["decisions_per_defect"] = dec_counts
    qa.counts["rules_per_defect"] = {
        d: dict(sorted(Counter(v[1] for cid, v in my_decision.items() if cand_by_id[cid]["defect"] == d).items()))
        for d in ("D1", "D2")
    }
    qa.counts["approved_per_defect"] = {
        d: sum(1 for cid, v in my_decision.items() if v[2] and cand_by_id[cid]["defect"] == d) for d in ("D1", "D2")
    }
    bad_adj_counts = []
    for d in ("D1", "D2"):
        theirs = adj["counts"][d]
        their_dec = {k: v for k, v in theirs.get("by_decision", {}).items() if v}
        if their_dec != dec_counts[d] or theirs.get("approved_for_correction") != qa.counts["approved_per_defect"][d]:
            bad_adj_counts.append(d)
    qa.check("adjudication_counts_consistent", bad_adj_counts)

    # ---- 8. correction manifest ------------------------------------------------------------------
    co = load_json(g / "restricted/correction_manifest.json")
    corrections: list[Any] = co["corrections"]
    for corr in corrections:
        qa.token_of.setdefault((str(corr["phase"]), str(corr["prompt_key"])), str(corr["correction_id"]))
    qa.flag("correction_manifest_fingerprint",
            fp({k: v for k, v in co.items() if k != "manifest_fingerprint"}) == co["manifest_fingerprint"])
    qa.check("correction_fingerprints", (
        str(x["correction_id"]) for x in corrections
        if fp({k: v for k, v in x.items() if k != "correction_fingerprint"}) != x["correction_fingerprint"]
    ))
    qa.flag("correction_ids_unique", len({x["correction_id"] for x in corrections}) == len(corrections))
    qa.flag("correction_manifest_refs", co.get("adjudication_fingerprint") == adj["adjudication_fingerprint"]
            and co.get("candidate_manifest_fingerprint") == cm["manifest_fingerprint"]
            and co.get("taxonomy_sha256") == tax_sha and co.get("taxonomy_version") == tax.get("taxonomy_version"))
    approved_ids = {cid for cid, v in my_decision.items() if v[2]}
    corr_by_cand: dict[str, list[Any]] = {}
    for x in corrections:
        corr_by_cand.setdefault(str(x["candidate_id"]), []).append(x)
    qa.check("corrections_one_to_one_with_approved", (
        cid for cid in set(corr_by_cand) | approved_ids if len(corr_by_cand.get(cid, [])) != 1 or cid not in approved_ids
    ))
    adj_rows = {str(r["candidate_id"]): r for r in adj["rows"]}
    bad_corr: dict[str, list[str]] = {n: [] for n in (
        "correction_matches_candidate", "correction_previous_equals_snapshot", "correction_proposed_set_algebra",
        "correction_subject_known_applicable", "correction_evidence_verbatim_in_prompt",
        "correction_evidence_equals_adjudication", "correction_versions", "correction_prompt_is_A1_A2_unit")}
    triples: Counter[tuple[str, str, str]] = Counter()
    ops_per_triple: dict[tuple[str, str, str], set[str]] = {}
    for x in corrections:
        xid, ph, pk, sid = str(x["correction_id"]), str(x["phase"]), str(x["prompt_key"]), str(x["subject_id"])
        key = (ph, pk)
        triples[(ph, pk, sid)] += 1
        ops_per_triple.setdefault((ph, pk, sid), set()).add(str(x["operation"]))
        c = cand_by_id.get(str(x["candidate_id"]))
        decision = my_decision.get(str(x["candidate_id"]), ("", "", False))[0]
        want_op = "add" if decision == "CONFIRMED_OMISSION" else "remove"
        if (c is None or c["phase"] != ph or c["prompt_key"] != pk or c["subject_under_investigation"] != sid
                or c["defect"] != x.get("defect", c["defect"]) or x["operation"] != want_op):
            bad_corr["correction_matches_candidate"].append(xid)
        if key not in snap.effective or ph not in ("A1", "A2"):
            bad_corr["correction_prompt_is_A1_A2_unit"].append(xid)
            continue
        prev = [str(s) for s in x["previous_subjects"]]
        base = snap.effective[key]
        if (frozenset(prev) != snap_subj[key] or len(prev) != len(set(prev))
                or x["baseline_record_fingerprint"] != base.cache_fp
                or x.get("previous_status", base.record.get("status")) != base.record.get("status")):
            bad_corr["correction_previous_equals_snapshot"].append(xid)
        prop = [str(s) for s in x["proposed_subjects"]]
        if x["operation"] == "add":
            ok = (sid not in prev and frozenset(prop) == frozenset(prev) | {sid} and list(x["added"]) == [sid]
                  and list(x["removed"]) == [])
        elif x["operation"] == "remove":
            ok = (sid in prev and frozenset(prop) == frozenset(prev) - {sid} and list(x["removed"]) == [sid]
                  and list(x["added"]) == [])
        else:
            ok = False
        if not ok or len(prop) != len(set(prop)):
            bad_corr["correction_proposed_set_algebra"].append(xid)
        if sid not in applicable or PHASE_LANG[ph] not in applicable[sid]:
            bad_corr["correction_subject_known_applicable"].append(xid)
        evid = [str(e) for e in x.get("evidence") or []]
        ptext = nfc(texts.get(key, ""))
        if not evid or any(nfc(e) not in ptext or not e for e in evid):
            bad_corr["correction_evidence_verbatim_in_prompt"].append(xid)
        arow = adj_rows.get(str(x["candidate_id"]))
        if arow is None or [str(e) for e in arow.get("evidence") or []] != evid:
            bad_corr["correction_evidence_equals_adjudication"].append(xid)
        if (x.get("taxonomy_version") != tax.get("taxonomy_version") or x.get("protocol_version") != co.get(
                "protocol_version") or x.get("taxonomy_sha256", tax_sha) != tax_sha):
            bad_corr["correction_versions"].append(xid)
    for name, bad in bad_corr.items():
        qa.check(name, bad)
    qa.flag("correction_no_duplicate_or_conflict",
            all(v == 1 for v in triples.values()) and all(len(v) == 1 for v in ops_per_triple.values()))
    qa.counts["corrections"] = len(corrections)
    qa.counts["corrections_by_operation"] = dict(sorted(Counter(str(x["operation"]) for x in corrections).items()))

    # expected after-state per prompt
    expected_after: dict[Key, set[str]] = {}
    added_by_prompt: dict[Key, set[str]] = {}
    evid_by_prompt: dict[Key, set[str]] = {}
    for x in corrections:
        key = (str(x["phase"]), str(x["prompt_key"]))
        if key not in snap_subj:
            continue
        cur = expected_after.setdefault(key, set(snap_subj[key]))
        if x["operation"] == "add":
            cur.add(str(x["subject_id"]))
            added_by_prompt.setdefault(key, set()).add(str(x["subject_id"]))
            evid_by_prompt.setdefault(key, set()).update(str(e) for e in x.get("evidence") or [])
        else:
            cur.discard(str(x["subject_id"]))
    corr_single = {
        (str(x["phase"]), str(x["prompt_key"])): x for x in corrections
        if sum(1 for y in corrections if (y["phase"], y["prompt_key"]) == (x["phase"], x["prompt_key"])) == 1
    }

    # ---- 9. dry-run vs snapshot ------------------------------------------------------------------
    plan = Plan(expected_after, added_by_prompt, evid_by_prompt, corr_single,
                {(str(x["phase"]), str(x["prompt_key"])): x for x in corrections})
    changed = verify_applied(qa, "dryrun_", "", dry, snap, texts, plan)
    diff_fp = diff_fingerprint(changed, snap_subj, dry_subj)
    if post_promotion:
        prod_changed = verify_applied(qa, "production_", "production_", prod, snap, texts, plan)
        qa.flag("production_effective_keyset_equals_dryrun", set(prod.effective) == set(dry.effective))
        qa.check("production_records_and_fingerprints_equal_dryrun", (
            qa.tok(k) for k in set(prod.effective) | set(dry.effective)
            if k not in prod.effective or k not in dry.effective
            or prod.effective[k].text != dry.effective[k].text
            or prod.effective[k].record != dry.effective[k].record
            or prod.effective[k].cache_fp != dry.effective[k].cache_fp
            or prod.effective[k].unit_fp != dry.effective[k].unit_fp
        ))
        prod_diff_fp = diff_fingerprint(prod_changed, snap_subj, prod_subj)
        qa.flag("production_diff_fingerprint_equals_dryrun_diff",
                prod_changed == changed and prod_diff_fp == diff_fp == dry_report.get("diff_fingerprint"))
        promo = load_json(g / "sanitized/promotion_report.json")
        qa.flag("promotion_report_status_promoted", promo.get("status") == "PROMOTED")
        qa.flag("promotion_report_diff_fingerprint", promo.get("diff_fingerprint") == prod_diff_fp)
        qa.flag("promotion_report_correction_manifest_fingerprint",
                promo.get("correction_manifest_fingerprint") == co["manifest_fingerprint"])
        qa.counts["production_changed_prompts"] = len(prod_changed)
    else:
        qa.flag("production_subject_sets_equal_snapshot", prod_subj == snap_subj)
        qa.flag("production_records_equal_snapshot",
                {k: e.text for k, e in prod.effective.items()} == {k: e.text for k, e in snap.effective.items()})

    # ---- 10. dry-run report ----------------------------------------------------------------------
    diff_ok = diff_fp == dry_report.get("diff_fingerprint")
    qa.flag("dry_run_report_diff_fingerprint", diff_ok)
    qa.flag("dry_run_report_correction_manifest_fingerprint",
            dry_report.get("correction_manifest_fingerprint") == co["manifest_fingerprint"])
    added_inc = Counter(s for k in changed for s in dry_subj[k] - snap_subj[k])
    removed_inc = Counter(s for k in changed for s in snap_subj[k] - dry_subj[k])
    qa.counts["changed_prompts"] = len(changed)
    qa.counts["changed_prompts_per_phase"] = dict(sorted(Counter(k[0] for k in changed).items()))
    qa.counts["added_incidences_per_subject"] = dict(sorted(added_inc.items()))
    qa.counts["removed_incidences"] = sum(removed_inc.values())
    qa.flag("only_investigated_subjects_changed", set(added_inc) | set(removed_inc) <= {D1_SUBJECT, D2_SUBJECT})

    # ---- 11. statistics --------------------------------------------------------------------------
    stats = load_json(g / "sanitized/before_after_statistics.json")
    after_subj = prod_subj if post_promotion else dry_subj
    if post_promotion:
        stats_body = {k: v for k, v in stats.items() if k != "fingerprint"}
        qa.flag("stats_self_fingerprint", fp(stats_body) == stats.get("fingerprint"))
        # information only: does the stored value match a non-canonical (insertion-order) serialization?
        unsorted = json.dumps(stats_body, ensure_ascii=False, separators=(",", ":"))
        qa.counts["stats_fingerprint_matches_unsorted_key_serialization"] = (
            hashlib.sha256(unsorted.encode("utf-8")).hexdigest() == stats.get("fingerprint")
        )
    my_per: dict[tuple[str, str], dict[str, int]] = {}
    bad_scalar, bad_dist = [], []
    for ph in ("A1", "A2"):
        corpus = PHASE_CORPUS[ph]
        sb, pb, db = corpus_stats(ph, snap_subj, events, staple_items)
        sa, pa, da = corpus_stats(ph, after_subj, events, staple_items)
        theirs = stats["corpora"][corpus]
        for metric in (SLAM_SCALARS if ph == "A1" else STAPLE_SCALARS):
            t = theirs["scalar"].get(metric)
            if (not isinstance(t, dict) or not close(t.get("before"), sb[metric]) or not close(t.get("after"), sa[metric])
                    or not close(t.get("delta"), sa[metric] - sb[metric])):
                bad_scalar.append(f"{corpus}:{metric}")
        sd = theirs.get("size_distribution", {})
        if sd.get("before") != db or sd.get("after") != da:
            bad_dist.append(corpus)
        for sid in set(pb) | set(pa):
            zero = dict.fromkeys(("prompts", "items", "events", "students"), 0)
            b_ = {**zero, **pb.get(sid, {})}
            a_ = {**zero, **pa.get(sid, {})}
            row = {}
            for m in ("prompts", "items") + (("events", "students") if ph == "A1" else ()):
                row[f"{m}_before"], row[f"{m}_after"], row[f"{m}_delta"] = b_[m], a_[m], a_[m] - b_[m]
            my_per[(corpus, sid)] = row
    qa.check("stats_scalars_recomputed", bad_scalar)
    qa.check("stats_size_distribution_recomputed", bad_dist)
    their_per: dict[tuple[str, str], Any] = {}
    dup_rows = 0
    for row in stats["per_subject"]:
        key2 = (str(row["corpus"]), str(row["subject_id"]))
        dup_rows += key2 in their_per
        their_per[key2] = row
    bad_rows = []
    for key2 in set(their_per) | set(my_per):
        mine, theirs_row = my_per.get(key2), their_per.get(key2)
        if theirs_row is None:
            bad_rows.append(f"{key2[0]}:missing-row")
            continue
        if mine is None:
            if any(theirs_row.get(f) not in (0, None) for f in theirs_row if f not in ("corpus", "subject_id")):
                bad_rows.append(f"{key2[0]}:{key2[1]}")
            continue
        if any(theirs_row.get(f) != v for f, v in mine.items()):
            bad_rows.append(f"{key2[0]}:{key2[1]}")
    qa.check("stats_per_subject_recomputed", bad_rows)
    qa.flag("stats_per_subject_no_duplicate_rows", dup_rows == 0)
    my_changed = {k for k, r in my_per.items() if any(v for f, v in r.items() if f.endswith("_delta"))}
    their_changed = {(str(r["corpus"]), str(r["subject_id"])) for r in stats.get("changed_subjects", [])}
    qa.flag("stats_changed_subjects_recomputed", my_changed == their_changed)
    qa.counts["stats_rows"] = {"per_subject": len(stats["per_subject"]), "changed_subjects": len(their_changed)}

    # ---- 12. protected artefacts -----------------------------------------------------------------
    protected = load_json(g / "baseline/protected_before.json")
    bad_prot, skipped = [], 0
    for rel, digest in sorted(protected.items()):
        path = root / rel
        label = rel if not HEX64.search(rel) else "path-with-hex-id"
        if is_forbidden(path):
            skipped += 1
            if not path.exists():
                bad_prot.append(f"missing-forbidden:{label}")
            continue
        if not path.is_file():
            bad_prot.append(f"missing:{label}")
        elif sha_file(path) != digest:
            bad_prot.append(f"changed:{label}")
    qa.check("protected_artefacts_unchanged", bad_prot)
    qa.counts["protected"] = {"listed": len(protected), "verified_by_hash": len(protected) - skipped,
                              "forbidden_existence_only": skipped}
    qa.flag("g5_bundle_sha256",
            sha_file(root / "data/reports/m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip") == G5_BUNDLE_SHA256)

    # ---- 13. sanitization ------------------------------------------------------------------------
    restricted_keys = {str(c["prompt_key"]).lower() for c in cands} | {str(c["prompt_key"]).lower() for c in controls}
    all_keys = {k[1].lower() for k in snap.effective}
    restricted_texts = sorted({
        nfc(texts[(str(x["phase"]), str(x["prompt_key"]))]) for x in [*cands, *controls]
        if (str(x["phase"]), str(x["prompt_key"])) in texts
    })
    restricted_texts = [t for t in restricted_texts if len(t) >= 12]
    ev_strings: set[str] = set()
    for res in results.values():
        if isinstance(res.get("record"), dict):
            ev_strings.update(str(e) for e in res["record"].get("evidence") or [])
    for row in adj["rows"]:
        ev_strings.update(str(e) for e in row.get("evidence") or [])
    for x in corrections:
        ev_strings.update(str(e) for e in x.get("evidence") or [])
    long_ev = sorted(nfc(e) for e in ev_strings if len(e) >= 8)
    sens = Sensitive(restricted_keys, all_keys, restricted_texts, long_ev)
    bad_san: list[str] = []
    bad_san_any: list[str] = []
    san_dir = g / "sanitized"
    own_output = POST_OUTPUT_NAME if post_promotion else OUTPUT_NAME
    files = sorted(p for p in san_dir.rglob("*") if p.is_file() and p.name != own_output)
    for p in files:
        hits = sens.scan(haystack_of(p))
        bad_san.extend(f"{p.name}:{h}" for h in hits if h != "any_prompt_key")
        bad_san_any.extend(f"{p.name}:{h}" for h in hits if h == "any_prompt_key")
    qa.check("sanitized_no_restricted_keys_texts_or_evidence", bad_san)
    qa.check("sanitized_no_prompt_key_of_any_prompt", bad_san_any)
    qa.counts["sanitized_files_scanned"] = len(files)

    return {
        "checks": dict(sorted(qa.checks.items())),
        "failure_details": dict(sorted(qa.details.items())),
        "counts": qa.counts,
        "correction_manifest_fingerprint": co["manifest_fingerprint"],
        "candidate_manifest_fingerprint": cm["manifest_fingerprint"],
        "adjudication_fingerprint": adj["adjudication_fingerprint"],
        "dry_run_diff_fingerprint": diff_fp if diff_ok else None,
        "_sensitive": sens,
    }


# --------------------------------------------------------------------------- sanitization helpers
class Sensitive:
    def __init__(self, keys: set[str], all_keys: set[str], texts: list[str], evidence: list[str]) -> None:
        self.keys, self.all_keys, self.texts, self.evidence = keys, all_keys, texts, evidence

    def scan(self, hay: str) -> list[str]:
        hits: list[str] = []
        low = hay.lower()
        if any(k in low for k in self.keys):
            hits.append("restricted_prompt_key")
        if any(m.group(0).lower() in self.all_keys for m in HEX64.finditer(hay)):
            hits.append("any_prompt_key")
        if any(t in hay for t in self.texts):
            hits.append("prompt_text")
        if any(e in hay for e in self.evidence):
            hits.append("evidence_string")
        return hits


def haystack_of(path: Path) -> str:
    raw = guard(path).read_bytes().decode("utf-8", errors="replace")
    parts = [nfc(raw)]
    if path.suffix == ".json":
        try:
            parts.extend(nfc(s) for s in walk_strings(json.loads(raw)))
        except ValueError:
            parts.append("")
    elif path.suffix == ".csv":
        parts.extend(nfc(cell) for row in csv.reader(raw.splitlines()) for cell in row)
    return "\n".join(parts)


def walk_strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)


# --------------------------------------------------------------------------- entry point
def default_root() -> Path:
    return Path(__file__).resolve().parents[5]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Independent stdlib QA verifier for C0.6.4 G5.1-R (Agent E).")
    parser.add_argument("--root", type=Path, default=default_root())
    parser.add_argument("--post-promotion", action="store_true",
                        help=f"verify the promoted production store (writes {POST_OUTPUT_NAME})")
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    post: bool = args.post_promotion
    first = compute(root, post)
    second = compute(root, post)
    sens = first.pop("_sensitive")
    second.pop("_sensitive")
    checks: dict[str, bool] = dict(first["checks"])
    checks["determinism_two_runs_identical"] = first == second
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "verifier": VERIFIER,
        "result": "PASS",
        "checks": checks,
        "failed": [],
        "failure_details": first["failure_details"],
        "counts": first["counts"],
        "correction_manifest_fingerprint": first["correction_manifest_fingerprint"],
        "candidate_manifest_fingerprint": first["candidate_manifest_fingerprint"],
        "adjudication_fingerprint": first["adjudication_fingerprint"],
        "dry_run_diff_fingerprint": first["dry_run_diff_fingerprint"],
    }
    if post:
        report["mode"] = "post-promotion"
    checks["own_report_sanitized"] = True
    checks["own_report_sanitized"] = not sens.scan(json.dumps(report, ensure_ascii=False, sort_keys=True))
    failed = sorted(name for name, ok in checks.items() if not ok)
    report["checks"] = dict(sorted(checks.items()))
    report["failed"] = failed
    report["result"] = "FAIL" if failed else "PASS"
    out = root / "data/processed/m1_1_c064_g51r/sanitized" / (POST_OUTPUT_NAME if post else OUTPUT_NAME)
    out.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(f"result={report['result']} checks={len(checks)} failed={len(failed)}")
    for name in failed:
        print(f"FAILED {name} {json.dumps(report['failure_details'].get(name, {}), sort_keys=True)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
