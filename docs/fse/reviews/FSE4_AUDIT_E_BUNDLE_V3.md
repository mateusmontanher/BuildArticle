# FSE-4 — Auditoria E (reauditoria V3): completude do bundle final

- **Objeto:** `D:\BuildArticle_FSE\fse-100d-r2-v1-final-v3\FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`, com o `.sha256` e o `BUNDLE_BUILD_REPORT.json` ao lado.
- **Foco:** R6 e as notas da V2. As auditorias anteriores são `…-final\FSE4_AUDIT_E_BUNDLE.md` (V1, INCOMPLETE) e `…-final-v2\FSE4_AUDIT_E_BUNDLE_V2.md` (V2, INCOMPLETE por R6).
- **Regras seguidas:**
  - Descompactação num diretório novo, `D:\BuildArticle_FSE\audit_e3_unpacked\bundle\`, com `python -m zipfile -e` (método do guia §2).
  - Código executado só a partir de `<unpacked>\code`, com `PYTHONPATH=<unpacked>\code\src` e `PYTHONDONTWRITEBYTECODE=1`.
  - Nenhum import do repositório, nenhuma rede e nenhum valor secreto impresso.
- **Data:** 2026-12-01. Auditor: subagente Claude (Audit Agent E). Auditoria interna, não é revisão por pares externa.

## Veredito: **COMPLETE_WITH_NOTES**

Não resta correção obrigatória. A R6 está resolvida: o guia §7, executado literalmente a partir do bundle, dá `overall = PASS_WITH_NOTES` com 0 anomalias. O V3 só alterou os arquivos pretendidos; nenhum dado bruto, processado ou de código experimental mudou. Ficam notas opcionais, na seção 5.

## 1. Integridade

| Verificação | Resultado |
|---|---|
| SHA-256 do ZIP | `4b6475df8b6af19d2f10875867773d3d6d129121ff5da06eedc9243513b193a1` = sidecar = `BUNDLE_BUILD_REPORT.json` (`verified: true`, `secret_scan: PASS`) |
| Membros | 7.673; 0 duplicados; 0 caminhos inseguros |
| `SHA256SUMS.txt` | 7.672 entradas; bijeção com os membros; 0 divergências |
| `ARTIFACT_INDEX.json` | 7.673 entradas; bijeção exata; 0 divergências de hash com `SHA256SUMS.txt` |
| `python -I -B code\scripts\fse_final_bundle.py verify <zip>` | `VERIFIED …: 7673 members`, exit 0 |
| Árvore descompactada depois de todas as execuções | 7.672/7.672; 0 extras; nenhum `__pycache__` |
| Credenciais (7.776 entradas, inclusive ZIPs aninhados) | Os mesmos 6 falsos positivos da V2: a chamada `token = …(request)` e o enum `training_authorization = NOT_…`. Nenhuma chave, token ou PEM. **PASS** |

## 2. Diferença V2 → V3 (comparação dos dois `SHA256SUMS.txt`)

- **Adicionado (1):** `audits/FSE4_AUDIT_E_BUNDLE_V2.md`.
- **Removido:** nenhum.
- **Alterados (6):**
  - `ARTIFACT_INDEX.json` e `code/GIT_PROVENANCE.json`, que são derivados do build.
  - `FINAL_SCIENTIFIC_REPORT.md` (§7 e §11).
  - `REPRODUCTION_GUIDE.md` (§7).
  - `code/scripts/fse1_independent_check.py`.
  - `code/scripts/fse_final_bundle.py` (só o texto da nota do lock: o diff tem 2 linhas).

**Nenhum** arquivo em `raw/`, `processed/`, `manifest/`, `historical/`, `docs/`, `code/src`, `code/configs`, `code/runs` ou `code/tests` mudou. São exatamente as mudanças pretendidas.

O diff de `fse1_independent_check.py` (V2 → V3) é mínimo:

- uma nova opção `--skip-mtime`;
- uma nota na checagem 5;
- as duas asserções de *mtime* (`mtime_order` e `mtime_request_response_commit`) passam a ser contadas como `*_NOT_ASSESSABLE` quando a flag está ativa.

Sem a flag, o comportamento não muda. Nenhuma outra asserção foi alterada.

## 3. R6: guia §7, executado literalmente

Raiz `$S` montada só com `fse1\`, `manifest\FSE0_FREEZE.json/.sha256` e `HANDOFF_FSE1.json`, como no guia.

```
python $B\code\scripts\fse1_independent_check.py --run-root $S --bank-dir $B\code\runs\longitudinal-pilot-v1\bank --skip-mtime --out $W\FSE1_INDEPENDENT_CHECK.rerun.json
→ exit 0; overall=PASS_WITH_NOTES
  1 PASS 0/99 · 2 PASS 0/7196 · 3 PASS 0/12482 · 4 PASS_WITH_NOTES 0/35046 · 5 PASS_WITH_NOTES 0/4142
  6 PASS_WITH_NOTES 0/26144 · 7 PASS 0/4933 · 8 PASS 0/208 · 9 PASS (594 lições, 4.752 outcomes, 127 divergências, 1.013/886 erros)
