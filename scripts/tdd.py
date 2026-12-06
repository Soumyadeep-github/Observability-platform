#!/usr/bin/env python3
"""TDD state machine. Usage: python3 scripts/tdd.py red <targets...> | green | refactor | status

red       run targets; record phase 'red' only if they fail behaviourally (assertion/expected-error),
          never for passes, import/syntax errors or collection errors.
green     from red/refactor: targets must pass, then the fast full suites; sets phase 'green'.
refactor  from green only: permits production edits until the next green.
Exit codes: 0 success, 1 refused transition, 2 usage error.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import tdd_common as common

NOT_BEHAVIOURAL = re.compile(r"^\s*(ImportError|ModuleNotFoundError|SyntaxError|IndentationError)|Cannot find (module|package)|Failed to (resolve import|load url)|SyntaxError|Transform failed", re.I)
FRONTEND_TARGET = re.compile(r"\.test\.tsx?(::.*)?$")


def no_bytecode_env():
    """Stale .pyc files (same mtime and size) could mask a just-edited test; don't write them."""
    return {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def backend_python(root):
    venv = root / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def frontend_env(root):
    env = dict(os.environ)
    for base in (root, Path(__file__).resolve().parents[1]):
        node = base / ".tools" / "node" / "bin"
        if node.is_dir():
            env["PATH"] = f"{node}{os.pathsep}{env.get('PATH', '')}"
            break
    return env


def split_targets(targets):
    front, back = [], []
    for target in targets:
        (front if FRONTEND_TARGET.search(target) and "backend" not in target.split("/")[0] else back).append(target)
    return back, front


def strip_prefix(target, prefix):
    return target[len(prefix):] if target.startswith(prefix) else target


# ---------- runners: each returns (outcome, detail) with outcome in passed|behavioural|broken ----------
def run_pytest(root, targets):
    backend = root / "backend"
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        cmd = [backend_python(root), "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
        cmd += [strip_prefix(t, "backend/") for t in targets]
        done = subprocess.run(cmd, cwd=backend, capture_output=True, text=True, env=no_bytecode_env())
        tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
        if done.returncode == 5:
            return "broken", "no tests were selected by the backend targets"
        if not report.exists():
            return "broken", "pytest produced no report (usage or collection failure):\n" + tail
        try:
            suite = ET.parse(report).getroot()
        except ET.ParseError:
            return "broken", "pytest report unreadable:\n" + tail
        cases = list(suite.iter("testcase"))
        errors = [e for c in cases for e in c.findall("error")]
        failures = [f for c in cases for f in c.findall("failure")]
        if errors:
            return "broken", "collection or setup errors (not a behavioural failure):\n" + tail
        if not cases:
            return "broken", "no tests ran:\n" + tail
        if not failures:
            return "passed", tail
        behavioural = [f for f in failures if not NOT_BEHAVIOURAL.search(f.get("message", ""))]
        if not behavioural:
            return "broken", "all failures are import/syntax errors, not behaviour:\n" + tail
        return "behavioural", tail


def run_vitest(root, targets=()):
    frontend = root / "frontend"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "vitest.json"
        local = frontend / "node_modules" / ".bin" / "vitest"
        base = [str(local)] if local.exists() else ["npx", "vitest"]
        cmd = base + ["run", "--reporter=json", f"--outputFile={out}"] + [strip_prefix(t, "frontend/") for t in targets]
        done = subprocess.run(cmd, cwd=frontend, capture_output=True, text=True, env=frontend_env(root))
        tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
        if not out.exists():
            return "broken", "vitest produced no report:\n" + tail
        try:
            data = json.loads(out.read_text())
        except ValueError:
            return "broken", "vitest report unreadable:\n" + tail
        suites = data.get("testResults", [])
        if not suites:
            return "broken", "vitest ran no test files:\n" + tail
        unloaded = [s for s in suites if s.get("status") == "failed" and not s.get("assertionResults")]
        failed = [a for s in suites for a in s.get("assertionResults", []) if a.get("status") == "failed"]
        if unloaded:
            return "broken", "a vitest suite failed to load (not a behavioural failure):\n" + tail
        if not failed:
            return "passed", tail
        behavioural = [a for a in failed if not NOT_BEHAVIOURAL.search(" ".join(a.get("failureMessages", [])))]
        if not behavioural:
            return "broken", "all failures are load/syntax errors, not behaviour:\n" + tail
        return "behavioural", tail


def run_targets(root, targets):
    """Combine backend and frontend results. Any broken -> broken; any behavioural -> behavioural."""
    back, front = split_targets(targets)
    results = []
    if back:
        results.append(run_pytest(root, back))
    if front:
        results.append(run_vitest(root, front))
    for kind in ("broken", "behavioural"):
        for outcome, detail in results:
            if outcome == kind:
                return outcome, detail
    return "passed", "\n".join(d for _, d in results)


def run_full_suites(root):
    """Fast full suites; returns (ok, detail). A suite is skipped when its directory has nothing to run."""
    if (root / "backend" / "tests").is_dir():
        cmd = [backend_python(root), "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        done = subprocess.run(cmd, cwd=root / "backend", capture_output=True, text=True, env=no_bytecode_env())
        if done.returncode not in (0, 5):
            return False, "full backend suite failed:\n" + "\n".join((done.stdout + done.stderr).strip().splitlines()[-20:])
    if (root / "frontend" / "package.json").exists() and (root / "frontend" / "src").is_dir():
        outcome, detail = run_vitest(root)
        if outcome != "passed":
            return False, "full frontend suite failed:\n" + detail
    return True, ""


# ---------- commands ----------
def cmd_red(root, targets):
    if not targets:
        return usage("red needs at least one target")
    outcome, detail = run_targets(root, targets)
    if outcome == "behavioural":
        common.write_state(root, "red", targets)
        print("red recorded: the failing test fails by behaviour. Production edits are now allowed.")
        return 0
    if outcome == "passed":
        print("red refused: the targets pass. Write a test that fails for the behaviour you are about to add.\n" + detail)
    else:
        print("red refused: " + detail)
    return 1


def cmd_green(root):
    state = common.read_state(root)
    if state["phase"] not in ("red", "refactor"):
        print(f"green refused: phase is {state['phase']}; it needs red or refactor first.")
        return 1
    outcome, detail = run_targets(root, state["targets"]) if state["targets"] else ("passed", "")
    if outcome != "passed":
        print(f"green refused: recorded targets still do not pass (phase stays {state['phase']}).\n{detail}")
        return 1
    ok, detail = run_full_suites(root)
    if not ok:
        print(f"green refused (phase stays {state['phase']}): {detail}")
        return 1
    common.write_state(root, "green", state["targets"])
    print("green recorded: targets and full suites pass. Production is locked until the next red (or refactor).")
    return 0


def cmd_refactor(root):
    state = common.read_state(root)
    if state["phase"] != "green":
        print(f"refactor refused: phase is {state['phase']}; refactor is only allowed from green.")
        return 1
    common.write_state(root, "refactor", state["targets"])
    print("refactor started: production edits allowed. Run `python3 scripts/tdd.py green` to close it.")
    return 0


def cmd_status(root):
    state = common.read_state(root)
    age = common.age_seconds(state)
    when = "never" if age is None else f"{int(age // 60)} min {int(age % 60)} s ago"
    print(f"phase: {state['phase']}\ntargets: {', '.join(state['targets']) or '-'}\nrecorded: {when}")
    return 0


def usage(message):
    print(f"usage error: {message}\nusage: python3 scripts/tdd.py red <targets...> | green | refactor | status", file=sys.stderr)
    return 2


def main(argv):
    if not argv:
        return usage("missing command")
    root = common.repo_root()
    command, rest = argv[0], argv[1:]
    if command == "red":
        return cmd_red(root, rest)
    if command in ("green", "refactor", "status") and not rest:
        return {"green": cmd_green, "refactor": cmd_refactor, "status": cmd_status}[command](root)
    return usage(f"unknown command or arguments: {' '.join(argv)}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
