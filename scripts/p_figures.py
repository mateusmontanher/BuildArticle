"Create a portable, data-backed figure sheet for the local scientific audit."

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def build(out: Path) -> list[dict[str, Any]]:
    def read(name: str) -> Any:
        return json.loads((out / f"{name}.json").read_text(encoding="utf-8"))

    grid, primary, stats, longitudinal = map(
        read, ("grid", "primary", "scientific", "longitudinal")
    )
    cases = ["Alpha m=5", "Alpha m=10", "P"]
    scores = [primary["alpha"][m]["micro"] for m in ("5", "10")] + [primary["P"]["micro"]]
    figures: list[dict[str, Any]] = []
    for col, metric in enumerate(("Log Loss H=1", "Brier H=1")):
        figures.append(
            {
                "title": metric,
                "labels": cases,
                "series": {"micro": [row[col] for row in scores]},
                "format": ".6",
                "note": "354.946 alvos por modelo",
            }
        )
    figures.append(
        {
            "title": "Grade de hiperparâmetros",
            "labels": [r["id"] for r in grid if "validation" in r],
            "series": {
                "Log Loss H=1": [r["validation"]["micro"][0] for r in grid if "validation" in r]
            },
            "format": ".6",
            "note": "A seleção usa o menor valor entre os ajustes convergentes.",
        }
    )
    figures.append(
        {
            "title": "Calibração H=1",
            "type": "scatter",
            "note": "Quantis de probabilidade. Linha diagonal representa calibração perfeita.",
            "series": {
                name: [[r["mean_p"], r["observed"]] for r in rows]
                for name, rows in stats["calibration"].items()
            },
        }
    )
    hist = stats["histogram"]
    figures.append(
        {
            "title": "Distribuição das probabilidades H=1",
            "labels": [
                f"{a:.2f}–{b:.2f}"
                for a, b in zip(hist["edges"][:-1], hist["edges"][1:], strict=True)
            ],
            "series": {"P": hist["P_H1"], "Alpha": hist["alpha_H1"]},
            "format": ".0",
            "note": "Contagem em intervalos com largura 0,05",
        }
    )
    for family, title in (
        ("history_subject", "Histórico por subject"),
        ("availability", "Cold start e disponibilidade"),
        ("subject", "Diferença por subject"),
    ):
        groups = {k: v for k, v in stats["strata"][family].items() if v["n"]}
        figures.append(
            {
                "title": title,
                "labels": [f"{k} · n={v['n']}" for k, v in groups.items()],
                "series": {"Alpha − P": [v["means"][4] for v in groups.values()]},
                "intervals": [v["confidence"]["micro"][4] for v in groups.values()],
                "format": ".5",
                "note": "Log Loss micro. IC95% por bootstrap de estudantes.",
            }
        )
    rules = longitudinal["rules"]
    named_rules = {
        "Refinada": rules["SESSION_INDEX_PARTIAL_ORDER_V1"],
        "Conservadora": rules["ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1"],
    }
    keys = ["H3", "H5", "H10", "budget", "adaptive"]
    figures.append(
        {
            "title": "Cobertura de janelas longitudinais",
            "labels": keys,
            "series": {
                name: [100 * rows[k]["complete"]["n"] / longitudinal["origin_count"] for k in keys]
                for name, rows in named_rules.items()
            },
            "format": ".2",
            "note": "Percentual das mesmas 354.946 âncoras elegíveis",
        }
    )
    shared = named_rules["Refinada"]["common_H5_budget_adaptive"]
    figures.append(
        {
            "title": "H fixo e adaptativo em âncoras comuns",
            "labels": ["H=5", f"H={longitudinal['budget']}", "H(P)"],
            "series": {
                "Log Loss fracionária": [
                    shared[key]["metrics"][0] for key in ("H5", "budget", "adaptive")
                ]
            },
            "format": ".6",
            "note": (f"{shared['H5']['n']} âncoras. As taxas futuras mudam conforme a janela."),
        }
    )
    return figures