```

Comparação com `raw/fse1/reports/FSE1_INDEPENDENT_CHECK.json` (original do handoff):

- **Status e anomalias:** iguais em todas as checagens, exceto a 8 (selo), que passa de `PASS_WITH_NOTES` para `PASS`. Essa diferença é a esperada e está documentada: `FSE1_REPORT.md` agora existe.
- **Checagem 5:** `mtime_order` (586) e `mtime_request_response_commit` (594) foram substituídas por `mtime_order_NOT_ASSESSABLE` (586) e `mtime_request_response_commit_NOT_ASSESSABLE` (594). Ganhou a nota "ordering verified by ledger sequence".
- **Asserções que continuam avaliadas na checagem 5:** `state_exists`, `state_hash`, `chain_prev` e `chain_value` (594 cada) e `ledger_order` (586).
- **Guia §7:** explica corretamente por que `--skip-mtime` é obrigatório no bundle, cita a R6 e avisa que, sem a flag, aparecem cerca de 1.180 anomalias falsas. Isso coincide com o FAIL que observei na V2 (exatamente 1.180 = 586 + 594).

## 4. Verificação por amostragem de §4 e da reprodução *clean-room*

Os dados e o código de análise não mudaram desde a V2, mas reexecutei mesmo assim:

- **FSE-3 a partir do bundle** (`--predictions-source commits`, `svg`, benchmark): 47/48 saídas idênticas byte a byte. `results.json` difere só em `git_head` e nos 5 `input_roots`. O snippet literal do guia §4 imprime `identical (except input_roots, git_head, python): True` (exit 0).
- **`fse_independent_reproduce.py compute`:** `digest_ok=594`, `digest_fail=0`. O `compare` contra `processed/fse3/results.json` dá **2.927/2.927**, `mismatch=0`.

## 5. Notas da V2: situação

| Nota V2 | Estado V3 |
|---|---|
| R6 (*mtime*) | **Resolvida** (seção 3) |
| O-A (O6) nota do lock | **Feita.** A nota de `BUNDLE_BUILD_REPORT.json` e do `ARTIFACT_INDEX.json` agora diz: "present (excluded) … after the final run (594/594 commits) it is a stale lock file" |
| O-F (O11) origem dos custos | **Feita e conferida.** O relatório §7 agora diz que os 13 reenvios foram todos DeepSeek, que os 11 HTTP 429 não reportam custo e que a diferença de tokens do Jev é o smoke de 10 dias. Conferi no cache do smoke: a chamada Jev `6125aafc…` tem `input_tokens = 14284`, igual a 7.664.949 − 7.650.665. |
| O-G referência da Auditoria E | **Parcial.** A linha 133 do relatório agora aponta para `FSE4_AUDIT_E_BUNDLE_V3.md` e registra o histórico V1 e V2, e `audits/` traz a V1 e a V2 rotuladas por esse histórico. A linha 14 ainda remete a "(ver §10)"; o correto é §11. |
| O-B `verify` sem varredura de texto nem de ZIP aninhado | Não feita (opcional). A minha varredura aninhada deu PASS. |
| O-C (O10) recursos de teste fora de `exclusions` | Não feita (opcional). README §4 e guia §10 já documentam. |
| O-D registro da decisão de incluir o banco STAPLE | Não feita (opcional). README §5 condiciona a redistribuição à autorização do pesquisador. |
| O-E arquivos restritos listados em `slam_p/local_evidence_sha256.json` | Não feita (opcional) |

## 6. Melhorias opcionais restantes

1. Corrigir "(ver §10)" para "(ver §11)" na linha 14 do `FINAL_SCIENTIFIC_REPORT.md`.
2. Na saída de `fse1_independent_check.py`, mostrar separadamente as asserções avaliadas e as `NOT_ASSESSABLE`. Hoje a linha "5 causal chain … assertions=4142" inclui as 1.180 `NOT_ASSESSABLE`; foram avaliadas de fato 2.962.
3. O-B, O-C, O-D e O-E, como na seção 5.

## 7. Capacidades do pesquisador externo

| Capacidade | V3 |
|---|---|
| (a) inspecionar a metodologia | Sim |
| (b) recomputar métricas | Sim |
| (c) verificar conclusões | **Sim**. A checagem FSE-1 roda literalmente a partir do bundle e dá PASS_WITH_NOTES. A ordem temporal fica verificada pelo ledger encadeado; a ordem por *mtime* está declarada como não avaliável. |
| (d) reproduzir figuras | Sim |
| (e) explorar novas análises | Sim |
| (f) identificar falhas | Sim |
| (g) escrever o artigo | Sim |

## 8. Saídas do auditor

- `D:\BuildArticle_FSE\audit_e3_unpacked\FSE1_INDEPENDENT_CHECK.rerun.json` e `fse1_check_stdout.txt`
- `D:\BuildArticle_FSE\audit_e3_unpacked\fse3_commits\` e `fse3_stdout.txt`
- `D:\BuildArticle_FSE\audit_e3_unpacked\independent\reproduction.json`
- Scripts de verificação em `C:\Users\leand\AppData\Local\Temp\claude\143cdfa121a75b16\47298c27-3ec9-4dac-8558-7e52a017a32d\scratchpad\`: `integrity.py`, `zipdiff.py`, `secrets_nested.py`, `cmp_fse1.py`, `cmp_fse3.py`, `compare_results_v2.py`, `tree_verify.py` e `smoke_tokens.py`.
