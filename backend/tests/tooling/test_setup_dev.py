"""scripts/setup_dev.py installs the pre-push hook path; scripts/check.py refuses to run without it."""
import importlib
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import check


class setup_dev:  # resolved lazily so each test fails on behaviour, not on import
    @staticmethod
    def setup(root):
        return importlib.import_module("setup_dev").setup(root)


SETUP = Path(__file__).resolve().parents[3] / "scripts" / "setup_dev.py"


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "master")
    (tmp_path / ".githooks").mkdir()
    (tmp_path / ".githooks" / "pre-push").write_text("#!/bin/sh\n")
    return tmp_path


def test_setup_sets_hooks_path_and_makes_hook_executable(repo):
    assert setup_dev.setup(repo) == 0
    assert git(repo, "config", "core.hooksPath") == ".githooks"
    assert os.access(repo / ".githooks" / "pre-push", os.X_OK)


def test_setup_is_idempotent(repo):
    setup_dev.setup(repo)
    mode = (repo / ".githooks" / "pre-push").stat().st_mode
    assert setup_dev.setup(repo) == 0
    assert (repo / ".githooks" / "pre-push").stat().st_mode == mode
    assert git(repo, "config", "--get-all", "core.hooksPath") == ".githooks"


def test_setup_script_runs_as_a_command(repo):
    done = subprocess.run([sys.executable, str(SETUP), "--repo", str(repo)], capture_output=True, text=True)
    assert done.returncode == 0 and git(repo, "config", "core.hooksPath") == ".githooks"


def test_setup_fails_outside_a_git_repo(tmp_path):
    assert setup_dev.setup(tmp_path) == 1


def test_check_reports_missing_hooks_path(repo):
    message = check.hooks_problem(repo, env={})
    assert message and "scripts/setup_dev.py" in message


def test_check_reports_wrong_hooks_path(repo):
    git(repo, "config", "core.hooksPath", "elsewhere")
    assert check.hooks_problem(repo, env={})


def test_check_accepts_configured_hooks_path(repo):
    setup_dev.setup(repo)
    assert check.hooks_problem(repo, env={}) is None


def test_check_skips_the_hooks_requirement_in_ci(repo):
    assert check.hooks_problem(repo, env={"CI": "true"}) is None
