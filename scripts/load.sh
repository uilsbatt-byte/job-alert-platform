#!/usr/bin/env bash
# Generate HTTP load on the api from inside the cluster, to trigger the autoscaler.
# Usage: ./scripts/load.sh [seconds] [workers]     defaults: 180 s, 30 workers
set -euo pipefail
NS=jobalert
DURATION="${1:-180}"
WORKERS="${2:-30}"

kubectl -n "$NS" delete pod loadgen --ignore-not-found >/dev/null
kubectl -n "$NS" run loadgen --image=python:3.12-slim --restart=Never \
  --env="DURATION=$DURATION" --env="WORKERS=$WORKERS" -- python -c '
import collections, os, threading, time, urllib.error, urllib.request
end = time.time() + int(os.environ["DURATION"])
urls = ["http://api:8000/matches?limit=50", "http://api:8000/stats"]
ok = [0]
errors = collections.Counter()
lock = threading.Lock()
def worker(i):
    while time.time() < end:
        try:
            urllib.request.urlopen(urls[i % 2], timeout=5).read()
            with lock: ok[0] += 1
        except urllib.error.HTTPError as e:
            with lock: errors[f"http_{e.code}"] += 1
        except Exception as e:
            with lock: errors[type(e).__name__] += 1
threads = [threading.Thread(target=worker, args=(i,)) for i in range(int(os.environ["WORKERS"]))]
for t in threads: t.start()
start = time.time()
while any(t.is_alive() for t in threads):
    time.sleep(10)
    print(f"{int(time.time() - start)}s  ok={ok[0]}  errors={sum(errors.values())} {dict(errors)}", flush=True)
' >/dev/null

echo "Load started: ${DURATION}s, ${WORKERS} parallel workers -> http://api:8000"
echo "Watch the autoscaler:  kubectl -n $NS get hpa api -w"
echo "Watch the api pods:    kubectl -n $NS get pods -l app=api -w"
echo "Load progress:         kubectl -n $NS logs -f loadgen"
