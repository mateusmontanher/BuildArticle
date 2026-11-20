"""Central, versionable experiment configuration.

``configs/default.toml`` is the single source of every constant; this package only
defines the schema, the validators and the loader. Values are grouped by status:
``locked`` (only decisions the spec closes), ``engineering_defaults``,
``tunable_hyperparameters`` and ``needs_empirical_validation``.
"""

from buildarticle.config.loader import DEFAULT_CONFIG_PATH, load_config, parse_config
from buildarticle.config.schema import (
    DemoLessonStructureConfig,
    EngineeringDefaultsConfig,
    EvaluationHorizonConfig,
    LessonStructureConfig,
    LockedConfig,
    ModelIdentity,
    NeedsEmpiricalValidationConfig,
    ProjectConfig,
    Tunable,
    TunableHyperparametersConfig,
)

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "DemoLessonStructureConfig",
    "EngineeringDefaultsConfig",
    "EvaluationHorizonConfig",
    "LessonStructureConfig",
    "LockedConfig",
    "ModelIdentity",
    "NeedsEmpiricalValidationConfig",
    "ProjectConfig",
    "Tunable",
    "TunableHyperparametersConfig",
    "load_config",
    "parse_config",
]
