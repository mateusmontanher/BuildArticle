# G6 Phase I — checkpoint

Status: PARTIAL. Baseline HEAD: 75a1cd685d246c3612c52ce1f07477df50ac9c4d. Notion section 21 consulted. Existing untracked files predate this work and must be preserved.

Completed: initial read-only baseline and access-boundary inspection; preliminary pure policy projections and synthetic tests (2 passed). No outcomes inspected. No external inference, training, or push.

Boundary: existing PartitionReader loads mixed-split key outcomes before filtering. Do not use it for G6. G1 stream filters before decoding key suffix, but physically reads mixed records and uses split-v1. Before any outcome processing independently verify Policy B equivalence and the event/student whitelist, implement stage-specific guard authorization, validate IDs and quarantine mismatches. This is application-level, not OS isolation. Event-specific prompt must not be replaced by the canonical item's most frequent prompt.

Remaining: independent baseline and fingerprint verification; bounded reader; G6.0 audit and fixtures; G6.1 pattern inventory and S0/S1 replay; complete G6.2 contracts and evidence; independent QA; full quality gates; sanitized bundle; final report and local commit. No phase is complete. No G6.3 authorization.

Assignments: baseline read-only verification; audit access design; contracts preliminary policy implementation. Outputs: src/buildarticle/data/c064/g6/policies.py and tests/test_c064_g6_policies.py. No local commits created in this execution.

## Resume checkpoint

Policy B membership was recomputed from metadata: 535,638 events and 1,815 students. Restricted training projection materialized with logical SHA-256 `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938`; it is local and guarded. Mechanical mixed-source bytes were buffered; reserved outcomes were not decoded by the intended reader. Application-level protection is not filesystem isolation. Synthetic sentinel, identity and rollback tests precede production processing.

Aggregate token audit: 1,699,654 tokens; 396,740 fully correct events; 138,898 error events. Provisional one-based graph assessment quarantines 12,904 events. Provisional exact identity inventory: 29,513 unique patterns, 22,079 error patterns and 112,901 potential error-event reuses; source mapping and graph conventions need validation.

A preliminary S0/S1 replay produced aggregate metrics; full independent validation and diagnostic coverage remain pending. An earlier attempted comparison opened the authorized training-only store without its designated guard and was interrupted without output; it was corrected to use the guard before the reported run. A full test run found UTF-8 BOM in a new Python file; repair and rerun required. G6.0, G6.1 and G6.2 remain PARTIAL; no G6.3 execution or external inference. Full independent QA, final reports, bundle, full gates and local commits remain pending.

Independent replay reproduced micro Brier, log loss and cold-start rates on 1,699,654 matched tokens; cluster bootstrap and source mapping are not independently verified. S0 Brier 0.1589511, log loss 0.4808597, cold start 0.408030; S1 0.1608065, 0.4849627, 0.423363. Comparison checks stored content against the fingerprint above. Same-day groups use a common pre-event snapshot, conservatively coarser than G1 ordering.

Latest validation: full pytest 1626 passed (before two sampling tests were added; those 2 passed separately), Ruff passed, mypy strict 433 files passed, uv lock --check passed. Prior full test failure was due to a BOM and was fixed. Still missing full G6.0 alignment/lineage diagnostics; independent QA of pattern identity and graph semantics; extensive S0/S1 diagnostics; complete attribution and aggregation contracts; restricted bundle scan; comprehensive final QA and authorization readiness. No definitive policy or G6.3 execution. The preliminary pattern inventory is not a final inference estimate. No local commit or push.

## Fechamento adicional

A convenção de posição do ID foi verificada em todos os eventos; a reconciliação fonte/projeção não encontrou divergências em IDs, heads ou relações. Foram confirmados 11.310 eventos com alvo ausente e 1.699 com autociclo, sobrepostos em 105. O agrupamento independente reproduziu o inventário e o digest dos pares ordenados (hash de payload, multiplicidade): `daf80f01a7109e5cf2188b3416cad407e8e94bedcf3396121d3bdb8d28e52653`. O contrato atual mantém evidência de alinhamento ausente; futura evidência pode alterar as chaves. S0 teve menor Brier em 93,55% dos alunos e S1 em 6,28%; empates 0,17%. Documentos de relatório, QA, grafos, contratos e prontidão foram adicionados. O estado geral permanece PARCIAL enquanto todos os critérios originais não forem demonstrados.

## Checkpoint de execução final

Commit local de implementação: a60f722. Gates após as alterações: pytest 1.635 aprovados, Ruff aprovado, mypy strict 444 arquivos aprovado, uv lock --check aprovado. Um agente atingiu limite de uso durante a etapa do bundle. A varredura local foi iniciada mas interrompida antes de terminar; não há bundle verificado nem se deve alegar scan aprovado. Retomar com `uv run python scripts/g6_sanitized_bundle.py` e concluir os requisitos restantes; manter G6 Phase I PARCIAL. Estratificação final em `data/reports/c064_g6_event_strata_aggregate.json`. Sem push.

## Encerramento independente (2026-11-26)

Revisão independente em `docs/g6_phase1_independent_closure_review.md`. Deficiências específicas D1–D10 corrigidas localmente: cenários de roteamento, população de padrões do piloto (fingerprint `1842ab89522560b40700e41cc943f80a0d887ae5b320c1a7ca211a42c66f14b1`), auditoria agregada da extração de evidências (179.739 vizinhanças), ligação atribuição→agregação com flags de evento, comparação agregada de políticas, verificação independente de estratos/população/evidência (21/21) e do restante dos diagnósticos S0/S1 (19/19), leitura vinculada ao fingerprint da projeção e bundle V3 reproduzível. **Estado da Fase I: COMPLETE.** G6.3 não autorizada; sem chamadas externas, treino, Population B ou push. Gates e fingerprints finais registrados no relatório pt-BR.
