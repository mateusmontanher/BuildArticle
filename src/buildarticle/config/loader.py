"""Load and validate the central configuration from TOML."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from buildarticle.config.schema import ProjectConfig

# src/buildarticle/config/loader.py -> repository root is three levels above the package dir.
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "configs" / "default.toml"


def parse_config(data: Mapping[str, Any]) -> ProjectConfig:
    """Validate an already-parsed mapping (e.g. a modified copy of the TOML content)."""
    return ProjectConfig.model_validate(data)


def load_config(path: str | Path | None = None) -> ProjectConfig:
    """Load ``path`` (default: ``configs/default.toml``) into a validated ``ProjectConfig``.

    The default path resolves relative to the source checkout, so it works for an
    editable install (``uv sync`` / ``pip install -e .``); pass ``path`` explicitly otherwise.
    """
    if path is None:
        config_path = DEFAULT_CONFIG_PATH
        if not config_path.is_file():
            raise FileNotFoundError(
                f"Default configuration not found at {config_path}. The default path only "
                "works from a source checkout (uv sync / pip install -e .); pass an explicit "
                "path, e.g. load_config('configs/default.toml')."
            )
    else:
        config_path = Path(path)
    with config_path.open("rb") as handle:
        data = tomllib.load(handle)
    return parse_config(data)
