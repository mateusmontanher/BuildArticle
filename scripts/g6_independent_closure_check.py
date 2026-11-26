"""Independent recomputation of G6 Phase I event strata, pilot population and evidence.

Does not import the G6 inventory, population, evidence, graph-audit or pattern modules.
Reads the guarded training projection read-only, recomputes the aggregates with separate
code and compares them with the committed aggregate reports. Output: check names, PASS
or FAIL and aggregate numbers only.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access, common
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "data/reports"
OUTPUT = ROOT / "data/processed/m1_1_c064_g6/sanitized/independent_closure_check.json"
EXPECTED_STORE = "6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938"


def heads_of(tokens: list[dict[str, Any]]) -> list[int | None] | None:
    """Zero-based heads (None for root) or None when the provider graph is invalid."""
    try:
        positions = [int(t["token_id"][-2:]) for t in tokens]
        raw = [int(t["head"]) for t in tokens]
    except (KeyError, TypeError, ValueError):
        return None
    if not tokens or positions != list(range(1, len(tokens) + 1)) or raw.count(0) != 1:
        return None
    for head, token in zip(raw, tokens, strict=True):
        if (head == 0) != (str(token["dependency"]).lower() == "root"):
            return None
        if head < 0 or head > len(tokens):
            return None
    heads = [None if h == 0 else h - 1 for h in raw]
    for start in range(len(tokens)):
        seen = set()
        cursor: int | None = start
        while cursor is not None:
            if cursor in seen:
                return None
            seen.add(cursor)
            cursor = heads[cursor]
    return heads


def quantiles(values: list[int], qs: tuple[float, ...]) -> dict[str, int]:
    ordered = sorted(values)
    return {str(q): ordered[int((len(ordered) - 1) * q)] for q in qs}


def main() -> None:
    events_meta = {e.event_id: e.prompt_key for e in access.iter_train_events()}
    annotations: dict[str, tuple[list[str], str]] = {}
    with access.connect_ro() as cx:
        for key, record in cx.execute(
            "SELECT u.prompt_key,k.record FROM units u JOIN cache k ON k.cache_key=u.cache_key "
            "WHERE u.phase='A1' AND u.pass_kind='primary' AND u.status='VALIDATED'"
        ):
            annotations[key] = (
                sorted(s["subject_id"] for s in json.loads(record)["subjects"]),
                hashlib.sha256(record.encode()).hexdigest(),
            )
    policy = json.loads(
        (ROOT / "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json").read_text(
            encoding="utf-8"
        )
    )
    eligible = {s for s, d in policy["dispositions"].items() if d["training"] == "CANDIDATE"}
    strata: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    counts: Counter[str] = Counter()
    evidence: Counter[str] = Counter()
    errors_per_student: Counter[str] = Counter()
    profiles: dict[str, dict[str, Any]] = {}
    correct_patterns: set[str] = set()
    digest = hashlib.sha256()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        for row in db.execute(
            "SELECT event_id, student_ref, provider, replay_order, payload "
            "FROM events ORDER BY rowid"
        ):
            digest.update(
                (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            )
            event_id, student, provider, _, raw = row
            event = json.loads(raw)
            tokens = event["tokens"]
            mask = [t["outcome"] for t in tokens]
            subjects, revision = annotations[events_meta[event_id]]
            n_err = sum(mask)
            errors_per_student[student] += int(n_err > 0)
            counts["events"] += 1
            counts["tokens"] += len(tokens)
            counts["error_tokens"] += n_err
            heads = heads_of(tokens)
            usable = heads is not None and event["prompt"] is not None
            if not subjects:
                presence = "no_source_subjects"
            elif set(subjects) & eligible:
                presence = "contains_preliminary_candidate"
            else:
                presence = "only_non_candidates"
            dims = {
                "exercise_format": str(event["header"].get("format", "missing")),
                "provider_partition": provider,
                "subject_density": str(len(subjects)),
                "sentence_length": str(len(tokens)),
                "incorrect_tokens": str(n_err),
                "graph_quality": "valid" if heads is not None else "quarantined",
                "preliminary_candidate_presence": presence,
                "alignment_quality": "cross_language_not_established",
            }
            cells = [strata[d][v] for d, v in dims.items()]
            cells += [strata["subject_event_incidences"][s] for s in subjects]
            for cell in cells:
                cell["events"] += 1
                cell["token_observations"] += len(tokens)
                cell["error_events"] += int(n_err > 0)
                cell["incorrect_tokens"] += n_err
            if not usable:
                counts["quarantined"] += 1
                counts["quarantined_error_events"] += int(n_err > 0)
                continue
            assert heads is not None
            canonical = json.dumps(
                {
                    "request": {
                        "tokens": [
                            {
                                "position": i,
                                "surface": t["surface"],
                                "pos": t["pos"],
                                "morphology": [["provider_raw", t["morph"]]],
                                "relation": t["dependency"],
                                "head": heads[i],
                            }
                            for i, t in enumerate(tokens)
                        ],
                        "error_mask": mask,
                        "source_prompt": event["prompt"],
                        "candidate_subjects": subjects,
                        "alignment_evidence": None,
                        "protocol_version": "g6-attribution-provisional-v1",
                    },
                    "exercise_format": event["header"].get("format", ""),
                    "source_language": "es",
                    "reference_language": "en",
                    "annotation_revision": revision,
                    "taxonomy_version": common.TAXONOMY_VERSION,
                    "schema_version": "g6-pattern-v1",
                },
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if n_err == 0:
                counts["usable_correct_events"] += 1
                correct_patterns.add(fingerprint)
                continue
            counts["usable_error_events"] += 1
            children: dict[int, list[int]] = defaultdict(list)
            for i, h in enumerate(heads):
                if h is not None:
                    children[h].append(i)
            interaction = False
            for i in (i for i, m in enumerate(mask) if m):
                h = heads[i]
                kids = children[i]
                sibs = [j for j in children[h] if j != i] if h is not None else []
                gov_err = h is not None and mask[h] == 1
                kid_err = any(mask[k] for k in kids)
                interaction = interaction or gov_err or kid_err
                evidence["neighborhoods"] += 1
                evidence["incorrect_root_tokens"] += int(h is None)
                evidence["governor_also_incorrect"] += int(gov_err)
                evidence["with_any_dependent"] += int(bool(kids))
                evidence["any_dependent_incorrect"] += int(kid_err)
                evidence["any_sibling_incorrect"] += int(any(mask[s] for s in sibs))
                evidence["relational_tokens_total"] += int(h is not None) + len(kids) + len(sibs)
            evidence["error_events_with_dependency_interaction"] += int(interaction)
            profile = profiles.setdefault(
                fingerprint,
                {
                    "format": event["header"].get("format", ""),
                    "subjects": subjects,
                    "errors": n_err,
                    "interaction": interaction,
                    "candidate": bool(set(subjects) & eligible),
                    "events": 0,
                    "students": set(),
                },
            )
            profile["events"] += 1
            profile["students"].add(student)
    checks: dict[str, bool] = {"store_fingerprint": digest.hexdigest() == EXPECTED_STORE}

    # A. Event strata against the committed G6.1 aggregate.
    committed = json.loads((REPORTS / "c064_g6_event_strata_aggregate.json").read_text("utf-8"))
    recomputed = {d: {v: dict(c) for v, c in vals.items()} for d, vals in strata.items()}
    for dimension, values in committed["event_strata"].items():
        checks[f"strata.{dimension}"] = values == recomputed.get(dimension)
    checks["strata.counts_core"] = all(
        committed["counts"][k] == v
        for k, v in (
            ("events", counts["events"]),
            ("tokens", counts["tokens"]),
            ("error_tokens", counts["error_tokens"]),
            ("quarantined_structure", counts["quarantined"]),
            ("usable_error_events", counts["usable_error_events"]),
            ("usable_events", counts["usable_error_events"] + counts["usable_correct_events"]),
        )
    )

    # B. Pilot population against the closure aggregate.
    pop = json.loads((REPORTS / "c064_g6_pilot_population_aggregate.json").read_text("utf-8"))
    incidence: Counter[str] = Counter()
    for p in profiles.values():
        for s in p["subjects"]:
            incidence[s] += p["events"]
    rare_cut = sorted(incidence.values())[int((len(incidence) - 1) * 0.25)]
    rare = {s for s, n in incidence.items() if n <= rare_cut}
    mult = sorted(p["events"] for p in profiles.values())
    high = max(mult[int((len(mult) - 1) * 0.9)], 2)
    prob: dict[str, Counter[str]] = defaultdict(Counter)
    directed: dict[str, Counter[str]] = defaultdict(Counter)
    entries = []
    for fp, p in profiles.items():
        n = len(p["subjects"])
        band = "0" if n == 0 else "1" if n == 1 else "2+"
        eband = "1" if p["errors"] == 1 else "2" if p["errors"] == 2 else "3+"
        stratum = f"{p['format']}|labels={band}|errors={eband}"
        tags = ["no_labels" if n == 0 else "single_label" if n == 1 else "multilabel"]
        tags += ["multiple_errors"] * (p["errors"] > 1)
        tags += ["dependency_interaction"] * p["interaction"]
        tags += ["rare_subject"] * bool(rare & set(p["subjects"]))
        tags += ["high_multiplicity"] * (p["events"] >= high)
        tags += ["singleton"] * (p["events"] == 1)
        tags += ["only_non_candidates"] * (n > 0 and not p["candidate"])
        prob[stratum]["patterns"] += 1
        prob[stratum]["events"] += p["events"]
        for tag in tags:
            directed[tag]["patterns"] += 1
            directed[tag]["events"] += p["events"]
        entries.append([fp, stratum, sorted(tags)])
    population_fp = hashlib.sha256(
        json.dumps(sorted(entries), separators=(",", ":")).encode()
    ).hexdigest()
    checks["population.error_patterns"] = pop["unique_error_patterns"] == len(profiles) == 22079
    checks["population.correct_patterns"] = pop["unique_correct_patterns"] == len(correct_patterns)
    checks["population.probability_strata"] = pop["probability_strata"] == {
        k: dict(v) for k, v in prob.items()
    }
    checks["population.directed_strata"] = pop["directed_strata"] == {
        k: dict(v) for k, v in directed.items()
    }
    checks["population.thresholds"] = (
        sorted(rare) == pop["proposed_thresholds"]["rare_subjects"]
        and high == pop["proposed_thresholds"]["high_multiplicity_threshold"]
    )
    checks["population.fingerprint"] = population_fp == pop["population_fingerprint"]
    routes = pop["routing_scenarios"]
    checks["population.routing"] = (
        routes["R0_no_cache_one_call_per_usable_error_event"]["calls"] == sum(mult)
        and routes["R1_exact_pattern_cache"]["calls"] == len(profiles)
        and routes["R2_exact_cache_labelled_patterns_only"]["calls"]
        == sum(1 for p in profiles.values() if p["subjects"])
        and routes["R3_exact_cache_preliminary_candidates_only"]["calls"]
        == sum(1 for p in profiles.values() if p["candidate"])
        and routes["excluded_quarantined_error_events"] == counts["quarantined_error_events"]
    )
    qs = (0.0, 0.25, 0.5, 0.75, 0.9, 0.99, 1.0)
    checks["population.student_quantiles"] = pop["error_events_per_student_quantiles"] == quantiles(
        list(errors_per_student.values()), qs
    ) and pop["students_per_error_pattern_quantiles"] == quantiles(
        [len(p["students"]) for p in profiles.values()], qs
    )

    # C. Evidence extraction against the closure aggregate.
    ev = json.loads((REPORTS / "c064_g6_evidence_extraction_aggregate.json").read_text("utf-8"))
    checks["evidence.neighborhood_counts"] = all(ev["counts"][k] == v for k, v in evidence.items())
    checks["evidence.neighborhoods_equal_valid_incorrect_tokens"] = (
        evidence["neighborhoods"]
        == committed["event_strata"]["graph_quality"]["valid"]["incorrect_tokens"]
    )
    result = {
        "schema": "g6-independent-closure-check-v1",
        "checks": dict(sorted(checks.items())),
        "passed": sum(checks.values()),
        "total": len(checks),
        "aggregates": {
            "events": counts["events"],
            "error_patterns": len(profiles),
            "neighborhoods": evidence["neighborhoods"],
            "population_fingerprint": population_fp,
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
