# Shared taxonomy `c064-shared-es-en-v2.1`

Schema `c064-shared-taxonomy-schema-v2.1`; derived from `c064-shared-es-en-v2` (immutable, unchanged); 38 subjects in 11 domains; validation status: `provisional_ai_reviewed_not_expert_validated` (AI-assisted review, not expert linguistic validation).

Equivalence status counts: {"language_specific": 5, "shared_equivalent": 13, "shared_with_defined_limitations": 20}.

Evidence basis: The only evidence is the original exercise prompt in the stated language. Translations, reference answers, student answers, intended difficulty and pedagogical purpose are never evidence.

## Language-specific rules

- A language-specific subject is offered only to prompts of its language; it is rejected by the validator for any other language.
- Language-specific and requires_revision subjects stay in the raw annotation vocabulary but are not recommendation candidates.
- Spanish-only subjects: modality_mood.subjunctive, noun_phrase.gender_number_agreement, pronouns.formal_informal_address, prepositions.preposition_article_contraction, verb_forms.copula_selection.
- The same sentence meaning does not guarantee the same label set; equivalence is judged per subject concept, never by full-set equality.
- No subject is assigned because of the likely translation; Spanish null subjects and English zero articles/zero relatives are absences and are not labelled.

## Global rules

- Lists after 'Assign when' are illustrative, not exhaustive: assign any member of the same grammatical class that meets the shared concept. Lists after 'Do NOT assign when' are exhaustive for the exclusions they name.
- Missing accents, punctuation or capitalization: decide by the single most plausible reading of the whole prompt in its language (como/cómo, que/qué, esta/está, tu/tú, si/sí, el/él). If two readings remain equally plausible, do not assign labels that depend on the contested reading. Never resolve it with a translation or a reference answer.
- A prompt may be a fragment or contain several sentences. Assign every label whose observable criterion occurs anywhere in the prompt text; a fragment receives only labels that need no verb.
- Overlap between subjects is legitimate multilabel overlap: do not suppress a valid label because another also applies, and never suppress a label because the structure is frequent or pedagogically important. The only suppression exception is the frozen-opaque-formula rule of formulaic_expressions; it applies only to the words of a prompt that is entirely such a formula.
- Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modal verbs and never to the auxiliary of a periphrastic or compound form, whose evidence belongs to the construction it builds.
- Not covered by any subject (so no label): pluperfect, future perfect and conditional perfect forms (había comido, will have finished, habría ido), and any phenomenon not listed in a subject's criteria.
- Form labels (tense, person/number agreement, plural, gender/number concord) are decided from the morphology of words that are in the prompt, never from the likely meaning, the time reading or a translation of the sentence. For noun_phrase.gender_number_agreement the controller and the agreeing modifier must both be in the evidence; verb_forms.person_number_agreement needs only the inflected finite verb (a null subject is acceptable). The sentence-function test for abre/come (a command is imperative) is the one place where function, not form, decides.
- Pronoun tokens are judged one at a time and in the prompt's own language: a me/te/se/nos/os or -self/each other token that is co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest) counts only for pronouns.reflexive_constructions, and a pronoun token that meets the object_pronouns criteria and is not co-referent with the subject counts only for pronouns.object_pronouns (subject pronouns, prepositional pronouns, articles, passive se and impersonal se are unaffected by this rule). One token never counts for both, but one prompt may contain both kinds of token and then receives both labels (Se lo comió todo: dative-of-interest se plus object lo; She hurt herself and called him). This is not suppression between labels: the overlap rule above still applies to every other pair. The translation of a clitic into the other language is never evidence.

## tense_aspect - Tense and aspect

Verb forms in the prompt that locate an event in time or mark how it unfolds.

### `tense_aspect.present_simple` - Simple present
- Status: `shared_with_defined_limitations`; recommendation: `deferred_pending_corpus_support`; languages: es, en; v1 ID: `tense_aspect.present_simple`; v2.1 change: documentation_correction (effect on qualifying set vs v2: documentation_only)
- Shared concept: A finite lexical or copular verb (be/ser/estar included) is conjugated in the simple present indicative. Modal verbs and the auxiliary of a periphrastic or compound form are excluded: their evidence belongs to the construction they build. The label records the verb form, not the time reading (habit, state, schedule or ongoing action), and never depends on how the sentence would be translated.
- ES assign when: A finite lexical or copular verb in the presente de indicativo (como, vive, tenemos, quiere, es, está), regular, irregular or stem-changing, including reflexive verbs (me levanto).
- ES do not assign when: The only present verb is haber as auxiliary, existential hay, or a modal/periphrasis (poder, deber, tener que, hay que); the estar of estar + gerundio; the ir of ir a + infinitive; any past, future, imperative or subjunctive form. A tú imperative that coincides with the 3sg present (abre, come) is an imperative when it is a command.
- EN assign when: A finite lexical or copular verb in the simple present: base form (they live), third-person -s (she eats), am/is/are as copula (she is tall) or do-support with a lexical verb (does he work?, we do not know). Lexical have/has counts.
- EN do not assign when: The only present verb is existential there is, have as perfect auxiliary, a modal (can, must, have to) or the be of a progressive or passive; any past, will-future or imperative form (a base-form command is imperative).
- ES examples +: Mi hermana trabaja en un banco. | ¿Quieres un café? | Ella es alta.; -: Estoy leyendo un libro. | Ayer comimos pizza. | Tienes que estudiar.
- EN examples +: My sister works in a bank. | Do you want a coffee? | She is tall.; -: I am reading a book. | We ate pizza yesterday. | You must study.
- Boundaries: Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modals and never to the auxiliary of a periphrasis or compound form. Puedo cantar / I can sing, Tengo que estudiar / Tuvo que estudiar: modal_verbs only. A finite copula in the present (es, está, soy, is, am, are) is a verb in the simple present and counts: the label does not require a non-copular verb. Distinguish four cases: finite copula (assign: Ella es alta; Él está cansado; She is tall), auxiliary of a progressive, perfect or passive (do not assign: Estoy leyendo; Ha comido; She is being helped), modal (do not assign) and future periphrasis ir a / be going to (do not assign). The tense is decided by the verb form in the prompt (morphology), never by the meaning of the sentence: Mañana viajo / I leave tomorrow count because the form is a simple present; a sentence whose only be is the auxiliary of a progressive does not. Querer, saber, tener, gustar and want, like, know are lexical verbs and count. Do-support with a lexical verb (does he work?, we do not know) counts as the simple present of that verb. Possessive have got (I have got a car) receives no tense label: a documented gap.
- Rationale: Form-based in both languages. Spanish presente also covers ongoing and near-future readings that English expresses with other forms, so the label records the verb form only. Copulas: the historical C0.6.3 presence text excluded copulas here but included be in past_simple; review A2 required one uniform rule, so copulas count in all three simple tenses and modals in none. The G2 taxonomy v1, v2 and v2.1 all count finite copulas (v1 already did, via 'be/ser/estar included'): relative to v1 and v2 this subject is an identity, relative to C0.6.3 it is a broadening.
- Limitations: Time reading is not distinguished; modal-only prompts get no tense label; near-universal in both languages (expected). Whether this subject is eligible for recommendation is decided only after full-corpus annotation.

### `tense_aspect.present_progressive` - Present progressive
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `tense_aspect.present_progressive`; v2.1 change: limited_semantic_alignment (effect on qualifying set vs v2: form_definition_aligned)
- Shared concept: A present-tense form of the auxiliary estar/be followed by a gerund/-ing form of a lexical verb (the progressive construction). The label is assigned by this construction: it records the form, not whether the action is in progress.
- ES assign when: estar in the present indicative + gerundio (estoy comiendo, están trabajando).
- ES do not assign when: A plain present even when the meaning is ongoing (Como ahora); ir a + infinitive; seguir/continuar + gerundio (infinitive_gerund_complements); estar + gerundio in a past tense (past_imperfective).
- EN assign when: am/is/are (also 'm, 's, 're) + V-ing (I am eating, they're working), affirmative, negative or interrogative, even with a future time word.
- EN do not assign when: A plain present; was/were + V-ing (past_imperfective); be going to + infinitive (future_reference); an -ing form after another verb (I enjoy swimming); a gerund used as a noun; an -ing word that is an adjective (the movie is interesting, she is charming); be + gerund as predicate (my hobby is swimming).
- ES examples +: Estamos esperando el autobús. | ¿Qué estás haciendo?; -: Espero el autobús ahora. | Estaba durmiendo.
- EN examples +: We are waiting for the bus. | What are you doing?; -: I wait for the bus. | He was sleeping.
- Boundaries: Spanish present-tense sentences with an ongoing reading are not progressive; only the overt estar + gerundio construction counts. English be + V-ing counts even with a future time word (I am leaving tomorrow): the construction, not the in-progress reading, is the evidence.
- Rationale: Same periphrastic construction in both languages; observable by form.
- Limitations: Form equivalence only: usage and learner difficulty differ (the English progressive is obligatory for actions in progress, the Spanish present is the normal choice).

