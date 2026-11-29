# C1 · Fechamento definitivo

**Estado `C1 COMPLETE` (29/11/2026).** O pesquisador autorizou o encerramento da C1 e a remoção de R da função P. O vetor canônico de P está congelado como **`X_P = [alpha, E*, V, T]`**, com os nomes de código `("alpha", "e_star", "v", "t")` nesta ordem. A C2 não foi iniciada. Nenhuma feature foi calculada em históricos reais, nenhum dataset de features foi materializado, nenhum modelo foi treinado e nenhuma observação de validação ou teste foi acessada.

## Resumo executivo

A C1 fixou o contrato temporal e de observação de P para a população de treino Policy B: 1.815 estudantes, 535.638 tentativas e 1.291.189 posições primárias nos 22 subjects P30.

A auditoria C1-R mostrou que R, a variação de α por lição, não pode ser calculado em **nenhuma** posição de treino segundo a regra aprovada: 0 de 1.291.189. A fonte SLAM não certifica fronteiras pedagógicas. Por isso, R saiu da arquitetura ativa ([ADR-0023](adr/ADR-0023-c1-p-feature-vector-without-r.md)). Fica documentado apenas como extensão futura, que exige logs com fronteiras certificadas. Nenhum substituto foi definido.

A fórmula de α não mudou. Contratos, configuração, documentação e testes passaram a refletir o vetor de quatro características.

## Matriz final C1-A a C1-F

| Gate | Estado | Regra congelada |
|---|---|---|
| C1-A · grão | Aprovado | Uma observação por estudante × tentativa original × subject elegível, com histórico por estudante × subject. O exercício canônico é uma identidade separada da tentativa. |
| C1-B · exposição e outcome | Aprovado | Exposições P30 confirmadas atualizam a recência de E\*. Durações válidas ou imputadas atualizam T quando a associação ao subject está confirmada. Sem outcome primário observado, α e V não são atualizados. |
| C1-C · R e fronteiras | Aprovado; R removido de P | `R_UNAVAILABLE` quando não há fronteira pedagógica certificada, e R=0 apenas em cold start legítimo. A cobertura medida foi de 0 em 1.291.189 posições, e R foi removido. |
| C1-D · duração | Aprovado | Duração em segundos por tentativa. Valores negativos recebem a média aprovada do treino (14.340.321 / 522.827 s) no overlay derivado. Durações originalmente ausentes continuam null, e o G6.7 bruto fica intacto. |
| C1-E · empates e atomicidade | Aprovado | Tentativas de um estudante no mesmo `days` exato, e os subjects irmãos, leem o mesmo estado pré-lote. As atualizações só entram após o fechamento do lote. Outcomes empatados são preservados sem criar transições cuja ordem não seja identificável. |
| C1-F · variabilidade | Aprovado | A taxa bruta de alternância é o V primário. A correção `2p(1−p)` é usada apenas como análise de sensibilidade. |

## Especificação definitiva de P

P é uma regressão logística global sobre `X_P = [alpha, E*, V, T]`, calculada por estudante × subject. A personalização online continua sendo um passo de SGD por lição (`locked.online_update`). A tabela usa os nomes de código definidos em [`buildarticle.data.c1.contract`](../src/buildarticle/data/c1/contract.py).

| # | Feature | Definição | Atualizada por | Cold start / indisponível |
|---:|---|---|---|---|
| 1 | `alpha` | (erros + m·π_train)/(outcomes + m), com m=5 inicial. π_train é estimado só no treino. Sem outcomes, alpha = π_train. | Outcome primário observado, após o lote | π_train, com contador 0 exposto |
| 2 | `e_star` (E\*) | 1 − 2^(−Δt/h), com Δt em dias desde a última exposição confirmada e h=7 inicial | Exposição P30 confirmada, com ou sem outcome | E\*=0, com indicador de ausência de exposição anterior |
| 3 | `v` (V) | trocas/m sobre transições identificáveis. A sensibilidade usa V − 2p(1−p). | Outcome primário observado; empates entram em n sem criar transição | V=0 se n<2. `V_UNAVAILABLE` se n≥2 e m=0. |
| 4 | `t` (T) | Média das durações elegíveis anteriores associadas ao subject. Cada tentativa tem uma duração, compartilhada sem divisão entre subjects. | Exposição com associação confirmada e duração válida ou imputada (C1-D) | Histórico indisponível, com indicador. Um eventual fallback deve ser ajustado só no treino. |

**Removida:** R = α_depois − α_antes da lição (`REMOVED_FROM_ACTIVE_ARCHITECTURE`). Só pode voltar por nova decisão versionada, com logs de fronteiras certificadas e nova auditoria de disponibilidade.

