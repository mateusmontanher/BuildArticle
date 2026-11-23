# Gate C0.5.3 — relatório experimental (V4 = V3 + spaCy)

> **Status: PARCIAL — IMPLEMENTAÇÃO OFFLINE COMPLETA; INFERÊNCIA PAGA NÃO AUTORIZADA.** A comparação V3×V4 está **PENDING**: nenhum resultado V4 existe e nenhum foi simulado.

## 1. Desenho controlado
- **Variável independente:** o campo `linguistic_analysis` no `state`. Perguntas (texto, ordem das opções), taxonomia
  `pedagogical-hierarchical-c0.5.2-v1`, modelo `jev-1.14.0`, limiares 0,70/0,30, candidatos do Choice
  (≥0,15, máx. 3) e regras de decisão são **as mesmas funções do V3** (provado por `assert_controlled`).
- Regras locais de decisão (texto exato): "Choice proposes: top domain plus every domain with probability >= 0.15 (max 3). Noul verifies: >= 0.70 affirms, <= 0.30 rejects, between = uncertain. Only affirmed candidate domains go to stage 2, which repeats the rule for subdomains. classified = at least one validated subdomain; out_of_taxonomy = every domain (or every subdomain of the affirmed domain) rejected while any_competency >= 0.70; any uncertainty, Choice/Noul disagreement or no competency signal = ambiguous_requires_review. insufficient_source_evidence is decided by C0 identity before any request. Scores are not calibrated probabilities of pedagogical correctness."
- spaCy `3.8.18`; pipelines: {"en": "en_core_web_sm 3.8.0", "es": "es_core_news_sm 3.8.0", "fr": "fr_core_news_sm 3.8.0", "pt": "pt_core_news_sm 3.8.0"}.
  Inglês usa `tagger` + `attribute_ruler` (morfologia por tabela de tags); es/fr/pt usam `morphologizer`.
- H1 (consistência/defensabilidade), H2 (menos viés anglocêntrico) e H3 (clusters estruturais) são
  **hipóteses**; nenhuma foi testada com referência humana.

## 2. spaCy offline (todos os itens elegíveis do C0.5.2)
398 itens (348 SLAM + 50 STAPLE), 796 segmentos; passada: {"segments_total": 796, "cache_hits": 796, "computed": 0, "newly_stored": 0, "cache_hit_rate": 1.0, "seconds_computing": 0.0, "seconds_per_computed_segment": null, "computed_by_language": {}, "batch_size": 32, "spacy_version": "3.8.18"}.

| idioma | modelo | segmentos | analisados % | texto curto | parse inutilizável | features esperadas ausentes % | idioma suspeito |
|---|---|---|---|---|---|---|---|
| en | True | 398 | 100.0 | 117 | 0 | 3.1156 | 0 |
| es | True | 214 | 100.0 | 57 | 0 | 15.4545 | 1 |
| fr | True | 134 | 100.0 | 60 | 0 | 13.9456 | 0 |
| pt | True | 50 | 100.0 | 0 | 0 | 2.6786 | 0 |

Conflitos de evidência (para revisão): 3; fallback/falha: 0; flags: {"conflict:negation_differs_between_source_and_reference": 3, "source_prompt:language_suspect_mismatch": 1, "source_prompt:partial_short_text": 116, "source_prompt:unspecified_features": 96, "target_reference:partial_short_text": 118, "target_reference:unspecified_features": 48}.

## 3. Amostra pareada congelada
Population: items with a complete cached V3 decision and a usable spaCy analysis of both roles. Cells = track x V3 status. Forced inclusion: the 68 C0.5/C0.5.1 anchors (V1/V2/V3 history), every out_of_taxonomy item and every STAPLE item (50, train partition). Remaining quota per cell = ceil(rate x cell size) with rate out_of_taxonomy 1.0, ambiguous 0.6, classified 0.4, filled by SHA-256-ordered round robin over groups of modality x short expression x multilabel x target-tense class. No V4 output, student outcome or score is used. The sample deliberately over-represents V3 failures, so its raw coverage is NOT representative; inverse-inclusion weights per cell are provided for population-level estimates.

| célula (trilha|status V3) | população | forçados | selecionados | peso |
|---|---|---|---|---|
| en_es|ambiguous_requires_review | 69 | 12 | 42 | 1.642857 |
| en_es|classified | 92 | 22 | 37 | 2.486486 |
| en_es|out_of_taxonomy | 10 | 10 | 10 | 1.0 |
| en_pt|ambiguous_requires_review | 2 | 2 | 2 | 1.0 |
| en_pt|classified | 48 | 48 | 48 | 1.0 |
| fr_en|ambiguous_requires_review | 20 | 6 | 12 | 1.666667 |
| fr_en|classified | 108 | 24 | 44 | 2.454545 |
| fr_en|out_of_taxonomy | 6 | 6 | 6 | 1.0 |

Cobertura: {"by_track": {"en_es": 89, "en_pt": 50, "fr_en": 62}, "by_v3_status": {"ambiguous_requires_review": 56, "classified": 129, "out_of_taxonomy": 16}, "by_modality": {"reverse_translate": 88, "translation": 50, "reverse_tap": 63}, "short_expressions": 100, "multilabel_v3": 47, "by_target_tense_class": {"present": 88, "unspecified": 5, "no_verb": 82, "nonfinite_only": 11, "future": 5, "past": 10}, "anchors": 68}. Seleção SHA-256 `eff007652536551d0c2dbea4375fd8585e0fb0d6b5a70200daa984cb2a83765d`.
**NOT representative of the 355-item V3 population (failures are over-sampled); use cell weights.**

