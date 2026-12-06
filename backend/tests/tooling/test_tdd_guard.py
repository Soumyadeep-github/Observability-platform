"""Behaviour of the PreToolUse TDD guard (scripts/tdd_guard.py)."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

import tdd_common
import tdd_guard


def set_state(root, phase, targets=("t",), age_minutes=0):
    at = datetime.now(timezone.utc) - timedelta(minutes=age_minutes)
    state = root / ".tdd"
    state.mkdir(exist_ok=True)
    (state / "state.json").write_text(json.dumps({"phase": phase, "targets": list(targets), "at": at.isoformat()}))


def edit(root, rel, tool="Edit"):
    return {"tool_name": tool, "tool_input": {"file_path": str(root / rel)}}


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


def decide(root, event, env=None):
    return tdd_guard.evaluate(event, root=root, env=env or {})


# ---------- classification ----------
@pytest.mark.parametrize("rel,expected", [
    ("backend/app/main.py", True),
    ("backend/app/domain/x.py", True),
    ("frontend/src/App.tsx", True),
    ("frontend/src/domain/a.ts", True),
    ("frontend/src/App.test.tsx", False),
    ("frontend/src/api.test.ts", False),
    ("frontend/src/test/setup.ts", False),
    ("backend/tests/test_api.py", False),
    ("docs/readme.md", False),
    ("scripts/check.py", True),
    ("scripts/tdd_guard.py", True),
    ("scripts/test_helper.py", False),
    ("scripts/tests/test_x.py", False),
    (".githooks/pre-push", True),
    (".github/workflows/poc.yml", False),
    ("CLAUDE.md", False),
    ("frontend/package.json", False),
])
def test_classification_inside_repo(fake_repo, rel, expected):
    assert tdd_common.is_production(fake_repo / rel, fake_repo) is expected


def test_running_scripts_is_allowed_but_editing_them_is_not(fake_repo):
    assert decide(fake_repo, bash("python3 scripts/check.py --backend")) is None
    assert decide(fake_repo, bash("python3 scripts/tdd.py status")) is None
    assert decide(fake_repo, bash("sed -i s/a/b/ scripts/check.py")) is not None
    assert decide(fake_repo, bash("echo x > .githooks/pre-push")) is not None
    assert decide(fake_repo, edit(fake_repo, "scripts/check.py")) is not None


def test_paths_outside_repo_are_not_production(fake_repo, tmp_path_factory):
    other = tmp_path_factory.mktemp("elsewhere")
    assert not tdd_common.is_production(other / "backend" / "app" / "x.py", fake_repo)


def test_dotdot_escape_is_resolved(fake_repo):
    assert tdd_common.is_production(fake_repo / "docs" / ".." / "backend" / "app" / "x.py", fake_repo)
    assert not tdd_common.is_production(fake_repo / "backend" / "app" / ".." / ".." / ".." / "x.py", fake_repo)


# ---------- file edit tools ----------
@pytest.mark.parametrize("tool", ["Edit", "Write", "MultiEdit"])
def test_production_edit_denied_without_state(fake_repo, tool):
    reason = decide(fake_repo, edit(fake_repo, "backend/app/x.py", tool))
    assert "scripts/tdd.py red" in reason


@pytest.mark.parametrize("phase", ["idle", "green"])
def test_production_edit_denied_in_idle_and_green(fake_repo, phase):
    set_state(fake_repo, phase)
    assert decide(fake_repo, edit(fake_repo, "frontend/src/App.tsx")) is not None


@pytest.mark.parametrize("phase", ["red", "refactor"])
def test_production_edit_allowed_in_red_and_refactor(fake_repo, phase):
    set_state(fake_repo, phase)
    assert decide(fake_repo, edit(fake_repo, "backend/app/x.py")) is None


def test_stale_red_is_denied_and_says_so(fake_repo):
    set_state(fake_repo, "red", age_minutes=61)
    reason = decide(fake_repo, edit(fake_repo, "backend/app/x.py"))
    assert "stale" in reason and "scripts/tdd.py red" in reason


def test_fresh_red_just_under_limit_is_allowed(fake_repo):
    set_state(fake_repo, "red", age_minutes=59)
    assert decide(fake_repo, edit(fake_repo, "backend/app/x.py")) is None


def test_corrupt_state_counts_as_idle(fake_repo):
    (fake_repo / ".tdd").mkdir()
    (fake_repo / ".tdd" / "state.json").write_text("{nope")
    assert decide(fake_repo, edit(fake_repo, "backend/app/x.py")) is not None


@pytest.mark.parametrize("rel", ["backend/tests/test_x.py", "frontend/src/a.test.ts", "frontend/src/test/setup.ts",
                                 "docs/a.md", "scripts/tests/test_x.py", "CLAUDE.md", ".github/workflows/poc.yml"])
def test_non_production_edits_always_allowed(fake_repo, rel):
    assert decide(fake_repo, edit(fake_repo, rel)) is None


def test_edit_outside_repo_allowed(fake_repo, tmp_path_factory):
    other = tmp_path_factory.mktemp("o")
    assert decide(fake_repo, {"tool_name": "Write", "tool_input": {"file_path": str(other / "backend/app/x.py")}}) is None


def test_notebook_edit_uses_notebook_path(fake_repo):
    event = {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": str(fake_repo / "backend/app/n.ipynb")}}
    assert decide(fake_repo, event) is not None


@pytest.mark.parametrize("phase", ["idle", "red", "green", "refactor"])
def test_tdd_state_writes_always_denied(fake_repo, phase):
    set_state(fake_repo, phase)
    reason = decide(fake_repo, edit(fake_repo, ".tdd/state.json", "Write"))
    assert "scripts/tdd.py" in reason


# ---------- escape hatch ----------
def test_env_off_allows_everything(fake_repo):
    env = {"TDD_GUARD": "off"}
    assert decide(fake_repo, edit(fake_repo, "backend/app/x.py"), env) is None
    assert decide(fake_repo, edit(fake_repo, ".tdd/state.json"), env) is None
    assert decide(fake_repo, bash("rm -rf backend/app"), env) is None


def test_other_env_values_do_not_disable(fake_repo):
    assert decide(fake_repo, edit(fake_repo, "backend/app/x.py"), {"TDD_GUARD": "on"}) is not None


# ---------- bash ----------
ALLOWED = [
    "python3 scripts/tdd.py red backend/tests/test_x.py",
    "python3 scripts/tdd.py green",
    "cd backend && ../.venv/bin/python -m pytest -q tests/test_api.py",
    "cd frontend && npx vitest run src/App.test.tsx",
    "git status", "git diff backend/app/main.py", "git log --oneline -5 -- backend/app",
    "cat backend/app/main.py", "grep -rn foo backend/app", "sed -n '1,20p' backend/app/main.py",
    "ls backend/app/domain", "head -5 frontend/src/App.tsx", "wc -l frontend/src/App.tsx",
    "python3 scripts/check.py", "cat .tdd/state.json",
    "pytest -q 2>&1 | tail -5", "grep foo backend/app/x.py > /dev/null",
    "grep -rn x backend/app 2>&1 | head", "cp backend/app/main.py /tmp/main.py",
    "echo hi > /tmp/out.txt", "rm -rf /tmp/scratch", "git diff --stat > /tmp/d.txt",
    "mv docs/a.md docs/b.md", "tee docs/log.txt", "sed -i 's/a/b/' docs/a.md",
    "cat frontend/src/App.test.tsx", "echo x >> frontend/src/api.test.ts",
    "echo x > backend/tests/test_new.py", "rm frontend/src/test/old.ts",
    "git checkout -b feature/x", "git restore --staged docs/a.md",
]
DENIED = [
    "sed -i 's/a/b/' backend/app/main.py",
    "sed -i.bak 's/a/b/' backend/app/main.py",
    "sed --in-place s/a/b/ frontend/src/App.tsx",
    "perl -pi -e 's/a/b/' backend/app/main.py",
    "echo x > backend/app/new.py",
    "echo x >> frontend/src/App.tsx",
    "cat foo | tee backend/app/x.py",
    "cp /tmp/x.py backend/app/x.py",
    "mv /tmp/x.py backend/app/x.py",
    "mv backend/app/x.py /tmp/x.py",
    "rm backend/app/x.py",
    "rm -rf frontend/src/domain",
    "truncate -s 0 backend/app/x.py",
    "git mv backend/app/a.py backend/app/b.py",
    "git rm backend/app/a.py",
    "git checkout -- backend/app/a.py",
    "git restore backend/app/a.py",
    "patch -p1 backend/app/x.py < fix.diff",
    "python3 -c \"open('backend/app/x.py','w').write('x')\"",
    "python3 -c \"from pathlib import Path; Path('backend/app/x.py').write_text('x')\"",
    "node -e \"require('fs').writeFileSync('frontend/src/App.tsx','x')\"",
    "ls && echo x > backend/app/x.py",
    "echo x > .tdd/state.json",
    "rm -rf .tdd",
    "cp /tmp/s.json .tdd/state.json",
    "python3 -c \"open('.tdd/state.json','w').write('{}')\"",
]


@pytest.mark.parametrize("cmd", ALLOWED)
def test_bash_read_only_and_unrelated_commands_allowed(fake_repo, cmd):
    assert decide(fake_repo, bash(cmd)) is None, cmd


@pytest.mark.parametrize("cmd", DENIED)
def test_bash_production_writes_denied_when_idle(fake_repo, cmd):
    assert decide(fake_repo, bash(cmd)) is not None, cmd


@pytest.mark.parametrize("cmd", [c for c in DENIED if ".tdd" not in c])
@pytest.mark.parametrize("phase", ["red", "refactor"])
def test_bash_production_writes_allowed_in_red_or_refactor(fake_repo, cmd, phase):
    set_state(fake_repo, phase)
    assert decide(fake_repo, bash(cmd)) is None, cmd


@pytest.mark.parametrize("cmd", [c for c in DENIED if ".tdd" in c])
def test_bash_tdd_writes_denied_even_in_red(fake_repo, cmd):
    set_state(fake_repo, "red")
    assert decide(fake_repo, bash(cmd)) is not None, cmd


# ---------- malformed input (through the real entry point) ----------
def run_guard(stdin, env_extra=None, root=None):
    env = {k: v for k, v in os.environ.items() if k != "TDD_GUARD"}
    if root is not None:
        env["TDD_REPO_ROOT"] = str(root)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(tdd_guard.__file__)], input=stdin, capture_output=True, text=True, env=env)


@pytest.mark.parametrize("stdin", ["", "not json", "[]", "{}", '{"tool_name": "Edit"}', '{"tool_name": "Edit", "tool_input": 5}'])
def test_malformed_input_allows_silently_without_traceback(fake_repo, stdin):
    done = run_guard(stdin, root=fake_repo)
    assert done.returncode == 0 and done.stdout == "" and "Traceback" not in done.stderr


def test_malformed_json_naming_a_production_path_fails_closed(fake_repo):
    path = fake_repo / "backend/app/x.py"
    done = run_guard('{"tool_name": "Edit", "tool_input": {"file_path": "%s"' % path, root=fake_repo)
    assert done.returncode == 0 and json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


# ---------- output protocol and latency ----------
def test_deny_output_shape(fake_repo):
    event = edit(fake_repo, "backend/app/x.py")
    done = run_guard(json.dumps(event), root=fake_repo)
    assert done.returncode == 0
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny"
    assert "python3 scripts/tdd.py red" in out["permissionDecisionReason"]


def test_allow_output_is_empty(fake_repo):
    done = run_guard(json.dumps(edit(fake_repo, "docs/a.md")), root=fake_repo)
    assert done.returncode == 0 and done.stdout == ""


def test_escape_hatch_through_entry_point(fake_repo):
    done = run_guard(json.dumps(edit(fake_repo, "backend/app/x.py")), {"TDD_GUARD": "off"}, root=fake_repo)
    assert done.returncode == 0 and done.stdout == ""


def test_guard_is_fast(fake_repo):
    payload = json.dumps(edit(fake_repo, "backend/app/x.py"))
    run_guard(payload, root=fake_repo)  # warm file cache
    started = time.perf_counter()
    run_guard(payload, root=fake_repo)
    assert time.perf_counter() - started < 0.5  # ~200 ms budget plus interpreter start on a busy laptop


# ---------- protecting the push path ----------
@pytest.fixture
def hooked_repo(fake_repo):
    subprocess.run(["git", "init", "-q"], cwd=fake_repo, check=True)
    subprocess.run(["git", "config", "core.hooksPath", ".githooks"], cwd=fake_repo, check=True)
    return fake_repo


def test_plain_push_allowed_when_hooks_installed(hooked_repo):
    assert decide(hooked_repo, bash("git push origin feature/x")) is None
    assert decide(hooked_repo, bash("git status && git push -u origin HEAD")) is None


@pytest.mark.parametrize("cmd", [
    "git push --no-verify origin x",
    "git push origin x --no-verify",
    "git -c core.hooksPath=/dev/null push origin x",
    "git -c core.hookspath=/tmp push origin x",
])
def test_push_bypass_flags_denied(hooked_repo, cmd):
    assert decide(hooked_repo, bash(cmd)) is not None


def test_push_denied_when_hooks_not_installed(fake_repo):
    subprocess.run(["git", "init", "-q"], cwd=fake_repo, check=True)
    reason = decide(fake_repo, bash("git push origin x"))
    assert reason and "scripts/setup_dev.py" in reason


def test_push_denied_when_hooks_path_points_elsewhere(fake_repo):
    subprocess.run(["git", "init", "-q"], cwd=fake_repo, check=True)
    subprocess.run(["git", "config", "core.hooksPath", "/dev/null"], cwd=fake_repo, check=True)
    assert decide(fake_repo, bash("git push")) is not None


@pytest.mark.parametrize("cmd", [
    "git config core.hooksPath /dev/null",
    "git config --local core.hooksPath ''",
    "git config --unset core.hooksPath",
    "git -c core.hooksPath= commit -m x",
    "git config core.hooksPath && git config core.hooksPath /tmp",
    "git config --global core.hookspath /tmp/h",
])
def test_changing_hooks_path_to_anything_else_denied(hooked_repo, cmd):
    assert decide(hooked_repo, bash(cmd)) is not None


@pytest.mark.parametrize("cmd", [
    "git config core.hooksPath .githooks",
    "git config core.hooksPath",
    "git config --get core.hooksPath",
    "git config core.hooksPath && ls .githooks",
    "git config core.hooksPath; git status",
    "python3 scripts/setup_dev.py",
])
def test_setting_or_reading_hooks_path_to_githooks_allowed(hooked_repo, cmd):
    assert decide(hooked_repo, bash(cmd)) is None


@pytest.mark.parametrize("cmd", [
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git push",
    "GIT_CONFIG_GLOBAL=/tmp/x git push",
    "export GIT_DIR=/tmp/other.git",
    "env GIT_EXEC_PATH=/tmp git push",
])
def test_git_env_overrides_denied(hooked_repo, cmd):
    assert decide(hooked_repo, bash(cmd)) is not None


def test_harmless_git_env_allowed(hooked_repo):
    assert decide(hooked_repo, bash("GIT_AUTHOR_NAME=x git commit -m y")) is None


def test_non_push_git_commands_do_not_need_hooks(fake_repo):
    assert decide(fake_repo, bash("git status")) is None


def test_push_decision_is_fast(hooked_repo):
    started = time.perf_counter()
    decide(hooked_repo, bash("git push origin x"))
    assert time.perf_counter() - started < 0.2
