"""Static-prose documents of the C0.6.3 bundle (Portuguese). Numbers are injected from audited artefacts."""

from typing import Any

from buildarticle.data.c063.narrative import ci, f3, pct


def sampling_method(plan: dict[str, Any], sample: dict[str, Any]) -> str:
    s = plan["sampling"]["summary"]
    return f"""# Método de amostragem (C0.6.3)

Semente/sal determinístico: `{plan["sampling"]["salt"]}` (SHA-256 ascendente de `sal|parte|content_key`). Nenhuma saída dos protocolos novos,
nenhum outcome SLAM e nenhum rótulo histórico do braço C/B foi lido na seleção.

## 20 âncoras históricas (Estágio 1)

- População: as 200 chaves de produção do C0.6.1/C0.6.2 (Haiku v2, dois passes em cache, revalidados: 0 inválidas).
- Regra predefinida por direção (en>es, es>en, en>fr, en>pt; 5 por direção): 2 `stable_exact` (ambos os passes `classified`, conjuntos idênticos) +
  2 `unstable_classified` (ambos `classified`, conjuntos diferentes) + 1 `not_classified_in_both_passes` (status não-`classified` em pelo menos um passe);
  vagas restantes preenchidas por `unstable_classified` e depois `stable_exact`. Dentro de cada grupo, ordem ascendente de SHA-256.
- Todas as 20 âncoras no mesmo shard `s1-00`; as predições originais do braço A foram preservadas (nenhuma regeneração).

## 80 chaves novas (Estágio 2)

- Universo: {s["universe_keys"]} content keys do C0.6 (SLAM não-listening + STAPLE en>pt). Excluídas {s["excluded_keys"]} chaves que já tinham
  qualquer resultado ou linha histórica (C0.5/C0.5.1/C0.5.2/C0.5.3 label cache e requests, C0.6 pilot e passes completos, as 200 de produção) ou cujo hash canônico
  fosse um desses; elegíveis: {s["eligible_keys"]}.
- 20 por direção (en>es, es>en, en>fr, en>pt). SLAM em en>es, es>en, en>fr; STAPLE em en>pt (a direção determina o dataset).
- Dentro de cada direção: células = tercil de comprimento do alvo (cortes por direção em tokens: {s["length_tertile_cut_points"]}) × classe de pista lexical do par
  (`question`, `negation`, `subordination`, `other`; listas de palavras fixadas antes da amostragem; só superfície textual). As células são percorridas em rodízio (ordem SHA-256 do nome da célula);
  em cada visita escolhe-se o candidato do `exercise_type` menos representado até então (empate: menor SHA-256).
- Shards de execução: 80 itens ordenados por SHA-256, blocos consecutivos de 40 (`s2-00`, `s2-01`); idênticos entre braços e passes.
- Itens em ordem de `item_id` dentro do shard; mesma entrada byte-a-byte para todos os braços.

Limites: as classes de pista são heurísticas de superfície, não diagnóstico gramatical; STAPLE e SLAM diferem em comprimento (en>pt é sistematicamente mais longo).
"""


