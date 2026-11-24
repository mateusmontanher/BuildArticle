# Independent pre-freeze review of taxonomy v2.1 (A2c) — AI-assisted, not human validation

Reviewer: a separate Claude Sonnet agent (definitions only; no corpus data or classifier output). Two rounds: the initial review (verdict FREEZE_AFTER_FIXES; 3 material findings M1-M3 and minor items) and a delta verification after the fixes (verdict FREEZE). Disposition: M1-M3, m1, m2, m3 (past_simple wording), m4, m5 (vocative bound and precedence), m6, m7 and m8 (corpus-like examples removed) were fixed before the freeze; the delta residuals (D4 example wording, D4 change type, D3 reason, vocative wording) were fixed at freeze. Not fixed, documented as known minor limitations: English 'Please' is outside the frozen inventory while Spanish 'Por favor' is inside it (A2b N12); the wording of global tense rule 23 does not mention English do-support (present_simple/past_simple boundaries do).

Export note: two quoted strings that are corpus prompts (reproduced by the reviewer from an earlier draft example) are replaced by '[corpus text removed]' in this exported copy; the local original stays in the restricted review folder.

---

## Round 1

# A2c: pre-freeze review of draft taxonomy errata v2.1

Scope: definitions only, from the six files in the brief. No code, corpus data or classifier output was used.

## 1. N1-N4

- **N1 PASS.** The exception is now "a closed list of whole strings, applied by exact membership and never extended by analogy", with ten strings. This removes the "noun slot is analysable" versus Buenos días/Buenas noches contradiction. Hasta mañana, Hola and Feliz cumpleaños are analysable. The old ¡Hola y adiós! example is replaced by "[corpus text removed] ... is analysable". Remaining: see m5.
- **N2 PASS for the taxonomy rule text.** "Widens nothing" is gone and the rule is a plain closed inventory. The history sentence in the Rationale is a problem, see M3.
- **N3 PASS for the two subject definitions.** Both now use the same co-reference test. object_pronouns do-not names "a me/te/se/nos/os token co-referent with the subject (... dative-of-interest ...)", so Me comí la pizza no longer gets two instructions. The new global rule is overbroad, see M1.
- **N4 PASS, conditional.** The baselines are now stated: "relative to v1 and v2 this subject is an identity ... relative to C0.6.3 it is a broadening". The v2 migration row ("identity ... preserve") and the concept "(be/ser/estar included)" support this. The quoted v1 wording cannot be checked from the allowed files. In v2 the Rationale's "historical text" is undefined, and v2 also uses "historical" for the v1 ID adjective_placement.

## 2. Section-3 inconsistencies

- **future_reference PASS.** Quote: "The label is assigned by this form: it records the construction, not whether the sentence refers to a time after the present." The criteria and Limitations are unchanged. See m4.
- **present_progressive PASS.** Quote: "the progressive construction ... it records the form, not whether the action is in progress". It agrees with the "even with a future time word" criterion.
- **past_simple PASS.** Quote: "the past marking sits on the verb itself or, in English do-support, on did". The "one-word" claim is gone and the did-support criterion agrees. See m3.
- **attributive_adjective PASS on resolution, defect on justification.** The English -thing/-one rule is now a "documented language-specific extension" and the Spanish criteria are not broadened. The stated reason is wrong, see M2.

## 3. Global versus subject rules: FAIL

- Global rule 26 reads: "a pronoun that is not co-referent with the subject counts only for pronouns.object_pronouns". Read literally, this sends subject pronouns, prepositional pronouns, passive or impersonal se (Se venden casas) and le/lo as articles to object_pronouns. That contradicts object_pronouns do-not ("subject pronouns; prepositional pronouns"), passive_voice Boundaries ("se-passives receive passive_voice"), and reflexive do-not ("Impersonal and passive se"). The subject-specific lists are right and the global sentence is not (M1).
- The two subject definitions are consistent with each other (reflexive_constructions Boundaries against object_pronouns Boundaries).
- Overlap rule: the global rule says "This is not suppression between labels". Token exclusivity is already carried by each criterion, so rule 22 is not breached.
- Exhaustiveness: object_pronouns EN do-not names "each other" but not "one another", which reflexive_constructions assigns (m2).

## 4. 38 subject IDs: PASS

Both taxonomies list the same 38 IDs, and the v2.1 migration has 38 rows. The counts {5, 13, 20} agree, and domains, applicability, recommendation and equivalence values match v2 row by row.

## 5. No unauthorized expansion: PASS

- There is no new, removed or merged category.
- The formulaic inventory is the explicit v2 inventory: ten strings, the same four same-family variants. No new suppression is added.
- The ES do-not lists are not widened.
- Behaviour narrows in two places: object_pronouns at the dative-of-interest edge, and Hola/adiós/Hasta mañana (see M3).

## 6. Previously valid decisions preserved: FAIL (minor)

