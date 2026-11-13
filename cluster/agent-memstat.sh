#!/usr/bin/env bash
# cluster/agent-memstat.sh <run-id> [interval-seconds]
# Samples the agent node container's cgroup (memory.stat, memory.current, memory.events) every
# few seconds (default 5) into runs/<run-id>/agent_memstat.jsonl, until the run's tasks.jsonl
# stops being rewritten for good (run.json gets "finished") or you press Ctrl-C. Reads through
# `docker exec` on the node container; no sudo.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
run="${1:-}"; every="${2:-5}"
[[ -n "${run}" ]] || die "usage: cluster/agent-memstat.sh <run-id> [interval-seconds]"
dir="${ROOT_DIR}/runs/${run}"
[[ -d "${dir}" ]] || die "no such run: runs/${run}"
node="k3d-${CLUSTER_NAME:-capstone}-agent-0"
out="${dir}/agent_memstat.jsonl"
while true; do
  docker exec "${node}" sh -c 'cat /sys/fs/cgroup/memory.stat; echo "current $(cat /sys/fs/cgroup/memory.current)"; sed "s/^/ev_/" /sys/fs/cgroup/memory.events' \
    | awk -v t="$(date -u +%FT%TZ)" 'BEGIN{printf "{\"at\":\"%s\"", t} {printf ",\"%s\":%s", $1, $2} END{print "}"}' >> "${out}"
  if grep -Eq "\"finished_at\": *\"" "${dir}/run.json" 2>/dev/null; then break; fi
  sleep "${every}"
done
