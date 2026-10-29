"""Pure filter logic: no I/O, so it is easy to unit test."""
from typing import Any


def matches(job: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """Return True if a listing passes the filter configuration.

    cfg keys: include_any (list[str]), exclude (list[str]),
    regions (list[str]), min_hourly_wage (int).
    """
    text = " ".join(
        str(job.get(k) or "") for k in ("title", "company", "description")
    ).lower()

    if any(word.lower() in text for word in cfg.get("exclude", [])):
        return False

    include = cfg.get("include_any", [])
    if include and not any(word.lower() in text for word in include):
        return False

    regions = cfg.get("regions", [])
    if regions and not any(r.lower() in str(job.get("location") or "").lower() for r in regions):
        return False

    wage = job.get("hourly_wage")
    if wage is not None and wage < cfg.get("min_hourly_wage", 0):
        return False

    return True
