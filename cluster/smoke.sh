#!/usr/bin/env bash
# Run the smoke-test Pods on the agent node and verify Prometheus sees them.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

py="${ROOT_DIR}/.venv/bin/python"
[[ -x "${py}" ]] || die "missing ${py#"${ROOT_DIR}/"}; run 'make venv'"
exec "${py}" "${CLUSTER_DIR}/smoke.py"
