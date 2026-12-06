# คู่มือใช้งาน

รันงานแบตช์ (CheckM2) บน cluster k3d ในเครื่อง เพื่อเทียบวิธีจัดสรร memory
คำสั่งทั้งหมดรันจาก root ของ repo ยกเว้นที่มี `cd` และไม่ต้องใช้ `sudo`
รายละเอียดเต็มอยู่ใน [README](../README.md) · ศัพท์: [glossary](glossary.md)

## 1. ติดตั้ง

ต้องมีในเครื่อง: `bash`, `docker` (Docker Engine และ user อยู่ในกลุ่ม docker), `kubectl`, `helm`, `k3d`,
`python3` ≥ 3.12 (เวอร์ชันขั้นต่ำของแต่ละตัว: `cluster/versions.env`), cgroup v2
หน่วยความจำของเครื่อง ≥ `SERVER_MEMORY` + `AGENT_MEMORY` + `HOST_MEMORY_HEADROOM_MIB` (ค่าเริ่มต้น 3g + 6g + 1536 MiB)

```bash
git clone https://github.com/bupoom/capstone.git && cd capstone
make venv                       # .venv + แพ็กเกจ scaler
make check                      # ครั้งแรกสร้าง cluster/cluster.env แล้ว fail เพราะยังไม่มีรหัส Grafana
$EDITOR cluster/cluster.env     # ตั้ง GRAFANA_ADMIN_PASSWORD (ไฟล์นี้ไม่เข้า git)
make check
make test                       # ไม่ต้องมี cluster
```

`make help` แสดง target ทั้งหมด

## 2. เตรียมข้อมูล (CheckM2)

ข้อมูลไม่อยู่ใน git วางไว้ใต้ `workloads/checkm2/` (รายละเอียด: [DATA.md](../workloads/checkm2/DATA.md))

| โฟลเดอร์ | ได้มาจาก |
|---|---|
| `checkm2_database/CheckM2_database/uniref100.KO.1.dmnd` (~2.9 GiB) | `checkm2 database --download --path <dir>` (ใช้กับ CheckM2 1.0.2) |
| `bins/` (bin จริง 4 ไฟล์) | ขอจากเจ้าของโปรเจกต์ ยังไม่มีขั้นตอนดาวน์โหลดบันทึกไว้ |
| `synthetic_bins_for_scaling/` (สำเนา 100 ไฟล์) | คัดลอกจาก `bins/` ด้วยคำสั่งข้างล่าง |
| `generated_bins/default/` (60 ไฟล์) | สร้างด้วย `tools/make_synthetic.py` |

```bash
cd workloads/checkm2
mkdir -p synthetic_bins_for_scaling
src=(metabat2_rice_ce1_bin1 metabat2_rice_medium_bin1 semibin2_rice_medium_bin1 semibin2_rice_medium_bin2)
for n in $(seq 1 100); do cp bins/${src[(n-1)%4]}.fa synthetic_bins_for_scaling/bin_synth_$n.fa; done
python3 tools/make_synthetic.py set --bins bins --out generated_bins/default --seed 42   # เขียนทับชุดเดิม
sha256sum -c DATA.sha256        # ฐานข้อมูล, bin จริง, สำเนา
cd ../..
```

sha256 ของ generated bins ดูใน `generated_bins/default/manifest.csv` หรือตารางใน DATA.md
**bin สังเคราะห์ไม่สมจริงทางชีววิทยา** ใช้ศึกษาการใช้ทรัพยากรเท่านั้น

## 3. Cluster

```bash
make up                         # สร้าง cluster + monitoring (รันซ้ำได้)
make build-dummy && make smoke  # ตรวจว่าระบบวัดทำงาน
make build WORKLOAD=checkm2     # build image แล้ว import เข้า agent node
make prometheus                 # http://localhost:9090  (ค้าง terminal, Ctrl-C ออก)
make grafana                    # http://localhost:3000  (user: admin)
kubectl --context k3d-capstone -n experiments get pods
```

