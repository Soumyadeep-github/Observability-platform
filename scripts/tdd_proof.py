#!/usr/bin/env python3
"""CI-grade TDD proof: tests changed in base...head must fail behaviourally against the base version of the code.

Usage: python3 scripts/tdd_proof.py --base <ref> [--head <ref>] [--repo <path>]
Exit: 0 proven or skipped, 1 not proven, 2 usage/git error.
A commit that touches guarded code may carry the trailer `TDD: refactor`; if every such commit does, the proof is skipped.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import tdd
import tdd_common as common

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbf2156"
BACKEND_TEST = re.compile(r"^backend/tests/(.*/)?test_[^/]*\.py$")
FRONTEND_TEST = re.compile(r"^frontend/src/.*\.test\.tsx?$")
REFACTOR_TRAILER = re.compile(r"^TDD:\s*refactor\s*$", re.I | re.M)


class GitError(Exception):
    pass


def git(repo, *args):
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def is_test(rel):
    return bool(BACKEND_TEST.match(rel) or FRONTEND_TEST.match(rel))


def resolve_base(repo, base, head):
    if set(base) <= {"0"}:
        return EMPTY_TREE
    git(repo, "rev-parse", "--verify", "--quiet", base + "^{commit}")
    try:
        return git(repo, "merge-base", base, head).strip()
    except GitError:
        return base


def changed(repo, base, head):
    """{path: status letter} for files changed between base and head."""
    result = {}
    for line in git(repo, "diff", "--name-status", "--no-renames", base, head).splitlines():
        status, _, path = line.partition("\t")
        result[path] = status[0]
    return result


def guarded_commits_all_refactor(repo, base, head, root):
    revs = git(repo, "rev-list", "--reverse", f"{base}..{head}").split() if base != EMPTY_TREE else git(repo, "rev-list", "--reverse", head).split()
    touching = []
    for sha in revs:
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha).split("\n")
        if any(f and common.is_production(root / f, root) for f in files):
            touching.append(sha)
    return bool(touching) and all(REFACTOR_TRAILER.search(git(repo, "log", "-1", "--format=%B", sha)) for sha in touching)


def restore_base_code(repo, worktree, base, guarded, status):
    for rel in guarded:
        if status[rel] == "A":
            target = worktree / rel
            if target.exists():
                target.unlink()
        else:
            git(worktree, "checkout", base, "--", rel)


def prove(repo, worktree, tests):
    """Return (proven, message). One behavioural failure among the changed test files suffices."""
    if any(FRONTEND_TEST.match(t) for t in tests):
        modules = repo / "frontend" / "node_modules"
        link = worktree / "frontend" / "node_modules"
        if modules.exists() and not link.exists():
            link.symlink_to(modules)
    venv = repo / ".venv"
    if venv.exists() and not (worktree / ".venv").exists():
        (worktree / ".venv").symlink_to(venv)
    notes = []
    for test in tests:
        outcome, detail = tdd.run_targets(worktree, [test])
        if outcome == "behavioural":
            return True, f"{test} fails by behaviour against the base code"
        notes.append(f"{test}: " + ("passes against the base code (it does not exercise the change)" if outcome == "passed" else detail.splitlines()[0]))
    return False, "no changed test fails behaviourally against the base code:\n  " + "\n  ".join(notes)


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    root = repo
    try:
        head = git(repo, "rev-parse", "--verify", args.head + "^{commit}").strip()
        base = resolve_base(repo, args.base, head)
        status = changed(repo, base, head)
        guarded = sorted(f for f in status if common.is_production(root / f, root))
        if not guarded:
            print("tdd_proof: no code change in the range; nothing to prove.")
            return 0
        if guarded_commits_all_refactor(repo, base, head, root):
            print("tdd_proof: every commit touching code carries 'TDD: refactor'; red proof skipped (the normal suite covers refactors).")
            return 0
        tests = sorted(f for f, s in status.items() if s != "D" and is_test(f))
        if not tests:
            print("tdd_proof: code changed without tests:\n  " + "\n  ".join(guarded))
            return 1
        tmp = tempfile.mkdtemp(prefix="tdd-proof-")
        worktree = Path(tmp) / "wt"
        try:
            git(repo, "worktree", "add", "--detach", str(worktree), head)
            restore_base_code(repo, worktree, base, guarded, status)
            proven, message = prove(repo, worktree, tests)
        finally:
            for link in (worktree / "frontend" / "node_modules", worktree / ".venv"):
                if link.is_symlink():
                    link.unlink()
            subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=repo, capture_output=True)
            shutil.rmtree(tmp, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True)
    except GitError as error:
        print(f"tdd_proof: {error}", file=sys.stderr)
        return 2
    print(("tdd_proof: proven. " if proven else "tdd_proof: NOT proven. ") + message)
    return 0 if proven else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