Preserved:
- the gender_number_agreement rules;
- Spanish-only copula_selection;
- the ir a / be going to exclusion;
- raw multilabel annotation of universal categories;
- attributive_adjective outside recommendation;
- the narrow exception, which genuine inventory strings keep and productive constructions do not lose.

Lost without need: "les" from the object_pronouns ES assign list (m1). The per-subject "v1 ID" and "v2 change" fields were also dropped (m7).

## 7. Definitions and examples agree: PASS

- Every example obeys its rule: Se lo comió todo, Me comí la pizza, Ella me da el libro, Se lo dije, She hurt herself and called him, Good evening, and good night, [corpus text removed], Did you see the film?
- No example contradicts the closed inventory.
- The matrix "negative_examples" column mixes "negative for the label" (La sopa...) with "negative for suppression" (Feliz cumpleaños, Hasta mañana, which are positive formulas). This is an ambiguity, not a rule conflict (m6).
- Authorship: see m8.

## 8. No new contradictory equivalence claim: PASS

- No new equivalence is asserted.
- The D4 asymmetry is documented and not removed.
- present_progressive stays `shared_equivalent` and `candidate` while its Limitations say "learner difficulty differ". This was already true in v2 and the matrix limits the claim to the construction. No predictive claim is made.

## 9. Errata matrix honesty: FAIL

- **N2 row.** It says "The v2 and v2.1 classifier-visible rules are identical on the inventory and scope". The v2 text says ¡Hola y adiós! counts as "only formulas" and Hasta mañana is a "listed formula". Under v2.1 both are analysable, so the scope is not identical for those strings.
- **N1 row.** It says "inventory ... unchanged from v2", while its own reason says Hasta mañana, Hola and adiós are now "explicitly analysable". Both statements are true only if the inventory means the v2 list and not the v2 examples. The row should say so and flag the narrowing.
- **v1 history.** "v1 listed six opaque formulas" appears in the matrix and in the v2.1 Rationale. It is not checkable from v2 and sits uneasily with A2b M9 ("Mucho gusto, Nice to meet you and See you later are no longer suppressed"). That line implies an earlier set larger than six, so the net history may include removals as well as the four additions.
- **N4 row.** The baseline statement matches the v2 text, with the caveat in section 1.
- **Effect label.** D1-D4 use the effect label "form_definition_aligned", which is outside the v2 vocabulary (none/narrowed/broadened/boundary_adjusted) and does not say whether any qualifying set moves. Their `affects_model_inference=yes` is honest.
- **N3 reflexive row.** It says "qualifying set ... unchanged" but the migration marks it `boundary_adjusted`.

## New defects

### Blocking
None.

### Material
- **M1. Global rule 26 is overbroad.** Quote: "a pronoun that is not co-referent with the subject counts only for pronouns.object_pronouns". It overrides the subject-specific exclusions and the passive_voice boundary (see section 3).
- **M2. attributive_adjective justification is self-contradictory.** Quote: "the corresponding Spanish pattern with algo/alguien (algo interesante) is not assigned because its head is a pronoun, not a noun". The English extension also modifies a pronoun (something, someone), so the stated reason does not separate the languages. The ES do-not list also omits algo/alguien + adjective, though lists are exhaustive "for the exclusions they name", and the ES examples omit it. The honest reason is "kept as in frozen v2 to avoid forcing equivalence".
- **M3. Unverified history in distributable text.** The Rationale says "v1 listed six opaque formulas with an unspecified scope". Together with the N1/N2 matrix claims in section 9, this is not supportable from the files.

### Minor
- **m1.** "les" was dropped from the object_pronouns ES assign list ("... los, las, les, se (for le/les)" in v2) with no matrix note. The list is illustrative, so the effect is nil, but the loss is unannounced.
- **m2.** "one another" is missing from the object_pronouns EN do-not list.
- **m3.** The past_simple parenthetical "(have/had/haber)" narrows "compound form". The be of a passive or progressive (was built, Fue escrita) is then excluded only by the global rule, and past_simple do-not does not name it. Global rule 23 also says tense is never given to "the auxiliary of a periphrastic ... form" but does not mention the do-support exception (present_simple Boundaries and past_simple now count did).
- **m4.** future_reference calls will/shall a "future tense", while Boundaries says will is a modal auxiliary. The class (futuro simple, will, ir a, be going to) is still unified by function and delimited by a construction list. The matrix wording "equivalence is claimed for the future FORM" overstates formal sameness. "Listed future constructions" would be accurate.
- **m5.** Formulaic: "an optional vocative" is unbounded; a name or title is intended. For Buenos días, señor, the suppression silently overrides formal_informal_address, which treats "a vocative such as señor" as evidence, and the precedence is not stated. EN "Please" is not in the inventory while ES "Por favor" is, and this asymmetry is not documented.
- **m6.** The matrix "negative_examples" ambiguity and the effect-label issues from sections 7 and 9.
- **m7.** attributive_adjective Boundaries say the ID "is mapped to the historical ID in the migration matrix". The v2.1 matrix has only v2 and v2.1 IDs, so the pointer is dangling. The v1 ID field was dropped from every subject header.
- **m8.** Possible copying from the PL008 pattern the v2 matrix cites ("se había ganado, me comí"): "Ana no se había comprado nada", "Me comí la pizza", and the new "[corpus text removed]". They look author-written and adapted, but the researcher should confirm they are not learner text.

