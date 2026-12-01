# B1 legacy findings (FSE0-B1)

Task: B1.5. Scope: verified findings F1 to F7 that drive the FSE competitor adapters. Every item was
checked by reading the code at the cited lines on 2026-11-30. No LP1, LP2, V2.1, P or Jev artefact
was edited. Citations use the repository-relative path and the line range read.

Status key: CONFIRMED (read directly), CONFIRMED WITH NOTE (read directly, one qualification).

## F1. Outcome legend missing from the calendar-v2 serializer (decision D-15, finding N7)

Status: CONFIRMED.

- `src/buildarticle/longitudinal/contracts.py:323-379`: `serialize_history_calendar_v2` emits
  `"outcome": e.y` (0, 1 or null) for each event. The only semantic text is
  `"outcome and effective practice apply only to target; secondary tags are metadata"`
  (lines 375-377). No encoding of 0, 1 or null is given in the payload.
- `src/buildarticle/longitudinal/contracts.py:309-313`: the LP1 serializer
  (`serialize_history`) does explain the outcome in its `x` field description. The calendar-v2
  path does not have this.
- `src/buildarticle/longitudinal/adapters/qwen_adapter.py:76-78`: the DeepSeek system prompt says
  the fields are "explained in its 'legend'". The calendar-v2 payload has no such legend.
- `src/buildarticle/longitudinal/adapters/llm_v2.py:494-498`: the LLM path calls the bare
  serializer for calendar-v2, so the DeepSeek request carries no legend.
- `src/buildarticle/longitudinal/adapters/jev_adapter.py:159-160`: the Jev calendar legend is off by
  default (`calendar_serialization_v2=False`, `calendar_legend_v2_1=False`).
- `src/buildarticle/longitudinal/adapters/jev_adapter.py:247-273`: when enabled, the Jev legend is
  inserted only under `state.history.legend` (lines 272-273).

Consequence for the final report: the LP2 DeepSeek arm used `calendar-v2` with no legend
(`configs/longitudinal/lp2_llm_config.json:12`, `"history_serialization": "calendar-v2"`). It has
the same legend defect as Jev V2 (N1). **The LP2 DeepSeek arm must be labelled "legend-deficient,
effect unknown" in the final report and must not enter any confirmatory conclusion.** The LP-R
matrix did not record this defect for DeepSeek.

## F2. No idempotency for paid requests; every retry is a new paid call

Status: CONFIRMED.

- `src/buildarticle/longitudinal/adapters/jev_adapter.py:715-717`: `call = uuid4().hex[:12]` and the
  ledger key is `JEV/<snapshot>/<index>/c<call>/a<attempt>`. Each invocation therefore has a fresh
  key, and no stored response is ever looked up.
- `src/buildarticle/longitudinal/adapters/llm_v2.py:806` and `:819-822`: `uuid.uuid4().hex[:12]`
  in the request key, so repeated identical requests are never recognised.
- `src/buildarticle/longitudinal/adapters/llm_v2.py:816-818` and `:873-876`: the retry loop sends
  the same body again (up to `max_attempts`, default 3 at `llm_v2.py:207`), and each retry is
  reserved and billed as a new call.

FSE response: the content-keyed cache (`src/buildarticle/fse/adapters/cache.py`) returns a stored
response without calling the transport, and never re-sends an open or failed attempt.

## F3. Posted bytes differ from the bytes that were hashed and stored

Status: CONFIRMED.

- `src/buildarticle/longitudinal/adapters/llm_v2.py:550`: `request_sha256=fingerprint(payload)`
  (canonical JSON, sorted keys, compact separators, `contracts.py:36-40`).
- `src/buildarticle/longitudinal/adapters/llm_v2.py:797-798`: the stored request file is written
  with `canonical_json(prepared.payload)`.
- `src/buildarticle/longitudinal/adapters/qwen_adapter.py:479`: the HTTP transport posts
  `json.dumps(payload, ensure_ascii=False)`, which uses default separators and insertion order.
  The posted bytes are therefore not the canonical bytes whose hash is stored.

