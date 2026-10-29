"""Matcher service.

Receives listings from the scraper, ignores ones it has already seen,
applies the filters stored in PostgreSQL, saves matches, and asks the
notifier to send an alert for each new match.
"""
import logging
import os

import requests
from fastapi import FastAPI, HTTPException
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel

from app import db
from app.filters import matches

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("matcher")

NOTIFIER_URL = os.getenv("NOTIFIER_URL", "http://notifier:8000")

app = FastAPI(title="Matcher")
Instrumentator().instrument(app).expose(app)

NEW_LISTINGS = Counter("matcher_new_listings_total", "Listings seen for the first time")
MATCHES = Counter("matcher_matches_total", "New listings that passed the filters")
NOTIFY_FAILURES = Counter("matcher_notify_failures_total", "Failed calls to the notifier")


class Listing(BaseModel):
    id: str
    source: str = "unknown"
    title: str
    company: str = ""
    location: str = ""
    hourly_wage: int | None = None
    url: str = ""
    description: str = ""


@app.get("/health")
def health():
    """Liveness: the process is running."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness: the database is reachable."""
    try:
        db.ping()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"status": "ready"}


@app.post("/ingest")
def ingest(listings: list[Listing]):
    with db.cursor() as cur:
        cur.execute("SELECT config FROM filters WHERE id = 1")
        cfg = cur.fetchone()["config"]

    new = matched = notified = 0
    for item in listings:
        job = item.model_dump()
        with db.cursor() as cur:
            cur.execute(
                """INSERT INTO listings (id, source, title, company, location,
                                         hourly_wage, url, description)
                   VALUES (%(id)s, %(source)s, %(title)s, %(company)s, %(location)s,
                           %(hourly_wage)s, %(url)s, %(description)s)
                   ON CONFLICT (id) DO NOTHING
                   RETURNING id""",
                job,
            )
            is_new = cur.fetchone() is not None
        if not is_new:
            continue
        new += 1
        NEW_LISTINGS.inc()

        if not matches(job, cfg):
            continue
        matched += 1
        MATCHES.inc()
        with db.cursor() as cur:
            cur.execute("INSERT INTO matches (listing_id) VALUES (%s)", (job["id"],))

        try:
            resp = requests.post(f"{NOTIFIER_URL}/notify", json=job, timeout=10)
            resp.raise_for_status()
        except requests.RequestException as exc:
            NOTIFY_FAILURES.inc()
            log.error("notifier call failed for %s: %s", job["id"], exc)
            continue
        with db.cursor() as cur:
            cur.execute("UPDATE matches SET notified = TRUE WHERE listing_id = %s", (job["id"],))
        notified += 1

    log.info("ingest: received=%s new=%s matched=%s notified=%s", len(listings), new, matched, notified)
    return {"received": len(listings), "new": new, "matched": matched, "notified": notified}
