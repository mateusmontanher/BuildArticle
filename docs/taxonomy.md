# Pedagogical taxonomy v1 and the annotation pipeline (M1, Agent T)

Status: **design v1, provisional; Gate B outcome NOT MET.** The Gate B pilot audit (AI-assisted
independent review, see section 8) was run on 2026-11-21: classifier versus reviewer A micro-F1
0.870 and exact match 0.427 (gates 0.90 and 0.80). The annotations are therefore **unvalidated and
stay provisional**; the recommended follow-up is a v1.1 audited on a fresh sample with fresh
reviewers (section 8). The reference labels come from AI agents (AI-assisted independent review),
not from humans, and the reviewers' transcripts are unavailable, so blindness could not be
machine-audited. Every count below comes from a command listed in section 11; where a statement is
a design choice rather than a measurement it says so.

Section references (`§`) point to the project specification.

## 1. What the data actually supports

A SLAM exercise is a sentence in the language being **learned** (track `en_es`: English tokens;
`es_en`: Spanish; `fr_en`: French), delivered as tokens with Universal-Dependencies-style `pos`,
`morph` (feature bundle), `dep_label` and `dep_head`, plus, for two of three formats
(`reverse_translate`, `reverse_tap`), the learner's prompt in the other language. That token
sequence plus the annotation (and, optionally, the prompt) is all the linguistic evidence there is.

Two facts shape the whole design (both verified on the real item tables, `taxonomy-design`):

1. **The annotation is automatic parser output and is noisy.** Short sentences and
   sentence-initial words are the worst: for example the English item `He eats` is annotated
   `He/PRON NumType=Card` and `eats/VERB fPOS=NOUN++NNS`; a verb can carry `PronType=Int/WP`
   (`assumes`); the French parser labels the articles `un/une/des` with `PronType=Dem`; of 64
   French items with a `Mood=Imp` verb, 57 are verb-subject inversions (`Pouvez - vous`), i.e. questions,
   not imperatives. A tag derived from such a parse inherits its error rate. The pipeline reduces
   the effect (form checks, closed-class word lists, conflict flags) but cannot remove it.
2. **There is no outcome and no cognitive information in the evidence.** Tags say which
   constructs are *present* in the sentence. They do not say what a student got wrong or why
   (§2: automatic classification does not prove a cognitive cause of an error). Outcome labels
   exist in SLAM and are **never** read by any component of this package.

Item identity is `item_key` of the SLAM item table (format plus the full annotated token
sequence). The same sentence in `listen` and `reverse_tap` is two items with identical tags,
because annotation is a function of content only and the prompt text is deliberately not used by
any rule (it would make the tags depend on the format).

## 2. Development method (how the subject list was derived)

1. **Candidate catalog** (`src/buildarticle/data/taxonomy/catalog.py`): 37 constructs that can be
   recognised in a sentence from UD features, dependency labels, PTB tags or closed word lists,
   across tense/aspect/mood, auxiliaries, agreement, nouns, determiners, pronouns, questions,
   negation, modifiers, word order, function words and discourse. Each has a definition, a
   machine rule, a separate human criterion for reviewers, and its known limitations.
2. **Observation** (`taxonomy-design`): every candidate rule is run over the distinct sentences
   of the three tracks (en_es 9,038, es_en 7,827, fr_en 6,130 distinct annotated token sequences;
   42,589 items including formats). `data/reports/taxonomy-design.md` has the counts per candidate
   and track (any support, confident support, conflicts), the pairwise overlaps and the coverage.
3. **Support protocol** (constants in `design.py`, recorded in `taxonomy-v1.json`):
   a track joins a subject's scope only with at least 20 confident items; the pooled confident
   support over the scope must be at least 100 items; a candidate whose Jaccard overlap with
   another is at least 0.90 on every common track is dropped (none was); an uninterpretable
   candidate is excluded (none was). A tag is *confident* at a support score of at least 0.70.
4. **Result**: 33 of 37 candidates enter v1; 4 are excluded for insufficient support:
   `pron.reflexive` (97 < 100; Spanish only), `verb.conditional` (60), `verb.gerund` (92 after the
   `-ing/-ndo` form check removed parser noise), `verb.subjunctive` (36; the feature is heavily
   over-assigned by the parser). The subject count is an output of the protocol, not an
   assumption (§14.2: do not assume ten subjects). The `family` field (for example `verb.tense`,
   `agreement`) allows a coarser grouping if the curriculum needs fewer subjects.
