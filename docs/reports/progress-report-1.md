# Progress Report #1 — Capstone: ตัวควบคุมทรัพยากรสำหรับ batch workload บน Kubernetes

ส่งวันที่ 24 พฤศจิกายน 2569 (2026-11-24) · branch `phase1` · สถานะข้อมูล ณ วันที่ 21 พ.ย. 2569

> แหล่งตัวเลขทุกตัว: `docs/methodology/{phase1-collection-results,phase1-acceptance,measurement,strategies}.md`
> และ `runs/<run-id>/dataset.parquet` (ถ้าคำนวณใหม่ จะระบุไว้ที่ตัวเลขนั้น) ศัพท์ทางเทคนิคอธิบายที่ใช้ครั้งแรกและใน `docs/glossary.md`

---

## 1. สรุปสำหรับผู้บริหาร

เราสร้างระบบที่รัน batch workload (งานที่รันจนจบแล้วหยุด) บน Kubernetes ด้วย engine ของเราเอง วัดการใช้ memory
ของแต่ละงานอย่างแม่นยำ เก็บเป็น dataset สำหรับสอนโมเดลทำนาย และ implement กลยุทธ์ 2 จาก 4 แบบ
แล้วรัน collection 3 รอบบน workload จริง (CheckM2 ประเมินคุณภาพ genome bin) รวม 260 attempt สำเร็จทั้งหมด

| สิ่งส่งมอบของรายงานที่ 1 | สถานะ | หมายเหตุสั้น |
|---|---|---|
| 1. โครงสร้างพื้นฐานครบ (cluster + workflow engine + monitoring) พร้อมสคริปต์ติดตั้งและ manual | ⚠ | มีและใช้งานได้ (รัน 3 collection runs ผ่าน) แต่ **ยังไม่ได้ตรวจซ้ำ** ว่า `make down && make up && make build` จากศูนย์ใช้ได้ 2 รอบ และ `make smoke` ยังไม่ได้รันซ้ำกับโค้ดปัจจุบัน (หัวข้อ 7) |
| 2. Dataset ที่ใช้เทรนโมเดลได้ | ⚠ | สร้างได้ ผ่าน 18 checks ที่ implement แล้ว การวัดนิ่ง (±1–2 MiB) แต่ input จริงมีแค่ 4 ไฟล์ซ้อนกัน, ไม่มีแถว censored (OOM) จาก collection, และ 3 checks ตามสเปกยังไม่ implement |
| 3. นิยามและ implementation เริ่มต้นของกลยุทธ์ | ⚠ | NA และ VPA-analog implement + รันจริง; HPA-analog และ Predictive เป็น **นิยามเท่านั้น** |

ผลหลัก: (1) การวัด anon peak ซ้ำได้นิ่ง (std ≤ 1.75 MiB ใน 25 สำเนา) (2) memory ที่ต้องใช้ขึ้นกับขนาด input เกือบเป็นเส้นตรงในช่วงที่ทดสอบ
(Pearson 0.9879) (3) VPA-analog ลด memory ที่ขอได้ ~5% แต่ **ไม่เพิ่ม throughput** บนเครื่องนี้ (4) สมมติฐานหลักของโครงการ — ทำนายรายไฟล์แล้วรันได้มากขึ้น — **ยังไม่ได้ทดสอบ**
แหล่งที่มาของข้อมูลชีวภาพ 4 ไฟล์ อยู่ระหว่างยืนยันกับผู้สนับสนุน

---

## 2. ภูมิหลังและเป้าหมายโดยย่อ

**ปัญหาแบบภาษาง่าย.** เมื่อรันงานบน Kubernetes ผู้ใช้ต้อง "ขอ" memory ให้แต่ละงานล่วงหน้า ถ้าขอน้อยเกินไปงานถูกฆ่า (**OOM** = out of memory)
ต้องรันใหม่ ผู้ใช้จึงมักขอเผื่อมาก แต่ node หนึ่งมี memory จำกัด ขอเกินจริงเท่าไรก็ใส่ **Pod** (หน่วยที่รัน container หนึ่งงาน) ได้น้อยลงเท่านั้น
เครื่องจึงว่างทั้งที่มีงานรออยู่ ในงานนี้: node ของเรามี memory ให้ Pod ประมาณ 5.5 GiB งานหนึ่งขอ 2560 MiB จึงรันพร้อมกันได้ 2 งาน ทั้งที่งานจริงใช้เฉลี่ย ~1731 MiB

