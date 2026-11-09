#!/usr/bin/env bash
# Build the dummy workload image and import it into the cluster's nodes.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

log "building ${DUMMY_IMAGE} (base ${PYTHON_BASE_IMAGE})"
docker build --quiet \
  --build-arg "PYTHON_BASE_IMAGE=${PYTHON_BASE_IMAGE}" \
  --tag "${DUMMY_IMAGE}" \
  "${ROOT_DIR}/workloads/dummy" >/dev/null

log "importing ${DUMMY_IMAGE} into cluster '${CLUSTER_NAME}'"
k3d image import "${DUMMY_IMAGE}" --cluster "${CLUSTER_NAME}" >/dev/null

# k3d reports success even if a node failed to load the image: image_record.py fails if the
# agent does not have it, and records the image identity for run records (O6).
record="${ROOT_DIR}/runs/images/$(printf '%s' "${DUMMY_IMAGE}" | sed 's/[^A-Za-z0-9._-]/_/g').json"
python3 "${CLUSTER_DIR}/image_record.py" "${DUMMY_IMAGE}" "${AGENT_NODE}" "${record}"