def scientific_verdict(m: dict[str, Any], dens: dict[str, int]) -> str:
    a, c = m["stage2"]["A"]["overall"], m["stage2"]["C"]["overall"]
    p = m["stage2"]["paired"]["C_vs_A"]
    s6 = m["sensitivity"]["s2"]["excluding_6_requires_definition_decision"]
    spn = m["sensitivity"]["s2"]["excluding_person_number_agreement_only"]
    ev_a = m["stage2"]["A"]["evidence"]["evidence_role_counts"]
    n_a = sum(ev_a.values())
    non_t = n_a - ev_a.get("target_reference", 0)
    dir_line = "; ".join(
        f"{d} {pct(a['exact_tagset_agreement'])} → {pct(m['stage2']['C']['by_direction'][d]['exact_tagset_agreement'])}"
        for d, a in m["stage2"]["A"]["by_direction"].items()
    )
    la = m["stage2"]["A"]["by_length_bucket"]["long(>=6)"]
    lc = m["stage2"]["C"]["by_length_bucket"]["long(>=6)"]
    len_line = (
        f"{pct(la['exact_tagset_agreement'])} → {pct(lc['exact_tagset_agreement'])} "
        f"(n={la['n_items']})"
    )
    return f"""# Veredito científico — C0.6.3 (exploratório; sem ouro humano)

## Pergunta
Simplificar o objetivo de rotulação (de "alvo pedagógico" para "conteúdo presente") aumentou a reprodutibilidade sem tornar as anotações menos defensáveis?

## Demonstrado (nos 80 itens novos, dois passes, Haiku 5.5 high, identidade só auto-relatada)
- **Reprodutibilidade maior.** Conjunto exato idêntico entre passes: {pct(a["exact_tagset_agreement"])} (A) → {pct(c["exact_tagset_agreement"])} (C); diferença pareada {100 * p["exact_diff_y_minus_x"]:+.1f} pp, IC95% bootstrap {ci(p["exact_diff_ci95"], 100, 1)}, McNemar exato p={p["mcnemar_exact_p"]:.4f} ({p["discordant_C_stable_A_unstable"]} itens só C estável vs {p["discordant_A_stable_C_unstable"]} só A estável). Jaccard médio {f3(a["jaccard_mean"])} → {f3(c["jaccard_mean"])} (Δ {p["jaccard_diff_y_minus_x"]:+.3f}, IC {ci(p["jaccard_diff_ci95"])}). Status concordante em {pct(c["status_agreement"])} dos itens em C contra {pct(a["status_agreement"])} em A.
- **O ganho não é artefato de um rótulo universal.** Projetando os dois braços nos 32 subjects fora das 6 definições `requires_definition_decision`, exato A {pct(s6["A"]["exact_tagset_agreement"])} vs C {pct(s6["C"]["exact_tagset_agreement"])}; sem `person_number_agreement`, A {pct(spn["A"]["exact_tagset_agreement"])} vs C {pct(spn["C"]["exact_tagset_agreement"])}.
- **Evidência sempre verbatim no alvo em C** (validador); em A, {non_t} de {n_a} tags citam evidência do prompt-fonte ou de ambos os lados ({pct(non_t / n_a)}), incluindo casos de atribuição ao alvo de construção só presente na fonte (C016097, C000105).
- **`none` funciona**: C usa `none` em {c["zero_tag_pass1"]} itens (os mesmos nos dois passes, advérbios de grau fora da taxonomia), sem confundi-lo com evidência insuficiente.

- **O ganho é heterogêneo.** Por direção (exato A → C): {dir_line}. Alvos longos (≥6 tokens): {len_line}. A melhora é grande nos três recortes SLAM e pequena em en>pt (STAPLE, frases mais longas e com mais rótulos por item).

## Não demonstrado / inconclusivo
- **Acurácia ou defensabilidade pedagógica**: não há ouro humano. Meu diagnóstico (IA, `AI_DIAGNOSTIC_NOT_HUMAN_GOLD`) examinou as {dens["c_only"]} atribuições que só C fez; {dens["supported"]} pareceram suportadas pelas definições congeladas, {dens["definition_dependent"]} dependem de uma decisão de definição pendente (auxiliares ingleses em `copula_auxiliary_selection`), {dens["boundary"]} são casos de fronteira e {dens["weak"]} parecem fracas ou provavelmente erradas. Revisor único, não cego ao braço.
- **Omissões de C**: das {dens["a_only"]} atribuições que só A fez, {dens["a_only_provisional_definition_decision"]} seguem decisões provisórias de definição, {dens["a_only_arm_a_error_or_source_leak"]} parecem erros de A e {dens["a_only_arguable_arm_c_omission"]} são omissões discutíveis de C (tratamento tu/você, homógrafo de tempo, verbo regido).\n- **Densidade**: tags por item {f3(a["mean_tags_per_item"])} → {f3(c["mean_tags_per_item"])} (×{c["mean_tags_per_item"] / a["mean_tags_per_item"]:.2f}). Parte é conteúdo realmente visível (pronome sujeito, artigo, plural, lugar, `present_simple`) que o protocolo antigo suprimia; parte é redundância (um mesmo sintagma com artigo + plural + gênero/número + adjetivo) e parte é efeito de definições provisórias.
- **Estágio 1** (20 âncoras selecionadas por instabilidade): o prompt novo sozinho (B) dobrou a densidade e subiu o Jaccard, mas não o conjunto exato; a taxonomia nova (C) elevou a estabilidade além de B. Efeito de taxonomia e de prompt não são separáveis causalmente (interação, n=20).

## Regressões e riscos
- C é menos estável que A em {p["discordant_A_stable_C_unstable"]} de 80 itens; as instabilidades residuais de C se concentram em `person_number_agreement`, `formal_informal_address`, `infinitive_gerund_complements`, `verb_governed` e `quantity_expressions`.
- C nunca usou `ambiguous_requires_review` nem `insufficient_source_evidence`; A o usou onde de fato havia ambiguidade (C003447, em que C é estável e provavelmente errado). A taxonomia de presença pode induzir confiança excessiva em homografias.
- Lacunas de cobertura assumidas pela leitura provisória: sujeito nulo (es/pt), artigo zero, concordância predicativa. Elas não aparecem como `none`, aparecem como ausência de rótulo.

## Limitações não resolvidas
Um único modelo/sessão; ordem e lotes idênticos nos dois passes; no Estágio 2 o braço A foi reexecutado nesta sessão (não é cache do C0.6.2), no Estágio 1 o A é cache das sessões C0.6.1/C0.6.2; identidade do modelo auto-relatada; taxonomia nova não validada por especialista; 6 definições exigem decisão do pesquisador; sem ouro humano.
"""


