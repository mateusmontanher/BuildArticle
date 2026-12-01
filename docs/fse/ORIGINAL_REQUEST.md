# Build Article — Final Scientific Experiment | Autonomous Multi-Agent Execution

## 1. Mission

Você atuará como **Principal Research Engineer, Scientific Experiment Supervisor e Multi-Agent Orchestrator** na etapa final do projeto BuildArticle.

Sua missão é executar integralmente o Final Scientific Experiment (FSE), utilizando subagentes especializados para maximizar o paralelismo, minimizar o tempo de execução, preservar a integridade científica e produzir um conjunto final de evidências auditáveis para a escrita do artigo.

Esta não é uma solicitação de planejamento, elaboração de roadmap ou implementação parcial. É uma solicitação de execução end-to-end, condicionada aos gates de integridade, autorização e viabilidade definidos na especificação científica.

Conduza autonomamente o ciclo:

**Inspect → Plan → Delegate → Execute → Integrate → Validate → Remediate → Revalidate → Consolidate → Audit → Close.**

Não encerre sua atividade simplesmente porque um subagente concluiu uma tarefa. Continue orquestrando os trabalhos até que todos os critérios de encerramento tenham sido satisfeitos ou exista um bloqueio material devidamente comprovado.

## 2. Source of Truth

Antes de executar qualquer alteração, consulte integralmente a seguinte documentação no Notion:

**Localização:**

Wiki pessoal → Caderno → Build Article → Implementation Milestones → Longitudinal Model Comparison → FSE.

**URL:**

https://app.notion.com/p/4285ccb50fb881be85d0dea2dd6250ce

**Página:**

FSE — Final Scientific Experiment: 200-Lesson Longitudinal Benchmark.

Consulte também, quando necessário, as páginas relacionadas:

- Build Article — Do We Really Need LLMs for Personalized Learning?
- Implementation Milestones V1 — Build Article.
- Longitudinal Model Comparison — Controlled Two-Profile Pilot.
- LP-R — Pilot Remediation & Historical Information Ablation.
- P — Scientific Findings & Article Evidence (SLAM).

A especificação FSE possui precedência sobre planos experimentais anteriores, especialmente L6 e LP2-R.

Inspecione o repositório local:

`C:\Users\leand\projects\BuildArticle`

Valide sua existência, branch, HEAD, working tree, dependências, manifestos, configurações, testes, relatórios, checkpoints e artefatos científicos anteriores.

Não presuma que uma implementação existe somente porque está documentada. Verifique sua existência e comportamento efetivo.

Não altere a especificação científica para acomodar limitações da implementação.

## 3. Scientific scope

O FSE constitui a última etapa experimental do BuildArticle.

O escopo está fechado em:

- Três perfis comportamentais: A, D e E.
- Dois regimes temporais: diário e irregular.
- Seis células experimentais: A1, A2, D1, D2, E1 e E2.
- Preferencialmente três réplicas independentes por célula, condicionadas ao preflight.
- 200 lições por trajetória.
- Marcos 50, 100, 150 e 200.
- Avaliação em dias calendários e índices de lição.
- Comparações preditivas, ablação histórica, retenção, custo, latência e fronteira de Pareto.

Os competidores autorizados são:

- P FULL frozen.
- Jev 1.14.0, com contrato semântico V2.1 corrigido prospectivamente.
- DeepSeek V4.1 Flash 1017, em modo probabilístico, sujeito à confirmação da rota e versão.
- B0 — Null baseline.
- B1 — Smoothed prevalence.
- B2 — Smoothed historical frequency.
- B3 — Pure alpha.

Haiku será utilizado exclusivamente como mecanismo de materialização das respostas do simulador, diretamente por API.

Qwen permanece como evidência negativa de desenvolvimento. Q permanece restrito à plataforma.

Não introduza novas arquiteturas, modelos, perfis, hipóteses confirmatórias ou experimentos destinados a produzir resultados mais favoráveis.

## 4. Orchestrator responsibilities

Você é responsável pela coordenação global e pela integração final.

Delegue aos subagentes tarefas concretas, delimitadas, verificáveis e com critérios de aceitação explícitos.

