# Dummy workload (`stress.py`)

A run-to-completion workload whose resource usage is known in advance. It is
used to check that the cluster and the monitoring stack measure what we think
they measure. Standard library only.

## Arguments

| Argument | Default | Meaning |
|---|---|---|
| `--mem-mb N` | 0 | Allocate N MiB and write to every page, so RSS really grows. |
| `--ramp-seconds S` | 0 | Grow memory linearly to `--mem-mb` over S seconds (0 = at once). |
| `--cpu-seconds S` | 0 | Total CPU time to burn, summed over all workers. |
| `--cpu-workers N` | 1 | Number of busy-loop processes; each burns `cpu-seconds / N`. |
| `--hold-seconds S` | 0 | Keep the memory allocated for S more seconds after the CPU phase. |

Phases run in this order: memory (with ramp) → CPU → hold. Memory stays
allocated until the end.

`--cpu-seconds` is CPU time, not wall time: under a CPU limit of 500m,
`--cpu-seconds 10 --cpu-workers 1` takes about 20 s of wall time.

## Output

One JSON line on exit (also on SIGTERM; not on SIGKILL, so an OOM-killed run
prints nothing):

```json
{"requested": {"mem_mb": 200, "cpu_seconds": 10.0, "cpu_workers": 1, "hold_seconds": 20.0, "ramp_seconds": 0.0}, "completed": true, "wall_seconds": 30.1, "peak_memory_bytes": 230162432, "peak_memory_source": "cgroup.memory.peak"}
```

`peak_memory_bytes` comes from `/sys/fs/cgroup/memory.peak` when that file
exists, otherwise from `getrusage` (`ru_maxrss`). Inside a container the cgroup
file covers exactly the container (interpreter included, ~18 MiB). Run directly
on a host it is whatever cgroup is mounted at `/sys/fs/cgroup`, which is not
this process alone, so only trust the number from containerised runs.

## Build and run

```bash
make build-dummy     # build + import into the k3d cluster
docker run --rm --memory 256m capstone/dummy-stress:0.1.0 --mem-mb 150 --cpu-seconds 2
```

The image name is `DUMMY_IMAGE` in `cluster/cluster.env`; the base image is
`PYTHON_BASE_IMAGE` in `cluster/versions.env`. The container runs as the
non-root user `10001`.
