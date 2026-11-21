# ADR-0012: Taxonomy v1 derivation, subject selection and rank

Status: Accepted (M1); the taxonomy is a design hypothesis. Gate B was NOT MET (ADR-0013): it is
unvalidated and any change needs a v1.1 re-audited on a fresh sample.

## Context

Spec 2 and 11.2 require content tags with a stable taxonomy, a stable tie-break and an audited
quality, and spec 14.2 says not to assume ten subjects. The only linguistic evidence in SLAM is the
exercise sentence (tokens with Universal-Dependencies-style `pos`, `morph`, `dep_label`,
`dep_head`) and, for two of three formats, the learner prompt. That annotation is automatic parser
output and is demonstrably noisy (docs/taxonomy.md section 1). STAPLE gives English prompt text
and accepted Portuguese translations only. Agent P delivered the item table
(`data/interim/slam/items/{track}.jsonl.gz`, item = format plus annotated token sequence).

## Decision

1. **Subjects are constructs present in the sentence**, recognisable by deterministic rules over
   UD features, dependency structure, PTB tags and closed word lists. They are not error causes,
   difficulty classes or lexical topics (no semantic domains: UD cannot support them).
2. **The list is derived, not assumed.** A catalog of 37 candidates is run over the distinct
   sentences of en_es, es_en and fr_en. A candidate enters v1 only if (a) a track has at least 20
   confident items (support score >= 0.70) to join its scope, (b) pooled confident support over
   the scope is at least 100 items, (c) it is not redundant (Jaccard >= 0.90 with another
   candidate on every common track; none was) and (d) it is interpretable (none was excluded
   for this). Result: 33 subjects; `pron.reflexive`, `verb.conditional`, `verb.gerund` and
   `verb.subjunctive` are excluded for support, with counts recorded in the taxonomy file.
3. **Language scope is part of the subject** (`languages`). Rules never run outside it, and a
   subject shared by several languages does not imply equal difficulty or evidence quality.
4. **Rank** (the tie-break of 11.2) is ascending pooled confident support, ties by id, frozen as
   explicit integers in `data/taxonomy/taxonomy-v1.json`. It uses item content only.
5. **Confidence is a rule-derived support score** (0.90 two UD evidence kinds or UD plus lexical
   form, 0.80 one UD kind, 0.60 lexical only, 0.50 conflicting evidence), never a calibrated
   probability. Below 0.70 an offline subject is flagged `low_confidence`.
6. **Item-local rules only.** The prompt text is not used (two of three formats have one) and
   neither is any corpus statistic, so the same annotated sentence always gets the same tags.
7. **Parser noise is handled by refusing to tag**, not by guessing: conflicting feature/form pairs
   lower the score, impossible feature/word combinations create no tag, and a sentence with no
   fired rule is `unclassifiable` (reported, never tagged).
8. Taxonomy ids follow the project id pattern and are usable as M0 `Subject` ids (tested).

## Consequences

- 33 subjects is a large taxonomy; several are very frequent and weakly discriminating
  (`verb.present_simple` 62% to 70% of items). The `family` field allows coarsening.
- Rare subjects cannot be estimated individually with a 300-item pilot (non-estimable, reported).
- Subjects with scope only in es/fr (gender agreement, postnominal adjective, imperfect) have no
  English prompt support; subjects with scope en only (`do_support`, `third_person_s`,
  `imperative`) have no es/fr support. This feeds the unknown-subject risk for the Transformer
  (spec 12.2) and the STAPLE compatibility report.
- Re-running `taxonomy-design` on a changed item table reports differences against the frozen file
  instead of silently changing ids or ranks; changing the taxonomy needs a new version.
- Not decided here: coarsening, the handling of unclassifiable items downstream, and the final
  validation (Gate B).

## Spec refs

Spec 2 (tags, no cognitive cause), 11.2 (annotation rule independent of Y and of the future,
tie-break by taxonomy, audit gates), 12.2 (taxonomy compatible across datasets, unknown-subject
fallback), 14.2 (do not assume the number of subjects), 14.3 (STAPLE is a different task).
