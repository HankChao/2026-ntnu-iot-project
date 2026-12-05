import pytest

from predictor.seed import seed_sessions


@pytest.fixture(scope="session")
def seeds():
    return seed_sessions()
