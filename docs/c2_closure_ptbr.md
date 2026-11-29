# C2 · Fechamento: engenharia de features e datasets estudante × subject

**Estado: `C2 COMPLETE` · `FEATURE ENGINEERING COMPLETE` · `DATA ENGINEERING COMPLETE` (29/11/2026).** O treinamento de P **não** está autorizado por este fechamento; ver §9.

A especificação técnica, o dicionário de dados e a rastreabilidade C1 → C2 estão em [c2_feature_engineering_ptbr.md](c2_feature_engineering_ptbr.md). As decisões residuais estão em [ADR-0024](adr/ADR-0024-c2-residual-feature-decisions.md) e no [registro de decisões](../data/manifests/c2_residual_decisions_v1.json). O manifesto agregado é [c2_dataset_manifest_v1.json](../data/manifests/c2_dataset_manifest_v1.json).

## 1. Preflight C2.0

- Base `main`, HEAD `0e181c8` (fechamento C1), sem alterações rastreadas pendentes. Os 23 itens não rastreados preexistentes (bundles antigos, `.codex/`, `SKILL.md`) não foram tocados.
- A C1 está `C1_COMPLETE`, com contrato `c1-p-contract-v1` e fingerprint `60473810…` recalculado. Ordem das features `("alpha", "e_star", "v", "t")`, sem R.
- Os 8 insumos fixados conferem por SHA-256 físico (tabela na especificação §2). A política P30 foi recalculada (`ab383e93…`), o lógico G6.7 foi recalculado (`114c2f98…`) e o split confere (`6f86705c…`). A whitelist Policy B foi reconciliada 1:1 com os 535.638 eventos e 1.815 estudantes antes de qualquer leitura de outcome.
- Uso dos dados: o regime é `RESTRICTED_LOCAL_EXPERIMENTAL`, o mesmo de G6.7, G6.8, G7 e C1, com processamento local derivado e sem transmissão. A G6.8 e a política G7 registram como pendentes a autorização de treinamento com os rótulos assistidos por Haiku (`UNRESOLVED`) e o uso por provedores. A C2 não treina, não redistribui e não envia dados.
- Decisões residuais: A, B, C e o predicado de exposição foram aprovados em uma única matriz, depois que a camada factual foi materializada só com regras aprovadas e o impacto de cada opção foi medido. D já estava resolvida pela C1-E/C1-F.

## 2. Dataset final

| Indicador | Valor |
|---|---:|
| Estudantes | 1.815 |
| Subjects (P30) | 22 |
| Históricos estudante × subject com exposição confirmada | 34.709 |
| … com ao menos uma linha supervisionada (datasets D(u,c)) | 34.249 |
| … só com exposição (sem linha supervisionada) | 460 |
| Linhas supervisionadas (matriz global) | 1.291.189 |
| y = 0 (acerto) / y = 1 (erro) | 1.180.945 / 110.244 (8,538% de erro) |
| Exposições P30 confirmadas | 1.354.121 |
| Lotes causais estudante × dia | 203.570 |

Linhas por D(u,c): mediana 11, média 37,7, p95 165, máximo 1.210. Por faixa: 9.511 pares com 1–4 linhas, 6.109 com 5–9, 6.276 com 10–19, 4.593 com 20–49 e 7.760 com 50 ou mais. Linhas por estudante: mediana 597, mínimo 57, máximo 4.977.

**Schema de X:** `[alpha, e_star, v, t]`, quatro colunas REAL finitas na ordem C1. O alvo `y` fica em `model_y`. As flags de imputação ficam em `model_imputation`. Identificadores e contadores ficam fora de X.

### Exemplo sintético de D(u,c)

Trajetória fictícia, sem dados reais (§3.2 da especificação estendida), com π = 0,0853818, m = 5 e h = 7. Eventos: e1 {A=0, B=1} 12 s, dia 1,0; e2 {A=1, C sem y} 8 s, dia 2,5; e3 {B=0, C=1} 15 s e e4 {A=0} com duração nula, ambos no dia 4,0; e5 {A=1} 20 s, dia 9,0.

| Subject | Evento | days | Lote | alpha | E\* | V | T | n_outcomes | n_exposures | y |
|---|---|---:|---:|---:|---:|---|---|---:|---:|---:|
| A | e1 | 1,0 | 1 | 0,0854 | 0 | 0 (n<2) | indisponível | 0 | 0 | 0 |
| A | e2 | 2,5 | 2 | 0,0712 | 0,1380 | 0 (n<2) | 12,00 | 1 | 1 | 1 |
| A | e4 | 4,0 | 3 | 0,2038 | 0,1380 | 1,0000 | 10,00 | 2 | 2 | 0 |
| A | e5 | 9,0 | 4 | 0,1784 | 0,3905 | 1,0000 | 10,00 | 3 | 3 | 1 |
| B | e1 | 1,0 | 1 | 0,0854 | 0 | 0 (n<2) | indisponível | 0 | 0 | 1 |
| B | e3 | 4,0 | 3 | 0,2378 | 0,2570 | 0 (n<2) | 12,00 | 1 | 1 | 0 |
| C | e3 | 4,0 | 3 | 0,0854 | 0,1380 | 0 (n<2) | 8,00 | 0 | 1 | 1 |

