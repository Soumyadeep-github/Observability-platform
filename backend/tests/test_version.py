"""Release metadata must agree: API version, UI package version and the latest release notes."""
import json
import re
from pathlib import Path

from app.main import create_app

ROOT = Path(__file__).parents[2]
EXPECTED = "1.1.0"


def test_versions_agree(tmp_path):
    api = create_app(tmp_path / "v.sqlite3").version
    ui = json.loads((ROOT / "frontend/package.json").read_text())["version"]
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
    notes = sorted((ROOT / "docs/releases").glob("v*.md"), key=lambda p: tuple(map(int, re.findall(r"\d+", p.stem))))
    readme = (ROOT / "README.md").read_text().splitlines()[0]
    assert api == ui == lock["version"] == lock["packages"][""]["version"] == EXPECTED
    assert notes[-1].stem == "v" + EXPECTED
    assert readme.endswith("v" + EXPECTED)
