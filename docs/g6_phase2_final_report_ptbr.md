# G6 Fase II — relatório experimental (G6.3 parcial, G6.4 e G6.5)

**Data:** 2026-11-27. **Protocolo:** V3.5 `b8bd6d65c522a4e2300b1e006db88e08c7a058aff7fdfeb142be62c9dbdad961`. **Gasto monetário:** US$ 0.

## Estado

- **G6.3 está PARCIAL.**
  - Unidades adjudicadas: 81 das 200 probabilísticas com subjects candidatos (55 Opus, 26 GPT‑6.2 Sol).
  - Dirigidas: 0 de 37.
  - Restam 156 unidades GPT (119 probabilísticas e 37 dirigidas).
  - A execução parou porque o pesquisador pediu o fechamento sem esperar a renovação da janela de uso do GPT. O laço de lotes foi encerrado com o ledger íntegro (52 estágios validados, nenhuma chamada em voo).
- **G6.4 está concluído sobre a auditoria parcial**, com rótulo `PARTIAL_AUDIT_NOT_FINAL`.
- **G6.5 está concluído como projeção de planejamento**, a partir de taxas medidas no piloto.
- **Nenhuma métrica aqui é final.** As estimativas mudam quando as 156 unidades restantes forem adjudicadas.
- **Nenhuma referência é humana.** Toda "concordância" abaixo é concordância com um adjudicador de IA.

Relatório agregado: [`c064_g6_phase2_g64_g65_partial_analysis.json`](../data/reports/c064_g6_phase2_g64_g65_partial_analysis.json). A QA independente re-deriva as contagens dos ledgers e passou 18/18.

## 1. Composição e proveniência

| Segmento | Opus | GPT (LOW) | GPT (MEDIUM) | Pendente | Sem subjects |
| --- | --- | --- | --- | --- | --- |
| S-AUD-P (probabilística) | 55 | 25 | 1 | 119 | 40 |
| S-AUD-D (dirigida) | 0 | 0 | 0 | 37 | 5 |

- A unidade MEDIUM do GPT herdou o estado `needs_medium` do ledger Opus. Não houve novas escalações.
- O Opus adjudicou as primeiras unidades da ordem semeada por hash e o GPT seguiu a mesma ordem. As diferenças de composição são aleatórias, mas não estratificadas. A identidade do adjudicador continua confundida com as unidades que cada um julgou.
- Reponderação parcial: em cada estrato, as unidades adjudicadas representam todas as unidades de domínio sorteadas. Os 16 estratos com subjects estão cobertos, e a fração da população de domínio sem cobertura é 0.
- Intervalos: bootstrap estratificado por padrão (2000 réplicas, semente 6401, sem correção de população finita). São conservadores para estratos pequenos.

## 2. Haiku × Jev (G6.4, amostra probabilística)

Indicador por padrão: o padrão conta se todas as decisões de subject do braço foram julgadas `SUPPORTED`.

| Indicador (ponderado por padrão) | Haiku | Jev | Haiku − Jev |
| --- | --- | --- | --- |
| Todas as decisões SUPPORTED | 0,806 [0,704; 0,900] | 0,397 [0,275; 0,522] | +0,408 [0,241; 0,570] |
| Idem, com OTHER_UNSUPPORTED tratado como apoiado | 0,937 [0,863; 0,997] | 0,728 [0,633; 0,833] | +0,209 [0,097; 0,317] |
| Alguma atribuição perdida | 0,063 [0,003; 0,137] | 0,180 [0,094; 0,273] | −0,117 [−0,218; −0,022] |
| Alguma projeção translinguística incorreta | 0 | 0,074 [0,020; 0,136] | — |
| Alguma ambiguidade não reconhecida | 0 | 0,038 [0; 0,097] | — |
| Alguma atribuição de erro sem suporte | 0 | 0 | 0 |
| Alguma correção sem suporte | 0 | 0 | 0 |

