#!/usr/bin/env bash
# Build workloads/<name>/ and import the image into the AGENT node only.
#
#   cluster/build-workload.sh <name>
#
# The image tag and the build args come from workloads/<name>/workflow.yaml; build-arg
# values come from versions.env / cluster.env. The pinned k3d (v5.9) has no
# `image import --nodes`, so the image is streamed with `docker save` into the agent's
# containerd (`ctr -n k8s.io images import`). The server node never gets it (O19).
# Afterwards the image identity is recorded in runs/images/ for run records (O6).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[[ $# -eq 1 ]] || die "usage: $(basename "$0") <workload name>   (a directory under workloads/)"
name="$1"
dir="${ROOT_DIR}/workloads/${name}"
[[ -d "${dir}" ]] || die "no workload directory ${dir#"${ROOT_DIR}/"}"
[[ -f "${dir}/Dockerfile" ]] || die "missing ${dir#"${ROOT_DIR}/"}/Dockerfile"
py="${ROOT_DIR}/.venv/bin/python"
[[ -x "${py}" ]] || die "missing ${py#"${ROOT_DIR}/"}; run 'make venv'"
require_cluster

"${py}" -m scaler.spec check "${dir}" >/dev/null || die "fix ${dir#"${ROOT_DIR}/"}/workflow.yaml first"
image="$("${py}" -m scaler.spec image "${dir}")"
build_args=()
while IFS= read -r arg; do
  [[ -n "${arg}" ]] || continue
  require_var "${arg}"
  build_args+=(--build-arg "${arg}=${!arg}")
done < <("${py}" -m scaler.spec build-args "${dir}")

log "building ${image} from ${dir#"${ROOT_DIR}/"}"
docker build --quiet "${build_args[@]}" --tag "${image}" "${dir}" >/dev/null
size_bytes="$(docker image inspect --format '{{.Size}}' "${image}")"

# Disk check: the import needs roughly the image size twice (the stream is unpacked into
# layers), and the agent evicts Pods when imagefs.available < 5% (k3d-config.yaml).
read -r avail_bytes total_bytes < <(docker exec "${AGENT_NODE}" \
  df -B1 --output=avail,size /var/lib/rancher/k3s/agent/containerd | tail -n 1)
need_bytes=$(( 2 * size_bytes + total_bytes / 20 + 1024 * 1024 * 1024 ))
gib() { awk -v b="$1" 'BEGIN { printf "%.1f GiB", b / 1073741824 }'; }
if (( avail_bytes < need_bytes )); then
  die "not enough disk on ${AGENT_NODE}: $(gib "${avail_bytes}") free, need $(gib "${need_bytes}") (2 x image $(gib "${size_bytes}") + the 5% imagefs eviction threshold + 1 GiB)"
fi
log "disk ok: $(gib "${avail_bytes}") free on the agent's imagefs, need $(gib "${need_bytes}")"

log "importing ${image} ($(gib "${size_bytes}")) into ${AGENT_NODE} only"
docker save "${image}" | docker exec -i "${AGENT_NODE}" ctr -n k8s.io images import --all-platforms - >/dev/null

record="${ROOT_DIR}/runs/images/$(printf '%s' "${image}" | sed 's/[^A-Za-z0-9._-]/_/g').json"
python3 "${CLUSTER_DIR}/image_record.py" "${image}" "${AGENT_NODE}" "${record}"
