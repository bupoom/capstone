# 05 — ผลลัพธ์

อ่านไฟล์นี้เมื่อ... รันเสร็จแล้วต้องการเปิดผล สร้าง dataset หรือ `make dataset` ไม่ผ่าน

[← 04](04-run-and-monitor.md) · ถัดไป: [06 เทรนและทำนาย →](06-train-and-predict.md)

## ผลอยู่ที่ไหน

| ที่ | คืออะไร |
|---|---|
| `runs/<run-id>/` | ผลดิบของแต่ละ run (ไม่อยู่ใน git); run id = `<เวลา UTC>-<4 hex>` |
| `runs/datasets/` | dataset ที่รวมหลาย run (เกิดเมื่อใช้ `RUNS=`) |
| `runs/images/` | ตัวตนของ image ที่ import |
| `data/results/<run-id>/` | สำเนา dataset + `run.json` ของ 4 run หลัก ([README](../../data/results/README.md)) |

รายการ run — `[รันตรวจแล้ว]`

```bash
make runs
```

ตรวจสำเนาใน git — `[รันตรวจแล้ว]`

```bash
cd data/results && sha256sum -c SHA256SUMS; cd ../..
```

## ไฟล์ใน `runs/<run-id>/`

| ไฟล์ | คืออะไร |
|---|---|
| `run.json` | strategy, ค่าตั้ง, `params_overridden`, commit + dirty, image, host spec, warm-up, `status`, `summary` |
| `tasks.jsonl` | หนึ่งบรรทัดต่อ task: path, sha256, features, `input_group` |
| `decisions.jsonl` | `action`: `launched`, `deferred`, `unschedulable`, `failed_bump` พร้อม `reason` |
| `attempts.jsonl` | ข้อเท็จจริงดิบของแต่ละครั้งที่ลอง |
| `events.jsonl` | มีเฉพาะเมื่อพบ Evicted / MemoryPressure |
| `logs/` | log ของทุก Pod |
| `metrics/*.parquet`, `pods.parquet`, `export.json` | metrics จาก Prometheus |
| `dataset.parquet` / `.csv` / `.columns.csv` | ตารางผล และคำอธิบายทุกคอลัมน์ (หลัง `make dataset`) |
| `agent_memstat.jsonl` | มีเมื่อรัน `cluster/agent-memstat.sh` |

(**Parquet** = ไฟล์ตารางแบบ binary; **JSONL** = หนึ่ง JSON ต่อบรรทัด) smoke run ไม่มี `tasks.jsonl`/`decisions.jsonl`

## สร้าง dataset

หนึ่งแถว = หนึ่ง **attempt** (การลองหนึ่งครั้งของหนึ่ง task) ไม่ต้องมี cluster — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make dataset RUN=<run-id>                          # -> runs/<run-id>/dataset.*
make dataset RUNS="<id1> <id2>" OUT=compare        # -> runs/datasets/compare.* (ไม่ใส่ OUT = merged)
```

ควรเห็น: `wrote ...`, `rows:`, `per-status:`, `distinct input_groups:` และ null rate ต่อคอลัมน์ ·
ถ้าไม่ผ่าน: exit code ไม่ใช่ 0 พร้อม `ERROR:` และ**ไม่มีไฟล์ใหม่ถูกเขียน** (ไฟล์เก่ายังอยู่)

## เปิดดูด้วย pandas

เปิด Python ของโปรเจกต์ (`.venv/bin/python`) จาก root แล้ววาง snippet บนเครื่องที่ไม่มี `runs/`
ให้เปลี่ยน `runs/` เป็น `data/results/` — snippet `[รันตรวจแล้ว]`

```python
import pandas as pd

df = pd.read_parquet("runs/20261205t050833z-e777/dataset.parquet")
MiB = 2**20
print(df.groupby("status").size())

ok = df[df.status == "succeeded"]
over = (ok.applied_memory_bytes - ok.target_anon_peak_bytes) / MiB   # limit ที่ให้เกินใช้จริง
print(len(ok), over.mean(), over.min())

cols = ["task_id", "attempt", "pre_total_length", "applied_memory_bytes",
        "target_anon_peak_bytes", "diag_wall_seconds"]
