# Taxonomy Gate B (pilot audit) report

**All reference labels in this report come from AI-assisted independent review (separate AI agents, blind, no human reviewer). They are not human ground truth.** Gates are the *proposed* gates of spec 11.2, not measured results.

**Verdict: NOT MET**

Gates (config `needs_empirical_validation.tag_audit`): micro-F1 >= 0.9, exact match >= 0.8, 100 items per track, >= 20% independently reviewed.

Reasons and caveats:

- gate not reached: classifier vs reviewer A (all pilot items)
- gate not reached: classifier vs reviewer B (B subset)
- 13 subjects are non-estimable (fewer than 10 reference or predicted positives): the aggregate verdict does not validate them individually

Taxonomy v1.0.0, annotator `rule-based-ud`, sample seed 20261119, salt `taxonomy-pilot-v1`.

Review coverage: A: 300/300 items reviewed, B: 120/120 items reviewed

## 1. Aggregate agreement (95% bootstrap CI over items, 2000 resamples unless stated)

| comparison | items | micro-F1 | exact match |
| --- | --- | --- | --- |
| classifier vs reviewer A (all pilot items) | 300 | 0.870 [0.849, 0.889] | 0.427 [0.373, 0.483] |
| classifier vs reviewer B (B subset) | 120 | 0.863 [0.827, 0.893] | 0.425 [0.333, 0.517] |
| classifier vs reviewer A (restricted to the B subset) | 120 | 0.859 [0.824, 0.888] | 0.392 [0.308, 0.483] |
| reviewer A vs reviewer B (inter-reviewer agreement) | 120 | 0.979 [0.968, 0.989] | 0.875 [0.808, 0.933] |
| classifier vs consensus (items where A and B give identical tag sets) (105 of 120 B-subset items) | 105 | 0.865 [0.828, 0.898] | 0.448 [0.352, 0.543] |
| classifier vs reviewer A, population-weighted (stratum weights N/n) (estimates the full distinct-sentence population, not the over-sampled pilot) | 300 | 0.916 [0.888, 0.940] | 0.579 [0.480, 0.678] |

Sample-size limit: with 100 items per track and 300 items in total the CI half-width of an aggregate metric is a few points; per-subject statistics for rare subjects are non-estimable (below). The pilot over-samples multi-tag, low-confidence and contested items on purpose, so the raw pilot metrics are not population estimates; the weighted row is.

## 2. Per track (classifier vs reviewer A)

| track | items | micro-F1 | exact match |
| --- | --- | --- | --- |
| en_es | 100 | 0.910 | 0.570 |
| es_en | 100 | 0.847 | 0.350 |
| fr_en | 100 | 0.851 | 0.360 |

## 3. By sampling pool and by classifier status (vs reviewer A)

| group | items | micro-F1 | exact match |
| --- | --- | --- | --- |
| pool flagged | 45 | 0.070 | 0.200 |
| pool contested | 60 | 0.861 | 0.333 |
| pool dense | 75 | 0.925 | 0.493 |
| pool plain | 120 | 0.875 | 0.517 |
| status tagged | 255 | 0.891 | 0.467 |
| status low_confidence | 2 | 0.667 | 0.000 |
| status unclassifiable | 43 | 0.000 | 0.209 |

## 4. Unclassifiable and low-confidence frequency

- Classifier unclassifiable in the pilot: 43 of 300 items; non-tagged (low-confidence or unclassifiable): 45 of 300 (over-sampled on purpose).
- Reviewer-declared unclassifiable: A: 9 of 300, B: 4 of 120

Unclassifiable confusion (classifier vs reviewer A):

- classifier=tagged, reviewer A=tagged: 257
- classifier=unclass, reviewer A=tagged: 34
- classifier=unclass, reviewer A=unclass: 9

## 5. Per subject (classifier vs reviewer A; kappa A vs B on the B subset)

A statistic is non-estimable (`n/a`) with fewer than 10 reference (recall) or predicted (precision) positives.

