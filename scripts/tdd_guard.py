#!/usr/bin/env python3
"""Claude Code PreToolUse hook: refuse production edits unless a behavioural red is recorded.

State is owned by scripts/tdd.py. Human-only escape hatch: set TDD_GUARD=off in your own
settings.local.json env (never in committed settings). Stdlib only, no test execution.
"""
import json
import os
import re
import shlex
import subprocess
import sys

import tdd_common as common

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
RED_HINT = "write a failing test, then run python3 scripts/tdd.py red <test>"
REMOVE_VERBS = {"rm", "mv", "truncate", "patch", "tee", "unlink", "shred"}
GIT_WRITES = {"mv", "rm", "restore", "apply", "clean"}
WRITE_CODE = re.compile(r"open\([^)]*,\s*['\"][wax]|write_text|write_bytes|writeFile|appendFile|createWriteStream|\.write\(|shutil\.|os\.(remove|unlink|rename|replace)|rmSync|unlinkSync|copyFile|renameSync")
SEGMENT_SPLIT = re.compile(r";|&&|\|\||\||\n")
REDIRECT = re.compile(r"(?<![<>&\w-])(?:\d?)>>?\s*(?!&)([^\s;|&<>]+)")
TDD_DIR = re.compile(r"(^|/)\.tdd(/|$)")


def deny_reason(root, rel_tdd=False):
    state = common.read_state(root)
    age = common.age_seconds(state)
    if rel_tdd:
        return "TDD guard: .tdd/ is owned by scripts/tdd.py; use python3 scripts/tdd.py red|green|refactor instead of editing state."
    if state["phase"] in ("red", "refactor"):
        if age is None or age > common.MAX_AGE_SECONDS:
            return f"TDD guard: the recorded {state['phase']} state is stale (over 60 minutes old); re-run python3 scripts/tdd.py red <test> to confirm a failing test."
        return None
    return f"TDD guard: production code is locked ({state['phase']} phase); {RED_HINT}. After the fix, run python3 scripts/tdd.py green."


def edit_decision(path, root):
    if common.is_tdd_state(path, root):
        return deny_reason(root, rel_tdd=True)
    if common.is_production(path, root):
        return deny_reason(root)
    return None


def token_kind(token, root):
    token = token.strip("'\"")
    if not token or token.startswith("-"):
        return None
    if TDD_DIR.search(token):
        if os.path.isabs(token):
            return "tdd" if common.is_tdd_state(token, root) else None
        return "tdd"
    if os.path.isabs(token):
        return "prod" if common.is_production(token, root) else None
    norm = os.path.normpath(token)
    if re.match(r"^(\.githooks|scripts)/", norm) and not os.path.basename(norm).startswith("test_") and "/tests/" not in norm:
        return "prod"
        return "prod" if common.is_production(os.path.abspath(norm) if not os.path.isabs(norm) and False else norm, root) or norm.startswith((".githooks/", "scripts/")) and not os.path.basename(norm).startswith("test_") else None
    if norm.startswith("backend/app/") or norm == "backend/app" or "/backend/app/" in norm:
        return "prod"
    if (norm.startswith("frontend/src/") or "/frontend/src/" in norm) and not common.TEST_FILE.search(norm) and "frontend/src/test/" not in norm:
        return "prod"
    return None


def segment_tokens(segment):
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def segment_kinds(segment, root):
    """Return the set of 'prod'/'tdd' kinds this segment writes to (best effort)."""
    kinds = set()
    for match in REDIRECT.finditer(segment):
        kind = token_kind(match.group(1), root)
        if kind:
            kinds.add(kind)
    tokens = segment_tokens(segment)
    while tokens and (re.match(r"^\w+=", tokens[0]) or tokens[0] in ("sudo", "command", "xargs", "time", "env")):
        tokens = tokens[1:]
    if not tokens:
        return kinds
    verb = os.path.basename(tokens[0])
    args = tokens[1:]
    touched = {k for k in (token_kind(a, root) for a in args) if k}
    if not touched:
        return kinds
    writes = False
    if verb == "sed":
        writes = any(re.match(r"^-[a-zA-Z]*i|^--in-place", a) for a in args)
    elif verb == "perl":
        writes = any(re.match(r"^-[a-zA-Z]*i", a) for a in args)
    elif verb == "cp":
        positional = [a for a in args if not a.startswith("-")]
        last = token_kind(positional[-1], root) if positional else None
        if last:
            kinds.add(last)
        return kinds
    elif verb in REMOVE_VERBS:
        writes = True
    elif verb == "git":
        sub = next((a for a in args if not a.startswith("-")), "")
        writes = sub in GIT_WRITES or (sub == "checkout" and "--" in args)
    elif re.match(r"^(python[\d.]*|node|ruby)$", verb):
        writes = bool(WRITE_CODE.search(segment)) and any(a in ("-c", "-e", "--eval") for a in args)
    if writes:
        kinds |= touched
    return kinds


