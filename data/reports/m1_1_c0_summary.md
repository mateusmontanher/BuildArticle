# M1.1 Gate C0 — Relatório de execução

**Veredito do C0: COMPLETE.** O cache está vazio para a taxonomia pedagógica e os 32.558 candidatos do escopo do estudo estão em dry-run. A execução fez zero chamadas ao Jev e a outros provedores, zero inferências locais e teve custo de US$ 0. M1 segue parcial. C0.5 e os gates seguintes estão pendentes.

## Entregáveis

- [Implementação e contrato](../../docs/m1_1_c0_implementation.md) com as regras de identidade, entradas verificadas e instruções de execução.
- [Contagens e reconciliação](m1_1_c0_deduplication_report.md), [auditoria de identidade](m1_1_c0_identity_audit.md), [simulação de custo](m1_1_c0_cost_estimate.md) e [métricas em JSON](../manifests/m1_1_c0_metrics.json).
- SQLite local com 64.318 representações de evidência, sendo 49.058 com evidência suficiente e 15.260 representações parciais de escuta. O mapa contém 1.682.171 ocorrências de fonte. A amostra de dry-run, a base SQLite e o arquivo local de exemplos textuais ficam em `data/processed/m1_1_c0/`.

## Evidência de QA

| Comando | Resultado |
|---|---|
| `uv lock --check` | PASS, 18 pacotes resolvidos |
| `uv run pytest -q` | PASS, 890 testes, dos quais 18 novos |
| `uv run ruff check .` | PASS |
| `uv run ruff format --check .` | PASS |
| `uv run mypy` | PASS, 119 arquivos verificados |
| `uv run python -m buildarticle.data c0-build` | PASS, execução idempotente e verificação das entradas, 59 s |
| `uv run python -m buildarticle.data c0-build --output data/processed/m1_1_c0_final` | PASS, reconstrução independente em cache vazio, 300 s |
| `uv run python data/processed/m1_1_c0/compare_runs.py` | PASS, JSONs byte a byte e equivalência linha a linha das tabelas, à parte o timestamp de inserção de evidência |
| `uv run python scripts/audit_c0.py` | PASS, 1.682.171 registros conferidos diretamente e 112 digests |
| `uv run python -m buildarticle.data splits-validate --events data/processed/slam/events/en_es.jsonl.gz data/processed/slam/events/es_en.jsonl.gz data/processed/slam/events/fr_en.jsonl.gz` | PASS, 17 checks, 1.619.729 eventos, 6.448 estudantes e zero sobreposição indevida |

O verificador de QA lê fontes brutas por um parser independente do pipeline M1/C0, recalcula o hash de cada linha de origem, confere as chaves e os status persistidos e valida a ligação de cada evento M1 pelo ID de tentativa. Também revalida os 112 SHA-256 de fonte e o digest do split congelado. O SQLite passou em `quick_check` e `foreign_key_check`. Essa é uma revisão técnica por método independente, conduzida nesta execução. A revisão pedagógica por pesquisador pertence aos gates posteriores.

O teste de concorrência abre oito conexões e confirma uma entrada de cache e uma reserva. A injeção de falha na auditoria confirma que a transição volta ao estado anterior. Testes de versão, revisão, cache hit e cobrança incerta usam dados sintéticos. O dry-run foi testado com sockets proibidos. A projeção de custos foi conferida com um caso numérico conhecido e permanece condicionada a preço e tokenizer. A reconstrução mediu pico observado de aproximadamente 365 MiB no processo Python e produziu SQLite de 1,87 GB. Os tempos são medições desta máquina com outras verificações concorrentes.

- SHA-256 do JSON de métricas `add9ba6f762efe8004be4498ef22577d7fe151f8c167512097534d7954cb5bd8`.
- SHA-256 do JSON de dry-run `ae9ff02f0aceaaaacfe37346d70438dc27453dc308f4f97c6fb0ab7318c69734`.
- SHA-256 da árvore M1 `e5eb42cca4189733c9120c5dd0f46d929e2eab19a024bf5ef288be33ea091225`.

## Handoff C0.5

O próximo gate pode consultar os vínculos por tentativa, congelar chaves no split de treino e consultar o cache antes de elaborar qualquer lote. O pesquisador precisa aprovar o catálogo pedagógico comum, seu protocolo de abstenção, o tratamento de escuta e de contexto omitido, e o critério para escolher históricos curtos com duração suficiente. A ausência de `es_en` train impede tratá-lo como uma amostra completa dessa trilha. Uma eventual execução paga ainda requer identificação do provedor/modelo, limites verificados de contexto e preços, estimativa do lote real e autorização separada. Nenhum estudante foi selecionado, nenhum CSV de micropiloto foi produzido e nenhum treino foi iniciado.
