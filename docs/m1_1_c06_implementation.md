# M1.1 — Gate C0.6: rotulagem pedagógica direta por LLM (Haiku sob Sonnet)

Código: `src/buildarticle/data/c06/`. Instruções congeladas: `configs/c06/worker-instructions-v{1,2}.md`. Relatórios: `data/reports/m1_1_c06_report.md`, `data/reports/m1_1_c06_budget_report.md`. Decisão: `docs/adr/ADR-0018-c06-direct-llm-labeling.md`. Os protocolos **não** são Jev nem V4 e não sobrescrevem nada de C0–C0.5.3.

## Módulos

| Módulo | Papel |
|---|---|
| `protocol.py` | versões (`c0.6-haiku-direct-v1/v2`), `worker_item` (evidência cega), `render_taxonomy`, `validate_record` (esquema + evidência verbatim + coerência), guarda de proveniência (`human_gold` nunca gravável) |
| `queue.py` | fila SQLite durável: estados `pending/claimed/completed/ambiguous/failed_retryable/failed_permanent`, `claim_shard` atômico, ingestão validada com gravação imediata, `release_claims`, `write_checkpoint` |
| `pilot.py` | congela o piloto (201 itens C0.5.3), shards cegos, referência V3/V4 separada, passes derivados (`review`, `v2set`) |
| `corpus.py` | escopo completo por **chave de conteúdo** (22.484 chaves ← 32.558 hashes), `prepare_full`, `materialize_shard`, `export_hash_labels` com camadas `single_pass_provisional` / `stable_multi_pass` |
| `compare.py`, `analysis.py` | concordância, cobertura, estabilidade e uso (nunca precisão/recall) |
| `bundle.py` | pacote ZIP verificável (SHA-256 por membro) |
| `cli.py` | `prepare-pilot`, `prepare-pass`, `prepare-full`, `materialize`, `claim`, `ingest`, `release`, `status`, `export-full` |

## Orquestração com T3 Code

Nesta sessão o servidor MCP `t3-code` não conectou; `orchestrator_capabilities`/`delegate_task` não existiam. Workers foram lançados com o `Agent` nativo (`model=haiku`, `effort=high`, primeiro plano, `general-purpose`). Um worker **lê** instruções + taxonomia + seu shard e **escreve** um único arquivo de saída; **não** toca a fila. Sonnet reivindica o shard (`claim`), lança o worker, valida e grava (`ingest`). Se o T3 estiver disponível numa sessão futura, trocar apenas o lançamento do worker por `delegate_task` (modelo e esforço vindos de `orchestrator_capabilities`, sem inventar identificadores); o resto da fila é independente do mecanismo.

## Ciclo de um lote

1. `materialize --shard NNNN` escreve `full-input/full-shard-NNNN.input.jsonl` (50 chaves; ordem SHA-256 aleatória determinística, qualquer prefixo é amostra uniforme).
2. `claim --pass P --shard NNNN` → `{token, claimed}`. Duas reivindicações do mesmo shard nunca coincidem.
3. Worker Haiku grava `full-output/full-shard-NNNN.output.jsonl`.
4. `ingest --pass P --shard NNNN --token T --output … --protocol c0.6-haiku-direct-v2 --provenance haiku_primary --model claude-haiku-5-5 --usage-json subagent_tokens=N,duration_ms=M --prefix full`. Cada registro válido é gravado imediatamente; chave `(pass, item)` primária impede sobrescrever; token obsoleto não grava. Inválidos/ausentes → `failed_retryable` (2ª tentativa) → `failed_permanent`.
5. `status --pass P` reescreve `checkpoint-P.json`.
6. Interrupção/quota: `release --pass P --token T`; depois repetir o passo 2. Nunca reiniciar do zero.
7. Segundo passe independente: criar um pass `full-v2-pass2` com shards redistribuídos (mesma tabela `content_keys`; `provenance=haiku_independent_review`), e `export-full --passes full-v2-pass1 full-v2-pass2` marca `stable_multi_pass` (tags nos dois passes = estáveis; só em um = `disputed_subject_ids`). *O passe 2 da produção ainda não foi implementado como comando; `prepare_full` enfileira só `full-v2-pass1`.*

## Compatibilidade com o cache e fronteiras

Resultados C0.6 ficam na fila própria; **não** foram gravados no `label_cache` do banco de identidade (preservado byte a byte). A exportação por hash (`hash-labels.jsonl`) é o contrato para uma futura carga no cache com `annotation_protocol_version=c0.6-haiku-direct-v2`. `offline_training_subject` e `target_content` **não** são produzidos aqui; `all_tags` é multilabel.

## Adjudicação

Ver seção 6 do relatório. Proveniências aceitas: `haiku_primary`, `haiku_independent_review`, `sonnet_adjudication`; `human_gold` somente com anotação humana independente real (ainda inexistente).
