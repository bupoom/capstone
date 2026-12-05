# ข้อสังเกต: จุดที่น่าจะเป็นปัญหา และฟีเจอร์ที่ควรเพิ่มใน Phase ถัดไป

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

[← ส่วนที่ 0](00-overview.md)

> ตรวจเมื่อ 2026-11-09 จาก commit `86871ad` (+ การแก้ `.gitignore` ที่ยังไม่ commit) — **ไม่ได้แก้โค้ดใด ๆ**
> ทุกข้อมีที่มาเป็น file:line; ข้อที่ไม่ได้ทดลองรันจริงเขียนว่า "อนุมานจากโค้ด"

---

## 1. หลักการออกแบบที่ใช้เป็นเกณฑ์

รวบรวมจาก `docs/prompts/phase0.md` และ `README.md` (Design decisions):

| # | หลักการ | ที่มา |
|---|---|---|
| P1 | **ความแม่นยำของการวัด** สำคัญกว่าฟีเจอร์ | `phase0.md:7-8` |
| P2 | **ทำซ้ำได้ (reproducible)**: ล็อกทุกเวอร์ชันไว้ในไฟล์เดียว ไม่ใช้ "latest" | `phase0.md:29-30`, `README.md:121-122` |
| P3 | **ค่าที่ปรับได้ทุกตัวอยู่ในไฟล์ config** ไม่เขียนตายตัวในสคริปต์ | `phase0.md:31-32` |
| P4 | **Idempotent**: `up` รันซ้ำได้ปลอดภัย, `down` ลบทุกอย่าง | `phase0.md:33` |
| P5 | **ล้มให้ชัด**: `set -euo pipefail` + ข้อความ error ที่อ่านเข้าใจ | `phase0.md:34` |
| P6 | **ไม่เอาผลจากต่างเครื่องมาปนกัน** (บันทึก host-spec ทุกการรัน) | `phase0.md:94-95`, `README.md:157-158` |
| P7 | **แยก Pod ทดลองออกจากระบบ** (agent ที่ติด taint, ไม่ใช้หน่วยความจำร่วม) | `README.md:123-124` |
| P8 | **ไม่ใช้ฟีเจอร์เฉพาะ cloud** และใช้สคริปต์ชุดเดิมได้ทั้ง WSL และ VM | `phase0.md:24-28` |
| P9 | **ทุกการเข้าถึง cluster ใช้ context ของโปรเจกต์เท่านั้น** | `README.md:133-134` |

---

## 2. จุดที่น่าจะเป็นปัญหา

ระดับความรุนแรง: 🔴 สูง (ทำให้ผลวัดผิดหรือเชื่อไม่ได้) · 🟠 กลาง (ขัดหลักการ / ทำให้สับสนหรือพังในบางกรณี) · 🟢 ต่ำ (ความเรียบร้อย)

### 2.1 ความแม่นยำของการวัด (P1)

**🔴 O1 — smoke test อาจหยิบ metric ของรอบก่อนมาใช้ และผ่านแบบผิด ๆ**
- `smoke.py:138` และ `:151` ใช้ `max_over_time(...[30m])` โดยเลือกด้วย `namespace`, `pod`, `container` เท่านั้น
- ชื่อ Pod ตายตัว (`smoke-ok`, `smoke-oom`, `smoke-throttle` — `smoke.py:37-38`) → ถ้ารัน `make smoke` ซ้ำภายใน 30 นาที Prometheus จะมี
  series ของ Pod รอบเก่า (ต่าง `id`/uid) อยู่ในหน้าต่างด้วย
- `prom_value` เอาแค่ `result[0]` (`smoke.py:101`) → อาจได้ค่าของรอบเก่า และ `wait_for_series` คืนค่าทันที (`smoke.py:108`)
  แม้ Pod รอบใหม่ยังไม่มี sample เลย → การตรวจว่า "Prometheus เห็น Pod นี้" **ผ่านได้ทั้งที่ไม่จริง**
