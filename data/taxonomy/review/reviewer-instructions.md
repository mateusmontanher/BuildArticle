# Reviewer instructions: taxonomy audit pilot (Gate B)

You are an **AI-assisted independent reviewer**. Your labels are an independent second opinion used to audit an automatic classifier. They are **not** human ground truth and must never be described as such.

## Rules (read carefully)

1. **Be blind.** Use only your packet file (`packet-A.json` or `packet-B.json`) and this file. Do not open any other file of the repository or any other reviewer's file. In particular do not look for classifier output, annotation tables, pilot sample files, student outcomes or error labels: none is needed, and using them invalidates the audit.
2. **Be independent.** Do not consult the other reviewer. Decide every item alone.
3. **Judge the sentence.** Each item is one exercise sentence in the language being learned (`language`: en, es or fr), given as tokens with Universal-Dependencies-style annotation (`pos`, `morph`, `dep_label`, `dep_head`; `dep_head` 0 = root) and, for two of three formats, the learner's prompt in the other language. **The annotation comes from an automatic parser and is often wrong** (short sentences, es/fr verbs, sentence-initial words). Decide by reading the sentence as a language teacher would; use the annotation only as a hint. The prompt is context, not evidence of what the student found hard.
4. **Tags mean presence, not difficulty.** A tag says the construct is present in the sentence. You are NOT asked what a student would get wrong and you must not infer a cause of any error.
5. **Multi-label.** Assign every subject whose construct is present, from the list below, using only subjects whose `languages` include the item's language. Use the exact subject ids. Include a subject when you judge it more likely present than not. If no subject applies, set `unclassifiable` to true with an empty `tags` list; never invent a subject: unclassifiable is a legitimate answer.
6. **One output line per item**, in the same order as the packet is convenient but not required. Review every item of your packet.

## Output

Write a JSON Lines file (`review-A.jsonl` or `review-B.jsonl`), one JSON object per line, UTF-8, with exactly these fields:

```json
{"item_key": "<copied from the packet>", "tags": ["subject.id", "..."], "unclassifiable": false, "note": "<optional, short, free text>"}
```

`unclassifiable` must be `true` exactly when `tags` is empty. `note` may mention a doubt (for example a parser error) and must not mention any classifier.

## Taxonomy v1.0.0: subjects and what counts

Subject ids are stable. The criterion is what to look for in the sentence.

