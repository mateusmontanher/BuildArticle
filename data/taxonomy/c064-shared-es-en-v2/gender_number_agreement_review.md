# `noun_phrase.gender_number_agreement` — review (G3.2 §9)

Provenance: AI-assisted adjudication of all 50 SLAM G2 pilot prompts by the supervisor against the original prompt and the v2 overt-marking rule; not human gold. The G2 prompts are development evidence for this rule and are not independent evidence for evaluating it.

## Evidence from G2

- Predicted by Haiku: pass 1 6/50, pass 2 15/50; 11 prompts differ between passes (pass-level disagreement).
- Adjudicated under the v2 rule: 12 assigned, 1 uncertain, 37 not assigned.
- Pass 1 vs adjudicated (uncertain excluded): TP 5, FP 1, FN 7, TN 36.
- Pass 2 vs adjudicated (uncertain excluded): TP 10, FP 5, FN 2, TN 32.
- Neither pass was uniformly right: pass 1 was too narrow, pass 2 too broad. Lower or higher frequency is therefore not evidence of correction; only agreement with the adjudicated linguistic evidence is.

## Where the instability came from

| Source | Examples (pilot id) | Pass 1 | Pass 2 | Adjudicated |
|---|---|---|---|---|
| Demonstrative / plural possessive / quantifier concord (determiner agreement) | PL001, PL006, PL012, PL015, PL018, PL021 | PL001 | PL001, PL006, PL012, PL015 | PL001=Y, PL006=Y, PL012=Y, PL015=Y, PL018=Y, PL021=Y |
| Apocopated adjective form (buen) | PL020 | - | PL020 | PL020=Y |
| Predicate adjective with a pronoun controller | PL040 | - | PL040 | PL040=Y |
| Invariable singular possessive (mi, tu, su) | PL016, PL044, PL045, PL046 | - | PL016, PL044, PL045, PL046 | PL016=N, PL044=N, PL045=N, PL046=N |
| Invariable singular adjective (grande) | PL027 | - | PL027 | PL027=N |
| Predicate noun (doctora) | PL048 | PL048 | - | PL048=N |

Diagnosis: the cause is an **inconsistent evidence requirement** (the v1 text did not say that the modifier's own form must overtly mark gender or number) combined with **overly broad category boundaries** for determiners. It is not noun gender or plural morphology alone: neither a gendered noun nor a plural form was ever a sufficient reason. Attributive adjectives (casas blancas) were stable.

## v2 rules (frozen in the taxonomy)

Assign when a modifier's form overtly marks gender and/or number and agrees with a controller present in the prompt: inflected attributive adjective/participle (including the plural of invariable adjectives and the apocopated buen/mal), demonstrative, gender/number-varying possessive (mis, tus, nuestra), quantifier (algunos, todos) or gender-varying numeral, and a predicate adjective/participle/stressed possessive after a copular verb with an overt noun or pronoun controller. Do not assign for article + noun only, singular mi/tu/su, singular invariable adjectives, numerals without gender variation, adverbs, a gendered noun alone, a plural noun alone, predicate nouns, compound-tense participles, subject-verb agreement or clitics. Boundary: mismo with a tonic pronoun of unmarked gender is not assigned.

## Targeted positive, negative and boundary examples (all from the v2 taxonomy or the G2 adjudication)

- Positive: Mis amigas españolas llegan hoy; Aquel coche rojo es rápido; Tengo varios amigos en Lima; Ella está sola; Esta mañana llueve; Viene todos los lunes.
- Negative: Mi hermano come pan; El problema es muy fácil; Amo a mi hermana; Tu coche es nuevo (singular tu, invariable); Ellos habían comido (compound-tense participle).
- Boundary (not assigned): Hazlo por ti mismo (mismo with a tonic pronoun of unmarked gender); Mi vecina es profesora (predicate noun).

## Scope and management

The category stays Spanish-only and outside the shared recommendation vocabulary. Any instability that remains after the v2 rule is documented as a limitation of the raw Spanish annotation index and does not block the shared recommendation architecture.

## Item-level adjudication of the 50 SLAM G2 prompts

| Pilot id | Adjudicated | G2 pass 1 | G2 pass 2 | Reason (no corpus text) |
|---|---|---|---|---|
| PL001 | Y | Y | Y | demonstrative esta marks feminine singular |
| PL002 | N | N | N | articles only |
| PL003 | N | N | N | articles only |
| PL004 | N | N | N | no modifier |
| PL005 | N | N | N | articles only |
| PL006 | Y | N | Y | demonstrative ese marks masculine singular |
| PL007 | N | N | N | mi is invariable in the singular |
| PL008 | N | N | N | no modifier |
| PL009 | N | N | N | articles only |
| PL010 | N | N | N | articles only |
| PL011 | N | N | N | articles and invariable numeral cuatro |
| PL012 | Y | N | Y | demonstrative esta marks feminine singular |
| PL013 | N | N | N | articles only |
| PL014 | N | N | N | articles only |
| PL015 | Y | N | Y | possessive mis marks plural |
| PL016 | N | N | Y | su is invariable in the singular |
| PL017 | N | N | N | articles only |
| PL018 | Y | N | N | quantifier todos marks masculine plural |
| PL019 | Y | Y | Y | attributive pequeño and predicate possessive mío mark masculine singular |
| PL020 | Y | N | Y | apocopated masculine buen marks gender (contrast buena) |
| PL021 | Y | N | N | possessive tus marks plural |
| PL022 | U | N | N | mismo agrees with the referent of the tonic pronoun ti, whose gender is not overt: boundary case |
| PL023 | N | N | N | articles only |
| PL024 | N | N | N | articles only |
| PL025 | N | N | N | no modifier |
| PL026 | Y | Y | Y | quantifier algunos marks masculine plural |
| PL027 | N | N | Y | grande is invariable in the singular; demasiado is an adverb |
| PL028 | Y | Y | Y | demonstrative, attributive rojo and predicate corto mark masculine singular |
| PL029 | N | N | N | no agreeing modifier |
| PL030 | N | N | N | articles only |
| PL031 | N | N | N | compound-tense participle is part of the verb form |
| PL032 | Y | Y | Y | tus marks plural and rojos agrees in number |
| PL033 | N | N | N | articles only |
| PL034 | N | N | N | no noun phrase |
| PL035 | N | N | N | no noun phrase |
| PL036 | N | N | N | articles only |
| PL037 | N | N | N | no agreeing modifier |
| PL038 | N | N | N | no noun phrase |
| PL039 | N | N | N | articles only |
| PL040 | Y | N | Y | predicate adjective solo agrees with masculine singular subject pronoun |
| PL041 | N | N | N | articles only |
| PL042 | N | N | N | no modifier |
| PL043 | N | N | N | demonstrative pronoun and article: no noun-modifier concord |
| PL044 | N | N | Y | mi is invariable in the singular |
| PL045 | N | N | Y | tu is invariable in the singular |
| PL046 | N | N | Y | mi is invariable in the singular |
| PL047 | N | N | N | articles only |
| PL048 | N | Y | N | doctora is a predicate noun (lexical gender), not modifier concord |
| PL049 | N | N | N | no noun phrase |
| PL050 | N | N | N | no noun phrase |