| subject | ref positives | predicted | precision | recall | F1 | kappa A-B | estimable |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `exist.existential` | 1 | 1 | n/a | n/a | n/a | 1.000 | NO |
| `verb.passive` | 0 | 1 | n/a | n/a | n/a | n/a | NO |
| `verb.past_imperfect` | 4 | 7 | n/a | n/a | n/a | 1.000 | NO |
| `verb.imperative` | 1 | 0 | n/a | n/a | n/a | 1.000 | NO |
| `comparison.degree` | 10 | 8 | n/a | 0.800 | n/a | 1.000 | NO |
| `discourse.interjection` | 17 | 5 | n/a | 0.235 | n/a | 0.916 | NO |
| `verb.progressive` | 4 | 3 | n/a | n/a | n/a | 1.000 | NO |
| `verb.modal` | 24 | 21 | 1.000 | 0.875 | 0.933 | 1.000 | yes |
| `verb.perfect` | 6 | 4 | n/a | n/a | n/a | 1.000 | NO |
| `clause.subordinate` | 14 | 15 | 0.867 | 0.929 | 0.897 | 0.929 | yes |
| `verb.future` | 10 | 12 | 0.833 | 1.000 | 0.909 | 1.000 | yes |
| `verb.do_support` | 4 | 3 | n/a | n/a | n/a | 1.000 | NO |
| `order.postnominal_adjective` | 9 | 10 | 0.900 | n/a | n/a | 1.000 | NO |
| `num.numeral` | 16 | 11 | 1.000 | 0.688 | 0.815 | 1.000 | yes |
| `verb.infinitive_clause` | 16 | 7 | n/a | 0.375 | n/a | 0.686 | NO |
| `noun.proper` | 7 | 6 | n/a | n/a | n/a | 1.000 | NO |
| `conj.coordination` | 26 | 29 | 0.862 | 0.962 | 0.909 | 1.000 | yes |
| `det.demonstrative` | 28 | 22 | 1.000 | 0.786 | 0.880 | 0.900 | yes |
| `verb.past_simple` | 4 | 5 | n/a | n/a | n/a | 1.000 | NO |
| `question.interrogative` | 20 | 17 | 1.000 | 0.850 | 0.919 | 0.919 | yes |
| `pron.object` | 21 | 18 | 0.833 | 0.714 | 0.769 | 1.000 | yes |
| `neg.negation` | 43 | 43 | 0.953 | 0.953 | 0.953 | 1.000 | yes |
| `adv.modifier` | 45 | 28 | 0.893 | 0.556 | 0.685 | 0.974 | yes |
| `agreement.third_person_s` | 32 | 32 | 0.938 | 0.938 | 0.938 | 1.000 | yes |
| `det.possessive` | 39 | 34 | 1.000 | 0.872 | 0.932 | 1.000 | yes |
| `noun.plural` | 48 | 43 | 0.907 | 0.812 | 0.857 | 1.000 | yes |
| `prep.use` | 61 | 64 | 0.859 | 0.902 | 0.880 | 0.972 | yes |
| `adj.use` | 64 | 70 | 0.743 | 0.812 | 0.776 | 0.974 | yes |
| `verb.copula` | 95 | 86 | 0.965 | 0.874 | 0.917 | 1.000 | yes |
| `agreement.gender_noun_phrase` | 80 | 84 | 0.810 | 0.850 | 0.829 | 0.914 | yes |
| `det.article` | 95 | 94 | 0.989 | 0.979 | 0.984 | 1.000 | yes |
| `pron.subject` | 129 | 117 | 1.000 | 0.907 | 0.951 | 0.982 | yes |
| `verb.present_simple` | 191 | 164 | 0.933 | 0.801 | 0.862 | 0.966 | yes |

## 6. Interpretation limits

- The reviewers are AI agents reading the same noisy UD annotation: their errors can be correlated with the classifier's and with each other's; agreement does not prove linguistic correctness.
- The full-dataset annotation stays **provisional** until this gate is met and the non-estimable subjects have been audited with a larger sample.
- Tags mean construct presence, never a cause of student errors.

