from pathlib import Path

import pytest

from buildarticle.longitudinal.engine import WiringContext
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.wiring import build_jev_adapter, build_qwen_adapter


def test_calendar_wiring_requires_target_only(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.sqlite", {"JEV": 1, "QWEN": 1}, global_cap_usd=2)
    legacy = WiringContext(tmp_path, ledger=ledger)
    assert not build_jev_adapter(legacy).config.calendar_serialization_v2
    assert not build_qwen_adapter(legacy).config.calendar_serialization_v2
    options = {"attribution_version": "target-only-v2", "history_serialization": "calendar-v2"}
    ctx = WiringContext(tmp_path, options=options, ledger=ledger)
    assert build_jev_adapter(ctx).config.calendar_serialization_v2
    assert build_qwen_adapter(ctx).config.calendar_serialization_v2
    for options in (
        {"attribution_version": "target-only-v2"},
        {"history_serialization": "calendar-v2"},
    ):
        invalid = WiringContext(tmp_path, options=options, ledger=ledger)
        with pytest.raises(ValueError, match="selected together"):
            build_jev_adapter(invalid)
        with pytest.raises(ValueError, match="selected together"):
            build_qwen_adapter(invalid)
