"Render the requested Portuguese scientific report from measured local evidence."

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def n(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def f(value: float, digits: int = 6) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def interval(bounds: list[float]) -> str:
    return f"[{f(bounds[0])}, {f(bounds[1])}]"


def main() -> None:
    out, verification = map(Path, sys.argv[1:3])

    def read(name: str) -> Any:
        return json.loads((out / f"{name}.json").read_text(encoding="utf-8"))

    primary, model, grid, sci, long, qa = map(
        read,
        ("primary", "selected_candidate", "grid", "scientific", "longitudinal", "independent_qa"),
    )
    profile = read("runtime_profile")
    default = next(r for r in grid if (r["m"], r["h"], r["C"]) == (5, 7, 1))
    coverage = f"100% das {n(primary['targets'])} âncoras elegíveis"
    a, p = primary["alpha"], primary["P"]
    best = str(primary["selected_alpha"])
    gaps = {
        k: 100 * sum(r["n"] * abs(r["gap"]) for r in bins) / primary["targets"]
        for k, bins in sci["calibration"].items()
    }
    disk = json.loads((verification / "integrity.json").read_text())["free_disk_bytes"]
    subject_delta = {label: s["means"][4] for label, s in sci["strata"]["subject"].items()}
    best_subject = max(subject_delta, key=subject_delta.__getitem__)
    worst_subject = min(subject_delta, key=subject_delta.__getitem__)
    lines = [
        "# M2/M3 — Treinamento e validação científica de P",
        "",
        "## A. Status executivo",
        "",
        "Treinamento global e validação H=1 concluídos. Avaliação longitudinal executada. "
        "Adaptação online condicional à aprovação de uma unidade de atualização no SLAM. "
        "PROJECT_TEST permaneceu reservado. O manifesto do modelo identifica o commit de execução.",
        "",
        "Autorização registrada como `RESEARCHER_AUTHORIZED` e "
        "`CONTRACTUAL_INTERPRETATION_UNCONFIRMED`. O pesquisador determinou a retomada para "
        "pesquisa acadêmica local não concorrencial. O parecer consultivo acompanha o bundle.",
        "",
        "## B. População experimental",
        "",
        "| Partição | Estudantes | Snapshots | Alvos ou observações | Acertos | Erros |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
        "| Treino | 1.815 | — | 1.291.189 | 1.180.945 | 110.244 |",
        "| Validação | 519 | 372.258 | 354.946 | 324.669 | 30.277 |",
        "",
        "Foram previstas 372.258 entradas por candidato. Os 17.312 snapshots sem resultado "
        "primário foram previstos e ficaram fora das métricas H=1. Os 354.946 alvos cobrem "
        "95,35% das entradas. Quatro tentativas em quarentena A1 permaneceram excluídas. "
        "Os conjuntos de estudantes de treino e validação são disjuntos.",
        "",
        "## C. Modelo selecionado",
        "",
        f"`{model['id']}`. Regressão logística L2 com quatro atributos e intercepto livre. "
        f"Convergência em {model['iterations']} passos Newton "
        f"com norma infinita do gradiente de {model['gradient_inf_norm']:.3e}.",
        "",
        "| Atributo | Unidade | Média treino | Escala | Coef. padronizado | Coef. original |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for i, (feature, unit) in enumerate(
        zip(model["feature_order"], ("proporção", "adimensional", "proporção", "s"), strict=True)
    ):
        lines.append(
            f"| {feature} | {unit} | {f(model['mean'][i], 9)} | {f(model['scale'][i], 9)} "
            f"| {f(model['weights'][i], 9)} | {f(model['raw_weights'][i], 9)} |"
        )
    lines.extend(
        [
            "",
            f"`P = sigmoid({model['intercept']:.12f} + w·z)` e `z = (X − média) / escala`. "
            f"Intercepto em unidades originais: `{model['raw_intercept']:.12f}`. "
            "A probabilidade se refere ao erro de um outcome event-subject elegível sob a política "
            "de supervisão congelada. Os coeficientes são associações condicionais.",
            "",
            "## D. Grade de hiperparâmetros",
            "",
            f"Todos os {len(grid)} ajustes convergiram. A menor Log Loss micro H=1 sobre os mesmos "
            f"alvos selecionou P. O default obteve {f(default['validation']['micro'][0])}. "
            f"A diferença do default até o selecionado foi "
            f"{f(default['validation']['micro'][0] - p['micro'][0])}.",
            "",
            "| Configuração | Iter. | LL treino | Brier treino | LL validação | Brier validação |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    lines.extend(
        f"| {r['id']} | {r['iterations']} | {f(r['train_micro'][0])} | {f(r['train_micro'][1])} "
        f"| {f(r['validation']['micro'][0])} | {f(r['validation']['micro'][1])} |"
        for r in grid
    )
    lines.extend(
        [
            "",
            "## E. Resultados primários",
            "",
            "| Modelo | Log Loss | Brier | Log Loss macro | Cobertura |",
            "| --- | ---: | ---: | ---: | --- |",
        ]
    )
    for label, scores in (
        ("Alpha default (m=5)", a["5"]),
        (f"Alpha com m de P ({model['m']})", a[str(model["m"])]),
        (f"Melhor Alpha (m={best})", a[best]),
        ("P", p),
    ):
        lines.append(
            f"| {label} | {f(scores['micro'][0])} | {f(scores['micro'][1])} "
            f"| {f(scores['macro'][0])} | {coverage} |"
        )
    lines.extend(
        [
            "| P online | Indisponível | Indisponível | Indisponível | Condicional |",
            "",
            "Macro atribui pesos iguais aos subjects com alvos de cada estudante e depois "
            "aos estudantes. Os ICs usam 2.000 reamostragens pareadas de estudantes.",
            "",
        ]
    )
    for name, label in (("default", "default"), ("selected", "selecionado")):
        c = sci["comparison"][name]
        d, ci, relative = c["delta_alpha_minus_P"], c["confidence"]["micro"], c["relative"]
        lines.append(
            f"- Alpha {label} − P: Log Loss {f(d[0])} ({f(100 * relative[0], 2)}%), "
            f"IC95% {interval(ci[4])}. Brier {f(d[1])} ({f(100 * relative[1], 2)}%), "
            f"IC95% {interval(ci[5])}."
        )
    lines.extend(
        [
            "",
            f"A prevalência foi {f(100 * primary['prevalence'], 3)}%. A média de P foi "
            f"{f(100 * model['mean_prediction'], 3)}%. A diferença absoluta média ponderada "
            f"por suporte nos quantis foi {f(gaps['P'], 3)} p.p. para P e "
            f"{f(gaps['alpha'], 3)} p.p. para Alpha. Os ICs descrevem a validação da seleção.",
            "",
            "## F. Estratos, calibração e falhas",
            "",
        ]
    )
    for family, title in (
        ("history_subject", "Histórico do subject"),
        ("history_student", "Histórico do estudante"),
        ("availability", "Disponibilidade e cold start"),
        ("subject", "Os 22 subjects P30"),
    ):
        lines.extend(
            [
                f"### {title}",
                "",
                "| Estrato | Alvos | Estudantes | LL P | LL Alpha | Alpha − P | IC95% |",
                "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
            ]
        )
        for label, s in sci["strata"][family].items():
            if not s["n"]:
                lines.append(f"| {label} | 0 | 0 | — | — | — | — |")
                continue
            ic = interval(s["confidence"]["micro"][4])
            if s["confidence"]["exploratory"]:
                ic += " (exploratório)"
            lines.append(
                f"| {label} | {n(s['n'])} | {n(s['students'])} | {f(s['means'][0])} "
                f"| {f(s['means'][2])} | {f(s['means'][4])} | {ic} |"
            )
        lines.append("")
    lines.extend(
        [
            "A cauda de T, a disponibilidade desigual, as diferenças de dificuldade e composição "
            "entre estratos, e a supervisão fraca limitam a interpretação. O histórico total conta "
            "tentativas P30 supervisionadas distintas de lotes anteriores. A análise da cauda "
            "usa o percentil 99 de T observado como limiar descritivo.",
            "",
            "## G. Janelas longitudinais",
            "",
            f"H_budget = **{long['budget']}** por arredondamento ties-to-even de "
            f"{f(long['mean_requested_horizon'])} outcomes solicitados. "
            f"Denominador de {n(long['origin_count'])} âncoras H=1 antes da censura.",
            "",
            "| Ordem | Braço | Completas | Ambíguas | Incompletas | LL fracionária |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for rule, display in (
        ("SESSION_INDEX_PARTIAL_ORDER_V1", "Refinada"),
        ("ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1", "Conservadora"),
    ):
        r = long["rules"][rule]
        for goal in ("H3", "H5", "H10", "budget", "adaptive"):
            arm = r[goal]
            status = arm["statuses"]
            lines.append(
                f"| {display} | {goal} | {n(status['COMPLETE'])} "
                f"| {n(status['ORDER_AMBIGUOUS'])} | {n(status['INCOMPLETE_HORIZON'])} "
                f"| {f(arm['complete']['metrics'][0])} |"
            )
    r = long["rules"]["SESSION_INDEX_PARTIAL_ORDER_V1"]
    common = r["common_H5_budget_adaptive"]
    lines.extend(
        [
            "",
            f"A interseção refinada contém {n(common['H5']['n'])} âncoras. Em média foram usados "
            f"{f(common['H5']['outcomes_consumed_mean'], 2)}, "
            f"{f(common['budget']['outcomes_consumed_mean'], 2)} e "
            f"{f(common['adaptive']['outcomes_consumed_mean'], 2)} resultados com H=5, "
            "orçamento fixo e H(P), respectivamente. O JSON longitudinal traz as diferenças "
            "pareadas, intervalos, interseções entre regras, calibração, consumo temporal, "
            "extremos e sensibilidades a sobreposição e itens repetidos. Cada H "
            "mede uma taxa futura diferente, o que limita conclusões sobre superioridade.",
            "",
            "## H. Engenharia e reprodução",
            "",
            f"Verificação independente de {n(qa['H1_rows'])} alvos e das probabilidades "
            "de todos os snapshots. Discrepância máxima de probabilidade "
            f"{qa['probability_max_abs']:.3e}, de coeficientes e escalas no refit "
            f"{qa['refit_max_abs']:.3e}. Foram verificadas "
            f"{n(qa['validate_windows_sample_checks'])} combinações amostrais de janela. "
            "A camada de entradas rejeitou a tentativa de ATTACH da verificação. "
            "Os fingerprints protegidos foram recalculados antes e depois.",
            "",
            f"A reprodução com telemetria levou {f(profile['seconds'], 1)} s para grade, "
            f"inferência e H=1. Working set máximo de "
            f"{f(profile['process_peak_working_set_bytes'] / (1024**2), 1)} MiB. "
            f"Espaço livre ao fim da verificação de {f(disk / (1024**3), 2)} GiB. "
            "Custo incremental de inferência externa de US$ 0.",
            "",
            "Os logs de pytest, Ruff, mypy e lockfile acompanham a entrega. A verificação online "
            "do lockfile sofreu timeout ao consultar wheels do spaCy. A offline passou.",
            "",
            "## I. Parecer consultivo",
            "",
            "`PASS_WITH_NOTES`. O parecer no diretório de execução e no bundle identifica os "
            "resultados reproduzidos, as inspeções de código e os limites remanescentes.",
            "",
            "## J. Interpretação científica",
            "",
            "1. P teve menor Log Loss que o Alpha escolhido pelo mesmo critério em H=1.",
            "2. A melhoria de Log Loss micro foi de 0,26%. A diferença de Brier é incerta.",
            "3. Em média P ficou próximo da prevalência. Os quantis no conjunto de validação "
            "mostram os desvios locais de calibração.",
            "4. A mudança com histórico é heterogênea. Os estratos são comparações de composição.",
            f"5. A maior diferença pontual de Log Loss favoreceu P em `{best_subject}` "
            f"({f(subject_delta[best_subject])}). A menor ocorreu em `{worst_subject}` "
            f"({f(subject_delta[worst_subject])}). A tabela traz os intervalos por subject.",
            "6. A comparação mede o efeito conjunto do ajuste logístico e dos novos atributos. "
            "O efeito de cada atributo individualmente permanece em aberto.",
            "7. As janelas sustentam a análise de persistência e cobertura. A mudança do alvo "
            "longitudinal limita afirmações sobre a vantagem do protocolo adaptativo.",
            "8. Validade em teste, robustez por subject e adaptação online permanecem em aberto.",
            "9. O candidato e o protocolo de inferência ficam prontos para avaliação reservada "
            "mediante autorização específica. As estimativas atuais são de desenvolvimento.",
            "",
            "## K. Artefatos",
            "",
            "Modelo e manifesto em `model.json` e `model_manifest.json`. Métricas em `grid.json`, "
            "`primary.json`, `scientific.json` e `longitudinal.json`. Figuras em `figures.html`. "
            "O checksum do bundle acompanha `P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip.sha256`. "
            "A amostra restrita e as previsões por snapshot ficam disponíveis localmente.",
            "",
        ]
    )
    (out / "report_ptbr.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