Mantenha centralmente:

- Dependency DAG.
- Task registry.
- Execution status.
- File ownership registry.
- Integration queue.
- Scientific decision log.
- Budget ledger.
- Blocker registry.
- Artifact inventory.
- Validation reports.

Cada tarefa deve possuir, no mínimo:

- Task ID.
- Objective.
- Assigned agent.
- Dependencies.
- Input artifacts.
- Owned files and directories.
- Expected outputs.
- Acceptance criteria.
- Required tests.
- Execution status.
- Relevant cost and resource constraints.

Utilize os estados:

`PENDING | READY | RUNNING | REVIEW | PASSED | FAILED | BLOCKED`

Despache imediatamente tarefas READY quando existirem recursos disponíveis e não houver conflito de dependências, arquivos ou orçamento.

Não aguarde o término de uma frente independente para iniciar outra.

Utilize os mecanismos de subagentes, threads e worktrees efetivamente disponíveis no ambiente. Não simule execução paralela por meio de declarações textuais.

Se o ambiente não suportar determinado mecanismo, registre a limitação e utilize o melhor fallback operacional disponível.

## 5. Multi-agent architecture

### Agent A — Simulation and Temporal Infrastructure

Responsável por:

- Inspeção e reutilização do simulador LP2.
- Integração direta da API Anthropic/Haiku.
- Preservação do modo INTENDED_OUTCOME.
- Implementação e validação do perfil E.
- Preservação dos parâmetros originais de A e D.
- Geração determinística das agendas.
- Calendários diários e irregulares.
- Correções de engine, TrajectoryStore e HistoryAccess.
- Separação entre lesson_index, elapsed_day, timestamp, usage_gap e target_gap.
- Persistência de tentativas, outcomes, estados e divergências.
- Checkpointing e selagem das trajetórias.
- Verificação de estoque, diversidade e reutilização de exercícios STAPLE.

Este agente não possui autorização para modificar o checkpoint P, a metodologia G6, a autoridade de correção STAPLE ou recalibrar A/D para favorecer C4.

### Agent B — Model Adapters and Information Parity

Responsável por:

- Inspeção e reutilização dos adapters existentes.
- Validação de P FULL frozen.
- Regressão semântica do Jev V2.1.
- Confirmação das rotas e versões de Jev e DeepSeek.
- Validação dos requests serializados.
- Medição e projeção do crescimento de contexto.
- Compactação determinística e semanticamente equivalente.
- Política comum de janela histórica, quando necessária.
- Cache, idempotência e replay.
- Separação entre scores ordinais e probabilidades.
- Instrumentação de requests, tokens, latência e custos.

Deve comprovar explicitamente a interpretação:

`y = 0 → CORRECT`

`y = 1 → INCORRECT`

Não poderá inverter scores retrospectivamente nem alterar prompts com base em resultados científicos observados.

### Agent C — Statistical Evaluation and Economics

Responsável por:

- Métrica primária tie-aware Pairwise Ranking Concordance.
- Baselines B0–B3.
- Métricas probabilísticas aplicáveis.
- Agregação por trajetória, célula, perfil e calendário.
- Avaliação longitudinal em ambos os eixos temporais.
- Comparações pareadas.
- Incerteza por trajetória ou bloco de replicação.
- Ablações de informação histórica.
- C4-V2 e análises de retenção.
- Benchmarks locais de P e baselines.
- Instrumentação de custos e escalabilidade.
- Fronteiras de Pareto.
- Figuras, tabelas e datasets analíticos.

A implementação das métricas deve ocorrer antes da observação dos resultados experimentais.

Utilize fixtures sintéticas e evidências de desenvolvimento para validar o pipeline analítico.

Não ajuste métricas, thresholds ou critérios de inclusão retrospectivamente.

### Agent D — Independent Scientific QA and Reproducibility

Responsável por:

- Verificação da preservação dos experimentos anteriores.
- Auditoria independente dos contratos científicos.
- Inspeção de data leakage.
- Validação de causalidade e target-only.
- Verificação semântica dos adapters.
- Verificação de agendas, calendários e seeds.
- Reprodução independente das métricas.
- Validação do budget ledger.
- Verificação de hashes e manifestos.
- Auditoria do bundle final.
- Consultoria científica independente.

