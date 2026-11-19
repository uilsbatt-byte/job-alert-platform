#!/usr/bin/env bash
# Put the running cluster back into a clean demo state (between rehearsals,
# or right before the real demo). Does NOT delete the cluster or the images.
#
#   ./scripts/demo-reset.sh          clean state; the next scrape alerts every
#                                    matching listing in the feed again
#   ./scripts/demo-reset.sh --quiet  clean state, but the feed's current listings
#                                    are marked as already seen, so Telegram stays
#                                    quiet until you inject a new listing
set -euo pipefail
cd "$(dirname "$0")/.."
NS=jobalert
QUIET=false
[ "${1:-}" = "--quiet" ] && QUIET=true

kubectl config use-context kind-jobalert >/dev/null

echo "==> Pausing the scraper"
kubectl -n "$NS" patch cronjob scraper -p '{"spec":{"suspend":true}}' >/dev/null
kubectl -n "$NS" delete job -l app=scraper --ignore-not-found >/dev/null 2>&1 || true
kubectl -n "$NS" delete pod loadgen --ignore-not-found >/dev/null

echo "==> Restoring normal replica counts"
kubectl -n "$NS" scale deploy/notifier deploy/matcher --replicas=2 >/dev/null
kubectl -n "$NS" scale deploy/mock-feed --replicas=1 >/dev/null
kubectl -n "$NS" scale statefulset/postgres --replicas=1 >/dev/null

echo "==> Clearing injected listings (restart mock-feed)"
kubectl -n "$NS" rollout restart deploy/mock-feed >/dev/null
kubectl -n "$NS" rollout status statefulset/postgres --timeout=120s >/dev/null
for d in mock-feed notifier matcher api; do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=120s >/dev/null
done

echo "==> Emptying listings and matches, restoring default filters"
kubectl -n "$NS" exec -i postgres-0 -- psql -q -v ON_ERROR_STOP=1 -U jobs -d jobs >/dev/null <<'SQL'
TRUNCATE matches, listings RESTART IDENTITY;
DELETE FROM filters;
SQL
kubectl -n "$NS" exec -i postgres-0 -- psql -q -v ON_ERROR_STOP=1 -U jobs -d jobs >/dev/null < db/init.sql

if $QUIET; then
  echo "==> Marking the feed's current listings as already seen"
  kubectl -n "$NS" exec -i deploy/matcher -- python - <<'PY'
import os, psycopg2, requests
rows = requests.get(os.environ["FEED_URL"] + "/listings", timeout=10).json()
with psycopg2.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
    for j in rows:
        cur.execute("""INSERT INTO listings (id, source, title, company, location, hourly_wage, url, description)
                       VALUES (%(id)s, %(source)s, %(title)s, %(company)s, %(location)s, %(hourly_wage)s, %(url)s, %(description)s)
                       ON CONFLICT (id) DO NOTHING""", j)
print(f"    {len(rows)} listings marked as seen")
PY
fi

echo "==> Resuming the scraper"
kubectl -n "$NS" patch cronjob scraper -p '{"spec":{"suspend":false}}' >/dev/null

echo
kubectl -n "$NS" get pods
echo
echo "Clean. Next: ./scripts/inject-listing.sh && ./scripts/k8s-scrape-now.sh"
