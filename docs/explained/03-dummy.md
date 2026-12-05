# ส่วนที่ 3: workload dummy

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

[← ส่วนที่ 2](02-code.md) · ถัดไป: [ส่วนที่ 4 Config ทุกค่า →](04-config.md)

ไฟล์: `workloads/dummy/stress.py`, `workloads/dummy/Dockerfile`, `workloads/dummy/.dockerignore`, `workloads/dummy/README.md`
(และ test: `tests/test_stress_args.py`)

---

## 3.1 มีไว้ทำไม

dummy คือ **"พ่อครัวหุ่นยนต์"** ที่ใช้ทรัพยากร **ตามที่สั่งเป๊ะ ๆ**: "ใช้ RAM 200 MiB, ใช้ CPU 10 วินาที, ค้างไว้ 20 วินาที"
เพราะเรารู้คำตอบล่วงหน้า จึงเอาไปตรวจได้ว่า:
- Kubernetes บังคับ limit จริงไหม (เกิน RAM ต้องโดนฆ่า, CPU ถูกจำกัดต้องช้าลง)
- Prometheus วัดได้ใกล้เคียงความจริงแค่ไหน (เทียบตัวเลขที่ dummy วัดเองกับที่ Prometheus เห็น)

นี่คือเหตุผลที่ phase 0 ต้องมี dummy ก่อน workload จริง: ถ้าเครื่องมือวัดผิด ผลจาก workload จริงก็เชื่อไม่ได้
(`workloads/dummy/README.md:3-5`)

---

## 3.2 ทำงานอย่างไร (`stress.py`)

ทำงาน 3 ช่วงตามลำดับ (docstring บรรทัด 4-9):

```mermaid
flowchart LR
    A["เริ่ม<br/>parse argument"] --> B["1. memory<br/>จอง --mem-mb MiB<br/>(ค่อย ๆ เพิ่มใน --ramp-seconds)"]
    B --> C["2. cpu<br/>เผา CPU --cpu-seconds<br/>แบ่งให้ --cpu-workers โปรเซส"]
    C --> D["3. hold<br/>นอนรอ --hold-seconds<br/>(RAM ยังจองอยู่)"]
    D --> E["พิมพ์ JSON 1 บรรทัด<br/>แล้วจบ"]
    B -. "โดน SIGTERM" .-> E
    C -. "โดน SIGTERM" .-> E
    B -. "โดน SIGKILL (OOM)" .-> X["ตายทันที<br/>ไม่พิมพ์อะไร"]
```

### argument (บรรทัด 50-62)
| argument | ชนิด/ตัวตรวจ | ค่าเริ่มต้น | ความหมาย |
|---|---|---|---|
| `--mem-mb N` | `_non_negative_int` (29-33) | 0 | จอง N MiB และเขียนลงทุก page |
| `--cpu-seconds S` | `_non_negative_float` (36-40) | 0.0 | เวลา CPU รวม (ไม่ใช่เวลานาฬิกา) |
| `--cpu-workers N` | `_positive_int` (43-47) | 1 | จำนวนโปรเซสที่เผา CPU พร้อมกัน แต่ละตัวเผา `S/N` |
| `--hold-seconds S` | `_non_negative_float` | 0.0 | ค้าง RAM ไว้อีก S วินาทีหลังช่วง CPU |
| `--ramp-seconds S` | `_non_negative_float` | 0.0 | ค่อย ๆ เพิ่ม RAM ให้ถึงเป้าใน S วินาที (0 = ทันที) |

- ตัวตรวจคืนค่า หรือโยน `argparse.ArgumentTypeError` → argparse พิมพ์ error และจบด้วย exit code 2 (test ใน `tests/test_stress_args.py:30-43`)
- `_non_negative_float` เขียน `if not number >= 0` (38) แทน `if number < 0` เพื่อ **กัน `nan`** ด้วย: `nan >= 0` เป็นเท็จ และ `nan < 0` ก็เป็นเท็จ — ถ้าเขียนแบบหลัง `nan` จะหลุดผ่าน

