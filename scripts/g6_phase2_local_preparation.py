"""G6 Phase II local preparation: baseline integrity + local assessability analysis.

Authorized local deterministic processing of project-training outcomes only. Reads the
guarded G6 restricted projection; writes AGGREGATE reports only (no text, no masks, no
event/student/pattern identifiers). No external transmission, no model calls.

Outputs:
  data/reports/c064_g6_phase2_baseline_integrity.json
  data/reports/c064_g6_phase2_assessability_local.json
  data/reports/c064_g6_phase2_correct_strata.json
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g6 import assessability as asm
from buildarticle.data.c064.g6 import inventory, population
from buildarticle.data.c064.g6.store import STORE
from buildarticle.data.c064.g52r.eligibility import semantic_fingerprint

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "data/reports"
ROW_QUERY = (
    "SELECT event_id, student_ref, provider, replay_order, payload FROM events ORDER BY rowid"
)
EXPECTED: dict[str, Any] = {
    "commit": "e81026a",
    "bundle_v3_sha256": "3534fbe35bf50690fe8f939826f0cd93952a53313c98870d2fea52b978c2b202",
    "store_logical_sha256": "6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938",
    "annotation_store_physical_sha256": (
        "c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303"
    ),
    "population_fingerprint": "1842ab89522560b40700e41cc943f80a0d887ae5b320c1a7ca211a42c66f14b1",
    "eligibility_fingerprint": "d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1",
    "taxonomy_sha256_lf": g5c.TAXONOMY_SHA256,
    "counts": {
        "students": 1815,
        "events": 535638,
        "token_observations": 1699654,
        "incorrect_token_observations": 185891,
        "fully_correct_events": 396740,
        "events_with_errors": 138898,
        "quarantined_events": 12904,
        "usable_error_events": 134980,
        "usable_correct_events": 387754,
        "unique_patterns": 29513,
        "unique_error_patterns": 22079,
        "unique_correct_patterns": 7434,
        "potential_error_reuse": 112901,
        "neighbourhoods": 179739,
        "dependency_interaction_events": 22795,
        "taxonomy_subjects": 38,
        "preliminary_candidates": 27,
        "probability_strata": 18,
        "directed_strata": 9,
    },
}


def sha256_file(path: Path, *, lf: bool = False) -> str:
    data = path.read_bytes()
    if lf:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def check(results: list[dict[str, Any]], name: str, expected: Any, observed: Any) -> None:
    results.append(
        {
            "check": name,
            "expected": expected,
            "observed": observed,
            "status": "PASS" if expected == observed else "FAIL",
        }
    )


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def independent_store_digest() -> tuple[str, int, str]:
    """Recompute the logical store fingerprint with separate code (not VerifiedRows)."""
    digest = hashlib.sha256()
    count = 0
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        meta = dict(cx.execute("SELECT key, value FROM metadata"))
        for row in cx.execute(ROW_QUERY):
            digest.update(
                (json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            )
            count += 1
    return digest.hexdigest(), count, meta.get("content_sha256", "")


def label_band(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2+"


def analyse() -> dict[str, Any]:
    """One guarded pass: independent counts and the candidate assessability rule."""
    metadata, annotations, eligible = inventory.load_inputs()
    counts: Counter[str] = Counter()
    students: set[str] = set()
    seen: dict[str, tuple[bool, str, tuple[asm.SubjectAssessment, ...]]] = {}
    multiplicity: Counter[str] = Counter()
    for_decision: dict[str, dict[str, Counter[str]]] = {
        "correct": defaultdict(Counter),
        "error": defaultdict(Counter),
    }
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        for event_id, student, _, _, raw in cx.execute(ROW_QUERY):
            payload = json.loads(raw)
            prompt_key, _ = metadata[event_id]
            annotation = annotations[prompt_key]
            mask = tuple(int(t["outcome"]) for t in payload["tokens"])
            students.add(student)
            counts["events"] += 1
            counts["token_observations"] += len(mask)
            counts["incorrect_token_observations"] += sum(mask)
            counts["events_with_errors" if any(mask) else "fully_correct_events"] += 1
            try:
                pattern = inventory._pattern(payload, annotation)
            except (ValueError, TypeError, KeyError):
                counts["quarantined_events"] += 1
                continue
            fp = pattern.fingerprint()
            multiplicity[fp] += 1
            if fp not in seen:
                tokens = pattern.request.tokens
                assessments = tuple(asm.assess(s, tokens, mask) for s in annotation.subjects)
                stratum = f"{pattern.exercise_format}|labels={label_band(len(annotation.subjects))}"
                seen[fp] = (any(mask), stratum, assessments)
    strata_correct: dict[str, Counter[str]] = defaultdict(Counter)
    event_class: dict[str, Counter[str]] = defaultdict(Counter)
    partial_prior_patterns = Counter[str]()
    semantic_needed = Counter[str]()
    for fp, (has_errors, stratum, assessments) in seen.items():
        m = multiplicity[fp]
        kind = "error" if has_errors else "correct"
        counts[f"unique_{kind}_patterns"] += 1
        counts[f"usable_{kind}_events"] += m
        for a in assessments:
            cell = for_decision[kind][a.subject_id]
            cell[f"patterns:{a.decision.value}"] += 1
            cell[f"events:{a.decision.value}"] += m
        if kind == "correct":
            strata_correct[stratum]["patterns"] += 1
            strata_correct[stratum]["events"] += m
            cls = asm.classify_event(assessments).value
            event_class[cls]["patterns"] += 1
            event_class[cls]["events"] += m
            candidate_partial = any(
                a.decision is asm.CorrectDecision.CORRECT_SUPPORTED_CANDIDATE
                and a.prior is asm.Prior.PARTIAL_CANDIDATE
                for a in assessments
            )
            partial_prior_patterns["patterns"] += int(candidate_partial)
            partial_prior_patterns["events"] += m * int(candidate_partial)
            needs = any(a.decision is asm.CorrectDecision.REQUIRES_SEMANTIC for a in assessments)
            semantic_needed["patterns_with_requires_semantic_subject"] += int(needs)
            semantic_needed["events_with_requires_semantic_subject"] += m * int(needs)
            validate = candidate_partial or needs
            semantic_needed["patterns_needing_semantic_or_validation"] += int(validate)
            semantic_needed["events_needing_semantic_or_validation"] += m * int(validate)
    counts["unique_patterns"] = len(seen)
    counts["potential_error_reuse"] = (
        counts["usable_error_events"] - counts["unique_error_patterns"]
    )
    correct_population = sorted(
        [fp, stratum] for fp, (has_errors, stratum, _) in seen.items() if not has_errors
    )
    correct_fp = hashlib.sha256(
        json.dumps(correct_population, separators=(",", ":")).encode()
    ).hexdigest()

    def subject_table(kind: str) -> dict[str, dict[str, int]]:
        return {s: dict(sorted(c.items())) for s, c in sorted(for_decision[kind].items())}

    return {
        "counts": dict(sorted(counts.items())),
        "students": len(students),
        "eligible_count": len(eligible),
        "correct_population_fingerprint": correct_fp,
        "correct_strata": {k: dict(v) for k, v in sorted(strata_correct.items())},
        "correct_event_classes": {k: dict(v) for k, v in sorted(event_class.items())},
        "correct_patterns_with_partial_prior_candidate": dict(partial_prior_patterns),
        "correct_semantic_workload": dict(semantic_needed),
        "subject_decisions_correct": subject_table("correct"),
        "subject_decisions_error": subject_table("error"),
    }


def main() -> None:
    results: list[dict[str, Any]] = []
    check(
        results,
        "git HEAD is the verified Phase I closure commit",
        EXPECTED["commit"],
        git("rev-parse", "--short=7", "HEAD"),
    )
    changed = [p for p in git("diff", "--name-only", "HEAD").splitlines() if p]
    check(results, "no tracked Phase I file modified", [], changed)
    bundle = REPORTS / "m1_1_c064_G6_PHASE1_FOUNDATION_BUNDLE_V3.zip"
    check(results, "bundle V3 SHA-256", EXPECTED["bundle_v3_sha256"], sha256_file(bundle))
    manifest = json.loads(
        (ROOT / "data/manifests/c064_g6_phase1_closure_manifest.json").read_text(encoding="utf-8")
    )
    for rel, expected in manifest["artifacts_sha256"].items():
        path = ROOT / rel
        observed = sha256_file(path)
        if observed != expected:
            observed = sha256_file(path, lf=True)  # documented CRLF/LF working-tree distinction
        check(results, f"closure-manifest artifact {rel}", expected, observed)
    check(
        results,
        "manifest restricted projection fingerprint",
        EXPECTED["store_logical_sha256"],
        manifest["inputs"]["restricted_training_projection_logical_sha256"],
    )
    digest, rows, meta = independent_store_digest()
    check(results, "store metadata fingerprint", EXPECTED["store_logical_sha256"], meta)
    check(
        results,
        "store logical fingerprint (independent recompute)",
        EXPECTED["store_logical_sha256"],
        digest,
    )
    check(results, "store row count", EXPECTED["counts"]["events"], rows)
    check(
        results,
        "frozen annotation store physical SHA-256",
        EXPECTED["annotation_store_physical_sha256"],
        sha256_file(g5c.STORE),
    )
    policy = json.loads(
        (ROOT / "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json").read_text(
            encoding="utf-8"
        )
    )
    check(
        results,
        "preliminary eligibility semantic fingerprint",
        EXPECTED["eligibility_fingerprint"],
        semantic_fingerprint(policy),
    )
    check(results, "preliminary eligibility status", "PRELIMINARY_FROZEN", policy.get("status"))
    taxonomy = ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
    check(
        results,
        "frozen taxonomy SHA-256 (LF)",
        EXPECTED["taxonomy_sha256_lf"],
        sha256_file(taxonomy, lf=True),
    )
    subjects = [
        s["subject_id"]
        for d in json.loads(taxonomy.read_text(encoding="utf-8"))["domains"]
        for s in d["subjects"]
    ]
    check(results, "taxonomy subjects", EXPECTED["counts"]["taxonomy_subjects"], len(subjects))
    check(
        results,
        "assessability priors cover exactly the taxonomy",
        sorted(subjects),
        sorted(asm.PRIORS),
    )
    pop, evidence = population.run()
    check(
        results,
        "pilot population fingerprint (recomputed)",
        EXPECTED["population_fingerprint"],
        pop["population_fingerprint"],
    )
    check(
        results,
        "probability strata",
        EXPECTED["counts"]["probability_strata"],
        len(pop["probability_strata"]),
    )
    check(
        results,
        "directed strata",
        EXPECTED["counts"]["directed_strata"],
        len(pop["directed_strata"]),
    )
    check(
        results,
        "neighbourhoods",
        EXPECTED["counts"]["neighbourhoods"],
        evidence["counts"]["neighborhoods"],
    )
    check(
        results,
        "dependency-interaction events",
        EXPECTED["counts"]["dependency_interaction_events"],
        evidence["counts"]["error_events_with_dependency_interaction"],
    )
    local = analyse()
    check(results, "students", EXPECTED["counts"]["students"], local["students"])
    check(
        results,
        "preliminary candidates",
        EXPECTED["counts"]["preliminary_candidates"],
        local["eligible_count"],
    )
    for key in (
        "events",
        "token_observations",
        "incorrect_token_observations",
        "fully_correct_events",
        "events_with_errors",
        "quarantined_events",
        "usable_error_events",
        "usable_correct_events",
        "unique_patterns",
        "unique_error_patterns",
        "unique_correct_patterns",
        "potential_error_reuse",
    ):
        check(results, f"count {key}", EXPECTED["counts"][key], local["counts"].get(key))
    passed = sum(r["status"] == "PASS" for r in results)
    baseline = {
        "schema": "c064-g6-phase2-baseline-integrity-v1",
        "status": "PASS" if passed == len(results) else "FAIL",
        "passed": passed,
        "total": len(results),
        "checks": results,
        "full_fingerprints": {k: v for k, v in EXPECTED.items() if k not in ("counts", "commit")},
        "note": "JSON report hashes compared raw first, then with CRLF folded to LF (documented "
        "working-tree distinction). Recomputation reads the guarded projection locally only.",
    }
    (REPORTS / "c064_g6_phase2_baseline_integrity.json").write_text(
        json.dumps(baseline, indent=2) + "\n", encoding="utf-8"
    )
    assess_report = {
        "schema": "c064-g6-phase2-assessability-local-v1",
        "status": "CANDIDATE_RULE_NOT_VALIDATED",
        "protocol_version": asm.ASSESSABILITY_VERSION,
        "priors": {
            s: {"prior": p.value, "rationale": r} for s, (p, r) in sorted(asm.PRIORS.items())
        },
        "detector_subjects": sorted(asm.DETECTORS),
        **{
            k: local[k]
            for k in (
                "correct_population_fingerprint",
                "correct_event_classes",
                "correct_patterns_with_partial_prior_candidate",
                "correct_semantic_workload",
                "subject_decisions_correct",
                "subject_decisions_error",
            )
        },
        "interpretation": "CORRECT_SUPPORTED_CANDIDATE means a corresponding English construction "
        "was detected and all its tokens are correct; it is NOT CORRECT_SUPPORTED until the "
        "detector and prior are validated per subject against blinded semantic review in G6.3. "
        "Detection is construction-level, not a token alignment with the source instance.",
    }
    (REPORTS / "c064_g6_phase2_assessability_local.json").write_text(
        json.dumps(assess_report, indent=2) + "\n", encoding="utf-8"
    )
    strata = {
        "schema": "c064-g6-phase2-correct-strata-v1",
        "unit": "exact fully-correct pattern (usable dependency graph)",
        "stratification": "exercise format x source label band 0/1/2+",
        "correct_population_fingerprint": local["correct_population_fingerprint"],
        "strata": local["correct_strata"],
    }
    (REPORTS / "c064_g6_phase2_correct_strata.json").write_text(
        json.dumps(strata, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"baseline": baseline["status"], "passed": passed, "total": len(results)}))
    for r in results:
        if r["status"] != "PASS":
            print("FAIL", r["check"], r["expected"], r["observed"])


if __name__ == "__main__":
    main()