- (อนุมานจากโค้ดและพฤติกรรมปกติของ Prometheus — ไม่ได้รันทดลอง)
- **แนวทางแก้:** ใส่ run-id เป็น label ของ Pod หรือในชื่อ Pod, เลือก series ด้วย `uid` ของ Pod (join กับ `kube_pod_info`), และจำกัดช่วงเวลาให้ตรงกับอายุ Pod (`[<วินาทีที่รัน>s]` หรือ `query_range` ตั้งแต่ start ถึง end)

**🔴 O2 — Prometheus ยังไม่ใช่แหล่งข้อมูล peak memory ที่เชื่อได้ และ workload จริงไม่มีตัววัดของตัวเอง**
- README ยอมรับไว้เองว่าค่าที่สุ่มวัดต่ำกว่าความจริงมาก (`README.md:190-196`: OOM ที่ 256 MiB แต่ Prometheus เห็นแค่ 186–198 MiB)
- ตอนนี้ค่าที่แม่นมาจาก `stress.py` อ่าน `memory.peak` เองตอนจบ (`stress.py:110-117`) — **workload จริงอย่าง CheckM2 ไม่ได้ทำแบบนี้**
- กลยุทธ์ VPA-like และ ML-predicted ใน phase ถัดไปต้องใช้ peak memory เป็นข้อมูลตั้งต้น → ถ้าใช้ค่าจาก Prometheus โมเดลจะเรียนจากค่าที่ต่ำกว่าจริงตลอด
- **แนวทางแก้:** ดู F3 (collector อ่าน `memory.peak` จาก cgroup)

**🟠 O3 — Pod ใน smoke test รันพร้อมกันบน CPU ที่ไม่ได้แยกกัน**
- `smoke.py:198-202` สร้างทั้ง 3 Pod พร้อมกัน; comment `smoke.py:80` บอกว่า Guaranteed QoS "keeps the cases independent" แต่
  QoS แยกได้แค่ **การจอง/การไล่ Pod** ไม่ได้ผูก core (ไม่ได้เปิด CPU Manager แบบ static) และ node ทุกตัวใช้ core ทั้งหมดของเครื่องร่วมกัน (`README.md:179-180`)
- ตัวเลข throttling/wall time ของเคส `throttle` จึงขึ้นกับเคส `ok` ที่ใช้ CPU 1 core ในเวลาเดียวกัน
- **แนวทางแก้:** รันเคสที่วัด CPU แยกเดี่ยว ๆ หรือดู F7 (แยก CPU)

**🟠 O4 — Prometheus อาจ OOM กลางการทดลอง และข้อมูลจะหายหมด**
- Prometheus มี limit 1Gi (`monitoring-values.yaml:115`) เก็บแบบ emptyDir (`:106`) scrape ทุก 5s เก็บ 24h
- ใน phase ถัดไปที่มี Pod เป็นร้อยตัว (เช่น `synthetic_bins_for_scaling/` มี 100 ไฟล์ = 100 Pod) จำนวน series จะเพิ่มมาก ถ้าโดน OOM แล้วรีสตาร์ต ข้อมูลทั้งหมดจะหาย
- **แนวทางแก้:** export ข้อมูลของแต่ละ run ทันทีที่ run จบ (F4) และ monitor หน่วยความจำของ Prometheus เอง

**🟢 O5 — metric `container_memory_swap` ถูกเก็บไว้ แต่ไม่มีโค้ดตรวจ**
- เก็บไว้ "เพื่อพิสูจน์ว่า Pod ไม่ swap" (`monitoring-values.yaml:31-34`) แต่ `smoke.py` ไม่ได้ query ค่านี้ (ค้น `grep -rn memory_swap cluster` เจอแค่ comment)
- **แนวทางแก้:** เพิ่มเงื่อนไขใน smoke ว่า `max_over_time(container_memory_swap{...})` ต้องเท่ากับ 0

### 2.2 ความทำซ้ำได้ (P2, P6)

