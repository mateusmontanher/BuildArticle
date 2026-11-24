# Taxonomy `c064-shared-es-en-v2.1` - prompts written in English (33 subjects)

Evidence rule: The only evidence is the original exercise prompt in the stated language. Translations, reference answers, student answers, intended difficulty and pedagogical purpose are never evidence.

Global rules:
- Lists after 'Assign when' are illustrative, not exhaustive: assign any member of the same grammatical class that meets the shared concept. Lists after 'Do NOT assign when' are exhaustive for the exclusions they name.
- Missing accents, punctuation or capitalization: decide by the single most plausible reading of the whole prompt in its language (como/cómo, que/qué, esta/está, tu/tú, si/sí, el/él). If two readings remain equally plausible, do not assign labels that depend on the contested reading. Never resolve it with a translation or a reference answer.
- A prompt may be a fragment or contain several sentences. Assign every label whose observable criterion occurs anywhere in the prompt text; a fragment receives only labels that need no verb.
- Overlap between subjects is legitimate multilabel overlap: do not suppress a valid label because another also applies, and never suppress a label because the structure is frequent or pedagogically important. The only suppression exception is the frozen-opaque-formula rule of formulaic_expressions; it applies only to the words of a prompt that is entirely such a formula.
- Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modal verbs and never to the auxiliary of a periphrastic or compound form, whose evidence belongs to the construction it builds.
- Not covered by any subject (so no label): pluperfect, future perfect and conditional perfect forms (había comido, will have finished, habría ido), and any phenomenon not listed in a subject's criteria.
- Form labels (tense, person/number agreement, plural, gender/number concord) are decided from the morphology of words that are in the prompt, never from the likely meaning, the time reading or a translation of the sentence. For noun_phrase.gender_number_agreement the controller and the agreeing modifier must both be in the evidence; verb_forms.person_number_agreement needs only the inflected finite verb (a null subject is acceptable). The sentence-function test for abre/come (a command is imperative) is the one place where function, not form, decides.
- Pronoun tokens are judged one at a time and in the prompt's own language: a me/te/se/nos/os or -self/each other token that is co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest) counts only for pronouns.reflexive_constructions, and a pronoun token that meets the object_pronouns criteria and is not co-referent with the subject counts only for pronouns.object_pronouns (subject pronouns, prepositional pronouns, articles, passive se and impersonal se are unaffected by this rule). One token never counts for both, but one prompt may contain both kinds of token and then receives both labels (Se lo comió todo: dative-of-interest se plus object lo; She hurt herself and called him). This is not suppression between labels: the overlap rule above still applies to every other pair. The translation of a clitic into the other language is never evidence.

Assign a subject ID from this list only. Each ID has one shared concept; the criteria below say how that concept
shows up in English. Assign every subject that is present; assign none that is not.

## tense_aspect - Tense and aspect

### `tense_aspect.present_simple` - Simple present
- Concept: A finite lexical or copular verb (be/ser/estar included) is conjugated in the simple present indicative. Modal verbs and the auxiliary of a periphrastic or compound form are excluded: their evidence belongs to the construction they build. The label records the verb form, not the time reading (habit, state, schedule or ongoing action), and never depends on how the sentence would be translated.
- Assign when (English): A finite lexical or copular verb in the simple present: base form (they live), third-person -s (she eats), am/is/are as copula (she is tall) or do-support with a lexical verb (does he work?, we do not know). Lexical have/has counts.
- Do NOT assign when (English): The only present verb is existential there is, have as perfect auxiliary, a modal (can, must, have to) or the be of a progressive or passive; any past, will-future or imperative form (a base-form command is imperative).
- Positive examples: My sister works in a bank. | Do you want a coffee? | She is tall.
- Negative examples: I am reading a book. | We ate pizza yesterday. | You must study.
- Boundaries: Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modals and never to the auxiliary of a periphrasis or compound form. Puedo cantar / I can sing, Tengo que estudiar / Tuvo que estudiar: modal_verbs only. A finite copula in the present (es, está, soy, is, am, are) is a verb in the simple present and counts: the label does not require a non-copular verb. Distinguish four cases: finite copula (assign: Ella es alta; Él está cansado; She is tall), auxiliary of a progressive, perfect or passive (do not assign: Estoy leyendo; Ha comido; She is being helped), modal (do not assign) and future periphrasis ir a / be going to (do not assign). The tense is decided by the verb form in the prompt (morphology), never by the meaning of the sentence: Mañana viajo / I leave tomorrow count because the form is a simple present; a sentence whose only be is the auxiliary of a progressive does not. Querer, saber, tener, gustar and want, like, know are lexical verbs and count. Do-support with a lexical verb (does he work?, we do not know) counts as the simple present of that verb. Possessive have got (I have got a car) receives no tense label: a documented gap.

