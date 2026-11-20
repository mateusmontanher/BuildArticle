# Environment

## Supported setup

| Item | Value |
| --- | --- |
| Python | 3.11 or newer (`requires-python`); `.python-version` pins 3.12 for uv |
| Package manager | uv; `uv.lock` is tracked and is the reproducibility record |
| Build backend | hatchling, src layout |
| Runtime dependency | pydantic v2 (`>=2.7,<3`) |
| Dev dependencies | pytest, ruff, mypy (dependency group `dev`) |
| Hardware needed in M0 | none specific; no GPU, no dataset, no model |

Install with `uv sync`. The documented alternative is `python -m venv .venv`,
activate it, then `python -m pip install -e . --group dev` (pip 25.1 or newer; for older pip
install the project with `-e .` and then `pytest ruff mypy`). The pip route was verified
in a throwaway venv and passes the test suite, but it ignores `uv.lock`, so resolved versions
can differ from the locked ones.

## Recording the real environment

`scripts/record_environment.py` (standard library only) writes
[environment-snapshot.md](environment-snapshot.md) with what is **detected** on the machine
running it: git branch and commit, Python, OS, CPU, RAM, GPU (through `nvidia-smi`; "not detected" if
absent), uv version, SHA-256 of `uv.lock`, direct-dependency licences from package
metadata, and all installed package versions. It writes no timestamp, host name or path, so the
output is deterministic for a given environment.

```powershell
uv run python scripts/record_environment.py            # rewrite the snapshot
uv run python scripts/record_environment.py --check    # exit 1 if it is stale
```

`--check` ignores the "Git branch" and "Git commit" rows (they are still recorded), because the
commit necessarily changes once the snapshot itself is committed.

Rerun it whenever dependencies, `uv.lock` or the machine change, and commit the result.
Run it from the environment you want to document (`uv run` uses the project environment).

## Reference hardware versus detected hardware

The spec (section 13.2) cites a researcher-reported reference machine: GTX 1660 Super 6 GB,
i5-10400F, 16 GB RAM. That is a planning assumption taken from the researcher. It is
recorded in the config as `needs_empirical_validation.llm.reference_hardware` (flagged as
not verified) and is **not** treated as a measurement. Only the snapshot reflects what a script
actually detected, and it may or may not match the reference machine. Context-window fit,
VRAM, latency and quantisation for the LLM must be measured on the machine used for the
run before any claim is made.

## Licences

The snapshot lists the licence declared in each direct dependency's metadata. That is not a legal
review. Licences and redistribution terms of the SLAM 2018 and STAPLE 2020 data, and of the
Qwen3-4B checkpoint, are not assumed anywhere in the repository and must be verified when the
artefacts are first retrieved (see [../data/manifest.md](../data/manifest.md)).
