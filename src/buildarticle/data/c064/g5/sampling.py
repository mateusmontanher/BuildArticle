"""G5.1 frozen sampling plan: probabilistic sample A, targeted diagnostic sample B, known G4 cases C.

Selection never looks at a student outcome. Ranking is ``SHA-256('<seed>|<stratum>|<prompt_key>')`` ascending, which is
a uniform random permutation keyed by the seed and independent of input order. Sample A is the first n keys of that
order (uniform, without replacement, inclusion probability n/N). Sample B is purposive: documented local heuristics
and annotation properties define candidate pools and the same hash order picks inside each pool; it never estimates
corpus prevalence. Sample C is the 18 G4-affected prompts with certainty. Review requests are deduplicated across
samples, while every sample keeps its own membership list (and therefore its own denominators).
"""

import re
import unicodedata
from collections.abc import Callable, Iterable
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data

FORMULAIC = "lexical_phraseology.formulaic_expressions"
PROGRESSIVE = "tense_aspect.present_progressive"
ADDRESS = "pronouns.formal_informal_address"
GNA = "noun_phrase.gender_number_agreement"
PASSIVE = "clause_structure.passive_voice"

_I = re.IGNORECASE
# Documented local linguistic heuristics (candidate generators only; they never assign a label).
HEURISTICS: dict[str, dict[str, str]] = {
    FORMULAIC: {
        "es": r"\b(hola|gracias|por favor|de nada|buen[oa]s? (d[ií]as|tardes|noches)|hasta (luego|ma[ñn]ana|pronto)|"
        r"adi[oó]s|lo siento|perd[oó]n|mucho gusto|me llamo|feliz cumplea[ñn]os|bienvenid[oa]s?|felicidades|"
        r"encantad[oa]|con permiso|salud|buen provecho|qu[eé] tal)\b",
        "en": r"\b(hello|hi|thank you|thanks|please|good (morning|evening|night|afternoon)|you're welcome|sorry|"
        r"excuse me|nice to meet you|how are you|goodbye|bye|see you|happy birthday|welcome|congratulations|"
        r"cheers|bless you)\b",
    },
    PROGRESSIVE: {
        "es": r"\b(estoy|est[aá]s|est[aá]|estamos|est[aá]is|est[aá]n)\s+(\w+\s+)?\w+(ando|iendo|yendo)\b",
        "en": r"\b(am|is|are|'m|'re|'s)\b(\s+\w+){0,2}?\s+\w{2,}ing\b",
    },
    ADDRESS: {
        "es": r"\b(usted|ustedes|t[uú]|tus|te|ti|contigo|vosotr[oa]s|os|vuestr[oa]s?)\b",
    },
    GNA: {
        "es": r"\b(el|la|los|las|un|una|unos|unas|este|esta|estos|estas|ese|esa|esos|esas|mi|mis|tu|tus|su|sus|"
        r"nuestr[oa]s?)\s+\w+\s+\w+(o|a|os|as)\b|\b(es|son|est[aá]|est[aá]n|soy|eres|somos)\s+(muy\s+)?\w+(o|a|os|as)\b",
    },
    PASSIVE: {
        "es": r"\b(es|son|fue|fueron|era|eran|ser[aá]n?|sido|ser)\s+(\w+\s+)?\w+(ado|ada|ados|adas|ido|ida|idos|idas|"
        r"cho|cha|chos|chas|isto|ista|uesto|uesta|ierto|ierta)\b",
        "en": r"\b(am|is|are|was|were|be|been|being|'s|'re)\s+(\w+ly\s+|not\s+|\w+\s+)?(\w+ed|born|made|done|written|"
        r"known|given|taken|seen|called|built|sold|told|found|held|kept|left|lost|paid|sent|spoken|stolen|worn|"
        r"broken|chosen|eaten|driven|forgotten|hidden|bought|brought|caught|taught|thought|understood|put|cut|hurt|"
        r"read|shut|set)\b",
    },
}
PERIPHRASTIC = {
    "tense_aspect.present_progressive",
    "tense_aspect.present_perfect",
    "tense_aspect.future_reference",
    "clause_structure.passive_voice",
    "clause_structure.existential_constructions",
    "modality_mood.modal_verbs",
    "modality_mood.conditional_hypothetical",
    "negation.sentential_negation",
    "questions.yes_no_questions",
    "questions.wh_questions",
}
# Per-corpus slot plan for sample B (max 60 unique prompts each).
B_PLAN = {
    "A1": {"risk_pos": 4, "risk_heur": 4, "rare": 6, "none": 4, "density": 4, "discontinuous": 3, "ambiguous": 3},
    "A2": {"risk_pos": 6, "risk_heur": 6, "rare": 8, "none": 4, "density": 4, "discontinuous": 4, "ambiguous": 4},
}
RARE_MAX_PROMPT_FRACTION = 0.01


