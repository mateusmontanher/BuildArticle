"""G5.1-R.1 driver (prints sanitized JSON only; row-level outputs stay under ``restricted/``).

    python -m buildarticle.data.c064.g51r1.run discover          # Agent A + frozen Group B sample + Group C controls
    python -m buildarticle.data.c064.g51r1.run prepare-review    # needs the recorded G5.1-R.1 authorisation
    python -m buildarticle.data.c064.g51r1.run ingest-review
    python -m buildarticle.data.c064.g51r1.run prepare-retry
    python -m buildarticle.data.c064.g51r1.run adjudicate
"""

import argparse
import json
import sys
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g51r import baseline as g51r_bl
from buildarticle.data.c064.g51r1 import adjudicate as adj
from buildarticle.data.c064.g51r1 import common as c
from buildarticle.data.c064.g51r1 import controls as ctl
from buildarticle.data.c064.g51r1 import discovery as dv
from buildarticle.data.c064.g51r1 import review as rv
from buildarticle.data.c064.g51r1 import sample as sp

CASES = c.RESTRICTED / "case_manifest.json"
RESULTS = c.RESTRICTED / "review_results.json"
ADJ = c.RESTRICTED / "adjudication.json"
LANGUAGE_OF_CORPUS = {"STAPLE": "en", "SLAM": "es"}


def cmd_discover() -> dict[str, Any]:
    state = g51r_bl.annotation_state(c.STORE)
    state_ok = all(state[p] == c.G51R_POST_STATE[p] for p in ("A1", "A2")) and (
        state["record_revisions"] == c.G51R_RECORD_REVISIONS
    )
    if not state_ok:
        raise RuntimeError("production annotation state differs from the G5.1-R final manifest; stop")
    g51r_man = sp.load_g51r_corrections()
    corrected = {(x["phase"], x["prompt_key"]) for x in g51r_man["corrections"]}
    pre, post = dv.residual(c.G51R_SNAPSHOT), dv.residual(c.STORE)
    a = dv.manifest(pre, post, state, corrected)
    b = sp.manifest(g51r_man)
    k = ctl.manifest()
    st = {
        "candidates": c.freeze_json(c.RESTRICTED / "candidate_manifest.json", a, "manifest_fingerprint"),
        "group_b": c.freeze_json(c.RESTRICTED / "group_b_sample.json", b, "sample_fingerprint"),
        "group_c": c.freeze_json(c.RESTRICTED / "group_c_controls.json", k, "controls_fingerprint"),
    }
    body = {
        "schema": "c064-g51r1-case-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "candidate_manifest_fingerprint": a["manifest_fingerprint"],
        "group_b_sample_fingerprint": b["sample_fingerprint"],
        "group_c_controls_fingerprint": k["controls_fingerprint"],
        "adjudication_rules_version": adj.RULES_VERSION,
        "adjudication_rules_fingerprint": adj.rules_fingerprint(),
        "group_a": a["candidates"],
        "group_b": b["rows"],
        "group_c": k["rows"],
        "unique_cases": len(a["candidates"]) + len(b["rows"]) + len(k["rows"]),
    }
    if body["unique_cases"] > c.MAX_UNIQUE_CASES:
        raise RuntimeError(f"{body['unique_cases']} unique cases exceed the authorised bound")
    cases = {**body, "case_manifest_fingerprint": c.fp(body)}
    st["case_manifest"] = c.freeze_json(CASES, cases, "case_manifest_fingerprint")
    c.write_csv(c.SANITIZED / "candidate_manifest_sanitized.csv", dv.sanitized(a))
    summary = {
        "annotation_state_equals_g51r_final": state_ok,
        "annotation_state": state,
        "candidate_manifest_fingerprint": a["manifest_fingerprint"],
        "reproduction": a["reproduction"],
        "rule": a["rule"],
        "tool": a["tool"],
        "models": a["models"],
        "group_b": {"sample_fingerprint": b["sample_fingerprint"], "seed": b["seed"], "procedure": b["procedure"],
                    "population": b["population"],
                    "by_corpus_previous_rule": {cp: dict(sorted({r["previous_rule"]: sum(
                        1 for q in b["rows"] if q["corpus"] == cp and q["previous_rule"] == r["previous_rule"])
                        for r in b["rows"] if r["corpus"] == cp}.items())) for cp in sp.ORDER}},
        "group_c": {"controls_fingerprint": k["controls_fingerprint"], "provenance": k["provenance"],
                    "scoring": k["scoring"],
                    "by_stratum_kind": {cp: {kind: sum(1 for r in k["rows"] if r["corpus_stratum"] == cp
                                                       and r["kind"] == kind)
                                             for kind in ("hard_negative", "hard_positive", "ambiguous")}
                                        for cp in sp.ORDER}},
        "case_manifest_fingerprint": cases["case_manifest_fingerprint"],
        "adjudication_rules_fingerprint": body["adjudication_rules_fingerprint"],
        "unique_cases": body["unique_cases"],
        "freeze": st,
    }  # fmt: skip
    c.write_json(c.SANITIZED / "case_manifest_summary.json", summary)
    return summary


