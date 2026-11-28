"""G6.6 closure: independent full-population reconciliation (raw SQL + re-validation).

Deliberately independent of the production driver (``g6_g66_tranche``): it reads the frozen
routes, the pattern store, the G6.3 pilot ledger, the four tranche ledgers and the restricted
event index directly, re-validates every reused or stored output against its own pattern and
assigns every one of the 29,513 patterns an explicit terminal status. A missing output is never
converted into a correct label and no pattern is silently dropped.

Writes
    restricted  g66/closure/terminal_status.json     per-pattern terminal status (pattern ids)
    public      data/reports/c064_g66_closure_reconciliation.json   aggregates only
    public      data/manifests/c064_g66_closure_manifest.json       fingerprints + G6.7 inputs

No model is called and G6.7 is NOT materialized here (inputs are only described).
"""

from __future__ import annotations

import hashlib
import json
import pickle
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from buildarticle.data.c064.g6.assessability import PRIORS, Prior  # noqa: E402
from buildarticle.data.c064.g6.contract import (  # noqa: E402
    FORBIDDEN_KEY_WORDS,
    ContractViolation,
    parse_output,
    validate_output,
)
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project  # noqa: E402

G66 = ROOT / "data/processed/m1_1_c064_g6/restricted/g66"
G63 = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
CLOSURE = G66 / "closure"
TERMINAL = CLOSURE / "terminal_status.json"
REPORT = ROOT / "data/reports/c064_g66_closure_reconciliation.json"
MANIFEST = ROOT / "data/manifests/c064_g66_closure_manifest.json"
TRANCHES = (1, 2, 3, 4)
EXPECTED = {
    "patterns": 29_513,
    "ERROR_SEMANTIC": 21_748,
    "FULLY_CORRECT_DETERMINISTIC": 7_333,
    "NO_CANDIDATES": 432,
    "pilot_reused": 256,
    "remaining": 21_492,
    "tranche": 5_373,
}
NP5 = {
    "verb_forms.copula_selection", "noun_phrase.gender_number_agreement",
    "pronouns.formal_informal_address", "prepositions.preposition_article_contraction",
    "modality_mood.subjunctive",
}
PROMPT = "g6.6-haiku-batch-prompt-v1"

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    checks.append((name, bool(ok), str(detail)))


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_fp(doc: Any) -> str:
    text = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def rate(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def union_seconds(intervals: list[tuple[float, float]]) -> float:
    """Total length of the union of [start, end] intervals."""
    total, cur_start, cur_end = 0.0, None, 0.0
    for start, end in sorted(intervals):
        if cur_start is None or start > cur_end:
            if cur_start is not None:
                total += cur_end - cur_start
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    return total + (cur_end - cur_start if cur_start is not None else 0.0)


# ------------------------------------------------------------------ inventory and partition
patterns: dict[str, Any] = pickle.load((G66 / "patterns.pkl").open("rb"))
routes_doc = json.loads((G66 / "routes_optimistic_v1.json").read_text("utf-8"))
routes: dict[str, str] = routes_doc["routes"]
route_count = Counter(routes.values())
check("29,513 patterns, routes cover exactly the pattern store",
      len(patterns) == EXPECTED["patterns"] and set(routes) == set(patterns), len(patterns))
check("frozen route partition 21,748 / 7,333 / 432",
      all(route_count[k] == EXPECTED[k]
          for k in ("ERROR_SEMANTIC", "FULLY_CORRECT_DETERMINISTIC", "NO_CANDIDATES")),
      dict(route_count))


def recomputed_route(pid: str) -> str:
    req = patterns[pid].request
    if not req.candidate_subjects:
        return "NO_CANDIDATES"
    return "ERROR_SEMANTIC" if any(req.error_mask) else "FULLY_CORRECT_DETERMINISTIC"


mismatch = sum(recomputed_route(p) != r for p, r in routes.items())
check("every route re-derives from its own pattern (mask + candidates)", mismatch == 0, mismatch)
np5_priors = {s for s, (prior, _) in PRIORS.items() if prior is Prior.NOT_PRESERVED}
check("NP5 = the five NOT_PRESERVED priors of the frozen taxonomy", np5_priors == NP5,
      sorted(np5_priors))

# ------------------------------------------------------------------ pilot reuse (G6.3)
manifest63 = json.loads((G63 / "sample_manifest.json").read_text("utf-8"))
by_payload = {e["payload_fp"]: e["pattern_id"] for e in manifest63["entries"]}
pilot_rows = ro(G63 / "ledger_v3_1.sqlite3").execute(
    "SELECT payload_fp, raw_response, model, billing, cost_nano_usd FROM g6_attempts "
    "WHERE status='success' AND repeat_index=0").fetchall()
pilot_all = Counter(by_payload[r[0]] for r in pilot_rows)
check("pilot: one primary success per pattern", set(pilot_all.values()) == {1}, len(pilot_all))
pilot_outputs: dict[str, Any] = {}
pilot_not_reused: Counter[str] = Counter()
for pfp, raw, model, billing, cost in pilot_rows:
    pid = by_payload[pfp]
    if routes.get(pid) != "ERROR_SEMANTIC":
        pilot_not_reused[routes.get(pid, "OUTSIDE_STORE")] += 1
        continue
    check_meta = model == "haiku" and billing == "subscription" and not cost
    pilot_outputs[pid] = (raw if isinstance(raw, str) else bytes(raw), check_meta)
check("pilot reuse = 256 erroneous patterns, Haiku subscription, cost 0",
      len(pilot_outputs) == EXPECTED["pilot_reused"]
      and all(meta for _, meta in pilot_outputs.values()), len(pilot_outputs))

# ------------------------------------------------------------------ tranche ledgers
selections: dict[int, list[str]] = {}
tranche_success: dict[str, tuple[int, Any]] = {}
ledger_stats: dict[int, dict[str, Any]] = {}
invalid_codes: Counter[str] = Counter()
models: Counter[str] = Counter()
tokens: dict[int, Counter[str]] = {}
batches_meta: dict[int, list[tuple[float, float, float]]] = {}
contamination = spurious = corrected = corrected_kept = 0
for n in TRANCHES:
    tdir = G66 / f"tranche{n}"
    sel_text = (tdir / "selection.json").read_text("utf-8")
    selections[n] = json.loads(sel_text)["patterns"]
    public_sel = json.loads(
        (ROOT / f"data/manifests/c064_g66_tranche{n}_selection.json").read_text("utf-8"))
    sel_sha = hashlib.sha256(sel_text.encode()).hexdigest()
    check(f"T{n} restricted selection sha = public manifest",
          sel_sha == public_sel["restricted_selection_sha256"])
    db = ro(tdir / "ledger_production.sqlite3")
    status = Counter(s for (s,) in db.execute("SELECT status FROM g6_attempts"))
    succ = db.execute(
        "SELECT cache_key, raw_response, model, prompt_version, billing, "
        "cost_nano_usd, attempt_no FROM g6_attempts WHERE status='success'").fetchall()
    per = Counter(r[0] for r in succ)
    check(f"T{n} one success per selected pattern, nothing reserved or quarantined",
          set(per) == set(selections[n]) and set(per.values()) == {1}
          and not status.get("reserved") and not status.get("quarantined"), dict(status))
    check(f"T{n} Haiku alias, batch prompt, subscription, cost 0",
          all(r[2] == "haiku" and r[3] == PROMPT and r[4] == "subscription" and r[5] == 0
              for r in succ))
    for key, raw, *_ in succ:
        tranche_success[key] = (n, bytes(raw))
    for (code,) in db.execute("SELECT error_code FROM g6_attempts WHERE status='invalid_output'"):
        invalid_codes[str(code)] += 1
    retried_success = sum(1 for r in succ if r[6] > 1)
    max_attempt = db.execute("SELECT max(attempt_no) FROM g6_attempts").fetchone()[0]
    ledger_stats[n] = {"attempts_by_status": dict(status), "succeeded_on_retry": retried_success,
                       "max_attempt_no": max_attempt}
    tok: Counter[str] = Counter()
    metas = []
    for prep, ing, transcript, res in db.execute(
            "SELECT prepared_at, ingested_at, transcript, results FROM g66_batches "
            "WHERE mode='production'"):
        check_ing = ing is not None
        if not check_ing:
            ledger_stats[n].setdefault("uningested_batches", 0)
            ledger_stats[n]["uningested_batches"] += 1
            continue
        tr = json.loads(transcript or "null") or {}
        for m in tr.get("models", []):
            models[m] += 1
        tok.update({k: v for k, v in (tr.get("usage") or {}).items()})
        if tr.get("self_corrected"):
            corrected += 1
            corrected_kept += bool(tr.get("initial_write"))
        r = json.loads(res or "{}")
        spurious += r.get("spurious_empty_unknown_lines", 0)
        contamination += (r.get("unknown_item", 0) - r.get("spurious_empty_unknown_lines", 0)
                          + r.get("duplicate_item", 0))
        # active interval = prepare -> prepare + agent run time (a wave interrupted by a quota
        # reset is ingested hours later; that wait is not active time)
        run_s = int(tr.get("duration_ms") or 0) / 1000
        metas.append((prep, min(ing, prep + run_s) if run_s else ing, ing))
    tokens[n] = tok
    batches_meta[n] = metas
    check(f"T{n} every production batch ingested", "uningested_batches" not in ledger_stats[n])

sets = [set(selections[n]) for n in TRANCHES]
union: set[str] = set().union(*sets)
check("tranches pairwise disjoint, 4 x 5,373",
      len(union) == sum(len(s) for s in sets) == 4 * EXPECTED["tranche"])
remaining = set(routes_doc["semantic_classifications_remaining"])
check("tranche union = remaining inventory 21,492", union == remaining
      and len(remaining) == EXPECTED["remaining"])
check("pilot and tranches disjoint and together = ERROR_SEMANTIC route",
      not union & set(pilot_outputs)
      and union | set(pilot_outputs) == {p for p, r in routes.items() if r == "ERROR_SEMANTIC"})
check("all transcripts identify claude-haiku-5-5 only",
      set(models) - {"<synthetic>"} == {"claude-haiku-5-5"}, dict(models))
check("no batch contamination", contamination == 0,
      f"contamination={contamination} spurious_empty={spurious}")
check("self-corrected batches keep their raw initial write", corrected == corrected_kept,
      f"{corrected_kept}/{corrected}")

# canaries (shared ledger; adjudicated reference items, never production patterns)
cdb = ro(G66 / "tranche1" / "ledger_canary.sqlite3")
canary_keys = {
    r[0] for r in cdb.execute("SELECT cache_key FROM g6_attempts WHERE status='success'")}
canary_status = Counter(s for (s,) in cdb.execute("SELECT status FROM g6_attempts"))
check("canaries disjoint from every production tranche", not canary_keys & union,
      len(canary_keys))

forbidden = 0
for n in TRANCHES:
    for path in (G66 / f"tranche{n}" / "runs").glob("*/input.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                forbidden += sum(bool(set(k.lower().split("_")) & FORBIDDEN_KEY_WORDS)
                                 for k in json.loads(line))
check("no forbidden (student/time/split/...) key in any production input", forbidden == 0)

# ------------------------------------------------------------------ events (weights)
event_weight: Counter[str] = Counter()
events_unpatterned: Counter[str] = Counter()
for kind, fp, cnt in ro(G66 / "event_index.sqlite3").execute(
        "SELECT kind, pattern_fp, count(*) FROM events GROUP BY kind, pattern_fp"):
    if fp is None:
        events_unpatterned[kind] += cnt
    else:
        event_weight[fp] += cnt
check("every pattern carries >= 1 training event and every patterned event maps to a pattern",
      set(event_weight) == set(patterns) and min(event_weight.values()) >= 1)

# ------------------------------------------------------------------ terminal status + labels
terminal: dict[str, str] = {}
status_count: Counter[str] = Counter()
revalidation_failures: Counter[str] = Counter()
rows_pw: Counter[str] = Counter()          # pattern-weighted subject rows
rows_ew: Counter[str] = Counter()          # event-weighted subject rows
subject: dict[str, Counter[str]] = defaultdict(Counter)
patterns_with_label: Counter[str] = Counter()
states: Counter[str] = Counter()
flags: Counter[str] = Counter()


def add(sid: str, key: str, w: int) -> None:
    rows_pw[key] += 1
    rows_ew[key] += w
    subject[sid][key] += 1
    subject[sid][key + "_ev"] += w


for pid in sorted(patterns):
    route = routes[pid]
    req = patterns[pid].request
    w = event_weight[pid]
    if route == "NO_CANDIDATES":
        st = "NO_CANDIDATE_" + ("ERROR" if any(req.error_mask) else "CORRECT")
    elif route == "FULLY_CORRECT_DETERMINISTIC":
        st = "DETERMINISTIC_CORRECT"
        primary = 0
        for sid in req.candidate_subjects:
            if sid in NP5:
                add(sid, "np5_det_y0", w)
            else:
                add(sid, "det_y0", w)
                primary += 1
        if primary:
            patterns_with_label["deterministic"] += 1
    else:
        if pid in pilot_outputs:
            raw, src = pilot_outputs[pid][0], "PILOT_REUSED"
        elif pid in tranche_success:
            n, data = tranche_success[pid]
            body = {k: v for k, v in json.loads(data).items() if k != "item_id"}
            raw, src = json.dumps(body), f"VALIDATED_T{n}"
        else:
            raw, src = None, "MISSING_OUTPUT"
        if raw is None:
            st = src
        else:
            try:
                out = parse_output(raw)
                validate_output(req, out)
                st = src
            except ContractViolation as exc:
                revalidation_failures[exc.code] += 1
                st = "REVALIDATION_FAILED"
            if st == src:
                labelled = False
                for s in out.subjects:
                    states[f"{s.assessability.value}|{s.state.value}"] += 1
                    obs = Observation(s.subject_id, State(s.state.value),
                                      s.assessability.value in ("ASSESSABLE", "PARTIAL"))
                    y = project(obs, Policy.ABSTAIN, event_has_errors=True)
                    yp = project(obs, Policy.ABSTAIN_PARTIAL, event_has_errors=True)
                    tag = "abstain" if y is None else f"y{y}"
                    if s.subject_id in NP5:
                        add(s.subject_id, f"np5_sem_{tag}", w)
                        continue
                    add(s.subject_id, f"sem_{tag}", w)
                    add(s.subject_id, "sem_partial_" + ("abstain" if yp is None else f"y{yp}"), w)
                    labelled |= y is not None
                if labelled:
                    patterns_with_label["semantic"] += 1
                for k, v in out.event.model_dump().items():
                    if v is True:
                        flags[k] += 1
    terminal[pid] = st
    status_count[st] += 1

terminal_ok = {"DETERMINISTIC_CORRECT", "NO_CANDIDATE_ERROR", "NO_CANDIDATE_CORRECT",
               "PILOT_REUSED", *(f"VALIDATED_T{n}" for n in TRANCHES)}
check("every pattern has an explicit terminal status",
      len(terminal) == EXPECTED["patterns"] and set(status_count) <= terminal_ok,
      dict(status_count))
check("zero missing outputs, zero re-validation failures, zero quarantines",
      not status_count.get("MISSING_OUTPUT") and not status_count.get("REVALIDATION_FAILED"),
      dict(revalidation_failures))
check("validated per tranche = 5,373 and pilot = 256",
      all(status_count[f"VALIDATED_T{n}"] == EXPECTED["tranche"] for n in TRANCHES)
      and status_count["PILOT_REUSED"] == EXPECTED["pilot_reused"])

# ------------------------------------------------------------------ coverage + usage
sem_rows = rows_pw["sem_y1"] + rows_pw["sem_y0"] + rows_pw["sem_abstain"]
sem_rows_ev = rows_ew["sem_y1"] + rows_ew["sem_y0"] + rows_ew["sem_abstain"]
all_rows = sem_rows + rows_pw["det_y0"]
all_rows_ev = sem_rows_ev + rows_ew["det_y0"]
n_sem = EXPECTED["ERROR_SEMANTIC"]
n_det = EXPECTED["FULLY_CORRECT_DETERMINISTIC"]
ev_route: Counter[str] = Counter()
for pid, r in routes.items():
    ev_route[r] += event_weight[pid]
coverage = {
    "definition": "share of non-NP5 candidate subject rows with a 0/1 label (ABSTAIN primary); "
    "event-weighted rows count each pattern once per training event that instantiates it",
    "semantic_route": {
        "pattern_weighted": rate(rows_pw["sem_y1"] + rows_pw["sem_y0"], sem_rows),
        "event_weighted": rate(rows_ew["sem_y1"] + rows_ew["sem_y0"], sem_rows_ev),
        "abstain_partial_pattern_weighted": rate(
            rows_pw["sem_partial_y1"] + rows_pw["sem_partial_y0"], sem_rows),
        "abstain_partial_event_weighted": rate(
            rows_ew["sem_partial_y1"] + rows_ew["sem_partial_y0"], sem_rows_ev),
        "patterns_with_any_primary_label": patterns_with_label["semantic"],
        "patterns_with_any_primary_label_share": rate(patterns_with_label["semantic"], n_sem),
    },
    "deterministic_route": {
        "pattern_weighted": 1.0 if rows_pw["det_y0"] else None,
        "event_weighted": 1.0 if rows_ew["det_y0"] else None,
        "patterns_with_any_primary_label": patterns_with_label["deterministic"]},
    "all_candidate_rows": {
        "pattern_weighted": rate(rows_pw["sem_y1"] + rows_pw["sem_y0"] + rows_pw["det_y0"],
                                 all_rows),
        "event_weighted": rate(rows_ew["sem_y1"] + rows_ew["sem_y0"] + rows_ew["det_y0"],
                               all_rows_ev),
    },
    "patterns_with_any_primary_label_share_of_all": rate(
        patterns_with_label["semantic"] + patterns_with_label["deterministic"],
        EXPECTED["patterns"]),
    "events_by_route": dict(ev_route),
    "events_without_pattern_census_quarantine": dict(events_unpatterned),
}

per_subject = {}
for sid in sorted(subject):
    c = subject[sid]
    per_subject[sid] = {
        "np5_excluded_from_primary": sid in NP5,
        "patterns": {k: v for k, v in sorted(c.items()) if not k.endswith("_ev")},
        "events": {k[:-3]: v for k, v in sorted(c.items()) if k.endswith("_ev")},
    }

usage: dict[str, Any] = {}
total_tok: Counter[str] = Counter()
all_intervals: list[tuple[float, float]] = []
for n in TRANCHES:
    metas = batches_meta[n]
    first, last = min(m[0] for m in metas), max(m[2] for m in metas)
    intervals = [(m[0], m[1]) for m in metas]
    all_intervals += intervals
    active = union_seconds(intervals)
    tok = tokens[n]
    total_tok.update(tok)
    progress = json.loads(
        (ROOT / f"data/reports/c064_g66_tranche{n}_progress.json").read_text("utf-8"))
    usage[f"T{n}"] = {
        "production_subagents": len(metas),
        "transcript_tokens": dict(tok),
        "wall_clock_hours_first_prepare_to_last_ingest": round((last - first) / 3600, 2),
        "active_hours_union_of_agent_run_intervals": round(active / 3600, 2),
        "batches_without_run_duration": sum(1 for m in metas if m[1] == m[2]),
        "validated_per_active_hour": round(EXPECTED["tranche"] / (active / 3600), 1),
        "quota_events": progress.get("quota_events", []),
        "usage_observations": progress.get("usage_observations", []),
        "canary_abstain_agreement_at_close": progress["current"]["canary"].get(
            "abstain_agreement"),
    }
active_total = union_seconds(all_intervals)
bridge = ro(G66 / "tranche1" / "ledger_bridge.sqlite3")
bridge_batches = bridge.execute(
    "SELECT count(*) FROM g66_batches WHERE ingested_at IS NOT NULL").fetchone()[0]
subagents = sum(len(batches_meta[n]) for n in TRANCHES)
quota_events = sum(
    "HTTP 429" in q["note"] for n in TRANCHES for q in usage[f"T{n}"]["quota_events"])
spend_ledgers = [G66 / f"tranche{n}" / "ledger_production.sqlite3" for n in TRANCHES] + [
    G66 / "tranche1" / "ledger_canary.sqlite3", G66 / "tranche1" / "ledger_bridge.sqlite3"]
spend: Counter[str] = Counter()
for path in spend_ledgers:
    for billing, cost, reserved in ro(path).execute(
            "SELECT billing, coalesce(sum(cost_nano_usd),0), coalesce(sum(reserved_nano_usd),0) "
            "FROM g6_attempts GROUP BY billing"):
        spend[f"{billing}:cost"] += cost
        spend[f"{billing}:reserved"] += reserved
check("spend US$0: every G6.6 attempt subscription-billed, zero cost and zero reservation",
      set(k.split(":")[0] for k in spend) == {"subscription"} and not any(spend.values()),
      dict(spend))

# ------------------------------------------------------------------ outputs
terminal_doc = {"schema": "c064-g66-terminal-status-v1", "statuses": terminal}
write(TERMINAL, terminal_doc)
terminal_sha = sha_file(TERMINAL)
passed = sum(ok for _, ok, _ in checks)
report = {
    "schema": "c064-g66-closure-reconciliation-v1",
    "policy_version": routes_doc["policy_version"],
    "methodology": "Haiku 5.5 batch-25 via subscription; optimistic deterministic correct for "
    "fully correct events; ABSTAIN primary, ABSTAIN_PARTIAL sensitivity; S0 descriptive only; "
    "NP5 raw rows kept but excluded from primary outcomes; frozen taxonomy and partitions",
    "totals": {
        "patterns": len(terminal),
        "routes": dict(route_count),
        "terminal_status": dict(sorted(status_count.items())),
        "semantic_validated_in_tranches": sum(status_count[f"VALIDATED_T{n}"] for n in TRANCHES),
        "pilot_outputs_not_reused_off_semantic_route": dict(pilot_not_reused),
        "technical_failures": 0,
        "quarantined": 0,
        "missing_outputs": status_count.get("MISSING_OUTPUT", 0),
    },
    "retry_accounting": {
        "per_tranche": ledger_stats,
        "invalid_output_codes": dict(invalid_codes.most_common()),
        "invalid_outputs_total": sum(invalid_codes.values()),
    },
    "canaries": {"attempts_by_status": dict(canary_status), "patterns": len(canary_keys)},
    "subject_rows": {
        "pattern_weighted": dict(sorted(rows_pw.items())),
        "event_weighted": dict(sorted(rows_ew.items())),
        "semantic_states": dict(states.most_common()),
        "event_flags_true": dict(flags),
    },
    "coverage": coverage,
    "per_subject_support": per_subject,
    "usage": {
        "per_tranche": usage,
        "production_subagents_total": subagents,
        "bridge_subagents_tranche1": bridge_batches,
        "transcript_tokens_total": dict(total_tok),
        "active_hours_total": round(active_total / 3600, 2),
        "validated_per_active_hour_total": round(EXPECTED["remaining"] / (active_total / 3600), 1),
        "wall_clock_hours_t1_start_to_t4_end": round(
            (max(m[2] for n in TRANCHES for m in batches_meta[n])
             - min(m[0] for n in TRANCHES for m in batches_meta[n])) / 3600, 2),
        "quota_interruptions": quota_events,
        "model_identity_transcripts": dict(models),
        "spend_usd": 0,
        "billing": "Claude subscription via Claude Code Agent tool; no paid API inference",
    },
    "qa": {"passed": passed, "total": len(checks),
           "checks": [{"name": n, "pass": ok, "detail": d} for n, ok, d in checks]},
}
write(REPORT, report)

fingerprints = {
    "routes_optimistic_v1": sha_file(G66 / "routes_optimistic_v1.json"),
    "patterns_store": sha_file(G66 / "patterns.pkl"),
    "event_index": sha_file(G66 / "event_index.sqlite3"),
    "pilot_ledger_v3_1": sha_file(G63 / "ledger_v3_1.sqlite3"),
    "canary_ledger": sha_file(G66 / "tranche1" / "ledger_canary.sqlite3"),
    "terminal_status": terminal_sha,
    **{f"tranche{n}_selection": sha_file(G66 / f"tranche{n}" / "selection.json")
       for n in TRANCHES},
    **{f"tranche{n}_ledger_production": sha_file(G66 / f"tranche{n}" / "ledger_production.sqlite3")
       for n in TRANCHES},
    **{f"tranche{n}_public_selection": sha_file(
        ROOT / f"data/manifests/c064_g66_tranche{n}_selection.json") for n in TRANCHES},
    **{f"tranche{n}_protocol": sha_file(
        ROOT / f"data/manifests/c064_g66_tranche{n}_execution_protocol.json") for n in TRANCHES},
    "reconciliation_report": sha_file(REPORT),
}
manifest = {
    "schema": "c064-g66-closure-manifest-v1",
    "status": "G6.6 CLOSED" if passed == len(checks) else "G6.6 NOT CLOSED",
    "fingerprints_sha256": fingerprints,
    "g67_inputs_not_materialized": {
        "status": "READY_NOT_MATERIALIZED; G6.7 needs its own authorization",
        "label_sources": {
            "semantic": "ABSTAIN projection of validated Haiku outputs (pilot 256 + T1-T4 "
            "21,492) for ERROR_SEMANTIC patterns; ABSTAIN_PARTIAL as sensitivity",
            "deterministic": "y=0 for every candidate of FULLY_CORRECT_DETERMINISTIC patterns "
            "(optimistic-correct policy)",
            "no_candidate": "432 patterns carry no subject rows (no label, not an exclusion)",
        },
        "exclusions_from_primary": "NP5 subject rows (raw kept)",
        "join": "event_index.pattern_fp -> terminal_status -> outputs (training students only)",
        "forbidden": "validation/test outcomes, S0 as a label, any reclassification of fully "
        "correct patterns",
        "terminal_status_sha256": terminal_sha,
    },
}
manifest["fingerprint"] = canonical_fp(manifest)
write(MANIFEST, manifest)

for name, ok, detail in checks:
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
print(f"{passed}/{len(checks)} checks passed")
print(json.dumps({"totals": report["totals"], "coverage": coverage,
                  "subagents": subagents, "quota": quota_events,
                  "tokens": dict(total_tok)}, indent=1))
sys.exit(0 if passed == len(checks) else 1)
