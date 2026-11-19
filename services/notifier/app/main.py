"""Notifier service.

Stateless: turns a matched listing into a Telegram message. If no bot token
is configured it runs in dry-run mode and only logs the message, so the
whole system can be tested without a Telegram account.
"""
import logging
import os

import requests
from fastapi import FastAPI, HTTPException
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("notifier")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

app = FastAPI(title="Notifier")
Instrumentator().instrument(app).expose(app)

SENT = Counter("notifier_messages_sent_total", "Messages sent to Telegram")
DRY_RUN = Counter("notifier_dry_run_total", "Messages logged instead of sent")
FAILED = Counter("notifier_failures_total", "Telegram send failures")


class Listing(BaseModel):
    id: str
    title: str
    company: str = ""
    location: str = ""
    hourly_wage: int | None = None
    url: str = ""
    description: str = ""
    reasons: list[str] = []


def format_message(job: Listing) -> str:
    wage = f"{job.hourly_wage:,} KRW/hour" if job.hourly_wage else "wage not listed"
    lines = [f"New job: {job.title}", f"{job.company} | {job.location} | {wage}"]
    if job.reasons:
        lines.append("Why it matched: " + ", ".join(job.reasons))
    lines.append(job.url)
    return "\n".join(lines)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    return {"status": "ready", "mode": "telegram" if BOT_TOKEN and CHAT_ID else "dry-run"}


@app.post("/notify")
def notify(job: Listing):
    text = format_message(job)
    if not (BOT_TOKEN and CHAT_ID):
        DRY_RUN.inc()
        log.info("DRY RUN, would send:\n%s", text)
        return {"status": "dry-run"}
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": text},
            timeout=10,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        FAILED.inc()
        # Do not log the exception object: its URL contains the bot token.
        log.error("telegram send failed for %s (%s)", job.id, type(exc).__name__)
        raise HTTPException(status_code=502, detail="telegram send failed")
    SENT.inc()
    return {"status": "sent"}
