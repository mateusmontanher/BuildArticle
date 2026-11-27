# G6 Fase II — relatório experimental final (G6.3, G6.4, G6.5) e viabilidade G6.6

**Data:** 2026-11-27. **Protocolo:** V3.5 `b8bd6d65…`. **Gasto monetário da fase:** US$ 0.

**Estado: G6.3 COMPLETO.**
- Unidades probabilísticas de domínio: 200/200 (55 Opus e 145 GPT‑6.2 Sol).
- Unidades dirigidas: 37/37, todas GPT.
- Ledger: 365 tentativas, todas validadas; integridade PASS.

**G6.4 e G6.5:** concluídos sobre a população adjudicada completa.
- Relatório agregado: [`c064_g6_phase2_g64_g65_analysis.json`](../data/reports/c064_g6_phase2_g64_g65_analysis.json).
- QA independente, que re-deriva as contagens direto dos ledgers: **21/21**.

**Toda a referência é adjudicação por IA.** Concordância com ela não é acurácia validada por humanos. A revisão humana dos 60 padrões continua pendente.

## 1. Proveniência

| Segmento | Opus | GPT LOW | GPT MEDIUM | Sem subjects |
| --- | --- | --- | --- | --- |
| Probabilístico | 55 | 143 | 2 | 40 |
| Dirigido | 0 | 37 | 0 | 5 |

- Escalações GPT: 1 nova; a outra MEDIUM foi herdada do ledger Opus.
- O GPT recebeu as unidades seguintes da mesma ordem semeada. A identidade do adjudicador continua confundida com a ordem e a composição da amostra.

## 2. Haiku × Jev (amostra probabilística, ponderada por padrão, bootstrap estratificado)

| Indicador | Haiku | Jev | Haiku − Jev |
| --- | --- | --- | --- |
| Todas as decisões SUPPORTED | **0,734** [0,660; 0,804] | 0,391 [0,320; 0,465] | **+0,343** [0,239; 0,437] |
| Idem, OTHER_UNSUPPORTED tratado como apoiado | 0,913 [0,863; 0,959] | 0,741 [0,677; 0,809] | +0,171 [0,103; 0,241] |
| Alguma atribuição perdida | 0,056 [0,020; 0,099] | 0,177 [0,117; 0,238] | −0,121 [−0,180; −0,065] |
| Projeção translinguística incorreta | 0 | 0,076 [0,037; 0,117] | — |
| Ambiguidade não reconhecida | 0,022 | 0,031 | — |
| Atribuição de erro sem suporte | 1/200 padrões | 1/200 | ≈ 0 |
| Correção sem suporte | 0 | 0 | 0 |

- **Ponderado por evento**, "todas SUPPORTED" fica em 0,764 [0,51; 0,97] no Haiku e 0,565 [0,33; 0,77] no Jev.
- **McNemar** em "todas SUPPORTED", com p < 0,001 em todas as linhas:

  | Adjudicador | Só Haiku | Só Jev |
  | --- | --- | --- |
  | Combinado | 70 | 11 |
  | Opus | 21 | 1 |
  | GPT | 49 | 10 |

- **Dirigidos** (diagnóstico, sem probabilidade de inclusão): Haiku 18/37 e Jev 14/37 em "todas SUPPORTED". O Haiku teve 2 atribuições sem suporte nesses casos difíceis; o Jev, 1 atribuição e 1 correção sem suporte.
- **Concordância entre os classificadores:** o conjunto de erros coincide em 171/200 padrões e o estado em 545/677 subjects.

## 3. Sensibilidade ao adjudicador

Padronização direta sobre os estratos comuns:

| Adjudicador | Haiku todas SUPPORTED | Jev todas SUPPORTED |
| --- | --- | --- |
| Opus | 0,876 | 0,356 |
| GPT | 0,678 | 0,385 |

