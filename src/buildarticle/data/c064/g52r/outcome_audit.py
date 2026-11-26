"""G5.2-R phase 1 (Agent B): audit of every prior outcome access, separating decoding/storage from USE.

Researcher Gate 1 condition: "Audit previous outcome access and distinguish mere decoding/storage from actual use in
training, feature construction, eligibility decisions or model selection. Do not interpret previous outcome decoding
as evidence that the new protocol is necessarily leakage-free."

Static evidence table built from docs, code and manifests only (file:line references). No outcome value, token label,
``.key`` or raw SLAM file, held-out row-level file or M1 exercise/event file is opened. Each axis is TRUE, FALSE or
UNKNOWN with its evidence; UNKNOWN is used whenever the evidence does not settle the question.

Outputs: ``phase1/sanitized/outcome_access_audit.json`` and ``outcome_access_audit.md``.
Run: ``.venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.outcome_audit``
"""

from typing import Any, Literal

from buildarticle.data.c064.g52r import common as c

SAN = c.PHASE_DIRS["phase1"] / "sanitized"
Tri = Literal["TRUE", "FALSE", "UNKNOWN"]
AXES = (
    "decoded",
    "stored_row_level",
    "aggregated_descriptive",
    "used_in_training",
    "used_in_feature_construction",
    "used_in_eligibility_or_threshold_decisions",
    "used_in_model_or_hyperparameter_selection",
    "used_in_split_assignment",
)
USE_AXES = AXES[3:]
SHORT = {
    "decoded": "Dec",
    "stored_row_level": "Row",
    "aggregated_descriptive": "Agg",
    "used_in_training": "Fit",
    "used_in_feature_construction": "Feat",
    "used_in_eligibility_or_threshold_decisions": "Elig",
    "used_in_model_or_hyperparameter_selection": "Sel",
    "used_in_split_assignment": "Split",
}
ALL_CELLS = "all project splits x all provider partitions (all tracks)"
NO_SPLIT = "FALSE: ADR-0014 decision 3 (assignment takes IDs and strata only); docs/splits.md L48 (outcome permutation test)"


def ax(value: Tri, evidence: str) -> dict[str, str]:
    return {"value": value, "evidence": evidence}


def row(
    rid: str,
    stage: str,
    commit: str,
    evidence: list[str],
    cells: str,
    students: list[str],
    heldout: Tri,
    granularity: list[str],
    axes: dict[str, dict[str, str]],
    note: str = "",
) -> dict[str, Any]:
    missing = [a for a in AXES if a not in axes]
    if missing:
        raise ValueError(f"{rid}: axes missing {missing}")
    return {
        "id": rid,
        "stage": stage,
        "commit": commit,
        "evidence": evidence,
        "cells": cells,
        "students": students,
        "heldout_project_students_involved": heldout,
        "granularity": granularity,
        "axes": {a: axes[a] for a in AXES},
        "note": note,
    }


def no_use(
    training: str = "no model fit in this stage", split: str = NO_SPLIT
) -> dict[str, dict[str, str]]:
    """The four 'use' axes FALSE with generic evidence (callers override where needed)."""
    return {
        "used_in_training": ax("FALSE", training),
        "used_in_feature_construction": ax("FALSE", "no feature code consumes this access"),
        "used_in_eligibility_or_threshold_decisions": ax(
            "FALSE", "no threshold/eligibility rule cites it"
        ),
        "used_in_model_or_hyperparameter_selection": ax(
            "FALSE", "no model selection exists in the repository"
        ),
        "used_in_split_assignment": ax("FALSE", split),
    }


