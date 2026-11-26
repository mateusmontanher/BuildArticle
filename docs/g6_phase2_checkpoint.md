# G6 Phase II — checkpoint de preparação local (pré-Gate A), 2026-11-26

**Estado: preparação local COMPLETA; G6.3 BLOQUEADA aguardando Gate A; G6.4 e G6.5 dependentes.**
Nenhuma transmissão externa de dados restritos; nenhuma inferência real; gasto incremental
US$ 0; sem push. Manifesto de orquestração: `data/manifests/c064_g6_phase2_orchestration_manifest.json`.

## Entregáveis produzidos

| # (spec §33) | Entregável | Arquivo | Estado |
| --- | --- | --- | --- |
| 1 | Manifesto de orquestração | `data/manifests/c064_g6_phase2_orchestration_manifest.json` | feito |
| 2 | Integridade da baseline | `docs/g6_phase2_baseline_integrity.md` (+ JSON) | PASS 38/38 |
| 3 | Protocolo experimental | `data/manifests/c064_g6_phase2_protocol_proposed.json` (`a8b12778…`) | PROPOSTO |
| 4 | Matriz de condições/autorização | `docs/g6_phase2_provider_authorization_matrix.md` | feito; pendências do titular |
| 5 | Manifesto amostral aprovado | — | BLOQUEADO (proposta em `c064_g6_phase2_design_proposal.json`) |
| 6 | Especificação E/S | `docs/g6_phase2_classifier_io_spec.md` | feito |
| 7 | Protocolo de avaliabilidade | `docs/g6_phase2_assessability_protocol.md` | candidato |
| 8 | Avaliabilidade de eventos corretos | `docs/g6_phase2_correct_event_assessability.md` | diagnóstico local; validação exige piloto |
| 9 | Ledger de inferência restrito | `g6/ledger.py` | implementado, vazio (nenhuma chamada) |
| 10–12, 14–15 | Comparação Haiku/Jev, revisão cega, políticas, S0 × semântico, vieses | — | BLOQUEADOS por Gate A |
| 13 | Especificação da reconciliação S0 | `docs/g6_phase2_s0_reconciliation_spec.md` | proposta, pressupostos antes da avaliação |
| 16 | Metodologia candidata | — | não iniciado (depende do piloto) |
| 17 | Carga e finanças | `g6/economics.py`, `c064_g6_phase2_payload_sizes.json`, Gate A §9 | pré-piloto, tamanhos medidos |
| 18 | Plano G6.6 | — | não iniciado (G6.5) |
| 19 | QA independente | `scripts/g6_phase2_independent_check.py`, `c064_g6_phase2_independent_check.json` | ver abaixo |
| 20 | Reconciliação do DoD | este documento | feito |
| 21 | Bundle sanitizado | — | adiado para o encerramento da Fase II |
| 22 | Pacote Gate B | — | não alcançado |

Pacote de decisão do Gate A: `docs/g6_phase2_gate_a_package.md`.

## Definition of Done (spec §34)

| # | Critério | Estado |
| --- | --- | --- |
| 1 | Baseline da Fase I verificada | PASS (38/38) |
| 2 | Protocolo documentado e aprovado | documentado; **aprovação pendente** |
| 3 | Condições de processamento estabelecidas e autorizadas | levantadas; **autorização pendente**; H-SUB bloqueado |
| 4 | Amostra congelada e reproduzível | desenho reproduzível; **não congelada** |
| 5–7 | Haiku × Jev pareados; saídas preservadas; revisão cega | BLOCKED (Gate A) |
| 8 | Avaliabilidade interlínguas investigada experimentalmente | protocolo + diagnóstico local; parte experimental BLOCKED |
| 9 | Avaliabilidade de eventos corretos | diagnóstico local; validação BLOCKED |
| 10–12 | Políticas, S0 vs semântico, vieses | infraestrutura pronta; execução BLOCKED |
| 13 | Limitações documentadas | sim (protocolo, avaliabilidade, Gate A §12) |
| 14–15 | Custos medidos; cenários de produção | estimativas pré-piloto com tamanhos medidos; custo real BLOCKED |
| 16 | Metodologia recomendada ou inconclusiva | pendente |
| 17 | QA independente | público + restrito (ver relatório) |
| 18 | Gates do repositório | pytest, Ruff, mypy strict (escopo completo), `uv lock --check` |
| 19 | Reprodutibilidade e bundle | scripts e manifestos versionados; bundle no encerramento |
| 20 | Requisitos de autorização de produção explícitos | parcialmente (Gate A); Gate B pendente |

**Fase II não está COMPLETA.** Infraestrutura e plano existem, mas o DoD exige o piloto aprovado.

## Correções feitas durante a preparação

1. Defeito do contrato encontrado pelo Agente E: a palavra proibida `date` casava dentro de
   `candidate_subjects` → todo payload falhava fechado. Corrigido para palavras inteiras.
2. Medição em dados reais: critérios de identificação da taxonomia são objetos
   `{assign_when, do_not_assign_when}`; 29.081 payloads falharam fechado. Criado
   `contract.load_definitions` (com checagem de tipo) e teste sobre a taxonomia real; 0 falhas
   em 29.513 padrões.
3. QA independente (Agente Q): filtro de submissão fabricada pegava 0/10 paráfrases → reescrito
   (11/11 no conjunto de teste, sem falsos positivos em declarações de inobservabilidade; continua
   heurístico); evidência de acerto relacional sobre token incorreto e posições relacionais
   duplicadas agora rejeitadas; proposta amostral recalculada com tamanhos medidos.

## Retomada após Gate A

Registrar a aprovação no manifesto de orquestração; congelar a amostra com `pilot.sample` e a
semente do protocolo; vincular um ledger em `data/processed/m1_1_c064_g6/restricted/` ao
fingerprint aprovado; executar desenvolvimento, depois auditoria; nunca repetir chave com sucesso
(`ledger.resume_plan`).