def rank(stratum: str, key: str) -> str:
    return c.h(str(c.CONFIG["seed"]), stratum, key)


def ordered(stratum: str, keys: Iterable[str]) -> list[str]:
    return sorted(keys, key=lambda k: rank(stratum, k))


def opaque(key: str) -> str:
    return "g5-" + c.h("c064-g5-opaque", key)[:16]


def heuristic_match(subject: str, lang: str, text: str) -> bool:
    pat = HEURISTICS.get(subject, {}).get(lang)
    return bool(pat and re.search(pat, unicodedata.normalize("NFC", text), _I))


def probabilistic(population: list[str], n: int, stratum: str) -> list[str]:
    if n > len(population):
        raise ValueError("sample larger than population")
    if len(set(population)) != len(population):
        raise ValueError("population has duplicates")
    return ordered(stratum, population)[:n]


def _discontinuous(ev: dict[str, list[dict[str, Any]]]) -> bool:
    for sid, items in ev.items():
        if sid not in PERIPHRASTIC or len(items) < 2:
            continue
        spans = sorted((int(i.get("start", -1)), int(i.get("end", -1))) for i in items)
        if any(b[0] > a[1] + 1 for a, b in zip(spans, spans[1:], strict=False)):
            return True
    return False


def _ambiguous(ev: dict[str, list[dict[str, Any]]]) -> bool:
    return any(int(i.get("occurrences_in_prompt", 1)) > 1 for items in ev.values() for i in items)


def targeted(d: Data, phase: str, texts: dict[str, str], exclude: set[str]) -> dict[str, list[str]]:
    """Purposive sample B for one corpus: slot -> ordered prompt keys (no key in two slots, none in ``exclude``)."""
    lang = c.LANG[phase]
    ann = d.ann[phase]
    plan = B_PLAN[phase]
    taken: set[str] = set(exclude)
    out: dict[str, list[str]] = {}

    def take(slot: str, pool: Iterable[str], n: int) -> None:
        picked = [k for k in ordered(f"B:{phase}:{slot}", set(pool) - taken)][:n]
        taken.update(picked)
        out[slot] = picked

    keys = sorted(ann.subjects)
    for sid in c.CONFIG["sampling"]["risk_subjects"]:
        short = sid.split(".")[1]
        if not d.tax.is_applicable(sid, lang):
            out[f"risk_pos:{short}"] = []
            out[f"risk_heur:{short}"] = []
            continue
        take(f"risk_pos:{short}", (k for k in keys if sid in ann.subjects[k]), plan["risk_pos"])
        take(
            f"risk_heur:{short}",
            (k for k in keys if sid not in ann.subjects[k] and heuristic_match(sid, lang, texts[k])),
            plan["risk_heur"],
        )
    counts = {s: sum(1 for k in keys if s in ann.subjects[k]) for s in d.tax.ids}
    rare = sorted(
        (
            s
            for s in d.tax.ids
            if d.tax.is_applicable(s, lang)
            and 0 < counts[s] <= RARE_MAX_PROMPT_FRACTION * len(keys)
            and s not in c.CONFIG["sampling"]["risk_subjects"]
        ),
        key=lambda s: (counts[s], s),
    )
    picked_rare: list[str] = []
    for s in rare:  # one prompt per rare subject, rarest first, until the slot is full
        if len(picked_rare) >= plan["rare"]:
            break
        pool = [k for k in ordered(f"B:{phase}:rare:{s}", keys) if s in ann.subjects[k] and k not in taken]
        if pool:
            picked_rare.append(pool[0])
            taken.add(pool[0])
    out["rare"] = picked_rare
    take("none", (k for k in keys if ann.status[k] == "none"), plan["none"])
    dens = {k: len(ann.subjects[k]) for k in keys}
    hi = max(dens.values())
    half = plan["density"] // 2
    top = sorted(set(dens.values()), reverse=True)
    high_pool = [k for k in keys if dens[k] >= (top[1] if len(top) > 1 else hi)]
    take("density_high", high_pool, half)
    take("density_low_single_label", (k for k in keys if dens[k] == 1), plan["density"] - half)
    take("discontinuous", (k for k in keys if _discontinuous(ann.evidence[k])), plan["discontinuous"])
    take("ambiguous_evidence", (k for k in keys if _ambiguous(ann.evidence[k])), plan["ambiguous"])
    return out


