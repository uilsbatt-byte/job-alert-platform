"""Scraper.

Fetches listings from a feed and posts them to the matcher.
SCRAPE_INTERVAL_SECONDS > 0 : loop forever (Docker Compose).
SCRAPE_INTERVAL_SECONDS = 0 : run once and exit (Kubernetes CronJob).
"""
import logging
import os
import sys
import time

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("scraper")

FEED_URL = os.getenv("FEED_URL", "http://mock-feed:8000")
MATCHER_URL = os.getenv("MATCHER_URL", "http://matcher:8000")
INTERVAL = int(os.getenv("SCRAPE_INTERVAL_SECONDS", "0"))


def run_once() -> None:
    feed = requests.get(f"{FEED_URL}/listings", timeout=10)
    feed.raise_for_status()
    listings = feed.json()
    result = requests.post(f"{MATCHER_URL}/ingest", json=listings, timeout=60)
    result.raise_for_status()
    log.info("fetched %s listings -> %s", len(listings), result.json())


def main() -> int:
    if INTERVAL <= 0:
        try:
            run_once()
            return 0
        except Exception as exc:
            log.error("run failed: %s", exc)
            return 1
    while True:
        try:
            run_once()
        except Exception as exc:
            log.error("run failed, will retry: %s", exc)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
