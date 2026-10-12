#!/usr/bin/env bash
# Write a JSON description of the host and cluster to the given path.
# Every run stores this so results from different hosts are never mixed.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[[ $# -eq 1 ]] || die "usage: $(basename "$0") <output.json>"
out="$1"
mkdir -p "$(dirname "${out}")"

tmp="$(mktemp "${out}.XXXXXX")"
trap 'rm -f "${tmp}"' EXIT
python3 "${CLUSTER_DIR}/host_spec.py" > "${tmp}"
mv "${tmp}" "${out}"
trap - EXIT
log "wrote ${out}"
