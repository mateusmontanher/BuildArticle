# C1.1 · Fronteiras de aprendizagem e R

## Evidência da fonte

O SLAM usa um identificador anonimizado de sessão nos primeiros oito caracteres do ID do token, dois caracteres para o índice do exercício e dois para a posição do token. Sessões `lesson` introduzem material e também podem revisar material anterior. `practice` revisita material e `test` representa um miniquestionário que pode dispensar uma habilidade. A documentação primária descreve o agrupamento e as modalidades, sem expor um evento de fechamento pedagógico comparável ao da plataforma. [Documentação SLAM](https://sharedtask.duolingo.com/2018) · [Artigo dos organizadores](https://sharedtask.duolingo.com/papers/settles.slam18.pdf)

No projeto, o ID nativo de dez caracteres identifica a tentativa de origem. `event_id` é seu código reversível. O hash do item canônico representa o exercício reutilizável, e pode reaparecer em tentativas distintas. `session_type` é a categoria do cabeçalho. O campo explícito `session_id` da G6.7 está vazio em 535.638/535.638 eventos porque o materializador procura um campo do cabeçalho. G6.8 reporta corretamente a ausência naquela coluna. O ID é recuperável de todos os prefixos. `original_event_order` é a posição no fluxo do aluno antes dos filtros, `replay_order` é a posição dentro das tentativas retidas e o índice no ID ordena os exercícios retidos na sessão. `days_original` preserva a coordenada relativa com precisão de até três casas, constante em cada sessão, e `time` mede segundos para responder à tentativa inteira. Logo, `time` não informa o início e o fim da sessão. A flag `tied_with_previous` vem do predecessor anterior ao filtro. [Auditoria C1](c1_temporal_observation_contract_audit_20261129.md) · [Parser e DDL G6.7](../../src/buildarticle/data/c064/g6/g67.py)

## Reconstrução verificada

Somente os **1.815 estudantes Policy B**, identificados com a whitelist congelada. A recuperação dos IDs percorreu a projeção original autorizada e verificou o prefixo por ida e volta com a chave de evento de G6.7. Agrupando por ID original de sessão, foram reproduzidas **207.976 sessões**, com 163.164 `lesson`, 41.885 `practice` e 2.927 `test`. Não houve colisões entre estudantes, tipos ou proveniências do provedor, inversões de índice, múltiplas coordenadas por sessão ou segmentos não contíguos na ordem das tentativas retidas.

| Exercícios retidos | lesson | practice | test | Total |
|---:|---:|---:|---:|---:|
| 1 | 37.194 | 9.609 | 508 | 47.311 |
| 2 | 51.056 | 17.475 | 1.167 | 69.698 |
| 3 | 36.326 | 8.342 | 583 | 45.251 |
| 4 | 19.337 | 3.340 | 295 | 22.972 |
| 5 | 15.017 | 2.202 | 182 | 17.401 |
| 6 | 2.910 | 538 | 112 | 3.560 |
| 7 | 1.045 | 258 | 73 | 1.376 |
| 8 | 263 | 109 | 5 | 377 |
| 9 | 14 | 7 | 2 | 23 |
| 10 | 2 | 5 | 0 | 7 |

Em 63.333 sessões o primeiro índice retido é superior a 01 e em 38.272 há lacuna interna de índices. Os grupos podem se sobrepor. Ausência de lacuna visível não certifica completude no fim. Cinco exercícios retidos ocorrem em 15.017/163.164 sessões do tipo `lesson`, e o tamanho por si só não certifica equivalência. Das 332.068 transições empatadas entre tentativas retidas do mesmo estudante, 4.406 cruzam IDs de sessão. Em 1.835 grupos estudante × dias exatos há sessões múltiplas, totalizando 16.050 tentativas, com até 13 sessões por grupo. Isso impede tratar a ordem física entre inícios e fechamentos como precedência de disponibilização observada. O manifesto isolado inclui a distribuição por tipo e tamanho e o relatório técnico descreve a reprodução.

## Alternativas e consequências

| Alternativa | Contrato offline | Consequência online |
|---|---|---|
| Usar sessões originais comprovadamente válidas | Admitir `lesson` somente com evidência de unidade pedagógica comparável, fechamento conhecido e possibilidade de determinar os dois estados de α. Os dados atuais comprovam o agrupamento, mas deixam esses critérios incompletos. Um subconjunto pode ser seletivo em modalidade e cobertura. | A plataforma tem lição operacional explícita. Validar a transferência dos coeficientes ajustados com eventual proxy SLAM para as lições da plataforma. |
| Reconstrução determinística a partir de IDs | Recupera o agrupamento e a ordem interna dos itens observados. Não recupera exercícios excluídos, marca de conclusão ou relação de disponibilidade entre sessões empatadas. Serve como evidência e, se aprovado, como proxy de sensibilidade rotulado. | Usar o `lesson_id` e o fechamento de origem da própria plataforma. Evitar transportar pressupostos sobre índice ou escopo da sessão SLAM. |
| Indisponibilidade estrutural | Usar `R_UNAVAILABLE` para unidades sem fronteira comparável. Qualquer tratamento numérico ou escolha de modelo posterior exige versão e aprovação. | Fechamento real da lição pode disponibilizar R. Modelar explicitamente a diferença de disponibilidade entre treino histórico e execução online. |

Recomendo aprovar `R_UNAVAILABLE` quando a fonte não sustentar a fronteira e tratar a sessão recuperada como evidência para sensibilidade futura, se autorizada. Reservar `R=0` para falta de par comparável entre lições identificadas, separando esse estado de uma variação observada igual a zero. Manter `R = α_after_lesson − α_before_lesson`; α permanece independente de R e usa a equação aprovada, inclusive quando a fronteira é indisponível. Nenhuma lição foi fabricada por dia, tamanho ou intervalo e nenhuma variação foi calculada. [Especificação canônica e ciclo online](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e) · [Gate C1-C](https://app.notion.com/p/4225ccb50fb88109897bd334da760a48)