Na tabela: e1 não informa B sobre A, nem A sobre B. C em e3 usa a recência e a duração de e2, que não tem outcome. A duração nula de e4 não entra em T de e5. Os 12 s de e1 não são divididos entre A e B.

## 3. Resultados por feature

Distribuições de X na matriz global (n = 1.291.189):

| Feature | Mín | p25 | Mediana | Média | p75 | p95 | p99 | Máx | DP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| alpha (π₋ᵤ) | 0,0013 | 0,0357 | 0,0642 | 0,0797 | 0,1033 | 0,2022 | 0,3033 | 0,7872 | 0,0630 |
| e_star | 0 | 0,0004 | 0,0008 | 0,0330 | 0,0156 | 0,1802 | 0,4427 | 0,9365 | 0,0839 |
| v | 0 | 0 | 0,0667 | 0,1338 | 0,2 | 0,5 | 1 | 1 | 0,190 |
| t (s) | 0 | 10,17 | 13,71 | 25,38 | 19,68 | 44,27 | 257,6 | 47.230 | 130,0 |

- **alpha** = (e + 5π₋ᵤ)/(n + 5). Sempre disponível. Há 43.524 linhas em cold start (alpha = π₋ᵤ), com erro de 10,98%. π_train global = 110.244/1.291.189 = 0,08538177 fica congelado para validação, teste e deployment. π₋ᵤ varia em [0,085024; 0,085608], e |alpha − alpha_global| ≤ 0,00036. Verificação: re-derivação SQL de todas as linhas com erro máximo 0.
- **E\*** = 1 − 2^(−Δ/7). Sempre disponível. 41.656 linhas (3,2%) são primeira exposição (E\* = 0, Δ nulo), contra 43.524 em cold start de alpha: exposições sem outcome antecipam a recência. Nenhum Δ ≤ 0 com exposição anterior. A mediana baixa (0,0008) reflete que a maior parte das tentativas ocorre minutos depois da exposição anterior ao mesmo subject. Erro máximo na re-derivação: 3,3·10⁻¹⁶.
- **V**: 1.161.100 linhas disponíveis (89,9%), 73.449 com V = 0 por convenção n < 2 (5,7%) e 56.640 `V_UNAVAILABLE` (4,4%). Na projeção, as indisponíveis recebem a média de treino 0,14190901 (n = 1.161.100). Os zeros de cold start não são imputados (0 alterações). V_UNAVAILABLE concentra-se em subjects com muitos empates no mesmo dia: past_simple 75%, formulaic_expressions 53%, quantity_expressions 25%. V_corrected (sensibilidade, fora de X) tem média 0,0128 e varia em [−0,5; 0,975]. Erro máximo na re-derivação: 0.
- **T**: 1.234.008 linhas disponíveis (95,6%) e 57.181 indisponíveis (4,4%; 72,9% delas também em cold start de alpha, e 95,8% das linhas em cold start não têm T). Na projeção, as indisponíveis recebem a mediana de treino 13,706002400960383 s (n = 1.234.008). As 15 durações negativas imputadas pelo overlay C1.1 entram em T com contador próprio, e os 12.796 nulos são excluídos. A cauda é longa: p99 de 258 s e máximo de 47.230 s, vindo de durações brutas válidas. Nada foi truncado, pois não há regra aprovada. Erro relativo máximo: 2,2·10⁻¹⁶.

Correlações de Pearson em X: alpha~V 0,52; alpha~E\* 0,06; alpha~T 0,04; V~T 0,02; E\*~V 0,006; E\*~T 0,008. Prevalência de erro por faixa de outcomes anteriores: 0 → 11,0%; 1–4 → 11,5%; 5–9 → 10,1%; 10–19 → 9,4%; 20–49 → 8,1%; ≥50 → 7,6%. Por subject, os diagnósticos completos estão em [c2_feature_quality.json](../data/reports/c2_feature_quality.json). São diagnósticos de qualidade, não seleção de modelo.

## 4. Reconciliação de cardinalidades

