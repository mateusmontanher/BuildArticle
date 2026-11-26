# C0.6.4 G5.2-R — Resolução da partição e elegibilidade preliminar de subjects (relatório)

Execução: 2026-11-26 (UTC; 2026-11-25/26 no horário local). Commit inicial `7f19ddb`. Status: **COMPLETE**.
Manifesto de execução: `data/manifests/c064_g52r_partition_and_eligibility_manifest.json` (impressão digital
semântica `548d2558a70a3471cb5cfbc0ecad19b31059b34664d52f608a47cf1837f3cc64`). Escopo: somente fonte e metadados. Nenhum outcome, label de token, resposta, tradução
de referência, linha de aluno de validação/teste ou unidade da população B foi lido. Nenhum modelo foi treinado e
não houve processamento semântico externo.

## A. Veredito

A G5.2-R está **COMPLETE**. Cada item da Definition of Done é verificado no manifesto de execução por checagens
diretas nas fontes e pelas checagens da QA independente que o cobrem.

| # | Item da Definition of Done | Evidência | Situação |
|---|---|---|---|
| 1 | Contradição da partição investigada | `partition_contract_reconciliation.json`, `partition_decision_package.md`, auditoria de acesso a outcomes (14 estágios, 7 riscos residuais) | OK |
| 2 | Política de partição aprovada | Gate 1: Política B; protocolo `APPROVED_POLICY_B`; sha256 do registro do Gate 1 confere | OK |
| 3 | Implementada e verificada de forma independente | invariantes 14/14, rollback-check PASS, 0 alunos e 0 eventos movidos; QA P.01–P.30 PASS | OK |
| 4 | Evidência G5 recalculada | 49.059 células, 1.666 alteradas, 0 sem explicação; controle 25/25 byte a byte; QA ST.*, R.20, R.21 | OK |
| 5 | Artefatos de elegibilidade atuais | registro de obsoletos: 0 STILL_STALE, 0 PENDING_PHASE5; dependências da fase 5 apontam para o protocolo atual | OK |
| 6 | 38 subjects com disposição | 38 disposições; 22 + 5 + 9 + 0 + 2 = 38; QA R.16 | OK |
| 7 | Política preliminar aprovada | Gate 2 aprova a impressão digital do rascunho `36b2f237…`; sha256 do registro confere; QA R.14, R.15 | OK |
| 8 | Versionada e congelada | `PRELIMINARY_FROZEN`, impressão digital `d4c76ae1…`; QA R.12, R.13, R.18, SCI.05 | OK |
| 9 | QA independente PASS | 126/126 | OK |
| 10 | Portões de qualidade PASS | mypy, pytest, ruff, `uv lock --check` com saída 0 | OK |
| 11 | Documentação reflete as decisões | ADR-0022 Accepted; documento de implementação; este relatório | OK |
| 12 | População B e outcomes intocados | QA A.10, S0.03, SCI.01–SCI.06, RES.01–RES.10, C63.01–C63.04 | OK |

**Status COMPLETE não significa** elegibilidade supervisionada definitiva, suporte de outcomes por subject,
ausência comprovada de vazamento ou autorização de treino (seção G).

## B. Resolução da partição

