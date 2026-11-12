"""Print Capacity/Allocatable per node from `kubectl get nodes -o json` on stdin.

For the agent node, also compare against the configured docker memory limit so
a missing kube-reserved / eviction threshold is obvious.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))  # stdlib-only module

from scaler.units import mib, parse_docker_memory, parse_memory  # noqa: E402


def main() -> int:
    nodes = json.load(sys.stdin)["items"]
    header = f"{'NODE':<28} {'CPU cap':>8} {'CPU alloc':>9} {'MEM capacity':>16} {'MEM allocatable':>16}"
    print(header)
    print("-" * len(header))
    for node in nodes:
        name = node["metadata"]["name"]
        cap, alloc = node["status"]["capacity"], node["status"]["allocatable"]
        print(
            f"{name:<28} {cap['cpu']:>8} {alloc['cpu']:>9} "
            f"{cap['memory']:>16} {alloc['memory']:>16}"
        )

    agent_name = os.environ.get("AGENT_NODE", "")
    agent = next((n for n in nodes if n["metadata"]["name"] == agent_name), None)
    if agent is None:
        print(f"ERROR: agent node {agent_name!r} not found", file=sys.stderr)
        return 1

    limit = parse_docker_memory(os.environ["AGENT_MEMORY"])
    reserved = parse_memory(os.environ["AGENT_KUBE_RESERVED_MEMORY"])
    eviction = parse_memory(os.environ["AGENT_EVICTION_HARD_MEMORY"])
    capacity = parse_memory(agent["status"]["capacity"]["memory"])
    allocatable = parse_memory(agent["status"]["allocatable"]["memory"])
    print()
    print(f"Agent memory check ({agent_name}):")
    print(f"  AGENT_MEMORY (docker limit)      {mib(limit):9.1f} MiB")
    print(
        f"  reported Capacity                {mib(capacity):9.1f} MiB "
        f"({(capacity / limit - 1) * 100:+.2f}% vs docker limit)"
    )
    print(f"  kube-reserved + eviction-hard    {mib(reserved + eviction):9.1f} MiB")
    print(f"  Capacity - Allocatable           {mib(capacity - allocatable):9.1f} MiB")
    print(f"  Allocatable                      {mib(allocatable):9.1f} MiB")
    print(f"  AGENT_MEMORY - Allocatable       {mib(limit - allocatable):9.1f} MiB")

    problems = []
    if abs((capacity - allocatable) - (reserved + eviction)) > 2**20:
        problems.append("Capacity - Allocatable does not match kube-reserved + eviction-hard")
    if allocatable >= limit:
        problems.append("Allocatable is not below AGENT_MEMORY")
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
