# C1-R · Auditoria de impacto da disponibilidade de R

**29/11/2026 · Policy B treino · diagnóstico somente leitura**

**Resolução (29/11/2026):** o pesquisador decidiu **remover R da função P** e encerrar a C1 com `X_P = [alpha, E*, V, T]` (ADR-0023). O texto abaixo preserva o diagnóstico tal como foi submetido.

**Status original: `DIAGNOSTIC_COMPLETE · AWAITING_RESEARCHER_DECISION`.** A C1 não está COMPLETE, e a C2 continua sem autorização. Nenhum valor de R, α ou de outra feature foi calculado, nenhum dataset de features foi materializado e nenhum modelo foi treinado.

## 1. Pergunta e resposta curta

O pesquisador aprovou a definição operacional de R (C1-C) e condicionou sua permanência em P à quantidade de valores indisponíveis. A pergunta era: **quantas observações de treinamento realmente podem utilizar R?**

**Pela regra aprovada, nenhuma: 0 de 1.291.189 posições (0%).** Todas recebem `R_UNAVAILABLE_NO_BOUNDARY`. O SLAM permite recuperar sessões do provedor, mas não tem fronteira pedagógica certificada ([C1.1 · fronteiras](c1_1_fronteiras_r_20261129.md)). Pela regra aprovada, a fronteira incerta prevalece sobre o cold start. Por isso, também não existe cold start legítimo (R=0) nesta população.

Esse resultado decorre da regra, sem depender da simulação. Para medir o que uma futura certificação poderia oferecer, o script também calculou dois **tetos contrafactuais**, H1 e H2. Eles não foram aprovados, não definem lição e não podem ser usados como feature. Servem apenas para mostrar o máximo que se ganharia se o pesquisador certificasse, em outra etapa, algum tipo de sessão.

## 2. População e acesso

- Partição de treino Policy B: 1.815 estudantes e 535.638 tentativas. A whitelist congelada foi reconciliada evento a evento (estudante, proveniência, rank) antes de qualquer leitura de conteúdo.
- Máscara de observabilidade da G6.8: `primary_y IS NOT NULL`.
- Máscara P30 congelada da G7, eixo `TRAIN_PRIMARY`, com os 22 subjects incluídos.
- **Posição de previsão:** estudante × subject × tentativa com outcome primário observado e subject P30, num total de **1.291.189 posições**, 34.249 históricos estudante × subject, 1.815 estudantes e 22 subjects. Isso reconcilia com o impacto G7 (1.291.189, sendo 110.244 erros).
- **Exposições P30 sem outcome:** 62.932, de um total de 1.354.121 candidatos. Elas não são posições, mas contam como evidência de que uma lição envolveu o subject.
- O banco G6.7 contém apenas o treino Policy B e foi aberto com `mode=ro&immutable=1`, `query_only=ON` e temporários em memória. Nenhuma linha de validação, teste ou DEV de projeto foi acessada. Manifestos e dados canônicos permaneceram intactos.

## 3. Regra de classificação

Para cada posição, só entram no histórico as sessões do mesmo estudante cuja coordenada `days` exata é **estritamente anterior** à do alvo. Uma sessão no mesmo instante do alvo pertence ao mesmo lote pré-evento e ainda não está fechada (C1-E).

**A0 · regra aprovada.** O SLAM não traz nenhuma fronteira certificada, então toda posição recebe `R_UNAVAILABLE_NO_BOUNDARY`.

**H1 e H2 · tetos contrafactuais.** H1 trata como certificada toda sessão do provedor com `session=lesson` (163.164 sessões). H2 certifica apenas as 87.920 sessões `lesson` sem indicadores visíveis de observação parcial, ou seja, com primeiro índice retido 01 e sem lacuna interna. As demais sessões `lesson` contam como fronteira incerta.

Nos tetos, uma lição identificada para (estudante, subject) é uma sessão `lesson` fechada antes do alvo e com pelo menos uma observação P30 desse subject. As regras abaixo são aplicadas em ordem:

