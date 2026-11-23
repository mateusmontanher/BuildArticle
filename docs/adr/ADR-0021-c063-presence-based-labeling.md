# ADR-0021 — Rotulação linguística por presença (C0.6.3)

**Status:** candidato provisório em 23/11/2026. Estende os ADR-0018/0019/0020 sem substituí-los. Taxonomia original `pedagogical-hierarchical-c0.5.2-v1`, protocolo `c0.6-haiku-direct-v2` e todos os resultados C0–C0.6.2 **inalterados**. Gasto novo: 0 chamadas Jev, 0 US$ (Haiku sob a assinatura).

## Contexto

O classificador deixa de inferir a intenção pedagógica do Duolingo e passa a identificar **quais conteúdos linguísticos da taxonomia estão presentes** na referência-alvo de um exercício canônico. A hipótese: parte da instabilidade do Haiku v2 (conjunto exato idêntico em 47,5% dos itens do C0.6.2) vinha de pedir importância pedagógica em vez de conteúdo.

## Decisão

1. **Taxonomia nova** `linguistic-presence-c063-v1` (`data/taxonomy/`), mesmos 11 domínios e 38 IDs, definições reescritas (`definitions.py`) com regra positiva/negativa, papel do prompt (só desambiguação), exemplos e `representability_status`. Seis definições ficam `requires_definition_decision` com leitura provisória conservadora e implicações de cobertura registradas; nenhum subject novo. O arquivo é congelado antes de qualquer inferência.
2. **Protocolo novo** `c0.6.3-haiku-presence-v1`: uma frase de tarefa, sem teste de escolha obrigatória, sem limite de 5, sem força strong/moderate; evidência verbatim só no alvo (`context_text` opcional do prompt); `none` ≠ `insufficient_source_evidence`. O protocolo v2 e seus arquivos permanecem imutáveis e são o braço A.
3. **Desenho**: Estágio 1 = 20 âncoras históricas, braços A (cache), B (prompt novo + taxonomia antiga) e C (prompt novo + taxonomia nova), dois passes; Estágio 2 = 80 chaves novas, A vs C, dois passes. Mesmos bytes de entrada por shard em todos os braços, diretórios de run opacos e nenhum acesso a saídas de outros runs.
4. **Infra mínima**: fila C0.6 reutilizada com `validator` opcional (compatível); fila própria `c063-queue.sqlite3`; reivindicação idempotente, replay sem escrita, retentativa única (`prepare_retry`), métricas stdlib-only compartilhadas com o bundle.
5. **Jev Noul-flat**: apenas plano e orçamento (`authorized=false`); nenhuma chamada.

## Alternativas descartadas

Reusar o texto antigo com remendos; usar Jev ou ensemble como classificador; ajustar a taxonomia depois de olhar o Estágio 2; transformar o limite de 5 em parâmetro do braço C; contar omissão (sujeito nulo, artigo zero) como presença sem trecho verbatim.

## Consequências

Reprodutibilidade claramente maior em C (exato 53,8% → 78,8%; Jaccard 0,744 → 0,950 nos 80 itens novos), com densidade ×2,3 e sem ouro humano; a defensabilidade só foi checada por diagnóstico de IA. O ganho é pequeno em en>pt. O braço C nunca marcou ambiguidade. Escala continua bloqueada até haver decisão sobre as 6 definições e anotação humana cega. O erro de execução (batch overwrite) e a diferença CRLF/LF estão registrados no bundle (`audit/repair_log.md`, `audit/plan_addendum_hashes.json`).
