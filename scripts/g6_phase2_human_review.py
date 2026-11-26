# ruff: noqa: E501  (embedded HTML/JS page template)
"""Prepare the blinded 60-pattern human-review interface (G6.3 reference subset).

Selection (reproducible, second phase of the frozen audit probability sample): within each
kind, audit probability patterns are ranked by SHA-256(seed | human-review | kind | pattern id)
and the first 40 error / 20 correct are taken. Second-phase inclusion probability = n/N within
the kind (N = audit probability patterns of that kind), multiplied by the first-phase n/N of the
pattern's stratum (kept in the restricted selection file).

Outputs (RESTRICTED, untracked): restricted/g63/human_review/{selection.json, review.html}.
Public aggregate: data/reports/c064_g6_phase2_human_review_design.json (no identifiers).
The reviewer sees only the minimized payload (the same evidence the classifiers saw), never a
classifier or adjudicator output. Nothing here produces or simulates a review: results exist only
when the researcher saves them from the page.
"""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6.adapters import _ASSESSABILITY_TEXT, _STATE_TEXT

ROOT = Path(__file__).resolve().parents[1]
RESTRICTED = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
OUT_DIR = RESTRICTED / "human_review"
PUBLIC = ROOT / "data/reports/c064_g6_phase2_human_review_design.json"
SIZES = {"error": 40, "correct": 20}
VERSION = "g6.3-human-review-v1"

CRITERIA = [
    "Judge each candidate subject from the payload only: the Spanish source prompt, the English "
    "reference tokens (with POS/morph/dependency), the binary error mask and the frozen "
    "definition. The learner's actual answer is NOT available; never reconstruct it.",
    "Assessability: ASSESSABLE if the subject's construction is verifiably present in the "
    "English reference; PARTIAL if present but the correspondence is lossy/ambiguous; "
    "NOT_PRESERVED if the source property has no English counterpart (e.g. tu/usted -> you); "
    "INSUFFICIENT_EVIDENCE if the correspondence cannot be established.",
    "State: ERROR_SUPPORTED only when an incorrect token (mask 1) realises the construction "
    "(direct) or sits in its dependency neighbourhood (relational); CORRECT_SUPPORTED only when "
    "the realising tokens are all mask 0; AMBIGUOUS when present but the mask cannot decide; "
    "UNOBSERVED when not realised or not assessable.",
    "A correct token does not prove mastery; an incorrect token marks divergence from the "
    "reference, not the cause. Prefer AMBIGUOUS/UNOBSERVED over a forced attribution.",
    "Positions: list the token indices (i) used as evidence. Confidence: high / medium / low.",
    "Event flags: mark if an incorrect token is outside every candidate subject or cannot be "
    "attributed; note suspected annotation defects (missing or wrong candidate subject).",
]


def rank(seed: str, kind: str, pid: str) -> str:
    return hashlib.sha256(f"{seed}|human-review|{kind}|{pid}".encode()).hexdigest()


