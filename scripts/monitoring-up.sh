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

echo "==> kube-prometheus-stack (first install downloads ~1 GB of images, 3-6 min)"
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  -f k8s/monitoring/values.yaml \
  --set-string grafana.adminPassword="$GRAFANA_PASSWORD" \
  --wait --timeout 15m

echo "==> ServiceMonitor, alert rules, dashboard"
kubectl apply -f k8s/monitoring/servicemonitor.yaml -f k8s/monitoring/alerts.yaml -f k8s/monitoring/dashboard.yaml

echo
kubectl -n monitoring get pods
echo
echo "Done. Open the UIs with:  ./scripts/monitoring-open.sh"