HTML = """<!doctype html>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>P — Figuras de validação</title>
<style>
body{font:16px system-ui;background:#f2f4f7;color:#142638;margin:0}
main{max-width:1080px;margin:auto;padding:30px}section{background:white;padding:22px;margin:20px 0}
h1,h2,p{margin:0 0 12px}canvas{width:100%;height:auto}small{color:#40586a}
@media print{section{break-inside:avoid}body{background:white}}
</style>
<main><h1>P na validação</h1><p>SLAM en_es · 519 estudantes · P30</p><div id="figures"></div></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const colors=['#056d76','#ae541e','#516fa6'];
const charts=JSON.parse(document.getElementById('data').textContent);
for (const f of charts) {
  const section=document.createElement('section'), title=document.createElement('h2');
  title.textContent=f.title;
  const note=document.createElement('p'); note.textContent=f.note;
  const c=document.createElement('canvas'); c.width=1000;
  c.height=f.type==='scatter'?450:115+Math.max(4,f.labels.length)*26;
  c.setAttribute('aria-label',f.title);
  section.append(title,note,c); document.getElementById('figures').append(section);
  const x=c.getContext('2d'); x.font='14px system-ui'; x.fillStyle='#142638';
  const series=Object.entries(f.series);
  series.forEach(([key],i)=>{x.fillStyle=colors[i];x.fillText(key,25+i*260,22)});
  if (f.type==='scatter') {
    const max=Math.max(...series.flatMap(([,pts])=>pts.flat()))*1.12;
    const X=v=>105+v/max*360, Y=v=>405-v/max*350;
    x.strokeStyle='#a0aebb';x.beginPath();x.moveTo(X(0),Y(0));x.lineTo(X(max),Y(max));x.stroke();
    for(let i=0;i<=4;i++){const v=max*i/4;x.fillStyle='#142638';
      x.fillText((100*v).toFixed(1)+'%',X(v)-10,427);
      x.fillText((100*v).toFixed(1)+'%',38,Y(v)+4)}
    for(const [i,[,pts]] of series.entries())for(const [p,y] of pts){
      x.fillStyle=colors[i];x.beginPath();x.arc(X(p),Y(y),5,0,Math.PI*2);x.fill()}
    x.fillStyle='#142638';x.fillText('Probabilidade prevista',490,420);
    x.fillText('Taxa observada',30,43);
  } else {
    const numbers=series.flatMap(([,v])=>v).concat((f.intervals||[]).flat());
    const low=Math.min(0,...numbers), high=Math.max(0,...numbers);
    const start=320,end=885, scale=v=>start+(v-low)/(high-low||1)*(end-start);
    const step=26, plotEnd=52+f.labels.length*step;
    const digits=Number(f.format.substring(1));
    for(let k=0;k<=4;k++){
      const v=low+(high-low)*k/4, gx=scale(v);
      x.strokeStyle='#d5dde2';x.beginPath();x.moveTo(gx,38);x.lineTo(gx,plotEnd);x.stroke();
      x.fillStyle='#142638';x.fillText(v.toFixed(Math.min(digits,4)),gx-12,plotEnd+18);
    }
    f.labels.forEach((label,j)=>{
      const cy=52+j*step;
      x.fillStyle='#142638';x.fillText(label,15,cy+4);
      series.forEach(([,values],i)=>{
        const v=values[j], py=cy+(i-(series.length-1)/2)*6;
        x.fillStyle=colors[i];x.fillRect(Math.min(scale(0),scale(v)),py-2,
                                         Math.max(1,Math.abs(scale(v)-scale(0))),4);
        if(series.length===1)x.fillText(v.toFixed(digits),899,cy+4);
      });
      if(f.intervals){const [a,b]=f.intervals[j];x.strokeStyle='#142638';x.beginPath();
        x.moveTo(scale(a),cy);x.lineTo(scale(b),cy);x.stroke();
        x.fillStyle='#142638';x.beginPath();x.arc(scale(series[0][1][j]),cy,3,0,6.3);x.fill()}
    });
  }
}
</script>
"""


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    data = json.dumps(build(directory), ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    (directory / "figures.html").write_text(HTML.replace("__DATA__", data), encoding="utf-8")
