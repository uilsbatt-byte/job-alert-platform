"""Pure filter logic: no I/O, so it is easy to unit test.

The default configuration (db/init.sql) is tuned for international students:
listings must mention a foreigner-friendly keyword (English, 외국인, 유학생, D-2 ...),
and listings that demand fluent Korean are skipped.
"""
from typing import Any


def _text(job: dict[str, Any]) -> str:
    return " ".join(
        str(job.get(k) or "") for k in ("title", "company", "description")
    ).lower()


def match_reasons(job: dict[str, Any], cfg: dict[str, Any]) -> list[str] | None:
    """Return the include keywords a listing matched, or None if it is filtered out.

    cfg keys: include_any (list[str]), exclude (list[str]),
    regions (list[str]), min_hourly_wage (int).
    An empty list means "matched, but no include keywords were configured".
    """
    text = _text(job)

    if any(word.lower() in text for word in cfg.get("exclude", [])):
        return None

    include = cfg.get("include_any", [])
    hits = [word for word in include if word.lower() in text]
    if include and not hits:
        return None

    regions = cfg.get("regions", [])
    if regions and not any(r.lower() in str(job.get("location") or "").lower() for r in regions):
        return None

    wage = job.get("hourly_wage")
    if wage is not None and wage < cfg.get("min_hourly_wage", 0):
        return None

    return hits


def matches(job: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """Return True if a listing passes the filter configuration."""
    return match_reasons(job, cfg) is not None
