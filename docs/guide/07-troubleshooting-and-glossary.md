# 07 — แก้ปัญหา ข้อจำกัด และอภิธานศัพท์

อ่านไฟล์นี้เมื่อ... มี error, ต้องรู้ว่าระบบทำอะไรไม่ได้ หรือเจอคำที่ไม่เข้าใจ

[← 06](06-train-and-predict.md) · [ภาพรวม](README.md)

## ปัญหาที่พบได้

คำสั่งสั้น ๆ ที่อ้างในตาราง (เช่น `make up`, `make build`) มีป้ายตาม [ตารางคำสั่งใน 04](04-run-and-monitor.md)
`scaler.spec check` = `[รันตรวจแล้ว]` · `docker run --security-opt ...` = `[อ้างจากโค้ด ยังไม่ได้รัน]`

| อาการ | สาเหตุ → ตรวจ/แก้ |
|---|---|
| `GRAFANA_ADMIN_PASSWORD is empty` | ตั้งค่าใน `cluster/cluster.env` |
| `<VAR> is not set. Set it in cluster/cluster.env` | `cluster.env` เก่าขาด key → เทียบกับ `config/cluster.env.example` |
| `not enough memory` / `Docker Engine is not reachable` / `cgroup` | [02](02-install.md) |
| `cluster 'capstone' does not exist` / `is not reachable` | `make up` (start cluster ที่หยุดอยู่ด้วย) |
| `missing .venv/bin/python` | `make venv` |
| `fix workloads/<name>/workflow.yaml first` / `invalid workflow spec` | อ่านรายการปัญหา ตรวจด้วย `scaler.spec check` ([03](03-workloads.md)) |
| `not enough disk on k3d-capstone-agent-0` | เพิ่มพื้นที่ดิสก์ของ Docker |
| `make up` ค้าง/ fail ที่ target หรือ Grafana | ดู `kubectl get pods` ใน `monitoring`; เพิ่ม `WAIT_TIMEOUT_SECONDS`; Grafana ต้องมี limit 1Gi (ตั้งไว้แล้ว) |
| `agent ... cannot read /capstone-data` | ตรวจ `WORKLOAD_DATA_DIR`; mount ตั้งตอนสร้าง cluster จึงต้องสร้างใหม่ |
| Pod ขึ้น `ErrImageNeverPull` | image ยังไม่อยู่ใน agent → `make build WORKLOAD=<name>` |
| `no files match '...' under ...` | `INPUT` ผิดหรือยังไม่เตรียมข้อมูล; path เทียบกับโฟลเดอร์ volume และต้องใส่ quote |
| `unknown parameter` / `expected <section>.<key>=<value>` | เช่นต้องเป็น `engine.max_attempts=1` |
| `unknown strategy 'hpa'` | HPA-analog ยังไม่ implement |
| `missing environment: ... (start through 'make run')` | อย่าเรียก `python -m scaler run` ตรง ๆ |
| `warm-up needs ... MiB but only ...` | มี Pod ค้างกิน memory ของ agent หรือ agent เล็กไป → ดู Pod ใน `experiments` |
| `warm-up failed` / `timeout` | ดู `run.json` key `warmup` และฐานข้อมูล |
| task เป็น `unschedulable` | ขนาดที่ตัดสินใหญ่กว่าที่ว่างบน agent → ลด `na.memory` หรือดู Pod ค้าง |
| Predictive แล้ว OOM ครั้งแรก | ตั้ง `predictive.margin` ต่ำกว่า 200Mi (เช่น 64.2Mi) ไว้หรือไม่; 200Mi เองก็ยังไม่ validate |
| VPA ให้ 2560Mi ทุกงาน | ยังไม่ครบ `vpa.min_samples` (5) |
| `WARNING: Prometheus export failed` | ผลใน `attempts.jsonl` ยังใช้ได้; `metrics/` ของ run นั้นขาด |
| `run.json` ค้าง `status: running` | โปรเซสถูกฆ่า (ไม่ใช่ Ctrl-C) → ลบ Pod ที่ค้างตามคำสั่งข้างล่าง แล้วรันใหม่ |
| `make dataset` fail | [05](05-results.md) |
| `make ml`: `expected 60 succeeded rows` / `input file changed` | [06](06-train-and-predict.md) |
| SELinux + `docker run` เอง → `Permission denied` | เพิ่ม `--security-opt label=disable` เฉพาะ container ทดสอบ |
| ย้ายโฟลเดอร์รีโปแล้วใช้ไม่ได้ | [user-guide ข้อ 8](../user-guide.md) |

