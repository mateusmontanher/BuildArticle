# FSE `fse-100d-r2-v1` — Guia de reprodução offline

Este guia recomputa, a partir do conteúdo do bundle e **sem nenhuma chamada paga ou de rede a
provedores de modelo**, as tabelas, figuras e `results.json` do FSE-3, uma reprodução numérica
independente (*clean-room*), as avaliações do FSE-2, as exportações tabulares e a contabilidade
dos ledgers. Também diz o que não pode ser reproduzido offline e por quê. Nenhum resultado de
desempenho é citado aqui.

Comandos em PowerShell 5.1 (Windows). Em outro sistema, troque `\` por `/` e a continuação de
linha `` ` `` por `\`. Os procedimentos marcados **(verificado)** foram executados contra os
dados reais do run durante a preparação deste guia.

---

## 0. Variáveis usadas em todo o guia

```powershell
$B  = 'C:\fse'                  # raiz do bundle descompactado (use um caminho curto)
$W  = 'C:\fse-work'             # diretório de trabalho FORA de $B; todas as saídas vão para cá
$PY = 'python'                  # Python >= 3.11 com numpy (ver §1)
$env:PYTHONPATH = "$B\code\src" # importa o pacote buildarticle direto do bundle
$env:PYTHONDONTWRITEBYTECODE = '1'  # impede o Python de gravar __pycache__ dentro de $B\code
New-Item -ItemType Directory -Force $W | Out-Null
```

Regra geral: **nunca escreva dentro de `$B`**. Vários comandos do projeto gravam no diretório de
saída (lock do driver, índices append-only, relatórios). Aponte sempre `--out` para `$W` e
trabalhe sobre cópias quando um comando abre um ledger ou um cache.

`PYTHONDONTWRITEBYTECODE = '1'` (equivalente a `python -B`) é necessário porque, sem ele, o
interpretador grava diretórios `__pycache__` ao importar `buildarticle` de `$B\code\src` (§4, §6,
§7, §10). Esses diretórios não constam em `SHA256SUMS.txt` e apareceriam como `UNLISTED` numa
reverificação da árvore descompactada (`README.md` §3.2). Defina a variável em toda sessão nova
do PowerShell.

---

## 1. Ambiente

| Item | Requisito | Observação |
|---|---|---|
| Python | ≥ 3.11 (`code/pyproject.toml`, `requires-python`) | Executado com CPython 3.12.10 |
| numpy | obrigatório | O adaptador do modelo P (`longitudinal/adapters/p_adapter.py`) importa numpy. Versão do ambiente de execução: 2.5.5 (`code/uv.lock`) |
| pytest | só para §10 | Versão do ambiente de execução: 9.2.0 |
| matplotlib | opcional | Presente: figuras PNG; ausente: SVG sem dependência. O ambiente de execução não tinha matplotlib. Para comparar figuras byte a byte use o mesmo backend registrado em `processed/fse3/results.json` → `analysis_E.figure_backend` |
| Demais | biblioteca padrão | `fse_final_bundle.py verify` e `fse_independent_reproduce.py` usam somente a biblioteca padrão |

Instalação mínima (é o único passo que pode exigir rede; nenhum passo chama provedores):

```powershell
& $PY -m venv $W\venv
& $W\venv\Scripts\python.exe -m pip install numpy==2.5.5 pytest==9.2.0
$PY = "$W\venv\Scripts\python.exe"
```

Não instale o projeto com `pip install -e $B\code`: `pyproject.toml` declara spaCy e modelos
spaCy baixados do GitHub, desnecessários para o FSE. Use `PYTHONPATH` como em §0.

---

## 2. Descompactar e verificar

```powershell
& $PY -m zipfile -e .\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip $B
& $PY $B\code\scripts\fse_final_bundle.py verify .\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip
```

`Expand-Archive` também funciona, mas é lento com milhares de membros. Prefira uma raiz curta para
`$B`: os caminhos mais longos (`raw/fse2/cache/calls/<64 hex>.json`) somam cerca de 100
caracteres. A verificação completa (sidecar, `SHA256SUMS.txt`, `ARTIFACT_INDEX.json`, varredura
de credenciais) e os snippets independentes em PowerShell e Python estão em `README.md` §3.
Prossiga só com `VERIFIED`.

---

## 3. Mapa de caminhos

Os scripts foram escritos para o layout de execução (`D:\BuildArticle_FSE\handoff\fse-100d-r2-v1`
e o repositório). Todos os caminhos de dados podem ser passados por CLI; os caminhos de código e
configuração são resolvidos relativamente ao próprio script, então rodar a partir de `$B\code`
resolve a raiz do repositório para `$B\code`.

| Layout de execução | No bundle |
|---|---|
| `<handoff>\fse1\trajectories` (`generation\`, `private\`) | `$B\raw\fse1\trajectories` |
| `<handoff>\HANDOFF_FSE1.json` | `$B\raw\fse1\HANDOFF_FSE1.json` |
| `<handoff>\fse1\reports` | `$B\raw\fse1\reports` |
| `<handoff>\fse2` (`predictions`, `evaluations`, `tables`, `cache`, `cache_rejected`, `logs`) | `$B\raw\fse2` |
| `<handoff>\manifest\route_smoke\budget.sqlite3` | `$B\raw\fse2\ledgers\budget.sqlite3` |
| `<handoff>\fse2\retry_ledgers\pass<N>.sqlite3` | `$B\raw\fse2\ledgers\pass<N>.sqlite3` |
| `<handoff>\manifest` (freeze, adendos, smokes) | `$B\manifest` |
| `<handoff>\fse3` | `$B\processed\fse3` |
| Repositório: `src`, `scripts`, `tests\fse`, `configs`, `pyproject.toml` | `$B\code\...` |
| Repositório: `runs\p-m2m3-final-v1\model.json`, `runs\fse-v1\benchmark\` | `$B\code\runs\...` |
| Repositório: `runs\longitudinal-pilot-v1\bank\` (banco STAPLE elegível congelado) | `$B\code\runs\longitudinal-pilot-v1\bank` |
| Repositório: `data\taxonomy\c064-shared-es-en-v2.1\` (taxonomia compartilhada) | `$B\code\data\taxonomy\c064-shared-es-en-v2.1` |
| `<handoff>\fse2\ledger_totals_combined.json` | `$B\raw\fse2\ledger_totals_combined.json` |
| `<handoff>\FSE1_SHA256SUMS.txt` | `$B\raw\fse1\FSE1_SHA256SUMS.txt` |
| `<handoff>\fse3_independent` (saídas *clean-room* `compute`/`compare`) | `$B\processed\fse3_independent` |
| `<handoff>\fse3_smoke_partial` (smoke parcial superado; evidência de processo, D-40) | `$B\processed\fse3_smoke_partial_superseded` |
| Repositório: `docs\fse\reviews` | `$B\audits` |

Flags por script:

| Script | Flags de caminho |
|---|---|
| `scripts/fse_analysis.py` | `--trajectories-dir`, `--replay-dir`, `--out` (obrigatórios); `--benchmark-json`, `--design-json` (padrão `<code>\configs\fse\design_100day_v1.json`), `--providers-json` (padrão `<code>\configs\fse\providers_v1.json`) |
| `scripts/fse_independent_reproduce.py` | `compute`: `--trajectories-dir`, `--predictions-dir`, `--design-json`, `--out`; `compare`: `--mine`, `--results` |
| `scripts/fse_replay_run.py` | `--freeze-manifest`, `--freeze-sha256` (obrigatórios), `--handoff`, `--run-dir`, `--out`, `--ledger`, `--authorization`. Os padrões de `--handoff` e `--out` apontam para `D:\` (`runner.py:1313-1314`) e, sem `--run-dir`, o diretório é lido de `HANDOFF_FSE1.json` → `run_directory` (caminho absoluto de execução): **passe sempre os três** |
| `scripts/fse1_independent_check.py` | `--run-root`, `--out`, `--bank-dir` (ver §7: exige layout de handoff; o banco STAPLE está em `$B\code\runs\longitudinal-pilot-v1\bank`) |
| `scripts/fse_final_bundle.py` | `verify <zip>` |

Âncoras fixas usadas abaixo:

```powershell
$FREEZE     = "$B\manifest\FSE2_REPLAY_ADDENDUM_V2.json"
$FREEZE_SHA = '247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90'
(Get-Content "$B\manifest\FSE2_REPLAY_ADDENDUM_V2.sha256").Split(' ')[0]   # deve ser igual a $FREEZE_SHA
```

O `--freeze-sha256` deve ser o valor **retido** (acima, também em `docs/DECISION_LOG.md` D-34),
não um hash recalculado na hora.

---

## 4. Reexecutar a análise FSE-3

Antes, leia em `$B\processed\fse3\results.json` as opções da execução original:
`analysis_manifest.input_roots` (diz se houve `benchmark`), `analysis_manifest.bootstrap.replicates`,
`analysis_E.figure_backend` e `analysis_A.prediction_source`.

```powershell
& $PY $B\code\scripts\fse_analysis.py `
    --trajectories-dir $B\raw\fse1\trajectories `
    --replay-dir       $B\raw\fse2 `
    --out              $W\fse3_csv `
    --benchmark-json   $B\code\runs\fse-v1\benchmark\benchmark_p_b2.json `
    --figure-format    svg
```