**A contradição.** A cláusula 9.3 do contrato G1 ("não reclassificar como treino alunos de partições reservadas do
provedor") foi lida pela G5 no nível do evento. Nessa leitura, os 114.688 eventos `dev`/`test` do provedor de
alunos do treino do projeto não poderiam ser de treino. Isso contradiz a ADR-0014, decisão 1 ("todas as partições
oficiais de um aluno seguem o aluno").

- **Diagnóstico (fase 1):** a contradição é de interpretação, não de texto nem de implementação. A cláusula fala de
  alunos. No SLAM `en_es` nenhum aluno é reservado pelo provedor: todo aluno de treino tem eventos no arquivo
  `train` do provedor.
- **Ordem temporal:** as partições do provedor são fatias cronológicas das mesmas trajetórias. Nos 1.815 alunos de
  treino houve 0 decréscimos de `days`; 48 alunos empatam no dia da fronteira train→dev e 45 na fronteira dev→test.

**Políticas comparadas** (pacote de decisão da fase 1):

| Política | Eventos de treino | Alvos de avaliação | Isolamento por aluno |
|---|---|---|---|
| A1: provedor estrito | 420.950 (78,6%) | 23.767 de 221.725 (10,7%), sem cold start | sim |
| A2: temporal dentro do aluno | 420.950 | 58.134 + 56.554, já decodificados | não |
| A3: benchmark do provedor | 595.100 (projetado) | 81.823 + 80.440 | não; exige a população B |
| **B: split-v1, trajetória completa** | **535.638** | **147.804 + 73.921** | **sim** |
| C: B + estratos do provedor + rodada de sensibilidade | 535.638 (+ 420.950) | como B, por estrato | sim |

Sob a A1, `tense_aspect.future_reference` perderia 77% dos eventos e `tense_aspect.past_simple` 55%, contra 21,4%
no total: a perda remove conteúdo do fim do curso, não uma amostra aleatória.

**Decisão (Researcher Gate 1).** O pesquisador aprovou a **Política B**, e não a C recomendada pelo agente:

- `split-v1` sem alteração (70/20/10 por aluno, semente 20261119; `en_es` com 1.815 / 519 / 259 alunos);
- partição do provedor (`original_split`) mantida só como metadado de proveniência;
- sem relatório estratificado obrigatório e sem rodada de sensibilidade só com o `train` do provedor;
- guarda de outcomes do M1 aprovada;
- emenda à cláusula 9.3 registrada na ADR-0022.

**Implementação (fase 2).** Protocolo `c064-partition-protocol-v1`, impressão digital semântica `82fa25f5…aa8e7d`:

- 0 alunos e 0 eventos movidos; 535.638 = 420.950 + 58.134 + 56.554; 757.363 eventos no total;
- invariantes I1–I6: 14/14 PASS;
- rollback sem restauração de dados: o protocolo é uma camada aditiva e o rollback consiste em marcar o manifesto
  v1 como SUPERSEDED.

**Interrupção e retomada.** A primeira execução parou na fase 3 por limite semanal de uso da conta (HTTP 429).

- O commit `766a7c2` guarda o checkpoint PARTIAL (fases 0–2).
- O rascunho interrompido do Agente D foi posto em quarentena (`recompute_PARTIAL_agentD.py.txt`, não importável).
- Antes de qualquer execução, o rascunho foi revisado: decisão **REPAIR**, com 16 achados. Dois eram bloqueantes:
  faltava `outcome_audit()` e faltavam a grade de sensibilidade e a monotonicidade.
- Só o módulo corrigido foi executado.

**Remediação dos riscos residuais (R2, R3; autorização limitada do pesquisador).**

- Inventário de fontes com outcomes: 20 fontes registradas, 56 arquivos em disco (41 sem stubs AppleDouble).
  Antes, 32 arquivos reais estavam sem guarda; agora os 56 são recusados por `guard_c064_path`.
- Foi criado o tripwire de execução `outcome_guard.outcome_audit()`, com 63 testes novos.
- A guarda atua **somente no nível da aplicação**. Não há isolamento no nível do sistema de arquivos: shell, editor,
  subprocesso ou extensão C ainda conseguem ler os arquivos registrados.

**Adjudicação do C0.6.3.** O bundle de revisão C0.6.3 (`m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip`) continha outcomes
linha a linha de 5 alunos.

- Distribuição por split: 2 de treino (12 eventos), 2 de validação (11) e 1 de teste (7). Dos 5, 3 alunos (18
  eventos) são de validação ou teste.
- Na seleção `en_es` da C0.6.4: 1 aluno de validação, com 6 eventos.
- O sha256 do bundle original não mudou: `9e4de48e…13d1`. Foi gravada uma substituição sanitizada: `4ffc91b9…a2a`.
- Não se sabe se alguém viu as linhas. Elas não foram usadas em nenhuma decisão.
- **Decisão do Gate 2:** divulgar e manter o aluno em validação (1/519 alunos, 6/147.804 eventos). A Política B
  não muda.

## C. Evidência estatística atualizada

- **Controle:** o código da G5 rodado sobre o snapshot anterior à G5.1-R reproduz byte a byte as 25 tabelas
  históricas da G5. Logo, código, entradas e população não mudaram.
- **G5 → G5.2-R:** 23 tabelas, 49.059 células comparadas, 1.666 alteradas, **0 sem explicação**.
- **Atribuição das mudanças:** 1.269 em pares com um subject remediado, 251 em agregados de corpus, 98 diretas no
  subject remediado, 30 em co-rótulos de prompts revisados e 18 na confiabilidade retrospectiva.
- **Remediação × partição:** todas as mudanças vêm das 144 revisões de remediação (136 da G5.1-R e 8 da G5.1-R.1).
  A contribuição da partição é **0**: Política B, mesma população de 535.638 eventos e nenhum aluno movido.
- **Subjects com mudança:** só os dois remediados.
  - `pronouns.formal_informal_address@SLAM`: +35 prompts (597 no total), +62 itens (1.091), +3.240 eventos (37.267).
  - `verb_forms.person_number_agreement@STAPLE`: +109 prompts e itens (2.350 no total).
- **Sensibilidade:** 144 células; monotonicidade com 408 comparações e 0 violações.
- **Confiabilidade:** a estimativa citável continua sendo a revisão cega da G5, que mede concordância entre IAs e
  não acurácia: SLAM 91/100 (IC 95% de 83,8% a 95,2%) e STAPLE 92/100 (85,0% a 95,9%). Os valores retrospectivos
  (92/100 e 95/100) **não são independentes**, porque o lado de produção foi corrigido a partir da própria revisão.

## D. Elegibilidade

Os cenários A/B/C usam as definições da G5 sem alteração. Contagens: treino / compartilhado / só SLAM / só banco /
revisão semântica / suporte insuficiente.

| Cenário | G5 histórico | (i) flags da G5 | **(ii) reavaliado** | (iii) mecânico |
|---|---|---|---|---|
| A_permissive | 35/29/6/3/0/0 | 35/29/6/3/0/0 | 35/29/6/3/0/0 | 35/29/6/3/0/0 |
| **B_intermediate** | 26/21/5/9/1/2 | 26/21/5/9/1/2 | **27/22/5/9/0/2** | 27/22/5/9/0/2 |
| C_conservative | 13/7/6/18/3/4 | 13/7/6/18/3/4 | 13/7/6/18/3/4 | 14/8/6/18/2/4 |

**Recomendado e aprovado.** O cenário recomendado foi o **B_intermediate** com a entrada **(ii)**, e o Gate 2 o
aprovou com essa mesma entrada.

- Limiares: ≥ 100 alunos com ≥ 5 exposições em ≥ 3 dias ativos; ≥ 25 exercícios STAPLE para o banco.
- O cenário bloqueia só SEMANTIC_REVIEW_REQUIRED.
- Entrada (ii): `formal_informal_address@SLAM` e `person_number_agreement@STAPLE` ficam com MINOR_CONCERNS.
- Por que B e não A ou C:
  - A acrescenta 8 subjects de treino quase sem ganho de cobertura (93,572% contra 93,568% dos eventos), e seu
    subject mais fraco tem 0 alunos com suporte longitudinal;
  - C perde 11,7 pontos de cobertura compartilhada de eventos e bloqueia MINOR_CONCERNS com base em evidência fraca.

**Incluídos e excluídos** (B, entrada ii):

- **CANDIDATE_SHARED (22).** infinitive_gerund_complements, articles, demonstratives, possessives,
  quantity_expressions, formulaic_expressions, numbers_dates_time, imperative, negative_polarity_words,
  sentential_negation, plural_formation, place_time_direction, verb_governed, object_pronouns,
  reflexive_constructions, subject_pronouns, wh_questions, yes_no_questions, past_simple, present_progressive,
  present_simple, person_number_agreement.
- **CANDIDATE_SLAM_ONLY (5).** attributive_adjective, gender_number_agreement, preposition_article_contraction,
  formal_informal_address, copula_selection.
  - `attributive_adjective` fica fora da lista compartilhada pela decisão congelada da taxonomia v2.1.
  - Os outros quatro são específicos do espanhol.
- **BANK_ONLY (9).** Têm suporte longitudinal insuficiente no SLAM, mas suporte no banco STAPLE:
  - connectors (65 alunos);
  - existential_constructions (6);
  - conditional_hypothetical (25);
  - modal_verbs (84, perto do limiar);
  - comparison_degree (3);
  - future_reference (7);
  - past_imperfective (27);
  - present_perfect (18);
  - passive_voice: 0 exposições no SLAM e 70 exercícios no STAPLE. Foi aceito como BANK_ONLY no Gate 2.
- **INSUFFICIENT_SUPPORT (2).** relative_clauses (0 alunos; 21 exercícios STAPLE, abaixo de 25) e subjunctive
  (0 alunos; sem banco em inglês).

**Subjects remediados.**

- `formal_informal_address`: na G5 estava SEMANTIC_REVIEW_REQUIRED e ficava fora do B; agora é candidato de treino
  só SLAM.
- `person_number_agreement`: na G5 era só SLAM no B; agora é compartilhado.
- As duas mudanças vêm da entrada de confiabilidade. A remediação sozinha não moveu nenhum subject através de
  limiar algum.
- **`Habías`:** fica sem rótulo, porque prevalece a exclusão do mais-que-perfeito. O registro é só um
  esclarecimento de definição, e as revisões continuam 145.

**Limitações registradas na política.** Sob o B:

- 18 subjects de treino têm risco HIGH de atribuição multilabel;
- `tense_aspect.past_simple` tem exposição concentrada: os 10% de alunos mais ativos somam 96% das exposições;
- 4 subjects de treino estão perto do limiar.

**Dependências da G6/G7.** A política congelada não estabelece:

- elegibilidade supervisionada definitiva;
- suporte suficiente de outcomes corretos/incorretos por subject;
- autorização de treino.

Continuam pendentes: o método de atribuição de outcomes multilabel, a verificação do suporte de outcomes por
subject e a avaliação no nível de modelo.

## E. Reconciliação de artefatos

- **Registro de obsoletos da G5.1-R.1 (55 linhas, 41 STALE na origem):**
  - 24 REGENERATED;
  - 7 SUPERSEDED;
  - 23 HISTORICAL_ONLY;
  - 1 DEFERRED_WITH_JUSTIFICATION;
  - **0 STILL_STALE e 0 PENDING_PHASE5.**
- **Insumos da decisão:** os 17 insumos da decisão de elegibilidade estão CURRENT.
- **Dependências:** as das fases 3 e 5 apontam para os fingerprints atuais de anotação, protocolo, taxonomia e
  store.
- **Manifestos:** o manifesto de rascunho da política foi preservado. O congelado difere do rascunho só em
  `status` e `researcher_approval` (QA R.13).
- **Inconsistências registradas, sem alteração dos artefatos:**
  - Os registros literais do Gate 2 e da autorização residual dizem "2026-11-27". Os timestamps dos commits e da
    aprovação (`2026-11-26T02:44:42Z`) mostram que tudo ocorreu em 2026-11-26 (UTC).
  - O manifesto congelado mantém, herdados do rascunho, os campos `freezable_only_with` ("nothing is frozen here")
    e `open_researcher_decisions`. As decisões estão respondidas em `researcher_approval`.

## F. QA independente, fingerprints e portões

**QA independente (Agente F).** Resultado: **126/126 PASS**, com 0 falhas.

- O verificador usa só a stdlib e recalcula tudo a partir de split-v1, dos metadados de treino da G1, do mapa do
  banco STAPLE, do store (`mode=ro`) e da taxonomia v2.1.
- Ele não importa nenhum módulo de fase.
- Houve 3 correções de regra documentadas antes da execução oficial (R.09, R.21, SAN.01).
- O store ficou com sha256 `c9af18ea…4303` antes e depois.

| Fingerprint | Valor |
|---|---|
| baseline | `52505f9d051ef873cf95c222eec51e213ea18545cbae0f830f919b6e633a1a09` |
| store (físico) | `c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303` |
| A1 / A2 registros | `ae0485ab…d073e` / `0fb13b65…4272c` (145 revisões) |
| banco lógico | `38bc173b3b537be87708935cdd08c03d044118ced6adff39f1d615f3b4d2e928` |
| taxonomia v2.1 | `0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081` |
| split-v1 csv / json | `6f86705c…491db` / `429e318e…70388` |
| manifesto G1 | `5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3` |
| protocolo de partição v1 | `82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d` |
| política preliminar (congelada / rascunho) | `d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1` / `36b2f23707d7ee2ee77145259b6239166d2ec3aa378aae01b9a6187657805fb8` |
| evidência da fase 3 / membros da fase 5 | `0c0dc901…7ba74` / `ede2e78b…c3509` |

**Portões de qualidade:** mypy --strict sem problemas em 409 arquivos; pytest com 1.599 aprovados; ruff limpo;
`uv lock --check` OK.

**Escopo do mypy.** O `pyproject` define `[tool.mypy] files = ["src", "tests", "scripts"]`, então `mypy --strict`
sem argumentos verifica 409 arquivos.

- Eram 408 antes do verificador `verify.py` e 393 na G5.1-R.1.
- Os 310 relatados na execução interrompida vieram de passar `src` explicitamente.
- O escopo não diminuiu.

## G. Próximo gate

- A G6 está **metodologicamente pronta apenas no sentido de que os pré-requisitos da G5.2-R foram cumpridos**:
  partição aprovada e verificada, evidência atualizada, política preliminar congelada e QA PASS.
- A G6 **não está autorizada**. Ela exige autorização própria do pesquisador para:
  - qualquer acesso a outcomes, que continua sujeito às regras de isolamento da ADR-0022;
  - qualquer processamento semântico externo.
- Continuam valendo:
  - população B DEFERRED;
  - G7 não iniciada;
  - nenhum isolamento no nível do sistema de arquivos;
  - os agregados de outcome de alunos de validação/teste já vistos (R1) não podem ser retirados.
- **Afirmações permitidas:** benchmark longitudinal personalizado derivado do SLAM e disjunto por aluno, não
  comparável com a competição SLAM 2018.
- **Afirmações não permitidas:** que o protocolo é livre de vazamento, ou que os outcomes `dev`/`test` do provedor
  nunca foram decodificados.

## H. Custo e Git

**Custo:**

- Custo monetário incremental de **US$ 0**.
- Todo o trabalho dos agentes rodou na assinatura do pesquisador.
- Nenhuma chamada de modelo para classificação na G5.2-R e nenhuma API paga.
- Nenhuma transmissão externa de dados.

**Commits locais (sem push):**

| Commit | Conteúdo |
|---|---|
| `766a7c2` | fases 0–2 (checkpoint PARTIAL após a interrupção) |
| `a0a2623` | remediação residual de acesso a outcomes |
| `0e5bad3` | fases 3–4 |
| `17c60f3` | fase 5 (PROPOSED_NOT_FROZEN) |
| `a09f921` | congelamento do Gate 2 |
| `e013b45` | verificador da QA independente |

A documentação, o manifesto de execução e o bundle
(`data/reports/m1_1_c064_G52R_PARTITION_AND_ELIGIBILITY_BUNDLE.zip`, fora do git) vêm no commit final. O tamanho e
o SHA-256 do ZIP ficam no bloco `bundle` do manifesto de execução, porque um relatório não pode conter o hash do ZIP
que o contém. A seção §20C do Notion é atualizada pelo orquestrador.