| Ordem | Condição | Estado |
|---:|---|---|
| 1 | A lição identificada mais recente não é certificada | `R_UNAVAILABLE_NO_BOUNDARY` |
| 2 | Há menos de duas lições certificadas e existe alguma incerta | `R_UNAVAILABLE_NO_BOUNDARY`, pois a fronteira incerta prevalece sobre o cold start |
| 3 | Há menos de duas lições certificadas | `R_COLD_START_ZERO` |
| 4 | A última lição divide sua coordenada `days` com outra sessão do estudante | `R_UNAVAILABLE_TIED_ORDER` |
| 5 | A última lição não tem outcome primário observado do subject, logo não gera delta | `R_UNAVAILABLE_INSUFFICIENT_TRANSITIONS` |
| 6 | Nenhuma das condições anteriores | `R_COMPUTABLE` |

A regra aprovada deixou um ponto em aberto: se uma lição com exposição, mas sem outcome, conta como "lição comparável". Na variante principal, ela conta. Na variante de sensibilidade, só contam as lições com outcome. No H1, isso altera a disponibilidade de 96,08% para 97,81%. No H2, de 46,05% para 46,88%. Nenhum caso ficou fora das cinco categorias.

## 4. A · Cobertura global

**Regra aprovada (A0)**

| Indicador | Contagem | Percentual |
|---|---:|---:|
| R calculável | 0 | 0% |
| Cold start legítimo (R=0) | 0 | 0% |
| R indisponível (`NO_BOUNDARY`) | 1.291.189 | 100% |
| Total | 1.291.189 | 100% |

**Tetos contrafactuais (não aprovados)**

| Estado | H1, todas as `lesson` | H2, `lesson` visivelmente completas |
|---|---:|---:|
| `R_COMPUTABLE` | 1.140.868 (88,36%) | 517.307 (40,06%) |
| `R_COLD_START_ZERO` | 99.710 (7,72%) | 77.299 (5,99%) |
| `R_UNAVAILABLE_NO_BOUNDARY` | 0 | 671.757 (52,03%) |
| `R_UNAVAILABLE_TIED_ORDER` | 28.198 (2,18%) | 13.749 (1,06%) |
| `R_UNAVAILABLE_INSUFFICIENT_TRANSITIONS` | 22.413 (1,74%) | 11.077 (0,86%) |
| **Disponível (calculável + cold start)** | **1.240.578 (96,08%)** | **594.606 (46,05%)** |

O H2 é um teto frágil. A lacuna de índice também aparece quando o projeto filtra formatos durante a retenção (somente `reverse_translate` e `reverse_tap` foram mantidos). Por isso, o H2 provavelmente mistura incompletude pedagógica com efeito do filtro. O H1 é o limite superior mais otimista possível com os dados atuais.

## 5. B · Distribuição por subject

Na regra aprovada, todos os 22 subjects têm disponibilidade de 0%. As duas últimas colunas mostram apenas a composição dos tetos.

