#!/usr/bin/env python3
"""CI safety net: a diff that changes production files must also change test files.

Usage: python3 scripts/tdd_ci.py --base <git-ref> [--head <git-ref>] [--repo <path>]
Exit: 0 ok or skipped, 1 production changed without tests, 2 usage/git error.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import tdd_common as common


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)
    if set(args.base) <= {"0"}:
        print("tdd_ci: base is all zeros (new branch); skipping.")
        return 0
    done = subprocess.run(["git", "diff", "--name-only", f"{args.base}...{args.head}"], cwd=args.repo, capture_output=True, text=True)
    if done.returncode != 0:
        print(f"tdd_ci: cannot diff against {args.base}: {done.stderr.strip()}", file=sys.stderr)
        return 2
    changed = [line for line in done.stdout.splitlines() if line]
    root = Path(args.repo)
    production = [f for f in changed if common.is_production(root / f, root)]
    tests = [f for f in changed if common.is_test_file(f)]
    if production and not tests:
        print("tdd_ci: production files changed without any test change:\n  " + "\n  ".join(production))
        return 1
    print(f"tdd_ci: ok ({len(production)} production, {len(tests)} test files changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
