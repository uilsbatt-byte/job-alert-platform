# Project notes: what happened behind the scenes

Plain-language notes for myself, updated after each stage. Use them to
prepare for the demo and the examiner's questions.

---

## 1. The big picture

The system watches a job board, keeps only the jobs that fit my filters,
and sends each new one to Telegram. It is split into small programs
(microservices), each doing one job:

| Service | Job | Keeps data? |
|---|---|---|
| **mock-feed** | Fake job board. `GET /listings` returns jobs, `POST /inject` adds one | Only in memory |
| **scraper** | Downloads the listings from mock-feed and hands them to the matcher | No |
| **matcher** | Throws away jobs it has seen before, checks the rest against my filters, saves matches, asks the notifier to send them | No (uses PostgreSQL) |
| **notifier** | Turns a job into a Telegram message and sends it | No |
| **api** | Lets me read matches and stats and change filters | No (uses PostgreSQL) |
| **PostgreSQL** | The database: listings, matches, filters | **Yes**, the only real state |

### The journey of one job listing

```
inject-listing.sh ──> mock-feed (job now in its list)
                         │
scraper ── GET /listings ┘
   │
   └── POST /ingest ──> matcher
                          ├─ already in DB?  -> skip (dedupe)
                          ├─ passes filters? -> no: stop
                          ├─ save to "matches" table
                          └─ POST /notify ──> notifier ──> Telegram API ──> my phone
                                                │
                          matcher marks the match notified = true
```

Services find each other **by name** (`http://matcher:8000`). Docker
Compose and Kubernetes both run an internal DNS that turns the name into
the right container's address.

Every web service has:
- `/health`: "is the process alive?"
- `/ready`: "can I do my work right now?" (for example, is the DB reachable)
- `/metrics`: numbers for Prometheus (Stage 5)

---

## 2. Stage 1: Docker Compose (done Oct 29)

### What Compose does
`docker-compose.yml` describes all six containers. `docker compose up -d`:
1. builds an image for each service from its `Dockerfile`
2. creates a private network so containers can reach each other by name
3. creates a **named volume** `pgdata` for the database files
4. starts the containers in order: `depends_on` + health checks make
   matcher wait until postgres and notifier are healthy
5. maps ports to my Mac: api 8000, mock-feed 8001, matcher 8002, notifier 8003

### What the tests proved
- **Data survives**: after restarting the Mac, matches were still there,
  because the database lives on the volume, not inside the container.
- **Dedupe works**: the scraper logged `new=0` every minute, because the 10
  listings were already stored.
- **Telegram works**: the token and chat ID live only in `.env` (git-ignored).
  With no token the notifier runs in "dry-run" mode and just logs.

### Problems hit and how they were fixed (good Q&A stories)

**Problem 1: injected jobs were ignored after a restart.**
- Symptom: `inject-listing.sh` always produced `mock-inject-0001`, and the
  scraper said `new: 0`.
- Behind the scenes: mock-feed counted injections in memory. Every
  restart reset the counter to 1, so the ID was one the DB had already
  seen, and dedupe correctly skipped it.
- Fix: the ID now includes the current time (`mock-inject-1793271443-1`),
  so it is unique across restarts.
- Lesson: IDs must be globally unique when there is deduplication.

**Problem 2: mock-feed crashed with `PermissionError`.**
- Behind the scenes: the containers run as a normal user (`appuser`), not
  root, for security. The files on my Mac (unzipped into Downloads) were
  readable only by me, and Docker copied those permissions into the image,
  so `appuser` could not read the code.
- Fix: `COPY --chmod=755 app app` in every Dockerfile sets the correct
  permissions inside the image, whatever they are on the Mac.
- Lesson: running as non-root is good practice, but file permissions must
  be set explicitly.

**Problem 3 (environment): terminal mistakes.**
- `./scripts/...` fails if I am not in the project folder (`cd` first).
- zsh does not treat `#` as a comment when pasting; an apostrophe left the
  shell waiting at `quote>` (Ctrl+C gets out).

---

## 3. Stage 2: Kubernetes on kind (done Oct 29)

### What kind is
kind = "Kubernetes in Docker". Each Kubernetes **node** is a Docker
container on my Mac. My cluster has 3 nodes: 1 control plane (the brain)
and 2 workers (where my pods run). Same Kubernetes as in the cloud, just
small and local.