5. **Rank** (the stable tie-break of §11.2): ascending pooled confident support, ties by id,
   frozen as explicit integers in the file. Rarest, most specific constructs win ties against the
   very frequent ones; without it every item would collapse to `verb.present_simple` or
   `det.article`. Rank is computed from unlabelled item content only, not from outcomes.

Redundancy finding (`taxonomy-design.md` section 4): no pair reaches Jaccard 0.90, but several
subjects are large and strongly correlated (`pron.subject`, `det.article`, `verb.present_simple`,
`agreement.gender_noun_phrase` each cover 31% to 70% of items), so they are weak discriminators;
that is a property of short everyday sentences, reported rather than hidden.

## 3. The taxonomy (ids are usable as M0 `Subject` ids)

`data/taxonomy/taxonomy-v1.json` (version `v1.0.0`) holds, per subject: `id` (project id charset),
`name`, `family`, `definition`, `ud_evidence_rule`, `reviewer_criterion`, `languages`, `rank`,
`expected_coverage` and `design_item_counts` per track, `known_limitations`,
`requires_dependencies`. The file also records `excluded_candidates` with their reasons, the
support protocol, the method and `cannot_claim`. Coverage = share of distinct design sentences with
a confident tag.

| rank | id | name | scope | confident items (share of distinct design sentences) |
| --- | --- | --- | --- | --- |
| 1 | `exist.existential` | Existential constructions | en,fr | en_es 86 (0.9%); fr_en 27 (0.4%) |
| 2 | `verb.passive` | Passive voice | en,fr | en_es 85 (0.9%); fr_en 40 (0.7%) |
| 3 | `verb.past_imperfect` | Imperfect past (Spanish/French) | es,fr | es_en 79 (1.0%); fr_en 47 (0.8%) |
| 4 | `verb.imperative` | Imperative mood | en | en_es 141 (1.6%) |
| 5 | `comparison.degree` | Comparison and degree | en,es | en_es 103 (1.1%); es_en 138 (1.8%) |
| 6 | `discourse.interjection` | Interjections and discourse markers | en,fr | en_es 225 (2.5%); fr_en 124 (2.0%) |
| 7 | `verb.progressive` | Progressive / continuous | en,es | en_es 408 (4.5%); es_en 85 (1.1%) |
| 8 | `verb.modal` | Modal verbs | en,es,fr | en_es 182 (2.0%); es_en 223 (2.9%); fr_en 127 (2.1%) |
| 9 | `verb.perfect` | Perfect (compound) tenses | en,es,fr | en_es 239 (2.6%); es_en 169 (2.2%); fr_en 188 (3.1%) |
| 10 | `clause.subordinate` | Subordinate and relative clauses | en,es,fr | en_es 255 (2.8%); es_en 196 (2.5%); fr_en 164 (2.7%) |
| 11 | `verb.future` | Future reference | en,es,fr | en_es 302 (3.3%); es_en 217 (2.8%); fr_en 105 (1.7%) |
| 12 | `verb.do_support` | English do-support | en | en_es 629 (7.0%) |
| 13 | `order.postnominal_adjective` | Adjective after the noun | es,fr | es_en 388 (5.0%); fr_en 271 (4.4%) |
| 14 | `num.numeral` | Numerals | en,es,fr | en_es 340 (3.8%); es_en 234 (3.0%); fr_en 216 (3.5%) |
| 15 | `verb.infinitive_clause` | Infinitive complement or clause | en,es,fr | en_es 507 (5.6%); es_en 169 (2.2%); fr_en 181 (2.9%) |
| 16 | `noun.proper` | Proper nouns and names | en,es,fr | en_es 456 (5.1%); es_en 361 (4.6%); fr_en 148 (2.4%) |
| 17 | `conj.coordination` | Coordination | en,es,fr | en_es 358 (4.0%); es_en 215 (2.8%); fr_en 422 (6.9%) |
| 18 | `det.demonstrative` | Demonstratives | en,es,fr | en_es 442 (4.9%); es_en 357 (4.6%); fr_en 226 (3.7%) |
| 19 | `verb.past_simple` | Simple past / preterite | en,es | en_es 678 (7.5%); es_en 442 (5.7%) |
| 20 | `question.interrogative` | Questions | en,es,fr | en_es 864 (9.6%); es_en 350 (4.5%); fr_en 357 (5.8%) |
| 21 | `pron.object` | Object pronouns | en,es,fr | en_es 723 (8.0%); es_en 732 (9.3%); fr_en 344 (5.6%) |
| 22 | `neg.negation` | Negation | en,es,fr | en_es 924 (10.2%); es_en 927 (11.8%); fr_en 174 (2.8%) |
| 23 | `adv.modifier` | Adverbs | en,es,fr | en_es 680 (7.5%); es_en 928 (11.9%); fr_en 636 (10.4%) |
| 24 | `agreement.third_person_s` | Third-person singular -s (English) | en | en_es 3,229 (35.7%) |
| 25 | `det.possessive` | Possessives | en,es,fr | en_es 1,676 (18.5%); es_en 978 (12.5%); fr_en 926 (15.1%) |
| 26 | `noun.plural` | Plural nouns | en,es,fr | en_es 1,530 (16.9%); es_en 1,437 (18.4%); fr_en 1,063 (17.3%) |
| 27 | `prep.use` | Prepositions | en,es,fr | en_es 1,858 (20.6%); es_en 1,524 (19.5%); fr_en 710 (11.6%) |
| 28 | `adj.use` | Adjectives | en,es,fr | en_es 2,138 (23.7%); es_en 1,683 (21.5%); fr_en 1,698 (27.7%) |
| 29 | `verb.copula` | Copula (linking verb) | en,es,fr | en_es 2,984 (33.0%); es_en 1,919 (24.5%); fr_en 2,054 (33.5%) |
| 30 | `agreement.gender_noun_phrase` | Gender agreement in the noun phrase | es,fr | es_en 3,678 (47.0%); fr_en 4,070 (66.4%) |
| 31 | `det.article` | Articles | en,es,fr | en_es 4,009 (44.4%); es_en 3,553 (45.4%); fr_en 3,040 (49.6%) |
| 32 | `pron.subject` | Subject pronouns | en,es,fr | en_es 5,243 (58.0%); es_en 2,430 (31.1%); fr_en 3,002 (49.0%) |
| 33 | `verb.present_simple` | Present simple (finite present-tense verb) | en,es,fr | en_es 5,801 (64.2%); es_en 4,814 (61.5%); fr_en 4,280 (69.8%) |

