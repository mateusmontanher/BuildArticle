# G7 — Encerramento da elegibilidade P30

**Estado `COMPLETE`.** Em 29 de novembro de 2026, o pesquisador aprovou a interseção dos 27 candidatos preliminares da G5.2-R com seis mínimos inclusivos de 30. Os mínimos são padrões distintos e pares subject × evento em cada classe, estudantes distintos com erro e estudantes com outcome primário em pelo menos dois dias. A máscara de subject opera em conjunto com a observabilidade primária da G6.8.

| Indicador | P30 |
| --- | ---: |
| Subjects | 22, dos quais 21 compartilhados e 1 exclusivo SLAM |
| Acertos | 1.180.945 |
| Erros | 110.244 |
| Observações primárias mantidas | 1.291.189 / 1.302.828 (99,11%) |
| Observações primárias preservadas fora da máscara | 11.639 |
| Estudantes do inventário com pelo menos uma observação elegível | 1.815 / 1.815 |
| Eventos e padrões distintos com observação elegível | 484.927 eventos e 28.696 padrões |

O inventário original preserva 535.638 eventos e 1.635.321 pares, incluindo 332.493 pares sem outcome primário e 12.904 eventos em quarentena estrutural. As observações fora da seleção continuam disponíveis no inventário de origem sob suas restrições existentes.

## Subjects

P30 inclui `infinitive_gerund_complements`, `articles`, `demonstratives`, `possessives`, `quantity_expressions`, `formulaic_expressions`, `numbers_dates_time`, `imperative`, `negative_polarity_words`, `sentential_negation`, `attributive_adjective`, `plural_formation`, `place_time_direction`, `verb_governed`, `object_pronouns`, `subject_pronouns`, `wh_questions`, `yes_no_questions`, `past_simple`, `present_progressive`, `present_simple` e `person_number_agreement`.

| Fora de P30 | Razão |
| --- | --- |
| `gender_number_agreement`, `preposition_article_contraction`, `formal_informal_address`, `copula_selection`, `subjunctive` | NP5. Os quatro primeiros estavam entre os 27 candidatos preliminares. |
| `reflexive_constructions` | Candidato preliminar com oito padrões de erro, 11 eventos de erro e cinco estudantes com erro. |
| `connectors`, `modal_verbs`, `comparison_degree`, `present_perfect` | BANK_ONLY na G5.2-R. Passam os mínimos quantitativos E30 e permanecem em revisão exploratória. |
| `existential_constructions`, `passive_voice`, `conditional_hypothetical`, `future_reference`, `past_imperfective` | BANK_ONLY na G5.2-R e ao menos uma medida de suporte abaixo de 30. |
| `relative_clauses` | Suporte insuficiente na G5.2-R e na G7. |

As flags em `demonstratives`, `negative_polarity_words` e `present_progressive` continuam descritivas. Os três subjects permanecem em P30. A seleção atesta suporte observado na amostra de treino. A atribuição assistida por IA e a concentração limitam a interpretação. S0 continua descritivo, e permanecem preservados cold-start, históricos curtos e as abstenções originais.

## Eixos independentes

| Eixo | Disposição |
| --- | --- |
| `TRAIN_PRIMARY` | 22 aprovados em P30. |
| `TRAIN_EXPLORATORY` | Quatro candidatos adicionais E30 para sensibilidade. |
| `BANK_AVAILABLE` | 33 com disponibilidade factual de chaves validadas. O piso de 25 chaves A2 permanece pendente. |
| `DEMO_ELIGIBLE` | 21 candidaturas condicionais. A prontidão depende da regra de usabilidade do banco e da revisão pedagógica. |
| `EVALUATION_CANDIDATE` | 22 candidaturas condicionadas à aprovação futura do protocolo e à verificação futura de suporte reservado. |

`attributive_adjective` mantém as 618 chaves A2, a elegibilidade exclusiva no SLAM e a exclusão do vocabulário compartilhado e da demonstração. O banco mede disponibilidade de chaves e capacidade de seleção. A elicitação em português, a eficácia e a calibração permanecem questões futuras.

## Evidências de fechamento

A auditoria direta reproduziu as seis medidas para os 38 IDs, confirmou o P30 e reconciliou as contagens por classe com zero NP5 primário, zero pares duplicados e zero violações de chave estrangeira. A QA pós-geração, realizada por agente distinto do gerador, reconciliou todos os status e as cinco máscaras. A geração repetida reproduziu os checksums. O bundle contém somente agregados, regras, máscaras por subject, relatórios e fingerprints.

- Fingerprint da política P30 `ab383e9385aae27a19e27840598b3b355329324d3ed6cd2624185c94c53c6457`.
- Fingerprint lógico G6.8 `114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc`.
- Commit local dos artefatos auditados `497aabf90b9cbc8b037ff9b4229e453c803b3978`. O commit subsequente registra este relatório e o bundle de encerramento.

Para qualquer execução a jusante, permanecem pendentes a autorização contratual de uso dos outputs Haiku em treinamento, a decisão sobre usabilidade de banco para demonstração e o protocolo de avaliação. O fechamento preserva a G6.8 em modo experimental restrito, com os outcomes reservados fechados.

[Política e checksums das máscaras](../data/manifests/c064_g7_eligibility_policy_v1.json) · [Matriz final](../data/reports/c064_g7_subject_eligibility_matrix_final_v1.csv) · [QA independente](../data/reports/c064_g7_final_qa.json) · [Gates de qualidade](../data/reports/c064_g7_final_quality_gates.json) · [Banco](g7_bank_final_ptbr.md) · [Concentração](g7_concentration_final_ptbr.md)
