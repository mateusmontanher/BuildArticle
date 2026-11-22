# C0.5.1 — Comparação controlada V1 × V2

**Execução técnica COMPLETE. Superioridade pedagógica pendente de revisão humana.** O V2 classificou um item a mais no recorte diagnóstico antigo e oito a menos no recorte novo. A cobertura operacional caiu nos dois recortes. O experimento confirma que o protocolo revisado consegue separar ambiguidade semântica da ausência de material e explicitar a decisão operacional. Estes dados não estabelecem redução de falsos positivos.

## Desenho congelado

A comparação manteve a taxonomia `pedagogical-c0.5-provisional-v1`, o modelo `jev-1.14.0` e os hashes C0. O V2 perguntou sobre a competência observável em cada tarefa, aplicou os limiares 0,70/0,30 por pergunta Noul e removeu o veto semântico geral do V1. Para atribuição operacional, o V2 exige uma única tag positiva e todas as concorrentes com score de até 0,30. Tanto o wording quanto a regra de decisão mudaram nesta versão. O efeito de cada mudança isolada não foi medido. [Implementação](../../docs/m1_1_c051_implementation.md)

O baseline completo tinha 297 itens, com 218 classificados, 40 abstenções por insuficiência semântica e 39 sem subject claro. Entre os 40 por insuficiência, 30 tinham um Noul de subject de pelo menos 0,70 e 34 tinham enunciado de até duas palavras. Havia três divergências de tags em 16 pares exatos entre modalidades. Esses números são auditados como diagnóstico do V1.

Congelei 37 itens antigos, incluindo cinco pares entre modalidades, seis controles de tag única, seis multilabel, seis casos curtos com insuficiência, três outros casos de insuficiência e seis sem subject claro. A nova coorte tem cinco estudantes por trilha e 629 tentativas (380 em en_es e 249 em fr_en). Há 312 itens canônicos e 119 reaparecem no baseline. A nova coorte tem 139 tentativas a mais, com 198 tentativas de escuta sem evidência suficiente frente a 102 na coorte anterior. O limite financeiro restringiu a nova amostra inferencial a 34 itens pareados, 18 em en_es e 16 em fr_en. As duas coortes têm 20 pessoas distintas no treino. A amostra de comparação tem 71 linhas e 68 hashes distintos, pois três itens estão nos dois recortes. Mantive os denominadores das coortes separados. No CSV completo de 629 tentativas, 359 estão fora da amostragem paga, 198 têm fonte insuficiente e 72 têm decisão V2 proveniente da união congelada dos itens.

## Cobertura de tags e cobertura operacional

Uma tentativa é coberta por tags quando seu item recebe pelo menos uma tag. Ela é coberta operacionalmente quando recebe um subject único. Cada linha usa o mesmo conjunto de itens e tentativas para os dois protocolos.

| Coorte e trilha | Itens pareados | Itens com tags V1 → V2 | Tentativas pareadas | Tentativas com tags V1 → V2 | Tentativas com subject operacional V1 → V2 |
|---|---:|---:|---:|---:|---:|
| Antiga en_es | 21 | 7 → 12 | 31 | 12 → 17 | 12 → 4 |
| Antiga fr_en | 16 | 8 → 4 | 22 | 12 → 8 | 12 → 1 |
| **Antiga total** | **37** | **15 → 16 (40,54% → 43,24%)** | **53** | **24 → 25 (45,28% → 47,17%)** | **24 → 5 (45,28% → 9,43%)** |
| Nova en_es | 18 | 9 → 7 | 22 | 12 → 10 | 12 → 3 |
| Nova fr_en | 16 | 13 → 7 | 26 | 23 → 10 | 23 → 1 |
| **Nova total** | **34** | **22 → 14 (64,71% → 41,18%)** | **48** | **35 → 20 (72,92% → 41,67%)** | **35 → 4 (72,92% → 8,33%)** |

Em cada recorte, 11 itens com tags V2 ficaram sem atribuição operacional única. Cobertura operacional por item caiu de 15/37 para 5/37 (40,54% → 13,51%) na amostra antiga e de 22/34 para 3/34 (64,71% → 8,82%) na nova. Os itens antigos curtos tiveram ganho de 6/16 para 10/16 (37,50% → 62,50%). Entre os novos curtos, houve queda de 9/17 para 6/17 (52,94% → 35,29%). A frequência multilabel caiu de 7/37 para 3/37 e de 9/34 para 2/34, respectivamente.

