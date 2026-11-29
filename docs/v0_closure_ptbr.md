# V0 · Relatório de fechamento — população de validação pronta

**Status: V0 COMPLETE. A população de validação e a infraestrutura de snapshots prequenciais estão prontas.** O treino de P é um gate separado e continua **não autorizado**. O uso dos rótulos Haiku para treino (BLK-1) continua **não resolvido**.

- Revisão restrita: `data/processed/m2_validation/restricted/v1/` (fora do Git).
- Manifesto rastreado: [`v0_validation_manifest_v1.json`](../data/manifests/v0_validation_manifest_v1.json).
- Especificação: [`v0_validation_preparation_ptbr.md`](v0_validation_preparation_ptbr.md).
- Decisões: [ADR-0025](adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md) e o [registro de decisões](../data/manifests/v0_decision_register_v1.json).

## 1. Autorização e decisões

| Decisão | Estado | Escopo efetivo |
| --- | --- | --- |
| D0 · processamento local de PROJECT_VALIDATION | AUTORIZADO (diretiva V0) | 519 estudantes; PROJECT_TEST proibido; sem treino; sem métricas preditivas |
| D1 · atribuição externa dos cache misses | AUTORIZADO CONDICIONAL; executado | 233 prompts A1 e 2.773 padrões G6.6 (2.634 + 139 dependentes das novas anotações A1); `claude-haiku-5-5` via subagentes da assinatura; lote de 25; **US$ 0** |
| D2 · ordem da janela verde para H > 1 | APROVADO; congelado após QA | primária `SESSION_INDEX_PARTIAL_ORDER_V1`; sensibilidade `ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1` |

## 2. População e reconciliação

| Grandeza | Valor |
| --- | ---: |
| Estudantes PROJECT_VALIDATION (split-v1, Policy B) | 519 (= inventário; 0 de treino, 0 de teste) |
| Tentativas (= índice G1 de validação) | 147.804 (arquivos do provedor: train 115.925 · dev 15.880 · test 15.999) |
| Tentativas por estudante (mín · mediana · máx) | 49 · 248 · 1.092 |
| Lotes causais (estudante × dias exatos) | 56.732 |
| Sem posição temporal | 0 |
| Durações válidas · nulas originais · negativas | 144.678 · 3.126 · 0 |
| Rotas: totalmente corretas | 99.518 |
| Rotas: com erro | 35.312 |
| Rotas: sem candidatos | 9.418 |
| Rotas: quarentena estrutural | 3.552 |
| Rotas: quarentena A1 | 4 |
| Observações evento × subject | 448.923 (76.665 fora de P30) |
| Exposições P30 confirmadas (= snapshots de entrada) | 372.258 |
| Outcomes primários P30 (alvos H=1) | 354.946: y=0 324.669 · y=1 30.277 (8,53%) |
| Exposições P30 sem y | 17.312: UNOBSERVED 14.824 · AMBIGUOUS 2.488 |
| Outcomes primários fora de P30 (não usados) | 3.100 |
| Subjects P30 | 22 (máscara de treino congelada) |
| Históricos estudante × subject | 9.924: 9.770 com supervisão · 154 só com exposição |

As cardinalidades foram medidas, não presumidas. A proporção de erros da validação (8,53%) foi apenas observada, sem nenhum ajuste; no treino ela é 8,54%.

## 3. Reuso de cache e classificação

| Etapa | Reuso | Novo (D1) | Resultado |
| --- | ---: | ---: | --- |
| A1 source-only (prompts de validação: 3.807) | 3.574 do cache de treino | 233 | 231 validados (235 saídas, 2 novas tentativas) · 2 em quarentena (`invalid_schema`) → 4 tentativas sem candidatos |
| G6.6, eventos com erro (35.312) | 32.341 eventos por padrão **idêntico** em cache | 2.971 eventos · 2.773 padrões | 2.773/2.773 validados · 0 quarentena · 2.802 requisições · 29 novas tentativas |
| G6.6, eventos totalmente corretos (99.518) | 99.028 com padrão em cache (igualdade com G6.7 verificada) | 490 | y = 0 otimista determinístico, sem chamada |
| Observações P30 por origem | cache G6.6 97.558 · determinística 264.071 | V0 10.629 | — |