def linguistic_diagnostics(
    m: dict[str, Any], cases: list[dict[str, Any]], dens: dict[str, int]
) -> str:
    lines = [
        "# Diagnóstico linguístico (AI_DIAGNOSTIC_NOT_HUMAN_GOLD)",
        "",
        "Diagnóstico de Sonnet 5.5 depois do congelamento dos protocolos e da amostra; nada aqui altera regras, limiares ou taxonomia. Não é ouro humano.",
        "",
        "## Respostas às sete perguntas",
        "",
        "1. **Haiku reconhece vários conteúdos legítimos onde o protocolo antigo selecionava um?** Sim, de forma estável: em C os mesmos conjuntos de 3–8 rótulos se repetem nos dois passes (ex.: C003738, 7 rótulos idênticos; A dava 2).",
        f"2. **Os rótulos adicionais têm evidência observável?** Todas as {dens['c_only']} atribuições exclusivas de C têm trecho verbatim no alvo (validador). Julguei {dens['supported']} suportadas pelas definições, {dens['definition_dependent']} dependentes da decisão sobre auxiliares ingleses, {dens['boundary']} de fronteira (complemento oracional, `verb_governed` com `con`, `cada`) e {dens['weak']} fracas ou prováveis erros (C003447 `present_simple` em homógrafo; C013255 concordância de adjetivo invariável).",
        f"2b. **E o que só A atribuiu ({dens['a_only']} atribuições)?** {dens['a_only_provisional_definition_decision']} decorrem de decisões provisórias de definição (concordância só com artigo, sujeito nulo/impessoal, ustedes plural), {dens['a_only_arm_a_error_or_source_leak']} parecem erros de A (interrogativa embutida tratada como pergunta; evidência vinda do prompt) e {dens['a_only_arguable_arm_c_omission']} são omissões discutíveis de C (tratamento tu/você em C001654, C010250 e C020310; `past_simple` de C003447; `atender a`; `fui surfar`; `So am I`).",
        "3. **Categorias antes instáveis agora reproduzem mais?** Sim: `present_simple`, `articles`, `negation`, `modal_verbs`, `places` e `formulaic_expressions` têm reprodutibilidade por subject 1,0 em C (ver `comparisons/per_subject_stability.csv`). `person_number_agreement` (0,89 com 53 itens na união), `formal_informal_address`, `infinitive_gerund_complements`, `verb_governed` e `quantity_expressions` seguem instáveis ou com denominador pequeno.",
        "4. **Construções só da fonte ainda são atribuídas ao alvo?** Em A, sim (19 de 257 tags com evidência não só do alvo; C016097, C000105 no Estágio 1). Em C não há evidência do prompt como prova por contrato; o único caso em que a fonte deveria ter desambiguado, C003447, foi decidido contra a fonte.",
        "5. **A taxonomia cria contradições?** Sim. Seis definições ficaram `requires_definition_decision`: quatro por contradição interna ou ausência de trecho verbatim (`gender_number_agreement`: definição vs exemplo negativo; `copula_auxiliary_selection`: escopo inglês vs exemplo negativo; `subject_pronouns`: omissão não tem trecho; `articles`: artigo zero não tem trecho) e duas por prevalência/sobreposição (`person_number_agreement`, `infinitive_gerund_complements`).",
        f"6. **A remoção do limite de 5 causa proliferação?** A média sobe de {f3(m['stage2']['A']['overall']['mean_tags_per_item'])} para {f3(m['stage2']['C']['overall']['mean_tags_per_item'])} tags/item, máximo {m['stage2']['C']['overall']['max_tags_in_item']} (A: {m['stage2']['A']['overall']['max_tags_in_item']}); nenhum item perto dos 38 possíveis. Aumento é principalmente conteúdo realmente presente, mas há redundância entre rótulos que descrevem o mesmo sintagma.",
        "7. **`none` funciona?** Nos dois itens fora da taxonomia (Très tôt, Muy lejos) C deu `none` em ambos os passes; A deu `out_of_taxonomy` nos dois passes para Muy lejos, mas alternou entre `insufficient_source_evidence` e `out_of_taxonomy` para Très tôt. Porém `none` é raro (2,5%) e C rotulou sentenças cujo único conteúdo era uma cópula (C013561, C015420), onde a lacuna da taxonomia fica escondida por um rótulo trivial.",
        "",
        "## Casos (28) com saídas brutas",
        "",
    ]
    for c in cases:
        lines += [
            f"### {c['item_alias']} — {c['direction']} ({c['dataset']}, {c['stage']}, {c['category']})",
            f"- Prompt: {c['prompt']} | Alvo: {c['target_reference']}",
        ]
        for k in sorted(k for k in c if k.startswith("arm_") and not k.endswith("_evidence")):
            lines.append(f"- {k}: {c[k]}")
        lines += [
            f"- O que mudou: {c['what_changed']}",
            f"- O que continua instável: {c['what_remained_unstable']}",
            f"- Avaliação (IA): {c['sonnet_diagnostic_assessment']}",
            f"- Incerteza: {c['remaining_uncertainty']}",
            f"- Pergunta ao ChatGPT: {c['question_for_chatgpt']}",
            "",
        ]
    return "\n".join(lines)


