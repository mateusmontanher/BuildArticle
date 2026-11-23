# M1.1 C0.6.1 — Implementação da rotulagem híbrida

Pacote `buildarticle.data.c061` (estende `buildarticle.data.c06`; não duplica fila, protocolo nem validador). Decisão: [ADR-0019](adr/ADR-0019-c061-hybrid-labeling.md). Resultados: `data/reports/m1_1_c061_report.md`.

| Módulo | Função |
|---|---|
| `equivalence.py` | Gate G0: auditoria exaustiva hash canônico → chave de conteúdo; manifesto CSV/JSON |
| `passes.py` | Gate G1: prepara `full-v2-pass2` (mesmas 200 chaves, entradas idênticas, shards re-sorteados); recusa campos extras na entrada do worker |
| `stability.py` | Métricas de acordo entre passes (exato, Jaccard, por tag/estrato) |
| `routing.py` | Gate G2: sinais de risco, tiers, controle aleatório estratificado, `CONFIG_SHA256` |
| `evaluate.py` | Congela a política; compara com Jev somente em cache e só com a política congelada |
| `jevcache.py` | Leitura somente de V3, com verificação da chave de classificação |
| `consolidate.py` | Estados de revisão por tag e snapshot `c061-snapshot-v1` |
| `budget.py` | Plano financeiro (nunca executa); fingerprints de requisições exatas |
| `artifacts.py`, `bundle.py` | Geração de artefatos e ZIP verificável (`m1_1_c061_REVIEW_BUNDLE.zip`) |
| `cli.py` | `equivalence`, `prepare-pass2`, `claim`, `ingest`, `release`, `status` |

## Retomada do segundo passe (e de passes futuros)

```
python -m buildarticle.data.c061.cli prepare-pass2           # idempotente; não reabre linhas existentes
python -m buildarticle.data.c061.cli claim  --pass full-v2-pass2 --shard 0000
# worker Haiku lê instruções v2 + taxonomia + data/processed/m1_1_c061/pass2-input/<shard>
python -m buildarticle.data.c061.cli ingest --pass full-v2-pass2 --shard 0000 --token T --output <jsonl> --model <id> --usage subagent_tokens=N,duration_ms=M
python -m buildarticle.data.c061.cli release --pass full-v2-pass2 --token T   # após quota esgotada ou interrupção
python -m buildarticle.data.c061.artifacts                    # regera métricas/artefatos
python -m buildarticle.data.c061.bundle                       # reconstrói o ZIP e verifica os hashes
```

Checkpoint: `data/processed/m1_1_c06/checkpoint-full-v2-pass2.json`. A fila tem chave primária `(pass_id, item_hash)`: um passe nunca sobrescreve outro.

## Garantias testadas (`tests/test_c061_hybrid.py`, 28 testes)

Separação de passes e ausência de rótulos na entrada do worker; recusa de campos extras; idempotência e reclaim; ingestão do passe 2 não sobrescreve o passe 1; recuperação após parada por quota; merges inseguros marcados e não aceitos; roteamento e controle determinísticos com probabilidade; política congelada exigida; pares sem Jev não inventados; cache só V3 com chave exata; estados da consolidação (A,B,C × A,B,D); verdictos inválidos recusados; ledger aberto só em leitura; nenhum cliente HTTP, chave ou caminho de requisição paga no pacote.

## Fora de escopo

Nenhuma chamada paga ao Jev, nenhuma expansão do corpus (G4), nenhum gold humano, nenhuma alteração do ledger C0, V1–V4, taxonomia ou rótulos do C0.6.
