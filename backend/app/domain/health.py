"""Health rules. Window = freshnessMinutes; warning starts at 80% of the window."""
from datetime import datetime


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def health(asset, now):
    now = parse_time(now) if isinstance(now, str) else now
    if not asset["monitorAvailable"] or not asset["publishedAt"]:
        return "unknown"
    age = (now - parse_time(asset["publishedAt"])).total_seconds()
    if age < 0:
        return "unknown"
    if age > asset["freshnessMinutes"] * 60 or any(c["status"] == "FAIL" for c in asset["checks"]):
        return "critical"
    if age > asset["freshnessMinutes"] * 48 or any(c["status"] == "ERROR" for c in asset["checks"]):
        return "warning"
    return "healthy"
