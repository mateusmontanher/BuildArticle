"""B1.4: the FSE pin of the frozen P adapter's attribution version (finding F6)."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest import mock

import pytest

from buildarticle.fse.adapters import p_pin
from buildarticle.longitudinal.adapters.p_adapter import (
    MODEL_PATH,
    PAdapter,
    exposures_from_history,
    load_frozen_model,
)

from .test_b1_fixtures import POOL_21, build_snapshot

requires_frozen_model = pytest.mark.skipif(
    not MODEL_PATH.exists(), reason="frozen P model file is not present in this checkout"
)


def test_the_pin_is_target_only_v2() -> None:
    assert p_pin.FSE_P_ATTRIBUTION_VERSION == "target-only-v2"


@requires_frozen_model
def test_the_wrapper_passes_the_pinned_value_explicitly() -> None:
    model = load_frozen_model()
    with mock.patch.object(p_pin, "PAdapter", wraps=PAdapter) as spy:
        adapter = p_pin.build_fse_p_adapter(model, measure_memory=False)
    spy.assert_called_once()
    assert spy.call_args.kwargs["attribution_version"] == "target-only-v2"
    assert spy.call_args.args == (model,)
    assert adapter.attribution_version == "target-only-v2"


@requires_frozen_model
def test_the_built_adapter_records_the_pin_in_its_configuration() -> None:
    adapter = p_pin.build_fse_p_adapter(load_frozen_model(), measure_memory=False)
    document = adapter.config_document()
    assert document["event_mapping"]["version"] == "target-only-v2"


def test_the_wrapper_offers_no_way_to_choose_another_value() -> None:
    parameters = inspect.signature(p_pin.build_fse_p_adapter).parameters
    assert "attribution_version" not in parameters
    with pytest.raises(TypeError):
        p_pin.build_fse_p_adapter(attribution_version="lp1")  # type: ignore[call-arg]


@requires_frozen_model
def test_the_frozen_default_is_lp1_and_the_fse_guard_refuses_it() -> None:
    default_adapter = PAdapter(load_frozen_model(), measure_memory=False)
    assert default_adapter.attribution_version == "lp1"  # finding F6, p_adapter.py:373
    with pytest.raises(p_pin.AttributionPinError, match="'lp1'"):
        p_pin.require_fse_p_attribution(default_adapter)


@pytest.mark.parametrize("value", ["lp1", "target-only-v2 ", "TARGET-ONLY-V2", "", None])
def test_the_guard_refuses_any_other_value(value: object) -> None:
    with pytest.raises(p_pin.AttributionPinError):
        p_pin.require_fse_p_attribution(SimpleNamespace(attribution_version=value))


def test_the_guard_refuses_an_object_without_the_attribute() -> None:
    with pytest.raises(p_pin.AttributionPinError):
        p_pin.require_fse_p_attribution(object())


def test_the_guard_accepts_the_pin() -> None:
    p_pin.require_fse_p_attribution(SimpleNamespace(attribution_version="target-only-v2"))


@requires_frozen_model
def test_the_pinned_mapping_is_target_only_and_the_default_is_not() -> None:
    snap = build_snapshot(POOL_21, 5)
    with_outcome = [e for e in snap.events if e.y is not None]
    assert len(with_outcome) < len(snap.events)  # NOT_ASSESSABLE events exist in the fixture
    pinned = exposures_from_history(snap, attribution_version="target-only-v2")
    default = exposures_from_history(snap, attribution_version="lp1")
    assert len(pinned) == len(with_outcome)  # one exposure per assessable target, no co-tags
    assert len(default) > len(pinned)  # LP1 adds co-tag exposures (and keeps NA targets)
    assert all(exposure.y is not None for exposure in pinned)
