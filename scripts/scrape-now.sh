#!/usr/bin/env bash
# Run the scraper once, right now (instead of waiting for the interval).
set -euo pipefail
docker compose run --rm -e SCRAPE_INTERVAL_SECONDS=0 scraper