- Ponderado por evento, "todas SUPPORTED" fica em 0,937 [0,862; 0,976] no Haiku e 0,614 [0,328; 0,843] no Jev.
- **McNemar** (padrões discordantes em "todas SUPPORTED", sem ponderação):

  | Adjudicador | Só Haiku | Só Jev | p |
  | --- | --- | --- | --- |
  | Combinado | 31 | 5 | 1,3×10⁻⁵ |
  | Opus | 21 | 1 | 1,1×10⁻⁵ |
  | GPT | 10 | 4 | 0,18 |

  O subconjunto GPT é pequeno (26 unidades). Com OTHER_UNSUPPORTED tratado como apoiado, o combinado fica em 15 contra 2 (p = 0,0023).
- **A direção é estável** entre adjudicadores, entre ponderação por padrão e por evento e na sensibilidade a OTHER_UNSUPPORTED.
- Nenhum braço teve atribuição de erro ou correção sem suporte. As diferenças vêm de omissões, projeção translinguística, ambiguidade e decisões "outras".

## 3. Adjudicadores: resultados separados

| Por adjudicador (sem ponderação) | Haiku todas SUPPORTED | Jev todas SUPPORTED | Haiku com OTHER | Jev com OTHER |
| --- | --- | --- | --- | --- |
| Opus (55) | 51 (92,7%) | 31 (56,4%) | 2 | 19 |
| GPT (26) | 17 (65,4%) | 11 (42,3%) | 8 | 10 |

Padronização direta sobre os 11 estratos comuns:

| Adjudicador | Haiku todas SUPPORTED | Jev todas SUPPORTED | Haiku com OTHER | Jev com OTHER |
| --- | --- | --- | --- | --- |
| Opus | 0,855 | 0,292 | 0,039 | 0,595 |
| GPT | 0,607 | 0,356 | 0,384 | 0,502 |

A diferença de composição não explica o desvio do Haiku. A seção 4 identifica o mecanismo.

**Calibração pareada (20 casos, exploratória; não estabelece intercambialidade):**
- conjuntos de erro apoiado iguais em 18/20;
- estados em 76/79;
- avaliabilidade em 73/79;
- classificações em 145/158.

Nas classificações do Haiku, o GPT deu 7 OTHER_UNSUPPORTED e o Opus nenhum. Todas as sete estão em decisões `PARTIAL` do Haiku.

**Reteste Opus (5 pares de desenvolvimento, exploratório):** 5/5 conjuntos de erro, 7/7 estados e 14/14 classificações.

## 4. Investigação do OTHER_UNSUPPORTED assimétrico

1. **Só o Haiku emite `PARTIAL`.** Fez 15 dessas decisões; o Jev, nenhuma.
2. **O GPT penaliza `PARTIAL` de forma sistemática.** Nas decisões do Haiku `PARTIAL` com estado apoiado, o GPT deu OTHER_UNSUPPORTED em 5/5, todas `PARTIAL→ASSESSABLE` com o mesmo estado. O Opus fez isso em 1/8.
3. **O GPT também penaliza o caminho inverso,** `ASSESSABLE→PARTIAL` com o mesmo estado: 2 casos no Haiku e 2 no Jev.
4. **Uso de `PARTIAL` no estágio 1:** Opus 7/179 (3,9%) e GPT 2/86 (2,3%).
5. **Efeito nas projeções.** Das 9 OTHER_UNSUPPORTED do GPT no Haiku, 7 diferem só na avaliabilidade, com o mesmo estado. Elas produzem **a mesma projeção nas cinco políticas**, porque `PARTIAL` e `ASSESSABLE` contam igualmente como avaliáveis. No Jev, 8 de 14 (GPT) e 8 de 21 (Opus) são neutras. As demais vêm sobretudo de `AMBIGUOUS` onde o adjudicador viu `CORRECT_SUPPORTED`, ou de `NOT_PRESERVED|AMBIGUOUS`, julgado OTHER em 100% dos casos pelos dois adjudicadores.

**Interpretação.** A assimetria é uma diferença de leitura da rubrica entre adjudicadores. O GPT trata divergência só de avaliabilidade como "decisão sem suporte"; o Opus a tolera. Não é evidência de erro de estado do Haiku. Os julgamentos do GPT não foram ajustados. A seção 2 mostra a sensibilidade a esse tratamento.

## 5. Avaliabilidade translinguística

Ressalva: o prior de correspondência está em todos os payloads, então a conformidade com ele não valida a avaliabilidade de forma independente.

