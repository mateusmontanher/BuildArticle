# G6 Phase I — reconciliação do checkpoint final

Estado original deste registro: **PARTIAL**. Substituído em 2026-11-26 por `docs/g6_phase1_independent_closure_review.md`, que identifica e corrige as pendências específicas e declara a Fase I **COMPLETE**. O pesquisador aprovou S0 como representação principal; S1 permanece controle. Esta aprovação não seleciona política de atribuição nem autoriza imputação.

| Critério | Evidência e estado |
| --- | --- |
| Baseline e fronteira de treino | Fingerprints, membership, testes sentinela e projeção restrita verificados; guard de aplicação, não isolamento físico. |
| Dados e grafos | Contagens e convenção de posições reconciliadas; 12.904 grafos em quarentena sem reparo inferido. A produção do aluno não está disponível. |
| Padrões e ranking | Inventário e digest reproduzidos para o contrato atual sem alinhamento interlínguas; S0/S1 e bootstrap reproduzidos. A igualdade de padrões não valida equivalência linguística. |
| Contrato de atribuição | Extração e políticas candidatas testadas; não existe validação semântica humana ou política definitiva. |
| QA e gates | Testes, Ruff, mypy e lock passaram na implementação anterior; alterações finais do scanner têm testes direcionados, Ruff e mypy aprovados. A QA disponível não demonstra integralmente todos os estratos e requisitos originais. |
| Bundle | V2 gerado; 535.638 eventos examinados, zero correspondências nas categorias verificadas, CRC e 65 hashes internos conferidos. SHA-256 `de9b4ed948569dcbbf42d4b62fecf7547ca8f6846c05bdd9633a74c6cffd1f70`. Busca exata e padrões estruturais não provam ausência de toda divulgação indireta. |
| G6.3 | Não autorizada e sem prontidão técnica demonstrada: faltam condições de provedor, autorização de envio, amostra/limiares aprovados e validação do contrato efetivo. |

Permanecem a concluir ou demonstrar os itens marcados pendentes no relatório de QA e no checklist original, inclusive cobertura completa de diagnósticos e QA independente. O pacote reproduz os artefatos agregados e requer as entradas locais restritas para reproduzir as análises; ele não contém essas entradas. Nenhum resultado atual elimina a abstenção em casos não avaliáveis.
