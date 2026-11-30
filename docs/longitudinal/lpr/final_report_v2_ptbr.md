# Relatório final — LP-R (remediação) e LP2 (piloto controlado revisado)

Data: 2026-11-30. Branch `lp-r-remediation` (somente local). Os resultados são descritivos:
há uma trajetória simulada por perfil, e exercícios, dias e pares não são amostras
independentes. Nenhuma superioridade científica é declarada.

```text
LP-R0 PREFLIGHT                       COMPLETO
LP-R1 SIMULATOR AND TEMPORALITY       COMPLETO (C4-V2 = INCONCLUSIVE; calendário irregular só em componentes)
LP-R2 SCIENTIFIC EVALUATION           COMPLETO
LP-R3 MODEL INVESTIGATION             COMPLETO (seleção do LLM por desvio documentado, pendente de ratificação)
LP-R4 HISTORICAL INFORMATION          COMPLETO (ablação isolada corretamente, mas com pouco poder)
LP-R5 QA AND FREEZE                   COMPLETO (QA pré-freeze 12/12 após 2 correções; pós-LP2 12/12)
LP2 CONTROLLED PILOT                  EXECUTADO: 100/100 lições, 300/300 predições, 108/108 ablação
                                      Jev V2 INVÁLIDO (defeito de contrato); suplemento pós-hoc V2.1 do Jev

L6 EXPANSION                          NOT AUTHORIZED

SCIENTIFIC VERDICT                    REVISE
AUDIT BUNDLE                          data/reports/LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip
SHA-256                               ver o arquivo LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip.sha256
```

## A. Status executivo

- **LP-R0 a LP-R5 concluídos.** O LP2 foi executado integralmente sob o freeze V2
  (`data/manifests/lp2_freeze_v2.json`, SHA-256 `b59e6ff7…`, fingerprint `9f10fbab…`,
  commit 83749c0, anterior ao primeiro dispatch).
- **Achados HIGH originais.**
  - Resolvidos: H1 (desempate), H2 (C4 operacionalizado) e H3 (baselines, como método).
  - Parciais: H4 (o mecanismo de retenção existe, mas o C4-V2 realizado foi INCONCLUSIVE) e
    H5 (o Qwen degenerado foi substituído pela DeepSeek, que não degenera mas tem empates e
    fica no acaso no perfil D).
- **Achados novos.**
  - **N1 (HIGH):** a entrada calendar-v2 do Jev não informava que outcome 1 = erro, então o
    resultado V2 do Jev é inválido.
  - **N2 (HIGH):** C4-V2 INCONCLUSIVE.
  - **N3:** desvio na seleção do LLM.
  - **N5:** ablação com pouco poder.
  - **N6:** calendário irregular pronto só em nível de componente.
- **Veredito da consultoria independente: REVISE.**
- **Bloqueios restantes** (decisões do pesquisador):
  1. Ratificar ou reverter o desvio na seleção do LLM e as decisões do coordenador.
  2. Autorizar mais réplicas por perfil, necessárias para C4 e para comparar com B2.
  3. Decidir como tratar o Jev, já que o LP2 não tem resultado confirmatório dele.

## B. Execução paralela

Detalhes em `docs/longitudinal/lpr/parallel_execution_ptbr.md`.

- **Frentes em agentes paralelos:** W2 (métricas, baselines e reprodução LP1), W3A (adapter
  LLM e fixtures) e WQA (QA independente), todas junto com o coordenador (W1/W4). A
  consultoria independente rodou em paralelo com o QA pós-LP2.
- **Processos paralelos:**
  - experimento de desenvolvimento com 5 threads (uma por variante);
  - geração: A e D simultâneos em cada rodada, com 100 subagentes Haiku;
  - replay de P, replay de Jev e LLM, e ablação: 3 processos concorrentes;
  - suplemento V2.1: 2 processos.
- **Isolamento:** propriedade de arquivos sem sobreposição, porque 3,2 GB livres não
  comportavam worktrees. Só o coordenador fez commits.