Language scope is a limitation of the *evidence*, not of the pedagogy: `verb.imperative` is English
only because the Spanish parse never carries `Mood=Imp` and the French `Mood=Imp` is almost all
noise; `verb.past_simple` is en/es because French simple pasts are rare (9 items);
`agreement.gender_noun_phrase` and `order.postnominal_adjective` do not exist in English.
A subject shared by two languages does not mean equal difficulty or equal evidence quality.

## 4. Rules, evidence and the support score

Each rule (`rules.py`) returns evidence items of kind `morph` (UD feature), `xpos` (PTB tag in
`fPOS`), `upos`, `dep` (dependency label or structure), `lex` (closed word list or form check) or
`conflict`, anchored to a token (a *site*). The **support score** of a tag is the best site:

| score | meaning |
| --- | --- |
| 0.90 | two or more kinds of UD evidence agree, or one UD kind plus a lexical form |
| 0.80 | exactly one kind of UD evidence (a feature, a tag or a dependency label alone) |
| 0.60 | a closed-class word-list match with no UD support (the documented lexical fallback) |
| 0.50 | the site carries a conflict (for example `Tense=Fut` on a form that is not a future form) |

**This is a rule-derived support score, not a calibrated probability** (§11.2 asks for
"confidences when they exist"; these are the only ones this pipeline has). A tag at 0.90 is not
90% likely to be right. `LOW_CONFIDENCE_THRESHOLD` = 0.70.

Noise handling that the rules implement (each has a test): `PronType=Dem` on a non-demonstrative
form creates no tag; a wh tag on a non-question word creates no tag; `VerbForm=Ger` needs an
`-ing/-ndo` form; a participle is required for the passive; French verb-hyphen-subject inversion
is a question, not an imperative; sentence-initial closed-class words labelled `PROPN` are not
proper nouns; Spanish forms with an unambiguous future ending contradict a Pres/Past feature
(conflict) and are offered as a lexical future (0.60). Existential `expl` counts only for
`there` / `y` (and the Spanish `hay` as lexical fallback).

## 5. Annotation pipeline