**🔴 O6 — image ของ workload ไม่ได้ถูกล็อกด้วยเนื้อหา**
- `DUMMY_IMAGE=capstone/dummy-stress:0.1.0` (`config/cluster.env.example:48`) ถูก build ใหม่ทุกครั้งที่ `make smoke` (`Makefile:39`) → แก้ `stress.py` แล้ว tag ยังเหมือนเดิม
- `host_spec.py` บันทึกแค่ **ชื่อ** image (`RECORDED_CONFIG`, `host_spec.py:18`) ไม่ได้บันทึก digest → ผลสองรอบที่ใช้ "image เดียวกัน" อาจรันโค้ดต่างกัน
- base image ก็ล็อกแค่ tag (`versions.env:12`) ซึ่งผู้ดูแล image สามารถ push ทับ tag เดิมได้
- **แนวทางแก้:** บันทึก image ID/digest ลง host-spec หรือ run record, ล็อก base image ด้วย `@sha256:...`, และสร้าง tag จาก hash ของ build context

**🟠 O7 — โค้ดของ workload จริงไม่ได้อยู่ใน git แล้ว**
- `.gitignore:21-22` (`workloads/*`, `!workloads/dummy/`) ทำให้ `Dockerfile.checkm2-standalone` และ `process_one_bin.sh` ไม่มีประวัติใน git
- ผลคือขัดกับ P2: phase ถัดไปจะวัด workload ที่ไม่มีใครย้อนดูได้ว่าตอนนั้นใช้ Dockerfile และสคริปต์เวอร์ชันไหน
- **ที่จำเป็นต้อง ignore จริง ๆ คือข้อมูลขนาดใหญ่:** `checkm2_database/` (~2.9 GB), `synthetic_bins_for_scaling/` (~105 MB), `bins/` (~4.2 MB)
- **แนวทางแก้ (ถ้าต้องการ):** ignore เฉพาะโฟลเดอร์ข้อมูล และ commit ไฟล์โค้ดของ workload พร้อมบันทึก checksum ของข้อมูลไว้

**🟠 O8 — แก้ค่าของ node แล้ว `make up` แค่เตือน ไม่ได้ตรวจว่า cluster ตรงกับ config**
- `up.sh:10` แค่ warn ทุกครั้งที่ cluster มีอยู่แล้ว ไม่ว่าจะแก้ค่าจริงหรือไม่ → คนจะชินจนมองข้ามคำเตือน
- ถ้าแก้ `AGENT_MEMORY` หรือ `AGENT_CADVISOR_HOUSEKEEPING_INTERVAL` แล้วลืม `make down` จะได้ cluster ที่ไม่ตรงกับ config แต่ `host_spec.py:116` จะบันทึกค่า **จาก config** ไม่ใช่ค่าจริงของ node → บันทึกการทดลองผิด (อนุมานจากโค้ด)
- **แนวทางแก้:** ตอนสร้าง cluster ให้บันทึก hash ของ config ระดับ node ไว้ (เช่น เป็น label ของ node) แล้ว `up.sh` เทียบ hash ถ้าไม่ตรงให้ล้ม; host-spec อ่านค่าจริงจาก node (มี capacity/allocatable อยู่แล้วที่ `host_spec.py:85-86`)

**🟢 O9 — `git_dirty` เป็น `false` เมื่อเรียก git ไม่สำเร็จ**
- `host_spec.py:99` คือ `bool(run(...))` ถ้า git ล้ม `run` คืน `None` → `False` ซึ่งดูเหมือน "ไม่มีไฟล์ค้าง commit"
- **แนวทางแก้:** ให้คืน `null` เมื่อไม่รู้

**🟢 O10 — บันทึกการรันยังไม่แยกตาม run**
- `OUT ?= runs/host-spec.json` (`Makefile:12`) เขียนทับไฟล์เดิมทุกครั้ง
- **แนวทางแก้:** ใช้โครงสร้าง `runs/<run-id>/` (F4)

### 2.3 Config (P3, P5)