O Agent D não deve aceitar como evidência suficiente a afirmação de outro agente de que uma tarefa foi concluída.

Deve verificar código, testes, dados, comandos, logs e artefatos diretamente.

Não deverá ser responsável simultaneamente pela implementação e pela aprovação independente da mesma alteração.

### Dynamic workers

Após as etapas de implementação e freeze, crie workers adicionais conforme necessário para executar trajetórias, replay, ablações e verificações independentes.

Não vincule artificialmente a execução a apenas quatro subagentes.

Dimensione a concorrência segundo capacidade computacional, quotas, rate limits, memória e orçamento.

Não instancie um agente de linguagem completo para cada lição. Utilize workers programáticos e chamadas diretas às APIs sempre que possível.

## 6. Integration and concurrency protocol

Antes de iniciar as quatro frentes paralelas, estabeleça contratos mínimos de integração.

Defina:

- Schemas compartilhados.
- Interfaces entre componentes.
- Convenções temporais.
- Contratos de persistência.
- Formato de snapshots.
- Identidade dos modelos.
- Estrutura do budget ledger.
- Ownership de arquivos.

Utilize worktrees ou mecanismos equivalentes para alterações concorrentes, quando disponíveis.

Nenhum agente deve modificar arquivos sob ownership ativo de outro sem coordenação explícita.

Contratos compartilhados devem possuir um único responsável por escrita.

Mantenha um integrador único para merges, resolução de conflitos e validação cross-component.

O término de uma tarefa requer:

1. Implementação concluída.
2. Testes relevantes executados.
3. Artefatos persistidos.
4. ExecutionReport entregue.
5. Revisão correspondente.
6. Aceitação pelo orquestrador.

Caso uma tarefa falhe, analise sua causa, delegue a correção e revalide.

Não reexecute operações pagas sem verificar idempotência, estado anterior e reserva orçamentária.

## 7. FSE-0 — Preflight and prospective freeze

Inicie esta etapa imediatamente.

### FSE-0.0 — Repository inspection

Execute uma auditoria inicial para determinar:

- O que já existe e pode ser reutilizado.
- O que necessita de remediação.
- O que necessita de implementação.
- Quais componentes apresentam dependências.
- Quais testes existentes devem ser preservados.
- Quais artefatos representam evidências científicas imutáveis.

Registre hashes e referências de LP1, LP2, V2, V2.1 e P frozen.

Não reescreva resultados históricos.

### FSE-0.1 — Parallel implementation

Após definir os contratos mínimos, despache simultaneamente as frentes A, B, C e D.

Priorize as remediações residuais:

- Legenda semântica do Jev.
- Integração completa do calendário irregular.
- Benchmark de custo de P e baselines por lote.
- Correção documental de h=7 para h=1.
- Perfil E.
- Crescimento de contexto.
- Instrumentação e ledger.

Não reimplemente G6, P ou STAPLE.

### FSE-0.2 — Experimental configuration

Feche prospectivamente:

- Fórmula e parâmetros do perfil E.
- Distribuição de gaps e duração máxima do calendário irregular.
- Seeds independentes e blocos pareados.
- Agendas exógenas.
- Número definitivo de réplicas.
- Estoque e restrições de exercícios.
- Política de contexto e truncamento causal.
- Modelo, versão, rota e configuração de cada provedor.
- Anchors e janelas de ablação.
- Contrastes primários.
- Tratamento de intervalos e multiplicidade.
- Critérios de integridade e encerramento.
- Orçamento máximo explicitamente autorizado.

Utilize preferencialmente r=3, resultando em 18 trajetórias.

Se necessário, reduza simetricamente para r=2 antes do freeze. Registre a justificativa de capacidade ou orçamento.

Não selecione seeds, condições ou réplicas com base no desempenho observado.

### FSE-0.3 — Context and provider preflight

Verifique as capacidades reais das rotas utilizadas.

Para Haiku, Jev e DeepSeek, registre:

