"""scripts/tdd.py state machine, exercised against real pytest/vitest runs of tiny fixture tests."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "tdd.py"
NODE_BIN = REPO / ".tools" / "node" / "bin"
VITEST = REPO / "frontend" / "node_modules" / ".bin" / "vitest"
needs_vitest = pytest.mark.skipif(not (VITEST.exists() and (NODE_BIN / "node").exists()), reason="local vitest/node missing")


def tdd(root, *args):
    env = {**os.environ, "TDD_REPO_ROOT": str(root)}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


def state(root):
    path = root / ".tdd" / "state.json"
    return json.loads(path.read_text()) if path.exists() else None


def phase(root):
    return (state(root) or {}).get("phase", "none")


def write_test(root, name, body):
    path = root / "backend" / "tests" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return f"backend/tests/{name}"


FAIL = "def test_adds():\n    assert 1 + 1 == 3\n"
PASS = "def test_adds():\n    assert 1 + 1 == 2\n"


@pytest.fixture
def root(tmp_path):
    return tmp_path


# ---------- red ----------
def test_red_accepts_assertion_failure(root):
    target = write_test(root, "test_a.py", FAIL)
    done = tdd(root, "red", target)
    assert done.returncode == 0, done.stdout + done.stderr
    assert phase(root) == "red" and state(root)["targets"] == [target] and state(root)["at"]


def test_red_accepts_node_id_target(root):
    target = write_test(root, "test_a.py", FAIL + "\ndef test_ok():\n    assert True\n")
    assert tdd(root, "red", target + "::test_adds").returncode == 0


def test_red_accepts_expected_error_mismatch(root):
    target = write_test(root, "test_a.py", "import pytest\n\ndef test_x():\n    with pytest.raises(ValueError):\n        pass\n")
    assert tdd(root, "red", target).returncode == 0


def test_red_rejected_when_tests_pass(root):
    target = write_test(root, "test_a.py", PASS)
    done = tdd(root, "red", target)
    assert done.returncode == 1 and "pass" in (done.stdout + done.stderr).lower()
    assert state(root) is None


def test_red_rejected_on_import_error_and_state_unchanged(root):
    ok = write_test(root, "test_ok.py", FAIL)
    assert tdd(root, "red", ok).returncode == 0
    before = state(root)
    bad = write_test(root, "test_b.py", "from nonexistent_module_xyz import thing\n\ndef test_x():\n    assert thing\n")
    done = tdd(root, "red", bad)
    assert done.returncode == 1 and "import" in (done.stdout + done.stderr).lower()
    assert state(root) == before


def test_red_rejected_on_import_error_inside_test_body(root):
    bad = write_test(root, "test_b.py", "def test_x():\n    import nonexistent_module_xyz\n")
    assert tdd(root, "red", bad).returncode == 1


def test_red_rejected_on_collection_error(root):
    bad = write_test(root, "test_c.py", "def test_x(:\n    pass\n")
    done = tdd(root, "red", bad)
    assert done.returncode == 1 and state(root) is None


def test_red_rejected_when_one_file_fails_and_another_does_not_collect(root):
    good = write_test(root, "test_a.py", FAIL)
    bad = write_test(root, "test_c.py", "def test_x(:\n    pass\n")
    assert tdd(root, "red", good, bad).returncode == 1


def test_red_rejected_when_target_selects_nothing(root):
    write_test(root, "test_a.py", FAIL)
    assert tdd(root, "red", "backend/tests/test_missing.py").returncode == 1


def test_red_without_targets_is_usage_error(root):
    assert tdd(root, "red").returncode == 2


def test_unknown_command_is_usage_error(root):
    assert tdd(root, "bogus").returncode == 2
    assert tdd(root).returncode == 2


# ---------- green ----------
def test_green_requires_red_or_refactor(root):
    write_test(root, "test_a.py", PASS)
    done = tdd(root, "green")
    assert done.returncode == 1 and phase(root) == "none"


def test_green_moves_to_green_when_everything_passes(root):
    target = write_test(root, "test_a.py", FAIL)
    assert tdd(root, "red", target).returncode == 0
    write_test(root, "test_a.py", PASS)
    done = tdd(root, "green")
    assert done.returncode == 0, done.stdout + done.stderr
    assert phase(root) == "green"


def test_green_keeps_red_while_target_still_fails(root):
    target = write_test(root, "test_a.py", FAIL)
    assert tdd(root, "red", target).returncode == 0
    done = tdd(root, "green")
    assert done.returncode == 1 and phase(root) == "red"


def test_green_keeps_phase_when_full_suite_fails(root):
    target = write_test(root, "test_a.py", FAIL)
    assert tdd(root, "red", target).returncode == 0
    write_test(root, "test_a.py", PASS)
    write_test(root, "test_other.py", "def test_regression():\n    assert False\n")
    done = tdd(root, "green")
    assert done.returncode == 1 and phase(root) == "red"


# ---------- refactor ----------
def test_refactor_only_from_green(root):
    assert tdd(root, "refactor").returncode == 1
    target = write_test(root, "test_a.py", FAIL)
    tdd(root, "red", target)
    assert tdd(root, "refactor").returncode == 1 and phase(root) == "red"


def test_full_cycle_red_green_refactor_green(root):
    target = write_test(root, "test_a.py", FAIL)
    assert tdd(root, "red", target).returncode == 0
    write_test(root, "test_a.py", PASS)
    assert tdd(root, "green").returncode == 0
    assert tdd(root, "refactor").returncode == 0 and phase(root) == "refactor"
    assert tdd(root, "green").returncode == 0 and phase(root) == "green"


# ---------- status ----------
def test_status_reports_phase_targets_and_age(root):
    out = tdd(root, "status")
    assert out.returncode == 0 and "idle" in out.stdout
    target = write_test(root, "test_a.py", FAIL)
    tdd(root, "red", target)
    out = tdd(root, "status").stdout
    assert "red" in out and target in out and "ago" in out


# ---------- frontend (one real vitest fixture) ----------
def frontend_fixture(root, body):
    (root / "frontend" / "src").mkdir(parents=True, exist_ok=True)
    node_modules = root / "frontend" / "node_modules"
    if not node_modules.exists():
        node_modules.symlink_to(REPO / "frontend" / "node_modules")
    (root / "frontend" / "package.json").write_text('{"type": "module"}')
    path = root / "frontend" / "src" / "sum.test.ts"
    path.write_text(f'import {{ test, expect }} from "vitest";\n{body}\n')
    return "frontend/src/sum.test.ts"


@needs_vitest
def test_frontend_red_then_green_with_real_vitest(root):
    target = frontend_fixture(root, 'test("adds", () => { expect(1 + 1).toBe(3); });')
    done = tdd(root, "red", target)
    assert done.returncode == 0, done.stdout + done.stderr
    assert phase(root) == "red"
    frontend_fixture(root, 'test("adds", () => { expect(1 + 1).toBe(2); });')
    write_test(root, "test_ok.py", PASS)
    done = tdd(root, "green")
    assert done.returncode == 0, done.stdout + done.stderr
    assert phase(root) == "green"


@needs_vitest
def test_frontend_red_rejected_when_suite_fails_to_load(root):
    target = frontend_fixture(root, 'import { nothing } from "./does-not-exist";\ntest("x", () => { expect(nothing).toBe(1); });')
    done = tdd(root, "red", target)
    assert done.returncode == 1 and state(root) is None


@needs_vitest
def test_frontend_red_rejected_when_test_passes(root):
    target = frontend_fixture(root, 'test("adds", () => { expect(1 + 1).toBe(2); });')
    assert tdd(root, "red", target).returncode == 1