### What `./scripts/k8s-up.sh` does, step by step
1. Refuses to start if Docker Compose is running (both use ports 8000/8001).
2. Creates the cluster from `k8s/kind-config.yaml` (only the first time).
3. Builds the 5 images (`jobalert/<service>:dev`).
4. **Loads** them into the cluster nodes (kind nodes can't see my Mac's
   images; there is no registry, so the images are copied in).
5. Creates the namespace, then the **Secret** (DB password, DB URL,
   Telegram token, read from `.env`) and the **db-init ConfigMap**
   (holds `db/init.sql`).
6. `kubectl apply -k k8s` sends all the manifests to Kubernetes.
7. If it was already deployed, restarts the pods so they use the new images.
8. Waits until every pod is ready and prints them.

### What happens after `kubectl apply` (the "desired state" idea)
I don't start containers myself. I describe what I want ("2 notifier pods,
1 postgres with a 1Gi disk"), and Kubernetes controllers keep making
reality match it, forever. That is why killed pods come back.

### The Kubernetes objects used
| Object | Used for | In one sentence |
|---|---|---|
| Namespace | `jobalert` | A folder for all my objects |
| Deployment | api, matcher, notifier, mock-feed | Keeps N copies of a stateless pod running |
| ReplicaSet | made by each Deployment | The part that actually counts and recreates pods |
| StatefulSet | postgres | Like a Deployment, but the pod has a fixed name (`postgres-0`) and its own disk |
| PersistentVolumeClaim | postgres data | "I need 1Gi of disk"; kind's storage provisioner creates it, and it outlives the pod |
| Service (ClusterIP) | matcher, notifier | A stable name + address that load-balances over the pods |
| Headless Service | postgres | DNS name that points straight at `postgres-0` |
| NodePort Service | api, mock-feed | Opens a port on the nodes; kind maps it to localhost:8000/8001 |
| CronJob, Job, Pod | scraper | Every minute: create a Job, which runs a pod once and exits |
| ConfigMap | service URLs, init.sql | Non-secret settings, kept outside the image |
| Secret | password, token | Sensitive settings, created from `.env`, never in Git |
| Probes | readiness `/ready`, liveness `/health` | Readiness controls traffic; liveness controls restarts |
| Resources | requests and limits | Requests tell the scheduler what a pod needs (the HPA uses them later); limits cap it |
| securityContext | every app pod | Runs as user 1000, cannot gain privileges, all Linux capabilities dropped |

### What happened behind each test

**End-to-end test** (`inject-listing.sh` + `k8s-scrape-now.sh`):
`k8s-scrape-now.sh` creates a Job from the CronJob right away instead of
waiting a minute. The Job starts a scraper pod, which calls `mock-feed`
and `matcher` by Service name, prints its result and exits.

**Kill the notifier pods**: I deleted both pods. The ReplicaSet saw
"0 running, 2 wanted" and created 2 new pods within a second. They became
Ready after the readiness probe passed (~6 s). The Service only sends
traffic to Ready pods, so nothing broke.

**Delete the postgres pod**: the StatefulSet recreated `postgres-0` with
the same name, and Kubernetes attached the **same PVC** to it. The data
was on the PVC, not in the pod, so all listings and matches were still
there.

### Problem found in Stage 2: a lost alert
- Symptom: `mock-009` had `notified: false`. The first scrape sent 5
  messages within a few seconds and one Telegram call failed (timeout or
  rate limit). The old matcher just logged the error and never tried again.
- Fix: at the start of every scrape, the matcher now resends any match
  still marked `notified = false` (max 20 per run). New metric:
  `matcher_notify_retries_total`.
- Result: at-least-once delivery. A rare duplicate is possible (sent OK
  but the DB update failed), but no alert is lost.
- Status: code written, **verify with `k8s-up.sh` + `k8s-scrape-now.sh`
  (expect `'retried': 1`)**.

---

## 3b. Stage 3: one-command deploy from scratch (Oct 29)

- `./scripts/k8s-down.sh` then `time ./scripts/k8s-up.sh`: a brand-new
  3-node cluster with everything running in **1 min 24 s**.
  A redeploy on an existing cluster takes about **38 s**.

### Problem found: scraper pods in "Error" right after a fresh deploy
- Behind the scenes: the CronJob fires every minute from the moment it is
  created. On a fresh cluster its first run started before matcher and
  mock-feed were ready, so the scraper got "connection refused" and the
  pod failed. It is a start-up race, not a code bug.
- Fix: the CronJob is created **suspended** (`suspend: true`). After every
  service passes its readiness check, `k8s-up.sh` un-suspends it and
  removes any failed scraper pods.