def select(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    seed = manifest["seed"]
    chosen: list[dict[str, Any]] = []
    for kind, n in SIZES.items():
        pool = [e for e in manifest["entries"] if e["split"] == "audit" and e["kind"] == kind
                and any(s["selection"] == "probability" for s in e["selections"])]
        pool.sort(key=lambda e: rank(seed, kind, e["pattern_id"]))
        for e in pool[:n]:
            first = next(s for s in e["selections"] if s["selection"] == "probability")
            chosen.append({"review_id": f"HR{len(chosen) + 1:02d}", "kind": kind,
                           "pattern_id": e["pattern_id"], "payload_fp": e["payload_fp"],
                           "stratum": first["stratum"],
                           "phase1_inclusion": [first["n"], first["N"]],
                           "phase2_inclusion": [n, len(pool)]})
    return chosen


def render(items: list[dict[str, Any]], payloads: dict[str, Any]) -> str:
    data = [{"review_id": it["review_id"], "payload": payloads[it["payload_fp"]]} for it in items]
    states = "".join(f"<li><b>{k.value}</b>: {html.escape(v)}</li>" for k, v in _STATE_TEXT.items())
    assess = "".join(f"<li><b>{k.value}</b>: {html.escape(v)}</li>"
                     for k, v in _ASSESSABILITY_TEXT.items())
    criteria = "".join(f"<li>{html.escape(c)}</li>" for c in CRITERIA)
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisão humana G6.3</title>
<style>
:root{{--bg:#fbfbf9;--fg:#1d1d1b;--mut:#6b6b66;--line:#ddddd6;--err:#b3261e;--ok:#1b6e3a;--card:#fff}}
@media (prefers-color-scheme: dark){{:root{{--bg:#181816;--fg:#ececea;--mut:#a3a39c;
--line:#33332f;--err:#f2938c;--ok:#7fd19b;--card:#21211f}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif;margin:0;
padding:16px;max-width:1100px;margin-inline:auto}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;
margin:12px 0}}
.tok{{display:inline-block;border:1px solid var(--line);border-radius:4px;padding:2px 6px;
margin:2px;font-family:ui-monospace,monospace;font-size:13px}}
.tok.e{{border-color:var(--err);color:var(--err);font-weight:600}}
.tok small{{color:var(--mut)}}
table{{border-collapse:collapse;width:100%}} td,th{{border-top:1px solid var(--line);
padding:6px;vertical-align:top;text-align:left}}
select,input,textarea{{font:inherit;max-width:100%}} .mut{{color:var(--mut)}}
nav button{{font:inherit;margin-right:6px}}
</style></head><body>
<h1>Revisão humana cega — G6.3 ({VERSION})</h1>
<p class="mut">60 padrões (40 com erro, 20 corretos) da amostra probabilística de auditoria.
Você vê apenas a evidência enviada aos classificadores; nenhuma saída de modelo é mostrada.
Rascunho salvo neste navegador; use <b>Exportar JSON</b> e salve o arquivo em
<code>restricted/g63/human_review/</code>.</p>
<details class="card"><summary><b>Critérios de avaliação</b></summary><ol>{criteria}</ol>
<p><b>Avaliabilidade</b></p><ul>{assess}</ul><p><b>Estados</b></p><ul>{states}</ul></details>
<nav><button id="prev">◀</button><button id="next">▶</button>
<span id="pos"></span> · <button id="export">Exportar JSON</button>
<span id="done" class="mut"></span></nav>
<div id="item"></div>
<script id="data" type="application/json">{blob}</script>
<script>
const DATA=JSON.parse(document.getElementById('data').textContent);
const KEY='g63-human-review-v1';let st={{}};try{{st=JSON.parse(localStorage.getItem(KEY)||'{{}}')}}catch(e){{}}
let i=0;const A=['','ASSESSABLE','PARTIAL','NOT_PRESERVED','INSUFFICIENT_EVIDENCE'];
const S=['','ERROR_SUPPORTED','CORRECT_SUPPORTED','AMBIGUOUS','UNOBSERVED'];
const C=['','high','medium','low'];
function save(){{try{{localStorage.setItem(KEY,JSON.stringify(st))}}catch(e){{}}count()}}
function count(){{const n=DATA.filter(d=>st[d.review_id]&&st[d.review_id].complete).length;
document.getElementById('done').textContent=n+'/'+DATA.length+' completos'}}
function opt(a,v){{return a.map(x=>`<option${{x===v?' selected':''}}>${{x}}</option>`).join('')}}
function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]))}}
function show(){{const d=DATA[i],p=d.payload,r=st[d.review_id]||(st[d.review_id]={{subjects:{{}},event:{{}}}});
document.getElementById('pos').textContent=(i+1)+'/'+DATA.length+' · '+d.review_id;
const toks=(p.reference_tokens||[]).map(t=>`<span class="tok${{p.error_mask[t.i]?' e':''}}">${{t.i}}:${{esc(t.form)}} <small>${{esc(t.pos)}} ${{esc(t.rel)}}→${{t.head}}</small></span>`).join('');
const subs=(p.candidate_subjects||[]).map(s=>{{const v=r.subjects[s.subject_id]||{{}};
return `<tr><td><b>${{esc(s.subject_id)}}</b><br><span class="mut">${{esc(s.definition||s.name||'')}}</span><br>
<span class="mut">prior: ${{esc(s.correspondence_prior)}} · detector: ${{esc(JSON.stringify(s.detector_positions||[]))}}</span></td>
<td><select data-s="${{s.subject_id}}" data-f="assessability">${{opt(A,v.assessability)}}</select><br>
<select data-s="${{s.subject_id}}" data-f="state">${{opt(S,v.state)}}</select><br>
posições <input size="8" data-s="${{s.subject_id}}" data-f="positions" value="${{esc(v.positions)}}"><br>
confiança <select data-s="${{s.subject_id}}" data-f="confidence">${{opt(C,v.confidence)}}</select><br>
<textarea rows="2" cols="34" placeholder="justificativa" data-s="${{s.subject_id}}" data-f="note">${{esc(v.note)}}</textarea></td></tr>`}}).join('');
const ev=r.event;
document.getElementById('item').innerHTML=`<div class="card"><p><b>Fonte (es):</b> ${{esc(p.source_prompt)}}
<br><span class="mut">formato: ${{esc(p.exercise_format)}} · tokens incorretos: ${{esc(JSON.stringify(p.incorrect_positions))}}</span></p>
<div>${{toks}}</div></div><div class="card"><table><tr><th>Assunto candidato</th><th>Julgamento</th></tr>${{subs}}</table>
<p><label><input type="checkbox" data-e="outside_taxonomy" ${{ev.outside_taxonomy?'checked':''}}> erro fora da taxonomia</label>
<label><input type="checkbox" data-e="unattributable" ${{ev.unattributable?'checked':''}}> erro não atribuível</label>
<label><input type="checkbox" data-e="annotation_defect" ${{ev.annotation_defect?'checked':''}}> possível defeito de anotação</label></p>
<textarea rows="2" cols="60" placeholder="nota do evento" data-e="note">${{esc(ev.note)}}</textarea>
<p><label><input type="checkbox" id="complete" ${{r.complete?'checked':''}}> revisão deste padrão concluída</label></p></div>`;
document.querySelectorAll('[data-s]').forEach(el=>el.onchange=el.oninput=()=>{{const s=el.dataset.s;
(r.subjects[s]=r.subjects[s]||{{}})[el.dataset.f]=el.value;save()}});
document.querySelectorAll('[data-e]').forEach(el=>el.onchange=el.oninput=()=>{{
r.event[el.dataset.e]=el.type==='checkbox'?el.checked:el.value;save()}});
document.getElementById('complete').onchange=e=>{{r.complete=e.target.checked;save()}};count()}}
document.getElementById('prev').onclick=()=>{{i=(i+DATA.length-1)%DATA.length;show()}};
document.getElementById('next').onclick=()=>{{i=(i+1)%DATA.length;show()}};
document.getElementById('export').onclick=()=>{{const out={{version:'{VERSION}',exported_at:new Date().toISOString(),
reviewer:'researcher',reviews:st}};const b=new Blob([JSON.stringify(out,null,1)],{{type:'application/json'}});
const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='human_review_results.json';a.click()}};
show();
</script></body></html>
"""


def main() -> None:
    manifest = json.loads((RESTRICTED / "sample_manifest.json").read_text(encoding="utf-8"))
    items = select(manifest)
    payloads = {it["payload_fp"]: json.loads(
        (RESTRICTED / "payloads" / f"{it['payload_fp']}.json").read_text(encoding="utf-8"))
        for it in items}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    selection = {"version": VERSION, "sample_fingerprint": manifest["sample_fingerprint"],
                 "items": items}
    text = json.dumps(selection, sort_keys=True, separators=(",", ":"))
    selection["selection_fingerprint"] = hashlib.sha256(text.encode()).hexdigest()
    (OUT_DIR / "selection.json").write_text(json.dumps(selection, indent=1) + "\n",
                                            encoding="utf-8")
    (OUT_DIR / "review.html").write_text(render(items, payloads), encoding="utf-8")
    PUBLIC.write_text(json.dumps({
        "schema": "c064-g6-phase2-human-review-design-v1",
        "version": VERSION,
        "status": "INTERFACE_READY_REVIEWS_PENDING (no human review result exists)",
        "selection_rule": "second phase of the frozen audit probability sample: SHA-256 rank "
        "(seed | human-review | kind | pattern) within kind; first 40 error, 20 correct",
        "sizes": SIZES,
        "population_per_kind": {k: next(it["phase2_inclusion"][1] for it in items
                                        if it["kind"] == k) for k in SIZES},
        "selection_fingerprint": selection["selection_fingerprint"],
        "blinding": "reviewer sees the minimized payload only; no classifier/adjudicator output",
        "criteria": CRITERIA,
        "labels": "HUMAN_REVIEWED only for patterns the researcher marks complete and exports",
    }, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"items": len(items), "selection_fingerprint":
                      selection["selection_fingerprint"]}))


if __name__ == "__main__":
    main()
