# Reprodução do piloto longitudinal de dois perfis

Ambiente: Windows 10, Python 3.12.10 (`.venv`), uv 0.12.18. Use PowerShell, porque o Bash está quebrado nesta máquina. As chaves `JEV_API_KEY` e `OPENROUTER_API_KEY` ficam em `.env` e nunca entram no bundle.

## Recomputar a partir dos artefatos (sem chamadas externas)

As respostas externas não são reproduzíveis bit a bit. O replay da avaliação usa os registros imutáveis armazenados.

```powershell
.venv\Scripts\python.exe scripts\lp_p_verify.py --phase after              # fingerprints de P
.venv\Scripts\python.exe scripts\lp_evaluate.py --run-dir runs\longitudinal-pilot-v1
.venv\Scripts\python.exe scripts\lp_analysis.py --run-dir runs\longitudinal-pilot-v1
.venv\Scripts\python.exe scripts\lp_independent_qa.py --run-dir runs\longitudinal-pilot-v1 --out $env:TEMP\independent_qa_rerun.json   # nunca sobrescrever o QA selado
.venv\Scripts\python.exe -m pytest tests\longitudinal -q
```

## Reexecução completa (requer autorização e orçamento)

```powershell
# 1. Inventário STAPLE (somente leitura dos stores congelados)
.venv\Scripts\python.exe scripts\lp_staple_inventory.py
# 2. Agenda exógena (seed 20261130, pareada)
$o=@('--run-dir','runs\NEW','--option','bank_dir=runs/longitudinal-pilot-v1/bank','--budget','configs/longitudinal/budget_pilot_v1.json')
.venv\Scripts\python.exe scripts\lp_run.py @o schedule --trajectories lp1-A-r1,lp1-D-r1 --seed 20261130
# 3. Geração: repetir até SEALED; a cada NEEDS_EXTERNAL, um subagente Claude Code
#    `lp-student-simulator` (Haiku) lê dNN_request.json e escreve dNN_response.json
powershell -File scripts\lp_gen_step.ps1 -RunDir runs\NEW
# 4. Replay prequencial (P, Jev, Qwen concorrentes por dia; 2 trajetórias em paralelo)
.venv\Scripts\python.exe scripts\lp_run.py @o --option authorization_ref=<ref> --option jev_transport=live --option qwen_transport=live replay --models P,JEV,QWEN --trajectory-workers 2 --concurrency P=1,JEV=2,QWEN=2
# 5. Avaliação, análise, QA e bundle
.venv\Scripts\python.exe scripts\lp_evaluate.py --run-dir runs\NEW
.venv\Scripts\python.exe scripts\lp_analysis.py --run-dir runs\NEW
.venv\Scripts\python.exe scripts\lp_bundle.py
```

Sem `--budget`, todos os tetos ficam em zero e qualquer chamada paga é recusada (`BUDGET_EXCEEDED`). O transporte HTTP do Qwen recusa chamadas sem `authorization_ref`, e o do Jev, chamadas pagas sem `authorization_ref`.
