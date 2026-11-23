# C0.5.3 — relatório financeiro (dry-run)

**Status de autorização: NOT_AUTHORIZED.** `paid_calls_enabled = false`. Autorizações dos gates C0.5,
C0.5.1 e C0.5.2 não se aplicam. Nenhuma requisição ao provedor foi feita neste gate (0 chamadas, US$ 0,00).

| Item | Valor |
|---|---|
| Protocolo | `c0.5.3-jev-hier-spacy-state-v4` (modelo `jev-1.14.0`) |
| Itens na amostra pareada | 201 |
| Blocos no plano | 201 |
| Requisições máximas | 402 (domínio + subdomínio por item) |
| Preço de entrada | 42 nano-USD/token (US$ 42/Mtok); saída gratuita |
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

Execução futura (somente após autorização expressa deste teto e deste fingerprint): `c053-run
--approved-plan <fingerprint>` com `JEV_API_KEY` do `.env`, zero retentativas, parada em qualquer falha,
cobrança incerta ou estouro de reserva, replay idempotente sem novas chamadas.