## 4. Comparação pareada V3×V4 (D)
**PENDING** — sem chamadas pagas. Itens planejados: 201. Referência V3 nesses itens: {"classified": 129, "ambiguous": 56, "out_of_taxonomy": 16}.

## 5. Descoberta open-set estrutural (H3)
- Piscina primária (out_of_taxonomy do V3): 16 itens; estrutural: 4 clusters, 1 ruído, silhouette estrutural 0.5871; baseline lexical V3 nos mesmos itens: 2 clusters, silhouette estrutural 0.3962; ARI entre partições 0.3109; itens com dica de construção de categoria existente 14 (só presença de palavra funcional: 2).
- Piscina exploratória (V3 não classificado): 107 itens; estrutural: 3 clusters, 16 ruído, silhouette estrutural 0.3176; baseline lexical V3 nos mesmos itens: 7 clusters, silhouette estrutural 0.0466; ARI entre partições 0.1726; itens com dica de construção de categoria existente 103 (só presença de palavra funcional: 3).
- Limitação: Similar morphosyntax is not the same competency; groups are hypotheses for human review and never enter the taxonomy. Construction hints map signals to EXISTING domains for diagnosis only (they are not classifications) and presence-only hints (a determiner, pronoun or preposition merely occurs) are reported separately because almost every sentence has one. Small samples make cluster boundaries unstable.
- Nenhum cluster aprovado; estados possíveis `candidate`/`proposed`.

## 6. Integridade SLAM/STAPLE
{"slam_events": 706, "slam_events_equal_c052_cohort": true, "slam_events_chronology_ok": true, "slam_students": 10, "slam_events_without_canonical_item_hash_insufficient_source_evidence": 233, "slam_event_outcomes_sent_to_spacy_or_jev": false, "slam_events_reclassified_per_occurrence": false, "item_level_labels_shared_by_all_occurrences": true, "multilabel_preserved_as_all_tags": true, "offline_training_subject_produced_in_c053": false, "target_content_reconstructed": false, "staple_items": 50, "staple_partition": ["train"], "staple_accepted_translations_unchanged": true, "staple_accepted_translations_individually_analysed": false, "staple_designated_reference_rule": "first accepted translation, in the canonical (sorted) payload order, that contains no digit (digits carry no morphology); the first one if every variant contains a digit. Only a designated example of the translation direction, not the canonical or only correct answer.", "staple_student_histories_invented": false, "staple_retrieval_v3_tags": {"questions_with_tags": 50, "subdomains_retrievable": 31, "pt_applicable_subdomains_without_items": ["clause_structure.infinitive_gerund_complements", "clause_structure.passive_voice", "determiners.articles", "determiners.quantity_expressions", "negation.negative_polarity_words", "noun_phrase.adjective_placement", "verb_forms.copula_auxiliary_selection"], "missing_subdomain_handling": "missing", "explicit_parent_fallback_example": "fallback_available", "lesson_duplicate_check": {"multilabel_questions": 31, "duplicates_in_lesson": 0, "lesson_targets": ["lexical_phraseology.numbers_dates_time", "prepositions.verb_governed"], "exercise_ids_used": 6}}, "staple_retrieval_v4_tags": {"status": "no tags available for this protocol"}, "label_conventions": "UI correct=1; P Y_error=1 means error; explicit conversions in c053.response; nonmatch = not_in_known_set", "v1_v2_v3_cache_rows_modified_by_c053": 0}

## 7. Custo
Gasto real C0.5.3: US$ 0,00 (nenhuma chamada). Plano: ver `budget_report.md`.

## 8. Status das hipóteses
- **H1 (spaCy melhora consistência/defensabilidade):** PENDING — exige a execução paga V4 e, para falar de defensabilidade, anotação humana independente.
- **H2 (menos viés anglocêntrico em ES/FR/PT):** PENDING — a comparação por idioma exige V4. Offline só há disponibilidade de sinais (features esperadas ausentes: en 3.1156%, es 15.4545%, fr 13.9456%, pt 2.6786%; o inglês usa tabela de tags, não morphologizer, então as taxas não são comparáveis entre idiomas).
- **H3 (clusters estruturais mais coerentes que os lexicais):** observação offline **preliminar e não confirmatória**. Piscina primária (n=16): tamanhos dos clusters estruturais [5, 4, 3, 3]; silhouette no espaço lexical 0.2216 (estrutural) vs 0.1994 (lexical V3); clusters estruturais marcados como apenas-tópico: 2. Piscina exploratória (n=107): tamanhos dos clusters estruturais [77, 8, 6]; silhouette no espaço lexical 0.033 (estrutural) vs 0.0412 (lexical V3); clusters estruturais marcados como apenas-tópico: 0. A coerência estrutural maior no espaço estrutural é em parte circular (o agrupamento otimiza esse espaço) e não há critério independente de competência; um cluster que domina a piscina indica baixo poder discriminativo. Não há base para afirmar superioridade.

## 9. Limitações
- Sem referência humana → sem precisão, recall ou superioridade pedagógica. Taxonomia provisória; scores não calibrados.
- spaCy `sm` pode errar (ex.: "Niñas" → PROPN), principalmente em textos curtos; o estado declara isso ao Jev.
- Amostra pareada sobre-representa falhas do V3; use os pesos por célula para estimativas populacionais.
- Agrupamentos estruturais são hipóteses de revisão; morfossintaxe igual não implica a mesma competência.