- Lesson: the order of start-up matters. Kubernetes has no `depends_on`
  like Compose, so you control it with readiness checks and the deploy
  script.

---

## 3c. Stage 4: autoscaling with the HPA (Oct 29)

### Pieces
- **metrics-server** (installed by `k8s-up.sh`): every ~15 s it asks each
  node's kubelet how much CPU and memory every pod uses
  (`kubectl top pods` shows the same numbers).
- **HorizontalPodAutoscaler** `k8s/hpa.yaml` for the api: min 2, max 6
  pods, target **50% of the CPU request**. The api requests 50m CPU
  (5% of one core), so the target is about 25m per pod on average.
- **`scripts/load.sh`**: starts a `loadgen` pod inside the cluster with 30
  parallel workers calling `/matches` and `/stats` for 3 minutes. The calls
  go through the api **Service**, so the load is shared by all api pods.

### How the HPA decides (asked in exams)
`desired pods = ceil(current pods x current CPU% / target CPU%)`
Example from the test: 2 pods at 245% -> 2 x 245 / 50 = 9.8 -> 10, capped
at max 6. My `behavior` settings allow at most +2 pods every 15 s, which is
why it went 2 -> 4 -> 6 instead of jumping.

### What happened in the test
| Time | CPU vs target | Pods |
|---|---|---|
| before load | 7% / 50% | 2 |
| load starts | 245% / 50% | 2 -> scaling |
| +15 s | 355% / 50% | 4 |
| +30 s | 250% / 50% | **6 (max)** |
| steady | ~115% / 50% | 6 |

- With 6 pods the average dropped from 355% to ~115%: the same load
  spread over 3x more pods. It stays above 50% because 6 is the cap.
- Why a cap? On a laptop (or in a paid cloud) capacity costs money; max
  replicas protects the cluster. Also, past a point the **database** (one
  pod, shared by all api pods) becomes the bottleneck, so more api pods
  would not help much. Scaling the stateless tier is easy; scaling the
  database is the hard part (read replicas, caching, a managed DB).
- After the load stops, the HPA waits 60 s (`stabilizationWindowSeconds`)
  and then removes 1 pod every 30 s until it is back at 2. This avoids
  "flapping" (pods added and removed over and over).
- The api Deployment has **no `replicas:` field**, because the HPA owns the
  count. With a fixed number, every redeploy would reset it.

### Problem found by the load test: 15% errors at the start
- First load run: 1,198 errors out of 7,903 requests, almost all in the
  first 30 s while there were only 2 api pods. After scaling to 6 pods the
  errors almost stopped.
- Behind the scenes: each api pod had a database connection pool of 10,
  but FastAPI runs up to 40 requests at once per pod. With ~15 requests per
  pod, some asked for a connection when all 10 were busy, and psycopg2's
  pool **fails immediately** -> HTTP 500. `/ready` also needs a connection,
  so a busy pod could fail its readiness check and be taken out of the
  Service, pushing even more load onto the remaining pod.
- Fix 1 (back-pressure): `db.py` now makes a request **wait up to 5 s** for
  a free connection (a semaphore in front of the pool) instead of failing.
- Fix 2: readiness/liveness probe timeouts raised from 1 s to 3 s, so a
  slow-but-working pod is not marked unready or restarted.
- Fix 3: `load.sh` now reports errors by type (http_500, timeout, ...).
- Result: **0 errors** in the first 30 s with only 2 pods (4,046 requests).
- Lesson: autoscaling hides problems only after it has reacted; the system
  must also survive the first seconds of a spike. Also: total DB
  connections = pods x pool size (6 x 10 + 2 x 10 = 80, PostgreSQL's
  default limit is 100), which is another reason for `maxReplicas`.

---

## 3d. Stage 5: monitoring (Nov 10)

### Pieces (installed by `./scripts/monitoring-up.sh` with Helm)
- **kube-prometheus-stack**: Prometheus (collects and stores metrics, evaluates
  alert rules), Alertmanager (receives firing alerts), Grafana (dashboards),
  kube-state-metrics (turns Kubernetes objects into metrics: replicas, HPA),
  node-exporter (one per node: node CPU/memory/disk).
- **ServiceMonitor** `k8s/monitoring/servicemonitor.yaml`: "scrape `/metrics`
  every 15 s on every Service labelled `part-of: jobalert`". Prometheus
  discovered all 7 app pods automatically (Status -> Target health: 7/7 UP).
- **PrometheusRule** `k8s/monitoring/alerts.yaml`: 3 alerts (a deployment has
  0 pods for 30 s; Telegram notifications failing; >5% HTTP 5xx for 1 min).