## Contratos atualizados

- [`configs/default.toml`](../configs/default.toml): adicionado `[locked.p_features] vector = ["alpha", "e_star", "v", "t"]` e removido `r_before_comparable_pair`. O schema ([`config/schema.py`](../src/buildarticle/config/schema.py)) aceita apenas esse vetor, nessa ordem, e rejeita a convenção de R.
- [`buildarticle.data.c1.contract`](../src/buildarticle/data/c1/contract.py): vetor, símbolos, regras por feature, matriz de gates, registro de R removido e `require_p_features`, que futuros treinamentos devem usar.
- Testes: [`tests/test_config.py`](../tests/test_config.py) e [`tests/test_c1_contract.py`](../tests/test_c1_contract.py).
- Documentação: README, [ADR-0023](adr/ADR-0023-c1-p-feature-vector-without-r.md), nota de emenda no ADR-0006, índice de ADRs, [traceability](traceability.md) (C9 e nova linha C10), [schemas](schemas.md) e CHANGELOG.
- Preservados sem alteração, como registro histórico: [`micro_pilot_ml.py`](../src/buildarticle/data/micro_pilot_ml.py), o smoke C0.5 de cinco valores com R por proxy de sessão (auditorias G5.2-R citam suas linhas), e o texto congelado do contrato G1 que menciona `alpha, E*, T, V, R`. Nenhum dos dois é componente ativo de P.
- O hash global da configuração mudou de `4af1afe3…` para `c2c0710f…`. A validação do `split-v1` emite o aviso `CONFIG_HASH`, que é o comportamento projetado (`splits.py:1018`). Os parâmetros do split (PARAMS) não mudam.

## Manifesto e fingerprints

| Artefato | SHA-256 |
|---|---|
| [`data/manifests/c1_contract_v1.json`](../data/manifests/c1_contract_v1.json) | `b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647` |
| Fingerprint do contrato (JSON canônico) | `60473810d307bc07b8a4f70e70c7c378cf3ffb64e3a35aec77d4f3ac2f20c462` |
| Hash da configuração (`config_hash`) | `c2c0710fc03f9e70522c86a5f23695d6c5a344159c6c70a69120bc70830fd4ea` |
| [QA independente](../data/reports/c1_closure_qa_20261129.json) | `8b2de568e3846e01cda74a3993ecf72ab92c2b24f970e57e676dde2a45305298` |

O manifesto foi gerado por [`scripts/c1_freeze_contract.py`](../scripts/c1_freeze_contract.py). O script verificou, contra os valores registrados, 17 fingerprints históricos:
- os 11 manifestos da auditoria C1 §2;
- o overlay C1.1 e seu manifesto;
- o CSV G1 de treino;
- o SQLite G6.7;
- o JSON e o script da C1-R.

Também verificou a whitelist Policy B (`84f383e5…`) e o store G6 (`6ed4f9b2…`). Nenhum deles foi alterado. O manifesto vincula ainda os hashes dos relatórios C1, do ADR-0023, do módulo de contrato e da configuração.

O script da C1-R recebeu apenas anotações de tipo para passar no mypy strict. Seu fingerprint passou de `a82307a9…` para `32851850…`, e ele regenera o mesmo JSON, byte a byte (`78b37e11…`).

## QA

- **Suíte completa (pytest):** 1.852 testes aprovados.
- **Ruff lint:** sem erros no repositório.
- **mypy strict:** sem erros em 541 arquivos.
- **Schemas:** os testes de schema e de configuração cobrem o vetor de quatro características e rejeitam vetores com R, com outra ordem ou incompletos.
- **QA independente** ([`scripts/c1_verify_closure.py`](../scripts/c1_verify_closure.py)): é um código separado do congelamento, mas foi executado pelo mesmo agente que fez o fechamento, e não por um revisor distinto. Resultado: 14/14 PASS.
  - Recalculou os hashes dos 26 arquivos vinculados e o fingerprint do contrato.
  - Leu o TOML sem passar pelo loader.
  - Conferiu os seis gates no módulo e no relatório de aprovação.
  - Varreu o código ativo em busca de convenções de R, sem encontrar nenhuma.
  - Reconfirmou a evidência C1-R: 0/1.291.189 posições, com as Alternativas A e B.

## Próximo passo

A C1 está concluída, o que remove o pré-requisito da C2. Ainda assim, a C2 não foi iniciada e só começa com autorização explícita do pesquisador. Relatórios de suporte: [aprovação C1](../data/reports/c1_final_closure_approval_20261129.md), [auditoria C1-R](../data/reports/c1_r_availability_audit_20261129.md) e [auditoria temporal C1](../data/reports/c1_temporal_observation_contract_audit_20261129.md).
