#!/usr/bin/env bash
# Forward Grafana and Prometheus to localhost. Leave this running; Ctrl+C stops it.
set -uo pipefail
cd "$(dirname "$0")/.."
kubectl config use-context kind-jobalert >/dev/null

if ! kubectl get ns monitoring >/dev/null 2>&1; then
  echo "ERROR: monitoring is not installed yet. Run ./scripts/monitoring-up.sh first."; exit 1
fi
GRAFANA_SVC=$(kubectl -n monitoring get svc -o name | grep -E 'grafana$' | head -1)
PROM_SVC=$(kubectl -n monitoring get svc -o name | grep -E 'prometheus$' | grep -v operated | head -1)
if [ -z "$GRAFANA_SVC" ] || [ -z "$PROM_SVC" ]; then
  echo "ERROR: Grafana or Prometheus service not found. Services in 'monitoring':"
  kubectl -n monitoring get svc; exit 1
fi

kubectl -n monitoring port-forward "$GRAFANA_SVC" 3000:80 2>&1 | grep -v "^Handling connection" &
PF1=$!
kubectl -n monitoring port-forward "$PROM_SVC" 9090:9090 2>&1 | grep -v "^Handling connection" &
PF2=$!
trap 'kill $PF1 $PF2 2>/dev/null; pkill -f "port-forward.*monitoring" 2>/dev/null' EXIT INT TERM
sleep 2
echo
echo "Grafana:    http://localhost:3000   (user admin, password = GRAFANA_ADMIN_PASSWORD in .env)"
echo "            Dashboards -> Job Alert Platform"
echo "Prometheus: http://localhost:9090/targets   and   /alerts"
echo "Keep this tab open. Ctrl+C to stop."
wait