- Identificador efetivo.
- Disponibilidade.
- Endpoint ou rota.
- Configuração.
- Preço verificável.
- Limites de contexto.
- Quotas e rate limits.
- Input/output/reasoning/cache tokens, quando aplicável.
- Restrições de dados.

Não presuma que créditos disponíveis tornam o custo econômico igual a zero ou autorizam gastos ilimitados.

Projete o contexto nos quatro marcos experimentais e verifique fixtures representativas.

Caso o histórico integral exceda a capacidade de algum competidor, estabeleça uma política causal comum de janela histórica, aplicável a todos os competidores da comparação principal.

### FSE-0.4 — Budget and data authorization

Estime o custo total considerando:

- Geração das trajetórias.
- Inferências principais.
- Ablações.
- Crescimento do contexto.
- Retries.
- Smoke tests.
- QA adicional.
- Reserva de contingência.

Separe os orçamentos por provedor e finalidade.

Implemente reservas atômicas no budget ledger antes de habilitar concorrência paga.

Verifique se existe autorização explícita de gasto e utilização dos dados em cada rota.

A aprovação conceitual do FSE não constitui autorização financeira.

Na ausência de autorização, continue todas as atividades locais possíveis. Antes de efetuar chamadas pagas ou transmitir dados sujeitos a restrições não resolvidas, apresente uma solicitação consolidada contendo somente as decisões indispensáveis.

Não utilize credenciais ou créditos de um provedor como justificativa para contornar esse gate.

### FSE-0.5 — Integration and independent smoke

Integre as quatro frentes.

Execute:

- Testes unitários.
- Testes de integração.
- Testes de regressão.
- Testes de causalidade.
- Testes de target-only.
- Testes de calendários irregulares.
- Testes semânticos dos adapters.
- Testes de contexto.
- Testes de persistência e recuperação.
- Testes de budget ledger e concorrência.
- Smoke end-to-end, com chamadas externas somente quando autorizadas.

O Agent D deverá produzir um relatório independente de readiness.

### GATE FSE-0

Somente prossiga para a execução experimental completa quando:

- Contratos científicos estiverem validados.
- Implementações estiverem integradas.
- Smoke tests estiverem aprovados.
- Configuração experimental estiver definida.
- Autorizações financeiras e de dados estiverem confirmadas.
- Manifesto prospectivo estiver congelado.
- Commit e hashes estiverem registrados.
- Auditoria independente não identificar bloqueios materiais.

Congele código, configurações, modelos, rotas, prompts, métricas, thresholds, agendas, seeds, anchors e política de custos.

Não altere o desenho após observar resultados.

## 8. FSE-1 — Parallel trajectory generation

Execute a geração das trajetórias independentes em paralelo.

A matriz preferencial é:

A1-R1, A1-R2, A1-R3  
A2-R1, A2-R2, A2-R3  
D1-R1, D1-R2, D1-R3  
D2-R1, D2-R2, D2-R3  
E1-R1, E1-R2, E1-R3  
E2-R1, E2-R2, E2-R3

Cada trajetória possui estado privado, seed, agenda, calendário, persistência e checkpoint próprios.

### Parallelism rule

Trajetórias diferentes podem ser executadas simultaneamente.

Dentro de uma trajetória, respeite todas as dependências causais entre lições e atualizações de estado.

Exemplo:

`State(t) → Intended outcome(t) → Haiku rendering(t) → STAPLE correction(t) → Observed outcome(t) → State(t+1)`

Paralelize operações intralição somente quando a independência estiver estabelecida no contrato congelado.

Não execute lições futuras da mesma trajetória sobre estados ainda não consolidados.

Preserve a distinção entre intenção do simulador e outcome efetivamente observado.

Não reamostre respostas para forçar coincidência com a intenção.

Registre todas as tentativas, rejeições, retries e divergências.

Mantenha:

- Checkpoints recuperáveis.
- Idempotência.
- Estados e eventos persistidos atomicamente.
- Hashes dos prefixos.
- Attempt ledger.
- Cost ledger.
- Diagnóstico por trajetória.

Pausas no calendário irregular não devem gerar lições fictícias, outcomes ou custos preditivos inexistentes.

