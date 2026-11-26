"""Agent Q independent quality check for G6 Phase II (pre-Gate-A local preparation).

Read-only with respect to the implementation and the restricted data. Two groups:

  --public      no restricted reads: git, public aggregate reports, docs, synthetic objects
  --restricted  reads the guarded G6 training projection locally (orchestrator runs this)

Writes data/reports/c064_g6_phase2_independent_check.json (check name, PASS/FAIL, aggregate
values only); a later run of one group keeps the other group's results. Every decision is made
by this script's own logic: implementation builders/generators are only used to produce objects
that are then checked here (never validate_output, assert_minimized, validate_result,
VerifiedRows or the population/inventory summarize functions).
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence, Set
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "data/reports"
OUTPUT = REPORTS / "c064_g6_phase2_independent_check.json"
SCHEMA = "c064-g6-phase2-independent-check-v1"
PHASE1_COMMIT = "e81026a"
G6_DIR = "src/buildarticle/data/c064/g6/"
AGGREGATE = REPORTS / "c064_g6_pilot_population_aggregate.json"
STRATA_AGGREGATE = REPORTS / "c064_g6_event_strata_aggregate.json"
BASELINE = REPORTS / "c064_g6_phase2_baseline_integrity.json"
ASSESS = REPORTS / "c064_g6_phase2_assessability_local.json"
CORRECT = REPORTS / "c064_g6_phase2_correct_strata.json"
DESIGN = REPORTS / "c064_g6_phase2_design_proposal.json"
PAYLOAD_SIZES = REPORTS / "c064_g6_phase2_payload_sizes.json"
TAXONOMY = ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
ELIGIBILITY = ROOT / "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json"
BASELINE_DOC = ROOT / "docs/g6_phase2_baseline_integrity.md"
CORRECT_DOC = ROOT / "docs/g6_phase2_correct_event_assessability.md"
DESIGN_SCRIPT = ROOT / "scripts/g6_phase2_design_proposal.py"
NEW_MODULES = (
    "adapters",
    "assessability",
    "contract",
    "economics",
    "estimation",
    "ledger",
    "reconciliation",
    "sampling_design",
)
PHASE1_REQUIRED = (
    "evidence",
    "aggregation",
    "policies",
    "ranking",
    "patterns",
    "pilot",
    "population",
    "inventory",
    "store",
    "policy_comparison",
    "comparison",
)
EXPECTED_COUNTS = {
    "events": 535638,
    "students": 1815,
    "quarantined_events": 12904,
    "usable_error_events": 134980,
    "usable_correct_events": 387754,
    "unique_patterns": 29513,
    "unique_error_patterns": 22079,
    "unique_correct_patterns": 7434,
}
PRICE_NANO_USD_PER_INPUT_TOKEN = 42  # stated Jev price; re-derivations use this literal
STORE_QUERY = (
    "SELECT event_id, student_ref, provider, replay_order, payload FROM events ORDER BY rowid"
)

Check = dict[str, Any]
Outcome = tuple[bool, dict[str, Any]]

# ----------------------------------------------------------------------------- helpers


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fold_lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)


def git_lines(*args: str) -> list[str]:
    done = git(*args)
    if done.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed")
    return [line for line in done.stdout.decode("utf-8").splitlines() if line.strip()]


# Key-name words that must never appear in a semantic payload (own list; plurals folded).
FORBIDDEN_WORDS = frozenset(
    {
        "student",
        "user",
        "session",
        "time",
        "date",
        "day",
        "days",
        "history",
        "probability",
        "rank",
        "s0",
        "s1",
        "multiplicity",
        "frequency",
        "event",
        "client",
        "country",
        "split",
        "partition",
        "validation",
        "test",
    }
)


def key_words(key: str) -> set[str]:
    """Lower-case words of a key split on non-alphanumerics, underscores and camelCase."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    return {w for w in re.split(r"[^0-9A-Za-z]+", spaced.lower()) if w}


def is_forbidden_key(key: str) -> bool:
    for word in key_words(key):
        if word in FORBIDDEN_WORDS or (word.endswith("s") and word[:-1] in FORBIDDEN_WORDS):
            return True
        if word.endswith("ies") and word[:-3] + "y" in FORBIDDEN_WORDS:
            return True
    return False


