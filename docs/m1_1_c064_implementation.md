# M1.1 C0.6.4 / G0 — Auditoria de direção e elegibilidade (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*. Esta rodada executou **apenas o G0**
(auditoria quantitativa). G1 (decisão do pesquisador), G2 e G3 não foram iniciados. Relatório e pacote:
`data/reports/m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE.zip` (`README_FIRST.md`, `report.md`).

## Módulos (`src/buildarticle/data/c064/`)

| Módulo | Papel |
|---|---|
| `slam_census.py` | leitura em streaming dos arquivos SLAM **brutos** (parser independente), mapa de splits, identidade canônica (reuso somente-leitura de `canonicalize_item`), fingerprint `prompt_only_key` (somente auditoria) |
| `langid.py` | verificação determinística da língua por palavras funcionais (instrumento de auditoria, não classificador) |
| `analysis.py` | portões de elegibilidade, funil, motivos não exclusivos, proveniência, deduplicação, históricos, integridade de split |
| `staple_audit.py` | inventário STAPLE (agente A4) |
| `bank.py` | matriz de compatibilidade SLAM×STAPLE e viabilidade de banco alternativo (somente viabilidade) |
| `master.py`, `docs_build.py`, `docs_decision.py`, `provenance.py` | tabela mestre, rankings (sem score composto), relatórios gerados a partir das tabelas |
| `build_tables.py`, `finalize_tables.py`, `bundle.py` | execução ponta a ponta, relatórios e ZIP verificado |
| `independent_recompute.py` | reimplementação independente (agente A5) |
| `reproduce_offline.py` | recomputa os resumos a partir das tabelas do bundle (stdlib, sockets bloqueados) |

## Como reproduzir

```
python -m buildarticle.data.c064.staple_audit --datasets datasets --out data/processed/m1_1_c064/staple
python -m buildarticle.data.c064.build_tables --root . --out data/processed/m1_1_c064
python -m buildarticle.data.c064.finalize_tables --root . --out data/processed/m1_1_c064
python -m buildarticle.data.c064.bundle --root . --out data/processed/m1_1_c064
```

## Garantias

* Zero chamadas de rede ou de modelo; nenhum cache histórico, taxonomia, split ou dataset foi escrito.
* Nenhum **valor** de outcome foi armazenado ou agregado; estudantes de validação/teste só tiveram a presença estrutural do rótulo verificada.
* `prompt_only_key` é um fingerprint de auditoria e **não** é uma identidade de produção.
