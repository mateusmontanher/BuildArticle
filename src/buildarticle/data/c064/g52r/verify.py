"""G5.2-R independent QA (Agent F): read-only verifier.

Every number the G5.2-R phases report is recomputed here from the permitted raw inputs (split-v1 CSV, the
G1 training-student events file projected on metadata columns, the STAPLE bank item map, the production
annotation store opened ``mode=ro``, the frozen v2.1 taxonomy) with the standard library only. The G5
definitions (coverage, longitudinal, co-occurrence, policy) were read as a specification and are
re-implemented below; no G5 analysis module and no G5.2-R phase module is imported. The only project
imports are ``outcome_guard`` (a subject under test) and ``g52r.common`` (paths).

Outputs (``data/processed/m1_1_c064_g52r/qa`` only): ``independent_qa.json`` (every check with expected,
observed and PASS/FAIL), ``independent_qa.md``, ``quality_gates.txt``. A run with any FAIL is also kept as
``independent_qa_attemptN_FAIL.json``. Nothing else is written; the production store is hashed before and
after the run.

Run: ``.venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.verify [--skip-quality-gates]``.
"""

from __future__ import annotations

import argparse
import ast
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import traceback
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
from typing import Any, cast

from buildarticle.data.c064 import outcome_guard as og
from buildarticle.data.c064.g52r import common as paths

SCHEMA = "c064-g52r-independent-qa-v1"
ROOT: Path = paths.ROOT
G52R: Path = paths.OUT
QA_DIR: Path = G52R / "qa"
G1_EVENTS: Path = paths.G1_OUT / "slam/events/slam_events_train.csv.gz"
STAPLE_BANK: Path = paths.G1_OUT / "staple/staple_en_pt_exercise_bank.jsonl.gz"
STORE: Path = paths.STORE
TAXONOMY_DIR: Path = ROOT / "data/taxonomy/c064-shared-es-en-v2.1"
PROTOCOL: Path = ROOT / "data/manifests/c064_g52r_partition_protocol_v1.json"
POLICY: Path = ROOT / "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json"
G5_SAN: Path = paths.G5_OUT / "sanitized"
P3: Path = G52R / "phase3/sanitized"
P5: Path = G52R / "phase5/sanitized"
RES: Path = G52R / "residual"

# Frozen references. Full values come from the G5.1-R.1 manifest (a prior, committed gate) and from split-v1;
# the prefixes quoted by the QA brief are checked against them.
REF = {
    "split_csv_sha256": "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db",
    "split_json_sha256": "429e318e6055a747625ed610e6f0462554257473971223412a5bda5d1f270388",
    "protocol_fp": "82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d",
    "store_sha256": "c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303",
    "a1_record_fp": "ae0485ab0bdb2ae2a1e9068886617a1e1a422cab400baa80d4c66e184dcd073e",
    "a2_record_fp": "0fb13b65eff83958beadd3a5f0951270b8f851bb62432a70a5e57b0a0284272c",
    "a1_subject_set_fp": "a204078ca849d3ccff75edc94deb73fbc72f50c42be33807ce3df80627cd1a85",
    "a2_subject_set_fp": "69e7e47c08b1fb550f96231e3370b7517eb947e350c8fa50487edc7d4238c59a",
    "db_logical_fp": "38bc173b3b537be87708935cdd08c03d044118ced6adff39f1d615f3b4d2e928",
    "taxonomy_sha256": "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081",
    "policy_fp": "d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1",
    "draft_fp": "36b2f23707d7ee2ee77145259b6239166d2ec3aa378aae01b9a6187657805fb8",
    "g1_semantic_fp": "5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3",
}
BRIEF_PREFIXES = {
    "split_csv_sha256": ("6f86705c", "91db"),
    "split_json_sha256": ("429e318e", "0388"),
    "protocol_fp": ("82fa25f5", ""),
    "store_sha256": ("c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303", ""),
    "a1_record_fp": ("ae0485ab", ""),
    "a2_record_fp": ("0fb13b65", ""),
    "db_logical_fp": ("38bc173b", ""),
    "taxonomy_sha256": ("0f33b8ec", "5081"),
    "policy_fp": ("d4c76ae1", ""),
    "draft_fp": ("36b2f237", ""),
}
FORBIDDEN_MODULES = tuple(
    f"buildarticle.data.c064.g52r.{m}"
    for m in ("baseline", "partition", "partition_audit", "recompute", "eligibility", "stale",
              "residual_access", "outcome_audit")
) + tuple(
    f"buildarticle.data.c064.g5.{m}"
    for m in ("coverage", "longitudinal", "cooccurrence", "policy", "semantic", "analyze")
)  # fmt: skip
EVENT_COLUMNS = ("event_id", "student_id", "canonical_item_hash", "prompt_key", "original_split",
                 "frozen_split", "session_type", "days", "original_event_order", "days_tie_with_previous")  # fmt: skip
HEADER_REFUSAL_MARKERS = ("outcome", "label", "correct", "answer", "response", "y_exercise", "y_error",
                          "reference", "translation", "token_")  # fmt: skip
# G5 analysis configuration (g5/common.py CONFIG, read as specification).
EXPOSURE_THRESHOLDS = (1, 2, 3, 5, 10, 20)
ACTIVE_DAY_THRESHOLDS = (2, 3, 5)
HORIZONS = (1, 5, 10)
E_LEVELS = (1, 2, 5, 10)
D_LEVELS = (1, 2, 3, 5)
GRID = {"min_students": [25, 50, 100, 200], "min_exposures_per_student": [2, 5, 10],
        "min_active_days": [2, 3, 5], "min_staple_exercises": [10, 25, 50, 100]}  # fmt: skip
SCENARIOS: dict[str, dict[str, Any]] = {
    "A_permissive": {"min_students": 25, "min_exposures_per_student": 2, "min_active_days": 2,
                     "min_staple_exercises": 10, "blocking": set(), "concentration_gate": False},
    "B_intermediate": {"min_students": 100, "min_exposures_per_student": 5, "min_active_days": 3,
                       "min_staple_exercises": 25, "blocking": {"SEMANTIC_REVIEW_REQUIRED"},
                       "concentration_gate": False},
    "C_conservative": {"min_students": 200, "min_exposures_per_student": 10, "min_active_days": 5,
                       "min_staple_exercises": 50, "blocking": {"SEMANTIC_REVIEW_REQUIRED", "MINOR_CONCERNS"},
                       "concentration_gate": True},
}  # fmt: skip
INPUTS = ("i_carryover_g5", "ii_reassessed", "iii_retrospective_mechanical")
FIA = "pronouns.formal_informal_address"
PNA = "verb_forms.person_number_agreement"
TENSE_SAMPLE = ("tense_aspect.present_simple", "tense_aspect.past_simple", "tense_aspect.present_progressive",
                "tense_aspect.past_imperfective", "tense_aspect.present_perfect")  # fmt: skip
# Annotation vocabulary that contains an outcome-like substring but names label multiplicity / annotation
# tiers, never a student outcome (declared before the scan; every allowlisted hit is listed in the output).
ANNOTATION_VOCABULARY = ("multilabel", "label_tier", "label_density", "single_label", "co_labels")
OUTCOME_COLUMN_WORDS = ("outcome", "label", "correct", "answer")
ML_LIBRARIES = ("sklearn", "torch", "tensorflow", "xgboost", "lightgbm", "statsmodels", "jax", "keras")
ML_CALLS = ("fit", "fit_transform", "predict", "predict_proba", "partial_fit")
# Documented rule corrections / refinements (each one says when and why; never applied silently).
RULE_CORRECTIONS: list[dict[str, str]] = [
    {
        "check": "R.09",
        "when": "before the first official run (development inspection of phase3/sanitized mtimes)",
        "rule_before": "every phase3/sanitized file except dependencies.json, reliability_reconciliation.md and the two "
        "stale-register files predates the recompute run end",
        "rule_after": "every phase3/sanitized file WRITTEN BY g52r code (its name is a string literal of recompute.py or "
        "stale.py) except those four predates the run end; files no g52r code writes (hand-written documents) are "
        "listed and must be hashed in phase3 dependencies.json (R.06)",
        "why": "the orchestrator note concerns recompute.py outputs only; partial_draft_review.md (mtime 02:25:22Z, after "
        "the 02:23:53Z run end) is not produced by any g52r module (it appears only inside a recompute.py docstring), "
        "so it cannot test the note",
    },
    {
        "check": "R.21",
        "when": "development run dev1 (scratchpad, before the first official run)",
        "rule_before": "before_after_g5_vs_g52r.csv has one row per compared cell (49,059 rows)",
        "rule_after": "the CSV lists every cell of the small tables but only the CHANGED cells of the five co-occurrence "
        "tables; checked: changed rows = 1,666 = summary, 0 unexplained, per-table changed counts equal the summary, the "
        "49,059 total equals the sum of per-table compared cells, and each co-occurrence table's compared cells equal the "
        "independently recomputed pair count x 12 columns",
        "why": "verifier assumption was wrong (12,330 CSV rows; 1,247 of them are the changed co-occurrence cells)",
    },
    {
        "check": "SAN.01",
        "when": "development run dev1 (scratchpad, before the first official run)",
        "rule_before": "annotation vocabulary allowlist = multilabel, label_tier, label_density, single_label",
        "rule_after": "allowlist also contains co_labels (column mean_co_labels_per_event = mean number of OTHER subject "
        "labels per SLAM event, an annotation multiplicity from g5/cooccurrence.attribution_risk)",
        "why": "the column counts subject labels, not student outcomes; every allowlisted hit is still listed in the output",
    },
]

Event = tuple[str, str, str, str, str, str, str, float, int, str]
# (event_id, student, item, prompt, original_split, frozen_split, session_type, days, order, tie)