`make down` ลบ cluster ทั้งหมด รวม metrics ใน Prometheus และ image ที่ import ไว้ (ไฟล์ใน `runs/` ไม่ถูกลบ)
หลังสร้าง cluster ใหม่ต้อง `make build` อีกครั้ง

## 4. รันแต่ละ strategy

รูปแบบ: `make run WORKLOAD=checkm2 STRATEGY=na|vpa|predictive [INPUT='<glob>'] [PARAMS="section.key=v ..."]`
`INPUT` อ้างจาก `workloads/checkm2/` และต้องใส่ quote ถ้าไม่ใส่จะใช้ `bins/*.fa` (4 ไฟล์ เหมาะสำหรับลอง)
ค่าตั้งต้นทั้งหมดอยู่ใน `config/strategies.yaml` นิยาม: [strategies.md](methodology/strategies.md)
ชุด 60–100 ไฟล์ใช้เวลาประมาณ 2–3.5 ชั่วโมง ให้รันใน **tmux** (ข้อ 5)

**NA** (กลุ่มควบคุม: 2560Mi เท่ากันทุกงาน, ครั้งละ 2 Pod)

```bash
make run WORKLOAD=checkm2 STRATEGY=na INPUT='synthetic_bins_for_scaling/*.fa'
make run WORKLOAD=checkm2 STRATEGY=na INPUT='generated_bins/default/syn_*.fa' PARAMS="engine.max_attempts=1"
```

**VPA-analog** (P90 ของ anon peak ที่ผ่านมา + 15%; 5 ตัวอย่างแรกยังไม่ครบจะใช้ค่า 2560Mi)

```bash
make run WORKLOAD=checkm2 STRATEGY=vpa INPUT='synthetic_bins_for_scaling/*.fa'
```

**Predictive** (linear จาก total length)

```bash
make run WORKLOAD=checkm2 STRATEGY=predictive INPUT='generated_bins/default/syn_*.fa'
```

- margin ค่าเริ่มต้นคือ **200Mi** (`predictive.margin` ใน `config/strategies.yaml`) ไม่ใช่ `margin_mib` 64.2 MiB
  ในไฟล์โมเดล เพราะ 64.2 ในการลองจริง OOM ในครั้งแรก 2 จาก 2 งาน ([smoke](reports/predictive-margin-smoke.md))
  ใช้ค่าของโมเดลได้ด้วย `PARAMS="predictive.margin=64.2Mi"` (ได้ byte เท่ากับ `margin_mib`)
- 200Mi เลือกหลังเห็นผลนั้น จาก run เดียว 2 งาน **ยังไม่ได้ validate** และผลเทียบกับ NA เป็นแบบ in-sample
  ([predictive-vs-na](reports/predictive-vs-na.md))
- โมเดลใช้ได้เฉพาะ `total_length` 500,632–3,400,184 bp นอกช่วงนี้ใช้ 2560Mi (bin semibin2 ทั้งสองใน `bins/` อยู่นอกช่วง)
- ค่าที่ทำนาย + margin ถูกจำกัดไม่เกิน 2560Mi; ถ้า OOM จะเพิ่มขนาดแล้วลองใหม่

HPA-analog มีแต่นิยาม ยังรันไม่ได้

## 5. รันยาวด้วย tmux

ถ้า terminal ปิดระหว่าง `make run` งานจะหยุด

```bash
tmux new -s run            # เปิด session แล้วสั่ง make run ข้างใน
# Ctrl-b แล้วกด d         # ออกมาโดยงานยังรันต่อ
tmux attach -t run         # กลับเข้าไปดู
```

อย่าให้เครื่อง sleep ระหว่างรัน และไม่ควรรันสอง run พร้อมกัน (ใช้ agent node เดียวกัน ผลวัดจะปนกัน)
ถ้าต้องการหยุด กด `Ctrl-C` ใน session นั้น Pod ของ run จะถูกลบ

เก็บ memory ของ agent node ระหว่างรัน (ไม่บังคับ, เปิดอีก terminal): `cluster/agent-memstat.sh <run-id>`

