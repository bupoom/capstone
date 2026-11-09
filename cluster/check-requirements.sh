#!/usr/bin/env bash
# Verify host tooling, Docker, cgroup v2 and memory budget before touching the cluster.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

failures=0
fail() { printf 'FAIL: %s\n' "$*" >&2; failures=$((failures + 1)); }
ok()   { printf 'ok:   %s\n' "$*"; }

# version_ge A B -> true if A >= B (version sort).
version_ge() { [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" == "$2" ]]; }

# Docker-style size (b, k, m, g; binary units) -> MiB.
to_mib() {
  local v="${1,,}" n
  n="${v%[bkmg]}"
  [[ "${n}" =~ ^[0-9]+$ ]] || die "cannot parse memory size '$1' (use e.g. 3g or 3072m)"
  case "${v}" in
    *g) echo $((n * 1024)) ;;
    *m) echo "${n}" ;;
    *k) echo $((n / 1024)) ;;
    *)  echo $((n / 1024 / 1024)) ;;
  esac
}

check_tool() {
  local name="$1" min="$2" version="$3"
  version="${version#v}"
  version="${version%%[+-]*}"
  if [[ -z "${version}" ]]; then
    fail "${name}: could not determine version"
  elif version_ge "${version}" "${min}"; then
    ok "${name} ${version} (>= ${min})"
  else
    fail "${name} ${version} is older than the required ${min}"
  fi
}

log "tools"
for tool in bash docker kubectl helm k3d python3; do
  command -v "${tool}" >/dev/null 2>&1 || fail "${tool} not found in PATH"
done
[[ "${failures}" -eq 0 ]] || die "${failures} required tool(s) missing"

docker_path="$(command -v docker)"
if [[ "$(readlink -f "${docker_path}")" == /mnt/* || "${docker_path}" == /mnt/* ]]; then
  warn "docker resolves to ${docker_path} (under /mnt/): Docker Desktop is leaking into WSL. Use Docker Engine installed inside the distro."
fi

check_tool docker "${MIN_DOCKER_VERSION}" "$(docker version --format '{{.Client.Version}}' 2>/dev/null || true)"
check_tool kubectl "${MIN_KUBECTL_VERSION}" "$(kubectl version --client -o json 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["clientVersion"]["gitVersion"])' 2>/dev/null || true)"
check_tool helm "${MIN_HELM_VERSION}" "$(helm version --template '{{.Version}}' 2>/dev/null || true)"
check_tool k3d "${MIN_K3D_VERSION}" "$(k3d version 2>/dev/null | awk '/^k3d version/ {print $3}')"
check_tool python3 "${MIN_PYTHON_VERSION}" "$(python3 -c 'import platform; print(platform.python_version())' 2>/dev/null || true)"

log "docker engine"
if server_version="$(docker version --format '{{.Server.Version}}' 2>/dev/null)" && [[ -n "${server_version}" ]]; then
  ok "Docker Engine reachable (server ${server_version})"
  operating_system="$(docker info --format '{{.OperatingSystem}}')"
  if [[ "${operating_system}" == *"Docker Desktop"* ]]; then
    warn "the Docker daemon is Docker Desktop (${operating_system}); this project targets plain Docker Engine."
  fi
  docker_cgroup="$(docker info --format '{{.CgroupVersion}}')"
  if [[ "${docker_cgroup}" == "2" ]]; then
    ok "Docker uses cgroup v2"
  else
    fail "Docker reports cgroup version '${docker_cgroup}', need 2"
  fi
else
  fail "Docker Engine is not reachable (is the daemon running, and is $(id -un) in the docker group?)"
fi

log "cgroups"
if [[ "$(stat -fc %T /sys/fs/cgroup 2>/dev/null)" == "cgroup2fs" ]]; then
  ok "host uses cgroup v2 (unified hierarchy)"
else
  fail "host is not on cgroup v2 (/sys/fs/cgroup is not cgroup2fs)"
fi

log "host"
if grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
  warn "running under WSL: measurements on this host are for DEVELOPMENT ONLY (shared hypervisor, no CPU isolation). Do not mix them with native Linux or cloud runs."
fi

log "memory budget"
host_mib=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) / 1024 ))
server_mib="$(to_mib "${SERVER_MEMORY}")"
agent_mib="$(to_mib "${AGENT_MEMORY}")"
needed_mib=$((server_mib + agent_mib + HOST_MEMORY_HEADROOM_MIB))
if (( needed_mib <= host_mib )); then
  ok "server ${server_mib} MiB + agent ${agent_mib} MiB + headroom ${HOST_MEMORY_HEADROOM_MIB} MiB = ${needed_mib} MiB <= host ${host_mib} MiB"
else
  fail "not enough memory: server ${server_mib} MiB + agent ${agent_mib} MiB + headroom ${HOST_MEMORY_HEADROOM_MIB} MiB = ${needed_mib} MiB, but the host only has ${host_mib} MiB. Lower SERVER_MEMORY/AGENT_MEMORY in cluster/cluster.env."
fi

log "workload data"
if [[ -d "${WORKLOAD_DATA_DIR}" ]]; then
  ok "WORKLOAD_DATA_DIR ${WORKLOAD_DATA_DIR} exists (mounted read-only into the agent at ${WORKLOAD_DATA_NODE_DIR})"
else
  fail "WORKLOAD_DATA_DIR ${WORKLOAD_DATA_DIR} does not exist. Create it or set WORKLOAD_DATA_DIR in cluster/cluster.env."
fi

log "selinux"
mode="$(selinux_mode)"
case "${mode}" in
  Enforcing) ok "SELinux is enforcing: data access relies on k3d's privileged nodes (label=disable), no relabel; verified on the agent below or after 'make up'" ;;
  absent)    ok "SELinux not present" ;;
  *)         ok "SELinux mode: ${mode}" ;;
esac
if cluster_exists && docker inspect "${AGENT_NODE}" >/dev/null 2>&1; then
  if msg="$(check_agent_data_access)"; then ok "${msg}"; else fail "${msg}"; fi
fi

log "configuration"
if [[ -n "${GRAFANA_ADMIN_PASSWORD:-}" ]]; then
  ok "GRAFANA_ADMIN_PASSWORD is set"
else
  fail "GRAFANA_ADMIN_PASSWORD is empty. Set it in cluster/cluster.env (it has no default on purpose)."
fi

if (( failures > 0 )); then
  die "${failures} requirement check(s) failed"
fi
log "all requirement checks passed"
