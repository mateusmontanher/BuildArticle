# FSE-4 — Auditoria E (reauditoria V2): completude do bundle final

- **Objeto:** somente `D:\BuildArticle_FSE\fse-100d-r2-v1-final-v2\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`, com o `.sha256` e o `BUNDLE_BUILD_REPORT.json` ao lado.
- **Referência:** a auditoria V1 (`D:\BuildArticle_FSE\fse-100d-r2-v1-final\FSE4_AUDIT_E_BUNDLE.md`, veredito INCOMPLETE) e as correções R1–R5 e O1–O11 que ela pediu.
- **Regras seguidas:** pesquisador externo sem acesso ao repositório.
  - Descompactação num diretório novo, `D:\BuildArticle_FSE\audit_e2_unpacked\bundle\`, com `python -m zipfile -e`, o método do guia §2.
  - Código executado só a partir de `<unpacked>\code`, com `PYTHONPATH=<unpacked>\code\src` e `PYTHONDONTWRITEBYTECODE=1`.
  - Nenhum import da árvore de trabalho e nenhuma chamada de rede ou paga.
  - Nenhum valor secreto impresso.
- **Saídas:** irmãos de `bundle\` em `D:\BuildArticle_FSE\audit_e2_unpacked\`.
- **Data:** 2026-12-01. Auditor: subagente Claude (Audit Agent E). Auditoria interna, não é revisão por pares externa.

## Veredito: **INCOMPLETE**: resta 1 correção obrigatória (R6), só de documentação ou flag

R1, R3, R4 e R5 foram resolvidas, e O1–O5 e O7–O9 também. R2 foi resolvida quanto ao conteúdo: o script está no bundle e roda. Mesmo assim, o procedimento do guia §7, seguido literalmente depois do §2, termina em **`overall = FAIL`**.

A checagem 5 (cadeia causal) compara *mtimes* de arquivos. O ZIP determinístico grava todas as datas como 1980-01-01, e `python -m zipfile -e` não restaura datas: grava a hora da extração, na ordem lexicográfica. Isso produz 1.180 anomalias falsas. Os dados estão íntegros: normalizando as datas, o resultado volta a `PASS_WITH_NOTES`, idêntico ao original. Mas o guia promete `PASS_WITH_NOTES` e entrega `FAIL`.

## 1. Integridade

| Verificação | Resultado |
|---|---|
| SHA-256 do ZIP | `1e0cf75abc881742d57efa3035c748411b4161c9e2f6f37d2bf480de828369a3` = sidecar = `BUNDLE_BUILD_REPORT.json` → `zip_sha256` |
| Membros | 7.672; 0 duplicados; 0 caminhos inseguros |
| `SHA256SUMS.txt` | 7.671 entradas; bijeção com os membros (exceto ele próprio); 0 divergências |
| `ARTIFACT_INDEX.json` | 7.672 entradas; bijeção exata; 0 divergências de `sha256` com `SHA256SUMS.txt` |
| `python -I -B code\scripts\fse_final_bundle.py verify <zip>` | `VERIFIED …: 7672 members`, exit 0 |
| Árvore descompactada depois de todas as execuções | 7.671/7.671 conferem; 0 extras; nenhum `__pycache__` gravado (`PYTHONDONTWRITEBYTECODE` funcionou) |
| Diferença V1 → V2 | +65 membros, −1 (sidecar renomeado), 11 alterados (raiz, `GIT_PROVENANCE.json`, builder e seu teste, `docs/STATUS.md`, `EXTERNAL_REFERENCES.json`). **Nenhum dado bruto, processado ou de código experimental mudou de hash.** |
| Varredura de credenciais (7.775 entradas, **inclusive dentro dos ZIPs aninhados** de `historical/slam_p/`) | 0 chaves, tokens ou PEM. 6 ocorrências do padrão genérico, todas falsos positivos: a chamada `token = …(request)` e o campo `training_authorization`/`authorization_fingerprint`, cujo valor é um enum `NOT_…` ou um identificador. Nenhum nome `.env`, `secret` ou `credential`. **PASS** |

## 2. R1: `LICENSE_NOTICE.md`

**Resolvida.**

- **Placeholders:** não há mais `PLACEHOLDER`, `[CITATION`, `[LICEN`, `{{` nem `TODO` nos documentos da raiz.
- **Citações:** completas e corretas.
  - STAPLE: Mayhew, Bicknell, Brust, McDowell, Monroe & Settles (2020), WNGT/ACL.
  - SLAM: Settles, Brust, Gustafson, Hagiwara & Madnani (2018), BEA/NAACL.
- **Licença do código:** declarada (sem licença aberta, uso restrito a auditoria e reprodução).
- **Citação do projeto:** declarada.
- **Escopo:** o aviso cobre explicitamente o banco elegível e `historical/slam_p/`.
- **Build:** `fse_final_bundle.py` agora recusa o build se um documento da raiz contém `PLACEHOLDER` ou `{{` (`:958-959`).
- **Observação:** `verify` continua checando só o campo `placeholder_documents` do índice, não o texto (O-B).

## 3. R2: `code/scripts/fse1_independent_check.py`

**Conteúdo resolvido. Procedimento com falha (R6).**

- **Presença:** o script está no bundle (sha256 `a4d47ac1…8dbd`), idêntico ao do repositório e com `--bank-dir`. O README §2 e o guia §3, §7 e §12 o citam, e as referências de linha (`:115`, `:119`, `:121`, `:136`, `:140`, `:145`, `:217-219`) conferem.
- **Execução literal do guia §7:** raiz `$S` montada só com `fse1\`, `FSE0_FREEZE.json/.sha256` e `HANDOFF_FSE1.json`.

  ```
  python -P -s $B\code\scripts\fse1_independent_check.py --run-root $S --bank-dir $B\code\runs\longitudinal-pilot-v1\bank --out $W\FSE1_INDEPENDENT_CHECK.rerun.json
  → overall=FAIL; 5 causal chain FAIL anomalies=1180 assertions=4142
    ("A1-R1 L2: request file mtime precedes lesson/state 1 commit", "… request<=response<=record mtime order violated")
  ```

  As outras 8 checagens tiveram as mesmas contagens do original, inclusive a recorreção 35.046/0.
- **Causa** (`fse1_independent_check.py:477-500` usa `os.stat().st_mtime_ns`):
  - O ZIP grava data fixa de 1980.
  - `python -m zipfile -e` grava a hora da extração, em ordem lexicográfica (`lessons/` < `requests/` < `responses/`, `generation/` < `private/`).
  - `Copy-Item` preserva essas datas.
- **Confirmação:** depois de igualar as datas em `$S` (`LastWriteTime = 1980-01-01`), o script devolve `overall=PASS_WITH_NOTES`. A única diferença em relação a `raw/fse1/reports/FSE1_INDEPENDENT_CHECK.json` é a esperada: checagem 8 (selo) `PASS_WITH_NOTES` → `PASS`.
- **Errata da auditoria V1 (§4c):** o "PASS_WITH_NOTES idêntico" da V1 saiu de uma extração com `Expand-Archive`, que restaurou a data uniforme de 1980. Com todas as datas iguais, as asserções de ordem por *mtime* (≈1.187 das 4.142 da checagem 5) passam **de forma vazia**. Em qualquer método de extração, o bundle **não** permite verificar a ordem temporal dos arquivos. Essa evidência existe só no relatório original do handoff e no ledger de tentativas encadeado por hash (checagem 7, que passa).

## 4. R3: banco STAPLE, taxonomia e licença nos documentos

**Resolvida.**

- **README:**
  - §2 tem linhas próprias para `code/runs/longitudinal-pilot-v1/bank/` (CC BY-NC 4.0) e `code/data/taxonomy/…` (SHA-256 completo `0f33b8ec…195081`, conferido).
  - §4 diz que os dois **estão incluídos** e lista corretamente o que falta: trajetórias LP1, `scripts/lp2_analysis.py` e credenciais.
  - §5 declara o banco redistribuído integralmente como derivado do STAPLE, a taxonomia e `historical/slam_p/` como derivados do SLAM, a licença do código e a exigência de autorização do pesquisador para redistribuir além da equipe.
- **Guia:** §3 (mapa), §7 (item 3), §9 ("nenhuma cópia a partir do repositório é necessária"), §10, §11 e §12 estão coerentes.
- **§10 conferido:** reexecutei `pytest tests/fse` sobre uma cópia de `code/`: **744 passed, 3 skipped, 43 failed, 0 errors**. As 43 falhas vêm todas das três causas listadas (40 + 2 + 1), exatamente como o guia diz.
- **Nota (não bloqueante):** não achei nos documentos do bundle um registro datado (por exemplo, uma entrada no DECISION_LOG) da decisão do pesquisador de incluir o banco STAPLE derivado no bundle. O README §5 condiciona a redistribuição externa a essa autorização, o que é coerente e cumpre a CC BY-NC (atribuição e finalidade não comercial). Ver O-D.

## 5. R4: evidência histórica SLAM

**Resolvida.**

- **`historical/slam_p/` (17 arquivos):**
  - Relatórios: `report_ptbr.md` e `consulting_report.md`.
  - JSONs de resultado e configuração: `primary`, `scientific`, `longitudinal`, `fits`, `configuration`, `selected_candidate`, `independent_qa`, `model_manifest`, `local_evidence_sha256`.
  - `P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip`, com `.sha256` que confere.
  - Os bundles de fechamento C2 e V0.
  - Os três ZIPs abrem sem erro (`testzip` = None; 44, 25 e 34 membros).
- **Vínculo com o checkpoint:** `model_manifest.json` referencia o checkpoint `9ed355c3…`, que é o mesmo `code/runs/p-m2m3-final-v1/model.json`.
- **`EXTERNAL_REFERENCES.json`:** ganhou 3 entradas SLAM, com caminho, tamanho e SHA-256 dos arrays não embutidos `predictions.npz` (136.998.746 B) e `horizon_evidence.npz` / `horizon_evidence_before_review.npz` (12.579.696 B).
- **Conferência suplementar** (leitura de hash no repositório, sem import de código):
  - Os 3 hashes e tamanhos dos `.npz` coincidem com os arquivos em `runs/p-m2m3-final-v1/`.
  - Os 10 arquivos de `slam_p/` são idênticos aos do repositório.
  - Os bundles C2 e V0 são idênticos aos de `data/reports/`.
- **Nota:** `local_evidence_sha256.json` lista também 5 arquivos restritos (`audit_sample_index.json`, `student_sufficient_statistics.json`, `audit_sample_restricted/*`). Eles não estão embutidos nem em `EXTERNAL_REFERENCES.json` (O-E).

## 6. R5: comparação de `results.json` (guia §4)

**Resolvida.**

```
python -P -s $B\code\scripts\fse_analysis.py --trajectories-dir $B\raw\fse1\trajectories --replay-dir $B\raw\fse2 `
  --out $W\fse3_commits --predictions-source commits --benchmark-json …\benchmark_p_b2.json --figure-format svg
→ trajectories=8 anchors=594/594 … intersection=594 figures=svg outputs=48
python -I compare_results.py (snippet literal do guia §4) $B\processed\fse3\results.json $W\fse3_commits\results.json
→ identical (except input_roots, git_head, python): True   (exit 0)
```

- **Saídas:** 47/48 idênticas byte a byte. `results.json` difere só em `git_head` e nos 5 `input_roots`. Os contadores de QA voltaram a coincidir, porque `ledger_totals_combined.json` agora está incluído.
- **Números de destaque:** recomputados e iguais ao relatório.

| Modelo | Macro |
|---|---:|
| P | 0,5614 |
| B2 | 0,5568 |
| B3 | 0,5534 |
| DeepSeek | 0,5404 |
| Jev | 0,5165 |
| B0/B1 | 0,5000 |

Também conferem micro, empates, AUC, log loss e Brier. P−B2 = +0,0046.

## 7. Reprodução *clean-room* (item 8)

```
fse_independent_reproduce.py compute → primary_commits=594 common_intersection=594; digest_ok=594 digest_fail=0 noncanonical_bytes=0
compare --results $B\processed\fse3\results.json      → compared=2927 match=2927 mismatch=0 (exit 0)
compare --results $W\fse3_commits\results.json        → compared=2927 match=2927 mismatch=0 (exit 0)
compare --mine $B\processed\fse3_independent\independent_metrics.json --results $B\processed\fse3\results.json → 2927/2927
```

O `compare.txt` incluído termina em `compared=2927 match=2927 mismatch=0`, e `compare.err` está vazio.

## 8. Itens opcionais O1–O11

| Item | Estado | Evidência |
|---|---|---|
| O1 evidência citada pelas auditorias | **Feito** | `raw/fse2/ledger_totals_combined.json` contém os totais 1,573137744 / 0,265174673 / 1,838312417, que recomputei dos ledgers na V1. `processed/fse3_independent/` (3 arquivos). `raw/fse1/FSE1_SHA256SUMS.txt`: **2.424/2.424 hashes conferem** com o bundle. `processed/fse3_smoke_partial_superseded/` (42 arquivos), rotulado como superado e evidência de processo (README §2/§4). `exclusions` agora só tem o lock. |
| O2 sidecar histórico | **Feito** | `historical/sidecars/PARTIAL_HISTORICAL__FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256` (`8c896566…`), coerente com `EXTERNAL_REFERENCES.json` e README §2 |
| O3 `__pycache__` | **Feito** | Guia §0 define `PYTHONDONTWRITEBYTECODE=1` e explica o motivo; árvore intacta depois de todas as execuções |
| O4 hash da taxonomia | **Feito** | Guia §9 e README §2 com o hash completo `…195081` |
| O5 referência §11–§13 | **Feito** | README cita §10–§12 |
| O6 lock "may be running" | **Não feito** | `BUNDLE_BUILD_REPORT.json` e `ARTIFACT_INDEX.json` → `notes` ainda dizem "the FSE-2 replay driver may be running (or left a stale lock)", sem confirmar que é órfão |
| O7 `STATUS.md` | **Feito** | Nota no topo remete à seção final |
| O8 `interval_level = 0.95` | **Feito** | `DATA_DICTIONARY.md` §5.2 explica que é rótulo e que o intervalo real é a amplitude R1–R2 de 2 blocos |
| O9 `test_b2_context` | **Feito** | Guia §10 e §12 documentam a realocação |
| O10 exclusões dos recursos de teste | **Parcial** | O README §4 e o guia §10 listam `scripts/lp2_analysis.py` e as trajetórias LP1 como não incluídos, mas `ARTIFACT_INDEX.json` → `exclusions` não os registra |
| O11 origem dos custos | **Feito, com imprecisão** | Relatório §7 l.85 diz que US$ 0,2542 e 7.664.949 tokens contam "todos os envios, inclusive os 13 reenvios idênticos". Pela Auditoria C §0/§2, os 13 reenvios são **todos DeepSeek**, e os 11 HTTP 429 não têm custo. A diferença do Jev (+14.284 tokens) é o envio do smoke de 10 dias. A do DeepSeek (+US$ 0,0013) são as 2 respostas `CONTENT_COVERAGE` cobradas mais o smoke‑2. |

## 9. Correção obrigatória

1. **R6 — Guia §7 / checagem 5 dependente de *mtime*:**
   - **Script:** adicionar a `fse1_independent_check.py` uma opção (por exemplo `--skip-mtime`) que marque as asserções de ordem por *mtime* como `NOT_ASSESSABLE` em vez de FAIL ou PASS. Alternativa: detectar datas que não são de execução (todas iguais ou posteriores ao selo).
   - **Guia §7:**
     - Usar essa opção, ou normalizar as datas de `$S` antes de rodar (`Get-ChildItem -Recurse -File $S | % { $_.LastWriteTime = '1980-01-01' }`).
     - Declarar que, no bundle, a ordem temporal dos arquivos não é verificável. Ela fica registrada só no relatório original e no ledger de tentativas encadeado por hash.
     - Corrigir a frase "Resultado esperado: `overall = PASS_WITH_NOTES` com as mesmas contagens", que hoje é falsa com a extração do §2.
   - **Errata da Auditoria V1 §4c:** o PASS ali tinha as asserções de *mtime* vazias.

## 10. Melhorias opcionais restantes

1. **O-A (O6):** confirmar e registrar que `.fse_replay_driver.lock` é órfão, ou removê-lo do handoff antes do build.
2. **O-B:** fazer `verify` também procurar `PLACEHOLDER` e `{{` no texto dos documentos da raiz (hoje só o `build` recusa), e fazer a varredura de credenciais do builder entrar nos ZIPs aninhados (`historical/slam_p/*.zip`). A minha varredura aninhada deu PASS.
3. **O-C (O10):** registrar em `exclusions` os recursos usados por testes e não incluídos (`scripts/lp2_analysis.py`, trajetórias LP1).
4. **O-D:** registrar no DECISION_LOG (ou no README §5) a data e a decisão do pesquisador de incluir no bundle o banco STAPLE derivado e a taxonomia.
5. **O-E:** em `historical/slam_p/`, dizer que os 5 arquivos restritos listados em `local_evidence_sha256.json` não são distribuídos, e por quê.
6. **O-F (O11):** corrigir a frase do relatório §7 l.85 conforme a tabela da seção 8.
7. **O-G:** no relatório final, a linha 14 remete a "§10" para a Auditoria E (o certo é §11). A linha 133 aponta para `FSE4_AUDIT_E_BUNDLE.md` "ao lado do ZIP", mas a auditoria deste ZIP é `FSE4_AUDIT_E_BUNDLE_V2.md`. O `audits/FSE4_AUDIT_E_BUNDLE.md` incluído é a auditoria V1 de um ZIP anterior (INCOMPLETE) e deveria ser rotulado assim.

## 11. Capacidades do pesquisador externo (atualização)

| Capacidade | V1 | V2 |
|---|---|---|
| (a) inspecionar a metodologia | Sim | Sim |
| (b) recomputar métricas | Sim | Sim (FSE-3 idêntico; snippet do §4 `True`; clean-room 2.927/2.927) |
| (c) verificar conclusões | Sim, com ressalva | Sim, com ressalva: a checagem FSE-1 roda só com o bundle, mas o procedimento literal dá FAIL espúrio (R6); com datas normalizadas, `PASS_WITH_NOTES` |
| (d) reproduzir figuras | Sim | Sim (12 SVG + 12 CSV idênticos) |
| (e) explorar novas análises | Sim | Sim (agora também com o smoke superado e a evidência SLAM) |
| (f) identificar falhas | Sim | Sim |
| (g) escrever o artigo | Parcialmente | **Sim**: citações e licença completas, evidência SLAM com hashes, licença do banco declarada |

## 12. Comandos e saídas do auditor

- **Scripts** (fora do bundle), em `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\`:
  - Verificações: `integrity.py`, `zipdiff.py`, `tree_verify.py`, `cmp_fse1.py`, `cmp_fse3.py`, `headline.py`.
  - Comparação do §4: `compare_results_v2.py` (literal do guia §4).
  - Credenciais: `secrets_nested.py`, `secrets_inspect.py`.
  - SLAM e O1: `slam_check.py`, `o1_check.py`.
- **Saídas:**
  - `D:\BuildArticle_FSE\audit_e2_unpacked\fse3_commits\`
  - `D:\BuildArticle_FSE\audit_e2_unpacked\independent\reproduction.json`
  - `D:\BuildArticle_FSE\audit_e2_unpacked\FSE1_INDEPENDENT_CHECK.rerun.json` (FAIL, procedimento literal)
  - `D:\BuildArticle_FSE\audit_e2_unpacked\FSE1_INDEPENDENT_CHECK.rerun_uniform_mtime.json` (PASS_WITH_NOTES)
  - `D:\BuildArticle_FSE\audit_e2_unpacked\pytest_fse.txt`
