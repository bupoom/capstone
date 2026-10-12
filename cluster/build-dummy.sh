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

# k3d reports success even if a node failed to load the image; verify.
docker exec "${AGENT_NODE}" crictl images -o json \
  | DUMMY_IMAGE="${DUMMY_IMAGE}" python3 -c '
import json, os, sys
want = os.environ["DUMMY_IMAGE"]
tags = [t for i in json.load(sys.stdin)["images"] for t in i.get("repoTags", [])]
sys.exit(0 if any(t == want or t.endswith("/" + want) for t in tags) else 1)' \
  || die "${DUMMY_IMAGE} is not present on ${AGENT_NODE} after import"
log "image available on ${AGENT_NODE}"
