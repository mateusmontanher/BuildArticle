# G7.2 — Concentração e profundidade dos outcomes

A matriz inclui os 38 IDs, com exposições, acertos e erros agrupados por
padrão e estudante. Exposição significa uma linha candidata materializada
na unidade subject × evento. A cobertura divide as linhas com outcome
primário por todas as linhas candidatas do subject. A prevalência divide os
erros pelas linhas primárias do subject. As linhas sem denominador têm
medidas de proporção indefinidas e aparecem vazias no CSV.

## Concentração em P30 e E30

| Subject | Erros | Estudantes com erro | Estudantes com ambas as classes | N_eff por padrão | Top-1 padrão | N_eff por estudante |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| negative_polarity_words | 192 | 167 | 161 | 8,36 | 30,21% | 145,13 |
| demonstratives | 393 | 256 | 202 | 15,75 | 19,08% | 187,21 |
| present_progressive | 951 | 615 | 518 | 19,69 | 19,45% | 428,42 |

Os três subjects recebem flags descritivas em ambos os cenários. A fração
de erros no padrão dominante de `negative_polarity_words` justifica
acompanhar a diversidade de padrões na interpretação de análises futuras.
`demonstratives` e `present_progressive` também têm N_eff abaixo de 20 por
padrão, enquanto seus erros se distribuem por centenas de estudantes.
Recomenda-se preservar os três na proposta P30 e reportar a concentração
por padrão junto aos resultados.

Os quatro adicionais de E30 ficam sem flags de concentração. Entre eles,
`comparison_degree` é o mais próximo do limite por padrão (N_eff 22,25)
e `present_perfect` é o mais próximo por estudante (28,79). O diagnóstico
preserva a necessidade de reavaliar o gate preliminar G5.2-R para esses
quatro IDs.

Entre os IDs fora de P30 e E30, `relative_clauses` e
`reflexive_constructions` têm flags nas duas dimensões. Em
`reflexive_constructions`, um único estudante representa 63,64% dos 11
erros, com N_eff por estudante de 2,28. `conditional_hypothetical` e
`past_imperfective` têm flags por padrão (7,27 e 10,88). Em
`future_reference`, a flag é por estudante (13,32). A coluna
`error_concentration_reasons` registra os motivos individuais. Onde há
zero erros, não há N_eff e o campo de flag vale zero por falta de medida.

## ABSTAIN e ABSTAIN_PARTIAL

Todas as linhas usam a máscara NP5. Em cada recorte, as variantes
compartilham o mesmo denominador de linhas candidatas. Os percentuais
indicam a cobertura das variantes naquele denominador.

| Recorte | Candidatas | ABSTAIN híbrida primária | ABSTAIN_PARTIAL híbrida | ABSTAIN semântica | ABSTAIN_PARTIAL semântica | y=1 em cada variante | Δ y=0 de ABSTAIN para ABSTAIN_PARTIAL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 38 IDs | 1.635.321 | 79,668% | 65,946% | 20,534% | 6,812% | 111.405 | −224.396 |
| P30 | 1.354.121 | 95,353% | 78,878% | 24,616% | 8,141% | 110.244 | −223.085 |
| E30 | 1.359.299 | 95,344% | 78,851% | 24,647% | 8,153% | 110.826 | −224.194 |

A variante híbrida inclui os acertos determinísticos da G6, que totalizam
967.027 linhas no universo. A variante semântica ABSTAIN_PARTIAL tem
zero acertos nesse universo. Esses valores descrevem a diferença de
cobertura sob as projeções existentes. A política primária congelada da
G6 é a referência para os cenários G7.

## Método e limites

O cálculo recupera de relatórios G6.8 com SHA-256 verificado as
concentrações de erros, exposições e ausências, o suporte por estudante e
a sensibilidade entre projeções. Acertos por padrão e estudante e
profundidades por estudante-dia vêm de agregações locais no SQLite
congelado do treino Policy B, aberto em modo somente leitura. O roteiro
reconcilia os totais e a cardinalidade dos novos agregados com a G6.8.
Nenhum identificador de estudante, chave de padrão ou valor diário
individual é exportado.

N_eff é o inverso de Simpson, calculado como o quadrado da soma das
contagens dividido pela soma dos seus quadrados. Top-1 e top-10 usam
até 1 e até 10 unidades positivas. Top-1% usa o teto de 1% do número
de unidades positivas. N_eff diagnostica concentração e não estima
diretamente o tamanho de uma amostra independente. As flags testam
estritamente N_eff abaixo de 20 e top-1 acima de 25%, para erros por
padrão e por estudante.

Os histogramas e quantis por estudante incluem os 1.815 estudantes da
população, inclusive os de profundidade zero para cada subject. Os
histogramas por estudante-dia usam cada par estudante × dia relativo em
que o subject apareceu como candidato e incluem pares sem outcome.
`distinct_observed_days_by_student_distribution` mede os dias de
exposição. `students_with_primary_on_two_or_more_days` exige outcome
primário em pelo menos dois dias. A G6.8 disponibiliza tipo de sessão
e dias observados, com identificadores de sessão ausentes.

S0 permanece descritivo, sem imputação. A análise conserva cold-start e
históricos curtos, sem reponderação ou balanceamento artificial.
Concordância entre modelos de IA descreve consistência e não estabelece
verdade científica. As flags e a cobertura tampouco medem eficácia ou
calibração em português.
