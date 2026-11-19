#!/usr/bin/env bash
# Install / update monitoring: Prometheus, Alertmanager, Grafana (kube-prometheus-stack),
# plus the project's ServiceMonitor, alert rules and dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v helm >/dev/null || { echo "ERROR: helm is not installed (brew install helm)"; exit 1; }
kubectl config use-context kind-jobalert >/dev/null

set -a; [ -f .env ] && . ./.env; set +a
GRAFANA_PASSWORD="${GRAFANA_ADMIN_PASSWORD:-jobalert-demo}"

echo "==> Helm repo"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null

echo "==> Alert routing to Telegram"
kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f - >/dev/null
EXTRA_VALUES=()
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  kubectl -n monitoring create secret generic alertmanager-telegram \
    --from-literal=bot_token="$TELEGRAM_BOT_TOKEN" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  TG_DIR="$(mktemp -d)"
  trap 'rm -rf "$TG_DIR"' EXIT
  TG_VALUES="$TG_DIR/alertmanager-telegram.yaml"
  sed "s/__TELEGRAM_CHAT_ID__/${TELEGRAM_CHAT_ID}/" k8s/monitoring/alertmanager-telegram.tpl.yaml > "$TG_VALUES"
  EXTRA_VALUES=(-f "$TG_VALUES")
  echo "    JobAlert* alerts will be sent to Telegram"
else
  echo "WARNING: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is empty in .env -> alerts are only visible in the UIs."
fi

echo "==> kube-prometheus-stack (first install downloads ~1 GB of images, 3-6 min)"
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  -f k8s/monitoring/values.yaml ${EXTRA_VALUES[@]+"${EXTRA_VALUES[@]}"} \
  --set-string grafana.adminPassword="$GRAFANA_PASSWORD" \
  --wait --timeout 15m

echo "==> ServiceMonitor, alert rules, dashboard"
kubectl apply -f k8s/monitoring/servicemonitor.yaml -f k8s/monitoring/alerts.yaml -f k8s/monitoring/dashboard.yaml

echo
kubectl -n monitoring get pods
echo
echo "Done. Open the UIs with:  ./scripts/monitoring-open.sh"
