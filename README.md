# Job Alert Platform

A cloud-native system that collects part-time job listings, filters them
against my criteria and sends every new match to **Telegram**. It runs as
microservices on **Kubernetes** with one-command deployment, autoscaling,
self-healing, persistent storage, and monitoring with alerts.

Course project for Cloud Computing (target level: **Advanced**: Kubernetes +
automation + scaling + monitoring).

---

## Architecture

```mermaid
flowchart LR
    subgraph cluster["Kubernetes cluster (kind: 1 control plane + 2 workers)"]
        subgraph ns["namespace: jobalert"]
            cron["scraper<br/>CronJob, every minute"]
            feed["mock-feed<br/>Deployment x1"]
            matcher["matcher<br/>Deployment x2"]
            notifier["notifier<br/>Deployment x2"]
            api["api<br/>Deployment, HPA 2-6"]
            pg[("PostgreSQL<br/>StatefulSet + 1Gi PVC")]
        end
        subgraph mon["namespace: monitoring"]
            prom["Prometheus"]
            graf["Grafana"]
            am["Alertmanager"]
        end
    end
    user(["Me: browser / curl"])
    tg(["Telegram"])

    cron -- "GET /listings" --> feed
    cron -- "POST /ingest" --> matcher
    matcher -- "dedupe, filters, matches" --> pg
    matcher -- "POST /notify" --> notifier
    notifier -- "Bot API" --> tg
    api --> pg
    user -- "localhost:8000" --> api
    user -- "localhost:8001 (inject)" --> feed
    prom -. "scrape /metrics" .-> api
    prom -.-> matcher
    prom -.-> notifier
    prom -.-> feed
    prom --> am
    graf --> prom
    user -- "localhost:3000" --> graf
```

**The journey of one listing:** the scraper CronJob starts a pod every minute,
downloads the listings from the feed and sends them to the matcher. The matcher
skips listings it has already seen (deduplication in PostgreSQL), checks the
rest against the filters stored in the database, saves each match and asks the
notifier to send it. The notifier calls the Telegram Bot API. If a send fails,
the match stays `notified = false` and is retried on the next run.

| Service | Kind | Replicas | Job |
|---|---|---|---|
| **mock-feed** | Deployment + NodePort | 1 | Fake job board: `GET /listings`, `POST /inject` |
| **scraper** | CronJob | 1 per minute | Fetch the feed, post it to the matcher, exit |
| **matcher** | Deployment + Service | 2 | Dedupe, filter, store matches, call notifier, retry failed alerts |
| **notifier** | Deployment + Service | 2 | Send a Telegram message (dry-run if no token) |
| **api** | Deployment + NodePort + HPA | 2-6 | `GET /matches`, `GET /stats`, `GET/PUT /filters` |
| **PostgreSQL 16** | StatefulSet + PVC | 1 | Listings, matches, filters |

All services are Python/FastAPI. Every HTTP service exposes `/health`
(liveness), `/ready` (readiness) and `/metrics` (Prometheus). All
configuration comes from environment variables (ConfigMap and Secret).

## Cloud concepts used

| Concept | Where |
|---|---|
| Microservices, stateless services | All state is in PostgreSQL; any replica can serve any request |
| Declarative desired state, self-healing | Deployments/ReplicaSets recreate deleted pods |
| Persistent storage | StatefulSet + PersistentVolumeClaim: data survives pod deletion |
| Service discovery and load balancing | Services + cluster DNS (`http://matcher:8000`) |
| Configuration and secrets | ConfigMap (URLs, `init.sql`), Secret (DB password, Telegram token) built from `.env` |
| Health checks | Readiness probes control traffic, liveness probes control restarts |
| Horizontal autoscaling | HPA on CPU for the api (2-6 pods), metrics-server |
| Scheduled workloads | CronJob, `concurrencyPolicy: Forbid`, retries via `backoffLimit` |
| Infrastructure automation | `k8s-up.sh`: cluster, images, secrets, manifests, readiness in one command |
| Observability | Prometheus (pull model), Grafana dashboard, 3 alert rules |
| Security | Non-root containers (UID 1000), no privilege escalation, all capabilities dropped, secrets never in Git |
| Reliability | At-least-once alert delivery (retry), DB connection back-pressure, idempotent ingest |

## Repository layout

```
services/<name>/        Python service + Dockerfile (api, matcher, notifier, scraper, mock-feed)
db/init.sql             Database schema and default filters
k8s/                    Kubernetes manifests (kubectl apply -k k8s)
k8s/kind-config.yaml    3-node local cluster, ports 8000/8001 on localhost
k8s/hpa.yaml            Autoscaler for the api
k8s/monitoring/         Helm values, ServiceMonitor, alert rules, Grafana dashboard
scripts/                Deploy, demo and test scripts (see below)
docker-compose.yml      Stage 1: the same system on Docker Compose
docs/NOTES.md           Design decisions and every problem found + how it was fixed
```

## Requirements

- macOS or Linux, Docker Desktop (or OrbStack) with **4 CPUs and 8 GB RAM**
- `kind`, `kubectl`, `helm` (`brew install kind kubectl helm`)
- Optional: a Telegram bot (see below). Without it, alerts are logged (dry-run).

## Quick start

