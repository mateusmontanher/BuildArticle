"""Run disposable C0.5 smoke tests on the local CSV review package."""

import argparse
from pathlib import Path

from buildarticle.data.identity.mapping import read_json
from buildarticle.data.micro_pilot_commands import write_json
from buildarticle.data.micro_pilot_ml import calibration, histories, smoke


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    local = args.data / "processed/m1_1_c0_5"
    examples = histories(args.data / "reports/m1_1_micro_pilot_events.csv")
    file = local / "calibration.json"
    baseline = read_json(file) if file.exists() else calibration(args.data)
    write_json(file, baseline)
    result = smoke(
        examples, baseline["pi_train"], baseline["response_time_median"], force_cpu=args.cpu
    )
    write_json(local / "ml-smoke.json", result)
    manifest_path = local / "manifest.json"
    manifest = read_json(manifest_path)
    manifest["experiment_configuration"] = result
    manifest["train_calibration"] = baseline
    write_json(manifest_path, manifest)
    print(result)


if __name__ == "__main__":
    main()
