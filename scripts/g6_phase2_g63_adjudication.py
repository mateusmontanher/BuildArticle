"""G6.3 blinded two-stage adjudication driver (protocol V3.3; adjudicator Opus via subagent).

    units                         build the unit list (S-CAL, S-RETEST, S-AUD-P, S-AUD-D)
    prepare N [--segment S]       materialize stage1.md / stage2.md for the next N pending units
    ingest UNIT [UNIT ...]        validate stage1.json / stage2.json, record usage and model ids
    status                        progress, escalations, validity, usage

Stage 1 sees only the minimized payload (same evidence as the classifiers) and records its own
judgement plus an escalation flag. Stage 2 (same conversation, via SendMessage) sees the two
classifier outputs as A/B in a seed-randomized order, STRUCTURED FIELDS ONLY (free text is
withheld because Jev's synthetic strings would reveal the provider). No model is called here.
"""

from __future__ import annotations

# ruff: noqa: E501
import argparse
import hashlib
import json
import os
import pickle
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6 import adapters
from buildarticle.data.c064.g6.adapters import _ASSESSABILITY_TEXT, _CONSTRAINTS, _STATE_TEXT
from buildarticle.data.c064.g6.adjudication import ESCALATION_REASONS

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
ADJ = R / "adjudication"
DB = ADJ / "adjudication.sqlite3"
PROTOCOL = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_3_execution.json"
SUBAGENTS = Path.home() / ".claude/projects/C--Users-leand-projects-BuildArticle"
RATINGS = ("SUPPORTED", "UNSUPPORTED_ATTRIBUTION", "UNSUPPORTED_CORRECTNESS",
           "MISSED_SUPPORTED_ATTRIBUTION", "INCORRECT_CROSS_LANGUAGE_PROJECTION",
           "UNRECOGNIZED_AMBIGUITY", "OTHER_UNSUPPORTED")
RATING_TEXT = {
    "SUPPORTED": "the decision (assessability, state, positions) is supported by the evidence",
    "UNSUPPORTED_ATTRIBUTION": "ERROR_SUPPORTED is not supported (wrong subject, position or no linkage to an incorrect token)",
    "UNSUPPORTED_CORRECTNESS": "CORRECT_SUPPORTED is not supported (construction absent, or evidence rests on incorrect tokens)",
    "MISSED_SUPPORTED_ATTRIBUTION": "the evidence supports ERROR_SUPPORTED but the output did not assign it",
    "INCORRECT_CROSS_LANGUAGE_PROJECTION": "a source-language property absent from the English reference was projected onto English tokens (should be NOT_PRESERVED)",
    "UNRECOGNIZED_AMBIGUITY": "a supported state was assigned where the mask cannot decide (should be AMBIGUOUS)",
    "OTHER_UNSUPPORTED": "any other unsupported decision (e.g. wrong assessability with otherwise defensible state)",
}
STAGE_MSG1 = ("Read {d}/stage1.md and follow it exactly. It is your only input. Write your answer (a single JSON object, nothing else) to {d}/stage1.json in a single Write call. Do not open, search or modify any other file and do not run code. Reply with only the output path and the exact model name/ID you are running as.")
STAGE_MSG_BOTH = ("Stage 1: read {d}/stage1.md and follow it exactly; write your answer (a single JSON object) to {d}/stage1.json in a single Write call. Only AFTER stage1.json is written, stage 2: read {d}/stage2.md and follow it exactly; write your answer (a single JSON object) to {d}/stage2.json in a single Write call. Never read stage2.md before writing stage1.json and never modify stage1.json afterwards. Do not open any other file and do not run code. Reply with only the two output paths and the exact model name/ID you are running as.")
STAGE_MSG2 = ("Stage 2: read {d}/stage2.md and follow it exactly. Write your answer (a single JSON object, nothing else) to {d}/stage2.json in a single Write call. Do not open any other file. Reply with only the output path.")
SCHEMA = """
CREATE TABLE IF NOT EXISTS units (unit_id TEXT PRIMARY KEY, segment TEXT, payload_fp TEXT,
  kind TEXT, a_is TEXT, effort TEXT DEFAULT 'low', status TEXT DEFAULT 'pending',
  stage1 TEXT, stage2 TEXT, escalate INTEGER, escalation_reason TEXT, error TEXT,
  model_ids TEXT, cache_creation INTEGER, cache_read INTEGER, input_uncached INTEGER,
  output_tokens INTEGER, low_stage1 TEXT, low_stage2 TEXT, ord TEXT);
"""


