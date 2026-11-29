# G7.1 — Suporte supervisionado

A população de referência é o treino SLAM Policy B. A unidade de contagem das observações primárias é o par subject × evento. Cada padrão ou estudante é contado uma vez por subject e classe quando aplicável. Um estudante pode aparecer nas duas classes ou em vários subjects, e um evento pode contribuir para vários subjects.

A matriz usa as seis medidas congeladas na G6.8 e compara cada uma com o mesmo mínimo inclusivo. Dias referem-se a dias relativos distintos observados com outcome primário. Os cinco IDs NP5 seguem a lista expressa do protocolo congelado e têm zero observações primárias. A matriz identifica, por ID, os critérios que ficaram abaixo de 30 e os bloqueios da política preliminar. Os valores de suporte são agregados verificados da G6.8. A reprodução independente diretamente da camada de origem pertence à QA integrada.

| k | Subjects P | Observações P | Subjects E | Observações E |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 22 | 1.291.189 | 30 | 1.299.281 |
| 20 | 22 | 1.291.189 | 30 | 1.299.281 |
| 30 | 22 | 1.291.189 | 26 | 1.296.012 |
| 50 | 21 | 1.288.436 | 23 | 1.292.119 |
| 100 | 21 | 1.288.436 | 22 | 1.290.799 |

P30 retém 1.180.945 acertos e 110.244 erros, 99,11% das 1.302.828 observações primárias. Dos 22 subjects, 21 eram candidatos compartilhados e um era candidato só SLAM na G5.2-R. Os quatro NP5 que eram candidatos preliminares ficam fora, assim como `pronouns.reflexive_constructions`, com oito padrões de erro, 11 erros e cinco estudantes com erro. P10 e P20 preservam o mesmo conjunto. P50 e P100 deixam de incluir `negation.negative_polarity_words`, reduzindo o suporte em 2.753 observações, das quais 192 são erros.

E30 retém 1.185.186 acertos e 110.826 erros, 99,48% das primárias. Os quatro subjects adicionais somam 4.823 observações, incluindo 582 erros. Os números históricos abaixo foram reconciliados entre o grid de suporte e a matriz sanitizada dentro do bundle G5.2-R, cujo SHA-256 integral foi conferido com o manifesto de encerramento.

| Subject adicional | Acertos G6.8 | Erros G6.8 | Padrões de erro | Estudantes com erro | Estudantes com outcome em ≥2 dias | Estudantes B com ≥5 exposições em ≥3 dias | Itens STAPLE B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `clause_structure.connectors` | 1.154 | 166 | 85 | 121 | 263 | 65 | 164 |
| `modality_mood.modal_verbs` | 2.084 | 279 | 147 | 160 | 257 | 84 | 369 |
| `noun_phrase.comparison_degree` | 201 | 45 | 32 | 37 | 35 | 3 | 183 |
| `tense_aspect.present_perfect` | 802 | 92 | 64 | 45 | 66 | 18 | 228 |

Os quatro eram `BANK_ONLY` porque o cenário B exigia ao menos 100 estudantes no mesmo subject, cada um com cinco ou mais exposições source-only ao longo de pelo menos três dias ativos. O dia ativo histórico é a parte inteira de `days` do provedor. O banco tinha pelo menos 25 itens de exercício STAPLE por subject e os quatro tinham `NO_MATERIAL_CONCERN` em ambos os corpora na entrada de confiabilidade aprovada. O denominador histórico do banco era o total de itens de exercício mapeados à anotação do enunciado. Na proposta G7, a contagem é de chaves canônicas distintas de enunciado A2 validado. Para os quatro IDs, os dois totais coincidem.

O suporte supervisionado é um subconjunto das oportunidades source-only congeladas. Aplicar aos outcomes primários a definição histórica de cinco exposições em três dias só pode manter ou reduzir o total que a satisfaz. Os quatro continuam abaixo do gate B. Uma eventual promoção por E30 exige uma emenda explícita à política preliminar. A classificação G5.2-R também registrou alto risco de atribuição multilabel para os quatro, com zero eventos SLAM exclusivos do subject.

Recomenda-se P30 com os limiares tratados como triagem descritiva de suporte. Os totais de cada classe e os 38 motivos individuais estão em `c064_g7_support_matrix.csv`. A grade e a composição de cada célula estão em `c064_g7_support_sensitivity.csv`.
