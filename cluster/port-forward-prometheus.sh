#!/usr/bin/env bash
# Forward Prometheus to localhost (reachable from the Windows browser under WSL2).
# Runs in the foreground; stop with Ctrl-C.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

log "Prometheus: http://localhost:${PROM_LOCAL_PORT}  (Ctrl-C to stop)"
exec kubectl --context "${KUBE_CONTEXT}" -n "${MONITORING_NAMESPACE}" port-forward \
  --address "${PORT_FORWARD_ADDRESS}" "svc/${PROM_SERVICE}" "${PROM_LOCAL_PORT}:9090"