- Omita `--benchmark-json` se a execução original não o usou; ajuste `--figure-format` ao
  backend original; `--bootstrap-replicates` tem padrão 10.000 (igual ao congelado).
- `--out` não pode ficar dentro de `--trajectories-dir` nem de `--replay-dir`.
- Sem rede, sem modelo, sem relógio: entradas idênticas produzem saídas byte a byte idênticas.

**Fonte das predições.** Com `--predictions-source auto` (padrão) a análise lê
`raw/fse2/tables/predictions_long.csv` e cruza com os commits; `results.json` →
`qa.predictions.csv_vs_commits` relata chaves só de um lado e divergências de escore e de
probabilidade. Para recomputar diretamente dos commits imutáveis, ignorando o CSV:

```powershell
& $PY $B\code\scripts\fse_analysis.py `
    --trajectories-dir $B\raw\fse1\trajectories --replay-dir $B\raw\fse2 `
    --out $W\fse3_commits --predictions-source commits `
    --benchmark-json $B\code\runs\fse-v1\benchmark\benchmark_p_b2.json --figure-format svg
```

Os commits são localizados por conteúdo em qualquer `*.json` sob `--replay-dir` e têm o checksum
do envelope verificado. Os custos pagos vêm de `tables/paid_calls.csv` quando existe; senão, dos
commits (sem tokens de raciocínio nem de cache).

Confira em `results.json` → `qa.predictions.csv_vs_commits` que `only_csv`, `only_commits`,
`score_mismatches` e `probability_mismatches` são todos 0. Se `only_commits > 0`, o CSV foi
exportado antes dos últimos commits: com `auto`, a análise usaria só as âncoras presentes no CSV.
Nesse caso a fonte autoritativa é `--predictions-source commits`.

**(verificado num layout idêntico ao do bundle: duas execuções produziram árvores de saída byte a
byte idênticas, e a reprodução *clean-room* do §5 coincidiu em todas as chaves comparadas com a
execução por commits.)**

**Comparação com o bundle.** A execução registrada no bundle usou `--predictions-source commits`
(`results.json` → `analysis_A.prediction_source = "commit_json"`); compare, portanto, a saída
`$W\fse3_commits`.

```powershell
$ref = "$B\processed\fse3"; $new = "$W\fse3_commits"
Get-ChildItem -LiteralPath $ref -Recurse -File | Where-Object { $_.Name -ne 'results.json' } | ForEach-Object {
  $rel = $_.FullName.Substring($ref.Length + 1)
  $other = Join-Path $new $rel
  if (-not (Test-Path -LiteralPath $other)) { "MISSING  $rel" }
  elseif ((Get-FileHash -LiteralPath $_.FullName).Hash -ne (Get-FileHash -LiteralPath $other).Hash) { "DIFFERS  $rel" }
}
```

`results.json` não é byte a byte idêntico entre máquinas, e isso é legítimo:
`analysis_manifest.input_roots` contém caminhos absolutos, `git_head` registra o commit do
repositório de execução (`null` fora de um repositório git) e `python` registra a versão do
interpretador. O snippet abaixo ignora só essas três chaves, compara todas as demais folhas
(tabelas de desempenho e contrastes resumidas em `analysis_A`/`analysis_B`, números de destaque,
`inputs`, `inputs_digest`, `code_sha256`, `outputs` e QA) e lista cada folha divergente:

```python
# python compare_results.py <bundle>\processed\fse3\results.json <work>\fse3_commits\results.json
import json, sys

