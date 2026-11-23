# C0.6.3 — Rotulação linguística por presença: relatório (gerado)

> Resumo da execução; as análises completas estão em `analysis/`. Todos os números vêm de `analysis/metrics.json`.

## A. Execução
Plano `c461e3634db9…`, 12 runs Haiku + 2 retentativas, 400 classificações-item (80 Estágio 1 + 320 Estágio 2), 1,458,476 subagent_tokens, 0 chamadas Jev, 0 US$. Modelo auto-relatado `claude-haiku-5-5` (não verificado).

## B. Taxonomia
`linguistic-presence-c063-v1`: 38 IDs e 11 domínios idênticos aos da taxonomia original; status de representabilidade: {'operational': 22, 'operational_with_caveat': 10, 'requires_definition_decision': 6}. Definições que exigem decisão: verb_forms.person_number_agreement, verb_forms.copula_auxiliary_selection, noun_phrase.gender_number_agreement, determiners.articles, pronouns.subject_pronouns, clause_structure.infinitive_gerund_complements.

## C. Estágio 1 (20 âncoras, exploratório)
Exato A/B/C: 45.0% / 45.0% / 85.0%; Jaccard 0.592 / 0.834 / 0.965; tags/item 1.575 / 3.625 / 3.875.

## D. Estágio 2 (80 itens novos; A vs C)
Exato 53.8% → 78.8% (Δ +25.0 pp, IC [11.2; 37.5], McNemar p=0.0008); Jaccard 0.744 → 0.950; tags/item 1.606 → 3.731; `none`/`out_of_taxonomy` p1/p2: A 4/6, C 2/2.

## E. Hipótese principal
Ver `analysis/scientific_verdict.md`: reprodutibilidade claramente maior (demonstrada, exploratória, sem ouro humano), densidade ×2.32; defensabilidade não medida por humano.

## F. Diagnóstico linguístico
28 casos com saídas brutas em `review/ai_diagnostic_cases.jsonl` e `analysis/linguistic_diagnostics.md`.

## H. Operacional
34 eventos / 67 linhas de índice em 5 alunos; todos os invariantes OK = True.

## I. Custos
Haiku: assinatura, sem custo de API; Jev: 0 chamadas. Plano Noul-flat (não executado): 36 itens, US$ 0.0126 esperado / 0.0205 pessimista, teto proposto US$ 0.04.

## J. Recomendação
Revisar as 6 definições `requires_definition_decision` e rodar um pequeno teste adicional, em paralelo à anotação humana cega (`review/blind_human_review.csv`) antes de qualquer decisão de escala. Não aprovar classificação do corpus completo.