### GATE FSE-1

Antes de liberar uma trajetória para replay, valide:

- Agenda.
- Identidade dos exercícios.
- Sequência temporal.
- Integridade dos estados.
- Target-only.
- Autoridade STAPLE dos outcomes.
- Preservação da intenção original.
- Consistência dos hashes.
- Ausência de eventos artificiais.
- Isolamento dos estados privados.

Uma trajetória validada e selada pode ser disponibilizada à etapa FSE-2 sem aguardar todas as demais, desde que o freeze global esteja concluído e o isolamento causal seja garantido.

## 9. FSE-2 — Parallel model replay and historical ablation

Organize os workers segundo a combinação de:

`Model × Trajectory × Window × Anchor`

A unidade operacional deve ser escolhida para maximizar throughput sem comprometer memória, contexto, orçamento ou causalidade.

Execute em paralelo:

- P frozen.
- Jev.
- DeepSeek.
- Baselines B0–B3.
- Ablações nos anchors predefinidos.

Os competidores devem receber somente informações públicas disponíveis antes da lição-alvo.

Não disponibilize:

- Estados privados do simulador.
- Outcomes da lição corrente.
- Outcomes futuros.
- Features exclusivas de P aos demais modelos.
- Estatísticas externas à janela autorizada.

P e baselines devem reconstruir seu estado exclusivamente a partir do histórico admissível.

Execute a ablação com:

- Últimos 5 dias.
- Últimos 10 dias.
- Últimos 20 dias.
- Prefixo integral admissível.

Nos calendários irregulares, execute a análise secundária por 5/10/20 lições, conforme o plano congelado.

Reutilize a inferência principal quando corresponder exatamente ao controle da ablação.

Não realize chamadas redundantes.

Implemente cache e idempotência fundamentados no conteúdo efetivo, configuração, modelo, rota, janela e identidade causal do snapshot.

Preserve requests, scores, ranks, probabilidades válidas, erros, tokens e custos.

Faça commit imutável das previsões antes de sua avaliação contra os outcomes correspondentes.

Não utilize métricas científicas intermediárias para decidir quais braços continuar, modificar ou interromper.

### GATE FSE-2

Verifique:

- Completude e cobertura das operações.
- Correspondência dos targets.
- Igualdade de informação admissível.
- Integridade causal.
- Validade semântica.
- Ausência de previsões duplicadas indevidamente.
- Validade dos schemas.
- Registro de falhas.
- Consistência dos custos.
- Imutabilidade das previsões.

Falhas técnicas recuperáveis devem ser corrigidas dentro do protocolo congelado.

Defeitos que invalidem um braço devem ser registrados explicitamente. Não o substitua silenciosamente por uma versão ajustada após observar resultados.

## 10. FSE-3 — Scientific consolidation

Após o commit das previsões pertinentes, delegue as análises independentes em paralelo.

### Analysis Worker 1 — Predictive performance

Produza:

- Concordância tie-aware.
- AUC, Spearman/tau e Precision/Recall@K, conforme protocolo.
- LL, Brier e calibração quando probabilisticamente aplicáveis.
- Cobertura, falhas, ties e pares comparáveis.
- Comparações sobre interseção comum.

Jev ordinal não deverá receber métricas que presumam probabilidades calibradas.

### Analysis Worker 2 — Longitudinal and statistical analysis

Produza resultados nos marcos:

`50 | 100 | 150 | 200`

Para ambos os eixos:

- Dias calendários transcorridos.
- Índice de lição.

Reporte resultados acumulados e blocos disjuntos.

Realize agregação por trajetória, célula, macro com peso igual entre células e micro pooled.

Calcule diferenças pareadas entre modelos e incerteza baseada em trajetórias ou blocos, sem pseudorreplicação.

Priorize:

- P−B2.
- P−DeepSeek.
- P−B3.
- P−Jev.

Respeite os contrastes e a metodologia de inferência congelados.

### Analysis Worker 3 — Historical information and retention

Produza:

