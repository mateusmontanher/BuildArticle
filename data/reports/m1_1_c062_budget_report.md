# C0.6.2 financial report (Jev V3 census)

## Authorization and invariants

* Authorization: the researcher's explicit instruction in the C0.6.2 prompt, section 0, for **exactly one** plan — the C0.6.1 *census of 200 production content keys* — with fingerprint `2b06c1359744196b7545338f7280045cb3f989b8c6ba8dfb81eec6fa2b847307`, a hard ceiling of **USD 0.15**, at most **392** new requests, model `jev-1.14.0`, protocol `c0.5.2-jev-hier-choice-noul-v3`, taxonomy `pedagogical-hierarchical-c0.5.2-v1`. No earlier authorization and no remaining Jev balance was assumed; no other paid service was used.
* The historical planning record keeps `authorized=false` (see `approved_plan.json`, key `historical_planning_record`); a separate execution-authorization record (`c062_execution_authorization`) was written for this run and bound to a dedicated ledger (`c062_scope`).
* Pre-execution checks (all passed, `preflight` in `approved_plan.json`): the plan re-derived from the frozen queue, routing policy and V3 cache reproduced the authorized fingerprint and the stored item list exactly; 200 unique production keys; 196 keys needing inference + 4 valid V3 cache hits; all 392 worst-case request SHA-256 digests matched the plan; the item state sent to Jev is restricted to `{task, prompt, target_reference}` and no Haiku/pass/tag term occurs in any request; price confirmed on the provider's models page at USD 42 per billion input tokens (42 nano-USD per token, output free), identical to the code constant; pessimistic plan cost USD 0.11987 ≤ ceiling.
* Reservation rule (before every item and every request): accounted spend + the item's documented worst-case reservation (plan) / the request's pessimistic reservation (`min(65536, ceil(0.4·bytes)+300)` input tokens × 42 nano-USD) must not exceed USD 0.15; otherwise the run stops without sending. Failures or uncertain billing stop the run and are never retried. Requests are keyed by (protocol, stage, item hash, request SHA-256), so a replay re-sends nothing.

## Execution result (actual, from the ledger)

| quantity | value |
|---|---|
| items executed (new inference) | 196 |
| valid V3 cache hits reused (no new request) | 4 |
| requests sent / succeeded / failed / uncertain | 384 / 384 / 0 / 0 |
| authorized maximum requests | 392 |
| input tokens (sum of provider-reported usage) | 1,203,285 |
| output tokens (free) | 127,542 |
| actual billed total (USD) | 0.050538 |
| independent recomputation (tokens × 42 nano-USD) matches ledger | True |
| hard ceiling (USD) | 0.15 |
| fraction of ceiling used | 33.7% |
| original expected cost / pessimistic estimate (USD) | 0.046029 / 0.11987 |
| actual vs expected | +9.8% |
| original expected requests / actual | 377.6 / 384 |
| duplicate request keys / retries / reservation overruns | 0 / 0 / 0 |
| observed cost per newly classified item (USD) | 0.000258 |
| observed cost per request (USD) | 0.000132 |
| requests per item | 1.959 (stage 2 skipped for 8 items that stopped after stage 1) |
| historical cost of the 4 cache-hit items (not re-spent) | USD 0.000912 |

Per-request detail: `request_ledger.jsonl` (cumulative billed amount after each request). All 384 requests succeeded on the first attempt; no request was retried or re-billed.

## Extrapolation (indicative only, not an authorization)

At the observed mean of USD 0.000258 per item, a Jev V3 census of the remaining 22,284 audited content keys would cost about USD 5.75; a routed 72.5% subset about USD 4.17. These figures assume the 200-key sample is representative, which was not tested. The earlier planning artefact recorded a Jev balance of about USD 4.80 as *context, not authorization*; that figure was not re-verified here.