- **Dashboard** `k8s/monitoring/dashboard.yaml`: a ConfigMap with label
  `grafana_dashboard=1`; Grafana's sidecar loads it automatically.
- `./scripts/monitoring-open.sh`: Grafana on localhost:3000, Prometheus on
  localhost:9090 (kubectl port-forward).

### Pull vs push (exam question)
Prometheus **pulls** (scrapes) metrics from each pod; the apps only expose a
`/metrics` page. New pods are found automatically through the Kubernetes API,
so autoscaled pods appear on the dashboard without any configuration.

### Problems found in Stage 5
1. **Helm install failed: "expected string; got int64".** The Grafana password
   was all digits, so `--set` turned it into a number. Fix: `--set-string`.
2. **"api pods" showed two numbers (2 and 6).** After the Mac restart,
   kube-state-metrics came back with a new IP, so Prometheus kept the old and
   the new series side by side for a while. Fix: wrap the queries in `max()`.
3. **No Telegram messages although everything was "green".** Dashboard:
   Matches = 1 but Telegram messages sent = 0. Cause: `TELEGRAM_CHAT_ID` was
   empty in `.env`, so the Kubernetes Secret had an empty chat ID and the
   notifier silently ran in dry-run mode. Fix: put the chat ID back in `.env`,
   rerun `k8s-up.sh` (rebuilds the Secret). `k8s-up.sh` now prints a WARNING
   when the token or chat ID is empty.
   Lesson: "all pods healthy" is not the same as "the system works".
   **Business metrics** (matches vs messages sent) revealed the problem that
   health checks could not see.

---

## 4. Useful commands

```
./scripts/k8s-up.sh            deploy or redeploy everything
./scripts/k8s-down.sh          delete the whole cluster (DB too)
./scripts/check.sh             stats, filters, latest matches
./scripts/inject-listing.sh    add a new matching job to the feed
./scripts/k8s-scrape-now.sh    run the scraper now
./scripts/monitoring-up.sh      install Prometheus + Grafana + alerts
./scripts/monitoring-open.sh    open Grafana :3000 and Prometheus :9090
./scripts/load.sh              3 min of load on the api (autoscaler demo)
kubectl -n jobalert get hpa api -w       watch the autoscaler live
kubectl -n jobalert top pods             CPU / memory per pod
kubectl -n jobalert get pods -o wide     which pods, on which node
kubectl -n jobalert logs deploy/matcher  logs of one service
kubectl -n jobalert describe pod <name>  why a pod is not starting
```

Docker Compose and the kind cluster must not run at the same time.

---

## 5. Still to do
- Stage 6: README, diagram, slides, 3 rehearsals, backup recording
- Ask the instructor: local kind cluster OK? OpenStack required? public
  cloud allowed? Is Nov 19 the demo day or the code deadline?

## Improvements after the feature freeze (Nov 18)

- **Filters for international students.** Default filters (db/init.sql) now look for
  English / 외국인 / 유학생 / D-2 / international, and skip listings that demand fluent
  Korean (한국어 능통, 한국어 필수, "Korean required"). The matcher records *why* a listing
  matched, and the Telegram message shows it ("Why it matched: 유학생, d-2").
- **Unit tests in CI.** 12 matcher tests (filter rules, including the real defaults read
  from db/init.sql) and 2 notifier tests run on every push in GitHub Actions, before
  the images are built and pushed to GitHub Container Registry.
- **Alerts reach Telegram.** Alertmanager routes every `JobAlert*` alert to the same bot.
  The bot token lives in the Secret `alertmanager-telegram`, created by
  scripts/monitoring-up.sh from .env. Demo: `./scripts/alert-demo.sh`.
  Monitoring is independent of the app: the alert arrives even while the notifier is down.
- **Demo reset.** `./scripts/demo-reset.sh [--quiet]` empties listings/matches, restores the
  default filters and replica counts, and clears injected listings, without rebuilding.
- **Realistic dataset (Nov 23).** The mock feed has 29 listings (Korean and English, near Gachon,
  Hongdae, Myeongdong, Itaewon ...): 15 pass the default filters, the rest are skipped for a reason
  (fluent Korean required, below minimum wage, no foreigner-friendly keyword). The minimum wage
  filter is now Korea's 2026 legal minimum, 10,320 KRW/hour. `inject-listing.sh` hands out five
  different realistic listings in turn, all of which match. The Saramin API application is still
  pending, so the demo uses this mock feed.
