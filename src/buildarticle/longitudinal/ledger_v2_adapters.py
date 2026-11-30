"""Local-only adapter wiring for testing the V2 shared budget ledger.

These LP1 adapters still require scientific and temporal remediation before LP2.
This factory accepts only built-in mock transports and performs no live inference.
"""

from __future__ import annotations

from pathlib import Path

from buildarticle.longitudinal.adapters.jev_adapter import (
    JevAdapter,
    JevConfig,
    MockJevTransport,
)
from buildarticle.longitudinal.adapters.qwen_adapter import (
    GlossaryProvider,
    MockTransport,
    QwenAdapter,
    QwenInferenceConfig,
    default_glossary_provider,
)
from buildarticle.longitudinal.contracts import BudgetLedger
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger


def mock_qwen_with_v2_ledger(
    ledger: SQLiteBudgetLedger,
    *,
    transport: MockTransport,
    raw_dir: Path,
    config: QwenInferenceConfig | None = None,
    glossary: GlossaryProvider = default_glossary_provider,
) -> QwenAdapter:
    """Wire mock Qwen through the process-safe ledger for integration testing."""
    if type(transport) is not MockTransport:
        raise ValueError("only the built-in mock transport is permitted")
    budget: BudgetLedger = ledger
    return QwenAdapter(
        transport=transport, ledger=budget, raw_dir=raw_dir, config=config, glossary=glossary
    )


def mock_jev_with_v2_ledger(
    ledger: SQLiteBudgetLedger,
    *,
    transport: MockJevTransport,
    config: JevConfig | None = None,
    taxonomy_path: Path | None = None,
) -> JevAdapter:
    """Wire mock Jev with its required ordinal interpretation."""
    if type(transport) is not MockJevTransport:
        raise ValueError("only the built-in mock transport is permitted")
    resolved = config or JevConfig()
    if resolved.score_semantics != "ORDINAL":
        raise ValueError("Jev must use ordinal semantics")
    budget: BudgetLedger = ledger
    return JevAdapter(transport, budget, resolved, taxonomy_path=taxonomy_path)