### ช่วงที่ 1: จอง RAM — `allocate_memory` (69-83)
```python
def allocate_memory(mem_mb: int, ramp_seconds: float) -> list[bytearray]:
    chunks: list[bytearray] = []
    touch = b"\x01" * (MIB // PAGE_SIZE)          # 72: byte ละ 1 ตัวต่อ page (1 MiB / 4 KiB = 256 ตัว)
    start = time.monotonic()                       # 73: นาฬิกาที่เดินหน้าอย่างเดียว (ไม่โดนปรับเวลาเครื่อง)
    for index in range(mem_mb):                    # 74: ทีละ 1 MiB
        chunk = bytearray(MIB)                     # 75: ขอพื้นที่ 1 MiB
        chunk[::PAGE_SIZE] = touch                 # 76: เขียน 1 byte ทุก ๆ 4096 byte = แตะทุก page
        chunks.append(chunk)                       # 77: เก็บไว้ไม่ให้ถูกคืน
        if ramp_seconds > 0:                       # 78-82: ถ้าค่อย ๆ เพิ่ม
            due = start + ramp_seconds * (index + 1) / mem_mb   # เวลาที่ chunk นี้ "ควร" เสร็จ
            delay = due - time.monotonic()
            if delay > 0:
                time.sleep(delay)                  # เร็วเกิน → รอ
    return chunks
```
- **ทำไมต้องเขียนทุก page (บรรทัด 76)?** Linux ใช้ "lazy allocation": ขอ RAM ไปแล้วถ้ายังไม่เขียน kernel ยังไม่ให้ RAM จริง → ตัวเลขการใช้ RAM จะไม่ขึ้น
  การเขียนอย่างน้อย 1 byte ต่อ page บังคับให้ kernel ให้ RAM จริง (comment บรรทัด 76; `README.md:11`)
- `chunk[::PAGE_SIZE]` = slice ทุก ๆ PAGE_SIZE ตัว — มีความยาวเท่ากับ `touch` พอดี
- ตัวอย่าง `--mem-mb 512 --ramp-seconds 60`: chunk ที่ i ควรเสร็จที่วินาที `60 × (i+1)/512` → ได้ ~8.5 MiB/วินาที → ข้าม 256 MiB ราววินาทีที่ 30

### ช่วงที่ 2: เผา CPU — `burn_cpu` + `_burn` (86-107)
```python
def _burn(cpu_seconds: float) -> None:
    deadline = time.process_time() + cpu_seconds   # 87: process_time = เวลา CPU ที่โปรเซสนี้ใช้ (ไม่นับตอนโดนหยุด)
    while time.process_time() < deadline:          # 88
        for _ in range(10_000):                    # 89-90: วนเปล่า ๆ 10,000 รอบ แล้วค่อยเช็กเวลา (ลดภาระการเช็ก)
            pass

def burn_cpu(cpu_seconds: float, workers: int) -> None:
    if cpu_seconds <= 0: return                                         # 95-96
    context = multiprocessing.get_context("fork")                       # 99: สร้างโปรเซสลูกด้วยการ fork
    processes = [context.Process(target=_burn, args=(cpu_seconds / workers,)) for _ in range(workers)]  # 100
    for process in processes: process.start()                           # 101-102: เริ่มทุกตัว
    for process in processes: process.join()                            # 103-104: รอทุกตัวจบ
    failed = [p.exitcode for p in processes if p.exitcode != 0]         # 105
    if failed: raise RuntimeError(...)                                  # 106-107
```
- **CPU time ≠ wall time:** ถ้า limit CPU = 500m (ครึ่ง core) การเผา 10 CPU-วินาที ใช้เวลาจริง ~20 วินาที (`README.md:20-21`)
  เพราะ `process_time` ไม่เดินขณะ kernel หยุดโปรเซส (throttle) → นี่คือกลไกที่ทำให้เคส `throttle` ใน smoke test ใช้ ~30s
- **ทำไม fork?** โปรเซสลูกที่ fork จะ "แชร์" หน้า RAM ของแม่แบบ copy-on-write และไม่เขียนทับ → ช่วง CPU ไม่ทำให้ RAM เพิ่ม (comment 97-98)
- **ทำไมหลายโปรเซส ไม่ใช่ thread?** Python มี GIL ทำให้ thread รันโค้ด Python พร้อมกันได้ทีละตัว → ต้องใช้โปรเซสถึงจะใช้หลาย core ได้จริง

### ช่วงที่ 3: hold (main บรรทัด 132-133) — `time.sleep(hold_seconds)` ขณะยังถือ `memory` อยู่

