"""Pytest configuration — FaithfulHelion vs legacy Helion test markers."""

from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "legacy_helion: tests the frozen helion/ package (pre-FaithfulHelionSpec); "
        "authoritative gates are tests/helion/",
    )