### 5.1 Adapter contract and what exists

`Annotator` (protocol, `annotator.py`): `annotate(item: ItemContent) -> AnnotationResult`,
`annotator_id`, `annotator_version`, `availability()`. A result has the tags with support scores,
a short evidence list, the taxonomy version, the annotator id/version and a status
(`tagged` | `low_confidence` | `unclassifiable`).

* **`RuleBasedAnnotator` (`rule-based-ud` 1.0.0)** is implemented: deterministic rules over UD
  features, dependency labels, PTB tags and closed word lists.
* **`LocalOrchestrationAdapter` and `JevFallbackAdapter` are stubs.** The spec names *local
  orchestration* as the primary mechanism and *Jev* as the fallback (§2, §11.2) but defines
  neither (docs/spec-conflicts.md SC-12), and **no orchestration infrastructure exists in this
  environment**. The stubs raise `NotImplementedError`, report `available=False` with the reason
  and never produce a tag; `AdapterChain` skips unavailable adapters and records that it did.
  Nothing about Jev was guessed or invented. The rule-based annotator is an interim deterministic
  harness behind the same contract; it is *not* the spec's local orchestration. A real
  orchestrator can be plugged in later without touching the table, sampling, metrics or
  question-building code. This is a deviation from the spec's mechanism that the lead must accept
  or reject (section 12).

### 5.2 Outcome independence (§11.2)

`ItemContent` (the only argument of `annotate`) has `item_key`, `track`, `format`, `prompt_text`
and `tokens`. It has no outcome, user, time, partition or count field; the loader
(`ItemRow`, `extra="ignore"`) drops them, and `taxonomy-build-items` writes a content-only item
table that provably contains none. `offline_training_subject` is a pure function of the tags:
highest support score, ties by the frozen taxonomy rank (`select_offline_subject`). Tests prove
that adding, permuting or removing outcome-like and activity fields cannot change an annotation,
that the annotator signature takes only the item, and that the prompt text and format cannot
change the tags. It is an operational preparation label, **not** the question's permanent primary
tag and not a cause (§11.2).

### 5.3 Status semantics

`tagged`: top support >= 0.70. `low_confidence`: tags exist but the top support is below 0.70
(lexical-only or conflicting evidence). `unclassifiable`: no rule fired; the row has no tag and no
offline subject, `low_confidence` is true for audit, and **nothing is fabricated**. The
unclassifiable fraction and who it affects are in `data/reports/taxonomy-annotation.md`:
0.38%, 0.85% and 0.98% of items in en_es, es_en and fr_en, concentrated in 1 to 3 token sentences,
and 1.65%, 1.68% and 3.73% of exercise instances. Under the M0 contract an unclassifiable item
cannot become an offline `StudentEvent` or a `Question` (at least one tag, and the offline subject
must be one of them); `slam-assemble` already reports such exercises as unannotated. Whether to
keep them out of the supervised set or to give the consumers an `unknown` convention (§12.2
unknown-subject fallback) is a decision for the lead.

### 5.4 Annotation table contract

`data/processed/taxonomy/annotations.jsonl.gz` (git-ignored; byte-deterministic: canonical JSON,
gzip mtime 0, sorted by `item_key`; rerun hash identical, checked on the real data):

```
{item_key, track, taxonomy_version, annotator_id, status, tags:[{subject, confidence}],
 offline_training_subject | null, low_confidence: bool, evidence: [short strings]}
```

`annotations.manifest.json` beside it records the taxonomy and table hashes and the status
`PROVISIONAL (Gate B NOT MET; ...)`. `validate_annotation_table` checks order, uniqueness, known
subjects, version and that the offline subject is the top tag. Agent P's `slam-assemble` reads
this table (extra keys ignored).

### 5.5 `Question` mapping

`questions.build_slam_question(item, row)` builds a validated M0 `Question`: `exercise_id` from
P's `item_id` (`slam.<track>.i.<item_key>`), `source` slam, source/target language = prompt
language/language learned, `exercise_type` other (the SLAM formats are not the UI word-bank
task), `prompt` = the L1 prompt or, for `listen`, the reference sentence, `accepted_answers` = that
one sentence (SLAM has no alternative translations), `tokens`, `all_tags` and `tag_confidences`
from the row, provenance with classifier name and version, `validation_status` `unreviewed`. It
raises for an unclassifiable row. Questions are never mass-written to git.