- **Caminho crítico:** a geração cronológica das 100 lições (≈ 19 min). O replay e a ablação
  levaram ≈ 3 min.
- **Erros e equivalência:** 0 erros 429/5xx e 0 retries no LP2. O replay consolidado
  reutilizou 300/300 registros sem chamadas novas. A reexecução sequencial de P bate bit a bit
  com o replay paralelo (QA pós-LP2, check 11).

## C. Configuração científica (congelada antes do LP2)

- **Perfis** (`configs/longitudinal/profiles_v2.json`): A igual ao v1; D com menor retenção
  (domínio inicial 0,60; ganhos 0,70/0,45; consolidação 0,02; meia-vida de 2 d, ×1,2, teto
  4 d). Simulador INTENDED_OUTCOME (estado matemático, Haiku só materializa a resposta,
  correção STAPLE), atribuição target-only e política de co-tag NONE.
- **C4-V2:** gap pelo dia decorrido desde a última lição avaliável no alvo; curto 1–3 d,
  longo ≥ 4 d; ≥ 60 outcomes por célula. MET exige I ≥ 0,05, F_D ≥ 0,03 e I estratificado > 0.
  Característica operacional offline: 17/20 MET.
- **Agenda:** pareada e exógena (seed 20261201, replica 1), 50 lições × 4 alvos × 2
  exercícios, idêntica para A e D, schedule `a52b8ce0…`.
- **P:** checkpoint congelado `9ed355c3…`, features `[alpha, E*, V, T]` reconstruídas
  target-only a partir de timestamps.
- **Jev:** `jev-1.14.0`, Noul, ordinal, calendar-v2.
  - **Defeito:** sem legenda do outcome.
  - **V2.1:** freeze pós-hoc `data/manifests/lp2_freeze_v2_1_jev.json` (`e6e7997b…`), que só
    adiciona a legenda.
- **LLM:** DeepSeek V4.1 Flash 1017, probabilidade, rota `deepinfra/fp8` com ZDR,
  temperatura 0, seed 1, reasoning none.
  - Substitui o Qwen 3.5 9B. A regra mecânica de fallback teria escolhido o ranking direto da
    DeepSeek, que não é informativo (τ de ordem de entrada 0,013).
- **Janelas:** últimos 5, 10 e 20 dias de calendário, mais o histórico completo como
  controle; âncoras nas lições 25, 30, …, 50.

## D. Resultados científicos principais (LP2 V2, 304 pares comparáveis)

| Modelo | Conc. A | Conc. D | Macro | Micro | LL | Brier | Cobertura | Custo US$ | Latência ms | Pares empatados |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| P | 0,676 | 0,624 | 0,650 | **0,648** | 0,575 | 0,187 | 100% | ≈4,8e-6 (CPU, estimado) | 3,6 | 10,5% |
| LLM DeepSeek | 0,648 | 0,497 | 0,572 | 0,566 | 0,550 | 0,184 | 100% | 0,0222 (observado) | 3.490 | 27,6% |
| Jev V2 (**inválido**) | 0,335 | 0,491 | 0,413 | 0,419 | N/A (ordinal) | N/A | 100% | 0,0821 (estimado) | 968 | 7,6% |
| Jev V2.1 (pós-hoc) | 0,597 | 0,518 | 0,558 | 0,554 | N/A | N/A | 100% | 0,0849 | 971 | 5,6% |
| B0 nulo | 0,500 | 0,500 | 0,500 | 0,500 | N/A | N/A | — | 0 | — | 100% |
| B1 prevalência | 0,500 | 0,500 | 0,500 | 0,500 | 0,546 | — | — | 0 | — | 100% |
| B2 frequência | 0,662 | 0,612 | 0,637 | 0,635 | **0,542** | **0,180** | — | 0 | — | 24,3% |
| B3 alpha | 0,655 | 0,612 | 0,633 | 0,632 | 0,574 | 0,185 | — | 0 | — | 24,3% |