### `tense_aspect.past_simple` - Simple past (perfective past)
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `tense_aspect.past_simple`; v2.1 change: limited_semantic_alignment (effect on qualifying set vs v2: form_definition_aligned)
- Shared concept: A finite lexical or copular verb in a simple past-tense form that is not itself marked as imperfective: the past marking sits on the verb itself or, in English do-support, on did. Spanish: pretérito indefinido. English: simple past, whatever its reading (completed event, state or habit). Modals and the auxiliary of a compound, passive or progressive form (have/had/haber, be) are excluded. Decided by the form in the source prompt only, never by how the sentence would be translated.
- ES assign when: pretérito indefinido / perfecto simple of any verb, regular or irregular (comí, fue, tuvieron, estuve).
- ES do not assign when: pretérito imperfecto (comía, estaba: past_imperfective); pretérito perfecto compuesto (he comido: present_perfect); pluscuamperfecto (había comido); a modal in the indefinido (tuvo que, pudo: modal_verbs only); a present form with a past time word.
- EN assign when: The simple past form of any verb, including be (was/were), irregular pasts (went, had) and did-support (did not go, did you see?).
- EN do not assign when: used to + infinitive and was/were + V-ing (past_imperfective); have/has + participle (present_perfect); had + participle; habitual would; modals (had to: modal_verbs only); a present form with a past time word.
- ES examples +: Ayer compré un libro. | Fuimos al cine el sábado.; -: Yo compraba libros cada semana. | He comprado un libro.
- EN examples +: Yesterday I bought a book. | She was tired last night.; -: I used to buy books every week. | I have bought a book.
- Boundaries: English simple past is aspectually unmarked: 'When I was young I lived in Madrid' receives past_simple only, because the form, not the habitual reading, is the evidence. Spanish indefinido of ser/estar (fue, estuve) counts; imperfecto (era, estaba) does not. English did-support (Did you see the film? I did not go) counts: the past marking sits on did, which is a separate word but the only past form of that verb group.
- Rationale: Both languages have a simple past, but English has no morphological perfective/imperfective split, so only the form is compared.
- Limitations: English simple past is a superset of the Spanish indefinido (it also covers readings that Spanish expresses with the imperfecto); counts are not comparable across languages and practice recommendations must not be transferred between languages on this ID alone.

### `tense_aspect.past_imperfective` - Imperfective past (habitual or ongoing past)
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `tense_aspect.past_imperfective`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A past-tense form that explicitly marks an ongoing, habitual or background situation rather than a completed unit. Spanish: pretérito imperfecto of a lexical verb or copula. English: was/were + V-ing or used to + infinitive. Decided by the form only, never by how the sentence would be translated.
- ES assign when: pretérito imperfecto de indicativo (comía, estaba, vivíamos, era, íbamos).
- ES do not assign when: indefinido (comí, fue); perfecto compuesto; the imperfecto of a modal (podía, debía: modal_verbs only) or of ir in iba a + infinitive (future_reference); any non-past form.
- EN assign when: was/were + V-ing (past progressive) or used to + infinitive.
- EN do not assign when: A simple past without these markers, even when the reading is habitual or ongoing; habitual would; was/were going to + infinitive (future_reference); present forms.
- ES examples +: Ella estaba cansada. | Cuando era niño, jugaba en el parque.; -: Ella llegó al mediodía.
- EN examples +: She was sleeping when I called. | We used to play in the park.; -: She arrived at noon. | When I was young I lived in Madrid.
- Boundaries: Spanish imperfecto of ser/estar (era, estaba) counts; the label follows the form in the source prompt, whatever a translation would use.
- Rationale: Same concept (explicit imperfective-past marking) with different mechanisms: one inflection in Spanish, two periphrases in English.
- Limitations: Spanish imperfecto is far more frequent and unmarked than the English periphrases; apparent prevalence differences are partly structural.

### `tense_aspect.present_perfect` - Present perfect
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `tense_aspect.present_perfect`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: The present tense of the auxiliary have/haber plus a past participle.
- ES assign when: haber in the present (he, has, ha, hemos, habéis, han) + participio (he comido, ha llegado, ¿has visto?).
- ES do not assign when: indefinido; pluscuamperfecto (había comido); haber de/haber que; tener + participio.
- EN assign when: have/has/'ve/'s + past participle (I have eaten, she has gone), affirmative, negative or interrogative; has been + V-ing counts.
- EN do not assign when: had + participle; have to / have got to as obligation; have got meaning possession (I have got a car); causative have + object + participle (I have my car washed); 's = is (he's tired); lexical have (I have a car); simple past.
- ES examples +: Ella ha visitado Roma. | ¿Has comido ya?; -: Ella visitó Roma. | Había comido antes.
- EN examples +: She has visited Rome. | Have you eaten yet?; -: She visited Rome. | I had eaten before.
- Boundaries: -
- Rationale: Identical auxiliary + participle construction in both languages.
- Limitations: Form equivalence only: the alternation between perfecto compuesto and indefinido differs by Spanish variety and from the English present perfect.

### `tense_aspect.future_reference` - Future reference
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `tense_aspect.future_reference`; v2.1 change: limited_semantic_alignment (effect on qualifying set vs v2: form_definition_aligned)
- Shared concept: A verb form built with one of the listed future constructions: the Spanish futuro simple, English will/shall + base verb, or a future periphrasis (ir a + infinitive; be going to + infinitive). The label is assigned by this construction: it records the form, not whether the sentence refers to a time after the present.
- ES assign when: futuro simple (comeré, iremos, será) or ir a + infinitive in any tense (voy a comer, van a venir, iba a llamarte).
- ES do not assign when: Present tense with a future time word (Mañana viajo); ir a meaning movement to a place (Voy a la tienda); ir as the infinitive complement of another verb or motion + purpose infinitive (Quiero ir a nadar; Voy a la playa a nadar); subjunctive in future contexts.
- EN assign when: will/'ll/won't + base verb, shall + base verb, or be going to + infinitive (also was/were going to).
- EN do not assign when: Present or present progressive with a future time word; would; be going to meaning movement (I am going to the shop); go as the infinitive complement of another verb or motion + purpose infinitive (I want to go swimming; I am going to the beach to swim).
- ES examples +: Mañana viajaré a Lima. | Van a venir el lunes.; -: Mañana viajo a Lima. | Voy a la escuela.
- EN examples +: I will travel to Lima tomorrow. | We are going to eat out.; -: I travel to Lima tomorrow. | I am going to school.
- Boundaries: will is excluded from modal_verbs by a scoping decision (that label covers ability, permission, obligation, advice and possibility), not because will is not a modal auxiliary. ir a / be going to + infinitive is an auxiliary periphrasis, not a main verb that takes a complement. Assignment is by form: a futuro simple, will/shall or ir a / be going to + infinitive is assigned whatever its reading (conjectural Serán las tres, volitional or request will in Will you help me?, hortative vamos a); a present form with a future time word is not assigned.
- Rationale: Both languages have a synthetic or auxiliary future and a going-to periphrasis; observable by form.
- Limitations: The label records the future form: conjectural futuro (Serán las tres), volitional or request will (Will you help?) and hortative vamos a are assigned by form. Form equivalence only; usage differs.

## modality_mood - Modality and mood

Modal verbs, imperatives, conditional forms and (Spanish) subjunctive forms in the prompt.

### `modality_mood.modal_verbs` - Modal verbs
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `modality_mood.modal_verbs`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A modal verb or modal periphrasis expressing ability, permission, obligation, necessity, advice or possibility.
- ES assign when: poder, deber (de), tener que + infinitive, or hay que + infinitive, in any tense (puedes, debería, tengo que, tuvo que, hay que).
- ES do not assign when: querer, saber, desear, necesitar, preferir + infinitive (lexical verbs: infinitive_gerund_complements); ir a; estar + gerundio.
- EN assign when: can, could, may, might, must, should, ought to, have to, had to, have got to, be able to.
- EN do not assign when: will and would (future_reference, conditional_hypothetical); want to, need to, like to (lexical verbs); be going to.
- ES examples +: Puedes sentarte aquí. | Tienes que estudiar más.; -: Quiero comer ahora.
- EN examples +: You can sit here. | You have to study more.; -: I want to eat now.
- Boundaries: Spanish 'podría/debería' (conditional of a modal) receives modal_verbs and, by form, conditional_hypothetical; English 'could/should' receives modal_verbs only. A modal receives no tense label. need to / necesitar are lexical in both languages.
- Rationale: Same semantic concept realised by a closed class of auxiliaries in English and lexical verbs/periphrases in Spanish.
- Limitations: Membership lists differ at the edges (be able to, hay que, deber de); lexical-vs-modal boundary is a listed rule, not a syntactic test.

