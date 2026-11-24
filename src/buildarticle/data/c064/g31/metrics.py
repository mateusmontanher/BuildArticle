"""Pure (stdlib-only) metrics of the G3.1-FC targeted revalidation.

This file is copied unchanged into the review bundle and run offline by ``reproduce_offline.py``: it must not import
anything from ``buildarticle``. Input: ``analysis_input.json`` (structured predictions over opaque unit ids, frozen
expectations, ledger rows, frozen criteria). Nothing here contains corpus text.
"""

from typing import Any


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _sets(data: dict[str, Any], p: str) -> dict[str, frozenset[str] | None]:
    out: dict[str, frozenset[str] | None] = {}
    for uid, o in data["passes"][p].items():
        out[uid] = frozenset(o["subjects"]) if o["valid"] and o["subjects"] is not None else None
    return out


def structural(data: dict[str, Any]) -> dict[str, Any]:
    n_units = len(data["units"])
    initial = [r for r in data["initial_results"]]
    first_valid = sum(1 for r in initial if r["strict_valid"])
    final_valid = sum(1 for p in ("1", "2") for o in data["passes"][p].values() if o["valid"])
    retries = sum(r["batch_size"] for r in data["ledger"] if r["attempt"] > 0)
    return {
        "distinct_prompts": n_units,
        "planned_outputs": 2 * n_units,
        "actual_outputs": sum(r["batch_size"] for r in data["ledger"]),
        "first_attempt_validity": round(first_valid / max(1, len(initial)), 6),
        "first_attempt_valid_outputs": f"{first_valid}/{len(initial)}",
        "post_retry_validity": round(final_valid / (2 * n_units), 6),
        "retry_count": retries,
        "invalid_subject_ids": sum(
            1
            for p in ("1", "2")
            for o in data["passes"][p].values()
            if o["subjects"] and any(s not in data["all_subject_ids"] for s in o["subjects"])
        ),
        "language_inapplicable_assignments": sum(
            1
            for p in ("1", "2")
            for uid, o in data["passes"][p].items()
            if o["subjects"]
            and any(
                s not in data["subject_ids_by_language"][data["units"][uid]["language"]]
                for s in o["subjects"]
            )
        ),
        "canonicalized_outputs": sum(1 for r in initial if r["canonicalized"]),
    }


def stability(data: dict[str, Any]) -> dict[str, Any]:
    s1, s2 = _sets(data, "1"), _sets(data, "2")
    uids = sorted(data["units"])
    both = [u for u in uids if s1[u] is not None and s2[u] is not None]
    exact = sum(1 for u in both if s1[u] == s2[u])
    jac: list[float] = []
    per_subject: dict[str, dict[str, Any]] = {}
    for u in both:
        a = s1[u] or frozenset()
        b = s2[u] or frozenset()
        jac.append(jaccard(a, b))
        for s in a | b:
            d = per_subject.setdefault(
                s, {"assigned_in_either_pass": 0, "assigned_in_both_passes": 0}
            )
            d["assigned_in_either_pass"] += 1
            d["assigned_in_both_passes"] += int(s in a and s in b)
    for d in per_subject.values():
        d["agreement"] = round(d["assigned_in_both_passes"] / d["assigned_in_either_pass"], 6)
    return {
        "prompts_compared": len(both),
        "exact_set_agreement": f"{exact}/{len(both)}",
        "exact_set_agreement_value": round(exact / max(1, len(both)), 6),
        "mean_jaccard": round(sum(jac) / max(1, len(jac)), 6),
        "disagreeing_prompts": [u for u in both if s1[u] != s2[u]],
        "per_subject_agreement": dict(sorted(per_subject.items())),
    }


def _meets(subjects: frozenset[str] | None, exp: dict[str, str]) -> bool:
    if subjects is None:
        return False
    present = exp["subject_id"] in subjects
    return present if exp["expect"] == "present" else not present