- **Contra as baselines:** P supera B2 em +0,013 de concordância (IC bootstrap de 90%
  [−0,011; 0,036], descritivo), mas B2 é melhor em LL e Brier. O LLM fica abaixo de B2 e no
  acaso no perfil D.
- **Calibração:** P está mal calibrado para a prevalência simulada (p médio 0,199 contra
  0,234 observado; ECE 0,074).
- **Métricas secundárias:**
  - AUC within-day: P 0,614, B2 0,604, LLM 0,558.
  - Kendall médio: P 0,228, B2 0,221, LLM 0,095.
  - Precision@2: P 0,512, B2 0,509.
- **Evolução longitudinal** (concordância nas lições 1–20 → 21–50):
  - P 0,614 → 0,674; B2 0,572 → 0,683; LLM 0,511 → 0,608.
  - A prevalência observada cai ao longo do tempo (figura 13), e essa queda é separada da
    qualidade preditiva (figuras 3 e 4).
- **Por profundidade histórica** (P): 0 → 0,507; 1–2 → 0,639; 3–5 → 0,701; 6+ → 0,664.

## E. Ablação de informação histórica

Concordância micro, 2 trajetórias × 6 âncoras, ≈ 30 pares por janela. É descritiva e tem
pouco poder.

| Janela | P | LLM | Jev V2 (inválido) | Jev V2.1 | B2 | B3 |
|---|---:|---:|---:|---:|---:|---:|
| 5 dias | 0,450 | 0,583 | 0,417 | 0,500 | 0,600 | 0,600 |
| 10 dias | 0,700 | 0,767 | 0,400 | 0,667 | 0,800 | 0,800 |
| 20 dias | 0,833 | 0,767 | 0,233 | 0,583 | 0,833 | 0,833 |
| completo | 0,867 | 0,767 | 0,267 | 0,617 | 0,850 | 0,850 |

- **P e as baselines de frequência** melhoram de 5 para 20 dias e mudam pouco de 20 dias para
  o histórico completo. A curva de P acompanha a de B2, então não há evidência de valor
  incremental de P além da frequência histórica.
- **LLM:** satura em 10 dias.
- **Custo e contexto por chamada** (5 → 10 → 20 dias → completo):
  - Jev: US$ 0,00036 → 0,00048 → 0,00072 → 0,0011; tokens 8,6k → 11,5k → 17,1k → 26,3k.
  - LLM: US$ 0,00034 → 0,00036 → 0,00061 → 0,00024; tokens 3,2k → 4,9k → 8,2k → 13,7k.
  - O custo do LLM no histórico completo é distorcido por cache de prompt (84,5% dos tokens de
    prompt vieram do cache).
- **Isolamento:** a membership de todas as janelas foi verificada de forma independente
  (QA pós-LP2, check 6). A ablação mede o valor de *acesso* à informação, não que praticar
  por mais tempo cause aprendizado.

## F. Validade do simulador

- **Prevalência:** A 0,183 e D 0,285, dentro das faixas congeladas.
- **Pretendido vs observado:** 11/400 divergências em A e 17/400 em D. Houve 0 respostas
  rejeitadas e 0 regenerações para alcançar um outcome.
- **Suporte C4:** curto 176, longo 182 e primeira exposição 42 por perfil, igual ao planejado.
- **C4-V2:**
  - F_A = 0,056, F_D = 0,075, **I = 0,019** (estratificado 0,045; IC bootstrap por subject
    [−0,074; 0,109]), logo **INCONCLUSIVE**.
  - Pelas probabilidades do próprio simulador, I esperado = 0,134. Pelos outcomes
    pretendidos, I = 0,041.
  - O mecanismo existe, mas a única trajetória realizada ficou na cauda baixa.
  - Uma D com erro geral maior não foi tratada como evidência de esquecimento.
- **Target-only:** as transições de estado foram reconstruídas de forma independente com
  diferença 0,0, e alterar co-tags não muda P (8/8).
- **Limitação:** os outcomes simulados são materializados por um LLM a partir de um modelo
  matemático. Não são aprendizes humanos.

## G. Resultados operacionais