### `modality_mood.imperative` - Imperative
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `modality_mood.imperative`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A verb in the imperative used as a command, instruction or direct request, affirmative or negative. Hortative first-person plural forms are not assigned.
- ES assign when: Imperative forms for tú, usted, ustedes, vosotros (ven, abre, pase, coman) and negative commands whose morphology is subjunctive (no abras, no hables).
- ES do not assign when: A polite question (¿Podrías abrir?); an infinitive instruction (No fumar); subjunctive in a subordinate clause (Quiero que vengas); hortative vamos; que + subjunctive wishes or third-person commands (Que pase), which are subjunctive.
- EN assign when: A base-form verb used as a command or request (Open the door, Please sit down), Don't + base verb, and Let me / let him + verb (let's does not count).
- EN do not assign when: Could you...? requests; declaratives; let's + verb; subjunctive-like 'I suggest he go'.
- ES examples +: Abre la puerta. | No abras la ventana.; -: ¿Puedes abrir la puerta? | Espero que abras la puerta.
- EN examples +: Open the door. | Don't open the window.; -: Can you open the door? | I hope you open the door.
- Boundaries: Negative Spanish commands are imperative, never subjunctive. A tú imperative can coincide in form with the 3sg present (abre, come) and an English imperative with the base present: sentence function decides, a command is imperative only.
- Rationale: Commands are observable by verb form and sentence type in both languages.
- Limitations: -

