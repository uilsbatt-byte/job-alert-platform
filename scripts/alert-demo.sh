#!/usr/bin/env bash
# Demo of monitoring -> alerting: take the notifier down on purpose, let
# Prometheus fire JobAlertServiceUnavailable, and Alertmanager sends it to
# Telegram (independently of the app). Then bring it back: a RESOLVED message follows.
set -euo pipefail
NS=jobalert
kubectl config use-context kind-jobalert >/dev/null

echo "==> Scaling notifier to 0 pods (simulated outage)"
kubectl -n "$NS" scale deploy/notifier --replicas=0
echo "    The alert needs ~30 s (rule 'for') + ~15 s scrape + 10 s group_wait."
echo "    Watch Telegram, or the Prometheus Alerts tab (./scripts/monitoring-open.sh)."
for i in $(seq 75 -5 5); do printf "\r    waiting... %2ss " "$i"; sleep 5; done
echo
read -r -p "Press Enter to restore the notifier... "

kubectl -n "$NS" scale deploy/notifier --replicas=2
kubectl -n "$NS" rollout status deploy/notifier --timeout=120s
echo "Restored. A RESOLVED message arrives within about 1-2 minutes."
