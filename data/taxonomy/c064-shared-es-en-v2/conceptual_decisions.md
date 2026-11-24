# C0.6.4 / G3.2 — Conceptual decisions for `c064-shared-es-en-v2`

Status: frozen with the v2 taxonomy. Provenance: AI-assisted (supervisor Claude Sonnet 5.5; independent conceptual review A2 by a separate Sonnet 5.5 agent; blinded re-annotation A1). Nothing here is human expert validation.
Rules followed: v1 is immutable; every v2 change is in `taxonomy_migration.csv` with its change type(s), its effect on the set of prompts that qualified under v1 and the evidence that motivated it; no change was made after any v2 classifier output existed.

Change types: `clarification` (wording/examples only), `boundary_rule_correction` (the edge with an adjacent subject or a lexical edge case changes), `evidence_rule_correction` (what must be present to assign changes), `semantic_change` (the concept behind the ID changes), `renamed_subject` (ID/name changes), `eligibility_change` (a recommendation-eligibility decision changes; never inferred from frequency).

## 8.1 `copula_auxiliary_selection` → `verb_forms.copula_selection` (Spanish only)

- Decision: keep the category Spanish-only and out of the shared recommendation vocabulary; narrow it to the ser/estar copula and rename it. No shared auxiliary-presence category is introduced.
- Why a rename: the G2 label (and C0.6.3, "also haber/ter as auxiliary") assigned estar+gerundio, haber+participio and ser+passive. In the 40 reference prompts that made the label fire on PL005, PL007, PL008, PL009, PL023 and PL037 only through auxiliaries, and on PL027/PL040 through a real copula. The three notions the task asks us not to conflate (selection between copulas, presence of auxiliaries, general verb morphology) were mixed. Keeping the old ID while changing its meaning would silently redefine a stable ID.
- Change types: `renamed_subject`, `semantic_change`, `boundary_rule_correction`. Effect on v1 qualifying set: narrowed. Label migration: keep only when the evidence is a copular ser/estar.
- Documented gap: progressive/perfect forms outside the present (estuvo durmiendo) have no label in this taxonomy; they are not assigned to the copula label either (A2 M4).

## 8.2 `infinitive_gerund_complements` and `future_reference`

- Decision preserved: ir a / be going to + infinitive as a future periphrasis is not an ordinary infinitival complement; it belongs to `future_reference`.
- Added: movement + purpose infinitive (Voy a la playa a nadar; I am going to the beach to swim) is an adjunct, not a complement; ir/go as the infinitive complement of a listed verb (Quiero ir a nadar; I want to go swimming) is querer/want + infinitive and counts for the governing verb. `future_reference` now says explicitly that it does not claim these two patterns (A2 M1).
- Change types: `boundary_rule_correction`, `clarification` (infinitive); `boundary_rule_correction` (future_reference). Effect: boundary adjusted.

## 8.3 `present_simple` and copulas

- Decision preserved: finite copular forms (es, está, soy, is, am, are) are verbs in the simple present and count.
- Clarified: finite copula (assign) versus auxiliary of progressive/perfect/passive, modal and future periphrasis (do not assign); the tense is decided by the verb form, never by the time meaning of the sentence; do-support counts; possessive `have got` is a documented gap.
- Change type: `clarification` (no change to the qualifying set).

## 8.4 Universal and frequent subjects

- Decision: `present_simple`, `person_number_agreement`, `articles`, `subject_pronouns` and `plural_formation` keep their raw annotation. They are not removed because they are frequent, and high prevalence is not equated with absence of predictive value.
- The recommendation flag is renamed from `deferred_pending_g3_evidence` to `deferred_pending_corpus_support`: the deferral target is corpus-level support, not G3. No eligibility decision is made, so this is a `clarification` of a status label, not an `eligibility_change`. No support threshold is derived from a 50-prompt-per-language pilot.
- The raw linguistic annotation index and the recommendation vocabulary stay separate; see `readiness/recommendation_eligibility_spec.md`.

## 8.5 Opaque formulaic expressions