### `modality_mood.conditional_hypothetical` - Conditional and hypothetical meaning
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `modality_mood.conditional_hypothetical`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A conditional verb form (Spanish condicional simple; English would/'d) or an explicit conditional if/si clause, assigned by form whether or not the meaning is hypothetical.
- ES assign when: condicional simple (comería, sería, me gustaría, podrías) or a si-clause with its verb (si llueve, si tuviera tiempo).
- ES do not assign when: cuando/mientras temporal clauses with no si; si introducing an indirect yes/no question (No sé si viene); imperfecto used for politeness (quería); futuro.
- EN assign when: would/'d/wouldn't + base verb (I would like tea, would you help?), or an if-clause (if it rains, if I were you).
- EN do not assign when: when/while clauses; could/might without would or if; will-future; whether or if introducing an indirect yes/no question (I wonder if he comes; Ask if he is here); would have + participle (conditional perfect: uncovered, like Spanish habría ido), although an if-clause in the same sentence still counts.
- ES examples +: Me gustaría un té. | Si llueve, nos quedamos en casa.; -: Cuando llueve, nos quedamos en casa. | Quiero un té.
- EN examples +: I would like some tea. | If it rains, we stay home.; -: When it rains, we stay home. | I want some tea.
- Boundaries: Polite conditional forms (me gustaría, I would like) count: the label records the form, not a hypothetical meaning. Spanish 'podrías' (conditional form) counts while English 'could' alone does not; this asymmetry is documented, not corrected. would is labelled by form, including habitual would and future-in-the-past would (Dijo que vendría; He said he would come).
- Rationale: The if-clause is directly shared; the conditional form is morphological in Spanish and periphrastic (would) in English.
- Limitations: Politeness conditionals inflate prevalence in request sentences; could/podría asymmetry.

### `modality_mood.subjunctive` - Subjunctive mood
- Status: `language_specific`; recommendation: `not_candidate`; languages: es; v1 ID: `modality_mood.subjunctive`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A verb in the subjunctive mood. In this taxonomy the label exists for Spanish only.
- ES assign when: A present, imperfect, present-perfect or pluperfect subjunctive form, governed or independent (quiero que vengas, espero que llueva, ojalá llueva, quizás venga, cuando llegues, para que entiendas, si tuviera tiempo, si hubiera sabido).
- ES do not assign when: Indicative forms; imperatives, including negative and formal commands (no abras, abra); infinitives.
- EN assign when: Not applicable: this label is never assigned to English prompts.
- EN do not assign when: Not assigned to English by a scoping decision: English subjunctives are marginal, formulaic or optional and are not a productive learner category; were in an if-clause is already covered by conditional_hypothetical.
- ES examples +: Espero que ella venga. | Quiero que me ayudes.; -: No abras la ventana. | Creo que ella viene.
- EN examples +: -; -: I suggest that he go. | If I were you, I would wait.
- Boundaries: The same morphology is imperative in commands and subjunctive in governed clauses.
- Rationale: Spanish has a productive, morphologically distinct subjunctive; English has no counterpart that a learner prompt exposes. Reusing the ID for English would claim an equivalence that does not exist.
- Limitations: Spanish-only; absent from the English label vocabulary.

## verb_forms - Verb agreement and verb selection

Overt person/number inflection of verbs and copulas/auxiliaries in the prompt.

### `verb_forms.person_number_agreement` - Subject-verb person and number agreement
- Status: `shared_with_defined_limitations`; recommendation: `deferred_pending_corpus_support`; languages: es, en; v1 ID: `verb_forms.person_number_agreement`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A finite verb form whose inflection overtly marks the person and/or number of its subject.
- ES assign when: Any finite non-imperative verb with a person/number ending, lexical, copular or auxiliary (como, comes, eran, hemos, es).
- ES do not assign when: Infinitives, gerunds, participles, imperatives, and invariable hay.
- EN assign when: Overt agreement only: third-person singular -s/-es/has/does/is, am/are, was/were (she works, he has, I am, they were).
- EN do not assign when: Zero-marked forms (I work, they work, we went); modals; infinitives; participles.
- ES examples +: Mis padres viven aquí. | Tú hablas inglés.; -: Tomar café por la mañana. | Buenos días.
- EN examples +: My mother sleeps. | They were happy.; -: They walked home. | She can swim.
- Boundaries: Spanish prompts with a finite verb nearly always qualify; English prompts qualify only when an overt agreement form occurs.
- Rationale: The concept (overt subject-verb agreement marking) is shared; its observability differs strongly between a rich-inflection and a poor-inflection language.
- Limitations: Near-universal in Spanish and sparse in English, so prevalence is mostly typological; recommendation eligibility must be decided after classification.

### `verb_forms.copula_selection` - Copula selection (ser/estar)
- Status: `language_specific`; recommendation: `not_candidate`; languages: es; v1 ID: `verb_forms.copula_auxiliary_selection`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A copular verb drawn from a set of competing copulas. The ser/estar contrast exists in Spanish and has no English counterpart (single copula be), so no shared concept is established; in this taxonomy the label exists for Spanish only. It records a copular ser/estar, not the presence of auxiliary verbs and not verb morphology in general.
- ES assign when: ser or estar functioning as a copula, i.e. as the linking verb of a predicate (adjective, noun, locative or prepositional phrase, resultative participle): es alta, está cansada, son médicos, estamos en casa, está cerrada (state), fue un error.
- ES do not assign when: estar + gerundio (estar is an auxiliary: present_progressive); haber + participio (perfect auxiliary: present_perfect); ser + participio as eventive passive (Fue escrita por Ana: passive_voice); existential hay; tener, ir, quedar and every other verb; ser/estar that occurs only inside an opaque formula.
- EN assign when: Not applicable: this label is never assigned to English prompts.
- EN do not assign when: English copular be is never assigned: English has a single copula, so there is no competing set.
- ES examples +: Ella está cansada. | Mi hermano es médico. | La puerta está cerrada. | Quiero ser médico.; -: Ella está leyendo. | Hemos llegado temprano. | Ella tiene hambre. | Hay pan en la mesa.
- EN examples +: -; -: She is tired. | We have arrived early.
- Boundaries: The concept is selection between copular constructions (ser/estar). estar + gerundio, haber + participio and ser + participio (eventive passive) are auxiliary constructions; where this taxonomy has a label for them (present_progressive, present_perfect, passive_voice) that label carries the evidence, and they are never assigned here. Progressive or perfect forms outside those labels (estuvo durmiendo) are a documented gap, not a copula. A copular ser/estar usually co-occurs with a tense, mood or future/conditional label chosen by its form (es, fue, era, será, sería, sea); this is legitimate multilabel overlap. Non-finite copular ser/estar (Quiero ser médico; siendo amable) is a copula and counts. This is not an auxiliary-presence label and the taxonomy defines no shared auxiliary-presence label.
- Rationale: G3 adjudication: the G2 label mixed copular selection (ser/estar), auxiliary presence (estar progressive, haber perfect, ser passive) and verb morphology. The label is narrowed to the Spanish ser/estar copula and renamed so the ID no longer claims auxiliary selection; no auxiliary-presence label is introduced.
- Limitations: Spanish-only and excluded from the shared recommendation vocabulary. Presence of copular ser/estar does not show that the sentence is a pedagogical ser/estar contrast.

## noun_phrase - Noun phrase morphology and structure

Plural marking, attributive adjectives, degree constructions and (Spanish) gender concord in the prompt.

### `noun_phrase.gender_number_agreement` - Gender and number agreement in the noun phrase
- Status: `language_specific`; recommendation: `not_candidate`; languages: es; v1 ID: `noun_phrase.gender_number_agreement`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: Overt gender and/or number concord between a controller (a noun, or a pronoun whose gender/number is overt) and a modifier that inflects to match it. In this taxonomy the label exists for Spanish only.
- ES assign when: A modifier whose own form overtly marks gender and/or number and agrees with its controller: (1) an attributive adjective or participle with an inflected form (casas blancas, un gato negro, niños cansados; the apocopated masculine buen/mal in buen consejo also marks gender), including the plural of an invariable adjective (casas grandes); (2) a demonstrative, a gender/number-varying possessive (nuestra casa, mis amigos, tus métodos), a quantifier (algunos libros, muchas casas, todos los días) or a numeral that varies in gender (doscientas casas, veintiuna casas) whose form marks the gender or number of its noun; (3) a predicate adjective, participle or stressed possessive after a copular verb (ser, estar, parecer, quedar, ponerse, sentirse) whose inflected form agrees with an overt subject noun or pronoun (La casa es blanca; Ella está sola; Ellas están cansadas; El vestido es mío). The evidence must contain the controller and the agreeing modifier (two evidence items are allowed).
- ES do not assign when: An article + noun with no other agreeing modifier (los libros: articles); a modifier with no overt gender/number form in the prompt: singular mi/tu/su, un/una (articles), numerals with no gender variation (cuatro, tres), invariable adjectives in the singular (grande, fácil, verde) and adverbs (demasiado, muy, solo = 'only'); a gendered noun alone (la mesa), a plural noun alone (libros) or a predicate noun (Mi vecina es profesora); subject-verb agreement (person_number_agreement); clitic pronouns.
- EN assign when: Not applicable: this label is never assigned to English prompts.
- EN do not assign when: English has no noun gender; the this/these and that/those number contrast is covered by demonstratives.
- ES examples +: Mis amigas españolas llegan hoy. | Las casas blancas son bonitas. | La casa es blanca. | Aquel coche rojo es rápido. | Tengo varios amigos en Lima. | Ella está sola.; -: Los libros están aquí. | El niño come. | Mi hermano come pan. | El problema es muy fácil. | Ella tiene un coche.
- EN examples +: -; -: The white houses are pretty.
- Boundaries: Article-only concord (los libros) is left to determiners.articles; predicate-adjective and participle concord with an overt controller counts. The presence of a gendered noun alone never establishes concord, and a plural form alone does not either: a modifier must overtly show the gender or number in the prompt (esta mañana, mis hermanos, todos los lunes count; mi casa, su coche, muy fácil, tres libros do not). Predicate nouns inflected for the referent's gender (Mi vecina es profesora) are lexical gender choice, not modifier concord: not assigned. Intensifier mismo/misma agreeing with a tonic pronoun whose gender is not overt (Hazlo por ti mismo) is a documented boundary case: do not assign. Compound-tense participles (habían comido) are invariable parts of the verb form and are not concord evidence.
- Rationale: G3 adjudication: explicit inclusion and exclusion rules replace the G2 wording ('inflecting possessive/demonstrative/quantifier') that left the overt-marking requirement implicit and produced the 6/15 split between passes. Spanish-only; not a shared recommendation subject.
- Limitations: Spanish-only. Any remaining instability affects the raw Spanish annotation index only and not the shared recommendation vocabulary. Boundary cases (mismo with a tonic pronoun, apocopated forms) stay uncertain.

### `noun_phrase.plural_formation` - Plural noun formation
- Status: `shared_equivalent`; recommendation: `deferred_pending_corpus_support`; languages: es, en; v1 ID: `noun_phrase.plural_formation`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A noun overtly marked as plural by an inflectional ending or an irregular plural stem.
- ES assign when: A plural noun in -s/-es (casas, ciudades, lápices, canciones).
- ES do not assign when: A plural shown only by the determiner with an invariable noun (los lunes); uncountable nouns; plural pronouns or verbs. Plurale tantum nouns in -s (gafas, vacaciones) count.
- EN assign when: A plural noun in -s/-es/-ies or an irregular plural (cats, boxes, children, men, mice).
- EN do not assign when: Uncountable nouns; singular nouns ending in -s (news, bus); plural by agreement only (sheep, people, police); plural pronouns; third-person -s verbs; possessive 's. Plurale tantum nouns in -s (scissors) count.
- ES examples +: Los niños leen libros.; -: El niño lee un libro.
- EN examples +: The children read books.; -: The child reads a book. | The news is good.
- Boundaries: -
- Rationale: Overt noun plural marking is directly observable and conceptually identical.
- Limitations: -

### `noun_phrase.attributive_adjective` - Attributive adjective (presence; position not evaluated)
- Status: `shared_with_defined_limitations`; recommendation: `not_candidate`; languages: es, en; v1 ID: `noun_phrase.adjective_placement`; v2.1 change: definition_clarification, boundary_rule_correction (effect on qualifying set vs v2: boundary_adjusted)
- Shared concept: An attributive adjective modifying a noun inside a noun phrase. English additionally assigns, as a documented language-specific extension kept from v2, an adjective that follows an indefinite pronoun in -thing/-one (something interesting, someone special). Spanish does not assign the corresponding pattern with algo/alguien/nada/nadie (algo interesante): the asymmetry is kept as in v2 instead of being removed by broadening the Spanish criteria, which would force an equivalence the definitions do not support.
- ES assign when: An adjective, including an adjectival participle, directly modifying a noun, before or after it (casa blanca, un buen amigo, gran ciudad, una ventana rota, la puerta cerrada).
- ES do not assign when: A predicate adjective after a copula; a participle in a verb form; an adjective used as a noun (los ricos); an adjective after algo/alguien/nada/nadie (algo interesante: documented asymmetry with English something interesting); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (muchos, otro, mismo, último, primer, mi, ese).
- EN assign when: An adjective before a noun, including participial adjectives (a yellow umbrella, the old man, an interesting book, a broken window), or after -thing/-one (something interesting).
- EN do not assign when: A predicate adjective (The house is big); a participle in a verb form; a noun used as a modifier (apple pie); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (many, other, same, last, first, my, this).
- ES examples +: Tengo una casa blanca. | Es un buen amigo.; -: La casa es blanca. | Quiero algo interesante.
- EN examples +: I have a white house. | He is a good friend.; -: The house is white.
- Boundaries: The label records the presence of an attributive adjective, not a position difficulty. The historical ID adjective_placement named placement while its C0.6.3 presence definition and the G2 criteria already measured presence; this ID names what is measured and is mapped to the historical ID in the migration matrix. Asymmetry kept as in v2: English something interesting is assigned, Spanish algo interesante is not. The difference is documented, not removed, because broadening the Spanish criteria would force an equivalence that the definitions do not support. Counts of this subject are not comparable across languages on that pattern.
- Rationale: The shared concept (an attributive adjective inside a noun phrase) is equivalent across the two languages, but the historical learning concept (placement) is not measured and presence alone has no established pedagogical interpretation. Renamed so the ID and the measured concept agree; kept in the raw annotation index and excluded from the shared recommendation set until corpus-level evidence exists.
- Limitations: Not evidence of adjective-placement difficulty in either language. Frequent in both languages; excluded from recommendation because of interpretability, not because of frequency.

### `noun_phrase.comparison_degree` - Comparatives and superlatives
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `noun_phrase.comparison_degree`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A comparative, superlative or equative construction.
- ES assign when: más/menos ... que, tan/tanto ... como, el/la/los/las más/menos + adjective, mejor, peor, mayor, menor in a comparison.
- ES do not assign when: Intensifiers muy, demasiado and -ísimo; más/menos as a quantifier with no comparison (¿Quieres más café?, Quiero menos azúcar).
- EN assign when: -er/more ... (than), -est/most, less/least, as ... as, better/best, worse/worst.
- EN do not assign when: very, too, so; more/most/less as a quantifier with no comparison (one more coffee, Most people like tea, less sugar).
- ES examples +: Ella es más alta que su hermano. | Es la ciudad más grande.; -: Ella es muy alta.
- EN examples +: She is taller than her brother. | It is the biggest city.; -: She is very tall.
- Boundaries: -
- Rationale: Same constructions with equivalent markers.
- Limitations: -

## determiners - Determiners and quantity

Articles, possessive and demonstrative determiners and indefinite quantifiers in the prompt.

### `determiners.articles` - Articles
- Status: `shared_with_defined_limitations`; recommendation: `deferred_pending_corpus_support`; languages: es, en; v1 ID: `determiners.articles`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: An overt definite or indefinite article. Zero-article uses are absences and cannot be evidenced.
- ES assign when: el/la/los/las/un/una/unos/unas as free-standing words; the el inside al/del (a + el, de + el) also counts.
- ES do not assign when: lo/la/los/las as clitic pronouns before or after a verb (Los veo); neuter lo + adjective (lo bueno); possessives and demonstratives; un/una used as the numeral 'one' (numbers_dates_time); un poco de (quantity_expressions); zero article.
- EN assign when: a/an/the.
- EN do not assign when: Possessives and demonstratives; a in a lot of, a few, a little, a bit of, a couple of (quantity_expressions); zero article.
- ES examples +: El perro come la carne. | Tengo una idea. | Voy al mercado.; -: Mi perro come carne. | Los veo.
- EN examples +: The dog eats the meat. | I have an idea.; -: My dog eats meat.
- Boundaries: Spanish articles carry gender and number; English articles do not. Only the article's presence is recorded. al/del receive both articles and preposition_article_contraction; articles inside clock-time and date expressions (Son las tres, el cinco de mayo) are labelled normally.
- Rationale: Article presence is directly shared. The historical 'choice including zero article' is not representable by an evidence span.
- Limitations: Zero-article uses are not captured; the label is expected to be near-universal.

### `determiners.possessives` - Possessive determiners
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `determiners.possessives`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A possessive determiner accompanying a noun.
- ES assign when: mi(s), tu(s), su(s), nuestro/a(s), vuestro/a(s) before a noun, or a postposed possessive with a noun (un amigo mío).
- ES do not assign when: A possessive pronoun standing alone (el mío); possession expressed by de (el libro de Ana).
- EN assign when: my, your, his, her, its, our, their before a noun.
- EN do not assign when: Possessive pronouns (mine, theirs); the 's genitive.
- ES examples +: Mi madre trabaja aquí.; -: Este libro es mío. | El libro de Ana está aquí.
- EN examples +: My mother works here.; -: This book is mine. | Ana's book is here.
- Boundaries: -
- Rationale: Directly observable determiner class in both languages.
- Limitations: -

### `determiners.demonstratives` - Demonstrative determiners
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `determiners.demonstratives`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A demonstrative determiner directly accompanying a noun.
- ES assign when: este/esta/estos/estas, ese/esa/esos/esas, aquel/aquella/aquellos/aquellas + noun.
- ES do not assign when: Neuter pronouns esto/eso/aquello; a demonstrative pronoun standing alone (Quiero este).
- EN assign when: this/that/these/those + noun.
- EN do not assign when: A demonstrative used as a pronoun (That is mine; Who is that?).
- ES examples +: Esta casa es grande.; -: Eso es verdad.
- EN examples +: This house is big.; -: That is true.
- Boundaries: Spanish has a three-way distance contrast, English two-way; the label is the same.
- Rationale: Identical syntactic category.
- Limitations: -

### `determiners.quantity_expressions` - Indefinite quantity expressions
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `determiners.quantity_expressions`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: An indefinite quantifier before a noun.
- ES assign when: mucho(s)/mucha(s), poco(s), algunos/algunas, varios, bastante(s), demasiado(s), todos/todas, cada + noun.
- ES do not assign when: Exact numerals (numbers_dates_time); muy; an adverbial mucho/poco/bastante/demasiado modifying a verb or adjective (Trabaja mucho, Come poco); otro/otra (addition or contrast, not quantity).
- EN assign when: some, any, many, much, few, a few, little, a lot of, lots of, several, plenty of, enough, all, every, each + noun.
- EN do not assign when: Exact numerals; an adverbial a lot/much modifying a verb (He works a lot); no + noun (negative_polarity_words); another/other (addition or contrast, not quantity).
- ES examples +: Tenemos muchos amigos.; -: Ella trabaja mucho.
- EN examples +: We have many friends.; -: She works a lot.
- Boundaries: every/each/cada and todos + a time noun (every Friday, cada lunes, todos los días) are distributive quantifiers and count. another/other/otro mark an additional or different item, not an amount: not assigned (definitional choice, documented as a boundary rule).
- Rationale: Same class of nominal quantifiers.
- Limitations: -

## pronouns - Pronouns and address

Subject, object and reflexive pronouns and (Spanish) second-person address forms in the prompt.

### `pronouns.subject_pronouns` - Subject pronouns
- Status: `shared_with_defined_limitations`; recommendation: `deferred_pending_corpus_support`; languages: es, en; v1 ID: `pronouns.subject_pronouns`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: An overt personal pronoun functioning as the subject of a clause.
- ES assign when: yo, tú, vos, usted(es), él, ella, nosotros/as, vosotros/as, ellos/ellas expressed as subject (Yo como pan; Ella vive aquí).
- ES do not assign when: A null-subject clause (Como pan): the omitted subject is not evidence; object, reflexive and prepositional pronouns; noun subjects.
- EN assign when: I, you, he, she, it, we, they as subject, including expletive it, which is assigned by form (It is raining).
- EN do not assign when: Noun subjects; object pronouns (me, him); imperatives with no subject; relative who.
- ES examples +: Yo trabajo aquí. | ¿Dónde vive usted?; -: Trabajo aquí. | Mi hermano trabaja aquí.
- EN examples +: I work here. | It is raining.; -: My brother works here. | Come here.
- Boundaries: English requires an overt subject; Spanish uses it for emphasis or contrast, so the same meaning can legitimately differ in presence.
- Rationale: Same category (overt subject pronoun) with different obligatoriness and function; the classic non-equivalent pair of translated sentences.
- Limitations: Presence is obligatory in English and marked in Spanish; null subjects cannot be evidenced; expected to be near-universal in English.

### `pronouns.object_pronouns` - Object pronouns and clitics
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `pronouns.object_pronouns`; v2.1 change: boundary_rule_correction, evidence_rule_correction (effect on qualifying set vs v2: boundary_adjusted)
- Shared concept: A personal pronoun functioning as the direct or indirect object of a verb.
- ES assign when: Clitics me, te, lo, la, le, nos, os, los, las, les, se (for le/les) before the verb or attached to it (me ayuda, dámelo, ayudarlo) that are not co-referent with the subject.
- ES do not assign when: A me/te/se/nos/os token co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest: reflexive_constructions); lo/la/los/las as articles; subject pronouns; prepositional pronouns (a mí, para ti).
- EN assign when: me, you, him, her, it, us, them as verb objects (She sees him; give me the book).
- EN do not assign when: Reflexive -self forms and reciprocal each other / one another (reflexive_constructions); subject pronouns; pronouns after a preposition (for him).
- ES examples +: Ella me da el libro. | No lo veo. | Se lo comió todo.; -: Me lavo las manos. | Es para ti. | Me comí la pizza.
- EN examples +: She gives me the book. | I do not see him. | She hurt herself and called him.; -: I wash myself. | It is for him.
- Boundaries: The object pronoun of a preposition is excluded in both languages for symmetry. Judge each pronoun token on its own and in the prompt's language only. A token co-referent with the subject belongs to reflexive_constructions and is not counted here; a token that is not co-referent counts here and not as a reflexive (me in Ella me da el libro, lo in No lo veo, se standing for le/les in Se lo dije, him in She called him). One prompt may contain both kinds of token and then receives both labels (Se lo comió todo; She hurt herself and called him).
- Rationale: Same function, different mechanism: preverbal or enclitic clitics versus free post-verbal pronouns.
- Limitations: Clitic doubling and leísmo have no English counterpart.

