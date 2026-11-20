# data/

**M0 stores no data.** This directory only holds documentation and, later, git-ignored
local working copies.

| Path | Purpose | Tracked by git |
| --- | --- | --- |
| `data/README.md` | this file | yes |
| `data/manifest.md` | data-source manifest (sources, licences, provenance rules) | yes |
| `data/raw/` | untouched downloads (SLAM 2018, STAPLE 2020) | **no** (ignored) |
| `data/processed/` | derived datasets | **no** (ignored) |
| `data/external/` | any other third-party material | **no** (ignored) |

Rules:

1. Raw or derived datasets are never committed. `.gitignore` enforces it; do not force-add.
2. Downloading and processing the datasets belongs to milestone M1, not M0.
3. Every dataset used must have an entry in [manifest.md](manifest.md) (source, version,
   retrieval date, checksum, licence/redistribution status) before it is used.
4. Directory names come from `configs/default.toml` (`engineering_defaults.directories`);
   the code must not hard-code them.
5. Test fixtures are small synthetic examples under `tests/`, never samples of real data.
