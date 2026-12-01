# FSE `fse-100d-r2-v1` — Bundle final de auditoria científica

Este arquivo é a porta de entrada do `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`
(formato `fse-final-audit-bundle-v1`). Ele descreve o experimento, a organização do bundle, a
verificação de integridade e a política de exclusões e de licença. **Nenhum resultado de desempenho
de modelo é apresentado aqui.** Os resultados ficam em `FINAL_SCIENTIFIC_REPORT.md` e em
`processed/fse3/`.

| Item | Valor |
|---|---|
| Estado técnico | **COMPLETE** — FSE-0..FSE-4 concluídos; 594/594 lições, 594/594 âncoras de replay com 7 modelos |
| Estado de integridade | **PASS** (auditorias A/B/C PASS; D SOUND_WITH_CAVEATS; limitações de processo em D-40) |
| SHA-256 do ZIP | ver arquivo irmão `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256` e `BUNDLE_BUILD_REPORT.json` (um ZIP não pode conter o próprio hash) |
| Run | `fse-100d-r2-v1` |
| Freeze prospectivo | `fse-100d-r2-v1-freeze-20261201`, SHA-256 `051ac023d0a8f4bd796ec281567cf1ff682571433d01eb331bec337ba766ff02`, commit `5a10f97b2886ca817d9452ce26e6e26c28aeb35b` |
| Adendo de replay vigente | `FSE2_REPLAY_ADDENDUM_V2.json`, SHA-256 `247fba69cfc3a62b3a56a8f6a3e56b50488153cb56fb465890e1ce1fa2ff0a90` (D-34; substitui o V1 `b7385372…`, D-32) |

> Um ZIP não pode conter o próprio hash. O valor autoritativo do SHA-256 do ZIP é o do sidecar
> `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256`, distribuído **ao lado** do ZIP. Quando
> o campo acima e o sidecar divergirem, vale o sidecar.

Documentos irmãos na raiz do bundle:

- `DATA_DICTIONARY.md`: dicionário campo a campo de todos os arquivos.
- `REPRODUCTION_GUIDE.md`: recomputação offline, passo a passo, sem chamadas pagas.
- `FINAL_SCIENTIFIC_REPORT.md`: relatório científico final (resultados e conclusões).
- `LICENSE_NOTICE.md`: licença e uso permitido.
- `ARTIFACT_INDEX.json`: índice legível por máquina de todos os membros (categoria, finalidade,
  tamanho, SHA-256, origem, relações) e de todas as exclusões.
- `SHA256SUMS.txt`: SHA-256 de todos os membros, exceto ele próprio.

---

## 1. O experimento

O FSE (*final scientific experiment*) compara preditores do **risco de erro do próximo exercício
por subject gramatical** ao longo de trajetórias longitudinais simuladas de aprendizes de
português (L1 inglês). O desenho reduzido foi fechado pelo pesquisador em D-25 e congelado no
freeze acima, antes de qualquer geração.

### 1.1 Desenho

| Fator | Níveis | Observação |
|---|---|---|
| Perfil do aprendiz | `A`, `D` | Perfil `E` excluído (D-25); evidência negativa de `E` preservada em `docs/`. |
| Calendário | diário (`daily`), irregular (`irregular`) | Célula = perfil × calendário: `A1` = A diário, `A2` = A irregular, `D1` = D diário, `D2` = D irregular. |
| Réplicas | `R1`, `R2` | 2 réplicas por célula (D-25). Agenda de exercícios e calendário irregular são compartilhados dentro de cada réplica entre os perfis (pareamento, D-02/D-03). |
| Horizonte | 100 dias transcorridos (`elapsed_day` 1–100) | Marcos 50 e 100 (D-25). |