def requests(cases: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """request id -> {language, phase, prompt_key|None, prompt (controls only), group}."""
    out: dict[str, dict[str, Any]] = {}
    for x in cases["group_a"]:
        out[f"A:{x['candidate_id']}"] = {"language": c.LANG[x["phase"]], "phase": x["phase"],
                                         "prompt_key": x["prompt_key"], "group": "A"}  # fmt: skip
    for s in cases["group_b"]:
        out[f"B:{s['sample_id']}"] = {"language": c.LANG[s["phase"]], "phase": s["phase"],
                                      "prompt_key": s["prompt_key"], "group": "B"}  # fmt: skip
    for k in cases["group_c"]:
        out[f"C:{k['control_id']}"] = {"language": k["language"], "phase": None, "prompt_key": None,
                                       "prompt": k["prompt"], "group": "C"}  # fmt: skip
    return out


def request_texts(reqs: dict[str, dict[str, Any]]) -> dict[str, str]:
    texts = {ph: access.prompt_texts(ph, {v["prompt_key"] for v in reqs.values() if v["phase"] == ph})
             for ph in ("A1", "A2")}  # fmt: skip
    return {r: (v["prompt"] if v["phase"] is None else texts[v["phase"]][v["prompt_key"]]) for r, v in reqs.items()}


REVIEWER_LABEL = {
    "opus": "opus (native Claude Code Agent tool, model=opus; Anthropic Claude family, different model tier from the "
    "G5.1-R Sonnet reviewer; researcher subscription; no paid API)",
    "sonnet": "sonnet (native Claude Code Agent tool, model=sonnet; same model as the G5.1-R reviewer)",
    "haiku": "haiku (native Claude Code Agent tool, model=haiku; Anthropic Claude family)",
}


REVIEW_MODEL = "sonnet"
REVIEW_STATEMENT = (
    "Sonnet: authorise the blinded G5.1-R.1 review with model=sonnet (native Claude Code Agent tool, researcher "
    "subscription, US$0 paid API) of the frozen case manifest {fp} (69 unique cases: 3 STAPLE + 16 SLAM residual "
    "candidates, 30 sampled G5.1-R corrections, 20 constructed controls), max 1 technical retry per case (ceiling 138 "
    "outputs), SLAM es / STAPLE en prompt text under the A1/A2 conditions. Options offered: Opus (recommended), "
    "Sonnet, Haiku, do not authorise; no cross-family model was reachable."
)
PROMOTION_STATEMENT = (
    "Promote after QA PASS: if the review completes, the calibration gate passes and an independent QA of the dry-run "
    "passes, CONFIRMED residual omissions (additions of person_number_agreement / formal_informal_address only) may "
    "be applied to production as versioned record_revisions (previous record kept, pre-G5.1-R.1 snapshot taken). "
    "Ambiguous/insufficient cases are never applied; disputed G5.1-R corrections are never reversed in this gate. "
    "Does NOT approve G5.2-R, G6, an eligibility policy, reversals or training."
)
SOURCE = (
    "Researcher answer in the G5.1-R.1 execution conversation (2026-11-25) to explicit AskUserQuestion authorisation "
    "questions asked after the case manifest was frozen ({fp}); G5.1-R authorisations were not treated as covering "
    "this gate"
)


def cmd_record_authorisations() -> dict[str, Any]:
    from buildarticle.data.c064.g51r1 import remediation as rm

    cases = c.read_json(CASES)
    fp8 = cases["case_manifest_fingerprint"][:8]
    a = rv.record_authorisation(REVIEW_STATEMENT.format(fp=fp8), SOURCE.format(fp=fp8), cases["unique_cases"],
                                REVIEWER_LABEL[REVIEW_MODEL])  # fmt: skip
    p = rm.record_promotion_authorisation(PROMOTION_STATEMENT, SOURCE.format(fp=fp8))
    c.write_json(c.SANITIZED / "review_authorisation_record.json", a)
    c.write_json(c.SANITIZED / "promotion_authorisation_record.json", p)
    return {"review": {"status": a["status"], "ceiling": a["ceiling"], "reviewer": a["reviewer"]},
            "promotion": {"status": p["status"]}}  # fmt: skip


def cmd_prepare_review() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21

    cases = c.read_json(CASES)
    reqs = requests(cases)
    texts = request_texts(reqs)
    tax = t21.load_frozen()
    out = []
    for lang in ("en", "es"):
        rids = [r for r, v in reqs.items() if v["language"] == lang]
        for i, members in enumerate(rv.plan_batches(lang, rids), start=1):
            bid = f"G51R1-{lang.upper()}-P{i:02d}"
            if (c.REVIEW_RUNS / bid).exists():
                out.append({"batch_id": bid, "status": "exists", "n": len(members)})
                continue
            rv.prepare_batch(bid, "primary", lang, [(r, texts[r]) for r in members], tax)
            out.append({"batch_id": bid, "status": "prepared", "n": len(members)})
    return {"requests": len(reqs), "batches": out}


def cmd_ingest_review() -> dict[str, Any]:
    cases = c.read_json(CASES)
    reqs = requests(cases)
    texts = request_texts(reqs)
    results: dict[str, dict[str, Any]] = {r: {"status": "PENDING", "attempts": [], "record": None} for r in reqs}
    for bid in sorted({r["batch_id"] for r in rv.ledger_rows()}):
        for rq, res in rv.ingest_batch(c.REVIEW_RUNS / bid, texts).items():
            results[rq]["attempts"].append({"batch_id": bid, "kind": res["kind"], "ok": res["ok"],
                                            "errors": res["errors"]})  # fmt: skip
            if res["ok"] and results[rq]["record"] is None:
                results[rq]["record"] = res["record"]
    for r in results.values():
        r["status"] = "VALID" if r["record"] else ("FAILED" if r["attempts"] else "PENDING")
    c.write_json(RESULTS, results)
    rows = rv.ledger_rows()
    return {"outputs_dispatched": len(rows), "retries": sum(1 for r in rows if r["kind"] == "retry"),
            "status": dict(sorted({s: sum(1 for r in results.values() if r["status"] == s)
                                   for s in ("VALID", "FAILED", "PENDING")}.items()))}  # fmt: skip


def cmd_prepare_retry() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21

    cases = c.read_json(CASES)
    reqs = requests(cases)
    texts = request_texts(reqs)
    results = c.read_json(RESULTS)
    tax = t21.load_frozen()
    out = []
    for lang in ("en", "es"):
        failed = sorted(r for r, v in results.items() if v["status"] == "FAILED" and reqs[r]["language"] == lang
                        and not any(a["kind"] == "retry" for a in v["attempts"]))  # fmt: skip
        if not failed:
            continue
        n = 1 + sum(1 for _ in c.REVIEW_RUNS.glob(f"G51R1-{lang.upper()}-R*"))
        bid = f"G51R1-{lang.upper()}-R{n:02d}"
        rv.prepare_batch(bid, "retry", lang, [(r, texts[r]) for r in failed], tax)
        out.append({"batch_id": bid, "n": len(failed)})
    return {"retry_batches": out}


def cmd_adjudicate() -> dict[str, Any]:
    cases = c.read_json(CASES)
    results = c.read_json(RESULTS)
    reviewer = c.read_json(rv.AUTH_PATH)["reviewer"]
    doc = adj.run(cases, results, reviewer)
    c.write_json(ADJ, doc)
    summary = {
        "adjudication_fingerprint": doc["adjudication_fingerprint"],
        "rules_version": doc["rules_version"],
        "rules_fingerprint": doc["rules_fingerprint"],
        "case_manifest_fingerprint": doc["case_manifest_fingerprint"],
        "group_a_counts": doc["group_a_counts"],
        "group_a_approved": {cp: sum(1 for r in doc["group_a"] if r["corpus"] == cp and r["approved_for_correction"])
                             for cp in ("STAPLE", "SLAM")},
        "group_a_held": dict(sorted({str(r["hold_reason"]): 1 for r in doc["group_a"] if r["hold_reason"]}.items())),
        "group_b": doc["group_b"]["summary"],
        "calibration": {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in doc["calibration"].items()},
        "methodological_warnings": doc["methodological_warnings"],
    }  # fmt: skip
    c.write_json(c.SANITIZED / "adjudication_summary.json", summary)
    c.write_csv(c.SANITIZED / "group_a_dispositions_sanitized.csv", [
        {"candidate_id": r["candidate_id"], "corpus": r["corpus"], "opaque_prompt": c.opaque(r["prompt_key"]),
         "subject_id": r["subject_id"], "review_decision": r["review_decision"], "decision": r["decision"],
         "rule": r["rule"], "uncertainty": r["uncertainty"], "evidence_items": len(r["evidence"]),
         "evidence_overlaps_heuristic_flag": r["evidence_overlaps_heuristic_flag"],
         "approved_for_correction": r["approved_for_correction"], "hold_reason": r["hold_reason"],
         "decision_fingerprint": r["decision_fingerprint"]} for r in doc["group_a"]])  # fmt: skip
    c.write_csv(c.SANITIZED / "group_b_review_sanitized.csv", [
        {"sample_id": r["sample_id"], "correction_id": r["correction_id"], "corpus": r["corpus"],
         "opaque_prompt": c.opaque(r["prompt_key"]), "subject_id": r["subject_id"],
         "review_decision": r["review_decision"], "status": r["status"], "rule": r["rule"],
         "uncertainty": r["uncertainty"]} for r in doc["group_b"]["rows"]])  # fmt: skip
    c.write_csv(c.SANITIZED / "group_c_controls_results.csv", [
        {"control_id": r["control_id"], "control_key": r["control_key"], "corpus_stratum": cp, "kind": r["kind"],
         "expected": r["expected"], "decision": r["decision"], "outcome": r["outcome"],
         "strict_pass": r["strict_pass"], "lenient_pass": r["lenient_pass"], "failure": r["failure"]}
        for cp, v in doc["calibration"].items() for r in v["rows"]])  # fmt: skip
    return summary


DRY_STORE = c.DRYRUN / "production_store_dryrun.sqlite"
CORRECTIONS = c.RESTRICTED / "correction_manifest.json"


def _sets(store: Any) -> dict[str, dict[str, list[str]]]:
    from buildarticle.data.c064.g51r1 import remediation as rm

    return {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(store, ph).items()}
            for ph in ("A1", "A2")}  # fmt: skip


