# FSE-4 — Auditoria B: reprodutibilidade numérica

Data: 2026-12-01. Auditor: agente B (independente da implementação da análise).
Escopo: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1` (lições FSE-1, commits de predição FSE-2, saídas FSE-3).

**Veredito: PASS — 0 divergências em 826 comparações (809 numéricas + 17 de fronteira de Pareto).**
Maior desvio absoluto: 6,9e-17. Esse desvio aparece só na identidade auxiliar `estimate = macro(A) − macro(B)`, que tem ordem de soma diferente. Todos os valores comparados diretamente bateram bit a bit (|d| = 0).

## 1. Método

- O código foi escrito do zero, só com a biblioteca padrão (`json`, `csv`, `math`, `random`, `hashlib`), e executado com `python -I`.
  **Não** foram importados nem lidos `buildarticle.fse.analysis`, `buildarticle.fse.stats` (exceto a leitura textual de `c4_fse.py` e `paired.py`, que a tarefa pedia), `evaluation_v2` nem `scripts/fse_independent_reproduce.py`.
  Também foi lida `annotate_gaps` (`longitudinal/simulator/c4_diagnostics_v2.py`), para fixar a definição congelada de lacuna e de exposições prévias.
- Scripts (scratch, fora do repositório):
  `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\audit_b\repro.py` (reprodução),
  `...\audit_b\compare.py` (comparação com `fse3\tables\*.csv`),
  `...\audit_b\compare_out.txt` (as 826 linhas OK/BAD),
  `...\audit_b\repro_out.json` (valores reproduzidos).
- Entradas:
  - `fse1\trajectories\generation\<TID>\lessons\dNNN.json`: 594 lições, 4.752 exposições e 0 `observed_y` nulos.
  - `fse2\predictions\<TID>\LNNN.json`: 594 commits.
- Checagens de integridade feitas por mim:
  - O `sha256` do envelope foi recomputado como SHA-256 do JSON canônico do `body` (chaves ordenadas, separadores compactos) e conferiu em **594/594**.
  - Todos os commits estão em `phase = PRIMARY_COMPLETE`, e P_FULL tem `status = OK`.
  - `raw_scores` é igual a `risk_by_subject` em P_FULL (594/594).
  - Escores finitos para todos os subjects-alvo em todos os modelos. Probabilidades em [0,1] nos 5 modelos probabilísticos.
  - Interseção comum = 594/594 âncoras.
- Definições aplicadas:
  - Concordância por subject-lição: taxa = média dos `observed_y` avaliáveis. Entram os pares com taxas diferentes, com crédito 1 / 0,5 (empate de escore) / 0. Escore maior = maior risco de erro.
  - Valor de trajetória = Σcrédito/Σpares das âncoras selecionadas.
  - Macro = média das 4 células da média das 2 réplicas. Micro = Σcrédito/Σpares global.
  - Marcos por `elapsed_day` inclusivo; blocos fechados.
  - LL por exposição, com p recortado em [1e-6, 1−1e-6]. Brier por exposição, sem recorte.

## 2. Desempenho no dia 100 (`performance_models.csv`, `common_intersection`)

| Modelo | macro reproduzido | micro reproduzido | crédito/pares | empates pred. | LL | Brier | Status |
|---|---|---|---|---|---|---|---|
| P_FULL | 0.5614280896652117 | 0.5696286472148541 | 859/1508 | 368 | 0.503235748860276 | 0.15550920260573048 | idêntico |
| B0 | 0.5 | 0.5 | 754/1508 | 1508 | — | — | idêntico |
| B1 | 0.5 | 0.5 | 754/1508 | 1508 | 0.4789225785119329 | 0.15237010665344114 | idêntico |
| B2 | 0.5568333480147889 | 0.5613395225464191 | 846.5/1508 | 693 | 0.4821376829408161 | 0.1536743506296081 | idêntico |
| B3 | 0.5534078345620522 | 0.5573607427055703 | 840.5/1508 | 693 | 0.5112533352426191 | 0.15711863493219438 | idêntico |
| JEV_V2_1 | 0.5165394237720422 | 0.5275198938992043 | 795.5/1508 | 67 | — | — | idêntico |
| DEEPSEEK_PROB | 0.5404417375384498 | 0.5431034482758621 | 819/1508 | 574 | 0.4995562019813745 | 0.15507201178451177 | idêntico |

Os seguintes valores também conferiram para todos os modelos: `observed_ties` = 2056, `lessons_without_pairs` = 169 e `n_probabilistic_outcomes` = 4752.

## 3. Contrastes pareados (`paired_contrasts.csv`, coluna `estimate`)

| Contraste | ≤50 dias (= bloco [1,50]) | ≤100 dias (primário) | bloco [51,100] | Status |
|---|---|---|---|---|
| P−B2 | 0.009966135957499192 | 0.0045947416504227845 | 7.400739826106395e-05 | idêntico |
| P−DeepSeek | 0.012821986452175249 | 0.020986352126761962 | 0.028069277121158524 | idêntico |
| P−Jev | 0.043993025739996174 | 0.04488866589316955 | 0.030001824191414554 | idêntico |
| P−B3 | 0.010851020708585304 | 0.008020255103159457 | 0.004648440251382446 | idêntico |

- `lesson_index<=45` também conferiu para os 4 contrastes.
- `paired_trajectory_differences.csv`: as 160 linhas (4 contrastes × 5 specs × 8 trajetórias) conferiram em `minuend_value`, `subtrahend_value` e `difference`.
- Observação: os cortes `≤50` e `[1,50]` são idênticos por construção, porque o primeiro dia é 1. As linhas duplicadas são redundantes, não erro.

## 4. C4 (D-07)

| Execução / fonte | f_a | f_d | I | I estratificado | Veredito | Status |
|---|---|---|---|---|---|---|
| daily_H50 / observed (primário) | −0.03421578421578422 | 0.1653658841158841 | 0.19958166833166832 | 0.26813721348421266 | MET | idêntico |
| daily_H50 / intended | −0.040927822177822176 | 0.1838474025974026 | 0.22477522477522477 | 0.2948965545908289 | MET | idêntico |
| daily_H100 obs./int. | — | — | — | — | MET/MET | idêntico |
| daily_H50_R1, daily_H50_R2 obs./int. | — | — | — | — | MET | idêntico |

- `c4_support.csv`: contagens curto/longo/primeira, taxas e `f` conferem para essas execuções. Para daily_H50 obs.: A e D têm 352 curtos, 364 longos e 84 primeiras exposições, todos ≥ 60.
- A lacuna que recomputei a partir das lições conferiu 100% com o campo `target_gap` das exposições.
- **I estratificado reproduzido.** A definição está em `c4_fse.py`: período dividido em H//2 por `lesson_index`; exposições prévias avaliáveis ≤3 vs 4+, contadas só ao fim de cada lição; média dos estratos em que A e D têm F.
  O estrato "período 1–25 × prévias 4+" é **indefinido** em todas as execuções diárias, de modo que a média usa 3 estratos.
  Em daily_H50 obs. os estratos valem 0,4653, 0,1935, — e 0,1456. O primeiro estrato (início, poucas exposições) pesa muito.
- **Não reproduzido:** `irregular_all*` (A2/D2), que está fora do escopo pedido. Também não reproduzi `c4_latent.csv`, que é descritivo.

## 5. Pareto

- Dominância recomputada a partir de x/y de `pareto_points.csv`. A regra: um ponto domina outro se tem custo ≤ e desempenho ≥, sendo uma das desigualdades estrita.
- Resultado: `on_front` e `dominated_by` conferem em todas as frentes verificadas (custo API observado, latência mediana e, como extra, custo estimado).
  - **Frente de custo API observado:** só P_FULL na fronteira. B2 é dominado por P_FULL. B3 por B2 e P_FULL. DeepSeek, B0 e B1 por B2, B3 e P_FULL. Jev foi excluído por x desconhecido.
  - **Frente de latência mediana:** B2 e P_FULL na fronteira. DeepSeek e Jev são dominados por B2 e P_FULL.
- O y de cada ponto é igual ao macro reproduzido do modelo.
- Ressalvas de interpretação (não são divergências):
  1. A frente de custo é quase degenerada. Os modelos locais têm x = 0, porque o cálculo local é excluído, de modo que a fronteira equivale a "maior concordância entre modelos sem custo de API".
  2. A frente de latência mistura benchmark local com HTTPS ao vivo, o que está rotulado em `x_nature`.

## 6. Bootstrap com 2 blocos de réplica: o que o intervalo de P−B2 ≤100 representa

- **Como funciona** (`paired.py`):
  - Cada reamostragem sorteia 2 índices de réplica (i₁, i₂) ∈ {R1, R2}², os mesmos em todas as células.
  - O valor da reamostragem é a média sobre as células de (d[i₁] + d[i₂])/2.
- **Só há 3 valores possíveis:**
  - (R1,R1) → diferença macro do bloco R1;
  - (R2,R2) → diferença macro do bloco R2;
  - (R1,R2) ou (R2,R1) → a própria estimativa pontual.
- **Reproduzi o plano** com `random.Random(1589558780629560337)`, semente lida de `results.json` (não rederivei `derive_seed`). Contagens dos sorteios:
  - (R1,R1) = 2554;
  - (R1,R2) = 2507 e (R2,R1) = 2506;
  - (R2,R2) = 2433.
- **Consequência:** o percentil 2,5% (índice 250) e o 97,5% (índice 9749) caem sempre nas massas extremas. O IC é exatamente **[min(R1, R2), max(R1, R2)]**, e isso vale para praticamente qualquer semente. Confirmei a identidade em todos os 20 contrastes (ci_low/ci_high reproduzidos via RNG e via min/max, ambos idênticos).
- **P−B2 ≤100:** bloco R1 = **−0,0018885731543255846**, bloco R2 = **+0,011078056455171154**. A estimativa 0,0045947 é o ponto médio, e o "IC 95%" [−0,00189; 0,01108] é apenas o intervalo entre as duas réplicas.

Outros pares de blocos (R1 / R2):

| Contraste | ≤100 | ≤50 | [51,100] |
|---|---|---|---|
| P−B2 | −0,00189 / 0,01108 | 0,00756 / 0,01237 | −0,00866 / 0,00881 |
| P−DeepSeek | 0,00650 / 0,03547 | 0,01673 / 0,00892 | −0,00379 / 0,05993 |
| P−Jev | 0,03324 / 0,05654 | 0,04542 / 0,04257 | −0,00298 / 0,06299 |
| P−B3 | 0,00266 / 0,01338 | 0,01121 / 0,01049 | −0,00456 / 0,01386 |

**Interpretação.** O intervalo é praticamente degenerado. Não tem cobertura nominal de 95%: é o range de 2 observações. O bootstrap com n = 2 também subestima a variância da média (dá (d₁−d₂)²/8, contra (d₁−d₂)²/4 do estimador não viesado).

Para comparação, um intervalo t com 1 grau de liberdade para P−B2 ≤100 seria 0,00459 ± 12,71 × 0,00648, ou seja, cerca de [−0,078; 0,087], ~12,7 vezes mais largo.

Daí decorre:
- um IC "que exclui zero" (por exemplo, P−B2 ≤50, P−DeepSeek ≤100 e P−Jev ≤100) significa só que **as duas réplicas têm o mesmo sinal**. Com 2 blocos, o menor p de sinais possível é 0,5;
- um IC que cruza zero (P−B2 ≤100) significa que as réplicas discordam em sinal.

O FSE-3 já rotula `inference_status = NOT_EVALUABLE_NULL_SYMMETRY_UNESTABLISHED`, deixa `p_two_sided` vazio, e `paired.py` traz `INTERVAL_NOTE`. Isso está correto. **Recomendo** que qualquer texto final descreva esses intervalos como "range das duas réplicas", e não como "IC 95%", nem com linguagem de significância.

## 7. Outras observações (não são divergências)

- B0 e B1 têm concordância exatamente 0,5 (1508/1508 empates), o que é esperado: escore constante entre subjects na lição.
- Em LL e Brier, **B1 (0,4789 / 0,1524) e B2 (0,4821 / 0,1537) superam P_FULL (0,5032 / 0,1555)**. P lidera em concordância, mas não em calibração ou acurácia probabilística. Isso deve aparecer nas conclusões.
- C4, réplica 1: a passagem de observed para intended desloca f_a e f_d no mesmo +0,01611, e por isso o I é idêntico (0,10477). Os números conferem. Registro apenas como curiosidade de que as divergências caem de forma simétrica entre A1-R1 e D1-R1.
- As predições Jev/DeepSeek da lição 1 são iguais entre trajetórias (D-35, já documentado).

## 8. Divergências

**Nenhuma.** 0 de 826 comparações fora da tolerância de 1e-9.
Itens não cobertos: C4 `irregular_all*` e `c4_latent`; métricas secundárias (AUC dentro do dia, Kendall/Spearman, precision/recall@k, ECE, calibração); frentes de LL/Brier × custo.

## Veredito

**PASS.** Todas as métricas pedidas foram reproduzidas de forma independente e exata a partir das entradas brutas:
- concordância macro/micro dos 7 modelos;
- 4 contrastes × 5 cortes, mais 160 diferenças por trajetória;
- LL e Brier dos 5 modelos probabilísticos;
- C4 daily_H50 (inclusive o I estratificado), H100 e por réplica;
- dominância de Pareto;
- intervalos bootstrap.

A ressalva é de interpretação, não numérica: os "IC 95%" com 2 blocos são o range entre R1 e R2 e não sustentam afirmações inferenciais.
