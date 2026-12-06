"""Shared path classification and state handling for the TDD tooling. Stdlib only."""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

PHASES = ("idle", "red", "green", "refactor")
MAX_AGE_SECONDS = 60 * 60
TEST_FILE = re.compile(r"\.test\.tsx?$")


def repo_root(env=None):
    """Repo root: TDD_REPO_ROOT (for tests) or the parent of this scripts directory."""
    override = (env if env is not None else os.environ).get("TDD_REPO_ROOT")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


def relative_to_root(path, root):
    """Path relative to root as a POSIX-style tuple of parts, or None if outside the repo."""
    absolute = os.path.normpath(path if os.path.isabs(path) else os.path.join(os.getcwd(), path))
    for candidate_root in {str(root), os.path.realpath(root)}:
        for candidate in {absolute, os.path.realpath(absolute)}:
            try:
                rel = os.path.relpath(candidate, candidate_root)
            except ValueError:
                continue
            if rel != ".." and not rel.startswith(".." + os.sep):
                return tuple(Path(rel).parts)
    return None


def is_production(path, root):
    parts = relative_to_root(str(path), root)
    if not parts:
        return False
    if parts[0] == ".githooks" and len(parts) >= 2:
        return True
    if parts[0] == "scripts" and len(parts) >= 2:
        return not (parts[-1].startswith("test_") or "tests" in parts[1:-1] or "__pycache__" in parts)
    if len(parts) < 3:
        return False
    if parts[:2] == ("backend", "app"):
        return True
    if parts[:2] == ("frontend", "src"):
        return not (TEST_FILE.search(parts[-1]) or parts[2] == "test")
    return False


def is_tdd_state(path, root):
    parts = relative_to_root(str(path), root)
    return bool(parts) and parts[0] == ".tdd"


def is_test_file(rel):
    """Test files for the CI check: backend/tests/** and frontend/src/**/*.test.ts(x). `rel` is a POSIX string."""
    return rel.startswith("backend/tests/") or (rel.startswith("frontend/src/") and bool(TEST_FILE.search(rel)))


def state_path(root):
    return Path(root) / ".tdd" / "state.json"


def read_state(root):
    try:
        data = json.loads(state_path(root).read_text())
        if data.get("phase") in PHASES:
            return {"phase": data["phase"], "targets": list(data.get("targets", [])), "at": data.get("at")}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return {"phase": "idle", "targets": [], "at": None}


def write_state(root, phase, targets):
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"phase": phase, "targets": list(targets), "at": datetime.now(timezone.utc).isoformat()}, indent=2))


def age_seconds(state, now=None):
    try:
        at = datetime.fromisoformat(state["at"])
    except (KeyError, TypeError, ValueError):
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - at).total_seconds()