ROWS: list[dict[str, Any]] = [
    row(
        "E1",
        "M1 SLAM parser and assembly (y_exercise for every exercise)",
        "201e403",
        [
            "docs/slam-processing.md L56-58 (dev/test labels merged from .key), L73 (y_exercise), L113 (response)",
            "data/interim/slam/exercises/*.jsonl.gz, data/processed/slam/events/*.jsonl.gz (exist; not opened)",
        ],
        ALL_CELLS,
        ["train", "validation", "test"],
        "TRUE",
        ["row-level stored"],
        {
            "decoded": ax("TRUE", "docs/slam-processing.md L56-58, L73"),
            "stored_row_level": ax(
                "TRUE", "two M1 trees on disk, unsealed until the G5.2-R outcome_guard"
            ),
            "aggregated_descriptive": ax(
                "FALSE", "the parser itself only stores; aggregates are rows E2-E4"
            ),
            **no_use(
                training="FALSE: no fit in M1; downstream fits are listed separately (E6, train x train only)"
            ),
        },
        "upstream source of E4-E10; ADR-0006 L28 keeps logistic regression/SGD out of M0/M1",
    ),
    row(
        "E2",
        "Gate A source profile and audit report",
        "201e403",
        [
            "docs/data-sources.md L31 (profile = counts), L133-147 (Y=1 rate per track x provider partition)",
            "src/buildarticle/data/audit_report.py L153-164 (error exercises per length band)",
        ],
        "pooled over project splits (computed before split-v1) x each provider partition",
        ["train", "validation", "test"],
        "TRUE",
        ["aggregate printed"],
        {
            "decoded": ax("TRUE", "rates over all users"),
            "stored_row_level": ax(
                "FALSE", "source-profile.json holds counts (docs/data-sources.md L31)"
            ),
            "aggregated_descriptive": ax("TRUE", "docs/data-sources.md L133-147"),
            **no_use(split="FALSE: computed before the split; ADR-0014 decision 3"),
        },
    ),
    row(
        "E3",
        "M1 label-bias audit and SC-17 drift note",
        "201e403",
        [
            "src/buildarticle/data/slam/bias.py L411-416 (alternative-target sensitivity on provider TRAIN only)",
            "docs/slam-processing.md L196-236, L307-308; data/reports/slam-label-bias.md",
            "docs/spec-conflicts.md L260-263 (SC-17: 'not a reason to alter the split or the target')",
        ],
        "pooled over project splits x provider train/dev/test (rates); provider train only (sensitivity)",
        ["train", "validation", "test"],
        "TRUE",
        ["aggregate printed"],
        {
            "decoded": ax("TRUE", "rates by provider partition over all users"),
            "stored_row_level": ax("FALSE", "report tables only"),
            "aggregated_descriptive": ax("TRUE", "docs/slam-processing.md L196-236"),
            **no_use(),
            "used_in_eligibility_or_threshold_decisions": ax(
                "FALSE",
                "target kept as max(token labels): bias.py L414-415; SC-17 records a risk, no decision",
            ),
        },
    ),
    row(
        "E4",
        "M1 splits-report --facts (label_rates after the freeze)",
        "201e403",
        [
            "src/buildarticle/data/splits.py L1263 (label_rates); splits_commands.py L253",
            "docs/splits.md L144-145, L214-216 (en_es 0.289 / 0.287 / 0.286 train/val/test)",
            "data/reports/split-coverage.md L144 (section 6); ADR-0014 decision 7",
        ],
        "project train, validation, test (provider partitions pooled), per track",
        ["train", "validation", "test"],
        "TRUE",
        ["aggregate printed"],
        {
            "decoded": ax("TRUE", "per-split rates include held-out students"),
            "stored_row_level": ax("FALSE", "printed rates only"),
            "aggregated_descriptive": ax("TRUE", "docs/splits.md L214-216"),
            **no_use(
                split="FALSE: computed after the freeze; ADR-0014 decision 7 ('never feeds back')"
            ),
        },
        "the researcher and AI agents have seen these three held-out rates per track",
    ),
    row(
        "E5",
        "C0 item-identity map (source_item_map.outcome) and C0 metrics",
        "46bfdc6",
        [
            "src/buildarticle/data/identity/mapping.py L153-161 (outcome=event['y_exercise'] per SLAM event)",
            "src/buildarticle/data/label_cache.py L24, L38 (outcome INTEGER column)",
            "src/buildarticle/data/identity/commands.py L174-184 (outcome_counts per track x mapping_status)",
            "data/manifests/m1_1_c0_metrics.json L86, L136, L186 (outcome_counts present; values not read)",
            "docs/m1_1_c0_implementation.md L16 ('resultado ... para reconciliação e auditoria agregada')",
            "data/processed/m1_1_c0/identity-v1.sqlite3, data/processed/m1_1_c0_final/identity-v1.sqlite3",
        ],
        ALL_CELLS,
        ["train", "validation", "test"],
        "TRUE",
        ["row-level stored", "aggregate printed"],
        {
            "decoded": ax("TRUE", "copied from M1 exercises for every SLAM event"),
            "stored_row_level": ax(
                "TRUE", "identity-v1.sqlite3 source_item_map.outcome (NOT covered by outcome_guard)"
            ),
            "aggregated_descriptive": ax(
                "TRUE", "outcome_counts pooled over students and partitions, per track"
            ),
            **no_use(),
        },
    ),
    row(
        "E6",
        "C0.5 micro-pilot: cohort, pi_train calibration and causal P / Transformer KT smoke fits",
        "b2e4c1b",
        [
            "src/buildarticle/data/micro_pilot_sample.py L15-21, L96-106 (project-train x provider-train, 12-120 attempts), L172-196 (y_exercise per event)",
            "src/buildarticle/data/micro_pilot_ml.py L17-27 (fixed constants), L72-116 (pi_train), L119-164 (features from past outcomes), L200-216 (BCE updates)",
            "scripts/run_c05_smoke.py L8-21; data/processed/m1_1_c0_5/{frozen-sample,calibration,ml-smoke}.json",
            "docs/m1_1_c0_5_implementation.md L7, L31-33 ('perdas ... de treino in-sample'; weights discarded)",
        ],
        "project train x provider train only (en_es, fr_en)",
        ["train"],
        "FALSE",
        ["row-level stored", "aggregate printed", "model fit"],
        {
            "decoded": ax(
                "TRUE", "reads M1 y_exercise for project-train students' provider-train rows"
            ),
            "stored_row_level": ax(
                "TRUE", "frozen-sample.json events carry y_exercise (micro_pilot_sample.py L191)"
            ),
            "aggregated_descriptive": ax(
                "TRUE", "pi_train prior and in-sample losses (calibration.json, ml-smoke.json)"
            ),
            "used_in_training": ax(
                "TRUE", "in-sample smoke fits of P and KT; weights discarded (doc L33)"
            ),
            "used_in_feature_construction": ax(
                "TRUE",
                "alpha/V/R from past outcomes, outcome tokens in KT (micro_pilot_ml.py L119-164)",
            ),
            "used_in_eligibility_or_threshold_decisions": ax(
                "FALSE",
                "cohort rule uses counts, days, C0 evidence; outcomes reconciled after selection (doc L7)",
            ),
            "used_in_model_or_hyperparameter_selection": ax(
                "FALSE", "hyperparameters are constants (L17-27); no validation"
            ),
            "used_in_split_assignment": ax("FALSE", NO_SPLIT),
        },
        "the only model fits in the repository (grep: torch only in micro_pilot_ml.py)",
    ),
    row(
        "E7",
        "C0.5.1 cohort (disjoint people, Jev protocol experiment)",
        "cd1027a",
        [
            "src/buildarticle/data/c051_commands.py L433-438 (cohort.json = micro_pilot_sample.freeze(...))",
            "src/buildarticle/data/micro_pilot_sample.py L172-196 (freeze writes y_exercise per event)",
            "data/processed/m1_1_c051/ has no ml-smoke output; docs/m1_1_c051_implementation.md (Jev protocol only)",
        ],
        "project train x provider train only",
        ["train"],
        "FALSE",
        ["row-level stored"],
        {
            "decoded": ax("TRUE", "via freeze()"),
            "stored_row_level": ax(
                "TRUE", "data/processed/m1_1_c051/cohort.json (by code path; file not opened)"
            ),
            "aggregated_descriptive": ax(
                "UNKNOWN",
                "no outcome aggregate found in c051_commands.py; report not audited line by line",
            ),
            **no_use(
                training="FALSE: no smoke output for C0.5.1; protocol experiment on Jev labels"
            ),
        },
    ),
    row(
        "E8",
        "C0.5.2 cohort and descriptive error rates (covered vs uncovered)",
        "761e5db",
        [
            "src/buildarticle/data/c052/sampling.py L27-30 (outcome-blind policy), L118-128 (provider train, project train), L188-214",
            "src/buildarticle/data/c052/export.py L444-445, L575-577 (descriptive_error_rate_covered/uncovered)",
            "src/buildarticle/data/c052/report.py L167 ('y_exercise aparece só como taxa descritiva')",
        ],
        "project train x provider train only",
        ["train"],
        "FALSE",
        ["row-level stored", "aggregate printed"],
        {
            "decoded": ax("TRUE", "sampling.py L188-194 reconciles y_exercise with token labels"),
            "stored_row_level": ax(
                "TRUE",
                "events with y_exercise (sampling.py L208); slam_events.csv in the C0.5.2 bundle (report.py L44)",
            ),
            "aggregated_descriptive": ax("TRUE", "export.py L444-445"),
            **no_use(),
            "used_in_eligibility_or_threshold_decisions": ax(
                "FALSE", "selection excludes y_exercise (sampling.py L212-214); report.py L167"
            ),
        },
    ),
    row(
        "E9",
        "C0.5.3 paired export (y_exercise_descriptive_only)",
        "89606cc / 03b032a",
        [
            "src/buildarticle/data/c053/export.py L337",
            "src/buildarticle/data/c053/state.py L23 (outcome fields forbidden in the Jev state)",
        ],
        "project train x provider train only (C0.5.2 cohort)",
        ["train"],
        "FALSE",
        ["row-level stored"],
        {
            "decoded": ax("TRUE", "carried from the C0.5.2 cohort"),
            "stored_row_level": ax("TRUE", "export.py L337"),
            "aggregated_descriptive": ax("UNKNOWN", "no aggregate located; not excluded"),
            **no_use(),
        },
    ),
    row(
        "E10",
        "C0.6.3 operational projection demo",
        "d8364ca",
        [
            "src/buildarticle/data/c063/operational.py L57-99 (outcome from identity DB + M1 events 'response'), L105-128 (observed_outcome exported), L135 ('no P training, no feature engineering')",
            "src/buildarticle/data/c063/build.py L285-292 (reads data/processed/slam/events)",
            "data/processed/m1_1_c063/bundle_src/analysis/operational_projection_summary.json (3,504 matched events: project train 2,440 / validation 716 / test 348; provider train 1,969 / dev 765 / test 770)",
            "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip contains analysis/operational_projection_demo.csv (34 events, 5 students)",
        ],
        "all project splits x all provider partitions (matched events); exported slice: split UNKNOWN",
        ["train", "validation", "test"],
        "TRUE",
        ["row-level stored"],
        {
            "decoded": ax(
                "TRUE",
                "outcome of 3,504 events incl. 1,064 of validation/test students loaded for an equality check",
            ),
            "stored_row_level": ax(
                "TRUE",
                "34 events of 5 students exported with observed_outcome into a review ZIP; whether any slice student is "
                "validation/test is UNKNOWN (slice = top-5 students by matched events, outcome-blind)",
            ),
            "aggregated_descriptive": ax(
                "FALSE", "summary holds counts and equality checks only (summary.json)"
            ),
            **no_use(training="FALSE: operational.py L135 'no P training, no feature engineering'"),
        },
        "highest-priority residual: possible row-level held-out outcomes inside a bundle",
    ),
    row(
        "E11",
        "C0.6.4 G0 census and independent recomputation",
        "ce14d8e",
        [
            "src/buildarticle/data/c064/slam_census.py L8-10, L241",
            "src/buildarticle/data/c064/independent_recompute.py L8-10, L551-556, L622-658",
        ],
        "values: project train x all provider partitions; structure only: validation/test",
        ["train", "validation", "test"],
        "FALSE",
        ["none (validity flag per token, discarded)"],
        {
            "decoded": ax(
                "TRUE",
                "train students: label tested for {0,1} and discarded; held-out: length/token id only",
            ),
            "stored_row_level": ax(
                "FALSE", "slam_census.py L8-10 'no outcome VALUE is ever stored'"
            ),
            "aggregated_descriptive": ax(
                "FALSE", "only counts of well-formed labels, never of values"
            ),
            **no_use(),
        },
        "held-out students: structural access only (no value decoded)",
    ),
    row(
        "E12",
        "C0.6.4 G1 materialisation (Y_error) and evidence summary",
        "64aca80",
        [
            "src/buildarticle/data/c064/g1/stream.py L276 (split resolved first), L302-326 (decode train file + dev/test .key, train students only)",
            "src/buildarticle/data/c064/g1/materialize.py L155 (slam_train_outcomes); verify.py L43",
            "src/buildarticle/data/c064/g1/evidence.py L68-74 (train_outcome_summary, pooled)",
            "data/manifests/c064_g1_selection_manifest.json outcome_contract.label_sources, heldout_outcome_policy",
            "Notion section 10.1 L351 (138,898 errors, 25.9%)",
        ],
        "project train x provider train/dev/test",
        ["train"],
        "FALSE",
        ["row-level stored", "aggregate printed"],
        {
            "decoded": ax(
                "TRUE", "2,401,546 instrumented decodes, all train (Notion section 10.3)"
            ),
            "stored_row_level": ax(
                "TRUE", "slam/outcomes/slam_train_outcomes.csv.gz (train students only)"
            ),
            "aggregated_descriptive": ax(
                "TRUE", "one pooled Y_error distribution (evidence.py L68-74)"
            ),
            **no_use(),
        },
        "held-out project students: never decoded (heldout_outcome_policy.tests)",
    ),
    row(
        "E13",
        "M1 split-v1 assignment and taxonomy Gate B pilot (control rows)",
        "201e403",
        [
            "docs/adr/ADR-0014 L27-29 (decision 3); docs/splits.md L48",
            "src/buildarticle/data/taxonomy/pilot.py L42 (outcome-like fields refused); docs/taxonomy.md L31-33, L66, L171-180",
            "docs/adr/ADR-0013 L28-31 (annotator receives ItemContent only)",
        ],
        "none",
        [],
        "FALSE",
        ["none"],
        {
            "decoded": ax("FALSE", "inputs exclude outcomes by type and test"),
            "stored_row_level": ax("FALSE", "n/a"),
            "aggregated_descriptive": ax("FALSE", "n/a"),
            **no_use(),
        },
    ),
    row(
        "E14",
        "C0.6 / C0.6.1 / C0.6.2 / C0.6.3 labelling, C0.6.4 G2-G4, scale, G5, G5.1-R, G5.1-R.1, G5.2-R (control rows)",
        "various (latest 7f19ddb)",
        [
            "src/buildarticle/data/c06/protocol.py L48; c06/pilot.py L177; c061/routing.py L4; c063/sampling.py L3",
            "src/buildarticle/data/c064/g2/audit.py L98, g3/audit.py L81 (forbidden outcome paths)",
            "src/buildarticle/data/c064/g5/access.py L23-48 (allowlist, FORBIDDEN_FILES); g5/baseline.py L164",
            "src/buildarticle/data/c064/g52r/baseline.py L65, L99, L621; c064/outcome_guard.py (G5.2-R guard)",
        ],
        "none",
        [],
        "FALSE",
        ["none"],
        {
            "decoded": ax(
                "FALSE", "labelling sees prompt/reference text only; G2+ refuse outcome paths"
            ),
            "stored_row_level": ax("FALSE", "n/a"),
            "aggregated_descriptive": ax("FALSE", "n/a"),
            **no_use(),
        },
        "G5 exposure statistics and proposed thresholds use metadata, never outcomes",
    ),
]

