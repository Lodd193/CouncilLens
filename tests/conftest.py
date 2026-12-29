"""Fixtures shared by the search tests and the answer tests."""

from collections.abc import Iterator
from pathlib import Path

import pytest
import streamlit
from streamlit.testing.v1 import AppTest

from tests.helpers import APP_FILE


@pytest.fixture
def app(project: Path) -> Iterator[AppTest]:
    """Return the app, ready to run in the test file's own project folder."""
    streamlit.cache_resource.clear()
    yield AppTest.from_file(APP_FILE, default_timeout=30)
    streamlit.cache_resource.clear()
