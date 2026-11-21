# Spec conflicts, superseded passages and open items

Audit of the canonical spec (Notion page `4135ccb5-0fb8-81bc-bef7-c3686567059e`, last edited
2026-11-20T21:50:18Z) and the roadmap (`41e5ccb5-0fb8-817e-9eb1-e3ce631d4a0b`, last edited
2026-11-20T21:50:08Z), retrieved 2026-11-20.

**The spec was NOT modified.** This file records where passages disagree or are superseded and
which rule M0 followed. The spec stays canonical; the roadmap itself says to consult the
canonical text, record the decision, and only then update the roadmap.

Each entry was checked against the text. Where something looked like a conflict but is not, it
is listed in section 4 so nobody re-investigates it.

## Precedence rule used

1. The newest explicit decision wins.
2. §12.4-12.7 (P plus Transformer fusion, personal adapter) are historical and not selected
   (§12.1, §12.8, §7 "Escopo comparativo atualizado"). §12.8 (Transformer-only KT V1) and §13
   (Qwen3-4B V1) are the architecture decisions. §13 states it prevails over earlier generic LLM
   proposals.
3. §14 and the roadmap supersede older demo text. §8 states the 8 demo slots (5 review plus 3
   introduction) replace the total of 5 only in the demo platform. `M_review=5` stays for P, Q and
   the scientific protocol (§14.2, §14.7 "Precedencia").
4. S and N metrics are dropped (§6, §10). K-Means and HistGradientBoosting are optional
   ablations.

## 1. Conflicts and superseded passages

### SC-01 Fusion (§12.4-12.7) against the selected architecture

- **Where:** §12.4 (heading says historical and not selected), §12.5 arms D and E, §12.6
  hand-off, §12.7 (autonomous hybrid, open); against §12.1, §12.8 callout, §7 "Escopo comparativo
  atualizado", roadmap M4 and "Backlog protegido".
- **What:** §12.4 defines logit fusion `(1-gamma) l_P + gamma l_T` with an adapter `delta_u`.
  §12.1 and §12.8 say the researcher never intended P inside the Transformer arm and prefer
  Transformer-only KT with no P, no five features, no K-Means. §7 lists three independent arms.
- **Rule that wins:** §12.1, §12.8, §7, roadmap M4. No fusion, adapter, or P input anywhere in
  code or contracts.
- **Sub-inconsistencies inside the spec:**
  - §12.1 says the fusion with adapter is in "12.3-12.5", but the Transformer minimal
    architecture is §12.3 and is reused verbatim by §12.8.2 (same L=64, d_model=64, 2 layers, 4
    heads, dropout 0.1). Only §12.4 is headed historical.
  - §7 calls "12.1-12.7" historical, but roadmap M4 lists §12.2 and §12.3 among its sources. The
    roadmap is consistent with §12.8, so §12.2 (event fields) and §12.3 (encoder defaults) are
    used; the fusion formulas and the autonomous-hybrid questions (§12.7) are not.
  - §12 is titled as a hybrid architecture proposal, while §12.8 is a "proposta preferencial" and
    §7, §8 and the roadmap treat Transformer-only KT V1 as the arm. M0 treats it as the V1
    Transformer arm, with its provenance recorded as AI-assisted proposal (§12.8 callout and
    §12.8.4 last bullet), not as a researched finding.

### SC-02 Five slots against eight slots