Trajetórias: `A1-R1`, `A1-R2`, `A2-R1`, `A2-R2`, `D1-R1`, `D1-R2`, `D2-R1`, `D2-R2` (8).
Trajetórias diárias têm 100 lições (uma por dia). As irregulares têm 45 (`R1`) e 52 (`R2`) lições
no mesmo horizonte de 100 dias, porque os intervalos entre lições seguem a lei de lacunas
congelada (D-03). Total: **594 lições**. Cada lição tem 4 subjects-alvo × 2 exercícios =
**8 outcomes**, totalizando **4.752 outcomes**. O conjunto elegível tem 21 subjects. Os exercícios
vêm de um banco STAPLE (inglês → português) congelado por fingerprint, incluído no bundle em
`code/runs/longitudinal-pilot-v1/bank/`.

### 1.2 Geração das trajetórias (FSE-1)

- O estado latente do aprendiz (maestria por subject, meia-vida de esquecimento, piso) é
  simulado por código determinístico congelado (`fse-engine-v1`, atribuição `target-only-v2`).
  O outcome **pretendido** de cada exercício é sorteado desse estado com semente própria.
- **Haiku é usado somente como simulador.** O subagente Claude Code `lp-student-simulator`
  (`model: haiku`, assinatura Claude Code, sem API Anthropic; D-01, D-29, D-31) recebe um request
  cego por lição e escreve as respostas em português do aprendiz, orientado pelo outcome
  pretendido (`steering_mode = INTENDED_OUTCOME`). Haiku nunca é competidor.
- O outcome **observado** é dado pelo corretor STAPLE congelado (`lp-correction-v1`) aplicado ao
  texto renderizado. O estado latente é atualizado com o outcome observado. `divergence = true`
  marca exposições em que observado ≠ pretendido.
- Cada trajetória é selada (`seal.json`) e a selagem é registrada em `HANDOFF_FSE1.json`.

### 1.3 Competidores e baselines (FSE-2)

Sete modelos predizem, antes de cada lição (todas as lições são âncoras), um escore por subject
elegível. **Em todos os modelos, escore maior = maior risco de erro.**

