"""The POSIX-sh wrapper, run against a fake cgroup directory (no container needed)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scaler.measurement import parse_wrapper_output

WRAPPER = Path(__file__).resolve().parent.parent / "src" / "scaler" / "measure.sh"
# dash is what the workload images have; fall back to bash in POSIX mode if absent.
SHELLS = [s for s in (["dash"] if shutil.which("dash") else []) + [["bash", "--posix"]]]


def fake_cgroup(tmp_path: Path, *, anon: int = 123456, oom_kill: int = 0, memory_max: str = "268435456",
                with_peak: bool = True, with_io: bool = True) -> Path:
    cg = tmp_path / "cg"
    cg.mkdir()
    (cg / "memory.stat").write_text(f"anon {anon}\nfile 999\nkernel 5\npgmajfault 7\n"
                                    "workingset_refault_file 11\n")
    if with_io:
        (cg / "io.stat").write_text("8:0 rbytes=1000 wbytes=5 rios=3 wios=1 dbytes=0 dios=0\n"
                                    "259:0 rbytes=234 wbytes=0 rios=1 wios=0 dbytes=0 dios=0\n")
    (cg / "memory.events").write_text(f"low 0\nhigh 0\nmax 2\noom {oom_kill}\noom_kill {oom_kill}\n")
    (cg / "memory.max").write_text(memory_max + "\n")
    if with_peak:
        (cg / "memory.peak").write_text("2000000\n")
    (cg / "memory.swap.peak").write_text("0\n")
    (cg / "cpu.stat").write_text("usage_usec 1500000\nuser_usec 1000000\nsystem_usec 500000\n"
                                 "nr_periods 10\nnr_throttled 3\nthrottled_usec 4000\n")
    return cg


def run_wrapper(shell, cg: Path, *cmd: str, step: int = 1 << 30) -> subprocess.CompletedProcess:
    shell = [shell] if isinstance(shell, str) else shell
    env = {"PATH": "/usr/bin:/bin", "CAPSTONE_CGROUP_DIR": str(cg), "CAPSTONE_SAMPLE_SECONDS": "0.05",
           "CAPSTONE_PEAK_STEP_BYTES": str(step)}
    return subprocess.run([*shell, str(WRAPPER), *cmd], capture_output=True, text=True, env=env,
                          timeout=30, check=False)


@pytest.mark.parametrize("shell", SHELLS)
def test_success_line_and_exit_code(tmp_path, shell):
    cg = fake_cgroup(tmp_path)
    r = run_wrapper(shell, cg, "--", "sh", "-c", "echo hello; sleep 0.2")
    assert r.returncode == 0
    out = parse_wrapper_output(r.stdout)
    assert out.final is not None
    f = out.final
    assert f["version"] == 1 and f["exit_code"] == 0
    assert f["anon_peak_bytes"] == 123456
    assert f["memory_peak_bytes"] == 2000000 and f["memory_max"] == 268435456
    assert (f["oom"], f["oom_kill"], f["swap_peak_bytes"]) == (0, 0, 0)
    cpu = (f["usage_usec"], f["nr_periods"], f["nr_throttled"], f["throttled_usec"])
    assert cpu == (1500000, 10, 3, 4000)
    assert f["samples"] >= 1 and f["wall_ns"] > 0
    assert "hello" in r.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_exit_code_passthrough_and_oom_kill(tmp_path, shell):
    cg = fake_cgroup(tmp_path, oom_kill=1)
    r = run_wrapper(shell, cg, "--", "sh", "-c", "exit 3")
    assert r.returncode == 3
    f = parse_wrapper_output(r.stdout).final
    assert f["exit_code"] == 3 and f["oom_kill"] == 1


@pytest.mark.parametrize("shell", SHELLS)
def test_missing_files_give_null_and_unlimited_max_is_string(tmp_path, shell):
    cg = fake_cgroup(tmp_path, memory_max="max", with_peak=False)
    r = run_wrapper(shell, cg, "--", "true")
    f = parse_wrapper_output(r.stdout).final
    assert f["memory_peak_bytes"] is None
    assert f["memory_max"] == "max"


@pytest.mark.parametrize("shell", SHELLS)
def test_progress_lines_when_peak_grows(tmp_path, shell):
    cg = fake_cgroup(tmp_path, anon=50 * 2**20)
    r = run_wrapper(shell, cg, "--", "sleep", "0.3", step=16 * 2**20)
    peaks = [json.loads(line.split(" ", 1)[1]) for line in r.stdout.splitlines()
             if line.startswith("CAPSTONE_PEAK ")]
    assert peaks and peaks[0]["anon_bytes"] == 50 * 2**20
    assert parse_wrapper_output(r.stdout).progress_anon_max == 50 * 2**20


@pytest.mark.parametrize("shell", SHELLS)
def test_no_command_is_an_error(tmp_path, shell):
    r = run_wrapper(shell, fake_cgroup(tmp_path), "--")
    assert r.returncode == 2
    assert "CAPSTONE_MEASURE" not in r.stdout


def test_wrapper_survives_kubelet_env_expansion():
    # The script travels in an env var value; the kubelet turns "$$" into "$" there.
    assert "$$" not in WRAPPER.read_text()


def test_wrapper_has_no_obvious_bashisms():
    text = WRAPPER.read_text()
    for bashism in ("[[", "$(( ", "function ", "local ", "<<<", "${BASH", "declare ", "+=("):
        assert bashism not in text, bashism


@pytest.mark.parametrize("shell", SHELLS)
def test_io_and_residency_counters(tmp_path, shell):
    r = run_wrapper(shell, fake_cgroup(tmp_path), "--", "true")
    f = parse_wrapper_output(r.stdout).final
    assert (f["io_rbytes"], f["pgmajfault"], f["workingset_refault_file"]) == (1234, 7, 11)


@pytest.mark.parametrize("shell", SHELLS)
def test_io_counters_are_null_when_the_kernel_does_not_expose_them(tmp_path, shell):
    cg = fake_cgroup(tmp_path, with_io=False)
    (cg / "memory.stat").write_text("anon 5\n")
    f = parse_wrapper_output(run_wrapper(shell, cg, "--", "true").stdout).final
    assert (f["io_rbytes"], f["pgmajfault"], f["workingset_refault_file"]) == (None, None, None)
