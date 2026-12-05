# 01 — แผนที่รีโป

อ่านไฟล์นี้เมื่อ... ต้องการรู้ว่าโค้ด ข้อมูล และเอกสารอยู่ตรงไหน

[← ภาพรวม](README.md) · ถัดไป: [02 ติดตั้ง →](02-install.md)

คำสั่งในคู่มือชุดนี้รันจาก root ของรีโป (เว้นแต่มี `cd`) และติดป้ายอย่างใดอย่างหนึ่ง
`[รันตรวจแล้ว]` = รันจริงตอนเขียนคู่มือ (2026-12-06) · `[อ้างจากโค้ด ยังไม่ได้รัน]` = อ่านจาก Makefile/สคริปต์

ดูรายการ make target (คำสั่งย่อใน `Makefile`) — `[รันตรวจแล้ว]`

```bash
make help
```

## โฟลเดอร์

| โฟลเดอร์ | มีไว้ทำอะไร | อยู่ใน git |
|---|---|---|
| `cluster/` | config ของ k3d, ค่าเวอร์ชัน, สคริปต์ที่ `make` เรียก | ใช่ (ยกเว้น `cluster.env`) |
| `config/` | ค่าตั้งต้นของ cluster และของ strategy | ใช่ |
| `src/scaler/` | แพ็กเกจ Python: engine, strategy, การวัด, dataset | ใช่ |
| `workloads/<name>/` | งานที่ให้ engine รัน หนึ่งโฟลเดอร์ต่อหนึ่ง workload | โค้ดใช่ ข้อมูลก้อนใหญ่ไม่ |
| `ml/` | เทรนและประเมินโมเดล, โมเดลที่บันทึก, ผล | ใช่ |
| `tests/` | unit test (ไม่ต้องมี cluster) | ใช่ |
| `data/results/` | สำเนาผลของ run หลัก 4 run | ใช่ |
| `docs/` | เอกสาร (คู่มือนี้อยู่ใน `docs/guide/`) | ใช่ (ยกเว้น `docs/dev-log/commands.md`) |
| `runs/` | ผลของทุก run | ไม่ (มีแค่ `runs/.gitkeep`) |
| `.venv/`, `.venv-ml/` | Python virtual environment (ชุดแพ็กเกจแยกของโปรเจกต์) | ไม่ |

## ไฟล์ที่ root และ `config/`

| ไฟล์ | หน้าที่ |
|---|---|
| `Makefile` | ทางเข้าของทุกคำสั่ง ห่อสคริปต์ใน `cluster/` และ `ml/` |
| `README.md` | README หลัก (ภาษาอังกฤษ) รายละเอียดการออกแบบและข้อจำกัด |
| `pyproject.toml` | แพ็กเกจ `capstone-scaler`, dependency ที่ pin, ตั้งค่า pytest/ruff |
| `.gitignore`, `.gitattributes` | สิ่งที่ไม่เข้า git; บังคับ line ending (ยกเว้น `data/results/**`) |
| `config/cluster.env.example` | ต้นแบบของ `cluster/cluster.env` (ค่าปรับได้ของ cluster) |
| `config/strategies.yaml` | ค่าตั้งต้นของ `engine.*`, `na.*`, `vpa.*`, `predictive.*`, `checks.*` |

## `cluster/`

| ไฟล์ | หน้าที่ |
|---|---|
| `lib.sh` | ฟังก์ชันร่วม: โหลด `versions.env` + `cluster.env` (สร้าง `cluster.env` ถ้ายังไม่มี), ใช้ context `k3d-<CLUSTER_NAME>` เสมอ |
| `versions.env` | เวอร์ชันที่ pin ทั้งหมด และเวอร์ชันขั้นต่ำของเครื่องมือ |
| `cluster.env` | ค่าจริงของเครื่องนี้ (มีรหัส Grafana, ไม่อยู่ใน git) |
| `k3d-config.yaml` | โครง cluster: 1 server + 1 agent, mount ข้อมูล, taint, kubelet args |
| `check-requirements.sh` | `make check` |
| `up.sh` / `down.sh` | `make up` / `make down` |
| `install-monitoring.sh` | ติดตั้ง kube-prometheus-stack และรอจน target ทุกตัว up |
| `monitoring-values.yaml` | ค่า Helm ของชุด monitoring |
| `build-workload.sh` | `make build`: build image, ตรวจ disk, import เข้า agent node |
| `image_record.py` | บันทึกตัวตน image ลง `runs/images/` |
| `run.sh` | `make run`: เรียก `python -m scaler run` |
| `smoke.sh` / `smoke.py` | `make smoke`: รัน Pod ทดสอบ 3 แบบและตรวจผล |
| `list_runs.py` | `make runs` |
| `host-spec.sh` / `host_spec.py` | `make host-spec`: บันทึกสเปกเครื่องเป็น JSON |
| `node-report.sh` / `node_report.py` | พิมพ์ Capacity/Allocatable ของแต่ละ node |
| `prom.py` | query Prometheus ผ่าน API server (ไม่ต้อง port-forward) |
| `port-forward-prometheus.sh` / `port-forward-grafana.sh` | `make prometheus` / `make grafana` |
| `agent-memstat.sh` | (เรียกเอง) เก็บ memory ของ agent node ระหว่าง run |