- **Execução G6.6:** 114 lotes, todos `claude-haiku-5-5`, todos com transcrição verificada. Houve 12 itens canário (lote a cada 10, padrões de treino com referência adjudicada), com concordância ABSTAIN de 0,970, acima do limiar de 0,90. Nenhum halt e nenhum limite da assinatura foi atingido. O gasto de API foi **US$ 0**.
- **Dados transmitidos:** texto do prompt, tokens de referência com POS/dependências, máscara de erro e subjects candidatos. Nenhum identificador de estudante ou de evento foi enviado.
- **Proveniência:** todas as saídas estão em `restricted/attribution/` (namespace V0). Nada foi promovido a cache ou dataset de treino.
- **Regra de reuso:** só um payload G6 idêntico reutiliza atribuição. O payload inclui a máscara de erro da própria tentativa, então nenhum y é reutilizado só pela identidade do exercício.

## 4. Reconstrução de features (H1 elegíveis, n = 354.946)

| Feature | média | mediana | p25–p75 | p99 | máx |
| --- | ---: | ---: | --- | ---: | ---: |
| alpha | 0,0796 | 0,0649 | 0,0357–0,1048 | 0,2951 | 0,6571 |
| E\* | 0,0336 | 0,0008 | 0,0004–0,0166 | 0,4463 | 0,9422 |
| V (disponível, n = 339.407) | 0,1387 | 0,0606 | 0–0,2143 | 1 | 1 |
| T em s (disponível, n = 341.043) | 23,83 | 13,88 | 10,0–20,0 | 154,3 | 26.890,7 |
| n de outcomes anteriores | 66,8 | 42 | 13–93 | 364,6 | 634 |

**Disponibilidade nos 372.258 snapshots:**

- alpha: 13.412 em cold start (todos iguais a π_train, conferido);
- E\*: 12.815 primeiras exposições (E\* = 0);
- V: 22.275 casos com n < 2 (V = 0) e 16.260 `V_UNAVAILABLE`;
- T: 14.863 `T_UNAVAILABLE`.

**Imputações numéricas** (só na projeção, com constantes congeladas do treino):

- V: 16.260;
- T: 14.863;
- ambas: 327;
- valores nulos: 0.

**Faixas de n entre as âncoras H1:** 0: 12.402 · 1–4: 31.619 · 5–9: 29.071 · 10–19: 40.911 · 20–49: 79.710 · ≥50: 161.233.

Todo histórico está completo: 0 snapshots provisórios e 0 atribuições pendentes.

## 5. Snapshots e índice de avaliação

- **Snapshots:** 372.258 snapshots de entrada, com 1:1 em `numeric_snapshots` e `anchor_targets`. São 354.946 alvos H=1 e 17.312 `NO_PRIMARY_OUTCOME`.
- **Membros de janela:** 7.343.133, somando as duas regras. Não há duplicatas, pares cruzados ou erros de posição.
- **Auditoria de sessão (D2):**
  - todas as 57.870 sessões foram verificadas: índices únicos, índice nunca contra a ordem do arquivo do provedor, um único estudante por sessão;
  - `days` é constante dentro de cada sessão, então o teste de relógio não acrescenta informação;
  - a precedência se apoia na definição do provedor ("the next 2 digits denote the index of this exercise within the session") e na concordância de 100% com a serialização;
  - 99,2% dos lotes causais contêm uma única sessão.

### Cobertura das âncoras elegíveis (354.946): COMPLETE · ORDER_AMBIGUOUS · INCOMPLETE_HORIZON

| H | Primária `SESSION_INDEX_PARTIAL_ORDER_V1` | Sensibilidade conservadora |
| --- | --- | --- |
| 1 | 354.946 · 0 · 0 (100%) | idem |
| 3 | 332.965 · 3.051 · 18.930 (93,8%) | 193.623 · 139.612 · 21.711 (54,5%) |
| 5 | 315.802 · 4.428 · 34.716 (89,0%) | 188.645 · 128.812 · 37.489 (53,1%) |
| 6 | 308.466 · 4.767 · 41.713 (86,9%) | 182.506 · 127.975 · 44.465 (51,4%) |
| 7 | 301.721 · 4.950 · 48.275 (85,0%) | 172.169 · 131.820 · 50.957 (48,5%) |
| 8 | 295.352 · 5.081 · 54.513 (83,2%) | 169.641 · 128.147 · 57.158 (47,8%) |
| 9 | 289.371 · 5.189 · 60.386 (81,5%) | 166.519 · 125.508 · 62.919 (46,9%) |
| 10 | 283.752 · 5.285 · 65.909 (79,9%) | 161.567 · 125.069 · 68.310 (45,5%) |