| Subject | Posições elegíveis | Calculável | Cold start | Indisponível | Disponível | H1 calc. / cold | H2 calc. / cold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `tense_aspect.present_simple` | 297.566 | 0 | 0 | 297.566 | 0% | 95,1% / 2,4% | 43,6% / 2,0% |
| `verb_forms.person_number_agreement` | 284.067 | 0 | 0 | 284.067 | 0% | 91,3% / 2,4% | 41,4% / 1,9% |
| `determiners.articles` | 196.473 | 0 | 0 | 196.473 | 0% | 93,2% / 2,8% | 48,5% / 2,4% |
| `pronouns.subject_pronouns` | 173.230 | 0 | 0 | 173.230 | 0% | 93,9% / 3,4% | 39,4% / 2,8% |
| `noun_phrase.plural_formation` | 76.579 | 0 | 0 | 76.579 | 0% | 90,8% / 5,7% | 41,1% / 3,5% |
| `determiners.possessives` | 65.877 | 0 | 0 | 65.877 | 0% | 89,1% / 8,0% | 44,7% / 6,5% |
| `questions.wh_questions` | 29.197 | 0 | 0 | 29.197 | 0% | 82,4% / 14,7% | 40,3% / 12,7% |
| `lexical_phraseology.formulaic_expressions` | 27.408 | 0 | 0 | 27.408 | 0% | 60,2% / 35,6% | 20,9% / 21,3% |
| `prepositions.place_time_direction` | 22.909 | 0 | 0 | 22.909 | 0% | 73,8% / 23,8% | 32,0% / 21,3% |
| `pronouns.object_pronouns` | 19.718 | 0 | 0 | 19.718 | 0% | 61,4% / 25,4% | 24,1% / 24,2% |
| `noun_phrase.attributive_adjective` | 18.014 | 0 | 0 | 18.014 | 0% | 73,3% / 22,1% | 27,5% / 14,5% |
| `modality_mood.imperative` | 16.197 | 0 | 0 | 16.197 | 0% | 69,1% / 28,2% | 8,1% / 14,8% |
| `lexical_phraseology.numbers_dates_time` | 15.672 | 0 | 0 | 15.672 | 0% | 69,9% / 27,6% | 22,0% / 23,4% |
| `questions.yes_no_questions` | 9.350 | 0 | 0 | 9.350 | 0% | 47,4% / 48,5% | 13,7% / 37,7% |
| `negation.sentential_negation` | 8.794 | 0 | 0 | 8.794 | 0% | 42,8% / 55,1% | 5,2% / 41,3% |
| `determiners.quantity_expressions` | 7.125 | 0 | 0 | 7.125 | 0% | 32,2% / 66,2% | 14,2% / 57,8% |
| `tense_aspect.past_simple` | 7.114 | 0 | 0 | 7.114 | 0% | 83,5% / 15,6% | 40,1% / 12,0% |
| `tense_aspect.present_progressive` | 5.707 | 0 | 0 | 5.707 | 0% | 23,0% / 72,9% | 8,8% / 50,5% |
| `prepositions.verb_governed` | 2.985 | 0 | 0 | 2.985 | 0% | 20,0% / 76,1% | 1,5% / 59,5% |
| `negation.negative_polarity_words` | 2.753 | 0 | 0 | 2.753 | 0% | 14,9% / 84,9% | 1,1% / 67,2% |
| `determiners.demonstratives` | 2.732 | 0 | 0 | 2.732 | 0% | 25,1% / 73,4% | 3,7% / 61,9% |
| `clause_structure.infinitive_gerund_complements` | 1.722 | 0 | 0 | 1.722 | 0% | 15,9% / 82,2% | 1,6% / 71,5% |

No H1, a disponibilidade total varia pouco entre subjects (86,8% a 99,8%), mas a composição varia muito. Nos subjects raros, quase toda a "disponibilidade" vem de cold start, com R=0: 84,9% em `negative_polarity_words` e 82,2% em `infinitive_gerund_complements`. O valor calculado de fato fica entre 14,9% e 95,1%. Assim, o percentual disponível superestima a informação que R teria nesses subjects. No H2, a disponibilidade varia de 22,9% (`imperative`) a 73,2%.

## 6. C · Distribuição por estudante

| Grupo | A0, aprovado | H1 | H2 |
|---|---:|---:|---:|
| R disponível em todas as posições do estudante | 0 | 80 | 9 |
| Disponibilidade parcial | 0 | 1.735 | 1.806 |
| Nenhuma posição com R disponível | **1.815** | 0 | 0 |
| Nenhuma posição com R calculável, excluindo o cold start | 1.815 | 9 | 12 |
| Mediana da fração disponível por estudante | 0% | 98,0% | 52,6% |

Mesmo nos tetos, nenhum estudante tem R calculável em todo o histórico, porque todos os históricos começam em cold start.

## 7. D · Concentração da indisponibilidade

