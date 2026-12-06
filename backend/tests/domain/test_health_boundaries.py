"""Characterize health() thresholds: window = freshnessMinutes*60s, warning from 80% (freshnessMinutes*48s)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.health import health

NOW = datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc)


def asset(age_seconds=0, minutes=10, statuses=(), available=True, published=True):
    published_at = (NOW - timedelta(seconds=age_seconds)).isoformat() if published else None
    return {"monitorAvailable": available, "publishedAt": published_at, "freshnessMinutes": minutes,
            "checks": [{"status": s} for s in statuses]}


def h(a):
    return health(a, NOW.isoformat())


# window = 600s, warning threshold = 480s
@pytest.mark.parametrize("age,expected", [
    (0, "healthy"), (479, "healthy"), (480, "healthy"),
    (481, "warning"), (599, "warning"), (600, "warning"),
    (601, "critical"), (10_000, "critical"),
])
def test_age_boundaries(age, expected):
    assert h(asset(age)) == expected


def test_unknown_cases():
    assert h(asset(0, available=False)) == "unknown"
    assert h(asset(published=False)) == "unknown"
    assert h(asset(-1)) == "unknown"
    assert h(asset(-1, available=False, statuses=["FAIL"])) == "unknown"


def test_check_status_precedence():
    assert h(asset(0, statuses=["PASS", "FAIL"])) == "critical"
    assert h(asset(0, statuses=["ERROR"])) == "warning"
    assert h(asset(0, statuses=["ERROR", "FAIL"])) == "critical"
    assert h(asset(0, statuses=["PASS", "SKIPPED"])) == "healthy"
    assert h(asset(481, statuses=["PASS"])) == "warning"
    assert h(asset(601, statuses=["PASS"])) == "critical"