### `pronouns.reflexive_constructions` - Reflexive and pronominal verbs
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `pronouns.reflexive_constructions`; v2.1 change: boundary_rule_correction, evidence_rule_correction (effect on qualifying set vs v2: boundary_adjusted)
- Shared concept: A clitic or -self/-selves/reciprocal pronoun co-referent with the subject; Spanish also lexically pronominal verbs (arrepentirse, irse), assigned by form.
- ES assign when: A verb with a reflexive, reciprocal, pronominal or dative-of-interest clitic me/te/se/nos/os that is co-referent with the subject (me llamo, se levanta, nos vemos, lavarse, se arrepiente, Ana no se había comprado nada, Me comí la pizza).
- ES do not assign when: Passive se (Se venden casas: passive_voice); impersonal se with no patient (Se vive bien aquí: no label); any object clitic that is not co-referent with the subject (le, lo, la, and me/te/nos in Ella me da el libro: object_pronouns).
- EN assign when: A reflexive pronoun in -self/-selves (He hurt himself, Enjoy yourself) or reciprocal each other/one another.
- EN do not assign when: Intensive -self in apposition (I did it myself); object pronouns.
- ES examples +: Me llamo Ana. | Ellos se ven cada día. | Se lo comió todo.; -: Se venden casas.
- EN examples +: He hurt himself. | They see each other every day.; -: I did it myself. | He hurt me.
- Boundaries: Many Spanish pronominal verbs (levantarse, llamarse) have no reflexive form in English; presence is judged in the source prompt only. Judge each clitic token on its own. A clitic me/te/se/nos/os co-referent with the subject counts here, also when it is a dative-of-interest clitic (Ana no se había comprado nada; Me comí la pizza), and then it is not counted as an object pronoun. A different token of the same prompt that is not co-referent with the subject (lo in Se lo comió todo) is judged under object_pronouns, so one prompt can receive both labels. Impersonal and passive se still do not count. English has no dative-of-interest clitic; judge -self/-selves and each other in the English prompt only. A prompt that contains both a reflexive and a non-co-referent object pronoun receives both labels (She hurt herself and called him).
- Rationale: The concept (pronoun co-referent with the subject) is shared; Spanish pronominal verbs are far more productive.
- Limitations: Spanish se with non-reflexive meanings (arrepentirse) is included; English prevalence is much lower.