FSE response: the builders return one canonical byte string. Its SHA-256 is the stored hash and the
key input, and the same bytes are posted (`src/buildarticle/fse/adapters/requests.py`).

## F4. Weak authorization gate for paid calls

Status: CONFIRMED.

- `src/buildarticle/longitudinal/adapters/jev_adapter.py:822-828`: the Jev `predict` refuses only
  when `authorization_ref` is blank. Any non-empty string passes.
- `src/buildarticle/longitudinal/adapters/jev_adapter.py:470-473`: `HttpJevTransport.send` checks
  only that `JEV_API_KEY` is present and well formed. A direct `send` bypasses the `predict` gate.
- `src/buildarticle/longitudinal/adapters/qwen_adapter.py:454` and `:466-471`: the OpenRouter
  transport has a boolean `live_calls_authorized` that defaults to `False`, and `ready()` checks
  only that boolean and the key. Nothing binds the approval to a route or a ceiling.

FSE response: the runner calls an injected `authorize(route, key)` (the strict record that agent
B2 defines) before any reservation, and it has no path to the transport that bypasses it.

## F5. Route and model not verified on the response

Status: CONFIRMED WITH NOTE.

- `src/buildarticle/longitudinal/adapters/llm_v2.py:949-951`: the provider check runs only when
  `provider` is a string (`isinstance(provider, str)`), and `provider != expected` is the mismatch
  test.
- `src/buildarticle/longitudinal/adapters/llm_v2.py:965-966`: a missing provider is only recorded as
  the warning `PROVIDER_NOT_REPORTED`. The response is accepted.
- The response `model` field is never read. In `llm_v2.py` the only occurrence of `"model"` is the
  request body key at line 521.

Note: the Jev path does compare the reply model (`jev_adapter.py:806-814`, `_check_model`), so the
gap is specific to the OpenRouter route.

FSE response: the DeepSeek validator requires `model` and `provider` in the reply, compares both
with the configured values, and rejects and records any mismatch or absence.

## F6. P default attribution is the LP1 mapping

Status: CONFIRMED.

- `src/buildarticle/longitudinal/adapters/p_adapter.py:209-210`: `exposures_from_history` defaults
  to `attribution_version="lp1"`.
- `src/buildarticle/longitudinal/adapters/p_adapter.py:373`: the `PAdapter` constructor defaults to
  `attribution_version="lp1"`.
- `scripts/lp2_freeze.py:148`: LP2 pinned `PAdapter(attribution_version="target-only-v2")`, and
  `data/manifests/lp2_freeze_v2.json:360` records the same value.

FSE response: `src/buildarticle/fse/adapters/p_pin.py` builds the adapter with the explicit value
`target-only-v2`, and no argument can change it. A guard rejects any other value.

## F7. Defaults that select the wrong competitor

Status: CONFIRMED.

- `src/buildarticle/longitudinal/adapters/llm_v2.py:171-180`: `LlmAdapterConfig` defaults to the
  LP1 Qwen control: `variant_id="lp1-qwen-control"` (line 175), `model_id="qwen/qwen3.5-9b"`
  (line 176), `expected_provider_name="DeepInfra"` (line 178), `provider_order=("deepinfra/bf16",)`
  (line 180). A DeepSeek configuration that omits one field silently inherits Qwen.
- `src/buildarticle/longitudinal/adapters/jev_adapter.py:159`: `JevConfig` defaults to compact
  history (`calendar_serialization_v2=False`), not the calendar serialization the FSE requires.

FSE response: every route field is required in the FSE configuration dataclasses, with no
defaults. The DeepSeek fields are loaded from `configs/fse/providers_v1.json`, and a missing field
raises.

## Notes on shared public fields

- `src/buildarticle/longitudinal/contracts.py:281-284` (the `serialize_history` docstring) states
  that the public history carries only relative day, time of day, target subject, co-tags,
  outcome and simulated duration, with no exercise text, responses or P features. The FSE payload
  follows the same rule and adds no field outside that list.
