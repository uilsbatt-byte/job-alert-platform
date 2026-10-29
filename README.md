# Job Alert Platform (Stage 1: Docker Compose)

Part-time job alerts as microservices. A scraper fetches listings, a matcher
filters them against rules stored in PostgreSQL, and a notifier sends each new
match to Telegram. An API lets you view matches and change the filters.

```
mock-feed --> scraper --> matcher --> notifier --> Telegram
                             |
                         PostgreSQL <-- api <-- you
```

| Service    | Port (host) | Job |
|------------|-------------|-----|
| api        | 8000        | `GET /matches`, `GET /stats`, `GET/PUT /filters` |
| mock-feed  | 8001        | Fake listings. `POST /inject` adds a new matching one |
| matcher    | 8002        | `POST /ingest`: dedupe, filter, store, call notifier |
| notifier   | 8003        | `POST /notify`: Telegram message (or dry-run log) |
| scraper    | none        | Fetches the feed and posts to the matcher every N seconds |
| postgres   | none        | Listings, matches, filters (volume `pgdata`) |

Every service also has `GET /health` (liveness), most have `GET /ready`
(readiness), and the HTTP services expose Prometheus metrics at `GET /metrics`.
These are used by Kubernetes probes and monitoring in later stages.

## Run it

```bash
cp .env.example .env          # edit if you want real Telegram alerts
docker compose up --build
```

With no Telegram values in `.env` the notifier runs in **dry-run mode**: it logs
the message instead of sending it. Watch it with `docker compose logs -f notifier`.

### Check that it works

```bash
./scripts/check.sh             # stats, filters, latest matches
./scripts/inject-listing.sh    # add a new matching listing to the feed
./scripts/scrape-now.sh        # don't wait for the interval
./scripts/check.sh             # one more match, one more alert
```

Change the filters while the system runs (no restart needed):

```bash
curl -X PUT localhost:8000/filters -H 'Content-Type: application/json' \
  -d '{"include_any":["english"],"exclude":[],"regions":["mapo"],"min_hourly_wage":11000}'
```

Reset everything (deletes the database volume): `docker compose down -v`

### Real Telegram alerts

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat` -> `id`.
4. Put both in `.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) and run
   `docker compose up -d --force-recreate notifier`.

`.env` is in `.gitignore`. Never commit the token. If it leaks, revoke it in BotFather.

## Tests

```bash
cd services/matcher
pip install -r requirements.txt pytest
python -m pytest
```

## Design notes (useful for the demo and Q&A)

- **Stateless services** (scraper, matcher, notifier, api) keep no data in
  memory. All state is in PostgreSQL, so any replica can serve any request.
  This is what makes scaling and pod-kill demos work in Kubernetes.
- **Scraper modes:** `SCRAPE_INTERVAL_SECONDS=60` loops forever (Compose).
  `=0` runs once and exits, which is what a Kubernetes CronJob needs.
- **Deduplication** happens in the database (`INSERT ... ON CONFLICT DO NOTHING`),
  so concurrent matcher replicas cannot send the same alert twice.
- **Filters live in the database**, so changing them does not need a redeploy.
- The mock feed is a single in-memory instance; do not scale it.

## Known limitations (candidates for later stages)

- If the notifier is down when a match is found, the match is saved with
  `notified = false` and is **not retried**. A retry job for unsent matches
  would be a good reliability improvement.
- Service-to-service calls are plain HTTP without authentication, which is
  acceptable inside a private network but worth mentioning as a trade-off.

## Next: Stage 2 (Kubernetes)

Each service already has a Dockerfile, a `/health` and `/ready` endpoint, and
configuration through environment variables, so the next step is writing the
manifests: Deployments + Services, a CronJob for the scraper
(`SCRAPE_INTERVAL_SECONDS=0`), a StatefulSet + PersistentVolumeClaim for
PostgreSQL (mount `db/init.sql` via a ConfigMap), and a Secret for the Telegram
token and database password.
