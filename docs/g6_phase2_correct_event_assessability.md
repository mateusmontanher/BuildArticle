# G6.3 — avaliabilidade dos eventos integralmente corretos (diagnóstico local pré-piloto)

Fonte: `data/reports/c064_g6_phase2_assessability_local.json` (agregado; protocolo
`g6-assessability-protocol-v1-PROPOSED`). População de padrões corretos: 7.434 padrões, 387.754
eventos, fingerprint `da6029cdbbd356bc67429d7545139ba77e02b79e5686a20eb82befb999d760c3`
(nova, separada da população de erro `1842ab89…`, que não foi alterada). **Nada aqui é
CORRECT_SUPPORTED**: são decisões candidatas de uma regra determinística ainda não validada.

## 1. Classes de evento correto (regra candidata)

| Classe | Padrões | Eventos | % eventos |
| --- | ---: | ---: | ---: |
| Todos os subjects com construção detectada | 1.462 | 88.030 | 22,7 |
| Parcialmente (≥1 detectado, ≥1 não) | 5.619 | 239.149 | 61,7 |
| Apenas propriedades exclusivas do espanhol | 0 | 0 | 0,0 |
| Nenhum subject defensável | 252 | 33.690 | 8,7 |
| Sem subjects de origem | 101 | 26.885 | 6,9 |

Eventos corretos **não** equivalem a acerto em todos os subjects: só 22,7% dos eventos têm todos
os subjects com construção correspondente detectada, e mesmo esses dependem de priors parciais.

## 2. Carga que não pode dispensar avaliação semântica

* 6.603 padrões (288.983 eventos) têm ao menos um candidato com prior PARTIAL (correspondência com
  perda: present_simple, articles, subject_pronouns, person_number_agreement…).
* 314 padrões (25.098 eventos) têm subject REQUIRES_SEMANTIC (verb_governed, formulaic_expressions).
* União: **6.747 de 7.434 padrões (310.044 eventos) exigem validação semântica ou classificação**
  antes de qualquer CORRECT_SUPPORTED. Hipótese R-C1 para G6.5: avaliabilidade semântica de até
  6.747 padrões corretos, além dos 22.079 de erro; se o piloto validar a regra para os subjects
  PRESERVED, essa carga cai para os padrões com subjects PARTIAL/REQUIRES_SEMANTIC não validados.

## 3. Subjects sem correspondência na referência inglesa (limitação científica)

Incidências evento-subject com prior NOT_PRESERVED (nunca supervisionáveis nesta direção):

| Subject | Eventos corretos | Eventos com erro | Candidato preliminar G5.2-R? |
| --- | ---: | ---: | --- |
| verb_forms.copula_selection | 98.788 | 46.893 | sim |
| noun_phrase.gender_number_agreement | 57.234 | 25.121 | sim |
| pronouns.formal_informal_address | 23.706 | 12.599 | sim |
| prepositions.preposition_article_contraction | 2.277 | 693 | sim |
| modality_mood.subjunctive | 34 | 126 | não |

Quatro dos 27 candidatos preliminares de treino são estruturalmente não avaliáveis numa
referência inglesa. Isso não altera a elegibilidade (fora do escopo), mas deve informar G7: esses
subjects terão exposição sem desfecho supervisionado sob qualquer política exceto O_FULL — e
O_FULL os marcaria como acerto sem evidência.

## 4. Sinais de recall baixo dos detectores (a validar)

relative_clauses detectado em 0 de 2 eventos corretos (parser quase não emite `acl:relcl`);
conditional_hypothetical 11 de 1.653; reflexive_constructions 7 de 3.528 (esperado: verbos
pronominais perdem o reflexivo em inglês); past_imperfective 53 de 372 (esperado: imperfecto →
simple past); person_number_agreement sem forma explícita em 106.958 (tipológico). Ausência de
detecção leva a NO_CONSTRUCTION_IN_REFERENCE (abstenção), nunca a acerto; o risco é de
subcobertura, não de supervisão espúria. A precisão dos detectores com prior PARTIAL é o ponto
central a medir no piloto.
