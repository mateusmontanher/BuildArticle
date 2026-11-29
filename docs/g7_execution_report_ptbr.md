# G7.4 — Proposta de elegibilidade para decisão do pesquisador

**Estado `PROPOSED_NOT_FROZEN`. Recomenda-se P30**, com os seis mínimos inclusivos de 30 e os critérios preliminares aprovados na G5.2-R. A regra mantém 22 subjects e 99,11% das 1.302.828 observações primárias da G6.8. O manifesto e as máscaras são propostas para revisão.

| Opção | Subjects | Acertos | Erros | Observações retidas | Banco para demonstração proposta |
| --- | ---: | ---: | ---: | ---: | ---: |
| A — P30 | 22 | 1.180.945 | 110.244 | 1.291.189 (99,11%) | 21 subjects |
| B — E30, condicionada a emenda | 26 | 1.185.186 | 110.826 | 1.296.012 (99,48%) | 25 subjects se aprovada |
| C — P50 ou P100, para comparação | 21 | 1.178.384 | 110.052 | 1.288.436 (98,90%) | 20 subjects sob a mesma regra |

A unidade de contagem é subject × evento. As seis medidas são padrões distintos e eventos em cada classe, estudantes distintos com erro e estudantes com outcome primário em pelo menos dois dias observados. P30 mantém 21 candidatos compartilhados e um exclusivo do SLAM. Dos 27 candidatos preliminares, quatro saem por NP5 e `pronouns.reflexive_constructions` sai por suporte insuficiente de erros. As 11.639 observações primárias fora de P30 permanecem no inventário.

Os 1.815 estudantes têm ao menos uma observação elegível em ambos os cenários. P30 cobre 484.927 eventos distintos e 28.696 padrões distintos. E30 amplia a união em 71 eventos e 48 padrões. Entre os acertos adicionais, 3.132 vêm da rota determinística e 1.109 da rota semântica. Os 582 erros adicionais vêm da rota semântica.

## Opções e consequências

E30 acrescenta 4.823 observações, incluindo 582 erros, distribuídas entre quatro subjects que seguem `BANK_ONLY` segundo a regra vigente. O cenário B da G5.2-R exige 100 estudantes por subject, cada um com pelo menos cinco exposições source-only ao longo de pelo menos três dias ativos. Seu requisito de banco usa 25 exercícios canônicos STAPLE. A proposta G7 usa 25 chaves distintas de enunciado A2 validado. Neste recorte A2, a correspondência entre exercício e chave é um a um.

| Adicional de E30 | Erros | Padrões de erro | Estudantes com erro | Estudantes que cumpriram 5 exposições em 3 dias | Chaves A2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `connectors` | 166 | 85 | 121 | 65 | 164 |
| `modal_verbs` | 279 | 147 | 160 | 84 | 369 |
| `comparison_degree` | 45 | 32 | 37 | 3 | 183 |
| `present_perfect` | 92 | 64 | 45 | 18 | 228 |

Todos os quatro passam no requisito de banco e no gate semântico da G5.2-R. Todos ficam abaixo dos 100 estudantes. A análise de sensibilidade preserva exatamente P30 com k=10 e k=20. Com k=50 ou k=100, P30 perderia `negative_polarity_words` e suas 2.753 observações, incluindo 192 erros. Os resultados não sustentam adotar outro limiar. A concentração orienta o diagnóstico, e o corte não constitui uma estimativa de poder amostral.

## Concentração e cobertura

As mesmas três flags incidem em P30 e E30, todas na distribuição de erros por padrão. O Simpson inverso mede a dispersão da frequência entre unidades observadas. A proposta sinaliza `N_eff < 20` ou participação top-1 superior a 25% em padrões ou estudantes com erro. As três flags permanecem descritivas.

| Subject | Simpson inverso de padrões de erro | Maior participação |
| --- | ---: | ---: |
| `negative_polarity_words` | 8,36 | 30,21% |
| `demonstratives` | 15,75 | 19,08% |
| `present_progressive` | 19,69 | 19,45% |

No mesmo denominador de 1.635.321 exposições candidatas, a cobertura híbrida cai de 79,668% em ABSTAIN para 65,946% em ABSTAIN_PARTIAL. São 224.396 acertos a menos e os mesmos 111.405 erros. Nas projeções puramente semânticas mascaradas, a cobertura é 20,534% e 6,812%, respectivamente. A política primária congelada continua sendo a referência das máscaras. S0 segue descritivo, sem imputação. Históricos curtos e cold-start permanecem na população, sem balanceamento artificial. As flags de confiabilidade da G5.2-R e a limitação de validação assistida por IA permanecem documentadas.

## Banco, demonstração e avaliação

As máscaras propostas incluem 22 IDs em `TRAIN_PRIMARY`, quatro em `TRAIN_EXPLORATORY`, 32 em `BANK_AVAILABLE`, 21 em `DEMO_ELIGIBLE` e 22 em `EVALUATION_CANDIDATE`. O eixo de avaliação depende de protocolo futuro. A máscara de subject opera junto à máscara de observabilidade primária da G6.

Os 21 IDs de demonstração de P30 cobrem 4.981 das 5.000 chaves A2. A expansão para 25 IDs teria a mesma cobertura. A alocação conjunta de cinco vagas de revisão e três de introdução por subject foi possível sem repetir chaves nos dois cenários (168/168 e 200/200). Apenas quatro subjects em cada cenário têm pelo menos oito chaves com rótulo único. A seleção pedagógica ainda precisa confirmar a elicitação em português. `attributive_adjective` mantém 618 chaves e integra P30 como candidato exclusivamente SLAM, com exclusão explícita do vocabulário compartilhado e da demonstração.

As exportações arquivadas A1 e A2 mantiveram as identidades canônicas, mas divergiam da anotação vigente em 35 e 109 chaves, respectivamente. A análise conferiu os fingerprints integrais e aplicou em memória os rótulos source-only vigentes do store congelado sobre essas identidades. STAPLE fornece evidência de disponibilidade do banco e o crosswalk cobre o mapeamento conceitual. A eficácia e a calibração no domínio PT continuam por avaliar.

## Decisão solicitada

O pesquisador deve escolher **A — P30**, **B — E30 com emenda expressa à G5.2-R** ou **C — outro limiar com justificativa científica**. A proposta recomenda A, manter os quatro adicionais em revisão exploratória e manter as flags de concentração como descritivas. A aprovação da elegibilidade é distinta da autorização contratual, ainda pendente, para usar outputs Haiku em treinamento.

[Especificação C0.6.4, §24](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48) · [QA independente](g7_independent_qa_ptbr.md)
