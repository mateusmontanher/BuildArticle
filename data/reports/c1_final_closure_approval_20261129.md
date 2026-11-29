# C1 · Parecer de fechamento e contrato aprovado

**Status: C1 COMPLETE (29/11/2026).** Todas as decisões C1-A a C1-F estão aprovadas, e R foi removido da função P. O vetor canônico é `X_P = [alpha, E*, V, T]` ([ADR-0023](../../docs/adr/ADR-0023-c1-p-feature-vector-without-r.md), [fechamento](../../docs/c1_final_closure_ptbr.md)). A C2 não foi iniciada.

Base local: main, HEAD `1085c4e990ef7c0777450e3451a125c0ff5894c5`. A direção científica é regressão logística P, com Jev e Qwen3 14B como comparadores. K-Means e Transformer saíram do escopo, e a plataforma demonstrativa fica para depois da publicação. A autorização de supervisão derivada de Haiku é posterior e independente.

## Matriz única de aprovação

| Gate | Estado | Regra ou decisão |
|---|---|---|
| A | Aprovado | Grão estudante × tentativa original × subject. O exercício canônico é uma identidade reutilizável, separada da tentativa. Expandir todos os subjects elegíveis e preservar o estado bruto, a rota, a máscara P30 e o outcome primário por subject. Exposição e outcome são dimensões distintas. |
| B | Aprovado pelo pesquisador (29/11/2026) | Registrar exposição P30 confirmada mesmo com outcome ausente. Registrar duração observada válida ou imputada pelo ensaio aprovado se houver associação confirmada ao subject. Reservar atualizações de α, V e R aos outcomes primários observados, conforme tabelas abaixo. Isso evita condicionar recência e tempos à observabilidade de erros e acertos. Uma política só com outcomes reduziria cobertura e vincularia esses históricos ao mecanismo de abstenção. |
| C | Aprovado; R removido de P (29/11/2026) | Aplicar a tabela de disponibilidade abaixo, incluindo R_UNAVAILABLE quando a fronteira não for demonstrável. Isso preserva a diferença entre cold start e ausência estrutural. Um proxy de sessão ampliaria cobertura com risco de misturar unidades pedagógicas e estados temporais. |
| D | Aprovado pelo pesquisador e revalidado | Segundos por tentativa. Substituir negativos pela média global válida de treino. Preservar nulos originais e proveniência. Compartilhar o valor efetivo entre subjects sem dividir. |
| E | Aprovado (29/11/2026) | Ordenação por estudante e dias exatos. Ordem de origem serve à serialização. Empates sem precedência comprovada e linhas irmãs usam o mesmo estado pré-lote. Atualizações ocorrem após o fechamento. |
| F | Aprovado pelo pesquisador (29/11/2026) | Taxa bruta primária, correção histórica apenas na sensibilidade, com regra de transições identificáveis abaixo. A restrição reduz cobertura onde a ordem é ambígua e evita criar alternância pela ordem de armazenamento. |

Fontes de aprovação e distinção de propostas: [especificação canônica P](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) e [C0.6.4, decisões da C1](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48). A última página registra A e o grão de D como decididos e solicita aprovação de B, C e F. A instrução do pesquisador nesta execução reafirma a imputação, α e o escopo científico.

## B · Transições propostas

Uma exposição confirmada exige tentativa real no inventário válido, subject elegível P30, vínculo pedagógico auditável entre prompt/tentativa e subject, e ausência de quarentena estrutural ou disputa sobre o próprio vínculo. Um candidato sem evidência suficiente não atualiza o estado. Ambiguidade no outcome pode coexistir com exposição confirmada. NP5, abstenções e estados sem outcome conservam sua proveniência. O rótulo primário usa 0 para acerto e 1 para erro. As condições de duração e outcome se combinam.

| Situação com exposição confirmada | Última exposição e contador | Soma e contador de duração de T | Outcomes de α e V, e candidatos à atualização de R |
|---|---|---|---|
| Outcome correto | Atualizar | Incluir se válida | Acrescentar 0 |
| Outcome incorreto | Atualizar | Incluir se válida | Acrescentar 1 |
| Sem outcome e sem duração elegível | Atualizar | Conservar | Conservar |
| Duração observada válida, sem outcome | Atualizar | Incluir uma vez | Conservar |
| Duração originalmente ausente | Atualizar | Conservar, mantendo null | Atualizar apenas se houver outcome primário |
| Duração imputada pela política D | Atualizar | Incluir uma vez com proveniência | Atualizar apenas se houver outcome primário |

