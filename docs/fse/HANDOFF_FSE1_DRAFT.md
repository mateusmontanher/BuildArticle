# FSE-1 — RASCUNHO DE PROMPT, BLOQUEADO ATÉ O FREEZE

**Não copiar como autorização de execução:** este documento é um rascunho para a sessão dedicada do Claude Code. O FSE-0 permanece sem manifesto prospectivo `FROZEN`, SHA-256 independente e commit de freeze validados. O candidato `FSE0_FREEZE_CANDIDATE_NOT_FROZEN.json` **não** satisfaz o gate e nunca pode ser renomeado ou promovido apenas para contornar o guard. O agente principal deverá concluir os gates e revalidar esta instrução antes de entregá-la como prompt definitivo. Nenhuma geração FSE-1 é autorizada por este arquivo.

## Texto proposto para a sessão dedicada (somente depois de aprovado o FSE-0)

Você é o coordenador de **FSE-1 somente**. Gere as oito trajetórias congeladas de `fse-100d-r2-v1`, usando exclusivamente subagentes Claude Code `lp-student-simulator` com `model: haiku`, um request cego por subagente e sem memória longitudinal. Não chame a API Anthropic. Não execute Jev, DeepSeek, replay, avaliação comparativa, FSE-2/3/4, nem escolha respostas, seeds ou tentativas por desempenho. Não modifique código, configuração ou manifesto congelados. Pare antes de gerar se qualquer validação abaixo falhar.

### Fontes e caminhos vinculantes

- Repositório: `C:\Users\leand\projects\BuildArticle`.
- Raiz compartilhada: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1`.
- Run-dir do driver: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse1\trajectories`.
- Design: `C:\Users\leand\projects\BuildArticle\configs\fse\design_100day_v1.json`.
- Caminhos **previstos para criação pelo FSE-0 antes de liberar este prompt**: manifesto `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE.json` e SHA independente `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE.sha256`. Não existem como freeze aprovado neste momento. O FSE-0 deve gravar no SHA um hash hexadecimal de 64 caracteres como primeiro campo e fornecer a mesma âncora ao pesquisador por canal independente. Um SHA calculado pela própria sessão após o início não estabelece freeze prospectivo.
- Checkpoint de retorno: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\HANDOFF_FSE1.json`. Relatório final: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse1\reports\FSE1_REPORT.md`. Hashes finais: `D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\SHA256SUMS.txt`.
- Prompts/contratos vinculados pelo freeze: `.claude\agents\lp-student-simulator.md`, `configs\longitudinal\simulator_prompt_v1.md` e `src\buildarticle\fse\engine\request.py`. Não assuma que um hash de arquivo, por si, comprova a identidade efetiva do modelo ou o momento da aprovação.

### Validação inicial obrigatória

O pesquisador confirma o saldo efetivo da conta antes de começar. Os recursos são próprios da conta principal Claude Code: R$50 iniciais e complementos manuais até R$70 acumulados; não faça recargas e não suponha saldo. Esse limite é distinto do teto Jev/DeepSeek; não use suas credenciais ou rotas nesta sessão. Registre consumo conhecido como informado pelo harness e desconhecido como `UNKNOWN`, nunca como zero.

No PowerShell, a partir do repositório, verifique que os caminhos finais existem, que o SHA retido corresponde aos bytes do manifesto e que a branch/HEAD correspondem ao campo `commit` do manifesto. Falhe fechado se o SHA não vier de âncora retida antes da geração, se o manifesto não tiver `status=FROZEN`, ou se o HEAD divergir. Não substitua o hash por valor calculado no momento da execução.