## 6. Coverage of the full run (provisional)

`data/reports/taxonomy-annotation.md`: 42,589 items; multi-tag (two or more tags) 92.1% / 93.3% /
96.0%; mean 4.00 / 3.55 / 3.94 tags per item; low-confidence 0.04% / 0.03% / 0.09% of items. The
largest offline-subject shares are `agreement.third_person_s` 17.4% (en_es) and
`agreement.gender_noun_phrase` 14.2% (es_en) and 19.7% (fr_en); `verb.present_simple` is almost
never the offline subject because it is the most frequent subject and has the largest rank.
**Multi-tag means constructs present, not several constructs failed.**

## 7. What the taxonomy cannot claim

- No cognitive cause of an error; no statement about what a student found hard.
- Multi-tag is presence, not "what the student got wrong"; the single `offline_training_subject`
  is a preparation convention (§11.2), not the item's real focus.
- The support score is not a probability and the rules inherit the parser's error rate.
- The taxonomy was derived from SLAM sentence exercises in three languages; it has not been
  validated for STAPLE en-to-pt translation prompts (see `data/reports/taxonomy-staple-compat.md`).
- No Portuguese scope exists.
- No validation is claimed: Gate B was NOT MET, and it is itself an AI-assisted review, not human
  ground truth.

## 8. Gate B pilot (executed; verdict NOT MET)

**Sample** (`taxonomy-pilot`, `data/taxonomy/pilot-sample-v1.json`, tracked): 100 distinct
sentences per track (300), one item per sentence (a sentence seen in several formats is one
sampling unit). Ranking inside strata is `sha256(seed | salt | track | key)` with the config seed
20261119 and the salt `taxonomy-pilot-v1`; no outcome is read. Pools (priority order) and quotas
per track: `flagged` (low-confidence or unclassifiable) 15, `contested` (a tag below 0.70 beside a
confident one) 20, `dense` (at least 5 tags, the 75th percentile) 25, `plain` 40; a short pool
gives everything it has and the plain pool absorbs the deficit (not needed on the real data: the
smallest pool, `flagged`, has 34 sentences in en_es, 61 in es_en and 55 in fr_en, against a quota
of 15; the population sizes in distinct sentences are `contested` 78 / 159 / 109, `dense` 3,949 /
2,092 / 2,303 and `plain` 4,963 / 5,488 / 3,648). The realised allocation is therefore exactly
15 / 20 / 25 / 40 in every track. Inside a pool the quota is spread
round-robin over format by length-band cells (1-3, 4-7, 8+ tokens from the config), so rare cells
are over-represented on purpose. Every item carries a weight `N_cell / n_cell` so that
population-level metrics can be estimated in addition to the raw pilot metrics (maximum weight
about 650: the weighted estimate is wide).

**Packets** (`data/taxonomy/review/packet-A.json`: all 300; `packet-B.json`: 120, 40 per track:
8 flagged, 8 contested, 8 dense, 16 plain): item content (tokens with UD
annotation, prompt, format, language) and the taxonomy guidelines only. No classifier output, no
support score, no outcome, no pool. The two packets list the items in different hash-shuffled
orders. `assert_packet_blind` checks the schema and a test checks the serialised text.
`reviewer-instructions.md` tells the reviewers to stay blind and independent and says everywhere
that this is an AI-assisted independent review, never human ground truth. **The lead should run
the reviewers in an isolated directory that contains only their packet and the instructions**,
because the pilot sample, the annotation table and the reports sit in the same repository and an
agent with repository access could read classifier output.

**Metrics** (`metrics.py`, tests against hand-computed values): multilabel micro-F1 over
(item, subject) pairs, exact match, per-subject coverage/precision/recall/F1, low-confidence and
unclassifiable frequencies, inter-reviewer micro-F1/exact and Cohen's kappa per subject,
classifier versus each reviewer, versus the consensus subset (items where A and B give identical
sets), and a population-weighted estimate; 95% percentile bootstrap over items (2000
resamples, seeded). A per-subject statistic with fewer than 10 reference or predicted positives is
**non-estimable** and reported as such: with 300 items most subjects below about 3% prevalence
cannot be validated individually, which is the "increase the audit or report that reliable
estimation is impossible" case of §11.2.

