# Gate C0.5.2 — relatório experimental

## 1. Desenho
- Taxonomia `pedagogical-hierarchical-c0.5.2-v1`: 11 domínios e 38 subdomínios,
  única para SLAM e STAPLE. Definições completas em `taxonomy_hierarchy.json`.
- Protocolo V3 (`c0.5.2-jev-hier-choice-noul-v3`): estágio 1 = `Choice` de domínio + `Noul` de aplicabilidade por
  domínio + `Noul` de competência qualquer; estágio 2 (só domínios afirmados) = `Choice` de
  subdomínio + `Noul` por subdomínio. Limiares 0,70/0,30; candidatos do Choice: probabilidade ≥ 0,15
  (máx. 3). Ablação (`c0.5.2-jev-noul-flat-v3tax-ablation`): um `Noul` por subdomínio V3, sem Choice nem portão,
  executada só nos itens âncora com V1 e V2 em cache.
- Ordem das opções do `Choice` permutada de forma determinística por item (viés de posição).
- Regras de decisão locais (texto exato): "Choice proposes: top domain plus every domain with probability >= 0.15 (max 3). Noul verifies: >= 0.70 affirms, <= 0.30 rejects, between = uncertain. Only affirmed candidate domains go to stage 2, which repeats the rule for subdomains. classified = at least one validated subdomain; out_of_taxonomy = every domain (or every subdomain of the affirmed domain) rejected while any_competency >= 0.70; any uncertainty, Choice/Noul disagreement or no competency signal = ambiguous_requires_review. insufficient_source_evidence is decided by C0 identity before any request. Scores are not calibrated probabilities of pedagogical correctness."

| domínio | n subdomínios | subdomínios | idiomas |
|---|---|---|---|
| tense_aspect | 6 | present_simple, present_progressive, past_simple, past_imperfective, present_perfect, future_reference | en,es,fr,pt |
| modality_mood | 4 | modal_verbs, imperative, conditional_hypothetical, subjunctive | en,es,fr,pt |
| verb_forms | 2 | person_number_agreement, copula_auxiliary_selection | en,es,fr,pt |
| noun_phrase | 4 | gender_number_agreement, plural_formation, adjective_placement, comparison_degree | en,es,fr,pt |
| determiners | 4 | articles, possessives, demonstratives, quantity_expressions | en,es,fr,pt |
| pronouns | 4 | subject_pronouns, object_pronouns, reflexive_constructions, formal_informal_address | en,es,fr,pt |
| prepositions | 3 | place_time_direction, verb_governed, preposition_article_contraction | en,es,fr,pt |
| negation | 2 | sentential_negation, negative_polarity_words | en,es,fr,pt |
| questions | 2 | wh_questions, yes_no_questions | en,es,fr,pt |
| clause_structure | 5 | connectors, relative_clauses, infinitive_gerund_complements, existential_constructions, passive_voice | en,es,fr,pt |
| lexical_phraseology | 2 | formulaic_expressions, numbers_dates_time | en,es,fr,pt |

### Crosswalk V1/V2 → V3
| subject antigo | domínio novo | n subdomínios | tipo (subdomínios) | tipo (domínio) | nível de comparação |
|---|---|---|---|---|---|
| tense_aspect | tense_aspect | 6 | broader | narrower | domain |
| verb_person_agreement | verb_forms | 1 | exact | narrower | subdomain |
| determination | determiners | 4 | broader | exact | domain |
| nominal_agreement | noun_phrase | 1 | exact | narrower | subdomain |
| pronoun_reference | pronouns | 3 | many_to_many | narrower | domain |
| preposition_relation | prepositions | 3 | broader | exact | domain |
| negation | negation | 2 | broader | exact | domain |
| interrogatives | questions | 2 | broader | exact | domain |
| clause_linking | clause_structure | 1 | exact | narrower | subdomain |
| lexical_expression | lexical_phraseology | 1 | exact | narrower | subdomain |

Categorias V3 sem contraparte antiga (não comparáveis, nunca forçadas): domínio
`modality_mood` e
14 subdomínios.

## 2. Amostras
- SLAM: {'en_es': 5, 'fr_en': 5} estudantes por trilha, 706 tentativas,
  435 itens únicos, 310 elegíveis,
  233 tentativas de escuta sem evidência suficiente,
  frequência de repetição por item {'1': 288, '2': 68, '3': 46, '4': 27, '5': 4, '7': 1, '9': 1}; cache V1/V2 prévio nos elegíveis:
  {'v1': 125, 'v2': 30}.