def h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _db() -> sqlite3.Connection:
    ADJ.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, isolation_level=None)
    db.executescript(SCHEMA)
    return db


def _outputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Valid primary (repeat 0) Haiku and decoded Jev outputs keyed by payload fp."""
    manifest = json.loads((R / "sample_manifest.json").read_text(encoding="utf-8"))
    requests = pickle.load((R / "requests.pkl").open("rb"))
    haiku: dict[str, Any] = {}
    db = sqlite3.connect(R / "ledger_v3_1.sqlite3")
    for pfp, raw in db.execute("SELECT payload_fp, raw_response FROM g6_attempts WHERE status='success' AND repeat_index=0"):
        haiku[pfp] = json.loads(bytes(raw).decode("utf-8"))
    jdoc = json.loads((ROOT / "data/manifests/c064_g6_phase2_protocol_v3_2_execution.json").read_text(encoding="utf-8"))
    jcfg = jdoc["protocol"]["classifiers"]["jev"]
    jev: dict[str, Any] = {}
    jdb = sqlite3.connect(R / "ledger_v3_2_jev.sqlite3")
    for pfp, raw in jdb.execute("SELECT payload_fp, raw_response FROM g6_attempts WHERE status='success' AND repeat_index=0"):
        payload = json.loads((R / "payloads" / f"{pfp}.json").read_text(encoding="utf-8"))
        body = adapters.jev_request(payload, salt=jcfg["option_order_salt"], model=jcfg["request_model"])
        out = adapters.decode_jev(bytes(raw), body, request=requests[pfp],
                                  ambiguity_floor=float(jcfg["ambiguity_floor"]),
                                  accepted_reply_models=frozenset(jcfg["accepted_reply_models"]))
        jev[pfp] = json.loads(out.model_dump_json())
    return manifest, haiku, jev


def units() -> None:
    manifest, haiku, jev = _outputs()
    seed = manifest["seed"]
    db = _db()
    both = [e for e in manifest["entries"] if e["payload_fp"] in haiku and e["payload_fp"] in jev]
    prob = [e for e in both if any(s["selection"] == "probability" for s in e["selections"])]
    rows: list[tuple[str, str, dict[str, Any]]] = []
    cal: list[dict[str, Any]] = []
    for kind, n in (("error", 15), ("correct", 5)):
        pool = sorted((e for e in prob if e["split"] == "development" and e["kind"] == kind),
                      key=lambda e: h(seed, "adj-cal", e["pattern_id"]))
        cal += pool[:n]
    rows += [("S-CAL", f"C{i:02d}", e) for i, e in enumerate(cal, 1)]
    rows += [("S-RETEST", f"R{i:02d}", e) for i, e in enumerate(cal[:5], 1)]
    aud = sorted((e for e in prob if e["split"] == "audit"), key=lambda e: h(seed, "adj-order", e["pattern_id"]))
    rows += [("S-AUD-P", f"P{i:03d}", e) for i, e in enumerate(aud, 1)]
    directed = sorted((e for e in both if e["split"] == "audit" and all(s["selection"] == "directed" for s in e["selections"])),
                      key=lambda e: h(seed, "adj-order", e["pattern_id"]))
    rows += [("S-AUD-D", f"D{i:03d}", e) for i, e in enumerate(directed, 1)]
    for seg, uid, e in rows:
        a_is = "haiku" if int(h(seed, "adj-ab", uid)[0], 16) % 2 == 0 else "jev"
        db.execute("INSERT OR IGNORE INTO units (unit_id, segment, payload_fp, kind, a_is, ord) VALUES (?,?,?,?,?,?)",
                   (uid, seg, e["payload_fp"], e["kind"], a_is, uid))
    counts = dict(db.execute("SELECT segment, count(*) FROM units GROUP BY segment").fetchall())
    print(json.dumps(counts))


def _structured(out: dict[str, Any]) -> dict[str, Any]:
    return {"subjects": [{k: s[k] for k in ("subject_id", "assessability", "state", "evidence_kind",
                                             "direct_positions", "relational_positions")} for s in out["subjects"]],
            "event": {k: out["event"][k] for k in ("error_outside_taxonomy", "unattributable_error",
                                                   "insufficient_evidence", "possible_annotation_defect")}}


def _stage1(payload: dict[str, Any]) -> str:
    assess = "\n".join(f"- {k.value}: {v}" for k, v in _ASSESSABILITY_TEXT.items())
    states = "\n".join(f"- {k.value}: {v}" for k, v in _STATE_TEXT.items())
    cons = "\n".join(f"{i}. {c}" for i, c in enumerate(_CONSTRAINTS, 1))
    reasons = ", ".join(ESCALATION_REASONS)
    return f"""# Independent adjudication, stage 1 (blind)
