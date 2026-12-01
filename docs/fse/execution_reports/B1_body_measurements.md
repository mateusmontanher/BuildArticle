# B1 body-size measurements (input to D-17; no API call)

Task: FSE0-B1, coordinator request of 2026-11-30 (public limits). Scope: the byte size of every
request body built by `src/buildarticle/fse/adapters/requests.py`, the context estimate that each
public limit applies to, and the horizons at which each limit binds. Nothing was sent. No network
call and no model call were made, and no paid call was made.

## Inputs and assumptions

- Glossary: the first 21 subjects of the frozen shared taxonomy `c064-shared-es-en-v2.1`, with the
  real glossary text from `jev_adapter.subject_glossary`.
- Histories: the B1 fixture structure. Each completed lesson has 8 outcomes, half of them with one
  secondary tag. Durations have two decimals. Two calendars: daily (d_k = k) and irregular (gaps
  1,2,1,1,3,1,2,4,1,1, cycled). Real trajectories will differ, so the numbers must be re-measured at
  FSE1 with the generated trajectories.
- Public limits (`configs/fse/providers_v1.json`, `public_facts`, status recorded by the coordinator on
  2026-11-30): Jev 64,000 tokens per request (state plus all questions) and 32,000 per question
  (state plus one question). The request byte limit is not published. DeepSeek 1,048,576 tokens,
  prompt plus completion combined.
- Token estimates are bytes times a ratio, rounded up with exact rational arithmetic. Three ratios
  are shown. 0.4 is the pre-flight rule enforced by the builders (the frozen Jev pre-flight,
  `jev_adapter.py:172-173`). 0.25 is the frozen observed value (`jev_adapter.py:87-88`). The G6.6
  observations cited there give about 0.26. 1.0 is the byte-level upper bound (every token is at
  least one byte, as in the frozen reserve, `jev_adapter.py:169-170`). It is not a realistic
  estimate. No tokenizer was measured, because that needs a call.
- The per-question check uses `largest_window_bytes`, the state plus the largest single question.
  This is the frozen meaning of the 32k limit (`jev_adapter.py:85-86`).

## Jev bodies (bytes; estimates at ratio 0.4)

| Lessons | Calendar | Body | State | Largest window | Est. question tokens | Est. request tokens | Builder |
|---|---|---|---|---|---|---|---|
| 50 | daily | 76,703 | 50,623 | 51,988 | 20,796 | 30,682 | accepted |
| 100 | daily | 120,563 | 94,483 | 95,848 | 38,340 | 48,226 | refused, JEV_QUESTION_WINDOW |
| 150 | daily | 164,806 | 138,726 | 140,091 | 56,037 | 65,923 | refused, JEV_QUESTION_WINDOW |
| 200 | daily | 209,155 | 183,075 | 184,440 | 73,776 | 83,662 | refused, JEV_QUESTION_WINDOW |
| 50 | irregular | 76,738 | 50,658 | 52,023 | 20,810 | 30,696 | accepted |
| 100 | irregular | 120,896 | 94,816 | 96,181 | 38,473 | 48,359 | refused, JEV_QUESTION_WINDOW |
| 150 | irregular | 165,266 | 139,186 | 140,551 | 56,221 | 66,107 | refused, JEV_QUESTION_WINDOW |
| 200 | irregular | 209,615 | 183,535 | 184,900 | 73,960 | 83,846 | refused, JEV_QUESTION_WINDOW |

Growth: about 883 bytes of state per completed lesson, plus about 6.5 KB of fixed content (legend,
glossary, subject codes). The fixed content is almost the same for both calendars.

## Thresholds (largest number of completed lessons that stays within the limit)

| Ratio | Per question (32,000) daily / irregular | Per request (64,000) daily / irregular |
|---|---|---|
| 1.0 (byte bound) | 27 / 27 | 35 / 35 |
| 0.4 (pre-flight rule, enforced) | 81 / 81 | 144 / 144 |
| 0.25 (frozen observed) | 136 / 135 | 200 / 200 |

The per-question limit binds first for every ratio considered. Under 0.25 the full 200-lesson
history still needs 46,110 estimated tokens for one question, against 32,000. The full 200-lesson
history exceeds the per-question limit for any ratio above 32,000 / 184,440 = 0.1735 tokens per byte.

## DeepSeek bodies (bytes; estimates at ratio 0.4; limit 1,048,576 prompt plus completion)

| Lessons | Daily body | Daily prompt | Est. prompt tokens | Irregular body | Irregular prompt | Est. prompt tokens |
|---|---|---|---|---|---|---|
| 50 | 60,199 | 52,896 | 21,159 | 60,234 | 52,931 | 21,173 |
| 100 | 109,539 | 96,756 | 38,703 | 109,872 | 97,089 | 38,836 |
| 150 | 159,266 | 140,999 | 56,400 | 159,726 | 141,459 | 56,584 |
| 200 | 209,091 | 185,348 | 74,140 | 209,551 | 185,808 | 74,324 |

Every DeepSeek body was accepted. Estimated prompt plus 4,096 completion tokens stays far below the
limit, so no window is needed for DeepSeek.

## Records

- Per-body record: `D:\BuildArticle_FSE\b1\body_measurements.json` (49,751 bytes; SHA-256
  `4179277813f5e87a9239f75939ee70db233becff559306b54d797e20d21fb533`). It holds one record per route,
  calendar and horizon (every 10 lessons plus 50, 100, 150, 200), and the threshold table.
- At run time every request carries `body_bytes` and `measure`, and every stored call record keeps
  `body_bytes` and `measure` (`src/buildarticle/fse/adapters/cache.py`).
- The measurement script was a scratch file outside the repository. It can be recreated from
  `measure_jev_body` and `measure_deepseek_body`.

## What this means for D-17 (not chosen here)

1. The builders refuse a Jev body whose estimate exceeds a limit (`ContextBudgetExceeded`). They
   never truncate. With the enforced 0.4 rule, Jev accepts up to 81 completed lessons on the
   per-question limit, and up to 144 on the per-request limit.
2. PER_SUBJECT batching does not help. The state repeats in every question, so the per-question
   state is the same.
3. A causal window, or a more compact state, is needed for Jev at 150 and 200 lessons under every
   ratio considered, and at 100 lessons under the 0.4 rule. The window policy is the researcher's
   decision (D-17), with these numbers as input.
4. The long-context header (262k tokens, price and terms not verified) is not used. No B1 request sets
   it, and a test checks this.
5. Sensitivity: the state grows linearly with the number of lessons. A ±10% change in the real state
   size moves every threshold by about ±10%. Re-measure with the generated trajectories at FSE1.
