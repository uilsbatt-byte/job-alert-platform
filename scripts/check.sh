#!/usr/bin/env bash
# Print a quick summary: stats, current filters, latest matches.
set -euo pipefail
echo "--- stats";   curl -s http://localhost:8000/stats;   echo
echo "--- filters"; curl -s http://localhost:8000/filters; echo
echo "--- matches"; curl -s "http://localhost:8000/matches?limit=5"; echo
