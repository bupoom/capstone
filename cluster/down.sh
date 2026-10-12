#!/usr/bin/env bash
# Delete the cluster and every k3d resource that belongs to it. Safe to re-run.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

command -v k3d >/dev/null 2>&1 || die "k3d not found in PATH"
docker version >/dev/null 2>&1 || die "Docker Engine is not reachable"

if cluster_exists; then
  log "deleting k3d cluster '${CLUSTER_NAME}'"
  k3d cluster delete "${CLUSTER_NAME}"
else
  log "k3d cluster '${CLUSTER_NAME}' does not exist"
fi

# Sweep anything k3d left behind for this cluster (e.g. after an aborted create).
filter="label=k3d.cluster=${CLUSTER_NAME}"
mapfile -t containers < <(docker ps -aq --filter "${filter}")
if (( ${#containers[@]} > 0 )); then
  log "removing leftover containers"
  docker rm -f "${containers[@]}" >/dev/null
fi
mapfile -t volumes < <(docker volume ls -q --filter "${filter}")
if (( ${#volumes[@]} > 0 )); then
  log "removing leftover volumes"
  docker volume rm -f "${volumes[@]}" >/dev/null
fi
if docker network inspect "k3d-${CLUSTER_NAME}" >/dev/null 2>&1; then
  log "removing leftover network k3d-${CLUSTER_NAME}"
  docker network rm "k3d-${CLUSTER_NAME}" >/dev/null
fi

log "down complete"
