# Reprodução — LP-R / LP2

Todos os comandos rodam a partir da raiz do repositório, com `.venv\Scripts\python.exe`
(Windows). As saídas vão para `runs/longitudinal-pilot-v2/` e nunca para o diretório do LP1.

## Verificações sem custo (offline)

```text
# integridade e reprodução corrigida do LP1 (somente leitura)
python scripts/lpr_lp1_reproduce.py --check
# QA independente pré-freeze (fórmulas próprias)
python scripts/lpr_independent_qa.py pre-freeze
# QA independente pós-LP2 (recalcula métricas, janelas, C4 e ledger)
python scripts/lpr_independent_qa.py post-lp2 --run-dir runs/longitudinal-pilot-v2/lp2
# diagnósticos do simulador (20 seeds, renderização mock)
python scripts/lpr_simulator_diagnostics.py --profiles configs/longitudinal/profiles_v2.json --seeds 1-20 --co-tag-risk-weight 0 --out <arquivo>
python scripts/lpr_simulator_mode_evidence.py --out <arquivo>
# análise e figuras: grave sempre em um diretório NOVO; nunca reescreva runs/longitudinal-pilot-v2/lp2/analysis
# (compare depois com: python scripts/lpr_independent_qa.py post-lp2 --run-dir runs/longitudinal-pilot-v2/lp2)
python scripts/lp2_analysis.py --run-dir runs/longitudinal-pilot-v2/lp2 --freeze data/manifests/lp2_freeze_v2.json --out <diretório novo, fora do run selado>
python scripts/lp2_figures.py --metrics runs/longitudinal-pilot-v2/lp2/analysis/metrics.json --dev runs/longitudinal-pilot-v2/llm_dev/analysis.json --selection runs/longitudinal-pilot-v2/llm_dev/selection_decision.json --parallel-log runs/longitudinal-pilot-v2/parallel/workstream_log.jsonl --out <diretório novo>/figures
python -m pytest tests/longitudinal -q
```

## Execução (pode ter custo; exige autorização)

Os argumentos comuns ficam em `runs/longitudinal-pilot-v2/freeze/lp2_common_args.txt`. O
replay ao vivo recusa rodar se o SHA-256 do freeze não confere com
`--option freeze_sha256` ou se o status não é `FROZEN`.

```text
python scripts/lpr_llm_dev.py freeze-plan | run --live | analyze
python scripts/lp2_freeze.py final --smoke-report ... --qa-report ...   # recusa sobrescrever
python scripts/lp2_gen_step.py --run-dir runs/longitudinal-pilot-v2/lp2 --trajectories lp2-A-r1,lp2-D-r1 --lp-run-args "<common>"
#   -> para cada dNN_request.json: subagente Claude Code lp-student-simulator (Haiku)
python scripts/lp_run.py --run-dir runs/longitudinal-pilot-v2/lp2 <common> replay --models P
python scripts/lp_run.py --run-dir runs/longitudinal-pilot-v2/lp2 <common> replay --models JEV,QWEN --trajectory-workers 2
python scripts/lp2_ablation.py --run-dir runs/longitudinal-pilot-v2/lp2 --freeze data/manifests/lp2_freeze_v2.json --lp-run-args "<common>"
```

## Limites da reprodução

- As respostas do simulador (Haiku via assinatura do Claude Code) não são reproduzíveis
  bit a bit. As respostas aceitas, as correções e os hashes ficam preservados. O uso de
  tokens e a cobrança da API não são reportados e foram registrados como desconhecidos.
- As chamadas a Jev e à DeepSeek não são determinísticas no provedor. As respostas brutas
  ficam preservadas em `runs/longitudinal-pilot-v2/lp2/raw/`, endereçadas por SHA-256. Todas
  as métricas podem ser recalculadas a partir dos registros salvos, sem nova inferência.
- O banco STAPLE (`runs/longitudinal-pilot-v1/bank`) é local, sob licença CC BY-NC. O bundle
  inclui requests e respostas do simulador, seguindo o precedente do bundle LP1, mas não
  inclui o banco completo.