# ============================================================================== helpers
def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def fp(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def sha_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            d.update(chunk)
    return d.hexdigest()


def sha_gunzip(path: Path) -> str:
    d = hashlib.sha256()
    with gzip.open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            d.update(chunk)
    return d.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def ratio(num: float, den: float) -> float | None:
    return None if den == 0 else num / den


def jsonable(v: Any) -> Any:
    if isinstance(v, set | frozenset):
        return sorted(jsonable(x) for x in v)
    if isinstance(v, tuple | list):
        return [jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, Path):
        return rel(v)
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    return v


def cell_equal(file_val: str, mine: Any, tol: float = 6e-7) -> bool:
    """Compare a CSV cell written by the G5 writer (floats with 6 decimals, NA for None) with a value."""
    if mine is None:
        return file_val == "NA"
    if isinstance(mine, bool):
        return file_val == ("true" if mine else "false")
    if isinstance(mine, int):
        return file_val == str(mine)
    if isinstance(mine, float):
        if file_val == "NA":
            return False
        return abs(float(file_val) - mine) <= tol
    if isinstance(mine, list | dict):
        try:
            return bool(json.loads(file_val) == mine)
        except ValueError:
            return False
    return file_val == str(mine)


def compare_rows(mine: Mapping[str, Mapping[str, Any]], theirs: Mapping[str, Mapping[str, str]],
                 columns: Sequence[str] | None = None) -> dict[str, Any]:  # fmt: skip
    """Cell-by-cell comparison of two keyed tables; returns counts and the first mismatches."""
    mism: list[str] = []
    cells = 0
    missing_keys = sorted(set(mine) ^ set(theirs))
    for key in sorted(set(mine) & set(theirs)):
        cols = columns or [c for c in mine[key] if c in theirs[key]]
        for col in cols:
            cells += 1
            if col not in theirs[key]:
                mism.append(f"{key}:{col}:missing column")
            elif not cell_equal(theirs[key][col], mine[key].get(col)):
                mism.append(f"{key}:{col}: file={theirs[key][col]!r} recomputed={mine[key].get(col)!r}")
    return {"cells_compared": cells, "mismatches": len(mism), "first_mismatches": mism[:10],
            "key_differences": missing_keys[:10]}  # fmt: skip


def quantile(v: Sequence[float], q: float) -> float | None:
    n = len(v)
    if n == 0:
        return None
    pos = q * (n - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    return float(v[lo] + (v[hi] - v[lo]) * (pos - lo))


def describe(values: Iterable[float]) -> dict[str, Any]:
    v = sorted(values)
    n = len(v)
    mean = sum(v) / n if n else None
    sd = math.sqrt(sum((x - mean) ** 2 for x in v) / (n - 1)) if n > 1 and mean is not None else None
    out: dict[str, Any] = {"n": n, "mean": mean, "sd": sd}
    for q in (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0):
        out[f"q{int(q * 100):02d}"] = quantile(v, q)
    return out


def ro_connect(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(path)
    return sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True)


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)


# ============================================================================== recorder
class Recorder:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.observations: dict[str, Any] = {}
        self.section = ""

    def add(self, cid: str, description: str, expected: Any, observed: Any, ok: bool | None = None) -> bool:
        passed = bool(expected == observed) if ok is None else bool(ok)
        self.checks.append({
            "id": cid, "section": self.section, "description": description,
            "expected": jsonable(expected), "observed": jsonable(observed),
            "status": "PASS" if passed else "FAIL",
        })  # fmt: skip
        return passed

    def note(self, key: str, value: Any) -> None:
        self.observations[key] = jsonable(value)


def run_section(rec: Recorder, name: str, fn: Callable[[Recorder, Ctx], None], ctx: Ctx) -> None:
    rec.section = name
    try:
        fn(rec, ctx)
    except Exception as exc:  # a crash is a FAIL, never a silent pass
        rec.add(f"{name}.CRASH", f"section {name} ran to completion", "no exception",
                f"{type(exc).__name__}: {exc}", ok=False)  # fmt: skip
        rec.note(f"traceback.{name}", traceback.format_exc())


# ============================================================================== data context
class Pair:
    __slots__ = ("n", "items", "days", "first", "last", "positions", "times")

    def __init__(self) -> None:
        self.n = 0
        self.items: set[str] = set()
        self.days: set[int] = set()
        self.first = math.inf
        self.last = -math.inf
        self.positions: list[int] = []
        self.times: list[float] = []


class Ctx:
    """Lazily loaded raw inputs and the statistics recomputed from them."""

    def __init__(self) -> None:
        self._cache: dict[str, Any] = {}

    def get(self, key: str, build: Callable[[], Any]) -> Any:
        if key not in self._cache:
            self._cache[key] = build()
        return self._cache[key]

    # ------------------------------------------------------------------ raw inputs
    @property
    def split_json(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.get("split_json", lambda: read_json(paths.SPLIT_V1_JSON)))

    @property
    def split_rows(self) -> list[dict[str, str]]:
        return cast(list[dict[str, str]], self.get("split_rows", lambda: read_csv(paths.SPLIT_V1_CSV)))

    @property
    def events(self) -> list[Event]:
        return read_train_events()[1]

    @property
    def tax(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.get("tax", load_taxonomy))

    @property
    def ann(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.get("ann", load_annotations))

    @property
    def bank(self) -> dict[str, str]:
        return cast(dict[str, str], self.get("bank", load_bank))

    @property
    def stats(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.get("stats", lambda: compute_stats(self)))


_EVENTS_MEMO: dict[str, tuple[list[str], list[Event]]] = {}


def read_train_events() -> tuple[list[str], list[Event]]:
    """Metadata projection of the G1 training-student events; refuses a header with an outcome-like column."""
    if "v" in _EVENTS_MEMO:
        return _EVENTS_MEMO["v"]
    intern = sys.intern
    out: list[Event] = []
    with gzip.open(G1_EVENTS, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        bad = [h for h in header if any(m in h.lower() for m in HEADER_REFUSAL_MARKERS)]
        if bad:
            raise PermissionError(f"training events header carries outcome-like columns {bad}; refusing")
        ix = [header.index(c) for c in EVENT_COLUMNS]
        for row in rd:
            v = [row[i] for i in ix]
            out.append((v[0], intern(v[1]), intern(v[2]), intern(v[3]), intern(v[4]), intern(v[5]), intern(v[6]),
                        float(v[7]), int(v[8]), v[9]))  # fmt: skip
    _EVENTS_MEMO["v"] = (header, out)
    return header, out


def load_taxonomy() -> dict[str, Any]:
    raw = read_json(TAXONOMY_DIR / "shared_taxonomy.json")
    subs = [s for d in raw["domains"] for s in d["subjects"]]
    by_id = {s["subject_id"]: s for s in subs}
    app = {lang: {s["subject_id"] for s in subs if lang in s["applicable_languages"]} for lang in ("es", "en")}
    shared = sorted(s["subject_id"] for s in subs
                    if set(s["applicable_languages"]) == {"es", "en"} and s["recommendation_candidate"] != "not_candidate")  # fmt: skip
    return {"ids": sorted(by_id), "by_id": by_id, "app": app, "shared": shared, "n_subjects": len(subs)}


def load_annotations() -> dict[str, Any]:
    out: dict[str, Any] = {}
    cx = ro_connect(STORE)
    try:
        for ph in ("A1", "A2"):
            subjects: dict[str, frozenset[str]] = {}
            status: dict[str, str] = {}
            ofps: list[tuple[str, str]] = []
            rows = cx.execute(
                "SELECT u.prompt_key, k.record, k.output_fingerprint FROM units u JOIN cache k ON k.cache_key = u.cache_key "
                "WHERE u.phase = ? AND u.pass_kind = 'primary' AND u.status = 'VALIDATED'", (ph,)).fetchall()  # fmt: skip
            for pk, rec_text, ofp in rows:
                rec = json.loads(rec_text)
                status[pk] = rec["status"]
                subjects[pk] = frozenset(s["subject_id"] for s in rec["subjects"])
                ofps.append((pk, ofp))
            out[ph] = {"subjects": subjects, "status": status, "rows": len(rows), "ofps": ofps}
        out["record_revisions"] = cx.execute("SELECT count(*) FROM record_revisions").fetchone()[0]
        out["unit_groups"] = [list(r) for r in cx.execute(
            "SELECT phase, pass_kind, status, count(*) FROM units GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")]  # fmt: skip
        out["all_prompt_keys"] = {r[0] for r in cx.execute("SELECT DISTINCT prompt_key FROM units")}
        names = [r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        tables: dict[str, Any] = {}
        for n in names:
            ncol = len(cx.execute(f'SELECT * FROM "{n}" LIMIT 0').description)
            order = ",".join(str(i) for i in range(1, ncol + 1))
            trows = [list(r) for r in cx.execute(f'SELECT * FROM "{n}" ORDER BY {order}')]
            tables[n] = {"rows": len(trows), "fingerprint": fp(trows)}
        out["tables"] = tables
        out["db_logical_fp"] = fp(tables)
    finally:
        cx.close()
    return out


def load_bank() -> dict[str, str]:
    out: dict[str, str] = {}
    with gzip.open(STAPLE_BANK, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                d = json.loads(line)
                out[d["canonical_exercise_id"]] = d["prompt_key"]
    return out


# ============================================================================== statistics (G5 definitions)
def compute_stats(ctx: Ctx) -> dict[str, Any]:
    tax = ctx.tax
    ids: list[str] = tax["ids"]
    a1: dict[str, frozenset[str]] = ctx.ann["A1"]["subjects"]
    a2: dict[str, frozenset[str]] = ctx.ann["A2"]["subjects"]
    events = ctx.events
    bank = ctx.bank
    item_prompt: dict[str, str] = {}
    functional = True
    prompt_events: Counter[str] = Counter()
    for e in events:
        if item_prompt.setdefault(e[2], e[3]) != e[3]:
            functional = False
        prompt_events[e[3]] += 1
    students = sorted({e[1] for e in events})
    n_p1, n_i1, n_e1, n_s1 = len(a1), len(item_prompt), len(events), len(students)
    n_p2, n_i2 = len(a2), len(bank)

    # ---- coverage (g5/coverage.py subject_coverage)
    p_cnt: Counter[str] = Counter()
    p_excl: Counter[str] = Counter()
    p_multi: Counter[str] = Counter()
    for subs in a1.values():
        for s in subs:
            p_cnt[s] += 1
            (p_excl if len(subs) == 1 else p_multi)[s] += 1
    i_cnt: Counter[str] = Counter()
    i_excl: Counter[str] = Counter()
    for pk in item_prompt.values():
        subs = a1[pk]
        for s in subs:
            i_cnt[s] += 1
            if len(subs) == 1:
                i_excl[s] += 1
    e_cnt: Counter[str] = Counter()
    e_excl: Counter[str] = Counter()
    stu_sets: dict[str, set[str]] = {s: set() for s in ids}
    for e in events:
        subs = a1[e[3]]
        for s in subs:
            e_cnt[s] += 1
            stu_sets[s].add(e[1])
            if len(subs) == 1:
                e_excl[s] += 1
    sp_cnt: Counter[str] = Counter()
    sp_excl: Counter[str] = Counter()
    sp_multi: Counter[str] = Counter()
    for subs in a2.values():
        for s in subs:
            sp_cnt[s] += 1
            (sp_excl if len(subs) == 1 else sp_multi)[s] += 1
    si_cnt: Counter[str] = Counter()
    for pk in bank.values():
        for s in a2[pk]:
            si_cnt[s] += 1

    def status(applicable: bool, count: int) -> str:
        return "NOT_APPLICABLE" if not applicable else ("OBSERVED" if count > 0 else "APPLICABLE_NOT_OBSERVED")

    cov: dict[str, dict[str, Any]] = {}
    for s in ids:
        info = tax["by_id"][s]
        app_es, app_en = s in tax["app"]["es"], s in tax["app"]["en"]
        pf, ef = ratio(p_cnt[s], n_p1), ratio(e_cnt[s], n_e1)
        cov[s] = {
            "subject_id": s, "domain": info["domain"], "applicable_es": app_es, "applicable_en": app_en,
            "cross_language_equivalence_status": info["cross_language_equivalence_status"],
            "shared_recommendation_candidate": s in tax["shared"],
            "slam_status": status(app_es, p_cnt[s]), "slam_prompts": p_cnt[s], "slam_prompt_prevalence": pf,
            "slam_exercises": i_cnt[s], "slam_exercise_prevalence": ratio(i_cnt[s], n_i1),
            "slam_events": e_cnt[s], "slam_event_prevalence": ef, "slam_students": len(stu_sets[s]),
            "slam_student_coverage": ratio(len(stu_sets[s]), n_s1),
            "slam_exclusive_prompts": p_excl[s], "slam_exclusive_exercises": i_excl[s],
            "slam_exclusive_events": e_excl[s], "slam_multilabel_prompts": p_multi[s],
            "slam_event_to_prompt_prevalence_ratio": ratio(ef or 0.0, pf or 0.0) if pf else None,
            "staple_status": status(app_en, sp_cnt[s]), "staple_prompts": sp_cnt[s],
            "staple_prompt_prevalence": ratio(sp_cnt[s], n_p2), "staple_exercises": si_cnt[s],
            "staple_exercise_prevalence": ratio(si_cnt[s], n_i2), "staple_exclusive_prompts": sp_excl[s],
            "staple_multilabel_prompts": sp_multi[s],
            "denominators": f"SLAM prompts {n_p1}; exercises {n_i1}; events {n_e1}; students {n_s1}; "
                            f"STAPLE prompts {n_p2}; exercises {n_i2}",
        }  # fmt: skip

    # ---- exposure matrix (g5/longitudinal.py build)
    per_student: dict[str, list[Event]] = defaultdict(list)
    for e in events:
        per_student[e[1]].append(e)
    pairs: dict[str, dict[str, Pair]] = {s: {} for s in ids}
    ptc: dict[str, Counter[str]] = {s: Counter() for s in ids}
    seq_len: dict[str, int] = {}
    days_viol = dup_order = provider_viol = 0
    prov_rank = {"train": 0, "dev": 1, "test": 2}
    replay_rank: dict[str, int] = {}
    tie_flag_vs_equal_days: Counter[str] = Counter()
    for u in sorted(per_student):
        evs = sorted(per_student[u], key=lambda e: (e[8], e[0]))
        seq_len[u] = len(evs)
        orders = [e[8] for e in evs]
        dup_order += len(orders) - len(set(orders))
        for i, e in enumerate(evs):
            replay_rank[e[0]] = i + 1
            if i:
                prev = evs[i - 1]
                if e[7] < prev[7]:
                    days_viol += 1
                if prov_rank[e[4]] < prov_rank[prev[4]]:
                    provider_viol += 1
                tie_flag_vs_equal_days[f"{e[9]}|{e[7] == prev[7]}"] += 1
            else:
                tie_flag_vs_equal_days[f"{e[9]}|first"] += 1
            for s in a1[e[3]]:
                p = pairs[s].get(u)
                if p is None:
                    p = pairs[s][u] = Pair()
                p.n += 1
                p.items.add(e[2])
                p.days.add(math.floor(e[7]))
                p.first = min(p.first, e[7])
                p.last = max(p.last, e[7])
                p.positions.append(i)
                p.times.append(e[7])
                if e[4] == "train":
                    ptc[s][u] += 1

    expo: dict[str, dict[str, Any]] = {}
    temporal: dict[str, dict[str, Any]] = {}
    conc: dict[str, dict[str, Any]] = {}
    horizon: dict[str, dict[str, Any]] = {}
    grid: dict[str, dict[tuple[int, int], int]] = {}
    for s in ids:
        pr = pairs[s]
        counts_all = [pr[u].n if u in pr else 0 for u in students]
        exposed = [x for x in counts_all if x > 0]
        row: dict[str, Any] = {"subject_id": s, "population_students": n_s1}
        for k in EXPOSURE_THRESHOLDS:
            row[f"students_ge_{k}_exposures"] = sum(1 for x in exposed if x >= k)
        for k in (2, 5, 10):
            row[f"provider_train_only_students_ge_{k}"] = sum(1 for x in ptc[s].values() if x >= k)
        row |= {f"all_{k}": v for k, v in describe(counts_all).items() if k != "n"}
        row["zero_exposure_share"] = ratio(n_s1 - len(exposed), n_s1)
        row["exposed_students"] = len(exposed)
        row |= {f"exposed_{k}": v for k, v in describe(exposed).items() if k != "n"}
        expo[s] = row

        days = [len(p.days) for p in pr.values()]
        items = [len(p.items) for p in pr.values()]
        dur = [p.last - p.first for p in pr.values()]
        gaps = [b - a for p in pr.values() for a, b in zip(p.times, p.times[1:], strict=False)]
        tot_n = sum(p.n for p in pr.values())
        dd, di, du, dg = describe(days), describe(items), describe(dur), describe(gaps)
        t: dict[str, Any] = {"subject_id": s, "exposed_students": len(pr)}
        for k in ACTIVE_DAY_THRESHOLDS:
            t[f"students_ge_{k}_active_days"] = sum(1 for x in days if x >= k)
        t |= {
            "active_days_median": dd["q50"], "active_days_mean": dd["mean"],
            "distinct_exercises_median": di["q50"], "distinct_exercises_mean": di["mean"],
            "first_exposure_day_median": describe([p.first for p in pr.values()])["q50"],
            "last_exposure_day_median": describe([p.last for p in pr.values()])["q50"],
            "observed_duration_days_median": du["q50"], "observed_duration_days_q90": du["q90"],
            "inter_exposure_interval_days_median": dg["q50"], "inter_exposure_interval_days_q90": dg["q90"],
            "inter_exposure_intervals": dg["n"],
            "zero_day_intervals_share": ratio(sum(1 for g in gaps if g == 0), len(gaps)),
            "repeated_item_exposure_share": ratio(tot_n - sum(items), tot_n),
        }  # fmt: skip
        temporal[s] = t

        tot = sum(counts_all)
        sq = sum(x * x for x in counts_all)
        neff = None if sq == 0 else tot * tot / sq

        def top(frac: float, counts: list[int] = counts_all, total: int = tot) -> float | None:
            if total == 0:
                return None
            k = max(1, math.ceil(frac * n_s1))
            return sum(sorted(counts, reverse=True)[:k]) / total

        conc[s] = {"subject_id": s, "total_exposures": tot, "exposed_students": len(exposed),
                   "n_eff_concentration": neff,
                   "n_eff_over_exposed_students": ratio(neff, len(exposed)) if neff is not None else None,
                   "top1pct_students_share": top(0.01), "top5pct_students_share": top(0.05),
                   "top10pct_students_share": top(0.10)}  # fmt: skip
        hrow: dict[str, Any] = {"subject_id": s}
        for h in HORIZONS:
            hrow |= {f"H{h}_{k}": v for k, v in horizon_support(pr, seq_len, h).items()}
        horizon[s] = hrow
        grid[s] = {(e, d): sum(1 for p in pr.values() if p.n >= e and len(p.days) >= d) for e in E_LEVELS for d in D_LEVELS}

    student_subjects: dict[str, set[str]] = {u: set() for u in students}
    for s, pr in pairs.items():
        for u in pr:
            student_subjects[u].add(s)

    return {
        "ids": ids, "a1": a1, "a2": a2, "item_prompt": item_prompt, "item_prompt_functional": functional,
        "prompt_events": prompt_events, "students": students, "n": {"p1": n_p1, "i1": n_i1, "e1": n_e1, "s1": n_s1,
                                                                     "p2": n_p2, "i2": n_i2},
        "cov": cov, "expo": expo, "temporal": temporal, "conc": conc, "horizon": horizon, "grid": grid,
        "student_subjects": student_subjects, "seq_len": seq_len, "replay_rank": replay_rank,
        "chronology": {"days_decreasing_along_order": days_viol, "duplicate_orders": dup_order,
                       "provider_order_violations": provider_viol,
                       "tie_flag_vs_equal_days": dict(sorted(tie_flag_vs_equal_days.items()))},
    }  # fmt: skip


def horizon_support(pairs: Mapping[str, Pair], seq_len: Mapping[str, int], h: int) -> dict[str, int]:
    any_pos = hist_pos = students_any = students_hist = 0
    for u, p in pairs.items():
        length = seq_len[u]
        intervals = sorted((max(0, q - h), q - 1) for q in p.positions if q - 1 >= 0)
        merged: list[list[int]] = []
        for a, b in intervals:
            if merged and a <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        n_any = sum(min(b, length - 1) - a + 1 for a, b in merged if a <= length - 1)
        first = min(p.positions)
        n_hist = sum(max(0, min(b, length - 1) - max(a, first) + 1) for a, b in merged)
        any_pos += n_any
        hist_pos += n_hist
        students_any += n_any > 0
        students_hist += n_hist > 0
    return {"positions_with_future_exposure": any_pos, "positions_with_prior_and_future_exposure": hist_pos,
            "students_with_future_exposure_position": students_any,
            "students_with_prior_and_future_exposure_position": students_hist}  # fmt: skip


def cooc_units(st: Mapping[str, Any], bank: Mapping[str, str], level: str) -> list[tuple[frozenset[str], int]]:
    a1, a2 = st["a1"], st["a2"]
    if level == "SLAM_prompt":
        return [(a1[k], 1) for k in sorted(a1)]
    if level == "SLAM_exercise":
        return [(a1[pk], 1) for _, pk in sorted(st["item_prompt"].items())]
    if level == "SLAM_event":
        return [(a1[pk], n) for pk, n in sorted(st["prompt_events"].items())]
    if level == "STAPLE_prompt":
        return [(a2[k], 1) for k in sorted(a2)]
    if level == "STAPLE_exercise":
        return [(a2[pk], 1) for _, pk in sorted(bank.items())]
    raise ValueError(level)


def pairwise(st: Mapping[str, Any], tax: Mapping[str, Any], bank: Mapping[str, str], level: str) -> dict[str, dict[str, Any]]:
    lang = "es" if level.startswith("SLAM") else "en"
    subs = sorted(tax["app"][lang])
    us = cooc_units(st, bank, level)
    total = sum(w for _, w in us)
    single: Counter[str] = Counter()
    joint: Counter[tuple[str, str]] = Counter()
    for ss, w in us:
        ls = sorted(ss)
        for s in ls:
            single[s] += w
        for a, b in combinations(ls, 2):
            joint[(a, b)] += w
    out: dict[str, dict[str, Any]] = {}
    for a, b in combinations(subs, 2):
        n11 = joint[(a, b)]
        n10, n01 = single[a] - n11, single[b] - n11
        n00 = total - n11 - n10 - n01
        n1_, n0_, n_1, n_0 = n11 + n10, n01 + n00, n11 + n01, n10 + n00
        den = n1_ * n0_ * n_1 * n_0
        out[f"{a}|{b}"] = {"joint": n11, "a_only": n10, "b_only": n01, "joint_absence": n00,
                           "jaccard": ratio(n11, n11 + n10 + n01),
                           "phi": None if den == 0 else (n11 * n00 - n10 * n01) / math.sqrt(den),
                           "p_b_given_a": ratio(n11, n1_), "p_a_given_b": ratio(n11, n_1), "units": total}  # fmt: skip
    return out


class UnionCoverage:
    def __init__(self, st: Mapping[str, Any], bank: Mapping[str, str]) -> None:
        self.st = st
        self.bank = bank
        self.n_events = sum(st["prompt_events"].values())
        self._c: dict[frozenset[str], dict[str, float]] = {}

    def slam(self, r: frozenset[str]) -> dict[str, float]:
        if r not in self._c:
            a1 = self.st["a1"]
            cp = {k for k, v in a1.items() if v & r}
            ip = self.st["item_prompt"]
            ss = self.st["student_subjects"]
            self._c[r] = {
                "prompt_coverage": len(cp) / len(a1),
                "exercise_coverage": sum(1 for pk in ip.values() if pk in cp) / len(ip),
                "event_coverage": sum(n for pk, n in self.st["prompt_events"].items() if pk in cp) / self.n_events,
                "student_coverage": sum(1 for x in ss.values() if x & r) / len(ss),
            }  # fmt: skip
        return self._c[r]

    def staple(self, r: frozenset[str]) -> float:
        a2 = self.st["a2"]
        return sum(1 for pk in self.bank.values() if a2[pk] & r) / len(self.bank)


def sensitivity(st: Mapping[str, Any], tax: Mapping[str, Any], ucov: UnionCoverage) -> dict[tuple[int, ...], dict[str, Any]]:
    ids, cov, grid = st["ids"], st["cov"], st["grid"]
    rare = {s for s in ids if cov[s]["slam_prompt_prevalence"] is not None and cov[s]["slam_prompt_prevalence"] < 0.01}
    lang_spec = {s for s in ids if s not in tax["app"]["en"]}
    shared = set(tax["shared"])
    out: dict[tuple[int, ...], dict[str, Any]] = {}
    for s_min, e_min, d_min, x_min in product(GRID["min_students"], GRID["min_exposures_per_student"],
                                              GRID["min_active_days"], GRID["min_staple_exercises"]):
        train = frozenset(s for s in ids if grid[s][(e_min, d_min)] >= s_min)
        bank = frozenset(s for s in ids if cov[s]["applicable_en"] and cov[s]["staple_exercises"] >= x_min)
        sh = frozenset(train & bank & shared)
        sc, shc = ucov.slam(train), ucov.slam(sh)
        out[(s_min, e_min, d_min, x_min)] = {
            "training_subjects_retained": len(train), "training_subjects_excluded": sorted(set(ids) - train),
            "slam_prompt_coverage": sc["prompt_coverage"], "slam_exercise_coverage": sc["exercise_coverage"],
            "slam_event_coverage": sc["event_coverage"], "slam_student_coverage": sc["student_coverage"],
            "bank_subjects_retained": len(bank), "shared_subjects_retained": len(sh),
            "shared_candidates_retained_of_32": len(sh), "shared_slam_event_coverage": shc["event_coverage"],
            "shared_staple_exercise_coverage": ucov.staple(sh),
            "rare_subjects_retained": len(train & rare), "rare_subjects_total": len(rare),
            "language_specific_retained": len(train & lang_spec), "language_specific_total": len(lang_spec),
        }  # fmt: skip
    return out


def monotonicity(rows: Mapping[tuple[int, ...], Mapping[str, Any]]) -> dict[str, int]:
    axes = [GRID["min_students"], GRID["min_exposures_per_student"], GRID["min_active_days"], GRID["min_staple_exercises"]]
    checked = viol = bank_viol = 0
    for key, r in rows.items():
        for ax in range(4):
            i = axes[ax].index(key[ax])
            if i + 1 < len(axes[ax]):
                k2 = list(key)
                k2[ax] = axes[ax][i + 1]
                r2 = rows[tuple(k2)]
                checked += 1
                if (r2["training_subjects_retained"] > r["training_subjects_retained"]
                        or r2["shared_subjects_retained"] > r["shared_subjects_retained"]):
                    viol += 1
                if r2["bank_subjects_retained"] > r["bank_subjects_retained"]:
                    bank_viol += 1
    return {"comparisons": checked, "violations": viol, "bank_violations": bank_viol}


def scenario_statuses(st: Mapping[str, Any], tax: Mapping[str, Any], flags: Mapping[str, Mapping[str, str]],
                      name: str) -> dict[str, dict[str, str]]:  # fmt: skip
    sc = SCENARIOS[name]
    out: dict[str, dict[str, str]] = {}
    for s in st["ids"]:
        cov, grid, conc, hor = st["cov"][s], st["grid"][s], st["conc"][s], st["horizon"][s]
        slam_flag, staple_flag = flags[s]["SLAM"], flags[s]["STAPLE"]
        support = grid[(sc["min_exposures_per_student"], sc["min_active_days"])] >= sc["min_students"]
        if sc["concentration_gate"] and support:
            support = (conc["n_eff_concentration"] or 0) >= sc["min_students"]
        train = "INSUFFICIENT_SUPPORT" if not support else (
            "SEMANTIC_REVIEW_REQUIRED" if slam_flag in sc["blocking"] else "CANDIDATE")
        hz = hor["H10_students_with_prior_and_future_exposure_position"] >= sc["min_students"]
        evaluation = train if train != "CANDIDATE" else ("CANDIDATE" if hz else "INSUFFICIENT_SUPPORT")
        if not cov["applicable_en"]:
            bank = "NOT_APPLICABLE"
        elif cov["staple_exercises"] < sc["min_staple_exercises"]:
            bank = "INSUFFICIENT_SUPPORT"
        elif staple_flag in sc["blocking"]:
            bank = "SEMANTIC_REVIEW_REQUIRED"
        else:
            bank = "CANDIDATE"
        shared = s in tax["shared"]
        if train == "CANDIDATE" and bank == "CANDIDATE" and shared:
            op = "CANDIDATE_SHARED"
        elif train == "CANDIDATE":
            op = "CANDIDATE_SLAM_ONLY"
        elif bank == "CANDIDATE":
            op = "BANK_ONLY"
        elif "SEMANTIC_REVIEW_REQUIRED" in (train, bank):
            op = "SEMANTIC_REVIEW_REQUIRED"
        else:
            op = "INSUFFICIENT_SUPPORT"
        out[s] = {"supervised_training": train, "predictive_evaluation": evaluation, "recommendation_bank": bank,
                  "shared_operational": op}  # fmt: skip
    return out


def scenario_lists(stat: Mapping[str, Mapping[str, str]]) -> dict[str, list[str]]:
    ids = sorted(stat)
    return {
        "training_candidates": [s for s in ids if stat[s]["supervised_training"] == "CANDIDATE"],
        "shared_candidates": [s for s in ids if stat[s]["shared_operational"] == "CANDIDATE_SHARED"],
        "slam_only_candidates": [s for s in ids if stat[s]["shared_operational"] == "CANDIDATE_SLAM_ONLY"],
        "bank_only": [s for s in ids if stat[s]["shared_operational"] == "BANK_ONLY"],
        "semantic_review_required": [s for s in ids if "SEMANTIC_REVIEW_REQUIRED" in stat[s].values()],
    }


def scenario_counts(stat: Mapping[str, Mapping[str, str]]) -> dict[str, int]:
    lists = scenario_lists(stat)
    ops = Counter(v["shared_operational"] for v in stat.values())
    return {"training": len(lists["training_candidates"]), "shared": len(lists["shared_candidates"]),
            "slam_only": len(lists["slam_only_candidates"]), "bank_only": len(lists["bank_only"]),
            "review": ops["SEMANTIC_REVIEW_REQUIRED"], "insufficient": ops["INSUFFICIENT_SUPPORT"]}  # fmt: skip


def norm_flag(v: str | None) -> str:
    return "NA" if v in (None, "", "NA", "NOT_APPLICABLE") else str(v)


# ============================================================================== sections
def s00_independence(rec: Recorder, ctx: Ctx) -> None:
    loaded = sorted(m for m in FORBIDDEN_MODULES if m in sys.modules)
    rec.add("S0.01", "verifier imports no G5.2-R phase module and no G5 analysis module", [], loaded)
    for k, (pre, suf) in BRIEF_PREFIXES.items():
        rec.add(f"S0.02.{k}", f"frozen reference {k} matches the prefix/suffix quoted by the QA brief", True,
                REF[k].startswith(pre) and REF[k].endswith(suf))  # fmt: skip


def s10_partition(rec: Recorder, ctx: Ctx) -> None:
    sj = ctx.split_json
    rows = ctx.split_rows
    proto = read_json(PROTOCOL)
    rec.add("P.01", "split-v1.csv sha256 unchanged", REF["split_csv_sha256"], sha_file(paths.SPLIT_V1_CSV))
    rec.add("P.02", "split-v1.json sha256 unchanged", REF["split_json_sha256"], sha_file(paths.SPLIT_V1_JSON))
    rec.add("P.03", "split-v1.json csv_sha256 field equals the CSV file hash", sha_file(paths.SPLIT_V1_CSV), sj["csv_sha256"])
    # hash-largest-remainder v1 recomputed from the CSV alone (docs/splits.md section 2)
    tracks: list[str] = sj["tracks"]
    salt = sj["algorithm"]["hash_salt"]
    seed = sj["seed"]
    order = ("train", "validation", "test")
    fr = {k: Fraction(str(sj["fractions"][k])) for k in order}
    group_tracks: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        group_tracks[r["group_key"]].add(r["track"])
    primary = {g: next(t for t in tracks if t in ts) for g, ts in group_tracks.items()}
    gsplit: dict[str, str] = {}
    quotas: dict[str, dict[str, int]] = {}
    for t in tracks:
        groups = sorted((g for g, p in primary.items() if p == t),
                        key=lambda g: (hashlib.sha256(f"{seed}|{salt}|{g}".encode()).hexdigest(), g))  # fmt: skip
        m = len(groups)
        exact = {k: m * fr[k] for k in order}
        q = {k: math.floor(exact[k]) for k in order}
        for k in sorted(order, key=lambda k: (-(exact[k] - q[k]), order.index(k)))[: m - sum(q.values())]:
            q[k] += 1
        quotas[t] = q
        i = 0
        for k in order:
            for g in groups[i:i + q[k]]:
                gsplit[g] = k
            i += q[k]
    mism = [r["student_ref"] for r in rows if gsplit[r["group_key"]] != r["split"]]
    rec.add("P.04", "hash-largest-remainder assignment recomputed from split-v1.csv equals the CSV row by row",
            {"rows": 6448, "mismatches": 0}, {"rows": len(rows), "mismatches": len(mism)})  # fmt: skip
    rec.add("P.05", "recomputed primary-stratum quotas equal split-v1.json expected quotas",
            {t: sj["per_track"][t]["expected_quotas"] for t in tracks}, quotas)  # fmt: skip
    table = "".join("\t".join((r["student_ref"], r["track"], r["group_key"], r["split"])) + "\n"
                    for r in sorted(rows, key=lambda r: (r["track"], r["student_ref"])))  # fmt: skip
    ats = hashlib.sha256(table.encode("utf-8")).hexdigest()
    rec.add("P.06", "assignment_table_sha256 recomputed equals split-v1.json and the protocol manifest",
            [sj["assignment_table_sha256"], proto["references"]["split_v1"]["assignment_table_sha256"]], [ats, ats])  # fmt: skip
    refs = Counter(r["student_ref"] for r in rows)
    gsplits: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        gsplits[r["group_key"]].add(r["split"])
    rec.add("P.07", "no student_ref twice and no group_key (person) in two splits",
            {"duplicate_students": 0, "groups_in_two_splits": 0},
            {"duplicate_students": sum(1 for v in refs.values() if v > 1),
             "groups_in_two_splits": sum(1 for v in gsplits.values() if len(v) > 1)})  # fmt: skip
    en = Counter(r["split"] for r in rows if r["track"] == "en_es")
    rec.add("P.08", "en_es students by split (CSV) equal the protocol manifest", proto["counts"]["students_by_project_split"], dict(en))

    header, events = read_train_events()
    rec.add("P.09", "training events header carries no outcome/label/answer column (projection refused otherwise)",
            [], [h for h in header if any(m in h.lower() for m in HEADER_REFUSAL_MARKERS)])  # fmt: skip
    ids = [e[0] for e in events]
    studs = {e[1] for e in events}
    rec.add("P.10", "training events: 535,638 unique event_ids, 1,815 students",
            {"rows": 535638, "unique_event_ids": 535638, "students": 1815},
            {"rows": len(ids), "unique_event_ids": len(set(ids)), "students": len(studs)})  # fmt: skip
    rec.add("P.11", "every training event carries frozen_split == train", {"train": len(events)}, dict(Counter(e[5] for e in events)))
    split_of = {r["student_ref"]: (r["track"], r["split"]) for r in rows}
    hex32 = re.compile(r"^[0-9a-f]{32}$")
    rec.add("P.12", "G1 student_id is a split-v1 student_ref (32-hex) of an en_es TRAIN student for every event",
            {"not_32hex": 0, "unresolved": 0, "not_en_es": 0, "not_train": 0},
            {"not_32hex": sum(1 for s in studs if not hex32.match(s)),
             "unresolved": sum(1 for s in studs if s not in split_of),
             "not_en_es": sum(1 for s in studs if s in split_of and split_of[s][0] != "en_es"),
             "not_train": sum(1 for s in studs if s in split_of and split_of[s][1] != "train")})  # fmt: skip
    en_train = {r["student_ref"] for r in rows if r["track"] == "en_es" and r["split"] == "train"}
    rec.add("P.13", "event student set equals the set of en_es train student_refs in split-v1.csv", True, studs == en_train)
    prov = Counter(e[4] for e in events)
    rec.add("P.14", "provider (original_split) counts of training events", {"train": 420950, "dev": 58134, "test": 56554}, dict(prov))
    g1m_path = paths.G1_MANIFEST
    g1m = read_json(g1m_path)
    cells = {f"{c['project_split']}|{c['provider_split']}": c["events"] for c in proto["counts"]["provider_x_project"]["cells"]}
    rec.add("P.15", "protocol provider x project cells equal the G1 manifest provider_partition_correspondence",
            g1m["provider_partition_correspondence"], cells)  # fmt: skip
    rec.add("P.16", "protocol project-train cells equal the row-level counts recomputed here",
            {f"train|{k}": v for k, v in prov.items()}, {k: v for k, v in cells.items() if k.startswith("train|")})  # fmt: skip
    rec.add("P.17", "protocol events_by_project_split equal G1 manifest metadata_eligible_events",
            {k: v["metadata_eligible_events"] for k, v in g1m["counts_by_split"].items()},
            proto["counts"]["events_by_project_split"])  # fmt: skip
    sess = Counter(e[6] for e in events)
    g1train = g1m["counts_by_split"]["train"]
    rec.add("P.18", "session-type counts of training events equal the G1 manifest",
            {k: g1train[f"session_{k}_events"] for k in ("lesson", "practice", "test")}, dict(sess))  # fmt: skip
    # protocol semantic fingerprint per its documented serialisation
    body = {k: v for k, v in proto.items() if k not in ("semantic_fingerprint", "operational")}
    pfp = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                    allow_nan=False).encode("utf-8")).hexdigest()  # fmt: skip
    rec.add("P.19", "protocol manifest semantic fingerprint recomputes (documented serialisation)",
            [REF["protocol_fp"], REF["protocol_fp"]], [proto["semantic_fingerprint"]["value"], pfp])  # fmt: skip
    rec.add("P.20", "protocol status / policy", ["APPROVED_POLICY_B", "B"], [proto["status"], proto["contract"]["policy"]])
    g1body = {k: v for k, v in g1m.items() if k not in ("semantic_fingerprint", "inputs_fingerprint", "source_file_sha256",
                                                         "operational", "base_git_commit", "implementation_git_commit")}  # fmt: skip
    g1fp = hashlib.sha256(json.dumps(g1body, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()  # fmt: skip
    r1 = proto["references"]
    gate1 = G52R / "phase1/researcher_gate1_answer.txt"
    referenced = {
        "split_v1.csv_sha256": (r1["split_v1"]["csv_sha256"], sha_file(paths.SPLIT_V1_CSV)),
        "split_v1.json_sha256": (r1["split_v1"]["json_sha256"], sha_file(paths.SPLIT_V1_JSON)),
        "split_v1.parameters_sha256": (r1["split_v1"]["parameters_sha256"], sj["parameters_sha256"]),
        "split_v1.seed": (r1["split_v1"]["seed"], sj["seed"]),
        "split_v1.fractions": (r1["split_v1"]["fractions"], sj["fractions"]),
        "g1_manifest.file_sha256": (r1["g1_manifest"]["file_sha256"], sha_file(g1m_path)),
        "g1_manifest.semantic_fingerprint": (r1["g1_manifest"]["semantic_fingerprint"], g1fp),
        "g1_manifest.semantic_fingerprint_recorded_in_g1": (REF["g1_semantic_fp"], g1m["semantic_fingerprint"]["value"]),
        "researcher_decision.sha256": (proto["researcher_decision"]["sha256"], sha_file(gate1)),
        "partition_of_record.csv_sha256": (proto["contract"]["partition_of_record"]["csv_sha256"], sha_file(paths.SPLIT_V1_CSV)),
        "partition_of_record.track_students": (proto["contract"]["partition_of_record"]["track_students_by_split"], dict(en)),
        "adr_file_exists": (True, (ROOT / proto["contract"]["decision"]["adr"]).is_file()),
    }
    rec.add("P.21", "every hash/value referenced by the protocol manifest matches its source",
            {k: v[0] for k, v in referenced.items()}, {k: v[1] for k, v in referenced.items()})  # fmt: skip
    rec.add("P.22", "G1 manifest semantic fingerprint recomputes (its documented serialisation)", REF["g1_semantic_fp"], g1fp)
    art = g1m["artifact_semantic_fingerprints"]["slam_events_train"]
    rec.add("P.23", "G1 training events file: uncompressed sha256 equals the G1 artifact semantic fingerprint",
            art["semantic_sha256"], sha_gunzip(G1_EVENTS))  # fmt: skip

    # restricted partition table
    rt = proto["restricted_table"]
    tpath = ROOT / rt["path"]
    rec.add("P.24", "restricted training_event_partition_v1 table: file and uncompressed sha256",
            [rt["sha256"], rt["uncompressed_sha256"]], [sha_file(tpath), sha_gunzip(tpath)])  # fmt: skip
    st = ctx.stats
    ev_by_id = {e[0]: e for e in events}
    bad: Counter[str] = Counter()
    n = 0
    seen: set[str] = set()
    with gzip.open(tpath, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        thead = next(rd)
        ix = {c: thead.index(c) for c in thead}
        for row in rd:
            n += 1
            eid = row[ix["event_id"]]
            seen.add(eid)
            e = ev_by_id.get(eid)
            if e is None:
                bad["unknown_event"] += 1
                continue
            bad["student_ref_differs"] += row[ix["student_ref"]] != e[1]
            bad["project_split_not_train"] += row[ix["project_split"]] != "train"
            bad["provider_split_differs"] += row[ix["provider_split"]] != e[4]
            bad["replay_order_differs"] += int(row[ix["replay_order"]]) != st["replay_rank"][eid]
    rec.add("P.25", "restricted table columns equal the protocol manifest", rt["columns"], thead)
    rec.add("P.26", "restricted table: same event set, project_split all train, provider labels and replay order equal",
            {"rows": 535638, "same_event_set": True, "unknown_event": 0, "student_ref_differs": 0,
             "project_split_not_train": 0, "provider_split_differs": 0, "replay_order_differs": 0},
            {"rows": n, "same_event_set": seen == set(ev_by_id), "unknown_event": bad["unknown_event"],
             "student_ref_differs": bad["student_ref_differs"], "project_split_not_train": bad["project_split_not_train"],
             "provider_split_differs": bad["provider_split_differs"], "replay_order_differs": bad["replay_order_differs"]})  # fmt: skip
    ch = st["chronology"]
    rec.add("P.27", "temporal causality: days non-decreasing along original_event_order, provider order "
            "train->dev->test non-decreasing, no duplicate order within a student",
            {"days_decreasing_along_order": 0, "provider_order_violations": 0, "duplicate_orders": 0},
            {k: ch[k] for k in ("days_decreasing_along_order", "provider_order_violations", "duplicate_orders")})  # fmt: skip
    rec.note("chronology.days_tie_with_previous_vs_equal_days(flag|equal_to_previous_event_in_file)", ch["tie_flag_vs_equal_days"])

    # rollback: historical state reconstructible from git (HEAD~5 = start commit)
    orch = read_json(paths.ORCHESTRATION_MANIFEST)
    head5 = git("rev-parse", "HEAD~5").stdout.decode().strip()
    rec.add("P.28", "HEAD~5 is the G5.2-R start commit recorded by the orchestrator", orch["start_commit"], head5)
    hist: dict[str, dict[str, str | None]] = {}
    for p in (paths.SPLIT_V1_CSV, paths.SPLIT_V1_JSON, g1m_path):
        rp = rel(p)
        blob = git("show", f"HEAD~5:{rp}")
        hist[rp] = {"head5_sha256": hashlib.sha256(blob.stdout).hexdigest() if blob.returncode == 0 else None,
                   "current_sha256": sha_file(p)}  # fmt: skip
    rec.add("P.29", "split-v1 csv/json and the G1 manifest are byte-identical to git HEAD~5 (rollback = no restore)",
            True, all(v["head5_sha256"] == v["current_sha256"] for v in hist.values()))  # fmt: skip
    rec.note("rollback.git_head5_vs_current", hist)
    additive = {rel(p): git("cat-file", "-e", f"HEAD~5:{rel(p)}").returncode != 0 for p in (PROTOCOL, POLICY)}
    rec.add("P.30", "protocol and policy manifests are additive (absent at HEAD~5)", {k: True for k in additive}, additive)


def s20_annotation(rec: Recorder, ctx: Ctx) -> None:
    ann = ctx.ann
    rec.add("A.01", "record_revisions rows intact", 145, ann["record_revisions"])
    st = {ph: ann[ph] for ph in ("A1", "A2")}
    for ph in ("A1", "A2"):
        rec.add(f"A.02.{ph}", f"{ph}: one VALIDATED primary unit per prompt key", st[ph]["rows"], len(st[ph]["subjects"]))
    rfp = {ph: fp(sorted(st[ph]["ofps"])) for ph in ("A1", "A2")}
    sfp = {ph: fp([[k, st[ph]["status"][k], sorted(st[ph]["subjects"][k])] for k in sorted(st[ph]["subjects"])])
           for ph in ("A1", "A2")}  # fmt: skip
    rec.add("A.03", "logical record fingerprints A1/A2 (g51r baseline.annotation_state definition)",
            [REF["a1_record_fp"], REF["a2_record_fp"]], [rfp["A1"], rfp["A2"]])  # fmt: skip
    rec.add("A.04", "subject-set fingerprints A1/A2", [REF["a1_subject_set_fp"], REF["a2_subject_set_fp"]], [sfp["A1"], sfp["A2"]])
    rec.add("A.05", "whole-database logical fingerprint (g51r1 closure.table_fingerprints definition)",
            REF["db_logical_fp"], ann["db_logical_fp"])  # fmt: skip
    rec.note("store.table_rows", {k: v["rows"] for k, v in ann["tables"].items()})
    tax_file = TAXONOMY_DIR / "shared_taxonomy.json"
    lf = hashlib.sha256(tax_file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    tm = read_json(TAXONOMY_DIR / "taxonomy_manifest.json")
    rec.add("A.06", "taxonomy v2.1 sha256 (CRLF->LF normalised) equals the frozen value and its manifest",
            [REF["taxonomy_sha256"], REF["taxonomy_sha256"]], [lf, tm["taxonomy_sha256"]])  # fmt: skip
    tax = ctx.tax
    rec.add("A.07", "taxonomy: 38 unique subjects, 38 es-applicable, 33 en-applicable, 32 shared candidates",
            [38, 38, 38, 33, 32], [tax["n_subjects"], len(tax["ids"]), len(tax["app"]["es"]), len(tax["app"]["en"]),
                                   len(tax["shared"])])  # fmt: skip
    s = ctx.stats
    a1keys = set(st["A1"]["subjects"])
    train_prompts = set(s["prompt_events"])
    rec.add("A.08", "canonical identity: 9,581 items, item->prompt functional, 5,098 training prompts == A1 keys",
            {"items": 9581, "functional": True, "training_prompts": 5098, "a1_keys_equal_training_prompts": True},
            {"items": len(s["item_prompt"]), "functional": s["item_prompt_functional"],
             "training_prompts": len(train_prompts), "a1_keys_equal_training_prompts": a1keys == train_prompts})  # fmt: skip
    bank = ctx.bank
    rec.add("A.09", "STAPLE: 5,000 canonical exercises, bank prompt keys == A2 keys (5,000)",
            {"exercises": 5000, "a2_prompts": 5000, "equal": True},
            {"exercises": len(bank), "a2_prompts": len(st["A2"]["subjects"]), "equal": set(bank.values()) == set(st["A2"]["subjects"])})  # fmt: skip
    rec.add("A.10", "population B absent: only A1/A2 units; every annotated SLAM prompt is a training prompt",
            {"phases": ["A1", "A2"], "a1_not_training": 0},
            {"phases": sorted({g[0] for g in ann["unit_groups"]}), "a1_not_training": len(a1keys - train_prompts)})  # fmt: skip
    rec.note("store.unit_groups", ann["unit_groups"])
    a1 = st["A1"]["subjects"]
    rec.add("A.11", "multilabel vs unique: 5,098 prompts -> 21,350 incidences; 535,638 events -> 1,663,250",
            {"prompts": 5098, "prompt_incidences": 21350, "events": 535638, "event_incidences": 1663250},
            {"prompts": len(a1), "prompt_incidences": sum(len(v) for v in a1.values()), "events": len(ctx.events),
             "event_incidences": sum(len(a1[e[3]]) for e in ctx.events)})  # fmt: skip


def s30_statistics(rec: Recorder, ctx: Ctx) -> None:
    st = ctx.stats
    tax = ctx.tax
    ids = st["ids"]

    def keyed(path: Path, key: Callable[[dict[str, str]], str] = lambda r: r["subject_id"]) -> dict[str, dict[str, str]]:
        return {key(r): r for r in read_csv(path)}

    cov_file = keyed(P3 / "subject_coverage.csv")
    cmp = compare_rows({s: {k: v for k, v in st["cov"][s].items()} for s in ids}, cov_file)
    rec.add("ST.01", "subject_coverage.csv: all 38 subjects x all columns recomputed (SLAM prompts/items/events/"
            "students, STAPLE prompts/items, exclusivity, prevalences, statuses, denominators)",
            {"rows": 38, "mismatches": 0}, {"rows": len(cov_file), "mismatches": cmp["mismatches"]}, ok=len(cov_file) == 38 and cmp["mismatches"] == 0 and not cmp["key_differences"])  # fmt: skip
    rec.note("ST.01.detail", cmp)
    focus = [FIA, PNA, *TENSE_SAMPLE]
    rec.note("ST.01.focus_subjects", {s: {k: st["cov"][s][k] for k in ("slam_prompts", "slam_exercises", "slam_events",
                                                                       "slam_students", "staple_prompts", "staple_exercises")}
                                      for s in focus})  # fmt: skip
    for name, table, key in (("ST.02", "student_subject_exposure_summary.csv", "expo"), ("ST.03", "temporal_support.csv", "temporal"),
                             ("ST.04", "exposure_concentration.csv", "conc"), ("ST.05", "horizon_exposure_support.csv", "horizon")):
        f = keyed(P3 / table)
        cmp = compare_rows(st[key], f)
        rec.add(name, f"{table}: every recomputed column for all 38 subjects (exposure thresholds, active days = "
                "distinct floor(days), N_eff = (sum n)^2/sum n^2, top-k shares, horizon opportunities)",
                {"rows": 38, "mismatches": 0}, {"rows": len(f), "mismatches": cmp["mismatches"], "cells": cmp["cells_compared"]},
                ok=len(f) == 38 and cmp["mismatches"] == 0 and not cmp["key_differences"])  # fmt: skip
        rec.note(f"{name}.detail", cmp)
    rec.note("ST.02-05.focus", {s: {"ge5_exposures": st["expo"][s]["students_ge_5_exposures"],
                                    "ge3_active_days": st["temporal"][s]["students_ge_3_active_days"],
                                    "frac_ge3_active_days": st["temporal"][s]["students_ge_3_active_days"] / 1815,
                                    "n_eff": st["conc"][s]["n_eff_concentration"],
                                    "top10pct": st["conc"][s]["top10pct_students_share"]} for s in focus})  # fmt: skip
    # co-occurrence: every pair at every level (includes all pairs with FIA and PNA)
    total_pairs = 0
    total_mism = 0
    detail: dict[str, Any] = {}
    remediated_pairs = 0
    for level in ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt", "STAPLE_exercise"):
        mine = pairwise(st, tax, ctx.bank, level)
        f = keyed(P3 / f"cooccurrence_{level}.csv", key=lambda r: f"{r['subject_a']}|{r['subject_b']}")
        cmp = compare_rows(mine, f)
        detail[level] = cmp
        total_pairs += len(mine)
        total_mism += cmp["mismatches"] + len(cmp["key_differences"])
        if level in ("SLAM_prompt", "STAPLE_prompt"):
            remediated_pairs += sum(1 for k in mine if FIA in k.split("|") or PNA in k.split("|"))
    rec.add("ST.06", "co-occurrence (joint/a_only/b_only/joint_absence/Jaccard/phi/conditionals/units) for every "
            "pair at all 5 levels, incl. every pair with the two remediated subjects at SLAM and STAPLE prompt level",
            {"pairs": 703 * 3 + 528 * 2, "mismatches": 0}, {"pairs": total_pairs, "mismatches": total_mism})  # fmt: skip
    rec.note("ST.06.detail", detail)
    rec.note("ST.06.pairs_with_remediated_subjects_at_prompt_level", remediated_pairs)
    # support grid
    f = keyed(P3 / "subject_support_grid.csv")
    mine_grid = {s: {f"students_n_ge_{e}_days_ge_{d}": st["grid"][s][(e, d)] for e in E_LEVELS for d in D_LEVELS} for s in ids}
    cmp = compare_rows(mine_grid, f)
    rec.add("ST.07", "support grid (students meeting exposures AND active days jointly), 38 x 16 cells",
            {"cells": 608, "mismatches": 0}, {"cells": cmp["cells_compared"], "mismatches": cmp["mismatches"] + len(cmp["key_differences"])})  # fmt: skip
    grid_ok = all(st["grid"][s][(e, d)] >= st["grid"][s][(e2, d2)] for s in ids for e in E_LEVELS for d in D_LEVELS
                  for e2 in E_LEVELS for d2 in D_LEVELS if e2 >= e and d2 >= d)  # fmt: skip
    rec.add("ST.08", "support grid is monotone non-increasing in both thresholds", True, grid_ok)
    # sensitivity grid
    ucov = UnionCoverage(st, ctx.bank)
    sens = sensitivity(st, tax, ucov)
    f = keyed(P3 / "sensitivity_analysis.csv", key=lambda r: "|".join(r[k] for k in GRID))
    mine_s = {"|".join(str(x) for x in k): v for k, v in sens.items()}
    cmp = compare_rows(mine_s, f)
    rec.add("ST.09", "144-cell sensitivity grid: completeness and every recomputed value",
            {"cells": 144, "file_rows": 144, "mismatches": 0},
            {"cells": len(sens), "file_rows": len(f), "mismatches": cmp["mismatches"] + len(cmp["key_differences"])})  # fmt: skip
    rec.note("ST.09.detail", cmp)
    mono = monotonicity(sens)
    rec.add("ST.10", "monotonicity: raising any one threshold never increases retained training/shared (or bank) subjects",
            {"comparisons": 408, "violations": 0, "bank_violations": 0}, mono)  # fmt: skip
    smj = read_json(P3 / "sensitivity_monotonicity.json")
    rec.add("ST.11", "sensitivity_monotonicity.json agrees with the recomputation",
            [144, 408, 0, 0], [smj["cells"], smj["monotonicity_g5_definition"]["comparisons"],
                               smj["monotonicity_g5_definition"]["violations"], smj["extra_bank_monotonicity_violations"]])  # fmt: skip
    rec.add("ST.12", "phase-5 sensitivity grid and support grid are byte-identical to phase 3",
            [sha_file(P3 / "sensitivity_analysis.csv"), sha_file(P3 / "subject_support_grid.csv")],
            [sha_file(P5 / "sensitivity_analysis.csv"), sha_file(P5 / "subject_support_grid.csv")])  # fmt: skip
    # denominators: events are never counted as items
    n = st["n"]
    den_ok = all(st["cov"][s]["slam_exercises"] <= n["i1"] and st["cov"][s]["slam_prompts"] <= n["p1"]
                 and st["cov"][s]["slam_events"] <= n["e1"] and st["conc"][s]["total_exposures"] == st["cov"][s]["slam_events"]
                 for s in ids)  # fmt: skip
    units = {lvl: {r["units"] for r in read_csv(P3 / f"cooccurrence_{lvl}.csv")} for lvl in
             ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt", "STAPLE_exercise")}  # fmt: skip
    rec.add("ST.13", "correct denominators: prompts 5,098 / items 9,581 / events 535,638 / STAPLE 5,000 units; "
            "exposures == events per subject; items <= 9,581",
            {"SLAM_prompt": ["5098"], "SLAM_exercise": ["9581"], "SLAM_event": ["535638"], "STAPLE_prompt": ["5000"],
             "STAPLE_exercise": ["5000"], "per_subject_bounds": True},
            {**{k: sorted(v) for k, v in units.items()}, "per_subject_bounds": den_ok})  # fmt: skip

    # scenario membership under the three reliability inputs
    pem = keyed(P5 / "preliminary_eligibility_matrix.csv")
    tag = {"i_carryover_g5": "i", "ii_reassessed": "ii", "iii_retrospective_mechanical": "iii"}
    flags = {inp: {s: {"SLAM": norm_flag(pem[s][f"reliability_slam_{tag[inp]}"]),
                       "STAPLE": norm_flag(pem[s][f"reliability_staple_{tag[inp]}"])} for s in ids} for inp in INPUTS}  # fmt: skip
    g5rel = keyed(G5_SAN / "subject_reliability.csv")
    retro = keyed(P3 / "subject_reliability_retrospective.csv")
    rec.add("ST.14", "reliability input (i) equals the G5 flags; (iii) equals the phase-3 retrospective flags",
            [True, True],
            [all(flags["i_carryover_g5"][s] == {"SLAM": norm_flag(g5rel[s]["SLAM_reliability_flag"]),
                                                 "STAPLE": norm_flag(g5rel[s]["STAPLE_reliability_flag"])} for s in ids),
             all(flags["iii_retrospective_mechanical"][s] == {"SLAM": norm_flag(retro[s]["SLAM_reliability_flag"]),
                                                               "STAPLE": norm_flag(retro[s]["STAPLE_reliability_flag"])} for s in ids)])  # fmt: skip
    diff_ii = sorted(f"{s}@{p}:{flags['i_carryover_g5'][s][p]}->{flags['ii_reassessed'][s][p]}" for s in ids for p in ("SLAM", "STAPLE")
                     if flags["i_carryover_g5"][s][p] != flags["ii_reassessed"][s][p])  # fmt: skip
    rec.add("ST.15", "reliability input (ii) differs from (i) only in the two remediated pairs, set to MINOR_CONCERNS",
            [f"{FIA}@SLAM:SEMANTIC_REVIEW_REQUIRED->MINOR_CONCERNS", f"{PNA}@STAPLE:SEMANTIC_REVIEW_REQUIRED->MINOR_CONCERNS"],
            diff_ii)  # fmt: skip
    memb = read_json(P5 / "scenario_membership_by_reliability_input.json")
    statuses: dict[str, dict[str, dict[str, dict[str, str]]]] = {
        inp: {sc: scenario_statuses(st, tax, flags[inp], sc) for sc in SCENARIOS} for inp in INPUTS}
    ctx._cache["statuses"] = statuses
    lists_ok: dict[str, bool] = {}
    counts_ok: dict[str, bool] = {}
    cov_ok: dict[str, bool] = {}
    for inp in INPUTS:
        for sc in SCENARIOS:
            stat = statuses[inp][sc]
            lists_ok[f"{inp}/{sc}"] = scenario_lists(stat) == memb["lists"][inp][sc]
            cnt = scenario_counts(stat)
            counts_ok[f"{inp}/{sc}"] = cnt == memb["g52r"][inp][sc] and sum(cnt[k] for k in ("shared", "slam_only", "bank_only", "review", "insufficient")) == 38
            tr = frozenset(scenario_lists(stat)["training_candidates"])
            sh = frozenset(scenario_lists(stat)["shared_candidates"])
            mine_cov = {"training": ucov.slam(tr), "shared": {**ucov.slam(sh), "staple_exercise_coverage": ucov.staple(sh)}}
            theirs = memb["coverage"][inp][sc]
            cov_ok[f"{inp}/{sc}"] = all(abs(mine_cov[g][k] - theirs[g][k]) < 1e-12 for g in theirs for k in theirs[g])
    rec.add("ST.16", "scenario A/B/C membership lists recomputed under the three reliability inputs equal the file",
            {k: True for k in lists_ok}, lists_ok)  # fmt: skip
    rec.add("ST.17", "scenario counts (training/shared/slam_only/bank_only/review/insufficient) recomputed, partition of 38",
            {k: True for k in counts_ok}, counts_ok)  # fmt: skip
    rec.add("ST.18", "scenario union coverage (training and shared, unique units) recomputed", {k: True for k in cov_ok}, cov_ok)
    rec.note("ST.17.recomputed_counts", {inp: {sc: scenario_counts(statuses[inp][sc]) for sc in SCENARIOS} for inp in INPUTS})
    # per-subject matrices of phase 5 (primary input ii and the variants)
    mism: list[str] = []
    for s in ids:
        for inp in INPUTS:
            for sc in SCENARIOS:
                if pem[s][f"{sc}_{tag[inp]}"] != statuses[inp][sc][s]["shared_operational"]:
                    mism.append(f"{s}:{sc}_{tag[inp]}")
        b = statuses["ii_reassessed"]["B_intermediate"][s]
        for col, k in (("preliminary_training_eligibility", "supervised_training"),
                       ("preliminary_evaluation_eligibility", "predictive_evaluation"),
                       ("preliminary_bank_eligibility", "recommendation_bank"), ("category", "shared_operational")):
            if pem[s][col] != b[k]:
                mism.append(f"{s}:{col}")
    rec.add("ST.19", "preliminary_eligibility_matrix.csv: 9 scenario x input columns and the B/(ii) preliminary "
            "statuses for all 38 subjects", 0, len(mism))  # fmt: skip
    rec.note("ST.19.mismatches", mism[:20])
    num_mism: list[str] = []
    for s in ids:
        mine_row = {
            "slam_prompts": st["cov"][s]["slam_prompts"], "slam_items": st["cov"][s]["slam_exercises"],
            "staple_prompts": st["cov"][s]["staple_prompts"], "staple_items": st["cov"][s]["staple_exercises"],
            "slam_events": st["cov"][s]["slam_events"], "slam_students": st["cov"][s]["slam_students"],
            "students_ge5_exposures": st["expo"][s]["students_ge_5_exposures"],
            "frac_students_ge5_exposures": round(st["expo"][s]["students_ge_5_exposures"] / 1815, 6),
            "students_ge3_active_days": st["temporal"][s]["students_ge_3_active_days"],
            "frac_students_ge3_active_days": round(st["temporal"][s]["students_ge_3_active_days"] / 1815, 6),
            "students_ge5_exposures_and_ge3_days": st["grid"][s][(5, 3)],
            "students_ge10_exposures_and_ge5_days": st["grid"][s][(10, 5)],
            "h10_students_prior_and_future": st["horizon"][s]["H10_students_with_prior_and_future_exposure_position"],
        }  # fmt: skip
        for k, v in mine_row.items():
            fv = pem[s][k]
            if isinstance(v, float):
                if abs(float(fv) - v) > 6e-7:
                    num_mism.append(f"{s}:{k}")
            elif fv != str(v):
                num_mism.append(f"{s}:{k}")
        for k, mk in (("n_eff_concentration_index", "n_eff_concentration"), ("top1pct_share", "top1pct_students_share"),
                      ("top5pct_share", "top5pct_students_share"), ("top10pct_share", "top10pct_students_share")):
            v2 = st["conc"][s][mk]
            if not cell_equal(pem[s][k], v2):
                num_mism.append(f"{s}:{k}")
        if not cell_equal(pem[s]["active_days_median_exposed"], st["temporal"][s]["active_days_median"]):
            num_mism.append(f"{s}:active_days_median_exposed")
    rec.add("ST.20", "preliminary_eligibility_matrix.csv numeric evidence columns recomputed (fractions over 1,815)", 0,
            len(num_mism))  # fmt: skip
    rec.note("ST.20.mismatches", num_mism[:20])
    dm_mism: list[str] = []
    for inp, d in (("ii_reassessed", P5), ("i_carryover_g5", P5 / "reliability_variants/i_carryover_g5"),
                   ("iii_retrospective_mechanical", P5 / "reliability_variants/iii_retrospective_mechanical")):
        dm = keyed(d / "subject_decision_matrix.csv")
        pes = read_json(d / "proposed_eligibility_scenarios.json")
        for s in ids:
            for sc in SCENARIOS:
                for k in ("supervised_training", "predictive_evaluation", "recommendation_bank", "shared_operational"):
                    if dm[s][f"{sc}_{k}"] != statuses[inp][sc][s][k]:
                        dm_mism.append(f"{inp}:{s}:{sc}_{k}")
        for sc in SCENARIOS:
            want = scenario_lists(statuses[inp][sc])
            for k, v in want.items():
                if pes["scenarios"][sc][k] != v:
                    dm_mism.append(f"{inp}:{sc}:{k}")
    rec.add("ST.21", "subject_decision_matrix.csv and proposed_eligibility_scenarios.json (primary + 2 variants): every "
            "status / list recomputed", 0, len(dm_mism))  # fmt: skip
    rec.note("ST.21.mismatches", dm_mism[:20])


def s40_artefacts(rec: Recorder, ctx: Ctx) -> None:
    ann = ctx.ann
    cur = {
        "annotation_fingerprints.A1.record_fingerprint": fp(sorted(ann["A1"]["ofps"])),
        "annotation_fingerprints.A2.record_fingerprint": fp(sorted(ann["A2"]["ofps"])),
        "annotation_fingerprints.A1.subject_set_fingerprint": REF["a1_subject_set_fp"],
        "annotation_fingerprints.A2.subject_set_fingerprint": REF["a2_subject_set_fp"],
        "partition_protocol_fingerprint": read_json(PROTOCOL)["semantic_fingerprint"]["value"],
        "taxonomy.sha256": hashlib.sha256((TAXONOMY_DIR / "shared_taxonomy.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
    }  # fmt: skip
    reg = read_csv(P3 / "stale_reconciliation_register.csv")
    orig = read_csv(ROOT / "data/processed/m1_1_c064_g51r1/sanitized/downstream_stale_register.csv")
    rec.add("R.01", "stale register: 55 rows, every original (G5.1-R.1) row present with its original status",
            {"rows": 55, "original_rows": 55, "missing": [], "status_changed": []},
            {"rows": len(reg), "original_rows": len(orig),
             "missing": sorted({o["artefact"] for o in orig} - {r["original_artefact"] for r in reg}),
             "status_changed": sorted(o["artefact"] for o in orig
                                      for r in reg if r["original_artefact"] == o["artefact"] and r["original_status"] != o["status"])})  # fmt: skip
    disp = Counter(r["disposition"] for r in reg)
    rec.add("R.02", "dispositions REGENERATED/SUPERSEDED/HISTORICAL_ONLY/DEFERRED/PENDING/STILL_STALE = 24/7/23/1/0/0",
            {"REGENERATED": 24, "SUPERSEDED": 7, "HISTORICAL_ONLY": 23, "DEFERRED_WITH_JUSTIFICATION": 1,
             "PENDING_PHASE5": 0, "STILL_STALE": 0},
            {k: disp.get(k, 0) for k in ("REGENERATED", "SUPERSEDED", "HISTORICAL_ONLY", "DEFERRED_WITH_JUSTIFICATION",
                                          "PENDING_PHASE5", "STILL_STALE")})  # fmt: skip
    bad_regen = []
    bad_orig = []
    bad_dep = []
    for r in reg:
        if r["replacement_path"] and r["new_sha256"] and r["disposition"] in ("REGENERATED", "SUPERSEDED"):
            p = ROOT / r["replacement_path"]
            if not p.is_file() or sha_file(p) != r["new_sha256"]:
                bad_regen.append(r["original_artefact"])
        op = ROOT / r["original_artefact"]
        if r["original_sha256"] and op.is_file() and sha_file(op) != r["original_sha256"]:
            bad_orig.append(r["original_artefact"])
        if r["disposition"] == "REGENERATED" and r["dependency_fingerprints"]:
            dep = json.loads(r["dependency_fingerprints"])
            if any(cur.get(k, v) != v for k, v in dep.items()) or not dep:
                bad_dep.append(r["original_artefact"])
    regen = [r for r in reg if r["disposition"] == "REGENERATED"]
    rec.add("R.03", "every REGENERATED/SUPERSEDED replacement exists and its recorded sha256 matches the file", [], bad_regen)
    rec.add("R.04", "historical originals untouched (recorded original_sha256 equals the current file)", [], bad_orig)
    rec.add("R.05", "no REGENERATED artefact depends on a fingerprint different from the current annotation/protocol/"
            "taxonomy fingerprints", {"regenerated": 24, "with_dependency_fingerprints": 24, "stale_dependency": []},
            {"regenerated": len(regen), "with_dependency_fingerprints": sum(1 for r in regen if r["dependency_fingerprints"]),
             "stale_dependency": bad_dep})  # fmt: skip
    # dependencies.json of phase 3 / phase 5 / residual
    for tag, d in (("phase3", P3), ("phase5", P5)):
        dep = read_json(d / "dependencies.json")
        files = {p.name: sha_file(p) for p in sorted(d.iterdir()) if p.is_file() and p.name != "dependencies.json"}
        rec.add(f"R.06.{tag}", f"{tag} dependencies.json: every sanitized file hash, the count and the files fingerprint",
                {"files": dep["sanitized_files"]["files"], "count": dep["sanitized_files"]["count"],
                 "fingerprint": dep["sanitized_files"]["fingerprint"]},
                {"files": files, "count": len(files), "fingerprint": fp(sorted(files.items()))})  # fmt: skip
        rec.add(f"R.07.{tag}", f"{tag} dependencies.json annotation/partition/store/taxonomy fingerprints are current",
                [REF["a1_record_fp"], REF["a2_record_fp"], REF["db_logical_fp"], 145, REF["protocol_fp"], REF["store_sha256"],
                 REF["taxonomy_sha256"]],
                [dep["annotation_fingerprints"]["A1"]["record_fingerprint"], dep["annotation_fingerprints"]["A2"]["record_fingerprint"],
                 dep["annotation_fingerprints"]["database_logical_fingerprint"], dep["annotation_fingerprints"]["record_revisions"],
                 dep["partition_protocol_fingerprint"], dep["store_physical_sha256"], dep["taxonomy"]["sha256"]])  # fmt: skip
    d3 = read_json(P3 / "dependencies.json")
    code = d3["code"]
    rp = ROOT / "src/buildarticle/data/c064/g52r/recompute.py"
    rec.add("R.08", "phase3 recompute.py: recorded post-run hash equals the current file; run-time hash differs "
            "(post-run change disclosed by the orchestrator note)",
            {"current_matches": True, "run_hash_differs": True, "note_present": True},
            {"current_matches": code["recompute_py_sha256_current"] == sha_file(rp),
             "run_hash_differs": code["recompute_py_sha256_at_run"] != code["recompute_py_sha256_current"],
             "note_present": "after the full run" in code.get("post_run_code_change", "")})  # fmt: skip
    # The note says only reliability_reconciliation.md was regenerated after the run: every other file written by
    # g52r code must predate the run end (mtime), apart from the phase-4 stale register files and dependencies.json.
    fin_ts = dt.datetime.fromisoformat(d3["run"]["finished_at"]).timestamp() + 5
    code_names: set[str] = set()
    for mod in ("recompute.py", "stale.py"):
        tree = ast.parse((ROOT / "src/buildarticle/data/c064/g52r" / mod).read_text(encoding="utf-8"))
        code_names |= {lit.rsplit("/", 1)[-1] for lit, _ in path_literals(tree)}
    late = sorted(p.name for p in P3.iterdir() if p.is_file() and p.stat().st_mtime > fin_ts)
    late_code = [x for x in late if x in code_names]
    allowed_late = {"dependencies.json", "reliability_reconciliation.md", "stale_reconciliation_register.csv",
                    "stale_reconciliation_summary.json"}  # fmt: skip
    rec.add("R.09", "phase3 note accuracy: among files written by g52r code, only reliability_reconciliation.md (plus the "
            "phase-4 stale register files and dependencies.json) changed after the recompute run finished",
            sorted(allowed_late), late_code, ok=set(late_code) <= allowed_late)  # fmt: skip
    rec.note("R.09.post_run_files_not_written_by_g52r_code(hashed in dependencies.json)",
             {x: x in read_json(P3 / "dependencies.json")["sanitized_files"]["files"] for x in late if x not in code_names})  # fmt: skip
    rel_json = read_json(P3 / "reliability_reconciliation.json")
    rec.note("R.09.reliability_reconciliation_json_keys", sorted(rel_json)[:20])
    d5 = read_json(P5 / "dependencies.json")
    vol = ("dependencies.json", "stale_reconciliation_register.csv", "stale_reconciliation_summary.json")
    ev = {p.name: sha_file(p) for p in sorted(P3.iterdir()) if p.is_file() and p.name not in vol}
    vdir = P5 / "reliability_variants"
    vh = {p.relative_to(vdir).as_posix(): sha_file(p) for p in sorted(vdir.rglob("*")) if p.is_file()}
    rec.add("R.10", "phase5 dependencies: phase3 evidence fingerprint, membership sha256, variants fingerprint, draft fp",
            [d5["phase3_evidence_fingerprint"], d5["phase5_membership_sha256"], d5["variants"]["fingerprint"], d5["variants"]["files"],
             d5["draft_manifest_semantic_fingerprint"]],
            [fp(sorted(ev.items())), sha_file(P5 / "scenario_membership_by_reliability_input.json"), fp(sorted(vh.items())), len(vh),
             REF["draft_fp"]])  # fmt: skip
    rec.note("R.10.phase3_sanitized_fingerprint_at_phase5_start(historical, not recomputable)", d5["phase3_sanitized_fingerprint"])
    dres = read_json(RES / "sanitized/dependencies.json")
    code_ok = {k: sha_file(ROOT / k) == v for k, v in dres["code"].items()}
    out_ok = {k: sha_file(ROOT / k) == v for k, v in dres["outputs"].items()}
    in_ok = {k: sha_file(ROOT / k) == v for k, v in dres["inputs"].items() if og.violation_of(k) is None}
    rec.add("R.11", "residual dependencies.json: code, non-outcome inputs and outputs hash as recorded",
            {**{k: True for k in code_ok}, **{k: True for k in out_ok}, **{k: True for k in in_ok}},
            {**code_ok, **out_ok, **in_ok})  # fmt: skip
    # frozen policy manifest
    pol = read_json(POLICY)
    draft = read_json(P5 / "preliminary_policy_manifest_DRAFT.json")
    excl = ("semantic_fingerprint", "generated_at", "operational")
    rec.add("R.12", "frozen policy: status PRELIMINARY_FROZEN; semantic fp recomputes; draft fp recomputes from the DRAFT",
            ["PRELIMINARY_FROZEN", REF["policy_fp"], REF["policy_fp"], REF["draft_fp"], REF["draft_fp"], REF["draft_fp"], "PROPOSED_NOT_FROZEN"],
            [pol["status"], pol["semantic_fingerprint"]["value"], fp({k: v for k, v in pol.items() if k not in excl}),
             pol["semantic_fingerprint"]["draft_value"], draft["semantic_fingerprint"]["value"],
             fp({k: v for k, v in draft.items() if k not in excl}), draft["status"]])  # fmt: skip
    same = [k for k in draft if k not in excl and k != "status" and pol.get(k) != draft[k]]
    rec.add("R.13", "frozen manifest = DRAFT content + status + researcher_approval (no other key changed)", [], same)
    gate2 = G52R / "phase5/researcher_gate2_answer.txt"
    ga = pol["researcher_approval"]
    orch = read_json(paths.ORCHESTRATION_MANIFEST)
    rec.add("R.14", "approval record: sha256 of the Gate-2 answer file; approves the draft fingerprint; APPROVED",
            [sha_file(gate2), sha_file(gate2), REF["draft_fp"], "APPROVED"],
            [ga["verbatim_answer_sha256"], orch["phases"]["researcher_gate_2"]["record_sha256"], ga["approved_semantic_fingerprint"],
             ga["decision"]])  # fmt: skip
    text = gate2.read_text(encoding="utf-8")
    dec = ga["decisions"]
    pairs_ = {
        "scenario": (dec["scenario"] == "B_intermediate", "Scenario B" in text and '"B + MINOR_CONCERNS' in text),
        "reliability_input": (dec["reliability_input"].startswith("ii_reassessed"), "reliability input ii" in text),
        "habias": (dec["habias"].startswith("keep unlabelled"), "Keep unlabelled" in text),
        "passive_voice": (dec["passive_voice"] == "BANK_ONLY", "passive_voice BANK_ONLY" in text),
        "attributive_adjective": (dec["attributive_adjective"].startswith("SLAM-only"), "attributive_adjective SLAM-only" in text),
        "c063_exposure": (dec["c063_exposure"].startswith("disclose and keep"), "Disclose, keep student" in text),
    }
    rec.add("R.15", "every recorded decision matches the verbatim Gate-2 answer text",
            {k: [True, True] for k in pairs_}, {k: list(v) for k, v in pairs_.items()})  # fmt: skip
    st = ctx.stats
    statuses = ctx._cache.get("statuses")
    b2 = statuses["ii_reassessed"]["B_intermediate"] if statuses else {}
    disp_ok = {s: pol["dispositions"].get(s) == {"training": b2[s]["supervised_training"], "evaluation": b2[s]["predictive_evaluation"],
                                                  "bank": b2[s]["recommendation_bank"], "category": b2[s]["shared_operational"]}
               for s in st["ids"]} if b2 else {}  # fmt: skip
    rec.add("R.16", "frozen dispositions for all 38 subjects equal the independent B/(ii) recomputation; lists and counts too",
            {"subjects": 38, "all_equal": True, "lists_equal": True, "counts_equal": True},
            {"subjects": len(pol["dispositions"]), "all_equal": bool(disp_ok) and all(disp_ok.values()),
             "lists_equal": bool(b2) and pol["lists"] == scenario_lists(b2),
             "counts_equal": bool(b2) and pol["counts"] == scenario_counts(b2)})  # fmt: skip
    rec.add("R.17", "frozen thresholds equal the G5 scenario B definition; reliability flags equal input (ii)",
            [{"min_students": 100, "min_exposures_per_student": 5, "min_active_days": 3, "min_staple_exercises": 25,
              "semantic_gate": "SEMANTIC_REVIEW_REQUIRED flag blocks candidacy", "concentration_gate": None}, True],
            [pol["thresholds"], all({p: norm_flag(v) for p, v in pol["reliability_flags"][s].items()}
                                    == {p: norm_flag(v) for p, v in read_flags_ii(s).items()} for s in st["ids"])])  # fmt: skip
    rec.add("R.18", "non-definitive framing: does_not_establish (definitive eligibility, outcome support, training "
            "authorisation) and subject_to present",
            True, any("definitive" in x for x in pol["does_not_establish"]) and any("train" in x for x in pol["does_not_establish"])
            and any("outcome" in x for x in pol["does_not_establish"]) and bool(pol.get("subject_to")))  # fmt: skip
    rec.add("R.19", "frozen manifest dependencies are current (annotation, protocol, store, taxonomy, membership sha)",
            [REF["a1_record_fp"], REF["a2_record_fp"], REF["db_logical_fp"], REF["protocol_fp"], REF["store_sha256"], REF["taxonomy_sha256"],
             sha_file(P5 / "scenario_membership_by_reliability_input.json")],
            [pol["dependencies"]["annotation_fingerprints"]["A1"]["record_fingerprint"],
             pol["dependencies"]["annotation_fingerprints"]["A2"]["record_fingerprint"],
             pol["dependencies"]["annotation_fingerprints"]["database_logical_fingerprint"],
             pol["dependencies"]["partition_protocol_fingerprint"], pol["dependencies"]["store_physical_sha256"],
             pol["dependencies"]["taxonomy"]["sha256"], pol["dependencies"]["phase5_membership_sha256"]])  # fmt: skip
    # control reproduction claims
    cr = read_json(P3 / "control_reproduction.json")
    cr_bad = []
    for t, v in cr["tables"].items():
        cf = G52R / "phase3/restricted/control_pre_g51r/tables" / t
        gf = G5_SAN / t
        if not (v["control_sha256"] == v["g5_sha256"] and cf.is_file() and gf.is_file()
                and sha_file(cf) == v["control_sha256"] and sha_file(gf) == v["g5_sha256"]):
            cr_bad.append(t)
    rec.add("R.20", "control reproduction: 25 G5 tables byte-identical (control file and G5 original re-hashed)",
            {"tables": 25, "bad": []}, {"tables": len(cr["tables"]), "bad": cr_bad})  # fmt: skip
    ba = read_csv(P3 / "before_after_g5_vs_g52r.csv")
    ch = [r for r in ba if r["changed"] == "true"]
    bas = read_json(P3 / "before_after_summary.json")
    per = bas["per_table"]
    ch_by_table = Counter(r["table"] for r in ch)
    n_pairs = {"SLAM": 703, "STAPLE": 528}
    if "stats" in ctx._cache:
        n_pairs = {"SLAM": math.comb(len(ctx.tax["app"]["es"]), 2), "STAPLE": math.comb(len(ctx.tax["app"]["en"]), 2)}
    cooc_ok = all(per[t]["cells_compared"] == n_pairs[t.split("_")[1]] * 12 for t in per if t.startswith("cooccurrence_"))
    rec.add("R.21", "before/after: 49,059 compared cells (sum of per-table), 1,666 changed rows in the CSV, 0 unexplained, "
            "per-table changed counts agree, co-occurrence compared cells = recomputed pairs x 12",
            {"cells_sum_per_table": 49059, "summary_cells": 49059, "changed_rows": 1666, "summary_changed": 1666,
             "unexplained": 0, "per_table_changed_agree": True, "cooccurrence_cells_agree": True},
            {"cells_sum_per_table": sum(v["cells_compared"] for v in per.values()), "summary_cells": bas["cells_compared"],
             "changed_rows": len(ch), "summary_changed": bas["cells_changed"],
             "unexplained": sum(1 for r in ch if "UNEXPLAINED" in r["attribution"].upper() or not r["attribution"]),
             "per_table_changed_agree": all(ch_by_table.get(t, 0) == v["cells_changed"] for t, v in per.items()),
             "cooccurrence_cells_agree": cooc_ok})  # fmt: skip
    rec.note("R.21.changed_by_attribution", dict(Counter(r["attribution"] for r in ch)))


def read_flags_ii(s: str) -> dict[str, str]:
    row = {r["subject_id"]: r for r in read_csv(P5 / "preliminary_eligibility_matrix.csv")}[s]
    return {"SLAM": row["reliability_slam_ii"], "STAPLE": row["reliability_staple_ii"]}


HEX64 = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
HEX32 = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
EVENT_ID = re.compile(r"slam\.[a-z]{2}_[a-z]{2}\.a\.[A-Za-z0-9_\-]{4,}")
ABS_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:(?:\\\\|\\|/)(?=[A-Za-z])|(?<![A-Za-z0-9.])/(?:Users|home)/")


def outcome_column(name: str) -> tuple[bool, bool]:
    """(is_outcome_like, allowlisted_annotation_vocabulary)."""
    low = name.lower()
    stripped = low
    for tok in ANNOTATION_VOCABULARY:
        stripped = stripped.replace(tok, "")
    hit = any(w in low for w in OUTCOME_COLUMN_WORDS)
    return hit and any(w in stripped for w in OUTCOME_COLUMN_WORDS), hit and not any(w in stripped for w in OUTCOME_COLUMN_WORDS)


def s50_sanitized(rec: Recorder, ctx: Ctx) -> None:
    prompt_keys = ctx.ann["all_prompt_keys"]
    rows = ctx.split_rows
    refs = {r["student_ref"] for r in rows}
    gks = {r["group_key"] for r in rows}
    files = sorted(p for d in G52R.glob("*/sanitized") for p in d.rglob("*") if p.is_file())
    findings: dict[str, list[str]] = defaultdict(list)
    other_hex32: Counter[str] = Counter()
    allow_hits: set[str] = set()
    scanned = 0

    def scan_text(name: str, text: str) -> None:
        for m in HEX64.findall(text):
            if m in prompt_keys:
                findings["prompt_key_64hex"].append(name)
                break
        for m in HEX32.findall(text):
            if m in refs or m in gks:
                findings["student_ref_or_group_key"].append(name)
                break
            other_hex32[name] += 1
        if EVENT_ID.search(text):
            findings["event_id"].append(name)
        ab = ABS_PATH.search(text)
        if ab is not None:
            findings["absolute_path"].append(f"{name}: {ab.group(0)!r}")

    def scan_csv_header(name: str, text: str) -> None:
        header = next(csv.reader(io.StringIO(text)), [])
        for col in header:
            bad, allowed = outcome_column(col)
            if bad:
                findings["outcome_like_column"].append(f"{name}:{col}")
            if allowed:
                allow_hits.add(col)

    for p in files:
        name = rel(p)
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                for mem in z.namelist():
                    data = z.read(mem)
                    try:
                        text = data.decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    scanned += 1
                    scan_text(f"{name}!{mem}", text)
                    if mem.endswith(".csv"):
                        scan_csv_header(f"{name}!{mem}", text)
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings["undecodable"].append(name)
            continue
        scanned += 1
        scan_text(name, text)
        if p.suffix == ".csv":
            scan_csv_header(name, text)
    rec.add("SAN.01", "all g52r sanitized/ files (incl. c063 sanitized zip members) carry no store prompt key, split-v1 "
            "student_ref/group_key, event id, absolute path or outcome-like column",
            {}, dict(findings))  # fmt: skip
    rec.note("SAN.files_scanned", {"files": len(files), "text_units_scanned": scanned})
    rec.note("SAN.allowlisted_annotation_vocabulary_columns", sorted(allow_hits))
    rec.note("SAN.other_32hex_tokens_by_file(not student refs or group keys)", dict(other_hex32))


def s60_residual(rec: Recorder, ctx: Ctx) -> None:
    """Guard behaviour (subject under test). Runs OUTSIDE the verifier's own audit context."""
    inv = read_json(RES / "sanitized/outcome_source_inventory.json")
    by_src: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in inv["files"]:
        by_src[f["source_id"]].append(f)
    probes: dict[str, list[str]] = {}
    for src in og.REGISTRY:
        if src.kind == "tree":
            base = src.pattern + "/probe.jsonl.gz"
        elif src.kind == "file":
            base = src.pattern
        else:
            base = "data/qa_probe_dir/" + src.pattern.replace("*", "probe")
        cands = [base] + ([by_src[src.source_id][0]["path"]] if by_src.get(src.source_id) else [])
        variants: list[str] = []
        for c in cands:
            variants += [c, c.replace("/", "\\"), str(ROOT / c), str(ROOT / c).upper(), "datasets/../" + c,
                         "./" + c, (str(ROOT) + "/data/../" + c).replace("\\", "/")]
        probes[src.source_id] = variants
    not_refused: list[str] = []
    n = 0
    for sid, vs in probes.items():
        for v in vs:
            n += 1
            try:
                og.guard_c064_path(v)
                not_refused.append(f"{sid}: {v}")
            except og.OutcomeAccessViolation:
                pass
    rec.add("RES.01", "guard refuses every registered source (>=1 probe per registry entry, plus a real inventory path "
            "when present; both separators, absolute, upper case, '..' and './' variants)",
            {"registry_entries": 20, "not_refused": []}, {"registry_entries": len(probes), "not_refused": not_refused})  # fmt: skip
    rec.note("RES.01.probes_tested", n)
    allowed = [G1_EVENTS, STORE]
    allowed_v = [str(p) for p in allowed] + [rel(p) for p in allowed] + [rel(p).replace("/", "\\") for p in allowed]
    refused_allowed = []
    for v in allowed_v:
        try:
            og.guard_c064_path(v)
        except og.OutcomeAccessViolation:
            refused_allowed.append(v)
    rec.add("RES.02", "guard allows the G1 training events file and the production store", [], refused_allowed)
    tmp = Path(tempfile.mkdtemp(prefix="g52r_qa_"))
    try:
        key_glob = og.source("key_files").pattern
        fake = tmp / key_glob.replace("*", "probe")
        res_fake = audit_open(fake)
        aggr = sorted((f for f in inv["files"] if f["granularity"] == "aggregate" and Path(ROOT / f["path"]).is_file()),
                      key=lambda f: f["size"])  # fmt: skip
        real = ROOT / aggr[0]["path"] if aggr else fake
        res_real = audit_open(real)
        db_glob = og.source("c0_identity_db").pattern
        fake_db = tmp / db_glob.replace("*", "probe")
        res_db = "no exception"
        with og.outcome_audit():
            try:
                cx = sqlite3.connect("file:" + fake_db.as_posix() + "?mode=ro", uri=True)
                cx.close()
                res_db = "connected"
            except og.OutcomeAccessViolation:
                res_db = "OutcomeAccessViolation"
            except sqlite3.Error as exc:
                res_db = f"sqlite3 {type(exc).__name__} (hook did not fire)"
        free = tmp / "free.txt"
        free.write_text("x", encoding="utf-8")
        with og.outcome_audit():
            ok_free = free.read_text(encoding="utf-8") == "x"
        rec.add("RES.03", "outcome_audit(): open of a registered path (non-existent probe and a real aggregate source) and "
                "sqlite3.connect of a registered identity-store name raise before any read; unregistered files open; "
                "inert outside the block",
                {"open_probe": "OutcomeAccessViolation", "open_real": "OutcomeAccessViolation", "sqlite_connect": "OutcomeAccessViolation",
                 "unregistered_open": True, "inactive_after": False},
                {"open_probe": res_fake, "open_real": res_real, "sqlite_connect": res_db, "unregistered_open": ok_free,
                 "inactive_after": og.audit_active()})  # fmt: skip
        rec.note("RES.03.real_registered_path_probed(no byte read)", rel(real))
        # SQLite metadata helper on a synthetic DB
        dbp = tmp / "synthetic_metadata.sqlite3"
        w = sqlite3.connect(dbp)
        w.execute("CREATE TABLE source_item_map(item_id TEXT, outcome INTEGER)")
        w.execute("CREATE TABLE events(event_id TEXT, y_label INTEGER, days REAL)")
        w.executemany("INSERT INTO source_item_map VALUES(?,?)", [("i1", 1), ("i2", 0)])
        w.execute("INSERT INTO events VALUES('e1', 1, 0.5)")
        w.commit()
        w.close()
        res: dict[str, str] = {}
        cx = og.open_identity_metadata(dbp)
        try:
            for label, sql in (("select_outcome", "SELECT outcome FROM source_item_map"),
                               ("select_star", "SELECT * FROM source_item_map"),
                               ("select_y_label", "SELECT y_label FROM events"),
                               ("select_where_outcome", "SELECT item_id FROM source_item_map WHERE outcome = 1"),
                               ("insert", "INSERT INTO source_item_map VALUES('i3', 1)"),
                               ("count", "SELECT count(*) FROM source_item_map"),
                               ("identifier", "SELECT item_id FROM source_item_map ORDER BY item_id"),
                               ("schema", "PRAGMA table_info(source_item_map)")):
                try:
                    out = cx.execute(sql).fetchall()
                    res[label] = "ok:" + str(len(out)) if label != "count" else f"ok:{out[0][0]}"
                except sqlite3.DatabaseError as exc:
                    res[label] = f"denied:{type(exc).__name__}"
        finally:
            cx.close()
        rec.add("RES.04", "SQLite metadata helper denies outcome columns (incl. SELECT * and WHERE) and writes; allows "
                "schema, COUNT(*) and identifier columns (synthetic DB in a temp dir)",
                {"select_outcome": "denied", "select_star": "denied", "select_y_label": "denied", "select_where_outcome": "denied",
                 "insert": "denied", "count": "ok:2", "identifier": "ok:2", "schema": "ok:2"},
                {k: (v.split(":")[0] if v.startswith("denied") else v) for k, v in res.items()})  # fmt: skip
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # inventory
    files = inv["files"]
    stat_bad = []
    for f in files:
        p = ROOT / f["path"]
        if not p.exists() or p.stat().st_size != f["size"]:
            stat_bad.append(f["path"])
    rec.add("RES.05", "inventory: 56 files exist with the recorded size (os.stat only); all now refused by the guard",
            {"files": 56, "size_or_missing": [], "not_blocked": [], "status_not_BLOCKED": []},
            {"files": len(files), "size_or_missing": stat_bad,
             "not_blocked": [f["path"] for f in files if og.violation_of(f["path"]) is None],
             "status_not_BLOCKED": [f["path"] for f in files if not str(f["new_guard_status"]).startswith("BLOCKED")]})  # fmt: skip
    sample = [f for f in sorted(files, key=lambda f: f["size"]) if f["granularity"] == "aggregate"
              and f["size"] <= 100 * 1024 * 1024 and not f.get("appledouble_stub")][:5]  # fmt: skip
    hashed = {f["path"]: sha_file(ROOT / f["path"]) == f["sha256"] for f in sample}
    rec.add("RES.06", "inventory sha256 re-hashed for a sample of <=5 small aggregate files (bytes hashed, never decoded)",
            {k: True for k in hashed}, hashed, ok=bool(hashed) and all(hashed.values()))  # fmt: skip
    reg_ids = [s["source_id"] for s in inv["registry"]]
    rec.add("RES.07", "inventory registry == outcome_guard.REGISTRY (20 sources, same patterns); summary counts consistent",
            {"ids": [s.source_id for s in og.REGISTRY], "patterns": [s.pattern for s in og.REGISTRY], "files": 56,
             "previously_unguarded_non_stub_files": 32},
            {"ids": reg_ids, "patterns": [s["pattern"] for s in inv["registry"]], "files": inv["summary"]["files"],
             "previously_unguarded_non_stub_files": inv["summary"]["previously_unguarded_non_stub_files"]})  # fmt: skip
    now = {rel(p) for _, p in og.registered_files()}
    rec.add("RES.08", "registered files currently on disk equal the inventory (no new unregistered copy appeared)",
            sorted(f["path"] for f in files), sorted(now))  # fmt: skip
    # C0.6.3 bundle and its sanitized replacement
    c63 = read_json(RES / "sanitized/c063_bundle_investigation.json")
    bpath = ROOT / c63["bundle"]["path"]
    bsha = sha_file(bpath)  # whole-file hash only; the bundle is never unpacked
    dres = read_json(RES / "sanitized/dependencies.json")
    rec.add("RES.09", "original C0.6.3 bundle sha256 unchanged (whole-file hash only)",
            [c63["bundle"]["sha256_before"], c63["bundle"]["sha256_after"], dres["inputs"][c63["bundle"]["path"]]], [bsha, bsha, bsha])  # fmt: skip
    san = c63["sanitized_replacement"]
    sp = ROOT / san["path"]
    alias_cols = []
    with zipfile.ZipFile(sp) as z:
        names = z.namelist()
        for mem in names:
            if mem.endswith(".csv"):
                head = next(csv.reader(io.StringIO(z.read(mem).decode("utf-8"))), [])
                alias_cols += [f"{mem}:{c}" for c in head
                               if "alias" in c.lower() or (og.is_outcome_column(c) and c != "label_tier")]  # fmt: skip
        slice_head = next(csv.reader(io.StringIO(z.read(c63["slice"]["member"]).decode("utf-8"))), [])
    rec.add("RES.10", "sanitized C0.6.3 zip: recorded sha/size/members, slice header without student/event alias or "
            "outcome columns, sanitization note present",
            {"sha256": san["sha256"], "size": san["size"], "members": san["members"], "slice_header": san["slice_header_after"],
             "alias_or_outcome_columns": [], "note": True},
            {"sha256": sha_file(sp), "size": sp.stat().st_size, "members": len(names), "slice_header": slice_head,
             "alias_or_outcome_columns": alias_cols, "note": san["added_member"] in names})  # fmt: skip
    rec.note("RES.10.label_tier", "label_tier is the C0.6.3 presence-annotation tier (linguistic label confidence), not a student outcome")


def audit_open(path: Path) -> str:
    with og.outcome_audit():
        try:
            fh = path.open("rb")
        except og.OutcomeAccessViolation:
            return "OutcomeAccessViolation"
        except OSError as exc:
            return f"{type(exc).__name__} (hook did not fire)"
        fh.close()  # opened without reading: the hook failed
        return "opened (hook did not fire)"


def s70_c063(rec: Recorder, ctx: Ctx) -> None:
    c63 = read_json(RES / "sanitized/c063_bundle_investigation.json")
    rows = read_csv(RES / "restricted/c063_slice_students.csv")
    split = ctx.split_rows
    resolved = []
    for r in rows:
        m = [s for s in split if s["track"] == r["track"] and s["student_ref"].startswith(r["student_ref8"])]
        resolved.append((r, m))
    unique = all(len(m) == 1 for _, m in resolved)
    agree = all(len(m) == 1 and m[0]["split"] == r["split_v1"] == r["split_in_bundle_column"] for r, m in resolved)
    by_split = Counter(r["split_v1"] for r in rows)
    ev_split: Counter[str] = Counter()
    for r in rows:
        ev_split[r["split_v1"]] += int(r["events"])
    en_es_held = [(r["split_v1"], int(r["events"])) for r in rows if r["track"] == "en_es" and r["split_v1"] != "train"]
    rec.add("C63.01", "slice student refs resolve uniquely in split-v1 (track + ref prefix) and the split agrees",
            {"students": 5, "unique": True, "split_agrees": True}, {"students": len(rows), "unique": unique, "split_agrees": agree})  # fmt: skip
    rec.add("C63.02", "students 2 train / 2 validation / 1 test; events 12/11/7; en_es held-out: 1 validation student, 6 events",
            {"students": c63["split_mapping"]["students_by_split"], "events": c63["split_mapping"]["events_by_split"],
             "en_es_heldout": [["validation", 6]], "expected_students": {"train": 2, "validation": 2, "test": 1}},
            {"students": {**dict(by_split), "UNRESOLVED": 0}, "events": {**dict(ev_split), "UNRESOLVED": 0},
             "en_es_heldout": [list(x) for x in en_es_held], "expected_students": {"train": 2, "validation": 2, "test": 1}},
            ok=dict(by_split) == {"train": 2, "validation": 2, "test": 1}
            and {**dict(by_split), "UNRESOLVED": 0} == c63["split_mapping"]["students_by_split"]
            and {**dict(ev_split), "UNRESOLVED": 0} == c63["split_mapping"]["events_by_split"]
            and en_es_held == [("validation", 6)]
            and c63["heldout_exposure"]["heldout_in_c064_slam_track"] == {"validation/en_es": {"events": 6, "students": 1}})  # fmt: skip
    rec.add("C63.03", "held-out totals: 3 students, 18 events", [3, 18],
            [sum(1 for r in rows if r["split_v1"] != "train"), sum(int(r["events"]) for r in rows if r["split_v1"] != "train")])  # fmt: skip
    pol = read_json(POLICY)
    proto = read_json(PROTOCOL)
    rec.add("C63.04", "Gate-2 decision recorded as disclose-keep and Policy B unchanged (protocol fp, status, policy)",
            [True, REF["protocol_fp"], "APPROVED_POLICY_B", "B", REF["protocol_fp"]],
            [pol["researcher_approval"]["decisions"]["c063_exposure"].startswith("disclose and keep"),
             proto["semantic_fingerprint"]["value"], proto["status"], proto["contract"]["policy"],
             c63["heldout_exposure"]["policy_b_protocol_semantic_fingerprint"]])  # fmt: skip


def path_literals(tree: ast.AST) -> list[tuple[str, int]]:
    def chain(node: ast.AST) -> list[str]:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return chain(node.left) + chain(node.right)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.Name):
            return [node.id]
        if isinstance(node, ast.Attribute):
            return [node.attr]
        return ["?"]

    out: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value and re.search(r"\s", node.value) is None:
                out.append((node.value, node.lineno))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            out.append(("/".join(chain(node)), node.lineno))
    return out


def s80_scientific(rec: Recorder, ctx: Ctx) -> None:
    pkg = ROOT / "src/buildarticle/data/c064/g52r"
    hits: list[str] = []
    probe_ctx: dict[str, bool] = {}
    ml: list[str] = []
    for py in sorted(pkg.glob("*.py")):
        if py.name == "verify.py":
            continue
        src = py.read_text(encoding="utf-8")
        lines = src.splitlines()
        tree = ast.parse(src)
        for lit, line in path_literals(tree):
            if re.fullmatch(r"\.[A-Za-z0-9]+", lit):
                continue
            if og.registered_source_of(lit) is not None or og.m1_tree_of(lit) is not None:
                hits.append(f"{py.name}:{line}:{lit}")
                window = " ".join(lines[max(0, line - 6):line + 5]).lower()
                probe_ctx[f"{py.name}:{line}"] = any(w in window for w in ("guard", "refus", "violation", "probe", "forbidden"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                ml += [f"{py.name}:import {m}" for m in mods if m.split(".")[0] in ML_LIBRARIES]
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ML_CALLS:
                ml.append(f"{py.name}:{node.lineno}:.{node.func.attr}(")
    rec.add("SCI.01", "static scan: every literal in the g52r package naming a registered outcome source / M1 outcome tree "
            "is a guard-refusal probe (the 4 pre-registered probes in baseline.py and partition.py)",
            {"hits": 4, "all_in_guard_context": True, "files": ["baseline.py", "partition.py"]},
            {"hits": len(hits), "all_in_guard_context": all(probe_ctx.values()), "files": sorted({h.split(":")[0] for h in hits})})  # fmt: skip
    rec.note("SCI.01.literals", hits)
    rec.add("SCI.02", "no model training / feature construction in g52r (no ML library import, no fit/predict call)", [], ml)
    p5i = read_json(P5 / "phase5_integrity.json")
    p2i = read_json(G52R / "phase2/sanitized/partition_invariants.json")
    rec.add("SCI.03", "phase run records: no forbidden file opened, outcome audit wrapped with 0 refusals, no blocked write",
            {"forbidden_files_opened": [], "outcome_audit_wrapped": True, "refused_events": [], "blocked_write_attempts": []},
            {"forbidden_files_opened": p5i["forbidden_files_opened"], "outcome_audit_wrapped": p5i["outcome_audit"]["wrapped"],
             "refused_events": p5i["outcome_audit"]["refused_events"], "blocked_write_attempts": p5i["write_guard"]["blocked_write_attempts"]})  # fmt: skip
    opened = sorted(set(p5i["files_opened_under_data"]) | set(p2i["boundaries"]["files_opened_under_data"]))
    rec.add("SCI.04", "files opened under data/ by phases 2 and 5 include no registered outcome source", [],
            [p for p in opened if og.violation_of(p) is not None])  # fmt: skip
    pol = read_json(POLICY)
    rec.add("SCI.05", "eligibility manifest explicitly non-definitive (PRELIMINARY_FROZEN, subject to G6/G7)",
            ["PRELIMINARY_FROZEN", True], [pol["status"], "G6/G7" in str(pol.get("subject_to"))])  # fmt: skip
    g6 = re.compile(r"(^|[_\-./])g6([_\-./]|$)", re.IGNORECASE)
    found = [rel(p) for base in (ROOT / "data/processed", ROOT / "data/manifests", ROOT / "data/reports",
                                 ROOT / "src/buildarticle/data/c064") for p in base.iterdir() if g6.search(p.name)]  # fmt: skip
    rec.add("SCI.06", "no G6 artefacts (data/processed, data/manifests, data/reports, c064 package)", [], found)
    orch = read_json(paths.ORCHESTRATION_MANIFEST)
    ph = orch["phases"]
    reg = read_csv(P3 / "stale_reconciliation_register.csv")
    inv = read_json(RES / "sanitized/outcome_source_inventory.json")
    c63 = read_json(RES / "sanitized/c063_bundle_investigation.json")
    d3 = read_json(P3 / "dependencies.json")
    b0 = read_json(G52R / "phase0/sanitized/baseline_audit.json")
    flags0 = b0["verified"]["match_summary"]["flags"]
    bas = read_json(P3 / "before_after_summary.json")
    cr = read_json(P3 / "control_reproduction.json")
    smj = read_json(P3 / "sensitivity_monotonicity.json")
    pol_counts = pol["counts"]
    cons = {
        "phase0.baseline_fp == phase3/phase5/policy deps": ph["phase0_baseline"]["baseline_fingerprint"]
        == b0["baseline_fingerprint"] == d3["baseline_fingerprint"] == pol["dependencies"]["baseline_fingerprint"],
        "phase0.checks 83/83": ph["phase0_baseline"]["checks"] == f"{sum(flags0.values())}/{len(flags0)}" == "83/83",
        "phase2.semantic_fp == protocol": ph["phase2_partition_implementation"]["semantic_fingerprint"] == REF["protocol_fp"],
        "phase2.invariants 14/14": ph["phase2_partition_implementation"]["invariants"]
        == f"{p2i['summary']['pass']}/{p2i['summary']['total']} PASS" == "14/14 PASS",
        "phase3.before_after": ph["phase3_recompute"]["before_after"]
        == f"{bas['cells_compared']:,} cells, {bas['cells_changed']:,} changed, {bas['unexplained_cells']} unexplained",
        "phase3.control 25/25": ph["phase3_recompute"]["control_reproduction"].startswith(f"{cr['byte_identical']}/{cr['total']}"),
        "phase3.sensitivity": ph["phase3_recompute"]["sensitivity"]
        == f"{smj['cells']} cells, {smj['monotonicity_g5_definition']['comparisons']} monotonicity comparisons, "
           f"{smj['monotonicity_g5_definition']['violations']} violations",
        "phase4.dispositions == register": ph["phase4_stale_reconciliation"]["dispositions"]
        == {k: Counter(r["disposition"] for r in reg).get(k, 0) for k in ph["phase4_stale_reconciliation"]["dispositions"]},
        "phase5.fps": ph["phase5_eligibility"]["draft_manifest_fp"] == REF["draft_fp"]
        and ph["phase5_eligibility"]["frozen_fp"] == REF["policy_fp"] == pol["semantic_fingerprint"]["value"],
        "phase5.frozen_manifest path & status": (ROOT / ph["phase5_eligibility"]["frozen_manifest"]).resolve() == POLICY.resolve()
        and ph["phase5_eligibility"]["status"] == pol["status"],
        "phase5.B_counts": ph["phase5_eligibility"]["B_counts"]
        == f"{pol_counts['training']} training / {pol_counts['shared']} shared / {pol_counts['slam_only']} SLAM-only / "
           f"{pol_counts['bank_only']} bank-only / {pol_counts['review']} review / {pol_counts['insufficient']} insufficient",
        "gate1 decided POLICY_B": ph["researcher_gate_1"]["decision"] == "POLICY_B_APPROVED",
        "gate2 record sha": ph["researcher_gate_2"]["record_sha256"] == sha_file(G52R / ph["researcher_gate_2"]["record"]),
        "residual.files_guarded": ph["residual_access_remediation"]["files_guarded"] == len(inv["files"]),
        "residual.sources_registered": ph["residual_access_remediation"]["sources_registered"] == len(og.REGISTRY),
        "residual.previously_unguarded_real_files": ph["residual_access_remediation"]["previously_unguarded_real_files"]
        == inv["summary"]["previously_unguarded_non_stub_files"],
        "residual.original_bundle_sha_unchanged": ph["residual_access_remediation"]["original_bundle_sha_unchanged"]
        is True and c63["bundle"]["unchanged"] is True,
        "resume.store c9af18ea": orch["resume_verification"]["store_physical"].startswith(REF["store_sha256"][:8]),
        "phase6 RUNNING / phase7 NOT_STARTED / overall PARTIAL": (ph["phase6_qa"]["status"], ph["phase7_docs"]["status"], orch["status"])
        == ("RUNNING", "NOT_STARTED", "PARTIAL"),
    }  # fmt: skip
    rec.add("SCI.07", "orchestration manifest statuses/claims consistent with the artefacts", {k: True for k in cons}, cons)


# ============================================================================== quality gates
def quality_gates(out_dir: Path) -> dict[str, Any]:
    py = sys.executable
    cmds = {
        "mypy": [py, "-m", "mypy", "--strict"],
        "pytest": [py, "-m", "pytest", "-q"],
        "ruff": [py, "-m", "ruff", "check", "."],
        "uv_lock": [shutil.which("uv") or "uv", "lock", "--check"],
    }
    res: dict[str, Any] = {}
    log: list[str] = []
    for name, cmd in cmds.items():
        try:
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=3600, check=False)  # fmt: skip
            text = (p.stdout or "") + (p.stderr or "")
            code = p.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            text, code = f"{type(exc).__name__}: {exc}", -1
        lines = [x for x in text.strip().splitlines() if x.strip()]
        res[name] = {"command": " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)), "exit": code,
                     "summary": lines[-1] if lines else ""}  # fmt: skip
        log.append(f"===== {name}: {res[name]['command']} (exit {code})\n{text.strip()}\n")
    m = re.search(r"in (\d+) source files", res["mypy"]["summary"])
    res["mypy"]["source_files"] = int(m.group(1)) if m else None
    m = re.search(r"(\d+) passed", res["pytest"]["summary"])
    res["pytest"]["passed"] = int(m.group(1)) if m else None
    m = re.search(r"(\d+) failed", res["pytest"]["summary"])
    res["pytest"]["failed"] = int(m.group(1)) if m else 0
    pp = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    res["mypy_config_files"] = pp["tool"]["mypy"]["files"]
    (out_dir / "quality_gates.txt").write_text("\n".join(log), encoding="utf-8", newline="\n")
    return res


# ============================================================================== report
def write_outputs(out_dir: Path, rec: Recorder, meta: dict[str, Any]) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    fails = [c for c in rec.checks if c["status"] == "FAIL"]
    doc = {
        "schema": SCHEMA, "agent": "F (independent QA)", "gate": "C0.6.4 G5.2-R",
        "summary": {"checks": len(rec.checks), "pass": len(rec.checks) - len(fails), "fail": len(fails),
                    "verdict": "PASS" if not fails else "FAIL"},
        "meta": meta, "rule_corrections": RULE_CORRECTIONS, "failures": [c["id"] for c in fails],
        "checks": rec.checks, "observations": rec.observations,
    }  # fmt: skip
    text = json.dumps(jsonable(doc), indent=1, ensure_ascii=False, sort_keys=False) + "\n"
    (out_dir / "independent_qa.json").write_text(text, encoding="utf-8", newline="\n")
    if fails:
        n = 1
        while (out_dir / f"independent_qa_attempt{n}_FAIL.json").exists():
            n += 1
        (out_dir / f"independent_qa_attempt{n}_FAIL.json").write_text(text, encoding="utf-8", newline="\n")
        doc["attempt_file"] = f"independent_qa_attempt{n}_FAIL.json"
    (out_dir / "independent_qa.md").write_text(markdown(doc), encoding="utf-8", newline="\n")
    return doc


def short(v: Any, n: int = 160) -> str:
    s = json.dumps(jsonable(v), ensure_ascii=False)
    return (s[: n - 3] + "...") if len(s) > n else s


def markdown(doc: Mapping[str, Any]) -> str:
    s = doc["summary"]
    m = doc["meta"]
    out = [
        "# C0.6.4 G5.2-R — independent QA (Agent F)", "",
        f"Verdict: **{s['verdict']}** — {s['checks']} checks, {s['pass']} PASS, {s['fail']} FAIL.", "",
        f"Run {m['started_at']} → {m['finished_at']}, git HEAD `{m['git_head']}`, Python {m['python']}. Read-only: the "
        "verifier imports only `outcome_guard` (subject under test) and `g52r.common` (paths); every number is recomputed "
        "from split-v1.csv, the G1 training-event metadata projection, the STAPLE bank item map, the production store "
        "(`mode=ro`) and the frozen v2.1 taxonomy. Data sections ran inside `outcome_guard.outcome_audit()` "
        f"(refusals during the data sections: {m['audit_refusals_during_data_sections']}).", "",
        f"Store physical sha256 before/after: `{m['store_sha256_before']}` / `{m['store_sha256_after']}`.", "",
    ]  # fmt: skip
    if doc.get("rule_corrections"):
        out += ["## Rule corrections", ""] + [f"- {c}" for c in doc["rule_corrections"]] + [""]
    fails = [c for c in doc["checks"] if c["status"] == "FAIL"]
    if fails:
        out += ["## Failures", "", "| id | description | expected | observed |", "|---|---|---|---|"]
        out += [f"| {c['id']} | {c['description']} | `{short(c['expected'])}` | `{short(c['observed'])}` |" for c in fails]
        out += ["", f"Attempt file: `{doc.get('attempt_file', '')}`", ""]
    qg = m.get("quality_gates")
    if qg:
        out += ["## Quality gates", "", "| gate | exit | summary |", "|---|---|---|"]
        out += [f"| {k} | {v['exit']} | {v['summary']} |" for k, v in qg.items() if isinstance(v, dict)]
        out += ["", f"`[tool.mypy] files = {qg.get('mypy_config_files')}`: plain `mypy --strict` checks src, tests and "
                "scripts (408 files before this verifier, 393 at G5.1-R.1); an earlier G5.2-R run passed `src` "
                "explicitly and therefore reported 310. Full logs: `quality_gates.txt`.", ""]  # fmt: skip
    out += ["## Checks", "", "| id | status | description | observed |", "|---|---|---|---|"]
    out += [f"| {c['id']} | {c['status']} | {c['description']} | `{short(c['observed'], 90)}` |" for c in doc["checks"]]
    out += ["", "## Key fingerprints verified", ""]
    out += [f"- {k}: `{v}`" for k, v in REF.items()]
    out += ["", "Observations (non-gating detail, e.g. mismatch lists, chronology tie flags) are in `independent_qa.json`.", ""]
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--out", type=Path, default=QA_DIR)
    ap.add_argument("--skip-quality-gates", action="store_true")
    args = ap.parse_args(argv)
    started = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    rec = Recorder()
    ctx = Ctx()
    store_before = sha_file(STORE)
    rec.section = "annotation"
    rec.add("A.00", "production store physical sha256 before the run", REF["store_sha256"], store_before)
    og.install_audit_hook()
    refused0 = len(og.refused_events())
    with og.outcome_audit():
        for name, fn in (("independence", s00_independence), ("partition", s10_partition), ("annotation", s20_annotation),
                         ("statistics", s30_statistics), ("artefacts", s40_artefacts), ("sanitized", s50_sanitized),
                         ("c063", s70_c063), ("scientific", s80_scientific)):
            run_section(rec, name, fn, ctx)
    refusals = list(og.refused_events())[refused0:]
    rec.section = "independence"
    rec.add("S0.03", "the verifier's own data sections triggered no outcome-audit refusal", [], refusals)
    run_section(rec, "residual", s60_residual, ctx)  # deliberate refusal probes + whole-file hashes, outside the audit
    meta: dict[str, Any] = {"started_at": started, "python": sys.version.split()[0],
                            "git_head": git("rev-parse", "HEAD").stdout.decode().strip(),
                            "audit_refusals_during_data_sections": len(refusals), "store_sha256_before": store_before}  # fmt: skip
    if not args.skip_quality_gates:
        args.out.mkdir(parents=True, exist_ok=True)
        qg = quality_gates(args.out)
        meta["quality_gates"] = qg
        rec.section = "quality_gates"
        rec.add("QG.01", "mypy --strict (pyproject files = src, tests, scripts) passes", 0, qg["mypy"]["exit"])
        rec.add("QG.02", "pytest -q passes (0 failed)", [0, 0], [qg["pytest"]["exit"], qg["pytest"]["failed"]])
        rec.add("QG.03", "ruff check . passes", 0, qg["ruff"]["exit"])
        rec.add("QG.04", "uv lock --check passes", 0, qg["uv_lock"]["exit"])
    store_after = sha_file(STORE)
    rec.section = "annotation"
    rec.add("A.99", "production store physical sha256 after the run (unchanged)", REF["store_sha256"], store_after)
    meta["store_sha256_after"] = store_after
    meta["finished_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    doc = write_outputs(args.out, rec, meta)
    print(json.dumps(doc["summary"]), "failures:", doc["failures"])
    return 0 if not doc["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
