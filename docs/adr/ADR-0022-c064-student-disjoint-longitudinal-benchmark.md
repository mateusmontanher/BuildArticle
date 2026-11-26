# ADR-0022: C0.6.4 student-disjoint longitudinal benchmark; provider partitions as provenance metadata (amends the G1 section 9.3 reading, clarifies ADR-0014)

Status: **Accepted (G5.2-R, researcher Gate 1, 2026-11-26)**. Policy B approved, subject to
independent verification of the invariants below (G5.2-R QA). Verbatim decision record:
`data/processed/m1_1_c064_g52r/phase1/researcher_gate1_answer.txt` (sha256
`d2624463b147a52b223b2492e8e3b3735fad95fadfa905595fddaaaa05b3e287`). Draft written for Policy C by
G5.2-R phase 1 (`data/processed/m1_1_c064_g52r/phase1/sanitized/ADR-0022-DRAFT.md`); this record
adapts it to the policy the researcher chose. It does not replace ADR-0014: it clarifies ADR-0014
decision 1 for the C0.6.4 SLAM `en_es` (es->en) selection and amends the interpretation of one
sentence of the G1 contract (Notion section 9.3). The research spec stays canonical
(`docs/adr/README.md`); spec sections 6 and 11.2 already fix a student-level split and call the
official split temporal and not equivalent. This ADR follows them.

## Context

* **Provider partitions.** The SLAM 2018 `train`/`dev`/`test` files are chronological slices of the
  SAME learners (`docs/data-sources.md` section 3.4, ADR-0011, `docs/spec-conflicts.md` SC-15).
  G5.2-R phase 1 re-verified this on the 1,815 project-train students, using eligible-event
  metadata only: 0 `days` decreases along the provider order; 0 overlaps at any boundary; 48
  train->dev and 45 dev->test students tie on the boundary day; every training student has
  provider-train events; 1,805 students have eligible events in all three partitions, 9 have no
  eligible dev event and 1 has no eligible test event. The provider dataset gives no instruction to
  hold these partitions out: its licence is CC BY-NC 4.0 with no condition on partitions, its README
  uses `test` "interchangeably for the dev and test sets because both are test sets" of the shared
  task, and the test keys have been public since release 3.0.
* **Project split.** `split-v1` (ADR-0014) is student-disjoint 70/20/10 with seed `20261119`
  (`en_es`: 1,815 / 519 / 259 students). Decision 1 says: "All official partitions of a student
  follow the student; the official partition stays event metadata." The G1 materialisation followed
  it: project-train students have 535,638 events, of which 420,950 come from provider train, 58,134
  from dev and 56,554 from test. G1 decoded `Y_error` for project-train students from the provider
  train file and from the dev/test `.key` files; it never decoded outcomes of project
  validation/test students.
* **The G1 contract (Notion section 9.3)** contains: "Não reclassificar como treino alunos de
  partições reservadas do provedor. Se conflito entre partições ou labels de treino indisponíveis,
  reportar bloqueio em vez de mover alunos ou preencher;". G5 (section 20.1) read this at the event
  level, treating provider dev/test events as reserved; on that reading it found a divergence from
  ADR-0014 and BLOCKED supervised training. G5.2-R phase 1 diagnosed a contradiction of
  INTERPRETATION, not of text or implementation (`partition_contract_reconciliation.json`).
* **The researcher had already decided in section 11.1 (G2)** that split-v1 is the effective
  protocol, that the 114,688 tail events are kept and that no comparability with the SLAM shared
  task is claimed. That decision lived outside the immutable G1 artefacts and neither ADR-0014 nor
  section 9.3 was amended, so the question stayed formally open until Gate 1.
* **Exposure lineage** (`phase1/sanitized/exposure_pathways.json`): M1 decoded `y_exercise` for
  every student and provider partition and stored it row-level (`data/interim/slam/exercises`,
  `data/processed/slam/events`); M1 and Gate A published descriptive aggregate outcome rates by
  provider partition and by project split; the only model fits in the repository are the C0.5 smoke
  tests (in-sample, project-train x provider-train windows of 10 students, weights discarded). No
  model was trained, tuned or evaluated on project validation/test outcomes.

## Decision

Researcher Gate 1 approved **Policy B: project-defined student-disjoint longitudinal benchmark**.
The primary experimental objective of the project is longitudinal personalisation and
generalisation to previously unseen students, not the reproduction of the SLAM shared-task
benchmark. Implemented as protocol `c064-partition-protocol-v1`
(`src/buildarticle/data/c064/g52r/partition.py`; manifest
`data/manifests/c064_g52r_partition_protocol_v1.json`, status `APPROVED_POLICY_B`).

1. **Primary and only protocol = `split-v1`**, frozen and unchanged (same seed, fractions and
   assignment; no resplit; no student moved).
   * Complete student trajectories are preserved across the provider `train`, `dev` and `test`
     segments: every eligible event of a project-train student is a training event, whatever its
     provider file.
   * Validation and test are the complete prequential trajectories of the 519 and 259 held-out
     students, including cold start.
   * P, the conditional Transformer KT arm and the comparative LLM use identical students, events,
     snapshots and targets.
