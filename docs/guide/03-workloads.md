# 03 — Workloads

อ่านไฟล์นี้เมื่อ... จะเตรียมข้อมูล build หรือรัน workload หรือเพิ่ม workload ใหม่

[← 02](02-install.md) · ถัดไป: [04 รันและเฝ้าดู →](04-run-and-monitor.md)

## ศัพท์

- **workload** = ชนิดของงาน หนึ่งโฟลเดอร์ใน `workloads/`; **task** = งานหนึ่งชิ้น (หนึ่ง Pod ต่อการลองหนึ่งครั้ง)
- **batch (run-to-completion)** = งานที่เริ่ม ทำ แล้วจบ
- **DAG** = กราฟลำดับงานแบบไม่วนกลับ บอกว่างานไหนต้องรอใคร; **fan-out** = แตกเป็นหนึ่ง task ต่อหนึ่งไฟล์
- **strategy** = วิธีตัดสินว่าให้ resource เท่าไร: `na` (ค่าคงที่), `vpa` (จากประวัติ), `predictive` (จากโมเดล)
- **OOM** = container ถูก kernel ฆ่าเพราะใช้ memory เกิน limit
- **MiB/Mi** = 1024² byte; **bp/Mbp** = คู่เบส (ความยาว DNA) / ล้านคู่เบส

มี 2 workload: `dummy` และ `checkm2`

ตรวจ `workflow.yaml` — `[รันตรวจแล้ว]`

```bash
.venv/bin/python -m scaler.spec check workloads/dummy
.venv/bin/python -m scaler.spec check workloads/checkm2
```

## รูปแบบคำสั่งและ PARAMS (ใช้กับทุก workload)

`[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make run WORKLOAD=<name> STRATEGY=na|vpa|predictive [INPUT='<glob>'] [PARAMS="section.key=v ..."]
```

- `INPUT` เป็น glob (รูปแบบชื่อไฟล์ เช่น `*.fa`) เทียบกับโฟลเดอร์ของ volume ที่ fan-out ต้องใส่ quote และ**แทนที่** glob ใน `workflow.yaml`
- `PARAMS` คั่นด้วยช่องว่าง ต้องมี section; key ที่ไม่รู้จักเป็น error; ค่าที่ใช้จริงถูกบันทึกใน `run.json`
- `hpa` **ยังไม่ implement**: `STRATEGY=hpa` จะได้ error `unknown strategy`

ค่าเริ่มต้นทั้งหมด (`config/strategies.yaml`)

| Parameter | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `engine.max_attempts` | `3` | จำนวนครั้งสูงสุดต่อ task (retry เฉพาะ OOM) |
| `engine.warmup_margin` | `256Mi` | memory เผื่อของ warm-up Pod |
| `engine.barrier_grace_seconds` | `120` | เวลาเผื่อเหนือ timeout ที่ engine รอแต่ละรอบ |
| `na.parallelism` | `2` | จำนวน task ต่อรอบ |
| `na.cpu` / `na.memory` | `null` | `null` = ใช้ค่าจาก `workflow.yaml` |
| `vpa.percentile` / `vpa.margin` | `0.90` / `0.15` | P90 ของ memory peak ที่ผ่านมา แล้วบวก 15% |
| `vpa.half_life_hours` | `24` | น้ำหนักของตัวอย่างเก่าลดครึ่งทุก 24 ชม. |
| `vpa.min_samples` | `5` | ก่อนครบใช้ค่าตั้งต้น (cold start) |
| `vpa.initial_memory` | `null` | `null` = ค่าจาก `workflow.yaml` |
| `vpa.oom_bump_factor` / `vpa.oom_bump_min` | `1.2` / `100Mi` | ขนาดใหม่หลัง OOM = max(เดิม×1.2, เดิม+100Mi) |
| `vpa.max_parallelism` | `8` | จำนวน task ต่อรอบสูงสุดที่ขอ |
| `predictive.model` | `ml/models/linear_total_length.json` | ไฟล์โมเดล (path จาก root) |
| `predictive.margin` | `200Mi` | เลือกหลัง 64.2 OOM 2/2 ยังไม่ validate; `64.2Mi` = `margin_mib` ของโมเดล |
| `predictive.oom_bump_factor` / `predictive.oom_bump_min` | `1.2` / `100Mi` | เหมือน VPA |
| `checks.prom_rss_tolerance` | `128Mi` / `0.05` | อยู่ใน config แต่**ยังไม่มีโค้ดใช้** |

