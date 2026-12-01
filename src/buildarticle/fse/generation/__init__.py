"""Generation of FSE lessons by Claude subagents: round driver, file transport and T1 bridge (T2.4).

The driver never calls a model API. Subagent dispatch is performed by the integrator.
"""

from buildarticle.fse.generation.driver import (
    RoundReport,
    ensure_manifest,
    format_reports,
    run_round,
)
from buildarticle.fse.generation.file_transport import FileTransport

__all__ = [
    "FileTransport",
    "RoundReport",
    "ensure_manifest",
    "format_reports",
    "run_round",
]