**🟠 O11 — ค่า config ไม่ถูกตรวจรูปแบบ**
- `require_var` ตรวจแค่ว่าไม่ว่าง (`lib.sh:21`) → ค่าอย่าง `API_PORT=abc`, `PROM_SCRAPE_INTERVAL=5`, `AGENT_KUBE_RESERVED_MEMORY=400MB` จะไปพังที่ k3d/helm/kubelet ด้วยข้อความที่อ่านยาก (ขัด P5)
- `MIN_*_VERSION` ไม่อยู่ใน `require_var`: ถ้าตั้งเป็นค่าว่าง การตรวจเวอร์ชันจะถูกปิดไปเงียบ ๆ (ทดลองแล้วด้วย `version_ge` เดียวกับ `check-requirements.sh:11`)
- **แนวทางแก้:** เพิ่มการตรวจรูปแบบ (port เป็นตัวเลข, interval ลงท้าย `s`, quantity ของ Kubernetes) ไว้ที่เดียว อาจเป็น Python ตัวช่วย

**🟠 O12 — เปลี่ยนชื่อแล้วของเก่าค้างเป็น "กำพร้า" (ขัด P4: down ต้องลบทุกอย่าง)**
- เปลี่ยน `CLUSTER_NAME` → `down.sh` ใช้ชื่อใหม่ (`down.sh:9,17`) จึงหา cluster เก่าไม่เจอ
- เปลี่ยน `HELM_RELEASE` หรือ `MONITORING_NAMESPACE` → `make up` ติดตั้งชุดใหม่ซ้อน ชุดเก่ายังกิน RAM บน server node (3g)
- **แนวทางแก้:** `up.sh` ตรวจว่ามี release ของ kube-prometheus-stack ชื่ออื่นอยู่หรือไม่, `down.sh` เพิ่มโหมดลบทุก cluster ที่ติด label ของโปรเจกต์

**🟠 O13 — ค่า reservation ต้องคำนวณเองให้ตรงกับ `AGENT_MEMORY`**
- `AGENT_KUBE_RESERVED_MEMORY=400Mi` คิดมาจาก 256Mi + ~2.4% ของ 6g (`config/cluster.env.example:17-19`) ถ้าเปลี่ยน `AGENT_MEMORY` คนต้องจำไปแก้คู่กันเอง (`README.md:177`)
- **แนวทางแก้:** คำนวณค่าเริ่มต้นจาก `AGENT_MEMORY` ใน `lib.sh` (ยังให้ override ได้) หรือให้ `node_report.py` เตือนเมื่อส่วนที่เหลือจริงให้ kubelet ต่ำกว่าเกณฑ์

**🟢 O14 — ค่าที่ซ้ำกันหลายที่และเขียนตายตัว**
- ชื่อ Secret `grafana-admin` และ key ของมันเขียนซ้ำ 2 ที่ (`install-monitoring.sh:16,19,20` กับ `monitoring-values.yaml:121-123`)
- `fullnameOverride: kps` (`monitoring-values.yaml:7`) ถูก `--set-string` ทับทุกครั้ง (`install-monitoring.sh:31`) แก้ในไฟล์ไปก็ไม่มีผล
- ชื่อ `agent-0` (`lib.sh:51`) ผูกกับ `agents: 1` (`k3d-config.yaml:8`) โดยไม่มีตัวแปรร่วม → เพิ่ม agent แล้ว `check-requirements.sh:89` และ `node_report.py` ไม่เห็น agent ตัวใหม่

### 2.4 คุณภาพโค้ดและการทดสอบ

**🟠 O15 — ตรรกะแปลงหน่วยหน่วยความจำซ้ำกันสองที่**
- `to_mib` ใน bash (`check-requirements.sh:14-24`) กับ `parse_docker_memory` ใน Python (`kube_units.py:17-23`) ทำงานเดียวกันแต่ปัดเศษต่างกัน
- ถ้า `to_mib` แปลงค่าไม่ได้จะเรียก `die` (`:17`) ทำให้หยุดทันทีแทนที่จะนับเป็น failure แล้วตรวจข้ออื่นต่อ
- `parse_memory` ไม่รองรับหน่วย `Pi`/`Ei`/`P`/`E` และค่าแบบ `1e3` (`kube_units.py:3-4`)