**ข้อเสนอโครงการ.** วงจร *Iterative Predict–Execute Loop*: ทุกรอบ ให้กลยุทธ์ตัดสินใจว่าจะขอ memory เท่าไรและรันพร้อมกันกี่งาน → รัน → วัดของจริง → เรียนรู้สำหรับรอบถัดไป
เปรียบเทียบ 4 กลยุทธ์ (นิยามที่หัวข้อ 5):

1. **NA** — ไม่ปรับอัตโนมัติ (กลุ่มควบคุม)
2. **HPA-analog** — ปรับ *จำนวนงานพร้อมกัน* (แนวนอน) ตามแนว Horizontal Pod Autoscaler
3. **VPA-analog** — ปรับ *memory ต่องาน* (แนวตั้ง) ตามแนว Vertical Pod Autoscaler
4. **Predictive** — ทำนาย memory *รายไฟล์* จากคุณสมบัติของไฟล์ก่อนรัน (ผลงานหลักของข้อเสนอ)

(ข้อเสนอฉบับเต็มไม่อยู่ใน repo; รายงานนี้อ้างตามที่สรุปไว้ใน `docs/prompts/phase1.md` และ glossary)

---

## 3. สิ่งส่งมอบ 1: โครงสร้างพื้นฐาน

### 3.1 สถาปัตยกรรม

```mermaid
flowchart LR
  subgraph Host["เครื่องพัฒนา (Fedora, SELinux enforcing, Docker Engine)"]
    CLI["make run / scaler CLI<br/>(engine + strategy)"]
    subgraph K3D["k3d cluster (k3s)"]
      subgraph S["server-0 (3g)"]
        API["API server"]
        PROM["Prometheus + Grafana"]
      end
      subgraph A["agent-0 (6g) label workload=experiment, taint NoSchedule"]
        P1["Pod: wrapper measure.sh + CheckM2"]
        P2["Pod: wrapper measure.sh + CheckM2"]
      end
    end
    RUNS[("runs/&lt;run-id&gt;/<br/>run.json, attempts.jsonl,<br/>decisions.jsonl, metrics/")]
    DS[("dataset.parquet / .csv")]
  end
  CLI -- "สร้าง Pod ตรงผ่าน Kubernetes API" --> API
  API --> P1 & P2
  P1 & P2 -- "บรรทัด CAPSTONE_MEASURE ใน log" --> CLI
  PROM -- "query_range (diagnostic)" --> CLI
  CLI --> RUNS --> DS
```

- **Cluster (k3d)**: k3d คือ Kubernetes (k3s) ที่รันเป็น Docker container ในเครื่องเดียว มี 2 node — `server` (3g: control plane + monitoring) และ
  `agent` (6g: รันเฉพาะ Pod ของการทดลอง; มี label `workload=experiment` และ taint กัน Pod อื่น) ทำให้ memory accounting ของงานทดลองไม่ปนกับระบบ
- **Engine ของเราเอง** (`src/scaler/`): อ่าน workflow (`workflow.yaml`) → วนเป็นรอบ: strategy ตัดสินใจ → engine รับเฉพาะที่ **พอดีกับ Allocatable ที่ว่าง** (Allocatable = memory ของ node ที่ Pod ขอได้)
  → สร้าง Pod ตรง → รอทุก Pod จบ (barrier) → สังเกตผล → รอบถัดไป; OOM ถูก retry ตาม `engine.max_attempts`
- **Wrapper วัด memory** (`measure.sh`): init container คัดลอกสคริปต์เข้า Pod โดยไม่แก้ image; สคริปต์อ่าน `memory.stat` ของ cgroup ของ container เองทุก 0.5 วินาที
  แล้วพิมพ์ผลสรุปหนึ่งบรรทัดตอนจบ (cgroup = กลไกของ Linux ที่จำกัดและนับ memory ของ container)
- **Prometheus export**: kube-prometheus-stack เก็บ metrics ของ cluster; หลังจบ run ระบบ export series ของ Pod ใน run นั้น (เลือกด้วย run id + Pod uid) เป็น Parquet
  ใช้เป็นข้อมูล diagnostic เท่านั้น ไม่ใช่แหล่งของ target

### 3.2 คำสั่งหลัก (รายละเอียดทั้งหมดใน `README.md` ซึ่งเป็น manual)

