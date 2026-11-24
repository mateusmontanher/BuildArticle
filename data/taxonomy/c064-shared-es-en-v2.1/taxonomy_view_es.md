# Taxonomy `c064-shared-es-en-v2.1` - prompts written in Spanish (38 subjects)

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
shows up in Spanish. Assign every subject that is present; assign none that is not.

## tense_aspect - Tense and aspect

### `tense_aspect.present_simple` - Simple present
- Concept: A finite lexical or copular verb (be/ser/estar included) is conjugated in the simple present indicative. Modal verbs and the auxiliary of a periphrastic or compound form are excluded: their evidence belongs to the construction they build. The label records the verb form, not the time reading (habit, state, schedule or ongoing action), and never depends on how the sentence would be translated.
- Assign when (Spanish): A finite lexical or copular verb in the presente de indicativo (como, vive, tenemos, quiere, es, está), regular, irregular or stem-changing, including reflexive verbs (me levanto).
- Do NOT assign when (Spanish): The only present verb is haber as auxiliary, existential hay, or a modal/periphrasis (poder, deber, tener que, hay que); the estar of estar + gerundio; the ir of ir a + infinitive; any past, future, imperative or subjunctive form. A tú imperative that coincides with the 3sg present (abre, come) is an imperative when it is a command.
- Positive examples: Mi hermana trabaja en un banco. | ¿Quieres un café? | Ella es alta.
- Negative examples: Estoy leyendo un libro. | Ayer comimos pizza. | Tienes que estudiar.
- Boundaries: Tense labels (present_simple, past_simple, past_imperfective) are assigned to lexical and copular verbs, never to modals and never to the auxiliary of a periphrasis or compound form. Puedo cantar / I can sing, Tengo que estudiar / Tuvo que estudiar: modal_verbs only. A finite copula in the present (es, está, soy, is, am, are) is a verb in the simple present and counts: the label does not require a non-copular verb. Distinguish four cases: finite copula (assign: Ella es alta; Él está cansado; She is tall), auxiliary of a progressive, perfect or passive (do not assign: Estoy leyendo; Ha comido; She is being helped), modal (do not assign) and future periphrasis ir a / be going to (do not assign). The tense is decided by the verb form in the prompt (morphology), never by the meaning of the sentence: Mañana viajo / I leave tomorrow count because the form is a simple present; a sentence whose only be is the auxiliary of a progressive does not. Querer, saber, tener, gustar and want, like, know are lexical verbs and count. Do-support with a lexical verb (does he work?, we do not know) counts as the simple present of that verb. Possessive have got (I have got a car) receives no tense label: a documented gap.

### `tense_aspect.present_progressive` - Present progressive
- Concept: A present-tense form of the auxiliary estar/be followed by a gerund/-ing form of a lexical verb (the progressive construction). The label is assigned by this construction: it records the form, not whether the action is in progress.
- Assign when (Spanish): estar in the present indicative + gerundio (estoy comiendo, están trabajando).
- Do NOT assign when (Spanish): A plain present even when the meaning is ongoing (Como ahora); ir a + infinitive; seguir/continuar + gerundio (infinitive_gerund_complements); estar + gerundio in a past tense (past_imperfective).
- Positive examples: Estamos esperando el autobús. | ¿Qué estás haciendo?
- Negative examples: Espero el autobús ahora. | Estaba durmiendo.
- Boundaries: Spanish present-tense sentences with an ongoing reading are not progressive; only the overt estar + gerundio construction counts. English be + V-ing counts even with a future time word (I am leaving tomorrow): the construction, not the in-progress reading, is the evidence.

### `tense_aspect.past_simple` - Simple past (perfective past)
- Concept: A finite lexical or copular verb in a simple past-tense form that is not itself marked as imperfective: the past marking sits on the verb itself or, in English do-support, on did. Spanish: pretérito indefinido. English: simple past, whatever its reading (completed event, state or habit). Modals and the auxiliary of a compound, passive or progressive form (have/had/haber, be) are excluded. Decided by the form in the source prompt only, never by how the sentence would be translated.
- Assign when (Spanish): pretérito indefinido / perfecto simple of any verb, regular or irregular (comí, fue, tuvieron, estuve).
- Do NOT assign when (Spanish): pretérito imperfecto (comía, estaba: past_imperfective); pretérito perfecto compuesto (he comido: present_perfect); pluscuamperfecto (había comido); a modal in the indefinido (tuvo que, pudo: modal_verbs only); a present form with a past time word.
- Positive examples: Ayer compré un libro. | Fuimos al cine el sábado.
- Negative examples: Yo compraba libros cada semana. | He comprado un libro.
- Boundaries: English simple past is aspectually unmarked: 'When I was young I lived in Madrid' receives past_simple only, because the form, not the habitual reading, is the evidence. Spanish indefinido of ser/estar (fue, estuve) counts; imperfecto (era, estaba) does not. English did-support (Did you see the film? I did not go) counts: the past marking sits on did, which is a separate word but the only past form of that verb group.

