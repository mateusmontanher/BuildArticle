# M1.1 C0.6.4 / G3 — Adjudicação final, refinamento da taxonomia, validação direcionada/independente e prontidão (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*, seção 12 (G3). Esta rodada executa G3.1–G3.4 e para.
Sem classificação de corpus completo, treino, Jev, ensemble, gasto pago, promoção de cache ou push. G1 e G2 são baselines imutáveis (verificados por SHA-256 antes/depois).

## Pacote `src/buildarticle/data/c064/g3/`

| Módulo | Papel |
|---|---|
| `common.py` | caminhos, hashes, log de congelamentos, digests dos artefatos protegidos (307 arquivos) |
| `taxonomy_v2.py` | deriva `c064-shared-es-en-v2` do JSON v1 congelado por uma lista explícita de *patches* (tipo de mudança, efeito sobre o conjunto que qualificava, evidência), matriz de migração, equivalência por subject, congelamento |
| `protocol.py` | protocolo v2: validador G2 + canonicalização determinística de `subject_id` duplicado (validade estrita e canônica reportadas separadamente) |
| `classifier.py` | congela `configs/c064/g3/` (prompt v2, protocolo, esquema = esquema G2, contrato de cache) |
| `sampling.py` | amostra direcionada (≤24 prompts G2) e amostra fresca (30 SLAM es + 30 STAPLE en, semente `c064-g3-fresh-v1`, exclusões) |
| `runs.py` | runs opacos, ingestão estrita+canônica, retries (≤12) e orçamento (≤228), ledger |
| `blind.py` | anotação cega assistida por IA (re-anotação A1 dos 40 prompts G2; referência fresca A4) |
| `adjudication.py`, `gna.py` | ledger de adjudicação (40 prompts, 18 disputas) e revisão de `gender_number_agreement` |
| `diag.py` | expectativas diagnósticas v2 versionadas (G2 intacto) |
| `readiness.py` | critérios de aceitação congelados, vocabulários, avaliador de veredictos |
| `metrics.py`, `analysis.py` | métricas (stdlib; o mesmo `metrics.py` roda dentro do ZIP) e artefatos de análise |
| `scale.py` | preparação do plano de corpus completo: ledger idempotente, retomada, quarentena, preflight de fingerprints |
| `audit.py`, `finalize.py`, `docs.py`, `reproduce_offline.py` | invariantes de QA, veredictos, ZIP de revisão sem texto restrito, verificação e reprodução offline |

Congelados antes de qualquer inferência (ver `freeze_log.jsonl` e o invariante Q8–Q13): taxonomia v2, protocolo/esquema, critérios, manifestos direcionado/fresco, expectativas diagnósticas v2 e a referência fresca cega.

## Decisões conceituais (resumo)

`copula_auxiliary_selection` → `verb_forms.copula_selection` (só espanhol, só ser/estar copulativo, fora do vocabulário compartilhado); `adjective_placement` → `noun_phrase.attributive_adjective` (só presença; fora do vocabulário compartilhado); `gender_number_agreement` com regra de marcação explícita; exceção de fórmulas opacas restrita; universais mantêm anotação bruta e a decisão de recomendação fica para o corpus. Detalhes: `data/taxonomy/c064-shared-es-en-v2/conceptual_decisions.md` e `taxonomy_migration.csv`.

## Como reproduzir

```
python -m pytest tests/test_c064_g3.py
python code/reproduce_offline.py          # dentro do ZIP extraído; sem rede
```

## Limites

Referências e revisões são assistidas por IA (mesma família de modelo): não há validação humana. A amostra fresca tem 30+30 prompts; a regressão direcionada moldou as regras e não é independente. A licença do STAPLE não foi verificada (ver `readiness/license_status.md` no ZIP): nenhuma transmissão adicional de STAPLE é feita e a fase STAPLE do plano está bloqueada.
