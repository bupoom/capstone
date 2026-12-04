#!/usr/bin/env bash
# make run WORKLOAD=<w> STRATEGY=<s> [INPUT='<glob>'] [PARAMS="section.key=v ..."]
# Sources lib.sh (cluster.env + versions.env), requires the cluster, starts the engine.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

py="${ROOT_DIR}/.venv/bin/python"
[[ -x "${py}" ]] || die "missing ${py#"${ROOT_DIR}/"}; run 'make venv'"
workload="${1:-}"; strategy="${2:-}"; input="${3:-}"; params="${4:-}"
[[ -n "${workload}" && -n "${strategy}" ]] || die "usage: make run WORKLOAD=<name> STRATEGY=na|vpa|predictive [INPUT='<glob>'] [PARAMS=\"section.key=v ...\"]"

args=(run --workload "${workload}" --strategy "${strategy}")
[[ -z "${input}" ]] || args+=(--input "${input}")
for p in ${params}; do args+=(--param "${p}"); done   # PARAMS is space separated (no spaces in values)
cd "${ROOT_DIR}"
exec "${py}" -m scaler "${args[@]}"
