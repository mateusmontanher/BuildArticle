"""Candidate catalog: every subject that was considered for taxonomy v1.

A candidate is a *construct that can be recognised in the sentence of an exercise*. The catalog
holds the human-readable definition, the UD evidence rule, the criterion given to independent
reviewers (different wording on purpose: reviewers judge the sentence, not the parse) and the
known limitations. Which candidates enter ``taxonomy-v1.json`` is decided by the support protocol
in ``design.py`` from observed counts, not here.

``languages`` is the *applicable* language set (where the construct exists and the rule is
meaningful); the final scope can be narrower when a track has too little support.
"""

from __future__ import annotations

from dataclasses import dataclass

from buildarticle.data.taxonomy.models import Language

ALL: tuple[Language, ...] = ("en", "es", "fr")


@dataclass(frozen=True)
class Candidate:
    id: str
    name: str
    family: str
    definition: str
    ud_evidence_rule: str
    reviewer_criterion: str
    languages: tuple[Language, ...]
    known_limitations: str
    requires_dependencies: bool
    interpretable: bool = True
    exclusion_note: str = ""


def _c(
    id: str,
    name: str,
    family: str,
    definition: str,
    rule: str,
    criterion: str,
    limitations: str,
    languages: tuple[Language, ...] = ALL,
    dep: bool = True,
) -> Candidate:
    return Candidate(id, name, family, definition, rule, criterion, languages, limitations, dep)


