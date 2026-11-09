#!/usr/bin/env bash
# Create (or reuse) the cluster, install monitoring, report node resources.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

"${CLUSTER_DIR}/check-requirements.sh"

if cluster_exists; then
  log "cluster '${CLUSTER_NAME}' already exists; making sure it is running"
  warn "node settings (memory, kubelet args, k3s image) are only applied at creation; run 'make down' first to change them."
  k3d cluster start "${CLUSTER_NAME}" >/dev/null
  k3d kubeconfig merge "${CLUSTER_NAME}" --kubeconfig-merge-default --kubeconfig-switch-context=false >/dev/null
else
  log "creating k3d cluster '${CLUSTER_NAME}' (${K3S_IMAGE}, server ${SERVER_MEMORY}, agent ${AGENT_MEMORY})"
  k3d cluster create --config "${CLUSTER_DIR}/k3d-config.yaml"
fi

log "waiting for nodes"
k wait --for=condition=Ready node --all --timeout "${WAIT_TIMEOUT_SECONDS}s" >/dev/null
k get node "${AGENT_NODE}" >/dev/null 2>&1 || die "agent node ${AGENT_NODE} is missing"

log "agent access to workload data"
msg="$(check_agent_data_access)" || die "${msg}"
log "${msg}"

log "namespaces"
for ns in "${MONITORING_NAMESPACE}" "${EXPERIMENTS_NAMESPACE}"; do
  k create namespace "${ns}" --dry-run=client -o yaml | k apply -f - >/dev/null
done

"${CLUSTER_DIR}/install-monitoring.sh"

log "node resources (Capacity / Allocatable)"
"${CLUSTER_DIR}/node-report.sh"

cat <<MSG

Cluster '${CLUSTER_NAME}' is ready.
  kubectl:     kubectl --context ${KUBE_CONTEXT} get pods -A
  Prometheus:  make prometheus   -> http://localhost:${PROM_LOCAL_PORT}
  Grafana:     make grafana      -> http://localhost:${GRAFANA_LOCAL_PORT}  (user: ${GRAFANA_ADMIN_USER}, password: GRAFANA_ADMIN_PASSWORD in cluster/cluster.env)
  Smoke test:  make smoke
  Tear down:   make down
MSG