### วัด peak memory — `read_peak_memory` (110-117)
```python
def read_peak_memory(cgroup_file: Path = CGROUP_MEMORY_PEAK) -> tuple[int, str]:
    try:
        return int(cgroup_file.read_text().strip()), "cgroup.memory.peak"            # 113: อ่าน /sys/fs/cgroup/memory.peak
    except (OSError, ValueError):
        own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss                      # 115: RAM สูงสุดของตัวเอง
        children = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss             # 116: ของลูกที่จบแล้ว
        return max(own, children) * 1024, "getrusage.ru_maxrss"                       # 117: ru_maxrss หน่วย KiB บน Linux
```
- ใน container `/sys/fs/cgroup/memory.peak` = ค่าสูงสุดที่ kernel จดไว้ของ **container นั้นทั้งหมด** (รวม Python interpreter ~18 MiB) — แม่นที่สุด
- รันนอก container ไฟล์นั้นเป็นของ cgroup อื่นที่ไม่ใช่โปรเซสนี้คนเดียว → อย่าเชื่อตัวเลข (`workloads/dummy/README.md:32-36`)

### `main` (124-151) + การจัดการสัญญาณ
```python
args = parse_args(argv)                        # 125
signal.signal(signal.SIGTERM, _terminate)      # 126: เมื่อถูกขอให้หยุด (SIGTERM) → เรียก _terminate
start = time.monotonic(); completed = False
try:
    memory = allocate_memory(...)              # 130
    burn_cpu(...)                              # 131
    if args.hold_seconds > 0: time.sleep(...)  # 132-133
    del memory                                 # 134
    completed = True                           # 135
finally:                                       # 136: ทำเสมอ แม้มี exception หรือ SystemExit
    peak_bytes, peak_source = read_peak_memory()
    print(json.dumps({...}), flush=True)       # 138-150: JSON 1 บรรทัด
return 0
```
- `_terminate` (120-121) โยน `SystemExit(128 + signum)` → ทำให้บล็อก `finally` ทำงาน → ยังพิมพ์ JSON ได้ (`completed: false`) แล้วจบด้วยรหัส 143 (128+15)
- **SIGKILL** (ที่ kernel ใช้ตอน OOM) ดักไม่ได้ → ไม่มี JSON เลย (`README.md:25-26`) → `smoke.py` จึงไม่บังคับ JSON สำหรับเคส oom (`cluster/smoke.py:134`)

**ตัวอย่าง output** (`workloads/dummy/README.md:29`):
```json
{"requested": {"mem_mb": 200, "cpu_seconds": 10.0, "cpu_workers": 1, "hold_seconds": 20.0, "ramp_seconds": 0.0}, "completed": true, "wall_seconds": 30.1, "peak_memory_bytes": 230162432, "peak_memory_source": "cgroup.memory.peak"}
```
(230162432 byte ≈ 219.5 MiB = 200 MiB ที่สั่ง + ~18 MiB ของ Python + อื่น ๆ)

---

## 3.3 ถูกสร้างเป็น image อย่างไร (`Dockerfile`, `.dockerignore`)

```dockerfile
ARG PYTHON_BASE_IMAGE                     # 3: รับค่าจาก --build-arg (ตั้งใจไม่มีค่าเริ่มต้น → ต้องส่งจาก build-dummy.sh)
FROM ${PYTHON_BASE_IMAGE}                 # 4: เริ่มจาก python:3.14.8-slim-bookworm
ENV PYTHONUNBUFFERED=1 \                  # 6: พิมพ์ออกทันทีไม่พักไว้ใน buffer (log ไม่หายถ้าโดนฆ่า)
    PYTHONDONTWRITEBYTECODE=1             # 7: ไม่สร้างไฟล์ .pyc
RUN groupadd --gid 10001 stress \         # 9-10: สร้างกลุ่มและผู้ใช้ "stress" (uid/gid 10001) ไม่มี home ไม่มี shell login
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin stress
WORKDIR /app                              # 12: โฟลเดอร์ทำงาน
COPY stress.py /app/stress.py             # 13: คัดลอกโปรแกรมเข้า image
USER 10001:10001                          # 15: รันด้วยผู้ใช้ไม่ใช่ root (ปลอดภัยกว่า)
ENTRYPOINT ["python", "/app/stress.py"]   # 16: คำสั่งเริ่มต้น; argument ของ Pod (args:) จะต่อท้าย
```

**`.dockerignore`**: `*` แล้ว `!stress.py` = ส่งเข้า build context แค่ `stress.py` ไฟล์เดียว (build เร็ว, ไม่มีของหลุดเข้า image)

---