| Grandeza | Fonte G6.8/G7 | C2 | Explicação |
|---|---:|---:|---|
| Tentativas | 535.638 | 535.638 no ledger | todas preservadas, inclusive sem candidato e em quarentena |
| Estudantes | 1.815 | 1.815 | todos com linhas supervisionadas |
| Observações evento × subject | 1.635.321 | 1.635.321 em `subject_history` | P30 1.354.121 + fora de P30 281.200 |
| Primárias P30 (linhas) | 1.291.189 | 1.291.189 | nenhuma exclusão; cold start incluído (decisão A) |
| y=0 / y=1 | 1.180.945 / 110.244 | idem | — |
| Primárias fora de P30 | 11.639 | 11.639 (inventário, sem estado) | subject fora de P30 |
| Sem outcome primário | 332.493 | 332.493 | 62.932 exposições P30 (53.896 UNOBSERVED, 9.036 AMBIGUOUS) + 267.471 NP5 + 2.090 fora de P30 |
| Eventos sem candidato / quarentena | 33.646 / 12.904 | idem | sem observação, sem estado |
| Durações válidas / imputadas / nulas | 522.827 / 15 / 12.796 | idem | overlay C1.1 por `event_id` |
| Eventos sem posição temporal | 0 | 0 | — |
| Linhas excluídas | — | 0 | nenhuma exclusão aplicada |
| Soma das linhas dos D(u,c) = matriz global | — | 1.291.189 = 1.291.189 | união disjunta, hash da união `a06c5af9…` |

## 5. Integridade causal e estatística

- **Ordem temporal:** um lote é estudante × `days` exato (decimal), com 203.570 lotes. Os IDs estáveis só serializam. Δ > 0 em todas as linhas com exposição anterior, e nenhuma `last_exposure_days` é maior ou igual ao `days` do alvo.
- **Atomicidade multilabel:** nas 311.888 combinações estudante × subject × lote com mais de uma linha, as features são idênticas em todas (0 divergências). Pelos testes sintéticos, irmãos não se contaminam e permutar a serialização dentro do lote não altera nenhum valor.
- **Vazamento (testes):** alterar outcomes ou durações futuras não altera snapshots anteriores, em 20 históricos aleatórios. O próprio y não altera o próprio X. Estudantes e subjects são isolados. O engine foi comparado, snapshot a snapshot, com um oráculo que reescaneia o prefixo, em 40 históricos aleatórios.
- **Parâmetros globais:** π₋ᵤ não depende de nenhum outcome de u (teste e QA). Com π global, a dependência seria de 1/N (documentada). Os preenchimentos de T e V são estatísticas de treino. Por serem constantes globais, introduzem dependência fraca entre estudantes. Isso é aceito pelo ADR-0024, e os valores ficam congelados para as etapas seguintes.
- **Isolamento de split:** 0 registros PROJECT_VALIDATION/PROJECT_TEST lidos ou materializados. A whitelist foi reconciliada antes da leitura de outcomes, a computação rodou sob `outcome_audit()` e os testes negativos confirmam a recusa de arquivos de holdout.

## 6. QA independente

[`scripts/c2_independent_qa.py`](../scripts/c2_independent_qa.py) não importa o engine nem o materializador. Ele re-deriva cada estatística de prefixo direto do G6.7, com funções de janela SQL sobre grupos (estudante, subject, `days`), e compara as 1.291.189 linhas. Resultado: **12/12 PASS** ([relatório](../data/reports/c2_independent_qa.json)).

| Verificação | Resultado |
|---|---|
| Insumos imutáveis (8 SHA-256 físicos) | PASS |
| Store COMPLETE e vinculado aos insumos | PASS |
| Isolamento de split | PASS: 535.638 eventos, 1.815 estudantes, 0 de validação/teste |
| Reconciliação de cardinalidades | PASS |
| Exposições só-exposição na fonte (53.896 / 9.036) | PASS |
| Durações, posições e lotes | PASS |
| Re-derivação SQL de todas as linhas | PASS: 0 divergências; erro máximo 3,3·10⁻¹⁶ |
| Atomicidade em dados reais | PASS |
| União dos D(u,c) = matriz global | PASS: 34.709 pares, 0 duplicatas, 0 hashes divergentes |
| Projeção de modelo (4 colunas, ordem, limites, finitude, preenchimentos) | PASS |
| Isolamento do pré-processamento | PASS |
| Stores restritos fora do Git | PASS |

O QA foi executado pelo mesmo agente que implementou a C2, com código independente da produção, e não por um revisor distinto.

## 7. Reprodutibilidade e qualidade de código