## `src/scaler/`

| ไฟล์ | หน้าที่ |
|---|---|
| `__init__.py`, `__main__.py` | จุดเริ่มของ `python -m scaler` |
| `cli.py` | คำสั่งย่อย `run` และ `dataset`; สร้าง run, เรียก engine, export metrics |
| `config.py` | โหลด `config/strategies.yaml` และ override `section.key=value` |
| `spec.py` | โหลด/ตรวจ `workflow.yaml` และขยายเป็น task; โหลด hook `features`/`posthoc` |
| `engine.py` | วงรอบ plan → admit → launch → รอทุก Pod → observe; retry เมื่อ OOM; warm-up |
| `strategy.py` | strategy `na`, `vpa`, `predictive` |
| `pods.py` | สร้าง Pod manifest (requests == limits) และ warm-up Pod |
| `kube.py` | ฟังก์ชันคุยกับ Kubernetes API (สร้าง/รอ/ลบ Pod, อ่าน node) |
| `measure.sh` | wrapper ใน container ที่สุ่มอ่าน memory ทุก 0.5 วินาที |
| `measurement.py` | ใส่ wrapper ใน Pod, อ่านผล, กฎตัดสิน status (`classify`) |
| `prometheus.py` | query Prometheus และ export metrics ของ run เป็น Parquet |
| `runrecord.py` | run id, `run.json`, ไฟล์ `.jsonl` |
| `dataset.py` | `make dataset`: สร้างตาราง ตรวจความถูกต้อง เขียน dictionary |
| `units.py` | แปลงหน่วย CPU/memory |
| `logging.py` | ตั้งค่า log |

## `workloads/`, `ml/`, `tests/`

| ไฟล์ | หน้าที่ |
|---|---|
| `workloads/dummy/{workflow.yaml,stress.py,Dockerfile,.dockerignore,README.md}` | งานจำลองที่รู้การใช้ทรัพยากรล่วงหน้า |
| `workloads/checkm2/workflow.yaml` | task, volume, resource ของ CheckM2 |
| `workloads/checkm2/process_one_bin.sh` | รัน CheckM2 กับไฟล์เดียว |
| `workloads/checkm2/features.py` | คำนวณ feature จากไฟล์ FASTA ก่อนรัน |
| `workloads/checkm2/posthoc.py` | อ่านผล CheckM2 จาก log |
| `workloads/checkm2/{Dockerfile,.dockerignore,conda-linux-64.lock}` | สร้าง image ซ้ำได้ |
| `workloads/checkm2/tools/make_synthetic.py` | สร้าง bin สังเคราะห์แบบ deterministic |
| `workloads/checkm2/{README.md,DATA.md,DATA.sha256}` | คำอธิบาย workload, ที่มาข้อมูล, checksum |
| `ml/common.py` | โหลด dataset, นิยามโมเดล 3 แบบและ metric |
| `ml/evaluate.py` | ประเมินโมเดล เขียน `ml/results/` และกราฟ |
| `ml/save_model.py` | fit linear บนทุกแถว บันทึกเป็น JSON |
| `ml/models/linear_total_length.json` | โมเดลที่ strategy `predictive` ใช้ |
| `ml/results/{metrics,predictions,mlp_seeds}.csv`, `info.json` | ผลประเมิน (ไฟล์ generate) |
| `ml/requirements.txt`, `ml/requirements.lock` | dependency ของ ML |
| `tests/test_*.py` (14 ไฟล์) | test ตามชื่อ: `engine`, `spec`, `config`, `pods`, `units`, `runrecord`, `measurement`, `measure_sh`, `prometheus`, `dataset`, `vpa`, `predictive`, `checkm2_tools`, `stress_args` |
| `data/results/` | `README.md`, `SHA256SUMS` และ 4 โฟลเดอร์ run (`dataset.*`, `run.json`) |