### `tense_aspect.present_progressive` - Present progressive
- Concept: A present-tense form of the auxiliary estar/be followed by a gerund/-ing form of a lexical verb (the progressive construction). The label is assigned by this construction: it records the form, not whether the action is in progress.
- Assign when (English): am/is/are (also 'm, 's, 're) + V-ing (I am eating, they're working), affirmative, negative or interrogative, even with a future time word.
- Do NOT assign when (English): A plain present; was/were + V-ing (past_imperfective); be going to + infinitive (future_reference); an -ing form after another verb (I enjoy swimming); a gerund used as a noun; an -ing word that is an adjective (the movie is interesting, she is charming); be + gerund as predicate (my hobby is swimming).
- Positive examples: We are waiting for the bus. | What are you doing?
- Negative examples: I wait for the bus. | He was sleeping.
- Boundaries: Spanish present-tense sentences with an ongoing reading are not progressive; only the overt estar + gerundio construction counts. English be + V-ing counts even with a future time word (I am leaving tomorrow): the construction, not the in-progress reading, is the evidence.

### `tense_aspect.past_simple` - Simple past (perfective past)
- Concept: A finite lexical or copular verb in a simple past-tense form that is not itself marked as imperfective: the past marking sits on the verb itself or, in English do-support, on did. Spanish: pretérito indefinido. English: simple past, whatever its reading (completed event, state or habit). Modals and the auxiliary of a compound, passive or progressive form (have/had/haber, be) are excluded. Decided by the form in the source prompt only, never by how the sentence would be translated.
- Assign when (English): The simple past form of any verb, including be (was/were), irregular pasts (went, had) and did-support (did not go, did you see?).
- Do NOT assign when (English): used to + infinitive and was/were + V-ing (past_imperfective); have/has + participle (present_perfect); had + participle; habitual would; modals (had to: modal_verbs only); a present form with a past time word.
- Positive examples: Yesterday I bought a book. | She was tired last night.
- Negative examples: I used to buy books every week. | I have bought a book.
- Boundaries: English simple past is aspectually unmarked: 'When I was young I lived in Madrid' receives past_simple only, because the form, not the habitual reading, is the evidence. Spanish indefinido of ser/estar (fue, estuve) counts; imperfecto (era, estaba) does not. English did-support (Did you see the film? I did not go) counts: the past marking sits on did, which is a separate word but the only past form of that verb group.

### `tense_aspect.past_imperfective` - Imperfective past (habitual or ongoing past)
- Concept: A past-tense form that explicitly marks an ongoing, habitual or background situation rather than a completed unit. Spanish: pretérito imperfecto of a lexical verb or copula. English: was/were + V-ing or used to + infinitive. Decided by the form only, never by how the sentence would be translated.
- Assign when (English): was/were + V-ing (past progressive) or used to + infinitive.
- Do NOT assign when (English): A simple past without these markers, even when the reading is habitual or ongoing; habitual would; was/were going to + infinitive (future_reference); present forms.
- Positive examples: She was sleeping when I called. | We used to play in the park.
- Negative examples: She arrived at noon. | When I was young I lived in Madrid.
- Boundaries: Spanish imperfecto of ser/estar (era, estaba) counts; the label follows the form in the source prompt, whatever a translation would use.