def cmd_dry_run() -> dict[str, Any]:
    """Correction manifest + pre-apply validation + application to a consistent copy (twice) + diff + rollback."""
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r import remediation as g51r_rm
    from buildarticle.data.c064.g51r1 import remediation as rm
    from buildarticle.data.c064.scale import inventory, offline

    snap = g51r_bl.snapshot(c.STORE, c.SNAPSHOT)  # pre-G5.1-R.1 consistent copy (created once, never replaced)
    adjud = c.read_json(ADJ)
    man = rm.build_manifest(adjud, c.STORE)
    status = c.freeze_json(CORRECTIONS, man, "manifest_fingerprint")
    man = c.read_json(CORRECTIONS)
    tax = t21.load_frozen()
    reserved = inventory.reserved_prompt_keys()
    approved = {r["candidate_id"] for r in adjud["group_a"] if r["approved_for_correction"]}
    v_prod = rm.validate_manifest(man, tax, c.STORE, reserved, approved)
    rm.sqlite_copy(c.STORE, DRY_STORE)
    first = rm.apply(man, DRY_STORE)
    second = rm.apply(man, DRY_STORE)
    v_after = rm.validate_manifest(man, tax, DRY_STORE, reserved, approved)
    d = rm.diff(c.STORE, DRY_STORE)
    by_key = {(x["phase"], x["prompt_key"]): x for x in man["corrections"]}
    changed = {(r["phase"], r["prompt_key"]): r for r in d["changed"]}
    prod_sets = _sets(c.STORE)
    store = offline.open_store(path=DRY_STORE)
    checks = {
        "validation_before_apply_all_pending": set(v_prod["state"].values()) <= {"pending"},
        "validation_after_apply_all_already_applied": set(v_after["state"].values()) <= {"already_applied"},
        "idempotent_second_apply": second["outcomes"] == ({"already_applied": first["prompts"]} if first["prompts"] else {}),
        "changed_prompts_equal_manifest_prompts": set(changed) == set(by_key),
        "every_change_equals_manifest": all(changed[k]["after"] == by_key[k]["proposed_subjects"]
                                            and changed[k]["before"] == by_key[k]["previous_subjects"] for k in by_key),
        "only_investigated_subject_added": all(r["added"] == [by_key[(r["phase"], r["prompt_key"])]["subject_id"]]
                                               and not r["removed"] for r in d["changed"]),
        "unrelated_subject_evidence_preserved": all(r["unrelated_subject_evidence_preserved"] for r in d["changed"]),
        "unchanged_records_identical": d["key_sets_equal_and_unchanged_records_identical"],
        "rollback_to_pre_g51r1_equals_production": rm.reconstruct_pre_g51r1(DRY_STORE) == prod_sets,
        "rollback_to_pre_g51r_still_valid": g51r_rm.reconstruct_previous(DRY_STORE) == _sets(c.G51R_SNAPSHOT),
        "store_reconcile_A1": store.reconcile("A1")["ok"],
        "store_reconcile_A2": store.reconcile("A2")["ok"],
    }  # fmt: skip
    rm.checkpoint(DRY_STORE)
    report = {
        "schema": "c064-g51r1-dry-run-v1",
        "pre_g51r1_snapshot": snap,
        "correction_manifest_fingerprint": man["manifest_fingerprint"],
        "correction_manifest_status": status,
        "corrections": len(man["corrections"]),
        "first_apply": {k: v for k, v in first.items() if k != "per_prompt"},
        "second_apply": {k: v for k, v in second.items() if k != "per_prompt"},
        "diff_fingerprint": d["diff_fingerprint"],
        "checks": checks,
        "all_ok": all(checks.values()),
        "dry_store_sha256_checkpointed": c.sha256_file(DRY_STORE),
        "production_annotation_state_unchanged": g51r_bl.annotation_state(c.STORE)["A1"] == c.G51R_POST_STATE["A1"],
    }  # fmt: skip
    c.write_json(c.RESTRICTED / "dry_run_diff.json", d)
    c.write_json(c.SANITIZED / "dry_run_report.json", report)
    c.write_csv(c.SANITIZED / "correction_manifest_sanitized.csv", [
        {"correction_id": x["correction_id"], "candidate_id": x["candidate_id"], "corpus": x["corpus"],
         "opaque_prompt": c.opaque(x["prompt_key"]), "subject_id": x["subject_id"], "operation": x["operation"],
         "previous_subject_count": len(x["previous_subjects"]), "proposed_subject_count": len(x["proposed_subjects"]),
         "decision": x["justification"]["decision"], "rule": x["justification"]["rule"],
         "evidence_items": len(x["evidence"]), "correction_fingerprint": x["correction_fingerprint"]}
        for x in man["corrections"]])  # fmt: skip
    return report