def build_plan(d: Data) -> dict[str, Any]:
    """The complete restricted sampling manifest (prompt keys) plus its fingerprint."""
    with access.connect_ro() as cx:
        known = access.g4_known_cases(cx)
    samples: dict[str, Any] = {}
    for phase in ("A1", "A2"):
        pop = sorted(d.ann[phase].subjects)
        n = c.CONFIG["sampling"]["probabilistic_per_corpus"]
        a = probabilistic(pop, n, f"A:{phase}")
        cc = sorted(k["prompt_key"] for k in known if k["phase"] == phase)
        texts = access.prompt_texts(phase, set(pop))
        b = targeted(d, phase, texts, exclude=set(a) | set(cc))
        b_keys = [k for slot in b.values() for k in slot]
        if len(b_keys) != len(set(b_keys)) or len(b_keys) > c.CONFIG["sampling"]["targeted_max_per_corpus"]:
            raise ValueError("targeted sample violates uniqueness or its cap")
        samples[phase] = {
            "population_size": len(pop),
            "A_probabilistic": {
                "n": len(a),
                "inclusion_probability": len(a) / len(pop),
                "stratum_label": f"A:{phase}",
                "keys": a,
            },
            "B_targeted": {"n": len(b_keys), "inclusion_probability": None, "slots": b},
            "C_known_g4": {
                "n": len(cc),
                "inclusion_probability": 1.0,
                "keys": cc,
                "kinds": {k["prompt_key"]: k["kind"] for k in known if k["phase"] == phase},
            },
        }
    requests: dict[str, dict[str, Any]] = {}
    for phase, s in samples.items():
        member: dict[str, list[str]] = {}
        for k in s["A_probabilistic"]["keys"]:
            member.setdefault(k, []).append("A")
        for slot, ks in s["B_targeted"]["slots"].items():
            for k in ks:
                member.setdefault(k, []).append(f"B:{slot}")
        for k in s["C_known_g4"]["keys"]:
            member.setdefault(k, []).append("C")
        for k, m in member.items():
            requests[f"{phase}:{k}"] = {"phase": phase, "prompt_key": k, "membership": m}
    plan = {
        "schema": "c064-g5-sampling-manifest-v1",
        "seed": c.CONFIG["seed"],
        "algorithm": c.CONFIG["sampling"]["algorithm"],
        "heuristics": HEURISTICS,
        "periphrastic_subjects_for_discontinuity": sorted(PERIPHRASTIC),
        "b_slot_plan": B_PLAN,
        "rare_definition": f"applicable, observed, prompt fraction <= {RARE_MAX_PROMPT_FRACTION}, not a named risk subject",
        "b_excludes": "members of A and C of the same corpus (to add distinct diagnostic information)",
        "samples": samples,
        "review_requests": dict(sorted(requests.items())),
        "unique_review_requests": len(requests),
    }
    plan["sampling_manifest_fingerprint"] = c.sha256_text(c.canonical(plan))
    return plan


def sanitized_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Same structure with opaque keys only (bundled)."""
    out = {k: v for k, v in plan.items() if k not in ("samples", "review_requests")}
    out["samples"] = {}
    for phase, s in plan["samples"].items():
        out["samples"][phase] = {
            "population_size": s["population_size"],
            "A_probabilistic": {**{k: v for k, v in s["A_probabilistic"].items() if k != "keys"},
                                "opaque_keys": [opaque(k) for k in s["A_probabilistic"]["keys"]]},
            "B_targeted": {
                "n": s["B_targeted"]["n"],
                "inclusion_probability": None,
                "slots": {sl: [opaque(k) for k in ks] for sl, ks in s["B_targeted"]["slots"].items()},
            },
            "C_known_g4": {
                "n": s["C_known_g4"]["n"],
                "inclusion_probability": 1.0,
                "opaque_keys": [opaque(k) for k in s["C_known_g4"]["keys"]],
                "kinds": sorted(s["C_known_g4"]["kinds"].values()),
            },
        }
    out["review_requests"] = {
        f"{r['phase']}:{opaque(r['prompt_key'])}": r["membership"] for r in plan["review_requests"].values()
    }
    return out


def membership_index(plan: dict[str, Any]) -> Callable[[str, str], list[str]]:
    idx = {(r["phase"], r["prompt_key"]): r["membership"] for r in plan["review_requests"].values()}
    return lambda phase, key: idx.get((phase, key), [])