You are an independent expert adjudicator (Spanish->English learner translation). Judge the
evidence yourself; no classifier output is shown at this stage.

For EVERY candidate subject give its assessability in the English reference, the raw state the
observed error mask supports, and the evidence token positions (`i` of reference_tokens).

## Assessability
{assess}

## States
{states}

## Constraints
{cons}

## Escalation
Set "escalate": true ONLY if a substantive ambiguity prevents a confident judgement, with exactly one
reason from: {reasons}. Otherwise false and null.

## Payload
```json
{json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)}
```

## Output (single JSON object, concise)
{{"schema":"g6-adjudication-stage1-v1","subjects":[{{"subject_id":"...","assessability":"ASSESSABLE|PARTIAL|NOT_PRESERVED|INSUFFICIENT_EVIDENCE","state":"ERROR_SUPPORTED|CORRECT_SUPPORTED|AMBIGUOUS|UNOBSERVED","positions":[0]}}],"escalate":false,"escalation_reason":null,"note":"<=200 chars"}}
Include every candidate subject exactly once (empty list if there are none).
"""


def _stage2(a: dict[str, Any], b: dict[str, Any]) -> str:
    ratings = "\n".join(f"- {k}: {v}" for k, v in RATING_TEXT.items())
    return f"""# Independent adjudication, stage 2
Two anonymous outputs (A and B) judged the same payload you analysed in stage 1. Only their
structured decisions are shown. Rate EACH subject decision of A and of B against the evidence
(you may use your stage-1 analysis; you may also revise it if an output shows you missed something).

## Ratings (exactly one per subject per output)
{ratings}

## Output A
```json
{json.dumps(_structured(a), ensure_ascii=False)}
```

## Output B
```json
{json.dumps(_structured(b), ensure_ascii=False)}
```

