# C0 — Contagem de itens e cobertura

| Dataset/trilha | Eventos observados | Registros de fonte | Itens de fonte | Itens canônicos classificáveis | Eventos sem evidência | Cobertura dos eventos | Redução na base classificável |
|---|---:|---:|---:|---:|---:|---:|---:|
| SLAM en_es | 1.054.368 | 1.054.368 | 1.054.368 | 10.420 | 297.005 | 71,83% | 98,62% |
| SLAM es_en | 189.148 | 189.148 | 189.148 | 8.313 | 86.036 | 54,51% | 91,94% |
| SLAM fr_en | 412.155 | 412.155 | 412.155 | 8.825 | 88.431 | 78,54% | 97,27% |
| STAPLE en_hu | 0 | 6.000 | 5.000 | 5.000 | 0 | — | 0% |
| STAPLE en_ja | 0 | 4.500 | 3.500 | 3.500 | 0 | — | 0% |
| STAPLE en_ko | 0 | 4.500 | 3.500 | 3.500 | 0 | — | 0% |
| STAPLE en_pt | 0 | 6.000 | 5.000 | 5.000 | 0 | — | 0% |
| STAPLE en_vi | 0 | 5.500 | 4.500 | 4.500 | 0 | — | 0% |

Hits, identidades ambíguas, itens em revisão e reaproveitamento entre datasets foram zero em todas as trilhas. A coluna de itens canônicos também é a de misses simulados. A elegibilidade para execução é zero no C0. A taxa de redução usa como denominador as ocorrências de fonte com evidência suficiente. Os dados detalhados estão em [m1_1_c0_metrics.json](../manifests/m1_1_c0_metrics.json).

## Reconciliação

- **112 arquivos** e **20 grupos SHA-256 de duplicatas** conferidos contra o inventário M1. O mapa de arquivos tem uma entrada adicional para o `train` ausente de SLAM `es_en`.
- **SLAM** contém 1.655.671 registros de ocorrência distintos em oito arquivos de instâncias. Os IDs nativos identificam ocorrências nesta versão. As assinaturas M1 por tokens (16.904, 13.694 e 11.991) formam outra unidade, pois incluem UD e omitem o enunciado observado. O C0 obteve 27.558 itens classificáveis a partir de 1.184.199 ocorrências elegíveis, redução de 97,67% nesse denominador.
- **M1** preparou 1.619.729 eventos para 6.448 estudantes e roteou outros 35.942 para o fluxo de exclusões da montagem. O denominador C0 parte das ocorrências reconstruídas, incluindo as que a montagem M1 não emitiu. As duas políticas de exclusão respondem a perguntas diferentes.
- **STAPLE** contém 21.500 blocos gold e 5.000 registros blind vinculados ao gold após confirmação de trilha, partição, ID e enunciado. O mapa preserva 26.500 registros. A unidade de fonte é o bloco de enunciado mais alternativas. O escopo M1 inclui 5.000 blocos `en_pt`. As quatro outras direções compõem uma auditoria do corpus local fora da simulação principal.
- **Total** de 1.682.171 vínculos no mapa e 49.058 itens canônicos classificáveis. A simulação principal considera SLAM + STAPLE `en_pt`, com 32.558 misses distintos. Os 16.500 restantes pertencem à análise das quatro trilhas adicionais.

## Exclusões por resultado observado no SLAM

| Trilha | Acertos excluídos / acertos | Erros excluídos / erros |
|---|---:|---:|
| en_es | 189.210 / 750.023 (25,23%) | 107.795 / 304.345 (35,42%) |
| es_en | 58.501 / 125.653 (46,56%) | 27.535 / 63.495 (43,37%) |
| fr_en | 55.505 / 283.157 (19,60%) | 32.926 / 128.998 (25,52%) |

O outcome foi agregado após o mapeamento e permaneceu fora da identidade e da decisão de classificabilidade. A cobertura difere por trilha e resultado. Uma análise futura restrita a itens rotuláveis pode mudar a distribuição de exemplos e os históricos disponíveis. Nas partições oficiais de origem, 6.362, 4.649 e 5.444 itens classificáveis, respectivamente, reaparecem em duas ou mais partições. Essa sobreposição de itens não representa sobreposição de estudantes no split congelado do estudo.