2. **Interpretation of "partições reservadas do provedor".** In C0.6.4 a provider-reserved
   partition is a provider file, not a set of students. No SLAM `en_es` student is
   provider-reserved, because every student appears in the provider train file. The section 9.3
   prohibition therefore applies to students: no project validation/test student may become a
   training student, and no student may move between splits. It does not apply to the provider
   dev/test events of project-train students. The amendment text is below.
3. **Provider partition = provenance metadata.** `original_split` stays on every event. It is never
   used for assignment, nor to select models or thresholds. It may be reported descriptively.
   Unlike the agent-recommended Policy C, there is **no mandatory provider-stratified reporting** and
   **no provider-train-only sensitivity run** (the phase 1 package recommended C; the researcher
   chose B).
4. **Strict student-level isolation** (binding on every later stage): global model training,
   preprocessing and normalisation statistics, vocabularies and any fitted transform use project-train
   students only; hyperparameter and model selection use project-validation students only; final
   evaluation uses project-test students only, in an authorised evaluation phase. No statistic
   computed on validation/test students feeds back into training, preprocessing or selection.
   Persons (`group_key`) are isolated as students are.
5. **Strict temporal causality in individual longitudinal replay.** Within a student, replay order
   = `original_event_order` (ascending); `days` is non-decreasing along it (verified on all
   training students); equal-day ties are flagged (`days_tie_with_previous`), never re-ordered; the
   provider order train -> dev -> test is respected. A prediction for an event may use only events
   of the same student that precede it in replay order.
6. **Outcome-access audit.** Previous outcome access is audited in
   `data/processed/m1_1_c064_g52r/phase1/sanitized/outcome_access_audit.json` (G5.2-R, produced in
   parallel with this record), which distinguishes mere decoding/storage of outcomes from their use
   in training, feature construction, eligibility decisions or model selection.
7. **No leakage-free claim.** Previous outcome decoding (M1 for all students and partitions, G1 for
   project-train students) is not interpreted as evidence that the new protocol is necessarily
   leakage-free. Allowed claim: a custom SLAM-derived (SLAM 2018 `en_es`, es->en) student-disjoint
   longitudinal benchmark, NOT a reproduction of, and not comparable with, the SLAM 2018 shared
   task. No claim says that provider dev/test outcomes were "never decoded" by the project. The claim
   that remains valid: no model was trained, tuned or selected on outcomes of project
   validation/test students.
8. **Held-out protection** is unchanged: G1 `heldout_outcome_policy`; selection by metadata before
   label access; no outcome of project validation/test students is decoded before an authorised
   evaluation phase. No additional outcome processing is authorised beyond the current G5.2-R
   scope.
9. **M1 outcome guard** (approved at Gate 1). `buildarticle.data.c064.outcome_guard.guard_c064_path`
   refuses any path inside `data/interim/slam/exercises` or `data/processed/slam/events` (separators
   normalised, case-insensitive, resolved against the repository root, segment-bounded so that
   `data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz` stays readable) plus the G5
   forbidden markers. It is wired into `buildarticle.data.c064.g5.access.guard_path`, which covers
   G5, G5.1-R, G5.1-R.1 and G5.2-R. A test scans `src/buildarticle/data/c064/` for path literals of
   those trees. No C0.6.4 stage was found reading them: G0/G1 read the raw SLAM files and only hash
   the M1 manifests (`data/interim/slam/manifest.json`, `data/processed/slam/assembly-manifest.json`),
   which stay readable.
10. **Population B stays DEFERRED.**
11. **G5 status.** The G5 partition BLOCKED flag is resolved by this decision. G5/G5.1-R analyses
    computed on all 535,638 training events stay valid with respect to the partition. Subject
    eligibility remains subject to the other G5 blockers and is not frozen before Researcher Gate 2.

## Amendment of G1 section 9.3

The original sentence stays visible, marked as superseded in interpretation on 2026-11-26, so the
history is kept (`docs/m1_1_c064_g1_implementation.md`, section "Emenda G5.2-R (ADR-0022)").
Added text (Policy B; the Policy C sentence on strata and the sensitivity run is removed):

> **Emenda G5.2-R (ADR-0022, 2026-11-26):** "Partições reservadas do provedor" refere-se a
> estudantes cuja única presença está em arquivos reservados do provedor; no SLAM 2018 `en_es` não
> há tais estudantes (todos aparecem no arquivo `train` do provedor). A proibição aplica-se a
> estudantes: nenhum estudante de validação/teste do projeto pode ser reclassificado como treino e
> nenhum estudante muda de split. Os eventos dos arquivos `dev`/`test` do provedor de estudantes do
> treino do projeto são eventos de treino do `split-v1` (ADR-0014, decisão 1) e mantêm
> `original_split` como metadado de proveniência. Não se alega comparabilidade com o benchmark da
> competição SLAM 2018. Outcomes de validação/teste do projeto continuam inacessíveis fora de fase
> de avaliação autorizada.

English gloss: the clause protects held-out students, not provider files. The provider dev/test
events of project-train students are training events and keep their provider label as provenance.
No shared-task comparability is claimed.

