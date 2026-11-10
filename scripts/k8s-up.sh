#!/usr/bin/env bash
# One-command deploy of the Job Alert Platform to a local kind cluster.
# Creates the cluster if needed, builds and loads images, creates the Secret
# from .env, applies all manifests and waits until everything is ready.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER=jobalert
NS=jobalert
TAG=dev
SERVICES="mock-feed notifier matcher api scraper"

for tool in docker kind kubectl; do
  command -v "$tool" >/dev/null || { echo "ERROR: $tool is not installed"; exit 1; }
done

if [ -n "$(docker compose ps -q 2>/dev/null)" ]; then
  echo "ERROR: the Docker Compose stack is running and uses ports 8000/8001."
  echo "Stop it first:  docker compose down"
  exit 1
fi

echo "==> Cluster"
if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  kind create cluster --config k8s/kind-config.yaml
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null

echo "==> metrics-server (CPU/memory metrics for the autoscaler)"
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml >/dev/null
# kind's kubelets use self-signed certificates, so metrics-server must skip TLS verification
if ! kubectl -n kube-system get deploy metrics-server -o jsonpath='{.spec.template.spec.containers[0].args}' | grep -q kubelet-insecure-tls; then
  kubectl -n kube-system patch deploy metrics-server --type=json \
    -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' >/dev/null
fi

echo "==> Building images"
for s in $SERVICES; do
  docker build --provenance=false -q -t "jobalert/$s:$TAG" "services/$s" >/dev/null
  echo "    built jobalert/$s:$TAG"
done

echo "==> Loading images into the cluster"
for s in $SERVICES; do
  if ! kind load docker-image "jobalert/$s:$TAG" --name "$CLUSTER" >/dev/null 2>&1; then
    tar="$(mktemp -t jobalert-$s).tar"
    docker save "jobalert/$s:$TAG" -o "$tar"
    kind load image-archive "$tar" --name "$CLUSTER" >/dev/null
    rm -f "$tar"
  fi
  echo "    loaded jobalert/$s:$TAG"
done

echo "==> Namespace, Secret, db-init ConfigMap"
kubectl apply -f k8s/namespace.yaml >/dev/null
set -a; [ -f .env ] && . ./.env; set +a
PG_PASS="${POSTGRES_PASSWORD:-jobs}"
if [ -z "${TELEGRAM_BOT_TOKEN:-}" ] || [ -z "${TELEGRAM_CHAT_ID:-}" ]; then
  echo "WARNING: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty in .env -> notifier runs in DRY-RUN mode (no Telegram messages)."
fi
kubectl -n "$NS" create secret generic jobalert-secrets \
  --from-literal=POSTGRES_PASSWORD="$PG_PASS" \
  --from-literal=DATABASE_URL="postgresql://jobs:${PG_PASS}@postgres:5432/jobs" \
  --from-literal=TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}" \
  --from-literal=TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID:-}" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$NS" create configmap db-init --from-file=init.sql=db/init.sql \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

already_deployed=$(kubectl -n "$NS" get deploy -o name 2>/dev/null | wc -l | tr -d ' ')

echo "==> Applying manifests"
kubectl apply -k k8s

if [ "$already_deployed" -gt 0 ]; then
  echo "==> Restarting deployments to pick up rebuilt images"
  kubectl -n "$NS" rollout restart deploy >/dev/null
fi

echo "==> Waiting for pods"
kubectl -n "$NS" rollout status statefulset/postgres --timeout=180s
for d in mock-feed notifier matcher api; do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=180s
done

kubectl -n kube-system rollout status deploy/metrics-server --timeout=180s

echo "==> Starting the scraper schedule"
kubectl -n "$NS" patch cronjob scraper -p '{"spec":{"suspend":false}}' >/dev/null
kubectl -n "$NS" delete pod -l app=scraper --field-selector=status.phase=Failed --ignore-not-found >/dev/null

echo
kubectl -n "$NS" get pods -o wide
echo
echo "Ready.  API: http://localhost:8000   Feed: http://localhost:8001"
echo "Try:    ./scripts/check.sh   ./scripts/inject-listing.sh   ./scripts/k8s-scrape-now.sh"
