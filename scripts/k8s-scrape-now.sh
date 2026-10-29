#!/usr/bin/env bash
# Trigger the scraper CronJob immediately instead of waiting for the next minute.
set -euo pipefail
NS=jobalert
JOB="scrape-now-$(date +%s)"
kubectl -n "$NS" create job --from=cronjob/scraper "$JOB" >/dev/null
echo "started job $JOB"
kubectl -n "$NS" wait --for=condition=complete "job/$JOB" --timeout=90s >/dev/null
kubectl -n "$NS" logs "job/$JOB"