## Transições, motivos e representação

| Resultado pareado | Antigos (37) | Novos (34) |
|---|---:|---:|
| Abstenção → classificação | 7 (18,92%) | 2 (5,88%) |
| Classificação → abstenção ou revisão | 6 (16,22%) | 10 (29,41%) |
| Ambos sem tags | 15 (40,54%) | 10 (29,41%) |
| Ambos com as mesmas tags | 5 (13,51%) | 8 (23,53%) |
| Tags parcialmente coincidentes | 3 (8,11%) | 3 (8,82%) |
| Tags disjuntas | 1 (2,70%) | 1 (2,94%) |

A igualdade dos conjuntos de tags incluindo ambos vazios foi 20/37 (54,05%) e 18/34 (52,94%). No V1, as abstenções antigas eram 14 por insuficiência semântica e oito sem subject claro (37,84% e 21,62%). Nas novas eram sete e cinco (20,59% e 14,71%). No V2, ficaram pendentes de revisão sem tag 21 itens antigos (56,76%) e 19 novos (55,88%). Um novo item foi marcado sem subject aplicável (2,94%).

| Subject | Antigos V1 → V2 | Novos V1 → V2 |
|---|---:|---:|
| clause_linking | 0 → 0 | 0 → 0 |
| determination | 10 → 4 | 11 → 2 |
| interrogatives | 2 → 2 | 3 → 3 |
| lexical_expression | 2 → 9 | 7 → 10 |
| negation | 1 → 1 | 0 → 0 |
| nominal_agreement | 5 → 1 | 5 → 1 |
| preposition_relation | 2 → 1 | 2 → 0 |
| pronoun_reference | 0 → 0 | 1 → 0 |
| tense_aspect | 0 → 0 | 0 → 0 |
| verb_person_agreement | 3 → 1 | 3 → 0 |

Entre modalidades com os demais campos canônicos iguais, o acordo de tags foi 3/5 (60%) em ambos os protocolos no recorte antigo. Por trilha, variou de 2/3 para 3/3 em en_es e de 1/2 para 0/2 em fr_en. No recorte novo, variou de 1/2 para 2/2, ambos em en_es. Essa métrica também conta coincidência de conjuntos vazios, e as bases novas são pequenas.

## Exemplos para a revisão

- **item-072.** Uma expressão de saudação e despedida foi de insuficiência semântica para `lexical_expression` com Noul 0,95 e subject único.
- **item-043.** Uma descrição de animal em francês ia para determinação e concordância nominal. Ficou em revisão no V2, com concordância em 0,66.
- **item-075.** Uma fórmula conversacional passou de determinação para `lexical_expression` com 0,71. Concordância nominal ficou em 0,52 e a regra adiou a atribuição única. A mesma identidade aparece nos dois recortes.
- **item-181.** Um sintagma possessivo manteve `determination` nos dois protocolos. No V2, o Noul 0,42 de referência pronominal impediu a atribuição operacional apesar do acordo de tags.

## QA e recomendação

O auditor com leitura independente do treino confirmou cronologia, disjunção dos 20 estudantes, integridade das 629 tentativas, preservação do V1, contabilização de 89 chamadas e reconstrução das decisões V2 a partir dos scores. O replay offline preservou os quatro CSVs byte a byte. A referência humana cega tem 50 itens e os campos de avaliação seguem vazios. [Auditoria](../../scripts/audit_c051.py) · [Contabilidade](m1_1_c051_jev_usage.md)

Preservar o V2 como protocolo diagnóstico e **revisar a política de subject único antes de adotá-la em C1**. A queda operacional é consistente entre coortes e trilhas, e alguns itens perdem a atribuição única mesmo quando V1 e V2 concordam nas tags. A revisão humana deve verificar primeiro a sustentação dessas tags e se os scores concorrentes intermediários correspondem a ambiguidades reais. Em seguida, convém separar a avaliação da pergunta semântica da avaliação da regra operacional. As categorias de determinação, concordância nominal e expressão lexical concentram mudanças e merecem revisão direcionada. Qualquer revisão de taxonomia deve ser testada em variante separada. Nenhuma métrica de precisão com referência humana foi calculada, e C1 e C2 seguem pendentes.