def operational(summary: dict[str, Any]) -> str:
    ck = summary["checks"]
    return f"""# Compatibilidade operacional com o SLAM (somente leitura)

Projeção demonstrativa de `student × subject × tempo` a partir dos rótulos do braço C (rótulos presentes nos dois passes, `stable_two_pass`) e do histórico SLAM original.
Não treina P, não faz engenharia de atributos, não infere conhecimento do aluno, não toca nos arquivos de eventos, no banco de identidade nem em `split-v1`.

## Resultado
- Itens SLAM novos rotulados: {summary["labelled_slam_items_in_sample"]} (60 dos 80; 20 STAPLE não têm histórico de aluno).
- Eventos SLAM originais que apontam para esses itens: {summary["events_matched_to_labelled_items"]} (alunos distintos: {summary["distinct_students_with_matched_events"]}).
- Fatia de demonstração: {summary["slice_students"]} alunos, {summary["slice_events"]} eventos, {summary["slice_projection_rows"]} linhas de índice ({summary["multilabel_multiplicity_rows_per_event"]} subjects por evento).
- Contagem por `split-v1` dos eventos casados: {summary["project_split_v1_counts_matched_events"]}. Partições oficiais do SLAM: {summary["slam_official_partition_counts_matched_events"]} (não são o split do projeto).

## Invariantes verificados
{chr(10).join(f"- `{k}`: **{'OK' if v else 'FALHOU'}**" for k, v in ck.items())}

## Contrato recomendado
- Tabela `item_subject_index(canonical_item_hash, subject_id, label_tier, taxonomy_version, protocol_version)`; o evento original continua sendo **um** registro.
- Uma linha de visão `(student, subject, tempo)` é uma entrada de índice, não uma observação: peso estatístico por evento original, nunca por linha. Um evento com k subjects aparece em k visões com o mesmo outcome.
- IDs de aluno e de evento neste export são aliases por hash com sal; os IDs brutos ficam só no repositório.
- Só existem rótulos para as chaves classificadas; o restante do corpus continua sem rótulo (nenhuma classificação em larga escala foi feita).
"""