### `tense_aspect.past_imperfective` - Imperfective past (habitual or ongoing past)
- Concept: A past-tense form that explicitly marks an ongoing, habitual or background situation rather than a completed unit. Spanish: pretérito imperfecto of a lexical verb or copula. English: was/were + V-ing or used to + infinitive. Decided by the form only, never by how the sentence would be translated.
- Assign when (Spanish): pretérito imperfecto de indicativo (comía, estaba, vivíamos, era, íbamos).
- Do NOT assign when (Spanish): indefinido (comí, fue); perfecto compuesto; the imperfecto of a modal (podía, debía: modal_verbs only) or of ir in iba a + infinitive (future_reference); any non-past form.
- Positive examples: Ella estaba cansada. | Cuando era niño, jugaba en el parque.
- Negative examples: Ella llegó al mediodía.
- Boundaries: Spanish imperfecto of ser/estar (era, estaba) counts; the label follows the form in the source prompt, whatever a translation would use.

### `tense_aspect.present_perfect` - Present perfect
- Concept: The present tense of the auxiliary have/haber plus a past participle.
- Assign when (Spanish): haber in the present (he, has, ha, hemos, habéis, han) + participio (he comido, ha llegado, ¿has visto?).
- Do NOT assign when (Spanish): indefinido; pluscuamperfecto (había comido); haber de/haber que; tener + participio.
- Positive examples: Ella ha visitado Roma. | ¿Has comido ya?
- Negative examples: Ella visitó Roma. | Había comido antes.

### `tense_aspect.future_reference` - Future reference
- Concept: A verb form built with one of the listed future constructions: the Spanish futuro simple, English will/shall + base verb, or a future periphrasis (ir a + infinitive; be going to + infinitive). The label is assigned by this construction: it records the form, not whether the sentence refers to a time after the present.
- Assign when (Spanish): futuro simple (comeré, iremos, será) or ir a + infinitive in any tense (voy a comer, van a venir, iba a llamarte).
- Do NOT assign when (Spanish): Present tense with a future time word (Mañana viajo); ir a meaning movement to a place (Voy a la tienda); ir as the infinitive complement of another verb or motion + purpose infinitive (Quiero ir a nadar; Voy a la playa a nadar); subjunctive in future contexts.
- Positive examples: Mañana viajaré a Lima. | Van a venir el lunes.
- Negative examples: Mañana viajo a Lima. | Voy a la escuela.
- Boundaries: will is excluded from modal_verbs by a scoping decision (that label covers ability, permission, obligation, advice and possibility), not because will is not a modal auxiliary. ir a / be going to + infinitive is an auxiliary periphrasis, not a main verb that takes a complement. Assignment is by form: a futuro simple, will/shall or ir a / be going to + infinitive is assigned whatever its reading (conjectural Serán las tres, volitional or request will in Will you help me?, hortative vamos a); a present form with a future time word is not assigned.

## modality_mood - Modality and mood

### `modality_mood.modal_verbs` - Modal verbs
- Concept: A modal verb or modal periphrasis expressing ability, permission, obligation, necessity, advice or possibility.
- Assign when (Spanish): poder, deber (de), tener que + infinitive, or hay que + infinitive, in any tense (puedes, debería, tengo que, tuvo que, hay que).
- Do NOT assign when (Spanish): querer, saber, desear, necesitar, preferir + infinitive (lexical verbs: infinitive_gerund_complements); ir a; estar + gerundio.
- Positive examples: Puedes sentarte aquí. | Tienes que estudiar más.
- Negative examples: Quiero comer ahora.
- Boundaries: Spanish 'podría/debería' (conditional of a modal) receives modal_verbs and, by form, conditional_hypothetical; English 'could/should' receives modal_verbs only. A modal receives no tense label. need to / necesitar are lexical in both languages.

### `modality_mood.imperative` - Imperative
- Concept: A verb in the imperative used as a command, instruction or direct request, affirmative or negative. Hortative first-person plural forms are not assigned.
- Assign when (Spanish): Imperative forms for tú, usted, ustedes, vosotros (ven, abre, pase, coman) and negative commands whose morphology is subjunctive (no abras, no hables).
- Do NOT assign when (Spanish): A polite question (¿Podrías abrir?); an infinitive instruction (No fumar); subjunctive in a subordinate clause (Quiero que vengas); hortative vamos; que + subjunctive wishes or third-person commands (Que pase), which are subjunctive.
- Positive examples: Abre la puerta. | No abras la ventana.
- Negative examples: ¿Puedes abrir la puerta? | Espero que abras la puerta.
- Boundaries: Negative Spanish commands are imperative, never subjunctive. A tú imperative can coincide in form with the 3sg present (abre, come) and an English imperative with the base present: sentence function decides, a command is imperative only.