| คำสั่ง | ทำอะไร |
|---|---|
| `make check` | ตรวจ tools/เวอร์ชัน, Docker Engine, cgroup v2, งบ memory, SELinux, config ที่จำเป็น |
| `make up` | สร้าง cluster + monitoring, รอทุก Prometheus target พร้อม (รันซ้ำได้) |
| `make build WORKLOAD=checkm2` | build image ของ workload แล้ว import เข้า agent node เท่านั้น พร้อมบันทึก identity ของ image |
| `make run WORKLOAD=checkm2 STRATEGY=na\|vpa INPUT='<glob>'` | รันหนึ่ง run ผ่าน engine → `runs/<run-id>/` |
| `make dataset RUN=<id>` | สร้าง dataset 1 แถว = 1 attempt และรัน dataset checks (ไม่ต้องมี cluster) |
| `make smoke` / `make test` / `make lint` / `make down` | smoke test ด้วย dummy workload / unit test / ruff / ลบทุกอย่าง |

ไม่ต้องใช้ `sudo` และไม่ติดตั้งอะไรลง Python ของระบบ ค่าที่ปรับได้อยู่ที่ `cluster/cluster.env` (ไม่อยู่ใน git) และ `config/strategies.yaml`

---

## 4. สิ่งส่งมอบ 2: Dataset

### 4.1 สัญญาข้อมูล (dataset contract)

- **1 แถว = 1 attempt** (การพยายามรัน 1 ครั้งของ 1 task = 1 Pod) task หนึ่งมี attempt 1..`engine.max_attempts`; เฉพาะ `oom` ที่ถูก retry
- **target = `target_anon_peak_bytes`** (anon peak ที่วัดได้ของ attempt ที่สำเร็จ)
- กลุ่มคอลัมน์ (ใช้บทบาทตามคำนำหน้า):

| คำนำหน้า | บทบาท | ตัวอย่าง |
|---|---|---|
| `pre_*` | **features** — คำนวณจากไฟล์ก่อนรัน ใช้เป็น input ของโมเดลได้ | `pre_total_length`, `pre_n_contigs`, `pre_gc_content`, `pre_n50` |
| `target_*` | ค่าที่ต้องทำนาย | `target_anon_peak_bytes`; แถว OOM มี `target_censor_bound_bytes` แทน |
| `diag_*` | วัดเพื่อตรวจสอบ ห้ามใช้เป็น feature | `diag_memory_peak_bytes`, `diag_swap_peak_bytes`, `diag_prom_*` |
| `posthoc_*` | รู้หลังรันเสร็จ (ผลของ CheckM2 เช่น completeness) ห้ามใช้เป็น feature | `posthoc_total_coding_sequences` |

คอลัมน์ identity/การตัดสินใจ (`decided_*`, `applied_*`, `round`, `input_group`, …) อยู่ในไฟล์ `dataset.columns.csv` ที่สร้างคู่กับ dataset (data dictionary)

### 4.2 วิธีวัดและเหตุผลที่ใช้ anon peak

- **anon peak** = ค่าสูงสุดของ `anon` (memory ส่วนตัวของ process) ใน `memory.stat` ของ container สุ่มอ่านทุก 0.5 วินาที
- **ทำไมไม่ใช้ `memory.peak`**: `memory.peak` นับ *page cache* ด้วย (cache ของไฟล์ที่ระบบปฏิบัติการเก็บไว้) CheckM2 อ่านฐานข้อมูล 2.87 GiB
  cache นั้นถูกนับเข้า container จน `memory.peak` ของ bin จริง 4 ไฟล์อยู่ที่ 2449–4096 MiB และชนเพดานที่ bin ใหญ่สุด ไม่ว่าความต้องการจริงเป็นเท่าไร
  ทั้งที่ page cache คืนได้จึงไม่ทำให้งานถูก OOM-kill (`measurement.md` §1, `step0-findings.md`)
- **ข้อจำกัดของ target**: เป็น *ขอบล่าง* (lower bound) เพราะสุ่มทุก 0.5 วินาที อาจพลาด peak ที่สั้นกว่านั้น และไม่นับ shmem/kernel memory
- วัดหลัง **warm-up** (อ่านฐานข้อมูลเข้า page cache ก่อนรอบแรก) เพื่อให้ทุก run เริ่มจากสถานะ cache เดียวกัน; swap ต้องเป็น 0
- **OOM → censored**: ถ้า attempt ถูก OOM-kill เรารู้แค่ว่า "ต้องใช้อย่างน้อยเท่า limit" จึงเก็บเป็น `censored=true`, target ว่าง, `target_censor_bound_bytes` = limit ที่ใช้จริง

### 4.3 ตารางสรุป gate และ collection runs 1–3

