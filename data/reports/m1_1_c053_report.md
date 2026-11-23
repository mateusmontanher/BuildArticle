# Gate C0.5.3 — relatório experimental (V4 = V3 + spaCy)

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
Ver as Tabelas 1–5 logo abaixo.

### 4.1 Resultados V3×V4 (itens idênticos, resultados reais)

**Tabela 1 — Comparação agregada** (V3 | V4)

| métrica | V3 | V4 |
|---|---|---|
| Itens planejados | 201 |  |
| Itens V4 concluídos | 201 |  |
| Classificados (%) | 64.1791 | 64.1791 |
| Ambíguos (%) | 27.8607 | 31.3433 |
| Fora da taxonomia (%) | 7.9602 | 4.4776 |
| Multilabel (%) | 23.3831 | 19.9005 |
| Classificados ponderados à população (%) | 69.8592 | 69.2546 |

Concordância: domínio {"both_without_tags": 61, "exact": 74, "partial": 37, "abstention_to_classification": 11, "disjoint": 7, "classification_to_abstention": 11}; subdomínio {"both_without_tags": 61, "exact": 69, "partial": 40, "abstention_to_classification": 11, "disjoint": 9, "classification_to_abstention": 11}; Jaccard médio quando há tag 0.6312. Teste de sinais exato (descritivo): {"v4_gains_classification": 11, "v4_loses_classification": 11, "exact_sign_test_p_descriptive": 1.0}. Conjuntos de tags entre itens classificados nos dois: {"items_classified_in_both": 118, "subdomain_tag_set_relation": {"exact": 69, "superset_added_only": 12, "subset_removed_only": 20, "partial_overlap": 8, "disjoint": 9}, "domain_set_relation": {"exact": 74, "partial": 37, "disjoint": 7}, "tags_added_by_v4_total_occurrences": 47, "tags_removed_by_v4_total_occurrences": 62, "most_added": [["verb_forms.person_number_agreement", 10], ["pronouns.subject_pronouns", 9], ["prepositions.preposition_article_contraction", 5], ["noun_phrase.gender_number_agreement", 4], ["noun_phrase.plural_formation", 3], ["determiners.articles", 3], ["tense_aspect.present_simple", 2], ["prepositions.place_time_direction", 2]], "most_removed": [["verb_forms.person_number_agreement", 6], ["modality_mood.modal_verbs", 5], ["pronouns.subject_pronouns", 4], ["determiners.possessives", 4], ["pronouns.formal_informal_address", 4], ["determiners.articles", 3], ["noun_phrase.plural_formation", 3], ["prepositions.place_time_direction", 3]], "multilabel_items_v3": 47, "multilabel_items_v4": 40, "mean_tags_per_classified_v3": 1.512, "mean_tags_per_classified_v4": 1.395}.

**Tabela 2 — Matriz de transição** (linhas V3, colunas V4; cada item uma vez)

|  | V4 classified | V4 ambiguous | V4 out_of_taxonomy | V4 incomplete |
|---|---|---|---|---|
| V3 classified | 118 | 11 | 0 | 0 |
| V3 ambiguous | 9 | 45 | 2 | 0 |
| V3 out_of_taxonomy | 2 | 7 | 7 | 0 |

**Tabela 3 — Por trilha e direção** (V3 → V4)

| grupo | concluídos | classified | ambiguous | out_of_taxonomy | status mudou | tags idênticas |
|---|---|---|---|---|---|---|
| en_es | 89 | 37 → 41 | 42 → 41 | 10 → 7 | 13 | 73 |
| en_pt | 50 | 48 → 43 | 2 → 7 | 0 → 0 | 7 | 15 |
| fr_en | 62 | 44 → 45 | 12 → 15 | 6 → 2 | 11 | 42 |
| dir en>fr | 62 | 44 → 45 | 12 → 15 | 6 → 2 | 11 | 42 |
| dir en>pt | 50 | 48 → 43 | 2 → 7 | 0 → 0 | 7 | 15 |
| dir es>en | 89 | 37 → 41 | 42 → 41 | 10 → 7 | 13 | 73 |

**Tabela 4 — Principais regressões** (V3 classificava)

