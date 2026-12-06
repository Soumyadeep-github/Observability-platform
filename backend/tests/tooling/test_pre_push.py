"""scripts/pre_push.py and .githooks/pre-push: the local push gate."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

import pre_push
import tdd_common

REPO = Path(__file__).resolve().parents[3]
ZERO = "0" * 40


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "master")
    (tmp_path / "a.txt").write_text("1")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def add_commit(repo, name="b.txt"):
    (repo / name).write_text("2")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "more")
    return git(repo, "rev-parse", "HEAD")


class Recorder:
    def __init__(self, failing=()):
        self.calls, self.failing = [], set(failing)

    def __call__(self, label, cmd, cwd):
        self.calls.append((label, cmd))
        return 1 if label in self.failing else 0

    def labels(self):
        return [label for label, _ in self.calls]


def push(repo, lines, recorder):
    return pre_push.run(lines, repo, recorder)


def test_deletion_is_allowed_without_gates(repo):
    rec = Recorder()
    assert push(repo, [f"refs/heads/x {ZERO} refs/heads/x {'a' * 40}"], rec) == 0
    assert rec.calls == []


def test_empty_input_is_allowed(repo):
    assert push(repo, [], Recorder()) == 0


def test_existing_remote_branch_uses_remote_sha_as_base(repo):
    old = git(repo, "rev-parse", "HEAD")
    new = add_commit(repo)
    rec = Recorder()
    assert push(repo, [f"refs/heads/f {new} refs/heads/f {old}"], rec) == 0
    ci = dict(rec.calls)["tdd_ci"]
    proof = dict(rec.calls)["tdd_proof"]
    for cmd in (ci, proof):
        assert cmd[cmd.index("--base") + 1] == old
        assert cmd[cmd.index("--head") + 1] == new
    assert rec.labels() == ["tdd_ci", "tdd_proof", "check"]


def test_new_branch_uses_merge_base_with_origin_master(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "update-ref", "refs/remotes/origin/master", base)
    new = add_commit(repo)
    rec = Recorder()
    push(repo, [f"refs/heads/f {new} refs/heads/f {ZERO}"], rec)
    assert dict(rec.calls)["tdd_ci"][dict(rec.calls)["tdd_ci"].index("--base") + 1] == base


def test_new_branch_without_origin_master_treats_everything_as_new(repo):
    new = add_commit(repo)
    rec = Recorder()
    push(repo, [f"refs/heads/f {new} refs/heads/f {ZERO}"], rec)
    cmd = dict(rec.calls)["tdd_proof"]
    assert cmd[cmd.index("--base") + 1] == ZERO


def test_unknown_remote_sha_falls_back_like_a_new_branch(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "update-ref", "refs/remotes/origin/master", base)
    new = add_commit(repo)
    rec = Recorder()
    push(repo, [f"refs/heads/f {new} refs/heads/f {'b' * 40}"], rec)
    cmd = dict(rec.calls)["tdd_ci"]
    assert cmd[cmd.index("--base") + 1] == base


@pytest.mark.parametrize("failing", ["tdd_ci", "tdd_proof", "check"])
def test_any_failing_gate_blocks_and_is_named(repo, failing, capsys):
    new = add_commit(repo)
    rec = Recorder(failing={failing})
    assert push(repo, [f"refs/heads/f {new} refs/heads/f {ZERO}"], rec) == 1
    assert failing in capsys.readouterr().out


def test_check_runs_once_for_several_refs(repo):
    new = add_commit(repo)
    rec = Recorder()
    push(repo, [f"refs/heads/a {new} refs/heads/a {ZERO}", f"refs/heads/b {new} refs/heads/b {ZERO}"], rec)
    assert rec.labels().count("check") == 1
    assert rec.labels().count("tdd_proof") == 2


def test_check_is_skipped_when_a_cheap_gate_already_failed(repo):
    new = add_commit(repo)
    rec = Recorder(failing={"tdd_ci"})
    push(repo, [f"refs/heads/a {new} refs/heads/a {ZERO}"], rec)
    assert "check" not in rec.labels()


def test_red_phase_blocks_the_push(repo, capsys):
    new = add_commit(repo)
    tdd_common.write_state(repo, "red", ["t"])
    rec = Recorder()
    assert push(repo, [f"refs/heads/f {new} refs/heads/f {ZERO}"], rec) == 1
    assert rec.calls == [] and "red" in capsys.readouterr().out


def test_hook_is_a_small_sh_wrapper_for_pre_push_py():
    hook = REPO / ".githooks" / "pre-push"
    text = hook.read_text()
    assert text.startswith("#!/bin/sh") and "scripts/pre_push.py" in text
    assert len(text.splitlines()) < 15


def test_real_git_push_runs_the_hook_and_blocks_on_red(tmp_path):
    work, remote = tmp_path / "work", tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    work.mkdir()
    git(work, "init", "-q", "-b", "master")
    (work / "scripts").mkdir()
    for name in ("pre_push.py", "tdd_common.py"):
        (work / "scripts" / name).write_text((REPO / "scripts" / name).read_text())
    (work / ".githooks").mkdir()
    hook = work / ".githooks" / "pre-push"
    hook.write_text((REPO / ".githooks" / "pre-push").read_text())
    hook.chmod(0o755)
    git(work, "config", "core.hooksPath", ".githooks")
    git(work, "remote", "add", "origin", str(remote))
    (work / "a.txt").write_text("1")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "base")
    tdd_common.write_state(work, "red", ["t"])
    blocked = subprocess.run(["git", "push", "origin", "master"], cwd=work, capture_output=True, text=True)
    assert blocked.returncode != 0 and "red" in blocked.stdout + blocked.stderr
