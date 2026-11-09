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
    GRAFANA_ADMIN_USER PORT_FORWARD_ADDRESS PROM_LOCAL_PORT GRAFANA_LOCAL_PORT \
    WORKLOAD_DATA_DIR WORKLOAD_DATA_NODE_DIR WAIT_TIMEOUT_SECONDS SMOKE_POD_TIMEOUT_SECONDS
  [[ "${EXPERIMENT_NODE_LABEL}" == *=* ]] || die "EXPERIMENT_NODE_LABEL must look like key=value"

  # k3d needs an absolute host path for the data mount.
  [[ "${WORKLOAD_DATA_DIR}" == /* ]] || WORKLOAD_DATA_DIR="${ROOT_DIR}/${WORKLOAD_DATA_DIR}"
  WORKLOAD_DATA_DIR="${WORKLOAD_DATA_DIR%/}"
  export WORKLOAD_DATA_DIR
  [[ "${WORKLOAD_DATA_NODE_DIR}" == /* ]] || die "WORKLOAD_DATA_NODE_DIR must be an absolute path"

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

selinux_mode() {
  if command -v getenforce >/dev/null 2>&1; then getenforce 2>/dev/null || echo unknown; else echo absent; fi
}

# The agent must read WORKLOAD_DATA_DIR through its bind mount. On SELinux hosts this works
# without relabelling only because k3d runs its node containers privileged: Docker then sets
# label=disable, so node processes run in unconfined domains (k3s as container_runtime_t,
# `docker exec` as spc_t). We add no bypass ourselves; this check fails loudly if that ever
# changes. Prints one status line; returns 1 on failure.
check_agent_data_access() {
  local opts label
  if ! docker exec "${AGENT_NODE}" test -r "${WORKLOAD_DATA_NODE_DIR}" -a -x "${WORKLOAD_DATA_NODE_DIR}" 2>/dev/null \
     || ! docker exec "${AGENT_NODE}" ls "${WORKLOAD_DATA_NODE_DIR}" >/dev/null 2>&1; then
    printf 'agent %s cannot read %s (WORKLOAD_DATA_DIR %s; SELinux %s). The data mount is applied at cluster creation: make down && make up.\n' \
      "${AGENT_NODE}" "${WORKLOAD_DATA_NODE_DIR}" "${WORKLOAD_DATA_DIR}" "$(selinux_mode)"
    return 1
  fi
  opts="$(docker inspect --format '{{.HostConfig.Privileged}} {{json .HostConfig.SecurityOpt}}' "${AGENT_NODE}")"
  label="$(docker exec "${AGENT_NODE}" cat /proc/1/attr/current 2>/dev/null | tr -d '\0' || true)"
  if [[ "$(selinux_mode)" == "Enforcing" && ( "${opts}" != true* || "${opts}" != *label=disable* ) ]]; then
    printf 'SELinux is enforcing but agent %s is not a privileged, label=disable container (%s): Pods may not read the data. k3d nodes are expected to be privileged.\n' \
      "${AGENT_NODE}" "${opts}"
    return 1
  fi
  printf 'agent %s reads %s (privileged/security-opt: %s; label: %s)\n' \
    "${AGENT_NODE}" "${WORKLOAD_DATA_NODE_DIR}" "${opts}" "${label:-none}"
}

cluster_exists() {
  k3d cluster list --no-headers 2>/dev/null | awk '{print $1}' | grep -qx "${CLUSTER_NAME}"
}

require_cluster() {
  cluster_exists || die "cluster '${CLUSTER_NAME}' does not exist. Run 'make up' first."
  k get --raw /readyz >/dev/null 2>&1 || die "cluster '${CLUSTER_NAME}' is not reachable. Run 'make up'."
}

load_env