- **Na regra aprovada.** A indisponibilidade é total e uniforme. Não depende de período, posição no histórico, empate nem número de lições. É uma propriedade da fonte: o SLAM não registra fechamento pedagógico.
- **Início do histórico (H1).** Na primeira posição de cada histórico estudante × subject, 99,8% das posições são cold start e nenhuma é calculável. Nas posições 2 a 5, 48,7% ainda são cold start e só 48,1% são calculáveis. A partir da sexta posição, o calculável fica entre 92,7% e 95,9%.
- **Períodos (H1).** Todas as posições ficam em `days` < 30. A disponibilidade é estável, entre 95,2% e 98,2%. O calculável sobe de 72,6% no primeiro dia para 92,5% entre 14 e 30 dias, enquanto o cold start recua. No H2 acontece o contrário: a disponibilidade cai de 60,3% para 39,2%, porque, à medida que o histórico avança, aumenta a chance de a última lição ser incerta.
- **Empates (H1).** Quando a última lição divide `days` com outra sessão, o estado vira `TIED_ORDER`. Isso afeta 28.198 posições, distribuídas em grupos de 2 a 13 sessões. Se o próprio alvo está num grupo com várias sessões, a disponibilidade cai para 76,3%, contra 96,6% nos demais.
- **Poucas lições (H1).** As posições com 0 ou 1 lição certificada (99.710) são, por definição, cold start. Com duas ou mais lições, a disponibilidade fica estável, entre 95,2% e 95,8%.

## 8. E · Perda potencial de amostras

| Alternativa | Regra aprovada (A0) | Teto H1 | Teto H2 |
|---|---:|---:|---:|
| **A · manter R e usar só posições com R disponível**, posições mantidas | **0** | 1.240.578 | 594.606 |
| A · posições perdidas | **1.291.189 (100%)** | 50.611 (3,9%) | 696.583 (53,9%) |
| A · estudantes / subjects mantidos | **0 / 0** | 1.815 / 22 | 1.815 / 22 |
| A, aceitando só R calculável (sem cold start), posições mantidas | 0 | 1.140.868 | 517.307 |
| **B · remover R de P**, posições mantidas | **1.291.189** | 1.291.189 | 1.291.189 |
| B · estudantes / subjects mantidos | **1.815 / 22** | 1.815 / 22 | 1.815 / 22 |

Na regra aprovada, a Alternativa A elimina toda a população de treino, e P não pode ser ajustada. A Alternativa B mantém a população P30 inteira. As demais características continuam com seus próprios estados de suporte e indisponibilidade, como V com n e m, ou T com histórico sem duração. Nenhuma delas exclui linhas.

**Indícios de seleção nos tetos.** As taxas abaixo comparam outcomes primários já observados no treino. Elas medem viés de seleção e não são features.

| Recorte | Taxa de erro |
|---|---:|
| População inteira | 8,54% |
| H1 · posições mantidas pela A / perdidas | 8,49% / 9,62% |
| H1 · posições com R calculável / sem R calculável | 8,11% / 11,81% |
| H2 · mantidas / perdidas | 8,48% / 8,59% |
| H2 · calculáveis / não calculáveis | 7,95% / 8,93% |

## 9. Avaliação metodológica

1. **R é observável o suficiente para continuar em P?** Não, pela regra aprovada. A cobertura é de 0%, e nem o cold start existe. Sem nenhuma variação no treino, o coeficiente de R não é identificável: um indicador constante fica colinear com o intercepto, e um peso em `w_base` seria definido só pela regularização. Mesmo com cobertura alta no H1, isso não mostraria que R é útil. Disponibilidade estatística não comprova validade pedagógica, e o H1 usaria justamente o proxy de sessão que o pesquisador não aprovou.
2. **A indisponibilidade é aleatória ou estrutural?** É estrutural e determinística: vem do desenho da fonte, que não registra fechamento de lição. Não depende de estudante, subject ou período. Nos tetos, a indisponibilidade residual também é estrutural: fica no início do histórico, em sessões empatadas e em lições sem outcome do subject.
3. **Excluir as indisponíveis introduziria viés de seleção?** Na regra aprovada, a exclusão não seleciona: elimina tudo. Nos tetos, há seleção sistemática. Saem principalmente o início dos históricos e as posições após lições empatadas, que têm mais erros (11,81% contra 8,11% no H1, quando se exige R calculável). A amostra restante ficaria inclinada para históricos longos e com maior domínio.
4. **A disponibilidade varia entre subjects?** Não na regra aprovada, onde é 0% para todos. No H1 a variação aparece na composição: o R calculável vai de 14,9% a 95,1%, e os subjects raros dependem quase só de R=0. No H2, a disponibilidade varia de 22,9% a 73,2%.
5. **Remover R compromete substancialmente a proposta?** Pelos dados, não. Remover R não tira evidência do treino offline, porque hoje R não teria nenhuma observação. A comparação central (P contra Jev e Qwen3 14B) não depende de R. O custo é de especificação: o vetor canônico `[α, E*, T, V, R]` passa a `[α, E*, T, V]`. Essa mudança precisa de versão e registro na especificação canônica externa, cujo texto não foi reverificado offline. Além disso, a hipótese de que a variação de α por lição traz sinal próprio deixa de ser testável nesta publicação. Na verdade, ela já não era testável com o SLAM sob a regra aprovada.