ทั้งหมดใช้ CheckM2 `--lowmem`, 1 CPU/task, agent 6g, warm-up เปิด; collection runs 1–3 รันที่ commit `7f29ad5` โดย working tree สะอาด

| | Gate | Run 1 | Run 2 | Run 3 |
|---|---|---|---|---|
| Run id | `20261113t161528z-23bb` | `20261117t144835z-b015` | `20261117t212859z-034a` | `20261118t032242z-c3dc` |
| Strategy | NA | NA | NA 2560Mi, `engine.max_attempts=1` | VPA-analog |
| Input | 10 generated bins (syn_050–059) | 100 copy bins | 60 generated bins (0.50–3.40 Mbp) | 100 copy bins |
| Tasks / attempts / rounds | 10 / 10 / – | 100 / 100 / 50 | 60 / 60 / 30 | 100 / 100 / 50 |
| Wall time | – | ≈ 3 h 18 min (3.306 h) | 2 h 12 min | 3.323 h |
| Succeeded / OOM | 10 / ไม่มี | 100 / ไม่มี | 60 / ไม่มี | 100 / ไม่มี |
| `make dataset` | exit 0 | exit 0 | exit 0 | exit 0 |

(*copy bin* = สำเนา byte-ต่อ-byte ของ bin จริง 4 ไฟล์ ไฟล์ละ 25 ชุด; *generated bin* = bin สังเคราะห์ที่สุ่ม/รวมจาก bin จริง ผลิตด้วย `make_synthetic.py`)

### 4.4 ผลที่ได้

![Run 2: anon peak vs ขนาด input](figures/fig1-run2-peak-vs-length.png)

- **การวัดนิ่ง.** Run 1 (25 สำเนาต่อ bin จริง): anon peak ต่อ bin อยู่ในช่วง 1412.6–1418.4 / 1437.9–1442.1 / 1992.2–1996.2 / 2071.9–2081.7 MiB,
  std ต่อ bin 0.98–1.75 MiB และ run 3 ให้ค่าตรงกับ run 1 ภายใน ~2 MiB (ตามเงื่อนไขของเครื่องนี้และการสุ่ม 0.5 วินาที)

  ![Run 1: ความนิ่งของการวัด](figures/fig2-run1-repeatability.png)

- **Peak ขึ้นกับขนาด input.** Run 2 (60 generated bins): anon peak min/median/max = 1444.6 / 2093.2 / 2483.7 MiB;
  `pre_total_length` กับ anon peak มี Pearson **0.9879**, Spearman **0.9996** (ตรวจซ้ำจาก `dataset.parquet` ของ run 2: 0.98786 / 0.99956)
  สนับสนุนสมมติฐานว่าทำนายรายไฟล์ได้สำหรับ workload และช่วงนี้ — **ไม่ใช่หลักฐานว่าโมเดลจะ generalize**
- **ระยะห่างจาก limit.** NA ที่ 2560 MiB ไม่มี OOM แต่ margin ต่ำสุดเหลือ **76.3 MiB** (bin 3,400,184 bp); 7 จาก 60 bin มี margin < 150 MiB

### 4.5 การตรวจคุณภาพข้อมูล (ตรงตามหลักฐาน)

`make dataset` มี **18 checks ที่ implement** (`measurement.md` §6) ทั้ง 4 dataset ผ่าน (exit 0 ตรวจซ้ำ 2026-11-21) — "ผ่าน" หมายถึง 18 checks นี้เท่านั้น

| ส่วน | สถานะ |
|---|---|
| Checks ที่ implement และมี unit test ที่ทำให้ check fail ได้ | **8 จาก 18** (เช่น แถวซ้ำ/ช่องว่างของ attempt, null ใน `pre_*`, target สัมพันธ์กับ status, swap ≠ 0, censor bound ≠ limit) |
| Checks ที่ implement แต่ **ไม่มี test ฝั่ง fail** | **10 จาก 18** |
| Checks ตามสเปกที่ **ยังไม่ implement** | **3 ข้อ**: (1) `Evicted`/`MemoryPressure` จาก `events.jsonl` (2) ความสอดคล้องกับ Prometheus (3) คอลัมน์ `pre_*` ตรงกับ `FEATURE_NAMES` |
| Unit tests ทั้งโครงการ | `make test` 175 passed, `make lint` ผ่าน (ตามที่บันทึกใน `phase1-acceptance.md`) |