engine เป็นผู้ตัดสินว่าอะไรใส่ลง node ได้ ถ้าไม่พอจะเลื่อนไปรอบถัดไป ดังนั้นขอ parallelism สูงไม่ได้แปลว่าได้จริง
นิยามเต็ม: [strategies.md](../methodology/strategies.md)

## Workload: `dummy`

### ใช้ทำอะไร / input / output
งานจำลองที่กำหนดการใช้ CPU/memory ได้ ใช้ตรวจว่า cluster, การวัด และ engine ทำงาน
- input: ไม่มีไฟล์ ใช้ `params` ใน `workflow.yaml`
- output: JSON หนึ่งบรรทัดใน log (`requested`, `completed`, `wall_seconds`, `peak_memory_bytes`)
- ข้อมูลที่ต้องเตรียม: ไม่มี

### `workflow.yaml` ทีละ key

| Key | ค่า | ความหมาย |
|---|---|---|
| `name` | `dummy` | ต้องตรงกับชื่อโฟลเดอร์ |
| `image` | `capstone/dummy-stress:0.1.0` | ชื่อ image ที่ build |
| `build.args` | `PYTHON_BASE_IMAGE` | ตัวแปรจาก `versions.env` ส่งตอน build |
| `defaults.resources` | `cpu "1"`, `memory 512Mi` | ขนาดตั้งต้นของ task |
| `defaults.timeout_seconds` | `300` | เวลาสูงสุดต่อ Pod |
| `templates[].name` / `command` | `stress` | คำสั่งใน container; `{{params.x}}` ถูกแทนด้วยค่าของ task |
| `tasks[].name` / `template` / `params` | `small`, `medium`, `large` | 100 / 250 / 400 MiB และ CPU 5 / 10 / 10 วินาที ถือ memory 10 วินาที |
| `tasks[].dependencies` | `medium`, `large` รอ `small` | ลำดับ DAG |
| `tasks[].resources` | `large`: 768Mi | override ค่าตั้งต้น |

argument ของ `stress.py`: [workloads/dummy/README.md](../../workloads/dummy/README.md)
(README นั้นกล่าวถึง `DUMMY_IMAGE` ใน `cluster.env` ซึ่งไม่มีแล้ว ชื่อ image อยู่ใน `workflow.yaml`)

