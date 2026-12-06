"""scripts/tdd_proof.py: CI-grade proof that the tests changed in a range fail against the old code."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "tdd_proof.py"
OLD = "def add(a, b):\n    return a - b\n"
NEW = "def add(a, b):\n    return a + b\n"
TEST = "from app.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def commit(repo, files, message="change"):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, {"README.md": "x", "backend/app/__init__.py": "", "backend/app/calc.py": OLD}, "base")
    return tmp_path


def proof(repo, base="HEAD~1", *extra):
    return subprocess.run([sys.executable, str(SCRIPT), "--base", base, "--repo", str(repo), *extra], capture_output=True, text=True)


def out(done):
    return done.stdout + done.stderr


def test_no_guarded_change_passes(repo):
    commit(repo, {"docs/a.md": "1"})
    done = proof(repo)
    assert done.returncode == 0 and "no code change" in out(done).lower()


def test_code_without_tests_fails(repo):
    commit(repo, {"backend/app/calc.py": NEW})
    done = proof(repo)
    assert done.returncode == 1 and "without tests" in out(done)


def test_test_that_fails_against_old_code_proves_tdd(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": TEST})
    done = proof(repo)
    assert done.returncode == 0, out(done)
    assert "proven" in out(done).lower()


def test_test_that_passes_against_old_code_is_not_proof(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": "def test_ok():\n    assert True\n"})
    done = proof(repo)
    assert done.returncode == 1 and "pass" in out(done).lower()


def test_import_error_against_old_code_is_not_proof(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/app/other.py": "X = 1\n",
                  "backend/tests/test_other.py": "from app.other import X\n\n\ndef test_x():\n    assert X == 1\n"})
    done = proof(repo)
    assert done.returncode == 1


def test_one_behavioural_failure_among_files_is_enough(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/app/other.py": "X = 1\n",
                  "backend/tests/test_other.py": "from app.other import X\n\n\ndef test_x():\n    assert X == 1\n",
                  "backend/tests/test_calc.py": TEST})
    assert proof(repo).returncode == 0


def test_refactor_trailer_skips_the_proof(repo):
    commit(repo, {"backend/app/calc.py": NEW}, "tidy\n\nTDD: refactor")
    done = proof(repo)
    assert done.returncode == 0 and "refactor" in out(done)


def test_trailer_on_only_some_commits_does_not_skip(repo):
    commit(repo, {"backend/app/calc.py": NEW}, "tidy\n\nTDD: refactor")
    commit(repo, {"backend/app/more.py": "Y = 1\n"}, "feature without trailer")
    assert proof(repo, "HEAD~2").returncode == 1


def test_non_code_commit_does_not_need_the_trailer(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": TEST}, "feat")
    commit(repo, {"docs/a.md": "1"}, "docs")
    assert proof(repo, "HEAD~2").returncode == 0


def test_scripts_are_guarded_code(repo):
    commit(repo, {"scripts/tool.py": "VALUE = 2\n"})
    assert proof(repo).returncode == 1


def test_scripts_change_proven_by_backend_test(repo):
    commit(repo, {"scripts/tool.py": "VALUE = 1\n"}, "base tool")
    test = "import pathlib\n\n\ndef test_tool():\n    assert 'VALUE = 2' in (pathlib.Path(__file__).parents[2] / 'scripts' / 'tool.py').read_text()\n"
    commit(repo, {"scripts/tool.py": "VALUE = 2\n", "backend/tests/test_tool.py": test})
    assert proof(repo).returncode == 0


def test_worktree_is_removed_after_success_and_failure(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": TEST})
    proof(repo)
    commit(repo, {"backend/tests/test_calc.py": "def test_ok():\n    assert True\n"})
    proof(repo)
    assert len(git(repo, "worktree", "list").strip().splitlines()) == 1


def test_head_checkout_is_not_modified(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": TEST})
    proof(repo)
    assert (repo / "backend/app/calc.py").read_text() == NEW
    assert git(repo, "status", "--porcelain").strip() == ""


def test_added_guarded_file_is_removed_in_the_old_tree(repo):
    commit(repo, {"backend/app/extra.py": "def f():\n    return 1\n",
                  "backend/tests/test_extra.py": "import os\n\n\ndef test_extra_absent_before():\n    assert not os.path.exists('app/extra.py')\n"})
    assert proof(repo).returncode == 1  # passes in the old tree, so no proof
    commit(repo, {"backend/tests/test_extra.py": "import os\n\n\ndef test_extra_exists():\n    assert os.path.exists('app/extra.py')\n"})
    assert proof(repo, "HEAD~2").returncode == 0


def test_explicit_head(repo):
    commit(repo, {"backend/app/calc.py": NEW, "backend/tests/test_calc.py": TEST})
    commit(repo, {"docs/a.md": "1"})
    done = proof(repo, "HEAD~2", "--head", "HEAD~1")
    assert done.returncode == 0, out(done)


def test_unknown_base_is_a_usage_or_git_error(repo):
    assert proof(repo, "nope-ref").returncode == 2