def cmd_promote() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r1 import remediation as rm
    from buildarticle.data.c064.scale import inventory

    man = c.read_json(CORRECTIONS)
    dry = c.read_json(c.SANITIZED / "dry_run_report.json")
    qa = c.read_json(c.SANITIZED / "independent_qa_dry_run.json")
    adjud = c.read_json(ADJ)
    rm.require_promotion(man, qa, dry["diff_fingerprint"], adjud)
    snap_sets, prod_sets = _sets(c.SNAPSHOT), _sets(c.STORE)
    approved = {r["candidate_id"] for r in adjud["group_a"] if r["approved_for_correction"]}
    v = rm.validate_manifest(man, t21.load_frozen(), c.STORE, inventory.reserved_prompt_keys(), approved)
    applied = rm.apply(man, c.STORE)
    rm.checkpoint(c.STORE)
    d = rm.diff(c.SNAPSHOT, c.STORE)
    fps = {ph: {pk: r["output_fingerprint"] for pk, r in rm.effective_records(c.STORE, ph).items()} for ph in ("A1", "A2")}
    dfps = {ph: {pk: r["output_fingerprint"] for pk, r in rm.effective_records(DRY_STORE, ph).items()} for ph in ("A1", "A2")}
    checks = {
        "production_equal_to_snapshot_before_promotion": snap_sets == prod_sets,
        "validation_all_pending_before_promotion": set(v["state"].values()) <= {"pending"},
        "promotion_diff_equals_dry_run_diff": d["diff_fingerprint"] == dry["diff_fingerprint"],
        "production_records_equal_dry_run_records": fps == dfps,
        "unchanged_records_identical": d["key_sets_equal_and_unchanged_records_identical"],
        "rollback_to_pre_g51r1_equals_snapshot": rm.reconstruct_pre_g51r1(c.STORE) == snap_sets,
    }  # fmt: skip
    rep = {
        "schema": "c064-g51r1-promotion-v1",
        "status": "PROMOTED" if all(checks.values()) else "PROMOTED_WITH_FAILED_CHECKS",
        "correction_manifest_fingerprint": man["manifest_fingerprint"],
        "independent_qa_result": qa["result"],
        "apply": {k: val for k, val in applied.items() if k != "per_prompt"},
        "diff_fingerprint": d["diff_fingerprint"],
        "checks": checks,
        "note": "physical SQLite hashes are reconciled separately by the 'fingerprints' command after a verified "
        "stable checkpoint; logical content fingerprints are the reference",
        "promoted_at": c.utc_now(),
    }
    c.write_json(c.SANITIZED / "promotion_report.json", rep)
    return rep