เพราะ 3 checks ข้างบนยังไม่มี จึงยังไม่มี dataset ใดถูกป้องกันด้วย check เหล่านั้น (รวม gate และ runs 1–3)

---

## 5. สิ่งส่งมอบ 3: กลยุทธ์

ทุกกลยุทธ์ใช้ร่วมกัน: strategy คืน "รายการตัดสินใจเรียงลำดับ + จำนวนงานพร้อมกันที่ขอ" และ **ไม่ตัดสินเองว่าอะไรพอดี** — engine รับตามลำดับเท่าที่พอดีกับ Allocatable ที่ว่าง
ที่เหลือเลื่อนไปรอบถัดไป (engine ไม่จัดลำดับใหม่เพื่อเติมช่องว่าง) ใช้ requests == limits และ CPU = 1 core/task (ปรับเฉพาะ memory)

| กลยุทธ์ | สถานะ | นิยามสั้น |
|---|---|---|
| **NA** | implement + รันจริง (run 1) | ทุก task ได้ขนาดเท่ากัน (CheckM2: 1 CPU, 2560 MiB), รันพร้อมกัน 2 งานต่อรอบ |
| **HPA-analog** | นิยามเท่านั้น | `desired = ceil(current × metric / target)` โดย `current` = จำนวนช่องที่รันพร้อมกัน, `metric` = งานที่พร้อมรันต่อช่อง; tolerance 0.1; ปรับจำนวนงานพร้อมกันอย่างเดียว memory ต่องานคงที่ |
| **VPA-analog** | implement + รันจริง (run 3) | ใช้เฉพาะประวัติของ run: P90 ของ anon peak (แบบ decaying histogram) × 1.15 ปัดขึ้นเป็น MiB; ถ้ามีตัวอย่างน้อยกว่า 5 ใช้ขนาดเริ่มต้น (cold start); ถ้า OOM รอบถัดไปของ task นั้นเพิ่มเป็น max(×1.2, +100Mi) |
| **Predictive** | นิยามเท่านั้น | โมเดลที่เทรนจากรอบก่อน: `pre_*` → anon peak + safety margin ต่อ *ไฟล์*; cold start ใช้ NA; ห้ามใช้คอลัมน์ที่ไม่ใช่ `pre_*` |

### 5.1 ผลเปรียบเทียบ NA vs VPA-analog (copy bins 100 ไฟล์, run 1 vs run 3)

| | Run 1 (NA) | Run 3 (VPA-analog) |
|---|---|---|
| Memory ที่ขอ (MiB) | 2560 | 2422 (รอบ 1–3 ใช้ 2560 ช่วง cold start; ตั้งแต่รอบ 4 เป็น 2422) |
| Over-provision เฉลี่ย (ขอ − peak) | 828.7 MiB (**52.6%** ของ peak) | 699.1 MiB (**44.9%** ของ peak) |
| Parallelism | 2 | 2 (ทุกรอบ) |
| Wall time | 3.306 ชม. | 3.323 ชม. |

(เปอร์เซ็นต์ = ค่าเฉลี่ยของ (limit − peak)/peak ต่อแถว คำนวณซ้ำจาก `dataset.parquet` ได้ 52.58% และ 44.85%; ค่าเฉลี่ย peak ของทั้งสอง run ≈ 1731 MiB)

![NA vs VPA-analog](figures/fig3-na-vs-vpa.png)

**ตีความตรงๆ:** VPA-analog ลด memory ที่ขอลง ~5% (2422 เทียบ 2560) แต่ **ไม่เพิ่ม throughput** — wall time เท่าเดิม (3.323 vs 3.306 ชม.) เพราะ Pod ขนาด 2422 MiB
สามตัวยังไม่พอดีกับ Allocatable ของ agent จึงรันได้ 2 งานเหมือนเดิม การลดเล็กน้อยจึงไม่เปลี่ยนจำนวน Pod ที่ใส่ได้

**สมมติฐานที่ยังไม่ได้ทดสอบ (Predictive):** ถ้าทำนายรายไฟล์ ไฟล์เล็ก (~1.4 GiB) ได้ Pod เล็กลง น่าจะใส่ได้ ~3 Pod ต่อ node แทน 2 (ตามเอกสาร `strategies.md`)
นี่เป็นการประมาณจากขนาด ยังไม่มี run ใดวัดผลนี้ → Phase 2

---

## 6. การเบี่ยงเบนจากข้อเสนอและเหตุผล