| item | tipo | tags V3 | tags V4 | texto curto |
|---|---|---|---|---|
| slam-125 | v4_ambiguous | noun_phrase.adjective_placement | (sem tags: ambiguous_requires_review) | True |
| slam-212 | v4_ambiguous | determiners.articles | (sem tags: ambiguous_requires_review) | False |
| slam-232 | v4_ambiguous | noun_phrase.gender_number_agreement | (sem tags: ambiguous_requires_review) | False |
| slam-290 | v4_ambiguous | verb_forms.person_number_agreement | (sem tags: ambiguous_requires_review) | True |
| slam-316 | v4_ambiguous | determiners.quantity_expressions, lexical_phraseology.formulaic_expressions | (sem tags: ambiguous_requires_review) | False |
| staple-008 | v4_ambiguous | pronouns.subject_pronouns, tense_aspect.present_simple | (sem tags: ambiguous_requires_review) | False |
| staple-013 | v4_ambiguous | modality_mood.modal_verbs | (sem tags: ambiguous_requires_review) | False |
| staple-016 | v4_ambiguous | tense_aspect.past_simple | (sem tags: ambiguous_requires_review) | False |
| staple-029 | v4_ambiguous | pronouns.subject_pronouns, tense_aspect.present_progressive | (sem tags: ambiguous_requires_review) | False |
| staple-040 | v4_ambiguous | modality_mood.modal_verbs, prepositions.place_time_direction, prepositions.preposition_article_contraction, pronouns.formal_informal_address | (sem tags: ambiguous_requires_review) | False |
| staple-050 | v4_ambiguous | modality_mood.modal_verbs | (sem tags: ambiguous_requires_review) | False |
| slam-039 | tags_replaced | lexical_phraseology.formulaic_expressions, noun_phrase.adjective_placement | determiners.articles, lexical_phraseology.formulaic_expressions | False |
| slam-121 | tags_replaced | verb_forms.person_number_agreement | pronouns.subject_pronouns | True |
| slam-142 | tags_replaced | questions.yes_no_questions | lexical_phraseology.formulaic_expressions | False |

**Tabela 5 — Execução financeira**

| campo | valor |
|---|---|
| authorized_ceiling_usd | 0.15 |
| requests_recorded | 381 |
| successful_requests | 381 |
| failed_requests | 0 |
| uncertain_charges | 0 |
| max_requests_authorized | 402 |
| input_tokens | 1747951 |
| output_tokens | 118214 |
| tokens_reconcile_with_responses | True |
| billed_usd | 0.073413942 |
| billed_equals_tokens_x_price | True |
| remaining_budget_usd | 0.076586058 |
| duplicate_item_stage_requests | 0 |
| items_with_at_least_one_request | 201 |
| planned_items | 201 |
| reservation_overruns | 0 |
| retries | 0 |

Proximidade dos limiares: {"v3_within_0.05_of_0.70": 136, "v4_within_0.05_of_0.70": 130, "v3_within_0.05_of_0.30": 115, "v4_within_0.05_of_0.30": 84}. Consistência entre modalidades: {"pairs": 16, "v3_identical_tags": 15, "v4_identical_tags": 13}.