CANDIDATES: tuple[Candidate, ...] = (
    _c(
        "verb.present_simple",
        "Present simple (finite present-tense verb)",
        "verb.tense",
        "The sentence contains a finite verb (including the copula and English do-support) in the "
        "simple present tense.",
        "Finite VERB/AUX with Tense=Pres (not Mood=Imp), not the auxiliary of a compound, "
        "progressive or modal construction (English do/does is a tense carrier). Corroboration: "
        "PTB tag VBZ/VBP, clause-head dependency label.",
        "A verb in the simple present (He eats, Ellos comen, Je mange, I am, Do you like). Not the "
        "present auxiliary inside a perfect, progressive or modal+infinitive.",
        "Tense features of the SLAM parse are noisy for short sentences and for es/fr verbs; the "
        "very high frequency makes this tag a weak discriminator.",
    ),
    _c(
        "verb.past_simple",
        "Simple past / preterite",
        "verb.tense",
        "The sentence contains a finite verb in a simple past tense (English simple past, Spanish "
        "preterite, French passe simple).",
        "Finite VERB/AUX with Tense=Past (VerbForm Fin), not an auxiliary of a compound form "
        "(English did-support counts). Corroboration: PTB tag VBD, clause-head dependency.",
        "A verb in a simple past tense (walked, was, comio, fue, hablo). Compound pasts (have + "
        "participle, haber/avoir + participle) belong to verb.perfect; the Spanish/French "
        "imperfect belongs to verb.past_imperfect.",
        "Spanish and French preterite/perfect distinctions depend on the parser's Tense feature; "
        "no suffix check exists for irregular preterites.",
    ),
    _c(
        "verb.past_imperfect",
        "Imperfect past (Spanish/French)",
        "verb.tense",
        "The sentence contains a finite verb in the imperfect (habitual or ongoing past).",
        "Finite VERB/AUX with Tense=Imp that is not the auxiliary of a compound form; the regular "
        "imperfect endings (Spanish -aba/-ia, French -ais/-ait/-ions/-aient, plus era/iba) "
        "corroborate; a mismatch is recorded as a conflict (support score 0.5).",
        "A verb in the imperfect (hablaba, comia, era, iba, faisais, etait).",
        "Only the regular endings are checked; the feature is often wrong on non-verbs.",
        languages=("es", "fr"),
    ),
    _c(
        "verb.perfect",
        "Perfect (compound) tenses",
        "verb.aspect",
        "The sentence has a perfect construction: an auxiliary (have, haber, avoir, etre) with a "
        "past participle.",
        "A token with dep=aux whose head has VerbForm=Part (or PTB VBN); English additionally "
        "requires a form of have.",
        "Auxiliary + past participle forming a compound tense (has eaten, ha comido, a mange, "
        "est alle, avait accepte). Passives (be + participle) are verb.passive.",
        "Present perfect, pluperfect and future perfect are not distinguished.",
    ),
    _c(
        "verb.progressive",
        "Progressive / continuous",
        "verb.aspect",
        "The sentence has a be/estar + gerund construction (English be + -ing, Spanish estar + "
        "-ando/-iendo).",
        "A token with VerbForm=Ger (or PTB VBG) that has a dep=aux child whose form is a form of "
        "be (English) or estar (Spanish).",
        "An -ing/-ando/-iendo verb preceded by be/estar expressing an action in progress (am "
        "reading, estoy leyendo). 'going to' + verb is verb.future.",
        "French has no regular progressive in this data; 'going to' is excluded to avoid overlap.",
        languages=("en", "es"),
    ),
    _c(
        "verb.future",
        "Future reference",
        "verb.tense",
        "The sentence expresses future time through a future tense, will/shall, going to + verb, "
        "or the periphrastic ir a/aller + infinitive.",
        "Tense=Fut on a finite verb (Spanish/French; suffix corroboration or conflict), English "
        "will/'ll/shall (PTB MD), going to + verb, es/fr ir/aller as auxiliary of an infinitive.",
        "A future form: will/shall/'ll, going to + verb, futuro simple (comere, mangerai), voy a "
        "+ infinitive, vais + infinitive.",
        "The present tense used with future meaning is not detected.",
    ),
    _c(
        "verb.conditional",
        "Conditional mood",
        "verb.mood",
        "The sentence contains a conditional verb form (would, condicional, conditionnel).",
        "Mood=Cnd on a finite verb with suffix check (es/fr); English would (MD).",
        "A conditional form (would eat, comeria, mangerais).",
        "Rare in the data (see design report); parser marks it inconsistently.",
    ),
    _c(
        "verb.subjunctive",
        "Subjunctive mood",
        "verb.mood",
        "The sentence contains a subjunctive verb form.",
        "Mood=Sub on a finite verb.",
        "A subjunctive form (que venga, qu'il vienne).",
        "Rare and heavily over-assigned by the parser to ordinary past/present verbs.",
    ),
    _c(
        "verb.imperative",
        "Imperative mood",
        "verb.mood",
        "The sentence contains an imperative (command or request form).",
        "VERB/AUX with Mood=Imp; corroboration PTB VB and clause-head dependency.",
        "A command or instruction (Turn left, Come here, Venez ici).",
        "Spanish imperatives are not marked with Mood=Imp by the parser: not covered for es.",
        languages=("en", "fr"),
    ),
    _c(
        "verb.modal",
        "Modal verbs",
        "verb.auxiliary",
        "The sentence contains a modal verb of ability, permission, possibility or obligation "
        "(can, must, should; poder, deber; pouvoir, devoir, falloir).",
        "English: PTB MD or dep=aux word in the modal list (excluding will/would). Spanish/French: "
        "form from a closed list of poder/deber and pouvoir/devoir/falloir forms, corroborated by "
        "an infinitive complement. Volition verbs (want, querer, vouloir) are excluded.",
        "A modal (can, could, may, might, must, should; puedo, debo; peux, dois, il faut) + verb. "
        "Not will/would (future/conditional); tener que and avoir besoin de are out of scope.",
        "Closed form lists cover frequent forms only; tener que and avoir besoin are not covered.",
    ),
    _c(
        "verb.do_support",
        "English do-support",
        "verb.auxiliary",
        "The English sentence uses do/does/did as an auxiliary before a bare verb (questions, "
        "negation, emphasis).",
        "dep=aux token whose form is do/does/did and whose head is a bare infinitive (VB).",
        "do/does/did + bare verb (Do you like it, She does not eat, I did not go).",
        "English only.",
        languages=("en",),
    ),
    _c(
        "verb.copula",
        "Copula (linking verb)",
        "verb.auxiliary",
        "The sentence links a subject to a predicate with a copula (be, ser/estar, etre).",
        "A token with dep=cop; a form of be/ser/estar/etre corroborates.",
        "A form of be/ser/estar/etre linking subject and a noun/adjective/adverb predicate "
        "(She is tall, Es mi amigo, Il est grand).",
        "Auxiliary be in progressive/passive is not the copula.",
    ),
    _c(
        "verb.passive",
        "Passive voice",
        "verb.voice",
        "The sentence has a passive construction.",
        "Voice=Pass on a verb, or a dep=auxpass / dep=nsubjpass dependent of a predicate.",
        "A passive (was written, fue escrito, a ete pris): subject undergoes the action.",
        "The parser marks few passives, mainly in English; Spanish se-passives are not covered.",
    ),
    _c(
        "verb.infinitive_clause",
        "Infinitive complement or clause",
        "verb.nonfinite",
        "The sentence has an infinitive verb as the complement or adjunct of another predicate.",
        "A VERB/AUX with VerbForm=Inf and dep in {xcomp, ccomp, advcl, acl, csubj}.",
        "An infinitive that depends on another verb or noun (want to eat, quiero dar, "
        "j'aime dire). Bare infinitives after modals count only if they are complements.",
        "Infinitives after an auxiliary are labelled ROOT by the parser and are not counted.",
    ),
    _c(
        "verb.gerund",
        "Gerund / -ing form (non-progressive)",
        "verb.nonfinite",
        "The sentence has a gerund or -ing form that is not part of a progressive.",
        "A token with VerbForm=Ger (PTB VBG) without an aux child.",
        "An -ing/-ando/-iendo form used as a noun, adjunct or complement (I like reading).",
        "Spanish gerunds are mostly parsed as ordinary verbs.",
        languages=("en", "es"),
    ),
    _c(
        "agreement.third_person_s",
        "Third-person singular -s (English)",
        "agreement",
        "The English sentence has a present-tense verb in the third person singular (-s form).",
        "PTB tag VBZ (corroborated by Tense=Pres).",
        "A verb with the third-person -s ending (eats, goes, has, is).",
        "English only; subject-verb agreement in Spanish and French is carried by the tense "
        "subjects and is not a separate subject.",
        languages=("en",),
        dep=False,
    ),
    _c(
        "agreement.gender_noun_phrase",
        "Gender agreement in the noun phrase",
        "agreement",
        "The sentence has a determiner or adjective that agrees in grammatical gender with a "
        "noun (Spanish/French).",
        "A NOUN with a Gender feature that has a det/amod/nmod:poss child with a Gender feature, "
        "or a predicate ADJ with Gender whose subject has Gender.",
        "A noun together with a determiner or adjective that must agree with its gender "
        "(el libro rojo, la casa roja, une voiture).",
        "Presence of the construct, not correctness of agreement. English has no such "
        "construct, so it is not applicable to en.",
        languages=("es", "fr"),
    ),
    _c(
        "noun.plural",
        "Plural nouns",
        "noun",
        "The sentence contains a plural common noun.",
        "NOUN with Number=Plur; PTB NNS and a plural ending corroborate.",
        "A plural common noun (books, libros, chaussures).",
        "Invariable plurals and uncountable nouns may be missed.",
        dep=False,
    ),
    _c(
        "noun.proper",
        "Proper nouns and names",
        "noun",
        "The sentence contains a proper noun (names of people, places, months, days).",
        "PROPN (corroborated by PTB NNP/NNPS).",
        "A name of a person, place, month or day (Maria, Monday, Europe).",
        "The parser labels some pronouns and sentence-initial words PROPN.",
        dep=False,
    ),
    _c(
        "det.article",
        "Articles",
        "determiner",
        "The sentence contains a definite or indefinite article (or French partitive).",
        "DET with PronType=Art or Definite=Def/Ind (corroborated by dep=det).",
        "A definite or indefinite article (the, a, an, el, una, le, des).",
        "Definite and indefinite articles are not distinguished; the tag covers about half of all "
        "items.",
        dep=False,
    ),
    _c(
        "det.possessive",
        "Possessives",
        "determiner",
        "The sentence contains a possessive determiner, pronoun or 's/'.",
        "dep=nmod:poss, Poss=Yes on DET/PRON, or PTB PRP$/POS.",
        "A possessive (my, your, his, 's; mi, su; ma, leur).",
        "Possessive pronouns used independently (mine, el mio) are not specifically covered.",
        dep=False,
    ),
    _c(
        "det.demonstrative",
        "Demonstratives",
        "determiner",
        "The sentence contains a demonstrative determiner or pronoun.",
        "PronType=Dem on DET/PRON whose form is in the closed demonstrative list; PronType=Dem on "
        "any other form is recorded as a conflict (the French parser labels un/une/des Dem).",
        "A demonstrative (this, those, este, esa, ce, cette, ca).",
        "French c' (c'est) is treated as a demonstrative only via PronType=Dem + list.",
        dep=False,
    ),
    _c(
        "pron.subject",
        "Subject pronouns",
        "pronoun",
        "The sentence contains a personal pronoun used as a subject.",
        "PRON with dep in {nsubj, nsubjpass} and PronType=Prs or Case=Nom (or a form from the "
        "closed subject-pronoun list).",
        "A subject pronoun (I, he, they, yo, ella, je, ils).",
        "Dropped subjects (Spanish) have no token and are not tagged.",
    ),
    _c(
        "pron.object",
        "Object pronouns",
        "pronoun",
        "The sentence contains a personal pronoun used as a direct, indirect or prepositional "
        "object (including clitics).",
        "PRON with PronType=Prs or Case in Acc/Dat and dep in {dobj, iobj} or governed by a case "
        "marker.",
        "An object pronoun (me, him, them, me, lo, le, les, te).",
        "Clitic pronouns are parsed inconsistently.",
    ),
    _c(
        "pron.reflexive",
        "Reflexive pronouns",
        "pronoun",
        "The sentence contains a reflexive pronoun.",
        "Reflex=Yes on any token.",
        "A reflexive pronoun (se, me levanto, themselves).",
        "Rare outside Spanish.",
    ),
    _c(
        "question.interrogative",
        "Questions",
        "syntax",
        "The sentence is or contains a question: an interrogative word or subject-auxiliary "
        "inversion.",
        "A wh-word (PronType=Int, PTB WP/WRB/WDT, or a closed word list) near the sentence start "
        "before any verb; or (English) an auxiliary/copula/modal before its subject at the left "
        "edge; or (French) a hyphen inversion verb-pronoun.",
        "A direct question (Where are you, Do you like tea, Que veux-tu, Que quieres). Embedded "
        "questions inside a statement do not count.",
        "No punctuation is available in the tokens, so rising-intonation yes/no questions "
        "without inversion are missed; the prompt text is deliberately not used.",
    ),
    _c(
        "neg.negation",
        "Negation",
        "syntax",
        "The sentence contains a negation (not, n't, never, no, nunca, ne ... pas).",
        "A token with dep=neg (corroborated by the negation word list) or PronType=Neg; "
        "unambiguous negation words are accepted as lexical fallback.",
        "A negative word or particle (not, n't, never, nobody, no, nunca, nada, ne ... pas, "
        "jamais). A bare 'No' answer counts only if it negates a clause.",
        "Spanish 'no' as an answer and 'ni' are not tagged without a dep=neg label.",
    ),
    _c(
        "adj.use",
        "Adjectives",
        "modifier",
        "The sentence contains an adjective used attributively or predicatively.",
        "ADJ (not a participle) with dep in {amod, ROOT, xcomp, conj, ccomp}; PTB JJ corroborates.",
        "An adjective describing a noun or a subject (big house, the house is big).",
        "Participial adjectives are excluded; about a quarter of items carry this tag.",
    ),
    _c(
        "order.postnominal_adjective",
        "Adjective after the noun",
        "syntax.order",
        "The sentence has an adjective placed after the noun it modifies (typical order in "
        "Spanish and French, reversed in English).",
        "ADJ with dep=amod whose head is a NOUN and that follows it.",
        "An attributive adjective placed after its noun (casa roja, voiture rouge).",
        "Not applicable to English; position is read from the parse.",
        languages=("es", "fr"),
    ),
    _c(
        "comparison.degree",
        "Comparison and degree",
        "modifier",
        "The sentence contains a comparative or superlative.",
        "Degree in {Cmp, Sup, Abs} (PTB JJR/JJS/RBR/RBS corroborate); lexical fallback for "
        "English 'than' and French plus/moins/aussi ... que.",
        "A comparative or superlative (bigger, more than, el mejor, mayor, plus grand que).",
        "French has almost no Degree features: only the lexical fallback applies.",
        languages=ALL,
        dep=False,
    ),
    _c(
        "num.numeral",
        "Numerals",
        "modifier",
        "The sentence contains a cardinal or ordinal number word.",
        "NUM or dep=nummod; NumType corroborates.",
        "A number word (two, twelve, dos, quince, douze, first).",
        "Digits are not present in the data.",
    ),
    _c(
        "prep.use",
        "Prepositions",
        "function_words",
        "The sentence contains a preposition introducing a noun phrase.",
        "ADP with dep=case; PTB IN corroborates.",
        "A preposition before a noun phrase (in, on, with, en, de, a, avec).",
        "ADP tokens labelled mark/mwe (for example Spanish 'a' before an infinitive) are not "
        "counted.",
    ),
    _c(
        "adv.modifier",
        "Adverbs",
        "modifier",
        "The sentence contains an adverb modifying a verb, adjective or clause.",
        "ADV with dep=advmod (not a wh-adverb); PTB RB corroborates.",
        "An adverb (quickly, always, muy, bien, tres).",
        "Negation adverbs are covered by neg.negation and are not excluded here.",
    ),
    _c(
        "conj.coordination",
        "Coordination",
        "syntax",
        "The sentence coordinates words or phrases with a conjunction.",
        "dep=cc (CONJ) or dep=conj.",
        "A coordinating conjunction (and, or, but, y, o, et, mais) linking items.",
        "Lists without conjunctions are not detected.",
    ),
    _c(
        "clause.subordinate",
        "Subordinate and relative clauses",
        "syntax",
        "The sentence contains a subordinate clause (complement, adverbial or relative).",
        "dep=mark on a conjunction/adverb/pronoun, or dep in {acl:relcl, ccomp, advcl, csubj} on a "
        "verb; subordinator word list corroborates.",
        "A clause introduced by a subordinator or relative word (because, that, if, que, quand, "
        "which).",
        "Infinitival marks (to, a, de) are excluded; relative and complement clauses are merged.",
    ),
    _c(
        "exist.existential",
        "Existential constructions",
        "syntax",
        "The sentence has an existential construction (there is, hay, il y a).",
        "dep=expl with there (en) or y (fr); Spanish 'hay' as a lexical fallback.",
        "'There is/are', 'hay', 'il y a' introducing the existence of something.",
        "Spanish coverage is lexical only.",
    ),
    _c(
        "discourse.interjection",
        "Interjections and discourse markers",
        "discourse",
        "The sentence contains an interjection, greeting or discourse particle.",
        "INTJ or dep=discourse.",
        "A greeting, filler or discourse word (hello, thanks, oui, well).",
        "The Spanish parse has no INTJ/discourse labels in this data: not covered for es.",
        dep=False,
    ),
)

CANDIDATE_BY_ID: dict[str, Candidate] = {c.id: c for c in CANDIDATES}