- **Subjects com prior `NOT_PRESERVED` (42 decisões):**

  | Origem | NOT_PRESERVED | Classificações |
  | --- | --- | --- |
  | Adjudicadores, estágio 1 | 42/42 (`UNOBSERVED`) | — |
  | Haiku | 42/42 | todas SUPPORTED |
  | Jev | 41/42 | 34 SUPPORTED, 7 OTHER, 1 projeção incorreta |

- **Candidatos preliminares só em espanhol:**
  - `copula_selection` (23 decisões) e `formal_informal_address` (5): `NOT_PRESERVED` em todas, pelos dois adjudicadores.
  - `gender_number_agreement` (13): `NOT_PRESERVED` em todas. A única marca `ASSESSABLE` do Jev foi julgada projeção incorreta.
  - `preposition_article_contraction`: não aparece na amostra auditada.
- **Prior `PARTIAL_CANDIDATE`:** os adjudicadores marcaram `NOT_PRESERVED` em 24 de 172 decisões. O prior não decide sozinho.

## 6. As cinco políticas (referência = estágio 1 do adjudicador de IA; 265 linhas subject)

| Política | Haiku: cobertura (ref.) | Haiku: concordância | Jev: cobertura (ref.) | Jev: concordância |
| --- | --- | --- | --- | --- |
| O_FULL | 1,000 (1,000) | 0,981 | 1,000 (1,000) | 0,943 |
| O_EVAL | 0,725 (0,736) | 0,979 | 0,762 (0,736) | 0,927 |
| PESSIMISTIC | 0,725 (0,736) | 0,979 | 0,762 (0,736) | 0,912 |
| ABSTAIN | 0,694 (0,728) | 0,995 | 0,630 (0,728) | 0,994 |
| ABSTAIN_PARTIAL | 0,423 (0,442) | 1,000 | 0,377 (0,442) | 1,000 |

- O Haiku nunca decide onde a referência se abstém (0 linhas em todas as políticas). O Jev decide em 9 linhas sob O_EVAL e PESSIMISTIC.
- A concordância ponderada por desenho difere no máximo 0,02 da não ponderada. O Opus e o GPT, separados, ficam dentro de ±0,04.
- ABSTAIN e ABSTAIN_PARTIAL trocam cobertura por concordância quase perfeita com a IA. Validação humana não existe.

## 7. Reconciliação assistida por S0

**Dados.** Snapshots causais pré-evento, Beta(1,1), lote por aluno e dia. São 1.893 eventos dos 81 padrões e 3.423 linhas evento‑subject. Os parâmetros pré-registrados não mudaram.

| Medida | Haiku | Jev |
| --- | --- | --- |
| Cobertura A (só semântica) | 0,843 | 0,734 |
| Cobertura B (ABSTAIN_PARTIAL) | 0,592 | 0,489 |
| Ganho C aumentado − A | +0,0006 (2 rótulos suaves) | 0 |
| Contradições sinalizadas | 34 | 37 |
| … julgadas sem suporte pelo adjudicador | 2/34 (5,9%) | 0/37 |
| Linhas apoiadas sem contradição julgadas sem suporte | 36/2.851 (1,3%) | 22/2.476 (0,9%) |
| Mudanças hard causadas pela estatística | 0 | 0 |

- **Sinais no Haiku:** NONE 1.671, EASY 924, MIXED 821, DIFFICULT 7. Cold start em 519 linhas.
- **Rótulos suaves:** os 2 rótulos do Haiku aparecem só na faixa n ≥ 20.
- **Sensibilidade `k_min`** (3/5/10): contradições 41/34/29 no Haiku. Os rótulos suaves não mudam.
- **Cuidado:** as linhas evento‑subject se agrupam dentro de 81 padrões, então as razões acima não são independentes.

**Decisão pelos critérios pré-registrados.**
- (b) As contradições quase não concentram erros julgados pelo adjudicador.
- (d) O ganho de cobertura é desprezível frente a B.
- (a) Não pode ser avaliado: há só 2 rótulos suaves.
- (c) Coerente com concentração em tokens frequentes, mas com n mínimo.

**Recomendação: manter S0 puramente descritivo.** Ainda vale como eixo de estratificação, mas não deve gerar rótulos suaves em uso.

## 8. Carga de produção (G6.5, planejamento)

