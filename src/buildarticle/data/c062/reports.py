# ruff: noqa: E501
"""Review files and narrative reports generated from the stored data (every number is computed)."""

import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from typing import Any

from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c06.cli import ROOT
from buildarticle.data.c062 import artifacts as AR
from buildarticle.data.c062 import master as M
from buildarticle.data.c062 import strategies as S

CASES = ROOT / "configs/c062/diagnostic_cases_v1.json"
ADJ = ROOT / "configs/c062/ai_adjudications_v1.json"
SRC = AR.BUNDLE_SRC


def pct(a: int | float, b: int | float) -> str:
    return f"{100 * a / b:.1f}%" if b else "n/a"


def md_table(header: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def sh(t: str) -> str:
    return t.split(".", 1)[1] if "." in t else t


# ------------------------------------------------------------------------------ review files


def blind_files(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Random stratified sample (15 per direction) chosen WITHOUT any prediction; no model output inside."""
    chosen = []
    for d in sorted({r["direction"] for r in rows}):
        pool = sorted(
            (r for r in rows if r["direction"] == d),
            key=lambda r: hashlib.sha256(f"c062-blind-v1|{r['content_key']}".encode()).hexdigest(),
        )
        chosen += pool[:15]
    chosen.sort(
        key=lambda r: hashlib.sha256(f"c062-blind-alias-v1|{r['content_key']}".encode()).hexdigest()
    )
    blind, key = [], []
    for i, r in enumerate(chosen, 1):
        alias = f"b062-{i:03d}"
        blind.append(
            {
                "blind_review_id": alias,
                "source_language": r["source_language"],
                "target_language": r["target_language"],
                "exercise_type": r["exercise_type"],
                "prompt": r["prompt"],
                "target_reference": r["target_reference"],
                "human_subject_ids": "",
                "human_uncertainty_or_abstention": "",
                "reviewer_comments": "",
            }
        )
        key.append(
            {"blind_review_id": alias, "item_id": r["item_id"], "content_key": r["content_key"]}
        )
    return {"blind": blind, "key": key}


def preserved_blind_lists() -> dict[str, bytes]:
    """Existing blind-review lists, byte-for-byte (their human fields stay empty)."""
    out = {
        "m1_1_c051_blind_human_review.csv": (
            ROOT / "data/reports/m1_1_c051_blind_human_review.csv"
        ).read_bytes()
    }
    for tag in ("c052", "c053", "c06"):
        z = zipfile.ZipFile(ROOT / f"data/reports/m1_1_{tag}_REVIEW_BUNDLE.zip")
        for n in z.namelist():
            if "blind_human_review" in n:
                out[f"{tag}_blind_human_review.csv"] = z.read(n)
    return out


def load_adjudications() -> list[dict[str, Any]]:
    return list(json.loads(ADJ.read_text(encoding="utf-8"))["verdicts"])


def adjudication_tables(rows: list[dict[str, Any]], obs: list[S.Obs]) -> dict[str, Any]:
    by_item = {r["item_id"]: (r, o) for r, o in zip(rows, obs, strict=True)}
    enriched: list[dict[str, Any]] = []
    tier_counts: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for a in load_adjudications():
        r, o = by_item[a["item_id"]]
        tier = (
            S.tier_of(o, a["subject_id"])
            if a["subject_id"] in (o.h1.positives | o.h2.positives | o.jev.positives)
            else "not_proposed_by_any_source (added by adjudicator)"
        )
        enriched.append({**a, "content_key": r["content_key"], "s4_tier": tier})
        tier_counts[tier][a["verdict"]] += 1
    return {"rows": enriched, "by_tier": {k: dict(v) for k, v in sorted(tier_counts.items())}}


# ---------------------------------------------------------------------------- diagnostic cases


def render_cases(
    rows: list[dict[str, Any]], outs: dict[str, list[dict[str, Any]]], adj: list[dict[str, Any]]
) -> tuple[str, int]:
    tax = c052cmd.load_catalogues(ROOT / "data")[0]
    nodes = {s.subject_id: s for s in tax.subdomains}
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    by_item = {r["item_id"]: r for r in rows}
    idx = {r["item_id"]: i for i, r in enumerate(rows)}
    verdicts: defaultdict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for a in adj:
        verdicts[a["item_id"]][a["subject_id"]] = a
    lines = [
        "# C0.6.2 diagnostic cases (all data real; interpretation = AI adjudication, NOT human gold)\n",
        "Status: `AI_ADJUDICATED_NOT_HUMAN_GOLD`. Items were selected for explanatory value, not at random; the adjudicator is a "
        "Claude-family model and the Haiku worker is Claude-family, so agreement with Haiku would be circular. The verdicts apply the frozen "
        "taxonomy rules to the target reference and ignore which model proposed a tag. They were not used to tune any strategy.\n",
    ]
    for n, c in enumerate(cases, 1):
        r = by_item[c["item_id"]]
        i = idx[c["item_id"]]
        rec = {sid: outs[sid][i] for sid in outs}
        h1, h2 = r["haiku_pass1"]["all_tags"], r["haiku_pass2"]["all_tags"]
        subs = sorted(
            {t["subject_id"] for t in h1} | {t["subject_id"] for t in h2} | set(r["jev_v3_tags"])
        )
        ev = r["jev_v3_evidence"]
        lines.append(f"## Case {n} — {r['item_id']}  ·  {', '.join(c['labels'])}\n")
        lines.append(f"- Item ID / content key alias: {r['item_id']} / {r['content_key'][:12]}…")
        lines.append(f"- Dataset: {r['dataset']}")
        lines.append(
            f"- Actual source → target language: {r['source_language']} → {r['target_language']}"
        )
        lines.append(f"- Exercise modality: {r['exercise_type']}")
        lines.append(f"- Original prompt: {r['prompt']}")
        lines.append(f"- Target reference: {r['target_reference']}\n")

        def fmt(tags: list[dict[str, Any]], status: str) -> str:
            if not tags:
                return f"[{status}] (no tags)"
            return f"[{status}] " + "; ".join(
                f"`{t['subject_id']}` («{t['evidence_text']}», role={t['evidence_role']}, {t['evidence_strength']})"
                for t in tags
            )

        lines.append(f"- Haiku pass 1: {fmt(h1, r['haiku_pass1_status'])}")
        lines.append(f"- Haiku pass 2: {fmt(h2, r['haiku_pass2_status'])}")
        sub_noul = ev.get("sub_noul", {})
        lines.append(
            f"- Jev V3: [{r['jev_v3_status']}] "
            + (
                ", ".join(f"`{t}` (Noul {sub_noul.get(t)})" for t in r["jev_v3_tags"])
                or "(no tags)"
            )
            + f"; reason={ev.get('reason')}; affirmed domains={ev.get('affirmed_domains')}"
        )
        lines.append("")
        lines.append("Subject-level support (H1 / H2 / Jev state / S4 tier / AI verdict):\n")
        trows = []
        obs = M.to_obs(r)
        for s in subs:
            st = r["jev_subject_states"][s]
            v = verdicts[c["item_id"]].get(s)
            trows.append(
                [
                    f"`{s}`",
                    "✓" if any(t["subject_id"] == s for t in h1) else "·",
                    "✓" if any(t["subject_id"] == s for t in h2) else "·",
                    f"{st['state']} ({st['level']}, {st['noul']})",
                    S.tier_of(obs, s),
                    v["verdict"] if v else "not adjudicated",
                ]
            )
        lines.append(
            md_table(
                ["subject", "H1", "H2", "Jev state (level, Noul)", "S4 tier", "AI verdict"], trows
            )
        )
        lines.append("Relevant taxonomy definitions:\n")
        for s in subs:
            nd = nodes[s]
            lines.append(
                f"- `{s}`: {nd.definition} Inclusion: {' '.join(nd.inclusion_rules)} Exclusion: {' '.join(nd.exclusion_rules)}"
            )
        h1s, h2s, js = set(r["haiku_pass1_tags"]), set(r["haiku_pass2_tags"]), set(r["jev_v3_tags"])
        lines.append(
            f"\n- Agreement / disagreement: H1∩H2 = {sorted(sh(t) for t in h1s & h2s) or '∅'}; Haiku-union∩Jev = {sorted(sh(t) for t in (h1s | h2s) & js) or '∅'}; "
            f"Jev-only = {sorted(sh(t) for t in js - (h1s | h2s)) or '∅'}; Haiku-only = {sorted(sh(t) for t in (h1s | h2s) - js) or '∅'}."
        )
        lines.append(
            f"- S1 intersection result: {rec['S1']['final_tags']} ({rec['S1']['review_status']})"
        )
        s3 = rec["S3"]
        lines.append(
            f"- S3 frequency result (≥2 of 3): {s3['final_tags']}; single-support: {s3['provisional_tags'] + s3['disputed_tags']}; ranking: "
            + ", ".join(
                f"{sh(x['subject_id'])}={x['positive_count']}"
                for x in s3["aggregation_trace"]["ranking"]
            )
        )
        s4 = rec["S4"]
        lines.append(
            f"- S4 balanced-consensus result: final={s4['final_tags']}; provisional={s4['provisional_tags']}; disputed={s4['disputed_tags']}; unresolved={s4['unresolved_tags']} ({s4['review_status']})"
        )
        lines.append(
            f"- S5 fallback result: S5a={rec['S5a']['final_tags']} ({rec['S5a']['review_status']}); S5b={rec['S5b']['final_tags']}"
        )
        lines.append(
            f"- S6 selective routing: {rec['S6']['final_tags']} ({rec['S6']['review_status']}); routed={r['routing_selected_for_review']}; risk={r['routing_risk_level']}"
        )
        comp = rec["S7"]["aggregation_trace"]["compatibility_review"]
        lines.append(
            f"- S7 compatibility flags: suspicious={[x['pair'] + [x['relation']] for x in comp['suspicious_pairs']]}; explainable disagreements={comp['disagreements_explainable_by_overlap']}"
        )
        lines.append(f"\n**Sonnet diagnostic interpretation:** {c['interpretation']}\n")
        lines.append(f"**Remaining uncertainty:** {c['uncertainty']}\n")
        lines.append(f"**Question for ChatGPT:** {c['question']}\n")
    return "\n".join(lines) + "\n", len(cases)


# ----------------------------------------------------------------------------- analysis text


def subject_tier_table(
    outs: dict[str, list[dict[str, Any]]], min_total: int = 4
) -> tuple[str, dict[str, Counter[str]]]:
    per: dict[str, Counter[str]] = defaultdict(Counter)
    for rec in outs["S4"]:
        for t, info in rec["evidence_provenance"].items():
            per[t][info["tier"]] += 1
    head = [
        "subject",
        "N proposed",
        "T1 H1+H2+Jev",
        "T2 Jev+1 pass",
        "T3u H-stable, Jev unassessed",
        "T3n H-stable, Jev rejected",
        "T4u 1 pass, Jev unassessed",
        "T4n 1 pass, Jev rejected",
        "T5 Jev only",
    ]
    body = []
    for t, c in sorted(per.items(), key=lambda kv: -sum(kv[1].values())):
        if sum(c.values()) >= min_total:
            body.append(
                [
                    f"`{t}`",
                    sum(c.values()),
                    c["T1_corroborated_stable"],
                    c["T2_cross_model_partial"],
                    c["T3u_haiku_stable_jev_unassessed"],
                    c["T3n_haiku_stable_jev_rejected"],
                    c["T4u_single_haiku_jev_unassessed"],
                    c["T4n_single_haiku_jev_rejected"],
                    c["T5_jev_only"],
                ]
            )
    return md_table(head, body), per


def s7_stats(rows: list[dict[str, Any]], outs: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    flagged = sum("compat_flagged" in r["review_status"] for r in outs["S7"])
    susp: Counter[tuple[str, str, str]] = Counter()
    expl: Counter[tuple[str, str, str]] = Counter()
    cons = 0
    total_cross = 0
    for r, rec in zip(rows, outs["S7"], strict=True):
        c = rec["aggregation_trace"]["compatibility_review"]
        for x in c["suspicious_pairs"]:
            susp[(x["pair"][0], x["pair"][1], x["relation"])] += 1
        for x in c["disagreements_explainable_by_overlap"]:
            expl[(x["haiku_only"], x["jev_only"], x["relation"])] += 1
        cons += len(c["consistent_overlap_pairs"])
        hu = set(r["haiku_pass1_tags"]) | set(r["haiku_pass2_tags"])
        jp = set(r["jev_v3_tags"])
        total_cross += len(hu - jp) * len(jp - hu)
    return {
        "items_flagged": flagged,
        "suspicious": susp,
        "explained": expl,
        "consistent_pairs": cons,
        "cross_pairs_total": total_cross,
    }
