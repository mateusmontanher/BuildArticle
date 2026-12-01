"""FSE-3 analysis pipeline (offline, deterministic, no network and no model call).

Usage (from the repository root):

    .venv\\Scripts\\python.exe scripts\\fse_analysis.py ^
        --trajectories-dir D:\\BuildArticle_FSE\\handoff\\fse-100d-r2-v1\\fse1\\trajectories ^
        --replay-dir <fse2> --out <fse3> ^
        [--benchmark-json runs\\fse-v1\\benchmark\\benchmark_p_b2.json]

Inputs are read only. Every output (CSV tables, figures with their plotted data, results.json)
is written under --out, which must not lie inside either input directory.
"""

from __future__ import annotations

from buildarticle.fse.analysis.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