| Padrões de erro (22.079) | Taxa ponderada | Projeção |
| --- | --- | --- |
| Revisão: alguma decisão Haiku não apoiada | 0,221 [0,104; 0,349] | ~4.885 |
| Revisão: alguma decisão Jev não apoiada | 0,672 [0,542; 0,794] | ~14.830 |
| Haiku e Jev discordam em estado ou avaliabilidade | 0,794 [0,685; 0,892] | ~17.538 |

**Padrões corretos (7.434):**

| Indicador | Taxa ponderada | Projeção |
| --- | --- | --- |
| Revisão Haiku | 0,112 [0; 0,225] | ~835 |
| Revisão Jev | 0,392 | ~2.917 |
| Discordância | 0,392 | ~2.917 |

**Adjudicação GPT na assinatura:**
- Consumo medido: 1,23 ponto da janela curta e 0,19 ponto semanal por unidade.
- Isso dá cerca de 59 unidades por janela de 5 h no limite conservador de 73%.
- Rotear todas as discordâncias de erro exigiria cerca de 296 janelas. **Adjudicação por discordância em escala de produção é inviável na assinatura.** Uma rota de produção precisaria de um classificador único, de amostragem para auditoria ou de orçamento próprio.

**Tokens por unidade:**
- GPT: cerca de 51 mil no total (28 mil em cache) e 425 de saída.
- Opus, via agente: cerca de 32 mil de criação de cache, 190 mil de leitura de cache e 1,3 mil de saída.

**Para completar a auditoria:** 156 unidades ≈ 192 pontos de janela curta, o que dá cerca de 3 janelas (10 a 15 h de relógio). O semanal subiria de 16% para cerca de 46%, dentro da reserva de 25%.

Os números de produção multiplicam taxas do piloto, julgadas por IA, pela população. São ordens de grandeza, não estimativas de produção.

## 9. Isolamento e conformidade

- Cada estágio GPT abre uma thread efêmera sem ambientes e verifica a ausência de ferramentas MCP anunciadas, de fontes de instrução e de reroteamento. O payload passa por `assert_minimized`.
- O incidente de anúncio de ferramentas MCP na calibração continua registrado na [pré-verificação](../data/manifests/c064_g6_phase2_openai_preflight.json). A ausência de chamadas observadas não prova que exposição adicional era impossível.
- Restrições respeitadas:
  - sem API paga, sem crédito comprado e sem contornar cota;
  - sem dados reservados, sem Population B e sem G6.6;
  - sem treino e sem push;
  - nenhum julgamento GPT foi ajustado para reproduzir o Opus.
- Os snapshots S0, os ledgers e os payloads ficam em `data/processed/m1_1_c064_g6/restricted/` e não são rastreados.

## 10. Limitações

1. A auditoria está incompleta. As dirigidas (0/37) e 60% das probabilísticas de domínio faltam, e as estimativas podem mudar.
2. A referência é IA, com dois adjudicadores de leituras de rubrica diferentes (seção 4). Não há revisão humana; a interface dos 60 padrões continua pendente.
3. A identidade do adjudicador está confundida com a ordem e a composição da amostra.
4. O bootstrap não usa correção de população finita e trata estratos com uma unidade como sem variância.
5. O prior de correspondência e o detector local estão no payload: conformidade não é validação.
6. As linhas S0 se agrupam por padrão; as razões de contradição têm poucos padrões efetivos.

## 11. Leitura para o Gate B

Na auditoria parcial, julgada por IA, o **Haiku domina o Jev** em todos os indicadores de qualidade. A direção é robusta ao adjudicador, à ponderação e ao tratamento de OTHER_UNSUPPORTED. **ABSTAIN** é a política com a maior concordância com a referência de IA (0,995) com cobertura de 0,69. **S0 deve permanecer descritivo.**

Isso orienta a decisão, mas não a fecha: a seleção do classificador continua sendo do pesquisador. Ela deve considerar:
- completar as 156 unidades GPT, incluindo todas as dirigidas;
- a revisão humana dos 60 padrões;
- a questão de licença BLK‑1 do Jev, ainda aberta.

Detalhes operacionais e de retomada: [pacote do Gate B](g6_phase2_gate_b_package.md).