| id | name | languages | definition | criterion |
| --- | --- | --- | --- | --- |
| `adj.use` | Adjectives | en,es,fr | The sentence contains an adjective used attributively or predicatively. | An adjective describing a noun or a subject (big house, the house is big). |
| `adv.modifier` | Adverbs | en,es,fr | The sentence contains an adverb modifying a verb, adjective or clause. | An adverb (quickly, always, muy, bien, tres). |
| `agreement.gender_noun_phrase` | Gender agreement in the noun phrase | es,fr | The sentence has a determiner or adjective that agrees in grammatical gender with a noun (Spanish/French). | A noun together with a determiner or adjective that must agree with its gender (el libro rojo, la casa roja, une voiture). |
| `agreement.third_person_s` | Third-person singular -s (English) | en | The English sentence has a present-tense verb in the third person singular (-s form). | A verb with the third-person -s ending (eats, goes, has, is). |
| `clause.subordinate` | Subordinate and relative clauses | en,es,fr | The sentence contains a subordinate clause (complement, adverbial or relative). | A clause introduced by a subordinator or relative word (because, that, if, que, quand, which). |
| `comparison.degree` | Comparison and degree | en,es | The sentence contains a comparative or superlative. | A comparative or superlative (bigger, more than, el mejor, mayor, plus grand que). |
| `conj.coordination` | Coordination | en,es,fr | The sentence coordinates words or phrases with a conjunction. | A coordinating conjunction (and, or, but, y, o, et, mais) linking items. |
| `det.article` | Articles | en,es,fr | The sentence contains a definite or indefinite article (or French partitive). | A definite or indefinite article (the, a, an, el, una, le, des). |
| `det.demonstrative` | Demonstratives | en,es,fr | The sentence contains a demonstrative determiner or pronoun. | A demonstrative (this, those, este, esa, ce, cette, ca). |
| `det.possessive` | Possessives | en,es,fr | The sentence contains a possessive determiner, pronoun or 's/'. | A possessive (my, your, his, 's; mi, su; ma, leur). |
| `discourse.interjection` | Interjections and discourse markers | en,fr | The sentence contains an interjection, greeting or discourse particle. | A greeting, filler or discourse word (hello, thanks, oui, well). |
| `exist.existential` | Existential constructions | en,fr | The sentence has an existential construction (there is, hay, il y a). | 'There is/are', 'hay', 'il y a' introducing the existence of something. |
| `neg.negation` | Negation | en,es,fr | The sentence contains a negation (not, n't, never, no, nunca, ne ... pas). | A negative word or particle (not, n't, never, nobody, no, nunca, nada, ne ... pas, jamais). A bare 'No' answer counts only if it negates a clause. |
| `noun.plural` | Plural nouns | en,es,fr | The sentence contains a plural common noun. | A plural common noun (books, libros, chaussures). |
| `noun.proper` | Proper nouns and names | en,es,fr | The sentence contains a proper noun (names of people, places, months, days). | A name of a person, place, month or day (Maria, Monday, Europe). |
| `num.numeral` | Numerals | en,es,fr | The sentence contains a cardinal or ordinal number word. | A number word (two, twelve, dos, quince, douze, first). |
| `order.postnominal_adjective` | Adjective after the noun | es,fr | The sentence has an adjective placed after the noun it modifies (typical order in Spanish and French, reversed in English). | An attributive adjective placed after its noun (casa roja, voiture rouge). |
| `prep.use` | Prepositions | en,es,fr | The sentence contains a preposition introducing a noun phrase. | A preposition before a noun phrase (in, on, with, en, de, a, avec). |
| `pron.object` | Object pronouns | en,es,fr | The sentence contains a personal pronoun used as a direct, indirect or prepositional object (including clitics). | An object pronoun (me, him, them, me, lo, le, les, te). |
| `pron.subject` | Subject pronouns | en,es,fr | The sentence contains a personal pronoun used as a subject. | A subject pronoun (I, he, they, yo, ella, je, ils). |
| `question.interrogative` | Questions | en,es,fr | The sentence is or contains a question: an interrogative word or subject-auxiliary inversion. | A direct question (Where are you, Do you like tea, Que veux-tu, Que quieres). Embedded questions inside a statement do not count. |
| `verb.copula` | Copula (linking verb) | en,es,fr | The sentence links a subject to a predicate with a copula (be, ser/estar, etre). | A form of be/ser/estar/etre linking subject and a noun/adjective/adverb predicate (She is tall, Es mi amigo, Il est grand). |
| `verb.do_support` | English do-support | en | The English sentence uses do/does/did as an auxiliary before a bare verb (questions, negation, emphasis). | do/does/did + bare verb (Do you like it, She does not eat, I did not go). |
| `verb.future` | Future reference | en,es,fr | The sentence expresses future time through a future tense, will/shall, going to + verb, or the periphrastic ir a/aller + infinitive. | A future form: will/shall/'ll, going to + verb, futuro simple (comere, mangerai), voy a + infinitive, vais + infinitive. |
| `verb.imperative` | Imperative mood | en | The sentence contains an imperative (command or request form). | A command or instruction (Turn left, Come here, Venez ici). |
| `verb.infinitive_clause` | Infinitive complement or clause | en,es,fr | The sentence has an infinitive verb as the complement or adjunct of another predicate. | An infinitive that depends on another verb or noun (want to eat, quiero dar, j'aime dire). Bare infinitives after modals count only if they are complements. |
| `verb.modal` | Modal verbs | en,es,fr | The sentence contains a modal verb of ability, permission, possibility or obligation (can, must, should; poder, deber; pouvoir, devoir, falloir). | A modal (can, could, may, might, must, should; puedo, debo; peux, dois, il faut) + verb. Not will/would (future/conditional); tener que and avoir besoin de are out of scope. |
| `verb.passive` | Passive voice | en,fr | The sentence has a passive construction. | A passive (was written, fue escrito, a ete pris): subject undergoes the action. |
| `verb.past_imperfect` | Imperfect past (Spanish/French) | es,fr | The sentence contains a finite verb in the imperfect (habitual or ongoing past). | A verb in the imperfect (hablaba, comia, era, iba, faisais, etait). |
| `verb.past_simple` | Simple past / preterite | en,es | The sentence contains a finite verb in a simple past tense (English simple past, Spanish preterite, French passe simple). | A verb in a simple past tense (walked, was, comio, fue, hablo). Compound pasts (have + participle, haber/avoir + participle) belong to verb.perfect; the Spanish/French imperfect belongs to verb.past_imperfect. |
| `verb.perfect` | Perfect (compound) tenses | en,es,fr | The sentence has a perfect construction: an auxiliary (have, haber, avoir, etre) with a past participle. | Auxiliary + past participle forming a compound tense (has eaten, ha comido, a mange, est alle, avait accepte). Passives (be + participle) are verb.passive. |
| `verb.present_simple` | Present simple (finite present-tense verb) | en,es,fr | The sentence contains a finite verb (including the copula and English do-support) in the simple present tense. | A verb in the simple present (He eats, Ellos comen, Je mange, I am, Do you like). Not the present auxiliary inside a perfect, progressive or modal+infinitive. |
| `verb.progressive` | Progressive / continuous | en,es | The sentence has a be/estar + gerund construction (English be + -ing, Spanish estar + -ando/-iendo). | An -ing/-ando/-iendo verb preceded by be/estar expressing an action in progress (am reading, estoy leyendo). 'going to' + verb is verb.future. |

## Reminders

- A sentence usually carries several tags (a subject pronoun, an article, a present-tense verb...): list all that are really present.
- Do not tag a construct that is only implied (a dropped subject, a missing article).
- Parser noise: a word the parser calls PROPN, NOUN or DET may be something else; trust the sentence.
- If you are genuinely unsure whether a construct is present, apply the rule above (more likely present than not) and explain the doubt in `note`.