- STAPLE `en_pt`: 50 itens da partição `train`, estratificados por pistas
  superficiais × variantes de tradução (as pistas só estratificam, não são rótulos).
- Plano pago: {'anchor': {'available': 68, 'selected': 68}, 'new_cohort': {'available': 280, 'selected': 237}, 'staple': {'available': 50, 'selected': 50}}; teto proposto US$ 0.25;
  limite pessimista do plano US$ 0.2497;
  gasto esperado US$ 0.1241. Regra de redução: Tiers are filled in this fixed order: (1) STAPLE V3, (2) anchors V3 plus flat ablation (V1 and V2 already cached), (3) new-cohort V3 in stratified hash order. Whole item blocks are added while the cumulative pessimistic bound stays within the ceiling; the first block that would exceed it stops the fill. No outcome, label or score is used.

## 3. Resultados semânticos (A)
| dataset | itens | no plano | com V3 | status V3 | cobertura de item % | multilabel % | out_of_taxonomy % |
|---|---|---|---|---|---|---|---|
| SLAM | 348 | 305 | 305 | {"classified": 200, "ambiguous_requires_review": 89, "not_in_plan_budget": 43, "out_of_taxonomy": 16} | 65.5738 | 9.1803 | 5.2459 |
| STAPLE | 50 | 50 | 50 | {"classified": 48, "ambiguous_requires_review": 2} | 96.0 | 62.0 | 0.0 |

