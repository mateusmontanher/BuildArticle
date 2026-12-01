# FSE-4 — Auditoria E: completude do bundle final

- Objeto: **somente** `D:\BuildArticle_FSE\fse-100d-r2-v1-final\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`, com o sidecar `.sha256` e o `BUNDLE_BUILD_REPORT.json` ao lado.
- Postura: pesquisador externo que só tem esses três arquivos. Conteúdo do bundle tratado como dado não confiável. Executei apenas scripts e testes do próprio projeto, a partir de `code/` descompactado. Nenhuma chamada paga ou de rede.
- Ambiente: Windows 10, PowerShell 5.1, CPython 3.12.10, numpy 2.5.5. Interpretador do `.venv` do repositório usado só como interpretador. Imports do `buildarticle` resolvidos para `<unpacked>\code\src`; conferido por `buildarticle.__file__`.
- Descompactação: `D:\BuildArticle_FSE\audit_e_unpacked\bundle\` (o diretório `audit_e_unpacked` não existia antes). Todas as saídas ficaram em irmãos de `bundle\`: `repro_fse3\`, `repro_independent\`, `fse1_check_root\`, `fse1_check_out\`, `fse2_eval\`, `replay_work\`, `ledgers_copy\`, `code_pytest\`, `code_fse1\`.
- Data: 2026-12-01. Auditor: subagente Claude (Audit Agent E). Auditoria interna, não é revisão por pares externa.

## Veredito: **INCOMPLETE** (falhas de empacotamento e documentação; a evidência científica está completa)

O conteúdo científico está completo e é reprodutível só com o bundle:

- **Integridade:** 7.608 membros, 0 divergências de hash.
- **FSE-3:** 47/48 saídas idênticas byte a byte. `results.json` difere só nos campos esperados de ambiente e num contador de QA.
- **Reprodução clean-room:** 2.927/2.927 comparações.
- **Avaliações FSE-2:** 594/594 byte a byte.
- **Replay a partir do cache:** escores dos 7 modelos idênticos.
- **Ledgers:** cadeias íntegras; totais iguais ao relatório.

O bundle ainda **não** está pronto para distribuição externa por cinco motivos:

1. O documento de licença tem placeholders.
2. Um script de verificação documentado (`fse1_independent_check.py`) ficou fora do ZIP sem constar nas exclusões.
3. O README e o guia de reprodução afirmam que o banco STAPLE e a taxonomia não estão incluídos, mas estão. Isso tem implicação de licença.
4. A evidência histórica SLAM não tem referência com hash.
5. Uma verificação descrita como "verificada" no guia dá `False`.

Todas as correções exigem só a reconstrução do ZIP e dos documentos. Não é preciso gerar dados novos nem gastar.

---

## 1. Integridade

| Verificação | Comando (resumo) | Resultado |
|---|---|---|
| SHA-256 do ZIP = sidecar | `Get-FileHash` vs `.zip.sha256` | `66037360e0731069c4083e9de6b109c4da4a9cf76806db64dd9fdbbb6866822e` nos dois; igual ao `BUNDLE_BUILD_REPORT.json` → `zip_sha256` |
| Membros | `zipfile` | 7.608 arquivos, 0 diretórios, 0 nomes duplicados, 0 caminhos inseguros |
| `SHA256SUMS.txt` | script próprio (zipfile + hashlib) | 7.607 entradas; 0 membros sem entrada; 0 entradas sem membro; 0 divergências |
| Snippet Python do `README.md` §3.2 (literal) | `python -I readme_snippet.py <zip>` | `listed=7607 bad=0 unlisted=0`, exit 0 |
| `ARTIFACT_INDEX.json` ↔ membros | script próprio | 7.608 entradas únicas; bijeção exata; 0 divergências de `sha256` com `SHA256SUMS.txt` |
| Verificador do projeto | `python -I <unpacked>\code\scripts\fse_final_bundle.py verify <zip>` | `VERIFIED …: 7608 members`, exit 0 |
| Árvore descompactada após todas as execuções | `tree_verify.py` (SHA256SUMS sobre a árvore) | 7.607/7.607; 0 alterados; 0 extras (depois de remover 14 `__pycache__` que a minha execução do §4 do guia gravou; ver O3) |
| Âncoras | `Get-FileHash` | P `9ed355c3…52cd19` (= README); freeze `051ac023…6ff02` = `.sha256`; adendo V2 `247fba69…0a90` = `.sha256`; taxonomia `0f33b8ec…195081` = `TAXONOMY_SHA256` em `jev_adapter.py:100` |
| Cache endereçado por conteúdo | `cache_refs.py` | 1.170 calls; 1.170 requests e 1.173 replies, todos com nome = SHA-256 do conteúdo; 0 órfãos (replies também referenciadas por `cache_rejected`) |

Os totais do build fecham: `total_bytes_indexed` 170.108.266 mais `ARTIFACT_INDEX.json` (4.827.917) e `SHA256SUMS.txt` (1.038.621) dão 175.974.804, igual a `total_uncompressed_bytes`.

## 2. Documentos da raiz

Os sete documentos estão presentes: `README.md`, `ARTIFACT_INDEX.json`, `DATA_DICTIONARY.md`, `REPRODUCTION_GUIDE.md`, `FINAL_SCIENTIFIC_REPORT.md`, `SHA256SUMS.txt` e `LICENSE_NOTICE.md`.

- **Placeholders: FALHA.** `LICENSE_NOTICE.md` tem quatro:
  - l.9 `[CITATION PLACEHOLDER — STAPLE shared task, 2020]`
  - l.11 `[CITATION PLACEHOLDER — SLAM shared task, 2018]`
  - l.18 `[LICENCE PLACEHOLDER]`
  - l.19 `[CITATION PLACEHOLDER — BuildArticle FSE]`
  
  O builder e o verificador relatam `placeholder_documents: []`, um falso negativo: o texto vem do template em `code/scripts/fse_final_bundle.py:311-314`. Não há `{{` nem `TODO` (as ocorrências de "todo" são a palavra portuguesa).
- **Coerência: FALHA parcial.**
  - `README.md` §4 diz que o banco STAPLE e a taxonomia **não** estão no bundle. O `REPRODUCTION_GUIDE.md` repete isso em §7 (item 3), §9 (obstáculo 1 e passo de cópia), §10 (tabela e contagens), §11 (linha 2) e §12 (linhas `jev_adapter.py`/`agenda.py`).
  - Os dois estão no ZIP:
    - `code/runs/longitudinal-pilot-v1/bank/eligible_bank.jsonl` (49.127.422 B), mais `bank_fingerprint.json` e `inventory.json`.
    - `code/data/taxonomy/c064-shared-es-en-v2.1/` (13 arquivos).
- **Inconsistências menores:**
  - O README cita "`REPRODUCTION_GUIDE.md` §11–§13"; o guia termina no §12.
  - O guia dá o hash da taxonomia como `0f33b8ec…1081`; o correto é `…5081`.
  - `docs/STATUS.md` abre com a tabela de gates desatualizada (FSE-1..4 "NÃO INICIADA"). O estado real aparece só na seção final.
- **Relatório final vs. dados:** todos os números de §3, §4 e §5 (tabela principal, células, contrastes, amplitudes, P−B2 por trajetória, diário vs. irregular) foram recomputados e coincidem (ver §4d). Os valores de custo de §7 (DeepSeek US$ 0,2542; Jev 7.664.949 tokens) não estão nas tabelas FSE-3: `economics_summary` dá 0,2529 e 7.650.665 para as chaves únicas. Eles são rastreáveis só pela Auditoria C (§0 e §2), que explica a diferença (588 e 586 envios, incluindo smokes e reenvios). Ver O11.

## 3. Completude da evidência bruta

| Item | Esperado | Encontrado |
|---|---|---|
| Trajetórias (`raw/fse1/trajectories/generation/<TID>`) | 8 | 8 (`A1-R1`…`D2-R2`) + `manifest.json` |
| `spec.json` / `seal.json` / `attempts.jsonl` | 8/8/8 | 8/8/8 (2.501 linhas de tentativa no total) |
| Lições / requests / respostas | 594/594/594 | 594/594/594 (100,100,45,52,100,100,45,52) |
| Estados privados (com `d000`) | 602 | 602; `state_d000.json` presente nas 8 |
| `HANDOFF_FSE1.json`, relatórios FSE-1 | sim | sim (`FSE1_REPORT.md`, `FSE1_INDEPENDENT_CHECK.json`, `orchestrator_rounds.log`) |
| Commits de predição + `commit_index.jsonl` | 594 + índice | 594 + índice (971 linhas de evento) |
| Avaliações + índice | 594 | 594 + `evaluation_index.jsonl` |
| Tabelas FSE-2 | `predictions_long`, `paid_calls` | `.csv` e `.jsonl` de ambas |
| Cache (calls/requests/replies) | completo | 1.170/1.170/1.173; content-address OK |
| `cache_rejected` | pass1–3 | pass1 (manifest + 11 calls), pass2 (manifest), pass3 (manifest + 2 calls) |
| Ledgers | 4 SQLite + CSV | `budget`, `pass1`, `pass2`, `pass3` `.sqlite3`, cada um com `schema.sql` + `config/events/reservations.csv` |
| Logs | sim | 35 entradas em `raw/fse2/logs/` |
| Manifestos | freeze, adendos V1/V2 + sidecars | `FSE0_FREEZE.json/.sha256`, `FSE2_REPLAY_ADDENDUM{,_V2}.json/.sha256`, candidatos/inválidos preservados, `route_smoke/` (relatórios + cache) |
| FSE-3 | results + tabelas + figuras com CSV | `results.json`, 23 tabelas, 12 figuras SVG, cada uma com o CSV dos pontos |
| Auditorias | FSE1_GATE_REVIEW + FSE4 A–D | presentes (+ FSE0, reduced QA, ledger reconciliation) |
| Docs | DECISION_LOG D-25..D-40, STATUS | D-1..D-40 presentes; STATUS presente |
| Históricos | LP1/LP2/SLAM com hashes | LP1/LP2: docs, freezes, sidecars e `EXTERNAL_REFERENCES.json` (tamanho e SHA-256). **SLAM: nenhum artefato nem referência com hash** (FALHA, R4) |
| Código | checkpoint P, taxonomia, banco STAPLE | presentes. **Falta `scripts/fse1_independent_check.py`** (FALHA, R2) |

## 4. Reprodução a partir do bundle

Variáveis: `B = D:\BuildArticle_FSE\audit_e_unpacked\bundle` e `W = D:\BuildArticle_FSE\audit_e_unpacked`.

### 4a. FSE-3 (`--predictions-source commits`), conforme o guia §4

```
python -P -s $B\code\scripts\fse_analysis.py --trajectories-dir $B\raw\fse1\trajectories --replay-dir $B\raw\fse2 `
  --out $W\repro_fse3 --predictions-source commits `
  --benchmark-json $B\code\runs\fse-v1\benchmark\benchmark_p_b2.json --figure-format svg
→ trajectories=8 anchors=594/594 … intersection=594 figures=svg outputs=48 (8 s, exit 0)
```

- **47/48 saídas idênticas byte a byte.** Isso inclui `tables/performance_models.csv`, `tables/paired_contrasts.csv`, as 23 tabelas, as 12 figuras SVG e os 12 CSVs de figura. O bootstrap é determinístico (seed `1589558780629560337`, 10.000 réplicas).
- `results.json` difere em 8 folhas:
  - `git_head`;
  - os 5 `input_roots`;
  - `qa.predictions.replay_json.json_files_scanned` (2390 → 2389);
  - `qa.predictions.replay_json.ignored_json` (1184 → 1183).
  
  As duas últimas vêm da exclusão de `fse2/ledger_totals_combined.json`. `inputs_digest`, `code_sha256`, `outputs` e todos os números coincidem. Resultado: o snippet de comparação do guia §4 imprime **`False`**, embora o guia o apresente como verificado (R5).

### 4b. Reprodução *clean-room*

```
python -I $B\code\scripts\fse_independent_reproduce.py compute --trajectories-dir … --predictions-dir $B\raw\fse2\predictions --design-json … --out $W\repro_independent\reproduction.json
→ primary_commits=594 common_intersection=594; digest_ok=594 digest_fail=0 noncanonical_bytes=0 other_phase=0 identity_mismatch=0
compare --results $B\processed\fse3\results.json --tol 1e-9 --hide-values → compared=2927 match=2927 mismatch=0 (exit 0)
compare --results $W\repro_fse3\results.json                         → compared=2927 match=2927 mismatch=0 (exit 0)
```

### 4c. Checagem independente do FSE-1: **não executável só com o bundle**

- O guia §7 manda rodar `$B\code\scripts\fse1_independent_check.py`, mas esse arquivo **não existe no ZIP**.
- Causa: `GIT_PROVENANCE.json` → `selection_pathspecs` usa `scripts/fse_*.py`, que não casa com `fse1_*`.
- O arquivo é rastreado no git em `HEAD 0ca34d3` e não aparece em `exclusions`. É, portanto, uma omissão silenciosa, contrária ao README §4 ("Nada é descartado em silêncio").

**Evidência suplementar, fora do critério "só o bundle":**

- **Montagem:**
  - Copiei `code\` do bundle para `$W\code_fse1`.
  - Pus nessa cópia o `scripts/fse1_independent_check.py` do repositório: sha256 `a4d47ac1…8dbd`, sem diferença em relação a `0ca34d3`.
  - O script importa `buildarticle` da cópia do bundle.
- **Execução:** com a raiz de handoff montada como no guia §7 e `--bank-dir $W\code_fse1\runs\longitudinal-pilot-v1\bank`.
  - Essa versão do script **tem** `--bank-dir`; o guia descreve uma versão antiga, sem essa opção.
  - Resultado: `overall=PASS_WITH_NOTES`; 9/9 checagens com as mesmas contagens de asserções e anomalias do relatório original (35.046 asserções de recorreção, 0 anomalias).
  - Cobertura: 594 lições, 4.752 outcomes, 127 divergências, 1.013 erros pretendidos, 886 observados.
- **Única diferença em relação ao original:** a checagem 8 (selo) passa de `PASS_WITH_NOTES` para `PASS`. A nota original dizia que `FSE1_REPORT.md` não existia; agora ele existe.
- **Conclusão:** incluir o script basta para que a recorreção completa seja reprodutível com o bundle, já que o banco STAPLE está incluído.

### 4d. Números do `FINAL_SCIENTIFIC_REPORT.md` §3–§5, recomputados de `repro_fse3/tables`

| Modelo | Macro | Micro | Empates | AUC intra-dia | Log loss | Brier | Confere |
|---|---:|---:|---:|---:|---:|---:|---|
| P_FULL | 0,5614 | 0,5696 | 368 | 0,5547 | 0,5032 | 0,1555 | sim |
| B2 | 0,5568 | 0,5613 | 693 | 0,5485 | 0,4821 | 0,1537 | sim |
| B3 | 0,5534 | 0,5574 | 693 | 0,5455 | 0,5113 | 0,1571 | sim |
| DeepSeek | 0,5404 | 0,5431 | 574 | 0,5342 | 0,4996 | 0,1551 | sim |
| Jev V2.1 | 0,5165 | 0,5275 | 67 | 0,5257 | — | — | sim |
| B1 / B0 | 0,5000 | 0,5000 | 1.508 | 0,5000 | 0,4789 / — | 0,1524 / — | sim |

Todos com 1.508 pares comparáveis.

**Contrastes (≤ dia 100, primários):**

| Contraste | Estimativa | Amplitude |
|---|---:|---|
| P−B2 | **+0,0046** | [−0,0019; +0,0111] |
| P−DeepSeek | +0,0210 | [+0,0065; +0,0355] |
| P−Jev | +0,0449 | [+0,0332; +0,0565] |
| P−B3 | +0,0080 | [+0,0027; +0,0134] |

**Outros cortes de P−B2:** +0,0100 (≤ 50), +0,0001 (bloco 51–100), +0,0083 (índice de lição ≤ 45).

**Também conferem:**

- As 20 células da tabela "Por célula".
- P diário 0,5862 vs. irregular 0,5367.
- P−B2 por trajetória: +0,016 / +0,005 / −0,009 / +0,020 / 0,000 / +0,042 / −0,014 / −0,023.

**Fora do FSE-3, também reproduzidos com o bundle:**

- **Avaliações FSE-2** (guia §6, `fse_replay_run.py evaluate` sobre cópia dos commits): 594/594 `evaluations/<TID>/LNNN.json` idênticos byte a byte; `refused: {}`.
- **Replay a partir do cache** (guia §9, snippet literal, `D1-R1` L037, transporte que recusa rede): escores idênticos para os 7 modelos.
  - Com a taxonomia já incluída, o passo de "copiar a taxonomia do repositório" é desnecessário.
- **Ledgers** (snippet do guia §8, sobre cópias):
  - `chain_breaks = 0` nos 4 ledgers.
  - Comprometido: Jev 1,573137744; DeepSeek 0,265174673; global 1,838312417. Igual ao relatório §7 e à Auditoria C.

### 4e. `pytest tests/fse`

- Executado sobre a cópia `$W\code_pytest`, com `PYTHONPATH=…\code_pytest\src`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider` e `--continue-on-collection-errors`.
- Resultado: **744 passed, 3 skipped, 43 failed, 0 errors** (113 s). As 43 falhas vêm todas de recursos externos ausentes:

| Recurso ausente | Falhas |
|---|---|
| `scripts/lp2_analysis.py` (`test_s1_stats.py`, verificação cruzada com o C4 do LP2) | 40 |
| Trajetórias LP1 `runs/longitudinal-pilot-v1/trajectories/lp1-A-r1/` (`test_s3_benchmark.py`) | 2 |
| `docs/fse/execution_reports/FSE0_3_public_preflight.md` relativo a `code/` (`test_b2_context.py`; no bundle o arquivo está em `docs/execution_reports/`) | 1 |

O guia §10 está desatualizado: informa 637 passed, 46 failed e 28 errors e atribui falhas à taxonomia e ao banco, que agora estão incluídos. Os 790 testes coletados batem com os 789 passed + 1 skipped da Auditoria C no repositório.

## 5. Segredos e exclusões

**Varredura das 7.608 entradas** (bytes brutos, inclusive `.sqlite3` e `.bin`):

- Padrões estritos sem nenhuma ocorrência: `sk-or-…`, `sk-ant-…`, `sk-…` (OpenAI), `Bearer <token>`, chave privada PEM, `AKIA…`, `AIza…`, `gh*_…`, `hf_…`.
- 1 ocorrência do padrão genérico `token = <identificador>` em `code/src/buildarticle/fse/adapters/cache.py`. É uma chamada de função (identificador minúsculo de 27 caracteres), um **falso positivo**.
- Ocorrências literais de "Bearer", "sk-or-" e "sk-ant-" aparecem só em código e documentação que descrevem os padrões ou montam o cabeçalho a partir de variável de ambiente.
- Nenhum nome do tipo `.env`, `secret`, `credential`, `*.pem`, `*.key`, `*.p12` ou `*.pfx`. Resultado: **PASS**.

**Exclusões** (`ARTIFACT_INDEX.json` = `BUNDLE_BUILD_REPORT.json`, 7 entradas):

| Item excluído | Justificativa declarada | Avaliação |
|---|---|---|
| `fse2/.fse_replay_driver.lock` | transiente | Justificada. O build anota "the FSE-2 replay driver may be running (or left a stale lock)"; convém confirmar que é lock órfão (O6). |
| `fse3_smoke_partial/` (42 arq., 1,33 MB) | smoke superado | Justificada para os resultados. A D-40 cita a análise-smoke intermediária como limitação de processo; incluí-la ajudaria a auditoria de processo (O1). |
| `fse2/ledger_totals_combined.json` | "fora do escopo declarado" | **Fraca.** A Auditoria C §2 cita o arquivo como evidência. É recomputável: reproduzi os totais exatos. Sua ausência altera os contadores de QA do `results.json` (R5). |
| `fse3_independent/{compare.txt, compare.err, independent_metrics.json}` | "fora do escopo declarado" | **Fraca.** A Auditoria A (l.229) cita `compare.txt`. É recomputável: 2.927/2.927. |
| `FSE1_SHA256SUMS.txt` | "fora do escopo declarado" | Aceitável, mas é âncora de hash independente da época do handoff (O1). |

Omissões **não listadas** como exclusão:

- `scripts/fse1_independent_check.py` (R2).
- `scripts/lp2_analysis.py` e as trajetórias LP1, ambos usados por testes (documentados no guia §10, mas não em `exclusions`).

## 6. Um pesquisador externo conseguiria…

| Capacidade | Resposta | Motivo |
|---|---|---|
| (a) inspecionar a metodologia | **Sim** | Freeze e adendos com hashes; DECISION_LOG D-1..D-40; specs, agenda e calendário; definição do subagente simulador; código congelado e configs; dicionário de dados campo a campo. |
| (b) recomputar métricas | **Sim** | FSE-3 com 47/48 saídas idênticas byte a byte (o `results.json` só difere em ambiente e QA); clean-room 2.927/2.927; avaliações 594/594; ledgers reproduzidos. |
| (c) verificar conclusões | **Sim, com ressalva** | Todos os números do relatório reproduzidos. A revalidação independente do FSE-1 (recorreção STAPLE) exige o script ausente (R2); com ele, PASS_WITH_NOTES idêntico. |
| (d) reproduzir figuras | **Sim** | 12 SVG + 12 CSV idênticos byte a byte com o backend registrado (`svg`). |
| (e) explorar novas análises | **Sim** | `predictions_long`/`outcomes_long`, estados latentes privados (permitem o "teto oráculo"), requests e respostas brutas do simulador, corpos exatos dos requests pagos e respostas, banco STAPLE e taxonomia completos, replay offline do cache. |
| (f) identificar falhas | **Sim** | `attempts.jsonl`, `cache_rejected/pass1–3`, logs, eventos `refused`, manifestos inválidos preservados, divergências (127), D-35..D-40, auditorias A–D. Só o smoke parcial do FSE-3 ficou de fora. |
| (g) escrever o artigo | **Parcialmente** | Métodos, resultados e limitações estão cobertos. Faltam citações e licença (placeholders, R1), a referência verificável da evidência SLAM usada na discussão (R4) e a declaração de licença e autorização para o banco STAPLE redistribuído (R3). O custo do Haiku é declarado UNKNOWN. |

## 7. Correções obrigatórias (reconstruir o ZIP; sem novos dados e sem gasto)

1. **R1 — `LICENSE_NOTICE.md`:**
   - Substituir os 4 placeholders: citações STAPLE 2020 e SLAM 2018, licença do código do projeto e citação do projeto.
   - Fazer `fse_final_bundle.py build/verify` detectar placeholders inline (`PLACEHOLDER`, `[CITATION`), para que `placeholder_documents` deixe de dar falso negativo.
2. **R2 — Incluir `scripts/fse1_independent_check.py`:**
   - Ampliar o pathspec para `scripts/fse*_*.py` ou listar o script explicitamente.
   - Atualizar o guia §7 e §12: usar `--bank-dir $B\code\runs\longitudinal-pilot-v1\bank`, remover o "obstáculo 3" e corrigir as referências de linha (`:215-217` → `:217-219`).
   - Fazer o builder listar em `exclusions` todo arquivo rastreado que for importado ou citado pela documentação e não for incluído.
3. **R3 — Coerência sobre banco STAPLE e taxonomia:**
   - Corrigir README §4, guia §7, §9, §10 (contagens: 744 passed / 3 skipped / 43 failed / 0 errors), §11 e §12: os dois recursos **estão** incluídos.
   - Declarar em README §5 e `LICENSE_NOTICE.md` que `eligible_bank.jsonl` é conteúdo derivado do STAPLE redistribuído (CC BY-NC).
   - Registrar a autorização do pesquisador para essa inclusão. O guia §11 afirmava que o banco ficava fora justamente por licença e autorização.
4. **R4 — Evidência histórica SLAM:**
   - Adicionar a `historical/EXTERNAL_REFERENCES.json` caminho, tamanho e SHA-256 dos artefatos SLAM que sustentam "P validado como preditor" (relatório §10), por exemplo os bundles de fechamento C2/V0 e o relatório de validação do P.
   - Alternativa: remover o rótulo "LP1/LP2/SLAM historical evidence" e marcar a afirmação como não verificável no bundle.
5. **R5 — Guia §4:** documentar que `qa.predictions.replay_json.{json_files_scanned, ignored_json}` diferem em 1 (efeito da exclusão de `ledger_totals_combined.json`) e ajustar o snippet de comparação para ignorar esses campos. Alternativa: incluir o arquivo (ver O1).

## 8. Melhorias opcionais

1. **O1** — Incluir `fse2/ledger_totals_combined.json`, `fse3_independent/*` e `FSE1_SHA256SUMS.txt`, que são evidência citada pelas Auditorias A e C. Considerar incluir `fse3_smoke_partial/` como evidência de processo (D-40).
2. **O2** — Renomear `historical/sidecars/FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256`, que é o bundle PARTIAL/BLOCKED antigo (`8c896566…`). Hoje tem o mesmo nome do sidecar final (`66037360…`).
3. **O3** — No guia §0, definir `$env:PYTHONDONTWRITEBYTECODE = '1'` ou usar `-B`. Os §4 e §6 gravam `__pycache__` em `$B\code\src`, o que contradiz "nunca escreva dentro de `$B`". Observei 14 diretórios e os removi.
4. **O4** — Corrigir o hash da taxonomia no guia: `…1081` → `…5081`.
5. **O5** — No README, trocar "§11–§13" por "§11–§12".
6. **O6** — Registrar no `BUNDLE_BUILD_REPORT.json` que o `.fse_replay_driver.lock` é órfão, ou removê-lo antes do build.
7. **O7** — Pôr no topo de `docs/STATUS.md` uma nota de que a tabela inicial é histórica e o estado final está na seção "Execução autônoma FSE-1 → FSE-4".
8. **O8** — Em `DATA_DICTIONARY.md` §5.2, explicar que `paired_contrasts.csv` → `interval_level = 0.95` é rótulo do código e que o intervalo real é a amplitude R1–R2 de 2 blocos (Auditoria D).
9. **O9** — Documentar a falha de `test_b2_context.py` causada pela realocação de `docs/fse/` para `docs/` no bundle, ou tornar o teste independente do layout.
10. **O10** — Listar em `exclusions` os recursos que os testes usam e que ficaram fora: `scripts/lp2_analysis.py` e as trajetórias LP1.
11. **O11** — No relatório §7, indicar a origem de US$ 0,2542 e 7.664.949 tokens (todos os envios, Auditoria C §2) ao lado dos valores de chaves únicas das tabelas FSE-3 (0,2529 e 7.650.665).

## 9. Arquivos e scripts do auditor

- Scripts de verificação (fora do bundle), em `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\`: `integrity.py`, `completeness.py`, `cmp_fse3.py`, `headline.py`, `cmp_fse1.py`, `secrets.py`, `tree_verify.py`, `readme_snippet.py`, `ledger_audit.py`, `cache_refs.py` e `replay_from_cache.py` (cópia literal do guia §9).
- Saídas:
  - `D:\BuildArticle_FSE\audit_e_unpacked\repro_fse3\`
  - `D:\BuildArticle_FSE\audit_e_unpacked\repro_independent\` (`compare_bundle.txt`, `compare_repro.txt`)
  - `D:\BuildArticle_FSE\audit_e_unpacked\fse1_check_out\FSE1_INDEPENDENT_CHECK.rerun.json`
  - `D:\BuildArticle_FSE\audit_e_unpacked\fse2_eval\`
  - `D:\BuildArticle_FSE\audit_e_unpacked\replay_work\`
  - `D:\BuildArticle_FSE\audit_e_unpacked\pytest_fse.txt`
