# ADR-0013: Annotator adapters, the interim rule-based annotator, Gate B and provisional status

Status: Accepted (M1); Gate B outcome recorded below: NOT MET, annotations stay provisional. The
deviation from the spec's labelling mechanism still awaits the lead's decision.

## Context

Spec 2 and 11.2 name *local orchestration* as the primary labelling mechanism and *Jev* as the
fallback. Neither is defined in the spec (docs/spec-conflicts.md SC-12), and no orchestration
infrastructure exists in this environment. The spec also requires: a stable offline subject that
is independent of the outcome and the future, persisted confidence/provenance/versions, a pilot
audit of 100 exercises per track with at least 20% independent review and proposed gates
(micro-F1 >= 0.90, exact >= 0.80), and no claim of validity before that. There is no human
reviewer in this project; reviewers are separate AI agents.

## Decision

1. **Adapter contract.** `Annotator` (protocol): item content in; tags with support scores,
   short evidence, taxonomy version, annotator id and version, and a status out. Orchestration and
   fallback can be plugged in later behind it without touching the table, sampling, metrics or
   `Question` code.
2. **No invented mechanisms.** `LocalOrchestrationAdapter` and `JevFallbackAdapter` are
   clearly labelled stubs: `availability()` is `False` with the reason, `annotate` raises
   `NotImplementedError`, `AdapterChain` records every skipped adapter. Nothing about Jev is
   guessed.
3. **Interim annotator.** `RuleBasedAnnotator` (`rule-based-ud` 1.0.0) is a deterministic
   harness over UD rules. It is not the spec's orchestration; its output is provisional.
4. **Outcome independence by construction.** The annotator receives `ItemContent` only (no
   outcome, user, time, partition or count field); the annotation stage reads a content-only item
   table; `offline_training_subject` is a pure function of the tags (highest score, ties by the
   frozen rank). Tests prove that outcome-like and activity fields cannot change an annotation.
5. **Statuses.** `tagged`, `low_confidence` (top score below 0.70), `unclassifiable` (no tag, no
   offline subject, `low_confidence` true, reported with its fraction and who it affects). An
   unclassifiable item cannot become an M0 `Question` or offline event.
6. **Annotation table contract** with Agent P:
   `{item_key, track, taxonomy_version, annotator_id, status, tags, offline_training_subject,
   low_confidence, evidence}` sorted by `item_key`, byte-deterministic, with a manifest saying
   `PROVISIONAL until Gate B is met`.
7. **Gate B** is an AI-assisted independent review, never human ground truth: a deterministic
   stratified sample (config seed plus a documented salt; format by length band; over-sampling of
   flagged, contested and dense items with stratum weights), blind packets with no classifier
   output or outcome, reviewer A on all 300 and reviewer B on a documented 120-item subset,
   metrics with bootstrap CIs, non-estimable rare subjects, and a verdict `met` / `not met` /
   `incomplete` produced only from reviewer files that exist and validate.
8. **STAPLE.** The en_pt bank is prepared and audited, untagged, with weights preserved and
   `validation_status` `unreviewed`; surface-rule tags exist only in the compatibility report
   (provisional, precision unknown). No word bank and no task transformation.

## Gate B outcome (2026-11-21)

The lead ran `taxonomy-gateb` on `review-A.jsonl` (300 of 300 items) and `review-B.jsonl` (120 of
120). **Verdict: NOT MET.** Classifier vs reviewer A: micro-F1 0.870 [0.849, 0.889], exact match
0.427 (gates 0.90 and 0.80); vs B (120 items) 0.863 and 0.425; population-weighted vs A 0.916 and
0.579; A vs B 0.979 and 0.875; 13 of 33 subjects non-estimable; the classifier was unclassifiable
on 43 pilot items of which reviewer A tagged 34. The reviews are AI-assisted, not human ground
truth, and the reviewers' transcripts are unavailable, so blindness could not be machine-audited
(it rests on the packet design and the instructions). Consequences decided here:

- The annotations (`annotations.jsonl.gz`, manifest status `PROVISIONAL (Gate B NOT MET ...)`)
  stay **provisional and unvalidated**. `offline_training_subject` is not validated for P;
  non-estimable subjects must not be used individually; M2 to M4 may use the tags only in
  aggregate and exploratory work, and must say so.
- **No rule, annotator, taxonomy, sample, packet or verdict logic was changed after the audit.**
  Tuning on the audit set would contaminate it. A descriptive error analysis
  (`data/reports/taxonomy-gate-b-analysis.md`, `taxonomy-gateb-analysis`) was added; it changes
  nothing and computes no verdict.
- A v1.1 is the recommended follow-up, and only as a legitimate re-audit: rules and taxonomy frozen
  before a **new** sample is drawn, the new sample excluding every pilot v1 sentence, fresh
  reviewers run in isolation with retained transcripts, the same gates and verdict logic. Pilot v1
  then serves as a development set only.

## Consequences

- The full annotation is usable by M1 consumers but is provisional (Gate B NOT MET); reports and
  manifests say so.
- A real orchestrator needs only a new `Annotator`; the audit machinery is unchanged.
- The AI reviewers read the same noisy UD and may share errors with the classifier; agreement
  does not prove linguistic correctness. They must be run in isolation (packet and instructions
  only) because the repository contains the classifier output.
- Pending lead decisions: accept the interim annotator, the handling of unclassifiable items, and
  whether to build and re-audit a v1.1.

## Spec refs

Spec 2 (orchestration and Jev named, audited sampling, version and provenance), 11.2 (offline
subject rule, pilot audit, gates as proposals), 12.2 (offline subject in the SLAM history),
14.3 (STAPLE prompts are not the word-bank task; QA for transformed items).