RESIDUAL_RISKS: list[dict[str, str]] = [
    {
        "id": "R1",
        "risk": "Held-out outcome AGGREGATES already seen: per-split Y=1 rates incl. validation/test (E4); Y=1 rates "
        "and drift by provider partition over all users (E2, E3). Neither the researcher nor the AI agents can "
        "unsee them.",
        "mitigation": "pre-register every threshold, prior and hyperparameter before any validation/test scoring; no "
        "calibration constant may be set to a value informed by these rates; disclose E2-E4 in the report.",
    },
    {
        "id": "R2",
        "risk": "Row-level held-out outcomes remain on disk unsealed: M1 trees (E1), C0 identity DB "
        "source_item_map.outcome (E5), raw SLAM train file (inline labels of all users) and dev/test .key files.",
        "mitigation": "the G5.2-R outcome_guard (another agent) blocks the two M1 trees for C0.6.4 stages through the "
        "access layer only; extend it to identity-v1.sqlite3 and datasets/*.slam.* raw/.key files, and require all "
        "future M2+ loaders to use it.",
    },
    {
        "id": "R3",
        "risk": "C0.6.3 review ZIP (data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip) carries observed outcomes of 34 "
        "events of 5 students whose project split is UNKNOWN (E10); matched events included 716 validation and 348 "
        "test events, so held-out students may be in the slice.",
        "mitigation": "authorise a split-column-only check of the slice (no outcome column read); if held-out, record "
        "it as row-level held-out exposure and keep those students out of qualitative error analysis.",
    },
    {
        "id": "R4",
        "risk": "Same-model exposure: agents of the same model family produced and read the artefacts above and will "
        "implement M2+ (snapshot builder, features, evaluation). Context or prior summaries can carry held-out "
        "aggregates into design choices.",
        "mitigation": "fresh contexts for implementation agents, code-enforced guards instead of instructions, "
        "independent QA that checks loaders and preregistration, and no reuse of E2-E4 numbers in design notes.",
    },
    {
        "id": "R5",
        "risk": "Item and prompt content is shared across project splits (G1 cross_split_overlap). Item difficulty "
        "learned from training students transfers to test students; this is legitimate in a student-disjoint "
        "protocol but is not item-level generalisation.",
        "mitigation": "state student-disjoint (not exercise-disjoint) generalisation in every claim; optional "
        "stratification of test metrics by item seen/unseen in training.",
    },
    {
        "id": "R6",
        "risk": "Temporal causality inside longitudinal replay is not established by any prior audit: ~70% of events "
        "tie on days (SC-14 open), and cutoff semantics for P, KT and LLM snapshots are not frozen.",
        "mitigation": "freeze the (days, original_event_order) cutoff rule by ADR before the snapshot builder; test "
        "that no prediction sees its own or a later outcome, including same-session ties.",
    },
    {
        "id": "R7",
        "risk": "Global preprocessing statistics (normalisers, priors such as pi_train, imputation medians, KT "
        "vocabularies) could be fit on all students if computed from M1 files or pooled reports.",
        "mitigation": "fit every learned statistic on project-train events only; C0.5's pi_train (E6) is a smoke-test "
        "value and must not be reused.",
    },
]