E* = 1 − 2^(−Δt/h), com Δt em dias desde a última exposição confirmada disponível e h inicial de sete dias. Sem exposição anterior, usar E*=0 e indicador próprio. T é a média aritmética das durações elegíveis anteriores associadas ao subject. Sem duração elegível, manter indisponibilidade de histórico. α = (errors + 5 × pi_train)/(outcomes + 5), com prior exclusivamente de treino e α=pi_train quando outcomes=0. Preservar contadores independentes de exposição, duração, outcome e lições comparáveis. O contrato offline multilabel é independente da atribuição de target_content online.

## C · Disponibilidade proposta de R

| Estado | Regra |
|---|---|
| Fronteiras certificadas e menos de duas lições comparáveis identificadas | R=0 de cold start, com suporte explícito. |
| Par comparável, fronteiras certificadas e atualização causal observável | R=α_depois−α_antes da última lição comparável concluída. Aplicar após fechamento e com outcomes primários observados. |
| Sessões recuperadas sem fronteiras pedagógicas certificadas | R_UNAVAILABLE. |
| Empate impede distinguir estados antes/depois ou ordem de fechamentos | R_UNAVAILABLE para a variação afetada. |

A conclusão de uma lição identificada pode levar o histórico do cold start ao estado disponível quando os pré-requisitos forem satisfeitos. Fronteira incerta tem precedência sobre o fallback de cold start. Um evento sem outcome não cria um delta. Não derivar lições de dia, intervalo ou quantidade de exercícios. As 207.976 sessões recuperadas demonstram identidade e agrupamento, sem comprovar equivalência pedagógica. [Investigação de fronteiras](c1_1_fronteiras_r_20261129.md)

## F · Estimando e empates propostos

Quando n<2, V=0 com suporte exposto. Quando n≥2, V=trocas/m, com m o número de transições válidas. Se m=0, V_UNAVAILABLE. Em ordem total n outcomes têm n−1 transições. O primeiro outcome permanece no histórico e não conta como transição por si.

No SLAM, usar os grupos não vazios de outcomes primários por estudante/subject e dias exatos. A proposta conservadora aceita a fronteira entre dois grupos consecutivos apenas se ambos têm um único outcome ou se existe uma prova externa de quais duas tentativas são vizinhas e da sua precedência. Atualmente o SLAM auditado não fornece essa prova para desempates. Não contar transições internas de grupos ambíguos, transições com extremidades indeterminadas ou pontes que pulem tais grupos. Guardar n e m, incluindo os outcomes empatados em n. Exposições sem outcome não entram no fluxo de outcomes. O mesmo lote pode atualizar contagens de α após fechar.

A sensibilidade histórica do M3 é V_corrigido=V−2p(1−p), p=errors/n sem suavização, com o mesmo V bruto, n e m e convenção de cold start. Para m=0 e n≥2, também indisponível. A correção usa uma referência Bernoulli, e sob ordem parcial o subconjunto de transições pode ser seletivo e a taxa global p não precisa representar seus extremos. A fórmula não corrige a evidência fraca de sequências curtas. [Comparação histórica e matemática](c1_1_v_alternancia_20261129.md)

| Outcomes sintéticos | n | m | Trocas | V | Sensibilidade |
|---|---:|---:|---:|---:|---:|
| 0000 | 4 | 3 | 0 | 0 | 0 |
| 1111 | 4 | 3 | 0 | 0 | 0 |
| 0101 | 4 | 3 | 3 | 1 | 0,5 |
| 0011 | 4 | 3 | 1 | 1/3 | −1/6 |
| 0 | 1 | 0 | 0 | 0 | 0 |
| 01 | 2 | 1 | 1 | 1 | 0,5 |
| 0 → {0,1} → 1 | 4 | 0 | 0 | indisponível | indisponível |
| 0 → 1 → {0,1} → 0 | 5 | 1 | 1 | 1 | 0,52 |

## Evidência temporal e duração

G5 contou 332.068 empates com tentativa retida anterior em 533.823 pares comparáveis, publicados sobre 535.638 tentativas. G6.8 somou 394.147 flags herdadas para as mesmas 535.638 tentativas, pois o predecessor na fonte podia não estar retido. A diferença é 61.636 predecessores retidos com outro valor e 443 primeiras tentativas retidas com flag. Planos de leitura pré-lote e aplicação pós-lote valem para cada tentativa e todos os subjects irmãos. Os dados brutos da resposta atual, tempos atuais e outcomes futuros ficam fora da consulta pré-evento. [Auditoria temporal](c1_temporal_observation_contract_audit_20261129.md)

