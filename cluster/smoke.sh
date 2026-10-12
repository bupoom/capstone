#!/usr/bin/env bash
# Run the smoke-test Pods on the agent node and verify Prometheus sees them.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

exec python3 "${CLUSTER_DIR}/smoke.py"
