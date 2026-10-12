#!/usr/bin/env python3
"""Dummy batch workload with a known, configurable resource footprint.

Phases, in order:
  1. memory: allocate --mem-mb MiB (linearly over --ramp-seconds), writing to
     every page so the memory is really resident;
  2. cpu: burn --cpu-seconds of CPU time in total, split evenly across
     --cpu-workers processes (memory stays allocated);
  3. hold: sleep --hold-seconds with the memory still allocated.

On exit it prints one JSON line with the requested values, the wall time and
the self-measured peak memory. Standard library only.
"""

import argparse
import json
import multiprocessing
import resource
import signal
import sys
import time
from pathlib import Path

MIB = 1024 * 1024
PAGE_SIZE = resource.getpagesize()
CGROUP_MEMORY_PEAK = Path("/sys/fs/cgroup/memory.peak")


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError(f"must be >= 0, got {value}")
    return number


def _non_negative_float(value: str) -> float:
    number = float(value)
    if not number >= 0:
        raise argparse.ArgumentTypeError(f"must be >= 0, got {value}")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {value}")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mem-mb", type=_non_negative_int, default=0,
                        help="memory to allocate and touch, in MiB (default: 0)")
    parser.add_argument("--cpu-seconds", type=_non_negative_float, default=0.0,
                        help="total CPU time to burn across all workers (default: 0)")
    parser.add_argument("--cpu-workers", type=_positive_int, default=1,
                        help="number of busy-loop processes (default: 1)")
    parser.add_argument("--hold-seconds", type=_non_negative_float, default=0.0,
                        help="time to keep the memory allocated after the CPU phase (default: 0)")
    parser.add_argument("--ramp-seconds", type=_non_negative_float, default=0.0,
                        help="time over which memory grows linearly to --mem-mb (default: 0)")
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def allocate_memory(mem_mb: int, ramp_seconds: float) -> list[bytearray]:
    """Allocate mem_mb MiB in 1 MiB chunks and write to every page of each."""
    chunks: list[bytearray] = []
    touch = b"\x01" * (MIB // PAGE_SIZE)
    start = time.monotonic()
    for index in range(mem_mb):
        chunk = bytearray(MIB)
        chunk[::PAGE_SIZE] = touch  # one write per page defeats lazy allocation
        chunks.append(chunk)
        if ramp_seconds > 0:
            due = start + ramp_seconds * (index + 1) / mem_mb
            delay = due - time.monotonic()
            if delay > 0:
                time.sleep(delay)
    return chunks


def _burn(cpu_seconds: float) -> None:
    deadline = time.process_time() + cpu_seconds
    while time.process_time() < deadline:
        for _ in range(10_000):
            pass


def burn_cpu(cpu_seconds: float, workers: int) -> None:
    """Burn cpu_seconds of CPU time in total, split evenly across workers."""
    if cpu_seconds <= 0:
        return
    # fork: workers share the parent's pages copy-on-write and never write to
    # them, so the CPU phase does not change the memory footprint.
    context = multiprocessing.get_context("fork")
    processes = [context.Process(target=_burn, args=(cpu_seconds / workers,)) for _ in range(workers)]
    for process in processes:
        process.start()
    for process in processes:
        process.join()
    failed = [p.exitcode for p in processes if p.exitcode != 0]
    if failed:
        raise RuntimeError(f"CPU worker(s) exited with {failed}")


def read_peak_memory(cgroup_file: Path = CGROUP_MEMORY_PEAK) -> tuple[int, str]:
    """Return (peak bytes, source). Prefers the cgroup v2 high-water mark."""
    try:
        return int(cgroup_file.read_text().strip()), "cgroup.memory.peak"
    except (OSError, ValueError):
        own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        return max(own, children) * 1024, "getrusage.ru_maxrss"  # ru_maxrss is KiB on Linux


def _terminate(signum: int, _frame: object) -> None:
    raise SystemExit(128 + signum)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    signal.signal(signal.SIGTERM, _terminate)
    start = time.monotonic()
    completed = False
    try:
        memory = allocate_memory(args.mem_mb, args.ramp_seconds)
        burn_cpu(args.cpu_seconds, args.cpu_workers)
        if args.hold_seconds > 0:
            time.sleep(args.hold_seconds)
        del memory
        completed = True
    finally:
        peak_bytes, peak_source = read_peak_memory()
        print(json.dumps({
            "requested": {
                "mem_mb": args.mem_mb,
                "cpu_seconds": args.cpu_seconds,
                "cpu_workers": args.cpu_workers,
                "hold_seconds": args.hold_seconds,
                "ramp_seconds": args.ramp_seconds,
            },
            "completed": completed,
            "wall_seconds": round(time.monotonic() - start, 3),
            "peak_memory_bytes": peak_bytes,
            "peak_memory_source": peak_source,
        }), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
