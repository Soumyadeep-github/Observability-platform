"""scripts/tdd_ci.py: a diff that touches production code must also touch tests."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "tdd_ci.py"


def git(repo, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("x")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def commit(repo, files):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "change")


def run_ci(repo, base):
    return subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--repo", str(repo)], capture_output=True, text=True)


def test_production_only_change_fails(repo):
    commit(repo, {"backend/app/x.py": "1"})
    done = run_ci(repo, "HEAD~1")
    assert done.returncode == 1 and "backend/app/x.py" in done.stdout + done.stderr


def test_production_plus_backend_test_passes(repo):
    commit(repo, {"backend/app/x.py": "1", "backend/tests/test_x.py": "1"})
    assert run_ci(repo, "HEAD~1").returncode == 0


def test_production_plus_frontend_test_passes(repo):
    commit(repo, {"frontend/src/App.tsx": "1", "frontend/src/App.test.tsx": "1"})
    assert run_ci(repo, "HEAD~1").returncode == 0


def test_frontend_support_file_is_not_a_test(repo):
    commit(repo, {"frontend/src/App.tsx": "1", "frontend/src/test/setup.ts": "1"})
    assert run_ci(repo, "HEAD~1").returncode == 1


def test_docs_only_change_passes(repo):
    commit(repo, {"docs/a.md": "1", ".github/workflows/a.yml": "1"})
    assert run_ci(repo, "HEAD~1").returncode == 0


def test_scripts_and_githooks_changes_need_tests(repo):
    commit(repo, {"scripts/x.py": "1", ".githooks/pre-push": "1"})
    done = run_ci(repo, "HEAD~1")
    assert done.returncode == 1 and "scripts/x.py" in done.stdout and ".githooks/pre-push" in done.stdout


def test_all_zero_base_is_skipped(repo):
    commit(repo, {"backend/app/x.py": "1"})
    done = run_ci(repo, "0" * 40)
    assert done.returncode == 0 and "skip" in done.stdout.lower()


def test_unknown_base_is_an_error(repo):
    assert run_ci(repo, "nope-ref").returncode == 2


def test_explicit_head_limits_the_range(repo):
    commit(repo, {"backend/app/x.py": "1"})
    commit(repo, {"backend/tests/test_x.py": "1"})
    base = [sys.executable, str(SCRIPT), "--base", "HEAD~2", "--repo", str(repo)]
    assert subprocess.run(base, capture_output=True, text=True).returncode == 0
    assert subprocess.run(base + ["--head", "HEAD~1"], capture_output=True, text=True).returncode == 1