def cmd_fingerprints() -> dict[str, Any]:
    """Final physical hash after a verified stable checkpoint, logical fingerprints and the historical reconciliation."""
    from buildarticle.data.c064.g51r1 import closure

    man = c.read_json(CORRECTIONS)
    exp = closure.physical_hash_experiment(c.SNAPSHOT, c.DRYRUN.parent / "fp_experiment")
    fps = closure.fingerprints(man["manifest_fingerprint"])
    doc = {**fps, "reconciliation": closure.reconciliation(fps, exp)}
    c.write_json(c.SANITIZED / "sqlite_fingerprints.json", doc)
    return {"final_physical": doc["final_physical"], "logical": {k: doc["logical"][k] for k in (
        "A1", "A2", "record_revisions", "database_logical_fingerprint")},
        "experiment": {k: v for k, v in exp.items() if k != "steps"}}  # fmt: skip


def cmd_post_audit() -> dict[str, Any]:
    from buildarticle.data.c064.g5 import dataset as ds
    from buildarticle.data.c064.g51r import stats
    from buildarticle.data.c064.g51r1 import closure

    promoted = (c.SANITIZED / "promotion_report.json").exists()
    after = c.STORE if promoted else DRY_STORE
    res = stats.compare(ds.load(), c.SNAPSHOT, after, "production (promoted)" if promoted else "dry-run (projected)")
    res = {k: v for k, v in res.items() if k != "fingerprint"} | {"schema": "c064-g51r1-before-after-v1"}
    res["fingerprint"] = c.fp(res)
    c.write_json(c.SANITIZED / "before_after_statistics.json", res)
    c.write_csv(c.SANITIZED / "before_after_subject_statistics.csv", res["per_subject"])
    reg = closure.stale_register(promoted)
    c.write_csv(c.SANITIZED / "downstream_stale_register.csv", reg)
    adjud = c.read_json(ADJ)
    sem = closure.semantic_status(adjud, promoted)
    doc = {"schema": "c064-g51r1-post-audit-v1", "after_state": res["after_state"],
           "annotation_state": {"before": g51r_bl.annotation_state(c.SNAPSHOT), "after": g51r_bl.annotation_state(after)},
           "changed_subjects": res["changed_subjects"], "statistics_fingerprint": res["fingerprint"],
           "stale_register": {"rows": len(reg), "stale": sum(1 for r in reg if r["status"] == "STALE"),
                              "added_by_g51r1": sum(1 for r in reg if r["registered_by"] == "G5.1-R.1")},
           "semantic_status": sem}  # fmt: skip
    c.write_json(c.SANITIZED / "post_audit.json", doc)
    return doc


