"""Build, render and freeze the shared Spanish/English taxonomy ``c064-shared-es-en-v1``.

The C0.6.3 taxonomy files are read-only input; this module never writes to them.
"""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import subjects as sj

ROOT = Path(__file__).resolve().parents[5]
HISTORICAL_VERSION = "linguistic-presence-c063-v1"
HISTORICAL_PATH = ROOT / "data/taxonomy" / f"{HISTORICAL_VERSION}.json"
TAXONOMY_DIR = ROOT / "data/taxonomy" / sj.VERSION
EVIDENCE_NOTE = (
    "The only evidence is the original exercise prompt in the stated language. Translations, reference "
    "answers, student answers, intended difficulty and pedagogical purpose are never evidence."
)

LANGUAGE_SPECIFIC_RULES = [
    "A language-specific subject is offered only to prompts of its language; it is rejected by the validator for any other language.",
    "Language-specific and requires_revision subjects stay in the raw annotation vocabulary but are not recommendation candidates.",
    "Spanish-only subjects: modality_mood.subjunctive, noun_phrase.gender_number_agreement, pronouns.formal_informal_address, prepositions.preposition_article_contraction, verb_forms.copula_auxiliary_selection.",
    "The same sentence meaning does not guarantee the same label set; equivalence is judged per subject concept, never by full-set equality.",
    "No subject is assigned because of the likely translation; Spanish null subjects and English zero articles/zero relatives are absences and are not labelled.",
]


