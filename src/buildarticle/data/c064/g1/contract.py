"""Frozen G1 selection contract (single source of truth for rules, schemas and policies).

Everything here is DECLARATIVE data. It feeds the manifest and its semantic fingerprint, so any
change to a rule changes the fingerprint on purpose.
"""

from __future__ import annotations

from typing import Final

MANIFEST_SCHEMA: Final = "g1-selection-v1"
PROMPT_IDENTITY_SCHEMA: Final = "prompt-identity-v1"
PROMPT_NORMALIZER: Final = "prompt-normalizer-v1"
CONTRACT_VERSION: Final = "c064-g1-contract-v1"

SLAM_DATASET: Final = "SLAM-2018"
SLAM_RELEASE: Final = "20190204"
SLAM_TRACK: Final = "en_es"
SLAM_DIRECTION: Final = "es_to_en"
SLAM_DIRECTION_G0_ID: Final = "es>en"
SLAM_PROMPT_LANGUAGE: Final = "es"
SLAM_RESPONSE_LANGUAGE: Final = "en"
SLAM_PARTITIONS: Final = ("train", "dev", "test")  # provider order (chronological slices)
PROJECT_SPLITS: Final = ("train", "validation", "test")
HELDOUT_SPLITS: Final = ("validation", "test")

INCLUDED_MODALITIES: Final = ("reverse_translate", "reverse_tap")
EXCLUDED_MODALITIES: Final = ("listen",)
INCLUDED_SESSION_TYPES: Final = ("lesson", "practice", "test")

STAPLE_DATASET: Final = "STAPLE-2020"
STAPLE_RELEASE: Final = "2020"
STAPLE_PAIR: Final = "en_pt"
STAPLE_DIRECTION: Final = "en_to_pt"
STAPLE_PROMPT_LANGUAGE: Final = "en"
STAPLE_RESPONSE_LANGUAGE: Final = "pt"
STAPLE_FILES: Final = (
    ("train", "datasets/staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt"),
    ("dev", "datasets/staple-2020/en_pt/dev.en_pt.2020-02-20.gold.txt"),
    ("test", "datasets/staple-2020/en_pt/test.en_pt.2020-02-20.gold.txt"),
)

SPLIT_CSV: Final = "data/manifests/split-v1.csv"
SPLIT_JSON: Final = "data/manifests/split-v1.json"
SPLIT_CONTRACT_VERSION: Final = "split-v1"

OUT_DIR: Final = "data/processed/m1_1_c064_g1"
TRACKED_MANIFEST: Final = "data/manifests/c064_g1_selection_manifest.json"

# Stratum-level direction verification threshold (identical to G0).
DIRECTION_AGREEMENT: Final = 0.98

# --------------------------------------------------------------------------------- artifacts
# name -> (relative path inside OUT_DIR, kind)
ARTIFACTS: Final = {
    "slam_exercise_catalog": "slam/slam_exercise_catalog.csv.gz",
    "slam_prompt_inventory": "slam/slam_prompt_inventory.csv.gz",
    "slam_item_prompt_map": "slam/slam_item_prompt_map.csv.gz",
    "slam_events_train": "slam/events/slam_events_train.csv.gz",
    "slam_events_validation": "slam/events/slam_events_validation.csv.gz",
    "slam_events_test": "slam/events/slam_events_test.csv.gz",
    "slam_train_outcomes": "slam/outcomes/slam_train_outcomes.csv.gz",
    "staple_exercise_bank": "staple/staple_en_pt_exercise_bank.jsonl.gz",
    "staple_prompt_inventory": "staple/staple_prompt_inventory.csv.gz",
}

EVENT_COLUMNS: Final = (
    "event_id",
    "student_id",
    "canonical_item_hash",
    "prompt_key",
    "track",
    "direction",
    "modality",
    "session_type",
    "original_split",
    "frozen_split",
    "days",
    "original_event_order",
    "days_tie_with_previous",
    "source_line",
)
OUTCOME_COLUMNS: Final = ("event_id", "Y_error")
CATALOG_COLUMNS: Final = (
    "canonical_item_hash",
    "content_key",
    "prompt_key",
    "original_prompt",
    "normalized_prompt",
    "prompt_language",
    "response_language",
    "direction",
    "reference_answer",
    "reference_token_count",
    "modality",
    "prompt_provenance",
    "source_provenance",
)
MAP_COLUMNS: Final = ("canonical_item_hash", "prompt_key")
# Common labeling-interface prefix shared by the SLAM and STAPLE prompt inventories.
INVENTORY_COMMON: Final = (
    "dataset",
    "prompt_key",
    "language",
    "original_prompt",
    "normalized_prompt",
    "direction",
    "canonical_item_count",
)
SLAM_INVENTORY_EXTRA: Final = (
    "event_count",
    "event_count_train",
    "event_count_validation",
    "event_count_test",
    "canonical_item_count_train",
    "canonical_item_count_validation",
    "canonical_item_count_test",
    "original_prompt_variant_count",
    "source_provenance",
)
STAPLE_INVENTORY_EXTRA: Final = (
    "accepted_translation_count",
    "source_provenance",
)

