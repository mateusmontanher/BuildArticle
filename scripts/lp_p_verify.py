"""W3: verify the immutable reference of the frozen P before/after the longitudinal pilot.

Usage::

    .venv\\Scripts\\python.exe scripts/lp_p_verify.py --phase before
    .venv\\Scripts\\python.exe scripts/lp_p_verify.py --phase after

Each run recomputes the physical SHA-256 of the frozen artifacts, checks them against the model
manifest and the adapter constants, verifies the git commits, cross-checks the train-only prior
and fills against the C2 store ``preprocessing`` table (opened read-only) and the cold-start
example, and records the result under ``phases[<phase>]`` of
``runs/longitudinal-pilot-v1/p/verification.json``. When both ``before`` and ``after`` exist the
file states whether every fingerprint was preserved. Nothing outside that file is written.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.adapters import p_adapter as pa
from buildarticle.longitudinal.contracts import (
    HistorySnapshot,
    canonical_json,
    lesson_start_seconds,
)

ROOT = pa.ROOT
MODEL_DIR = pa.MODEL_DIR
C2_STORE = ROOT / "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3"
OUT = ROOT / "runs/longitudinal-pilot-v1/p/verification.json"
TRACKED = (
    "model.json",
    "model_manifest.json",
    "configuration.json",
    "selected_candidate.json",
    "synthetic_example.json",
)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _git(*args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout.strip()


class Checks:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, name: str, expected: Any, observed: Any) -> None:
        self.items.append(
            {"name": name, "expected": expected, "observed": observed, "ok": expected == observed}
        )

    @property
    def ok(self) -> bool:
        return all(item["ok"] for item in self.items)


def c2_preprocessing() -> dict[str, Any] | None:
    if not C2_STORE.exists():
        return None
    uri = C2_STORE.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM preprocessing")}


def verify() -> dict[str, Any]:
    checks = Checks()
    shas = {name: pa.file_sha256(MODEL_DIR / name) for name in TRACKED}
    manifest = _read(MODEL_DIR / "model_manifest.json")
    model = _read(MODEL_DIR / "model.json")
    candidate = _read(MODEL_DIR / "selected_candidate.json")

    # Physical fingerprints against the manifest and the adapter's frozen constants.
    checks.add(
        "model.json sha256 == manifest.model_sha256", manifest["model_sha256"], shas["model.json"]
    )
    checks.add("model.json sha256 == adapter constant", pa.FROZEN_MODEL_SHA256, shas["model.json"])
    checks.add(
        "configuration.json sha256 == manifest.configuration_sha256",
        manifest["configuration_sha256"],
        shas["configuration.json"],
    )
    checks.add(
        "configuration.json sha256 == adapter constant",
        pa.FROZEN_CONFIGURATION_SHA256,
        shas["configuration.json"],
    )
    checks.add("manifest.git_commit", pa.FROZEN_MODEL_GIT_COMMIT, manifest["git_commit"])
    checks.add(
        "manifest.configuration_id", pa.FROZEN_CONFIGURATION_ID, manifest["configuration_id"]
    )

    # Selected configuration.
    checks.add("model.version", pa.FROZEN_VERSION, model["version"])
    checks.add("model.id", pa.FROZEN_CONFIGURATION_ID, model["id"])
    checks.add("model.(m,h,C)", [10, 1, 0.1], [model["m"], model["h"], model["C"]])
    checks.add("model.feature_order", ["alpha", "e_star", "v", "t"], model["feature_order"])
    checks.add("model.fitted_on", "PROJECT_TRAIN", model["fitted_on"])
    for key in ("mean", "scale", "variance", "weights", "intercept", "raw_weights"):
        checks.add(f"model.{key} == selected_candidate.{key}", candidate[key], model[key])

    # Git commits.
    code, _ = _git("cat-file", "-e", pa.FROZEN_MODEL_GIT_COMMIT)
    checks.add("git cat-file -e model commit (exit code)", 0, code)
    code, _ = _git("cat-file", "-e", pa.P_TESTING_CLOSURE_COMMIT)
    checks.add("git cat-file -e P testing closure commit (exit code)", 0, code)
    code, _ = _git("merge-base", "--is-ancestor", pa.P_TESTING_CLOSURE_COMMIT, "HEAD")
    checks.add("P testing closure commit is an ancestor of HEAD (exit code)", 0, code)
    _, head = _git("rev-parse", "HEAD")

    # Train-only prior and fills (C2 store, read-only) against the adapter constants.
    pre = c2_preprocessing()
    if pre is None:
        checks.add("C2 store available", True, False)
    else:
        checks.add("C2 pi_train_errors", pa.PRIOR_ERRORS, pre["pi_train_errors"])
        checks.add("C2 pi_train_outcomes", pa.PRIOR_OUTCOMES, pre["pi_train_outcomes"])
        checks.add("C2 pi_train", pa.PI_TRAIN, pre["pi_train"])
        checks.add("PI_TRAIN == 110244/1291189", 110244 / 1291189, pa.PI_TRAIN)
        checks.add("C2 t_imputation.statistic", "median", pre["t_imputation"]["statistic"])
        checks.add("C2 t_imputation.fill_value", pa.T_FILL, pre["t_imputation"]["fill_value"])
        checks.add("C2 v_imputation.statistic", "mean", pre["v_imputation"]["statistic"])
        checks.add("C2 v_imputation.fill_value", pa.V_FILL, pre["v_imputation"]["fill_value"])

    # Adapter end to end: frozen load and cold-start example reproduction.
    adapter = pa.PAdapter(pa.load_frozen_model(), measure_memory=False)
    checks.add("adapter.model_id", "p-global-v1/m10-h1-c0.1", adapter.model_id)
    checks.add("adapter.model_version", manifest["model_sha256"], adapter.model_version)
    example = _read(MODEL_DIR / "synthetic_example.json")
    cold = adapter.trace(HistorySnapshot("lp1-X-r1", 1, lesson_start_seconds(1), ("s",), ()))
    checks.add("cold-start X == synthetic_example.pre_response_x", example["pre_response_x"],
               list(cold.subjects[0].filled_x))  # fmt: skip

    return {
        "verified_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": "PASS" if checks.ok else "FAIL",
        "git_head": head,
        "fingerprints": {
            **{f"runs/p-m2m3-final-v1/{k}": v for k, v in shas.items()},
            "adapter_config_fingerprint": adapter.config_fingerprint(),
        },
        "frozen_parameters": {
            "pi_train": pa.PI_TRAIN,
            "pi_train_fraction": [pa.PRIOR_ERRORS, pa.PRIOR_OUTCOMES],
            "v_fill": pa.V_FILL,
            "t_fill": pa.T_FILL,
            "source": "C2 store preprocessing table (read-only) == buildarticle.data.v0.contract",
        },
        "cold_start_trace": cold.document()["subjects"][0],
        "checks": checks.items,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--phase", choices=("before", "after", "adhoc"), default="adhoc")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = verify()
    for item in result["checks"]:
        print(("PASS " if item["ok"] else "FAIL ") + item["name"])
    model_sha = result["fingerprints"]["runs/p-m2m3-final-v1/model.json"]
    print(f"status={result['status']} model_sha256={model_sha}")
    if not args.no_write:
        out: Path = args.out
        record: dict[str, Any] = _read(out) if out.exists() else {"phases": {}}
        record["schema"] = "lp-p-verification-v1"
        record["phases"][args.phase] = result
        before, after = record["phases"].get("before"), record["phases"].get("after")
        record["fingerprints_preserved"] = (
            None if before is None or after is None
            else before["fingerprints"] == after["fingerprints"]
        )  # fmt: skip
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(canonical_json(record) + "\n", encoding="utf-8", newline="\n")
        print(f"recorded phase={args.phase} -> {out}")
        if record["fingerprints_preserved"] is not None:
            print(f"fingerprints_preserved={record['fingerprints_preserved']}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