```bash
cp .env.example .env              # fill in Telegram + Grafana values (never commit .env)
./scripts/k8s-up.sh               # cluster + app, about 1.5 min from scratch
./scripts/monitoring-up.sh        # Prometheus + Grafana + alerts, 3-6 min the first time
./scripts/monitoring-open.sh      # keep running; Grafana :3000, Prometheus :9090
```

`.env` keys: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GRAFANA_ADMIN_PASSWORD`,
optional `POSTGRES_PASSWORD` (default `jobs`). `k8s-up.sh` warns if the
Telegram values are empty.

| URL | What |
|---|---|
| http://localhost:8000/matches | API: latest matches (`/stats`, `/filters`) |
| http://localhost:3000 | Grafana (user `admin`) -> Dashboards -> **Job Alert Platform** |
| http://localhost:9090/targets | Prometheus scrape targets; `/alerts` for alert rules |

## Demo runbook

**1. Deploy from scratch**
```bash
./scripts/k8s-down.sh && time ./scripts/k8s-up.sh
```

**2. A new job reaches Telegram**
```bash
./scripts/inject-listing.sh && ./scripts/k8s-scrape-now.sh
./scripts/check.sh
```

**3. Self-healing: delete the notifier pods**
```bash
kubectl -n jobalert delete pod -l app=notifier --wait=false && kubectl -n jobalert get pods -l app=notifier -w
```

**4. Persistence: delete the database pod, the data survives**
```bash
./scripts/check.sh      # note the number of matches
kubectl -n jobalert delete pod postgres-0 && kubectl -n jobalert wait --for=condition=ready pod/postgres-0 --timeout=120s
./scripts/check.sh      # same number
```

**5. Autoscaling under load**
```bash
kubectl -n jobalert get hpa api -w     # second terminal
./scripts/load.sh                      # 3 min, 30 parallel workers
```
Expected: CPU far above the 50% target, api pods 2 -> 4 -> 6, then back to 2
about a minute after the load stops. The Grafana dashboard shows the same.

**6. Alerting**
```bash
kubectl -n jobalert scale deploy notifier --replicas=0    # ~1 min: JobAlertServiceUnavailable fires
kubectl -n jobalert scale deploy notifier --replicas=2    # alert clears
```

## Measured results

| Test | Result |
|---|---|
| Deploy from scratch (new 3-node cluster + app) | about 1 min 15 s |
| Redeploy on a running cluster | about 40 s |
| Notifier pods deleted -> replacements Ready | about 7 s |
| PostgreSQL pod deleted | all listings and matches kept |
| Load test, 3 min, 30 workers | 30,307 requests, **0 errors**; api 2 -> 6 -> 2 pods |

## Scripts

| Script | What it does |
|---|---|
| `k8s-up.sh` | Create the cluster if needed, build and load images, create the Secret and ConfigMap, apply manifests, install metrics-server, wait until ready |
| `k8s-down.sh` | Delete the cluster (including the database) |
| `monitoring-up.sh` / `monitoring-open.sh` | Install monitoring / open Grafana and Prometheus |
| `check.sh` | Show stats, filters and the latest matches |
| `inject-listing.sh` | Add a new matching job to the feed |
| `k8s-scrape-now.sh` | Run the scraper CronJob immediately |
| `load.sh [seconds] [workers]` | In-cluster load generator with an error breakdown |

## Telegram setup

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token.
2. Send any message to the new bot.
3. Get the chat ID: `curl -s "https://api.telegram.org/bot<TOKEN>/getUpdates"` -> `chat.id`.
4. Put both in `.env` and run `./scripts/k8s-up.sh` (it rebuilds the Secret).

If the token ever leaks, send `/revoke` to BotFather.

## Docker Compose version (Stage 1)

```bash
docker compose up -d --build
./scripts/inject-listing.sh && ./scripts/scrape-now.sh && ./scripts/check.sh
```
Stop it (`docker compose down`) before using the kind cluster: both use ports 8000/8001.

## Tests

```bash
cd services/matcher && pip install -r requirements.txt pytest && python -m pytest
```

## Design decisions

- **Mock feed instead of real scraping:** the demo must not depend on a
  third-party site, and most job sites restrict scraping. The scraper reads
  any feed with the same JSON format; a real source (for example the
  government Work24 open API) is one new adapter service plus a `FEED_URL` change.
- **CronJob instead of a looping scraper:** no idle process; Kubernetes handles
  scheduling, retries and history. It starts suspended and is enabled only
  after all services are ready (avoids a start-up race).
- **One PostgreSQL pod:** simple and enough here. It is the main limit on
  scaling; the next step would be a managed database or read replicas.
- **mock-feed has exactly 1 replica:** injected listings live in its memory.
- **HPA only on the api:** it is the user-facing, CPU-bound service. The same
  pattern applies to the matcher and notifier.

## Limitations and future work

- Local kind cluster; next step is a cloud cluster (EKS/GKE/AKS) or OpenStack,
  with a container registry and Ingress + TLS.
- Service-to-service calls are plain HTTP without authentication (acceptable
  inside the cluster network; a service mesh or NetworkPolicies would add it).
- Alerts are visible in Prometheus, Alertmanager and Grafana; routing them to
  Telegram or e-mail through Alertmanager is the next step.
- Single user. Multi-user (each person sets their own filters via the bot)
  would need a users table and per-user matching.

More detail, including every problem found during development and how it was
fixed, is in [`docs/NOTES.md`](docs/NOTES.md).