NORMALIZATION_RULES: Final = (
    "CRLF and lone CR become LF",
    "Unicode NFC (canonical composition only; no NFKC, no compatibility folding)",
    "runs of ASCII space/TAB inside a line collapse to one space; each line is stripped of ASCII "
    "space/TAB; the whole text is stripped",
    "NOT done: case folding, punctuation removal, accent/diacritic removal, NBSP or other "
    "Unicode-space folding, stemming, lemmatization, semantic or approximate matching",
)

EVENT_ELIGIBILITY_RULES: Final = (
    "event_identity: the (track, native exercise id) is seen for the first time",
    "supported_modality: format in {reverse_translate, reverse_tap}; listen and any other format "
    "are excluded",
    "authentic_prompt: the raw block carries a non-empty '# prompt:' line (provenance "
    "observed_original); nothing is reconstructed or translated",
    "direction_verified: the (track, format) stratum has >= 98% lexicon agreement with es prompt "
    "and en response (G0 instrument), so the ordered direction is es_to_en",
    "canonical_identity: the C0 canonical item is 'classifiable' (non-empty prompt and reference)",
    "student_split_identity: the student maps to exactly one frozen split-v1 assignment",
    "chronology: 'days' is finite, >= 0 and not smaller than any earlier block of the same student "
    "in provider order train -> dev -> test",
    "train_outcome_valid (frozen-train students ONLY): every token has a label in {0,1} aligned "
    "with its token id; held-out students are never checked (metadata eligibility only)",
)

OUTCOME_CONTRACT: Final = {
    "name": "Y_error",
    "definition": "max over the binary token error labels of one original student attempt",
    "values": {"0": "correct exercise", "1": "incorrect exercise"},
    "unit": "one exercise-level outcome per original student attempt (event); tokens are NOT "
    "independent exercises",
    "known_limitation": "longer responses have more chances to contain a token error (length "
    "bias is preserved, not corrected)",
    "label_sources": {
        "provider_train_file": "7th column of the token line (frozen-train students only)",
        "provider_dev_test_key_file": "second column of the .key line (frozen-train students only)",
    },
}

HELDOUT_OUTCOME_POLICY: Final = {
    "selection_before_access": "the frozen split of a student is resolved from the block header "
    "user id BEFORE any label field of the block is interpreted",
    "validation_test_outcomes": "never decoded, derived, counted, aggregated, validated or "
    "exported; key-file lines of held-out students are consumed by line count and token id only",
    "tests": "changing every held-out label (inline and .key) leaves all artifacts and the "
    "semantic fingerprint byte-identical",
    "sources_unmodified": "raw files are opened read-only",
}

MODEL_SCOPE: Final = {
    "logistic_regression_P": "PRIMARY (behavioural attributes alpha, E*, T, V, R are not computed "
    "in G1)",
    "transformer_kt_v1": "CONDITIONAL / NON-BLOCKING (not implemented, trained, removed or "
    "redesigned in G1)",
    "llm_comparator": "PLANNED",
    "multilingual_expansion": "OUT OF SCOPE",
    "benchmark_rule": "all active arms use the same eligible students, outcomes, splits and "
    "causal evaluation snapshots; identical internal representations are not required",
}

MINIMUM_HISTORY_POLICY: Final = {
    "minimum_events": None,
    "minimum_days": None,
    "rule": "no additional cut; students with a single event are preserved, including the first "
    "eligible event; cold start belongs to modeling / prequential evaluation (M2)",
}

PROMPT_PROVENANCE_POLICY: Final = {
    "field": "# prompt:",
    "state": "observed_original",
    "statement": "SLAM changelog 4.0 (2019-02-13): the prompt the student saw; authenticity rests "
    "on the provider statement",
    "forbidden": [
        "reconstructing the prompt by translating the target answer",
        "inferring linguistic content from the target answer",
        "machine translation",
    ],
}

EVENT_IDENTITY_CONTRACT: Final = {
    "event_id": "slam.en_es.a.<encoded native exercise id> (buildarticle.data.slam.ids.attempt_id)",
    "student_id": "student_ref of split-v1 = sha256('buildarticle.split.student.v1|' + project "
    "student id)[:32]; the raw user id is never exported",
    "canonical_item_hash": "C0 item-v1 hash (identity.canonicalization.canonicalize_item) computed "
    "with the EVENT's own prompt and the ordered reference tokens; never overwritten",
    "content_key": "sha256(canonical_json([source_language, target_language, prompt_normalized, "
    "reference_material_normalized joined by one space])) (modality independent, as in C0)",
    "prompt_key": "prompt-identity-v1 (prompt only); different entity from the four above",
}