**Verdict** (`taxonomy-gateb --reviews review-A.jsonl review-B.jsonl`, writes
`data/reports/taxonomy-gate-b.md`): the config gates are micro-F1 >= 0.90, exact >= 0.80, 100
items per track, >= 20% independently reviewed. `incomplete` when a reviewer file is missing,
invalid or does not cover its items, or when the sample is below the per-track minimum; `not met`
when the point estimate against reviewer A or against reviewer B misses a gate; `met` when both
reach both gates, always with the caveats (non-estimable subjects, reviewer disagreement below the
gate, correlated AI errors). The gates are the spec's proposed gates, not measured results.
### Outcome (reviewer files evaluated by the lead with `taxonomy-gateb`; `data/reports/taxonomy-gate-b.md`)

**Verdict: NOT MET.** Reviewer A reviewed 300 of 300 items and reviewer B 120 of 120. Numbers
(95% bootstrap CI over items):

| comparison | items | micro-F1 | exact match |
| --- | --- | --- | --- |
| classifier vs A | 300 | 0.870 [0.849, 0.889] | 0.427 [0.373, 0.483] |
| classifier vs B (B subset) | 120 | 0.863 [0.827, 0.893] | 0.425 [0.333, 0.517] |
| classifier vs consensus (A and B identical, 105 items) | 105 | 0.865 | 0.448 |
| classifier vs A, population-weighted | 300 | 0.916 [0.888, 0.940] | 0.579 [0.480, 0.678] |
| A vs B (inter-reviewer) | 120 | 0.979 [0.968, 0.989] | 0.875 [0.808, 0.933] |

Per track (vs A) micro-F1 / exact: en_es 0.910 / 0.570, es_en 0.847 / 0.350, fr_en 0.851 / 0.360.
Thirteen of 33 subjects are non-estimable (fewer than 10 reference or predicted positives), so the
aggregate does not validate them individually. The classifier left 43 pilot items unclassifiable;
reviewer A tagged 34 of them and declared 9 unclassifiable. The reviewers agree with each other
much more than with the classifier (A vs B exact 0.875), so the miss is not explained by a noisy
reference alone.

What the numbers do and do not say:

- The point estimates miss both gates against both reviewers; the weighted micro-F1 point estimate (0.916) is above the micro-F1 gate
  but its CI [0.888, 0.940] straddles it, its exact match (0.579) is far below, and the CI is wide (maximum
  stratum weight about 650). The verdict follows the logic documented before the review (the point estimate
  against A or B misses a gate) and was not changed after seeing the result.
- **Limitation: reviewer blindness could not be machine-audited.** The reviewers' transcripts are
  unavailable. Blindness rests on the packet design (content and guidelines only, tested) and the
  instructions. The reviewers are AI agents reading the same noisy UD annotation; errors may be
  correlated with the classifier's and with each other's, so agreement is neither human ground
  truth nor proof of linguistic correctness.
- The descriptive error analysis is `data/reports/taxonomy-gate-b-analysis.md`
  (`taxonomy-gateb-analysis`): 172 of 300 items mismatch, 53% of them by a single tag; the
  classifier under-tags more than it over-tags (195 missing tags against 95 extra); the largest
  cells are `verb.present_simple` (38 missing), `adv.modifier` (20), `discourse.interjection`
  (13 of 17), `adj.use` (18 extra, 12 missing) and `agreement.gender_noun_phrase` (16 extra, 12
  missing); 30 of the 34 unclassifiable-but-tagged items have one to three tokens (14 have one).
  The likely causes are parser noise, rule strictness and a few criterion mismatches noted by
  the reviewers (`tener que`, future perfect); the analysis labels this a judgement, not a
  measured attribution.

### Consequences and follow-up

- **No rule, annotator, taxonomy, sample or packet was changed after the audit.** Tuning on the
  pilot would contaminate it. Pilot v1 (300 items) becomes a development set if a v1.1 is ever
  built; v1.1 needs the rules and taxonomy frozen first, a **new** stratified sample that excludes
  every pilot v1 sentence, fresh reviewers run in isolation with retained transcripts, and the
  same gates and verdict logic (details in the error analysis, section 6).
- **The annotations stay provisional.** `offline_training_subject` is unvalidated for P; no
  non-estimable subject should be used individually; use in M2 to M4 is aggregate and exploratory
  only, and every report that uses them must say Gate B was NOT MET and that the review was
  AI-assisted (analysis section 7).
## 9. STAPLE compatibility (summary; details in `data/reports/taxonomy-staple-compat.md`)