O detalhamento por estudante, por subject e por faixa de histórico, nas duas regras e em todos os horizontes adaptativos 5..10, está em [`v0_validation_report.json`](../data/reports/v0_validation_report.json). Na regra primária com H=5, a cobertura por subject vai de 11,1% a 96,0%, e a mediana por estudante é 88,1%.

- **Ambiguidade e censura são distinguíveis:** `INCOMPLETE_HORIZON` vem de futuro insuficiente; `ORDER_AMBIGUOUS` vem de ordem não identificável. Nenhum horizonte é encurtado.
- **Uso de H(P) e H_budget:** só depois da inferência, sobre o mesmo índice.

## 6. Suporte reservado por subject (descritivo)

Os 22 subjects P30 têm, na validação, pelo menos:

- 80 estudantes;
- 429 outcomes supervisionados;
- 63 erros e 237 acertos;
- 48 estudantes com erro;
- 66 estudantes com supervisão em 2 ou mais lotes.

Nenhum fica abaixo do limiar descritivo de 30. A máscara P30 não foi alterada. O eixo de avaliação G7 continua `CONDITIONAL_CANDIDATE` até a confirmação do protocolo de avaliação.

## 7. QA independente, testes e vazamento

[`v0_independent_qa.py`](../scripts/v0_independent_qa.py) não importa o motor C2, as fórmulas C2 nem os construtores V0. Resultado: **16/16 PASS** ([relatório](../data/reports/v0_independent_qa.json)). As verificações cobrem:

1. população de 519;
2. ledger igual ao índice G1;
3. 0 estudantes de treino ou de teste nos stores de entrada e de avaliação;
4. recomputação de alpha, E\*, V, T e de todos os contadores dos 372.258 snapshots, com diferença máxima de 1,1e−16;
5. grade m/h numa amostra de 5.000 × 9 configurações;
6. alvos H=1 em 1:1;
7. auditoria de sessão recomputada;
8. status H1..H10 das duas regras por formulação independente de intervalos (posição mínima e máxima): 0 divergências;
9. integridade dos membros, sem precedência artificial;
10. store de entrada sem colunas de avaliação;
11. ordem C1 da projeção;
12. parâmetros de treino aplicados;
13. SHA-256 físico dos artefatos de treino;
14. fingerprints lógicos C2 (`7c0aedef…`) e G6.7 (`114c2f98…`) inalterados.

**Testes sintéticos** (`tests/test_v0_snapshots.py`, `test_v0_pipeline.py`, `test_v0_ordering.py`) cobrem:

- histórico vazio, primeira observação, histórico só de exposição, multilabel;
- duração negativa e nula, `V_UNAVAILABLE`, `T_UNAVAILABLE`, itens repetidos;
- vários outcomes no primeiro lote, empate, sequência totalmente ordenada (exemplo da especificação);
- janelas H = 1, 3, 5, 10 completas e incompletas, fronteira dentro de lote não ordenado;
- isolamento de estudante e de subject;
- ordem de sessão (sucessor, predecessor, outra sessão, várias sessões) e auditoria de sessão.

**Testes de vazamento:**

- mudar o y da âncora ou um y futuro não altera entradas anteriores;
- durações e exposições futuras não alteram T nem E\* anteriores;
- os irmãos de um lote não se contaminam, e permutar a serialização não muda o estado;
- a interface de predição nega `ATTACH` e tabelas de avaliação;
- nenhum `fit` é invocado;
- a saída fica isolada dos diretórios de treino;
- rótulos de estudantes não autorizados nunca são decodificados.

**Suíte e ferramentas:**

| Ferramenta | Resultado |
| --- | --- |
| pytest | 2.053 testes aprovados (79 V0) |
| mypy `--strict` | aprovado em 578 arquivos |
| ruff check | aprovado |
| `uv lock --check` | aprovado |
| `ruff format --check` | 124 arquivos preexistentes fora do escopo (mesmo número da C2); 0 arquivos V0 |

