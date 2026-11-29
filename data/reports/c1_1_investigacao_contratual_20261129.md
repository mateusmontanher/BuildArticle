# C1.1 · Reconciliação temporal, duração e contratos de P

**Parecer em 29/11/2026: `AWAITING_RESEARCHER_APPROVAL`.** O ensaio de duração está demonstrado no treino. As unidades pedagógicas para R e a fórmula de V ainda exigem decisão. C2 permanece condicionada à aprovação e ao congelamento versionado da C1.

## Preflight e fontes

Raiz `C:/Users/leand/projects/BuildArticle`, Windows, PowerShell, Python 3.12.10. Branch `main`, HEAD `1085c4e990ef7c0777450e3451a125c0ff5894c5`, nenhum diff rastreado e 24 entradas preexistentes não rastreadas, incluindo o relatório C1 e os bundles de auditorias anteriores. O ensaio abriu exclusivamente o CSV G1 treino e as projeções SQLite fechadas de treino, com `mode=ro&immutable=1`, `query_only=ON` e armazenamento SQL temporário em memória. A whitelist Policy B foi validada pelo hash da partição e pela correspondência, em ambos os bancos, de cada evento, referência do estudante, proveniência do provedor e rank retido. O universo observado foi de 535.638 tentativas de 1.815 estudantes. Rótulos DEV e TEST de origem, quando presentes em projeções autorizadas, informam a proveniência de estudantes classificados como treino Policy B. Arquivos brutos que misturam estudantes de diferentes partições ficaram fechados. Nenhum registro reservado, feature histórica, resultado de replay, snapshot ou execução de modelo entrou neste trabalho.

Referências usadas [auditoria C1 de 29/11](c1_temporal_observation_contract_audit_20261129.md), [schema G1](../../src/buildarticle/data/c064/g1/contract.py), [parser legado](../../src/buildarticle/data/slam/parser.py), [G5 longitudinal](../../src/buildarticle/data/c064/g5/longitudinal.py), [leitor G6](../../src/buildarticle/data/c064/g6/reader.py), [whitelist Policy B](../../src/buildarticle/data/c064/g6/source.py), [DDL e materializador G6.7](../../src/buildarticle/data/c064/g6/g67.py), [estatísticas G6.8](../../scripts/g6_g68_statistics.py), [fechamento G7](../../docs/g7_final_closure_ptbr.md) e [máscara P30](../manifests/c064_g7_mask_train_primary_v1.json). Os hashes dos manifestos G1, G5, G6.7, G6.8 e G7 estão na auditoria C1, §2. O manifesto C1.1 vincula a execução aos insumos restritos.

A [especificação canônica de P](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) e as decisões mais recentes em [C0.6.4, seção C1](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48) foram consultadas em leitura. A regra mais recente de C1-A confirma estudante × tentativa × subject no treino offline e resolve a tensão com a descrição histórica de uma observação por exercício no modelo-base. A atribuição de `target_content` único continua no ciclo online. A regra atual substitui negativos pela média apenas no derivado autorizado, preservando a evidência bruta, a representação legada de inválidos e o null originalmente ausente. O fallback histórico por mediana do micropiloto e o fallback quando faltam tempos válidos em um histórico respondem a outros contratos.

## Duração · origem, escala e reconciliação