def sha256_lf(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def load_historical() -> dict[str, dict[str, Any]]:
    data = json.loads(HISTORICAL_PATH.read_text(encoding="utf-8"))
    return {s["subject_id"]: s for d in data["domains"] for s in d["subdomains"]}


def build() -> dict[str, Any]:
    hist = load_historical()
    ids = [s["subject_id"] for s in sj.SUBJECTS]
    if set(ids) != set(hist) or len(ids) != len(set(ids)):
        raise ValueError("shared taxonomy must cover exactly the 38 historical IDs once each")
    domains: list[dict[str, Any]] = []
    for dom_id, dom in sj.DOMAINS.items():
        subs = []
        for s in sj.SUBJECTS:
            if sj.domain_of(s["subject_id"]) != dom_id:
                continue
            subs.append(
                {
                    "subject_id": s["subject_id"],
                    "domain": dom_id,
                    "name": s["name"],
                    "applicable_languages": s["languages"],
                    "shared_concept_definition": s["shared_concept_definition"],
                    "spanish_identification_criteria": {
                        "assign_when": s["es_when"],
                        "do_not_assign_when": s["es_not"],
                    },
                    "english_identification_criteria": {
                        "assign_when": s["en_when"],
                        "do_not_assign_when": s["en_not"],
                    },
                    "spanish_positive_examples": s["es_positive"],
                    "spanish_negative_examples": s["es_negative"],
                    "english_positive_examples": s["en_positive"],
                    "english_negative_examples": s["en_negative"],
                    "boundary_conditions": s["boundary_conditions"],
                    "cross_language_equivalence_status": s["status"],
                    "recommendation_candidate": s["recommendation"],
                    "historical_subject_mapping": {
                        "historical_subject_id": s["subject_id"],
                        "historical_taxonomy": HISTORICAL_VERSION,
                        "change_type": s["change_type"],
                    },
                    "rationale": s["rationale"],
                    "remaining_limitations": s["limitations"],
                }
            )
        domains.append(
            {
                "domain": dom_id,
                "name": dom["name"],
                "definition": dom["definition"],
                "subjects": subs,
            }
        )
    return {
        "taxonomy_version": sj.VERSION,
        "taxonomy_schema_version": sj.SCHEMA_VERSION,
        "derived_from": HISTORICAL_VERSION,
        "languages": list(sj.LANGUAGES),
        "evidence_basis": "original_exercise_prompt",
        "evidence_note": EVIDENCE_NOTE,
        "validation_status": "provisional_ai_reviewed_not_expert_validated",
        "language_specific_rules": LANGUAGE_SPECIFIC_RULES,
        "global_rules": sj.GLOBAL_RULES,
        "domains": domains,
    }


def taxonomy_json_text(tax: dict[str, Any]) -> str:
    return json.dumps(tax, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def taxonomy_sha256(tax: dict[str, Any]) -> str:
    return sha256_lf(taxonomy_json_text(tax).encode("utf-8"))


def all_subjects(tax: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for d in tax["domains"] for s in d["subjects"]]


def subject_ids_for(tax: dict[str, Any], language: str) -> frozenset[str]:
    return frozenset(
        s["subject_id"] for s in all_subjects(tax) if language in s["applicable_languages"]
    )


def render_language_view(tax: dict[str, Any], language: str) -> str:
    """Worker-facing taxonomy for one prompt language: shared concept + that language's criteria only."""
    if language not in sj.LANGUAGES:
        raise ValueError(f"unsupported language {language!r}")
    name = {"es": "Spanish", "en": "English"}[language]
    crit = "spanish" if language == "es" else "english"
    subs = [s for s in all_subjects(tax) if language in s["applicable_languages"]]
    out = [
        f"# Taxonomy `{tax['taxonomy_version']}` - prompts written in {name} ({len(subs)} subjects)",
        "",
        f"Evidence rule: {tax['evidence_note']}",
        "",
        "Global rules:",
        *[f"- {r}" for r in tax["global_rules"]],
        "",
        "Assign a subject ID from this list only. Each ID has one shared concept; the criteria below say how that concept",
        f"shows up in {name}. Assign every subject that is present; assign none that is not.",
        "",
    ]
    for d in tax["domains"]:
        dsubs = [s for s in d["subjects"] if language in s["applicable_languages"]]
        if not dsubs:
            continue
        out += [f"## {d['domain']} - {d['name']}", ""]
        for s in dsubs:
            c = s[f"{crit}_identification_criteria"]
            out += [
                f"### `{s['subject_id']}` - {s['name']}",
                f"- Concept: {s['shared_concept_definition']}",
                f"- Assign when ({name}): {c['assign_when']}",
                f"- Do NOT assign when ({name}): {c['do_not_assign_when']}",
                f"- Positive examples: {' | '.join(s[f'{crit}_positive_examples'])}",
                f"- Negative examples: {' | '.join(s[f'{crit}_negative_examples'])}",
            ]
            if s["boundary_conditions"]:
                out.append(f"- Boundaries: {' '.join(s['boundary_conditions'])}")
            out.append("")
    return "\n".join(out)


def render_markdown(tax: dict[str, Any]) -> str:
    subs = all_subjects(tax)
    counts: dict[str, int] = {}
    for s in subs:
        counts[s["cross_language_equivalence_status"]] = (
            counts.get(s["cross_language_equivalence_status"], 0) + 1
        )
    out = [
        f"# Shared taxonomy `{tax['taxonomy_version']}`",
        "",
        f"Schema `{tax['taxonomy_schema_version']}`; derived from `{tax['derived_from']}`; "
        f"{len(subs)} subjects in {len(tax['domains'])} domains; validation status: `{tax['validation_status']}` "
        "(AI-assisted review, not expert linguistic validation).",
        "",
        f"Equivalence status counts: {json.dumps(counts, sort_keys=True)}.",
        "",
        f"Evidence basis: {tax['evidence_note']}",
        "",
        "## Language-specific rules",
        "",
        *[f"- {r}" for r in tax["language_specific_rules"]],
        "",
        "## Global rules",
        "",
        *[f"- {r}" for r in tax["global_rules"]],
        "",
    ]
    for d in tax["domains"]:
        out += [f"## {d['domain']} - {d['name']}", "", d["definition"], ""]
        for s in d["subjects"]:
            es, en = s["spanish_identification_criteria"], s["english_identification_criteria"]
            out += [
                f"### `{s['subject_id']}` - {s['name']}",
                f"- Status: `{s['cross_language_equivalence_status']}`; recommendation candidate: `{s['recommendation_candidate']}`; "
                f"languages: {', '.join(s['applicable_languages'])}; change: `{s['historical_subject_mapping']['change_type']}`",
                f"- Shared concept: {s['shared_concept_definition']}",
                f"- ES assign when: {es['assign_when']}",
                f"- ES do not assign when: {es['do_not_assign_when']}",
                f"- EN assign when: {en['assign_when']}",
                f"- EN do not assign when: {en['do_not_assign_when']}",
                f"- ES examples +: {' | '.join(s['spanish_positive_examples']) or '-'}; -: {' | '.join(s['spanish_negative_examples']) or '-'}",
                f"- EN examples +: {' | '.join(s['english_positive_examples']) or '-'}; -: {' | '.join(s['english_negative_examples']) or '-'}",
                f"- Boundaries: {' '.join(s['boundary_conditions']) or '-'}",
                f"- Rationale: {s['rationale']}",
                f"- Limitations: {s['remaining_limitations'] or '-'}",
                "",
            ]
    return "\n".join(out)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def migration_rows(tax: dict[str, Any]) -> list[list[str]]:
    hist = load_historical()
    rows = []
    for s in all_subjects(tax):
        sid = s["subject_id"]
        rows.append(
            [
                sid,
                sid,
                hist[sid]["presence_definition"],
                s["shared_concept_definition"],
                " NOT: ".join(
                    [
                        s["spanish_identification_criteria"]["assign_when"],
                        s["spanish_identification_criteria"]["do_not_assign_when"],
                    ]
                ),
                " NOT: ".join(
                    [
                        s["english_identification_criteria"]["assign_when"],
                        s["english_identification_criteria"]["do_not_assign_when"],
                    ]
                ),
                s["historical_subject_mapping"]["change_type"],
                s["cross_language_equivalence_status"],
                s["rationale"],
                s["remaining_limitations"],
            ]
        )
    return rows


MIGRATION_HEADER = [
    "historical_subject_id",
    "proposed_subject_id",
    "historical_definition",
    "new_shared_definition",
    "spanish_criteria",
    "english_criteria",
    "change_type",
    "equivalence_status",
    "rationale",
    "remaining_limitations",
]
EQUIVALENCE_HEADER = [
    "subject_id",
    "domain",
    "applicable_languages",
    "shared_concept",
    "spanish_mechanism",
    "english_mechanism",
    "equivalence_status",
    "recommendation_candidate",
    "documented_asymmetries",
]


def equivalence_rows(tax: dict[str, Any]) -> list[list[str]]:
    rows = []
    for s in all_subjects(tax):
        rows.append(
            [
                s["subject_id"],
                s["domain"],
                "+".join(s["applicable_languages"]),
                s["shared_concept_definition"],
                s["spanish_identification_criteria"]["assign_when"],
                s["english_identification_criteria"]["assign_when"],
                s["cross_language_equivalence_status"],
                s["recommendation_candidate"],
                " ".join([*s["boundary_conditions"], s["remaining_limitations"]]).strip(),
            ]
        )
    return rows


def migration_summary(tax: dict[str, Any]) -> dict[str, Any]:
    subs = all_subjects(tax)
    hist = load_historical()
    by_status: dict[str, int] = {}
    by_change: dict[str, int] = {}
    for s in subs:
        st = s["cross_language_equivalence_status"]
        by_status[st] = by_status.get(st, 0) + 1
        ct = s["historical_subject_mapping"]["change_type"]
        by_change[ct] = by_change.get(ct, 0) + 1
    return {
        "original_subject_count": len(hist),
        "new_subject_count": len(subs),
        "shared_equivalent": by_status.get("shared_equivalent", 0),
        "shared_with_defined_limitations": by_status.get("shared_with_defined_limitations", 0),
        "language_specific": by_status.get("language_specific", 0),
        "requires_revision": by_status.get("requires_revision", 0),
        "by_change_type": dict(sorted(by_change.items())),
        "spanish_only_subjects": sorted(
            s["subject_id"] for s in subs if s["applicable_languages"] == ["es"]
        ),
        "subjects_applicable_per_language": {
            lang: len(subject_ids_for(tax, lang)) for lang in sj.LANGUAGES
        },
    }


def freeze(
    out_dir: Path = TAXONOMY_DIR,
    *,
    review_text: str | None = None,
    review_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write the frozen taxonomy bundle; refuse to overwrite any differing frozen file."""
    tax = build()
    out_dir.mkdir(parents=True, exist_ok=True)
    texts: dict[str, str] = {
        "shared_taxonomy.json": taxonomy_json_text(tax),
        "shared_taxonomy.md": render_markdown(tax),
    }
    for lang in sj.LANGUAGES:
        texts[f"taxonomy_view_{lang}.md"] = render_language_view(tax, lang) + "\n"
    if review_text is not None:
        texts["semantic_review.md"] = review_text
    for name, text in texts.items():
        p = out_dir / name
        if p.exists() and p.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8"):
            raise FileExistsError(f"{p} is frozen and differs from the regenerated content")
        p.write_bytes(text.encode("utf-8"))
    mig = out_dir / "subject_migration_matrix.csv"
    eqv = out_dir / "cross_language_equivalence_matrix.csv"
    for p, header, rows in (
        (mig, MIGRATION_HEADER, migration_rows(tax)),
        (eqv, EQUIVALENCE_HEADER, equivalence_rows(tax)),
    ):
        tmp = p.with_suffix(".tmp")
        _write_csv(tmp, header, rows)
        if p.exists() and p.read_bytes() != tmp.read_bytes():
            tmp.unlink()
            raise FileExistsError(f"{p} is frozen and differs from the regenerated content")
        tmp.replace(p)
    manifest = {
        "taxonomy_version": sj.VERSION,
        "taxonomy_schema_version": sj.SCHEMA_VERSION,
        "taxonomy_sha256": taxonomy_sha256(tax),
        "derived_from": HISTORICAL_VERSION,
        "derived_from_sha256": sha256_lf(HISTORICAL_PATH.read_bytes()),
        "validation_status": tax["validation_status"],
        "summary": migration_summary(tax),
        "language_specific_rules": LANGUAGE_SPECIFIC_RULES,
        "files_sha256": {
            name: sha256_lf((out_dir / name).read_bytes())
            for name in sorted([*texts, mig.name, eqv.name])
        },
        "definition_review": review_meta or {"status": "pending"},
        "taxonomy_view_sha256": {
            lang: hashlib.sha256(
                (render_language_view(tax, lang) + "\n").encode("utf-8")
            ).hexdigest()
            for lang in sj.LANGUAGES
        },
        "manifest_fingerprint_note": "taxonomy_sha256 is SHA-256 of shared_taxonomy.json with CRLF folded to LF.",
    }
    mpath = out_dir / "taxonomy_manifest.json"
    mtext = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if mpath.exists() and mpath.read_text(encoding="utf-8") != mtext:
        raise FileExistsError(f"{mpath} is frozen and differs from the regenerated manifest")
    mpath.write_text(mtext, encoding="utf-8", newline="\n")
    return manifest


def load_frozen(out_dir: Path = TAXONOMY_DIR) -> dict[str, Any]:
    tax: dict[str, Any] = json.loads((out_dir / "shared_taxonomy.json").read_text(encoding="utf-8"))
    manifest = json.loads((out_dir / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    if sha256_lf((out_dir / "shared_taxonomy.json").read_bytes()) != manifest["taxonomy_sha256"]:
        raise ValueError("frozen taxonomy hash does not match its manifest")
    return tax