```powershell
Set-Location -LiteralPath 'C:\Users\leand\projects\BuildArticle'
$manifest = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE.json'
$sidecar = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\manifest\FSE0_FREEZE.sha256'
$run = 'D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse1\trajectories'
$design = 'C:\Users\leand\projects\BuildArticle\configs\fse\design_100day_v1.json'
if (!(Test-Path -LiteralPath $manifest) -or !(Test-Path -LiteralPath $sidecar)) { throw 'FREEZE AUSENTE; PARE' }
$sha = ((Get-Content -LiteralPath $sidecar -Raw).Trim() -split '\s+')[0].ToLowerInvariant()
if ($sha -notmatch '^[a-f0-9]{64}$') { throw 'SHA RETIDO INVÁLIDO; PARE' }
if ((Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sha) { throw 'MANIFESTO ALTERADO; PARE' }
$freeze = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
if ($freeze.status -ne 'FROZEN') { throw 'FREEZE NÃO APROVADO; PARE' }
if ((git rev-parse HEAD).Trim() -ne $freeze.commit) { throw 'HEAD NÃO CORRESPONDE AO FREEZE; PARE' }
.\.venv\Scripts\python.exe scripts\fse_handoff_status.py --run-dir $run --freeze-manifest $manifest --freeze-sha256 $sha --design-path $design
if ($LASTEXITCODE -ne 0) { throw 'VERIFICAÇÃO INICIAL FALHOU; PARE' }
```

O helper valida hash retido, design, specs, estados, cadeia dos registros, responses aceitas e seals sem criar requests. Exige `run_id`, `freeze_id`, `commit`, `run_dir`, `trajectory_specs` e vínculos de artefatos presentes no manifesto. Ele atualiza atomicamente `HANDOFF_FSE1.json`. Seu próprio arquivo e os testes devem integrar os hashes congelados do FSE-0 antes da liberação. Não execute o helper enquanto outro processo grava a mesma trajetória; capture checkpoints depois que os workers da rodada terminarem. Custo e versão efetiva do Haiku continuam `UNKNOWN` até serem comprovados pelo harness.

### Matriz, seeds e volume exatos

O desenho vigente contém A/D, diário/irregular, duas réplicas, horizonte de 100 dias transcorridos e 4 subjects × 2 exercícios. Não existe perfil E no experimento. Pausas não são lições e não produzem respostas ou custos:

| Trajetória | Lições | Outcomes | Seed de outcome |
|---|---:|---:|---:|
| A1-R1 | 100 | 800 | 12512293363490754873 |
| A2-R1 | 45 | 360 | 6245157222166402706 |
| D1-R1 | 100 | 800 | 11266211226666863676 |
| D2-R1 | 45 | 360 | 16803562021555377873 |
| A1-R2 | 100 | 800 | 12188395508959303378 |
| A2-R2 | 52 | 416 | 9487627323380805591 |
| D1-R2 | 100 | 800 | 7795853459504775735 |
| D2-R2 | 52 | 416 | 3212214205451968876 |

Total: **8 trajetórias, 594 lições e 4.752 outcomes**. Seed mestre 20261130; seeds de agenda R1/R2 `14433019334953009833` / `5841381543485602586`; seeds do calendário irregular R1/R2 `6706200860051288863` / `8937924514567244244`. Os valores de traits, agendas, IDs dos exercícios, calendário e demais hashes estão no design e specs congelados. Não modifique as agendas, não estenda irregular para 100 lições e não selecione seeds por resultados. Os oito specs e estados iniciais já foram preparados; não rode novamente `fse_prepare_specs.py` para sobrescrever ou recriar evidência.

### Rodadas causais e execução recuperável

Use um coordenador único e subagentes independentes por request. Uma trajetória executa apenas a próxima lição após a anterior estar comprometida. Trajetórias diferentes podem ser paralelizadas quando houver capacidade. A opção mais segura é um subagente Haiku novo para cada request; não mantenha contexto entre lições, não carregue histórico longitudinal no renderizador e não use mocks nem respostas antigas como dados experimentais. Não passe estados privados, seeds, perfis ou IDs de outras trajetórias aos subagentes. O subagente lê somente o request indicado, segue `system_prompt` e `lesson_instruction` e escreve exatamente um JSON para `response_path`, por uma única operação de escrita. Cada resposta deve ter somente `{"responses":[{"position":0,"exercise_id":"...","response_text":"..."}, ...]}`, com oito posições na ordem exata e IDs do request. Não inclua rótulos de outcome, texto fora do JSON, chaves adicionais ou respostas vazias. O próprio request contém as instruções e o contrato; não copie seu conteúdo para logs públicos.

