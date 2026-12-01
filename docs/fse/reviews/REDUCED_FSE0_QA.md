# Revisão independente FSE-0 reduzido — 2026-11-30

**Decisão provisória: REVISE; não declarar FSE-0 COMPLETE até fechar as pendências abaixo.** Escopo de revisão interna por agente independente, não revisão científica externa.

## Evidência verificada

- `scripts/fse_reduced_design.py` reconstruiu exatamente o documento persistido e informou 8 trajetórias, 594 lições e 4.752 outcomes. Calendário diário tem 100 lições por réplica; irregular tem 45 (R1) e 52 (R2), emparelhados em A e D. Último dia observado é 100 para ambas neste sorteio; nenhuma lição foi gerada.
- `tests/fse/test_b1_payload.py`, `test_b1_requests.py`, `test_t2_irregular.py`, `test_t2_smoke.py` e `test_real_agenda_payload.py`: 61 passed, incluindo legenda, tags reais e integridade temporal local.
- `tests/fse/test_reduced_stats.py`: 3 passed após correção do teste e do wrapper: conjunto exato de oito IDs ativos, exclusão de E/R3 do micro e supressão de macro incompleta. O endpoint do wrapper é dia 100 e o plano compartilha os blocos de réplica. Helpers históricos continuam separados; o consumidor de produção precisa invocar explicitamente o wrapper reduzido.
- `FSE0_reduced_context_budget.md` usa 594 chamadas principais por rota e projeções sintéticas com agendas/tags reais. O pesquisador confirmou retenção desabilitada e aprovou teto US$4 total, com US$2 por rota; isso é confirmação/autorização do pesquisador, não prova independente de políticas ou cobrança. A janela de 10 dias é uma estimativa prévia, não medição de tokenizador ou prova de disponibilidade da conta.

## Bloqueios materiais observados no momento da inspeção

1. `src/buildarticle/fse/generation/driver.py:run_round` aceita specs já existentes sem exigir manifesto prospectivo ou conferir agenda/calendário/ID ao desenho ativo; um spec antigo poderia avançar. A entrada para FSE-1 precisa rejeitar isso antes de qualquer request.
2. `src/buildarticle/fse/replay/workflow.py` e `paid_ledger.py` são componentes locais e de transporte injetado. O último explicita que o chamador deve impor freeze, rota e snapshot; a integração de produção e equivalência da janela para P/B0–B3/Jev/DeepSeek ainda requerem prova end-to-end. O checksum de autorização é integridade, não autenticação da identidade ou prova de momento.
3. Em execução independente de testes reduzidos/replay, 15 passaram e `test_seven_model_commit_precedes_evaluation_with_mock_paid_transports` falhou por `KeyError: subj-00` na taxonomia em `workflow.py:177`. A implementação estava em edição concorrente; repetir após sua conclusão antes de aceitar.
4. Sem manifesto prospectivo congelado, commit vinculado e handoff validado, não existe prova de readiness para FSE-1. Testes de componentes e limites estimados não substituem smoke integrado ou confirmação efetiva da rota.

## Limitações

Revisão baseada em código, configuração e testes locais; não foram feitas chamadas pagas, inferências experimentais nem validação da conta externa. A preservação de LP1/LP2/P depende dos hashes registrados e não foi reavaliada como estudo histórico completo. Reexaminar os pontos acima após integração e registrar resultado de testes, SHA e limites reais antes de uma decisão GO.

## Reavaliação de integração em andamento

- O novo guard de geração verifica hash do manifesto, arquivo de desenho, conjunto de oito IDs, código listado, spec, calendário, seed e slots contra a agenda. A inicialização pela CLI ainda deve verificar o freeze antes de gravar specs/estados; hashes de fontes transitivas relevantes também devem constar no manifesto. Hash não prova identidade ou momento de aprovação.
- A nova montagem de replay executa P/B0–B3/Jev/DeepSeek com janela comum e commit antes da avaliação, usando transportes injetados e ledger. Os testes são mocks, não demonstram disponibilidade das rotas reais. As reservas precisam limitar a cobrança máxima, não apenas custear uma estimativa: o ledger interrompe depois de uma ocorrência acima da reserva, portanto não garante retrospectivamente o teto se a reserva for subestimada.
- Após mudança concorrente de código, execução focada mais recente mostrou 16 passed e 1 failed: o teste de sete modelos requer novas regras de limite de cobrança no manifesto de teste. Reexecutar após conclusão da implementação.

## Reavaliação final desta rodada

- O guard de geração agora valida manifesto e desenho antes de avançar e rejeita specs inconsistentes; a opção CLI de inicialização anterior ao guard foi removida. A lista de código congelado agora abrange engine, geração, simulador e dependências científicas declaradas. Isso é validação por hashes; não prova identidade de aprovação ou tempo de retenção independente.
- `tests/fse/test_generation_guard.py`, `test_replay_transport.py`, `test_replay_workflow.py`, `test_replay_paid_ledger.py` e `test_reduced_stats.py`: **18 passed**. Outro conjunto reduzido/replay passou **18**; ledger e autorização **52**; contratos semânticos/engine/tags **61**. O fluxo mock mantém janela comum, reserva antes do transporte e commit de sete previsões antes da avaliação. A implementação HTTPS vinculada ao ledger foi exercitada somente com conexão falsa, nunca com um provedor nesta revisão.
- O limiar financeiro de US$4 global e US$2 por rota foi confirmado pelo pesquisador. A implementação exige limites de cobrança por requisição e evidência; a simples flag `verified` e uma string no manifesto não são prova independente de preços, limites, taxas ou medição de tokens. Reservas superadas podem ultrapassar o teto antes do bloqueio posterior: o plano deve manter bounds realmente conservadores ou declarar limitação. Não considerar cenários estimados como faturamento.
- No momento da inspeção não havia `configs/fse/budget_authorization.json`; verificar que o registro operacional reflete a autorização do pesquisador e que o ledger está ligado ao mesmo fingerprint antes de qualquer envio. Confirmação de retenção pelo pesquisador permanece decisão válida e não se reabre como bloqueio genérico; ausência de verificação independente deve apenas ser rotulada.
- Foram constatados nomes de credenciais não vazias no `.env` para ambas as rotas, sem ler ou imprimir seus valores; o transporte usa variáveis de ambiente, não carrega `.env` automaticamente. Sem chamada externa, a disponibilidade da conta, os limites efetivos e a configuração de exportação permanecem não verificados. O pedido exige distinguir smoke local de validação efetiva de rota. O handoff e o manifesto prospectivo reais ainda devem ser verificados no estado final.

**Conclusão:** os testes e as correções reduzem riscos, porém esta revisão não autoriza marcar o preflight COMPLETE na ausência de manifesto/âncora efetivos, autorização operacional vinculada, prova de handoff e validação de rota exigida. Não houve FSE-1 nem chamada paga nesta revisão.

## Correção: registro operacional confirmado

Em rechecagem posterior, existe `configs/fse/budget_authorization_100day_v1.json`. O carregador validou seu fingerprint; o status é AUTHORIZED, cada rota possui teto US$2, e ambos os campos de governança registram a confirmação de retenção. O ledger calcula o teto global como a soma dos dois sub-tetos, US$4. A observação anterior sobre a ausência do caminho padrão `budget_authorization.json` não significa ausência de registro operacional: o caminho versionado deve ser passado explicitamente. O fingerprint é hash de integridade, não assinatura, autenticação de identidade ou prova de tempo. Nenhuma credencial foi lida ou exibida nesta verificação.