print(df[cols].head())
```

สำหรับ run นี้ `over.mean()` ≈ 180.4 MiB

## ความหมายของคอลัมน์

| กลุ่ม | ความหมาย | ใช้เป็น input ของโมเดล |
|---|---|---|
| ไม่มี prefix | ตัวตนและการตัดสินใจ: `run_id`, `strategy`, `task_id`, `attempt`, `round`, `status`, `censored`, `input_group`, `decided_*`, `applied_*`, เวลา | ไม่ |
| `pre_*` | รู้**ก่อน**รัน (จาก `features.py`) | **ใช่ (กลุ่มเดียว)** |
| `target_*` | สิ่งที่อยากทำนาย | เป็นคำตอบ |
| `diag_*` | ค่าวินิจฉัยหลังรัน | ไม่ |
| `posthoc_*` | ผลลัพธ์ของตัวงาน (เช่น จำนวนโปรตีน) รู้หลังรัน เฉพาะแถวสำเร็จ | ไม่ |

คอลัมน์ที่ใช้บ่อย

| คอลัมน์ | ความหมาย / ข้อควรระวัง |
|---|---|
| `applied_memory_bytes` | memory limit ที่ Pod ได้จริง |
| `target_anon_peak_bytes` | **anon peak** (memory ที่โปรเซสใช้เอง ไม่รวม cache ไฟล์) สุ่มทุก 0.5 s จึงเป็นขอบล่าง; มีเฉพาะ `succeeded` |
| `target_censor_bound_bytes` | เฉพาะ `oom`: ความต้องการจริง ≥ ค่านี้ (**censored** = รู้แค่ขอบล่าง) |
| `diag_memory_peak_bytes` | `memory.peak` รวม page cache **ห้ามใช้กำหนดขนาด** |
| `diag_swap_peak_bytes` | ต้องเป็น 0 หรือ null |
| `diag_wall_seconds`, `diag_cpu_seconds` | เวลา; มี noise จาก CPU ที่ไม่ได้แยกและ cache |
| `diag_prom_*` | จาก Prometheus ใช้ตรวจคร่าว ๆ |
| `diag_manifest_*` | วิธีสร้าง generated bin |
| `input_group` | กลุ่มกัน data leakage (เริ่มต้น = sha256 ของไฟล์) |

ครบทุกคอลัมน์: `dataset.columns.csv`

## status

| `status` | ความหมาย | retry |
|---|---|---|
| `succeeded` | exit 0 | — |
| `oom` | `oom_kill > 0` หรือ `OOMKilled` | ใช่ ถ้ายังไม่ครบ `engine.max_attempts` |
| `evicted` | ถูกไล่ออกจาก node | ไม่ |
| `timeout` | เกิน deadline | ไม่ |
| `failed` | ล้มเหลวอื่น ๆ | ไม่ |
| `unschedulable` | ขนาดที่ขอใหญ่เกินที่ว่าง ไม่มี Pod | ไม่ |
| `skipped_upstream_failed` | งานก่อนหน้าใน DAG ไม่สำเร็จ ไม่มี Pod | ไม่ |

`task_status` และ `failure_reason` (`max_attempts`, `evicted`, `timeout`, `error`, `bump_exceeds_allocatable`)
ใส่เฉพาะแถว attempt สุดท้ายของ task · `run.json` มี `status` ของ run: `completed`, `failed`, `aborted`
หรือค้างที่ `running` ถ้าโปรเซสถูกฆ่า

## เมื่อ check ไม่ผ่าน

ข้อความมีรูปแบบ `<run-id>: N dataset check failure(s):` ตามด้วยรายการ (แสดงไม่เกิน 30) แต่ละบรรทัดบอก task, attempt และกฎ

| ข้อความ | ความหมาย / ดูตรงไหน |
|---|---|
| `tasks without rows: [...]` | run ไม่จบ (เช่น aborted) → รันใหม่ |
| `rows with a pod_uid (..) != launched decisions (..)` | จบกลางรอบ → เทียบ `decisions.jsonl` กับ `attempts.jsonl` |
| `swap peak ...` | งานถูก swap ค่า target เชื่อไม่ได้ |
| `pre_... is null` | `features.py` คืนค่าว่าง |
| `memory.max != applied memory limit` / `applied != decided memory` | Pod ไม่ได้ขนาดตามที่ตัดสิน |
| `target ... > memory.peak ...` | ค่าวัดขัดกันเอง → ดู log ของ Pod |
| `attempts [...] are not 1..n` / `row count ... !=` | ไฟล์ run ไม่ครบหรือถูกแก้ |
| `stored status ... != classify()` | ไฟล์ถูกแก้ หรือกฎในโค้ดเปลี่ยนหลังรัน |
| `no such run: ...` | พิมพ์ run id ผิด หรือไม่มี `run.json` |

**อย่าแก้ไฟล์ใน `runs/` เพื่อให้ผ่าน** รายการ check ครบ 18 ข้อ: [measurement.md ข้อ 6](../methodology/measurement.md)

สิ่งที่ `make dataset` **ยังไม่ตรวจ** (อยู่ใน spec แต่ยังไม่ implement): Evicted/MemoryPressure จาก `events.jsonl`,
ความสอดคล้องกับ Prometheus, คอลัมน์ feature เทียบ `FEATURE_NAMES` — ต้องดูเอง

## ผลที่บันทึกไว้
[collection run 1–3](../methodology/phase1-collection-results.md) · [Predictive vs NA](../reports/predictive-vs-na.md) (in-sample)
