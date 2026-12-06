"""Shared helpers for the TDD tooling tests. Scripts live in <repo>/scripts and are not a package."""
import importlib
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


@pytest.fixture
def load():
    return importlib.import_module


@pytest.fixture
def fake_repo(tmp_path):
    """A throwaway repo root with the directories the tooling cares about."""
    (tmp_path / "backend" / "app").mkdir(parents=True)
    (tmp_path / "backend" / "tests").mkdir(parents=True)
    (tmp_path / "frontend" / "src" / "test").mkdir(parents=True)
    return tmp_path