## เอกสารใน `docs/`

"ปัจจุบัน?" เทียบกับโค้ดวันที่ 2026-12-06

| ไฟล์ | บอกอะไร | อ่านเมื่อ | ปัจจุบัน? |
|---|---|---|---|
| [user-guide.md](../user-guide.md) | คู่มือฉบับสั้น | ต้องการสรุปหน้าเดียว | ใช่ |
| [glossary.md](../glossary.md) | ศัพท์ของโปรเจกต์ | เจอคำที่ไม่รู้ | ใช่ |
| [methodology/measurement.md](../methodology/measurement.md) | วัดอย่างไร, check ของ dataset, ข้อจำกัด | จะอ้างตัวเลข | ส่วนใหญ่ใช่ (ข้อความว่า OOM มีเฉพาะ smoke ล้าสมัย) |
| [methodology/strategies.md](../methodology/strategies.md) | นิยาม 4 strategy | จะแก้หรืออธิบาย strategy | ใช่ |
| [methodology/phase1-collection-results.md](../methodology/phase1-collection-results.md) | ผล run 1–3 | เขียนรายงาน | ตัวเลขใช่; ข้อความว่า Predictive ยังไม่มี ล้าสมัย |
| [methodology/phase1-acceptance.md](../methodology/phase1-acceptance.md) | ผ่าน/ยังไม่ตรวจ ตาม spec | ดูงานค้าง | snapshot 2026-11-21 |
| [methodology/default-set-r32.md](../methodology/default-set-r32.md) | ตาราง generated bin 60 ไฟล์ | ดูขนาด input | ใช่ |
| [methodology/synthetic-range-pilot.md](../methodology/synthetic-range-pilot.md) | ทำไมจำกัด 0.5–3.4 Mbp | สงสัยช่วงขนาด | บันทึกการทดลอง |
| [methodology/step0-findings.md](../methodology/step0-findings.md) | ลอง CheckM2 ครั้งแรก, ทำไม `--lowmem` | สงสัยที่มาของค่า 2560Mi | บันทึกย้อนหลัง (อ้าง Dockerfile ชื่อเก่า) |
| [reports/ml-results.md](../reports/ml-results.md) | ผลโมเดล | ก่อนใช้โมเดล | ผลใช่; ข้อความว่ายังไม่เคยรันจริง ล้าสมัย |
| [reports/predictive-margin-smoke.md](../reports/predictive-margin-smoke.md) | margin 64.2 MiB แล้ว OOM | ก่อนรัน predictive | ใช่ |
| [reports/predictive-vs-na.md](../reports/predictive-vs-na.md) | เทียบ Predictive กับ NA | เขียนรายงาน | ใช่ |
| [reports/progress-report-1.md](../reports/progress-report-1.md), [สรุป](../reports/progress-report-1-summary.md) | รายงานความก้าวหน้า #1 | อาจารย์/ทีม | snapshot 2026-11-21 (ก่อนมี Predictive) |
| `reports/figures/` (5 ภาพ) | กราฟของรายงาน; `ml-*.png` สร้างโดย `make ml` | — | — |
| [prompts/phase0.md](../prompts/phase0.md), [phase1.md](../prompts/phase1.md) | spec ที่ใช้สั่งงาน, dataset contract | ต้องการที่มาของข้อกำหนด | spec (บางข้อยังไม่ implement) |
| `explained/00`–`99` (6 ไฟล์) | อธิบายโค้ดทีละส่วน | เรียนพื้นฐาน cluster | **ล้าสมัย** (ครอบคลุมแค่ Phase 0) |
| `reviews/` (2 โฟลเดอร์, 14 ไฟล์) | รีวิว spec rev 2 และ rev 3 | ดูที่มาของการแก้ spec | ประวัติ |