### `pronouns.formal_informal_address` - Formal and informal address
- Status: `language_specific`; recommendation: `not_candidate`; languages: es; v1 ID: `pronouns.formal_informal_address`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A second-person singular address form of the tú/vos vs usted contrast. In this taxonomy the label exists for Spanish only.
- ES assign when: A second-person singular form from the tú/vos vs usted contrast: pronoun, verb ending, addressed possessive, tú-form clitic (te) or prepositional pronoun (ti, contigo), or a command addressed to one person (tienes, usted tiene, tu casa, te levantas, ven, siéntate, dime, venga, siéntese). The tú clitics te/ti/contigo are exclusively second-person singular informal forms, so they are overt evidence on their own. usted/su is assigned only with overt evidence in the prompt (usted, a vocative such as señor, or a formal command form such as venga, siéntese when the prompt is a command); a bare 3sg verb, su or the clitics le/lo/la/se alone are not assigned because they are shared with third-person forms.
- ES do not assign when: First- or third-person statements; clearly plural address (ustedes, vosotros); generic uno.
- EN assign when: Not applicable: this label is never assigned to English prompts.
- EN do not assign when: English you does not encode a formal/informal contrast; titles (Mr., sir) are not address forms of this label.
- ES examples +: ¿Dónde vives? | ¿Dónde vive usted? | Siéntate aquí. | Dime la verdad.; -: Ella vive aquí. | Ustedes viven aquí.
- EN examples +: -; -: Where do you live?
- Boundaries: Any tú-form verb ending (vives, tienes), tú-form clitic (te, ti) or tú imperative (ven, siéntate, dime) counts as informal address even without an overt tú.
- Rationale: The G2 criteria listed pronouns, verb endings and addressed possessives but not tú clitics or enclitic imperatives, so an unambiguous informal address (an enclitic tú imperative) was missed by the classifier twice. Evidence rule extended; the shared concept is unchanged.
- Limitations: Spanish-only.

## prepositions - Prepositions

Prepositions of place, time and direction, governed prepositions and (Spanish) al/del contractions.

### `prepositions.place_time_direction` - Prepositions of place, time and direction
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `prepositions.place_time_direction`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A preposition expressing spatial location, movement/direction or time.
- ES assign when: en, a (movement or time), de/desde (origin or time), hasta, entre, sobre, bajo, para (destination or deadline), por (through, during), hacia, durante, tras, ante and locutions (cerca de, delante de, al lado de) with a spatial or temporal meaning.
- ES do not assign when: A preposition required by the verb (pensar en, soñar con: verb_governed); personal a (Veo a María); a/de/para that only introduce an infinitive.
- EN assign when: in, on, at, to (direction), from, into, onto, through, across, near, next to, in front of, by (place or deadline), for (duration), under, over, behind, between, before/after (time), until, since, during with a spatial or temporal meaning.
- EN do not assign when: Governed prepositions (depend on, listen to); the infinitive marker to; agent by; partitive of.
- ES examples +: Vivo en Madrid. | Llego a las ocho.; -: Sueño con ella. | Veo a María.
- EN examples +: I live in Madrid. | I arrive at eight.; -: I dream about her. | I want to eat.
- Boundaries: in/en + a geographic place counts even when the phrase restricts a comparison or superlative (the tallest building in the city, the best school in the country). from/de/desde marking the origin of a motion or origin verb (She comes from Chile, Vengo de Chile) is spatial and counts. among/entre in the sense of group membership or ranking (among the best schools) is not spatial, temporal or directional by itself.
- Rationale: Same semantic class with different inventories.
- Limitations: -

### `prepositions.verb_governed` - Verb-governed prepositions
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `prepositions.verb_governed`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A preposition required by a verb, adjective or noun, with no independent spatial or temporal meaning.
- ES assign when: A governed preposition: soñar con, pensar en, depender de, acordarse de, tratar de, ayudar a + infinitive, preocuparse por, cansado de, interesado en; a preposition selected by a noun (miedo a la oscuridad, la respuesta a la pregunta); a recipient a (Doy el libro a María).
- ES do not assign when: A preposition of place or time; personal a introducing a human direct object (Veo a María, Ayudo a mi madre).
- EN assign when: A governed preposition: depend on, listen to, look at, wait for, think about, afraid of, interested in; a preposition selected by a noun (a solution to the problem, an answer to the question, an invitation to the party); a recipient to (give it to him).
- EN do not assign when: A preposition of place or time; the infinitive marker to; phrasal-verb particles (give up, look up).
- ES examples +: Ella sueña con viajar. | Dependo de mi familia.; -: El gato está sobre el sofá.
- EN examples +: I depend on my family. | She listens to music.; -: The cat is on the sofa. | He gave up.
- Boundaries: Separating a governed preposition from a spatial one needs a lexical judgement; uncertain cases are not assigned. Empezar a / acabar de / tratar de + infinitive may receive both verb_governed and infinitive_gerund_complements (legitimate multilabel overlap).
- Rationale: Lexical government exists in both languages but the governed pairs differ and the boundary with spatial prepositions is fuzzy.
- Limitations: Lexically driven; low expected reliability at the boundary. Spanish labels the governed linker of verb periphrases (empezar a + infinitive); the English infinitive marker to is never labelled.

### `prepositions.preposition_article_contraction` - Preposition and article contraction
- Status: `language_specific`; recommendation: `not_candidate`; languages: es; v1 ID: `prepositions.preposition_article_contraction`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A contracted preposition + definite-article form. In this taxonomy the label exists for Spanish only.
- ES assign when: al (a + el) and del (de + el).
- ES do not assign when: a la, de la, a los, de los (no fusion); a preposition followed by a noun with no article.
- EN assign when: Not applicable: this label is never assigned to English prompts.
- EN do not assign when: English has no preposition-article contraction.
- ES examples +: Voy al mercado. | El libro del niño.; -: Voy a la escuela.
- EN examples +: -; -: I go to the market.
- Boundaries: -
- Rationale: Obligatory al/del fusion is a Spanish phenomenon.
- Limitations: Spanish-only.

## negation - Negation

Clause negation operators and negative words in the prompt.

### `negation.sentential_negation` - Sentential negation
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `negation.sentential_negation`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A negation operator that negates the clause.
- ES assign when: no before the verb (No tengo dinero; No quiero ir) or negating a non-finite verb inside a clause (Es mejor no ir).
- ES do not assign when: Interjection, answer or tag no (No, gracias; Creo que no; ¿no?); a negative word alone (nadie, nunca: negative_polarity_words).
- EN assign when: not/n't with do-support, be, have or a modal (I do not have money, She isn't here, We can't go), or not negating a non-finite verb (Try not to be late).
- EN do not assign when: A negative word alone (nobody, never, no + noun); the answer or contrast particle no/not (No, thanks; not him); lexical negatives (impossible).
- ES examples +: No tengo dinero. | Ella no vive aquí.; -: No, gracias. | Nadie vive aquí.
- EN examples +: I do not have money. | She isn't here.; -: No, thanks. | Nobody lives here.
- Boundaries: A sentence such as No veo a nadie receives both this label (no) and negative_polarity_words (nadie).
- Rationale: The canonical example of conceptual equality with different surface mechanisms: Spanish preverbal no, English do-support + not.
- Limitations: -