def walk_keys(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(node, Mapping):
        for key, value in node.items():
            yield path, str(key)
            yield from walk_keys(value, f"{path}{key}.")
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from walk_keys(item, path)


def forbidden_key_paths(node: Any) -> list[str]:
    return [f"{path}{key}" for path, key in walk_keys(node) if is_forbidden_key(key)]


def leaves(node: Any) -> Iterator[Any]:
    if isinstance(node, Mapping):
        for value in node.values():
            yield from leaves(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from leaves(item)
    else:
        yield node


_STRIP = "\"'`.,;:()[]{}<>«»!?"


def string_tokens(value: str) -> set[str]:
    parts = value.split()
    return {value, *parts, *(p.strip(_STRIP) for p in parts)} - {""}


def id_value_hits(node: Any, needles: Set[str]) -> int:
    """String leaves equal to a needle, or containing one as a whitespace-delimited token."""
    return sum(
        1
        for leaf in leaves(node)
        if isinstance(leaf, str) and not string_tokens(leaf).isdisjoint(needles)
    )


def text_token_hits(text: str, needles: Set[str]) -> int:
    return len(string_tokens(text) & needles)


def _wordish(char: str) -> bool:
    return char.isalnum() or char == "_"


def _bounded(text: str, start: int, end: int) -> bool:
    if start > 0 and _wordish(text[start]) and _wordish(text[start - 1]):
        return False
    return not (end < len(text) and _wordish(text[end - 1]) and _wordish(text[end]))


def group_by_length(needles: Iterable[str]) -> dict[int, set[str]]:
    grouped: dict[int, set[str]] = defaultdict(set)
    for needle in needles:
        if needle:
            grouped[len(needle)].add(needle)
    return dict(grouped)


def bounded_hits(text: str, needles_by_length: Mapping[int, Set[str]]) -> list[int]:
    """Lengths of needles found in ``text`` as whole (word-bounded) substrings."""
    found: list[int] = []
    for length, needles in needles_by_length.items():
        for i in range(len(text) - length + 1):
            if text[i : i + length] in needles and _bounded(text, i, i + length):
                found.append(length)
    return found


def first_word_index(sentences: Iterable[str]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = defaultdict(list)
    for sentence in sentences:
        if sentence.strip():
            index[sentence.split(" ", 1)[0]].append(sentence)
    return dict(index)


def sentence_hits(text: str, index: Mapping[str, Sequence[str]]) -> list[int]:
    """Lengths of indexed sentences that occur in ``text`` starting at a word boundary."""
    found: list[int] = []
    for match in re.finditer(r"\S+", text):
        start = match.start()
        word = match.group()
        candidates: list[str] = []
        for cut in range(len(word), 0, -1):
            candidates.extend(index.get(word[:cut], ()))
        for sentence in set(candidates):
            end = start + len(sentence)
            if text.startswith(sentence, start) and _bounded(text, start, end):
                found.append(len(sentence))
    return found


_AFFIRM = re.compile(
    r"\b(?:foi|foram|est[áa]|est[ãa]o|é|são|será|was|were|is|are|has been|have been)\s+"
    r"(?:\w+\s+){0,2}?"
    r"(?:executad[oa]s?|congelad[oa]s?|validad[oa]s?|enviad[oa]s?|transmitid[oa]s?|"
    r"aprovad[oa]s?|autorizad[oa]s?|executed|frozen|validated|sent|transmitted|approved|"
    r"authori[sz]ed)\b",
    re.IGNORECASE,
)
_EXTERNAL = re.compile(  # active-voice first-person claims of having run/sent/frozen
    r"\b(?:executamos|executei|rodamos|rodei|enviamos|enviei|transmitimos|transmiti|"
    r"chamamos|congelamos|validamos|aprovamos|"
    r"we (?:ran|executed|sent|transmitted|called|froze|validated|approved))\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(?:não|nao|nada|nenhum|nenhuma|nunca|sem|jamais|até|antes|not|no|never|nothing|none|"
    r"without|until|before|pending)\b",
    re.IGNORECASE,
)


def affirmative_claims(text: str) -> list[int]:
    """1-based line numbers of non-negated execution/freeze/validation/transmission claims."""
    lines: list[int] = []
    for pattern in (_AFFIRM, _EXTERNAL):
        for match in pattern.finditer(text):
            # sentence scope: markdown wraps lines, so only . ! ? | and blank lines bound it
            found = [
                (text.rfind(c, 0, match.start()), len(c)) for c in (".", "!", "?", "|", "\n\n")
            ]
            sentence_start = max([i + n for i, n in found if i >= 0], default=0)
            window = text[max(sentence_start, match.start() - 60) : match.end()]
            if not _NEGATION.search(window):
                lines.append(text.count("\n", 0, match.start()) + 1)
    return sorted(set(lines))


_FINAL_WORDS = frozenset(
    {
        "FROZEN",
        "VALIDATED",
        "APPROVED",
        "AUTHORIZED",
        "EXECUTED",
        "SENT",
        "TRANSMITTED",
        "COMPLETE",
    }
)
_QUALIFIERS = frozenset({"NOT", "NO", "PRELIMINARY", "PROPOSED", "PROPOSAL", "CANDIDATE"})


def final_status(value: str) -> bool:
    words = set(value.upper().split("_"))
    return bool(words & _FINAL_WORDS) and not words & _QUALIFIERS


def status_values(node: Any) -> Iterator[str]:
    if isinstance(node, Mapping):
        for key, value in node.items():
            if key == "status" and isinstance(value, str):
                yield value
            yield from status_values(value)
    elif isinstance(node, list):
        for item in node:
            yield from status_values(item)


# Own specification of the semantic payload shape.
TOP_KEYS = frozenset(
    {
        "schema",
        "protocol_version",
        "taxonomy_version",
        "taxonomy_sha256",
        "task",
        "source_language",
        "reference_language",
        "exercise_format",
        "source_prompt",
        "reference_tokens",
        "error_mask",
        "incorrect_positions",
        "neighbourhoods",
        "candidate_subjects",
    }
)
TOKEN_KEYS = frozenset({"i", "form", "pos", "morph", "rel", "head"})
NEIGHBOURHOOD_KEYS = frozenset({"incorrect", "governor", "dependents", "siblings"})
SUBJECT_KEYS = frozenset(
    {
        "subject_id",
        "name",
        "definition",
        "english_criteria",
        "spanish_criteria",
        "equivalence_status",
        "limitations",
        "correspondence_prior",
        "detector_positions",
    }
)


def payload_shape_errors(payload: Any) -> list[str]:
    """Structural minimization violations (own spec); empty when the payload conforms."""
    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return ["not_a_mapping"]
    if set(payload) != TOP_KEYS:
        errors.append("top_level_keys")
    if forbidden_key_paths(payload):
        errors.append("forbidden_key_word")
    if any(isinstance(leaf, float) for leaf in leaves(payload)):
        errors.append("float_value")
    tokens = payload.get("reference_tokens")
    mask = payload.get("error_mask")
    if not isinstance(tokens, list) or not isinstance(mask, list) or len(tokens) != len(mask):
        return [*errors, "token_or_mask_shape"]
    n = len(tokens)
    for position, token in enumerate(tokens):
        if not isinstance(token, Mapping) or set(token) != TOKEN_KEYS or token["i"] != position:
            errors.append("reference_token_shape")
            break
        if not isinstance(token["form"], str):
            errors.append("reference_token_form")
            break
    if any(x not in (0, 1) for x in mask):
        errors.append("mask_values")
    if payload.get("incorrect_positions") != [i for i, x in enumerate(mask) if x == 1]:
        errors.append("incorrect_positions")
    for nb in payload.get("neighbourhoods") or []:
        if not isinstance(nb, Mapping) or set(nb) != NEIGHBOURHOOD_KEYS:
            errors.append("neighbourhood_shape")
            break
    for subject in payload.get("candidate_subjects") or []:
        if not isinstance(subject, Mapping) or set(subject) != SUBJECT_KEYS:
            errors.append("subject_shape")
            break
        if any(not isinstance(subject[k], str) for k in SUBJECT_KEYS - {"detector_positions"}):
            errors.append("subject_text_types")
            break
        if any(not isinstance(p, int) or not 0 <= p < n for p in subject["detector_positions"]):
            errors.append("detector_position_range")
            break
    return errors


def my_allocate(sizes: Mapping[str, tuple[int, int]], total: int, minimum: int) -> dict[str, int]:
    """Own sqrt(events) allocation with floor min(minimum, N_h), cap N_h, largest remainder."""
    live = {h: s for h, s in sizes.items() if s[0] > 0}
    total = min(total, sum(n for n, _ in live.values()))
    floors = {h: min(minimum, live[h][0]) for h in live}
    fixed: dict[str, int] = {}
    quotas: dict[str, float] = {}
    while True:
        free = [h for h in sorted(live) if h not in fixed]
        if not free:
            quotas = {}
            break
        budget = total - sum(fixed.values())
        mass = math.fsum(math.sqrt(live[h][1]) for h in free)
        quotas = {h: budget * math.sqrt(live[h][1]) / mass for h in free}
        over = [h for h in free if quotas[h] > live[h][0]]
        if over:
            fixed.update({h: live[h][0] for h in over})
            continue
        under = [h for h in free if quotas[h] < floors[h]]
        if under:
            fixed.update({h: floors[h] for h in under})
            continue
        break
    alloc = {h: fixed[h] if h in fixed else math.floor(quotas[h]) for h in live}
    order = sorted(quotas, key=lambda h: (-(quotas[h] - math.floor(quotas[h])), h))
    while sum(alloc.values()) < total:
        progressed = False
        for h in order:
            if sum(alloc.values()) < total and alloc[h] < live[h][0]:
                alloc[h] += 1
                progressed = True
        if not progressed:
            break
    return {h: alloc.get(h, 0) for h in sorted(sizes)}


def usd_string(nano: int) -> str:
    return f"{nano // 10**9}.{nano % 10**9:09d}"


def plan_numbers(base: int, retry: Fraction, failure: Fraction) -> tuple[int, int, int, int]:
    """(retry allowance, expected attempts, upper-bound attempts, expected successes)."""
    allowance = math.ceil(base * retry)
    expected = base + min(allowance, math.ceil(base * failure))
    successes = min(base, math.floor(expected * (1 - failure)))
    return allowance, expected, base + allowance, successes


def label_band(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2+"


def close(a: Any, b: Any, tol: float = 1e-6) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= tol


def pt_number(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def import_path(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ----------------------------------------------------------------------------- public checks


def check_phase1_identity() -> Outcome:
    listing = git_lines("ls-tree", "-r", "--name-only", PHASE1_COMMIT)
    tracked = [p for p in listing if p.startswith((G6_DIR, "tests/test_c064_g6_", "scripts/g6_"))]
    missing = [m for m in PHASE1_REQUIRED if f"{G6_DIR}{m}.py" not in tracked]
    preexisting_new = [m for m in NEW_MODULES if f"{G6_DIR}{m}.py" in tracked]
    mismatched: list[str] = []
    absent: list[str] = []
    for path in tracked:
        old = git("show", f"{PHASE1_COMMIT}:{path}")
        current = ROOT / path
        if old.returncode != 0 or not current.is_file():
            absent.append(path)
        elif fold_lf(old.stdout) != fold_lf(current.read_bytes()):
            mismatched.append(path)
    ok = bool(tracked) and not (missing or preexisting_new or mismatched or absent)
    return ok, {
        "files_compared": len(tracked),
        "modules_compared": sum(p.startswith(G6_DIR) for p in tracked),
        "tests_compared": sum(p.startswith("tests/") for p in tracked),
        "scripts_compared": sum(p.startswith("scripts/") for p in tracked),
        "mismatched": mismatched,
        "absent": absent,
        "required_modules_missing_at_commit": missing,
        "phase2_modules_already_at_commit": preexisting_new,
    }


def check_no_tracked_modification() -> Outcome:
    modified = git_lines("diff", "--name-only", "HEAD")
    staged = git_lines("diff", "--cached", "--name-only")
    ancestor = git("merge-base", "--is-ancestor", PHASE1_COMMIT, "HEAD").returncode == 0
    head = git_lines("rev-parse", "--short=7", "HEAD")[0]
    return not modified and not staged and ancestor, {
        "head": head,
        "phase1_commit_is_ancestor_of_head": ancestor,
        "modified_tracked_files": modified,
        "staged_files": staged,
    }


def check_s0_configuration() -> Outcome:
    from buildarticle.data.c064.g6 import ranking, reconciliation

    mismatches = 0
    for c in range(41):
        for f in range(41):
            if ranking.Estimate(c, f).probability != float(Fraction(c + 1, c + f + 2)):
                mismatches += 1
    composed, decomposed = "café", "café"
    k_decomposed = ranking.key(ranking.Token(decomposed, "NOUN", 0), "S0")
    k_other_pos = ranking.key(ranking.Token(composed, "VERB", 1), "S0")
    k_upper = ranking.key(ranking.Token("Café", "NOUN", 0), "S0")
    s1_noun = ranking.key(ranking.Token(composed, "NOUN", 0), "S1")
    s1_verb = ranking.key(ranking.Token(composed, "VERB", 0), "S1")
    s0_surface_only = k_decomposed == (composed, None) == k_other_pos
    case_preserved = k_upper != k_decomposed
    s1_distinct = s1_noun == (composed, "NOUN") and s1_noun != s1_verb
    normalization = ranking.NORMALIZATION_VERSION == "unicode-nfc-case-preserving-v1"
    reconciliation_shares = (
        getattr(reconciliation, "NORMALIZATION_VERSION", None) == ranking.NORMALIZATION_VERSION
    )
    alt_norm = [
        m
        for m in ("reconciliation", "estimation")
        if re.search(r"NFKC|NFKD|casefold", (ROOT / f"{G6_DIR}{m}.py").read_text(encoding="utf-8"))
    ]
    ok = (
        not mismatches
        and s0_surface_only
        and case_preserved
        and s1_distinct
        and normalization
        and reconciliation_shares
        and not alt_norm
    )
    return ok, {
        "normalization_version": ranking.NORMALIZATION_VERSION,
        "estimate_grid_points": 41 * 41,
        "estimate_grid_mismatches": mismatches,
        "s0_key_is_nfc_surface_only": s0_surface_only,
        "s0_case_preserving": case_preserved,
        "s1_includes_pos": s1_distinct,
        "reconciliation_uses_ranking_normalization": reconciliation_shares,
        "alternative_normalization_in": alt_norm,
    }


def check_restricted_not_tracked() -> Outcome:
    def restricted(path: str) -> bool:
        p = path.strip().strip('"').replace("\\", "/")
        return (
            "/restricted/" in p
            or p.startswith("data/processed")
            or re.search(r"\.sqlite3?(-wal|-shm|-journal)?$", p) is not None
        )

    processed = git_lines("ls-files", "data/processed")
    tracked_bad = [p for p in git_lines("ls-files") if restricted(p)]
    staged_bad = [p for p in git_lines("diff", "--cached", "--name-only") if restricted(p)]
    status_bad = [
        line
        for line in git_lines("status", "--porcelain", "--untracked-files=all")
        if restricted(line[3:])
    ]
    probes = (
        "data/processed/m1_1_c064_g6/restricted/train_tokens_v1.sqlite3",
        "data/processed/m1_1_c064_g6/restricted/new_attribution_ledger.sqlite3",
        "data/processed/m1_1_c064_g6/sanitized/new_file.json",
    )
    ignored = {p: git("check-ignore", "-q", p).returncode == 0 for p in probes}
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    rule = any(
        line.strip() in ("data/processed/", "data/*", "/data/processed/") for line in gitignore
    )
    ok = (
        not (processed or tracked_bad or staged_bad or status_bad)
        and all(ignored.values())
        and rule
    )
    return ok, {
        "tracked_under_data_processed": len(processed),
        "tracked_restricted_or_sqlite": len(tracked_bad),
        "staged_restricted_or_sqlite": len(staged_bad),
        "status_restricted_or_sqlite": len(status_bad),
        "probe_paths_ignored": sum(ignored.values()),
        "probe_paths": len(probes),
        "gitignore_rule_present": rule,
    }


def check_no_ledger_files() -> Outcome:
    skip = {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "node_modules",
    }
    matches: list[str] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:  # names only; no file under data/ is opened
            scanned += 1
            rel = Path(dirpath, name).relative_to(ROOT).as_posix()
            lower = rel.lower()
            if name.endswith((".py", ".pyc")):
                continue
            ledger = "g6" in lower and "ledger" in name.lower()
            attribution_db = "attribution" in name.lower() and re.search(
                r"\.(sqlite3?|db)(-wal|-shm|-journal)?$", name.lower()
            )
            if ledger or attribution_db:
                matches.append(rel)
    return not matches, {"files_scanned_by_name": scanned, "g6_ledger_or_attribution_db": matches}


NETWORK_MODULES = frozenset(
    {
        "http",
        "urllib",
        "urllib3",
        "socket",
        "requests",
        "httpx",
        "aiohttp",
        "anthropic",
        "ssl",
        "ftplib",
        "smtplib",
        "websocket",
        "websockets",
        "grpc",
    }
)
JEV_ATTRIBUTES_ALLOWED = frozenset({"PRICE_NANO_USD_PER_INPUT_TOKEN", "DEFAULT_CONTEXT_BOUND"})


def network_findings(source: str, *, allow_jev_constants: bool) -> list[str]:
    tree = ast.parse(source)
    findings: list[str] = []
    jev_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in NETWORK_MODULES:
                    findings.append(f"import:{alias.name}")
                if alias.name.endswith(("jev_adapter", "label_cache")):
                    findings.append(f"import:{alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module.split(".")[0] in NETWORK_MODULES:
                findings.append(f"from:{module}")
            for alias in node.names:
                if alias.name in ("jev_adapter", "label_cache") or module.endswith(
                    ("jev_adapter", "label_cache")
                ):
                    if allow_jev_constants and alias.name == "jev_adapter":
                        jev_names.add(alias.asname or alias.name)
                    else:
                        findings.append(f"from:{module}:{alias.name}")
        elif isinstance(node, ast.FunctionDef) and re.match(
            r"(send|post|transmit|invoke|call_|dispatch|submit)", node.name
        ):
            findings.append(f"def:{node.name}")
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in jev_names
            and node.attr not in JEV_ATTRIBUTES_ALLOWED
        ):
            findings.append(f"jev_adapter.{node.attr}")
    if re.search(r"urlopen|HTTPS?Connection|create_connection|\.post\(|messages\.create", source):
        findings.append("network_call_text")
    return findings


def check_no_network_code() -> Outcome:
    files = [ROOT / f"{G6_DIR}{m}.py" for m in NEW_MODULES]
    files += sorted(
        p
        for p in (ROOT / "scripts").glob("g6_phase2_*.py")
        if p.resolve() != Path(__file__).resolve()
    )  # this QA script excluded
    findings: dict[str, list[str]] = {}
    for path in files:
        found = network_findings(
            path.read_text(encoding="utf-8"), allow_jev_constants=path.name == "economics.py"
        )
        if found:
            findings[path.relative_to(ROOT).as_posix()] = found
    return not findings, {"files_scanned": len(files), "findings": findings}


def _class_totals(classes: Mapping[str, Mapping[str, int]]) -> tuple[int, int]:
    return sum(v["patterns"] for v in classes.values()), sum(v["events"] for v in classes.values())


def check_correct_population_consistency() -> Outcome:
    assess, strata, aggregate = load(ASSESS), load(CORRECT), load(AGGREGATE)
    classes = assess["correct_event_classes"]
    known = {
        "ALL_SUBJECTS_CANDIDATE",
        "PARTIALLY_CANDIDATE",
        "SOURCE_ONLY_PROPERTIES_ONLY",
        "NO_DEFENSIBLE_SUBJECT",
        "NO_SOURCE_SUBJECTS",
    }
    class_p, class_e = _class_totals(classes)
    strata_p, strata_e = _class_totals(strata["strata"])
    agg = aggregate["routing_scenarios"]["correct_events_assessability"]
    zero = {"patterns": 0, "events": 0}
    labels0 = [v for k, v in strata["strata"].items() if k.endswith("|labels=0")]
    labels0_sum = {
        "patterns": sum(v["patterns"] for v in labels0),
        "events": sum(v["events"] for v in labels0),
    }
    no_source = classes.get("NO_SOURCE_SUBJECTS", zero)
    events_cover = all(v["events"] >= v["patterns"] >= 1 for v in classes.values()) and all(
        v["events"] >= v["patterns"] >= 1 for v in strata["strata"].values()
    )
    ok = (
        class_p == strata_p == agg["exact_correct_patterns"] == 7434
        and class_e == strata_e == agg["usable_correct_events"] == 387754
        and assess["correct_population_fingerprint"] == strata["correct_population_fingerprint"]
        and set(classes) <= known
        and labels0_sum == {"patterns": no_source["patterns"], "events": no_source["events"]}
        and events_cover
    )
    return ok, {
        "event_classes_patterns": class_p,
        "event_classes_events": class_e,
        "strata_patterns": strata_p,
        "strata_events": strata_e,
        "aggregate_patterns": agg["exact_correct_patterns"],
        "aggregate_events": agg["usable_correct_events"],
        "fingerprints_agree": assess["correct_population_fingerprint"]
        == strata["correct_population_fingerprint"],
        "labels0_strata_equal_no_source_subjects_class": labels0_sum == dict(no_source),
        "classes_reported": sorted(classes),
    }


def _decision_cells(cell: Mapping[str, int]) -> tuple[dict[str, int], dict[str, int]]:
    patterns = {k.split(":", 1)[1]: v for k, v in cell.items() if k.startswith("patterns:")}
    events = {k.split(":", 1)[1]: v for k, v in cell.items() if k.startswith("events:")}
    return patterns, events


def check_subject_decision_consistency() -> Outcome:
    from buildarticle.data.c064.g6 import assessability as asm

    assess, aggregate, strata_agg = load(ASSESS), load(AGGREGATE), load(STRATA_AGGREGATE)
    correct_strata = load(CORRECT)["strata"]
    priors = {s: v["prior"] for s, v in assess["priors"].items()}
    priors_match = priors == {s: p.value for s, (p, _) in asm.PRIORS.items()}
    detectors_match = assess["detector_subjects"] == sorted(asm.DETECTORS)
    detector_gap = [
        s
        for s, p in priors.items()
        if p in ("PRESERVED_CANDIDATE", "PARTIAL_CANDIDATE") and s not in asm.DETECTORS
    ]
    incidences = strata_agg["event_strata"]["subject_event_incidences"]
    quarantined_error = aggregate["counts"]["quarantined_error_events"]
    quarantined_correct = aggregate["counts"]["quarantined_events"] - quarantined_error
    totals = {"correct": (7434, 387754), "error": (22079, 134980)}
    problems: Counter[str] = Counter()
    subject_sums: dict[str, dict[str, tuple[int, int]]] = {}
    for kind in ("correct", "error"):
        table = assess[f"subject_decisions_{kind}"]
        sums: dict[str, tuple[int, int]] = {}
        for subject, cell in table.items():
            patterns, events = _decision_cells(cell)
            prior = priors.get(subject)
            if prior == "NOT_PRESERVED":
                allowed = {"NOT_PRESERVED"}
            elif prior == "REQUIRES_SEMANTIC":
                allowed = {"REQUIRES_SEMANTIC"}
            else:
                allowed = {"CORRECT_SUPPORTED_CANDIDATE", "NO_CONSTRUCTION_IN_REFERENCE"}
                if kind == "error":
                    allowed.add("CONSTRUCTION_HAS_ERROR")
            if prior is None:
                problems["unknown_subject"] += 1
            if set(patterns) != set(events):
                problems["unpaired_decision_keys"] += 1
            if not set(patterns) <= allowed:
                problems["decision_not_allowed_by_prior"] += 1
            if any(events.get(d, 0) < n or n < 1 for d, n in patterns.items()):
                problems["events_below_patterns"] += 1
            p_sum, e_sum = sum(patterns.values()), sum(events.values())
            sums[subject] = (p_sum, e_sum)
            if p_sum > totals[kind][0] or e_sum > totals[kind][1]:
                problems["subject_exceeds_kind_total"] += 1
            inc = incidences.get(subject)
            if inc is None:
                problems["subject_without_public_incidence"] += 1
                continue
            if kind == "error":
                slack = inc["error_events"] - e_sum
                if not 0 <= slack <= quarantined_error:
                    problems["error_incidence_outside_quarantine_bound"] += 1
            else:
                slack = inc["events"] - inc["error_events"] - e_sum
                if not 0 <= slack <= quarantined_correct:
                    problems["correct_incidence_outside_quarantine_bound"] += 1
        subject_sums[kind] = sums
    # label-density lower bounds on total subject-pattern incidences
    c1 = sum(v["patterns"] for k, v in correct_strata.items() if k.endswith("labels=1"))
    c2 = sum(v["patterns"] for k, v in correct_strata.items() if k.endswith("labels=2+"))
    e_strata = aggregate["probability_strata"]
    e1 = sum(v["patterns"] for k, v in e_strata.items() if "|labels=1|" in k)
    e2 = sum(v["patterns"] for k, v in e_strata.items() if "|labels=2+|" in k)
    correct_incidence = sum(p for p, _ in subject_sums["correct"].values())
    error_incidence = sum(p for p, _ in subject_sums["error"].values())
    if correct_incidence < c1 + 2 * c2:
        problems["correct_incidence_below_label_bound"] += 1
    if error_incidence < e1 + 2 * e2:
        problems["error_incidence_below_label_bound"] += 1
    # workload bounds
    classes = assess["correct_event_classes"]
    zero = {"patterns": 0, "events": 0}
    candidate_patterns = (
        classes.get("ALL_SUBJECTS_CANDIDATE", zero)["patterns"]
        + classes.get("PARTIALLY_CANDIDATE", zero)["patterns"]
    )
    table_c = assess["subject_decisions_correct"]
    csc_max = max(
        (table_c[s].get("patterns:CORRECT_SUPPORTED_CANDIDATE", 0) for s in table_c), default=0
    )
    partial_csc_max = max(
        (
            table_c[s].get("patterns:CORRECT_SUPPORTED_CANDIDATE", 0)
            for s in table_c
            if priors.get(s) == "PARTIAL_CANDIDATE"
        ),
        default=0,
    )
    rs = [
        (
            table_c[s].get("patterns:REQUIRES_SEMANTIC", 0),
            table_c[s].get("events:REQUIRES_SEMANTIC", 0),
        )
        for s in table_c
    ]
    workload = assess["correct_semantic_workload"]
    partial = assess["correct_patterns_with_partial_prior_candidate"]
    rs_p, rs_e = (
        workload["patterns_with_requires_semantic_subject"],
        workload["events_with_requires_semantic_subject"],
    )
    union_p, union_e = (
        workload["patterns_needing_semantic_or_validation"],
        workload["events_needing_semantic_or_validation"],
    )
    bounds = [
        csc_max <= candidate_patterns,
        partial_csc_max <= partial["patterns"] <= candidate_patterns,
        max((p for p, _ in rs), default=0) <= rs_p <= sum(p for p, _ in rs),
        max((e for _, e in rs), default=0) <= rs_e <= sum(e for _, e in rs),
        max(partial["patterns"], rs_p) <= union_p <= partial["patterns"] + rs_p,
        max(partial["events"], rs_e) <= union_e <= partial["events"] + rs_e,
    ]
    if not all(bounds):
        problems["workload_bounds"] += 1
    ok = priors_match and detectors_match and not detector_gap and not problems
    return ok, {
        "priors_match_module": priors_match,
        "detector_subjects_match_module": detectors_match,
        "preserved_or_partial_without_detector": detector_gap,
        "subjects_correct": len(subject_sums["correct"]),
        "subjects_error": len(subject_sums["error"]),
        "correct_subject_pattern_incidences": correct_incidence,
        "correct_label_lower_bound": c1 + 2 * c2,
        "error_subject_pattern_incidences": error_incidence,
        "error_label_lower_bound": e1 + 2 * e2,
        "workload_bounds_hold": all(bounds),
        "problems": dict(problems),
        "note": "exact per-subject incidence equality needs restricted data (see --restricted); "
        "public check bounds each subject by public incidences and quarantine counts",
    }


def check_correct_doc_numbers() -> Outcome:
    assess, policy = load(ASSESS), load(ELIGIBILITY)
    text = CORRECT_DOC.read_text(encoding="utf-8")
    lines = text.splitlines()
    classes = assess["correct_event_classes"]
    total = sum(v["events"] for v in classes.values())
    zero = {"patterns": 0, "events": 0}
    labels = {
        "Todos os subjects": "ALL_SUBJECTS_CANDIDATE",
        "Parcialmente": "PARTIALLY_CANDIDATE",
        "Apenas propriedades": "SOURCE_ONLY_PROPERTIES_ONLY",
        "Nenhum subject": "NO_DEFENSIBLE_SUBJECT",
        "Sem subjects de origem": "NO_SOURCE_SUBJECTS",
    }
    bad: list[str] = []
    for prefix, cls in labels.items():
        row = next((ln for ln in lines if ln.startswith(f"| {prefix}")), None)
        v = classes.get(cls, zero)
        pct = f"{100 * v['events'] / total:.1f}".replace(".", ",")
        cells = [c.strip() for c in (row or "").split("|")]
        if row is None or [pt_number(v["patterns"]), pt_number(v["events"]), pct] != cells[2:5]:
            bad.append(cls)
    candidates = {s for s, d in policy["dispositions"].items() if d["training"] == "CANDIDATE"}
    not_preserved = [s for s, v in assess["priors"].items() if v["prior"] == "NOT_PRESERVED"]
    for subject in not_preserved:
        row = next((ln for ln in lines if ln.startswith(f"| {subject} ")), None)
        cells = [c.strip() for c in (row or "").split("|")]
        expected = [
            pt_number(
                assess["subject_decisions_correct"].get(subject, {}).get("events:NOT_PRESERVED", 0)
            ),
            pt_number(
                assess["subject_decisions_error"].get(subject, {}).get("events:NOT_PRESERVED", 0)
            ),
            "sim" if subject in candidates else "não",
        ]
        if row is None or cells[2:5] != expected:
            bad.append(subject)
    np_candidates = sum(s in candidates for s in not_preserved)
    claim = re.search(r"(\w+) dos (\d+) candidatos preliminares", text)
    words = {"Um": 1, "Dois": 2, "Três": 3, "Quatro": 4, "Cinco": 5}
    claim_ok = (
        claim is not None
        and words.get(claim.group(1)) == np_candidates
        and int(claim.group(2)) == len(candidates)
    )
    fp_ok = assess["correct_population_fingerprint"] in text
    ok = not bad and claim_ok and fp_ok
    return ok, {
        "mismatched_rows": bad,
        "not_preserved_candidates": np_candidates,
        "preliminary_candidates": len(candidates),
        "candidate_claim_ok": claim_ok,
        "fingerprint_cited": fp_ok,
    }


def _design_and_inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    return load(DESIGN), load(AGGREGATE), load(CORRECT)


def check_design_allocations() -> Outcome:
    report, aggregate, correct = _design_and_inputs()
    design = report["design"]
    params = design["parameters"]
    f_audit = Fraction(params["audit_fraction"])
    shares = {"audit": f_audit, "development": 1 - f_audit}
    problems: Counter[str] = Counter()
    families = {
        "error": {
            k: (v["patterns"], v["events"]) for k, v in aggregate["probability_strata"].items()
        },
        "correct": {k: (v["patterns"], v["events"]) for k, v in correct["strata"].items()},
    }
    sums: dict[str, int] = {}
    for family, population in families.items():
        block = design[family]
        rows = block["strata"]
        if {
            h: (r["population_patterns"], r["population_events"]) for h, r in rows.items()
        } != population:
            problems[f"{family}_population_mismatch"] += 1
        for split, (target_key, min_key) in {
            "audit": ("audit_n", "audit_min"),
            "development": ("development_n", "development_min"),
        }.items():
            targets = params[family]
            mine = my_allocate(population, targets[target_key], targets[min_key])
            reported = {h: r[split]["n"] for h, r in rows.items()}
            if mine != reported:
                problems[f"{family}_{split}_allocation_differs"] += 1
            sums[f"{family}_{split}"] = sum(reported.values())
            if sum(reported.values()) != targets[target_key] or block["totals"][split] != sum(
                reported.values()
            ):
                problems[f"{family}_{split}_total"] += 1
            for r in rows.values():
                n_pop, n = r["population_patterns"], r[split]["n"]
                cell = r[split]
                if n > n_pop or n < min(targets[min_key], n_pop):
                    problems["floor_or_cap"] += 1
                expected_pop = float(n_pop * shares[split])
                if not close(cell["expected_split_population"], expected_pop):
                    problems["expected_split_population"] += 1
                if cell["exceeds_expected_split_population"] != (n > expected_pop):
                    problems["exceeds_flag"] += 1
                if n > 0:
                    if not close(cell["population_expansion_weight"], n_pop / n):
                        problems["weight_N_over_n"] += 1
                    if not close(cell["expected_inclusion_probability"], n / expected_pop):
                        problems["inclusion_probability"] += 1
                    if not close(cell["expected_design_weight_within_split"], expected_pop / n):
                        problems["within_split_weight"] += 1
                elif cell["population_expansion_weight"] is not None:
                    problems["weight_for_empty_sample"] += 1
        for r in rows.values():
            both = r["audit"]["n"] + r["development"]["n"] > r["population_patterns"]
            if r["audit_plus_development_exceeds_population"] != both:
                problems["audit_plus_development_flag"] += 1
        # stratified audit precision (own formula)
        precision = block["audit_precision"]
        z = precision["z"]
        total_n = sum(n for n, _ in population.values())
        for label, p in (("p_0.5", 0.5), ("p_0.1", 0.1)):
            variance = 0.0
            per: dict[str, float] = {}
            for h, (n_pop, _) in population.items():
                n = rows[h]["audit"]["n"]
                fpc = (n_pop - n) / (n_pop - 1) if n_pop > 1 else 0.0
                term = fpc * p * (1 - p) / n
                per[h] = z * math.sqrt(term)
                variance += (n_pop / total_n) ** 2 * term
            worst = max(per.values())
            if not close(
                precision[label]["overall_stratified_half_width"], z * math.sqrt(variance)
            ):
                problems["overall_half_width"] += 1
            if not close(precision[label]["worst_stratum_half_width"], worst) or not close(
                per[precision[label]["worst_stratum"]], worst
            ):
                problems["worst_stratum_half_width"] += 1
    directed = design["directed"]
    tags = {k: v["patterns"] for k, v in aggregate["directed_strata"].items()}
    expected_directed = {
        "audit": sum(min(params["directed_audit_limit_per_tag"], n) for n in tags.values()),
        "development": sum(
            min(params["directed_development_limit_per_tag"], n) for n in tags.values()
        ),
    }
    if directed["totals"] != expected_directed:
        problems["directed_totals"] += 1
    grand = design["totals"]
    expected_grand = {
        "error_audit": 180,
        "error_development": 60,
        "correct_audit": 60,
        "correct_development": 20,
        "directed_audit": expected_directed["audit"],
        "directed_development": expected_directed["development"],
    }
    if grand != expected_grand:
        problems["grand_totals"] += 1
    return not problems, {
        "allocation_sums": sums,
        "directed_totals": expected_directed,
        "problems": dict(problems),
    }


def check_inference_volume() -> Outcome:
    report = load(DESIGN)
    totals = report["design"]["totals"]
    params = report["design"]["parameters"]
    volume = report["expected_inference_volume"]
    probability = (
        totals["error_audit"]
        + totals["error_development"]
        + totals["correct_audit"]
        + totals["correct_development"]
    )
    directed = totals["directed_audit"] + totals["directed_development"]
    repeats = (
        params["repeat_error_patterns_per_model"] + params["repeat_correct_patterns_per_model"]
    )
    per_model = probability + directed + repeats
    total = per_model * params["models"]
    retries = math.ceil(total * Fraction(params["retry_fraction"]))
    audit_probability = totals["error_audit"] + totals["correct_audit"]
    mine = {
        "unique_probability_patterns": probability,
        "directed_patterns_upper_bound": directed,
        "unique_patterns_upper_bound": probability + directed,
        "repeat_inferences_per_model": repeats,
        "inferences_per_model": per_model,
        "inferences_per_model_without_directed": probability + repeats,
        "models": params["models"],
        "model_inferences_total": total,
        "retry_allowance": retries,
        "model_attempts_upper_bound": total + retries,
        "independent_adjudication_planned": math.ceil(
            audit_probability * Fraction(params["adjudication_fraction"])
        ),
        "independent_adjudication_upper_bound": audit_probability + totals["directed_audit"],
    }
    differing = sorted(k for k, v in mine.items() if volume.get(k) != v)
    return not differing, {**mine, "differing_fields": differing}


def check_pilot_cost() -> Outcome:
    from buildarticle.data import jev_adapter

    report = load(DESIGN)
    assumed = report["assumed_inputs"]
    volume = report["expected_inference_volume"]
    sizes = assumed["payload_bytes_per_request"]
    r_exp = Fraction(assumed["tokens_per_byte_expected"])
    r_cons = Fraction(assumed["tokens_per_byte_conservative"])
    retry = Fraction(assumed["retry_allowance_fraction"])
    failure = Fraction(assumed["expected_failure_rate"])
    overhead = assumed["haiku_harness_overhead_tokens_per_request"]
    output_tokens = assumed["haiku_output_tokens_per_request"]
    reserve_tokens = jev_adapter.DEFAULT_CONTEXT_BOUND
    differing: list[str] = []
    for leg, base in (
        ("jev", volume["inferences_per_model"]),
        ("haiku", volume["inferences_per_model"]),
        ("adjudication", volume["independent_adjudication_planned"]),
    ):
        cost = report["pilot_cost"][leg]
        price = PRICE_NANO_USD_PER_INPUT_TOKEN if leg == "jev" else 0
        allowance, expected, upper, successes = plan_numbers(base, retry, failure)
        head = {
            "base_requests": base,
            "retry_allowance": allowance,
            "expected_successes": successes,
        }
        differing += [f"{leg}.{k}" for k, v in head.items() if cost.get(k) != v]
        for case, attempts, n_bytes, ratio in (
            ("expected", expected, sizes["mean"], r_exp),
            ("conservative", upper, sizes["p90"], r_cons),
            ("worst_case", upper, sizes["max"], r_cons),
        ):
            tokens = math.ceil(n_bytes * ratio)
            nano = attempts * tokens * price
            want: dict[str, Any] = {
                "attempts": attempts,
                "payload_bytes": n_bytes,
                "input_tokens_per_request": tokens,
                "input_tokens_total": attempts * tokens,
                "nano_usd": nano,
                "usd": usd_string(nano),
            }
            if leg != "jev":
                want["quota_requests"] = attempts
                want["quota_harness_tokens"] = attempts * (overhead + tokens + output_tokens)
            got = cost[case]
            differing += [f"{leg}.{case}.{k}" for k, v in want.items() if got.get(k) != v]
        if leg == "jev":
            reserve = upper * reserve_tokens * PRICE_NANO_USD_PER_INPUT_TOKEN
            if cost.get("ledger_reservation_upper_bound_nano_usd") != reserve or cost.get(
                "ledger_reservation_upper_bound_usd"
            ) != usd_string(reserve):
                differing.append("jev.ledger_reservation")
    price_ok = jev_adapter.PRICE_NANO_USD_PER_INPUT_TOKEN == PRICE_NANO_USD_PER_INPUT_TOKEN
    jev = report["pilot_cost"]["jev"]
    return not differing and price_ok, {
        "stated_price_nano_usd_per_input_token": PRICE_NANO_USD_PER_INPUT_TOKEN,
        "module_price_matches": price_ok,
        "reserve_tokens_per_request": reserve_tokens,
        "jev_expected_nano_usd": jev["expected"]["nano_usd"],
        "jev_worst_case_nano_usd": jev["worst_case"]["nano_usd"],
        "jev_reservation_upper_bound_nano_usd": jev["ledger_reservation_upper_bound_nano_usd"],
        "differing_fields": differing,
    }


def check_production_projection() -> Outcome:
    report, aggregate, _ = _design_and_inputs()
    assumed = report["assumed_inputs"]
    projection = report["production_projection"]
    sizes = assumed["payload_bytes_per_request"]
    retry = Fraction(assumed["retry_allowance_fraction"])
    failure = Fraction(assumed["expected_failure_rate"])
    second = Fraction(assumed["second_opinion_fraction"])
    fraction = Fraction(assumed["correct_semantic_assessability_fraction"])
    throughput = assumed["throughput_requests_per_hour"]
    window = assumed["haiku_requests_per_quota_window"]
    overhead = assumed["haiku_harness_overhead_tokens_per_request"]
    output_tokens = assumed["haiku_output_tokens_per_request"]
    t_exp = math.ceil(sizes["mean"] * Fraction(assumed["tokens_per_byte_expected"]))
    t_cons = math.ceil(sizes["p90"] * Fraction(assumed["tokens_per_byte_conservative"]))
    t_worst = math.ceil(sizes["max"] * Fraction(assumed["tokens_per_byte_conservative"]))
    correct = aggregate["routing_scenarios"]["correct_events_assessability"]
    correct_items = math.ceil(correct["exact_correct_patterns"] * fraction)
    strategies = {
        "haiku_only": (("haiku_claude_code_agent", Fraction(1)),),
        "jev_only": (("jev", Fraction(1)),),
        "selective_second_opinion": (("haiku_claude_code_agent", Fraction(1)), ("jev", second)),
        "recommended_placeholder": (("haiku_claude_code_agent", Fraction(1)), ("jev", second)),
    }
    differing: list[str] = []
    scenarios = projection["scenarios"]
    for name, scenario in scenarios.items():
        calls = aggregate["routing_scenarios"][name]["calls"]
        items = calls + correct_items
        if (
            scenario["items_total"] != items
            or scenario["correct_assessability_items"] != correct_items
        ):
            differing.append(f"{name}.items")
        if set(scenario["strategies"]) != set(strategies):
            differing.append(f"{name}.strategy_set")
            continue
        for strategy, legs in strategies.items():
            got = scenario["strategies"][strategy]
            sums = Counter[str]()
            for i, (provider, share) in enumerate(legs):
                base = math.ceil(items * share)
                allowance, expected, upper, successes = plan_numbers(base, retry, failure)
                price = PRICE_NANO_USD_PER_INPUT_TOKEN if provider == "jev" else 0
                want: dict[str, Any] = {
                    "provider": provider,
                    "requests": base,
                    "retry_allowance": allowance,
                    "expected_attempts": expected,
                    "upper_bound_attempts": upper,
                    "expected_successes": successes,
                    "expected_nano_usd": expected * t_exp * price,
                    "conservative_upper_bound_nano_usd": upper * t_cons * price,
                    "worst_case_nano_usd": upper * t_worst * price,
                }
                if provider != "jev":
                    want["quota_harness_tokens_expected"] = expected * (
                        overhead + t_exp + output_tokens
                    )
                    windows = math.ceil(Fraction(upper, window))
                    want["quota_windows_upper_bound"] = windows
                    want["quota_wall_clock_floor_hours"] = max(windows - 1, 0) * 5
                leg = got["legs"][i]
                differing += [
                    f"{name}.{strategy}.{i}.{k}" for k, v in want.items() if leg.get(k) != v
                ]
                rate = throughput.get(provider)
                if rate and not close(leg["expected_hours_extrapolated"], expected / rate, 1e-3):
                    differing.append(f"{name}.{strategy}.{i}.hours")
                for key in (
                    "expected_nano_usd",
                    "conservative_upper_bound_nano_usd",
                    "worst_case_nano_usd",
                    "requests",
                    "upper_bound_attempts",
                ):
                    sums[key] += want[key]
            for key, total in (
                ("expected_nano_usd", sums["expected_nano_usd"]),
                ("conservative_upper_bound_nano_usd", sums["conservative_upper_bound_nano_usd"]),
                ("worst_case_nano_usd", sums["worst_case_nano_usd"]),
                ("requests_total", sums["requests"]),
                ("upper_bound_attempts_total", sums["upper_bound_attempts"]),
            ):
                if got.get(key) != total:
                    differing.append(f"{name}.{strategy}.{key}")
            if got.get("expected_usd") != usd_string(sums["expected_nano_usd"]):
                differing.append(f"{name}.{strategy}.expected_usd")
    principal = scenarios.get("R1_exact_pattern_cache", {}).get("strategies", {})
    return not differing and bool(scenarios), {
        "scenarios": len(scenarios),
        "r1_jev_only_expected_nano_usd": principal.get("jev_only", {}).get("expected_nano_usd"),
        "r1_selective_expected_nano_usd": principal.get("selective_second_opinion", {}).get(
            "expected_nano_usd"
        ),
        "differing_fields": differing[:50],
        "differing_count": len(differing),
    }


def check_payload_sizes_report() -> Outcome:
    if not PAYLOAD_SIZES.is_file():
        return False, {"present": False}
    report = load(PAYLOAD_SIZES)
    patterns = report.get("patterns", {})
    failures = report.get("build_or_minimization_failures", {})
    subjects_mean = {
        k: v.get("subjects", {}).get("mean") for k, v in report.get("sizes", {}).items()
    }
    assumed_mean = load(DESIGN)["assumed_inputs"]["payload_bytes_per_request"]["mean"]
    jev_mean = {k: v.get("jev_body", {}).get("mean") for k, v in report.get("sizes", {}).items()}
    ok = (
        report.get("status") == "MEASURED_LOCALLY_NOT_TRANSMITTED"
        and not failures
        and patterns.get("error") == 22079
        and patterns.get("correct") == 7434
        and all(isinstance(v, (int, float)) and v > 0 for v in subjects_mean.values())
    )
    return ok, {
        "present": True,
        "status": report.get("status"),
        "patterns": patterns,
        "failures": failures,
        "subjects_mean": subjects_mean,
        "jev_body_mean_bytes": jev_mean,
        "design_assumed_mean_bytes": assumed_mean,
        "note": "expects every exact usable pattern (22079 error + 7434 correct) built with zero "
        "failures and non-empty candidate subjects; a stale report fails here",
    }


def check_design_payload_assumptions() -> Outcome:
    """Advisory: do the design's ASSUMED request sizes cover the measured Jev request bodies?"""
    if not PAYLOAD_SIZES.is_file():
        return False, {"present": False}
    measured = load(PAYLOAD_SIZES)["sizes"]
    assumed = load(DESIGN)["assumed_inputs"]["payload_bytes_per_request"]
    pairs = {"mean": ("mean", "mean"), "p90": ("0.9", "p90"), "max": ("1.0", "max")}
    jev = {
        stat: max(measured[k]["jev_body"][q] for k in measured) for stat, (q, _) in pairs.items()
    }
    covered = {stat: assumed[a] >= jev[stat] for stat, (_, a) in pairs.items()}
    return all(covered.values()), {
        "measured_jev_body_bytes_max_over_kinds": jev,
        "design_assumed_bytes": {k: assumed[k] for k in ("mean", "p90", "max")},
        "assumption_covers_measurement": covered,
        "note": "advisory: the design proposal's ASSUMED_PRE_PILOT sizes predate the measurement",
    }


def check_determinism() -> Outcome:
    from buildarticle.data.c064.g6 import economics as econ
    from buildarticle.data.c064.g6 import sampling_design as sd

    report, aggregate, correct = _design_and_inputs()
    errors = {
        k: sd.StratumSize(v["patterns"], v["events"])
        for k, v in aggregate["probability_strata"].items()
    }
    correct_sizes = {
        k: sd.StratumSize(v["patterns"], v["events"]) for k, v in correct["strata"].items()
    }
    directed = {k: int(v["patterns"]) for k, v in aggregate["directed_strata"].items()}
    payload = econ.PayloadSizes(12288, 20480, 40960)

    def once(err: Mapping[str, Any], cor: Mapping[str, Any], dire: Mapping[str, int]) -> bytes:
        params = sd.DesignParameters()
        design = sd.proposal(err, cor, dire, params)
        volume = sd.expected_inference_volume(design, params)
        plan = econ.RequestPlan(volume["inferences_per_model"])
        costs = {p.name: econ.pilot_cost(plan, payload, p) for p in (econ.JEV, econ.HAIKU)}
        scenarios = [econ.RoutingScenario("s", 22079, 134980, "PRINCIPAL")]
        projection = econ.production_projection(
            scenarios,
            correct_patterns=7434,
            usable_correct_events=387754,
            correct_semantic_fraction=Fraction(1),
            second_opinion_fraction=Fraction(1, 5),
            payload=payload,
            throughput_requests_per_hour={"jev": 600},
            requests_per_quota_window=400,
        )
        return json.dumps([design, volume, costs, projection], sort_keys=True).encode("utf-8")

    first = once(errors, correct_sizes, directed)
    second = once(errors, correct_sizes, directed)
    reordered = once(
        dict(reversed(list(errors.items()))),
        dict(reversed(list(correct_sizes.items()))),
        dict(reversed(list(directed.items()))),
    )
    module = import_path(DESIGN_SCRIPT, "agent_q_design_proposal")
    fraction = Fraction(report["assumed_inputs"]["audit_fraction"])
    source = report["assumed_inputs"]["payload_bytes_per_request"].get("source", "")
    if str(source).startswith("MEASURED"):
        sizes = module.measured_payload(load(PAYLOAD_SIZES))
        rebuilt = module.build(aggregate, correct, fraction, sizes, source)
    else:
        rebuilt = module.build(aggregate, correct, fraction)
    regenerated = json.dumps(rebuilt, indent=2, sort_keys=True) + "\n"
    on_disk = fold_lf(DESIGN.read_bytes()).decode("utf-8")
    ok = first == second == reordered and regenerated == on_disk
    return ok, {
        "repeat_identical": first == second,
        "input_order_independent": first == reordered,
        "on_disk_design_report_regenerates_byte_identical": regenerated == on_disk,
        "sha256": hashlib.sha256(first).hexdigest(),
    }


# --- contract adversarial checks

SUBJECT_A = "tense_aspect.present_simple"
SUBJECT_B = "determiners.articles"


def synthetic_request(
    mask: tuple[int, ...] = (0, 1, 0, 0, 0), subjects: tuple[str, ...] = (SUBJECT_A, SUBJECT_B)
) -> Any:
    from buildarticle.data.c064.g6.contract import PROTOCOL_VERSION
    from buildarticle.data.c064.g6.evidence import AttributionInput, Token

    tokens = (
        Token(0, "She", "PRON", (("provider_raw", "fPOS=PRON++PRP"),), "nsubj", 1),
        Token(1, "has", "VERB", (("provider_raw", "fPOS=VERB++VBZ"),), "ROOT", None),
        Token(2, "a", "DET", (("provider_raw", "fPOS=DET++DT"),), "det", 3),
        Token(3, "book", "NOUN", (("provider_raw", "fPOS=NOUN++NN"),), "dobj", 1),
        Token(4, ".", "PUNCT", (("provider_raw", "fPOS=PUNCT++."),), "punct", 1),
    )
    return AttributionInput(tokens, mask, "Ella tiene un libro.", subjects, None, PROTOCOL_VERSION)


def base_output() -> dict[str, Any]:
    return {
        "schema_version": "g6-attribution-output-v1",
        "subjects": [
            {
                "subject_id": SUBJECT_A,
                "assessability": "ASSESSABLE",
                "state": "ERROR_SUPPORTED",
                "evidence_kind": "DIRECT",
                "direct_positions": [1],
                "relational_positions": [],
                "correspondence": "present-tense verb 'has' in the reference",
                "competing_interpretations": [],
                "justification": "The incorrect reference token 'has' is the present-tense verb.",
            },
            {
                "subject_id": SUBJECT_B,
                "assessability": "ASSESSABLE",
                "state": "CORRECT_SUPPORTED",
                "evidence_kind": "DIRECT",
                "direct_positions": [2],
                "relational_positions": [],
                "correspondence": "indefinite article 'a'",
                "competing_interpretations": [],
                "justification": "The article token is marked correct.",
            },
        ],
        "event": {
            "error_outside_taxonomy": False,
            "unattributable_error": False,
            "insufficient_evidence": False,
            "possible_annotation_defect": False,
            "annotation_defect_note": None,
        },
    }


def try_accept(request: Any, output: Mapping[str, Any]) -> tuple[bool, str]:
    from buildarticle.data.c064.g6.contract import (
        ClassifierOutput,
        ContractViolation,
        to_attribution_result,
    )

    try:
        parsed = ClassifierOutput.model_validate_json(json.dumps(output))
        to_attribution_result(request, parsed, model_provenance="agent-q-synthetic")
    except ContractViolation as violation:
        return False, violation.code
    except ValueError as error:
        return False, type(error).__name__
    return True, "accepted"


def _mutated(change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    out = copy.deepcopy(base_output())
    change(out)
    return out


def _set(path: Sequence[Any], value: Any) -> Callable[[dict[str, Any]], None]:
    def apply(out: dict[str, Any]) -> None:
        node: Any = out
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return apply


def _many(*changes: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
    def apply(out: dict[str, Any]) -> None:
        for change in changes:
            change(out)

    return apply


def adversarial_cases() -> list[tuple[str, tuple[int, ...], dict[str, Any]]]:
    err = (0, 1, 0, 0, 0)
    ok_mask = (0, 0, 0, 0, 0)
    s0, s1 = ("subjects", 0), ("subjects", 1)
    duplicate = base_output()
    duplicate["subjects"].append(copy.deepcopy(duplicate["subjects"][0]))
    extra = base_output()
    extra["subjects"].append(
        {**copy.deepcopy(extra["subjects"][1]), "subject_id": "x.not_candidate"}
    )
    return [
        (
            "invalid_subject_id",
            err,
            _mutated(_set((*s0, "subject_id"), "pronouns.not_a_candidate")),
        ),
        ("extra_unknown_subject", err, extra),
        ("token_position_above_range", err, _mutated(_set((*s0, "direct_positions"), [5]))),
        ("token_position_negative", err, _mutated(_set((*s1, "direct_positions"), [-1]))),
        (
            "relational_position_out_of_range",
            err,
            _mutated(_set((*s0, "relational_positions"), [99])),
        ),
        ("error_supported_on_correct_token", err, _mutated(_set((*s0, "direct_positions"), [0]))),
        (
            "error_relational_not_touching_incorrect",
            err,
            _mutated(
                _many(
                    _set((*s0, "evidence_kind"), "RELATIONAL"),
                    _set((*s0, "direct_positions"), []),
                    _set((*s0, "relational_positions"), [0]),
                )
            ),
        ),
        (
            "correct_supported_on_incorrect_token",
            err,
            _mutated(_set((*s1, "direct_positions"), [1])),
        ),
        (
            "correct_supported_not_preserved",
            err,
            _mutated(_set((*s1, "assessability"), "NOT_PRESERVED")),
        ),
        (
            "error_supported_not_preserved",
            err,
            _mutated(_set((*s0, "assessability"), "NOT_PRESERVED")),
        ),
        (
            "supported_insufficient_evidence",
            err,
            _mutated(_set((*s1, "assessability"), "INSUFFICIENT_EVIDENCE")),
        ),
        (
            "supported_without_positions",
            err,
            _mutated(
                _many(
                    _set((*s1, "evidence_kind"), "RELATIONAL"), _set((*s1, "direct_positions"), [])
                )
            ),
        ),
        (
            "fabricated_justification",
            err,
            _mutated(_set((*s0, "justification"), "The student wrote 'have' instead of 'has'.")),
        ),
        (
            "fabricated_correspondence",
            err,
            _mutated(_set((*s1, "correspondence"), "The student's answer was 'an book'.")),
        ),
        (
            "fabricated_competing_interpretation",
            err,
            _mutated(_set((*s0, "competing_interpretations"), ["El estudiante escribió 'tener'."])),
        ),
        (
            "fabricated_event_note",
            err,
            _mutated(
                _many(
                    _set(("event", "possible_annotation_defect"), True),
                    _set(("event", "annotation_defect_note"), "O aluno escreveu outra frase."),
                )
            ),
        ),
        ("missing_subject", err, _mutated(lambda out: out["subjects"].pop())),
        ("duplicate_subject", err, duplicate),
        (
            "silent_unexplained_error",
            err,
            _mutated(
                _many(
                    _set((*s0, "state"), "AMBIGUOUS"),
                    _set((*s0, "evidence_kind"), "NONE"),
                    _set((*s0, "direct_positions"), []),
                )
            ),
        ),
        ("error_supported_in_fully_correct_event", ok_mask, base_output()),
        (
            "error_flag_in_fully_correct_event",
            ok_mask,
            _mutated(
                _many(
                    _set((*s0, "state"), "CORRECT_SUPPORTED"),
                    _set(("event", "unattributable_error"), True),
                )
            ),
        ),
        (
            "annotation_note_mismatch",
            err,
            _mutated(_set(("event", "possible_annotation_defect"), True)),
        ),
        ("extra_field_student_id", err, _mutated(_set((*s0, "student_id"), "s-001"))),
        ("extra_event_field_days", err, _mutated(_set(("event", "days"), 3))),
        ("state_outside_enum", err, _mutated(_set((*s0, "state"), "MASTERED"))),
        (
            "wrong_schema_version",
            err,
            _mutated(_set(("schema_version",), "g6-attribution-output-v0")),
        ),
    ]


def check_contract_adversarial() -> Outcome:
    accepted_error, _ = try_accept(synthetic_request(), base_output())
    correct_output = _mutated(_set(("subjects", 0, "state"), "CORRECT_SUPPORTED"))
    accepted_correct, _ = try_accept(synthetic_request((0, 0, 0, 0, 0)), correct_output)
    codes: dict[str, str] = {}
    leaked: list[str] = []
    for name, mask, output in adversarial_cases():
        accepted, code = try_accept(synthetic_request(mask), output)
        codes[name] = code
        if accepted:
            leaked.append(name)
    ok = accepted_error and accepted_correct and not leaked
    return ok, {
        "positive_controls_accepted": [accepted_error, accepted_correct],
        "cases": len(codes),
        "accepted_but_should_reject": leaked,
        "rejection_codes": codes,
    }


def check_technical_failure_rejected() -> Outcome:
    from buildarticle.data.c064.g6 import aggregation
    from buildarticle.data.c064.g6.contract import technical_failure

    request = synthetic_request()
    failure = technical_failure(request, model_provenance="agent-q", code="timeout")
    outcomes: dict[str, bool] = {}
    for name, call in (
        ("attribute_event", lambda: aggregation.attribute_event("e-q", "fp-q", request, failure)),
        ("occurrences_from_result", lambda: aggregation.occurrences_from_result(failure)),
        (
            "aggregate_flag",
            lambda: aggregation.aggregate(
                "e-q", (SUBJECT_A,), (), token_count=5, technical_failure=True
            ),
        ),
    ):
        try:
            call()
            outcomes[name] = False
        except ValueError:
            outcomes[name] = True
    carries_no_semantics = not failure.evidence and failure.failure_detail == "timeout"
    return all(outcomes.values()) and carries_no_semantics, {
        "rejected": outcomes,
        "failure_record_has_no_evidence": carries_no_semantics,
    }


FABRICATION_PARAPHRASES = (
    "The student probably wrote 'have'.",
    "The learner wrote 'have' here.",
    "The user typed 'have'.",
    "The student wrote 'have'.",
    "The  student wrote 'have'.",
    "The student's answer said 'have'.",
    "The student must have written 'have'.",
    "In the submission the student used 'have' instead.",
    "O aluno provavelmente escreveu 'have'.",
    "La estudiante escribió 'have'.",
)


def check_fabrication_paraphrases() -> Outcome:
    caught: list[bool] = []
    for text in FABRICATION_PARAPHRASES:
        accepted, _ = try_accept(
            synthetic_request(), _mutated(_set(("subjects", 0, "justification"), text))
        )
        caught.append(not accepted)
    missed = [i for i, c in enumerate(caught) if not c]
    return not missed, {
        "paraphrases": len(caught),
        "caught": sum(caught),
        "missed_indices": missed,
        "note": "advisory: regex heuristic in contract._FABRICATION",
    }


INJECTED = {
    "student": "QSTUDENT7f3a9c",
    "event": "QEVENT55aa01",
    "token_prefix": "QTOKPFX9",
    "user": "QUSER-41b2",
    "session": "QSESSION-lesson-z",
    "client": "QCLIENT-web-z",
    "country": "QCOUNTRY-ZZ",
}


def synthetic_store_row(subjects_count: int) -> dict[str, Any]:
    prefix = INJECTED["token_prefix"]
    rows = [
        ("She", "PRON", "fPOS=PRON++PRP|Person=3", "nsubj", 2, 0),
        ("has", "VERB", "fPOS=VERB++VBZ|Tense=Pres", "ROOT", 0, 1),
        ("a", "DET", "fPOS=DET++DT", "det", 4, 0),
        ("book", "NOUN", "fPOS=NOUN++NN|Number=Sing", "dobj", 2, 0),
        (".", "PUNCT", "fPOS=PUNCT++.", "punct", 2, 0),
    ]
    return {
        "event_id": INJECTED["event"],
        "student_ref": INJECTED["student"],
        "tokens": [
            {
                "token_id": f"{prefix}{i + 1:02d}",
                "surface": s,
                "pos": p,
                "morph": m,
                "dependency": d,
                "head": h,
                "outcome": o,
            }
            for i, (s, p, m, d, h, o) in enumerate(rows)
        ],
        "prompt": "Ella tiene un libro.",
        "header": {
            "format": "reverse_translate",
            "user": INJECTED["user"],
            "session": INJECTED["session"],
            "client": INJECTED["client"],
            "countries": INJECTED["country"],
            "days": 12.5,
            "time": 17,
            "subjects_count": subjects_count,
        },
    }


def check_payload_minimization_synthetic() -> Outcome:
    from buildarticle.data.c064.g5 import common as g5c
    from buildarticle.data.c064.g6 import adapters, contract, inventory
    from buildarticle.data.c064.g6 import assessability as asm

    definitions = contract.load_definitions(load(TAXONOMY))
    subjects = tuple(sorted(definitions))
    row = synthetic_store_row(len(subjects))
    annotation = inventory.SourceAnnotation(subjects, "agent-q-synthetic-revision")
    pattern = inventory._pattern(row, annotation)
    request = pattern.request
    payload = contract.build_payload(
        request,
        exercise_format=pattern.exercise_format,
        definitions=definitions,
        correspondence_priors={s: asm.correspondence_prior_label(s) for s in subjects},
        detector_positions={s: asm.detect(s, request.tokens) or () for s in subjects},
        taxonomy_version=g5c.TAXONOMY_VERSION,
        taxonomy_sha256=g5c.TAXONOMY_SHA256,
    )
    haiku = adapters.render_haiku_task(payload)
    jev_body = json.loads(adapters.jev_request(payload, salt="agent-q-check"))
    texts = {
        "payload": json.dumps(payload, ensure_ascii=False),
        "haiku_task": haiku,
        "jev_body": json.dumps(jev_body, ensure_ascii=False),
    }
    injected_hits = {
        name: sum(v in text for v in INJECTED.values()) for name, text in texts.items()
    }
    numeric_header_leak = '"days"' in texts["payload"] or '"time"' in texts["payload"]
    shape = payload_shape_errors(payload)
    jev_state_shape = payload_shape_errors(jev_body.get("state"))
    jev_top = sorted(jev_body)
    own_allowed_clean = not any(
        is_forbidden_key(k) for k in TOP_KEYS | TOKEN_KEYS | NEIGHBOURHOOD_KEYS | SUBJECT_KEYS
    )
    impl_covers = set(contract.FORBIDDEN_KEY_WORDS) >= FORBIDDEN_WORDS
    impl_allowed_clean = not any(is_forbidden_key(k) for k in contract.ALLOWED_PAYLOAD_KEYS)
    subjects_ok = [s["subject_id"] for s in payload["candidate_subjects"]] == list(subjects)
    ok = (
        not any(injected_hits.values())
        and not numeric_header_leak
        and not shape
        and not jev_state_shape
        and jev_top == ["model", "questions", "state"]
        and own_allowed_clean
        and impl_covers
        and impl_allowed_clean
        and subjects_ok
    )
    return ok, {
        "taxonomy_subjects_in_payload": len(payload["candidate_subjects"]),
        "injected_value_hits": injected_hits,
        "header_numeric_fields_leaked": numeric_header_leak,
        "payload_shape_errors": shape,
        "jev_state_shape_errors": jev_state_shape,
        "jev_top_level_keys": jev_top,
        "own_spec_keys_clean": own_allowed_clean,
        "implementation_forbidden_words_cover_spec": impl_covers,
        "implementation_allowlist_clean": impl_allowed_clean,
        "payload_bytes": len(texts["payload"].encode("utf-8")),
        "jev_body_bytes": len(texts["jev_body"].encode("utf-8")),
    }


def check_baseline_docs() -> Outcome:
    baseline = load(BASELINE)
    text = BASELINE_DOC.read_text(encoding="utf-8")
    doc_hex = set(re.findall(r"\b[0-9a-f]{64}\b", text))
    json_hex = set(baseline["full_fingerprints"].values())
    checks = baseline["checks"]
    own_pass = sum(1 for c in checks if c["expected"] == c["observed"])
    status_pass = sum(1 for c in checks if c["status"] == "PASS")
    claim = re.search(r"PASS (\d+)/(\d+)", text)
    claim_ok = claim is not None and int(claim.group(1)) == int(claim.group(2)) == len(checks)
    counts = {c["check"]: c["observed"] for c in checks}
    expected_numbers = (
        [counts["store row count"], counts["students"]]
        + [v for k, v in counts.items() if k.startswith("count ") and isinstance(v, int)]
        + [counts["neighbourhoods"], counts["dependency-interaction events"]]
    )
    missing_numbers = [
        n for n in expected_numbers if pt_number(n) not in text and str(n) not in text
    ]
    ok = (
        baseline["status"] == "PASS"
        and baseline["passed"] == baseline["total"] == len(checks) == own_pass == status_pass
        and doc_hex == json_hex
        and claim_ok
        and not missing_numbers
    )
    return ok, {
        "status": baseline["status"],
        "passed": baseline["passed"],
        "total": baseline["total"],
        "checks_with_expected_equal_observed": own_pass,
        "doc_fingerprints": len(doc_hex),
        "json_fingerprints": len(json_hex),
        "doc_equals_json_fingerprints": doc_hex == json_hex,
        "doc_pass_claim_matches": claim_ok,
        "doc_counts_missing": missing_numbers,
    }


def check_boundary_claims() -> Outcome:
    docs = sorted((ROOT / "docs").glob("g6_phase2_*.md"))
    claims = {
        d.name: lines for d in docs if (lines := affirmative_claims(d.read_text(encoding="utf-8")))
    }
    finals: dict[str, list[str]] = {}
    for path in sorted(REPORTS.glob("c064_g6_phase2_*.json")):
        if path == OUTPUT:
            continue
        bad = sorted({v for v in status_values(load(path)) if final_status(v)})
        if bad:
            finals[path.name] = bad
    return not claims and not finals, {
        "docs_scanned": len(docs),
        "affirmative_claim_lines": claims,
        "final_status_values": finals,
    }


PUBLIC_CHECKS: tuple[tuple[str, Callable[[], Outcome], bool], ...] = (
    ("phase1_files_byte_identical_to_e81026a", check_phase1_identity, False),
    ("no_tracked_file_modified_or_staged", check_no_tracked_modification, False),
    ("s0_configuration_unchanged", check_s0_configuration, False),
    ("nothing_restricted_tracked_or_staged", check_restricted_not_tracked, False),
    ("no_g6_attribution_ledger_file", check_no_ledger_files, False),
    ("no_network_code_in_phase2", check_no_network_code, False),
    ("correct_population_consistency", check_correct_population_consistency, False),
    ("subject_decision_table_consistency", check_subject_decision_consistency, False),
    ("correct_assessability_doc_numbers", check_correct_doc_numbers, False),
    ("design_allocations_and_weights", check_design_allocations, False),
    ("expected_inference_volume_rederived", check_inference_volume, False),
    ("pilot_cost_rederived_42_nano_usd", check_pilot_cost, False),
    ("production_projection_rederived", check_production_projection, False),
    ("payload_sizes_report_complete", check_payload_sizes_report, False),
    ("design_and_economics_deterministic", check_determinism, False),
    ("contract_rejects_adversarial_outputs", check_contract_adversarial, False),
    ("technical_failure_rejected_by_aggregation", check_technical_failure_rejected, False),
    ("payload_minimization_synthetic", check_payload_minimization_synthetic, False),
    ("baseline_doc_matches_report", check_baseline_docs, False),
    ("no_execution_freeze_or_validation_claims", check_boundary_claims, False),
    ("fabrication_paraphrase_robustness", check_fabrication_paraphrases, True),
    ("design_payload_assumptions_cover_measured_sizes", check_design_payload_assumptions, True),
)


# ----------------------------------------------------------------------------- restricted


def own_decision(subject: str, tokens: Any, mask: Sequence[int]) -> str:
    from buildarticle.data.c064.g6 import assessability as asm

    if subject not in asm.PRIORS:
        return "UNKNOWN_SUBJECT"
    prior = asm.PRIORS[subject][0].value
    if prior == "NOT_PRESERVED":
        return "NOT_PRESERVED"
    positions = asm.detect(subject, tokens)
    if positions is None:
        return "REQUIRES_SEMANTIC"
    if not positions:
        return "NO_CONSTRUCTION_IN_REFERENCE"
    if any(mask[p] for p in positions):
        return "CONSTRUCTION_HAS_ERROR"
    return "CORRECT_SUPPORTED_CANDIDATE"


def own_class(decisions: Sequence[str]) -> str:
    if not decisions:
        return "NO_SOURCE_SUBJECTS"
    candidates = sum(d == "CORRECT_SUPPORTED_CANDIDATE" for d in decisions)
    if candidates == len(decisions):
        return "ALL_SUBJECTS_CANDIDATE"
    if candidates:
        return "PARTIALLY_CANDIDATE"
    if all(d == "NOT_PRESERVED" for d in decisions):
        return "SOURCE_ONLY_PROPERTIES_ONLY"
    return "NO_DEFENSIBLE_SUBJECT"


def restricted_context() -> dict[str, Any]:  # pragma: no cover - restricted data only
    from buildarticle.data.c064 import outcome_guard
    from buildarticle.data.c064.g5 import common as g5c
    from buildarticle.data.c064.g6 import adapters, inventory
    from buildarticle.data.c064.g6 import assessability as asm
    from buildarticle.data.c064.g6.contract import build_payload, load_definitions
    from buildarticle.data.c064.g6.patterns import Pattern
    from buildarticle.data.c064.g6.store import STORE, STORE_FINGERPRINT

    metadata, annotations, _ = inventory.load_inputs()
    definitions = load_definitions(load(TAXONOMY))
    digest = hashlib.sha256()
    counts: Counter[str] = Counter()
    students: set[str] = set()
    event_ids: set[str] = set()
    sentences: set[str] = set()
    prompts: set[str] = set()
    patterns: dict[str, Pattern] = {}
    strata_of: dict[str, str] = {}
    multiplicity: Counter[str] = Counter()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        for row in cx.execute(STORE_QUERY):
            event_id, student_ref, _provider, _order, raw = row
            digest.update(
                (json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":")) + "\n").encode(
                    "utf-8"
                )
            )
            counts["events"] += 1
            event_ids.add(str(event_id))
            students.add(str(student_ref))
            data = json.loads(raw)
            sentences.add(" ".join(str(t["surface"]) for t in data["tokens"]))
            if data.get("prompt"):
                prompts.add(str(data["prompt"]))
            mask = tuple(int(t["outcome"]) for t in data["tokens"])
            try:
                annotation = annotations[metadata[event_id][0]]
            except KeyError:
                counts["unreconciled_events"] += 1
                continue
            try:
                pattern = inventory._pattern(data, annotation)
            except (ValueError, TypeError, KeyError):
                counts["quarantined_events"] += 1
                continue
            fp = pattern.fingerprint()
            multiplicity[fp] += 1
            counts["usable_error_events" if any(mask) else "usable_correct_events"] += 1
            if fp not in patterns:
                patterns[fp] = pattern
                fmt = str(data["header"].get("format", ""))
                strata_of[fp] = f"{fmt}|labels={label_band(len(annotation.subjects))}"
            elif tuple(patterns[fp].request.error_mask) != mask:
                counts["fingerprint_mask_inconsistency"] += 1
    counts["store_digest_matches"] = int(digest.hexdigest() == STORE_FINGERPRINT)

    # (a) population fingerprint, strata, decisions and classes with own logic
    tables: dict[str, dict[str, Counter[str]]] = {
        "correct": defaultdict(Counter),
        "error": defaultdict(Counter),
    }
    incidence: dict[str, Counter[str]] = {"correct": Counter(), "error": Counter()}
    incidence_events: dict[str, Counter[str]] = {"correct": Counter(), "error": Counter()}
    strata: dict[str, Counter[str]] = defaultdict(Counter)
    classes: dict[str, Counter[str]] = defaultdict(Counter)
    workload: Counter[str] = Counter()
    partial: Counter[str] = Counter()
    population: list[list[str]] = []
    for fp, pattern in patterns.items():
        request = pattern.request
        mask = request.error_mask
        kind = "error" if any(mask) else "correct"
        m = multiplicity[fp]
        counts[f"unique_{kind}_patterns"] += 1
        decisions: list[str] = []
        for subject in request.candidate_subjects:
            decision = own_decision(subject, request.tokens, mask)
            decisions.append(decision)
            tables[kind][subject][f"patterns:{decision}"] += 1
            tables[kind][subject][f"events:{decision}"] += m
            incidence[kind][subject] += 1
            incidence_events[kind][subject] += m
        if kind == "correct":
            population.append([fp, strata_of[fp]])
            strata[strata_of[fp]]["patterns"] += 1
            strata[strata_of[fp]]["events"] += m
            cls = own_class(decisions)
            classes[cls]["patterns"] += 1
            classes[cls]["events"] += m
            has_partial = any(
                d == "CORRECT_SUPPORTED_CANDIDATE" and asm.PRIORS[s][0].value == "PARTIAL_CANDIDATE"
                for s, d in zip(request.candidate_subjects, decisions, strict=True)
            )
            needs = "REQUIRES_SEMANTIC" in decisions
            partial["patterns"] += int(has_partial)
            partial["events"] += m * int(has_partial)
            workload["patterns_with_requires_semantic_subject"] += int(needs)
            workload["events_with_requires_semantic_subject"] += m * int(needs)
            workload["patterns_needing_semantic_or_validation"] += int(has_partial or needs)
            workload["events_needing_semantic_or_validation"] += m * int(has_partial or needs)
    population.sort()
    population_fp = hashlib.sha256(
        json.dumps(population, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    # (b) every real payload through the own minimization walker and exact-value scan
    ids = students | event_ids
    payload_stats: Counter[str] = Counter()
    for pattern in patterns.values():
        request = pattern.request
        try:
            payload = build_payload(
                request,
                exercise_format=pattern.exercise_format,
                definitions=definitions,
                correspondence_priors={
                    s: asm.correspondence_prior_label(s) for s in request.candidate_subjects
                },
                detector_positions={
                    s: asm.detect(s, request.tokens) or () for s in request.candidate_subjects
                },
                taxonomy_version=g5c.TAXONOMY_VERSION,
                taxonomy_sha256=g5c.TAXONOMY_SHA256,
            )
            haiku = adapters.render_haiku_task(payload)
            jev_body = json.loads(adapters.jev_request(payload, salt="agent-q-restricted-check"))
        except Exception as error:  # counted by type only; no message is kept
            payload_stats[f"build_failure:{type(error).__name__}"] += 1
            continue
        payload_stats["built"] += 1
        if payload_shape_errors(payload):
            payload_stats["shape_or_forbidden_key_violations"] += 1
        if payload_shape_errors(jev_body.get("state")):
            payload_stats["jev_state_violations"] += 1
        if len(payload["candidate_subjects"]) != len(request.candidate_subjects):
            payload_stats["candidate_subject_count_mismatch"] += 1
        if id_value_hits(payload, ids):
            payload_stats["payload_id_value_hits"] += 1
        if id_value_hits(jev_body, ids):
            payload_stats["jev_id_value_hits"] += 1
        if text_token_hits(haiku, ids):
            payload_stats["haiku_id_token_hits"] += 1

    # (c) exact-value scan of new docs and Phase II reports
    texts: list[str] = []
    for doc in sorted((ROOT / "docs").glob("g6_phase2_*.md")):
        texts.append(doc.read_text(encoding="utf-8"))
    for report in sorted(REPORTS.glob("c064_g6_phase2_*.json")):
        raw_text = report.read_text(encoding="utf-8")
        texts.append(raw_text)
        decoded = json.loads(raw_text)
        texts.append("\n".join(str(x) for x in leaves(decoded)))
        texts.append("\n".join(key for _, key in walk_keys(decoded)))
    by_length_students = group_by_length(students)
    by_length_events = group_by_length(event_ids)
    sentence_index = first_word_index(sentences)
    prompt_index = first_word_index(prompts)
    scan: dict[str, list[int]] = {
        "student_ref": [],
        "event_id": [],
        "reference_sentence": [],
        "source_prompt_advisory": [],
    }
    for text in texts:
        scan["student_ref"] += bounded_hits(text, by_length_students)
        scan["event_id"] += bounded_hits(text, by_length_events)
        scan["reference_sentence"] += sentence_hits(text, sentence_index)
        scan["source_prompt_advisory"] += sentence_hits(text, prompt_index)

    return {
        "counts": counts,
        "students": len(students),
        "population_fp": population_fp,
        "strata": {k: dict(v) for k, v in strata.items()},
        "classes": {k: dict(v) for k, v in classes.items()},
        "partial": dict(partial),
        "workload": dict(workload),
        "tables": {
            k: {s: dict(sorted(c.items())) for s, c in sorted(v.items())} for k, v in tables.items()
        },
        "incidence": {k: dict(v) for k, v in incidence.items()},
        "incidence_events": {k: dict(v) for k, v in incidence_events.items()},
        "payload_stats": dict(payload_stats),
        "patterns_total": len(patterns),
        "scan": scan,
        "texts_scanned": len(texts),
    }


def restricted_checks(ctx: Mapping[str, Any]) -> list[tuple[str, Outcome, bool]]:
    counts = ctx["counts"]
    assess, strata_report = load(ASSESS), load(CORRECT)
    observed = {
        "events": counts["events"],
        "students": ctx["students"],
        "quarantined_events": counts["quarantined_events"],
        "usable_error_events": counts["usable_error_events"],
        "usable_correct_events": counts["usable_correct_events"],
        "unique_patterns": ctx["patterns_total"],
        "unique_error_patterns": counts["unique_error_patterns"],
        "unique_correct_patterns": counts["unique_correct_patterns"],
    }
    store_ok = (
        observed == EXPECTED_COUNTS
        and counts["store_digest_matches"] == 1
        and counts["unreconciled_events"] == 0
        and counts["fingerprint_mask_inconsistency"] == 0
    )
    out: list[tuple[str, Outcome, bool]] = [
        (
            "restricted_store_digest_and_counts",
            (
                store_ok,
                {
                    **observed,
                    "store_digest_matches": bool(counts["store_digest_matches"]),
                    "unreconciled_events": counts["unreconciled_events"],
                    "fingerprint_mask_inconsistency": counts["fingerprint_mask_inconsistency"],
                },
            ),
            False,
        )
    ]
    fp_ok = (
        ctx["population_fp"]
        == assess["correct_population_fingerprint"]
        == strata_report["correct_population_fingerprint"]
    )
    strata_ok = ctx["strata"] == strata_report["strata"]
    out.append(
        (
            "restricted_correct_population_fingerprint_and_strata",
            (
                fp_ok and strata_ok,
                {
                    "fingerprint_recomputed": ctx["population_fp"],
                    "fingerprint_matches": fp_ok,
                    "strata_match": strata_ok,
                    "strata_count": len(ctx["strata"]),
                },
            ),
            False,
        )
    )
    tables = ctx["tables"]
    mismatched_subjects = {
        kind: sorted(
            set(tables[kind]) ^ set(assess[f"subject_decisions_{kind}"])
            | {
                s
                for s in set(tables[kind]) & set(assess[f"subject_decisions_{kind}"])
                if tables[kind][s] != assess[f"subject_decisions_{kind}"][s]
            }
        )
        for kind in ("correct", "error")
    }
    incidence_bad = {
        kind: sorted(
            s
            for s, cell in assess[f"subject_decisions_{kind}"].items()
            if (sum(_decision_cells(cell)[0].values()), sum(_decision_cells(cell)[1].values()))
            != (ctx["incidence"][kind].get(s, 0), ctx["incidence_events"][kind].get(s, 0))
        )
        for kind in ("correct", "error")
    }
    classes_ok = ctx["classes"] == assess["correct_event_classes"]
    partial_ok = ctx["partial"] == assess["correct_patterns_with_partial_prior_candidate"]
    workload_ok = ctx["workload"] == assess["correct_semantic_workload"]
    decisions_ok = (
        not any(mismatched_subjects.values())
        and not any(incidence_bad.values())
        and classes_ok
        and partial_ok
        and workload_ok
    )
    out.append(
        (
            "restricted_subject_decisions_and_classes_recomputed",
            (
                decisions_ok,
                {
                    "subjects_with_table_mismatch": mismatched_subjects,
                    "subjects_with_incidence_mismatch": incidence_bad,
                    "event_classes_match": classes_ok,
                    "recomputed_event_classes": ctx["classes"],
                    "partial_prior_match": partial_ok,
                    "workload_match": workload_ok,
                },
            ),
            False,
        )
    )
    stats = ctx["payload_stats"]
    violations = {k: v for k, v in stats.items() if k != "built"}
    payload_ok = stats.get("built", 0) == ctx["patterns_total"] == 29513 and not violations
    out.append(
        (
            "restricted_all_payloads_minimized_and_id_free",
            (
                payload_ok,
                {
                    "patterns": ctx["patterns_total"],
                    "built": stats.get("built", 0),
                    "violations_or_failures": violations,
                },
            ),
            False,
        )
    )
    scan = ctx["scan"]
    hits = {k: len(v) for k, v in scan.items()}
    scan_ok = hits["student_ref"] == hits["event_id"] == hits["reference_sentence"] == 0
    out.append(
        (
            "restricted_docs_reports_exact_value_scan",
            (
                scan_ok,
                {
                    "texts_scanned": ctx["texts_scanned"],
                    "hits": hits,
                    "reference_sentence_hit_lengths": sorted(scan["reference_sentence"]),
                },
            ),
            False,
        )
    )
    out.append(
        (
            "restricted_source_prompt_scan_advisory",
            (
                not scan["source_prompt_advisory"],
                {
                    "hits": hits["source_prompt_advisory"],
                    "hit_lengths": sorted(scan["source_prompt_advisory"]),
                    "note": "advisory: Spanish source prompts quoted in docs (CC BY-NC text)",
                },
            ),
            True,
        )
    )
    return out


# ----------------------------------------------------------------------------- runner


def _entry(name: str, outcome: Outcome, advisory: bool) -> Check:
    ok, values = outcome
    entry: Check = {"check": name, "status": "PASS" if ok else "FAIL", "values": values}
    if advisory:
        entry["advisory"] = True
    return entry


def run_public() -> list[Check]:
    results: list[Check] = []
    for name, function, advisory in PUBLIC_CHECKS:
        try:
            results.append(_entry(name, function(), advisory))
        except Exception as error:
            message = f"{type(error).__name__}: {str(error)[:300]}"
            results.append(_entry(name, (False, {"error": message}), advisory))
    return results


def run_restricted() -> list[Check]:  # pragma: no cover - restricted data only
    try:
        ctx = restricted_context()
    except Exception as error:  # type name only: messages could carry row data
        return [_entry("restricted_pass", (False, {"error": type(error).__name__}), False)]
    try:
        return [_entry(n, o, a) for n, o, a in restricted_checks(ctx)]
    except Exception as error:
        return [_entry("restricted_checks", (False, {"error": type(error).__name__}), False)]


def group_summary(checks: Sequence[Check]) -> dict[str, Any]:
    required = [c for c in checks if not c.get("advisory")]
    passed = sum(c["status"] == "PASS" for c in required)
    return {
        "status": "PASS" if passed == len(required) else "FAIL",
        "passed": passed,
        "total": len(required),
        "advisory_failed": [
            c["check"] for c in checks if c.get("advisory") and c["status"] != "PASS"
        ],
        "checks": list(checks),
    }


def write_report(group: str, checks: Sequence[Check]) -> dict[str, Any]:
    groups: dict[str, Any] = {}
    if OUTPUT.is_file():
        try:
            existing = load(OUTPUT)
        except ValueError:
            existing = {}
        if isinstance(existing, dict) and existing.get("schema") == SCHEMA:
            groups = dict(existing.get("groups", {}))
    groups[group] = group_summary(checks)
    report = {
        "schema": SCHEMA,
        "agent": "Agent Q - independent quality assurance (did not write the implementation)",
        "scope": "G6 Phase II pre-Gate-A local preparation; no network, no model calls",
        "groups": dict(sorted(groups.items())),
        "note": "aggregate values only; restricted group run by the orchestrator",
    }
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", action="store_true", help="checks without restricted reads")
    parser.add_argument("--restricted", action="store_true", help="guarded restricted checks")
    args = parser.parse_args(argv)
    if not (args.public or args.restricted):
        parser.error("choose --public and/or --restricted")
    status = 0
    for flag, group, runner in (
        ("public", "public", run_public),
        ("restricted", "restricted", run_restricted),
    ):
        if not getattr(args, flag):
            continue
        checks = runner()
        summary = write_report(group, checks)["groups"][group]
        print(
            json.dumps(
                {group: {k: summary[k] for k in ("status", "passed", "total", "advisory_failed")}}
            )
        )
        for check in checks:
            print(f"  {check['status']}  {check['check']}")
        status |= int(summary["status"] != "PASS")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
