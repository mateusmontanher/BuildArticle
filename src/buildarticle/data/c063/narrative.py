"""Portuguese analysis documents of the C0.6.3 bundle, generated from ``metrics.json`` so that every number
in the prose comes from the audited computation (never retyped)."""

from collections.abc import Callable
from typing import Any


def pct(x: float | None, nd: int = 1) -> str:
    return "n/d" if x is None else f"{100 * x:.{nd}f}%"


def f3(x: float | None) -> str:
    return "n/d" if x is None else f"{x:.3f}"


def ci(pair: list[float] | None, scale: float = 1.0, nd: int = 3) -> str:
    if not pair:
        return "n/d"
    return f"[{pair[0] * scale:.{nd}f}; {pair[1] * scale:.{nd}f}]"


def _status_line(counts: dict[str, int]) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))


def per_subject_pooled(rows: list[dict[str, str]], stage: str, arm: str) -> dict[str, Any]:
    sel = [r for r in rows if r["stage"] == stage and r["arm"] == arm]
    shared = sum(int(r["shared"]) for r in sel)
    union = sum(int(r["union"]) for r in sel)
    big = [r for r in sel if int(r["union"]) >= 10]
    macro = (
        sum(float(r["reproducibility_shared_over_union"]) for r in big) / len(big) if big else None
    )
    return {
        "n_subjects_observed": len(sel),
        "n_subjects_union_ge_10": len(big),
        "pooled_shared_over_union": shared / union if union else None,
        "macro_mean_subjects_union_ge_10": macro,
    }


