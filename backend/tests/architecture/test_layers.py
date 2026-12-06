"""Hexagonal layer rules (see CLAUDE.md). Static import scan; no third-party tooling."""
import ast
from pathlib import Path

import pytest

APP = Path(__file__).parents[2] / "app"

INFRASTRUCTURE = {"fastapi", "starlette", "pydantic", "sqlite3", "httpx", "duckdb", "uvicorn", "openlineage"}

# layer -> top-level modules (or app.* subpackages) it must not import
RULES = {
    "domain": INFRASTRUCTURE | {"app.application", "app.adapters", "app.main"},
    "application": INFRASTRUCTURE | {"app.adapters", "app.main"},
    "adapters": {"app.main"},
}


def imports(path: Path):
    tree = ast.parse(path.read_text(), filename=str(path))
    package = ".".join(path.relative_to(APP.parent).with_suffix("").parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - node.level + 1]
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module or ""
            yield node.lineno, module


def violations(layer: str):
    found = []
    for path in sorted((APP / layer).rglob("*.py")):
        for line, module in imports(path):
            for banned in RULES[layer]:
                if module == banned or module.startswith(banned + "."):
                    found.append(f"{path.relative_to(APP.parent)}:{line} imports {module}")
    return found


@pytest.mark.parametrize("layer", sorted(RULES))
def test_layer_dependencies(layer):
    assert violations(layer) == []


def test_adapters_do_not_import_each_other():
    found = []
    adapters = APP / "adapters"
    for path in sorted(adapters.rglob("*.py")):
        own = path.relative_to(adapters).parts[0].removesuffix(".py")
        for line, module in imports(path):
            parts = module.split(".")
            if parts[:2] == ["app", "adapters"] and len(parts) > 2 and parts[2] != own:
                found.append(f"{path.relative_to(APP.parent)}:{line} imports {module}")
    assert found == []


def test_scanner_detects_violation(tmp_path, monkeypatch):
    """Guard against a vacuous pass: the scanner must flag a planted violation."""
    fake = tmp_path / "app" / "domain"
    fake.mkdir(parents=True)
    (fake / "bad.py").write_text("import sqlite3\nfrom ..adapters.sqlite import store\n")
    monkeypatch.setattr(__import__(__name__), "APP", tmp_path / "app")
    assert violations("domain") == ["app/domain/bad.py:1 imports sqlite3", "app/domain/bad.py:2 imports app.adapters.sqlite"]


def test_main_is_only_a_composition_root():
    """main.py wires adapters and handlers; it neither does I/O itself nor defines routes."""
    path = APP / "main.py"
    banned = {"sqlite3", "json", "httpx"}
    found = [f"main.py:{line} imports {module}" for line, module in imports(path) if module.split(".")[0] in banned]
    tree = ast.parse(path.read_text())
    route_decorators = {"get", "post", "put", "patch", "delete", "route", "middleware", "exception_handler"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                target = dec.func if isinstance(dec, ast.Call) else dec
                if isinstance(target, ast.Attribute) and target.attr in route_decorators:
                    found.append(f"main.py:{node.lineno} defines route handler {node.name}")
    assert found == []