def cmd_quality_gates() -> dict[str, Any]:
    import re
    import subprocess

    gates = {"pytest": ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider"], "ruff": ["uv", "run", "ruff", "check", "."],
             "mypy": ["uv", "run", "mypy", "--strict"], "uv_lock": ["uv", "lock", "--check"]}  # fmt: skip
    pats = {"pytest": r"\d+ passed", "ruff": r"All checks passed|Found \d+ error", "mypy": r"Success|Found \d+ error",
            "uv_lock": r"Resolved \d+ packages"}  # fmt: skip
    out: dict[str, Any] = {}
    for name, cmd in gates.items():
        r = subprocess.run(cmd, cwd=c.ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        lines = (r.stdout + "\n" + r.stderr).strip().splitlines()
        summary = next((ln.strip() for ln in reversed(lines) if re.search(pats[name], ln)), lines[-1] if lines else "")
        out[name] = {"command": " ".join(cmd), "exit": r.returncode, "summary": summary}
        c.write_text(c.OUT / "qa" / f"{name}.txt", r.stdout + "\n" + r.stderr)
    doc = {"schema": "c064-g51r1-quality-gates-v1", "gates": out, "ran_at": c.utc_now()}
    c.write_json(c.SANITIZED / "quality_gates.json", doc)
    return doc


def cmd_manifest() -> dict[str, Any]:
    """Sanitized, versioned execution manifest (committed): fingerprints, counts and statuses only."""
    j = {n: c.read_json(c.SANITIZED / f"{n}.json") for n in (
        "case_manifest_summary", "adjudication_summary", "dry_run_report", "independent_qa_dry_run",
        "promotion_report", "independent_qa_post_promotion", "sqlite_fingerprints", "post_audit", "quality_gates",
        "review_authorisation_record", "promotion_authorisation_record")}  # fmt: skip
    qa_ok = j["independent_qa_dry_run"]["result"] == "PASS" and j["independent_qa_post_promotion"]["result"] == "PASS"
    gates_ok = all(v["exit"] == 0 for v in j["quality_gates"]["gates"].values())
    promo_ok = j["promotion_report"]["status"] == "PROMOTED"
    fp_ok = j["sqlite_fingerprints"]["final_physical"]["stable"]
    warnings = j["adjudication_summary"]["methodological_warnings"]
    status = "COMPLETE" if qa_ok and gates_ok and promo_ok and fp_ok and not any(warnings.values()) else "PARTIAL"
    rows = c.read_jsonl(c.OUT / "review_ledger.jsonl")
    fps = j["sqlite_fingerprints"]
    doc = {
        "schema": "c064-g51r1-residual-validation-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "status": status,
        "taxonomy": {"version": c.TAXONOMY_VERSION, "sha256": c.TAXONOMY_SHA256, "unchanged": True},
        "authorisations": {k: {"status": j[k]["status"], "recorded_at": j[k]["recorded_at"], "source": j[k]["source"]}
                           for k in ("review_authorisation_record", "promotion_authorisation_record")},
        "reviewer": j["review_authorisation_record"]["reviewer"],
        "cross_family_validation": False,
        "case_manifest": {"fingerprint": j["case_manifest_summary"]["case_manifest_fingerprint"],
                          "unique_cases": j["case_manifest_summary"]["unique_cases"],
                          "candidate_manifest_fingerprint": j["case_manifest_summary"]["candidate_manifest_fingerprint"],
                          "reproduction": j["case_manifest_summary"]["reproduction"],
                          "group_b": {k: j["case_manifest_summary"]["group_b"][k]
                                      for k in ("sample_fingerprint", "seed", "procedure", "population")},
                          "group_c": {k: j["case_manifest_summary"]["group_c"][k]
                                      for k in ("controls_fingerprint", "provenance", "by_stratum_kind")}},
        "review": {"outputs": len(rows), "retries": sum(1 for r in rows if r["kind"] == "retry"),
                   "batches": sorted({r["batch_id"] for r in rows}), "paid_api_usd": 0.0},
        "adjudication": {k: j["adjudication_summary"][k] for k in (
            "adjudication_fingerprint", "rules_version", "rules_fingerprint", "group_a_counts", "group_a_approved",
            "group_b", "methodological_warnings")}
        | {"calibration": {cp: {"calibration_gate": v["calibration_gate"], "by_kind": v["by_kind"]}
                           for cp, v in j["adjudication_summary"]["calibration"].items()}},
        "correction_manifest_fingerprint": j["dry_run_report"]["correction_manifest_fingerprint"],
        "dry_run": {"diff_fingerprint": j["dry_run_report"]["diff_fingerprint"], "checks": j["dry_run_report"]["checks"]},
        "independent_qa": {m: {"result": j[f"independent_qa_{m}"]["result"], "checks": len(j[f"independent_qa_{m}"]["checks"]),
                               "failed": j[f"independent_qa_{m}"]["failed"]} for m in ("dry_run", "post_promotion")},
        "promotion": {k: j["promotion_report"][k] for k in ("status", "apply", "diff_fingerprint", "checks", "promoted_at")},
        "sqlite": {"final_physical_sha256": fps["final_physical"]["sha256"], "stable_checkpoint": fps["final_physical"],
                   "logical": {k: fps["logical"][k] for k in ("A1", "A2", "record_revisions",
                                                              "database_logical_fingerprint")},
                   "pre_g51r1_snapshot_sha256": fps["pre_g51r1_snapshot_sha256"],
                   "historical": fps["historical"], "reconciliation_conclusion": fps["reconciliation"]["conclusion"]},
        "post_audit": {k: j["post_audit"][k] for k in ("annotation_state", "changed_subjects", "statistics_fingerprint",
                                                       "stale_register", "semantic_status")},
        "quality_gates": {k: {"exit": v["exit"], "summary": v["summary"]} for k, v in j["quality_gates"]["gates"].items()},
        "remaining": {"G5.2-R": "NOT_STARTED", "G6": "NOT_STARTED", "G1_partition_conflict": "UNRESOLVED",
                      "population_B": "DEFERRED", "eligibility_policy": "PROPOSED_NOT_FROZEN"},
    }  # fmt: skip
    c.write_json(c.MANIFEST, doc)
    return {"manifest": str(c.MANIFEST.relative_to(c.ROOT)), "status": status}


COMMANDS = {
    "manifest": cmd_manifest,
    "fingerprints": cmd_fingerprints,
    "post-audit": cmd_post_audit,
    "quality-gates": cmd_quality_gates,
    "dry-run": cmd_dry_run,
    "promote": cmd_promote,
    "discover": cmd_discover,
    "record-authorisations": cmd_record_authorisations,
    "prepare-review": cmd_prepare_review,
    "ingest-review": cmd_ingest_review,
    "prepare-retry": cmd_prepare_retry,
    "adjudicate": cmd_adjudicate,
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c064-g51r1")
    ap.add_argument("cmd", choices=sorted(COMMANDS))
    a = ap.parse_args(argv)
    print(json.dumps(COMMANDS[a.cmd](), indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