PROMPT_IDENTITY_CONTRACT: Final = {
    "schema_version": PROMPT_IDENTITY_SCHEMA,
    "payload": {
        "schema_version": PROMPT_IDENTITY_SCHEMA,
        "language": "<iso>",
        "normalized_prompt": "<text>",
    },
    "serialization": "json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=False, "
    "allow_nan=False) encoded as UTF-8, then SHA-256 hex",
    "normalizer": PROMPT_NORMALIZER,
    "future_classification_cache_identity": "must ADDITIONALLY include taxonomy version, "
    "classification protocol version and model version; prompt_key alone is never a cache key",
    "reuse_of_c063_labels": "forbidden: C0.6.3 labels were produced from target references",
}

SHARED_TAXONOMY_CONTRACT: Final = {
    "version": "shared-taxonomy-contract-v1",
    "status": "CONTRACT FROZEN; no subject approved, rejected, renamed, merged or assigned in G1",
    "principle": "one conceptual subject vocabulary; Spanish SLAM prompts and English STAPLE "
    "prompts are both classified against the same canonical subject IDs",
    "starting_point": {
        "taxonomy": "linguistic-presence-c063-v1",
        "note": "the existing categories are the starting point for G2, not a mandatory final "
        "category count",
    },
    "required_per_subject": [
        "one canonical subject_id",
        "one shared conceptual definition",
        "Spanish-specific identification criteria",
        "English-specific identification criteria",
        "language-specific evidence examples (positive and negative)",
        "explicit applicability and limitations",
        "versioned provenance",
    ],
    "rules": [
        "identical string IDs are insufficient: the conceptual meaning must be shared",
        "not every category has an equivalent manifestation in both languages; categories without "
        "a defensible shared semantics stay outside the common recommendable set",
        "no mapping between SLAM students and STAPLE is created",
        "the raw index keeps every valid tag; universal/overlapping classes are evaluated after "
        "labeling",
    ],
    "recommendation_eligibility": [
        "defensible shared conceptual semantics",
        "supported by SLAM training data (thresholds set after labeling, train/validation only)",
        "STAPLE exercises available",
        "subsequent coverage and reliability requirements",
        "if the Transformer is retained: a trained representation exists (no silent random "
        "embeddings)",
    ],
    "example": {
        "subject_id": "past_simple",
        "es": "Yo compré un libro.",
        "en": "I bought a book.",
    },
    "equivalence_empirically_verified": False,
}

LICENSING_STATUS: Final = {
    "slam": "CC BY-NC 4.0 (datasets/LICENSE.md, (c) 2016 Duolingo); attribution required; "
    "NonCommercial; cite Settles et al. (2018) DOI 10.7910/DVN/8SWHNO",
    "staple": "UNRESOLVED: no licence text in the local folder; README.txt asks for citation of "
    "Mayhew et al. (2020); the researcher must confirm the licence before any derived data is "
    "published",
    "distribution": "the underlying corpora and the derived G1 tables are NOT distributed "
    "publicly; the review bundle carries only aggregates",
}

KNOWN_LIMITATIONS: Final = (
    "SLAM prompt authenticity rests on the provider changelog statement",
    "the SLAM/STAPLE direction mismatch (es->en vs en->pt) is accepted; transferability, "
    "calibration and predictive validity on STAPLE are NOT demonstrated",
    "Y_error keeps the documented length bias",
    "event order within one student is the provider file order (verified non-decreasing in "
    "'days'); equal 'days' values are flagged, not re-ordered. 'original_event_order' and "
    "'days_tie_with_previous' are defined over ALL raw blocks of the student (including excluded "
    "listening blocks), so 'original_event_order' has gaps among eligible events and the tie flag "
    "is relative to the preceding RAW block; the eligible-chain tie statistics are reported "
    "separately in the manifest 'chronology' block",
    "the es->en direction check is a lexicon instrument (G0 langid) over the texts it can "
    "determine; a substantial share of prompts is 'undetermined' (see direction_counts) and the "
    "check is not an independent language identification",
    "the prompt normalizer is a pinned copy of the C0 normalizer (parity is unit-tested)",
    "the frozen split is student-level and is NOT the provider partition: events of frozen-train "
    "students from provider dev/test files are training events by the frozen design (ADR-0014)",
    "repeated exercises and prompts across students/splits are expected (student-disjoint, not "
    "exercise-disjoint, evaluation)",
    "held-out outcome validity is unverified by design",
    "STAPLE licence unresolved",
    "no linguistic subject has been assigned; the shared taxonomy equivalence is unverified",
)