STAPLE en_pt has English prompt text and accepted Portuguese translations, no UD annotation and no
student data. `staple-prepare` parses the three gold files (streaming, sha256 checked against the
canonical map), audits them and writes a preliminary, **untagged** question bank
(`data/processed/staple/en_pt/questions.jsonl.gz`, git-ignored, 5,000 rows) that preserves the
accepted answers with their weights (a probability mass, not an error probability). Findings:
4,000 / 500 / 500 prompts; no duplicate alternative, no case or whitespace variant, no duplicate
prompt id or text; ids equal the md5 of the prompt text in 5,000 of 5,000 cases; train, dev and
test prompts are disjoint even after normalising case and punctuation; the shares with the
other pairs' train files (161, 132, 102, 178 ids) were verified. English surface rules plus a word
lexicon built from SLAM English tokens (a word list only, no join) can tag 99.4% to 99.9% of the
prompts with at least one subject, with unknown precision; 9% of train prompts equal a SLAM English
sentence after normalisation, but 80% of prompts contain a word form unknown to the lexicon, STAPLE
prompts have 7.3 tokens on average (6.0 whitespace words; SLAM sentences 4.5 tokens) and are
punctuated (SLAM has no punctuation). M1 builds no word bank
and converts no task.

## 10. Known limitations and next steps

- Parser noise sets the ceiling of every UD rule (section 1). A corpus-consensus lexicon
  (word to dominant UD bundle, as built for STAPLE) could smooth item-local noise and recover many
  of the 1% unclassifiable items; it is deliberately **not** in v1 so that an item's tags depend on
  the item alone. The Gate B outcome (recall below precision; more missed than extra tags) is
  consistent with that direction, but any change belongs to a v1.1 re-audited on a fresh sample.
- The prompt is unused. Using it (for example a `?` in the prompt) would add evidence for two of
  three formats and make the tags format-dependent.
- Granularity: 33 subjects, several very large. A coarser family-level taxonomy is available
  through `family` if M2-M4 need fewer, denser subjects.
- Rare subjects (`exist.existential`, `verb.passive`, `verb.imperative`, ...) need a larger audit
  than 300 items to be estimable.

## 11. Commands and files

```
uv run python -m buildarticle.data taxonomy-design [--write-taxonomy]
uv run python -m buildarticle.data taxonomy-build-items
uv run python -m buildarticle.data taxonomy-annotate
uv run python -m buildarticle.data taxonomy-pilot
uv run python -m buildarticle.data taxonomy-gateb --reviews data/taxonomy/review/review-A.jsonl data/taxonomy/review/review-B.jsonl
uv run python -m buildarticle.data taxonomy-gateb-analysis --reviews data/taxonomy/review/review-A.jsonl data/taxonomy/review/review-B.jsonl
uv run python -m buildarticle.data staple-prepare
```

Exit codes: 0 success, 3 blocked (an input is missing), 4 contract violation. Paths default to the
config directories. Tracked: `data/taxonomy/taxonomy-v1.json`, `data/taxonomy/pilot-sample-v1.json`,
`data/taxonomy/review/*`, `data/reports/taxonomy-*.md`. Git-ignored: `data/interim/taxonomy/items/`,
`data/processed/taxonomy/`, `data/processed/staple/`. Code: `src/buildarticle/data/taxonomy/`;
tests: `tests/data/taxonomy/` (synthetic fixtures only). `.gitignore` re-includes `data/taxonomy/`
(`!data/taxonomy/`), so the tracked files are committable. The packets contain SLAM sentences (CC BY-NC 4.0, attribution and non-commercial
terms apply; no user id, time or outcome is included).

## 12. Decisions for the lead

1. Accept the rule-based annotator as the interim labeller behind the adapter contract, given that
   neither local orchestration nor Jev can be implemented here (ADR-0013).
2. What to do with unclassifiable items (1.6% to 3.7% of exercise instances): exclude from the
   supervised set (current `slam-assemble` behaviour) or define an unknown-subject convention.
3. Subject granularity: keep 33, or coarsen through `family`.
4. Whether to build a v1.1 (fresh sample, fresh reviewers; section 8) and how to treat the current
   annotations in M2 to M4 in the meantime (aggregate, exploratory, flagged provisional).
5. Whether `data/taxonomy/review/packet-*.json` (SLAM sentences) may be tracked in git.
