# ADR-0018 — Rotulagem pedagógica direta por LLM (C0.6), independente do Jev

**Status:** adotado como candidato provisório em 23/11/2026. Protocolos `c0.6-haiku-direct-v1` (exploratório) e `c0.6-haiku-direct-v2` (candidato). Taxonomia `pedagogical-hierarchical-c0.5.2-v1` **inalterada**. Sem gasto pago novo.

## Contexto

V1–V4 (Jev, taxonomias plana/hierárquica, spaCy no estado) montaram a infraestrutura de dados mas não demonstraram qualidade pedagógica (V4 × V3 inconclusivo; V4 pareceu espelhar features do spaCy). Testa-se a hipótese mais simples: um modelo barato e capaz interpreta o exercício diretamente.

## Decisão

1. Haiku 5.5 (esforço alto) classifica itens canônicos; Sonnet 5.5 supervisiona, valida, amostra e adjudica. Não se usa spaCy nem estado Jev; spaCy fica para adjudicação posterior e isolada.
2. Saída estruturada com IDs reais de subdomínio, evidência **verbatim** validada por código, `evidence_strength` qualitativa, sem confiança numérica; estados compatíveis (`classified`, `ambiguous_requires_review`, `out_of_taxonomy`, `insufficient_source_evidence`).
3. Unidade de classificação = **chave de conteúdo** (idiomas + enunciado + referência); rótulos propagam aos hashes. STAPLE usa uma referência designada (mesma regra do V4); demais traduções aceitas ficam intactas.
4. v2 substitui v1 como candidato: teste do erro concreto, ≤5 tags, sem `weak`; passes independentes definem camadas `stable`/`disputed`.
5. Fila SQLite própria (não toca o banco de identidade); proveniência obrigatória; `human_gold` nunca gravável.
6. Rótulos exploratórios e validados são fronteiras distintas: nada aqui é validado.

## Alternativas descartadas

Reabrir taxonomia ou thresholds (adiado: propostas só em `out_of_taxonomy_candidate`); correção silenciosa de IDs inválidos (esconderia falhas; repetição explícita); calcular F1 contra V3/V4 (não é verdade de campo).

## Consequências

Concordância com V3/V4 ≠ acurácia. Reprodutibilidade de conjunto de tags é baixa (≈35% idêntico em teste-reteste); por isso o uso em larga escala exige 2 passes e anotação humana cega antes de qualquer alegação. A orquestração via `delegate_task` do T3 não pôde ser usada nesta sessão (servidor MCP indisponível); o `Agent` nativo foi o substituto, com identidade de modelo apenas auto-reportada.
