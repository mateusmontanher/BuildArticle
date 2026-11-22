# C0.5 — Smoke tests causais

Os modelos executaram sobre **283 exemplos SLAM reais** de dez estudantes, 69 com erro. As 207 tentativas restantes continuam no CSV e ficam sem supervisão por subject. O lote não fornece uma amostra de validação de desempenho. Foram usados PyTorch 2.7.1+cu118 e CUDA na NVIDIA GTX 1660 SUPER. O pico alocado pelo PyTorch foi **18.854.912 bytes (17,98 MiB)**. Nenhum checkpoint foi persistido.

## Regressão logística P

Quatro passos SGD sobre os 283 exemplos, com `z=[α,E*,T,V,R]` calculado antes de cada resultado e intercepto aprendido. BCE **0,693147 → 0,681331 → 0,671585 → 0,663512** em 3,265 s, com gradientes finitos e probabilidades dentro do intervalo válido. Houve 80 primeiras exposições ao subject. A taxa de prior de treino foi 0,262314 e a imputação de T, 9 s. A coorte disjunta de calibração incluiu 2.526 estudantes com mais de 120 tentativas de treino oficial e 592.089 alvos binários elegíveis pelo formato. O smoke test usa sessões SLAM como proxy de lição. Empates de instante não entram no histórico causal. A perda é apenas diagnóstica do treino.

## Transformer KT

Sequência de 16 posições, dimensão 32, uma camada, quatro cabeças, feedforward 64, dropout zero e batch 16. Foram 18 batches, em 0,825 s. BCE por batch de **0,3793 a 0,9826**, primeira 0,7517 e última 0,3922. As perdas variam conforme a composição dos batches. Foram 266 janelas com prefixo observável e o máximo foi de 15 eventos históricos. O token de consulta excluiu o outcome e a duração da resposta atual. A alteração de um token futuro ativo não mudou o logit anterior. Shapes, loss, gradientes e intervalos das probabilidades passaram nas verificações.

## QA

A suite executa testes sem API real para contrato Noul, escopo, reserva atômica, falha faturável incerta, cache, CSV, empates temporais, causalidade, máscaras e otimização. O verificador independente do pipeline confere os históricos com os arquivos brutos de treino, o split, os hashes, os rótulos propagados e toda a contabilidade por chamada. A execução ocorreu sem novos CSVs de validação/teste, seleção por outcome ou treinamento dos modelos definitivos. [Central de evidências](m1_1_micro_pilot_summary.md)

Gates finais: `uv lock --check`, `uv run pytest -q` (904 testes), `uv run ruff check .`, `uv run ruff format --check .` e `uv run mypy` passaram. `uv run python scripts/audit_c05.py` verificou 10 estudantes distintos do treino, 490 tentativas brutas, 369 grupos de evidência e 297 reservas Jev auditáveis. Os digests do treino bruto e do split congelado coincidem com os manifestos M1. A auditoria usa um leitor independente do pipeline e foi conduzida nesta execução.