### Open-set com os resultados reais do V4
{"v3_oot_items": 16, "v4_status_of_v3_oot": {"classified": 2, "out_of_taxonomy": 7, "ambiguous": 7}, "v4_tags_assigned_to_v3_oot": [["questions.wh_questions", 1], ["pronouns.subject_pronouns", 1]], "still_out_of_taxonomy": ["slam-023", "slam-026", "slam-034", "slam-110", "slam-176", "slam-194", "slam-260"], "clusters_with_v4_outcome": {"primary_pool_out_of_taxonomy": {"clusters": [{"family": "structural", "candidate_id": "scand-001", "members": ["slam-008", "slam-176", "slam-200", "slam-321"], "size": 4, "v4_status": {"classified": 1, "out_of_taxonomy": 1, "ambiguous": 2}, "top_v4_tags": [["questions.wh_questions", 1]], "review_status": "candidate", "apparent_topic_only": true}, {"family": "structural", "candidate_id": "scand-002", "members": ["slam-023", "slam-034", "slam-260"], "size": 3, "v4_status": {"out_of_taxonomy": 3}, "top_v4_tags": [], "review_status": "candidate", "apparent_topic_only": true}, {"family": "structural", "candidate_id": "scand-003", "members": ["slam-026", "slam-082", "slam-110"], "size": 3, "v4_status": {"out_of_taxonomy": 2, "ambiguous": 1}, "top_v4_tags": [], "review_status": "candidate", "apparent_topic_only": false}, {"family": "structural", "candidate_id": "scand-004", "members": ["slam-073", "slam-083", "slam-156", "slam-297", "slam-325"], "size": 5, "v4_status": {"ambiguous": 4, "classified": 1}, "top_v4_tags": [["pronouns.subject_pronouns", 1]], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-001", "members": ["slam-008", "slam-176", "slam-200", "slam-321"], "size": 4, "v4_status": {"classified": 1, "out_of_taxonomy": 1, "ambiguous": 2}, "top_v4_tags": [["questions.wh_questions", 1]], "review_status": "candidate", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-002", "members": ["slam-023", "slam-026", "slam-034", "slam-073", "slam-082", "slam-083", "slam-260", "slam-297"], "size": 8, "v4_status": {"out_of_taxonomy": 4, "ambiguous": 4}, "top_v4_tags": [], "review_status": "proposed", "apparent_topic_only": false}], "noise_items": 1, "noise_v4_status": {"out_of_taxonomy": 1}}, "exploratory_pool_v3_not_classified": {"clusters": [{"family": "structural", "candidate_id": "scand-001", "members": ["slam-004", "slam-014", "slam-017", "slam-022", "slam-024", "slam-042", "slam-051", "slam-056", "slam-058", "slam-059", "slam-060", "slam-062", "slam-063", "slam-066", "slam-070", "slam-073", "slam-074", "slam-079", "slam-083", "slam-084", "slam-089", "slam-092", "slam-097", "slam-098", "slam-104", "slam-129", "slam-132", "slam-134", "slam-138", "slam-143", "slam-149", "slam-152", "slam-156", "slam-158", "slam-162", "slam-165", "slam-166", "slam-169", "slam-170", "slam-177", "slam-183", "slam-186", "slam-190", "slam-197", "slam-202", "slam-204", "slam-209", "slam-217", "slam-218", "slam-228", "slam-229", "slam-241", "slam-243", "slam-250", "slam-254", "slam-258", "slam-264", "slam-265", "slam-267", "slam-271", "slam-276", "slam-279", "slam-285", "slam-295", "slam-297", "slam-298", "slam-306", "slam-315", "slam-318", "slam-319", "slam-325", "slam-326", "slam-327", "slam-329", "slam-338", "staple-028", "staple-030"], "size": 77, "v4_status": {"ambiguous": 35, "not_in_paired_sample": 32, "classified": 10}, "top_v4_tags": [["pronouns.subject_pronouns", 5], ["verb_forms.person_number_agreement", 3], ["determiners.articles", 1]], "review_status": "proposed", "apparent_topic_only": false}, {"family": "structural", "candidate_id": "scand-002", "members": ["slam-023", "slam-034", "slam-175", "slam-195", "slam-240", "slam-260", "slam-261", "slam-312"], "size": 8, "v4_status": {"out_of_taxonomy": 3, "ambiguous": 4, "not_in_paired_sample": 1}, "top_v4_tags": [], "review_status": "proposed", "apparent_topic_only": false}, {"family": "structural", "candidate_id": "scand-003", "members": ["slam-026", "slam-082", "slam-108", "slam-110", "slam-223", "slam-277"], "size": 6, "v4_status": {"out_of_taxonomy": 2, "ambiguous": 4}, "top_v4_tags": [], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-001", "members": ["slam-002", "slam-008", "slam-116", "slam-176", "slam-200", "slam-240", "slam-321", "slam-342"], "size": 8, "v4_status": {"out_of_taxonomy": 2, "classified": 1, "ambiguous": 4, "not_in_paired_sample": 1}, "top_v4_tags": [["questions.wh_questions", 1]], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-002", "members": ["slam-004", "slam-014", "slam-022", "slam-023", "slam-024", "slam-026", "slam-034", "slam-051", "slam-056", "slam-058", "slam-059", "slam-066", "slam-070", "slam-073", "slam-074", "slam-079", "slam-082", "slam-083", "slam-084", "slam-092", "slam-097", "slam-098", "slam-108", "slam-129", "slam-134", "slam-149", "slam-158", "slam-170", "slam-175", "slam-186", "slam-190", "slam-217", "slam-218", "slam-224", "slam-228", "slam-229", "slam-241", "slam-243", "slam-250", "slam-258", "slam-260", "slam-261", "slam-267", "slam-271", "slam-276", "slam-279", "slam-285", "slam-295", "slam-297", "slam-298", "slam-314", "slam-315", "slam-327", "slam-329"], "size": 54, "v4_status": {"ambiguous": 25, "not_in_paired_sample": 21, "out_of_taxonomy": 4, "classified": 4}, "top_v4_tags": [["verb_forms.person_number_agreement", 1], ["determiners.articles", 1], ["pronouns.subject_pronouns", 1]], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-003", "members": ["slam-017", "slam-138", "slam-143", "slam-162", "slam-204", "slam-306", "slam-318"], "size": 7, "v4_status": {"ambiguous": 3, "not_in_paired_sample": 4}, "top_v4_tags": [], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-004", "members": ["slam-042", "slam-060", "slam-062", "slam-063", "slam-089", "slam-132", "slam-165", "slam-169", "slam-177", "slam-197", "slam-202", "slam-209", "slam-223", "slam-254", "slam-265", "slam-277", "slam-319", "slam-338"], "size": 18, "v4_status": {"ambiguous": 11, "classified": 2, "not_in_paired_sample": 5}, "top_v4_tags": [["pronouns.subject_pronouns", 2]], "review_status": "proposed", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-005", "members": ["slam-047", "slam-067", "slam-195", "slam-312"], "size": 4, "v4_status": {"ambiguous": 4}, "top_v4_tags": [], "review_status": "candidate", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-006", "members": ["slam-150", "slam-194", "slam-245"], "size": 3, "v4_status": {"ambiguous": 1, "out_of_taxonomy": 1, "not_in_paired_sample": 1}, "top_v4_tags": [], "review_status": "candidate", "apparent_topic_only": false}, {"family": "lexical_v3", "candidate_id": "cand-007", "members": ["slam-152", "slam-156", "slam-166", "slam-183", "slam-325", "slam-326"], "size": 6, "v4_status": {"classified": 3, "ambiguous": 2, "not_in_paired_sample": 1}, "top_v4_tags": [["pronouns.subject_pronouns", 2], ["verb_forms.person_number_agreement", 1]], "review_status": "proposed", "apparent_topic_only": false}], "noise_items": 16, "noise_v4_status": {"out_of_taxonomy": 4, "classified": 1, "ambiguous": 9, "not_in_paired_sample": 2}}}}