Comparação pareada (itens com V1, V2 e V3): 68 itens;
concordância V1×V3 em domínios: {'both_without_tags': 15, 'classification_to_abstention': 7, 'partial_domains': 15, 'abstention_to_classification': 17, 'exact_domains': 13, 'disjoint_domains': 1}; V2×V3: {'both_without_tags': 19, 'partial_domains': 5, 'exact_domains': 19, 'abstention_to_classification': 21, 'classification_to_abstention': 3, 'disjoint_domains': 1}.
Ablação plana: 68 itens; mesmas tags que V3: 43; mesmo status: 56.
Consistência entre modalidades (mesmo enunciado e referência): {"modality_pairs": 28, "identical_subdomain_tags": 26, "identical_status": 24, "note": "Same prompt and reference in two modalities; V3 saw identical evidence."}.
Divergências consequentes (até 15): [{"item_alias": "slam-298", "prompt": "Ella es mi tía.", "v1": ["classified", ["pronoun_reference"]], "v2": ["needs_review", []], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "both_without_tags"}, {"item_alias": "slam-183", "prompt": "The cat is gray.", "v1": ["classified", ["determination", "nominal_agreement"]], "v2": ["needs_review", []], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "both_without_tags"}, {"item_alias": "slam-312", "prompt": "Yes or no?", "v1": ["abstained", []], "v2": ["classified", ["lexical_expression"]], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "both_without_tags", "v2_vs_v3": "classification_to_abstention"}, {"item_alias": "slam-176", "prompt": "Which one?", "v1": ["classified", ["interrogatives"]], "v2": ["needs_review", []], "v3": ["out_of_taxonomy", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "both_without_tags"}, {"item_alias": "slam-162", "prompt": "She is small.", "v1": ["classified", ["nominal_agreement"]], "v2": ["needs_review", []], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "both_without_tags"}, {"item_alias": "slam-083", "prompt": "El restaurante es pequeño.", "v1": ["classified", ["determination"]], "v2": ["needs_review", []], "v3": ["out_of_taxonomy", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "both_without_tags"}, {"item_alias": "slam-125", "prompt": "Buena pregunta", "v1": ["abstained", []], "v2": ["classified", ["lexical_expression"]], "v3": ["classified", ["noun_phrase"], ["noun_phrase.adjective_placement"]], "v1_vs_v3": "abstention_to_classification", "v2_vs_v3": "disjoint_domains"}, {"item_alias": "slam-319", "prompt": "Buena pregunta", "v1": ["classified", ["determination"]], "v2": ["classified", ["lexical_expression"]], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "classification_to_abstention"}, {"item_alias": "slam-331", "prompt": "Ella tiene una cabeza pequeña.", "v1": ["classified", ["determination", "nominal_agreement"]], "v2": ["needs_review", []], "v3": ["classified", ["verb_forms"], ["verb_forms.person_number_agreement"]], "v1_vs_v3": "disjoint_domains", "v2_vs_v3": "abstention_to_classification"}, {"item_alias": "slam-229", "prompt": "Yo tengo una novia.", "v1": ["classified", ["determination"]], "v2": ["classified", ["determination"]], "v3": ["ambiguous_requires_review", [], []], "v1_vs_v3": "classification_to_abstention", "v2_vs_v3": "classification_to_abstention"}]

## 4. Utilidade operacional (B)
- Tentativas SLAM: 706; com rótulo V3: 406.
- Cobertura operacional por item nos pares (68): V1 52.9412%, V2 11.7647%, V3-P1 8.8235%, V3-P2 10.2941%, V3-P3 33.8235%.
- Política P1 (folha conservadora): {"events_covered": 31, "pct_of_labeled_events": 7.6355, "pct_of_all_cohort_events": 4.3909, "by_track": {"en_es": 3.5714, "fr_en": 12.6374}, "descriptive_error_rate_covered": 0.2903, "descriptive_error_rate_uncovered": 0.384}
- Política P2 (domínio, concorrentes rejeitados): {"events_covered": 35, "pct_of_labeled_events": 8.6207, "pct_of_all_cohort_events": 4.9575, "by_track": {"en_es": 5.3571, "fr_en": 12.6374}, "descriptive_error_rate_covered": 0.2571, "descriptive_error_rate_uncovered": 0.3881}
- Política P3 (domínio, só concorrente afirmado bloqueia): {"events_covered": 108, "pct_of_labeled_events": 26.601, "pct_of_all_cohort_events": 15.2975, "by_track": {"en_es": 15.1786, "fr_en": 40.6593}, "descriptive_error_rate_covered": 0.3333, "descriptive_error_rate_uncovered": 0.3926}
- Nenhuma política é promovida; `y_exercise` aparece só como taxa descritiva e nunca definiu rótulos.
- Tags vs. subject operacional: {"events_with_any_domain_tag": 257, "events_with_subdomain_tag": 257, "events_with_p1_subject": 31, "events_with_p2_subject": 35, "events_with_p3_subject": 108}
- Recuperação STAPLE: {"index": {"labeled_questions": 48, "multilabel_questions": 31, "per_subdomain": {"tense_aspect.present_simple": 2, "tense_aspect.present_progressive": 2, "tense_aspect.past_simple": 5, "tense_aspect.past_imperfective": 1, "tense_aspect.present_perfect": 1, "tense_aspect.future_reference": 5, "modality_mood.modal_verbs": 6, "modality_mood.imperative": 1, "modality_mood.conditional_hypothetical": 6, "modality_mood.subjunctive": 3, "verb_forms.person_number_agreement": 3, "verb_forms.copula_auxiliary_selection": 0, "noun_phrase.gender_number_agreement": 3, "noun_phrase.plural_formation": 3, "noun_phrase.adjective_placement": 0, "noun_phrase.comparison_degree": 6, "determiners.articles": 0, "determiners.possessives": 4, "determiners.demonstratives": 1, "determiners.quantity_expressions": 0, "pronouns.subject_pronouns": 4, "pronouns.object_pronouns": 2, "pronouns.reflexive_constructions": 1, "pronouns.formal_informal_address": 5, "prepositions.place_time_direction": 4, "prepositions.verb_governed": 2, "prepositions.preposition_article_contraction": 4, "negation.sentential_negation": 3, "negation.negative_polarity_words": 0, "questions.wh_questions": 2, "questions.yes_no_questions": 2, "clause_structure.connectors": 7, "clause_structure.relative_clauses": 2, "clause_structure.infinitive_gerund_complements": 0, "clause_structure.existential_constructions": 1, "clause_structure.passive_voice": 0, "lexical_phraseology.formulaic_expressions": 1, "lexical_phraseology.numbers_dates_time

## 5. Descoberta open-set (C)
- Status: `clustered`; candidatos: 16; clusters: 2;
  ruído: 4. Limitação: Lexical vectors capture surface similarity, not competencies: topical clusters are flagged. Clusters are hypotheses for human review and never enter the taxonomy.
- Nenhuma classe foi aprovada ou inserida na taxonomia; estados possíveis: `candidate`, `proposed`.

## 6. Custo
{"requests_total": 752, "successful_requests": 752, "failed_requests": 0, "uncertain_requests": 0, "input_tokens": 2417482, "output_tokens": 276762, "metered_nano_usd": 101534244, "accounted_nano_usd": 101534244}

## 7. Limitações
- Taxonomia provisória; scores não calibrados; sem referência humana → sem precisão.
- Vocabulário temático, ortografia e escuta estão fora do escopo por desenho; itens apenas lexicais
  tendem a `out_of_taxonomy` e alimentam a fila de descoberta.
- V1/V2 não foram projetados para STAPLE (sem baseline); a paridade STAPLE aplica-se a V3.
- Diferenças entre coortes não medem superioridade de protocolo.