| # | การเบี่ยงเบน | เหตุผล | อยากให้อาจารย์ยืนยัน? |
|---|---|---|---|
| 1 | ใช้ **engine/DAG ของเราเอง** แทน Argo Workflows | ต้องควบคุมการตัดสินใจรายรอบและวัดผลเอง เหตุผลของ HPA/VPA-analog ยังใช้ได้ เพราะ bare Pod ที่ engine สร้างไม่มี scale subresource/targetRef (ไม่มี HPA/VPA ของ Kubernetes จริงให้ผูก) | ✅ ควรยืนยัน |
| 2 | **requests == limits** (Guaranteed QoS) ทุกกลยุทธ์ | ให้ OOM เกิดจากค่าที่กลยุทธ์ตัดสินเท่านั้น VPA จริงไม่ทำแบบนี้ | ✅ ควรยืนยัน |
| 3 | CheckM2 ใช้ **`--lowmem`** | โหมดปกติต้องการ > 5600 MiB (OOM ที่ 5600 MiB) ไม่พอดี agent 6g; `--lowmem` ใช้ 1417–2074 MiB บน bin จริง | – (ข้อจำกัดของเครื่อง) |
| 4 | **target = anon peak** ไม่ใช่ `memory.peak` | `memory.peak` ปนด้วย page cache ของฐานข้อมูล (หัวข้อ 4.2) | ✅ ควรยืนยัน |
| 5 | **SELinux deviation**: เครื่อง dev เป็น Fedora SELinux enforcing; เราไม่เพิ่ม bypass (ไม่ relabel, ไม่ `label=disable`, ไม่ `sudo`) แต่ที่ใช้ได้เพราะ k3d รัน node แบบ privileged ซึ่ง Docker ใส่ `label=disable` ให้เอง | ถ้าไม่ทำ Pod อ่านข้อมูลบนเครื่องนี้ไม่ได้ | – (ยังไม่ได้พิสูจน์ว่า SELinux ไม่กระทบค่าที่วัด เพราะไม่มี run บนเครื่องไม่มี SELinux) |
| 6 | **ML ยังเป็น proof of concept** และอาจเปลี่ยนเทคนิค | input จริงมีน้อย (หัวข้อ 7) ผลโมเดลยืนยันได้แค่ pipeline ไม่ใช่การ generalize | ✅ ควรยืนยัน |

---

## 7. ข้อจำกัดและความเสี่ยง

**ข้อมูล**
- **Bin จริงมีแค่ 4 ไฟล์และซ้อนกัน**: contig ของ SemiBin2 ทั้งสองไฟล์อยู่ใน `metabat2_rice_medium_bin1` ทั้งหมด; copy bins 100 ไฟล์เพิ่มแค่ความยาวคิว ไม่ใช่ input ใหม่ (run 1 และ 3 มี feature vector ที่ต่างกันเพียง 4 ชุด)
- **Synthetic มาจากชีวภาพชุดเดียว**: generated bins ทั้งหมดเป็นการสุ่ม/รวมจาก 4 bin นั้น ไม่สมจริงทางชีวภาพ ใช้ศึกษาการใช้ resource เท่านั้น
- **ช่วงที่เชื่อถือได้ 0.5–3.4 Mbp**: นอกช่วงไม่ทราบพฤติกรรม ใน pilot ที่ >3.9 Mbp ค่า peak ตกเป็น plateau (สาเหตุที่น่าจะเป็นคือ contig ซ้ำ แต่ยังไม่ได้ทดสอบใน CheckM2) bin 5–6 Mbp ให้ค่าแบนที่ ≈ 2.2 GiB — ห้าม extrapolate
- **`input_group` กันเนื้อหาซ้อนกันไม่ได้**: เป็น sha256 ของไฟล์ทุกชนิด รวม generated bins (ไม่ได้จัดกลุ่มตาม `source_bins`) จึงกันเฉพาะไฟล์ที่เหมือนกันทุก byte ไฟล์ต่างกลุ่มที่มี contig ซ้ำกันอาจตกคนละฝั่ง train/test → ความเสี่ยง data leakage ที่ต้องจัดการใน Phase 2
- **Margin 76.3 MiB ที่ 3.4 Mbp**: bin ใหญ่สุดเกือบชน limit ของ NA
- **ไม่มีแถว censored จาก collection runs**: 260 attempt สำเร็จทั้งหมด แถว OOM มีเฉพาะใน unit test fixtures และ dummy smoke runs; **forced-OOM acceptance run ยังไม่ได้ทำ** เส้นทาง censoring จึงมีเพียง unit test รองรับ
- **target เป็นขอบล่าง** (สุ่ม 0.5 วินาที; ไม่นับ shmem/kernel memory)
- **เครื่องเดียว / หนึ่ง run ต่อเงื่อนไข**: CPU ไม่ถูกแยก (ใช้ร่วมกับ host) run 2 และ 3 ไม่มีการรันซ้ำ จึงไม่มีค่าความแปรปรวนระหว่าง run ของทั้งสอง
- แหล่งที่มาของข้อมูลชีวภาพ 4 ไฟล์ อยู่ระหว่างยืนยันกับผู้สนับสนุน