## 6. อ่านผล

```bash
make runs                              # รายการ run ทั้งหมด
make dataset RUN=<run-id>              # -> runs/<run-id>/dataset.{parquet,csv,columns.csv}
make dataset RUNS="<id1> <id2>" OUT=compare   # -> runs/datasets/compare.*
```

run id คือบรรทัด `==> run <run-id>` ที่ `make run` พิมพ์ `make dataset` ออกด้วยสถานะไม่ใช่ 0 ถ้าตรวจข้อมูลไม่ผ่าน

| ไฟล์ใน `runs/<run-id>/` | ดูอะไร |
|---|---|
| `run.json` | strategy, ค่าตั้ง, commit, host, สถานะ และ summary |
| `attempts.jsonl` | ผลต่อครั้งที่ลอง (outcome, เวลา, memory) |
| `decisions.jsonl` | strategy ตัดสินอะไร เพราะอะไร (`reason`) |
| `events.jsonl` | มีเฉพาะเมื่อเจอ Evicted / MemoryPressure |
| `logs/`, `metrics/` | log ของ Pod และ metrics จาก Prometheus |
| `dataset.columns.csv` | ความหมายของทุกคอลัมน์ |

คอลัมน์หลัก: `status`, `applied_memory_bytes` (limit), `target_anon_peak_bytes` (ใช้จริง; ใช้ได้เมื่อ `succeeded`),
`diag_wall_seconds` แถว OOM เป็น censored คือรู้แค่ว่าต้องการอย่างน้อยเท่า limit
อย่าใช้ `diag_memory_peak_bytes` เป็นขนาดที่ต้องการ เพราะรวม page cache ([measurement.md](methodology/measurement.md))

`runs/` ไม่อยู่ใน git สำเนาของ run หลักอยู่ใน [`data/results/`](../data/results/README.md)

### ดูผลในเบราว์เซอร์ (`make viewer`)

```bash
make viewer                        # -> docs/viewer/index.html (ไฟล์เดียว เปิดแบบออฟไลน์ได้)
xdg-open docs/viewer/index.html    # หรือเปิดไฟล์นี้ในเบราว์เซอร์ใดก็ได้
```

`tools/build_viewer.py` อ่าน `runs/<run-id>/` (`run.json`, `attempts.jsonl`, `decisions.jsonl`, `dataset.parquet`)
และ `ml/results/` แล้วคำนวณตัวเลขใหม่ทุกครั้งที่สร้าง ไม่เขียนอะไรลง `runs/` หรือ `ml/`
หน้าที่ได้ไม่อยู่ใน git (สร้างจาก `runs/` ในเครื่อง) ต้องรัน `make viewer` ใหม่หลังมี run ใหม่หรือหลัง `make dataset`

| แท็บ | แสดงอะไร |
|---|---|
| เทียบกลยุทธ์ | NA vs Predictive (generated 60) และ NA vs VPA (copy 100) แยกตาราง นิยามอยู่ใต้ตาราง |
| memory ต่อ task | limit ที่จัดสรรกับ anon peak ต่อ attempt ตามความยาว input; hover ดู task, `reason` ของ decision, headroom |
| ไทม์ไลน์รอบ | Pod ต่อรอบและ limit รวม เทียบ free Allocatable (ค่าที่คำนวณ ดูที่มาในหน้า) |
| ผล ML | actual vs predicted ของ 3 โมเดล แยกการทดสอบ A และ B พร้อม MAE / MAPE / max under |

run ที่ไม่มี `dataset.parquet` จะไม่มีกราฟต่อ task และ run ที่ไม่มี `events.jsonl` แสดง eviction / MemoryPressure
เป็น “ไม่มีข้อมูล” ถ้าเพิ่มคู่เทียบใหม่ แก้ `PAIRS` ใน `tools/build_viewer.py` (ต้องเป็น input ชุดเดียวกัน)

## 7. ML

```bash
make ml     # สร้าง .venv-ml, ประเมิน 3 โมเดล, fit linear ใหม่
```