STATEMENT = (
    "Prior decoding of outcomes, and the absence of documented misuse in this audit, do NOT establish that the Policy "
    "B protocol is leakage-free. This audit shows only that no prior model fit, feature, eligibility rule, model "
    "selection or split assignment is documented as having used outcomes of project validation/test students. "
    "Leakage-freedom of the new protocol must be established prospectively by code-enforced guards, pre-registration "
    "and independent verification of student isolation and temporal causality."
)

CHECKS_REQUIRING_AUTHORIZATION: list[str] = [
    "project split of the 5 C0.6.3 slice students (read only the project_split_v1 column of "
    "operational_projection_demo.csv, never observed_outcome)",
    "line-by-line review of the C0.5.1 and C0.5.3 reports for outcome aggregates (E7, E9 aggregated axis UNKNOWN)",
    "whether any reviewer-facing bundle other than C0.5.2 / C0.6.3 contains row-level outcomes (bundle content scan "
    "by file name and column header only)",
]


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    used: list[dict[str, Any]] = []
    for r in rows:
        uses = [a for a in USE_AXES if r["axes"][a]["value"] == "TRUE"]
        if uses:
            used.append(
                {"id": r["id"], "cells": r["cells"], "students": r["students"], "uses": uses}
            )
    heldout_decoded = [
        r["id"]
        for r in rows
        if r["heldout_project_students_involved"] != "FALSE"
        and r["axes"]["decoded"]["value"] == "TRUE"
    ]
    heldout_used = [
        r["id"]
        for r in rows
        if r["heldout_project_students_involved"] != "FALSE"
        and any(r["axes"][a]["value"] != "FALSE" for a in USE_AXES)
    ]
    unknown = sorted(
        {f"{r['id']}:{a}" for r in rows for a in AXES if r["axes"][a]["value"] == "UNKNOWN"}
    )
    return {
        "outcomes_ever_used_beyond_decoding_storage_aggregation": used,
        "cells_with_any_use": sorted({u["cells"] for u in used}),
        "rows_decoding_heldout_project_students": heldout_decoded,
        "rows_with_heldout_involvement_and_any_use_axis_not_FALSE": heldout_used,
        "heldout_outcomes_used_beyond_descriptive_aggregates": "FALSE"
        if not heldout_used
        else "UNKNOWN",
        "heldout_row_level_storage_rows": [
            r["id"]
            for r in rows
            if r["heldout_project_students_involved"] != "FALSE"
            and r["axes"]["stored_row_level"]["value"] == "TRUE"
        ],
        "unknown_axes": unknown,
    }


