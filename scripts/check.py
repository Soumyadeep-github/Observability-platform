"""Run every check that gates a merge (see CLAUDE.md). Usage: python3 scripts/check.py [--backend|--frontend]"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COVERAGE = ["--cov=app", "--cov-report=term-missing:skip-covered", "--cov-fail-under=95"]


def hooks_problem(root, env=None):
    """A message when core.hooksPath is not .githooks (skipped in CI), else None."""
    if (os.environ if env is None else env).get("CI"):
        return None
    done = subprocess.run(["git", "config", "core.hooksPath"], cwd=root, capture_output=True, text=True)
    if done.stdout.strip() == ".githooks":
        return None
    return "git hooks are not installed (core.hooksPath is not .githooks). Run: python3 scripts/setup_dev.py"


def run(title, command, cwd, env=None):
    print(f"\n== {title}: {' '.join(command)}", flush=True)
    return subprocess.run(command, cwd=cwd, env=env).returncode == 0


def backend():
    venv = ROOT / ".venv" / "bin" / "python"
    python = str(venv) if venv.exists() else sys.executable
    return run("backend tests + architecture + coverage", [python, "-m", "pytest", "-q", *COVERAGE], ROOT / "backend")


def frontend():
    env = dict(os.environ)
    local_node = ROOT / ".tools" / "node" / "bin"
    if local_node.is_dir():
        env["PATH"] = f"{local_node}{os.pathsep}{env['PATH']}"
    npm = shutil.which("npm", path=env["PATH"])
    if not npm:
        print("npm not found; install Node 22 or unpack it into .tools/node", file=sys.stderr)
        return False
    return run("frontend tests + types + build", [npm, "run", "check", "--silent"], ROOT / "frontend", env)


if __name__ == "__main__":
    problem = hooks_problem(ROOT)
    if problem:
        print(problem, file=sys.stderr)
        sys.exit(1)
    selected = sys.argv[1:] or ["--backend", "--frontend"]
    results = {flag: {"--backend": backend, "--frontend": frontend}[flag]() for flag in selected}
    print("\n== summary: " + ", ".join(f"{k[2:]} {'PASS' if ok else 'FAIL'}" for k, ok in results.items()))
    sys.exit(0 if all(results.values()) else 1)