### `tense_aspect.present_perfect` - Present perfect
- Concept: The present tense of the auxiliary have/haber plus a past participle.
- Assign when (English): have/has/'ve/'s + past participle (I have eaten, she has gone), affirmative, negative or interrogative; has been + V-ing counts.
- Do NOT assign when (English): had + participle; have to / have got to as obligation; have got meaning possession (I have got a car); causative have + object + participle (I have my car washed); 's = is (he's tired); lexical have (I have a car); simple past.
- Positive examples: She has visited Rome. | Have you eaten yet?
- Negative examples: She visited Rome. | I had eaten before.

### `tense_aspect.future_reference` - Future reference
- Concept: A verb form built with one of the listed future constructions: the Spanish futuro simple, English will/shall + base verb, or a future periphrasis (ir a + infinitive; be going to + infinitive). The label is assigned by this construction: it records the form, not whether the sentence refers to a time after the present.
- Assign when (English): will/'ll/won't + base verb, shall + base verb, or be going to + infinitive (also was/were going to).
- Do NOT assign when (English): Present or present progressive with a future time word; would; be going to meaning movement (I am going to the shop); go as the infinitive complement of another verb or motion + purpose infinitive (I want to go swimming; I am going to the beach to swim).
- Positive examples: I will travel to Lima tomorrow. | We are going to eat out.
- Negative examples: I travel to Lima tomorrow. | I am going to school.
- Boundaries: will is excluded from modal_verbs by a scoping decision (that label covers ability, permission, obligation, advice and possibility), not because will is not a modal auxiliary. ir a / be going to + infinitive is an auxiliary periphrasis, not a main verb that takes a complement. Assignment is by form: a futuro simple, will/shall or ir a / be going to + infinitive is assigned whatever its reading (conjectural Serán las tres, volitional or request will in Will you help me?, hortative vamos a); a present form with a future time word is not assigned.

## modality_mood - Modality and mood

### `modality_mood.modal_verbs` - Modal verbs
- Concept: A modal verb or modal periphrasis expressing ability, permission, obligation, necessity, advice or possibility.
- Assign when (English): can, could, may, might, must, should, ought to, have to, had to, have got to, be able to.
- Do NOT assign when (English): will and would (future_reference, conditional_hypothetical); want to, need to, like to (lexical verbs); be going to.
- Positive examples: You can sit here. | You have to study more.
- Negative examples: I want to eat now.
- Boundaries: Spanish 'podría/debería' (conditional of a modal) receives modal_verbs and, by form, conditional_hypothetical; English 'could/should' receives modal_verbs only. A modal receives no tense label. need to / necesitar are lexical in both languages.

### `modality_mood.imperative` - Imperative
- Concept: A verb in the imperative used as a command, instruction or direct request, affirmative or negative. Hortative first-person plural forms are not assigned.
- Assign when (English): A base-form verb used as a command or request (Open the door, Please sit down), Don't + base verb, and Let me / let him + verb (let's does not count).
- Do NOT assign when (English): Could you...? requests; declaratives; let's + verb; subjunctive-like 'I suggest he go'.
- Positive examples: Open the door. | Don't open the window.
- Negative examples: Can you open the door? | I hope you open the door.
- Boundaries: Negative Spanish commands are imperative, never subjunctive. A tú imperative can coincide in form with the 3sg present (abre, come) and an English imperative with the base present: sentence function decides, a command is imperative only.