- **Gasto externo total:** US$ 0,3868 dos US$ 3,00 autorizados, em ledger único, sem recusas e
  sem reservas abertas.
  - Desenvolvimento: US$ 0,140.
  - Smoke: US$ 0,003.
  - LP2 V2: Jev US$ 0,1008 e LLM US$ 0,0379, com 136 chamadas cada.
  - V2.1 do Jev: US$ 0,1047.
- **Natureza dos valores:** o custo do Jev é estimado (tokens × preço fixado); o do LLM é o
  `usage.cost` informado pelo provedor; o de P é estimado a partir da CPU medida (timer com
  resolução de 15,6 ms).
- **Tokens:** Jev em média 19,5k de entrada por chamada no histórico completo; LLM 9,7k de
  entrada, 0 de reasoning, cache de 84,5%.
- **Latência média:** P 3,6 ms, Jev 968 ms, LLM 3,49 s.
- **Simulador:** 100 dispatches e 100 aceites, 1,44 M tokens totais do harness, 805 s. O
  custo de API não é reportado (null, nunca zero).
- **Ledger de tentativas:** completo, verificado na QA pós-LP2 (check 4).

## H. Consultoria independente

- **Veredito:** **REVISE**. 0 CRITICAL, 2 HIGH (N1, N2), 5 MEDIUM, 6 LOW.
- **Reprodução:** todos os números foram reproduzidos de forma independente e conferem
  exatamente (concordâncias, LL/Brier, C4, ablação, LP1 corrigido e total do ledger).
- **QA independente:**
  - Pré-freeze: 2 defeitos encontrados e corrigidos com testes de regressão; depois, 12/12.
  - Pós-LP2: 12/12, com 62 comparações de métricas dentro de 1e-9.
- **Questões científicas pendentes:**
  - Nenhum competidor supera B2 de forma robusta.
  - C4 inconclusivo com uma réplica.
  - Não há resultado confirmatório do Jev.
  - A seleção do LLM não foi pré-registrada.
- **Prontidão para expansão:** a engenharia está pronta (contratos, ledgers, freeze,
  isolamento). A evidência ainda não sustenta recomendar L6. Antes disso: réplicas por
  perfil, decisão sobre o Jev e calendário irregular no engine.

## I. Entrega de artefatos

| Item | Caminho |
|---|---|
| Relatório final | `docs/longitudinal/lpr/final_report_v2_ptbr.md` |
| Matriz de remediação | `docs/longitudinal/lpr/remediation_matrix_final_ptbr.md` |
| Registro de decisões | `docs/longitudinal/lpr/lpr0_preflight_decisions_ptbr.md` |
| Freeze V2 / V2.1 do Jev | `data/manifests/lp2_freeze_v2.json` / `data/manifests/lp2_freeze_v2_1_jev.json` |
| Desenvolvimento LLM | `runs/longitudinal-pilot-v2/llm_dev/` |
| Execução LP2 | `runs/longitudinal-pilot-v2/lp2/` (V2.1: `runs/longitudinal-pilot-v2/lp2_jev_v2_1/`) |
| Ablação | `runs/longitudinal-pilot-v2/lp2/ablation/` |
| Métricas | `runs/longitudinal-pilot-v2/lp2/analysis/metrics.json`, `tables_ptbr.md` |
| Figuras | `runs/longitudinal-pilot-v2/lp2/analysis/figures/` |
| Ledger de custo | `runs/longitudinal-pilot-v2/ledger/` |
| Consultoria | `docs/longitudinal/lpr/consulting_review_v2_ptbr.md` |
| Reprodução | `docs/longitudinal/lpr/reproduction_v2_ptbr.md` |
| L6 (não executado) | `docs/longitudinal/lpr/l6_readiness_ptbr.md` |
| Bundle | `data/reports/LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip` (+ `.sha256`) |

**Quality gates finais:** saídas em `runs/longitudinal-pilot-v2/qa/quality_gates_final/`.
Falhas preexistentes (formatação ruff em arquivos de outras frentes) estão listadas à parte
em `ruff_format_classification.json`.
