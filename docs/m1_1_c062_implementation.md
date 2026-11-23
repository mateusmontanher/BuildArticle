# M1.1 C0.6.2 — censo Jev V3 pago + benchmark offline de ensemble (implementação)

Pacote `src/buildarticle/data/c062/`. Relatório: `data/reports/m1_1_c062_report.md`; bundle: `data/reports/m1_1_c062_ENSEMBLE_REVIEW_BUNDLE.zip`; ADR-0020. Dados locais (gitignored): `data/processed/m1_1_c062/`.

| módulo | papel |
| --- | --- |
| `execute.py` | preflight (re-deriva o plano e confere o fingerprint `2b06c135…`), ledger `c062_*`, `Runner` idempotente com reserva pessimista e teto de US$ 0,15, execução do censo |
| `cli.py` | `preflight`, `run --approved-plan <fingerprint>`, `status` |
| `states.py` | recuperação em três estados por assunto da decisão hierárquica do Jev V3 |
| `master.py` | uma linha por chave de conteúdo (200), observações originais preservadas |
| `strategies.py` | agregadores S0–S7 (stdlib, determinísticos; copiado para o bundle) |
| `analysis.py` | métricas, estabilidade/sensibilidade, complementaridade, roteamento, custo |
| `artifacts.py`, `reports.py`, `narrative.py`, `report_pt.py` | arquivos de dados e relatórios (todo número é calculado) |
| `build.py` | monta o ZIP, audita e verifica; `reproduce_offline.py` reproduz as estratégias sem repositório |

Comandos (PowerShell; Bash indisponível nesta máquina):

```text
python -m buildarticle.data.c062.cli preflight                       # offline
uv run --no-sync --env-file .env python -m buildarticle.data.c062.cli run --approved-plan <fingerprint>   # pago
python -m buildarticle.data.c062.build                               # monta e verifica o bundle (offline)
```

A execução paga só é possível com o fingerprint aprovado e `JEV_API_KEY`; reexecutar não reenvia requisições já bem-sucedidas. Configuração autoral: `configs/c062/` (relações de compatibilidade exploratórias, adjudicações de IA, casos diagnósticos).
