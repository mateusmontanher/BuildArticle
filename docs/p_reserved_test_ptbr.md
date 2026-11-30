# Reprodução da avaliação reservada de P

A avaliação final usa PROJECT_TEST somente depois do congelamento PT3 e da autorização explícita. A atribuição reservada A1/G6.6 foi gerada à parte e permanece no workspace restrito. Os 13 braços incluem seis modelos congelados, os seis clones correspondentes e Alpha bruto. `eta=0,05` e `lambda=1` vieram exclusivamente da validação.

A partir do checkout registrado no inventário, com o ambiente instalado via `uv sync --frozen` e uma cópia local autorizada dos insumos, manifeste PT3, ledger e caches:

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$r = 'runs/p-experimental-pt2-v1'
.venv/Scripts/python scripts/p_reserved_prepare.py $r --final
.venv/Scripts/python scripts/p_reserved_evaluate.py $r
.venv/Scripts/python scripts/p_reserved_qa.py $r
.venv/Scripts/python scripts/p_longitudinal.py $r --reserved
```

Os comandos escrevem saídas novas. Para reproduzir, use uma cópia de trabalho dos insumos e preserve os artefatos concluídos. O replay retoma por identidade de estudante, lote causal e snapshot, com checkpoint local. A verificação escalar usa o alvo por identidade para recomputar Log Loss e Brier dos 13 braços. As janelas usam a ordem V0 primária e a conservadora. H(P) usa a probabilidade congelada e o controle de orçamento fixado em validação, H=9.

As previsões por snapshot, as trajetórias dos clones e o índice da amostra de dez estudantes ficam sob acesso restrito. Consulte localmente o NPZ, o ledger do braço e os stores separados. O inventário do bundle registra hashes desses artefatos. Não inclua conteúdo desses arquivos em documentação pública.
