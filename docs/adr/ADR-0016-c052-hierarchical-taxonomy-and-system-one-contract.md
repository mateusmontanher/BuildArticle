# ADR-0016 — Taxonomia hierárquica C0.5.2 e contrato real do System One

**Status:** adotado para o Gate C0.5.2 em 22/11/2026. Taxonomia `pedagogical-hierarchical-c0.5.2-v1` (provisória), protocolo `c0.5.2-jev-hier-choice-noul-v3`, ablação `c0.5.2-jev-noul-flat-v3tax-ablation`.

## Contexto

O C0.5/C0.5.1 usaram uma taxonomia plana de 10 subjects e Noul independentes. A proposta pós-C0.5.1 pede domínios → subdomínios, `Choice` para propor categorias e `Noul` para verificá-las, rejeição open-set e paridade SLAM/STAPLE. O contrato real do System One, verificado em `https://api.typesafe.ai/openapi.json` e em `SKILL.md`, aceita apenas `model`, `state`, `questions` (e `assets`). **Não existe campo `context`**, e `state` não é memória persistente.

## Decisão

1. **Serialização.** O `state` carrega só a evidência do item (direção, atividade, enunciado, referência). O snapshot congelado da taxonomia (definição, escopo por idioma, inclusão/exclusão, exemplos) vai nos `instructions`/`criteria` de cada pergunta, onde a skill coloca contexto de uma pergunta. Nenhum dado de aluno, outcome ou segredo entra na requisição.
2. **Duas etapas.** Etapa 1: `Choice` de domínio, um `Noul` de aplicabilidade por domínio e um `Noul` de competência qualquer (companheiro nulo recomendado pela skill). Etapa 2, só para domínios afirmados: `Choice` de subdomínio e um `Noul` por subdomínio. A etapa 2 depende da resposta da etapa 1 (opções escolhidas pelo código), o caso em que a skill justifica uma segunda requisição.
3. **Regras de decisão em código.** Choice propõe (melhor opção mais as de probabilidade ≥ 0,15, máx. 3); Noul verifica (≥ 0,70 afirma, ≤ 0,30 rejeita, entre = incerto). Estados: `classified`, `out_of_taxonomy`, `ambiguous_requires_review`, `insufficient_source_evidence` (decidido pelo C0 antes de qualquer requisição). Um Noul negativo nunca cria classe. Scores não são probabilidades calibradas.
4. **Ordem das opções do Choice.** A skill e a página de jaggedness documentam viés para a primeira opção. A ordem é uma permutação determinística por item e pergunta, **serializada em ordem de inserção**, porque o JSON canônico do projeto ordena chaves e anularia a permutação (descoberto em teste).
5. **Ablação.** Um `Noul` por folha da taxonomia V3, sem Choice nem portão, só nos itens âncora com V1/V2 em cache, separa o efeito da taxonomia do efeito do protocolo.
6. **Chaves de cache e ledger próprio.** `taxonomy_version` + `annotation_protocol_version` distintos; V1/V2 permanecem imutáveis. Cada requisição tem chave (protocolo, etapa, item, SHA-256 do corpo); uma requisição bem-sucedida nunca é reenviada; falhas ou cobrança incerta param a execução, sem retry.
7. **Orçamento.** Reserva pessimista = `min(65536, ceil(0,4·bytes)+300)` tokens × 42 nano-USD/token (US$ 42 por bilhão de tokens = US$ 0,042/Mtok; erratum de 23/11/2026, o texto original dizia "US$ 42/Mtok") (1,33× a maior razão tokens/byte vista no C0.5/C0.5.1, 0,30), com parada se uma resposta cobrar mais. Regra de redução determinística: STAPLE → âncoras (+ablação) → coorte nova em ordem estratificada por hash, blocos inteiros até o teto.
8. **STAPLE.** Somente a partição `train` (arquivo gold) é consultada para seleção; dev/test não são lidos. Amostragem por pistas superficiais × variantes de tradução, que não são rótulos. Sem histórico, outcomes ou join com SLAM.
9. **Política operacional offline.** P1 (folha conservadora: um subdomínio validado e nenhum concorrente > 0,30) e P2 (domínio: todas as tags validadas no mesmo domínio e nenhum domínio concorrente > 0,30). Nenhuma é promovida; nenhuma lê outcome.
10. **Descoberta.** Itens `out_of_taxonomy` de ambos os datasets são agrupados localmente (n-gramas de caracteres + atributos linguísticos, ligação média, estabilidade por subamostragem). Estados possíveis: `candidate` e `proposed`; `approved` não é produzível. Sem LLM.

## Alternativas consideradas

- Passar a taxonomia em `state` e a pergunta em `context`: o campo não existe.
- Perguntas hierárquicas totalmente especulativas em uma só requisição: ~2× mais tokens por item e perde a gate domínio → subdomínio.
- Embeddings neurais para o agrupamento: não há modelo local aprovado nem dependência no lockfile; um embedding lexical é declarado como proxy, não como medida de competência.
- Subject operacional por maior score: arbitrário e não calibrado (V1).

## Consequências

A taxonomia é uma hipótese de design não validada por humanos; a comparação V1/V2/V3 só tem significado descritivo até haver referência humana. Itens com vocabulário temático puro tendem a `out_of_taxonomy` por desenho. C1/C2 continuam pendentes. [Especificação M1.1](https://app.notion.com/p/4205ccb50fb881a2b2eadc1ea75cfdd5) · [Implementação](../m1_1_c052_implementation.md)
