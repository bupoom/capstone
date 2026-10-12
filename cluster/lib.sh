#!/usr/bin/env bash
# Shared helpers; source this from the other scripts in cluster/.
# Loads versions.env and cluster.env (the files are the source of truth and
# override variables of the same name in the calling environment).

set -euo pipefail

CLUSTER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${CLUSTER_DIR}/.." && pwd)"
VERSIONS_ENV="${CLUSTER_DIR}/versions.env"
CLUSTER_ENV="${CLUSTER_DIR}/cluster.env"
CLUSTER_ENV_EXAMPLE="${ROOT_DIR}/config/cluster.env.example"

log()  { printf '==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

require_var() {
  local name
  for name in "$@"; do
    [[ -n "${!name:-}" ]] || die "${name} is not set. Set it in ${CLUSTER_ENV#"${ROOT_DIR}/"} (versions: ${VERSIONS_ENV#"${ROOT_DIR}/"})."
  done
}

load_env() {
  [[ -f "${VERSIONS_ENV}" ]] || die "missing ${VERSIONS_ENV}"
  if [[ ! -f "${CLUSTER_ENV}" ]]; then
    [[ -f "${CLUSTER_ENV_EXAMPLE}" ]] || die "missing ${CLUSTER_ENV_EXAMPLE}"
    cp "${CLUSTER_ENV_EXAMPLE}" "${CLUSTER_ENV}"
    chmod 600 "${CLUSTER_ENV}"
    log "created ${CLUSTER_ENV#"${ROOT_DIR}/"} from config/cluster.env.example"
  fi
  set -a
  # shellcheck source=/dev/null
  source "${VERSIONS_ENV}"
  # shellcheck source=/dev/null
  source "${CLUSTER_ENV}"
  set +a

  require_var K3S_IMAGE KUBE_PROMETHEUS_STACK_CHART_REPO KUBE_PROMETHEUS_STACK_CHART_VERSION \
    PYTHON_BASE_IMAGE CLUSTER_NAME API_PORT SERVER_MEMORY AGENT_MEMORY HOST_MEMORY_HEADROOM_MIB \
    AGENT_KUBE_RESERVED_MEMORY AGENT_EVICTION_HARD_MEMORY AGENT_CADVISOR_HOUSEKEEPING_INTERVAL \
    EXPERIMENT_NODE_LABEL \
    MONITORING_NAMESPACE EXPERIMENTS_NAMESPACE HELM_RELEASE PROM_SCRAPE_INTERVAL PROM_RETENTION \
    GRAFANA_ADMIN_USER PORT_FORWARD_ADDRESS PROM_LOCAL_PORT GRAFANA_LOCAL_PORT DUMMY_IMAGE \
    WAIT_TIMEOUT_SECONDS SMOKE_POD_TIMEOUT_SECONDS
  [[ "${EXPERIMENT_NODE_LABEL}" == *=* ]] || die "EXPERIMENT_NODE_LABEL must look like key=value"

  # Derived names, exported for the Python helpers.
  export KUBE_CONTEXT="k3d-${CLUSTER_NAME}"
  export AGENT_NODE="k3d-${CLUSTER_NAME}-agent-0"
  export PROM_SERVICE="${HELM_RELEASE}-prometheus"
  export GRAFANA_SERVICE="${HELM_RELEASE}-grafana"
}

# All cluster access goes through the project's own context, never the
# user's current one.
k() { kubectl --context "${KUBE_CONTEXT}" "$@"; }
h() { helm --kube-context "${KUBE_CONTEXT}" "$@"; }

cluster_exists() {
  k3d cluster list --no-headers 2>/dev/null | awk '{print $1}' | grep -qx "${CLUSTER_NAME}"
}

require_cluster() {
  cluster_exists || die "cluster '${CLUSTER_NAME}' does not exist. Run 'make up' first."
  k get --raw /readyz >/dev/null 2>&1 || die "cluster '${CLUSTER_NAME}' is not reachable. Run 'make up'."
}

load_env
