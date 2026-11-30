# M2/M3 — Treinamento e validação científica de P

Uso local restrito. O pesquisador autorizou a retomada do protocolo em 29/11/2026 sob a interpretação de pesquisa acadêmica especializada e não concorrencial, sem aplicação pública. O [registro anterior](p_training_validation_blocker_ptbr.md) preserva o histórico da interrupção. A decisão de retomada o sucede. O estado de autorização é `RESEARCHER_AUTHORIZED / CONTRACTUAL_INTERPRETATION_UNCONFIRMED`.

## Contratos

- [Especificação M2/M3](https://app.notion.com/p/4275ccb50fb881eab04ae484954bd626)
- [Especificação científica](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e)
- [Fechamento C2](c2_closure_ptbr.md), [fechamento V0](v0_closure_ptbr.md), [regra de janelas V0](adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md)
- [Configuração congelada](../configs/p_training_v1.json). A divisão por estudante, o eixo P30 e a supervisão event-subject ficam fixos. O holdout PROJECT_TEST permanece reservado.

## Reprodução em PowerShell

A partir do checkout deste commit e do ambiente local com `uv sync --frozen`, usar os stores congelados descritos nos manifestos. Os scripts exigem um diretório de execução novo. As previsões e a amostra por estudante ficam na árvore local ignorada `runs`.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$experiment = 'runs/p-reproduction'
$replica = 'runs/p-reproduction-replica'
$verification = 'runs/p-reproduction-verification'
New-Item -ItemType Directory $verification | Out-Null
.venv/Scripts/python scripts/p_integrity.py "$verification/integrity-before.json"
.venv/Scripts/python scripts/p_train.py $experiment
.venv/Scripts/python scripts/p_train.py $replica
.venv/Scripts/python scripts/p_science.py $experiment
.venv/Scripts/python scripts/p_longitudinal.py $experiment
.venv/Scripts/python scripts/p_qa.py $experiment $replica
.venv/Scripts/python scripts/p_sample.py $experiment
.venv/Scripts/python scripts/p_figures.py $experiment
.venv/Scripts/python scripts/p_integrity.py "$verification/integrity.json"
```

Para o encerramento auditável, execute pytest, Ruff, mypy strict e a checagem do lockfile. Preserve a saída em `$verification`. Inclua o parecer consultivo em `$experiment/consulting_report.md`, o caso sintético em `$experiment/synthetic_example.json` e a especificação do pesquisador em `$experiment/researcher_specification.txt`. Gere o relatório e o ZIP com os comandos abaixo.

```powershell
.venv/Scripts/python scripts/p_report.py $experiment $verification
.venv/Scripts/python scripts/p_bundle.py $experiment $verification
```

`predictions.npz` usa chaves por configuração e IDs de snapshot V0. O manifesto associa esse arquivo à configuração, à revisão V0 e aos coeficientes por hash. As features originais são reproduzíveis via `PredictionInputs().numeric_matrix(m,h)`. A transformação usa as médias e escalas do candidato correspondente, registradas em `grid.json`. Use `np.load(..., allow_pickle=False)`. Os números da amostra de auditoria têm origem, alvos e janelas em arquivos separados. O ZIP inclui hashes e reprodutores locais para a evidência por linha.

Para inferência, obtenha `x` na ordem do modelo, com o prior adequado à inferência e os preenchimentos congelados, e aplique:

```python
from math import exp, fsum

def predict_p(x, model):
    z = ((xi - mu) / s for xi, mu, s in zip(x, model["mean"], model["scale"], strict=True))
    logit = model["intercept"] + fsum(wi * zi for wi, zi in zip(model["weights"], z, strict=True))
    return 1 / (1 + exp(-logit)) if logit >= 0 else exp(logit) / (1 + exp(logit))
```

Os ICs são descritivos, condicionados aos modelos selecionados na validação. A supervisão combina regras e rótulos assistidos por IA. O preditor estima a probabilidade do erro definido por essa política. A comparação P–Alpha mede o ganho conjunto da transformação logística e dos atributos adicionais. A contribuição isolada de cada atributo exigiria uma ablação. O protocolo longitudinal muda o alvo observado ao mudar H. O braço SGD permanece condicional a uma unidade causal aprovada.