## 5. Descoberta open-set estrutural (H3)
- Piscina primária (out_of_taxonomy do V3): 16 itens; estrutural: 4 clusters, 1 ruído, silhouette estrutural 0.5871; baseline lexical V3 nos mesmos itens: 2 clusters, silhouette estrutural 0.3962; ARI entre partições 0.3109; itens com dica de construção de categoria existente 14 (só presença de palavra funcional: 2).
- Piscina exploratória (V3 não classificado): 107 itens; estrutural: 3 clusters, 16 ruído, silhouette estrutural 0.3176; baseline lexical V3 nos mesmos itens: 7 clusters, silhouette estrutural 0.0466; ARI entre partições 0.1726; itens com dica de construção de categoria existente 103 (só presença de palavra funcional: 3).
- Limitação: Similar morphosyntax is not the same competency; groups are hypotheses for human review and never enter the taxonomy. Construction hints map signals to EXISTING domains for diagnosis only (they are not classifications) and presence-only hints (a determiner, pronoun or preposition merely occurs) are reported separately because almost every sentence has one. Small samples make cluster boundaries unstable.
- Nenhum cluster aprovado; estados possíveis `candidate`/`proposed`.

## 6. Integridade SLAM/STAPLE
{"slam_events": 706, "slam_events_equal_c052_cohort": true, "slam_events_chronology_ok": true, "slam_students": 10, "slam_events_without_canonical_item_hash_insufficient_source_evidence": 233, "slam_event_outcomes_sent_to_spacy_or_jev": false, "slam_events_reclassified_per_occurrence": false, "item_level_labels_shared_by_all_occurrences": true, "multilabel_preserved_as_all_tags": true, "offline_training_subject_produced_in_c053": false, "target_content_reconstructed": false, "staple_items": 50, "staple_partition": ["train"], "staple_accepted_translations_unchanged": true, "staple_accepted_translations_individually_analysed": false, "staple_designated_reference_rule": "first accepted translation, in the canonical (sorted) payload order, that contains no digit (digits carry no morphology); the first one if every variant contains a digit. Only a designated example of the translation direction, not the canonical or only correct answer.", "staple_student_histories_invented": false, "staple_retrieval_v3_tags": {"questions_with_tags": 50, "subdomains_retrievable": 31, "pt_applicable_subdomains_without_items": ["clause_structure.infinitive_gerund_complements", "clause_structure.passive_voice", "determiners.articles", "determiners.quantity_expressions", "negation.negative_polarity_words", "noun_phrase.adjective_placement", "verb_forms.copula_auxiliary_selection"], "missing_subdomain_handling": "missing", "explicit_parent_fallback_example": "fallback_available", "lesson_duplicate_check": {"multilabel_questions": 31, "duplicates_in_lesson": 0, "lesson_targets": ["lexical_phraseology.numbers_dates_time", "prepositions.verb_governed"], "exercise_ids_used": 6}}, "staple_retrieval_v4_tags": {"questions_with_tags": 50, "subdomains_retrievable": 26, "pt_applicable_subdomains_without_items": ["clause_structure.infinitive_gerund_complements", "clause_structure.passive_voice", "determiners.articles", "determiners.demonstratives", "determiners.quantity_expressions", "modality_mood.imperative", "negation.negative_polarity_words", "pronouns.object_pronouns", "pronouns.reflexive_constructions", "tense_aspect.present_perfect", "tense_aspect.present_progressive", "verb_forms.copula_auxiliary_selection"], "missing_subdomain_handling": "missing", "explicit_parent_fallback_example": "fallback_available", "lesson_duplicate_check": {"multilabel_questions": 26, "duplicates_in_lesson": 0, "lesson_targets": ["lexical_phraseology.numbers_dates_time", "verb_forms.person_number_agreement"], "exercise_ids_used": 8}}, "label_conventions": "UI correct=1; P Y_error=1 means error; explicit conversions in c053.response; nonmatch = not_in_known_set", "v1_v2_v3_cache_rows_modified_by_c053": 0}