O ensaio D mantém 15 chaves autorizadas: 14 de origem TRAIN e uma DEV. Policy B autoriza pelo split do estudante, e a correspondência completa de tentativa, estudante, proveniência e rank identifica a tentativa DEV como treino legítimo. A média é 14.340.321/522.827 segundos, com 12.796 nulls intactos. O agregado M1 cobre 17 negativos no TRAIN do provedor e dois no DEV. Três do TRAIN e um do DEV ficam fora da projeção autorizada. Sem índice seguro que identifique esses casos e seus critérios de exclusão, a investigação individual exigiria percorrer arquivos que misturam partições. A divergência fica delimitada por população e não exige corrigir o ensaio. [Rastreabilidade C1.1](c1_1_investigacao_contratual_20261129.md)

QA independente: consulta SQLite imutável com verificação do hash do banco, whitelist Policy B e G1 treino. Foram reconciliados 535.638 eventos de 1.815 estudantes, o conjunto completo de chaves negativas, o valor DEV, a soma dos tempos, o denominador e os nulls. A comparação do CSV com a média decimal e o hash manifestado foi feita sem gravar dados. SHA-256 do [manifesto de duração](/C:/Users/leand/projects/BuildArticle/data/processed/m1_1_c1_1/restricted/manifest.json) `1458e3d240418cec115c08dd18103b2fdedf872893755d8ebe7700f9ecb38ae1`. SHA-256 do [CSV derivado](/C:/Users/leand/projects/BuildArticle/data/processed/m1_1_c1_1/restricted/negative_duration_overlay.csv) `7e630705548089422cf14cb472b366b89854b7eae534c66407007523ab7af7a6`.

## Decisões do pesquisador e condicionante de R (29/11/2026)

O pesquisador aprovou C1-B e C1-F tal como descritos acima e aprovou a regra operacional de C1-C: R é a variação de α entre lições comparáveis. `R_UNAVAILABLE` se aplica quando não há fronteira pedagógica certificada ou quando um empate impede identificar os estados. R=0 fica reservado ao cold start legítimo, com fronteiras certificadas e menos de duas lições comparáveis. A indisponibilidade nunca é convertida em zero, e não se criam novas definições de lição nem aproximações temporais.

Aprovar a definição matemática não aprova a permanência de R em P. Essa permanência ficou condicionada a uma auditoria quantitativa de disponibilidade, feita antes do congelamento da C1 e do início da C2. A [auditoria C1-R](c1_r_availability_audit_20261129.md) mostra que, pela regra aprovada, **0 de 1.291.189** posições de treino P30 têm R disponível. Não há fronteira certificada no SLAM, então todas são `R_UNAVAILABLE_NO_BOUNDARY`, e o cold start também não ocorre. Tetos contrafactuais não aprovados, que tratam sessões `lesson` do provedor como certificadas, chegariam a 96,1% (H1) ou 46,1% (H2). Mesmo nesses tetos, a disponibilidade seria dominada por R=0 nos subjects raros e a exclusão seria seletiva.

Consequências de cada escolha:

- **Manter R.** Com a regra aprovada, a cobertura no treino é de 0%, o coeficiente não é identificável e usar apenas linhas com R disponível eliminaria toda a população. Manter R só faz sentido com uma decisão separada que certifique fronteiras, o que exige nova versão e nova auditoria.
- **Remover R de P.** P passa a `[α, E*, V, T]` e as 1.291.189 posições, 1.815 estudantes e 22 subjects são preservados. A mudança precisa de versão na especificação canônica. R fica registrado como extensão que depende de fronteiras certificadas, por exemplo os logs de lição da plataforma, e a hipótese de sinal por lição deixa de ser testável offline nesta publicação.

A auditoria recomendou remover R.

**Decisão final (29/11/2026).** O pesquisador autorizou o encerramento da C1 com a remoção de R da função P. O vetor canônico passa a `X_P = [alpha, E*, V, T]`. A fórmula de α não muda. R fica documentado como extensão futura condicionada a logs com fronteiras pedagógicas certificadas, e nenhum substituto será procurado. O contrato está congelado em `buildarticle.data.c1.contract` e em `data/manifests/c1_contract_v1.json`. Nenhum outcome reservado foi acessado e nenhuma feature real foi calculada.