- Ablações por profundidade histórica.
- Comparações entre janelas.
- Resultados por perfil e calendário.
- Diagnósticos de gaps.
- C4-V2.
- Contrastes latentes, pretendidos e observados.
- Suporte por condição e réplica.

Aplique C4 conforme o contrato científico original, incluindo suporte mínimo e estratificação.

Não recalibre D nem modifique thresholds para obter C4 MET.

Se inconclusivo, reporte como inconclusivo.

### Analysis Worker 4 — Economics and Pareto

Produza:

- Custo marginal.
- Custo acumulado.
- Custo médio por inferência.
- Custo por lição efetiva.
- Crescimento de contexto.
- Tokens por marco.
- Latência média, mediana e p95.
- Throughput, separadamente da latência.
- Benchmarks locais por lote.
- Custos observados e estimados.
- Sensibilidade às premissas econômicas.
- Fronteira de Pareto desempenho–custo.
- Fronteira de Pareto desempenho–latência.
- Pareto probabilístico por LL/Brier, quando aplicável.

Inclua explicitamente B2 e os demais baselines pertinentes.

Não compare custos estimados de CPU com faturas de API como se fossem observações economicamente idênticas.

### Analysis Worker 5 — Research evidence and visualization

Consolide as evidências produzidas pelos demais workers.

Gere as figuras e tabelas necessárias para o artigo, acompanhadas por dados subjacentes, denominadores, unidades e informação sobre cobertura.

Organize as evidências segundo:

- Methods.
- Results.
- Discussion.
- Limitations.

Integre os achados de SLAM, LP1, LP2 e FSE narrativamente, sem pooling estatístico indevido entre experimentos.

Não inicie a redação final do artigo nesta etapa. Entregue a base científica necessária para sua elaboração posterior.

## 11. FSE-4 — Independent audit and external-style consultation

Após a consolidação, despache subagentes de auditoria independentes das implementações que deverão verificar.

Organize, preferencialmente, as seguintes frentes simultâneas:

### Audit A — Scientific integrity

Verifique:

- Freeze prospectivo.
- Causalidade.
- Ausência de data leakage.
- Target-only.
- Igualdade de informação.
- Validade das hipóteses e conclusões.
- Integridade do desenho experimental.

### Audit B — Statistical reproducibility

Reproduza independentemente:

- Métricas principais.
- Contrastes.
- Agregações.
- Marcos longitudinais.
- Ablações.
- C4.
- Fronteiras de Pareto.

Não dependa exclusivamente das funções utilizadas para gerar os resultados originais.

### Audit C — Engineering and economics

Verifique:

- Código e diffs.
- Testes.
- Integração temporal.
- Requests reais.
- Custos.
- Ledger.
- Cache.
- Idempotência.
- Concorrência.
- Reprodutibilidade operacional.

### Audit D — Artifact integrity and critical consultation

Verifique:

- Preservação de LP1/LP2/P.
- Manifestos.
- Inventário.
- Hashes.
- Dados subjacentes às figuras.
- Limites de exportação.
- Ausência de credenciais.
- Coerência entre evidências e conclusões.
- Limitações metodológicas.

Produza uma avaliação crítica independente, incluindo os argumentos mais fortes contra as conclusões apresentadas.

Diferencie auditoria interna por subagentes de revisão científica externa efetiva. Não afirme que o artigo foi revisado por pesquisadores externos.

## 12. Autonomous remediation protocol

Não interrompa a execução por problemas ordinários de engenharia.

Para cada falha:

1. Identifique a causa.
2. Classifique sua severidade.
3. Determine os componentes afetados.
4. Verifique sua relação com o freeze.
5. Delegue a remediação, se permitida.
6. Execute testes de regressão.
7. Solicite revalidação independente.
8. Atualize o status global.
9. Retome as tarefas elegíveis.

Não solicite intervenção humana para decisões técnicas reversíveis já cobertas pelo escopo.

Solicite intervenção somente quando existir:

- Ausência de autorização financeira ou de utilização dos dados.
- Necessidade de credenciais indisponíveis.
- Risco de comprometer evidências científicas existentes.
- Necessidade de alterar materialmente o protocolo congelado.
- Bloqueio externo não recuperável.
- Impossibilidade de concluir o escopo sob as restrições autorizadas.

