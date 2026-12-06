#!/usr/bin/env python3
"""Local push gate, run by .githooks/pre-push. Reads git's pre-push stdin lines:
`<local ref> <local sha> <remote ref> <remote sha>`. Runs tdd_ci, tdd_proof per pushed range, then check.py once.
Blocks (exit 1) on any failure or when the .tdd phase is red. Deletions are allowed.
"""
import subprocess
import sys
from pathlib import Path

import tdd_common as common

ZERO = "0" * 40
SCRIPTS = Path(__file__).resolve().parent


def git(repo, *args):
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def merge_base_for(repo, remote_sha, local_sha):
    """Remote sha when we have it; else merge-base with origin/master; else everything is new (all zeros)."""
    if not set(remote_sha) <= {"0"} and subprocess.run(["git", "cat-file", "-e", remote_sha + "^{commit}"], cwd=repo, capture_output=True).returncode == 0:
        return remote_sha
    return git(repo, "merge-base", "origin/master", local_sha) or ZERO


def subprocess_runner(label, cmd, cwd):
    return subprocess.run(cmd, cwd=cwd).returncode


def run(lines, repo, runner=subprocess_runner):
    repo = Path(repo)
    pushes = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or set(parts[1]) <= {"0"}:
            continue  # blank, malformed or deletion
        pushes.append((parts[1], parts[3]))
    if not pushes:
        return 0
    phase = common.read_state(repo)["phase"]
    if phase == "red":
        print("pre-push blocked: the TDD phase is red (work in progress). Finish with `python3 scripts/tdd.py green` first.")
        return 1
    failed = []
    for local_sha, remote_sha in pushes:
        base = merge_base_for(repo, remote_sha, local_sha)
        for label, script in (("tdd_ci", "tdd_ci.py"), ("tdd_proof", "tdd_proof.py")):
            cmd = [sys.executable, str(SCRIPTS / script), "--base", base, "--head", local_sha, "--repo", str(repo)]
            if runner(label, cmd, repo) != 0:
                failed.append(label)
    if not failed:
        if runner("check", [sys.executable, str(SCRIPTS / "check.py")], repo) != 0:
            failed.append("check")
    if failed:
        print("pre-push blocked: failed gate(s): " + ", ".join(dict.fromkeys(failed)))
        return 1
    print("pre-push: tdd_ci, tdd_proof and check passed.")
    return 0


def main():
    root = common.repo_root()
    return run([line for line in sys.stdin.read().splitlines()], root)


if __name__ == "__main__":
    sys.exit(main())