## 8. Fingerprints, reprodução e integridade

| Camada | SHA-256 lógico |
| --- | --- |
| ledger de validação | `23cd3a15f8f712257ed4046f4f1fabbbfe4ff3b38f37c3a2152cd4cd25d3f9b4` |
| históricos estudante × subject | `0552ee5aa145b6ed831e7decdd2eaee0251dea2c607b9b8f5988e11c586097c1` |
| store de observações | `8b260657c871f5e3189bfa7b22bec63d0dd86e2fa03deaf555a2417c1d4659ba` |
| snapshots factuais | `da2a82d5de19aa2135b1f28aa4b651d58817e3e4edbc382bdf1b2a48c5c5a98c` |
| snapshots numéricos | `acb7ec485722acfe9abf9118424ed5b4cbd01b3c3c5af6e3ec640594ff9e23ca` |
| índice de alvos H=1 | `71486501ae3e2c897f1913d26be66bafc75a85c2594b07e0e1a844b478068025` |
| índice de outcomes de avaliação | `797323d4d8a5e25df3a9d28b07c6f4439b859446ae6bd417331132009112a209` |
| **integrado V0** | `da707d31bf3895a385922ae2dbb058f9676b891bc9017bcebe20ef784fc3c9f8` |

- **Reprodução:** uma segunda construção completa (413 s) reproduziu as 8 impressões digitais sem reescrever a revisão publicada.
- **Equivalência do motor:** o motor C2 estendido coincide com o de `ed5a718` e com as 1.291.189 `feature_rows` congeladas ([prova](../data/reports/v0_engine_equivalence.json)).
- **Artefatos de treino inalterados:** split, G6.7, C2 (lógico e físico), cache A1, máscaras e manifestos.
- **PROJECT_TEST:** nenhum registro decodificado ou armazenado; o índice G1 de teste nunca foi aberto.

## 9. Limitações e pendências (não bloqueiam a V0)

1. **BLK-1:** o uso a jusante dos rótulos Haiku (treino e validação) para treinar P continua pendente.
2. **Treino de P:** não autorizado. A V0 não calculou nenhuma métrica preditiva.
3. **Ordem intra-sessão:** a precedência vem da semântica documentada pelo provedor, não de um relógio independente. A regra conservadora fica materializada como controle.
4. **Prompts em quarentena:** 2 prompts só de validação ficaram em quarentena na A1 (4 tentativas sem candidatos). Recuperá-los, como no G4, exigiria nova autorização.
5. **Eixo de avaliação G7:** continua `CONDITIONAL_CANDIDATE`. O suporte reservado medido está no relatório e deve informar a confirmação.
6. **Arredondamento de H(P):** `adaptive_horizon` usa `round` do Python (meio para par). A especificação não define empates exatos em 2,5, um caso que não ocorre com probabilidades contínuas na prática.
7. **Disco:** o espaço em C: continua curto. A árvore restrita V0 ocupa cerca de 1,3 GB (revisão v1 mais o namespace de atribuição, de 28 MB).

## 10. Handoff

| Necessidade | Artefato / interface |
| --- | --- |
| Treino global de P | `C2Store().global_matrix()` (PROJECT_TRAIN, `alpha_loso`, fills congelados); scaler ajustado só no treino |
| Inferência de validação | `PredictionInputs(revision_dir("v1")).numeric_matrix(m, h)` → `(snapshot_ids, X)` na ordem C1 |
| Seleção de hiperparâmetros | m ∈ {2, 5, 10} e h ∈ {1, 7, 30} via `numeric_matrix`; C, η e λ só na validação; teste congelado |
| Avaliação científica | `ValidationEvaluation`: `h1_targets()`, `associate()`, `window()`, `coverage()`, `adaptive_window()`, regra primária e de sensibilidade; prediction snapshots via `PredictionSnapshot` |
| Comparadores (Transformer, LLM) | `ObservableHistory.prefix(snapshot_id, all_subjects=True)` sobre os mesmos snapshots |

A infraestrutura está tecnicamente pronta para treinar e avaliar P. **O treino em si não está autorizado.**
