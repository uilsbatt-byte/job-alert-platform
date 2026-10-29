#!/usr/bin/env bash
# Add one new matching listing to the mock feed. The scraper picks it up on its
# next run (or run scripts/scrape-now.sh), and an alert follows.
set -euo pipefail
curl -s -X POST http://localhost:8001/inject -H 'Content-Type: application/json' -d '{}'
echo