**ถ้อยคำเรื่อง eviction (ตามหลักฐานจริง).** ทั้งสาม collection runs ไม่มีไฟล์ `events.jsonl` (engine เขียนไฟล์นี้เฉพาะเมื่อเห็น `Evicted`/`MemoryPressure`) และทุก attempt มี status `succeeded`
จึง **ไม่พบ** eviction หรือ MemoryPressure ในหลักฐานนี้ แต่ **`make dataset` ไม่ได้ตรวจเรื่องนี้** และ node condition ถูกอ่านครั้งเดียวต่อรอบ ภาวะ MemoryPressure ชั่วครู่ระหว่างสองการอ่านอาจไม่ถูกเห็น
(`agent_memstat.jsonl` มีเก็บไว้แต่ยังไม่ได้วิเคราะห์) จึงไม่ถือเป็นการพิสูจน์ว่า "ไม่มี eviction"

**Acceptance ที่ยังไม่ได้ตรวจ** (`phase1-acceptance.md`: 14 แถว, **ตรวจแล้ว 6**, ยังไม่ได้ตรวจ 8) — Step 7 (forced-OOM, events/Prometheus/feature checks) **ยังไม่ได้ทำ**

| แถว | เรื่อง | สถานะ |
|---|---|---|
| 1 | `make down && make up && make build` จากศูนย์ 2 รอบ บนเครื่อง SELinux | ยังไม่ได้ตรวจ |
| 2a | `make smoke` ผ่านกับโค้ดปัจจุบัน | ยังไม่ได้ตรวจ (ครั้งล่าสุดที่บันทึกว่า passed คือที่ commit `e61e027`) |
| 2b | ฉาก O1 (รัน smoke ซ้ำใน 30 นาทีไม่ผ่านแบบหลอก) | ยังไม่ได้ตรวจ (มี unit test ของกลไก) |
| 3b | Gate run: ไม่มี eviction, `MemoryPressure` ไม่เคยเป็น true | ยังไม่ได้ตรวจ (หลักฐานทางอ้อมเท่านั้น) |
| 4a | Forced OOM กับ VPA (attempt 1 `oom` ที่ 1 GiB → attempt 2 ที่ 1229 MiB) | ยังไม่ได้ตรวจ (ไม่มี run; มี unit test) |
| 4b | Forced OOM กับ NA (2 attempts `oom`, task `failed`) | ยังไม่ได้ตรวจ (ไม่มี run; มี unit test) |
| 7b | `make dataset` ผ่านบน forced-OOM runs | ยังไม่ได้ตรวจ (ไม่มี run) |
| 8 | Dummy workload ผ่าน `make run` (DAG มี dependency) | ยังไม่ได้ตรวจ (มี unit test) |

ตรวจแล้ว: 3a (gate run 10/10 สำเร็จ, ทุกการตัดสินใจมีเหตุผล), 5 (VPA รอบ 4 เป็นต้นไปต่ำกว่า NA, parallelism = ที่พอดี), 6 (generator deterministic — ผ่าน unit test เท่านั้น ไม่ใช่ชุด 60 bin จริง),
7a (`make dataset` ผ่านบน gate + runs 1–3), 9a (test/lint), 9b (unit test ครบ ยกเว้นช่องโหว่: dataset checks 10 จาก 18 ไม่มี test ฝั่ง fail)

---

## 8. แผนถัดไป

ตามตารางในข้อเสนอ:

| ช่วง | งาน |
|---|---|
| 24/11 – 15/12/69 | **ML Test** |
| 15/12/69 – 19/1/70 | **System & Integration** |
| 19/1 – 3/2/70 | **เปรียบเทียบ 4 กลยุทธ์ (UAT)** |

