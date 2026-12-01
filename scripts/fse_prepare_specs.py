"""Prepare only proposed private state-0 and trajectory specifications, never model requests."""

from __future__ import annotations

import argparse
from pathlib import Path

from buildarticle.fse import contracts as c
from buildarticle.fse.agenda import BANK_FINGERPRINT, DEFAULT_BANK_DIR
from buildarticle.fse.engine.spec import spec_to_document
from buildarticle.fse.generation.t1_bridge import init_trajectory_from_t1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    for r in c.ACTIVE_REPLICAS:
        for profile in c.ACTIVE_PROFILES:
            for calendar in c.CALENDARS:
                engine = init_trajectory_from_t1(
                    args.run_dir.resolve(),
                    profile_key=profile,
                    calendar=calendar,
                    replica=r,
                    bank_dir=DEFAULT_BANK_DIR,
                    bank_fingerprint=BANK_FINGERPRINT,
                )
                doc = spec_to_document(engine.spec)
                print(
                    f"{engine.spec.trajectory_id} lessons={engine.spec.n_lessons} "
                    f"spec_sha256={doc['spec_sha256']}"
                )


if __name__ == "__main__":
    main()
