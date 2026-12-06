"""The CI workflow keeps its three required jobs and runs the TDD gates in a separate `tdd` job."""
import re
from pathlib import Path

WORKFLOW = (Path(__file__).resolve().parents[3] / ".github" / "workflows" / "poc.yml").read_text()


def job(name):
    match = re.search(rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", WORKFLOW, re.M | re.S)
    assert match, f"job {name} missing"
    return match.group(1)


def test_required_jobs_exist():
    for name in ("backend", "frontend", "tdd"):
        job(name)


def test_triggers_are_push_and_pull_request():
    assert re.search(r"^on:\n  push:\n  pull_request:\n", WORKFLOW, re.M)


def test_tdd_job_runs_both_gates_with_full_history():
    body = job("tdd")
    assert "fetch-depth: 0" in body and "tdd_ci.py" in body and "tdd_proof.py" in body
    assert "python-version: '3.12'" in body and "node-version: '22'" in body
    assert "npm ci --legacy-peer-deps" in body and "requirements-dev.txt" in body
    assert "github.event.pull_request.base.sha" in body and "github.event.before" in body
    assert "merge-base origin/master HEAD" in body


def test_backend_job_no_longer_runs_the_tdd_gate():
    assert "tdd_ci.py" not in job("backend")