**งานที่ต้องทำ**
1. เปรียบเทียบเทคนิคโมเดล **XGBoost vs PyTorch** บน dataset นี้ (ในกรอบ proof of concept)
2. Implement **Predictive รายไฟล์** และเสียบเข้า engine
3. Implement **HPA-analog**
4. แบ่ง train/test ด้วย **`input_group`** (และตระหนักว่ากันเนื้อหาซ้อนกันไม่ได้ — หัวข้อ 7)
5. ปิดงานค้างของ Phase 1: forced-OOM runs (4a, 4b, 7b), 3 dataset checks ที่ยังไม่ implement, ตรวจ acceptance ข้อที่เหลือ
6. ตัดสินใจเรื่องข้อมูลเพิ่มเติม/ความหลากหลายของ input ให้เหมาะกับการเทรนโมเดล

**สิ่งที่ขออาจารย์ตัดสินใจ**
1. ยืนยันการใช้ engine ของเราแทน Argo Workflows (แถว 1 ในหัวข้อ 6)
2. ยืนยันการใช้ requests == limits และ target = anon peak (แถว 2 และ 4)
3. ยอมรับว่าโมเดล ML เป็น proof of concept บน input ที่หลากหลายจำกัด และอนุญาตให้เปลี่ยนเทคนิคได้ (แถว 6)
4. ลำดับความสำคัญของงานค้างใน Phase 1 (3 checks ที่ยังไม่ implement, forced-OOM runs) เทียบกับการเริ่ม ML Test ตามกำหนด 24/11

---

## ภาคผนวก

### A. Run id ที่ใช้ในรายงาน

| Run | Run id | หมายเหตุ |
|---|---|---|
| Gate | `20261113t161528z-23bb` | NA, 10 generated bins (syn_050–059); เริ่มที่ `442b3a6` ด้วย working tree ที่มีการแก้ไขค้าง (dirty) |
| Collection 1 | `20261117t144835z-b015` | NA, 100 copy bins |
| Collection 2 | `20261117t212859z-034a` | NA 2560Mi, 60 generated bins |
| Collection 3 | `20261118t032242z-c3dc` | VPA-analog, 100 copy bins |

ไดเรกทอรี `runs/` ถูก gitignore: run id ชี้ไปยังโฟลเดอร์ในเครื่อง ไม่ได้อยู่ใน git

### B. Commit

- HEAD ของ branch `phase1` ก่อนเพิ่มรายงานนี้: `49f3149` (`49f314975ffd79b670e7a35d29c7f224b35bef70`)
- Collection runs 1–3 รันที่ `7f29ad5`

### C. วิธีทำซ้ำ (ต้องมี cluster, image และข้อมูลพร้อม; แต่ละ run ใช้ 2–3.5 ชั่วโมง)

```bash
make run WORKLOAD=checkm2 STRATEGY=na  INPUT='synthetic_bins_for_scaling/*.fa'                               # run 1
make run WORKLOAD=checkm2 STRATEGY=na  INPUT='generated_bins/default/syn_*.fa' PARAMS="engine.max_attempts=1"  # run 2
make run WORKLOAD=checkm2 STRATEGY=vpa INPUT='synthetic_bins_for_scaling/*.fa'                               # run 3
```
จากนั้น `make dataset RUN=<run-id>` (Bin generated ต้องสร้างก่อน: `workloads/checkm2/DATA.md`)

### D. ที่ตั้งไฟล์สำคัญ

| ไฟล์ | เนื้อหา |
|---|---|
| `README.md` | manual: ติดตั้ง, make targets, config, SELinux, ข้อจำกัดที่ทราบ |
| `docs/methodology/measurement.md` | วิธีวัด, dataset checks (18 ที่ implement + 3 ที่ขาด), ข้อจำกัด |
| `docs/methodology/strategies.md` | นิยามและพารามิเตอร์ของ 4 กลยุทธ์ |
| `docs/methodology/phase1-collection-results.md` | ผลของ runs 1–3 |
| `docs/methodology/phase1-acceptance.md` | สถานะ acceptance รายข้อ |
| `docs/methodology/synthetic-range-pilot.md` | pilot ของช่วง input สังเคราะห์ |
| `docs/glossary.md` | อภิธานศัพท์ |
| `workloads/checkm2/DATA.md` | ข้อมูล CheckM2, ที่มาของ bin (ยังไม่ยืนยัน) |
| `src/scaler/` | engine, strategies, measurement, dataset |
| `runs/<run-id>/dataset.parquet` | dataset (ในเครื่อง ไม่อยู่ใน git) |
| `docs/reports/figures/` | กราฟ 3 รูปในรายงาน (สร้างจาก `dataset.parquet` ของ run 1–3 ด้วย matplotlib) |