## Verdict

FREEZE_AFTER_FIXES. N1-N4 and the four section-3 items are substantively resolved, the 38 IDs are intact, and nothing is expanded or newly suppressed. The three material items are wording and honesty defects, not design defects. Exact fixes:

1. Rewrite the second clause of global rule 26 to "a pronoun token that meets the object_pronouns criteria and is not co-referent with the subject counts only for object_pronouns; subject, prepositional, article, passive and impersonal tokens are unaffected".
2. In attributive_adjective, replace the pronoun-head reason with "kept as in v2; broadening the Spanish criteria would force equivalence". Add "algo/alguien + adjective" to the ES do-not list.
3. Delete "v1 listed six opaque formulas" from the Rationale and the matrix unless verified against v1. Reword the N2 row to say that Hola, adiós and Hasta mañana are narrowed relative to the v2 examples. Reword the N1 row so "inventory unchanged" means the v2 list and not the v2 examples.
4. Restore "les", add "one another" to object_pronouns EN do-not, and fix the dangling migration pointer (m7).

m3-m6 and m8 are optional. If the researcher prefers a freeze without edits, record M1-M3 as known limitations. M1 is the only one that can change annotations.


---

## Round 2 (delta verification)

# A2c delta verdict on the v2.1 draft after fixes

Re-read: draft_v21 taxonomy, errata matrix and migration CSV. Definitions only.

## Fixes 1-5

1. **PASS (global pronoun-token rule).** The rule now reads "a pronoun token that meets the object_pronouns criteria and is not co-referent with the subject counts only for pronouns.object_pronouns (subject pronouns, prepositional pronouns, articles, passive se and impersonal se are unaffected by this rule)". M1 is resolved. It is consistent with the object_pronouns do-not list, reflexive_constructions do-not ("Passive se", "impersonal se") and the passive_voice boundary.
2. **PASS (attributive_adjective).** The justification is now "kept as in v2 ... which would force an equivalence the definitions do not support". The ES do-not list names "an adjective after algo/alguien/nada/nadie (algo interesante: documented asymmetry ...)". The ES negative example "Quiero algo interesante." is present. The change types match in the taxonomy and the migration CSV. M2 is resolved.
3. **PASS (formulaic_expressions).**
   - The v1 history is stated as six named strings with no whole-prompt scope, checked against the frozen v1 JSON.
   - The vocative is bounded ("a name or a title such as señor or Ana").
   - Precedence over formal_informal_address is stated.
   - The N1 row now says Hola, adiós and Hasta mañana are narrowed relative to the v2 examples.
   - The N2 row no longer says "identical".
   - The example ¡Hola y adiós! is analysable and agrees with the inventory.
   - M3 is resolved.
4. **PASS (object_pronouns).**
   - "les" is back in the ES assign list.
   - EN do-not now reads "reciprocal each other / one another".
   - The migration CSV carries the v1 ID column, and the taxonomy headers show "v1 ID".
5. **PASS (future_reference and past_simple).**
   - future_reference now says "listed future constructions", which removes the "future tense" overclaim.
   - past_simple now excludes "the auxiliary of a compound, passive or progressive form (have/had/haber, be)".
   - The matrix examples are author-written. I saw no corpus-like text.

## New defects introduced by the fixes

No blocking or material defects. Minor residuals:

- **D4 matrix boundary example.** It still reads "Quiero algo interesante. (Spanish: not assigned, pronoun head)". That is the reasoning M2 removed. Replace "pronoun head" with "documented v2 asymmetry".
- **D4 change_type.** The matrix column says `definition_clarification` only. The taxonomy and migration say `definition_clarification+boundary_rule_correction`. Align them.
- **D3 matrix.** The reason still says "Criteria unchanged; qualifying set unchanged". The concept now adds "passive or progressive ... be", which is not announced there. It matches global rule 23, so behaviour should not change. Add one clause to the reason, or name passive and progressive was/fue in the do-not lists.
- **Formulaic wording.** "receives formulaic_expressions only, which includes the vocative evidence for formal_informal_address" is awkward. Reword to "so the vocative does not yield formal_informal_address".
- **Carried over, unchanged from the A2c review.** "Please" is not in the EN inventory while "Por favor" is in the ES inventory, and this asymmetry is not stated.

## Verdict

**FREEZE.** M1-M3 are resolved, no new material defect appears, and the 38 IDs, domains, applicability and equivalence statuses are unchanged. The minor residuals are wording tidy-ups and can be fixed before or at freeze without re-review.
