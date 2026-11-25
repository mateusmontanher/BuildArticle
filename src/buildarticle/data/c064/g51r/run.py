"""G5.1-R driver.

    python -m buildarticle.data.c064.g51r.run baseline          # Phase 0 (read-only + one-time store snapshot)
    python -m buildarticle.data.c064.g51r.run discover          # Phase 1 (freeze candidate manifest)
    python -m buildarticle.data.c064.g51r.run prepare-review    # Phase 2 (needs recorded authorisation)
    python -m buildarticle.data.c064.g51r.run ingest-review
    python -m buildarticle.data.c064.g51r.run adjudicate
    python -m buildarticle.data.c064.g51r.run dry-run           # Phase 3 (copy of the store only)
    python -m buildarticle.data.c064.g51r.run stats             # before/after statistics (dry-run or production)
    python -m buildarticle.data.c064.g51r.run promote           # Phase 4 (needs promotion authorisation + QA PASS)

Every command prints sanitized JSON only (counts, fingerprints, opaque IDs); row-level output stays restricted.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import dataset as ds
from buildarticle.data.c064.g51r import baseline as bl
from buildarticle.data.c064.g51r import common as c
from buildarticle.data.c064.g51r import discovery as dv


def texts_for(d: ds.Data) -> dict[str, dict[str, str]]:
    """RESTRICTED: prompt text of every validated prompt of both corpora (local only; never printed)."""
    return {ph: access.prompt_texts(ph, set(d.ann[ph].subjects)) for ph in ("A1", "A2")}


def cmd_baseline() -> dict[str, Any]:
    d = ds.load()
    res = bl.run(d)
    res["protected_digests"] = bl.protected_digests()
    snap_path = c.OUT / "baseline" / "protected_before.json"
    if not snap_path.exists():
        c.write_json(snap_path, res["protected_digests"])
    res["snapshot"] = bl.snapshot()
    c.write_json(c.SANITIZED / "g51r_baseline_audit.json", {k: v for k, v in res.items() if k != "protected_digests"})
    return {"all_ok": res["all_ok"], "checks": res["checks"], "annotation_state": res["annotation_state"],
            "snapshot": res["snapshot"], "protected_files": len(res["protected_digests"])}  # fmt: skip


def cmd_discover() -> dict[str, Any]:
    d = ds.load()
    texts = texts_for(d)
    ctx = dv.g5_context()
    found = dv.discover(d, texts, ctx)
    recon = dv.reconcile_g5(found["candidates"], ctx)
    doc = dv.manifest(found, recon, {ph: bl.subject_set_fingerprint(d.ann[ph]) for ph in ("A1", "A2")})
    frozen = dv.freeze(doc)
    c.write_csv(c.SANITIZED / "candidate_manifest_sanitized.csv", dv.sanitized(doc))
    ext = dv.scope_extension(d, texts)
    c.write_json(c.SANITIZED / "scope_extension_diagnostics.json", ext)
    summary = {
        "manifest_fingerprint": doc["manifest_fingerprint"],
        "rules": doc["rules"],
        "counts": doc["counts"],
        "g5_reconciliation": {
            k: {kk: vv for kk, vv in v.items() if kk not in ("rows", "outside_population")}
            | {"outside_population": len(v["outside_population"])}
            for k, v in doc["g5_reconciliation"].items()
        },
    }
    c.write_json(c.SANITIZED / "candidate_manifest_summary.json", summary)
    return {**frozen, "counts": doc["counts"], "scope_extension": ext}


REVIEWER = "sonnet (native Claude Code Agent tool, model=sonnet; researcher subscription; no paid API)"
REVIEW_STATEMENT = (
    "Authorise review (Recommended): blinded targeted Sonnet review (native Claude Code Agent tool, model=sonnet, "
    "researcher subscription, US$0 paid API) of 145 prompts (125 D1/D2 candidates without a G5 adjudication + 20 "
    "calibration controls), at most 1 technical retry each (ceiling 290 outputs); SLAM (es) and STAPLE (en) prompt "
    "text sent under the A1/A2 conditions: non-commercial research, attribution kept, provider data-use OFF, 30-day "
    "retention. Reviewers see only the prompt and the frozen definition of one subject, never production labels."
)
PROMOTION_STATEMENT = (
    "Promote after QA PASS: if the review completes and independent QA passes on the dry-run, the CONFIRMED "
    "corrections may be applied to the production annotation store as versioned record_revisions (existing G4 "
    "mechanism, previous record kept, pre-G5.1-R snapshot kept). Ambiguous/unresolved cases are never applied. Does "
    "NOT approve G5.2-R, G6, an eligibility policy or any training."
)
SOURCE = (
    "Researcher answer in the G5.1-R execution conversation (2026-11-25) to the explicit AskUserQuestion "
    "authorisation questions, asked after the candidate manifest was frozen (fp {fp}); the task prompt alone was not "
    "treated as an attestation"
)


def frozen_manifest() -> dict[str, Any]:
    return dict(c.read_json(c.RESTRICTED / "candidate_manifest.json"))


def review_requests(m: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """request id -> {defect, phase, prompt_key, role}. G5-adjudicated candidates are reused, not re-reviewed."""
    out: dict[str, dict[str, Any]] = {}
    for x in m["candidates"]:
        if x["g5"]["g5_adjudication"] is None:
            out[f"cand:{x['candidate_id']}"] = {"defect": x["defect"], "phase": x["phase"],
                                                "prompt_key": x["prompt_key"], "role": "candidate"}  # fmt: skip
    for k in m["controls"]:
        out[f"ctrl:{k['control_id']}"] = {"defect": k["defect"], "phase": k["phase"], "prompt_key": k["prompt_key"],
                                          "role": f"control_{k['control_kind']}"}  # fmt: skip
    return out


def cmd_record_authorisations() -> dict[str, Any]:
    from buildarticle.data.c064.g51r import remediation as rm
    from buildarticle.data.c064.g51r import review as rv

    m = frozen_manifest()
    n = len(review_requests(m))
    src = SOURCE.format(fp=m["manifest_fingerprint"][:8])
    a = rv.record_authorisation(REVIEW_STATEMENT, src, n, "G5.1-R targeted blinded review of the frozen candidate "
                                "manifest (D1 STAPLE en, D2 SLAM es) plus calibration controls", REVIEWER)  # fmt: skip
    p = rm.record_promotion_authorisation(PROMOTION_STATEMENT, src)
    c.write_json(c.SANITIZED / "review_authorisation_record.json", a)
    c.write_json(c.SANITIZED / "promotion_authorisation_record.json", p)
    return {"review": {"status": a["status"], "ceiling": a["ceiling"]}, "promotion": {"status": p["status"]}}


def cmd_prepare_review() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r import review as rv

    m = frozen_manifest()
    reqs = review_requests(m)
    tax = t21.load_frozen()
    batches = []
    for defect in c.DEFECTS:
        rids = [r for r, v in reqs.items() if v["defect"] == defect]
        ph = c.DEFECTS[defect]["phase"]
        texts = access.prompt_texts(ph, {reqs[r]["prompt_key"] for r in rids})
        for i, members in enumerate(rv.plan_batches(defect, rids), start=1):
            bid = f"G51R-{defect}-P{i:02d}"
            if (c.REVIEW_RUNS / bid).exists():
                batches.append({"batch_id": bid, "status": "exists", "n": len(members)})
                continue
            rv.prepare_batch(bid, "primary", defect, [(r, texts[reqs[r]["prompt_key"]]) for r in members], tax)
            batches.append({"batch_id": bid, "status": "prepared", "n": len(members)})
    return {"requests": len(reqs), "batches": batches, "usage": rv.usage(rv.ledger_rows())}


def cmd_ingest_review() -> dict[str, Any]:
    from buildarticle.data.c064.g51r import review as rv

    m = frozen_manifest()
    reqs = review_requests(m)
    texts = {ph: access.prompt_texts(ph, {v["prompt_key"] for v in reqs.values() if v["phase"] == ph})
             for ph in ("A1", "A2")}  # fmt: skip
    rtext = {r: texts[v["phase"]][v["prompt_key"]] for r, v in reqs.items()}
    results: dict[str, dict[str, Any]] = {r: {"status": "PENDING", "attempts": [], "record": None} for r in reqs}
    for bid in sorted({r["batch_id"] for r in rv.ledger_rows()}):
        if not (c.REVIEW_RUNS / bid / "output.jsonl").exists():
            for rq, res in rv.ingest_batch(c.REVIEW_RUNS / bid, rtext).items():
                results[rq]["attempts"].append({"batch_id": bid, "kind": res["kind"], "ok": False,
                                                "errors": ["not_returned"]})  # fmt: skip
            continue
        for rq, res in rv.ingest_batch(c.REVIEW_RUNS / bid, rtext).items():
            results[rq]["attempts"].append({"batch_id": bid, "kind": res["kind"], "ok": res["ok"],
                                            "errors": res["errors"]})  # fmt: skip
            if res["ok"] and results[rq]["record"] is None:
                results[rq]["record"] = res["record"]
    for r in results.values():
        r["status"] = "VALID" if r["record"] else ("FAILED" if r["attempts"] else "PENDING")
    c.write_json(c.RESTRICTED / "review_results.json", results)
    usage = rv.usage(rv.ledger_rows())
    return {"usage": usage, "status": dict(sorted(
        {s: sum(1 for r in results.values() if r["status"] == s) for s in ("VALID", "FAILED", "PENDING")}.items()))}


def cmd_prepare_retry() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r import review as rv

    m = frozen_manifest()
    reqs = review_requests(m)
    results = c.read_json(c.RESTRICTED / "review_results.json")
    tax = t21.load_frozen()
    out = []
    for defect in c.DEFECTS:
        failed = [r for r, v in results.items() if v["status"] == "FAILED" and reqs[r]["defect"] == defect
                  and not any(a["kind"] == "retry" for a in v["attempts"])]  # fmt: skip
        if not failed:
            continue
        ph = c.DEFECTS[defect]["phase"]
        texts = access.prompt_texts(ph, {reqs[r]["prompt_key"] for r in failed})
        n = 1 + sum(1 for b in c.REVIEW_RUNS.glob(f"G51R-{defect}-R*"))
        bid = f"G51R-{defect}-R{n:02d}"
        rv.prepare_batch(bid, "retry", defect, [(r, texts[reqs[r]["prompt_key"]]) for r in rv.request_order(defect, failed)], tax)
        out.append({"batch_id": bid, "n": len(failed)})
    return {"retry_batches": out, "usage": rv.usage(rv.ledger_rows())}


def cmd_adjudicate() -> dict[str, Any]:
    from buildarticle.data.c064.g51r import adjudicate as adj

    m = frozen_manifest()
    results = c.read_json(c.RESTRICTED / "review_results.json")
    pairs = {r["request"]: r for r in c.read_json(c.G5_RESTRICTED / "review_pairs.json")}
    doc = adj.run(m, results, pairs)
    c.write_json(c.RESTRICTED / "adjudication.json", doc)
    c.write_csv(c.SANITIZED / "adjudication_sanitized.csv", adj.sanitized_rows(doc))
    cal = {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in doc["calibration"].items()}
    summary = {"adjudication_fingerprint": doc["adjudication_fingerprint"], "rules_version": doc["rules_version"],
               "candidate_manifest_fingerprint": doc["candidate_manifest_fingerprint"], "counts": doc["counts"],
               "calibration": cal}  # fmt: skip
    c.write_json(c.SANITIZED / "adjudication_summary.json", summary)
    return summary


DRY_STORE = c.DRYRUN / "production_store_dryrun.sqlite"


def freeze_json(path: Any, doc: dict[str, Any], key: str) -> str:
    """Write once; identical content is a no-op, a different fingerprint is refused (versioned artefacts)."""
    if path.exists():
        old = c.read_json(path)
        if old[key] != doc[key]:
            raise FileExistsError(f"{path.name} is frozen with a different {key}; refusing replacement")
        return "already_frozen"
    c.write_json(path, doc)
    return "frozen"


def dry_run_checks(man: dict[str, Any], dry: Path) -> dict[str, Any]:
    from buildarticle.data.c064.g51r import remediation as rm
    from buildarticle.data.c064.scale import offline

    d = rm.diff(c.STORE, dry)
    by_key = {(x["phase"], x["prompt_key"]): x for x in man["corrections"]}
    changed = {(r["phase"], r["prompt_key"]): r for r in d["changed"]}
    recon = rm.reconstruct_previous(dry)
    prod = {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(c.STORE, ph).items()}
            for ph in ("A1", "A2")}  # fmt: skip
    prev_fps = rm.previous_record_fingerprints(dry)
    store = offline.open_store(path=dry)
    checks = {
        "changed_prompts_equal_manifest_prompts": set(changed) == set(by_key),
        "every_change_equals_manifest": all(
            changed[k]["after"] == by_key[k]["proposed_subjects"] and changed[k]["before"] == by_key[k]["previous_subjects"]
            for k in by_key if k in changed),
        "only_investigated_subjects_added": all(
            r["added"] == [by_key[(r["phase"], r["prompt_key"])]["subject_id"]] and not r["removed"] for r in d["changed"]),
        "unrelated_subject_evidence_preserved": all(r["unrelated_subject_evidence_preserved"] for r in d["changed"]),
        "unchanged_records_identical": d["key_sets_equal_and_unchanged_records_identical"],
        "reconstruction_equals_pre_state": recon == prod,
        "previous_fingerprints_equal_baseline": all(
            prev_fps.get(x["prompt_key"]) == x["baseline_record_fingerprint"] for x in man["corrections"]),
        "store_reconcile_A1": store.reconcile("A1")["ok"],
        "store_reconcile_A2": store.reconcile("A2")["ok"],
    }  # fmt: skip
    return {"diff": d, "checks": checks, "all_ok": all(checks.values())}


def cmd_dry_run() -> dict[str, Any]:
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r import remediation as rm
    from buildarticle.data.c064.scale import inventory

    adjud = c.read_json(c.RESTRICTED / "adjudication.json")
    man = rm.build_manifest(adjud, c.STORE)
    status = freeze_json(c.RESTRICTED / "correction_manifest.json", man, "manifest_fingerprint")
    man = c.read_json(c.RESTRICTED / "correction_manifest.json")
    tax = t21.load_frozen()
    reserved = inventory.reserved_prompt_keys()
    approved = {r["candidate_id"] for r in adjud["rows"] if r["approved_for_correction"]}
    v_prod = rm.validate_manifest(man, tax, c.STORE, reserved, approved)
    rm.sqlite_copy(c.STORE, DRY_STORE)
    first = rm.apply(man, DRY_STORE)
    second = rm.apply(man, DRY_STORE)
    v_after = rm.validate_manifest(man, tax, DRY_STORE, reserved, approved)
    res = dry_run_checks(man, DRY_STORE)
    res["checks"]["idempotent_second_apply"] = second["outcomes"] == {"already_applied": first["prompts"]}
    res["checks"]["validation_after_apply_all_already_applied"] = set(v_after["state"].values()) == {"already_applied"}
    res["checks"]["validation_before_apply_all_pending"] = set(v_prod["state"].values()) == {"pending"}
    res["all_ok"] = all(res["checks"].values())
    report = {
        "schema": "c064-g51r-dry-run-v1",
        "correction_manifest_fingerprint": man["manifest_fingerprint"],
        "correction_manifest_status": status,
        "first_apply": {k: v for k, v in first.items() if k != "per_prompt"},
        "second_apply": {k: v for k, v in second.items() if k != "per_prompt"},
        "diff_fingerprint": res["diff"]["diff_fingerprint"],
        "checks": res["checks"],
        "all_ok": res["all_ok"],
        "dry_store_sha256": c.sha256_file(DRY_STORE),
        "production_store_sha256_unchanged": c.sha256_file(c.STORE) == c.G5_STORE_SHA256,
    }
    c.write_json(c.RESTRICTED / "dry_run_diff.json", res["diff"])
    c.write_json(c.SANITIZED / "dry_run_report.json", report)
    c.write_csv(c.SANITIZED / "dry_run_annotation_diff_sanitized.csv", [
        {"opaque_prompt": c.opaque(r["prompt_key"]), "corpus": c.CORPUS[r["phase"]], "added": r["added"],
         "removed": r["removed"], "subjects_before": len(r["before"]), "subjects_after": len(r["after"]),
         "status_before": r["status_before"], "status_after": r["status_after"], "revision_no": r["revision_no"],
         "unrelated_subject_evidence_preserved": r["unrelated_subject_evidence_preserved"]}
        for r in res["diff"]["changed"]])  # fmt: skip
    c.write_csv(c.SANITIZED / "correction_manifest_sanitized.csv", [
        {"correction_id": x["correction_id"], "candidate_id": x["candidate_id"], "defect": x["defect"],
         "corpus": x["corpus"], "opaque_prompt": c.opaque(x["prompt_key"]), "subject_id": x["subject_id"],
         "operation": x["operation"], "previous_status": x["previous_status"],
         "previous_subject_count": len(x["previous_subjects"]), "proposed_subject_count": len(x["proposed_subjects"]),
         "decision": x["justification"]["decision"], "rule": x["justification"]["rule"],
         "reviewer": x["reviewer_provenance"]["reviewer"], "evidence_items": len(x["evidence"]),
         "correction_fingerprint": x["correction_fingerprint"]} for x in man["corrections"]])  # fmt: skip
    return report


def cmd_stats() -> dict[str, Any]:
    """Before = pre-G5.1-R snapshot; after = production if promoted, else the dry-run copy (projected)."""
    from buildarticle.data.c064.g51r import stats

    d = ds.load()
    promoted = (c.SANITIZED / "promotion_report.json").exists()
    after = c.STORE if promoted else DRY_STORE
    res = stats.compare(d, c.SNAPSHOT, after,
                        "production (promoted)" if promoted else "dry-run copy (projected, not applied)")  # fmt: skip
    c.write_json(c.SANITIZED / "before_after_statistics.json", res)
    c.write_csv(c.SANITIZED / "before_after_subject_statistics.csv", res["per_subject"])
    return {"after_state": res["after_state"], "fingerprint": res["fingerprint"],
            "scalar": {k: v["scalar"] for k, v in res["corpora"].items()}, "changed_subjects": res["changed_subjects"]}  # fmt: skip


def cmd_promote() -> dict[str, Any]:
    """Phase 4: apply the QA-verified manifest to the production store (gated), then verify against the dry-run."""
    from buildarticle.data.c064.g31 import taxonomy_v21 as t21
    from buildarticle.data.c064.g51r import remediation as rm
    from buildarticle.data.c064.scale import inventory

    man = c.read_json(c.RESTRICTED / "correction_manifest.json")
    dry = c.read_json(c.SANITIZED / "dry_run_report.json")
    qa = c.read_json(c.SANITIZED / "independent_qa.json")
    rm.require_promotion(man, qa, {"diff": {"diff_fingerprint": dry["diff_fingerprint"]}})
    snap_sets = {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(c.SNAPSHOT, ph).items()}
                 for ph in ("A1", "A2")}  # fmt: skip
    prod_sets = {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(c.STORE, ph).items()}
                 for ph in ("A1", "A2")}  # fmt: skip
    adjud = c.read_json(c.RESTRICTED / "adjudication.json")
    approved = {r["candidate_id"] for r in adjud["rows"] if r["approved_for_correction"]}
    v = rm.validate_manifest(man, t21.load_frozen(), c.STORE, inventory.reserved_prompt_keys(), approved)
    rm.checkpoint(c.STORE)
    store_sha_before = c.sha256_file(c.STORE)
    applied = rm.apply(man, c.STORE)
    rm.checkpoint(c.STORE)  # WAL: hash the main file only after committed pages are checkpointed into it
    d = rm.diff(c.SNAPSHOT, c.STORE)
    prod_fps = {ph: {pk: r["output_fingerprint"] for pk, r in rm.effective_records(c.STORE, ph).items()}
                for ph in ("A1", "A2")}  # fmt: skip
    dry_fps = {ph: {pk: r["output_fingerprint"] for pk, r in rm.effective_records(DRY_STORE, ph).items()}
               for ph in ("A1", "A2")}  # fmt: skip
    checks = {
        "production_equal_to_snapshot_before_promotion": snap_sets == prod_sets,
        "validation_all_pending_before_promotion": set(v["state"].values()) <= {"pending", "already_applied"},
        "promotion_diff_equals_dry_run_diff": d["diff_fingerprint"] == dry["diff_fingerprint"],
        "production_records_equal_dry_run_records": prod_fps == dry_fps,
        "unchanged_records_identical": d["key_sets_equal_and_unchanged_records_identical"],
        "reconstruction_equals_pre_state": rm.reconstruct_previous(c.STORE) == snap_sets,
    }
    rep = {
        "schema": "c064-g51r-promotion-v1",
        "status": "PROMOTED" if all(checks.values()) else "PROMOTED_WITH_FAILED_CHECKS",
        "correction_manifest_fingerprint": man["manifest_fingerprint"],
        "independent_qa_result": qa["result"],
        "apply": {k: val for k, val in applied.items() if k != "per_prompt"},
        "diff_fingerprint": d["diff_fingerprint"],
        "checks": checks,
        "store_sha256_before": store_sha_before,
        "store_sha256_after": c.sha256_file(c.STORE),
        "promoted_at": c.utc_now(),
    }
    c.write_json(c.SANITIZED / "promotion_report.json", rep)
    return rep


def cmd_post_audit() -> dict[str, Any]:
    """Phase 5: post-remediation inventory, fingerprints, stale register, recomputed descriptive evidence."""
    from buildarticle.data.c064.g51r import remediation as rm
    from buildarticle.data.c064.g51r import staleness

    promoted = (c.SANITIZED / "promotion_report.json").exists()
    after = c.STORE if promoted else DRY_STORE
    state = {"before": bl.annotation_state(c.SNAPSHOT), "after": bl.annotation_state(after)}
    sets = {ph: {pk: rm.subjects_of(v["record"]) for pk, v in rm.effective_records(after, ph).items()}
            for ph in ("A1", "A2")}  # fmt: skip
    reg = staleness.register(promoted)
    agree = staleness.g5_agreement_recomputed(sets)
    d = ds.load()
    inv = {"A1_training_events": len(d.slam.events), "A1_training_students": len(d.slam.students),
           "A1_canonical_items": len(d.slam.item_to_prompt), "A2_items": len(d.staple_items),
           "slam_train_events_sha256": c.sha256_file(c.ROOT / "data/processed/m1_1_c064_g1" /
                                                     "slam/events/slam_events_train.csv.gz")}  # fmt: skip
    if promoted:
        rm.checkpoint(c.STORE)
    store_note = {"production_store_file_sha256_checkpointed": c.sha256_file(c.STORE),
                  "note": "promotion_report.store_sha256_after (b65a32a1...) was hashed before the WAL checkpoint; "
                          "after checkpointing, the file hash is the value above with identical logical content "
                          "(record and subject-set fingerprints in annotation_state.after). Content fingerprints, not "
                          "the whole-file hash, are the reference for the effective annotation state."}  # fmt: skip
    doc = {"schema": "c064-g51r-post-audit-v1", "after_state": "production" if promoted else "dry-run (projected)",
           "annotation_state": state, "inventory_after": inv, "stale_register": reg, "store_file": store_note,
           "g5_agreement_recomputed": agree,
           "reliability_status": {
               "verb_forms.person_number_agreement@STAPLE": "G5: SEMANTIC_REVIEW_REQUIRED -> G5.1-R: D1 remediated "
               "within the retrieved population; reassessment by the researcher pending (no rule re-run)",
               "pronouns.formal_informal_address@SLAM": "G5: SEMANTIC_REVIEW_REQUIRED -> G5.1-R: D2 remediated within "
               "the retrieved population; 2sg verb-form scope extension (17 spaCy-flagged prompts) NOT reviewed"}}  # fmt: skip
    c.write_json(c.SANITIZED / "post_remediation_audit.json", doc)
    c.write_csv(c.SANITIZED / "downstream_stale_register.csv", reg)
    return {"after_state": doc["after_state"], "annotation_state": state, "inventory_after": inv,
            "stale": sum(1 for r in reg if r["status"].startswith("STALE")), "g5_agreement_recomputed": agree}  # fmt: skip


def cmd_quality_gates() -> dict[str, Any]:
    """Run the repository-wide gates and record exit codes + summary lines (sanitized)."""
    import re
    import subprocess

    gates = {
        "pytest": ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider"],
        "ruff": ["uv", "run", "ruff", "check", "."],
        "mypy": ["uv", "run", "mypy", "--strict"],
        "uv_lock": ["uv", "lock", "--check"],
    }
    out: dict[str, Any] = {}
    for name, cmd in gates.items():
        r = subprocess.run(cmd, cwd=c.ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           check=False)  # fmt: skip
        text = (r.stdout + "\n" + r.stderr).strip().splitlines()
        pat = {"pytest": r"\d+ passed", "ruff": r"All checks passed|Found \d+ error", "mypy": r"Success|Found \d+ error",
               "uv_lock": r"Resolved \d+ packages"}[name]  # fmt: skip
        summary = next((ln.strip() for ln in reversed(text) if re.search(pat, ln)), text[-1] if text else "")
        out[name] = {"command": " ".join(cmd), "exit": r.returncode, "summary": summary}
        c.write_text(c.OUT / "qa" / f"{name}.txt", r.stdout + "\n" + r.stderr)
    doc = {"schema": "c064-g51r-quality-gates-v1", "gates": out, "ran_at": c.utc_now()}
    c.write_json(c.SANITIZED / "quality_gates.json", doc)
    return doc


def cmd_manifest() -> dict[str, Any]:
    """Sanitized execution manifest (committed): fingerprints, counts and statuses only."""
    from buildarticle.data.c064.g51r import report

    j = {n: c.read_json(c.SANITIZED / f"{n}.json") for n in (
        "g51r_baseline_audit", "candidate_manifest_summary", "adjudication_summary", "dry_run_report",
        "before_after_statistics", "post_remediation_audit", "independent_qa", "quality_gates")}  # fmt: skip
    promo_p = c.SANITIZED / "promotion_report.json"
    promo = c.read_json(promo_p) if promo_p.exists() else None
    bres = c.read_json(c.OUT / "bundle_result.json") if (c.OUT / "bundle_result.json").exists() else None
    post = c.read_json(c.SANITIZED / "independent_qa_post_promotion.json")
    st = report.status_of(j["independent_qa"], j["quality_gates"], promo, post)
    doc = {
        "schema": "c064-g51r-semantic-remediation-manifest-v1",
        "protocol_version": c.PROTOCOL_VERSION,
        "taxonomy": {"version": c.TAXONOMY_VERSION, "sha256": c.TAXONOMY_SHA256, "unchanged": True},
        "status": st,
        "baseline": {"checks": j["g51r_baseline_audit"]["checks"],
                     "annotation_state": j["g51r_baseline_audit"]["annotation_state"],
                     "store_sha256": j["g51r_baseline_audit"]["fingerprints"]["production_store_sha256"]},
        "candidate_manifest": {"fingerprint": j["candidate_manifest_summary"]["manifest_fingerprint"],
                               "counts": j["candidate_manifest_summary"]["counts"]},
        "adjudication": {"fingerprint": j["adjudication_summary"]["adjudication_fingerprint"],
                         "rules_version": j["adjudication_summary"]["rules_version"],
                         "counts": j["adjudication_summary"]["counts"],
                         "calibration": j["adjudication_summary"]["calibration"]},
        "correction_manifest_fingerprint": j["dry_run_report"]["correction_manifest_fingerprint"],
        "dry_run": {"diff_fingerprint": j["dry_run_report"]["diff_fingerprint"], "checks": j["dry_run_report"]["checks"]},
        "promotion": promo and {k: promo[k] for k in ("status", "checks", "diff_fingerprint", "store_sha256_before",
                                                       "store_sha256_after", "apply")},
        "post_remediation_annotation_state": j["post_remediation_audit"]["annotation_state"]["after"],
        "statistics_fingerprint": j["before_after_statistics"]["fingerprint"],
        "changed_subjects": j["before_after_statistics"]["changed_subjects"],
        "independent_qa": {"result": j["independent_qa"]["result"], "checks": len(j["independent_qa"]["checks"]),
                           "failed": j["independent_qa"]["failed"],
                           "post_promotion": {"result": post["result"], "checks": len(post["checks"]),
                                              "failed": post["failed"]}},
        "quality_gates": {k: {"exit": v["exit"], "summary": v["summary"]} for k, v in j["quality_gates"]["gates"].items()},
        "stale_artefacts": sum(1 for r in j["post_remediation_audit"]["stale_register"]
                               if r["status"].startswith("STALE")),
        "bundle": bres and {k: bres["zip"][k] for k in ("path", "bytes", "sha256", "members")},
        "review_inference": {"model": "sonnet (native Agent tool)", "paid_api_usd": 0.0},
        "remaining": {"G5.2-R": "NOT_STARTED", "G6": "NOT_STARTED", "G1_partition_conflict": "UNRESOLVED",
                      "population_B": "DEFERRED", "eligibility_policy": "PROPOSED_NOT_FROZEN"},
    }  # fmt: skip
    c.write_json(c.MANIFEST, doc)
    return {"manifest": str(c.MANIFEST.relative_to(c.ROOT)), "status": st, "bundle": doc["bundle"]}


COMMANDS = {
    "adjudicate": cmd_adjudicate,
    "manifest": cmd_manifest,
    "quality-gates": cmd_quality_gates,
    "post-audit": cmd_post_audit,
    "promote": cmd_promote,
    "stats": cmd_stats,
    "dry-run": cmd_dry_run,
    "baseline": cmd_baseline,
    "discover": cmd_discover,
    "record-authorisations": cmd_record_authorisations,
    "prepare-review": cmd_prepare_review,
    "ingest-review": cmd_ingest_review,
    "prepare-retry": cmd_prepare_retry,
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="c064-g51r")
    ap.add_argument("cmd", choices=sorted(COMMANDS))
    a = ap.parse_args(argv)
    print(json.dumps(COMMANDS[a.cmd](), indent=1, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