- **Where:** §4 step 3, §4.1 ("M=5"), §4.2 ("ate M=5 exemplos"), §6, §11.1 control row ("licao
  demonstrativa de cinco questoes"); against §8, §14.2, §14.6, §14.7.
- **What:** the classical sections use five questions per lesson. The demo uses five review plus
  three introduction slots, eight in total.
- **Rule that wins:** §8 and §14.7: 8 slots apply only to the demo platform. `M_review=5`
  (Q-allocated) and `M_intro=3` are separate config fields; lesson size is data. Offline
  training and evaluation are not redefined retroactively.

### SC-03 SGD minibatch size: up to 5 against up to 8

- **Where:** §4 step 7 and §4.2 ("ate M=5 exemplos", "m tentativas validas") against §8 and §14.2
  ("m=8 tentativas respondidas, incluindo itens de introducao").
- **What:** the minibatch of the single end-of-lesson SGD step is defined as m valid attempts,
  numerically up to 5 in §4.2 and up to 8 in the demo.
- **Rule that wins:** §14.2 for the demo (up to 8, one step, never eight steps); §4.2 elsewhere.
  Config must not hard-code 5 or 8 as the minibatch. M0 only carries `M_review` and `M_intro`.
  SGD itself is M3.

### SC-04 Horizon sets: {1,3,10} against {1,3,5,10} against {3,5,10}

- **Where:** §6 Protocol A ("H_0=5; horizontes secundarios H={1,3,10}"); §11.1 ("Horizontes
  secundarios H in {1,3,5,10}"); §11.3 secondary metrics ("H in {3,5,10}"); roadmap M2 ("H=1
  principal; H0=5 e H=3/10").
- **What:** three different secondary sets. They overlap because H=1 is the primary check and
  H=5 is the control.
- **Rule that wins:** §11.1 is the dedicated parameter table and the latest numeric definition.
  Config: primary H=1, control H0=5, secondary {1,3,5,10}. The union of §6, §11.3 and the roadmap
  is a subset of this, so no value is lost. Treat the set as provisional (§11 callout).

### SC-05 Notation collisions (no value conflict, but a naming hazard)

- `H` is the evaluation horizon (§6, §11.1) and the hypotheses are also numbered H1-H5 (§1).
  H1 the hypothesis is not H=1 the horizon.
- `H0` is the fixed control horizon, H_0=5 (§6, §12.8.1), and also the initial shared history
  prefix "H0" in §14.4. Different objects.
- `H` (horizon) is not `M` (lesson size) (§4.1, §6). This is a deliberate decision, not a
  collision.
- "B" names four different things: K-Means "braco B" (§5), the superseded "cenario B" where
  clusters change the selection policy (§5, out of scope), "Protocolo B, H(P)" (§6), and
  "Modo B, Switch model" (§14.5).
- **Rule:** config and schema names are descriptive (`eval_horizon.control`, `lesson.m_review`),
  never `H0`, `H`, `M` or `B`.

### SC-06 Y_exercise: "candidate" against "initial target", and known bias

- **Where:** §2 ("alvo operacional candidato Y=max(labels dos tokens), cujo possivel vies em
  exercicios mais longos deve ser testado"); §8 ("rotulo inicial Y=max(erro por token)");
  §11.2 ("alvo inicial"); roadmap M1.
- **What:** `Y_exercise = max(token_error_labels)` is an unvalidated default. A longer exercise
  has more tokens that can be wrong, so it is likely to bias the label upward with length. §11.2
  says to test bands of 1-3, 4-7 and 8+ tokens and, if the bias matters, test an alternative only
  on validation and never rewrite the target after seeing the test set.
- **Rule that wins:** §11.2. Config stores the rule name and the bands in
  `needs_empirical_validation`, not in `locked` (ADR-0005; QA MAJ-1 corrected an earlier
  placement). What is locked is the label coding (1 error, 0 correct) and subject granularity.
  M0 does not compute Y_exercise (M1).
- **Related:** UI tokenisation is not the SLAM token-label tokenisation (§14.3). The contract must
  not assume they match.

### SC-07 `target_content` in the "mandatory log fields" against the offline rule

- **Where:** §14.4 mandatory log metadata lists `target_content` (and also `prediction_snapshot_id`,
  `score_when_selected`, `model_id`) for every event; against §2 and §8 (closed: do not fabricate
  a `target_content` for historical SLAM attempts), §11.2 (`offline_training_subject`) and §12.2
  (`target_content` in the runtime, `offline_training_subject` in SLAM).
- **What:** an offline SLAM record has no P-chosen `target_content`, no snapshot, no selection
  score and no selecting model. A literal reading of §14.4 would force fake values.
- **Rule that wins:** the closed decisions in §2 and §8 over the field list in §14.4 (which
  describes the playground log). The contract distinguishes the two origins explicitly (ADR-0003)
  and makes the runtime-only fields optional. No value is invented.

### SC-08 `slot_type = review | introduction` against the day-1 diagnostic

- **Where:** §14.2 ("Cada item tem slot_type = review | introduction") against §14.2 day 1 ("tratar
  as cinco posicoes do bloco de revisao como diagnostico curricular fixo... registrar a excecao")
  and §4 step 2, §8 closed list, §12.8.3 step 3 (universal diagnostic first lesson).
- **What:** the diagnostic is not a value of the `slot_type` literal set, but an exception to be
  "registered". The representation is unspecified.
- **Rule that wins:** no explicit rule. Decision recorded in ADR-0007 and
  `docs/assumptions.md` (A-01): `slot_type` stays `review | introduction` and the lesson carries
  `is_diagnostic`. Related open point: the spec does not say whether the single SGD
  step runs after the diagnostic lesson (§4 step 7 says "por licao concluida"; step 2 says only
  "criar historico inicial"). Left open, not decided in M0 (A-21).

### SC-09 History cutoff: "up to t" against "strictly before"

- **Where:** §6 ("eventos observados ate t", "reconstruir estado... a partir apenas do passado")
  against §10 item 4 ("historico estritamente anterior a predicao") and §11.2 ("somente com
  informacoes anteriores ao seu resultado").
- **What:** inclusive and strict wording both appear.
- **Rule that wins:** the stricter reading, which can never leak the target. The schema requires
  `history_cutoff` strictly earlier than `issued_at` (A-12). The M0 brief had worded this as
  "last observed event time strictly ≤ issued_at"; the implemented rule is the stricter one.

### SC-10 Two question-contract definitions

- **Where:** §2 ("Contrato do banco: ID, enunciado, traducoes aceitas, conjunto de tags,
  dificuldade estimada, revisao e proveniencia"; "Contrato da tentativa: exercise_id,
  target_content, resultado e predicao pre-resposta") against §14.3 (`exercise_id, source,
  source_language, target_language, exercise_type, prompt, tokens/correct_order or
  accepted_answers, distractors, all_tags, difficulty_estimate, curriculum_unlock, provenance,
  validation_status`).
- **What:** different field lists. §14.3 is later (2026-11-20) and a superset except for the
  word "revisao" (reviewed state), which maps naturally to `validation_status`.
- **Rule that wins:** §14.3. `curriculum_unlock` belongs to the curriculum manifest (M7) and is
  not a Question field in M0. No `primary_tag` field exists (§2, §11.2: no permanent primary
  content).

### SC-11 Who "chooses" `target_content`

- **Where:** §2 ("o target_content e escolhido pela politica P para cada tentativa"); §4 step 3-4
  (P scores, Q selects the subject); §14.2 (introduction slots chosen by the curriculum plan, not
  by Q); §14.2 day 1 (fixed diagnostic); §12.8.1, §13.4 (the same Q with another model's scores).
- **What:** "chosen by P" is shorthand. P produces scores, Q allocates review slots, the
  curriculum plan allocates introduction slots and day 1.
- **Rule that wins:** §4 step 4 and §14.2. The contract states only that exactly one subject
  is attributed per runtime attempt and that it belongs to `all_tags`. It does not record who
  selected it, except through the optional `source`-style fields in §14.4 (`model_id`,
  `selection_policy_version`, `slot_type`).

### SC-12 "Jev" fallback: undefined term, and a roadmap attribution

- **Where:** the term appears in the spec at §2, §8 (twice), §11.2 and §11.4; in the roadmap at
  M1 only. The roadmap's M0 section does **not** mention it. Neither document defines Jev or
  "orquestracao local".
- **What:** it is an opaque name of a fallback classifier. It must not be expanded, guessed, or
  hard-coded.
- **Rule:** the classifier names (`primary_pipeline`, `fallback_classifier`, and
  `classifier_name`/`classifier_version` in question provenance) are free strings. "Jev" appears
  only as a value in `configs/default.toml` (`needs_empirical_validation.tag_audit`), never as
  a literal type in code (A-32; QA MIN-6). Jev work is M1.

### SC-13 Superseded designs kept as history

| Passage | Status | Handling in M0 |
| --- | --- | --- |
| §6 S and N formulas | Retired, kept as record (§6, §10 items 1-2) | Not in schemas or config |
| §4.1 earlier selection design | Replaced by Q with repetition penalty (§4.1 "substitui desenho anterior"); Top-5 distinct kept as baseline | Not in M0 |
| §3 D-score, PCA, Reinforcement Learning | Removed from V1 (§3) | Not in M0 |
| §5 "cenario B" (clusters change the policy) | Out of scope, distinct from K-Means "braco B" | Not in M0 |
| §12.4-12.7 | See SC-01 | Not in M0 |
| §14.5 mode B (Switch) | Valid but yields a mixed-policy history, not an A/B | `model_id` per lesson kept in the contract; no mode logic |

## 2. Spec open items relevant to M0

These are unchecked or explicitly pending in the spec. M0 must not treat them as decided.

| Spec location | Open item | M0 stance |
| --- | --- | --- |
| §8 | Idempotency by lesson and version control; DLQ if asynchronous (system design requirement) | Not implemented (M7). Contract keeps ids needed for idempotency keys (§14.6) |
| §8, §11.4 | Implement and audit offline supervision; audit real SLAM coverage and taxonomy | M1 |
| §8, §10 item 7, §11.4 | Calibrate cold start, m, h, C, eta, lambda; run baselines and ablations; final test | Values stay provisional |
| §10 item 4 | Overlapping windows, repeated questions, censoring, sample composition still to test | Not an M0 deliverable |
| §11.4 | Leave-one-language-track-out test | M6 |
| §13.5 | Measure tokens, VRAM, latency; freeze the prompt; run the LLM on the same snapshots | M5, M6; LLM values are placeholders |
| §14.7 | Taxonomy and curriculum audit; tokenised items; event store, replay, branching; UI; benchmark independent of the UI | M7 and M6 |
| §1, §11 callout, §12 callout, §13 callout | No result, gain, originality or pedagogical effect has been demonstrated | No such claim in any M0 document |

## 3. Roadmap against spec (checked)

- Roadmap "Status inicial de TODOS os milestones: PLANEJADO / NAO VALIDADO" is the expected
  starting state, not a conflict with the spec's "Decisoes conceituais nao equivalem a
  experimentos executados" callout. The M0 row stays `PLANEJADO` until evidence exists.
- Roadmap M0 "M_review, M_intro" matches §14.2 and §8.
- Roadmap M2 lists adapters `prepare(history)`, `predict(snapshot, eligible_subjects)`,
  `observe(events)`, while §14.6 lists `predict(history_snapshot, eligible_subjects,
  model_state)`, `plan_lesson(...)` and `complete_lesson(...)`. These are different layers
  (harness against playground), not necessarily a conflict, but the interface names must be
  reconciled in M2 and M7. Not an M0 deliverable.
- Roadmap M8 states "SLAM approx. first 30 days"; the spec does not give that figure.
  Unverified here, M1 must measure it.

## 4. Looked like a conflict, is not

- Transformer defaults appear in §12.3 and §12.8.2. They agree; §12.8.2 adds feed-forward 128,
  AdamW and BCE.
- §4.1 says `beta=0` is not equivalent to Top-5; no conflict with §4 step 3.
- §6 versus §11.2 on the 70/20/10 split: §6 proposes, §11.2 fixes the seed; compatible.
- §11.2 `offline_training_subject` as "highest-confidence tag" does not contradict §2 "no
  permanent primary content": §11.2 says explicitly it is a preparation label, not a primary tag.
- `H(P)` examples in §11.1 are arithmetically correct (P=0.25 gives 5+round(1.25)=6; P=0.1 gives
  5+round(3.2)=8; P=0 gives 10). The rounding convention at exact .5 is unspecified, but
  `5(2P-1)^2` can never land on an exact half for rational P, so it only matters for
  floating-point noise (A-18).


## 5. Methodological conflicts and tensions found in M1 (real data)

Recorded, not resolved by editing the spec. The spec was NOT modified. Evidence: `data/reports/source-audit.md`, `data/reports/slam-processing.md`, `data/reports/slam-label-bias.md`.

### SC-14 Strict temporal cutoff against massive ties in SLAM `days`

- Where: §10 item 4 ("historico estritamente anterior a predicao"); `PredictionSnapshot.history_cutoff < issued_at` (A-12, M0). Real data: `days` has 3 decimals and about 70% of SLAM exercises share `days` with the previous exercise of the same student (all exercises of one session id share the same `days`).
- Tension: a strictly-earlier-in-time cutoff would hide a session's earlier exercises from its later ones, which is information loss, not leakage; source order is a valid causal order.
- M1 handling: no schema change to `PredictionSnapshot`. Events carry `sequence_index` (source order) and the chronology key uses it (ADR-0011). Preserved the raw `days`. No time offsets were invented.
- Open for M2 (snapshot construction): decide whether the cutoff is defined on `(timestamp, sequence_index)` and amend `PredictionSnapshot` through an ADR before any snapshot is built.

### SC-15 Official SLAM partitions against the project's student-disjoint split

- Where: §6 and §11.2 (split 70/20/10 by student; the spec already says the official split is temporal and not equivalent). Real data: official train/dev/test are temporal slices of the SAME students (en_es: 2,592 of 2,593 users appear in all three).
- Consequence: the official dev/test files are NOT held-out students. The project assembles each student from the available partitions, keeps the official partition as metadata, and the split is by student (ADR-0014). The official test partition is not a final test for students assigned to the project's train split.

### SC-16 `es_en` has no train file locally

- Where: §2 and §11.2 list en_es, es_en and fr_en; the researcher's folder has no `es_en.slam.20190204.train` (only an AppleDouble companion). The official source (Harvard Dataverse DOI 10.7910/DVN/8SWHNO) requires a guestbook response (a terms-of-use form) for download; the pipeline did not bypass it.
- Consequence: es_en histories start mid-course (first observed `days` median 9.4) and are flagged `history_complete = false` everywhere. alpha, E* and n-band statistics estimated on es_en would be biased. If the file is obtained later, a new split version (v2) and ADR are required; v1 is never silently re-drawn.

### SC-17 Training prior `pi_train` against label drift over a student's timeline

- Where: §11.2 (alpha prior from train data only). Real data: `Y_exercise` rate rises from the official train to dev to test slices (en_es 27.8%, 32.2%, 33.4%).
- Consequence: a prior fitted on early data underestimates later error rates. This is a calibration risk for M2/M3, to be analysed, not a reason to alter the split or the target.

### SC-18 SLAM has no item-level exercise id

- Where: §2 (question-bank contract: stable ID per exercise). Real data: a SLAM `token_id` prefix identifies one practice instance of a student, not the sentence.
- M1 handling: `item_key` (sha256 over track, format and annotated token sequence) identifies the item; `StudentEvent.exercise_id` carries the item id and `event_id` the attempt id (ADR-0011). Same words with different annotations are different items; the effect on counts is reported in `data/reports/slam-processing.md`.
