"""Real trained spaCy pipelines are loaded once for the whole C0.5.3 test session."""

import pytest

from buildarticle.data.c053 import linguistics as lg


@pytest.fixture(scope="session")
def pipes() -> lg.Pipelines:
    loaded = lg.Pipelines.load()
    assert not loaded.failures, loaded.failures
    return loaded