### `negation.negative_polarity_words` - Negative words and double negation
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `negation.negative_polarity_words`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A negative pronoun, determiner, adverb or conjunction.
- ES assign when: nadie, nada, nunca, jamás, ninguno/ningún/ninguna, tampoco, ni ... ni (including with a preverbal no: negative concord).
- ES do not assign when: Plain no; lexically negative words (imposible, infeliz).
- EN assign when: nobody, no one, nothing, never, none, nowhere, neither, nor, no + noun (no money, no friends).
- EN do not assign when: Plain not/n't; lexically negative words (impossible, unhappy).
- ES examples +: No veo a nadie. | Nunca como carne.; -: No como carne. | Es imposible.
- EN examples +: I see nobody. | I never eat meat.; -: I do not eat meat. | It is impossible.
- Boundaries: No + noun in English (I have no money) counts here, not as sentential_negation, because no operator not/n't is present.
- Rationale: The word class is shared; negative concord is standard in Spanish and non-standard in English.
- Limitations: Double negation as a phenomenon is Spanish-only; presence is the only comparable fact.

## questions - Questions

Direct interrogative sentences (wh- and yes/no) in the prompt.

### `questions.wh_questions` - Wh- questions
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `questions.wh_questions`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A direct question introduced by an interrogative word.
- ES assign when: qué, quién(es), dónde, cuándo, cómo, por qué, cuál(es), cuánto/a/os/as as the interrogative of a direct question, also after a preposition (¿De dónde eres?, ¿A qué hora llegas?).
- ES do not assign when: Yes/no questions; a direct yes/no question that merely embeds a wh- clause (¿Sabes dónde vive?: yes_no_questions only); indirect questions (No sé dónde vive); relative uses; exclamatives (¡Qué bonito!).
- EN assign when: what, where, who, whom, whose, when, why, how, which, how many/much opening a direct question, also after a preposition (At what time...?, Where are you from?).
- EN do not assign when: Yes/no questions; a direct yes/no question that merely embeds a wh- clause (Do you know where he lives?: yes_no_questions only); indirect questions (I know where he lives); relative pronouns; exclamatives (What a day!).
- ES examples +: ¿Dónde vives? | ¿Qué quieres comer?; -: No sé dónde vive. | ¿Vives aquí?
- EN examples +: Where do you live? | What do you want to eat?; -: I know where he lives. | Do you live here?
- Boundaries: Prompts may lack question marks or capitalization; the interrogative word and sentence type decide.
- Rationale: Same sentence type and word class.
- Limitations: -

