"""Experiment manifest, reproduction instructions and README_FIRST of the G0 bundle."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import analysis as an
from buildarticle.data.c064 import slam_census as sc


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def experiment_manifest(root: Path, out: Path) -> dict[str, Any]:
    checks = json.loads((out / "audit/input_checksums.json").read_text(encoding="utf-8"))
    staple = json.loads((out / "staple/a4_run_manifest.json").read_text(encoding="utf-8"))
    generated = {
        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for d in ("provenance", "slam", "longitudinal", "staple", "analysis")
        for p in sorted((out / d).rglob("*"))
        if p.is_file()
    }
    return {
        "experiment": "C0.6.4 / G0 - single-direction dataset audit",
        "gate": "G0 only (G1/G2/G3 not started)",
        "code_commit_at_run": git(root, "rev-parse", "HEAD"),
        "working_tree_note": "audit code is new/untracked at run time; committed locally after QA",
        "input_file_hashes": checks["files"],
        "staple_input_hashes": "see staple/staple_inventory.csv (sha256 per file)",
        "staple_agent_manifest_keys": sorted(staple)[:12],
        "dataset_versions": {
            "SLAM": "SLAM 2018 shared-task data, files dated 20190204 (changelog release 4.0, 2019-02-13)",
            "STAPLE": "STAPLE 2020 (train 2020-01-13, dev/test 2020-02-20)",
        },
        "configuration": {
            "tracks": list(sc.TRACKS),
            "partitions": list(sc.PARTS),
            "text_formats": list(sc.TEXT_FORMATS),
            "project_split": "data/manifests/split-v1.csv (frozen; unchanged)",
            "seed": "not applicable: no sampling anywhere in G0",
        },
        "normalization_rules": {
            "prompt_normalization": "identity.canonicalization.normalize (NFC, CRLF->LF, fold spaces/tabs, strip)",
            "prompt_only_key": "sha256(normalised prompt + 0x1f + prompt language); audit-only",
            "informational_prompt_overlap": "casefold + punctuation removed (STAPLE vs SLAM only)",
        },
        "direction_mapping_rules": {
            "text_formats": "prompt language = second half of track name, response language = first half",
            "listen": "audio of the response language; no text prompt (not a translation direction)",
            "verification": "closed-class word lexicon; stratum verified when >= "
            f"{an.STRATUM_AGREEMENT:.0%} of determinable texts agree with the documented language",
        },
        "eligibility_rules": {
            "gates_in_order": list(an.GATES),
            "outcome_policy": {
                "train": "label well-formed (0/1)",
                "validation": "structural presence only",
                "test": "structural presence only",
            },
        },
        "aggregation_rules": {
            "raw_record": "block (exercise attempt)",
            "raw_tokens": "token lines (not exercises)",
            "observed_day": "distinct floor(days) of eligible events",
            "percentiles": "linear interpolation",
            "unique_students": "distinct pseudonymised students of the track",
        },
        "sampling_seed_if_applicable": None,
        "generated_artifact_hashes": generated,
        "network_or_model_calls": 0,
        "paid_spend_usd": 0,
    }


def reproduction_instructions() -> str:
    return """# Reproduction instructions (C0.6.4 / G0)

There are two different kinds of reproduction. Do not confuse them.

## 1. Recompute the reported summaries from the BUNDLED tables (no original data needed)

```
python code/reproduce_offline.py          # run from the extracted bundle root; stdlib only; sockets blocked
```

It verifies every member checksum (`manifest.json`), recomputes the history distributions and the
minimum-history scenarios from `longitudinal/student_history_summary.csv`, checks the census / funnel /
exclusion tables for internal consistency, regenerates `analysis/master_direction_comparison.csv` and
`analysis/candidate_rankings.csv` with `code/audit_source_code/master.py` and compares them with the
shipped files, and cross-checks `analysis/quantitative_summary.json`. Exit code 0 means all checks pass.

## 2. Recount the original corpus (needs the repository and the raw datasets)

The raw SLAM and STAPLE files are NOT in the bundle (licence and size). With the BuildArticle repository
checked out at the commit named in `experiment_manifest.json`, the original `datasets/` folder and the
project virtual environment:

```
python -m buildarticle.data.c064.staple_audit --datasets datasets --out data/processed/m1_1_c064/staple
python -m buildarticle.data.c064.build_tables --root . --out data/processed/m1_1_c064
python -m buildarticle.data.c064.finalize_tables --root . --out data/processed/m1_1_c064
```

Input file checksums are in `audit/input_checksums.json` and `staple/staple_inventory.csv`; compare
them with your copy before trusting the recount. `build_tables` also reconciles the recount, read-only,
with the historical identity database (`data/processed/m1_1_c0/identity-v1.sqlite3`) when present.
The independent implementation used by agent A5 is `code/audit_source_code/independent_recompute.py`.

No step needs network access, an API key or a model call.
"""
