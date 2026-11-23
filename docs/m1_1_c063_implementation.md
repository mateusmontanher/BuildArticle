# M1.1 Gate C0.6.3 — Rotulação linguística por presença (implementação)

Decisão: [ADR-0021](adr/ADR-0021-c063-presence-based-labeling.md). Relatório do experimento: `data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip` (README_FIRST.md, report.md).

## Módulos (`src/buildarticle/data/c063/`)

| Módulo | Papel |
|---|---|
| `definitions.py` | reescrita por presença dos 38 subjects (regra +/−, papel do prompt, exemplos, status) |
| `taxonomy.py` | monta, congela e renderiza `linguistic-presence-c063-v1`; delta CSV; hash LF-normalizado |
| `protocol.py` | schema e validador `c0.6.3-haiku-presence-v1`; arms A/B/C |
| `sampling.py` | 20 âncoras + 80 itens novos, determinístico, sem saídas dos protocolos novos |
| `runs.py` / `cli.py` | planejamento, diretórios opacos de run, claim/ingest/retry idempotentes |
| `export.py`, `compute.py`, `metrics_core.py` | saídas normalizadas e todas as métricas (stdlib; a mesma lógica vai no bundle) |
| `operational.py` | projeção SLAM somente leitura (aliases por hash, `split-v1`) |
| `jevplan.py` | plano Jev Noul-flat de presença (nunca chama a API) |
| `diagnostics.py`, `narrative*.py`, `build.py`, `reproduce_offline.py` | diagnóstico, prosa, bundle e reprodução offline |

Configuração: `configs/c063/worker-instructions-presence-v1.md`, `configs/c063/ai_diagnostics_v1.json`.

## Como reproduzir

```
python -m buildarticle.data.c063.cli prepare          # congela taxonomia, amostra e 12 runs (recusa sobrescrever)
python -m buildarticle.data.c063.cli claim --run R01  # depois: Agent(model=haiku, effort=high) lê runs/R01/*
python -m buildarticle.data.c063.cli ingest --run R01 --model <id> --usage subagent_tokens=N,duration_ms=M
python -m buildarticle.data.c063.build                # bundle + ZIP (exige data/processed/m1_1_c063/test_report.md)
python code/reproduce_offline.py                      # dentro do bundle extraído; sockets bloqueados
```

Dados (gitignored): `data/processed/m1_1_c063/` (fila, runs, amostra, plano, saídas). A taxonomia e o delta ficam em `data/taxonomy/`.

## Invariantes

- Taxonomia/protocolo antigos nunca são reescritos; a fila antiga só ganhou o parâmetro opcional `validator`.
- Um evento SLAM = um registro; a visão por subject é índice, peso por evento.
- Sem Jev pago, sem API paga; Haiku via `Agent` nativo (a MCP do T3 não conectou).
- `ingest` de um run já ingerido é recusado (marcador `claims/<run>.done.json`).