## 10. Recomendação

**Remover R da função P neste contrato (C1/`w_base`).** Registrar R como característica que depende de fronteiras pedagógicas certificadas. Ela só poderá voltar por decisão versionada, com dados que certifiquem fronteiras, como logs de lição da plataforma, e depois de nova auditoria de disponibilidade. O resultado A0 não deve ser preenchido com zero, imputação ou proxy. Os tetos H1 e H2 não constituem definição de lição nem autorização de proxy.

Manter R só seria coerente com uma nova decisão, fora deste escopo, que certificasse algum tipo de sessão como lição. Mesmo no melhor caso (H1), R seria quase sempre zero nos subjects raros, e a exclusão de indisponíveis selecionaria históricos com menos erros.

## 11. Insumos, fingerprints e reprodução

| Insumo (SHA-256) | Fingerprint |
|---|---|
| `data/manifests/split-v1.csv` | `6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db` |
| `data/manifests/c064_g68_closure_manifest.json` | `1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45` |
| `data/manifests/c064_g7_eligibility_policy_v1.json` | `f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e` |
| `data/manifests/c064_g7_mask_train_primary_v1.json` | `6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb` |
| Whitelist Policy B, gzip físico | `84f383e59b2d8b5ae7ecd472a18a00a31a4061d80e44af78eddcaac123280b90` |
| `g67/v1/observations.sqlite3`, físico | `ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df` |
| Script [`scripts/c1_r_availability_audit.py`](../../scripts/c1_r_availability_audit.py) | `3285185066bbe0fa10756f1a5b8f51a454d0e92cc6b734c7726a3943ccd31959`. A versão submetida (`a82307a93e8205c7da5499ab009a924f48c72327d984ef7fb6564785c824a66b`, commit `a56a9f3`) recebeu, no fechamento da C1, apenas anotações de tipo exigidas pelo mypy strict. A versão tipada regera o JSON idêntico byte a byte. |
| Agregados [`c1_r_availability_audit_20261129.json`](c1_r_availability_audit_20261129.json) | `78b37e114e57bec5162cf9020679fef27e6b7a340b2f71e95989b0ca2095ba26` |

O script verifica os hashes, a whitelist e as reconciliações (207.976 sessões, 203.570 grupos, 1.835 grupos com várias sessões, 1.354.121 candidatos, 1.291.189 primárias e 110.244 erros) antes de classificar. Ele grava apenas o JSON agregado, sem IDs. Para reproduzir: `.\.venv\Scripts\python.exe -B scripts/c1_r_availability_audit.py <saida-nova>.json`. Duas execuções produziram JSON idêntico byte a byte.

**QA independente.** Uma consulta SQL separada, sem `decode_native`, usou a chave de sessão extraída do `event_id` e janelas por estudante × subject. Ela reproduziu 1.354.121 candidatos, 1.291.189 posições, 110.244 erros, 34.249 históricos e 163.164 sessões `lesson`. Também reproduziu as 54.215 posições sem lição anterior e as 99.710 posições de cold start do H1.

## 12. Decisão solicitada

Escolha do pesquisador:

- **Manter R.** Exige uma decisão posterior e separada que certifique fronteiras. Sem ela, R terá cobertura de 0% no treino.
- **Remover R da função P.** Esta é a recomendação. P passa a `[α, E*, T, V]` no contrato C1, e R fica registrado como extensão condicionada a fronteiras certificadas.

A C1 só será marcada como COMPLETE depois dessa decisão.
