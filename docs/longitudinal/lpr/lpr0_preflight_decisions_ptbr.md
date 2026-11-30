# LP-R0 — Registro consolidado de decisões de preflight

Data: 2026-11-30. Todas as decisões abaixo precedem a execução do LP2 e foram congeladas em
`data/manifests/lp2_freeze_v2.json`. Rótulos:

- **FECHADA (pesquisador)**: decisão fechada na especificação LP-R ou declarada pelo pesquisador.
- **COORDENADOR (pendente de ratificação)**: decisão tomada pelo agente coordenador, com base em
  evidência de desenvolvimento, para não bloquear a execução autônoma. Pode ser revertida pelo
  pesquisador; a reversão exige nova versão do freeze.

| # | Tema | Decisão | Rótulo | Evidência |
|---|---|---|---|---|
| 1 | Perfis A e D | A inalterado em relação ao v1. D "menor retenção": domínio inicial 0,60; ganhos 0,70/0,45; consolidação 0,02; meia-vida inicial 2 d, crescimento ×1,2, teto 4 d; lapso ×0,6 (`configs/longitudinal/profiles_v2.json`) | COORDENADOR | 7 candidatos em `runs/longitudinal-pilot-v2/simulator_diagnostics/candidate_c*.json`; escolha pela estrutura C4 do próprio simulador, nunca por saída de competidor |
| 2 | Dinâmica de retenção | Curvas offline com 20 seeds de agenda e de simulador, banco STAPLE real e agenda V2. Com os parâmetros congelados, o erro por bin de gap fica: A ≈ 0,22 plano; D 0,18 (1 d) → 0,29 (2–3 d) → 0,32 (4–7 d) → 0,34 (8+ d). Primeira exposição: A 0,32, D 0,42 | COORDENADOR | `final_cotag_0.json` |
| 3 | Definição C4-V2 | Gap = dia decorrido atual − dia da última lição anterior com outcome avaliável no alvo. A lição corrente é excluída, as duas exposições do alvo compartilham o gap e primeiras exposições ficam em separado. Curto = 1–3 d; longo ≥ 4 d. `F_u = erro_longo − erro_curto`; `I = F_D − F_A` | Definição FECHADA (spec); limiares COORDENADOR | freeze `c4_v2` |
| 4 | Limiares quantitativos C4-V2 | Exige ≥ 60 outcomes avaliáveis por célula. **MET** se I ≥ 0,05, F_D ≥ 0,03 e I estratificado (período × profundidade) > 0. **NOT_MET** se I < 0 ou F_D ≤ 0. Caso contrário, **INCONCLUSIVE**. Característica operacional offline com renderização perfeita: 17/20 MET e 3/20 INCONCLUSIVE | COORDENADOR | `final_cotag_0.json` |
| 5 | Suporte mínimo | 60 outcomes avaliáveis por perfil × {curto, longo}. O suporte planejado é de 176 (curto) e 182 (longo) por perfil | COORDENADOR | auditoria da agenda no freeze |
| 6 | Modo do simulador | INTENDED_OUTCOME: o estado matemático privado decide o outcome pretendido, o Haiku só materializa a resposta e a correção STAPLE decide o outcome observado | COORDENADOR | LP1 DESCRIPTOR: 0/216 erros em "solid" contra 8% de probabilidade do modelo; 37,4% observado contra 30,5% do modelo; concordância pretendido/observado de 63% (`simulator_mode/lp1_descriptor_evidence.json`) |
| 7 | Dificuldade incidental de co-tags | Política NONE (`co_tag_risk_weight` = 0). A atribuição de outcome e de exposição continua só no alvo | Atribuição FECHADA (pesquisador); política COORDENADOR | Com 0,10 e 0,25, o erro de A sobe de 0,233 para 0,294 e 0,376, e I cai de 0,121 para 0,096 e 0,067 |
| 8 | Serialização histórica | `lp-history-calendar-v2`: índice de lição e dia decorrido distintos, timestamps exatos e semântica target-only explícita, igual para Jev e LLM | COORDENADOR | `contracts.serialize_history_calendar_v2` |
| 9 | Variantes de LLM | DeepSeek V4.1 Flash 1017, modo probabilidade, calendar-v2, rota `deepinfra/fp8` com ZDR, temperatura 0, seed 1, reasoning none. Substitui o Qwen (um único competidor LLM) | **COORDENADOR — desvio documentado da regra de fallback** | `llm_dev/selection_decision.json` |
| 10 | Configuração de provedor | OpenRouter com `data_collection=deny`, ZDR, sem fallbacks e `require_parameters`. Qwen de controle em `deepinfra/bf16` | COORDENADOR | catálogo público e lista ZDR consultados em 2026-11-30 |
| 11 | Amostra de desenvolvimento | Snapshots LP1 nas lições 4, 8, …, 48 × {A, D} (24), mais permutação de ordem em 12/28/44 e 6 fixtures sintéticas target-only | COORDENADOR (congelado antes das chamadas, commit b09d1c8) | `llm_dev/plan.json` |
| 12 | Âncoras da ablação | Lições 25, 30, 35, 40, 45 e 50; janelas de 5, 10 e 20 dias de calendário; controle com histórico completo | COORDENADOR | freeze `historical_ablation` |
| 13 | Número de trajetórias | 1 por perfil (A, D) | FECHADA (spec: LP2 com os dois tipos originais e 50 lições) | — |
| 14 | Orçamento externo | Teto global de US$ 3,00 (Jev 0,80; slot LLM 2,20) em um único ledger SQLite compartilhado | FECHADA (pesquisador, LP-R0) | `configs/longitudinal/budget_lpr_v2.json` |
| 15 | Processamento de dados | O pesquisador declarou a retenção desativada em todos os provedores. As requisições usam `data_collection=deny` e ZDR. A declaração não foi verificada de forma independente | FECHADA (declaração do pesquisador) | — |
| 16 | Baselines | B0 nulo; B1 Laplace (E+1)/(N+2); B2 frequência com força 5 rumo a B1; B3 alpha com m = 10 e prior 110244/1291189. Todas prequenciais e target-only | Fórmulas FECHADAS (spec); força de B2 COORDENADOR | freeze `baselines` |
| 17 | Custo de P | CPU e wall medidos em processo só de P. Preço de c7i.large a US$ 0,08925/h por 2 vCPU, como premissa ESTIMADA, reportado à parte da medição | COORDENADOR (resolve L1) | freeze `cost_assumptions` |

## Decisões que o pesquisador deve ratificar

1. O desvio na seleção do LLM (#9). Pela regra mecânica, a escolhida seria `deepseek_rank_cal2`,
   que não é informativa: τ de ordem de entrada 0,01 e concordância de desenvolvimento 0,471.
2. Os parâmetros de D (#1) e os limiares do C4-V2 (#4), definidos antes do LP2 com base em
   diagnósticos do próprio simulador.
3. A política de dificuldade incidental NONE (#7).
4. Eventual inclusão de Qwen e DeepSeek juntos, que não está autorizada e por isso não foi feita.
