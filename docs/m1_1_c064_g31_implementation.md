# M1.1 C0.6.4 / G3.1-FC — Errata da taxonomia, fechamento da classificação e prontidão independente (implementação)

Especificação: página Notion *C0.6.4 — Single-Direction Dataset Audit & Source-Only Labeling*, seção 13 (G3.1-FC); resultados na seção 14.
Sem classificação de corpus completo, treino, Jev, ensemble, gasto pago, promoção de cache ou push. G1, G2 e G3 são baselines imutáveis (SHA-256 antes/depois).

## Pacote `src/buildarticle/data/c064/g31/`

| Módulo | Papel |
|---|---|
| `common.py`, `p0.py` | caminhos, hashes, log de congelamentos, verificação da linha de base e snapshot dos arquivos protegidos |
| `licensing.py` | registro de autorização por corpus, preflight e porta `assert_permitted` (obrigatória antes de qualquer transmissão) |
| `findings.py` | recupera N1–N4 e os quatro subjects (D1–D4) do texto original da A2b; documentos de resolução |
| `taxonomy_v21.py` | deriva `c064-shared-es-en-v2.1` do JSON v2 congelado por patches explícitos; matriz de errata gerada do diff real; migração; congelamento |
| `reconcile.py` | reconciliação de contagens (33/32/9/23) e denominadores de gender_number_agreement a partir dos artefatos originais |
| `classifier.py` | congela protocolo (prompt e esquema byte-idênticos ao G3), contrato de cache e orçamentos 40/4/44 |
| `design.py` | amostra (10 prompts SLAM reais de treino + 10 fixtures autorais), expectativas (critical/control/ambiguous) e critérios, congelados antes da inferência |
| `runs.py` | passes independentes, ingestão estrita+canônica, retries e teto de orçamento |
| `metrics.py`, `analysis.py` | métricas (stdlib; o mesmo `metrics.py` roda dentro do ZIP) e artefatos de análise |
| `readiness.py` | inventários verificados, veredictos separados SLAM/STAPLE, portas por fase e plano A1/A2/B independente |
| `audit.py`, `finalize.py`, `bundle.py`, `reproduce_offline.py` | 20 invariantes de QA, ZIP de revisão sem texto restrito, reprodução offline |

## Decisões conceituais (resumo)

N1 inventário fechado de 10 strings por pertença exata; N2 afirmação "não amplia nada" corrigida (v2 ampliou o inventário v1 em +4 strings e restringiu o escopo); N3 critério por token de co-referência com o sujeito para reflexive_constructions × object_pronouns (coexistência permitida, uma regra global); N4 present_simple só documentação; D1–D4 definições alinhadas às construções observáveis, sem forçar equivalência. Detalhes: `data/taxonomy/c064-shared-es-en-v2.1/`.

## Licenciamento

SLAM e STAPLE: CC BY-NC 4.0 verificada em fontes oficiais (Dataverse; CodaLab para o STAPLE). Nenhum texto STAPLE transmitido nesta etapa; o desvio histórico do G3 está registrado e não é desfeito.

## Como reproduzir

```
python -m pytest tests/test_c064_g31.py
python code/reproduce_offline.py          # dentro do ZIP extraído; sem rede
```

## Limites

Revisões e referências assistidas por IA (nenhuma validação humana). A revalidação é uma amostra direcionada de 20 prompts, redigida pelo mesmo executor das regras; não é acurácia populacional nem replicação independente do G3. Nenhuma transferência preditiva entre corpora/idiomas é afirmada.