- ต้องมี `runs/20261117t212859z-034a/dataset.parquet` (ถ้าไม่มี ดู [data/results/README.md](../data/results/README.md))
  และ `workloads/checkm2/generated_bins/default/`
- **เขียนทับไฟล์ใน git:** `ml/results/`, `ml/models/linear_total_length.json`, `docs/reports/figures/ml-*.png`
  ตรวจด้วย `git diff` หลังรัน
- ครั้งแรกดาวน์โหลดแพ็กเกจ (รวม torch CPU) lock ไฟล์สร้างบน Python 3.15.2 ยังไม่ได้ทดสอบกับเวอร์ชันอื่น
- run id ที่ใช้เทรนกำหนดไว้ใน `ml/common.py`
- ผลเป็น proof of concept: [ml-results.md](reports/ml-results.md)

## 8. แก้ปัญหาที่พบบ่อย

| อาการ | สาเหตุ / วิธีแก้ |
|---|---|
| `make check`: `GRAFANA_ADMIN_PASSWORD is empty` | ตั้งค่าใน `cluster/cluster.env` |
| `make check`: `not enough memory` | ลด `SERVER_MEMORY` / `AGENT_MEMORY` (มีผลตอนสร้าง cluster; งาน CheckM2 ต้องการ ~2.5 GiB ต่อ Pod และถ้าเปลี่ยนค่า ผลจะเทียบกับ run เดิมไม่ได้) |
| `Docker Engine is not reachable` | เปิด daemon และตรวจว่า user อยู่ในกลุ่ม docker |
| `cluster 'capstone' does not exist / is not reachable` | `make up` (ถ้า cluster ถูกหยุด เช่น หลัง reboot `make up` จะ start ให้) |
| `missing .venv/bin/python` | `make venv` |
| Pod ขึ้น `ErrImageNeverPull` | ยังไม่ได้ import image: `make build WORKLOAD=<name>` |
| `not enough disk on k3d-capstone-agent-0` | เพิ่มพื้นที่ดิสก์ของ Docker |
| agent อ่าน `/capstone-data` ไม่ได้ | ตรวจ `WORKLOAD_DATA_DIR`; mount ตั้งตอนสร้าง cluster ดูเรื่องย้าย path ข้างล่าง |
| `PARAMS="max_attempts=1"` ถูกปฏิเสธ | ต้องมี section: `engine.max_attempts=1` |
| Predictive แล้ว OOM ครั้งแรก | ตั้ง `predictive.margin` ต่ำกว่า 200Mi (เช่น 64.2Mi) ไว้หรือไม่; 200Mi เองก็ยังไม่ validate |
| `make dataset` fail | อ่านรายการ check ที่ไม่ผ่าน ([measurement.md](methodology/measurement.md) ข้อ 6) อย่าแก้ไฟล์ใน `runs/` |
| SELinux (Fedora) + `docker run` เอง แล้ว `Permission denied` | เพิ่ม `--security-opt label=disable` เฉพาะ container ทดสอบนั้น |

### ย้ายโฟลเดอร์ repo แล้วใช้ไม่ได้

cluster ที่สร้างไว้ยัง mount **path เดิม** และ `.venv` / `.venv-ml` ก็ฝัง path เดิม

1. ดู path ที่ cluster mount อยู่:
   `docker inspect k3d-capstone-agent-0 --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}'`
2. เลือกอย่างใดอย่างหนึ่ง
   - เก็บ cluster ไว้: ทำ symlink จาก path เดิมไป path ใหม่ `ln -s <path-ใหม่> <path-เดิม>`
   - สร้างใหม่: `make down && make up && make build WORKLOAD=checkm2` (metrics ใน Prometheus หาย)
3. สร้าง venv ใหม่: `rm -rf .venv .venv-ml && make venv` (และ `make ml` เมื่อต้องใช้)
4. ถ้า `WORKLOAD_DATA_DIR` ใน `cluster/cluster.env` เป็น path เต็ม ให้แก้ด้วย
