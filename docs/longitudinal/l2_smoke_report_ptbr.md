# L2 — Smoke tests controlados (piloto longitudinal de dois perfis)

Data: 2026-11-30. **Saídas de smoke não são resultados experimentais.** As trajetórias de smoke usam réplicas distintas das do piloto: r9 (mock) e r8 (ao vivo), contra r1 no piloto. Por isso, nenhum exercício ou agenda do smoke é reaproveitado no L4.

## Escopo predefinido

| Smoke | Run dir | Trajetórias | Simulador | Preditores | Duração |
|---|---|---|---|---|---|
| L2a mock | `runs/longitudinal-pilot-v1-smoke-mock` | lp1-A-r9, lp1-D-r9 | MockSimulator (determinístico) | P real; Jev e Qwen com transporte mock | 50 dias |
| L2b ao vivo | `runs/longitudinal-pilot-v1-smoke-live` | lp1-A-r8, lp1-D-r8 | Haiku 5.5 (subagente `lp-student-simulator`) | P, Jev e Qwen reais | 3 dias, mais 1 calibração no dia 50 da trajetória mock |

## Resultados de engenharia

- **L2a:** agenda real (banco STAPLE de 21 subjects), geração de 50 dias com retomada após checkpoint, 2 trajetórias seladas, replay concorrente dos 3 adapters (2 trajetórias em paralelo), 2.400 associações e avaliação completa (87 arquivos, 12 figuras). Na tentativa final, 100% dos model-days ficaram OK para os 3 modelos.
- **L2b:** 6 lições do Haiku, todas válidas no schema na primeira tentativa (~8 s cada). A correção por respostas aceitas é independente do modelo: várias respostas que o Haiku tentou errar são traduções aceitas e foram corrigidas como CORRECT, por exemplo "isto é feito com vidro?". Jev e Qwen ficaram 6/6 OK, com 72 associações por trajetória.
- **Calibração no dia 50** (histórico mock, 392 eventos): Jev com 22.816 tokens de entrada (limite de 32k por pergunta); Qwen com 13.568 tokens de entrada, 500 de saída e reasoning 0, a US$0,00143 por chamada observada.
- **Gasto do smoke ao vivo:** Jev US$0,0107 (estimado; inclui a reserva integral retida por um HTTP 400) e Qwen US$0,0098 (observado). Total de US$0,020, dentro do teto do smoke (US$0,30).

## Defeitos encontrados e correções versionadas antes do L3

| # | Achado | Correção |
|---|---|---|
| SF-1 | Execução mock com tetos zerados: as reservas dos transportes mock foram recusadas (BUDGET_EXCEEDED) | `budget_mock_v1.json` com tetos fictícios (sem gasto real). Tentativa 1 arquivada em `superseded_attempt1/` |
| SF-2 | Qwen: o orçamento de contexto de 65.536 (limite superior por bytes) recusava os dias finais | `context_budget_tokens` = 200.000 (cabe na janela de 262.144 sem truncamento) |
| SF-3 | Jev: `max_tokens_exceeded` (HTTP 400) no dia 50. A serialização v1 tinha ~67 KB, cerca de 0,5 token/byte | Serialização **`lp-history-compact-v2`**: sem perda de informação, agrupada por lição, com subjects em códigos curtos (`S01..S21`) definidos uma vez. O dia 50 caiu de 67 KB para 17,6 KB. É idêntica para Jev e Qwen |
| SF-4 | Os prompts de Jev e Qwen referenciavam campos da v1 (`events`/`subjects`) | Prompts atualizados para os campos v2 (`lp-jev-next-error-noul-v2`, `lp-qwen-prompt-v2`), apenas para refletir o formato, sem ajuste de desempenho. Rodada anterior arquivada em `superseded_prompt_v1/` |
| SF-5 | Chaves do ledger determinísticas por snapshot: re-executar um snapshot colidia com uma chave antiga, e o adapter lançava exceção | Nonce por chamada nas chaves de Jev e Qwen. Execução abortada arquivada em `superseded_v1_serialization/` |

## Observações científicas preliminares (não são resultados)

- **Qwen 3.5 9B, com reasoning desligado (configuração aprovada), produz previsões quase constantes:** 0,5 em todos os subjects nos dias 1–2, valores 0/1 no dia 3 e 0,5 em 20 de 21 subjects no dia 50. O ranking resultante é dominado pelo desempate determinístico por id. Isso foi registrado, sem alterar a configuração.
- **Sondagem exploratória com reasoning `medium`** (1 chamada, US$0,0038): a saída foi truncada em 16.000 tokens após 391 s (INVALID_OUTPUT). Seria inviável sem um redesenho aprovado pelo pesquisador. A configuração congelada continua sendo reasoning desligado.
- **Jev produz scores diferenciados a partir do dia 2.** P parte do prior (0,078) e diferencia os subjects com o histórico.
- **Simulador:** prevalência de erro de ~46–54% nos dias 1–3 (A 13/24, D 11/24). O smoke curto não permite avaliar a retenção; isso será avaliado no L5 sobre as trajetórias do piloto.

## Conclusão do L2

A cadeia completa funciona com componentes reais: banco, agenda, simulador Haiku, correção, histórico, P, Jev, Qwen, ledger e avaliação. As correções SF-1 a SF-5 foram versionadas. O sistema está pronto para o freeze L3.
