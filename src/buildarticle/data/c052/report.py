# ruff: noqa: E501
"""Human-readable README and report for the C0.5.2 bundle. Every number comes from metrics."""

import json
from typing import Any

from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.bundle import DECISION_RULES
from buildarticle.data.c052.taxonomy import TAXONOMY_VERSION, Crosswalk, Taxonomy


def _t(rows: list[list[Any]], header: list[str]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join("" if c is None else str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def readme(manifest: dict[str, Any], metrics: dict[str, Any]) -> str:
    executed = metrics["execution_status"] == "executed"
    state = (
        "**Execução paga realizada**: as colunas V3/ablação contêm respostas reais do Jev."
        if executed
        else "**Execução paga NÃO realizada (aguarda autorização financeira)**: as colunas V3 e "
        "ablação mostram `pending_paid_execution`/`not_in_plan_budget`; o arquivo "
        "`jev_request_response_sanitized.jsonl` contém apenas *payloads de dry-run* rotulados, "
        "sem respostas. Nenhuma métrica de V3 deve ser lida como resultado."
    )
    return f"""# Gate C0.5.2 — pacote de revisão (leia isto primeiro)

{state}

## Ordem de leitura recomendada (revisão cega)

1. **Abra `blind_human_review.csv` ANTES de qualquer outro arquivo de resultados.** Ele contém só
   a evidência (enunciado, referência no idioma-alvo) e colunas humanas vazias. Rotule os itens
   usando `taxonomy_hierarchy.json` (definições, critérios de inclusão/exclusão e exemplos) e só
   depois abra os arquivos com resultados dos protocolos. O arquivo cego não contém rótulos V1/V2/V3,
   scores do Jev, protocolo preferido nem respostas sugeridas.
2. `taxonomy_hierarchy.json` e `taxonomy_crosswalk.json`: hierarquia congelada e projeção explícita
   dos 10 subjects planos V1/V2 para domínios/subdomínios V3.
3. `master_item_comparison.csv`: arquivo principal de auditoria, uma linha por item canônico
   (SLAM e STAPLE), com V1, V2, V3, ablação plana, crosswalk, abstenção e disponibilidade
   operacional. Arrays estão como JSON dentro das células.
4. `slam_events.csv` (tentativas dos 10 estudantes, pseudonimizados; `y_exercise` é apenas descritivo
   e nunca foi usado para rotular), `staple_items.csv` (50 itens `en_pt`, sem histórico de aluno).
5. `jev_request_response_sanitized.jsonl`: requisições/respostas reais (ou payloads de dry-run
   rotulados), `discovery_candidates.csv`, `metrics.json`, `experiment_manifest.json`, `report.md`.

## Avisos essenciais

- O contrato real do System One tem apenas `model`, `state`, `questions`. **Não existe campo
  `context`**; o `state` não é memória. O `state` carrega só a evidência do item e o snapshot
  congelado da taxonomia viaja nos `instructions`/`criteria` de cada pergunta.
- Scores do Jev **não** são probabilidades calibradas de correção pedagógica.
- Nenhuma precisão contra referência humana foi calculada; nenhuma superioridade pedagógica é afirmada.
- Taxonomia `{TAXONOMY_VERSION}` é provisória e não validada por humanos.
- Itens STAPLE vêm só da partição `train` (arquivo gold); dev/test não foram lidos para seleção.
- Não há IDs reais de estudantes, segredos nem corpora brutos completos neste pacote.
- Versões: protocolo V3 `{p.PROTOCOL_V3}`, ablação `{p.PROTOCOL_FLAT}`, modelo `{p.MODEL}`.
"""


def report(
    manifest: dict[str, Any],
    metrics: dict[str, Any],
    tax: Taxonomy,
    cross: Crosswalk,
    plan: dict[str, Any],
) -> str:
    a = metrics["A_semantic"]["v3"]
    b = metrics["B_operational"]
    c = metrics["C_discovery"]
    coh = metrics["cohort"]
    executed = metrics["execution_status"] == "executed"
    pending = (
        ""
        if executed
        else (
            "\n> **Status: PARCIAL.** O experimento pago aguarda autorização financeira própria. "
            "As seções de resultado abaixo mostram contagens de itens pendentes, não desempenho.\n"
        )
    )
    tax_rows = [
        [
            d.domain_id,
            len(d.subdomains),
            ", ".join(s.subject_id.split(".")[1] for s in d.subdomains),
            ",".join(d.applicable_languages),
        ]
        for d in tax.domains
    ]
    cross_rows = [
        [
            e.old_subject_id,
            e.new_domain_id,
            len(e.new_subdomain_ids),
            e.mapping_type,
            e.domain_mapping_type,
            e.comparison_level,
        ]
        for e in cross.entries
    ]
    sem_rows = [
        [
            ds,
            v["items_total"],
            v["items_in_plan"],
            v["items_with_v3"],
            json.dumps(v["v3_status"]),
            v["item_coverage_pct"],
            v["multilabel_subdomain_pct"],
            v["out_of_taxonomy_pct"],
        ]
        for ds, v in a.items()
    ]
    paired = metrics["A_semantic"]["paired"]
    usage = manifest["usage"]
    return f"""# Gate C0.5.2 — relatório experimental
{pending}
## 1. Desenho
- Taxonomia `{TAXONOMY_VERSION}`: {len(tax.domains)} domínios e {len(tax.subdomains)} subdomínios,
  única para SLAM e STAPLE. Definições completas em `taxonomy_hierarchy.json`.
- Protocolo V3 (`{p.PROTOCOL_V3}`): estágio 1 = `Choice` de domínio + `Noul` de aplicabilidade por
  domínio + `Noul` de competência qualquer; estágio 2 (só domínios afirmados) = `Choice` de
  subdomínio + `Noul` por subdomínio. Limiares 0,70/0,30; candidatos do Choice: probabilidade ≥ 0,15
  (máx. 3). Ablação (`{p.PROTOCOL_FLAT}`): um `Noul` por subdomínio V3, sem Choice nem portão,
  executada só nos itens âncora com V1 e V2 em cache.
- Ordem das opções do `Choice` permutada de forma determinística por item (viés de posição).
- Regras de decisão locais (texto exato): {json.dumps(DECISION_RULES, ensure_ascii=False)}

{_t(tax_rows, ["domínio", "n subdomínios", "subdomínios", "idiomas"])}

### Crosswalk V1/V2 → V3
{_t(cross_rows, ["subject antigo", "domínio novo", "n subdomínios", "tipo (subdomínios)", "tipo (domínio)", "nível de comparação"])}

Categorias V3 sem contraparte antiga (não comparáveis, nunca forçadas): domínio
`{", ".join(cross.new_categories_without_old_counterpart["domains"])}` e
{len(cross.new_categories_without_old_counterpart["subdomains"])} subdomínios.

## 2. Amostras
- SLAM: {coh["students_per_track"]} estudantes por trilha, {coh["events"]} tentativas,
  {coh["unique_items"]} itens únicos, {coh["unique_eligible_items"]} elegíveis,
  {coh["unclassifiable_listening_events"]} tentativas de escuta sem evidência suficiente,
  frequência de repetição por item {coh["repeated_item_frequency"]}; cache V1/V2 prévio nos elegíveis:
  {coh["previous_cache_hits_among_eligible"]}.
- STAPLE `en_pt`: {a["STAPLE"]["items_total"]} itens da partição `train`, estratificados por pistas
  superficiais × variantes de tradução (as pistas só estratificam, não são rótulos).
- Plano pago: {plan["tiers"]}; teto proposto US$ {plan["ceiling_nano_usd"] / 1e9:.2f};
  limite pessimista do plano US$ {plan["pessimistic_total_nano_usd"] / 1e9:.4f};
  gasto esperado US$ {plan["expected_nano_usd"] / 1e9:.4f}. Regra de redução: {plan["rule"]}

## 3. Resultados semânticos (A)
{_t(sem_rows, ["dataset", "itens", "no plano", "com V3", "status V3", "cobertura de item %", "multilabel %", "out_of_taxonomy %"])}

Comparação pareada (itens com V1, V2 e V3): {paired["paired_items"]} itens;
concordância V1×V3 em domínios: {paired["v1_vs_v3_agreement"]}; V2×V3: {paired["v2_vs_v3_agreement"]}.
Ablação plana: {paired["flat_ablation_items"]} itens; mesmas tags que V3: {paired["flat_vs_v3_subdomain_tag_equal"]}; mesmo status: {paired["flat_vs_v3_status_equal"]}.
Consistência entre modalidades (mesmo enunciado e referência): {json.dumps(metrics["A_semantic"]["modality_consistency"], ensure_ascii=False)}.
Divergências consequentes (até 15): {json.dumps(paired["consequential_disagreements"], ensure_ascii=False)}

## 4. Utilidade operacional (B)
- Tentativas SLAM: {b["events_total"]}; com rótulo V3: {b["events_with_v3_label"]}.
- Cobertura operacional por item nos pares ({paired["paired_items"]}): V1 {b["paired_operational_item_coverage_v1_pct"]}%, V2 {b["paired_operational_item_coverage_v2_pct"]}%, V3-P1 {b["paired_operational_item_coverage_v3_p1_pct"]}%, V3-P2 {b["paired_operational_item_coverage_v3_p2_pct"]}%, V3-P3 {b["paired_operational_item_coverage_v3_p3_pct"]}%.
- Política P1 (folha conservadora): {json.dumps(b.get("v3_p1_conservative_leaf"))}
- Política P2 (domínio, concorrentes rejeitados): {json.dumps(b.get("v3_p2_domain_level"))}
- Política P3 (domínio, só concorrente afirmado bloqueia): {json.dumps(b.get("v3_p3_domain_dominance"))}
- Nenhuma política é promovida; `y_exercise` aparece só como taxa descritiva e nunca definiu rótulos.
- Tags vs. subject operacional: {json.dumps(b["tags_vs_operational"])}
- Recuperação STAPLE: {json.dumps(b["staple_retrieval"], ensure_ascii=False)[:1500]}

## 5. Descoberta open-set (C)
- Status: `{c["status"]}`; candidatos: {c["candidates"]}; clusters: {len(c["clusters"])};
  ruído: {len(c["noise"])}. Limitação: {c["limitation"]}
- Nenhuma classe foi aprovada ou inserida na taxonomia; estados possíveis: `candidate`, `proposed`.

## 6. Custo
{json.dumps(usage, ensure_ascii=False)}

## 7. Limitações
- Taxonomia provisória; scores não calibrados; sem referência humana → sem precisão.
- Vocabulário temático, ortografia e escuta estão fora do escopo por desenho; itens apenas lexicais
  tendem a `out_of_taxonomy` e alimentam a fila de descoberta.
- V1/V2 não foram projetados para STAPLE (sem baseline); a paridade STAPLE aplica-se a V3.
- Diferenças entre coortes não medem superioridade de protocolo.
"""