### `modality_mood.conditional_hypothetical` - Conditional and hypothetical meaning
- Concept: A conditional verb form (Spanish condicional simple; English would/'d) or an explicit conditional if/si clause, assigned by form whether or not the meaning is hypothetical.
- Assign when (Spanish): condicional simple (comería, sería, me gustaría, podrías) or a si-clause with its verb (si llueve, si tuviera tiempo).
- Do NOT assign when (Spanish): cuando/mientras temporal clauses with no si; si introducing an indirect yes/no question (No sé si viene); imperfecto used for politeness (quería); futuro.
- Positive examples: Me gustaría un té. | Si llueve, nos quedamos en casa.
- Negative examples: Cuando llueve, nos quedamos en casa. | Quiero un té.
- Boundaries: Polite conditional forms (me gustaría, I would like) count: the label records the form, not a hypothetical meaning. Spanish 'podrías' (conditional form) counts while English 'could' alone does not; this asymmetry is documented, not corrected. would is labelled by form, including habitual would and future-in-the-past would (Dijo que vendría; He said he would come).

### `modality_mood.subjunctive` - Subjunctive mood
- Concept: A verb in the subjunctive mood. In this taxonomy the label exists for Spanish only.
- Assign when (Spanish): A present, imperfect, present-perfect or pluperfect subjunctive form, governed or independent (quiero que vengas, espero que llueva, ojalá llueva, quizás venga, cuando llegues, para que entiendas, si tuviera tiempo, si hubiera sabido).
- Do NOT assign when (Spanish): Indicative forms; imperatives, including negative and formal commands (no abras, abra); infinitives.
- Positive examples: Espero que ella venga. | Quiero que me ayudes.
- Negative examples: No abras la ventana. | Creo que ella viene.
- Boundaries: The same morphology is imperative in commands and subjunctive in governed clauses.

## verb_forms - Verb agreement and verb selection

### `verb_forms.person_number_agreement` - Subject-verb person and number agreement
- Concept: A finite verb form whose inflection overtly marks the person and/or number of its subject.
- Assign when (Spanish): Any finite non-imperative verb with a person/number ending, lexical, copular or auxiliary (como, comes, eran, hemos, es).
- Do NOT assign when (Spanish): Infinitives, gerunds, participles, imperatives, and invariable hay.
- Positive examples: Mis padres viven aquí. | Tú hablas inglés.
- Negative examples: Tomar café por la mañana. | Buenos días.
- Boundaries: Spanish prompts with a finite verb nearly always qualify; English prompts qualify only when an overt agreement form occurs.

### `verb_forms.copula_selection` - Copula selection (ser/estar)
- Concept: A copular verb drawn from a set of competing copulas. The ser/estar contrast exists in Spanish and has no English counterpart (single copula be), so no shared concept is established; in this taxonomy the label exists for Spanish only. It records a copular ser/estar, not the presence of auxiliary verbs and not verb morphology in general.
- Assign when (Spanish): ser or estar functioning as a copula, i.e. as the linking verb of a predicate (adjective, noun, locative or prepositional phrase, resultative participle): es alta, está cansada, son médicos, estamos en casa, está cerrada (state), fue un error.
- Do NOT assign when (Spanish): estar + gerundio (estar is an auxiliary: present_progressive); haber + participio (perfect auxiliary: present_perfect); ser + participio as eventive passive (Fue escrita por Ana: passive_voice); existential hay; tener, ir, quedar and every other verb; ser/estar that occurs only inside an opaque formula.
- Positive examples: Ella está cansada. | Mi hermano es médico. | La puerta está cerrada. | Quiero ser médico.
- Negative examples: Ella está leyendo. | Hemos llegado temprano. | Ella tiene hambre. | Hay pan en la mesa.
- Boundaries: The concept is selection between copular constructions (ser/estar). estar + gerundio, haber + participio and ser + participio (eventive passive) are auxiliary constructions; where this taxonomy has a label for them (present_progressive, present_perfect, passive_voice) that label carries the evidence, and they are never assigned here. Progressive or perfect forms outside those labels (estuvo durmiendo) are a documented gap, not a copula. A copular ser/estar usually co-occurs with a tense, mood or future/conditional label chosen by its form (es, fue, era, será, sería, sea); this is legitimate multilabel overlap. Non-finite copular ser/estar (Quiero ser médico; siendo amable) is a copula and counts. This is not an auxiliary-presence label and the taxonomy defines no shared auxiliary-presence label.

## noun_phrase - Noun phrase morphology and structure

### `noun_phrase.gender_number_agreement` - Gender and number agreement in the noun phrase
- Concept: Overt gender and/or number concord between a controller (a noun, or a pronoun whose gender/number is overt) and a modifier that inflects to match it. In this taxonomy the label exists for Spanish only.
- Assign when (Spanish): A modifier whose own form overtly marks gender and/or number and agrees with its controller: (1) an attributive adjective or participle with an inflected form (casas blancas, un gato negro, niños cansados; the apocopated masculine buen/mal in buen consejo also marks gender), including the plural of an invariable adjective (casas grandes); (2) a demonstrative, a gender/number-varying possessive (nuestra casa, mis amigos, tus métodos), a quantifier (algunos libros, muchas casas, todos los días) or a numeral that varies in gender (doscientas casas, veintiuna casas) whose form marks the gender or number of its noun; (3) a predicate adjective, participle or stressed possessive after a copular verb (ser, estar, parecer, quedar, ponerse, sentirse) whose inflected form agrees with an overt subject noun or pronoun (La casa es blanca; Ella está sola; Ellas están cansadas; El vestido es mío). The evidence must contain the controller and the agreeing modifier (two evidence items are allowed).
- Do NOT assign when (Spanish): An article + noun with no other agreeing modifier (los libros: articles); a modifier with no overt gender/number form in the prompt: singular mi/tu/su, un/una (articles), numerals with no gender variation (cuatro, tres), invariable adjectives in the singular (grande, fácil, verde) and adverbs (demasiado, muy, solo = 'only'); a gendered noun alone (la mesa), a plural noun alone (libros) or a predicate noun (Mi vecina es profesora); subject-verb agreement (person_number_agreement); clitic pronouns.
- Positive examples: Mis amigas españolas llegan hoy. | Las casas blancas son bonitas. | La casa es blanca. | Aquel coche rojo es rápido. | Tengo varios amigos en Lima. | Ella está sola.
- Negative examples: Los libros están aquí. | El niño come. | Mi hermano come pan. | El problema es muy fácil. | Ella tiene un coche.
- Boundaries: Article-only concord (los libros) is left to determiners.articles; predicate-adjective and participle concord with an overt controller counts. The presence of a gendered noun alone never establishes concord, and a plural form alone does not either: a modifier must overtly show the gender or number in the prompt (esta mañana, mis hermanos, todos los lunes count; mi casa, su coche, muy fácil, tres libros do not). Predicate nouns inflected for the referent's gender (Mi vecina es profesora) are lexical gender choice, not modifier concord: not assigned. Intensifier mismo/misma agreeing with a tonic pronoun whose gender is not overt (Hazlo por ti mismo) is a documented boundary case: do not assign. Compound-tense participles (habían comido) are invariable parts of the verb form and are not concord evidence.

### `noun_phrase.plural_formation` - Plural noun formation
- Concept: A noun overtly marked as plural by an inflectional ending or an irregular plural stem.
- Assign when (Spanish): A plural noun in -s/-es (casas, ciudades, lápices, canciones).
- Do NOT assign when (Spanish): A plural shown only by the determiner with an invariable noun (los lunes); uncountable nouns; plural pronouns or verbs. Plurale tantum nouns in -s (gafas, vacaciones) count.
- Positive examples: Los niños leen libros.
- Negative examples: El niño lee un libro.

### `noun_phrase.attributive_adjective` - Attributive adjective (presence; position not evaluated)
- Concept: An attributive adjective modifying a noun inside a noun phrase. English additionally assigns, as a documented language-specific extension kept from v2, an adjective that follows an indefinite pronoun in -thing/-one (something interesting, someone special). Spanish does not assign the corresponding pattern with algo/alguien/nada/nadie (algo interesante): the asymmetry is kept as in v2 instead of being removed by broadening the Spanish criteria, which would force an equivalence the definitions do not support.
- Assign when (Spanish): An adjective, including an adjectival participle, directly modifying a noun, before or after it (casa blanca, un buen amigo, gran ciudad, una ventana rota, la puerta cerrada).
- Do NOT assign when (Spanish): A predicate adjective after a copula; a participle in a verb form; an adjective used as a noun (los ricos); an adjective after algo/alguien/nada/nadie (algo interesante: documented asymmetry with English something interesting); quantifiers, ordinals, possessives, demonstratives and other determiner-like words (muchos, otro, mismo, último, primer, mi, ese).
- Positive examples: Tengo una casa blanca. | Es un buen amigo.
- Negative examples: La casa es blanca. | Quiero algo interesante.
- Boundaries: The label records the presence of an attributive adjective, not a position difficulty. The historical ID adjective_placement named placement while its C0.6.3 presence definition and the G2 criteria already measured presence; this ID names what is measured and is mapped to the historical ID in the migration matrix. Asymmetry kept as in v2: English something interesting is assigned, Spanish algo interesante is not. The difference is documented, not removed, because broadening the Spanish criteria would force an equivalence that the definitions do not support. Counts of this subject are not comparable across languages on that pattern.

### `noun_phrase.comparison_degree` - Comparatives and superlatives
- Concept: A comparative, superlative or equative construction.
- Assign when (Spanish): más/menos ... que, tan/tanto ... como, el/la/los/las más/menos + adjective, mejor, peor, mayor, menor in a comparison.
- Do NOT assign when (Spanish): Intensifiers muy, demasiado and -ísimo; más/menos as a quantifier with no comparison (¿Quieres más café?, Quiero menos azúcar).
- Positive examples: Ella es más alta que su hermano. | Es la ciudad más grande.
- Negative examples: Ella es muy alta.

## determiners - Determiners and quantity

### `determiners.articles` - Articles
- Concept: An overt definite or indefinite article. Zero-article uses are absences and cannot be evidenced.
- Assign when (Spanish): el/la/los/las/un/una/unos/unas as free-standing words; the el inside al/del (a + el, de + el) also counts.
- Do NOT assign when (Spanish): lo/la/los/las as clitic pronouns before or after a verb (Los veo); neuter lo + adjective (lo bueno); possessives and demonstratives; un/una used as the numeral 'one' (numbers_dates_time); un poco de (quantity_expressions); zero article.
- Positive examples: El perro come la carne. | Tengo una idea. | Voy al mercado.
- Negative examples: Mi perro come carne. | Los veo.
- Boundaries: Spanish articles carry gender and number; English articles do not. Only the article's presence is recorded. al/del receive both articles and preposition_article_contraction; articles inside clock-time and date expressions (Son las tres, el cinco de mayo) are labelled normally.

### `determiners.possessives` - Possessive determiners
- Concept: A possessive determiner accompanying a noun.
- Assign when (Spanish): mi(s), tu(s), su(s), nuestro/a(s), vuestro/a(s) before a noun, or a postposed possessive with a noun (un amigo mío).
- Do NOT assign when (Spanish): A possessive pronoun standing alone (el mío); possession expressed by de (el libro de Ana).
- Positive examples: Mi madre trabaja aquí.
- Negative examples: Este libro es mío. | El libro de Ana está aquí.

### `determiners.demonstratives` - Demonstrative determiners
- Concept: A demonstrative determiner directly accompanying a noun.
- Assign when (Spanish): este/esta/estos/estas, ese/esa/esos/esas, aquel/aquella/aquellos/aquellas + noun.
- Do NOT assign when (Spanish): Neuter pronouns esto/eso/aquello; a demonstrative pronoun standing alone (Quiero este).
- Positive examples: Esta casa es grande.
- Negative examples: Eso es verdad.
- Boundaries: Spanish has a three-way distance contrast, English two-way; the label is the same.

### `determiners.quantity_expressions` - Indefinite quantity expressions
- Concept: An indefinite quantifier before a noun.
- Assign when (Spanish): mucho(s)/mucha(s), poco(s), algunos/algunas, varios, bastante(s), demasiado(s), todos/todas, cada + noun.
- Do NOT assign when (Spanish): Exact numerals (numbers_dates_time); muy; an adverbial mucho/poco/bastante/demasiado modifying a verb or adjective (Trabaja mucho, Come poco); otro/otra (addition or contrast, not quantity).
- Positive examples: Tenemos muchos amigos.
- Negative examples: Ella trabaja mucho.
- Boundaries: every/each/cada and todos + a time noun (every Friday, cada lunes, todos los días) are distributive quantifiers and count. another/other/otro mark an additional or different item, not an amount: not assigned (definitional choice, documented as a boundary rule).

## pronouns - Pronouns and address

### `pronouns.subject_pronouns` - Subject pronouns
- Concept: An overt personal pronoun functioning as the subject of a clause.
- Assign when (Spanish): yo, tú, vos, usted(es), él, ella, nosotros/as, vosotros/as, ellos/ellas expressed as subject (Yo como pan; Ella vive aquí).
- Do NOT assign when (Spanish): A null-subject clause (Como pan): the omitted subject is not evidence; object, reflexive and prepositional pronouns; noun subjects.
- Positive examples: Yo trabajo aquí. | ¿Dónde vive usted?
- Negative examples: Trabajo aquí. | Mi hermano trabaja aquí.
- Boundaries: English requires an overt subject; Spanish uses it for emphasis or contrast, so the same meaning can legitimately differ in presence.

### `pronouns.object_pronouns` - Object pronouns and clitics
- Concept: A personal pronoun functioning as the direct or indirect object of a verb.
- Assign when (Spanish): Clitics me, te, lo, la, le, nos, os, los, las, les, se (for le/les) before the verb or attached to it (me ayuda, dámelo, ayudarlo) that are not co-referent with the subject.
- Do NOT assign when (Spanish): A me/te/se/nos/os token co-referent with the subject (reflexive, reciprocal, lexically pronominal or dative-of-interest: reflexive_constructions); lo/la/los/las as articles; subject pronouns; prepositional pronouns (a mí, para ti).
- Positive examples: Ella me da el libro. | No lo veo. | Se lo comió todo.
- Negative examples: Me lavo las manos. | Es para ti. | Me comí la pizza.
- Boundaries: The object pronoun of a preposition is excluded in both languages for symmetry. Judge each pronoun token on its own and in the prompt's language only. A token co-referent with the subject belongs to reflexive_constructions and is not counted here; a token that is not co-referent counts here and not as a reflexive (me in Ella me da el libro, lo in No lo veo, se standing for le/les in Se lo dije, him in She called him). One prompt may contain both kinds of token and then receives both labels (Se lo comió todo; She hurt herself and called him).

### `pronouns.reflexive_constructions` - Reflexive and pronominal verbs
- Concept: A clitic or -self/-selves/reciprocal pronoun co-referent with the subject; Spanish also lexically pronominal verbs (arrepentirse, irse), assigned by form.
- Assign when (Spanish): A verb with a reflexive, reciprocal, pronominal or dative-of-interest clitic me/te/se/nos/os that is co-referent with the subject (me llamo, se levanta, nos vemos, lavarse, se arrepiente, Ana no se había comprado nada, Me comí la pizza).
- Do NOT assign when (Spanish): Passive se (Se venden casas: passive_voice); impersonal se with no patient (Se vive bien aquí: no label); any object clitic that is not co-referent with the subject (le, lo, la, and me/te/nos in Ella me da el libro: object_pronouns).
- Positive examples: Me llamo Ana. | Ellos se ven cada día. | Se lo comió todo.
- Negative examples: Se venden casas.
- Boundaries: Many Spanish pronominal verbs (levantarse, llamarse) have no reflexive form in English; presence is judged in the source prompt only. Judge each clitic token on its own. A clitic me/te/se/nos/os co-referent with the subject counts here, also when it is a dative-of-interest clitic (Ana no se había comprado nada; Me comí la pizza), and then it is not counted as an object pronoun. A different token of the same prompt that is not co-referent with the subject (lo in Se lo comió todo) is judged under object_pronouns, so one prompt can receive both labels. Impersonal and passive se still do not count. English has no dative-of-interest clitic; judge -self/-selves and each other in the English prompt only. A prompt that contains both a reflexive and a non-co-referent object pronoun receives both labels (She hurt herself and called him).

### `pronouns.formal_informal_address` - Formal and informal address
- Concept: A second-person singular address form of the tú/vos vs usted contrast. In this taxonomy the label exists for Spanish only.
- Assign when (Spanish): A second-person singular form from the tú/vos vs usted contrast: pronoun, verb ending, addressed possessive, tú-form clitic (te) or prepositional pronoun (ti, contigo), or a command addressed to one person (tienes, usted tiene, tu casa, te levantas, ven, siéntate, dime, venga, siéntese). The tú clitics te/ti/contigo are exclusively second-person singular informal forms, so they are overt evidence on their own. usted/su is assigned only with overt evidence in the prompt (usted, a vocative such as señor, or a formal command form such as venga, siéntese when the prompt is a command); a bare 3sg verb, su or the clitics le/lo/la/se alone are not assigned because they are shared with third-person forms.
- Do NOT assign when (Spanish): First- or third-person statements; clearly plural address (ustedes, vosotros); generic uno.
- Positive examples: ¿Dónde vives? | ¿Dónde vive usted? | Siéntate aquí. | Dime la verdad.
- Negative examples: Ella vive aquí. | Ustedes viven aquí.
- Boundaries: Any tú-form verb ending (vives, tienes), tú-form clitic (te, ti) or tú imperative (ven, siéntate, dime) counts as informal address even without an overt tú.

## prepositions - Prepositions

### `prepositions.place_time_direction` - Prepositions of place, time and direction
- Concept: A preposition expressing spatial location, movement/direction or time.
- Assign when (Spanish): en, a (movement or time), de/desde (origin or time), hasta, entre, sobre, bajo, para (destination or deadline), por (through, during), hacia, durante, tras, ante and locutions (cerca de, delante de, al lado de) with a spatial or temporal meaning.
- Do NOT assign when (Spanish): A preposition required by the verb (pensar en, soñar con: verb_governed); personal a (Veo a María); a/de/para that only introduce an infinitive.
- Positive examples: Vivo en Madrid. | Llego a las ocho.
- Negative examples: Sueño con ella. | Veo a María.
- Boundaries: in/en + a geographic place counts even when the phrase restricts a comparison or superlative (the tallest building in the city, the best school in the country). from/de/desde marking the origin of a motion or origin verb (She comes from Chile, Vengo de Chile) is spatial and counts. among/entre in the sense of group membership or ranking (among the best schools) is not spatial, temporal or directional by itself.

### `prepositions.verb_governed` - Verb-governed prepositions
- Concept: A preposition required by a verb, adjective or noun, with no independent spatial or temporal meaning.
- Assign when (Spanish): A governed preposition: soñar con, pensar en, depender de, acordarse de, tratar de, ayudar a + infinitive, preocuparse por, cansado de, interesado en; a preposition selected by a noun (miedo a la oscuridad, la respuesta a la pregunta); a recipient a (Doy el libro a María).
- Do NOT assign when (Spanish): A preposition of place or time; personal a introducing a human direct object (Veo a María, Ayudo a mi madre).
- Positive examples: Ella sueña con viajar. | Dependo de mi familia.
- Negative examples: El gato está sobre el sofá.
- Boundaries: Separating a governed preposition from a spatial one needs a lexical judgement; uncertain cases are not assigned. Empezar a / acabar de / tratar de + infinitive may receive both verb_governed and infinitive_gerund_complements (legitimate multilabel overlap).

### `prepositions.preposition_article_contraction` - Preposition and article contraction
- Concept: A contracted preposition + definite-article form. In this taxonomy the label exists for Spanish only.
- Assign when (Spanish): al (a + el) and del (de + el).
- Do NOT assign when (Spanish): a la, de la, a los, de los (no fusion); a preposition followed by a noun with no article.
- Positive examples: Voy al mercado. | El libro del niño.
- Negative examples: Voy a la escuela.

## negation - Negation

### `negation.sentential_negation` - Sentential negation
- Concept: A negation operator that negates the clause.
- Assign when (Spanish): no before the verb (No tengo dinero; No quiero ir) or negating a non-finite verb inside a clause (Es mejor no ir).
- Do NOT assign when (Spanish): Interjection, answer or tag no (No, gracias; Creo que no; ¿no?); a negative word alone (nadie, nunca: negative_polarity_words).
- Positive examples: No tengo dinero. | Ella no vive aquí.
- Negative examples: No, gracias. | Nadie vive aquí.
- Boundaries: A sentence such as No veo a nadie receives both this label (no) and negative_polarity_words (nadie).

### `negation.negative_polarity_words` - Negative words and double negation
- Concept: A negative pronoun, determiner, adverb or conjunction.
- Assign when (Spanish): nadie, nada, nunca, jamás, ninguno/ningún/ninguna, tampoco, ni ... ni (including with a preverbal no: negative concord).
- Do NOT assign when (Spanish): Plain no; lexically negative words (imposible, infeliz).
- Positive examples: No veo a nadie. | Nunca como carne.
- Negative examples: No como carne. | Es imposible.
- Boundaries: No + noun in English (I have no money) counts here, not as sentential_negation, because no operator not/n't is present.

## questions - Questions

### `questions.wh_questions` - Wh- questions
- Concept: A direct question introduced by an interrogative word.
- Assign when (Spanish): qué, quién(es), dónde, cuándo, cómo, por qué, cuál(es), cuánto/a/os/as as the interrogative of a direct question, also after a preposition (¿De dónde eres?, ¿A qué hora llegas?).
- Do NOT assign when (Spanish): Yes/no questions; a direct yes/no question that merely embeds a wh- clause (¿Sabes dónde vive?: yes_no_questions only); indirect questions (No sé dónde vive); relative uses; exclamatives (¡Qué bonito!).
- Positive examples: ¿Dónde vives? | ¿Qué quieres comer?
- Negative examples: No sé dónde vive. | ¿Vives aquí?
- Boundaries: Prompts may lack question marks or capitalization; the interrogative word and sentence type decide.

### `questions.yes_no_questions` - Yes/no questions
- Concept: A direct question expecting yes or no that is not introduced by an interrogative word.
- Assign when (Spanish): A direct yes/no question: declarative order marked by ¿...? (¿Tú vienes?) or verb-subject inversion (¿Vive ella aquí?, ¿Tienes hambre?); also a direct yes/no question that embeds a wh- clause (¿Sabes dónde vive?).
- Do NOT assign when (Spanish): Wh- questions; declaratives; a bare tag (..., ¿verdad?); alternative questions with o (¿Quieres té o café?); indirect questions (No sé si viene).
- Positive examples: ¿Tienes hambre?
- Negative examples: ¿Dónde está el coche? | Tienes hambre.
- Boundaries: Without punctuation, a Spanish yes/no question has no formal marker; evidence is restricted to what the prompt shows.

## clause_structure - Clause structure and linking

### `clause_structure.connectors` - Clause connectors
- Concept: A coordinating or subordinating connector joining two clauses that each have their own verb.
- Assign when (Spanish): y/e, pero, o, sino, porque, ya que, aunque, cuando, mientras, si, así que, para que, hasta que, antes de que joining two clauses; conjunctive adverbs (sin embargo, por eso) only when they join two clauses in one sentence.
- Do NOT assign when (Spanish): Coordination of nouns, adjectives or phrases (sal y pimienta); relative que; complementizer que after a verb of saying/thinking (Creo que viene); si or an interrogative word introducing an indirect question (No sé si viene); prepositional use (hasta las ocho).
- Positive examples: Ella duerme y él trabaja. | Salgo porque llueve poco.
- Negative examples: Sal y pimienta. | Creo que viene.
- Boundaries: Coordinated finite predicates with their own verb count (She opened the letter and left); coordinated infinitives, participles, gerunds, adjectives or nouns do not.

### `clause_structure.relative_clauses` - Relative clauses
- Concept: A clause introduced by an overt relativizer that modifies a noun.
- Assign when (Spanish): que, quien(es), donde, cuyo, el cual modifying a noun (La mujer que vive aquí; el lugar donde nací).
- Do NOT assign when (Spanish): Interrogative qué/dónde; complementizer que (Creo que viene); comparative que (más alto que); free relatives (Lo que quiero es dormir).
- Positive examples: La mujer que vive aquí es mi tía.
- Negative examples: Creo que viene.
- Boundaries: English zero relatives are intentionally not assigned; this under-detection is a documented limitation.

### `clause_structure.infinitive_gerund_complements` - Infinitive and gerund complements
- Concept: A non-modal main verb whose complement is an infinitive or a gerund/-ing form.
- Assign when (Spanish): querer, necesitar, desear, saber, gustar, preferir, pensar, esperar, decidir + infinitive; empezar a, acabar de, dejar de, tratar de + infinitive; seguir/continuar + gerundio; gustar/encantar + infinitive (Me gusta bailar: counted by listing although the infinitive is formally the subject); dejar/hacer + infinitive (Déjame ir).
- Do NOT assign when (Spanish): Modal periphrases (poder, deber, tener que, hay que: modal_verbs); ir a + infinitive (future_reference); estar + gerundio; haber + participle; adjunct infinitives (antes de salir); adjective/noun + infinitive (fácil de hacer, listo para salir); infinitive as subject other than the listed gustar-type verbs.
- Positive examples: Quiero comer pizza. | Ella sigue trabajando. | Quiero ir a nadar.
- Negative examples: Puedo comer pizza. | Voy a comer pizza. | Estoy comiendo pizza. | Voy a la playa a nadar.
- Boundaries: ir a / be going to + infinitive as a future periphrasis is an auxiliary periphrasis (like tener que), not a verb that takes a complement: it is assigned to future_reference only (Voy a comer; I am going to eat). Movement ir/go with an explicit destination or motion reading followed by a purpose infinitive (Voy a la playa a nadar; I am going to the beach to swim) is a purpose adjunct, not a complement: not assigned. The test is the governing verb, not the word ir/go: when ir/go is itself the infinitive complement of a listed verb (Quiero ir a nadar; I want to go swimming), the pattern is querer/want + infinitive and is assigned.

### `clause_structure.existential_constructions` - Existential constructions
- Concept: A dedicated existential construction that asserts the existence or presence of something.
- Assign when (Spanish): Any form of impersonal haber (hay, había, habrá, habría, hubo, ha habido, haya).
- Do NOT assign when (Spanish): Locational estar (El banco está cerca); tener for possession; hay que / haber de + infinitive (modal_verbs).
- Positive examples: Hay un café cerca de aquí.
- Negative examples: El café está cerca. | Tengo dos hermanos.

### `clause_structure.passive_voice` - Passive voice
- Concept: A passive construction in which the patient or theme is the grammatical subject.
- Assign when (Spanish): ser + participio (La casa fue construida por Pedro) or the reflexive passive: se + 3rd-person verb with a patient noun (Se venden zapatos; Se habla español).
- Do NOT assign when (Spanish): estar + participio as a resulting state (La puerta está cerrada); ser + participle used as a plain adjective with no agent or event reading (Es aburrido, Es casado); impersonal se with no patient (Se vive bien aquí); participles in perfect tenses; active sentences.
- Positive examples: La casa fue construida en 1990. | Se venden zapatos.
- Negative examples: La puerta está cerrada. | Es aburrido. | Ellos han comido.
- Boundaries: Spanish se-passives receive passive_voice and not reflexive_constructions.

## lexical_phraseology - Fixed phrases, numbers and time

### `lexical_phraseology.formulaic_expressions` - Formulaic expressions
- Concept: The prompt is, or contains as a separable utterance, a conventional social formula or an opaque idiom whose form is not built word by word. A politeness marker integrated into a request (please, por favor inside a sentence) is not a formula.
- Assign when (Spanish): Greetings, farewells, thanks, apologies, wishes, fixed phrases and opaque idioms (Buenos días, De nada, Por favor, Mucho gusto, Lo siento, Hasta luego, Feliz cumpleaños, tomar el pelo).
- Do NOT assign when (Spanish): A compositional sentence with ordinary words; free collocations; fixed light-verb collocations (tener hambre, hace frío); please/por favor inside a sentence.
- Positive examples: Buenas noches. | De nada. | Hasta luego.
- Negative examples: La sopa está caliente.
- Boundaries: Borderline fixed collocations are not assigned. Opaque-formula exception (the only suppression rule in this taxonomy): a prompt whose words all belong to the closed inventory below receives formulaic_expressions and no other label. The inventory is a closed list of whole strings, applied by exact membership and never extended by analogy. Spanish: Por favor, De nada, Hasta luego, Buenos días, Buenas tardes, Buenas noches. English: Good morning, Good evening, Good night, You're welcome. Every other conventional formula is analysable: it receives formulaic_expressions and also keeps every normal grammar label. This holds for formulas with a verb, a person or tense slot or an open slot (Me llamo Ana, Lo siento, Mucho gusto, How are you?, I'm sorry, Nice to meet you, See you later) and equally for formulas without a verb that are not in the inventory (Feliz cumpleaños, Hola, Gracias, Hasta mañana, Happy birthday, Hello, Thank you). Being a formula never suppresses; only membership in the inventory does. A formula inside a larger sentence suppresses nothing: in Dile buenos días a tu madre or Say good morning to her the grammar labels of the whole sentence are assigned. A prompt made only of inventory strings, with an optional vocative (a name or a title such as señor or Ana), a coordinating y/and and punctuation (Buenos días, señor; Buenas noches y hasta luego; Good morning, and good night), is still 'only formulas' and receives formulaic_expressions only, so the vocative does not yield formal_informal_address; any other word keeps its labels, so ¡Hola y adiós! (Hola and adiós are not inventory strings) is analysable. Suppression is never a pedagogical-importance veto. Single-word cries and interjections (¡Socorro!, Help!) are a documented boundary case: they may be marked uncertain by a reviewer and are not resolved by a rule.

### `lexical_phraseology.numbers_dates_time` - Numbers, dates and clock time
- Concept: A cardinal or ordinal numeral, date, price or clock-time expression.
- Assign when (Spanish): Numerals (dos, veinte, primero), dates (el cinco de mayo), years, mil, fractions, prices (diez euros), clock times (Son las tres), digits; weekday/month names only as part of a dated expression.
- Do NOT assign when (Spanish): un/una as the indefinite article (Un perro corre; articles); indefinite quantifiers (mucho); primero as a discourse adverb (Primero, abre el libro).
- Positive examples: Tengo dos hermanos. | Son las tres.
- Negative examples: Un perro corre.
- Boundaries: Singular un/una and a/an are articles unless explicitly contrastive 'one'. Articles inside clock-time and date expressions are labelled normally. A partitive one/uno (one of my friends, uno de mis amigos, una de ellas) is the cardinal numeral and counts; the substitute pronoun one (the red one, a new one) does not. noon, midnight, mediodía and medianoche name exact clock times and count; day parts (tonight, esta noche, esta tarde, morning) do not. A weekday or month name counts only inside a dated expression (el cinco de mayo, May fifth, el lunes 5 de mayo); a bare weekday (on Friday, el lunes), with or without every/cada, is not a date.

