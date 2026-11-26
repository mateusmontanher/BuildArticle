# G6.3 — protocolo candidato de alinhamento e avaliabilidade interlínguas (es → en)

Código: `src/buildarticle/data/c064/g6/assessability.py` (`g6-assessability-protocol-v1-PROPOSED`).
Estado: **candidato, não validado**. Nenhuma taxonomia, anotação ou partição foi alterada.

## 1. Problema

A taxonomia congelada C0.6.4 v2.1 registra presença no enunciado **espanhol**; a referência
corrigida do SLAM está em **inglês** e é escolhida depois da resposta. Presença no enunciado não
implica que o mesmo subject seja avaliável na referência. O protocolo opera por subject, nunca
declara um evento traduzido globalmente válido ou inválido, e não fabrica alinhamento
token-a-token: aceita, no máximo, correspondência **de construção** (a construção inglesa
correspondente existe na referência), que precisa ser testada no piloto.

## 2. Dois instrumentos

**Prior por subject** (somente da taxonomia congelada: status de equivalência e limitações):

| Prior | Subjects | Consequência |
| --- | --- | --- |
| NOT_PRESERVED (5) | subjunctive, copula_selection, gender_number_agreement, formal_informal_address, preposition_article_contraction | Nunca supervisionado nesta direção: exposição preservada, desfecho sempre ausente. Proibido projetar (tú → you; ser/estar → be; al → to the). |
| REQUIRES_SEMANTIC (2) | prepositions.verb_governed, lexical_phraseology.formulaic_expressions | Sem detector determinístico defensável; só o classificador semântico pode declarar avaliabilidade. |
| PRESERVED_CANDIDATE (13) | present_progressive, present_perfect, imperative, plural_formation, comparison_degree, possessives, demonstratives, quantity_expressions, place_time_direction, sentential_negation, wh_questions, existential_constructions, numbers_dates_time | Construção normalmente preservada; avaliável quando detectada na referência. |
| PARTIAL_CANDIDATE (18) | present_simple, past_simple, past_imperfective, future_reference, modal_verbs, conditional_hypothetical, person_number_agreement, attributive_adjective, articles, subject_pronouns, object_pronouns, reflexive_constructions, negative_polarity_words, yes_no_questions, connectors, relative_clauses, infinitive_gerund_complements, passive_voice | Correspondência com perda (ex.: imperfecto → simple past; artigos genéricos; sujeito nulo vs obrigatório; se-passiva → ativa). Detecção da construção não basta: a validade por subject precisa ser medida. |

**Detectores da construção inglesa** (31 subjects): forma de superfície de classe fechada, UPOS,
tag PTB do provedor (`fPOS=UPOS++PTB`), relação e head. Exemplos: progressivo = V-ing com aux
`am/is/are`; perfeito = particípio com aux `have/has`; negação = relação `neg`/`not`/`n't`;
existencial = `expl` "there"; passiva = `auxpass`/`nsubjpass`. As tags do SyntaxNet não são ouro
(o próprio SLAM avisa que podem conter erros de parser).

## 3. Decisões por subject e regra C_e candidata

`assess(subject, tokens, mask)` → `NOT_PRESERVED`, `REQUIRES_SEMANTIC`,
`NO_CONSTRUCTION_IN_REFERENCE`, `CONSTRUCTION_HAS_ERROR` ou `CORRECT_SUPPORTED_CANDIDATE`.

Regra candidata para eventos integralmente corretos — um subject só pode vir a receber
CORRECT_SUPPORTED quando: (1) pertence a L_e congelado; (2) o prior não é NOT_PRESERVED nem
REQUIRES_SEMANTIC; (3) a construção correspondente é detectada na referência; (4) todos os tokens
detectados estão corretos (máscara 0 — trivial em evento correto); (5) o subject foi **validado
no piloto** (precisão da regra frente à revisão cega ≥ limiar aprovado, com mínimo de casos
revisados). Até (5), a saída é `CORRECT_SUPPORTED_CANDIDATE`, nunca CORRECT_SUPPORTED. Subjects
PARTIAL_CANDIDATE são reportados separadamente porque a ambiguidade material (condição 5 da
especificação) é justamente o que o piloto mede.

Categorias de evento correto: todos os subjects candidatos / parcialmente / apenas propriedades
exclusivas do espanhol / nenhum subject defensável / sem subjects de origem.

## 4. Exemplos sintéticos (testes em `tests/test_c064_g6_assessability.py`)

| Caso | Exemplo sintético | Decisão |
| --- | --- | --- |
| Claramente preservado | "Ellos están comiendo manzanas" → "They are eating apples" | present_progressive e plural_formation: candidatos |
| Parcialmente preservado | "Yo comía pan" → "I ate bread" | past_imperfective: NO_CONSTRUCTION_IN_REFERENCE; past_simple: candidato com prior PARTIAL |
| Específico da língua / distinção perdida | "Tú tienes un libro" → "You have a book" | formal_informal_address: NOT_PRESERVED (não inferir acerto por "you") |
| Correspondência gramatical ambígua | preposição regida pelo verbo | REQUIRES_SEMANTIC |
| Erro na construção | "She has a book", máscara em "has" | person_number_agreement: CONSTRUCTION_HAS_ERROR (não é acerto; atribuição de erro continua semântica) |
| Abstenção | evento só com subjects exclusivos do espanhol | SOURCE_ONLY_PROPERTIES_ONLY: nenhuma supervisão |

## 5. Limitações

Correspondência de construção ≠ alinhamento da instância: se o enunciado tem dois artigos e a
referência um, a regra não distingue qual corresponde. Detectores são heurísticos sobre parses
automáticos. O prior é linguístico (da taxonomia), não estimado. Para eventos com erro, um
detector que sobrepõe token incorreto indica apenas co-localização, nunca causa. Os resultados
agregados sobre os dados reais estão em `data/reports/c064_g6_phase2_assessability_local.json`
e são diagnósticos pré-piloto, não validação.