### `questions.yes_no_questions` - Yes/no questions
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `questions.yes_no_questions`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A direct question expecting yes or no that is not introduced by an interrogative word.
- ES assign when: A direct yes/no question: declarative order marked by ¿...? (¿Tú vienes?) or verb-subject inversion (¿Vive ella aquí?, ¿Tienes hambre?); also a direct yes/no question that embeds a wh- clause (¿Sabes dónde vive?).
- ES do not assign when: Wh- questions; declaratives; a bare tag (..., ¿verdad?); alternative questions with o (¿Quieres té o café?); indirect questions (No sé si viene).
- EN assign when: Subject-auxiliary inversion or do-support in a question (Do you like tea?, Is she here?, Can you swim?, Do you know where he lives?); a declarative with a question mark (You are coming?); a full clause with a tag (You like tea, don't you?).
- EN do not assign when: Wh- questions; a bare tag; alternative questions with or (Do you want tea or coffee?); indirect questions (I wonder if he comes); do-support in a command (Do not touch).
- ES examples +: ¿Tienes hambre?; -: ¿Dónde está el coche? | Tienes hambre.
- EN examples +: Do you have a car?; -: Where is the car? | You have a car.
- Boundaries: Without punctuation, a Spanish yes/no question has no formal marker; evidence is restricted to what the prompt shows.
- Rationale: Same sentence type; English is marked by inversion/do-support, Spanish mainly by punctuation and intonation.
- Limitations: Weak formal marking in Spanish when punctuation is missing.

## clause_structure - Clause structure and linking

Connectors, relative clauses, verb complements, existentials and passives in the prompt.

### `clause_structure.connectors` - Clause connectors
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `clause_structure.connectors`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A coordinating or subordinating connector joining two clauses that each have their own verb.
- ES assign when: y/e, pero, o, sino, porque, ya que, aunque, cuando, mientras, si, así que, para que, hasta que, antes de que joining two clauses; conjunctive adverbs (sin embargo, por eso) only when they join two clauses in one sentence.
- ES do not assign when: Coordination of nouns, adjectives or phrases (sal y pimienta); relative que; complementizer que after a verb of saying/thinking (Creo que viene); si or an interrogative word introducing an indirect question (No sé si viene); prepositional use (hasta las ocho).
- EN assign when: and, but, or, yet, because, although, when, while, if, so, as, before, after, until, since, unless joining two clauses; conjunctive adverbs (however, therefore) only when they join two clauses in one sentence.
- EN do not assign when: Coordination of nouns or phrases (salt and pepper); that as complementizer; relative pronouns; if/whether or a wh- word introducing an indirect question (I wonder if he comes); so as an intensifier; before/after/since as prepositions (before dinner).
- ES examples +: Ella duerme y él trabaja. | Salgo porque llueve poco.; -: Sal y pimienta. | Creo que viene.
- EN examples +: She sleeps and he works. | I go out because it rains little.; -: Salt and pepper. | I think that he comes.
- Boundaries: Coordinated finite predicates with their own verb count (She opened the letter and left); coordinated infinitives, participles, gerunds, adjectives or nouns do not.
- Rationale: Inventories differ, but the concept of linking two clauses is shared; complementizer cases need an explicit exclusion.
- Limitations: Boundary with complementizers and relatives; if/si also trigger conditional_hypothetical.

### `clause_structure.relative_clauses` - Relative clauses
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `clause_structure.relative_clauses`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A clause introduced by an overt relativizer that modifies a noun.
- ES assign when: que, quien(es), donde, cuyo, el cual modifying a noun (La mujer que vive aquí; el lugar donde nací).
- ES do not assign when: Interrogative qué/dónde; complementizer que (Creo que viene); comparative que (más alto que); free relatives (Lo que quiero es dormir).
- EN assign when: who, whom, whose, which, that, where, when modifying a noun (the woman who lives here; the book that I read).
- EN do not assign when: Interrogative use; complementizer that (I think that he left); zero relatives with no overt relativizer (the book I read); free relatives (What I need is sleep); reduced relatives (the man standing there).
- ES examples +: La mujer que vive aquí es mi tía.; -: Creo que viene.
- EN examples +: The woman who lives here is my aunt.; -: I think that he comes. | The book I read was good.
- Boundaries: English zero relatives are intentionally not assigned; this under-detection is a documented limitation.
- Rationale: Same construction, but English allows a relativizer-less form that has no span anchor.
- Limitations: English zero relatives are missed by design.

### `clause_structure.infinitive_gerund_complements` - Infinitive and gerund complements
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `clause_structure.infinitive_gerund_complements`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A non-modal main verb whose complement is an infinitive or a gerund/-ing form.
- ES assign when: querer, necesitar, desear, saber, gustar, preferir, pensar, esperar, decidir + infinitive; empezar a, acabar de, dejar de, tratar de + infinitive; seguir/continuar + gerundio; gustar/encantar + infinitive (Me gusta bailar: counted by listing although the infinitive is formally the subject); dejar/hacer + infinitive (Déjame ir).
- ES do not assign when: Modal periphrases (poder, deber, tener que, hay que: modal_verbs); ir a + infinitive (future_reference); estar + gerundio; haber + participle; adjunct infinitives (antes de salir); adjective/noun + infinitive (fácil de hacer, listo para salir); infinitive as subject other than the listed gustar-type verbs.
- EN assign when: want, need, like, love, prefer, decide, try, hope, start, begin, stop, keep, finish, enjoy + to-infinitive or -ing; let/make/help + object + bare infinitive (Let him go); want/ask/tell + object + to-infinitive (I want him to come).
- EN do not assign when: Modals and have to; be going to; am/is + V-ing; purpose infinitives (I came to help); adjective/noun + infinitive (easy to do, time to go); gerund as subject.
- ES examples +: Quiero comer pizza. | Ella sigue trabajando. | Quiero ir a nadar.; -: Puedo comer pizza. | Voy a comer pizza. | Estoy comiendo pizza. | Voy a la playa a nadar.
- EN examples +: I want to eat pizza. | She keeps working. | I want to go swimming.; -: I can eat pizza. | I am going to eat pizza. | I am eating pizza. | I am going to the beach to swim.
- Boundaries: ir a / be going to + infinitive as a future periphrasis is an auxiliary periphrasis (like tener que), not a verb that takes a complement: it is assigned to future_reference only (Voy a comer; I am going to eat). Movement ir/go with an explicit destination or motion reading followed by a purpose infinitive (Voy a la playa a nadar; I am going to the beach to swim) is a purpose adjunct, not a complement: not assigned. The test is the governing verb, not the word ir/go: when ir/go is itself the infinitive complement of a listed verb (Quiero ir a nadar; I want to go swimming), the pattern is querer/want + infinitive and is assigned.
- Rationale: Closes decision 8.2 without changing which prompts qualify: the exclusion of the future periphrasis is preserved and movement and complement readings are separated with examples.
- Limitations: Verb-class membership is a list, not a syntactic test; the ir a decision is closed on conceptual grounds.

### `clause_structure.existential_constructions` - Existential constructions
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `clause_structure.existential_constructions`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A dedicated existential construction that asserts the existence or presence of something.
- ES assign when: Any form of impersonal haber (hay, había, habrá, habría, hubo, ha habido, haya).
- ES do not assign when: Locational estar (El banco está cerca); tener for possession; hay que / haber de + infinitive (modal_verbs).
- EN assign when: there is/are/was/were/'s/will be/has been/seems to be ... (There is a café nearby; Is there a bank here?).
- EN do not assign when: Locational sentences (The bank is nearby); lexical have; deictic here is/there it is.
- ES examples +: Hay un café cerca de aquí.; -: El café está cerca. | Tengo dos hermanos.
- EN examples +: There is a café near here.; -: The café is near here. | I have two brothers.
- Boundaries: -
- Rationale: Dedicated, directly observable construction in both languages (hay / there is).
- Limitations: -

### `clause_structure.passive_voice` - Passive voice
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `clause_structure.passive_voice`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A passive construction in which the patient or theme is the grammatical subject.
- ES assign when: ser + participio (La casa fue construida por Pedro) or the reflexive passive: se + 3rd-person verb with a patient noun (Se venden zapatos; Se habla español).
- ES do not assign when: estar + participio as a resulting state (La puerta está cerrada); ser + participle used as a plain adjective with no agent or event reading (Es aburrido, Es casado); impersonal se with no patient (Se vive bien aquí); participles in perfect tenses; active sentences.
- EN assign when: be + past participle (The house was built by Pedro; Spanish is spoken here) or the get-passive (He got fired).
- EN do not assign when: have + participle; stative be + adjectival participle with no event reading (The door is closed, I am tired, She is married); get + adjective (get tired, get married, get lost); active sentences.
- ES examples +: La casa fue construida en 1990. | Se venden zapatos.; -: La puerta está cerrada. | Es aburrido. | Ellos han comido.
- EN examples +: The house was built in 1990. | Shoes are sold here.; -: The door is closed. | She is married. | They have eaten.
- Boundaries: Spanish se-passives receive passive_voice and not reflexive_constructions.
- Rationale: Both languages have a be-passive; Spanish additionally uses a se-passive, which English renders with an actual passive.
- Limitations: Eventive vs stative participles can be ambiguous; se-passive vs impersonal se is a judgement call.

## lexical_phraseology - Fixed phrases, numbers and time

Conventional expressions and number, date, price and clock-time forms in the prompt.

### `lexical_phraseology.formulaic_expressions` - Formulaic expressions
- Status: `shared_with_defined_limitations`; recommendation: `candidate_with_limitations`; languages: es, en; v1 ID: `lexical_phraseology.formulaic_expressions`; v2.1 change: boundary_rule_correction, documentation_correction (effect on qualifying set vs v2: boundary_adjusted)
- Shared concept: The prompt is, or contains as a separable utterance, a conventional social formula or an opaque idiom whose form is not built word by word. A politeness marker integrated into a request (please, por favor inside a sentence) is not a formula.
- ES assign when: Greetings, farewells, thanks, apologies, wishes, fixed phrases and opaque idioms (Buenos días, De nada, Por favor, Mucho gusto, Lo siento, Hasta luego, Feliz cumpleaños, tomar el pelo).
- ES do not assign when: A compositional sentence with ordinary words; free collocations; fixed light-verb collocations (tener hambre, hace frío); please/por favor inside a sentence.
- EN assign when: Greetings, farewells, thanks, apologies, wishes, fixed phrases and opaque idioms (Good morning, You're welcome, Please, Nice to meet you, I'm sorry, See you later, Happy birthday, kick the bucket).
- EN do not assign when: A compositional sentence with ordinary words; free collocations; fixed light-verb collocations (have a cold, make a mistake); please inside a sentence.
- ES examples +: Buenas noches. | De nada. | Hasta luego.; -: La sopa está caliente.
- EN examples +: Good night. | You're welcome. | See you later.; -: The soup is hot.
- Boundaries: Borderline fixed collocations are not assigned. Opaque-formula exception (the only suppression rule in this taxonomy): a prompt whose words all belong to the closed inventory below receives formulaic_expressions and no other label. The inventory is a closed list of whole strings, applied by exact membership and never extended by analogy. Spanish: Por favor, De nada, Hasta luego, Buenos días, Buenas tardes, Buenas noches. English: Good morning, Good evening, Good night, You're welcome. Every other conventional formula is analysable: it receives formulaic_expressions and also keeps every normal grammar label. This holds for formulas with a verb, a person or tense slot or an open slot (Me llamo Ana, Lo siento, Mucho gusto, How are you?, I'm sorry, Nice to meet you, See you later) and equally for formulas without a verb that are not in the inventory (Feliz cumpleaños, Hola, Gracias, Hasta mañana, Happy birthday, Hello, Thank you). Being a formula never suppresses; only membership in the inventory does. A formula inside a larger sentence suppresses nothing: in Dile buenos días a tu madre or Say good morning to her the grammar labels of the whole sentence are assigned. A prompt made only of inventory strings, with an optional vocative (a name or a title such as señor or Ana), a coordinating y/and and punctuation (Buenos días, señor; Buenas noches y hasta luego; Good morning, and good night), is still 'only formulas' and receives formulaic_expressions only, so the vocative does not yield formal_informal_address; any other word keeps its labels, so ¡Hola y adiós! (Hola and adiós are not inventory strings) is analysable. Suppression is never a pedagogical-importance veto. Single-word cries and interjections (¡Socorro!, Help!) are a documented boundary case: they may be marked uncertain by a reviewer and are not resolved by a rule.
- Rationale: The concept (conventional formula) is shared; the exception to the no-suppression rule is a closed inventory applied by exact membership. Why these strings are frozen (justification, not an operational test): a learner cannot give them a different person, tense or number, or replace a word, and keep the meaning, so grammar labels would record structure that is not computed. History (errata N2, checked against the frozen v1 JSON, boundary_conditions of this subject): v1 names six fully opaque formulas (Por favor, De nada, Hasta luego, Buenos días, Good morning, You're welcome) without restricting the rule to whole prompts; v2 widened that inventory by four same-family greeting variants (Buenas tardes, Buenas noches, Good evening, Good night) and restricted the suppression to prompts that consist only of inventory strings; v2.1 keeps both decisions. The English exclusion list contains no Spanish examples.
- Limitations: Idiom boundary is subjective; the set of formulas differs per language; one-word cries are unresolved.

### `lexical_phraseology.numbers_dates_time` - Numbers, dates and clock time
- Status: `shared_equivalent`; recommendation: `candidate`; languages: es, en; v1 ID: `lexical_phraseology.numbers_dates_time`; v2.1 change: none (effect on qualifying set vs v2: none)
- Shared concept: A cardinal or ordinal numeral, date, price or clock-time expression.
- ES assign when: Numerals (dos, veinte, primero), dates (el cinco de mayo), years, mil, fractions, prices (diez euros), clock times (Son las tres), digits; weekday/month names only as part of a dated expression.
- ES do not assign when: un/una as the indefinite article (Un perro corre; articles); indefinite quantifiers (mucho); primero as a discourse adverb (Primero, abre el libro).
- EN assign when: Numerals (two, twenty, first), dates (May fifth), years, million, fractions, prices ($10), clock times (three o'clock, 3:30), digits; weekday/month names only as part of a dated expression.
- EN do not assign when: a/an as the indefinite article; indefinite quantifiers (many); the pronoun one (the red one); first as a discourse adverb (First, open the book).
- ES examples +: Tengo dos hermanos. | Son las tres.; -: Un perro corre.
- EN examples +: I have two brothers. | It is three o'clock.; -: A dog runs.
- Boundaries: Singular un/una and a/an are articles unless explicitly contrastive 'one'. Articles inside clock-time and date expressions are labelled normally. A partitive one/uno (one of my friends, uno de mis amigos, una de ellas) is the cardinal numeral and counts; the substitute pronoun one (the red one, a new one) does not. noon, midnight, mediodía and medianoche name exact clock times and count; day parts (tonight, esta noche, esta tarde, morning) do not. A weekday or month name counts only inside a dated expression (el cinco de mayo, May fifth, el lunes 5 de mayo); a bare weekday (on Friday, el lunes), with or without every/cada, is not a date.
- Rationale: Numerals, dates and times are directly observable and conceptually identical.
- Limitations: -