## 3.4 ถูก build / deploy / เรียกใช้จากไหน

| ขั้น | ที่ไหน | ทำอะไร |
|---|---|---|
| build | `cluster/build-dummy.sh:8-11` | `docker build --build-arg PYTHON_BASE_IMAGE=... --tag capstone/dummy-stress:0.1.0 workloads/dummy` |
| deploy เข้า node | `cluster/build-dummy.sh:14` | `k3d image import` (ไม่ผ่าน registry) |
| ตรวจ | `cluster/build-dummy.sh:17-23` | `crictl images` บน agent |
| เรียกใช้ | `cluster/smoke.py:63-84, 199-200` | สร้าง Pod `image: $DUMMY_IMAGE`, `imagePullPolicy: Never`, `args: case.args` |
| อ่านผล | `cluster/smoke.py:129-135` | `kubectl logs` บรรทัดสุดท้าย → `peak_memory_bytes`, `wall_seconds` |
| test | `tests/test_stress_args.py` | import `stress` ตรง ๆ ทดสอบ argument และ `read_peak_memory` |
| รันเองด้วยมือ | `workloads/dummy/README.md:42` | `docker run --rm --memory 256m capstone/dummy-stress:0.1.0 --mem-mb 150 --cpu-seconds 2` |

ชื่อ image มาจาก `DUMMY_IMAGE` (`config/cluster.env.example:48`), base image จาก `PYTHON_BASE_IMAGE` (`cluster/versions.env:12`)

---

## 3.5 ระบบหลักโต้ตอบกับ dummy อย่างไร

```mermaid
sequenceDiagram
    participant S as smoke.py
    participant K as Kubernetes API
    participant Kl as kubelet (agent)
    participant D as stress.py (container)
    participant C as cAdvisor
    participant P as Prometheus

    S->>K: kubectl apply Pod (args, limits)
    K->>Kl: วาง Pod บน agent
    Kl->>D: สร้าง container (cgroup ตาม limits) รัน python /app/stress.py args
    loop ทุก ~5s
        C->>D: อ่านตัวเลข cgroup (RAM, CPU, throttling)
        P->>C: scrape /metrics/cadvisor
    end
    D-->>D: memory → cpu → hold
    D->>Kl: พิมพ์ JSON ลง stdout แล้วจบ (exit 0)
    Note over D,Kl: เคส oom: kernel ส่ง SIGKILL → OOMKilled ไม่มี JSON
    S->>K: kubectl get pod (phase, reason, nodeName)
    S->>K: kubectl logs (JSON บรรทัดสุดท้าย)
    S->>P: PromQL max_over_time(...working_set...)
    S->>K: kubectl delete pod
```

**สรุปการโต้ตอบ:** ระบบไม่ได้ "คุย" กับ dummy โดยตรง — สื่อสารผ่าน 3 ช่องทาง:
1. **ขาเข้า:** argument ของ command line (`args:` ใน Pod)
2. **ขาออก:** JSON บรรทัดเดียวทาง stdout (อ่านผ่าน `kubectl logs`) และ exit code/สถานะการจบของ container
3. **วัดจากภายนอก:** cAdvisor อ่าน cgroup ของ container → Prometheus

---

## อ่านต่อ (เอกสารทางการ)

- Dockerfile reference: <https://docs.docker.com/reference/dockerfile/> · .dockerignore: <https://docs.docker.com/build/concepts/context/#dockerignore-files>
- Linux cgroup v2 (memory.peak): <https://docs.kernel.org/admin-guide/cgroup-v2.html>
- Python `multiprocessing`: <https://docs.python.org/3/library/multiprocessing.html> · `resource`: <https://docs.python.org/3/library/resource.html> · `signal`: <https://docs.python.org/3/library/signal.html> · `time.process_time`: <https://docs.python.org/3/library/time.html#time.process_time>
- Kubernetes: Assign memory resources: <https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/> · CPU: <https://kubernetes.io/docs/tasks/configure-pod-container/assign-cpu-resource/>

---

**สรุปส่วนที่ 3:** อธิบาย dummy: เหตุผลที่มี, 3 ช่วงการทำงาน, เทคนิคแตะทุก page/วัด CPU time/fork, การวัด peak memory,
การจัดการ SIGTERM/SIGKILL, Dockerfile และเส้นทาง build → import → Pod → log → Prometheus
**ส่วนต่อไป:** [ส่วนที่ 4 — Config ทุกค่า](04-config.md)
