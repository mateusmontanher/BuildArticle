# G6 Phase II — relatório de integridade da baseline da Fase I

Executado em 2026-11-26 por `scripts/g6_phase2_local_preparation.py` (leitura local guardada da
projeção restrita de treino; saída agregada em `data/reports/c064_g6_phase2_baseline_integrity.json`).
Resultado: **PASS 38/38**. Nenhuma discrepância de integridade; a Fase I não foi reaberta.

## Fingerprints completos verificados (recomputados, não copiados)

| Artefato | SHA-256 | Método |
| --- | --- | --- |
| Projeção restrita de treino (lógico) | `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938` | recomputado linha a linha com código separado de `VerifiedRows`; metadado idêntico; 535.638 linhas |
| Store de anotações congelado (físico) | `c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303` | SHA-256 do arquivo SQLite |
| População de padrões do piloto | `1842ab89522560b40700e41cc943f80a0d887ae5b320c1a7ca211a42c66f14b1` | `population.run()` refeito sobre a projeção verificada |
| Política preliminar de elegibilidade | `d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1` | fingerprint semântico; status PRELIMINARY_FROZEN; 27 candidatos |
| Taxonomia v2.1 (`shared_taxonomy.json`, LF) | `0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081` | CRLF→LF (convenção v1/v2/v2.1); 38 subjects |
| Bundle V3 da Fase I | `3534fbe35bf50690fe8f939826f0cd93952a53313c98870d2fea52b978c2b202` | bytes do ZIP |
| Protocolo de partição (G5.2-R) | prefixo `82fa25f5` | não recomputado aqui: é insumo do verificador de partição 14/14 da Fase I; a pertença 535.638/1.815 foi reconfirmada |

Os seis artefatos do manifesto de encerramento conferem (relatórios JSON comparados em bytes e,
quando necessário, com CRLF→LF — distinção documentada da árvore de trabalho no Windows). HEAD
= `e81026a`; nenhum arquivo versionado da Fase I modificado.

## Contagens reconfirmadas

535.638 eventos; 1.815 alunos; 1.699.654 tokens; 185.891 tokens incorretos; 396.740 eventos
integralmente corretos; 138.898 com erro; 12.904 grafos em quarentena; 134.980 eventos com erro e
387.754 corretos estruturalmente utilizáveis; 29.513 padrões (22.079 com erro, 7.434 corretos);
112.901 reutilizações potenciais; 179.739 vizinhanças; 22.795 eventos com interação de
dependência; 18 estratos probabilísticos e 9 dirigidos.

## Reconciliação com o Notion

O Notion §22 ainda registra "Status Phase I: PARTIAL" (checkpoint anterior, bundle V2
`de9b4ed9…`). Os artefatos locais verificados (`e81026a`, manifesto de encerramento, revisão
independente, bundle V3) estabelecem COMPLETE. O Notion recebe uma nota de reconciliação que
preserva o registro histórico em vez de apagá-lo.
