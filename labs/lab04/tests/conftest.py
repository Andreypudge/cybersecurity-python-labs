"""Shared pytest fixtures and network isolation for Lab 04 tests."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

SAMPLE_PATH = Path(__file__).resolve().parents[1] / "data" / "nvd_sample.json"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip inherited API keys and block outbound Requests calls."""
    monkeypatch.delenv("NVD_API_KEY", raising=False)
    monkeypatch.delattr("requests.sessions.Session.request")


@pytest.fixture
def sample_payload() -> dict[str, Any]:
    """Load a fresh deep copy of the synthetic NVD response."""
    data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    return copy.deepcopy(data)