1. Leia `HANDOFF_FSE1.json`. Para cada trajetória com `NOT_STARTED`, `READY_FOR_NEXT_LESSON`, `RESPONSE_PENDING_INGEST` ou `ACCEPTED_PENDING_COMMIT`, execute o driver para seu **próximo** `lesson_index`, agrupando apenas trajetórias elegíveis no mesmo índice. Exemplo funcional para a primeira rodada, após o freeze aprovado:

```powershell
.\.venv\Scripts\python.exe scripts\fse_gen_step.py --run-dir $run --trajectories 'A1-R1,A2-R1,D1-R1,D2-R1,A1-R2,A2-R2,D1-R2,D2-R2' --round 1 --freeze-manifest $manifest --freeze-sha256 $sha --design-path $design
if ($LASTEXITCODE -ne 0) { throw 'DRIVER FALHOU; PARE' }
.\.venv\Scripts\python.exe scripts\fse_handoff_status.py --run-dir $run --freeze-manifest $manifest --freeze-sha256 $sha --design-path $design
if ($LASTEXITCODE -ne 0) { throw 'CHECKPOINT FALHOU; PARE' }
```

2. Para cada status `WAITING_FOR_RENDER`, dispare um subagente Haiku independente `lp-student-simulator` com apenas o caminho absoluto `request_path` daquela tentativa. O request nomeia o `response_path`; não o altere. Aguarde todos os workers despachados da rodada antes de atualizar o checkpoint. Se quota/saldo acabar, não reporte sucesso: registre `PARTIAL`, persista o estado e pare para recarga manual, sem presumir quotas separadas por sessão.
3. Reexecute o driver no mesmo índice e trajetória para ingerir cada `RESPONSE_PENDING_INGEST`. O driver valida schema, aplica a correção STAPLE, registra divergências e atualiza estado. Uma resposta inválida cria nova tentativa; execute somente a tentativa aberta, no máximo três tentativas totais. Não edite ou substitua requests/responses aceitos. Se houver falha de transporte confirmada sem resposta, use o driver com `--transport-failure` e a trajetória afetada; não marque falha por demora ou quota sem evidência. `HALTED_FAILED_RENDER`, adulteração, divergência de hash ou `OUT_OF_ORDER` exige parar a trajetória e registrar BLOCKED, sem apagar dados.
4. Chame `fse_handoff_status.py` novamente após cada rodada e ao retomar. Nunca force uma trajetória irregular encerrada a acompanhar rodadas diárias posteriores. O arquivo registra status, contagens, hashes de spec/seal/ledger, requests pendentes e caminhos. O driver pode reparar uma interrupção entre gravação da lição e linha de commit; se a verificação de checkpoint detectar registro rasgado ou integridade falha, preserve evidência e peça revisão, não edite o ledger para fazê-lo passar.
5. Ao terminar, verifique cada trajetória selada e o checkpoint `COMPLETE`, exatamente 594 lições e 4.752 outcomes. Registre status individual, tentativas, rejeições, divergências, identidade Haiku efetivamente reportada (ou UNKNOWN), custo e quota conhecidos/desconhecidos, falhas e limitações em `FSE1_REPORT.md`. Atualize `HANDOFF_FSE1.json` sem apagar o contexto de recuperação. Grave SHA-256 de todos os artefatos relevantes no `SHA256SUMS.txt` da raiz, sem incluir o próprio arquivo; preserve estado privado no diretório local autorizado e não exporte credentials, prompt/resposta ou outros dados cuja exportação não tenha sido autorizada.

A saída final deve fornecer run ID, freeze ID/commit/SHA, caminho absoluto do `HANDOFF_FSE1.json`, relatório e SHA256SUMS, status e contagens por trajetória, custo observado ou UNKNOWN, e falhas. Se incompleto, entregue PARTIAL/BLOCKED com o próximo passo preciso. Não inicie replay ou análise; o pesquisador levará esta mensagem à sessão principal para validação independente.

**Atualização D-29:** o pesquisador confirmou o uso da assinatura Claude e encerrou a pendência de custo externo da geração; a exigência anterior de confirmar saldo antes do início fica superada. Consumo e identidade efetiva continuam registrados somente quando informados pelo harness. Os gates prospectivos de freeze e os limites separados das rotas de replay permanecem aplicáveis.