def jev_feasibility(plan: dict[str, Any]) -> str:
    two = 2 * plan["pessimistic_usd"]
    return f"""# Viabilidade do Jev Noul-flat com a taxonomia de presença (SOMENTE PLANO, nenhuma chamada)

**Nenhuma chamada Jev, paga ou de sonda, foi feita. `authorized = false`.** Resultados V3 antigos não são reaproveitados.

## O Noul-flat existente serve?
O ablation `flat_request` do C0.5.2 usa uma pergunta Noul por subject, mas o texto pergunta se a competência é *observavelmente exercida e não incidental* — um portão pedagógico.
Para o contrato de presença foi escrito (offline, `jevplan.py`) outro enunciado: «o `target_reference` realiza o conteúdo X como definido aqui?», com critérios `true` = regra positiva + exemplos e
`false` = regra negativa + contraexemplos, tirados da taxonomia congelada `{plan["taxonomy_version"]}`. Sem Choice, sem portão de domínio. O contrato System One continua sendo
`model`, `state`, `questions` (a taxonomia viaja nas perguntas, não no estado). Limiares herdados (≥0,70 presente; ≤0,30 ausente) **não foram recalibrados** para presença.

## Plano proposto (modelo `{plan["model_id"]}`, protocolo `{plan["protocol_version"]}`)
| Campo | Valor |
|---|---|
| itens | {plan["n_items"]} (9 por direção, ordem SHA-256 independente de saídas) |
| requisições esperadas / máximas | {plan["expected_requests"]} / {plan["maximum_requests"]} (inclui 10% de retentativas) |
| perguntas por requisição | {min(r["n_questions"] for r in plan["requests"])}–{max(r["n_questions"] for r in plan["requests"])} |
| tokens esperados / pessimistas | {plan["estimated_tokens"]:,} / {plan["pessimistic_tokens"]:,} |
| US$ esperado / pessimista | {plan["expected_usd"]:.4f} / {plan["pessimistic_usd"]:.4f} |
| máximo pessimista com retentativas | US$ {plan["maximum_pessimistic_usd_with_retries"]:.4f} |
| teto proposto (×1,5, arredondado) | US$ {plan["hard_budget_proposal_usd"]:.2f} |
| fingerprint do plano | `{plan["plan_fingerprint"]}` |

Opcional: uma segunda realização independente do mesmo plano dobraria o custo pessimista para ~US$ {two:.4f}; ela é necessária para medir a variabilidade do Jev, que o C0.6.2 mostrou ser a principal lacuna.

## Avaliação
- **Custo não é o gargalo**; o gargalo é decidir se o Noul de presença é um controle útil sem ouro humano: o Noul não foi calibrado para presença e uma realização por item não mede variabilidade.
- Só faz sentido se o braço C se mostrar promissor e se houver anotação humana cega: os 36 itens do plano são um subconjunto dos 40 de `review/blind_human_review.csv` (mesma chave de ordenação), para comparar Jev, Haiku e humano.
- Recomendação: aprovar separadamente, depois de decidir as 6 definições `requires_definition_decision`, porque mudá-las muda as perguntas Noul (e portanto o fingerprint).
"""


def cost_report(batches: list[dict[str, Any]]) -> str:
    tok = sum(b["usage"].get("subagent_tokens", 0) for b in batches)
    dur = sum(b["usage"].get("duration_ms", 0) for b in batches)
    rows = "\n".join(
        f"| {b['pass_id']} | {b['shard']} | {b['attempt']} | {b['n_items']} | {b['n_valid']} | {b['n_invalid']} | {b['usage'].get('subagent_tokens', 0):,} | {b['usage'].get('duration_ms', 0) / 1000:.0f} |"
        for b in batches
    )
    return f"""# Custos e cotas (C0.6.3)

## Haiku (assinatura; sem cobrança de API)
Execução por delegação nativa `Agent` com `model=haiku`, `effort=high`, em primeiro plano. A MCP do T3 Code (`t3-code`) não conectou neste ambiente, como nos experimentos anteriores.
Identidade do modelo: os workers se declararam `claude-haiku-5-5`; o harness não expõe o ID, então permanece **auto-relatada, não verificada**.

- Invocações de worker: {len(batches)} (12 planejadas + 2 retentativas de itens inválidos).
- Itens-classificação novos: 400 (80 Estágio 1 + 320 Estágio 2), todos ingeridos e válidos ao final (`failed_*` = 0).
- `subagent_tokens` somados: {tok:,}; duração somada dos workers: {dur / 60000:.1f} min.
- Nenhum limite de cota foi atingido; nada foi estimado em US$ (a assinatura não fatura por token).

| pass_id | shard | tentativa | itens | válidos | inválidos | subagent_tokens | s |
|---|---|---|---|---|---|---|---|
{rows}

## Jev / API paga
- Chamadas Jev (pagas ou sonda): **0**. Gasto novo: **US$ 0,00**.
- Chamadas à API Anthropic fora da assinatura: **0**.
"""
