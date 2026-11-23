# ADR-0017 — Evidência morfossintática (spaCy) no `state` do Jev (V4)

**Status:** adotado para o Gate C0.5.3 em 23/11/2026. Protocolo `c0.5.3-jev-hier-spacy-state-v4`, esquema de análise `c0.5.3-spacy-analysis-v1`. Taxonomia `pedagogical-hierarchical-c0.5.2-v1` e baseline V3 (`c0.5.2-jev-hier-choice-noul-v3`) **inalterados**. Inferência paga **não autorizada** neste ADR.

## Contexto

O V3 classificou itens SLAM/STAPLE só com o texto do enunciado e da referência. A hipótese H1 é que acrescentar análise morfossintática explícita ao `state` melhora a consistência das decisões do Jev. A comparação só é interpretável se a única diferença for essa evidência, e se a análise não impuser perspectiva anglocêntrica nem inventar fatos.

## Decisão

1. **spaCy como camada padrão, com modelos treinados fixados.** `spacy>=3.8,<3.9` e `en_core_web_sm`, `es_core_news_sm`, `fr_core_news_sm`, `pt_core_news_sm` 3.8.0 em `pyproject.toml`/`uv.lock`. `ner` é excluído. Um pipeline só é aceito se anotar TAG, POS, MORPH, LEMMA e DEP e tiver o componente `parser` (`capability_gaps`); `spacy.blank` e pipelines só de tokenização são recusados e o idioma é reportado como indisponível, nunca substituído. No inglês a morfologia vem do `tagger` + `attribute_ruler` (tabela de tags), não de um `morphologizer`; isso é declarado no manifesto e no `state`.
2. **Um item canônico, uma análise, dois papéis.** `source_prompt` e `target_reference` são analisados separadamente com o pipeline do **idioma do payload** (`source_language`/`target_language`), nunca pelo nome da trilha. Referências SLAM em lista de palavras viram um `Doc` sobre as palavras exatas (sem reespaçar nem inventar pontuação). Escuta sem texto recuperável continua `insufficient_source_evidence`, sem requisição.
3. **Ausência honesta.** Feature que o modelo não devolveu é `unspecified` (desconhecida); grupo avaliado sem ocorrência é `none_observed`; grupo que não pode ser avaliado é `not_assessable:short_text` ou `:no_usable_parse` (menos de 3 tokens de conteúdo; 2 bastam para sintagma nominal). Concordância é `match`/`mismatch`/`unknown`; gênero é `not_applicable` no inglês. Referências em lista de palavras não têm pontuação, então um "?" ausente não é evidência de não-pergunta.
4. **V4 = V3 + um campo.** `state` ganha apenas `linguistic_analysis` (ao final), com tokens compactos, sinais estruturais e proveniência `machine_inferred` com uma ressalva explícita de que não são rótulos nem verdade. Perguntas, ordem das opções, taxonomia, limiares (0,70/0,30/0,15/3), modelo e regras de decisão são as **mesmas funções** do V3; `assert_controlled` prova que o corpo da requisição só difere dentro de `state`. Nenhum campo `context`. A heurística de idioma por stop words é só flag local de QA e **não** chega ao Jev.
5. **STAPLE.** Só o enunciado e **uma** tradução aceita designada (a primeira, em ordem canônica, sem dígitos; senão a primeira) são analisados. As demais traduções aceitas não são analisadas, classificadas nem alteradas; o subject pertence à questão canônica. O estado continua levando as mesmas seis traduções-exemplo do V3.
6. **Identidade de cache.** A chave da análise inclui esquema, hash do **código do extrator**, pacote, versão e configuração do modelo, item, papel e texto; o `annotation_protocol_version` do `label_cache` ganha o sufixo `@<impressão digital>`. Trocar modelo, versão ou lógica cria uma chave nova; V1/V2/V3 nunca são sobrescritos.
7. **Pago desligado por padrão.** `c053-*` usa ledger próprio (`c053_*`), `paid_calls_enabled=false` e um `Runner` que só reserva orçamento se habilitado; replay não exige autorização. `c053-run` exige o fingerprint exato do plano selado. O hash de taxonomia/crosswalk normaliza CRLF→LF (corrige a limitação de portabilidade do C0.5.2 para este gate).
8. **Amostra pareada congelada** antes de qualquer chamada: itens com V3 em cache e análise utilizável; forçados = âncoras V1/V2/V3, `out_of_taxonomy` e STAPLE; demais por quota por célula (trilha × status V3) em round-robin hash-ordenado sobre modalidade × expressão curta × multilabel × tempo-alvo. Sobre-representa falhas do V3; pesos por célula são fornecidos.
9. **Descoberta estrutural (H3).** Vetor com UPOS, relações de dependência, FEATS e flags, **sem palavras**; mesmo algoritmo do V3 (ligação média, corte 0,62, subamostras de 80%). Estados `candidate`/`proposed`; `approved` não é produzível. Avaliação nos dois espaços, ARI contra o baseline lexical, flag de apenas-tópico, dicas de construção separadas de dicas de mera presença.
10. **Convenções de resposta.** UI `correct=1`; P `Y_error=1` é erro; conversões explícitas em `c053.response`; resposta fora do catálogo é `not_in_known_set`, não erro universal.

## Alternativas consideradas

- Pedir ao Jev para "confiar" no spaCy: contradiz a natureza inferida; a ressalva vai no estado.
- Analisar todas as traduções aceitas do STAPLE: decisão do pesquisador contra; sem invariância gramatical exigida.
- Mudar a taxonomia ou os limiares junto com o spaCy: confundiria o efeito; fica para ablações versionadas posteriores.
- Embeddings neurais no descobrimento: fora do experimento primário.

## Consequências

O custo por requisição sobe cerca de 3,3 KB (≈ +20% de bytes). Modelos `sm` erram em textos curtos (ex.: "Niñas" → PROPN); isso é visível nos dados e declarado ao Jev. Sem referência humana, V4 só pode ser comparado a V3 descritivamente. C1/C2 e M1 permanecem pendentes. [Especificação](https://app.notion.com/p/4215ccb50fb881659088caea8e273467) · [Implementação](../m1_1_c053_implementation.md)
