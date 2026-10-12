#!/usr/bin/env bash
# Install/upgrade kube-prometheus-stack and wait until every target is up.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster
require_var GRAFANA_ADMIN_PASSWORD

timeout="${WAIT_TIMEOUT_SECONDS}s"

log "grafana admin secret"
python3 - <<'PY' | k apply -f - >/dev/null
import json, os
print(json.dumps({
    "apiVersion": "v1",
    "kind": "Secret",
    "metadata": {"name": "grafana-admin", "namespace": os.environ["MONITORING_NAMESPACE"]},
    "type": "Opaque",
    "stringData": {
        "admin-user": os.environ["GRAFANA_ADMIN_USER"],
        "admin-password": os.environ["GRAFANA_ADMIN_PASSWORD"],
    },
}))
PY

log "kube-prometheus-stack ${KUBE_PROMETHEUS_STACK_CHART_VERSION} (release ${HELM_RELEASE}, scrape interval ${PROM_SCRAPE_INTERVAL})"
h upgrade --install "${HELM_RELEASE}" kube-prometheus-stack \
  --repo "${KUBE_PROMETHEUS_STACK_CHART_REPO}" \
  --version "${KUBE_PROMETHEUS_STACK_CHART_VERSION}" \
  --namespace "${MONITORING_NAMESPACE}" \
  --values "${CLUSTER_DIR}/monitoring-values.yaml" \
  --set-string "fullnameOverride=${HELM_RELEASE}" \
  --set-string "grafana.fullnameOverride=${GRAFANA_SERVICE}" \
  --set-string "prometheus.prometheusSpec.scrapeInterval=${PROM_SCRAPE_INTERVAL}" \
  --set-string "kubelet.serviceMonitor.cAdvisorInterval=${PROM_SCRAPE_INTERVAL}" \
  --set-string "prometheus.prometheusSpec.retention=${PROM_RETENTION}" \
  --wait --timeout "${timeout}" >/dev/null

# The Prometheus StatefulSet is created by the operator after Helm returns.
log "waiting for Prometheus"
prom_sts="prometheus-${PROM_SERVICE}"
deadline=$((SECONDS + WAIT_TIMEOUT_SECONDS))
until k -n "${MONITORING_NAMESPACE}" get statefulset "${prom_sts}" >/dev/null 2>&1; do
  (( SECONDS < deadline )) || die "StatefulSet ${prom_sts} was not created within ${timeout}"
  sleep 2
done
k -n "${MONITORING_NAMESPACE}" rollout status "statefulset/${prom_sts}" --timeout "${timeout}" >/dev/null

log "waiting for node-exporter on every node"
k -n "${MONITORING_NAMESPACE}" rollout status daemonset \
  -l app.kubernetes.io/name=prometheus-node-exporter --timeout "${timeout}" >/dev/null

log "waiting for all Prometheus targets to be up"
python3 "${CLUSTER_DIR}/prom.py" targets --wait "${WAIT_TIMEOUT_SECONDS}"