IGNORE = {"analysis_manifest/input_roots", "analysis_manifest/git_head", "analysis_manifest/python"}

def flat(o, p=""):
    if p in IGNORE:
        return
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flat(v, f"{p}/{k}" if p else k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from flat(v, f"{p}[{i}]")
    else:
        yield p, o

a, b = (dict(flat(json.load(open(p, encoding="utf-8")))) for p in sys.argv[1:3])
diff = sorted(k for k in a.keys() | b.keys() if a.get(k, "<absent>") != b.get(k, "<absent>"))
for k in diff:
    print("DIFFERS", k, a.get(k, "<absent>"), "->", b.get(k, "<absent>"))
print("identical (except input_roots, git_head, python):", not diff)
sys.exit(1 if diff else 0)
```

Resultado esperado: `identical (except input_roots, git_head, python): True` e código de saída 0.
**(verificado sobre a reexecução da Auditoria E com o bundle anterior: as únicas folhas
divergentes foram `qa/predictions/replay_json/json_files_scanned` (2390 → 2389) e
`qa/predictions/replay_json/ignored_json` (1184 → 1183), porque aquele bundle não continha
`raw/fse2/ledger_totals_combined.json`, um JSON a mais varrido sob `--replay-dir`. Esse arquivo
agora está incluído, e os dois contadores coincidem.)** Se essas duas folhas divergirem em
exatamente 1, confira se `raw/fse2/ledger_totals_combined.json` está presente.

`analysis_manifest.inputs` (caminho relativo e SHA-256 de cada entrada lida),
`analysis_manifest.code_sha256` e `outputs` (SHA-256 de cada saída) devem coincidir; uma
diferença em `code_sha256` indica código de análise diferente do usado no bundle.

---

## 5. Reprodução *clean-room* (independente do pacote)

`scripts/fse_independent_reproduce.py` reimplementa, só com a biblioteca padrão e sem importar
`buildarticle`, a leitura dos commits, a validade das âncoras, a interseção comum, a
concordância por lição, os agregados por trajetória/célula/macro/micro, os marcos, log loss e
Brier, e as diferenças pareadas (sem bootstrap e sem p-valores). Pode rodar com `-I`.

```powershell
& $PY -I $B\code\scripts\fse_independent_reproduce.py compute `
    --trajectories-dir $B\raw\fse1\trajectories `
    --predictions-dir  $B\raw\fse2\predictions `
    --design-json      $B\code\configs\fse\design_100day_v1.json `
    --out              $W\independent\reproduction.json
& $PY -I $B\code\scripts\fse_independent_reproduce.py compare `
    --mine    $W\independent\reproduction.json `
    --results $B\processed\fse3\results.json `
    --tol 1e-9
```

`compute` imprime cobertura e QA dos commits (`digest_ok`, `digest_fail`, `noncanonical_bytes`,
`other_phase`, `identity_mismatch`); `--summary-only` imprime só a cobertura. `compare` usa também
`tables/longitudinal_groups.csv` e `tables/paired_trajectory_differences.csv` ao lado do
`results.json`, imprime `OK`/`MISMATCH` por chave e retorna código ≠ 0 se houver divergência
acima de `--tol`. `--hide-values` imprime apenas o estado de cada comparação, sem números (útil
para auditar sem expor resultados). Para comparar com a sua própria reexecução do §4, passe
`--results $W\fse3_commits\results.json`.

As saídas originais desta reprodução (`independent_metrics.json`, `compare.txt`, `compare.err`,
citadas pela Auditoria A) estão em `$B\processed\fse3_independent\`, para conferência direta com
as suas.

---

## 6. Reexecutar a avaliação a partir dos commits (FSE-2)

**(verificado: as avaliações de `A2-R1` e `D2-R2` foram reproduzidas byte a byte, a segunda
num layout idêntico ao do bundle.)** A avaliação lê cada commit,
confere seu digest contra o retido em `commit_index.jsonl`, recarrega e verifica a trajetória
selada (spec, selo, cadeia de estados) e calcula a concordância de cada modelo contra os
outcomes observados.

```powershell
New-Item -ItemType Directory -Force $W\fse2_eval\predictions | Out-Null
Copy-Item -Recurse -Force $B\raw\fse2\predictions\* $W\fse2_eval\predictions\
& $PY $B\code\scripts\fse_replay_run.py evaluate `
    --freeze-manifest $FREEZE --freeze-sha256 $FREEZE_SHA `
    --handoff $B\raw\fse1\HANDOFF_FSE1.json `
    --run-dir $B\raw\fse1\trajectories `
    --out     $W\fse2_eval
# opcional: --trajectories A2-R1 D2-R2
```

Comparação: cada `$W\fse2_eval\evaluations\<TID>\LNNN.json` deve ter o mesmo SHA-256 que
`$B\raw\fse2\evaluations\<TID>\LNNN.json`. O `evaluation_index.jsonl` novo difere no relógio
(`at_utc`) e no caminho (`path`), não nos digests.

Pré-condições verificadas pelo código (falha fechada): SHA-256 do adendo igual a
`--freeze-sha256`; bytes de `seal.json` iguais a `seal_file_sha256` do handoff; arquivos de
`replay_contract.artifact_sha256` exigidos pela avaliação (código de replay, adaptador P, contrato
`data/v0` e `runs/p-m2m3-final-v1/model.json`) idênticos sob `$B\code`; e todas as âncoras da
trajetória com commit `PRIMARY_COMPLETE` cujo digest esteja retido no índice. Uma trajetória com
âncora sem commit é recusada (`refused`, código de saída 1), sem avaliação parcial.

**Exportação das tabelas do FSE-2.** **(verificado: todas as linhas da exportação existente foram
reproduzidas.)** `export` regenera `tables/predictions_long.*` e `tables/paid_calls.*` a partir
dos commits válidos, do índice e do cache (tokens de raciocínio e de cache lidos das respostas):

```powershell
New-Item -ItemType Directory -Force $W\fse2_export | Out-Null
Copy-Item -Recurse $B\raw\fse2\predictions $W\fse2_export\
Copy-Item -Recurse $B\raw\fse2\cache       $W\fse2_export\
& $PY $B\code\scripts\fse_replay_run.py export `
    --freeze-manifest $FREEZE --freeze-sha256 $FREEZE_SHA `
    --handoff $B\raw\fse1\HANDOFF_FSE1.json --run-dir $B\raw\fse1\trajectories `
    --out $W\fse2_export
```

As tabelas resultantes devem ser idênticas às de `$B\raw\fse2\tables` quando a exportação do
bundle foi feita depois do último commit. `status` (contagens por trajetória; com `--ledger` e
`--authorization`, também a situação do ledger) funciona da mesma forma; se usar `--ledger`,
aponte para uma **cópia** do ledger, porque abrir o ledger executa uma transação de escrita.

---

## 7. Reexecutar a checagem independente do FSE-1

`scripts/fse1_independent_check.py` revalida, sem reutilizar os verificadores do engine, o
vínculo com o freeze, calendário/horizonte, agenda e identidade dos exercícios, a recorreção de
todas as respostas pelo corretor congelado, a cadeia causal, as transições target-only, o ledger
de tentativas, o selo e a cobertura. O resultado da execução original está em
`raw/fse1/reports/FSE1_INDEPENDENT_CHECK.json`.

Pontos de atenção no bundle:

1. O script espera o layout de handoff (`<run-root>\fse1\trajectories`,
   `<run-root>\fse1\reports`, `<run-root>\manifest\FSE0_FREEZE.json` e `.sha256`,
   `<run-root>\HANDOFF_FSE1.json`; `scripts/fse1_independent_check.py:119`, `:136`, `:140`,
   `:145`), diferente do layout do bundle. Monte uma raiz de trabalho `$S` com cópias:

   | `--run-root` (`$S`) | Origem no bundle |
   |---|---|
   | `$S\fse1\trajectories\`, `$S\fse1\reports\` | `$B\raw\fse1\trajectories\`, `$B\raw\fse1\reports\` (cópia de `$B\raw\fse1`) |
   | `$S\manifest\FSE0_FREEZE.json`, `$S\manifest\FSE0_FREEZE.sha256` | `$B\manifest\` (só esses dois arquivos são lidos) |
   | `$S\HANDOFF_FSE1.json` | `$B\raw\fse1\HANDOFF_FSE1.json` |

2. Sem `--out`, o relatório é gravado em `<run-root>\fse1\reports\FSE1_INDEPENDENT_CHECK.json`
   (`:121`), sobrescrevendo o relatório original da cópia. Passe sempre `--out`.
3. O script carrega o banco STAPLE a partir de `spec.json` → `bank_dir`, um caminho absoluto da
   máquina de execução (`scripts/fse1_independent_check.py:217-219`), salvo quando `--bank-dir` é
   passado (`:115`). O banco elegível congelado (`eligible_bank.jsonl`, `bank_fingerprint.json`,
   `inventory.json`; conteúdo derivado do STAPLE, CC BY-NC 4.0) está no bundle em
   `$B\code\runs\longitudinal-pilot-v1\bank`; o fingerprint é conferido contra o desenho.

```powershell
$S = "$W\fse1_check_root"
New-Item -ItemType Directory -Force $S\manifest | Out-Null
Copy-Item -Recurse $B\raw\fse1 $S\fse1
Copy-Item $B\manifest\FSE0_FREEZE.json, $B\manifest\FSE0_FREEZE.sha256 $S\manifest\
Copy-Item $B\raw\fse1\HANDOFF_FSE1.json $S\HANDOFF_FSE1.json
& $PY $B\code\scripts\fse1_independent_check.py `
    --run-root $S `
    --bank-dir $B\code\runs\longitudinal-pilot-v1\bank `
    --skip-mtime `
    --out      $W\FSE1_INDEPENDENT_CHECK.rerun.json
```

`--skip-mtime` é obrigatório a partir do bundle: o ZIP grava todas as datas como 1980 e a extração
atribui a hora da extração, então as asserções de ordem por data de modificação de arquivo não são
avaliáveis em nenhuma cópia extraída (Auditoria E V2, R6). Com a flag, elas são contadas como
`*_NOT_ASSESSABLE` e a ordem temporal fica verificada apenas pela sequência encadeada por hash do
ledger de tentativas (`ledger_order`). Sem a flag, espere ~1.180 anomalias falsas de `mtime`.

O script só lê `$S` e o banco; grava apenas `--out`. Ele adiciona `$B\code\src` ao `sys.path`,
resolve o desenho em `$B\code\configs\fse` e confere os hashes dos oráculos
(`longitudinal/correction.py`, `longitudinal/staple.py`, `longitudinal/contracts.py`) contra o
freeze. Resultado esperado: `overall = PASS_WITH_NOTES`, com as mesmas contagens de asserções e
anomalias de `raw/fse1/reports/FSE1_INDEPENDENT_CHECK.json`. A única diferença esperada é a
checagem 8 (selo), que passa de `PASS_WITH_NOTES` para `PASS`: a nota original registrava que
`FSE1_REPORT.md` ainda não existia, e agora ele está em `fse1/reports/` (Auditoria E §4c).
`raw/fse1/FSE1_SHA256SUMS.txt` traz os SHA-256 do handoff FSE-1 calculados na época da
transferência, como âncora independente.

Não rode `scripts/fse_handoff_status.py` sobre `$B`: ele grava `HANDOFF_FSE1.json` em
`<run-dir>\..\..` (`scripts/fse_handoff_status.py:220`), isto é, em `$B\raw\`.

---

## 8. Ledgers: inspeção e recomputação de custos

Abra os ledgers sempre em modo somente leitura (ou use as exportações CSV em
`raw/fse2/ledgers/<nome>/`). **Não** use `FseBudgetLedger`, `fse_replay_run.py status --ledger`
ou `fse_reconcile_rejected.py` sobre os arquivos do bundle: eles abrem transações de escrita.

Esquema (`schema.sql`): `config`, `events` (append-only por triggers), `reservations`. Semântica
de tipos de evento e estados em `DATA_DICTIONARY.md` §4.9.

**(verificado: cadeia íntegra nos ledgers do run.)**

```python
# python ledger_audit.py <B>\raw\fse2\ledgers\budget.sqlite3 <B>\raw\fse2\ledgers\pass1.sqlite3 <B>\raw\fse2\ledgers\pass2.sqlite3
import hashlib, json, sqlite3, sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

def cj(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

COLS = ["id", "prev_hash", "row_hash", "at_utc", "kind", "route", "component",
        "request_key", "run_id", "status", "reserved_usd", "settled_usd", "detail"]
grand = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
for p in sys.argv[1:]:
    con = sqlite3.connect(Path(p).resolve().as_uri() + "?mode=ro", uri=True)
    prev, breaks = "0" * 64, 0
    for row in con.execute(f"SELECT {', '.join(COLS)} FROM events ORDER BY id"):
        r = dict(zip(COLS, row))
        body = {k: v for k, v in r.items() if k != "row_hash"}
        if r["prev_hash"] != prev or hashlib.sha256(cj(body).encode()).hexdigest() != r["row_hash"]:
            breaks += 1
        prev = r["row_hash"]
    kinds = con.execute("SELECT kind, status, COUNT(*) FROM events GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
    print(Path(p).name, "chain_breaks =", breaks, "events:", kinds)
    for route, status, reserved, settled in con.execute(
            "SELECT route, status, reserved_usd, settled_usd FROM reservations"):
        g = grand[(route, status)]
        g[0] += 1; g[1] += Decimal(reserved); g[2] += Decimal(settled or "0")
    con.close()
for (route, status), (n, reserved, settled) in sorted(grand.items()):
    print(f"{route:22} {status:13} calls={n:5} reserved_usd={reserved} settled_usd={settled}")
```

Leitura dos totais (soma de todos os ledgers passados, como exige D-38):

- `SETTLED` → `settled_usd`: custo **reportado pelo provedor** (DeepSeek; arredondado para cima a
  10⁻⁹ USD pela reconciliação D-36). Não é fatura.
- `UNKNOWN_COST` → `reserved_usd`: valor **em risco**: a reserva integral (Jev, que não reporta
  custo) ou a estimativa tarifária registrada por `estimate_reconcile`
  (`TARIFF_ESTIMATE_NOT_INVOICE`; smoke Jev e respostas HTTP 429 da D-37). Nunca é zero e nunca é
  custo observado.
- `RESERVED` → reserva aberta (só deve existir durante uma execução).
- Comprometido contra os tetos = Σ `reserved` de `RESERVED` e `UNKNOWN_COST` + Σ `settled` de
  `SETTLED`; tetos: US$ 2 por rota (`JEV`, `DEEPSEEK`) e US$ 4 global (`config`).
- O ledger principal inclui os smokes sintéticos do FSE-0 (`manifest/route_smoke/*report.json`).
  As âncoras da lição 1 reutilizaram as respostas do smoke 1 (D-35); seu custo aparece uma única
  vez, no smoke. Para separar replay de smoke, cruze `reservations.request_key` com
  `raw/fse2/tables/paid_calls.csv` → `request_key`.

**Estimativa tarifária independente** (tokens × tarifas congeladas, chaves de request
deduplicadas), comparável a `processed/fse3/tables/economics_calls.csv` → `cost_estimated_usd`:

```python
# python tariff_estimate.py <B>\raw\fse2\tables\paid_calls.csv <B>\code\configs\fse\providers_v1.json
import csv, json, sys
from decimal import Decimal
facts = {r: v["public_facts"] for r, v in json.load(open(sys.argv[2], encoding="utf-8"))["routes"].items()
         if r in ("typesafe_jev", "openrouter_deepseek")}
def rate(route, key):
    v = facts[route].get(key, facts[route].get("price_output"))
    return Decimal(0) if isinstance(v, str) and "free" in v.lower() else Decimal(str(v))
seen, total, n = set(), {}, {}
for row in csv.DictReader(open(sys.argv[1], encoding="utf-8")):
    key = (row["model"], row["request_key"])
    if key in seen:
        continue
    seen.add(key)
    est = (Decimal(row["input_tokens"]) * rate(row["route"], "price_input_usd_per_mtok")
           + Decimal(row["output_tokens"] or 0) * rate(row["route"], "price_output_usd_per_mtok")) / Decimal(10**6)
    total[row["model"]] = total.get(row["model"], Decimal(0)) + est
    n[row["model"]] = n.get(row["model"], 0) + 1
for m in sorted(total):
    print(m, "unique_calls =", n[m], "estimated_usd =", total[m])
```

Essas tarifas (`public_facts` de `providers_v1.json`; DeepSeek na tarifa promocional registrada)
são as do FSE-3; as **reservas** usam o limite superior por tarifa de lista dos adendos. As duas
coisas não se misturam (`DATA_DICTIONARY.md` §6).

**Adendos do freeze sem git.** `scripts/fse_replay_addendum_v2.py` precisa de `git show` e não roda
no bundle. Para conferir que cada adendo só altera o que declara (D-32, D-34), compare os JSONs:

```python
# python freeze_diff.py <B>\manifest\FSE0_FREEZE.json <B>\manifest\FSE2_REPLAY_ADDENDUM.json <B>\manifest\FSE2_REPLAY_ADDENDUM_V2.json
import json, sys
def flat(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from flat(v, f"{p}/{k}")
    else:
        yield p, json.dumps(o, sort_keys=True)
docs = [dict(flat(json.load(open(f, encoding="utf-8")))) for f in sys.argv[1:]]
for a, b, label in ((docs[0], docs[1], "FREEZE -> V1"), (docs[1], docs[2], "V1 -> V2")):
    print(label, sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)))
```

---

## 9. Replay dos commits a partir do cache (sem chamadas)

O cache endereçado por conteúdo (`raw/fse2/cache/`) contém os registros, os corpos exatos dos
requests e as respostas de todas as chamadas pagas. `workflow.commit_primary` consulta o cache
**antes** de autorizar, reservar ou enviar: quando há registro `RESPONDED`, a resposta é servida
do cache e o transporte nunca é chamado. Por isso os commits podem ser recomputados offline.

**(verificado em `A2-R1` L010 a partir do repositório e em `D1-R1` L037 com o snippet abaixo,
num layout idêntico ao do bundle; a Auditoria E repetiu `D1-R1` L037 a partir do bundle, com
escores idênticos nos sete modelos.)** O commit recomputado coincide com o
original em todos os campos, inclusive todos os escores dos sete modelos, `request_key` e `usage`,
**exceto** campos de medida da execução: `predictions.P_FULL.latency_ms`,
`predictions.P_FULL.usage.wall_ms`, `predictions.P_FULL.usage.phases_ms` (tempos locais) e
`paid_requests.*.transport_observation` (`null` no replay). Logo, o `sha256` do envelope difere e o
replay não substitui os commits originais; ele confirma que os escores derivam dos requests e
respostas registrados.

Pontos de atenção:

- **A taxonomia compartilhada está no bundle**, em
  `$B\code\data\taxonomy\c064-shared-es-en-v2.1\` (inclui `shared_taxonomy.json`). A montagem dos
  requests usa o glossário de `data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json`
  (`src/buildarticle/longitudinal/adapters/jev_adapter.py:97-98`, chamado por
  `src/buildarticle/fse/replay/workflow.py:239`), conferido pelo SHA-256
  `0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081` (após normalizar CRLF → LF;
  `TAXONOMY_SHA256` em `jev_adapter.py:100`). Nenhuma cópia a partir do repositório é necessária.
- **A CLI `fse_replay_run.py commit` exige credenciais** nas variáveis de ambiente mesmo quando
  todas as respostas estão no cache (`src/buildarticle/fse/replay/runner.py:1400-1405`). Não use
  credenciais falsas: um cache miss viraria um envio real. Use o snippet abaixo, cujo transporte
  recusa qualquer envio.
- O replay **regrava** os registros do cache (validação) e cria um ledger: use uma cópia do cache e
  um ledger novo em `$W`. Um ledger novo com a mesma política e a mesma autorização reproduz
  exatamente a configuração congelada (`ledger_config_sha256` do adendo).
- Âncoras cuja resposta em cache foi rejeitada pelo validador (`validation.verdict = REJECTED`)
  reproduzem a mesma rejeição.

```powershell
& $PY replay_from_cache.py $B $W $B\code A2-R1 10
```

```python
# python replay_from_cache.py <B> <W> <B>\code A2-R1 10
import json, shutil, sys
from pathlib import Path
B, W, CODE, tid, k = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], int(sys.argv[5])
sys.path.insert(0, str(CODE / "src"))  # <B>\code (inclui data\taxonomy\...)
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.ledger.authorization import load_authorization
from buildarticle.fse.ledger.ledger import FseBudgetLedger, load_budget_policy
from buildarticle.fse.replay.workflow import commit_primary

class NoNetwork:
    def post(self, url, body, headers):
        raise RuntimeError("cache miss: offline replay refuses to send")

cache = W / "replay" / "cache"
if not cache.exists():
    shutil.copytree(B / "raw" / "fse2" / "cache", cache)
auth = load_authorization(B / "code" / "configs" / "fse" / "budget_authorization_100day_v1.json")
ledger = FseBudgetLedger(W / "replay" / "scratch_ledger.sqlite3",
                         policy=load_budget_policy(B / "code" / "configs" / "fse" / "budget_policy_v1.json"),
                         authorization=auth, run_id="offline-replay")
handoff = json.loads((B / "raw" / "fse1" / "HANDOFF_FSE1.json").read_text("utf-8"))
dest = W / "replay" / "predictions" / tid / f"L{k:03d}.json"
commit_primary(TrajectoryLayout(B / "raw" / "fse1" / "trajectories", tid), lesson_index=k,
               freeze_manifest=B / "manifest" / "FSE2_REPLAY_ADDENDUM_V2.json",
               freeze_sha256="247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90",
               seal_sha256=handoff["trajectories"][tid]["seal_file_sha256"],
               destination=dest, cache_path=cache, authorization=auth, ledger=ledger,
               transport=NoNetwork())
orig = json.loads((B / "raw" / "fse2" / "predictions" / tid / f"L{k:03d}.json").read_text("utf-8"))["body"]
mine = json.loads(dest.read_text("utf-8"))["body"]
for m in orig["predictions"]:
    a, b = orig["predictions"][m], mine["predictions"][m]
    same = (a["risk_by_subject"] == b["risk_by_subject"]) if m == "P_FULL" else (a == b)
    print(m, "scores identical:", same)
```

`commit_primary` também confere os hashes congelados de todo o código de replay pago e de
`configs/fse/providers_v1.json` sob `$B\code`, o vínculo da autorização e os limites de cobrança do
adendo antes de qualquer consulta ao cache.

---

## 10. Testes

```powershell
Push-Location $B\code
& $PY -m pytest tests/fse -q -p no:cacheprovider --continue-on-collection-errors
Pop-Location
```

`-p no:cacheprovider` evita escrever `.pytest_cache` e `PYTHONDONTWRITEBYTECODE` (§0) evita
`__pycache__` dentro do bundle; para não tocar em `$B` de forma alguma, rode sobre uma cópia
(`Copy-Item -Recurse $B\code $W\code_pytest`, com `$env:PYTHONPATH = "$W\code_pytest\src"`). Os
testes do FSE usam dados sintéticos em diretórios temporários; a taxonomia compartilhada e o
banco STAPLE estão no bundle, mas **três recursos usados por testes ficaram fora**.

Resultado esperado (Auditoria E §4e, sobre cópia de `code/`, 790 testes coletados):
**744 passed, 3 skipped, 43 failed, 0 errors**. As 43 falhas vêm todas de recursos ausentes:

| Recurso ausente | Testes afetados | Falhas |
|---|---|---:|
| `scripts/lp2_analysis.py` (`tests/fse/test_s1_stats.py:33`) | casos de `test_s1_stats.py` (verificação cruzada com o C4 congelado do LP2) | 40 |
| Trajetórias LP1 `runs/longitudinal-pilot-v1/trajectories/lp1-A-r1/` (`tests/fse/test_s3_benchmark.py:20`) | 2 testes de `test_s3_benchmark.py` | 2 |
| `docs/fse/execution_reports/FSE0_3_public_preflight.md` resolvido relativo a `code/` | 1 teste de `test_b2_context.py`; no bundle o arquivo está em `docs/execution_reports/` (realocação de `docs/fse/` para `docs/`) | 1 |

Qualquer falha fora dessa lista indica divergência. Para a suíte completa (no repositório, 789
passed + 1 skipped segundo a Auditoria C), use um checkout no commit registrado em
`code/GIT_PROVENANCE.json` (`head`), com esses recursos presentes.

---

## 11. O que não pode ser reproduzido offline, e por quê

| Etapa | Motivo | O que o bundle oferece |
|---|---|---|
| Renderização das respostas pelo Haiku (FSE-1) | Subagente Claude Code por assinatura, não determinístico; identidade do modelo autodeclarada (`resolved_model_identity = UNKNOWN_UNTIL_REPORTED_BY_HARNESS`); reexecutar produziria outros textos e, portanto, outros outcomes observados | Requests cegos e respostas exatas (`requests/`, `responses/`), hashes de resposta, registros de lição, estados privados e selos: toda a cadeia a jusante é verificável |
| Geração de specs e agendas do zero | O banco STAPLE elegível (`code/runs/longitudinal-pilot-v1/bank/`) e o código estão no bundle, mas este procedimento não é documentado nem foi verificado neste guia. A recorreção das respostas e a checagem FSE-1 completa **são** reproduzíveis (§7) | `spec.json` congelados e vinculados ao freeze |
| Chamadas pagas a Jev e DeepSeek | Exigem credenciais e geram custo; os provedores não são determinísticos e podem mudar de versão; nenhuma credencial está incluída | Corpos exatos dos requests e das respostas no cache; replay de `commit_primary` a partir do cache (§9) |
| Latências, `transport_observation`, tempos do P, horários `*_utc` | Medidas de relógio de parede da execução | Valores registrados nos commits, índices e logs |
| Faturamento real dos provedores | Os provedores não emitem custo por request (Jev) ou só reportam o custo na resposta (DeepSeek) | Custos reportados, estimativas tarifárias e reservas, rotulados por natureza (`DATA_DICTIONARY.md` §6) |
| Adendo V2 a partir do V1 | `fse_replay_addendum_v2.py` lê blobs com `git show` | Comparação JSON offline (§8) |

---

## 12. Caminhos fixos e dependências externas no código (arquivo:linha)

| Local | Problema | Contorno |
|---|---|---|
| `src/buildarticle/fse/replay/runner.py:1313-1314` | Padrões de `--handoff`/`--out` em `D:\BuildArticle_FSE\…` | Passe `--handoff`, `--run-dir` e `--out` |
| `src/buildarticle/fse/replay/runner.py:1342-1349` | Sem `--run-dir`, usa `run_directory` absoluto do `HANDOFF_FSE1.json` | Passe `--run-dir` |
| `src/buildarticle/fse/replay/runner.py:1400-1405` | `commit` exige credenciais mesmo com cache completo | Replay programático (§9) |
| `src/buildarticle/longitudinal/adapters/jev_adapter.py:97-98` | Taxonomia em `<code>/data/taxonomy/...` | Incluída no bundle (`code/data/taxonomy/c064-shared-es-en-v2.1/`); nenhum contorno necessário |
| `src/buildarticle/fse/agenda.py:48` | Banco STAPLE em `<code>/runs/longitudinal-pilot-v1/bank` | Incluído no bundle (`code/runs/longitudinal-pilot-v1/bank/`); nenhum contorno necessário |
| `scripts/fse1_independent_check.py:39` | Padrão de `--run-root` em `D:\…` | Passe `--run-root` |
| `scripts/fse1_independent_check.py:119-145` | Espera layout de handoff, não o do bundle | Raiz de trabalho com cópias (§7) |
| `scripts/fse1_independent_check.py:121` | Sem `--out`, sobrescreve o relatório dentro da raiz | Passe `--out` |
| `scripts/fse1_independent_check.py:217-219` | Sem `--bank-dir`, banco STAPLE lido de `spec.json` → `bank_dir` (caminho absoluto da máquina de execução) | Passe `--bank-dir $B\code\runs\longitudinal-pilot-v1\bank` (§7) |
| `scripts/fse_handoff_status.py:217-221` | Grava `HANDOFF_FSE1.json` dois níveis acima de `--run-dir` | Não rodar sobre `$B` |
| `scripts/fse_replay_loop.ps1:4-5`, `scripts/fse_replay_retry_rejected.ps1:8-9` | `Set-Location` no repositório e `$root` em `D:\…`; disparam replay pago | Procedimentos operacionais documentados (D-37/D-38); não usar na reprodução |
| `scripts/fse_route_smoke.py:25`, `scripts/fse_window10_smoke.py:25` | Saída fixa em `D:\…\manifest\route_smoke`; fazem chamadas pagas | Não usar na reprodução |
| `scripts/fse_final_bundle.py:42-44` | Fontes do `build` em `D:\BuildArticle_FSE` e no repositório | Só afeta `build`; `verify` não depende de caminhos |
| `tests/fse/test_s3_benchmark.py:20`, `tests/fse/test_s1_stats.py:33`, `tests/fse/test_b2_context.py` | Recursos fora do bundle (trajetórias LP1, `scripts/lp2_analysis.py`, `docs/fse/execution_reports/` relocado) | Ver §10 |

Caminhos absolutos também aparecem **dentro dos dados** como proveniência (`spec.json` →
`bank_dir`; requests do simulador → `response_path`; `HANDOFF_FSE1.json`; `FSE0_FREEZE.json` →
`run_dir`; `commit_index.jsonl` → `destination`; `evaluation_index.jsonl` → `path`;
`cache_rejected/pass<N>/manifest.json` → `retry_ledger`). Nenhuma ferramenta deste guia os usa
quando os caminhos são passados por CLI; o `bank_dir` do §7 é substituído por `--bank-dir`.
