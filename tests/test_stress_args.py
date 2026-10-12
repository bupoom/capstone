import pytest

import stress


def test_defaults():
    args = stress.parse_args([])
    assert args.mem_mb == 0
    assert args.cpu_seconds == 0.0
    assert args.cpu_workers == 1
    assert args.hold_seconds == 0.0
    assert args.ramp_seconds == 0.0


def test_all_arguments():
    args = stress.parse_args([
        "--mem-mb", "200",
        "--cpu-seconds", "10",
        "--cpu-workers", "2",
        "--hold-seconds", "1.5",
        "--ramp-seconds", "30",
    ])
    assert args.mem_mb == 200
    assert args.cpu_seconds == 10.0
    assert args.cpu_workers == 2
    assert args.hold_seconds == 1.5
    assert args.ramp_seconds == 30.0


@pytest.mark.parametrize("argv", [
    ["--mem-mb", "-1"],
    ["--mem-mb", "1.5"],
    ["--cpu-seconds", "-0.1"],
    ["--cpu-seconds", "nan"],
    ["--cpu-workers", "0"],
    ["--hold-seconds", "-1"],
    ["--ramp-seconds", "abc"],
    ["--unknown", "1"],
])
def test_invalid_arguments_are_rejected(argv):
    with pytest.raises(SystemExit) as excinfo:
        stress.parse_args(argv)
    assert excinfo.value.code == 2


def test_peak_memory_prefers_cgroup_file(tmp_path):
    peak_file = tmp_path / "memory.peak"
    peak_file.write_text("123456\n")
    assert stress.read_peak_memory(peak_file) == (123456, "cgroup.memory.peak")


def test_peak_memory_falls_back_to_getrusage(tmp_path):
    peak, source = stress.read_peak_memory(tmp_path / "missing")
    assert source == "getrusage.ru_maxrss"
    assert peak > 0
