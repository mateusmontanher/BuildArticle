# C0.6 — relatório de uso, custo e quota

**Nenhum gasto medido em USD.** As execuções Haiku usam a assinatura do harness (T3 Code / Claude Code), sem ledger de preço por token; nenhuma chamada paga de API (Jev ou outra) foi feita. Nenhuma autorização financeira nova foi pedida nem usada. **Nenhum limite de uso/taxa foi atingido** (0 erros de quota em 22 execuções).

`subagent_tokens` é o agregado informado pelo harness por execução de worker; **não separa** entrada/saída/cache e não é convertível em USD. Tratar como unidade de quota relativa.

## Uso medido (tabela `batches` da fila; reprodutível com `python -m buildarticle.data.c06.analysis`)

| Passe | Execuções | Itens (incl. repetições) | subagent_tokens | Tempo de worker (s) |
|---|---|---|---|---|
| pilot-primary (v1) | 9 | 202 | 882.190 | 1.197 |
| pilot-review (v1) | 2 | 40 | 198.754 | 281 |
| pilot-v2 | 3 | 65 | 302.482 | 449 |
| pilot-v2-retest | 4 | 69 | 392.158 | 567 |
| full-v2-pass1 (produção) | 4 | 200 | 535.255 | 1.027 |
| **Total** | **22** | **576** | **2.310.839** | **3.521** |

Execuções (agentId → shard): pilot-primary 00 `a8a717831da865421`, 01 `ab37b28fe38d3a21b`, 02 `a9ec4f6a556867c7f`, 03 `aec9a87caf5be5741`, 04 `aae21befcfe16b821`, 05 `a971e118708344bdb`, 06 `ab763753ba6aff0ad`, 07 `a9030d5736fd78ecb`, repetição P105 `ae1868864ecdff904`; review 00 `a533e3b1afca31af6`, 01 `a23b4cdd2cd4538dd`; v2 00 `ac97b5843bf41ce13`, 01 `a601c2a38a811c5a1`, 02 `aa107cb3e1f9a6e54`; v2-retest 00 `adc5963bc669e25e2`, 01 `a8eb80b5516c343b6`, 02 `a9f9c994fd8263040`, repetição de 4 itens `a71e26f2b42838c34`; produção 0000 `aa30a7d87110f992d`, 0001 `ac4aa72bb971db3c5`, 0002 `a805605fb3fe1bf28`, 0003 `a60e48028c054302d`.

Repetições/falhas: 1 item (v1) e 4 itens (v2) com ID de subdomínio sem prefixo de domínio → `failed_retryable` → resolvidos na tentativa 2; 0 `failed_permanent`.

## Modelo de custo observado

- Custo fixo por worker ≈ **66 mil** (execução de 1 item: 66.624; 4 itens: 79.460), dominado por leitura de instruções + taxonomia (~24 KB).
- Em shards de 50: 129.861–142.524 (média 133.814) ⇒ **≈ 2.676 tokens/chave**, marginal ≈ 1,4 mil/item.
- Duração média de shard de 50: ≈ 257 s.

## Previsão para o corpus completo (EXTRAPOLAÇÃO; medido só com n=50)

| Cenário | Shards | Tokens de subagente | Tempo de worker | Tempo corrido com 4 em paralelo |
|---|---|---|---|---|
| 1 passe, 22.284 chaves restantes, shards de 50 | 446 | ≈ 59,7 M | ≈ 31,8 h | ≈ 8 h |
| 2 passes independentes (camadas estável/disputada) | 892 | ≈ 119 M | ≈ 63,6 h | ≈ 16 h |
| 1 passe, shards de 100 (não testado; risco de truncar a escrita) | 223 | ≈ 45 M (inferido do modelo linear) | — | — |
| Sem deduplicação (32.558 hashes, 1 passe) | 651 | ≈ 87 M | — | — |

A deduplicação por chave de conteúdo economiza ≈ 31% e força consistência. O limite real de quota da assinatura é desconhecido; a decisão de prosseguir exige que o pesquisador confirme que a cota comporta ≈ 60–120 M tokens de subagente, ou aceite executar em lotes bounded ao longo do tempo. Efeito de menor esforço (`medium`/`low`) **não foi medido**; manter `high` como solicitado; reportar como opção a testar com o mesmo teste-reteste.

## Parada e retomada

Checkpoint a cada lote: `data/processed/m1_1_c06/checkpoint-full-v2-pass1.json` (`last_completed_batch`, contagens de pendentes/completos/ambíguos/falhos, versões, configuração de modelo, totais de uso). Reivindicações não concluídas são devolvidas com `release` (→ `failed_retryable`); nada é reiniciado do zero. Ao atingir limite do harness/provedor: parar, não contornar, retomar do checkpoint.
