# conftest.py
import pytest

import log_util


@pytest.fixture(autouse=True)
def clean_log_buffer():
    """Start and end every test with an empty log buffer, so tests never see each other's lines."""
    log_util.LOG_LINES.clear()
    yield
    log_util.LOG_LINES.clear()
