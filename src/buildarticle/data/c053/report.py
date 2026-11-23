# ruff: noqa: E501
"""Human-readable README, experiment report and budget report for C0.5.3 (Portuguese)."""

import json
from typing import Any

from buildarticle.data.c052.bundle import DECISION_RULES
from buildarticle.data.c053 import state as st


def _t(rows: list[list[Any]], header: list[str]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join("" if c is None else str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def readme(manifest: dict[str, Any], metrics: dict[str, Any]) -> str:
    executed = metrics["execution_status"] == "executed"
    state = (
        "**Execução paga V4 realizada**: as colunas `v4_*` contêm respostas reais do Jev."
        if executed
        else "**PARCIAL — implementação offline completa; inferência paga NÃO autorizada.** As colunas "
        "`v4_*` mostram `pending_paid_execution` (item na amostra pareada) ou `not_run` (fora dela). "
        "`jev_request_response_sanitized.jsonl` está vazio (nenhuma chamada real). Nenhuma métrica V4 existe."
    )
    return f"""# Gate C0.5.3 — pacote de revisão (leia isto primeiro)

{state}

## Ordem de leitura recomendada (revisão cega)

1. **Abra `blind_human_review.csv` ANTES de qualquer outro arquivo.** Contém só texto do exercício
   (enunciado, referência, idiomas) e colunas humanas vazias. Não há rótulos V1/V2/V3/V4, scores,
   análise spaCy nem protocolo preferido. Use `taxonomy_hierarchy.json` (definições, critérios de
   inclusão/exclusão, exemplos) para rotular antes de ver os resultados.
2. `experiment_manifest.json` e `spacy_model_manifest.json`: configuração, hashes SHA-256 por arquivo,
   proveniência dos dados, modelos spaCy (pacote, versão, componentes) e contagens.
3. `master_item_comparison.csv`: uma linha por item canônico (398 = 348 SLAM + 50 STAPLE). V3 é o
   baseline congelado do C0.5.2 (mesmo `item_alias`); V4 {"é real nos 201 itens autorizados (colunas `v4_*`)" if executed else "está pendente"}. `not_run` ≠ `abstained`.{" Arquivos adicionais da Etapa B: `diagnostic_samples.md`, `financial_ledger.csv`, `scientific_conclusions.md`, `audit_results.json`." if executed else ""}
4. `spacy_analysis_items.jsonl`: análise morfossintática completa (tokens, offsets, lemas, POS, FEATS,
   dependências, sinais estruturais) por item e papel (`source_prompt`, `target_reference`).
5. `state_payload_examples.jsonl`: estados V3 × V4 reais (sem chamada), com a prova de que só o campo
   `{st.NEW_FIELD}` difere. `slam_events.csv`, `staple_items.csv`, `discovery_candidates.csv`,
   `metrics.json`, `budget_report.md`, `report.md`.

## Como verificar sem o repositório

- Hash de cada análise: SHA-256 do JSON canônico (chaves ordenadas, separadores `,` `:`, UTF-8, sem
  `item_alias` nem `analysis_sha256`). Offsets: `normalized_text[start:end] == token`.
- Hash de cada arquivo: `experiment_manifest.json` → `files_sha256`.

## Avisos essenciais

- Contrato System One: apenas `model`, `state`, `questions`; **não existe campo `context`** e o `state`
  não é memória. A taxonomia viaja nos `instructions`/`criteria` das perguntas (idênticas ao V3).
- A saída spaCy é inferida por máquina (UD), pode errar (ex.: substantivo comum marcado PROPN) e não é
  rótulo pedagógico. Ausência de feature é `unspecified`/`not_assessable`, nunca `false`.
- STAPLE: apenas o enunciado e **uma** tradução aceita designada são analisados; as demais traduções
  aceitas não são analisadas, classificadas nem alteradas. A questão canônica recebe o subject.
- Scores do Jev não são probabilidades calibradas. Nenhuma precisão contra referência humana foi
  calculada e nenhuma superioridade pedagógica é afirmada; cobertura maior não é qualidade maior.
- Taxonomia `{manifest["taxonomy_version"]}` congelada e provisória. Nenhum cluster foi aprovado.
"""


def budget_report(
    plan: dict[str, Any], manifest: dict[str, Any], ledger: dict[str, Any] | None = None
) -> str:
    curve = [[k, v["blocks"], v["pessimistic_usd"]] for k, v in plan["cost_curve"].items()]
    if ledger is not None:
        lrows = [[k, v] for k, v in ledger.items()]
        executed = f"""# C0.5.3 — relatório financeiro (Stage B executado)

**Status de autorização: AUTHORIZED (Stage B).** O pesquisador autorizou, em 23/11/2026, gasto
adicional máximo de **US$ 0,15** exclusivamente para este plano (fingerprint `{manifest["plan_fingerprint"]}`:
201 itens, no máximo 402 requisições, `jev-1.14.0`). O plano selado (abaixo) conserva o rótulo
`NOT_AUTHORIZED` de quando foi congelado; a autorização veio depois e não alterou o plano. Preço verificado na
documentação oficial: US$ 42 por **bilhão** de tokens de entrada (US$ 0,042 por Mtok), saída gratuita.

## Execução real (ledger `c053_requests`)

{_t(lrows, ["campo", "valor"])}

Zero retentativas. Falha, cobrança incerta ou estouro de reserva parariam a execução.

## Plano congelado (dry-run original)
"""
    else:
        executed = """# C0.5.3 — relatório financeiro (dry-run)

**Status de autorização: NOT_AUTHORIZED.** `paid_calls_enabled = false`. Autorizações dos gates C0.5,
C0.5.1 e C0.5.2 não se aplicam. Nenhuma requisição ao provedor foi feita neste gate (0 chamadas, US$ 0,00).
"""
    return f"""{executed}

| Item | Valor |
|---|---|
| Protocolo | `{plan["protocol"]}` (modelo `{manifest["model"]}`) |
| Itens na amostra pareada | {plan["sample_items"]} |
| Blocos no plano | {plan["blocks_selected"]} |
| Requisições máximas | {plan["max_requests"]} (domínio + subdomínio por item) |
| Preço de entrada | {
        plan["price_nano_usd_per_input_token"]
    } nano-USD/token (US$ 42 por bilhão de tokens = US$ 0,042/Mtok); saída gratuita |
| Teto pessimista do plano | US$ {plan["pessimistic_total_nano_usd"] / 1e9:.4f} |
| **Teto proposto (apenas proposta)** | **US$ {plan["proposed_ceiling_nano_usd"] / 1e9:.2f}** |
| Custo esperado (calibrado no V3 real) | US$ {plan["expected_nano_usd"] / 1e9:.4f} ({
        plan["expected_input_tokens"]
    } tokens) |
| Gasto V3 real nos mesmos itens | US$ {plan["v3_actual_nano_usd_same_items"] / 1e9:.4f} |
| Extra mediano de estado por requisição | {plan["median_state_extra_bytes"]} bytes |
| Hits de cache V4 | {plan["v4_cache_hits_excluded"]} |
| Fingerprint do plano | `{manifest["plan_fingerprint"]}` |

**Regra de reserva:** {plan["reservation_rule"]}.
**Regra de preenchimento/redução:** {plan["rule"]}

**Base do custo esperado:** {plan["expected_basis"]}.

## Curva custo × itens (limite pessimista)

{_t(curve, ["teto US$", "blocos", "pessimista US$"])}

{
        "Execução: `c053-run --approved-plan <fingerprint>` com `JEV_API_KEY` do `.env`, zero retentativas, "
        "parada em qualquer falha, cobrança incerta ou estouro de reserva, replay idempotente."
        if ledger is not None
        else "Execução futura (somente após autorização expressa deste teto e deste fingerprint): `c053-run "
        "--approved-plan <fingerprint>` com `JEV_API_KEY` do `.env`, zero retentativas, parada em qualquer "
        "falha, cobrança incerta ou estouro de reserva, replay idempotente sem novas chamadas."
    }
"""


def stage_b_sections(metrics: dict[str, Any]) -> str:
    """Tables 1-5 and language/diagnostic summaries, all from real paired results."""
    b = metrics["paired_v3_v4"]
    s = metrics["stage_b"]
    tm = s["transition_matrix"]["matrix"]
    ledger = s["ledger"]
    agg = [
        ["Itens planejados", b["paired_items_planned"], ""],
        ["Itens V4 concluídos", b["paired_items_with_v4"], ""],
        ["Classificados (%)", b["coverage_v3_pct"], b["coverage_v4_pct"]],
        ["Ambíguos (%)", b["ambiguous_pct_v3"], b["ambiguous_pct_v4"]],
        ["Fora da taxonomia (%)", b["out_of_taxonomy_pct_v3"], b["out_of_taxonomy_pct_v4"]],
        ["Multilabel (%)", b["multilabel_pct_v3"], b["multilabel_pct_v4"]],
        [
            "Classificados ponderados à população (%)",
            b["coverage_v3_weighted_to_population_pct"],
            b["coverage_v4_weighted_to_population_pct"],
        ],
    ]
    trans = [
        [f"V3 {k}", *(v[c] for c in ("classified", "ambiguous", "out_of_taxonomy", "incomplete"))]
        for k, v in tm.items()
    ]
    lang = [
        [
            name,
            v["completed"],
            f"{v['v3_classified']} → {v['v4_classified']}",
            f"{v['v3_ambiguous']} → {v['v4_ambiguous']}",
            f"{v['v3_oot']} → {v['v4_oot']}",
            v["status_changed"],
            v["exact_tag_agreement"],
        ]
        for name, v in {
            **s["language"]["by_track"],
            **{f"dir {k}": v for k, v in s["language"]["by_direction_source_to_target"].items()},
        }.items()
    ]
    regress = [
        [
            r["item_alias"],
            r["kind"],
            ", ".join(r["v3_tags"]),
            ", ".join(r["v4_tags"]) or f"(sem tags: {r['v4_status']})",
            r["short_text_flag"],
        ]
        for r in sorted(
            s["classified_regressions"],
            key=lambda r: (
                ("v4_ambiguous", "tags_replaced", "tags_removed", "tags_added").index(r["kind"]),
                r["item_alias"],
            ),
        )[:14]
    ]
    fin = [[k, v] for k, v in ledger.items() if not isinstance(v, dict)]
    return f"""### 4.1 Resultados V3×V4 (itens idênticos, resultados reais)

**Tabela 1 — Comparação agregada** (V3 | V4)

{_t(agg, ["métrica", "V3", "V4"])}

Concordância: domínio {json.dumps(b["domain_agreement"])}; subdomínio {json.dumps(b["subdomain_agreement"])}; Jaccard médio quando há tag {b["mean_subdomain_jaccard_when_any_tag"]}. Teste de sinais exato (descritivo): {json.dumps(b["discordant_pairs"])}. Conjuntos de tags entre itens classificados nos dois: {json.dumps(s["tag_set_changes"], ensure_ascii=False)}.

**Tabela 2 — Matriz de transição** (linhas V3, colunas V4; cada item uma vez)

{_t(trans, ["", "V4 classified", "V4 ambiguous", "V4 out_of_taxonomy", "V4 incomplete"])}

**Tabela 3 — Por trilha e direção** (V3 → V4)

{_t(lang, ["grupo", "concluídos", "classified", "ambiguous", "out_of_taxonomy", "status mudou", "tags idênticas"])}

**Tabela 4 — Principais regressões** (V3 classificava)

{_t(regress, ["item", "tipo", "tags V3", "tags V4", "texto curto"])}

**Tabela 5 — Execução financeira**

{_t(fin, ["campo", "valor"])}

Proximidade dos limiares: {json.dumps(b["scores_near_thresholds"])}. Consistência entre modalidades: {json.dumps(b["cross_modality_consistency"])}.

### Open-set com os resultados reais do V4
{json.dumps(s["open_set_v4_overlay"], ensure_ascii=False)}

"""


def report(
    manifest: dict[str, Any],
    metrics: dict[str, Any],
    plan: dict[str, Any],
    sample: dict[str, Any],
    conclusions: str = "",
) -> str:
    sp = metrics["spacy"]
    paired = metrics["paired_v3_v4"]
    disc = metrics["open_set_structural"]
    prim = disc["primary_pool_out_of_taxonomy"]
    expl = disc["exploratory_pool_v3_not_classified"]
    status = (
        ""
        if metrics["execution_status"] == "executed"
        else "\n> **Status: PARCIAL — IMPLEMENTAÇÃO OFFLINE COMPLETA; INFERÊNCIA PAGA NÃO AUTORIZADA.** "
        "A comparação V3×V4 está **PENDING**: nenhum resultado V4 existe e nenhum foi simulado.\n"
    )
    lang_rows = [
        [
            lang,
            v["model_available"],
            v["segments"],
            v["analysed_pct"],
            v["short_text_segments"],
            v["unusable_dependency_parse_segments"],
            v["unspecified_feature_pct"],
            v["language_suspect_mismatch"],
        ]
        for lang, v in sp["by_language"].items()
    ]
    cell_rows = [
        [c, v["population"], v["forced"], v["selected"], v["weight"]]
        for c, v in sample["cells"].items()
    ]

    def evaluation(pool: dict[str, Any]) -> str:
        if pool["status"] != "clustered":
            return str(pool["limitation"])
        s = pool["structural_evaluation"]
        b = pool["lexical_baseline_same_items"]["evaluation_in_structural_and_lexical_space"]
        return (
            f"{pool['items']} itens; estrutural: {len(pool['clusters'])} clusters, {len(pool['noise'])} ruído, silhouette estrutural {s['silhouette_structural']}; "
            f"baseline lexical V3 nos mesmos itens: {b['accepted_clusters']} clusters, silhouette estrutural {b['silhouette_structural']}; "
            f"ARI entre partições {pool['partition_agreement_adjusted_rand']}; itens com dica de construção de categoria existente {pool['items_with_existing_construction_hint']} (só presença de palavra funcional: {pool['items_with_presence_hint_only']})."
        )

    def h3_text() -> str:
        notes = []
        for name, pool in (("primária", prim), ("exploratória", expl)):
            if pool["status"] != "clustered":
                notes.append(f"Piscina {name}: {pool['limitation']}")
                continue
            sizes = sorted((c["size"] for c in pool["clusters"]), reverse=True)
            lex = pool["lexical_baseline_same_items"]["evaluation_in_structural_and_lexical_space"]
            struct = pool["structural_evaluation"]
            notes.append(
                f"Piscina {name} (n={pool['items']}): tamanhos dos clusters estruturais {sizes}; "
                f"silhouette no espaço lexical {struct['silhouette_lexical']} (estrutural) vs "
                f"{lex['silhouette_lexical']} (lexical V3); clusters estruturais marcados como "
                f"apenas-tópico: {sum(c['apparent_topic_only'] for c in pool['clusters'])}."
            )
        notes.append(
            "A coerência estrutural maior no espaço estrutural é em parte circular (o agrupamento "
            "otimiza esse espaço) e não há critério independente de competência; um cluster que "
            "domina a piscina indica baixo poder discriminativo. Não há base para afirmar "
            "superioridade."
        )
        return " ".join(notes)

    h3 = h3_text()
    pending_run = paired["status"] == "PENDING"
    missing = ", ".join(
        f"{k} {v['unspecified_feature_pct']}%" for k, v in sp["by_language"].items()
    )
    h1 = (
        "PENDING — exige a execução paga V4 e, para falar de defensabilidade, anotação humana "
        "independente."
        if pending_run
        else "ver seção 4; sem referência humana só há evidência operacional."
    )
    h2 = (
        "PENDING — a comparação por idioma exige V4. Offline só há disponibilidade de sinais "
        f"(features esperadas ausentes: {missing}; o inglês usa tabela de tags, não "
        "morphologizer, então as taxas não são comparáveis entre idiomas)."
        if pending_run
        else "ver seção 4 por direção de idioma."
    )
    comparison = (
        "**PENDING** — sem chamadas pagas. Itens planejados: "
        f"{paired['paired_items_planned']}. Referência V3 nesses itens: {json.dumps(paired.get('v3_reference_on_planned_items'))}."
        if paired["status"] == "PENDING"
        else "Ver as Tabelas 1–5 logo abaixo."
    )
    executed_run = metrics["execution_status"] == "executed"
    stage_b = stage_b_sections(metrics) if executed_run else ""
    cost_line = (
        f"Gasto real C0.5.3: US$ {metrics['stage_b']['ledger']['billed_usd']:.6f} em "
        f"{metrics['stage_b']['ledger']['successful_requests']} requisições (teto autorizado US$ 0,15). "
        "Ver `budget_report.md`."
        if executed_run
        else "Gasto real C0.5.3: US$ 0,00 (nenhuma chamada). Plano: ver `budget_report.md`."
    )
    tail = (
        "\n## 10. Conclusões científicas e recomendação\n" + conclusions + "\n"
        if conclusions
        else ""
    )
    return f"""# Gate C0.5.3 — relatório experimental (V4 = V3 + spaCy)
{status}
## 1. Desenho controlado
- **Variável independente:** o campo `{st.NEW_FIELD}` no `state`. Perguntas (texto, ordem das opções), taxonomia
  `{manifest["taxonomy_version"]}`, modelo `{manifest["model"]}`, limiares 0,70/0,30, candidatos do Choice
  (≥0,15, máx. 3) e regras de decisão são **as mesmas funções do V3** (provado por `assert_controlled`).
- Regras locais de decisão (texto exato): {json.dumps(DECISION_RULES, ensure_ascii=False)}
- spaCy `{sp["pass_statistics"].get("spacy_version", manifest["spacy_version"])}`; pipelines: {json.dumps(manifest["spacy_packages"], ensure_ascii=False)}.
  Inglês usa `tagger` + `attribute_ruler` (morfologia por tabela de tags); es/fr/pt usam `morphologizer`.
- H1 (consistência/defensabilidade), H2 (menos viés anglocêntrico) e H3 (clusters estruturais) são
  **hipóteses**; nenhuma foi testada com referência humana.

## 2. spaCy offline (todos os itens elegíveis do C0.5.2)
{manifest["counts"]["items"]} itens ({manifest["counts"]["slam_items"]} SLAM + {manifest["counts"]["staple_items"]} STAPLE), {sp["segments"]} segmentos; passada: {json.dumps(sp["pass_statistics"], ensure_ascii=False)}.

{_t(lang_rows, ["idioma", "modelo", "segmentos", "analisados %", "texto curto", "parse inutilizável", "features esperadas ausentes %", "idioma suspeito"])}

Conflitos de evidência (para revisão): {sp["items_with_evidence_conflict"]}; fallback/falha: {sp["items_failed_or_fallback"]}; flags: {json.dumps(sp["quality_flags"], ensure_ascii=False)}.

## 3. Amostra pareada congelada
{sample["policy"]}

{_t(cell_rows, ["célula (trilha|status V3)", "população", "forçados", "selecionados", "peso"])}

Cobertura: {json.dumps(sample["coverage"], ensure_ascii=False)}. Seleção SHA-256 `{sample["selection_sha256"]}`.
**{sample["representativeness"]}.**

## 4. Comparação pareada V3×V4 (D)
{comparison}

{stage_b}
## 5. Descoberta open-set estrutural (H3)
- Piscina primária (out_of_taxonomy do V3): {evaluation(prim)}
- Piscina exploratória (V3 não classificado): {evaluation(expl)}
- Limitação: {prim.get("limitation")}
- Nenhum cluster aprovado; estados possíveis `candidate`/`proposed`.

## 6. Integridade SLAM/STAPLE
{json.dumps(metrics["integrity"], ensure_ascii=False)}

## 7. Custo
{cost_line}

## 8. Status das hipóteses
- **H1 (spaCy melhora consistência/defensabilidade):** {h1}
- **H2 (menos viés anglocêntrico em ES/FR/PT):** {h2}
- **H3 (clusters estruturais mais coerentes que os lexicais):** observação offline **preliminar e não confirmatória**. {h3}

## 9. Limitações
- Sem referência humana → sem precisão, recall ou superioridade pedagógica. Taxonomia provisória; scores não calibrados.
- spaCy `sm` pode errar (ex.: "Niñas" → PROPN), principalmente em textos curtos; o estado declara isso ao Jev.
- Amostra pareada sobre-representa falhas do V3; use os pesos por célula para estimativas populacionais.
- Agrupamentos estruturais são hipóteses de revisão; morfossintaxe igual não implica a mesma competência.
{tail}"""