ดู Pod ที่ค้าง — `[รันตรวจแล้ว]`

```bash
kubectl --context k3d-capstone -n experiments get pods -L capstone/run-id
```

ลบ Pod ของ run หนึ่ง (**เก็บ log ก่อน** และแน่ใจว่า run นั้นไม่ได้ทำงานอยู่) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
kubectl --context k3d-capstone -n experiments delete pods -l capstone/run-id=<run-id>
```

## ข้อจำกัดของระบบ

- cluster เดียวบนเครื่องเดียว, agent node สำหรับทดลอง 1 node
- CPU ไม่ถูกแยกจาก host และ monitoring; ค่าเวลา/CPU มี noise
- k3d รายงาน memory ของ node เกินจริง ~2.4% (ชดเชยด้วย `AGENT_KUBE_RESERVED_MEMORY`) ([README](../../README.md))
- ทุก strategy ใช้ requests == limits, ปรับเฉพาะ memory (CPU คงที่ตาม workflow; NA override ได้)
- engine ทำงานเป็นรอบมี barrier (รอทุก Pod ในรอบจบ), รับงานตามลำดับ และหยุดรับเมื่อเจอชิ้นแรกที่ใส่ไม่ได้
- ประวัติของ VPA อยู่เฉพาะใน run เดียว
- resume run ที่ค้างไม่ได้; จัดการเฉพาะ Ctrl-C (SIGTERM/SIGKILL ไม่ได้จัดการ)
- anon peak เป็นขอบล่าง ไม่รวม shmem/kernel memory; Pod ที่อยู่สั้นกว่า ~10 s อาจไม่มี metrics
- check ของ dataset 3 ข้อใน spec ยังไม่ implement; acceptance หลายข้อยังไม่ตรวจ (เช่น forced-OOM) ([acceptance](../methodology/phase1-acceptance.md))
- เส้นทาง OOM/censoring ไม่มีแถวจาก collection run 1–3 (run predictive `20261204t211617z-d25a` มี OOM 2 ครั้ง)

## จุดที่ต่างจาก proposal

proposal ฉบับเต็ม**ไม่อยู่ในรีโป** (TODO(owner)) รายการนี้มาจาก [phase1.md](../prompts/phase1.md) และ [progress report ข้อ 6](../reports/progress-report-1.md)

| เรื่อง | ที่ทำจริง |
|---|---|
| Argo Workflows | **ไม่ใช้** เป็น engine/DAG ของเราที่สร้าง Pod ผ่าน Kubernetes API; `workflow.yaml` หน้าตาคล้ายแต่เป็น schema ของเรา |
| HPA/VPA | ไม่ใช้ของ Kubernetes จริง ทำเป็น analog ใน engine; HPA-analog **ยังไม่ implement** |
| requests/limits | เท่ากันเสมอ ต่างจาก VPA จริง |
| ค่าที่ใช้กำหนดขนาด | anon peak ไม่ใช่ `memory.peak` |
| CheckM2 | ใช้ `--lowmem` |
| SELinux | อาศัย k3d ที่รัน node แบบ privileged |
| ML | proof of concept; โมเดลที่ใช้จริงคือ linear หนึ่ง feature |

## อภิธานศัพท์

ศัพท์เฉพาะโปรเจกต์ (O#/F#, run/attempt, bin, copy bin, censored, `input_group` ฯลฯ): [docs/glossary.md](../glossary.md)

| คำ | ความหมาย |
|---|---|
| Pod / node / cluster / namespace | หน่วยที่รัน / เครื่อง / ชุดเครื่อง / กลุ่มของ object |
| requests / limits | ทรัพยากรที่จอง / เพดาน |
| Allocatable | ทรัพยากรของ node ที่ให้ Pod ใช้ได้ |
| QoS Guaranteed | ระดับของ Pod ที่ requests == limits |
| OOM / OOMKilled | ถูกฆ่าเพราะ memory เกิน limit |
| anon / page cache | memory ของโปรเซสเอง / cache ของไฟล์ใน RAM |
| engine / strategy | ตัวรันงานเป็นรอบ / ตัวตัดสินขนาด |
| admission / barrier | engine เลือกว่าชิ้นไหนได้รันในรอบ / รอทุกชิ้นจบก่อนรอบใหม่ |
| NA / VPA / HPA | ไม่ autoscale / ปรับขนาดต่อ Pod / ปรับจำนวน |
| warm-up | อ่านฐานข้อมูลเข้า cache ก่อนเริ่ม ให้ทุก run เริ่มเท่ากัน |
| smoke test | ทดสอบสั้น ๆ ว่าระบบพื้นฐานทำงาน |