**🟠 O16 — test ครอบคลุมน้อย และสคริปต์ bash ไม่ถูก lint**
- unit test มีแค่ `kube_units` กับ argument ของ `stress.py` (`tests/`) ส่วน logic ที่สำคัญที่สุด (`smoke.py:evaluate`, `node_report.py` ส่วนตรวจ, การสร้าง URL ใน `prom.py`) ไม่มี test
- `make lint` ตรวจแค่ Python (`Makefile:55`) แม้สคริปต์จะมี comment `# shellcheck source=/dev/null` (`lib.sh:34,36`) ซึ่งแสดงว่าตั้งใจให้ผ่าน shellcheck
- **แนวทางแก้:** แยก logic ออกจากการเรียก `kubectl` แล้ว test ด้วยข้อมูล JSON ตัวอย่าง, เพิ่ม `shellcheck` เป็นเครื่องมือเสริม (ข้ามได้ถ้าไม่มีติดตั้ง)

**🟢 O17 — timeout ของ smoke นับจากตอนเริ่มรอแต่ละ Pod**
- `wait_for_completion` ถูกเรียกทีละ Pod ตามลำดับ (`smoke.py:203-205`) Pod หลัง ๆ จึงได้เวลาจริงมากกว่า `SMOKE_POD_TIMEOUT_SECONDS`

**🟢 O18 — แพ็กเกจ `src/scaler` ยังว่าง และ `logging.py` ไม่ได้ถูกใช้**
- สคริปต์ทั้งหมดใช้ `print`/`printf` ของตัวเอง; `setup_logging` และ `SCALER_LOG_LEVEL` (`logging.py:9-27`) ไม่มีใครเรียก — เป็นเรื่องปกติของ phase 0 แต่ phase ถัดไปควรเริ่มใช้

### 2.5 ข้อจำกัดของโครงสร้างที่จะชนกับ workload จริง

**🟠 O19 — การส่ง image แบบ `k3d image import` ไม่เหมาะกับ image ขนาดใหญ่**
- CheckM2 รวม database ~3 GB ไว้ใน image (`workloads/checkm2/README.md`: "Database (~3GB) is small enough to bundle directly")
- `k3d image import` copy image เข้า **ทุก node** รวม server (`build-dummy.sh:14`) → ใช้ดิสก์หลายเท่า และ agent มีเกณฑ์ไล่ Pod เมื่อ `imagefs.available<5%` (`k3d-config.yaml:40`)
- `build-dummy.sh` เขียนเจาะจงสำหรับ dummy ใช้กับ workload อื่นไม่ได้
- **แนวทางแก้:** ทำ `build-workload.sh <name>` แบบทั่วไป, import เฉพาะ agent (`k3d image import --nodes` [ต้องตรวจว่า k3d เวอร์ชันที่ใช้รองรับ]) หรือใช้ registry ในเครื่องที่ k3d สร้างให้, หรือ mount database เข้า node ผ่าน `volumes:` ใน k3d config (ตอนนี้ยังไม่มีส่วนนี้)

**🟠 O20 — ช่องทางคุยกับ Kubernetes/Prometheus ยังเป็นการเรียก `kubectl` ผ่าน subprocess**
- `prom.py:26-31` และ `smoke.py:53-60` เรียก `kubectl` หนึ่งโปรเซสต่อหนึ่ง request และรอผลด้วยการ poll ทุก 2-3 วินาที
- เพียงพอสำหรับ smoke test แต่ controller ที่ต้องจัดการ Pod เป็นร้อยตัวพร้อมกันจะช้าและเปลือง CPU บนเครื่องที่ CPU ไม่ได้แยก (ทำให้การวัดมีสัญญาณรบกวนเพิ่ม ขัด P1)

**🟢 O21 — `make up` บังคับให้ target ทุกตัว "up"**
- `prom.py:65-69` ถือว่าล้มถ้ามี target ใดไม่ up ซึ่งถูกต้องสำหรับ phase 0 แต่ถ้า phase ถัดไปมี ServiceMonitor/PodMonitor สำหรับ Pod อายุสั้น `make up` อาจล้มโดยไม่จำเป็น

---

## 3. ฟีเจอร์ที่ควรหรือน่าจะเพิ่มใน Phase ถัดไป

