# M1.1 C0.5 — Micropiloto de subjects

O lote de dez estudantes gerou 490 tentativas preservadas. O Jev atribuiu tags a 218 dos 297 itens canônicos enviados e se absteve em 79. A cobertura operacional foi de 283 tentativas (57,76%). O cache reaproveitou resultados em um rerun com CSVs idênticos e zero novas chamadas. Os smoke tests de P e Transformer passaram sobre 283 tentativas reais rotuladas. Os resultados são exploratórios e permanecem sem revisão pedagógica especializada.

## Amostra congelada

Semente `20261122`. A amostra vem exclusivamente de estudantes do split de treino e de tentativas do treino oficial, com 5 estudantes de cada trilha. Dos 1.815 estudantes de `en_es` e 850 de `fr_en` com dados nessa interseção, 56 e 73, respectivamente, atenderam à regra de histórico curto, dias, sessões e itens únicos elegíveis. Seleção por comprimento e desempate por hash. O `train` oficial de `es_en` continua ausente.

| Alias | Tentativas | Itens únicos elegíveis | Escuta excluída | Dias distintos | Intervalo relativo em dias | Tentativas rotuladas |
|---|---:|---:|---:|---:|---:|---:|
| en_es-01 | 50 | 50 | 0 | 4 | 0,006–8,173 | 32 |
| en_es-02 | 54 | 33 | 21 | 4 | 0,006–3,158 | 18 |
| en_es-03 | 59 | 36 | 23 | 2 | 0,015–2,117 | 22 |
| en_es-04 | 67 | 35 | 32 | 3 | 1,042–3,079 | 22 |
| en_es-05 | 68 | 60 | 8 | 2 | 0,008–1,683 | 35 |
| fr_en-01 | 31 | 31 | 0 | 2 | 0,008–1,178 | 31 |
| fr_en-02 | 36 | 32 | 4 | 3 | 0,003–2,697 | 23 |
| fr_en-03 | 37 | 37 | 0 | 2 | 5,044–16,360 | 33 |
| fr_en-04 | 43 | 29 | 14 | 2 | 0,421–1,402 | 27 |
| fr_en-05 | 45 | 44 | 0 | 6 | 0,003–27,991 | 40 |

A reconstrução repetiu a amostra congelada com SHA-256 `f615710cd9bb7fba5ee7166db90cab3dcc2af902f02a54767c661b45f34af99f`.

Há 297 itens canônicos no lote, 168 em `en_es` e 129 em `fr_en`. As 102 tentativas de escuta sem áudio são 72 padrões de evidência parcial e conservam hash canônico vazio. As 388 ocorrências elegíveis convergiram para 297 requisições, evitando 91 envios por repetição. Entre os resultados, 218 itens classificados cobrem 283 tentativas e 79 abstenções cobrem outras 105. Das 490 tentativas, 376 foram acertos e 114 erros. Nos 283 eventos rotulados, foram 214 acertos e 69 erros. As exclusões alteram a composição da amostra e a cobertura é desigual por trilha (129/298 em `en_es`, 154/192 em `fr_en`).

## Taxonomia e revisão humana

A taxonomia provisória tem dez classes. Nove foram observadas neste lote e 116 itens receberam mais de uma tag. Artigos e determinação apareceram em 118 itens. Tempo e aspecto apareceram em três, e ligação entre orações ficou sem cobertura. A mesma estrutura de categorias se aplica a inglês, espanhol, francês e português. O STAPLE não fez parte desta execução paga.

Para revisão manual, o item `02cd477a9a49…` atribuiu 0,91 tanto a determinação quanto a concordância nominal em uma expressão francesa curta. No item `4316768e78db…`, uma saudação interrogativa recebeu 0,93 para interrogativas e expressão formulaica. A regra lexical resolve ambos os empates para fins de integração. No item `8d33bc3e3276…`, referência pronominal ficou pouco acima de tempo/aspecto. O desempate e a margem devem ser revisados no C1, junto às fronteiras entre presença gramatical e foco pedagógico. As 79 abstenções se dividem em 40 itens com suficiência abaixo do limiar e 39 sem um subject acima do limiar.

## Arquivos locais

- `data/reports/m1_1_micro_pilot_events.csv` preserva uma linha por tentativa. É possível revisar ordem, reaproveitamento por hash, ausências, outcomes observados e subject operacional.
- `data/reports/m1_1_micro_pilot_items.csv` reúne 297 itens canônicos e 72 grupos de evidência parcial. É possível rever evidência, modalidade, todas as tags, pontuações Noul, versão, proveniência e frequências.
- `data/processed/m1_1_c0_5/manifest.json` registra o plano, as versões, o commit e os resultados. O plano inteiro, os CSVs e as evidências por chamada são locais.

[Jev e orçamento](m1_1_c0_5_jev_usage.md) · [Modelos e QA](m1_1_c0_5_ml_smoke_tests.md) · [Taxonomia](../taxonomy/pedagogical-c0_5-provisional-v1.json) · [Implementação](../../docs/m1_1_c0_5_implementation.md)