def markdown(rows: list[dict[str, Any]], summ: dict[str, Any]) -> str:
    def cell(r: dict[str, Any], a: str) -> str:
        return {"TRUE": "T", "FALSE": "F", "UNKNOWN": "?"}[r["axes"][a]["value"]]

    head = (
        "| id | stage | commit | cells | students | held-out | "
        + " | ".join(SHORT[a] for a in AXES)
        + " |"
    )
    sep = "| " + " | ".join("---" for _ in range(6 + len(AXES))) + " |"
    lines = [
        "# G5.2-R phase 1: prior outcome access audit",
        "",
        "Researcher Gate 1 condition: distinguish decoding/storage from USE. Built from docs, code and manifests only; "
        "no outcome value, label, .key/raw file, held-out row or M1 exercise/event file was opened. T = TRUE, "
        "F = FALSE, ? = UNKNOWN. Axes: Dec decoded, Row stored row-level, Agg descriptive aggregate, Fit model "
        "training, Feat feature construction, Elig eligibility/threshold decision, Sel model/hyperparameter "
        "selection, Split split assignment. Evidence per axis is in outcome_access_audit.json.",
        "",
        head,
        sep,
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['stage']} | {r['commit']} | {r['cells']} | {', '.join(r['students']) or '-'} | "
            f"{r['heldout_project_students_involved']} | "
            + " | ".join(cell(r, a) for a in AXES)
            + " |"
        )
    lines += [
        "",
        "## Summary",
        "",
        "* Outcomes were USED (not just decoded/stored/aggregated) only in "
        + "; ".join(
            f"{u['id']} ({', '.join(u['uses'])}; {u['cells']})"
            for u in summ["outcomes_ever_used_beyond_decoding_storage_aggregation"]
        )
        + ". That is the C0.5 smoke test: in-sample fits and causal features on 10 project-train students' "
        "provider-train windows plus a pi_train prior from other project-train students; weights discarded.",
        "* Rows that decoded outcomes of project validation/test students: "
        + ", ".join(summ["rows_decoding_heldout_project_students"])
        + ". Every USE axis of these rows is FALSE (held-out outcomes used beyond descriptive aggregates: "
        + summ["heldout_outcomes_used_beyond_descriptive_aggregates"]
        + "). They were nevertheless stored row-level (E1, E5, E10) and aggregated descriptively (E2-E4).",
        "* No outcome of any student was used for split assignment, eligibility/threshold decisions or model/"
        "hyperparameter selection. Provider dev/test outcomes of project-train students were decoded and stored "
        "(G1, E12) but not used.",
        "* UNKNOWN axes: "
        + (", ".join(summ["unknown_axes"]) or "none")
        + "; plus the project split of the 5 C0.6.3 "
        "slice students (E10 stored row-level).",
        "",
        "## Residual risks under Policy B",
        "",
    ]
    lines += [f"* **{x['id']}** {x['risk']} Mitigation: {x['mitigation']}" for x in RESIDUAL_RISKS]
    lines += ["", "## Statement", "", STATEMENT, "", "## Checks requiring authorization", ""]
    lines += [f"* {x}" for x in CHECKS_REQUIRING_AUTHORIZATION]
    return "\n".join(lines) + "\n"


def run() -> dict[str, Any]:
    summ = summarise(ROWS)
    doc = {
        "schema": "c064-g52r-outcome-access-audit-v1",
        "agent": "B",
        "gate_condition": "Researcher Gate 1 (researcher_gate1_answer.txt L17-18)",
        "axes": list(AXES),
        "rows": ROWS,
        "summary": summ,
        "residual_risks": RESIDUAL_RISKS,
        "statement": STATEMENT,
        "checks_requiring_authorization": CHECKS_REQUIRING_AUTHORIZATION,
    }
    SAN.mkdir(parents=True, exist_ok=True)
    c.write_json(SAN / "outcome_access_audit.json", doc)
    c.write_text(SAN / "outcome_access_audit.md", markdown(ROWS, summ))
    return doc


def main() -> None:
    doc = run()
    print(
        "rows:",
        len(doc["rows"]),
        "held-out used beyond aggregates:",
        doc["summary"]["heldout_outcomes_used_beyond_descriptive_aggregates"],
    )


if __name__ == "__main__":
    main()