| Chave | Modelo | Natureza do escore |
|---|---|---|
| `P_FULL` | Modelo P congelado (checkpoint `runs/p-m2m3-final-v1/model.json`, `model_id` `p-global-v1/m10-h1-c0.1`, SHA-256 `9ed355c3…cd19`), local | Probabilidade de erro |
| `JEV_V2_1` | TypeSafe Jev `jev-1.14.0` (`POST /v1/systemone`), pago | **Ordinal** (resposta `noul` em [0, 1]); nunca tratado como probabilidade |
| `DEEPSEEK_PROB` | DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1017`) via OpenRouter, endpoint `deepinfra/fp8`, ZDR, `data_collection: deny`, temperatura 0, `seed` 1, raciocínio desligado; pago | Probabilidade de erro |
| `B0` | Baseline nulo | Constante 0,0 (empate total proposital); não é probabilidade |
| `B1` | Prevalência de Laplace `(erros+1)/(n+2)` sobre a janela, comum a todos os subjects | Probabilidade de erro |
| `B2` | Frequência por subject encolhida para a prevalência (força 5) | Probabilidade de erro |
| `B3` | Frequência encolhida para o prior congelado do P (força 10) | Probabilidade de erro |

- **Janela causal comum de 10 dias** (D-14/D-17/D-27; `replay_contract.primary_window =
  {"kind": "days", "value": 10}`): para a lição no dia D, todos os sete modelos recebem exatamente
  as lições anteriores com `elapsed_day` em [D − 10, D − 1]. Mesma janela, mesmo payload público.
  Jev e DeepSeek recebem o histórico serializado `fse-history-calendar-v2-legend`, com legenda
  explícita do outcome (D-15).
- **Commit antes da avaliação**: as predições dos sete modelos de uma âncora são gravadas num
  commit imutável com checksum (`PRIMARY_COMPLETE`) antes de qualquer leitura do outcome; a
  avaliação só ocorre depois, contra o digest retido no índice de commits.
- Chamadas pagas passam por um cache endereçado por conteúdo e por um ledger SQLite com reserva
  atômica antes do envio, teto global de US$ 4 e US$ 2 por rota (D-26). Reservas por chamada do
  adendo V1/V2: Jev US$ 0,002688; DeepSeek US$ 0,22 (D-32). Incidentes de replay e suas
  correções procedimentais: D-35 (reuso do smoke na lição 1), D-36 (custos com mais de 9 casas),
  D-37 (HTTP 429 do provedor), D-38 (protocolo de reenvio com ledgers isolados), D-39 (respostas com cobertura incompleta, reenvio na passagem 3) e D-40 (registro pós-auditoria).
- **Ablação de quantidade de histórico retirada** prospectivamente (D-33): não há braço de
  ablação no FSE; RQ3 fica sem evidência FSE prospectiva.

### 1.4 Análise (FSE-3) e auditorias (FSE-4)

A análise FSE-3 é offline e determinística (`scripts/fse_analysis.py`). O desfecho primário
pré-declarado é a concordância de ranking par a par com tratamento de empates, macro (peso igual
das quatro células, média das réplicas dentro da célula), no marco de 100 dias transcorridos, na
interseção comum de âncoras válidas para todos os modelos; os contrastes primários são P−B2,
P−DeepSeek e P−Jev, com intervalos bootstrap por blocos de réplica **apenas descritivos** (duas
réplicas; nenhum p-valor ou significância). Métricas probabilísticas (log loss, Brier,
calibração) só para `P_FULL`, `B1`, `B2`, `B3` e `DEEPSEEK_PROB`. As auditorias independentes
ficam em `audits/`.

---

## 2. Mapa do bundle

| Prefixo | Conteúdo | Origem |
|---|---|---|
| *(raiz)* | `README.md`, `DATA_DICTIONARY.md`, `REPRODUCTION_GUIDE.md`, `FINAL_SCIENTIFIC_REPORT.md`, `LICENSE_NOTICE.md`, `ARTIFACT_INDEX.json`, `SHA256SUMS.txt` | `docs/fse/final/` do repositório; índice e somas gerados no build |
| `raw/fse1/trajectories/generation/<TID>/` | `spec.json`, `seal.json`, `attempts.jsonl`, `lessons/dNNN.json`, `requests/dNNN_request.json`, `responses/dNNN_response.json` | Handoff `fse1/trajectories/generation/` |
| `raw/fse1/trajectories/generation/manifest.json` | Manifesto de geração (prompt, versão do engine, subagente) | Idem |
| `raw/fse1/trajectories/private/<TID>/` | `state_dNNN.json`: estado latente privado do simulador (verdade de base; nunca exposto a preditores) | Handoff `fse1/trajectories/private/` |
| `raw/fse1/HANDOFF_FSE1.json` | Checkpoint de transferência FSE-1 → FSE-2 (selos retidos) | Handoff (raiz) |
| `raw/fse1/reports/` | `FSE1_REPORT.md`, `FSE1_INDEPENDENT_CHECK.json`, `orchestrator_rounds.log` | Handoff `fse1/reports/` |
| `raw/fse1/FSE1_SHA256SUMS.txt` | SHA-256 do handoff FSE-1 calculados na transferência (âncora independente da época) | Handoff (raiz) |
| `raw/fse2/predictions/` | `<TID>/LNNN.json` (commits de predição) e `commit_index.jsonl` | Handoff `fse2/predictions/` |
| `raw/fse2/evaluations/` | `<TID>/LNNN.json` (avaliações) e `evaluation_index.jsonl` | Handoff `fse2/evaluations/` |
| `raw/fse2/tables/` | `predictions_long.{csv,jsonl}`, `paid_calls.{csv,jsonl}` | Handoff `fse2/tables/` |
| `raw/fse2/cache/` | `calls/<request_key>.json`, `requests/<sha256>.bin`, `replies/<sha256>.bin` (cache pago endereçado por conteúdo) | Handoff `fse2/cache/` |
| `raw/fse2/cache_rejected/pass<N>/` | Registros de chamadas rejeitadas pelo provedor, arquivados para reenvio (D-38) | Handoff `fse2/cache_rejected/` |
| `raw/fse2/logs/` | stdout/stderr e relatórios JSON dos lotes de commit, reenvio, avaliação e exportação | Handoff `fse2/logs/` |
| `raw/fse2/ledgers/` | Cópias byte a byte dos ledgers SQLite (`budget.sqlite3`, `pass1.sqlite3`, `pass2.sqlite3`, `pass3.sqlite3`) e, por ledger, `<nome>/schema.sql` e `<nome>/<tabela>.csv` | `manifest/route_smoke/budget.sqlite3` (realocado) e `fse2/retry_ledgers/` |
| `raw/fse2/ledger_totals_combined.json` | Totais combinados dos ledgers (principal + reenvios D-38), citados pela Auditoria C §2 | Handoff `fse2/` |
| `manifest/` | `FSE0_FREEZE.json` e `.sha256`, `FSE2_REPLAY_ADDENDUM*.json` e `.sha256`, manifestos inválidos/candidatos preservados, `route_smoke/` (relatórios e cache dos smokes pagos sintéticos) | Handoff `manifest/` (sem o ledger, realocado) |
| `processed/fse3/` | `results.json`, `tables/*.csv`, `figures/*` (figura + CSV dos pontos plotados ou `.note.txt`) | Handoff `fse3/` |
| `processed/fse3_independent/` | Saídas da reprodução *clean-room* original (`independent_metrics.json`, `compare.txt`, `compare.err`), citadas pela Auditoria A | Handoff `fse3_independent/` |
| `processed/fse3_smoke_partial_superseded/` | Execução smoke parcial do FSE-3, **superada**; incluída só como evidência de processo (D-40). Não é resultado | Handoff `fse3_smoke_partial/` |
| `audits/` | Revisões e auditorias independentes | `docs/fse/reviews/` |
| `docs/` | Documentação do projeto FSE (status, decisões, tarefas, errata, handoffs, relatórios de execução, snapshots do Notion) | `docs/fse/` (exceto `reviews/` e `final/`) |
| `code/` | Código-fonte (`src/buildarticle/fse`, `src/buildarticle/longitudinal`, dependências transitivas), `scripts/fse_*` e `scripts/fse1_independent_check.py`, `tests/fse`, `tests/longitudinal`, `configs/fse`, `configs/longitudinal`, definição do agente simulador, `pyproject.toml`, `uv.lock`, checkpoint P (`code/runs/p-m2m3-final-v1/model.json`), benchmark local (`code/runs/fse-v1/benchmark/`) e `GIT_PROVENANCE.json` | Repositório (arquivos rastreados pelo git, conteúdo da árvore de trabalho no build) |
| `code/runs/longitudinal-pilot-v1/bank/` | Banco STAPLE elegível congelado: `eligible_bank.jsonl`, `bank_fingerprint.json`, `inventory.json` (conteúdo derivado do STAPLE, CC BY-NC 4.0) | Repositório |
| `code/data/taxonomy/c064-shared-es-en-v2.1/` | Taxonomia compartilhada de subjects (`shared_taxonomy.json`, SHA-256 `0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081`, e arquivos irmãos) | Repositório |
| `historical/` | Documentos LP1/LP2 (`docs/longitudinal`), manifestos de freeze LP1/LP2, sidecars e `EXTERNAL_REFERENCES.json` (caminho, tamanho e SHA-256 de bundles e arrays históricos referenciados, não embutidos, inclusive os arrays SLAM grandes `predictions.npz` e `horizon_evidence*.npz`) | Repositório e `D:\BuildArticle_FSE` |
| `historical/slam_p/` | Evidência histórica do treino e validação do P no SLAM: `report_ptbr.md`, `consulting_report.md`, `primary.json`, `scientific.json`, `longitudinal.json`, `model_manifest.json`, `fits.json`, `configuration.json`, `selected_candidate.json`, `independent_qa.json`, `local_evidence_sha256.json`, `P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip` + `.sha256`, e os bundles de fechamento `m1_1_c2_FEATURE_ENGINEERING_CLOSURE_BUNDLE.zip` (C2) e `m2_v0_VALIDATION_PREPARATION_CLOSURE_BUNDLE.zip` (V0) | Repositório |
| `historical/sidecars/` | Sidecars de bundles anteriores. `PARTIAL_HISTORICAL__FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256` é o sidecar do bundle antigo PARTIAL/BLOCKED, renomeado para não se confundir com o sidecar deste bundle | Repositório e `D:\BuildArticle_FSE` |

Arquivos distribuídos **fora** do ZIP, no mesmo diretório:

- `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256`: `<sha256>  <nome do ZIP>`.
- `BUNDLE_BUILD_REPORT.json`: contagem e bytes por prefixo, SHA-256 do ZIP, resultado da varredura
  de credenciais, exclusões, fontes ausentes e notas do build.

O ZIP é determinístico: membros em ordem lexicográfica, data fixa 1980-01-01 00:00:00, atributos
fixos (0644), compressão DEFLATE nível 9. `ARTIFACT_INDEX.json` agrupa membros relacionados em
`relation_groups`: `trajectory/<TID>`, `lesson/<TID>/L<NNN>` (lição, request, resposta, estado
latente, commit de predição, avaliação e chamadas pagas citadas em `paid_requests`) e
`call/<raiz>/<request_key>` (registro + corpo do request + corpo da resposta).

---

## 3. Verificação de integridade

### 3.1 Verificador do projeto

Com Python ≥ 3.11 e o bundle não descompactado (somente biblioteca padrão):

```powershell
python code\scripts\fse_final_bundle.py verify FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip
```

Para extrair apenas o script antes de descompactar:

```powershell
python -c "import zipfile; zipfile.ZipFile('FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip').extract('code/scripts/fse_final_bundle.py', 'verifier')"
python verifier\code\scripts\fse_final_bundle.py verify FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip
```

`verify` confere: o sidecar `.sha256` contra o ZIP (aviso se ausente); nomes únicos e seguros;
presença de `README.md`, `DATA_DICTIONARY.md`, `REPRODUCTION_GUIDE.md`,
`FINAL_SCIENTIFIC_REPORT.md`, `LICENSE_NOTICE.md`, `ARTIFACT_INDEX.json` e `SHA256SUMS.txt`;
bijeção entre `SHA256SUMS.txt` e os membros (exceto ele próprio) e o hash de cada membro;
bijeção entre `ARTIFACT_INDEX.json` e os membros, com tamanho e hash; varredura de padrões de
credencial; documentos marcados como placeholder (aviso). Saída esperada:
`VERIFIED <zip>: <n> members`. Códigos de saída: 0 ok, 1 erro de integridade, 3 possível
credencial.

### 3.2 Verificação independente do `SHA256SUMS.txt`

PowerShell 5.1, sobre o ZIP descompactado em `$B`:

```powershell
$B = 'C:\fse'                                   # raiz do bundle descompactado
(Get-FileHash -Algorithm SHA256 .\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip).Hash.ToLower()
Get-Content .\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.sha256   # deve conter o mesmo valor
$listed = @{}; $bad = 0
Get-Content -LiteralPath "$B\SHA256SUMS.txt" | ForEach-Object {
  $hash, $rel = $_ -split '  ', 2
  $listed[$rel] = $true
  $file = Join-Path $B ($rel -replace '/', '\')
  if (-not (Test-Path -LiteralPath $file)) { $bad++; "MISSING  $rel"; return }
  if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLower() -ne $hash) { $bad++; "MISMATCH $rel" }
}
Get-ChildItem -LiteralPath $B -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($B.Length + 1) -replace '\\', '/'
  if ($rel -ne 'SHA256SUMS.txt' -and -not $listed.ContainsKey($rel)) { $bad++; "UNLISTED $rel" }
}
"listed=$($listed.Count) problems=$bad"
```

Python (biblioteca padrão), direto do ZIP, sem descompactar:

```python
import hashlib, sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
names = set(z.namelist())
sums = dict(reversed(l.split("  ", 1)) for l in z.read("SHA256SUMS.txt").decode("ascii").splitlines())
bad = [n for n, d in sums.items() if n not in names or hashlib.sha256(z.read(n)).hexdigest() != d]
unlisted = names - set(sums) - {"SHA256SUMS.txt"}
print(f"listed={len(sums)} bad={len(bad)} unlisted={len(unlisted)}")
sys.exit(1 if bad or unlisted else 0)
```

`ARTIFACT_INDEX.json` e `SHA256SUMS.txt` têm `size`/`sha256` nulos no índice, porque são
autorreferentes: o índice é coberto por `SHA256SUMS.txt`, e este pelo sidecar do ZIP.

### 3.3 Âncoras internas

Além das somas do bundle, os próprios dados carregam cadeias de hash verificáveis offline:
`spec_sha256`, `record_sha256`, `seal_sha256` e a cadeia de estados (FSE-1), `row_sha256` do
`attempts.jsonl`, o `sha256` dos envelopes de commit e de avaliação (FSE-2), `request_key` e o
endereçamento por conteúdo do cache, e a cadeia `prev_hash`/`row_hash` dos ledgers. As fórmulas
estão em `DATA_DICTIONARY.md` §0.3 e os procedimentos em `REPRODUCTION_GUIDE.md`.

---

## 4. Política de exclusões

Todo arquivo de origem que não entrou no bundle está listado com o motivo em
`ARTIFACT_INDEX.json` → `exclusions` (e em `BUNDLE_BUILD_REPORT.json`). Nada é descartado em
silêncio: o builder varre o diretório de handoff inteiro. Regras:

- **Credenciais e material sensível**: `.env` e `.env.*`, nomes contendo `secret` ou
  `credential`, `*.key`, `*.pem`, `*.p12`, `*.pfx`. O build é recusado se qualquer membro casar
  com um padrão de credencial (chaves OpenRouter/Anthropic/OpenAI, tokens Bearer, atribuições
  `api_key`/`authorization`, chaves privadas, AWS, Google); só o caminho e o nome do padrão são
  relatados, nunca o valor.
- **Transientes**: `.fse_replay_driver.lock` e outros `*.lock` (exceto `uv.lock`), journals
  SQLite (`-journal`, `-wal`, `-shm`), `__pycache__`, `.pytest_cache`, `.ruff_cache`,
  `*.pyc`/`*.pyo`, links simbólicos.
- **Superados, mas mantidos como evidência de processo**: `fse3_smoke_partial/` (execução smoke
  parcial do FSE-3) **não** é excluído; entra como `processed/fse3_smoke_partial_superseded/`
  (D-40) e não deve ser lido como resultado.
- **Fora do escopo declarado**: qualquer outro arquivo do handoff fora dos prefixos acima.
  `FSE1_SHA256SUMS.txt`, `fse2/ledger_totals_combined.json` e `fse3_independent/` não caem mais
  nessa regra: estão incluídos (ver §2).
- **Código não rastreado**: arquivos não versionados no git no momento do build são listados como
  excluídos, exceto o próprio builder e seu teste.
- **Grandes bundles e arrays históricos**: referenciados por caminho, tamanho e SHA-256 em
  `historical/EXTERNAL_REFERENCES.json`, não embutidos (por exemplo os arrays SLAM
  `predictions.npz` e `horizon_evidence*.npz`; os relatórios e bundles de fechamento SLAM menores
  estão em `historical/slam_p/`).
- **Realocação**: o ledger principal `manifest/route_smoke/budget.sqlite3` aparece em
  `raw/fse2/ledgers/budget.sqlite3` (registrado em `relocations`).

O banco STAPLE elegível congelado (`code/runs/longitudinal-pilot-v1/bank/`) e a taxonomia
compartilhada (`code/data/taxonomy/c064-shared-es-en-v2.1/`) **estão incluídos**; com eles, a
recorreção completa do FSE-1 (`REPRODUCTION_GUIDE.md` §7) e o replay a partir do cache (§9)
rodam só com o bundle. Recursos **não incluídos** que afetam a reprodução (ver
`REPRODUCTION_GUIDE.md` §10–§12): as execuções LP1/LP2 brutas (trajetórias LP1 usadas por
`tests/fse/test_s3_benchmark.py`), `scripts/lp2_analysis.py` (usado por
`tests/fse/test_s1_stats.py`) e credenciais de provedores.

---

## 5. Licença, redistribuição e dados de terceiros

- **Uso: pesquisa, não comercial.** Ver `LICENSE_NOTICE.md`, que traz as citações completas:
  STAPLE (Mayhew et al., 2020, WNGT) e SLAM (Settles et al., 2018, BEA).
- O bundle contém texto derivado do corpus **Duolingo STAPLE** (licença **CC BY-NC 4.0**) nos
  registros de lição (`all_tags`, identificadores de exercício), nos requests e respostas do
  simulador (enunciados em inglês, traduções de referência, respostas renderizadas em português),
  nos corpos de requests pagos (`raw/fse2/cache/requests/`, `manifest/route_smoke/cache/`) e,
  integralmente, no banco elegível redistribuído
  `code/runs/longitudinal-pilot-v1/bank/eligible_bank.jsonl` (conteúdo derivado do STAPLE,
  CC BY-NC 4.0).
- O bundle contém conteúdo derivado do **Duolingo SLAM** (CC BY-NC 4.0): a taxonomia
  compartilhada de subjects `code/data/taxonomy/c064-shared-es-en-v2.1/`, cujas definições
  aparecem também no glossário dos requests pagos (`subject_glossary`), foi construída sobre SLAM
  e STAPLE; a evidência histórica de treino e validação do P em `historical/slam_p/` também deriva
  do SLAM. Qualquer reutilização exige atribuição e finalidade não comercial.
- **Código:** o repositório não tem arquivo de licença de código aberto. O código em `code/` é
  distribuído para auditoria e reprodução deste experimento; outros usos exigem autorização do
  pesquisador.
- **BLK-1** (interpretação contratual da TypeSafe MCA 2.3(b) sobre o uso de saídas do Jev)
  permanece **não confirmada**. A autorização do pesquisador cobre uso de pesquisa; não é
  liberação jurídica e não autoriza treinamento, destilação ou redistribuição das saídas do Jev
  (`configs/fse/budget_authorization_100day_v1.json`, campo `blk_1_decision`). Saídas de DeepSeek
  (OpenRouter/DeepInfra) e do simulador Claude estão incluídas como observações experimentais,
  sujeitas aos termos de cada provedor.
- **A redistribuição deste bundle além da equipe de pesquisa, no todo ou em parte, exige
  autorização do pesquisador**, inclusive por conter o banco STAPLE derivado e a taxonomia. A
  retenção zero declarada para Jev e DeepSeek é uma confirmação do pesquisador, não verificação
  independente (D-26).
- **Nenhuma credencial está incluída.** Refazer chamadas pagas exige contas próprias; todas as
  métricas podem ser recomputadas offline a partir das predições comprometidas e do cache.
- Alguns arquivos de dados carregam caminhos absolutos da máquina de execução (por exemplo
  `bank_dir` em `spec.json`, `response_path` nos requests do simulador, `run_directory` em
  `HANDOFF_FSE1.json`, `destination`/`path` nos índices do FSE-2). São metadados de proveniência
  e não são usados pelas ferramentas de reprodução quando os caminhos são passados por CLI.

---

## 6. Por onde começar

1. Verifique a integridade (§3).
2. Leia `DATA_DICTIONARY.md` §0 (convenções: `y = 1` é INCORRECT; `elapsed_day` ≠
   `lesson_index`; escore maior = maior risco).
3. Siga `REPRODUCTION_GUIDE.md` para recomputar FSE-3, a reprodução *clean-room* e a avaliação.
4. Leia `docs/DECISION_LOG.md` (D-25 a D-40) para as decisões que moldaram o desenho e o replay;
   D-39 (respostas com cobertura incompleta, reenvio na passagem 3) e D-40 (registro pós-auditoria
   das limitações de processo) fecham a execução.
5. Leia `FINAL_SCIENTIFIC_REPORT.md` e `audits/` para resultados e revisões.