> ใน repo มีเอกสารแค่ Phase 0 จึงไม่รู้ว่า phase ถัดไปวางแผนไว้อย่างไร รายการนี้อิงจากเป้าหมายที่เขียนไว้ใน `phase0.md:4-8,148-152`
> และปัญหาในหัวข้อ 2 — ลำดับเป็นข้อเสนอ ไม่ใช่แผนที่มีอยู่

### กลุ่ม A — พื้นฐานที่ควรทำก่อนเริ่มทดลองจริง (แก้ปัญหาในหัวข้อ 2)

| # | ฟีเจอร์ | แก้ปัญหา | รายละเอียด |
|---|---|---|---|
| F1 | **Run ID + run record** | O1, O6, O10 | ทุกการรันได้ `runs/<run-id>/` ที่มี host-spec, git commit, image digest, snapshot ของ config, strategy ที่ใช้; ติด label `capstone/run-id` ให้ทุก Pod |
| F2 | **ตรวจ config ก่อนใช้** | O8, O11, O12, O13 | ตรวจรูปแบบค่า, คำนวณ reservation จาก `AGENT_MEMORY`, เทียบ hash ของค่าระดับ node กับ cluster ที่รันอยู่ |
| F3 | **เก็บ peak memory ของจริง** | O2 | เก็บ `memory.peak` ของ cgroup แต่ละ container ก่อน container หายไป เช่น wrapper entrypoint ที่พิมพ์ `memory.peak` ตอนจบ (แบบที่ `stress.py` ทำ) หรือ DaemonSet บน agent ที่อ่าน cgroup ของ Pod ถี่ ๆ แล้วเก็บค่าสุดท้าย |
| F4 | **Export ข้อมูลของแต่ละ run** | O4 | เมื่อ run จบ ให้ดึง `query_range` ของ metric ที่ต้องใช้ (CPU, working set, throttling, swap) ในช่วงเวลาของ run ไปเก็บเป็น CSV/Parquet ใน `runs/<run-id>/` (comment `monitoring-values.yaml:104-105` วางแผนไว้แล้ว) |
| F5 | **Build/import workload แบบทั่วไป** | O19 | `make build WORKLOAD=checkm2` ที่ใช้ได้ทุก workload และรองรับ image ใหญ่ |
| F6 | **Kubernetes client ใน Python** | O20 | ใช้ไลบรารี `kubernetes` (official client) ใน `src/scaler` และใช้ **watch** รอ Pod แทนการ poll; คุย Prometheus ผ่าน HTTP โดยตรง |
| F7 | **แยก CPU ของ agent** (ถ้าต้องการวัด CPU จริงจัง) | O3 | ตั้ง kubelet `--cpu-manager-policy=static` + `--reserved-cpus` บน agent และจำกัด cpuset ของ container agent [ต้องตรวจว่า k3d ตั้ง CPU limit/cpuset ของ node ได้อย่างไร] |
| F8 | **Test + lint เพิ่ม** | O15, O16 | test `evaluate`/`node_report`/`prom` ด้วย JSON ตัวอย่าง, รวมการแปลงหน่วยไว้ที่เดียว, เพิ่ม shellcheck |

### กลุ่ม B — แกนหลักของระบบตามเป้าหมาย (`phase0.md:4-8`)