- Decision: the only suppression exception stays, restricted to prompts that consist only of frozen formulas. The inventory is exactly the v1 inventory (Por favor, De nada, Hasta luego, Buenos días, Good morning, You're welcome) plus the same-family greeting variants Buenas tardes/noches and Good evening/night; nothing else was added to the suppression set (A2 M9).
- Test (A2 B2 fix): a frozen formula cannot be given a different person, tense or number, or have a word replaced, and still mean the same thing; swapping it for another listed formula is not productive variation.
- Positive (suppress other labels): Buenos días. / De nada. / Hasta luego. / Good morning. / You're welcome. Negative (analysable: formulaic label plus normal grammar labels): Me llamo Ana. / Lo siento. / Mucho gusto. / How are you? / I'm sorry. / Nice to meet you. / Happy birthday. Boundary: Dile buenos días a tu madre (formula inside a sentence: nothing suppressed); Buenos días, señor and ¡Hola y adiós! (only formulas plus vocative/connector: suppressed); a one-word cry such as ¡Socorro! (unresolved, not decided by a rule; the G2 prompt PL038 is the evidence).
- Rationale for each exclusion rule: a learner does not apply grammar rules to a frozen formula, so labelling plural/agreement inside Buenos días would record structure that is not computed; the rule is limited by the inventory and the "only formulas" scope so it can never become a pedagogical-importance veto.
- The English exclusion list contained Spanish examples (tener hambre, hace frío); fixed.
- Change types: `boundary_rule_correction`, `clarification`.

## 8.6 `adjective_placement` → `noun_phrase.attributive_adjective`

- Finding: the C0.6.3 presence definition and the G2 criteria already measured the presence of an attributive adjective; only the ID/name/old definition said placement. The measured concept is therefore unchanged and the *ID* was inconsistent with it. The ID is renamed with a historical mapping; no semantic change is claimed for the annotation (A2 M7).
- Added (A2 M6): Spanish adjectival participles count (una ventana rota); determiner-like words (quantifiers, ordinals, possessives, demonstratives: many, other, same, otro, mismo, último) do not, in both languages.
- Eligibility: kept out of the shared recommendation set (`not_candidate`): the shared concept is equivalent across the languages, but the placement concept is not measured and presence alone has no established pedagogical interpretation. This is not a frequency decision. No adjective-order research is introduced.
- Change types: `renamed_subject`, `boundary_rule_correction`, `eligibility_change`.

## 9. `noun_phrase.gender_number_agreement`

- Root cause of the G2 instability (6/50 vs 15/50 Spanish prompts; 11 prompts differ): the v1 definition said "inflecting possessive/demonstrative/quantifier" without saying that the inflection must be overt in the prompt. Pass 1 applied a strict reading (adjectives only, missing demonstratives, plural possessives and quantifiers); pass 2 a liberal one that also accepted invariable singular possessives (mi, tu, su) and invariable singular adjectives (grande). Predicative concord with a pronoun controller (PL040) was handled inconsistently. Details: `gender_number_agreement_review.md`.
- Rule (v2): the modifier's own form must overtly mark gender and/or number and agree with a controller that is in the prompt; articles-only, singular mi/tu/su, singular invariable adjectives, numerals without gender variation, bare gendered nouns, bare plurals and predicate nouns do not count. Positive, negative and boundary examples are in the taxonomy.
- Stays Spanish-only and outside the shared recommendation vocabulary. Remaining instability, if any, affects only the raw Spanish annotation index.
- Change types: `evidence_rule_correction`, `boundary_rule_correction`.

## Other changes motivated by the adjudication ledger

- `pronouns.formal_informal_address`: tú clitics/prepositional pronouns (te, ti, contigo) and commands to one person count (PL034 (an enclitic tú imperative): reference and A1 agree, Haiku missed it twice). `evidence_rule_correction`, broadened.
- `prepositions.verb_governed`: noun-governed prepositions are named in the criteria (PL056). `boundary_rule_correction`, broadened.
- `lexical_phraseology.numbers_dates_time`: partitive "one of" (PL054, PL075), noon/midnight (PL073), bare weekdays (PL074). `boundary_rule_correction`, broadened.
- `determiners.quantity_expressions`: another/other/otro excluded (definitional choice); every/each + time noun counts. `boundary_rule_correction`, narrowed.
- `pronouns.reflexive_constructions`: dative-of-interest clitics co-referent with the subject (PL008; me comí la pizza). `boundary_rule_correction`, broadened.
- `determiners.articles`: a in a few / a little / a bit of / a couple of is a quantifier, not an article. `boundary_rule_correction`, narrowed.
- `modality_mood.conditional_hypothetical`: would have + participle is outside the taxonomy for English as `habría ido` is for Spanish. `boundary_rule_correction`, narrowed.
- `prepositions.place_time_direction`: geographic-domain in, origin from, among as membership. `clarification`.

## A2 independent review: disposition

A2 (separate Sonnet 5.5 agent, definitions only) reported 2 blocking, 9 material and 8 minor findings on the draft. All blocking and material findings were accepted and fixed before the freeze (B1 scope of the controller/target sentence to gender_number_agreement; B2 and M9 frozen-formula test and unchanged inventory; M1 future_reference overlap; M2 reflexive relabelled as a broadening; M3 verb_governed relabelled as a broadening; M4 copula overlap text and non-finite forms; M5 conditional perfect; M6 participial adjectives and determiner-like words; M7 adjective migration labelling; M8 five gender_number_agreement tensions). Minor items m1 (flag rename is a clarification), m2 (quantity narrowing is a definitional choice), m3, m4, m5, m6, m7 and m8 were accepted. One assessment is not adopted as a status change: A2 rates `past_imperfective`, `person_number_agreement` and `subject_pronouns` "not equivalent for recommendation"; the taxonomy keeps `shared_with_defined_limitations` (the concept of the *label* is shared and form-based) but records `conditional` / `deferred` recommendation candidacy in `shared_subject_equivalence.csv` with A2's reasons, so that the disagreement is visible and corpus evidence decides.

## What G3 does not decide

Conceptual equivalence (this document), distributional equivalence (prevalence differences are structural, e.g. subject_pronouns es 15/50 vs en 33–34/50, and are not invalidating) and predictive equivalence (no evidence; not tested) are kept apart. Nothing in G3 establishes predictive transfer between SLAM and STAPLE.