### Build และ run (ต้อง `make up` ก่อน) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make build WORKLOAD=dummy                  # หรือ make build-dummy
make smoke                                 # build dummy + รัน Pod ทดสอบ ok / oom / throttle
make run WORKLOAD=dummy STRATEGY=na
make run WORKLOAD=dummy STRATEGY=na PARAMS="na.memory=1Gi na.parallelism=1"
make run WORKLOAD=dummy STRATEGY=vpa       # มีแค่ 3 task จึงเป็น cold start ทั้งหมด (min_samples 5)
```

`predictive` กับ dummy: ไม่มี feature `total_length` จึงได้ค่าตั้งต้นเหมือน NA

### ผลที่ควรเห็นและเวลา
- `make smoke`: ตารางสรุป โดย `ok` และ `throttle` สำเร็จ, `oom` ถูกจับเป็น OOM (ตั้งใจให้ OOM); run ที่บันทึกใช้ ~35–56 วินาที (ไม่รวม build)
- `make run`: จบด้วย `==> run <run-id> completed: {...}` 3 task ใน 2 รอบ; มี run ที่บันทึกไว้ 1 run ใช้ ~65 วินาที
  แต่รันก่อน commit ของ engine ด้วย working tree ที่แก้ค้าง จึง**ไม่ถือเป็นหลักฐาน acceptance** ([ข้อ 8](../methodology/phase1-acceptance.md))
- ถ้าไม่ผ่าน: `runs/<run-id>/logs/` และ [07](07-troubleshooting-and-glossary.md)

## Workload: `checkm2`

### ใช้ทำอะไร / input / output
**CheckM2** ประเมินคุณภาพ **genome bin** (ไฟล์ FASTA = ไฟล์ข้อความของลำดับ DNA เป็นท่อน ๆ เรียก contig)
- input: หนึ่ง bin ต่อ task (flat DAG ไม่มี dependency)
- output: ค่า completeness/contamination หนึ่งแถว พิมพ์ใน log ด้วย prefix `CHECKM2_REPORT` และกลายเป็นคอลัมน์ `posthoc_*`
- ไฟล์ใน `/output` ของ Pod เป็น scratch และหายเมื่อ Pod ถูกลบ

### เตรียมข้อมูล (ไม่อยู่ใน git)
วางใต้ `workloads/checkm2/` (หรือ `<WORKLOAD_DATA_DIR>/checkm2/`)

| Path ใต้ `workloads/checkm2/` | คืออะไร | ได้จากไหน |
|---|---|---|
| `checkm2_database/CheckM2_database/uniref100.KO.1.dmnd` | ฐานข้อมูล 3,082,500,605 bytes | `checkm2 database --download --path <dir>` `[อ้างจากโค้ด ยังไม่ได้รัน]` (CheckM2 1.0.2) ตาม [DATA.md](../../workloads/checkm2/DATA.md); **TODO(owner):** วิธีรันคำสั่งนี้บนเครื่องใหม่ยังไม่ได้บันทึก |
| `bins/*.fa` | bin จริง 4 ไฟล์ | **TODO(owner):** ที่มา ขั้นตอนดาวน์โหลด/binning และสิทธิ์ใช้งานยังไม่ได้บันทึก ตอนนี้ต้องขอจากเจ้าของโปรเจกต์ |
| `synthetic_bins_for_scaling/*.fa` | สำเนา byte-identical 100 ไฟล์ (bin ละ 25) | คัดลอกจาก `bins/` (ข้างล่าง) |
| `generated_bins/default/` | bin สังเคราะห์ 60 ไฟล์ + `manifest.csv` | `tools/make_synthetic.py` (ข้างล่าง) |

**1. สร้างสำเนา 100 ไฟล์** — `[อ้างจากโค้ด ยังไม่ได้รัน]` (ลำดับชื่อตาม DATA.md)

```bash
cd workloads/checkm2
mkdir -p synthetic_bins_for_scaling
src=(metabat2_rice_ce1_bin1 metabat2_rice_medium_bin1 semibin2_rice_medium_bin1 semibin2_rice_medium_bin2)
for n in $(seq 1 100); do cp "bins/${src[(n-1)%4]}.fa" "synthetic_bins_for_scaling/bin_synth_$n.fa"; done
cd ../..
```

**2. สร้าง generated bins** — `[อ้างจากโค้ด ยังไม่ได้รัน]` **เขียนทับชุดเดิมใน `generated_bins/default/`**

```bash
cd workloads/checkm2
python3 tools/make_synthetic.py set --bins bins --out generated_bins/default --seed 42
cd ../..
```

ค่าเริ่มต้นของเครื่องมือคือ 60 ไฟล์ ช่วง 0.5–3.4 Mbp ชุด pilot ใช้ `--out generated_bins/pilot --count 8`
**bin สังเคราะห์ไม่สมจริงทางชีววิทยา** ใช้ศึกษาการใช้ resource เท่านั้น

**3. ตรวจ checksum** (ฐานข้อมูล, bin จริง, สำเนา) — `[รันตรวจแล้ว]`

```bash
cd workloads/checkm2 && sha256sum -c DATA.sha256 --quiet; cd ../..
```

ควรเห็น: ไม่มี output (ผ่าน) · ถ้า `FAILED`: ไฟล์หรือเวอร์ชันฐานข้อมูลต่างจากเดิม ผลจะเทียบกันไม่ได้
checksum ของ generated bins ดูใน `manifest.csv` หรือตารางใน DATA.md

### `workflow.yaml` ทีละ key

| Key | ค่า | ความหมาย |
|---|---|---|
| `name`, `image` | `checkm2`, `capstone/checkm2:0.1.0` | ชื่อและ image |
| `build.args` | `CHECKM2_BASE_IMAGE`, `MINIFORGE_VERSION`, `MINIFORGE_SHA256` | จาก `versions.env` |
| `features` | `features.py` | feature ก่อนรัน: `file_size_bytes`, `n_contigs`, `total_length`, `gc_content`, `n50`, `longest_contig` |
| `posthoc` | `posthoc.py` | อ่านผลจาก log (ไม่ใช้เป็น input ของโมเดล) |
| `warmup.volumes` | `[database]` | อ่านฐานข้อมูลเข้า page cache (cache ไฟล์ใน RAM) ก่อนรอบแรก |
| `defaults.resources` | `cpu "1"`, `memory 2560Mi` | ค่าของ NA, cold start ของ VPA, เพดานของ Predictive |
| `defaults.timeout_seconds` | `1800` | เวลาสูงสุดต่อ Pod |
| `volumes[database]` | `data_path checkm2/checkm2_database` → `/database` | read-only; `data_path` เทียบกับ `WORKLOAD_DATA_DIR` |
| `volumes[inputs]` | `data_path checkm2` → `/data` | read-only |
| `volumes[output]` | `scratch: true` → `/output` | พื้นที่ชั่วคราว |
| `templates[predict].command` | `/workspace/process_one_bin.sh {{item.path}} --lowmem` | ต้องมี `--lowmem` โหมดปกติไม่พอใน agent 6g |
| `tasks[assess].for_each` | `volume: inputs`, `glob: "bins/*.fa"` | fan-out; `INPUT` แทนที่ glob นี้ |

config อื่นที่เกี่ยว: `config/strategies.yaml`, `cluster/versions.env`, `WORKLOAD_DATA_DIR` ใน `cluster/cluster.env`

### Build — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make build WORKLOAD=checkm2
```

ควรเห็น: `disk ok:` แล้ว `importing capstone/checkm2:0.1.0 ... into k3d-capstone-agent-0 only` และมีไฟล์ใน `runs/images/` ·
ถ้าไม่ผ่าน: พื้นที่ดิสก์, อินเทอร์เน็ต (ดาวน์โหลด Miniforge และแพ็กเกจ conda) · เวลา build ไม่มีบันทึก

### Run — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
# ลองเร็ว: bin จริง 4 ไฟล์ (glob เริ่มต้น)
make run WORKLOAD=checkm2 STRATEGY=na
make run WORKLOAD=checkm2 STRATEGY=vpa
make run WORKLOAD=checkm2 STRATEGY=predictive PARAMS="predictive.margin=200Mi"

# ชุดเก็บข้อมูล (หลายชั่วโมง ใช้ tmux ดู 04)
make run WORKLOAD=checkm2 STRATEGY=na INPUT='synthetic_bins_for_scaling/*.fa'
make run WORKLOAD=checkm2 STRATEGY=na INPUT='generated_bins/default/syn_*.fa' PARAMS="engine.max_attempts=1"
make run WORKLOAD=checkm2 STRATEGY=vpa INPUT='synthetic_bins_for_scaling/*.fa'
make run WORKLOAD=checkm2 STRATEGY=predictive INPUT='generated_bins/default/syn_*.fa' PARAMS="predictive.margin=200Mi"
```

**คำเตือน Predictive:** ค่าเริ่มต้นคือ `predictive.margin=200Mi` (ไม่ใช่ 64.2 MiB ในไฟล์โมเดล ซึ่งทำให้ OOM ในครั้งแรก 2 จาก 2 งาน)
([smoke](../reports/predictive-margin-smoke.md)) ค่า 200Mi เลือกหลังเห็นผลนั้น **ยังไม่ได้ validate**

### ผลที่ควรเห็นและเวลา (จาก `runs/*/run.json`)

สำเร็จ = จบด้วย `==> run <run-id> completed:` และ `task_status` เป็น `succeeded` ครบ
(`completed` หมายถึง engine ทำงานจนจบ ไม่ได้แปลว่าทุก task สำเร็จ ต้องดู `task_status`)

| Input | Task | Strategy | เวลารวม | Run id |
|---|---|---|---|---|
| `bins/*.fa` | 4 | na | ~9 นาที (551 s) | `20261112t191115z-fe2f` |
| `bins/*.fa` | 4 | vpa | ~9 นาที | `20261112t193333z-5751` |
| `bins/*.fa` | 4 | predictive 200Mi | ~11 นาที | `20261205t041631z-2202` |
| `bins/*.fa` | 4 | predictive ค่าเริ่มต้น (มี OOM 2) | ~13 นาที | `20261204t211617z-d25a` |
| `generated_bins/default/syn_05*.fa` | 10 | na | ~38 นาที | `20261113t161528z-23bb` |
| `generated_bins/default/syn_*.fa` | 60 | na | 2 ชม. 12 นาที | `20261117t212859z-034a` |
| `generated_bins/default/syn_*.fa` | 60 | predictive 200Mi | 2 ชม. 15 นาที | `20261205t050833z-e777` |
| `synthetic_bins_for_scaling/*.fa` | 100 | na | 3 ชม. 18 นาที | `20261117t144835z-b015` |
| `synthetic_bins_for_scaling/*.fa` | 100 | vpa | 3 ชม. 19 นาที | `20261118t032242z-c3dc` |

เวลาจากเครื่องเดียว เครื่องอื่นจะต่าง

## เพิ่ม workload ใหม่

ไม่ต้องแก้ `src/scaler/`

1. สร้าง `workloads/<name>/` มี `Dockerfile`, `workflow.yaml` (`name` = ชื่อโฟลเดอร์), `README.md`
2. image ต้องมี `/bin/sh`, `date +%s%N` (GNU date) และ `sleep` รับทศนิยมได้ ([measurement.md ข้อ 7](../methodology/measurement.md))
3. `command` ใน template ต้องระบุคำสั่งเต็ม เพราะแทน `ENTRYPOINT` ของ image
4. key ที่รองรับ: `name`, `image`, `templates`, `tasks` (บังคับ) และ `build`, `features`, `defaults`, `volumes`, `warmup`, `posthoc`; schema และ placeholder (`{{item.path}}`, `{{item.name}}`, `{{item.stem}}`, `{{task.id}}`, `{{params.<key>}}`) ดูหัวไฟล์ `src/scaler/spec.py`
5. (ไม่บังคับ) `features.py` ที่มี `features(path) -> dict` และ `input_group(path) -> str`; `posthoc.py` ที่มี `parse(log) -> dict`
6. ข้อมูลก้อนใหญ่วางใต้ `WORKLOAD_DATA_DIR`, เพิ่มใน `.gitignore`, เขียนที่มาและ checksum ใน `DATA.md`
7. ตรวจ แล้ว build และ run — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
.venv/bin/python -m scaler.spec check workloads/<name>
make build WORKLOAD=<name>
make run WORKLOAD=<name> STRATEGY=na
```

โมเดลที่มีอยู่เทรนจาก CheckM2 เท่านั้น อย่าใช้ `predictive` กับ workload อื่น (ถ้า workload มี feature ชื่อ `total_length`
โมเดลจะถูกใช้โดยไม่รู้ว่าเป็นคนละงาน)
