# Resolution of N1-N4 (taxonomy v2.1)

## N1

- Affected subjects: lexical_phraseology.formulaic_expressions
- Original A2b text: **N1. formulaic_expressions: the new test and its examples contradict the inventory.**
- The Boundaries text says "Formulas with a person, tense, noun or pronoun slot are analysable", but the frozen family has a noun slot too (Buenos días / Buenas tardes / Buenas noches; Good morning / evening / night). Feliz cumpleaños and Buenos días are told apart only by the list, not by the test.
- The test cites "Hasta luego / Hasta mañana" as swapping "for another listed formula". Hasta mañana is not in the frozen inventory.
- "¡Hola y adiós!" is given as "only frozen formulas", but Hola and adiós are not in the inventory. The example violates its own rule.
- Effect: this is the only suppression rule, and annotators fall back on the list. The examples in the Boundaries text and in decision 8.5 are not applicable as written.
- Demonstrated problem: The suppression test and its examples contradict the inventory: 'noun slot is analysable' vs the frozen noun-slot family (Buenos días / Buenas noches / Good night); 'Hasta mañana' is cited as a listed formula but is not in the inventory; '¡Hola y adiós!' is given as 'only frozen formulas' although Hola and adiós are not in the inventory.
- Resolution: One closed inventory of ten whole strings applied by exact membership; every other conventional formula (with or without a verb or open slot, including Feliz cumpleaños, Hola, Hasta mañana) is analysable; contradictory examples removed; the v2 'productive-variation test' moved to the rationale as the justification for membership, not an operational test; ¡Hola y adiós! and Buenas tardes, señor given as boundary examples with the right outcome; the one-word cry stays a documented boundary case.
- Requires targeted validation: yes

## N2

- Affected subjects: lexical_phraseology.formulaic_expressions
- Original A2b text: **N2. formulaic_expressions: "widens nothing" misdescribes the change.**
- The Boundaries text says the exception "keeps the v1 inventory and widens nothing". The same text adds Buenas tardes, Buenas noches, Good evening and Good night to the frozen set.
- The matrix evidence says "the suppression set must not be widened", and the effect is only "boundary_adjusted". The decisions file correctly says "plus the same-family greeting variants".
- Effect: prompts consisting only of those four variants now lose their grammar labels. That is a widening of suppression and is not flagged as one.
- Demonstrated problem: 'keeps the v1 inventory and widens nothing' is false: v2 added Buenas tardes, Buenas noches, Good evening and Good night to the v1 six-string set (a widening of suppression) and restricted the scope to whole prompts; the matrix labelled it 'boundary_adjusted' and said the suppression set must not be widened.
- Resolution: The false sentence is removed from the model-visible text; the rationale and the migration matrix now state: v2 widened the v1 six-string inventory by four same-family strings and narrowed the scope to whole prompts, v2.1 keeps both G3 decisions. No behaviour is changed to make the old statement true.
- Requires targeted validation: yes

## N3

- Affected subjects: pronouns.reflexive_constructions pronouns.object_pronouns
- Original A2b text: **N3. reflexive_constructions and object_pronouns: the overlap is stated in only one place.**
- The Boundaries text says a dative-of-interest clitic gets "reflexive_constructions only, not object_pronouns".
- object_pronouns is unchanged: its ES assign list includes me/te/se/nos before the verb, and its do-not list names only "reflexive or reciprocal". Global rule 19 says do-not lists are exhaustive, and rule 22 says overlap is legitimate and never suppressed.
- Effect: Me comí la pizza gets two incompatible instructions, and the object_pronouns matrix row says "none".
- Demonstrated problem: The overlap is stated only in a reflexive_constructions boundary sentence; object_pronouns still assigned me/te/se/nos before the verb and excluded only 'reflexive or reciprocal'; global rule 'do-not lists are exhaustive' makes Me comí la pizza receive two incompatible instructions.
- Resolution: Token-level co-reference criterion stated identically in reflexive_constructions (assign, do-not, boundaries), object_pronouns (assign, do-not, boundaries), English criteria and one global rule; both labels may co-occur when the prompt contains both kinds of token; no mutual exclusivity between labels.
- Requires targeted validation: yes

## N4

- Affected subjects: tense_aspect.present_simple
- Original A2b text: **N4. present_simple: the matrix label may misdescribe the copula change.**
- The matrix says "clarification / none / identity: v1 label sets are valid v2 label sets".
- The Rationale says "The historical text excluded copulas here ... so copulas count in all three simple tenses".
- If the v1 text excluded copulas, this is a broadening. Decision 8.3 says "preserve". The v1 text cannot be checked from the allowed files, but the two statements cannot both be right.
- Demonstrated problem: The v2 migration row says 'identity: v1 label sets are valid v2 label sets' while the rationale says 'the historical text excluded copulas here': two different baselines (v1 vs the older C0.6.3 text) were named without saying which.
- Resolution: Documentation correction only: the v2.1 rationale and migration row name both baselines (identity relative to v1 and v2; broadening relative to C0.6.3). The classifier-visible text of present_simple is byte-identical to v2.
- Requires targeted validation: no (documentation only)