A descrição oficial confirma `time` como tempo, em segundos, para construir e submeter a resposta inteira. O campo é o mesmo nas modalidades. O changelog local da edição 4.0 registra alterações de prompts e parsing UD, sem mudança da escala de duração. O baseline lê o inteiro e a projeção identificou concordância exata entre o texto original preservado e o valor numérico para cada tentativa não nula. As duas modalidades têm mínimo positivo de 1 s, ambas têm zeros e possuem médias e caudas distintas. Isso é compatível com o mesmo campo e escala em tarefas diferentes. Seguindo ADR-0010 e a regra aprovada, zero observado e não negativo é válido, 53 casos. Esse critério não comprova que cada zero reflete uma resposta instantânea sem arredondamento. [Documentação oficial SLAM](https://sharedtask.duolingo.com/2018) · [Artigo dos organizadores](https://sharedtask.duolingo.com/papers/settles.slam18.pdf) · [Changelog 4.0](../../datasets/CHANGELOG.md) · [ADR-0010](../../docs/adr/ADR-0010-slam-time-representation-and-policy.md)

| Formato | Tentativas | Válidos ≥0 | Zero (dentro de válidos) | Negativos | Null | Soma válida em s |
|---|---:|---:|---:|---:|---:|---:|
| reverse_tap | 238.639 | 232.526 | 43 | 0 | 6.113 | 3.185.009 |
| reverse_translate | 296.999 | 290.301 | 10 | 15 | 6.683 | 11.155.312 |
| Total | 535.638 | 522.827 | 53 | 15 | 12.796 | 14.340.321 |

Os máximos válidos são 83.885 s e 330.554 s respectivamente. Os tempos longos foram preservados. As médias descritivas por modalidade são 13,6974 s e 38,4267 s, e nenhuma foi usada como imputador por modalidade.

| Proveniência do arquivo `en_es` | Negativos no arquivo todo, relatório M1 | Negativos retidos no treino Policy B, G6.7 | Fora da projeção autorizada |
|---|---:|---:|---:|
| TRAIN | 17 | 14 | 3 |
| DEV | 2 | 1 | 1 |
| TEST | 0 | 0 | 0 |
| Total | 19 | 15 | 4 |

A comparação solicitada de 17 com 15 cruza universos. A conta correta é 17 − 3 + 1 = 15. A origem agregada provém de [perfil congelado](../manifests/source-profile.json) e [relatório M1](slam-processing.md). Os três casos fora da projeção do TRAIN e o caso adicional fora da projeção do DEV não foram reconstruídos. Pelos agregados, não se distingue exclusão por pertencimento a outro split de uma rejeição por modalidade, disponibilidade de prompt, identidade ou outro critério G1. A auditoria não presume que algum deles tenha sido normalizado. As 15 linhas retidas entram com valor negativo em G6.7, sem nenhuma conversão em null nessa camada.

### Matriz individual de rastreabilidade e ensaio

Cada uma das 15 linhas do [CSV restrito de rastreabilidade e imputação](../processed/m1_1_c1_1/restricted/negative_duration_overlay.csv) contém event ID, exercício e sessão nativos, índice no ID, item canônico, arquivo e linha de origem registrados por G1, valor preservado de origem e valores em cada etapa relevante. A cadeia de evidência distingue estas operações:

| Etapa | Para cada negativo retido | Base da verificação |
|---|---|---|
| Fonte SLAM | Texto original de `time`, com localização G1 | Cabeçalho retido no store autorizado G6. A linha bruta do arquivo misto não foi reaberta. |
| Parser M1 legado | Texto original permanece no campo bruto. `duration_seconds` resulta null. | Regra `duration_of` verificada diretamente para os 15 inteiros, sem reconstrução de caches mistos. |
| G1 treino | Tentativa presente e localizada; duração sem coluna. | Chave e linha de origem lidas no CSV autorizado. |
| Projeção G6 | Texto negativo preservado no cabeçalho. | Hash lógico conferido sobre o fluxo autorizado. |
| G6.7 e G6.8 | Texto preservado e negativo numérico armazenado. G6.8 conta ambos os sinais como não nulos. | Correspondência exata por evento. |
| Derivado C1.1 | Somente o valor efetivo negativo é substituído, com `duration_imputed=1`. | CSV esparso por tentativa, auditado após escrita. |

O cálculo usa **14.340.321 / 522.827 = 27,42842469880094180292907596585486212457 s**. A fração é exata e o decimal foi emitido com precisão 40. A sobreposição é aplicada por tentativa original e contém apenas as 15 substituições. Chaves ausentes na sobreposição mantêm as 522.827 durações válidas e os 12.796 nulls. Não houve imputação de nulls, corte de outliers, winsorização, mediana ou média por aluno, modalidade ou subject. A projeção subject-level eventual reaproveita o mesmo valor, sem divisão e sem mudar o grão do ensaio. Não houve cálculo de T. `duration_imputed` documenta proveniência. A imputação não habilita uma associação pedagógica inválida nem torna um outcome observável.

| Artefato ou insumo | SHA-256 |
|---|---|
| CSV derivado | `7e630705548089422cf14cb472b366b89854b7eae534c66407007523ab7af7a6` |
| Manifesto C1.1 | `1458e3d240418cec115c08dd18103b2fdedf872893755d8ebe7700f9ecb38ae1` |
| G1 CSV treino, físico | `d35feb2f5b94b91b595c98e3bfdc9f88ab208d1ea2cd37d7331beb87ee031ba8` |
| Store de tokens G6, lógico | `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938` |
| G6.7 SQLite, físico | `ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df` |
| Whitelist Policy B | `84f383e59b2d8b5ae7ecd472a18a00a31a4061d80e44af78eddcaac123280b90` |

[Manifesto do ensaio](../processed/m1_1_c1_1/restricted/manifest.json) · [Script reprodutível](../processed/m1_1_c1_1/restricted/reproduce.py). O CSV com IDs, o manifesto do ensaio e o script ficam no diretório local ignorado. Os relatórios não publicam os IDs.

## Sessões, tempo e atomicidade

O [relatório sobre R](c1_1_fronteiras_r_20261129.md) reproduz 207.976 sessões e distingue agrupamento do provedor de lição concluída e comparável. O [relatório sobre V](c1_1_v_alternancia_20261129.md) recupera as implementações históricas bruta e corrigida, compara normalizações apenas em sequências sintéticas e registra a falta de uma fórmula definitiva aprovada.

C1-E verificou novamente 332.068 empates em 533.823 pares comparáveis de tentativas retidas ou 332.068/535.638 na apresentação G5. G6.8 soma 394.147/535.638 flags herdadas, incluindo 61.636 eventos com predecessor retido de outra coordenada e 443 primeiros eventos retidos com flag. A comparação usa `days` exato, em cada estudante, sem arredondamento. A recomendação conservadora já está expressa em C0.6.4. Todas as tentativas sem precedência causal demonstrada no mesmo estudante e `days` devem ler um estado anterior comum, assim como todas as observações irmãs. Resultados e tempos passam ao histórico após fechar o lote. Ordem física e índice permitem serialização, mas a fonte não demonstra disponibilidade do outcome anterior na emissão de uma consulta no mesmo instante registrado. A verificação em runtime de um futuro state builder permanece adiada. O contrato da plataforma aplica o fechamento operacional da lição quando disponível.

## Gates vigentes

A matriz usa o mapeamento da especificação atual. Na auditoria anterior, a descrição de A abrangia temporalidade. Esta revisão separa o grão (A) dos empates e da precedência (E).

| Gate | Status | Evidência e ação |
|---|---|---|
| C1-A · grão | **PASS** | Decisão já consolidada. Uma observação por estudante × evento × subject elegível, com histórico por estudante × subject. As observações supervisionadas podem receber seus próprios labels; elas compartilham a tentativa, e as dependências físicas permanecem. |
| C1-B · exposição sem outcome | **RESEARCHER_DECISION_REQUIRED** | Aprovar exposição P30 confirmada para E\* e duração válida, com exposição e associação comprovadas, para T. Ausência de outcome fica fora de α, V e R. Definir critérios operacionais de confirmação de exposição. |
| C1-C · fronteiras de R | **RESEARCHER_DECISION_REQUIRED** | Aprovar `R_UNAVAILABLE` se a fonte não sustentar fronteira comparável, ou explicitar os requisitos de um proxy de sensibilidade. Zero de cold start é reservado a histórico ainda insuficiente entre unidades identificadas. |
| C1-D · duração | **PASS** | Campo, unidade e escala confirmados. Negativos substituídos somente no ensaio do treino, segundo a regra aprovada, antes de qualquer expansão por subject. G6.7 continua preservando o bruto canônico. |
| C1-E · tempo e atomicidade | **PASS** | Reconciliação e contrato conservador de lote comprovados no nível de dados e especificação. Teste do executor fora da fase de investigação. |
| C1-F · variabilidade | **RESEARCHER_DECISION_REQUIRED** | Escolher estimando, correção e regra de transições em ordens parciais. Preservar V=0 para n<2 e suporte explícito. |

O contrato mantém quatro contadores independentes de outcomes primários, exposições válidas, durações elegíveis e lições comparáveis. O suporte de transições identificáveis é adicional. `alpha = (errors + 5 * pi_train) / (outcomes + 5)` permanece como aprovado. Estimar `pi_train` exclusivamente no treino em etapa autorizada. E\* mantém meia-vida inicial de sete dias, valor inicial zero e indicador separado de ausência de exposição anterior. Nenhuma feature foi calculada em históricos reais.

## Reprodução e QA

Comandos de preflight e revisão: `git --no-optional-locks status --short --branch`, `git rev-parse HEAD`, `git log --all --oneline -G '2p\(1|variability =|v_min_observations' -- docs configs src tests`, `git show a0eb5bc:src/buildarticle/models/classical/features.py` e leituras dos manifestos listados. O ensaio original foi executado em memória passando o Python por stdin ao interpretador `.venv\Scripts\python.exe -B -`. Para reproduzir em destino novo, na raiz do projeto:

```powershell
.\.venv\Scripts\python.exe -B data/processed/m1_1_c1_1/restricted/reproduce.py data/processed/m1_1_c1_1/recheck
```

A cópia do script aceita um destino novo e torna o tamanho do prefixo SQL explícito; a consulta independente com essa expressão retornou os mesmos totais da execução original. A pasta precisa ficar em `data/processed`. O script verifica whitelist e hashes antes da leitura do conteúdo, cruza G1, G6 e G6.7, e cria somente a sobreposição e o manifesto. O teste independente conferiu integralidade numérica, soma/denominador, negativos, nulos, hash do CSV, 15 chaves únicas, localizadores, precisão decimal, conservação de tentativas, relações do SQLite e soma ponderada do histograma. A consulta de empates usou `LAG(days) OVER(PARTITION BY student_ref ORDER BY source_order)`; a de sessões extraiu oito caracteres depois do prefixo `slam.en_es.a.`. A sintaxe da cópia reprodutível foi validada sem gerar cache Python. Nenhum teste que abre reservas, produz features ou executa replay foi rodado.

A decisão final exige aprovar C1-B, C1-C e C1-F, registrar a política temporal conservadora no contrato final e versioná-lo. Os artefatos novos não substituem nenhum manifesto ou dado congelado.
