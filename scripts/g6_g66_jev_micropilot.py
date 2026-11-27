"""G6.6 Experiment B: specialized Jev error-attribution micropilot (bounded, 40 patterns).

    select              reproducible enriched sample of 40 adjudicated erroneous audit patterns
                        (10 development / 30 frozen evaluation); restricted manifest + summary
    models              GET /v1/models precondition (documented model alias must be listed)
    run --split S [N]   send pending requests for split S (dev|eval), sequentially, ledgered
    freeze-eval         freeze contract code, thresholds, mapping rules and acceptance criteria
                        (refuses once any evaluation request exists)
    analyze             metrics vs historical Haiku, original Jev and AI adjudication

Spend controls: every request is reserved in a restricted ledger before sending at the worst
case (1 token per request byte x US$42/billion); the micropilot cap is US$0.20 and the cumulative
TypeSafe spend (G6.3 + micropilot) must stay within the US$1.00 cap authorized in protocol V3.2.
Historical adjudications are never part of any request (the specialized state is built from the
frozen minimized payload only). No Anthropic/OpenAI call is made.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import pickle
import random
import sqlite3
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from g6_g66_production import OUT
from g6_phase2_g63_adjudication import ROOT, R

from buildarticle.data import jev_adapter
from buildarticle.data.c064.g6 import adapters, ledger
from buildarticle.data.c064.g6 import jev_specialized as spec
from buildarticle.data.c064.g6.contract import inference_cache_key
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

B = OUT / "jev_micropilot"
SAMPLE = B / "sample_manifest.json"
PUBLIC = ROOT / "data/manifests/c064_g66_jev_micropilot_protocol_v1.json"
REPORT = ROOT / "data/reports/c064_g66_jev_micropilot.json"
CODE = ROOT / "src/buildarticle/data/c064/g6/jev_specialized.py"
V32 = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_2_execution.json"
HISTORICAL_JEV = R / "ledger_v3_2_jev.sqlite3"
SEED = "g6.6-jev-micropilot-20261127"
SALT = SEED + "|option-order"
NANO_PER_INPUT_TOKEN = 42
MICROPILOT_CAP_NANO = 200_000_000  # US$0.20
CUMULATIVE_CAP_NANO = 1_000_000_000  # US$1.00 (protocol V3.2 authorized TypeSafe cap)
QUOTAS = (
    "multi_error",
    "single_error",
    "dependency_linked",
    "single_candidate",
    "multi_candidate",
    "ref_multilabel",
    "ref_single",
    "ref_empty",
    "ref_ambiguous",
    "cross_language",
    "haiku_jev_disagree",
    "haiku_jev_agree",
    "long_reference",
    "directed",
)
MIN_PER_QUOTA = 4
ACCEPTANCE = {
    "valid_response_rate_after_retry_min": 0.95,
    "decoded_contract_violations_max": 0,
    "abstain_agreement_min": 0.95,
    "error_f1_max_drop_vs_haiku_pp": 5.0,
    "error_recall_max_drop_vs_haiku_pp": 5.0,
    "abstain_coverage_max_drop_vs_haiku_pp": 5.0,
    "unsupported_correct_vs_reference_error_max_rows": 1,
    "cross_language_projection_defects_max": 0,
    "note": "Provisional engineering screening criteria on 30 enriched patterns; not "
    "statistically established non-inferiority margins. Reference is AI adjudication.",
    "decision": "FAVORABLE if every criterion holds and cost/throughput give a substantial "
    "advantage; CONDITIONAL only if a pre-identifiable subset (defined by payload features "
    "alone) meets every criterion; otherwise UNFAVORABLE.",
}


def _h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _payload(pfp: str) -> dict[str, Any]:
    return _read(R / "payloads" / f"{pfp}.json")  # type: ignore[no-any-return]


def _code_sha() -> str:
    return hashlib.sha256(CODE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _errset(subjects: Any) -> set[str]:
    items = subjects.values() if isinstance(subjects, dict) else subjects
    return {s["subject_id"] for s in items if s["state"] == "ERROR_SUPPORTED"}


# --------------------------------------------------------------------------------- select


def _features(u: Any, outputs: dict[str, Any]) -> dict[str, bool]:
    p = _payload(u.payload_fp)
    inc = p["incorrect_positions"]
    heads = {t["i"]: t["head"] for t in p["reference_tokens"]}
    ref = _errset(u.stage1)
    haiku = _errset(outputs["haiku"][u.payload_fp]["subjects"])
    jev = _errset(outputs["jev"][u.payload_fp]["subjects"])
    n_cand = len(p["candidate_subjects"])
    return {
        "multi_error": len(inc) >= 2,
        "single_error": len(inc) == 1,
        "dependency_linked": any(heads[a] == b for a in inc for b in inc if a != b),
        "single_candidate": n_cand == 1,
        "multi_candidate": n_cand >= 2,
        "ref_multilabel": len(ref) >= 2,
        "ref_single": len(ref) == 1,
        "ref_empty": not ref,
        "ref_ambiguous": any(s["state"] == "AMBIGUOUS" for s in u.stage1.values()),
        "cross_language": any(
            s["correspondence_prior"].startswith("NOT_PRESERVED") for s in p["candidate_subjects"]
        ),
        "haiku_jev_disagree": haiku != jev,
        "haiku_jev_agree": haiku == jev,
        "long_reference": len(p["reference_tokens"]) >= 5,
        "directed": u.segment == "S-AUD-D",
        "needs_request": spec.needs_request(p),
    }


def select() -> None:
    import g6_phase2_g64_analysis as g64

    units, outputs, _, _, _ = g64.load(False)
    pool = [u for u in units if u.kind == "error"]
    feats = {u.uid: _features(u, outputs) for u in pool}
    pool = [u for u in pool if feats[u.uid]["needs_request"]]
    ranked = sorted(pool, key=lambda u: _h(SEED, "rank", u.uid))
    chosen: list[Any] = []
    for quota in QUOTAS:
        for u in ranked:
            if sum(feats[c.uid][quota] for c in chosen) >= MIN_PER_QUOTA:
                break
            if u not in chosen and feats[u.uid][quota]:
                chosen.append(u)
    for u in ranked:
        if len(chosen) >= 40:
            break
        if u not in chosen:
            chosen.append(u)
    if len(chosen) != 40:
        raise SystemExit(f"selection produced {len(chosen)} patterns")
    order = sorted(chosen, key=lambda u: _h(SEED, "split", u.uid))
    split = {u.uid: ("dev" if i < 10 else "eval") for i, u in enumerate(order)}
    entries = [
        {
            "uid": u.uid,
            "payload_fp": u.payload_fp,
            "pattern_id": u.pattern_id,
            "segment": u.segment,
            "adjudicator": u.adjudicator,
            "split": split[u.uid],
            "features": feats[u.uid],
        }
        for u in sorted(chosen, key=lambda u: u.uid)
    ]
    B.mkdir(parents=True, exist_ok=True)
    doc = {"seed": SEED, "pool": len(pool), "quotas": QUOTAS, "min_per_quota": MIN_PER_QUOTA,
           "entries": entries}
    text = json.dumps(doc, sort_keys=True, indent=1)
    SAMPLE.write_text(text, encoding="utf-8")
    summary = {
        s: {q: sum(e["features"][q] for e in entries if e["split"] == s) for q in QUOTAS}
        | {"patterns": sum(e["split"] == s for e in entries)}
        for s in ("dev", "eval")
    }
    public = {
        "schema": "c064-g66-jev-micropilot-protocol-v1",
        "status": "SAMPLE_FROZEN_EVAL_PROTOCOL_NOT_YET_FROZEN",
        "seed": SEED,
        "selection": "pool = adjudicated erroneous G6 Phase II audit patterns (probability + "
        "directed) with at least one non-NOT_PRESERVED candidate; ranked by sha256(seed|rank|"
        "unit); greedy quota fill (>= 4 per feature, fixed order) then rank fill to 40; split by "
        "sha256(seed|split|unit): first 10 development, 30 evaluation. Enriched: not a "
        "population estimate.",
        "pool_size": len(pool),
        "sample_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "features_by_split": summary,
        "adjudicators_by_split": {
            s: dict(Counter(e["adjudicator"] for e in entries if e["split"] == s))
            for s in ("dev", "eval")
        },
    }
    PUBLIC.write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(public, indent=1))


# --------------------------------------------------------------------------------- models


def _key() -> str:
    if not os.environ.get("JEV_API_KEY"):
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith("JEV_API_KEY="):
                os.environ["JEV_API_KEY"] = line.split("=", 1)[1].strip().strip('"')
    return os.environ["JEV_API_KEY"]


def models() -> dict[str, Any]:
    client = http.client.HTTPSConnection("api.typesafe.ai", timeout=20)
    try:
        client.request("GET", "/v1/models", headers={"Authorization": "Bearer " + _key()})
        response = client.getresponse()
        body = response.read(64 * 1024)
    finally:
        client.close()
    listed = []
    if response.status == 200:
        data = json.loads(body)
        items = (data.get("data") or data.get("models") or []) if isinstance(data, dict) else data
        listed = sorted(
            str(m.get("name") or m.get("id")) if isinstance(m, dict) else str(m) for m in items
        )
    result = {"http_status": response.status, "models": listed,
              "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (B / "models_check.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))
    return result


# ------------------------------------------------------------------------------------ run


def _jev_config() -> dict[str, Any]:
    return _read(V32)["protocol"]["classifiers"]["jev"]  # type: ignore[no-any-return]


def _protocol(split: str) -> tuple[str, dict[str, Any]]:
    sample_sha = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    jev = _jev_config()
    body = {
        "contract": spec.CONTRACT_VERSION,
        "input": spec.INPUT_VERSION,
        "code_sha256_lf": _code_sha(),
        "thresholds": {"positive": spec.POSITIVE, "negative": spec.NEGATIVE},
        "request_model": jev["request_model"],
        "accepted_reply_models": jev["accepted_reply_models"],
        "option_order_salt": SALT,
        "sample_sha256": sample_sha,
        "split": split,
        "caps_nano_usd": {"micropilot": MICROPILOT_CAP_NANO, "cumulative": CUMULATIVE_CAP_NANO},
        "acceptance": ACCEPTANCE,
    }
    fp = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    if split == "eval":
        frozen = B / "eval_protocol_frozen.json"
        if not frozen.exists():
            raise SystemExit("REFUSED: evaluation protocol not frozen (run freeze-eval)")
        if _read(frozen)["fingerprint"] != fp:
            raise SystemExit("REFUSED: contract code or settings changed after the eval freeze")
    return fp, body


def _historical_spend() -> int:
    db = sqlite3.connect(HISTORICAL_JEV.resolve().as_uri() + "?mode=ro", uri=True)
    return int(db.execute("SELECT coalesce(sum(cost_nano_usd),0) FROM g6_attempts").fetchone()[0])


def _ledgers() -> list[Path]:
    return sorted(B.glob("ledger_*.sqlite3"))


def _micropilot_spend() -> int:
    total = 0
    for path in _ledgers():
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        total += ledger.totals(db)["accounted_nano_usd"]
    return total


def run(split: str, n: int) -> None:
    check = _read(B / "models_check.json")
    jev = _jev_config()
    if check["http_status"] != 200 or jev["request_model"] not in check["models"]:
        raise SystemExit("REFUSED: documented model alias not listed by GET /v1/models")
    fp, _ = _protocol(split)
    sample = _read(SAMPLE)["entries"]
    todo = [e for e in sample if e["split"] == split]
    model = jev["request_model"]
    accepted = frozenset(jev["accepted_reply_models"])
    keys = {
        e["payload_fp"]: inference_cache_key(
            e["payload_fp"], provider="typesafe", model=model,
            prompt_version=spec.CONTRACT_VERSION, repeat_index=0,
        )
        for e in todo
    }
    db = ledger.open_ledger(B / f"ledger_{split}_{fp[:12]}.sqlite3")
    ledger.bind_protocol(db, fp, set(keys.values()))
    requests = pickle.load((R / "requests.pkl").open("rb"))
    _key()
    halt = ledger.HaltCondition(
        max_schema_violation_rate=0.20, max_technical_failure_rate=0.20, min_sample=10
    )
    plan = ledger.resume_plan(db)
    if any(p.in_flight_attempt_ids for p in plan.pending):
        raise SystemExit("in-flight attempts exist: resolve before sending more")
    for key in plan.awaiting_quarantine:
        ledger.quarantine(db, key)
    open_keys = {p.cache_key for p in plan.pending if p.attempts_remaining > 0}
    counts: Counter[str] = Counter()
    sent = 0
    for e in sorted(todo, key=lambda e: _h(SEED, "order", e["uid"])):
        while keys[e["payload_fp"]] in open_keys and sent < n:
            reason = ledger.halt_reason(ledger.totals(db), halt)
            if reason:
                raise SystemExit(f"HALT: {reason}")
            payload = _payload(e["payload_fp"])
            body = spec.request_body(payload, salt=SALT, model=model)
            reserve = len(body) * NANO_PER_INPUT_TOKEN
            spent = _historical_spend() + _micropilot_spend()
            if spent + reserve > CUMULATIVE_CAP_NANO:
                raise SystemExit("HALT: cumulative TypeSafe cap would be exceeded")
            attempt = ledger.reserve_attempt(
                db, cache_key=keys[e["payload_fp"]], payload_fp=e["payload_fp"],
                provider="typesafe", model=model, prompt_version=spec.CONTRACT_VERSION,
                repeat_index=0, billing="metered", reserve_nano_usd=reserve,
                budget_nano_usd=MICROPILOT_CAP_NANO,
            )
            sent += 1
            start = time.perf_counter()
            try:
                reply = jev_adapter.post(body)
            except jev_adapter.ProviderFailure as failure:
                ledger.record_failure(
                    db, attempt, kind="technical_failure", error_code=failure.code,
                    response_sha256=failure.response_sha256,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
                counts["technical:" + failure.code] += 1
                plan_left = ledger.resume_plan(db)
                open_keys = {p.cache_key for p in plan_left.pending if p.attempts_remaining > 0}
                continue
            latency = int((time.perf_counter() - start) * 1000)
            try:
                in_tok, out_tok = adapters.jev_usage(reply.body)
                cost: int | None = in_tok * NANO_PER_INPUT_TOKEN
            except adapters.AdapterFailure:
                in_tok, out_tok, cost = 0, 0, None
            try:
                spec.decode(
                    reply.body, payload, requests[e["payload_fp"]], salt=SALT, model=model,
                    accepted_models=accepted,
                )
            except adapters.AdapterFailure as failure:
                ledger.record_failure(
                    db, attempt, kind="invalid_output", error_code=failure.code,
                    raw_response=reply.body, input_tokens=in_tok or None,
                    output_tokens=out_tok, cost_nano_usd=cost, latency_ms=latency,
                )
                counts["invalid:" + failure.code] += 1
                if failure.code == "model_mismatch":
                    raise SystemExit(f"HALT: model identity {failure}") from None
                plan_left = ledger.resume_plan(db)
                open_keys = {p.cache_key for p in plan_left.pending if p.attempts_remaining > 0}
                continue
            ledger.record_success(
                db, attempt, raw_response=reply.body, input_tokens=in_tok,
                output_tokens=out_tok, cost_nano_usd=cost or 0, latency_ms=latency,
            )
            counts["success"] += 1
            open_keys.discard(keys[e["payload_fp"]])
    totals = ledger.totals(db)
    print(json.dumps({"split": split, "sent": sent, "results": dict(counts),
                      "micropilot_spend_usd": _micropilot_spend() / 1e9, "totals": totals}))


def freeze_eval() -> None:
    for path in _ledgers():
        if path.name.startswith("ledger_eval_"):
            raise SystemExit("REFUSED: evaluation requests already exist")
    frozen = B / "eval_protocol_frozen.json"
    frozen.unlink(missing_ok=True)
    sample_sha = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    jev = _jev_config()
    body = {
        "contract": spec.CONTRACT_VERSION,
        "input": spec.INPUT_VERSION,
        "code_sha256_lf": _code_sha(),
        "thresholds": {"positive": spec.POSITIVE, "negative": spec.NEGATIVE},
        "request_model": jev["request_model"],
        "accepted_reply_models": jev["accepted_reply_models"],
        "option_order_salt": SALT,
        "sample_sha256": sample_sha,
        "split": "eval",
        "caps_nano_usd": {"micropilot": MICROPILOT_CAP_NANO, "cumulative": CUMULATIVE_CAP_NANO},
        "acceptance": ACCEPTANCE,
    }
    fp = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
    frozen.write_text(json.dumps({"fingerprint": fp, "protocol": body}, indent=1), "utf-8")
    public = _read(PUBLIC)
    public.update(
        {
            "status": "EVAL_PROTOCOL_FROZEN",
            "eval_protocol_fingerprint": fp,
            "eval_protocol": body,
            "frozen_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    )
    PUBLIC.write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"eval_protocol_fingerprint": fp}))


# -------------------------------------------------------------------------------- analyze


def _successes(split: str) -> tuple[dict[str, bytes], list[dict[str, Any]]]:
    replies: dict[str, bytes] = {}
    attempts: list[dict[str, Any]] = []
    if split == "eval" and not (B / "eval_protocol_frozen.json").exists():
        return replies, attempts
    fp, _ = _protocol(split)
    path = B / f"ledger_{split}_{fp[:12]}.sqlite3"
    if not path.exists():
        return replies, attempts
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    for pfp, status, raw, itok, cost, lat, kind in db.execute(
        "SELECT payload_fp, status, raw_response, input_tokens, cost_nano_usd, latency_ms, "
        "failure_kind FROM g6_attempts ORDER BY attempt_id"
    ):
        attempts.append({"payload_fp": pfp, "status": status, "input_tokens": itok,
                         "cost": cost, "latency_ms": lat, "bytes": len(raw or b""),
                         "kind": kind})
        if status == "success":
            replies[pfp] = bytes(raw)
    return replies, attempts


def _obs(item: dict[str, Any] | None) -> Observation | None:
    if item is None:
        return None
    return Observation(item["subject_id"], State(item["state"]),
                       item["assessability"] in ("ASSESSABLE", "PARTIAL"))


def _arm_metrics(rows: list[dict[str, Any]], arm: str) -> dict[str, Any]:
    """rows: one per (pattern, subject) with 'ref', arm states and pattern ids."""
    c: Counter[str] = Counter()
    by_pattern: dict[str, tuple[set[str], set[str]]] = {}
    for r in rows:
        a, ref = r[arm], r["ref"]
        sid = r["subject_id"]
        mine_set, ref_set = by_pattern.setdefault(r["pattern"], (set(), set()))
        if a["state"] == "ERROR_SUPPORTED":
            mine_set.add(sid)
        if ref["state"] == "ERROR_SUPPORTED":
            ref_set.add(sid)
        c["rows"] += 1
        c["tp"] += a["state"] == ref["state"] == "ERROR_SUPPORTED"
        c["fp_unsupported_error"] += a["state"] == "ERROR_SUPPORTED" != ref["state"]
        c["fn_missing_error"] += ref["state"] == "ERROR_SUPPORTED" != a["state"]
        c["correct_where_ref_error"] += (
            a["state"] == "CORRECT_SUPPORTED" and ref["state"] == "ERROR_SUPPORTED"
        )
        c["correct_where_ref_not_correct"] += (
            a["state"] == "CORRECT_SUPPORTED" and ref["state"] != "CORRECT_SUPPORTED"
        )
        c["ambiguous"] += a["state"] == "AMBIGUOUS"
        c["unobserved"] += a["state"] == "UNOBSERVED"
        y = project(_obs(a), Policy.ABSTAIN, event_has_errors=True)  # type: ignore[arg-type]
        yr = project(_obs(ref), Policy.ABSTAIN, event_has_errors=True)  # type: ignore[arg-type]
        c["covered"] += y is not None
        c["ref_covered"] += yr is not None
        c["both"] += y is not None and yr is not None
        c["agree_both"] += y is not None and y == yr
        c["reversal_ref0_arm1"] += yr == 0 and y == 1
        c["reversal_ref1_arm0"] += yr == 1 and y == 0
        c["arm_only_label"] += y is not None and yr is None
        c["ref_only_label"] += y is None and yr is not None
        c["material_projection_difference"] += y != yr
        c["assessability_only_difference"] += (
            a["state"] == ref["state"] and a["assessability"] != ref["assessability"]
        )
        cross = r["prior_not_preserved"] or ref["assessability"] == "NOT_PRESERVED"
        c["cross_language_rows"] += cross
        c["cross_language_defect"] += cross and a["state"] in ("ERROR_SUPPORTED",) and (
            ref["state"] != "ERROR_SUPPORTED"
        )
        c["cross_language_correct_projection"] += cross and a["state"] == "CORRECT_SUPPORTED" and (
            ref["state"] != "CORRECT_SUPPORTED"
        )
    tp, fp, fn = c["tp"], c["fp_unsupported_error"], c["fn_missing_error"]
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    exact = sum(m == r for m, r in by_pattern.values())
    jointly_empty = sum(not m and not r for m, r in by_pattern.values())
    nonempty = [(m, r) for m, r in by_pattern.values() if m or r]
    jaccard = statistics.mean(len(m & r) / len(m | r) for m, r in nonempty) if nonempty else None
    return {
        **dict(c),
        "patterns": len(by_pattern),
        "exact_error_set_agreement": exact,
        "exact_agreement_excluding_jointly_empty": exact - jointly_empty,
        "jointly_empty_error_sets": jointly_empty,
        "patterns_with_nonempty_union": len(nonempty),
        "micro_precision": precision,
        "micro_recall": recall,
        "micro_f1": f1,
        "mean_jaccard_nonempty_union": jaccard,
        "abstain_coverage": c["covered"] / c["rows"],
        "reference_abstain_coverage": c["ref_covered"] / c["rows"],
        "abstain_agreement_when_both": c["agree_both"] / c["both"] if c["both"] else None,
    }


def _pattern_f1(rows: list[dict[str, Any]], arm: str) -> dict[str, float]:
    out: dict[str, list[int]] = {}
    for r in rows:
        cell = out.setdefault(r["pattern"], [0, 0, 0])
        a = r[arm]["state"] == "ERROR_SUPPORTED"
        ref = r["ref"]["state"] == "ERROR_SUPPORTED"
        cell[0] += a and ref
        cell[1] += a and not ref
        cell[2] += ref and not a
    return {p: (1.0 if not sum(v) else 2 * v[0] / (2 * v[0] + v[1] + v[2])) for p, v in out.items()}


def _paired(rows: list[dict[str, Any]], a: str, b: str) -> dict[str, Any]:
    fa, fb = _pattern_f1(rows, a), _pattern_f1(rows, b)
    patterns = sorted(fa)
    diffs = [fa[p] - fb[p] for p in patterns]
    exact: dict[str, dict[str, bool]] = {}
    for arm in (a, b):
        sets: dict[str, tuple[set[str], set[str]]] = {}
        for r in rows:
            m, ref = sets.setdefault(r["pattern"], (set(), set()))
            if r[arm]["state"] == "ERROR_SUPPORTED":
                m.add(r["subject_id"])
            if r["ref"]["state"] == "ERROR_SUPPORTED":
                ref.add(r["subject_id"])
        exact[arm] = {p: m == ref for p, (m, ref) in sets.items()}
    only_a = sum(exact[a][p] and not exact[b][p] for p in patterns)
    only_b = sum(exact[b][p] and not exact[a][p] for p in patterns)
    rng = random.Random(6606)
    boots = []
    for _ in range(4000):
        pick = [diffs[rng.randrange(len(diffs))] for _ in diffs]
        boots.append(statistics.mean(pick))
    boots.sort()
    from buildarticle.data.c064.g6.estimation import mcnemar_exact

    return {
        "pattern_f1_mean_difference": statistics.mean(diffs),
        "bootstrap_95ci": [boots[99], boots[3899]],
        "exact_set_discordant": {f"only_{a}": only_a, f"only_{b}": only_b},
        "mcnemar_exact_p": mcnemar_exact(only_a, only_b),
        "patterns": len(patterns),
    }


def analyze() -> None:
    import g6_phase2_g64_analysis as g64

    units, outputs, _, _, _ = g64.load(False)
    by_uid = {u.uid: u for u in units}
    sample = _read(SAMPLE)["entries"]
    jev = _jev_config()
    requests = pickle.load((R / "requests.pkl").open("rb"))
    hist = sqlite3.connect(HISTORICAL_JEV.resolve().as_uri() + "?mode=ro", uri=True)
    hist_tokens = dict(
        hist.execute(
            "SELECT payload_fp, input_tokens FROM g6_attempts WHERE status='success' "
            "AND repeat_index=0"
        ).fetchall()
    )
    report: dict[str, Any] = {
        "schema": "c064-g66-jev-micropilot-v1",
        "reference": "AI adjudication stage 1 (Opus / GPT-6.2 Sol), hidden from every request; "
        "not human ground truth",
        "contract": spec.CONTRACT_VERSION,
        "protocol": _read(PUBLIC).get("eval_protocol_fingerprint"),
        "acceptance": ACCEPTANCE,
    }
    for split in ("dev", "eval"):
        replies, attempts = _successes(split)
        entries = [e for e in sample if e["split"] == split]
        rows: list[dict[str, Any]] = []
        stats: Counter[str] = Counter()
        sizes: dict[str, list[int]] = {"spec_request_bytes": [], "orig_request_bytes": [],
                                       "spec_questions": [], "orig_questions": [],
                                       "orig_input_tokens": []}
        missing = 0
        for e in entries:
            u = by_uid[e["uid"]]
            payload = _payload(e["payload_fp"])
            body = spec.request_body(payload, salt=SALT, model=jev["request_model"])
            orig = adapters.jev_request(payload, salt=jev["option_order_salt"],
                                        model=jev["request_model"])
            sizes["spec_request_bytes"].append(len(body))
            sizes["orig_request_bytes"].append(len(orig))
            sizes["spec_questions"].append(len(json.loads(body)["questions"]))
            sizes["orig_questions"].append(len(json.loads(orig)["questions"]))
            sizes["orig_input_tokens"].append(int(hist_tokens.get(e["payload_fp"], 0)))
            if e["payload_fp"] not in replies:
                missing += 1
                continue
            out, st = spec.decode(
                replies[e["payload_fp"]], payload, requests[e["payload_fp"]], salt=SALT,
                model=jev["request_model"],
                accepted_models=frozenset(jev["accepted_reply_models"]),
            )
            stats["conflicts"] += len(st.conflicts)
            stats["uncertain_to_ambiguous"] += len(st.uncertain)
            stats["deterministic_not_preserved"] += st.deterministic_not_preserved
            spec_items = {s.subject_id: json.loads(s.model_dump_json()) for s in out.subjects}
            haiku = {s["subject_id"]: s for s in outputs["haiku"][e["payload_fp"]]["subjects"]}
            orig_jev = {s["subject_id"]: s for s in outputs["jev"][e["payload_fp"]]["subjects"]}
            priors = {s["subject_id"]: s["correspondence_prior"]
                      for s in payload["candidate_subjects"]}
            for sid, ref in u.stage1.items():
                rows.append({
                    "pattern": e["uid"], "subject_id": sid, "ref": ref,
                    "specialized": spec_items[sid], "haiku": haiku[sid],
                    "jev_original": orig_jev[sid],
                    "prior_not_preserved": priors[sid].startswith("NOT_PRESERVED"),
                    "adjudicator": u.adjudicator,
                })
        valid = sum(1 for a in attempts if a["status"] == "success")
        primary = len({a["payload_fp"] for a in attempts})
        latencies = [a["latency_ms"] for a in attempts if a["latency_ms"] is not None]
        tokens = [a["input_tokens"] for a in attempts if a["input_tokens"]]
        spend = sum(a["cost"] or 0 for a in attempts)
        block: dict[str, Any] = {
            "patterns": len(entries),
            "patterns_without_valid_output": missing,
            "subject_rows": len(rows),
            "decode_stats": dict(stats),
            "arms": {arm: _arm_metrics(rows, arm) if rows else None
                     for arm in ("specialized", "haiku", "jev_original")},
            "by_adjudicator": {
                adj: {arm: _arm_metrics([r for r in rows if r["adjudicator"] == adj], arm)
                      for arm in ("specialized", "haiku")}
                for adj in sorted({r["adjudicator"] for r in rows})
            },
            "operations": {
                "http_requests": len(attempts),
                "patterns_attempted": primary,
                "valid_responses": valid,
                "valid_response_rate_after_retry": valid / primary if primary else None,
                "retries": len(attempts) - primary,
                "failure_kinds": dict(Counter(a["kind"] for a in attempts if a["kind"])),
                "spend_usd": spend / 1e9,
                "mean_input_tokens": statistics.mean(tokens) if tokens else None,
                "mean_response_bytes": statistics.mean(a["bytes"] for a in attempts)
                if attempts else None,
                "latency_ms": {
                    "mean": statistics.mean(latencies),
                    "median": statistics.median(latencies),
                    "max": max(latencies),
                } if latencies else None,
                "specialized_questions_per_pattern": statistics.mean(sizes["spec_questions"]),
                "original_questions_per_pattern": statistics.mean(sizes["orig_questions"]),
                "specialized_request_bytes_mean": statistics.mean(sizes["spec_request_bytes"]),
                "original_request_bytes_mean": statistics.mean(sizes["orig_request_bytes"]),
                "original_input_tokens_mean": statistics.mean(sizes["orig_input_tokens"]),
            },
        }
        if rows and len({r["pattern"] for r in rows}) >= 5:
            block["paired_specialized_vs_haiku"] = _paired(rows, "specialized", "haiku")
            block["paired_specialized_vs_jev_original"] = _paired(
                rows, "specialized", "jev_original"
            )
        block["model_echoes"] = dict(
            Counter(json.loads(raw).get("model") for raw in replies.values())
        )
        if split == "eval" and rows:
            feats = {e["uid"]: e["features"] for e in entries}
            block["exploratory_subsets_not_validated"] = {
                f"{name}={value}": {
                    arm: {
                        k: m[k]
                        for k in ("patterns", "micro_f1", "micro_recall", "abstain_coverage",
                                  "abstain_agreement_when_both")
                    }
                    for arm in ("specialized", "haiku")
                    if (m := _arm_metrics(sub, arm))
                }
                for name in ("single_error", "single_candidate", "dependency_linked",
                             "cross_language", "directed")
                for value in (True, False)
                if (sub := [r for r in rows if feats[r["pattern"]][name] is value])
            }
        report[split] = block
    ev = report["eval"]
    if ev.get("arms", {}).get("specialized"):
        s, h = ev["arms"]["specialized"], ev["arms"]["haiku"]
        checks = {
            "valid_response_rate": ev["operations"]["valid_response_rate_after_retry"]
            >= ACCEPTANCE["valid_response_rate_after_retry_min"],
            "abstain_agreement": s["abstain_agreement_when_both"]
            >= ACCEPTANCE["abstain_agreement_min"],
            "error_f1_drop_vs_haiku_pp": round(100 * (h["micro_f1"] - s["micro_f1"]), 2),
            "error_recall_drop_vs_haiku_pp": round(
                100 * (h["micro_recall"] - s["micro_recall"]), 2
            ),
            "coverage_drop_vs_haiku_pp": round(
                100 * (h["abstain_coverage"] - s["abstain_coverage"]), 2
            ),
            "unsupported_correct_vs_reference_error": s["correct_where_ref_error"],
            "cross_language_defects": s["cross_language_defect"]
            + s["cross_language_correct_projection"],
        }
        checks["pass"] = {
            "valid_response_rate": checks["valid_response_rate"],
            "abstain_agreement": checks["abstain_agreement"],
            "error_f1": checks["error_f1_drop_vs_haiku_pp"]
            <= ACCEPTANCE["error_f1_max_drop_vs_haiku_pp"],
            "error_recall": checks["error_recall_drop_vs_haiku_pp"]
            <= ACCEPTANCE["error_recall_max_drop_vs_haiku_pp"],
            "coverage": checks["coverage_drop_vs_haiku_pp"]
            <= ACCEPTANCE["abstain_coverage_max_drop_vs_haiku_pp"],
            "unsupported_correct": checks["unsupported_correct_vs_reference_error"]
            <= ACCEPTANCE["unsupported_correct_vs_reference_error_max_rows"],
            "cross_language": checks["cross_language_defects"]
            <= ACCEPTANCE["cross_language_projection_defects_max"],
        }
        report["acceptance_evaluation"] = checks
    hist_rows = hist.execute(
        "SELECT count(*), avg(input_tokens), sum(cost_nano_usd), "
        "(julianday(max(finished_at)) - julianday(min(created_at))) * 86400 FROM g6_attempts"
    ).fetchone()
    report["historical_jev_original"] = {
        "requests": hist_rows[0],
        "mean_input_tokens": hist_rows[1],
        "spend_usd": hist_rows[2] / 1e9,
        "wall_clock_seconds_first_to_last": hist_rows[3],
        "note": "per-request latency was not recorded in G6.3; wall clock spans the whole "
        "sequential run including pauses",
    }
    all_attempts = [a for sp in ("dev", "eval") for a in _successes(sp)[1]]
    cost_per = statistics.mean(a["cost"] for a in all_attempts if a["cost"])
    lat = statistics.mean(a["latency_ms"] for a in all_attempts if a["latency_ms"])
    remaining = 21_492
    report["production_projection_specialized_jev"] = {
        "basis": "MEASURED mean over the 40 micropilot requests; EXTRAPOLATED to the remaining "
        "erroneous patterns of the dry run; retries assumed 10%",
        "remaining_error_patterns": remaining,
        "measured_cost_usd_per_pattern": cost_per / 1e9,
        "measured_latency_ms_per_request": lat,
        "projected_cost_usd": round(remaining * 1.1 * cost_per / 1e9, 2),
        "projected_sequential_hours": round(remaining * 1.1 * lat / 3.6e6, 2),
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1)[:12000])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    sub.add_parser("models")
    r = sub.add_parser("run")
    r.add_argument("--split", choices=("dev", "eval"), required=True)
    r.add_argument("n", type=int, nargs="?", default=1000)
    sub.add_parser("freeze-eval")
    sub.add_parser("analyze")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.cmd == "select":
        select()
    elif args.cmd == "models":
        models()
    elif args.cmd == "run":
        run(args.split, args.n)
    elif args.cmd == "freeze-eval":
        freeze_eval()
    else:
        analyze()


if __name__ == "__main__":
    main()
