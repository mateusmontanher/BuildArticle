# C0.5.3 — relatório financeiro (Stage B executado)

**Status de autorização: AUTHORIZED (Stage B).** O pesquisador autorizou, em 23/11/2026, gasto
adicional máximo de **US$ 0,15** exclusivamente para este plano (fingerprint `2141274c54ecfdefd182e6a6d50338317ce572a7850bc250ef56ed0fadbf4c46`:
201 itens, no máximo 402 requisições, `jev-1.14.0`). O plano selado (abaixo) conserva o rótulo
`NOT_AUTHORIZED` de quando foi congelado; a autorização veio depois e não alterou o plano. Preço verificado na
documentação oficial: US$ 42 por **bilhão** de tokens de entrada (US$ 0,042 por Mtok), saída gratuita.

## Execução real (ledger `c053_requests`)

| campo | valor |
|---|---|
| authorized_ceiling_usd | 0.15 |
| requests_recorded | 381 |
| successful_requests | 381 |
| failed_requests | 0 |
| uncertain_charges | 0 |
| max_requests_authorized | 402 |
| input_tokens | 1747951 |
| output_tokens | 118214 |
| tokens_reconcile_with_responses | True |
| billed_usd | 0.073413942 |
| billed_equals_tokens_x_price | True |
| remaining_budget_usd | 0.076586058 |
| duplicate_item_stage_requests | 0 |
| items_with_at_least_one_request | 201 |
| planned_items | 201 |
| reservation_overruns | 0 |
| stage_counts | {'subdomain': 180, 'domain': 201} |
| retries | 0 |

Zero retentativas. Falha, cobrança incerta ou estouro de reserva parariam a execução.

## Plano congelado (dry-run original)


| Item | Valor |
|---|---|
| Protocolo | `c0.5.3-jev-hier-spacy-state-v4` (modelo `jev-1.14.0`) |
| Itens na amostra pareada | 201 |
| Blocos no plano | 201 |
| Requisições máximas | 402 (domínio + subdomínio por item) |
| Preço de entrada | 42 nano-USD/token (US$ 42 por bilhão de tokens = US$ 0,042/Mtok); saída gratuita |
| Teto pessimista do plano | US$ 0.1460 |
| **Teto proposto (apenas proposta)** | **US$ 0.15** |
| Custo esperado (calibrado no V3 real) | US$ 0.0648 (1543602 tokens) |
| Gasto V3 real nos mesmos itens | US$ 0.0479 |
| Extra mediano de estado por requisição | 3294 bytes |
| Hits de cache V4 | 0 |
| Fingerprint do plano | `2141274c54ecfdefd182e6a6d50338317ce572a7850bc250ef56ed0fadbf4c46` |

**Regra de reserva:** min(65536, ceil(0.4 x request_bytes) + 300) input tokens per request; the run stops if a response bills more than reserved.
**Regra de preenchimento/redução:** Blocks (one item = domain request + optional subdomain request) are added in the fixed order anchors, out_of_taxonomy, STAPLE, stratified round robin (SHA-256 order inside each tier) while the cumulative pessimistic bound stays within the ceiling; the first block that would exceed it stops the fill. No V4 output, outcome or score is used. Zero retries.

**Base do custo esperado:** real V3 input tokens for the same items + extra V4 state bytes x 0.30 tokens/byte per request (assumes the same stage-2 gating as V3).

## Curva custo × itens (limite pessimista)

| teto US$ | blocos | pessimista US$ |
|---|---|---|
| 0.10 | 136 | 0.099615 |
| 0.15 | 201 | 0.145953 |
| 0.20 | 201 | 0.145953 |
| 0.25 | 201 | 0.145953 |
| 0.30 | 201 | 0.145953 |
| 0.40 | 201 | 0.145953 |

Execução: `c053-run --approved-plan <fingerprint>` com `JEV_API_KEY` do `.env`, zero retentativas, parada em qualquer falha, cobrança incerta ou estouro de reserva, replay idempotente.
