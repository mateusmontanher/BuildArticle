# LONGITUDINAL_COMPARISON_PILOT_V2 — guia do bundle

Este bundle reúne a evidência da remediação LP-R (LP-R0 a LP-R5), do piloto controlado revisado
LP2 e do suplemento pós-hoc V2.1 restrito ao Jev. O bundle LP1 original
(`LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip`, SHA-256 `50ea9792…`) não foi alterado.

| Seção | Conteúdo |
|---|---|
| 00_inventory | este guia e `inventory.json`, com o SHA-256 de cada membro |
| 01_lp1_preservation | integridade do LP1, métricas originais e corrigidas, revisão LP1 |
| 02_preflight | preflight LP-R0 e registro consolidado de decisões |
| 03_remediation_matrix | matriz de remediação final e inicial |
| 04_shared_contracts | contratos compartilhados V2 |
| 05_parallel_execution | log de workstreams e relatório de paralelismo |
| 06_target_only_remediation | código e testes da atribuição target-only |
| 07_simulator_diagnostics | perfis v1/v2, diagnósticos multi-seed, evidência DESCRIPTOR vs INTENDED_OUTCOME |
| 08_retention_and_C4 | análise C4-V2 do LP2 |
| 09_temporal_calendars | testes de calendário, janelas e gaps |
| 10_staple_sampling | agenda exógena pareada congelada |
| 11_metrics_and_baselines | métricas tie-aware, baselines e testes |
| 12_llm_development_experiment | plano congelado, saídas, análise e decisão de seleção (qwen/, deepseek/) |
| 13_experimental_freeze | freeze V2, freeze V2.1-Jev, candidato, smoke e configurações |
| 14_lp2_trajectories | trajetórias seladas, requests e respostas do simulador, ledger de tentativas |
| 15_shared_histories | fingerprints dos prefixos históricos por lição |
| 16_predictions | predições e respostas brutas por modelo |
| 17_observed_outcomes | outcomes observados e associações predição-outcome |
| 18_historical_information_ablation | âncoras, janelas, membership, predições e alvos |
| 19_scientific_metrics | `metrics.json` e tabelas |
| 20_cost_and_latency | operações e export do ledger de orçamento |
| 21_figures | 18 figuras em SVG com os dados em CSV/JSON (e o suplemento V2.1 do Jev) |
| 22_independent_qa | QA pré-freeze (execução 1 com 2 FAIL; reexecução 12/12), QA pós-LP2 e quality gates |
| 23_consulting_review | revisão de consultoria independente V2 |
| 24_reproduction | comandos, scripts, `pyproject`/`uv.lock` e patch de código contra o baseline LP1 |
| 25_l6_readiness | **L6 READINESS — NOT EXECUTED** |
| FINAL_REPORT | relatório final em português |

O suplemento V2.1 do Jev é **pós-hoc**: foi criado depois de observar o resultado V2 do Jev e
corrige apenas o contrato de entrada do Jev. Ele não substitui o resultado V2, que permanece
registrado como inválido por defeito de contrato.