- Duas materializações completas com insumos e configuração idênticos produziram os mesmos fingerprints lógicos (factual, modelo e global). A segunda execução refaz o store inteiro e só passa se os três coincidirem com a revisão publicada ([relatório](../data/reports/c2_reproducibility.json)). A camada factual tem o mesmo fingerprint `0da3d70a…` em quatro construções independentes: a prévia anterior às decisões, a publicação inicial, a republicação com o código final (451 s) e a reprodução (431 s). As três últimas também têm o mesmo fingerprint global `7c0aedef…` e de modelo `c916bd39…`.
- Precisão: durações em frações exatas e `days` em decimais exatos, com um único arredondamento IEEE-754 por valor. Priors e a média C1.1 são razões exatas. Preenchimentos com `math.fsum` e mediana exata. A tolerância do QA é 1e-9 e o erro observado fica em 1e-16.
- `pytest`: 1.974 testes aprovados (1.852 preexistentes + 122 novos da C2). `ruff check`: limpo. `mypy --strict`: limpo em 557 arquivos. `uv lock --check`: OK. `ruff format --check`: 124 arquivos preexistentes fora do padrão (dívida documentada desde a G6.7/G6.8); todos os arquivos da C2 estão formatados.
- Incidente de execução: uma segunda execução simultânea ao QA esgotou o disco durante o `VACUUM`. Não houve divergência de dados. O publicador passou a compactar com `VACUUM INTO` e a verificar reproduções sem regravar. O store foi então republicado e reproduzido com o código final.

## 8. Limitações conhecidas

- Os rótulos semânticos são supervisão fraca assistida por IA (Haiku) e por regra determinística otimista, sem padrão-ouro humano. Linhas irmãs de uma tentativa são correlacionadas.
- A política conservadora de empates deixa V indisponível em 4,4% das linhas, com forte concentração em alguns subjects. A média de V imputada não distingue essas linhas das observadas dentro de X.
- T tem cauda muito longa (máximo de 13 h). A decisão sobre escala, transformação ou robustez pertence ao treino e deve ser ajustada só no treino.
- A exposição confirmada é evidência de interação com o subject, não de correção, domínio ou aprendizagem.
- Três negativos do TRAIN do provedor fora da projeção autorizada continuam não explicados dentro do perímetro e não foram investigados, conforme determinado.

## 9. Handoff para o treinamento de P

| Item | Valor |
|---|---|
| Dataset | `data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3` (restrito, local) |
| Interface | `buildarticle.data.c2.store.C2Store`: `global_matrix()` / `iter_global()` → (X, y); `model_dataset(u, c)`; `feature_dataset(u, c)` |
| X | `model_x(alpha, e_star, v, t)`, ordem validada por `require_p_features` |
| y | `model_y.y` (1 = erro) |
| Agrupamento | `model_rows.student_id` / `subject_id` para validação agrupada por estudante |
| Pré-processamento congelado | tabela `preprocessing`: π_train 110.244/1.291.189; π₋ᵤ por estudante (`student_prior`); T_fill 13,706002400960383 (mediana, n = 1.234.008); V_fill 0,14190901230831393 (média, n = 1.161.100); m = 5; h = 7; sem escala |
| Regras para as próximas etapas | validação, teste e deployment usam π global e os preenchimentos congelados, sem reajuste em holdout; validação cruzada interna reajusta preenchimentos e escala só no próprio subconjunto de ajuste; *scaling* de C ∈ {0,1; 1; 10} é ajustado no treino |
| Fingerprints lógicos | global `7c0aedef67999a7b46184060111139d61dc5447e285b213b18ea1e410add7d97`; factual `0da3d70a08477eeab64ff4469b74d5b84034d16a2ef1f486690727e37bda1316`; modelo `c916bd399f98e7c003178e434c8f954aa3b4ad6bc8d2994f9c1a2956a82d3397` |

**Estado técnico:** o dataset está pronto para treinar P.
**Autorização de treinamento:** **não concedida** por este fechamento. É um gate separado do pesquisador.
**Bloqueio de uso de dados:** o uso dos rótulos assistidos por Haiku em treinamento continua `UNRESOLVED` (G6.8/G7). Os dados permanecem `RESTRICTED_LOCAL_EXPERIMENTAL`, sem redistribuição e sem envio a provedores. Não há bloqueio metodológico aberto.

## 10. Artefatos

- Código: `src/buildarticle/data/c2/` (`contract`, `features`, `engine`, `preprocessing`, `decisions`, `access`, `materialize`, `store`) e `scripts/c2_materialize.py`, `c2_independent_qa.py`, `c2_reproducibility.py`, `c2_freeze_manifest.py`, `c2_bundle.py`.
- Testes: `tests/test_c2_engine.py` e `tests/test_c2_pipeline.py`.
- Manifestos: `data/manifests/c2_residual_decisions_v1.json` e `data/manifests/c2_dataset_manifest_v1.json`.
- Relatórios: `data/reports/c2_independent_qa.json`, `c2_feature_quality.json` e `c2_reproducibility.json`.
- Bundle sanitizado (local, não versionado, como os bundles G anteriores): `data/reports/m1_1_c2_FEATURE_ENGINEERING_CLOSURE_BUNDLE.zip`, com varredura de identificadores de tentativa, estudante, sessão e exercício.
