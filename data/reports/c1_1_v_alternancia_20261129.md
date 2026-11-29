# C1.1 · Alternância e instabilidade V

## Evidência histórica

A seção 3 da [especificação canônica de P](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) descreve alternância e cita a correção esperada como possibilidade. A seção 11.2 mantém V=0 com menos de duas observações. A decisão mais recente de [C0.6.4, gate C1-F](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48) deixa a fórmula exata pendente.

- `b2e4c1b` introduziu o micropiloto C0.5 com a taxa de trocas bruta e zero para n<2. O relatório descreve o uso do vetor conjunto em um smoke test, sem isolar a contribuição de V. [Implementação do piloto](../../src/buildarticle/data/micro_pilot_ml.py) · [Relatório C0.5](../../docs/m1_1_c0_5_implementation.md)
- `a0eb5bc` implementou no M3 `alternation_instability`, com `VCorrection.NONE` como padrão e a opção `EXPECTED_ALTERNATION` igual à taxa bruta menos `2p(1-p)`, com `p=errors/n` sem suavização. Os testes históricos cobrem n 0/1, sequência alternada, agrupada, correção e continuidade entre lições. O teste exercita o cálculo, sem decidir o estimando para C1.
- `47d403e` acrescentou calibração do vetor conjunto sem incluir o modo de correção de V na busca. `127ad7d` integrou o comparador na plataforma. Esses commits são evidência de implementação e uso histórico do comparador, sem avaliação isolada ou aprovação da opção corrigida para C1. A busca nos refs locais e nas páginas canônicas consultadas não recuperou rejeição formal de uma das opções. Os arquivos históricos foram lidos por `git show`, sem checkout e sem rodar testes de replay.

## Comparação de candidatos

Defina n como o número de outcomes binários primários observados em uma sequência de ordem estabelecida, k como a contagem de erros, c como a quantidade de trocas entre vizinhos, A=c/(n−1), p=k/n e q=2p(1−p). O primeiro outcome entra em n e k e só participa de uma transição quando existe um sucessor. Com n<2 aplica-se o zero convencional, guardando n. As fórmulas abaixo são candidatos de análise.

| Candidato | Definição para n≥2 | Propriedades |
|---|---|---|
| Taxa bruta | A | Intervalo [0,1], interpretação direta e definida nas sequências homogêneas. Prevalências extremas limitam a taxa possível. |
| Excesso em pontos de taxa | D=A−q | Sinal distingue agrupamento e alternância acima da referência Bernoulli. Mantém a unidade da taxa. Tem viés de referência com p estimado na própria sequência curta. |
| Excesso relativo | D/q, se q>0 | Interpreta excesso em proporção da referência. Indefinido em sequências homogêneas e sensível à divisão por q pequeno. A posição de um raro erro pode mudar muito a escala relativa. |
| Excesso escalado pelo espaço até 0 ou 1 | D/(1−q) para D≥0; D/q para D<0 | Fica em [−1,1]. Penalidades perto dos extremos podem crescer por causa do divisor do lado negativo. Os extremos globais da escala podem ser inalcançáveis para uma contagem k fixa. Uma sequência homogênea daria zero pela primeira expressão e exige interpretação com suporte. |

Em n=2, uma troca gera A=1 e D=0,5. Com p=0,5, exemplos longos perfeitamente alternados dão os mesmos valores. Assim, a magnitude sozinha não distingue evidência forte de apenas um par. Os valores de A avançam em passos de 1/(n−1). Sob Bernoulli iid com p populacional fixo, E[A]=2p(1−p). Quando o p do cálculo vem da mesma sequência, sob permutação aleatória e condicionando a k, a chance de um par adjacente trocar é `2k(n−k)/(n(n−1))`, pois o par é amostrado sem reposição. Isso excede o plug-in q por `q/(n−1)` quando há as duas classes. Por exemplo, condicionado a n=2 e k=1, uma troca é inevitável. Esse cálculo diagnostica a diferença de referência e não constitui uma quinta fórmula aprovada.

## Exemplos sintéticos

Valores arredondados a quatro casas. Os zeros de cold start têm denominador de transição zero.

| Outcomes | n | c | A | q | D | D/q | Escala por espaço |
|---|---:|---:|---:|---:|---:|---:|---:|
| vazio | 0 | 0 | 0 | — | 0 | 0 | 0 |
| 0 | 1 | 0 | 0 | — | 0 | 0 | 0 |
| 00 ou 11 | 2 | 0 | 0 | 0 | 0 | indef. | 0 |
| 01 | 2 | 1 | 1 | 0,5 | 0,5 | 1 | 1 |
| 0011 | 4 | 1 | 0,3333 | 0,5 | −0,1667 | −0,3333 | −0,3333 |
| 0101 | 4 | 3 | 1 | 0,5 | 0,5 | 1 | 1 |
| 00001111 | 8 | 1 | 0,1429 | 0,5 | −0,3571 | −0,7143 | −0,7143 |
| 01010101 | 8 | 7 | 1 | 0,5 | 0,5 | 1 | 1 |
| 00010000 ou 11101111 | 8 | 2 | 0,2857 | 0,2188 | 0,0670 | 0,3061 | 0,0857 |
| 10000000 | 8 | 1 | 0,1429 | 0,2188 | −0,0759 | −0,3469 | −0,3469 |

A taxa bruta é o comparador inicial mais interpretável. Recomendo discutir D como análise de sensibilidade e evitar normalização por q no contrato inicial, em especial nas caudas de prevalência e com pouco histórico. A decisão exige aprovar a fórmula, o papel de p, a política para transições atravessando grupos empatados e a representação de suporte. Os n−1 pares só existem como transições identificáveis quando há uma ordem total justificável. Para lotes com ordem não identificável, guardar n e a contagem de transições identificáveis separadamente, evitando ligar outcomes por ordem física ou saltar um bloco ambíguo como se os outcomes intermediários não existissem. Com n≥2 e sem transições identificáveis, a indisponibilidade deve ser decidida explicitamente. Nenhuma alternativa foi aplicada a históricos reais.

Reprodução dos exemplos: para cada cadeia sintética, contar uns e diferenças entre caracteres vizinhos e substituir os três inteiros nas expressões da tabela. Comandos históricos: `git log --all --oneline -G 'EXPECTED_ALTERNATION|2\\.0 \\* p \\*' -- src/buildarticle/models/classical tests/models/classical docs/m3_classical_implementation.md`; `git show a0eb5bc:src/buildarticle/models/classical/features.py`; `git show a0eb5bc:tests/models/classical/test_features.py`; `git show 47d403e:src/buildarticle/models/classical/calibration.py`.