- **A vantagem do Haiku se mantém com os dois adjudicadores.** O nível do Haiku depende do adjudicador; o do Jev quase não depende.
- **Calibração pareada GPT × Opus (20 casos, exploratória):** conjuntos de erro iguais em 18/20 e classificações em 145/158.
- **Reteste Opus:** 5/5 pares concordantes. Isso não estabelece intercambialidade entre os adjudicadores.

## 4. OTHER_UNSUPPORTED assimétrico — mecanismo

- Só o Haiku emite `PARTIAL`.
- O GPT classificou 52 decisões do Haiku como OTHER_UNSUPPORTED:
  - 34 são `PARTIAL→ASSESSABLE` com o mesmo estado;
  - 10 são `ASSESSABLE→PARTIAL` com o mesmo estado;
  - **46/52 dão a mesma projeção nas cinco políticas.**
- O Opus fez isso em 2 casos.
- No Jev, as OTHER vêm sobretudo de `AMBIGUOUS` onde o adjudicador viu `CORRECT_SUPPORTED` (41) e de `NOT_PRESERVED|AMBIGUOUS` (26).
- Uso de `PARTIAL` no estágio 1: Opus 3,9% e GPT 3,9%.

**Interpretação:** é uma diferença de leitura da rubrica no nível de avaliabilidade, sem efeito material nos rótulos supervisionados do Haiku. Nenhum julgamento foi ajustado.

**Classificação das discrepâncias:**

| Tipo (decisões subject, Opus + GPT) | Haiku | Jev |
| --- | --- | --- |
| OTHER_UNSUPPORTED só de avaliabilidade, sem efeito na projeção | 47 | 65 |
| OTHER_UNSUPPORTED material, que altera a projeção | 7 | 59 |
| Padrões com atribuição de erro sem suporte | 3 | 2 |
| Falhas técnicas convertidas em rótulo | 0 | 0 |

Atribuições perdidas, projeções incorretas e ambiguidades não reconhecidas são discrepâncias materiais (seção 2). Falhas técnicas nunca viram observação. O ledger G6.3 registra as falhas do pipeline do classificador.

## 5. Avaliabilidade translinguística

- **Subjects com prior `NOT_PRESERVED`:** os adjudicadores marcaram `NOT_PRESERVED/UNOBSERVED` em **120/120** decisões.

  | Classificador | Decisões SUPPORTED | Restante |
  | --- | --- | --- |
  | Haiku | 120/120 | — |
  | Jev | 99/120 | OTHER e 1 projeção incorreta |

- **Candidatos só em espanhol** (copula 52, gênero/número 27, tú/usted 14): `NOT_PRESERVED` em todas as decisões, pelos dois adjudicadores.
- **Ressalva:** o prior está no payload, então isso mostra conformidade, não validação independente.

## 6. As cinco políticas

Referência: estágio 1 do adjudicador de IA, 677 linhas subject probabilísticas. Formato das células: cobertura (referência) / concordância.

| Política | Haiku | Jev |
| --- | --- | --- |
| O_FULL | 1,000 / 0,985 | 1,000 / 0,942 |
| O_EVAL | 0,756 (0,764) / 0,986 | 0,778 / 0,933 |
| PESSIMISTIC | 0,756 / 0,979 | 0,778 / 0,904 |
| **ABSTAIN** | **0,731 (0,750) / 0,998** | 0,643 / 0,995 |
| ABSTAIN_PARTIAL | 0,409 (0,421) / 1,000 | 0,368 / 1,000 |

- Os valores ponderados por desenho e os de cada adjudicador ficam a ±0,03 desses.
- Sob ABSTAIN, o Haiku decide onde a referência se abstém em apenas 4 linhas.

## 7. S0 (reconciliação estatística)

Escopo: 5.697 eventos e 11.629 linhas evento‑subject, com snapshots causais.

**Haiku:**
- Ganho de cobertura de 0,0005 (6 rótulos suaves).
- Contradições: 94. O adjudicador julgou sem suporte 6/94 (6,4%), contra 533/9.628 (5,5%) nas linhas sem contradição. **Não há discriminação.**

