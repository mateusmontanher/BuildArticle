"""Shared pytest configuration. Factories live in ``tests.fixtures.factories``."""

from datetime import datetime

import pytest

from tests.fixtures.factories import T0


@pytest.fixture
def t0() -> datetime:
    """The fixed reference instant (tz-aware UTC)."""
    return T0