### `modality_mood.conditional_hypothetical` - Conditional and hypothetical meaning
- Concept: A conditional verb form (Spanish condicional simple; English would/'d) or an explicit conditional if/si clause, assigned by form whether or not the meaning is hypothetical.
- Assign when (English): would/'d/wouldn't + base verb (I would like tea, would you help?), or an if-clause (if it rains, if I were you).
- Do NOT assign when (English): when/while clauses; could/might without would or if; will-future; whether or if introducing an indirect yes/no question (I wonder if he comes; Ask if he is here); would have + participle (conditional perfect: uncovered, like Spanish habría ido), although an if-clause in the same sentence still counts.
- Positive examples: I would like some tea. | If it rains, we stay home.
- Negative examples: When it rains, we stay home. | I want some tea.
- Boundaries: Polite conditional forms (me gustaría, I would like) count: the label records the form, not a hypothetical meaning. Spanish 'podrías' (conditional form) counts while English 'could' alone does not; this asymmetry is documented, not corrected. would is labelled by form, including habitual would and future-in-the-past would (Dijo que vendría; He said he would come).

## verb_forms - Verb agreement and verb selection

### `verb_forms.person_number_agreement` - Subject-verb person and number agreement
- Concept: A finite verb form whose inflection overtly marks the person and/or number of its subject.
- Assign when (English): Overt agreement only: third-person singular -s/-es/has/does/is, am/are, was/were (she works, he has, I am, they were).
- Do NOT assign when (English): Zero-marked forms (I work, they work, we went); modals; infinitives; participles.
- Positive examples: My mother sleeps. | They were happy.
- Negative examples: They walked home. | She can swim.
- Boundaries: Spanish prompts with a finite verb nearly always qualify; English prompts qualify only when an overt agreement form occurs.

## noun_phrase - Noun phrase morphology and structure

### `noun_phrase.plural_formation` - Plural noun formation
- Concept: A noun overtly marked as plural by an inflectional ending or an irregular plural stem.
- Assign when (English): A plural noun in -s/-es/-ies or an irregular plural (cats, boxes, children, men, mice).
- Do NOT assign when (English): Uncountable nouns; singular nouns ending in -s (news, bus); plural by agreement only (sheep, people, police); plural pronouns; third-person -s verbs; possessive 's. Plurale tantum nouns in -s (scissors) count.
- Positive examples: The children read books.
- Negative examples: The child reads a book. | The news is good.

### `noun_phrase.attributive_adjective` - Attributive adjective (presence; position not evaluated)
- Concept: An attributive adjective modifying a noun inside a noun phrase. English additionally assigns, as a documented language-specific extension kept from v2, an adjective that follows an indefinite pronoun in -thing/-one (something interesting, someone special). Spanish does not assign the corresponding pattern with algo/alguien/nada/nadie (algo interesante): the asymmetry is kept as in v2 instead of being removed by broadening the Spanish criteria, which would force an equivalence the definitions do not support.
- Assign when (English): An adjective before a noun, including participial adjectives (a yellow umbrella, the old man, an interesting book, a broken window), or after -thing/-one (something interesting).
- Do NOT assign when (English): A predicate adjective (The house is big); a participle in a verb form; a noun used as a modifier (apple pie); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (many, other, same, last, first, my, this).
- Positive examples: I have a white house. | He is a good friend.
- Negative examples: The house is white.
- Boundaries: The label records the presence of an attributive adjective, not a position difficulty. The historical ID adjective_placement named placement while its C0.6.3 presence definition and the G2 criteria already measured presence; this ID names what is measured and is mapped to the historical ID in the migration matrix. Asymmetry kept as in v2: English something interesting is assigned, Spanish algo interesante is not. The difference is documented, not removed, because broadening the Spanish criteria would force an equivalence that the definitions do not support. Counts of this subject are not comparable across languages on that pattern.

### `noun_phrase.comparison_degree` - Comparatives and superlatives
- Concept: A comparative, superlative or equative construction.
- Assign when (English): -er/more ... (than), -est/most, less/least, as ... as, better/best, worse/worst.
- Do NOT assign when (English): very, too, so; more/most/less as a quantifier with no comparison (one more coffee, Most people like tea, less sugar).
- Positive examples: She is taller than her brother. | It is the biggest city.
- Negative examples: She is very tall.

## determiners - Determiners and quantity

### `determiners.articles` - Articles
- Concept: An overt definite or indefinite article. Zero-article uses are absences and cannot be evidenced.
- Assign when (English): a/an/the.
- Do NOT assign when (English): Possessives and demonstratives; a in a lot of, a few, a little, a bit of, a couple of (quantity_expressions); zero article.
- Positive examples: The dog eats the meat. | I have an idea.
- Negative examples: My dog eats meat.
- Boundaries: Spanish articles carry gender and number; English articles do not. Only the article's presence is recorded. al/del receive both articles and preposition_article_contraction; articles inside clock-time and date expressions (Son las tres, el cinco de mayo) are labelled normally.

### `determiners.possessives` - Possessive determiners
- Concept: A possessive determiner accompanying a noun.
- Assign when (English): my, your, his, her, its, our, their before a noun.
- Do NOT assign when (English): Possessive pronouns (mine, theirs); the 's genitive.
- Positive examples: My mother works here.
- Negative examples: This book is mine. | Ana's book is here.

### `determiners.demonstratives` - Demonstrative determiners
- Concept: A demonstrative determiner directly accompanying a noun.
- Assign when (English): this/that/these/those + noun.
- Do NOT assign when (English): A demonstrative used as a pronoun (That is mine; Who is that?).
- Positive examples: This house is big.
- Negative examples: That is true.
- Boundaries: Spanish has a three-way distance contrast, English two-way; the label is the same.

### `determiners.quantity_expressions` - Indefinite quantity expressions
- Concept: An indefinite quantifier before a noun.
- Assign when (English): some, any, many, much, few, a few, little, a lot of, lots of, several, plenty of, enough, all, every, each + noun.
- Do NOT assign when (English): Exact numerals; an adverbial a lot/much modifying a verb (He works a lot); no + noun (negative_polarity_words); another/other (addition or contrast, not quantity).
- Positive examples: We have many friends.
- Negative examples: She works a lot.
- Boundaries: every/each/cada and todos + a time noun (every Friday, cada lunes, todos los días) are distributive quantifiers and count. another/other/otro mark an additional or different item, not an amount: not assigned (definitional choice, documented as a boundary rule).

## pronouns - Pronouns and address

### `pronouns.subject_pronouns` - Subject pronouns
- Concept: An overt personal pronoun functioning as the subject of a clause.
- Assign when (English): I, you, he, she, it, we, they as subject, including expletive it, which is assigned by form (It is raining).
- Do NOT assign when (English): Noun subjects; object pronouns (me, him); imperatives with no subject; relative who.
- Positive examples: I work here. | It is raining.
- Negative examples: My brother works here. | Come here.
- Boundaries: English requires an overt subject; Spanish uses it for emphasis or contrast, so the same meaning can legitimately differ in presence.

### `pronouns.object_pronouns` - Object pronouns and clitics
- Concept: A personal pronoun functioning as the direct or indirect object of a verb.
- Assign when (English): me, you, him, her, it, us, them as verb objects (She sees him; give me the book).
- Do NOT assign when (English): Reflexive -self forms and reciprocal each other / one another (reflexive_constructions); subject pronouns; pronouns after a preposition (for him).
- Positive examples: She gives me the book. | I do not see him. | She hurt herself and called him.
- Negative examples: I wash myself. | It is for him.
- Boundaries: The object pronoun of a preposition is excluded in both languages for symmetry. Judge each pronoun token on its own and in the prompt's language only. A token co-referent with the subject belongs to reflexive_constructions and is not counted here; a token that is not co-referent counts here and not as a reflexive (me in Ella me da el libro, lo in No lo veo, se standing for le/les in Se lo dije, him in She called him). One prompt may contain both kinds of token and then receives both labels (Se lo comió todo; She hurt herself and called him).

### `pronouns.reflexive_constructions` - Reflexive and pronominal verbs
- Concept: A clitic or -self/-selves/reciprocal pronoun co-referent with the subject; Spanish also lexically pronominal verbs (arrepentirse, irse), assigned by form.
- Assign when (English): A reflexive pronoun in -self/-selves (He hurt himself, Enjoy yourself) or reciprocal each other/one another.
- Do NOT assign when (English): Intensive -self in apposition (I did it myself); object pronouns.
- Positive examples: He hurt himself. | They see each other every day.
- Negative examples: I did it myself. | He hurt me.
- Boundaries: Many Spanish pronominal verbs (levantarse, llamarse) have no reflexive form in English; presence is judged in the source prompt only. Judge each clitic token on its own. A clitic me/te/se/nos/os co-referent with the subject counts here, also when it is a dative-of-interest clitic (Ana no se había comprado nada; Me comí la pizza), and then it is not counted as an object pronoun. A different token of the same prompt that is not co-referent with the subject (lo in Se lo comió todo) is judged under object_pronouns, so one prompt can receive both labels. Impersonal and passive se still do not count. English has no dative-of-interest clitic; judge -self/-selves and each other in the English prompt only. A prompt that contains both a reflexive and a non-co-referent object pronoun receives both labels (She hurt herself and called him).

## prepositions - Prepositions

### `prepositions.place_time_direction` - Prepositions of place, time and direction
- Concept: A preposition expressing spatial location, movement/direction or time.
- Assign when (English): in, on, at, to (direction), from, into, onto, through, across, near, next to, in front of, by (place or deadline), for (duration), under, over, behind, between, before/after (time), until, since, during with a spatial or temporal meaning.
- Do NOT assign when (English): Governed prepositions (depend on, listen to); the infinitive marker to; agent by; partitive of.
- Positive examples: I live in Madrid. | I arrive at eight.
- Negative examples: I dream about her. | I want to eat.
- Boundaries: in/en + a geographic place counts even when the phrase restricts a comparison or superlative (the tallest building in the city, the best school in the country). from/de/desde marking the origin of a motion or origin verb (She comes from Chile, Vengo de Chile) is spatial and counts. among/entre in the sense of group membership or ranking (among the best schools) is not spatial, temporal or directional by itself.

### `prepositions.verb_governed` - Verb-governed prepositions
- Concept: A preposition required by a verb, adjective or noun, with no independent spatial or temporal meaning.
- Assign when (English): A governed preposition: depend on, listen to, look at, wait for, think about, afraid of, interested in; a preposition selected by a noun (a solution to the problem, an answer to the question, an invitation to the party); a recipient to (give it to him).
- Do NOT assign when (English): A preposition of place or time; the infinitive marker to; phrasal-verb particles (give up, look up).
- Positive examples: I depend on my family. | She listens to music.
- Negative examples: The cat is on the sofa. | He gave up.
- Boundaries: Separating a governed preposition from a spatial one needs a lexical judgement; uncertain cases are not assigned. Empezar a / acabar de / tratar de + infinitive may receive both verb_governed and infinitive_gerund_complements (legitimate multilabel overlap).

## negation - Negation

### `negation.sentential_negation` - Sentential negation
- Concept: A negation operator that negates the clause.
- Assign when (English): not/n't with do-support, be, have or a modal (I do not have money, She isn't here, We can't go), or not negating a non-finite verb (Try not to be late).
- Do NOT assign when (English): A negative word alone (nobody, never, no + noun); the answer or contrast particle no/not (No, thanks; not him); lexical negatives (impossible).
- Positive examples: I do not have money. | She isn't here.
- Negative examples: No, thanks. | Nobody lives here.
- Boundaries: A sentence such as No veo a nadie receives both this label (no) and negative_polarity_words (nadie).

### `negation.negative_polarity_words` - Negative words and double negation
- Concept: A negative pronoun, determiner, adverb or conjunction.
- Assign when (English): nobody, no one, nothing, never, none, nowhere, neither, nor, no + noun (no money, no friends).
- Do NOT assign when (English): Plain not/n't; lexically negative words (impossible, unhappy).
- Positive examples: I see nobody. | I never eat meat.
- Negative examples: I do not eat meat. | It is impossible.
- Boundaries: No + noun in English (I have no money) counts here, not as sentential_negation, because no operator not/n't is present.

## questions - Questions

### `questions.wh_questions` - Wh- questions
- Concept: A direct question introduced by an interrogative word.
- Assign when (English): what, where, who, whom, whose, when, why, how, which, how many/much opening a direct question, also after a preposition (At what time...?, Where are you from?).
- Do NOT assign when (English): Yes/no questions; a direct yes/no question that merely embeds a wh- clause (Do you know where he lives?: yes_no_questions only); indirect questions (I know where he lives); relative pronouns; exclamatives (What a day!).
- Positive examples: Where do you live? | What do you want to eat?
- Negative examples: I know where he lives. | Do you live here?
- Boundaries: Prompts may lack question marks or capitalization; the interrogative word and sentence type decide.

### `questions.yes_no_questions` - Yes/no questions
- Concept: A direct question expecting yes or no that is not introduced by an interrogative word.
- Assign when (English): Subject-auxiliary inversion or do-support in a question (Do you like tea?, Is she here?, Can you swim?, Do you know where he lives?); a declarative with a question mark (You are coming?); a full clause with a tag (You like tea, don't you?).
- Do NOT assign when (English): Wh- questions; a bare tag; alternative questions with or (Do you want tea or coffee?); indirect questions (I wonder if he comes); do-support in a command (Do not touch).
- Positive examples: Do you have a car?
- Negative examples: Where is the car? | You have a car.
- Boundaries: Without punctuation, a Spanish yes/no question has no formal marker; evidence is restricted to what the prompt shows.

## clause_structure - Clause structure and linking

### `clause_structure.connectors` - Clause connectors
- Concept: A coordinating or subordinating connector joining two clauses that each have their own verb.
- Assign when (English): and, but, or, yet, because, although, when, while, if, so, as, before, after, until, since, unless joining two clauses; conjunctive adverbs (however, therefore) only when they join two clauses in one sentence.
- Do NOT assign when (English): Coordination of nouns or phrases (salt and pepper); that as complementizer; relative pronouns; if/whether or a wh- word introducing an indirect question (I wonder if he comes); so as an intensifier; before/after/since as prepositions (before dinner).
- Positive examples: She sleeps and he works. | I go out because it rains little.
- Negative examples: Salt and pepper. | I think that he comes.
- Boundaries: Coordinated finite predicates with their own verb count (She opened the letter and left); coordinated infinitives, participles, gerunds, adjectives or nouns do not.

### `clause_structure.relative_clauses` - Relative clauses
- Concept: A clause introduced by an overt relativizer that modifies a noun.
- Assign when (English): who, whom, whose, which, that, where, when modifying a noun (the woman who lives here; the book that I read).
- Do NOT assign when (English): Interrogative use; complementizer that (I think that he left); zero relatives with no overt relativizer (the book I read); free relatives (What I need is sleep); reduced relatives (the man standing there).
- Positive examples: The woman who lives here is my aunt.
- Negative examples: I think that he comes. | The book I read was good.
- Boundaries: English zero relatives are intentionally not assigned; this under-detection is a documented limitation.

### `clause_structure.infinitive_gerund_complements` - Infinitive and gerund complements
- Concept: A non-modal main verb whose complement is an infinitive or a gerund/-ing form.
- Assign when (English): want, need, like, love, prefer, decide, try, hope, start, begin, stop, keep, finish, enjoy + to-infinitive or -ing; let/make/help + object + bare infinitive (Let him go); want/ask/tell + object + to-infinitive (I want him to come).
- Do NOT assign when (English): Modals and have to; be going to; am/is + V-ing; purpose infinitives (I came to help); adjective/noun + infinitive (easy to do, time to go); gerund as subject.
- Positive examples: I want to eat pizza. | She keeps working. | I want to go swimming.
- Negative examples: I can eat pizza. | I am going to eat pizza. | I am eating pizza. | I am going to the beach to swim.
- Boundaries: ir a / be going to + infinitive as a future periphrasis is an auxiliary periphrasis (like tener que), not a verb that takes a complement: it is assigned to future_reference only (Voy a comer; I am going to eat). Movement ir/go with an explicit destination or motion reading followed by a purpose infinitive (Voy a la playa a nadar; I am going to the beach to swim) is a purpose adjunct, not a complement: not assigned. The test is the governing verb, not the word ir/go: when ir/go is itself the infinitive complement of a listed verb (Quiero ir a nadar; I want to go swimming), the pattern is querer/want + infinitive and is assigned.

### `clause_structure.existential_constructions` - Existential constructions
- Concept: A dedicated existential construction that asserts the existence or presence of something.
- Assign when (English): there is/are/was/were/'s/will be/has been/seems to be ... (There is a café nearby; Is there a bank here?).
- Do NOT assign when (English): Locational sentences (The bank is nearby); lexical have; deictic here is/there it is.
- Positive examples: There is a café near here.
- Negative examples: The café is near here. | I have two brothers.

### `clause_structure.passive_voice` - Passive voice
- Concept: A passive construction in which the patient or theme is the grammatical subject.
- Assign when (English): be + past participle (The house was built by Pedro; Spanish is spoken here) or the get-passive (He got fired).
- Do NOT assign when (English): have + participle; stative be + adjectival participle with no event reading (The door is closed, I am tired, She is married); get + adjective (get tired, get married, get lost); active sentences.
- Positive examples: The house was built in 1990. | Shoes are sold here.
- Negative examples: The door is closed. | She is married. | They have eaten.
- Boundaries: Spanish se-passives receive passive_voice and not reflexive_constructions.

## lexical_phraseology - Fixed phrases, numbers and time

### `lexical_phraseology.formulaic_expressions` - Formulaic expressions
- Concept: The prompt is, or contains as a separable utterance, a conventional social formula or an opaque idiom whose form is not built word by word. A politeness marker integrated into a request (please, por favor inside a sentence) is not a formula.
- Assign when (English): Greetings, farewells, thanks, apologies, wishes, fixed phrases and opaque idioms (Good morning, You're welcome, Please, Nice to meet you, I'm sorry, See you later, Happy birthday, kick the bucket).
- Do NOT assign when (English): A compositional sentence with ordinary words; free collocations; fixed light-verb collocations (have a cold, make a mistake); please inside a sentence.
- Positive examples: Good night. | You're welcome. | See you later.
- Negative examples: The soup is hot.
- Boundaries: Borderline fixed collocations are not assigned. Opaque-formula exception (the only suppression rule in this taxonomy): a prompt whose words all belong to the closed inventory below receives formulaic_expressions and no other label. The inventory is a closed list of whole strings, applied by exact membership and never extended by analogy. Spanish: Por favor, De nada, Hasta luego, Buenos días, Buenas tardes, Buenas noches. English: Good morning, Good evening, Good night, You're welcome. Every other conventional formula is analysable: it receives formulaic_expressions and also keeps every normal grammar label. This holds for formulas with a verb, a person or tense slot or an open slot (Me llamo Ana, Lo siento, Mucho gusto, How are you?, I'm sorry, Nice to meet you, See you later) and equally for formulas without a verb that are not in the inventory (Feliz cumpleaños, Hola, Gracias, Hasta mañana, Happy birthday, Hello, Thank you). Being a formula never suppresses; only membership in the inventory does. A formula inside a larger sentence suppresses nothing: in Dile buenos días a tu madre or Say good morning to her the grammar labels of the whole sentence are assigned. A prompt made only of inventory strings, with an optional vocative (a name or a title such as señor or Ana), a coordinating y/and and punctuation (Buenos días, señor; Buenas noches y hasta luego; Good morning, and good night), is still 'only formulas' and receives formulaic_expressions only, so the vocative does not yield formal_informal_address; any other word keeps its labels, so ¡Hola y adiós! (Hola and adiós are not inventory strings) is analysable. Suppression is never a pedagogical-importance veto. Single-word cries and interjections (¡Socorro!, Help!) are a documented boundary case: they may be marked uncertain by a reviewer and are not resolved by a rule.

### `lexical_phraseology.numbers_dates_time` - Numbers, dates and clock time
- Concept: A cardinal or ordinal numeral, date, price or clock-time expression.
- Assign when (English): Numerals (two, twenty, first), dates (May fifth), years, million, fractions, prices ($10), clock times (three o'clock, 3:30), digits; weekday/month names only as part of a dated expression.
- Do NOT assign when (English): a/an as the indefinite article; indefinite quantifiers (many); the pronoun one (the red one); first as a discourse adverb (First, open the book).
- Positive examples: I have two brothers. | It is three o'clock.
- Negative examples: A dog runs.
- Boundaries: Singular un/una and a/an are articles unless explicitly contrastive 'one'. Articles inside clock-time and date expressions are labelled normally. A partitive one/uno (one of my friends, uno de mis amigos, una de ellas) is the cardinal numeral and counts; the substitute pronoun one (the red one, a new one) does not. noon, midnight, mediodía and medianoche name exact clock times and count; day parts (tonight, esta noche, esta tarde, morning) do not. A weekday or month name counts only inside a dated expression (el cinco de mayo, May fifth, el lunes 5 de mayo); a bare weekday (on Friday, el lunes), with or without every/cada, is not a date.

