#!/usr/bin/env bash
# Print Capacity and Allocatable (CPU, memory) for every node.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
require_cluster

k get nodes -o json | python3 "${CLUSTER_DIR}/node_report.py"