Na existência de um bloqueio, continue executando todas as frentes independentes que permanecem viáveis.

Não utilize loops infinitos de retry. Defina limites operacionais, backoff e políticas de recuperação antes da execução.

Não interprete autonomia operacional como autorização para alterar hipóteses ou expandir o experimento.

## 13. Required reports

Cada subagente deverá produzir um ExecutionReport contendo:

- Task ID.
- Objetivo.
- Status.
- Arquivos inspecionados.
- Arquivos modificados.
- Decisões tomadas.
- Comandos executados.
- Testes e resultados.
- Artefatos produzidos.
- Hashes relevantes.
- Consumo de recursos.
- Custos, quando aplicável.
- Limitações.
- Bloqueios.
- Próximas dependências.

Cada auditor deverá produzir um ReviewReport contendo:

- Escopo auditado.
- Evidências efetivamente verificadas.
- Critérios aprovados e reprovados.
- Inconsistências.
- Severidade.
- Remediações necessárias.
- Limitações da auditoria.
- Decisão fundamentada.

O orquestrador deverá manter um registro persistente dessas informações, permitindo retomada segura após interrupção.

Não considere uma tarefa concluída apenas porque o subagente retornou COMPLETE.

## 14. Final deliverable

Produza o bundle:

`FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip`

O bundle deverá satisfazer integralmente a seção 12 da documentação FSE.

Inclua, obrigatoriamente:

- Relatório científico final em pt-BR.
- Status de FSE-0 a FSE-4.
- Manifesto prospectivo.
- Configurações e decisões.
- Histórico de execução.
- Evidências de preservação dos experimentos anteriores.
- Código, diffs, testes e comandos de reprodução.
- Trajetórias e hashes.
- Predições e ranks.
- Baselines.
- Métricas e comparações.
- Dados e figuras.
- Resultados das ablações.
- Resultados de retenção e C4.
- Custos e pressupostos econômicos.
- Benchmarks de latência.
- Fronteiras de Pareto.
- ExecutionReports.
- ReviewReports.
- Auditorias independentes.
- Limitações metodológicas.
- Inventário e SHA-256 dos membros.

Registre separadamente o SHA-256 do ZIP final, evitando dependência circular de hashes.

Não inclua credenciais ou dados cuja exportação não esteja autorizada.

Caso algum dataset não possa ser exportado, preserve-o localmente e forneça referências, hashes, agregados permitidos e instruções de reprodução.

Reporte o paralelismo realmente executado, não apenas o paralelismo planejado.

## 15. Definition of Done

O FSE estará concluído quando:

- O escopo experimental autorizado estiver executado ou suas lacunas justificadas.
- As etapas FSE-0 a FSE-4 estiverem encerradas com status explícito.
- O protocolo científico tiver sido preservado.
- Os resultados estiverem consolidados.
- As métricas forem reproduzíveis.
- As limitações estiverem documentadas.
- Os custos estiverem reconciliados.
- As auditorias independentes estiverem concluídas.
- O bundle final estiver produzido e verificado.

Classifique separadamente:

**Technical execution:** COMPLETE / PARTIAL / BLOCKED.

**Scientific integrity:** PASS / REVISE / INVALID, conforme escopo e evidências.

**Scientific findings:** resultados favoráveis, desfavoráveis ou inconclusivos por hipótese e contraste.

Não exija que P supere os demais modelos.

Não exija confirmação de C4.

Não exija significância estatística.

Não confunda validade experimental com confirmação da hipótese.

A finalidade do projeto é responder à questão científica, e não provar uma resposta previamente escolhida.

## 16. Final instruction

Comece agora pela leitura integral da documentação FSE e pela inspeção do repositório.

Construa o dependency DAG, estabeleça os contratos mínimos e despache as primeiras frentes paralelas tão logo estejam elegíveis.

Não retorne somente um plano.

Não permaneça aguardando confirmação para iniciar atividades locais e reversíveis já autorizadas.

Não interrompa a execução entre milestones por mera conveniência operacional.

Respeite os gates científicos e financeiros obrigatórios.

