# G6 Phase I — relatório de execução

**Estado: COMPLETE após revisão independente de encerramento (2026-11-26; ver seção final e `docs/g6_phase1_independent_closure_review.md`). O texto abaixo registra o estado PARCIAL anterior.** A infraestrutura local, auditoria de grafos, inventário exato sob o contrato atual, comparação estatística e contratos experimentais foram executados. A cobertura integral da especificação e a QA final ainda não estão demonstradas. G6.3 não foi executada.

A Policy B contém 535.638 eventos de 1.815 alunos e 1.699.654 tokens; 396.740 eventos são integralmente corretos e 138.898 contêm erro. A referência é selecionada após a resposta, que não está disponível. Todos os eventos têm enunciado e referência diferentes após normalização de espaços; 769 dos 5.098 enunciados têm mais de uma sequência de referência. Essa comparação não estabelece alinhamento semântico.

A especificação associa heads às posições do ID e 0 à raiz. A comparação com a fonte não encontrou divergências de ID, head ou relação nos 535.638 eventos. Há 12.904 grafos em quarentena: 11.205 apenas com head para posição ausente, 1.594 apenas com autociclo e 105 com ambos. Nenhuma reparação foi inferida. Desses eventos, 3.918 têm erros. A auditoria anterior subcontava 105 ciclos.

O inventário sob o contrato atual, sem evidência interlínguas adicional, contém 522.734 eventos estruturais utilizáveis, 29.513 padrões únicos e 22.079 padrões com erro. Para 134.980 eventos com erro utilizáveis, a igualdade exata permite 112.901 reutilizações potenciais: cenário hipotético de uma inferência por padrão, não roteamento validado. Verificador independente reproduziu os totais; evidência de alinhamento adicional poderá alterar a identidade efetiva.

No replay pareado, S0 versus S1: Brier micro 0,158951 vs 0,160806; log loss 0,480860 vs 0,484963; Brier macro 0,163797 vs 0,165556; cold start 40,803% vs 42,336%. O IC bootstrap por aluno para diferença S1−S0 no Brier foi [0,001798; 0,001911]. No subgrupo retrospectivo de formas com múltiplos POS, S0 também teve menor Brier. Recomenda-se S0 como candidato para G6.4, sem congelar política ou inferir validação de subjects. Veja `docs/g6_phase1_s0_s1_diagnostics.md`.

G6.2 mantém quatro estados fracos, cinco políticas candidatas, evidências direta e relacional e agregação por evento-subject preservando conflitos. Falha técnica não é outcome. A reconciliação histórica é local e não impõe imputação. O piloto depende de autorização específica de transmissão, condições de fornecedor, amostra e critérios aprovados; veja `docs/g6_phase1_g63_readiness.md`.

Sem inferência externa, treino de modelo, Population B ou push nesta fase. A primeira tentativa do replay abriu apenas a projeção autorizada de treino fora do guard e foi interrompida sem relatório; não há evidência de acesso a outcomes reservados. O caminho foi corrigido e repetido. O guard e a seleção em bytes são salvaguardas de aplicação, não isolamento físico. Custos monetários incrementais: US$ 0. Os resultados dos gates e do bundle serão registrados no checkpoint após execução.

## Encerramento independente

A revisão independente confirmou todos os números anteriores e corrigiu dez deficiências específicas (D1–D10). Novos artefatos agregados: `c064_g6_pilot_population_aggregate.json` (22.079 padrões de erro, 18 estratos probabilísticos, 9 dirigidos, 3 não deriváveis localmente; roteamento R0 134.980, R1 22.079, R2 21.748, R3 21.744 chamadas) e `c064_g6_evidence_extraction_aggregate.json` (179.739 vizinhanças; 22.795 eventos com interação de dependência entre erros). Verificação independente: 21/21 e 19/19 checks. Estado: **COMPLETE** para a Fase I; G6.3 continua não autorizada e nenhuma política foi aprovada.
