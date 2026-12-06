#!/usr/bin/env python3
"""One-time (idempotent) dev setup: point git at .githooks and make the hooks executable.

Usage: python3 scripts/setup_dev.py [--repo <path>]
"""
import argparse
import subprocess
import sys
from pathlib import Path

HOOKS_DIR = ".githooks"


def setup(root):
    root = Path(root)
    done = subprocess.run(["git", "config", "core.hooksPath", HOOKS_DIR], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        print(f"setup_dev: cannot configure git in {root}: {done.stderr.strip()}", file=sys.stderr)
        return 1
    for hook in (root / HOOKS_DIR).glob("*"):
        if hook.is_file():
            hook.chmod(hook.stat().st_mode | 0o111)
    print(f"setup_dev: core.hooksPath={HOOKS_DIR}; hooks are executable.")
    return 0


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    return setup(parser.parse_args(argv).repo)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