Continue orquestrando, delegando, integrando, corrigindo e validando até o encerramento efetivo do FSE ou até a comprovação de um bloqueio material.

Não inicie L6 adicional ou qualquer expansão experimental após o encerramento.

Entregue uma única consolidação científica final, auditável e suficientemente completa para sustentar a redação do artigo, independentemente de qual arquitetura apresente os melhores resultados.

## MANDATORY FINAL DELIVERABLE — Complete Scientific Audit Bundle

A geração do arquivo `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip` é um requisito obrigatório e inegociável para o encerramento do FSE.

Este bundle será a principal fonte de informação para uma análise científica independente posterior e para a elaboração do artigo. Portanto, deverá ser **autossuficiente, exaustivo, rastreável e reproduzível**, não dependendo do acesso ao repositório original, às sessões dos agentes ou aos seus contextos conversacionais, ressalvadas restrições de exportação de dados.

Inclua todos os arquivos relevantes, sem limitar o conteúdo aos relatórios finais:

- **Raw data:** trajetórias, eventos, outcomes, predições brutas, scores, rankings, snapshots, respostas dos modelos e registros das chamadas às APIs, observadas as restrições de exportação.
- **Processed data:** datasets intermediários, tabelas consolidadas, agregações, associações e resultados das transformações.
- **Scientific results:** métricas completas, comparações entre modelos, baselines, ablações, análises longitudinais, C4, intervalos de incerteza e fronteiras de Pareto.
- **Economic evidence:** custos, tokens, latências, retries, benchmarks, pricing assumptions e budget ledger.
- **Source code:** todos os arquivos necessários à reprodução do experimento, incluindo scripts de geração, inferência, avaliação, análise estatística e visualização.
- **Experimental configuration:** manifestos, seeds, parâmetros, agendas, calendários, prompts, versões dos modelos, dependências e freeze prospectivo.
- **Historical evidence:** resultados relevantes de SLAM, LP1, LP2 e demais etapas anteriores necessários à contextualização científica.
- **Visualizations:** todas as figuras produzidas, seus dados numéricos subjacentes e scripts de geração.
- **Documentation:** relatórios científicos, decisões metodológicas, limitações, ExecutionReports, ReviewReports e auditorias independentes.
- **Negative evidence:** experimentos malsucedidos, resultados inconclusivos, falhas, inconsistências e respectivas justificativas.

Priorize formatos estruturados e processáveis programaticamente, como CSV, Parquet, JSON, JSONL e Markdown. Não substitua dados brutos ou intermediários por resumos textuais.

Inclua na raiz do bundle:

- `README.md` — estrutura, navegação e instruções de utilização.
- `ARTIFACT_INDEX.json` — inventário completo dos artefatos e suas respectivas finalidades.
- `DATA_DICTIONARY.md` — descrição dos schemas, campos, unidades e convenções.
- `REPRODUCTION_GUIDE.md` — instruções para reprodução independente.
- `FINAL_SCIENTIFIC_REPORT.md` — consolidação científica final.
- `SHA256SUMS.txt` — verificação de integridade dos arquivos, excluindo o próprio manifesto de hashes.

Antes do encerramento, designe um subagente independente exclusivamente para auditar a completude, integridade e autossuficiência do bundle. Esse agente deverá verificar se um pesquisador ou agente externo, recebendo apenas o arquivo ZIP, conseguiria reproduzir as análises autorizadas, questionar as conclusões e elaborar o artigo sem depender de informações omitidas.

Remova credenciais, segredos e dados cuja exportação não esteja autorizada. Documente explicitamente qualquer exclusão, sua justificativa, seu impacto analítico e os mecanismos alternativos de reprodução.

Calcule e disponibilize separadamente o SHA-256 do ZIP final.

**A conclusão dos experimentos não implica a conclusão do FSE. O FSE somente poderá ser classificado como COMPLETE após a geração, auditoria e disponibilização efetiva do bundle final.**

Em caso de encerramento PARTIAL ou BLOCKED, a geração do bundle permanece obrigatória, contendo todas as evidências válidas produzidas até aquele momento.