**Jev:**
- Ganho de cobertura 0.
- Contradições: 107, com 15 (14%) julgadas sem suporte, contra 1,1% nas demais. O sinal detecta erros do classificador mais fraco.

**Recomendação: S0 apenas descritivo**, sem rótulos suaves nem imputação, conforme os critérios pré-registrados (b) e (d).

## 8. Carga e throughput (G6.5)

**Adjudicação GPT medida:**
- Cerca de 51 mil tokens por unidade (40 mil em cache) e 436 de saída.
- 0,34 ponto da janela curta e 0,05 ponto semanal por unidade, ou cerca de 216 unidades por janela de 5 h.

**Revisão projetada** (taxa ponderada de padrões com alguma decisão não apoiada):

| Classificador | Padrões de erro | Padrões corretos |
| --- | --- | --- |
| Haiku | 0,298, ~6.586 | 0,168, ~1.249 |
| Jev | 0,666, ~14.705 | 0,436, ~3.243 |

A discordância entre Haiku e Jev é de 0,748 nos padrões de erro.

## 9. Viabilidade G6.6 (população de treino aprovada)

**Rotas determinísticas** validadas contra a adjudicação ([`c064_g66_routing_validation.json`](../data/reports/c064_g66_routing_validation.json)):

| Rota | Padrões | Eventos | Status |
| --- | --- | --- | --- |
| Já classificados no piloto (Haiku) | 385 | 15.241 | reutilizáveis |
| R0 sem subjects candidatos | 369 | 27.092 | sem chamada (nada a atribuir) |
| R1 todos os candidatos `NOT_PRESERVED` | 0 | 0 | não se aplica |
| R2 padrões corretos com detector local, 4 subjects que cumprem ≥10 casos e precisão ≥0,90 | 2.287 | 162.528 | **proposta**: precisão 120/120 e revocação 0,945 contra a IA; exige aprovação |
| Exigem classificador: erro | 21.492 | 126.118 | — |
| Exigem classificador: correto | 4.980 (7.267 sem R2) | 191.755 | — |

**Rotas de execução para 26.472 padrões** (28.759 sem R2):

| Rota | Throughput | Custo estimado | Condições |
| --- | --- | --- | --- |
| Haiku via agentes Claude Code (assinatura Pro) | ~236 por janela de 5 h | US$ 0 | ~112–122 janelas (> 550 h): **inviável** em prazo útil |
| **Haiku 5.5 pela API Anthropic, Batch API** | horas (lotes assíncronos) | **US$ 10–18** (US$ 20–35 sem lote), retries de 10% incluídos | Credencial de API (hoje só há assinatura). Aprovação de teto. Emenda de protocolo para o canal. Validação-ponte da paridade do canal. |
| Jev (API TypeSafe) | alta | ~US$ 5, medido em US$ 0,00018 por requisição | Qualidade inferior (seção 2). BLK‑1 de licença aberto. |
| Redução da população | — | — | Contingência; exige aprovação explícita |

**Recomendação:** Haiku 5.5 pela Batch API, sobre a população de treino completa.
- Teto proposto: US$ 50, com halt automático.
- Antes do lote completo, uma **validação-ponte** do canal: reexecutar via API ~40 padrões de auditoria já adjudicados (custo < US$ 0,10) e comparar com as saídas Haiku do piloto e com a referência adjudicada.
- Mesmo prompt `task.md` V3.1, mesmo contrato e mesma validação de saída.

Antes da autorização do Gate B nada foi executado. A trava `dispatch-check` recusa o envio.

## 10. Limitações

1. Referência apenas de IA; dois adjudicadores com leituras distintas de `PARTIAL`; revisão humana pendente.
2. Adjudicador confundido com a ordem da amostra.
3. Bootstrap sem correção de população finita.
4. Prior e detector estão no payload.
5. A rota R2 foi validada contra IA, em 4 subjects.
6. As estimativas de custo usam tamanhos medidos de prompt e resposta (≈4 caracteres por token, com margem). O custo real depende do canal.
