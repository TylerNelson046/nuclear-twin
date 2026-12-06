"""Pytest configuration — shared fixtures and Streamlit AppTest path harness.

AppTest.from_file() resolves relative paths against the *calling test file*
(Streamlit ≥1.x), not the process cwd. Tests under tests/ therefore cannot
use ``"app.py"`` — that looks for tests/app.py and raises FileNotFoundError
before any app code runs. Always load the repo-root app via APP_PATH.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# conftest.py lives at the repository root.
REPO_ROOT = Path(__file__).resolve().parent
APP_PATH = str(REPO_ROOT / "app.py")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "legacy_helion: tests the frozen helion/ package (pre-FaithfulHelionSpec); "
        "authoritative gates are tests/helion/",
    )


def make_app_test(*, default_timeout: float = 240):
    """
    Build an AppTest bound to the repo-root app.py.

    Args:
        default_timeout: seconds before a script run times out.

    Returns:
        streamlit.testing.v1.AppTest instance (not yet .run()).
    """
    pytest.importorskip("streamlit.testing.v1")
    from streamlit.testing.v1 import AppTest

    if not Path(APP_PATH).is_file():
        raise FileNotFoundError(
            f"Streamlit entry point not found at {APP_PATH!r} "
            f"(REPO_ROOT={REPO_ROOT})"
        )
    return AppTest.from_file(APP_PATH, default_timeout=default_timeout)
