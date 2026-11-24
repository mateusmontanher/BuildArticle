# M1.1 C0.6.4 / G2 — Taxonomia compartilhada, classificação só-enunciado e piloto controlado (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*, seções 5, 6, 9, 10 e 11.
Esta rodada executa **apenas o G2** (G2.1, G2.2, G2.3). G3 não foi iniciado. Nenhuma classificação de corpus completo,
treino, Jev, ensemble, gasto pago, promoção de cache ou push.

## Decisões do pesquisador incorporadas

- Histórico: SLAM 20190204 `en_es`, direção `es_to_en`; banco de demonstração: STAPLE 2020 `en_pt`. Nenhum desfecho de
  validação/teste foi acessado; o manifesto G1 (fingerprint `5942a942…`) e os splits não foram alterados.
- **Esclarecimento de split (documentado fora dos artefatos G1 imutáveis).** O split de estudantes do BuildArticle
  (`split-v1`) é o protocolo experimental vigente. As partições do provedor representam outro desenho experimental;
  os 535.638 eventos dos estudantes de treino (incluindo os 114.688 vindos dos arquivos dev/test do provedor) são
  preservados. Não há alegação de comparabilidade direta com o benchmark da competição SLAM.
- Modelos: P regressão logística = PRIMÁRIO; Transformer KT V1 = condicional/não bloqueante; comparador LLM = planejado;
  expansão multilíngue = fora de escopo. A taxonomia não foi alterada para acomodar o Transformer.

## Módulos (`src/buildarticle/data/c064/g2/`)

| Módulo | Papel |
|---|---|
| `subjects.py` | os 38 subjects (IDs históricos preservados): conceito compartilhado, critérios ES/EN, exemplos autorais, fronteiras, status de equivalência, regras globais |
| `taxonomy.py` | monta, renderiza (JSON, MD, visão por idioma), congela e hasheia `c064-shared-es-en-v1`; matrizes de migração e equivalência; manifesto |
| `protocol.py` | contrato de entrada (só `prompt_language` + `original_prompt`), esquema de saída, validador determinístico, offsets derivados |
| `cache.py` | contrato `source-label-cache-v1`, `ClassificationCache`, bypass nos passes do piloto, promoção recusada |
| `classifier.py` | congela `classification_protocol.json`, `output_schema.json`, `cache_contract.json` em `configs/c064/g2/` |
| `sampling.py` | amostra determinística (50 SLAM es + 50 STAPLE en) e subconjunto da referência cega |
| `diagnostics.py` | suíte bilíngue de 12 pares (24 prompts) com expectativas declaradas antes da classificação |
| `runs.py` | diretórios de run opacos, ingestão com validação, retries com orçamento, ledger |
| `reference.py` | referência provisória cega assistida por IA (A4) |
| `metrics.py`, `analysis.py` | métricas descritivas (stdlib; o mesmo `metrics.py` roda dentro do ZIP) |
| `audit.py` | log de congelamentos, digests protegidos antes/depois, invariantes de QA |
| `bundle.py`, `reproduce_offline.py` | ZIP de revisão determinístico, verificação e reprodução offline |

Configuração congelada: `configs/c064/g2/` (prompt, esquema, protocolo, contrato de cache). Taxonomia:
`data/taxonomy/c064-shared-es-en-v1/`. Dados do piloto (texto restrito, git-ignorados): `data/processed/m1_1_c064_g2/`.

## Contrato do classificador

Entrada por item: `{item_id (opaco, local ao run), prompt_language, original_prompt}`. Saída do modelo:
`{item_id, status: classified|none, subjects: [{subject_id, evidence: [{text}]}]}`. O orquestrador deriva
`start/end` (code points do prompt NFC, fim exclusivo) a partir do texto verbatim; um span nunca é inventado nem
unido. Falhas técnicas são tipadas pelo orquestrador: `missing_input`, `unsupported_language`, `invalid_schema`,
`invalid_evidence`, `execution_failure`. Validade estrutural não é correção linguística.

## Como reproduzir

```
python -m pytest tests/test_c064_g2.py
python -m buildarticle.data.c064.g2.cli ...      # ver comentário em cli.py (prepare / ingest / retry / analyze / bundle)
python code/reproduce_offline.py                  # dentro do ZIP extraído; sem rede
```

## Invariantes

- Taxonomia, protocolo, amostra e suíte diagnóstica congelados (com timestamp em `freeze_log.jsonl`) antes de qualquer inferência.
- Referência cega congelada antes de qualquer ingestão de saída do Haiku.
- Cada passe usa ids opacos e runs distintos; nenhum passe lê o cache nem as saídas do outro; orçamento ≤ 248 + 12 retries.
- Custo incremental de API: US$ 0 (Haiku e revisores via ferramenta `Agent` nativa, assinatura do pesquisador).