ADR-0014 gets one cross-reference paragraph under a new "Amendments" heading.

## Alternatives considered

Numbers from `phase1/sanitized/partition_decision_package.md` (OBS = observed row-level on training
students; AGG = G1 manifest aggregate; PROJ = projected).

* **A1: strict provider preservation with student-disjoint temporal evaluation.** Training =
  project-train x provider-train (420,950 events, 78.6%); targets = validation x dev (15,880 AGG) and
  test x test (7,887 AGG), i.e. 23,767 of the 221,725 B targets (10.7%) and no cold-start target
  (provider-test events of training students have a median of 289 prior events). It removes
  curriculum-late subject exposure non-uniformly (`tense_aspect.future_reference` loses 77% of its
  events, `tense_aspect.past_simple` 55%, against 21.4% overall) and gains no blindness, because
  the tails were already decoded in M1 and G1. Rejected.
* **A2: within-student temporal hold-out on project-train students** (dev 58,134, test 56,554
  OBS). Not student-disjoint and its targets were already decoded. Rejected as a test protocol.
* **A3: pure provider benchmark over all students** (595,100 / 81,823 / 80,440 PROJ). The
  provider-train events of project validation/test students would become training data (breaks
  split-v1 isolation, needs a resplit), it needs annotation of up to 300 prompts exclusive to
  held-out students (population B, DEFERRED), and it is still not the shared-task protocol
  (eligible formats only, exercise-level `Y_error`). Rejected.
* **C: B + provider strata + provider-train-only sensitivity run** (agent recommendation). Same
  primary protocol as B, plus stratified reporting of every validation/test metric by provider
  partition and one pre-registered training-sensitivity run per active arm on the 420,950
  provider-train events. Not adopted by the researcher: provider labels stay provenance metadata,
  with descriptive reporting allowed but not mandatory.
* **Re-split (split-v2) aligned to provider partitions.** Impossible: the partitions are not
  student sets. Also forbidden by G1 section 9.1 and ADR-0014 decision 4.

## Consequences

* No data, split, manifest or annotation changes. The G1 manifest (semantic fingerprint
  `5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3`, file sha256 `8a605782…`),
  `split-v1.csv` (`6f86705c…91db`) and `split-v1.json` (`429e318e…0388`) are byte-identical. The
  protocol is additive: a write-once manifest, a restricted event-level table for training students
  (`phase2/restricted/training_event_partition_v1.csv.gz`), a migration diff (0 students moved, 0
  events moved, 0 provider labels changed; 535,638 = 420,950 + 58,134 + 56,554; 757,363 total) and
  an invariant report (`phase2/sanitized/`).
* Rollback needs no data restore: mark the v1 manifest SUPERSEDED (sibling supersession record or a
  new protocol version; the write-once v1 file stays as history). `rollback-check` recomputes the
  effective assignment from split-v1 alone and finds 0 differences.
* No extra training run and no mandatory stratified table. Claims are restricted as in decision 7.
  The report must disclose the M1 descriptive outcome aggregates on held-out project students
  (rates per split, `docs/splits.md` section 8).
* Before G6/G7, the remaining authorisations are: outcome access for an evaluation phase,
  population B (still DEFERRED), the other G5 blockers and Researcher Gate 2 (subject eligibility).

## Amendments

* **2026-11-26, G5.2-R residual outcome-access remediation (researcher-authorised, bounded).**
  Decision 9's guard was extended from the two M1 trees to a deny-by-default registry of 20
  outcome-bearing sources (56 files: raw SLAM files, `.key` files, C0 identity SQLite stores, M1
  stats/metrics, C0.5.x cohorts and exports, the C0.5.2/C0.5.3 review bundles and the C0.6.3 presence
  bundle), plus metadata-only helpers (SQLite authorizer denying outcome columns, ZIP header
  projection) and an opt-in runtime audit hook (`outcome_guard.outcome_audit()`). These are
  application-level guards only; no filesystem-level enforcement was applied (see
  `data/processed/m1_1_c064_g52r/residual/sanitized/residual_access_report.md`).
* **2026-11-26, Researcher Gate 2 (C0.6.3 adjudication).** The C0.6.3 presence bundle stored exercise
  outcomes of 1 en_es project-validation student (6 of 147,804 validation events), never used in
  any decision. The researcher decided to disclose it and keep the student in validation; split-v1
  and this protocol are unchanged.

## Spec refs

Spec sections 6 and 11.2; Notion C0.6.4 sections 9.1, 9.3, 9.4, 11.1, 15.2, 20.1 and 20C.2;
ADR-0011; ADR-0014; `docs/splits.md` sections 1, 5 and 7; `docs/spec-conflicts.md` SC-15 and SC-17;
`datasets/README.md`, `datasets/CHANGELOG.md` and `datasets/LICENSE.md`; G5.2-R phase 1 outputs
under `data/processed/m1_1_c064_g52r/phase1/sanitized/`; G5.2-R phase 2 outputs under
`data/processed/m1_1_c064_g52r/phase2/`.