ONE_LINER = re.compile(r"\b(python[\d.]*|node|ruby)\s+(?:-\w+\s+)*(-c|-e|--eval)\b")
CODE_REFS = (("tdd", re.compile(r"(^|[^\w])\.tdd(/|\b)")),
             ("prod", re.compile(r"backend/app\b|(?<![\w.-])scripts/(?!test_)|\.githooks/|frontend/src/(?!test/)(?![^\s'\"]*\.test\.tsx?)")))


def one_liner_kinds(command):
    """Code passed via python -c / node -e hides paths inside string arguments; scan its text."""
    if not (ONE_LINER.search(command) and WRITE_CODE.search(command)):
        return set()
    return {kind for kind, pattern in CODE_REFS if pattern.search(command)}


GIT_PUSH = re.compile(r"\bgit\b[^;&|\n]*\bpush\b")
HOOKS_PATH = re.compile(r"core\.hookspath(\s+|=)?([^\s&|;]*)", re.I)
GIT_ENV = re.compile(r"\bGIT_(CONFIG\w*|DIR|WORK_TREE|EXEC_PATH|TEMPLATE_DIR|COMMON_DIR)=")
HOOKS_HINT = "run python3 scripts/setup_dev.py"


def configured_hooks_path(root):
    try:
        done = subprocess.run(["git", "config", "core.hooksPath"], cwd=str(root), capture_output=True, text=True, timeout=2)
        return done.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def push_path_decision(command, root):
    """Pushes must go through the pre-push hook: no bypass flags, no hook-path or git-env tampering."""
    if GIT_ENV.search(command):
        return "TDD guard: setting GIT_CONFIG*/GIT_DIR/GIT_WORK_TREE/GIT_EXEC_PATH can bypass the pre-push hook; not allowed."
    if "--unset" in command and HOOKS_PATH.search(command):
        return f"TDD guard: core.hooksPath must stay .githooks; {HOOKS_HINT}."
    for match in HOOKS_PATH.finditer(command):
        separator, value = match.group(1) or "", match.group(2).strip("'\"")
        plain_read = separator != "=" and not match.group(2) and re.search(r"git\s+config\s+(?:--[\w-]+\s+)*$", command[:match.start()])
        if value != ".githooks" and not plain_read:
            return f"TDD guard: core.hooksPath must stay .githooks; {HOOKS_HINT}."
    if GIT_PUSH.search(command):
        if "--no-verify" in command:
            return "TDD guard: git push --no-verify is not allowed; the pre-push TDD gate must run."
        if configured_hooks_path(root) != ".githooks":
            return f"TDD guard: git hooks are not installed (core.hooksPath is not .githooks); {HOOKS_HINT} before pushing."
    return None


def bash_decision(command, root):
    denied = push_path_decision(command, root)
    if denied:
        return denied
    kinds = one_liner_kinds(command)
    for segment in SEGMENT_SPLIT.split(command):
        kinds |= segment_kinds(segment, root)
    if "tdd" in kinds:
        return deny_reason(root, rel_tdd=True)
    if "prod" in kinds:
        return deny_reason(root)
    return None


def raw_path_guess(raw):
    match = re.search(r'"(?:file_path|notebook_path)"\s*:\s*"((?:[^"\\]|\\.)*)', raw)
    return match.group(1) if match else None


def evaluate(event, root, env=None, raw=None):
    """Return a deny reason, or None to allow."""
    env = os.environ if env is None else env
    if env.get("TDD_GUARD") == "off":
        return None
    if not isinstance(event, dict):
        guess = raw_path_guess(raw or "")
        return edit_decision(guess, root) if guess else None
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    tool = event.get("tool_name")
    if tool in EDIT_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        return edit_decision(path, root) if isinstance(path, str) and path else None
    if tool == "Bash":
        command = tool_input.get("command")
        return bash_decision(command, root) if isinstance(command, str) else None
    return None


def main():
    raw = sys.stdin.read()
    try:
        event = json.loads(raw)
    except ValueError:
        event = None
    try:
        reason = evaluate(event, common.repo_root(), raw=raw)
    except Exception:  # never crash a hook with a traceback
        reason = None
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