| # | ฟีเจอร์ | รายละเอียด |
|---|---|---|
| F9 | **Task/Workflow spec** | ไฟล์ YAML บรรยายงาน: image, args, input, การพึ่งพากันระหว่างงาน, ทรัพยากรเริ่มต้น — CheckM2 เป็นแบบ "1 bin = 1 Pod ไม่ขึ้นต่อกัน" (`workloads/checkm2/README.md`) จึงเป็น DAG แบบแบนที่ดีสำหรับเริ่มต้น |
| F10 | **DAG engine** | เรียงลำดับงาน (topological sort), จำกัดจำนวนงานที่รันพร้อมกัน (queue), retry, ติดตามสถานะ; สร้าง Pod ตรงผ่าน API (ไม่ใช้ Argo, `phase0.md:6`) โดยใช้ `pod_manifest` ใน `smoke.py:63-84` เป็นต้นแบบได้ (nodeSelector + toleration + Guaranteed QoS) |
| F11 | **Strategy interface** | interface เดียวที่ทุกกลยุทธ์ใช้ร่วมกัน: "ให้ request/limit เท่าไรกับงานนี้" และ "ทำอย่างไรเมื่อ OOMKilled" — แล้วทำ 4 แบบ: fixed, HPA-like (ปรับจำนวนงานที่รันพร้อมกันตาม queue/การใช้ทรัพยากร), VPA-like (ปรับ request จากประวัติ peak + retry ด้วย memory มากขึ้นเมื่อ OOM), ML-predicted (ทำนายจากลักษณะ input เช่น ขนาดไฟล์ bin) |
| F12 | **OOM handling** | ตรวจ `OOMKilled` (ทำได้แล้วใน `smoke.py:116-117`) แล้วส่งให้ strategy ตัดสินใจ retry; นับเวลาและทรัพยากรที่เสียไปกับรอบที่ล้ม |
| F13 | **ตัวชี้วัดเปรียบเทียบกลยุทธ์** | makespan (เวลารวม), จำนวน OOM/retry, ทรัพยากรที่จองแต่ไม่ได้ใช้ (request − peak), เวลารอในคิว, การใช้ CPU/RAM ของ node; ทำเป็นรายงานต่อ run และเปรียบเทียบข้าม run (กรองด้วย host-spec เดียวกันเท่านั้น ตาม P6) |
| F14 | **Make target สำหรับการทดลอง** | เช่น `make run WORKLOAD=checkm2 STRATEGY=vpa INPUT=synthetic` และ `make report RUN=<id>` |
| F15 | **Dataset สำหรับ ML** | เก็บ (ลักษณะ input, ทรัพยากรที่ให้, peak memory จริงจาก F3, CPU time, ผลลัพธ์) ของทุกงานไว้เป็นข้อมูลฝึกโมเดล |

### กลุ่ม C — ทำทีหลังได้ / ถ้ามีเวลา

| # | ฟีเจอร์ | หมายเหตุ |
|---|---|---|
| F16 | Grafana dashboard ของโปรเจกต์ (provision ผ่าน ConfigMap) | ดู run แบบสด ๆ ตาม run-id |
| F17 | คู่มือรันบน cloud VM (AWS) | ทำได้แล้วตาม P8 แค่ยังไม่มีเอกสาร — SSH tunnel แทนการเปิด port, ขนาดเครื่อง, การคัดลอกข้อมูลของ workload ที่ไม่อยู่ใน git |
| F18 | `make check` ตรวจดิสก์ว่างและ port ว่าง | กัน eviction จาก imagefs และ port 6550/3000/9090 ชน |
| F19 | CI | `phase0.md:151` ห้ามไว้ใน phase 0; เมื่อมี test เพิ่มจะคุ้มขึ้น (รัน `make test lint`) |

---

## 4. ลำดับที่แนะนำ

```mermaid
flowchart LR
    A["F1 run ID<br/>F2 ตรวจ config<br/>แก้ O1"] --> B["F3 peak memory<br/>F4 export ต่อ run"]
    B --> C["F5 build ทั่วไป<br/>F6 k8s client"]
    C --> D["F9 spec<br/>F10 DAG engine<br/>(strategy: fixed)"]
    D --> E["F11–F13<br/>HPA / VPA-like<br/>+ ตัวชี้วัด"]
    E --> F["F15 dataset<br/>→ ML-predicted"]
```

เหตุผลของลำดับ: หลัก P1 บอกว่าการวัดต้องถูกก่อน ถ้าเริ่มทำ DAG engine และ strategy ก่อนแก้ O1/O2 ข้อมูลที่ได้จากทุกการทดลองจะต้องเก็บใหม่หมด
ส่วน ML-predicted อยู่ท้ายสุดเพราะต้องใช้ข้อมูลที่สะสมจากการรันกลยุทธ์อื่นก่อน