## Output (single JSON object, concise)
{{"schema":"g6-adjudication-stage2-v1","A":[{{"subject_id":"...","rating":"SUPPORTED"}}],"B":[{{"subject_id":"...","rating":"SUPPORTED"}}],"note":"<=200 chars"}}
"""


def prepare(n: int, segment: str | None) -> None:
    _, haiku, jev = _outputs()
    db = _db()
    q = "SELECT unit_id, payload_fp, a_is, effort FROM units WHERE status IN ('pending','needs_medium')"
    args: list[Any] = []
    if segment:
        q += " AND segment = ?"
        args.append(segment)
    rows = db.execute(q + " ORDER BY segment='S-CAL' DESC, segment='S-RETEST' DESC, ord LIMIT ?", (*args, n)).fetchall()
    out = []
    for uid, pfp, a_is, effort in rows:
        d = ADJ / "runs" / f"{uid}-{effort}"
        d.mkdir(parents=True, exist_ok=True)
        payload = json.loads((R / "payloads" / f"{pfp}.json").read_text(encoding="utf-8"))
        if not payload["candidate_subjects"] and not uid.startswith(("C", "R")):
            db.execute("UPDATE units SET status='no_subjects' WHERE unit_id=?", (uid,))
            continue
        a, b = (haiku[pfp], jev[pfp]) if a_is == "haiku" else (jev[pfp], haiku[pfp])
        (d / "stage1.md").write_text(_stage1(payload), encoding="utf-8")
        (d / "stage2.md").write_text(_stage2(a, b), encoding="utf-8")
        out.append({"unit": uid, "effort": effort})
    print(json.dumps({"units": out, "both": STAGE_MSG_BOTH.format(d=(ADJ / "runs").as_posix() + "/<UNIT>-<effort>"), "stage1": STAGE_MSG1.format(d=(ADJ / "runs").as_posix() + "/<UNIT>-<effort>"),
                      "stage2": STAGE_MSG2.format(d=(ADJ / "runs").as_posix() + "/<UNIT>-<effort>")}))


def _check1(obj: Any, subjects: list[str]) -> str | None:
    if not isinstance(obj, dict) or obj.get("schema") != "g6-adjudication-stage1-v1":
        return "stage1_schema"
    got = [s.get("subject_id") for s in obj.get("subjects", [])]
    if sorted(got) != sorted(subjects):
        return "stage1_subjects"
    for s in obj["subjects"]:
        if s.get("assessability") not in ("ASSESSABLE", "PARTIAL", "NOT_PRESERVED", "INSUFFICIENT_EVIDENCE") or \
           s.get("state") not in ("ERROR_SUPPORTED", "CORRECT_SUPPORTED", "AMBIGUOUS", "UNOBSERVED"):
            return "stage1_enum"
    if obj.get("escalate") and obj.get("escalation_reason") not in ESCALATION_REASONS:
        return "stage1_escalation_reason"
    return None


def _check2(obj: Any, subjects: list[str]) -> str | None:
    if not isinstance(obj, dict) or obj.get("schema") != "g6-adjudication-stage2-v1":
        return "stage2_schema"
    for side in ("A", "B"):
        got = [s.get("subject_id") for s in obj.get(side, [])]
        if sorted(got) != sorted(subjects) or any(s.get("rating") not in RATINGS for s in obj[side]):
            return f"stage2_{side}"
    return None


def _usage(d: Path) -> dict[str, Any]:
    needle = d.as_posix()
    for path in sorted(SUBAGENTS.glob("*/subagents/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:600]:
        text = path.read_text(encoding="utf-8", errors="replace")
        if needle not in text[:4000]:
            continue
        models, u, seen = set(), {"cc": 0, "cr": 0, "in": 0, "out": 0}, set()
        order: list[str] = []
        tools_seen: set[Any] = set()
        for line in text.splitlines():
            try:
                o = json.loads(line)
            except json.JSONDecodeError:
                continue
            m = o.get("message") or {}
            if o.get("type") != "assistant":
                continue
            for blk in m.get("content") or []:
                if isinstance(blk, dict) and blk.get("type") == "tool_use" and blk.get("id") not in tools_seen:
                    tools_seen.add(blk.get("id"))
                    fp = str((blk.get("input") or {}).get("file_path", "")).replace("\\", "/")
                    order.append(f"{blk.get('name')}:{fp.rsplit('/', 1)[-1]}")
            if str(m.get("id")) in seen:
                continue
            seen.add(str(m.get("id")))
            if m.get("model") and m["model"] != "<synthetic>":
                models.add(m["model"])
            us = m.get("usage") or {}
            u["cc"] += int(us.get("cache_creation_input_tokens") or 0)
            u["cr"] += int(us.get("cache_read_input_tokens") or 0)
            u["in"] += int(us.get("input_tokens") or 0)
            u["out"] += int(us.get("output_tokens") or 0)
        return {"models": sorted(models), "order": order, **u}
    return {"models": [], "order": [], "cc": None, "cr": None, "in": None, "out": None}


def ingest(uids: list[str]) -> None:
    db = _db()
    requests = pickle.load((R / "requests.pkl").open("rb"))
    res: dict[str, int] = {}
    for uid in uids:
        row = db.execute("SELECT payload_fp, effort FROM units WHERE unit_id=?", (uid,)).fetchone()
        pfp, effort = row
        d = ADJ / "runs" / f"{uid}-{effort}"
        subjects = list(requests[pfp].candidate_subjects)
        status, err, s1t, s2t, esc, reason = "invalid", None, None, None, None, None
        try:
            s1t = (d / "stage1.json").read_text(encoding="utf-8")
            s1 = json.loads(s1t)
            err = _check1(s1, subjects)
            esc, reason = int(bool(s1.get("escalate"))), s1.get("escalation_reason")
            if err is None:
                s2t = (d / "stage2.json").read_text(encoding="utf-8")
                err = _check2(json.loads(s2t), subjects)
        except (OSError, json.JSONDecodeError) as e:
            err = type(e).__name__
        u = _usage(d)
        o = u["order"]
        if "Read:stage2.md" in o:
            r2 = o.index("Read:stage2.md")
            w1 = [i for i, x in enumerate(o) if x.endswith(":stage1.json") and not x.startswith("Read")]
            if not w1 or min(w1) > r2 or max(w1) > r2:
                err = "stage_order_violation"
        if u["models"] and any(not m.startswith("claude-opus") for m in u["models"]):
            err = "identity_mismatch:" + ",".join(u["models"])
        if err is None:
            status = "needs_medium" if esc and effort == "low" else "done"
        if status == "needs_medium":
            db.execute("UPDATE units SET low_stage1=?, low_stage2=?, effort='medium', status='needs_medium', escalate=1, escalation_reason=? WHERE unit_id=?",
                       (s1t, s2t, reason, uid))
        else:
            db.execute("""UPDATE units SET status=?, stage1=?, stage2=?, escalate=?, escalation_reason=?, error=?,
                          model_ids=?, cache_creation=?, cache_read=?, input_uncached=?, output_tokens=? WHERE unit_id=?""",
                       (status, s1t, s2t, esc, reason, err, ",".join(u["models"]), u["cc"], u["cr"], u["in"], u["out"], uid))
        res[status if err is None else f"invalid:{err}"] = res.get(status if err is None else f"invalid:{err}", 0) + 1
    print(json.dumps(res))


def status() -> None:
    db = _db()
    print(json.dumps({
        "by_segment_status": [list(r) for r in db.execute("SELECT segment, status, count(*) FROM units GROUP BY 1,2")],
        "escalated": db.execute("SELECT count(*) FROM units WHERE escalate=1").fetchone()[0],
        "usage": db.execute("SELECT count(*), avg(cache_creation), avg(cache_read), avg(output_tokens), group_concat(DISTINCT model_ids) FROM units WHERE status='done'").fetchone(),
    }))


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("units")
    pr = sub.add_parser("prepare")
    pr.add_argument("n", type=int)
    pr.add_argument("--segment")
    ig = sub.add_parser("ingest")
    ig.add_argument("units", nargs="+")
    sub.add_parser("status")
    a = p.parse_args()
    os.chdir(ROOT)
    if a.cmd == "units":
        units()
    elif a.cmd == "prepare":
        prepare(a.n, a.segment)
    elif a.cmd == "ingest":
        ingest(a.units)
    else:
        status()


if __name__ == "__main__":
    main()