## 7. Custo
Gasto real C0.5.3: US$ 0.073414 em 381 requisições (teto autorizado US$ 0,15). Ver `budget_report.md`.

## 8. Status das hipóteses
- **H1 (spaCy melhora consistência/defensabilidade):** ver seção 4; sem referência humana só há evidência operacional.
- **H2 (menos viés anglocêntrico em ES/FR/PT):** ver seção 4 por direção de idioma.
- **H3 (clusters estruturais mais coerentes que os lexicais):** observação offline **preliminar e não confirmatória**. Piscina primária (n=16): tamanhos dos clusters estruturais [5, 4, 3, 3]; silhouette no espaço lexical 0.2216 (estrutural) vs 0.1994 (lexical V3); clusters estruturais marcados como apenas-tópico: 2. Piscina exploratória (n=107): tamanhos dos clusters estruturais [77, 8, 6]; silhouette no espaço lexical 0.033 (estrutural) vs 0.0412 (lexical V3); clusters estruturais marcados como apenas-tópico: 0. A coerência estrutural maior no espaço estrutural é em parte circular (o agrupamento otimiza esse espaço) e não há critério independente de competência; um cluster que domina a piscina indica baixo poder discriminativo. Não há base para afirmar superioridade.

## 9. Limitações
- Sem referência humana → sem precisão, recall ou superioridade pedagógica. Taxonomia provisória; scores não calibrados.
- spaCy `sm` pode errar (ex.: "Niñas" → PROPN), principalmente em textos curtos; o estado declara isso ao Jev.
- Amostra pareada sobre-representa falhas do V3; use os pesos por célula para estimativas populacionais.
- Agrupamentos estruturais são hipóteses de revisão; morfossintaxe igual não implica a mesma competência.

## 10. Conclusões científicas e recomendação
### Conclusões científicas — Stage B (V3 × V4, 201 itens, resultados reais)

**Veredito: comparação inconclusiva.** A evidência não mostra benefício líquido do spaCy, não mostra dano líquido e não permite separar o efeito do spaCy do ruído de decisão do Jev. Não há referência humana, portanto nada aqui mede precisão pedagógica.

**Fatos observados (descritivos).**