def expectation_results(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    sets = {p: _sets(data, p) for p in ("1", "2")}
    for e in data["expectations"]:
        uid = e["unit_id"]
        for x in e["expectations"]:
            obs: dict[str, bool | None] = {}
            for p in ("1", "2"):
                got = sets[p][uid]
                obs[p] = None if got is None else x["subject_id"] in got
            rows.append(
                {
                    "unit_id": uid,
                    "findings": e["related_findings"],
                    "subject_id": x["subject_id"],
                    "class": x["class"],
                    "expect": x["expect"],
                    "observed_pass_1": obs["1"],
                    "observed_pass_2": obs["2"],
                    "met_pass_1": _meets(sets["1"][uid], x),
                    "met_pass_2": _meets(sets["2"][uid], x),
                }
            )
    return rows


def critical_and_controls(data: dict[str, Any]) -> dict[str, Any]:
    rows = expectation_results(data)
    crit = [r for r in rows if r["class"] == "critical"]
    ctrl = [r for r in rows if r["class"] == "control"]
    amb = [r for r in rows if r["class"] == "ambiguous"]
    crit_checks = [(r, p) for r in crit for p in ("1", "2")]
    crit_met = sum(1 for r, p in crit_checks if r[f"met_pass_{p}"])
    stable_reg = [r for r in ctrl if not r["met_pass_1"] and not r["met_pass_2"]]
    single_dev = [r for r in ctrl if r["met_pass_1"] != r["met_pass_2"]]
    gna = data["gna_units"]
    s1, s2 = _sets(data, "1"), _sets(data, "2")
    gsid = "noun_phrase.gender_number_agreement"
    gna_dis = [u for u in gna if (gsid in (s1[u] or ())) != (gsid in (s2[u] or ()))]
    return {
        "critical_expectations": len(crit),
        "critical_checks_both_passes": len(crit_checks),
        "critical_met": crit_met,
        "critical_expectation_compliance": f"{crit_met}/{len(crit_checks)}",
        "critical_expectation_compliance_value": round(crit_met / max(1, len(crit_checks)), 6),
        "critical_failures": [
            {
                "unit_id": r["unit_id"],
                "subject_id": r["subject_id"],
                "expect": r["expect"],
                "met_pass_1": r["met_pass_1"],
                "met_pass_2": r["met_pass_2"],
            }
            for r in crit
            if not (r["met_pass_1"] and r["met_pass_2"])
        ],
        "control_expectations": len(ctrl),
        "control_regression_count": len(stable_reg),
        "control_stable_regressions": [
            {"unit_id": r["unit_id"], "subject_id": r["subject_id"], "expect": r["expect"]}
            for r in stable_reg
        ],
        "control_single_pass_deviations": [
            {
                "unit_id": r["unit_id"],
                "subject_id": r["subject_id"],
                "expect": r["expect"],
                "met_pass_1": r["met_pass_1"],
                "met_pass_2": r["met_pass_2"],
            }
            for r in single_dev
        ],
        "gender_number_agreement_inter_pass_disagreements": len(gna_dis),
        "gender_number_agreement_units": sorted(gna),
        "unresolved_ambiguities": [
            {
                "unit_id": r["unit_id"],
                "subject_id": r["subject_id"],
                "observed_pass_1": r["observed_pass_1"],
                "observed_pass_2": r["observed_pass_2"],
            }
            for r in amb
        ],
    }


def per_finding(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = expectation_results(data)
    out = []
    for fid in data["finding_ids"]:
        rel = [r for r in rows if fid in r["findings"] and r["class"] != "ambiguous"]
        units = sorted({r["unit_id"] for r in rel})
        crit = [r for r in rel if r["class"] == "critical"]
        ok = all(r["met_pass_1"] and r["met_pass_2"] for r in crit)
        failing = [
            f"{r['unit_id']}:{r['subject_id'].split('.')[-1]}:{r['expect']}"
            for r in crit
            if not (r["met_pass_1"] and r["met_pass_2"])
        ]

        def beh(p: str, rel: list[dict[str, Any]] = rel) -> str:
            return "; ".join(
                f"{r['unit_id']} {r['subject_id'].split('.')[-1]}={'present' if r['observed_pass_' + p] else 'absent' if r['observed_pass_' + p] is False else 'INVALID'}"
                for r in rel
                if r["class"] == "critical"
            )

        out.append(
            {
                "finding_id": fid,
                "number_of_test_cases": len(units),
                "test_cases": " ".join(units),
                "critical_expectations": len(crit),
                "expected_behavior": "; ".join(
                    f"{r['unit_id']} {r['subject_id'].split('.')[-1]}={r['expect']}" for r in crit
                )
                or "documentation-only finding: no model-visible change",
                "observed_pass_1_behavior": beh("1"),
                "observed_pass_2_behavior": beh("2"),
                "compliance": ("COMPLIANT" if ok else "NON_COMPLIANT")
                if crit
                else "NOT_APPLICABLE_DOCUMENTATION_ONLY",
                "remaining_issue": "none observed" if ok else "; ".join(failing),
            }
        )
    return out


def paired_history(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Real prompts with a valid G3 (taxonomy v2) output in both passes: per expectation, before vs now."""
    rows = []
    cur = {p: _sets(data, p) for p in ("1", "2")}
    for h in data["historical"]:
        uid = h["unit_id"]
        if h["passes"] is None:
            continue
        for x in data["expectations_by_unit"][uid]:
            if x["class"] == "ambiguous":
                continue
            hist_ok = all(_meets(frozenset(s), x) for s in h["passes"])
            now_ok = all(_meets(cur[p][uid], x) for p in ("1", "2"))
            ref_present = x["subject_id"] in h["reference_subjects"]
            ref_agrees = ref_present == (x["expect"] == "present")
            if hist_ok and now_ok:
                cat = "preserved"
            elif not hist_ok and now_ok:
                cat = "corrected" if ref_agrees else "expected_semantic_change"
            elif hist_ok and not now_ok:
                cat = "regressed"
            else:
                cat = "unresolved"
            rows.append(
                {
                    "unit_id": uid,
                    "subject_id": x["subject_id"],
                    "class": x["class"],
                    "expect": x["expect"],
                    "historical_v2_met_both_passes": hist_ok,
                    "v21_met_both_passes": now_ok,
                    "category": cat,
                }
            )
    return rows


def compute_all(data: dict[str, Any]) -> dict[str, Any]:
    st = structural(data)
    sb = stability(data)
    cc = critical_and_controls(data)
    ph = paired_history(data)
    counts: dict[str, int] = {}
    for r in ph:
        counts[r["category"]] = counts.get(r["category"], 0) + 1
    findings = per_finding(data)
    crit = data["criteria"]
    sc = crit["structural"]
    checks = {
        "first_attempt_structural_validity": st["first_attempt_validity"]
        >= sc["first_attempt_structural_validity"]["value"],
        "post_retry_structural_validity": st["post_retry_validity"]
        == sc["post_retry_structural_validity"]["value"],
        "invalid_subject_ids": st["invalid_subject_ids"] == 0,
        "language_inapplicable_assignments": st["language_inapplicable_assignments"] == 0,
        "critical_expectation_compliance": cc["critical_expectation_compliance_value"] == 1.0,
        "stable_control_regressions": cc["control_regression_count"] == 0,
        "gender_number_agreement_stable": cc["gender_number_agreement_inter_pass_disagreements"]
        == 0,
        "output_budget_respected": st["actual_outputs"] <= crit["sample"]["absolute_output_ceiling"]
        and st["retry_count"] <= crit["sample"]["retry_output_ceiling"],
    }
    return {
        "scope_note": "enriched targeted regression sample (10 existing SLAM training-present prompts + 10 author-created fixtures); not population-level accuracy, not an independent replication of G3, not comparable to the G3 aggregate thresholds",
        "structural": st,
        "stability": {k: v for k, v in sb.items()},
        "semantic": cc,
        "per_finding": findings,
        "paired_history": {"rows": ph, "counts": dict(sorted(counts.items()))},
        "acceptance_checks": checks,
        "all_operational_criteria_met": all(checks.values()),
    }