def paired_comparison(m: dict[str, Any], subj_rows: list[dict[str, str]]) -> str:
    s2a, s2c = m["stage2"]["A"]["overall"], m["stage2"]["C"]["overall"]
    p = m["stage2"]["paired"]["C_vs_A"]
    lines = [
        "# C0.6.3 — Comparação pareada (gerada de `analysis/metrics.json`)",
        "",
        "## Estágio 2 — 80 itens novos, A (Haiku v2 + taxonomia antiga) vs C (presença + taxonomia nova)",
        "",
        "| Métrica | A (antigo) | C (presença) | Diferença pareada C−A [IC95% bootstrap] |",
        "|---|---|---|---|",
        f"| itens | {s2a['n_items']} | {s2c['n_items']} | — |",
        f"| status passe 1 | {_status_line(s2a['status_pass1'])} | {_status_line(s2c['status_pass1'])} | — |",
        f"| status passe 2 | {_status_line(s2a['status_pass2'])} | {_status_line(s2c['status_pass2'])} | — |",
        f"| itens sem tag (none ∪ out_of_taxonomy), p1/p2 | {s2a['zero_tag_pass1']}/{s2a['zero_tag_pass2']} | {s2c['zero_tag_pass1']}/{s2c['zero_tag_pass2']} | — |",
        f"| tags atribuídas p1/p2 | {s2a['tags_pass1']}/{s2a['tags_pass2']} | {s2c['tags_pass1']}/{s2c['tags_pass2']} | — |",
        f"| tags por item (média dos dois passes) | {f3(s2a['mean_tags_per_item'])} | {f3(s2c['mean_tags_per_item'])} | {f3(p['mean_tags_diff_y_minus_x'])} {ci(p['mean_tags_diff_ci95'])} |",
        f"| máximo de tags em um item | {s2a['max_tags_in_item']} | {s2c['max_tags_in_item']} | — |",
        f"| subjects distintos observados (união) | {s2a['distinct_subjects_union']} | {s2c['distinct_subjects_union']} | — |",
        f"| concordância de status entre passes | {pct(s2a['status_agreement'])} ({s2a['status_agreement_n']}/{s2a['n_items']}) | {pct(s2c['status_agreement'])} ({s2c['status_agreement_n']}/{s2c['n_items']}) | — |",
        f"| conjunto exato de tags idêntico | {pct(s2a['exact_tagset_agreement'])} ({s2a['exact_tagset_agreement_n']}/{s2a['n_items']}) | {pct(s2c['exact_tagset_agreement'])} ({s2c['exact_tagset_agreement_n']}/{s2c['n_items']}) | {100 * p['exact_diff_y_minus_x']:+.1f} pp {ci(p['exact_diff_ci95'], 100, 1)}; McNemar exato p={p['mcnemar_exact_p']:.4f} |",
        f"| Jaccard médio por item | {f3(s2a['jaccard_mean'])} | {f3(s2c['jaccard_mean'])} | {f3(p['jaccard_diff_y_minus_x'])} {ci(p['jaccard_diff_ci95'])} |",
        f"| tags compartilhadas / só p1 / só p2 | {s2a['shared_tag_assignments']}/{s2a['only_pass1']}/{s2a['only_pass2']} | {s2c['shared_tag_assignments']}/{s2c['only_pass1']}/{s2c['only_pass2']} | — |",
        f"| Jaccard micro (compartilhadas/união) | {f3(s2a['micro_jaccard'])} | {f3(s2c['micro_jaccard'])} | — |",
        f"| discordantes (A estável & C instável / C estável & A instável) | {p['discordant_A_stable_C_unstable']} | {p['discordant_C_stable_A_unstable']} | — |",
    ]
    pa = per_subject_pooled(subj_rows, "s2", "A")
    pc = per_subject_pooled(subj_rows, "s2", "C")
    lines += [
        f"| reprodutibilidade por subject: pooled (compartilhadas/união) | {f3(pa['pooled_shared_over_union'])} | {f3(pc['pooled_shared_over_union'])} | — |",
        f"| subjects com união ≥ 10 itens (n) / média macro | {pa['n_subjects_union_ge_10']} / {f3(pa['macro_mean_subjects_union_ge_10'])} | {pc['n_subjects_union_ge_10']} / {f3(pc['macro_mean_subjects_union_ge_10'])} | — |",
        "",
        "Evidência por tag, A: papéis `"
        + str(m["stage2"]["A"]["evidence"]["evidence_role_counts"])
        + "`; C: `"
        + str(m["stage2"]["C"]["evidence"]["evidence_role_counts"])
        + "`. "
        f"Trechos de evidência idênticos entre passes para o mesmo subject: A {pct(m['stage2']['A']['evidence']['evidence_identical_rate'])} "
        f"({m['stage2']['A']['evidence']['evidence_identical']}/{m['stage2']['A']['evidence']['shared_subject_pairs']}), "
        f"C {pct(m['stage2']['C']['evidence']['evidence_identical_rate'])} "
        f"({m['stage2']['C']['evidence']['evidence_identical']}/{m['stage2']['C']['evidence']['shared_subject_pairs']}).",
        "",
        "### Por direção linguística (Estágio 2)",
        "",
        "| Direção | n | A exato | C exato | A Jaccard | C Jaccard | A tags/item | C tags/item |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for d, a in m["stage2"]["A"]["by_direction"].items():
        c = m["stage2"]["C"]["by_direction"][d]
        lines.append(
            f"| {d} | {a['n_items']} | {pct(a['exact_tagset_agreement'])} | {pct(c['exact_tagset_agreement'])} | "
            f"{f3(a['jaccard_mean'])} | {f3(c['jaccard_mean'])} | {f3(a['mean_tags_per_item'])} | {f3(c['mean_tags_per_item'])} |"
        )
    lines += [
        "",
        "### Por comprimento do alvo (tokens do alvo; Estágio 2)",
        "",
        "| Faixa | n | A exato | C exato | A Jaccard | C Jaccard |",
        "|---|---|---|---|---|---|",
    ]
    for d, a in m["stage2"]["A"]["by_length_bucket"].items():
        c = m["stage2"]["C"]["by_length_bucket"][d]
        lines.append(
            f"| {d} | {a['n_items']} | {pct(a['exact_tagset_agreement'])} | {pct(c['exact_tagset_agreement'])} | {f3(a['jaccard_mean'])} | {f3(c['jaccard_mean'])} |"
        )
    lines += [
        "",
        "### Sensibilidade: estabilidade projetada em subconjuntos de subjects (Estágio 2)",
        "",
        "Pergunta: o ganho de C vem só de rótulos quase universais? A tabela reprojeta os conjuntos de tags nos subjects indicados; os dois braços usam exatamente o mesmo subconjunto.",
        "",
        "| Subconjunto | A exato | C exato | A Jaccard | C Jaccard | A tags/item | C tags/item | itens vazios nos dois passes (A/C) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, d in m["sensitivity"]["s2"].items():
        lines.append(
            f"| {name} | {pct(d['A']['exact_tagset_agreement'])} | {pct(d['C']['exact_tagset_agreement'])} | {f3(d['A']['jaccard_mean'])} | {f3(d['C']['jaccard_mean'])} | "
            f"{f3(d['A']['tags_per_item_mean'])} | {f3(d['C']['tags_per_item_mean'])} | {d['A']['n_both_empty']}/{d['C']['n_both_empty']} |"
        )
    x = m["cross_arm_union_overlap"]["s2_A_vs_C"]
    lines += [
        "",
        f"Sobreposição entre braços (união dos dois passes, Estágio 2): {x['shared_subject_assignments']} atribuições compartilhadas; só A {x['only_A']}; só C {x['only_C']}; Jaccard micro {f3(x['micro_jaccard'])}.",
        "",
        "## Estágio 1 — 20 âncoras históricas (exploratório; A em cache, B prompt-only, C prompt+taxonomia)",
        "",
        "| Métrica | A | B | C |",
        "|---|---|---|---|",
    ]
    o = {a: m["stage1"][a]["overall"] for a in "ABC"}

    def row(label: str, fn: Callable[[dict[str, Any]], str]) -> str:
        return f"| {label} | {fn(o['A'])} | {fn(o['B'])} | {fn(o['C'])} |"

    lines += [
        row("tags/item", lambda s: f3(s["mean_tags_per_item"])),
        row("itens sem tag p1/p2", lambda s: f"{s['zero_tag_pass1']}/{s['zero_tag_pass2']}"),
        row("concordância de status", lambda s: pct(s["status_agreement"])),
        row(
            "conjunto exato idêntico",
            lambda s: f"{pct(s['exact_tagset_agreement'])} ({s['exact_tagset_agreement_n']}/20)",
        ),
        row("Jaccard médio", lambda s: f3(s["jaccard_mean"])),
        row("subjects distintos (união)", lambda s: str(s["distinct_subjects_union"])),
    ]
    pr = m["stage1"]["paired"]
    lines += [
        "",
        "| Contraste pareado (n=20) | Δ exato [IC95%] | Δ Jaccard [IC95%] | Δ tags/item [IC95%] | McNemar p |",
        "|---|---|---|---|---|",
    ]
    for k, label in (
        ("B_vs_A", "B−A (efeito do prompt)"),
        ("C_vs_B", "C−B (efeito da taxonomia, dado o prompt)"),
        ("C_vs_A", "C−A (efeito combinado)"),
    ):
        d = pr[k]
        lines.append(
            f"| {label} | {100 * d['exact_diff_y_minus_x']:+.1f} pp {ci(d['exact_diff_ci95'], 100, 1)} | {d['jaccard_diff_y_minus_x']:+.3f} {ci(d['jaccard_diff_ci95'])} | "
            f"{d['mean_tags_diff_y_minus_x']:+.2f} {ci(d['mean_tags_diff_ci95'], 1, 2)} | {d['mcnemar_exact_p']:.3f} |"
        )
    lines += [
        "",
        "Os 20 itens foram escolhidos por regra (2 estáveis + 2 instáveis + 1 não classificado em ambos os passes, por direção); "
        "os IC deste estágio descrevem apenas estas âncoras e não generalizam.",
        "",
        "### Tabelas de sensibilidade do Estágio 1",
        "",
        "| Subconjunto | A exato | B exato | C exato | A Jaccard | B Jaccard | C Jaccard |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, d in m["sensitivity"]["s1"].items():
        lines.append(
            f"| {name} | {pct(d['A']['exact_tagset_agreement'])} | {pct(d['B']['exact_tagset_agreement'])} | {pct(d['C']['exact_tagset_agreement'])} | "
            f"{f3(d['A']['jaccard_mean'])} | {f3(d['B']['jaccard_mean'])} | {f3(d['C']['jaccard_mean'])} |"
        )
    lines += [
        "",
        "## Contexto histórico (não comparável)",
        "",
        "A concordância exata de 47,5% (95/200) do C0.6.2 vem de outra amostra (200 chaves de produção). Ela não é alvo nem referência para as métricas acima; "
        f"a comparação decisiva é A vs C nos mesmos {s2a['n_items']} itens novos.",
        "",
    ]
    return "\n".join(lines)