- Execução: 201 itens, 381 requisições (201 de domínio e 180 de subdomínio), 0 falhas, 0 cobrança incerta, US$ 0,0734 de US$ 0,15 autorizados (esperado US$ 0,0648; limite pessimista US$ 0,1460). V3 custou US$ 0,0479 nos mesmos itens.
- Cobertura de classificação idêntica: 129/201 (64,2%) nos dois protocolos. Ganhos e perdas empatam (11 × 11). Ambíguos 56 → 63; fora da taxonomia 16 → 9; itens multilabel 47 → 40.
- Entre os 118 itens classificados nos dois protocolos, 69 (58,5%) mantêm exatamente as mesmas tags; 20 perdem tags, 12 ganham, 8 se sobrepõem parcialmente e 9 ficam disjuntos. V4 adiciona 47 ocorrências de tag e remove 62.
- SLAM: classificados 81 → 86 de 151; STAPLE: 48 → 43 de 50, com 35 de 50 conjuntos de tags alterados e média de tags por item classificado 1,94 → 1,54.

**H1 (spaCy melhora consistência/defensabilidade).** Não demonstrada. A cobertura não muda. Dos 11 itens recuperados (2 de fora da taxonomia, 9 de ambíguos), 8 receberam `pronouns.subject_pronouns` (5) ou `verb_forms.person_number_agreement` (3), exatamente as categorias que espelham as features que o spaCy expõe (PRON nsubj, Pessoa/Número). Em itens SLAM com PRON nsubj, `subject_pronouns` foi de 1 para 8 tags; nos itens sem PRON nsubj ficou em 0 → 0. Isso é compatível com ganho real de evidência, mas também com viés de presença de feature; os dados não distinguem. A consistência entre modalidades (mesma evidência, atividade diferente) piorou de 15/16 para 13/16 pares, e "Which one? → Laquelle" recebeu resultados diferentes (`slam-008` classified, `slam-176` fora da taxonomia) com análise spaCy idêntica. Regressões: 11 itens classificados no V3 viraram ambíguos (5 SLAM, 6 STAPLE); três dos cinco SLAM estavam no limite (Noul de subdomínio 0,71 no V3, 0,63–0,69 no V4), então parte é sensibilidade ao limiar, não erro do spaCy.

**H2 (robustez multilíngue).** Sem evidência clara. `es→en`: 37 → 41 classificados de 89; `en→fr`: 44 → 45 de 62; `en→pt` (STAPLE): 48 → 43 de 50. Erros reais do spaCy aparecem em ES/FR/PT (ex.: "Buena pregunta" analisado como PROPN + VERB; lema "possuerer" em português), e o V4 caiu justamente em itens curtos desse tipo. A hipótese de menor viés anglocêntrico não pôde ser testada sem anotação humana.

**H3 (agrupamento morfossintático).** Sem suporte conclusivo. Dos 16 itens rejeitados pelo V3, 2 foram classificados, 7 viraram ambíguos e 7 continuam fora da taxonomia; a suspeita offline de que muitos correspondiam a categorias existentes foi confirmada só em 12,5% dos casos. Grupos estruturais que permaneceram fora da taxonomia (ex.: 3 itens de palavras coordenadas soltas, "Adentro y afuera" ×2 e "Filete, lechuga y tomate") sugerem lacunas candidatas, mas isso é hipótese para revisão humana. O grupo estrutural de 5 frases copulares com adjetivo ("El hotel es grande") ficou 4 ambíguo e 1 classificado. O grande grupo genérico de 77 itens do pool exploratório não corresponde a uma competência. Nenhum cluster foi promovido.

**Possíveis defeitos a investigar antes de C1 (hipóteses, não provadas).** (1) O STAPLE analisa uma única referência designada por regra alheia à competência, e o V4 reduziu as tags nesse dataset; a relação causal não foi testada. (2) Textos curtos recebem anotações espúrias do `sm`, sem indicador de confiança no estado. (3) O desenho não tinha controle nulo para ruído de decisão.

**Recomendação: declarar a comparação inconclusiva e obter a evidência mínima abaixo antes de qualquer C1.**

1. Controle de ruído (nova autorização, ≈ US$ 0,05–0,07): repetir o V3, ou o V4 com análise placebo de mesmo tamanho, nos mesmos 201 itens, para estimar a taxa de mudança sem efeito do spaCy.
2. Anotação humana cega independente dos 60 itens do arquivo de revisão e dos itens com mudança de status, com concordância entre anotadores, para comparar V3 e V4 com referência.
3. Ablação do viés de presença de feature para `pronouns.subject_pronouns` e `verb_forms.person_number_agreement`.

Não há base para manter V4 em lugar de V3, nem para descartá-lo. C1 e C2 continuam pendentes e M1 continua parcial.

