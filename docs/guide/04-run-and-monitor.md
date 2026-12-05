# 04 — รันและเฝ้าดู

อ่านไฟล์นี้เมื่อ... จะเปิด cluster รันงาน ดูสถานะ หรือหยุด/เปิดเครื่องต่อ

[← 03](03-workloads.md) · ถัดไป: [05 ผลลัพธ์ →](05-results.md)

ศัพท์: **Prometheus** = ฐานข้อมูล metrics (ตัวเลขการใช้ทรัพยากรตามเวลา); **PromQL** = ภาษา query ของมัน;
**Grafana** = หน้าเว็บกราฟ; **port-forward** = ต่อ port ในเครื่องเราไปยังบริการใน cluster;
**namespace** = กลุ่มของ object ใน cluster; **context** = ชื่อการเชื่อมต่อใน kubeconfig

cluster มี 2 node: `k3d-capstone-server-0` (ควบคุม + monitoring) และ `k3d-capstone-agent-0` (รันงานทดลองเท่านั้น)
namespace: `monitoring` และ `experiments`

## ลำดับตั้งแต่เปิด cluster จนได้ผล

ต้องผ่าน [02](02-install.md) และเตรียมข้อมูลตาม [03](03-workloads.md) แล้ว

**1. เปิด cluster + monitoring** (รันซ้ำได้) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make up
```

ควรเห็น: ตาราง target `all N Prometheus targets are up`, Capacity/Allocatable และ `Cluster 'capstone' is ready.` ·
ถ้าไม่ผ่าน: ข้อความ `ERROR:` และ [07](07-troubleshooting-and-glossary.md)

**2. ตรวจระบบวัด** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make smoke
```

ควรเห็น: ทั้ง 3 case ผ่าน · ถ้าไม่ผ่าน: `runs/<run-id>/logs/`

**3. Build image** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make build WORKLOAD=checkm2
```

ควรเห็น: import สำเร็จ และไฟล์ใน `runs/images/` · ถ้าไม่ผ่าน: พื้นที่ดิสก์

**4. รัน** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make run WORKLOAD=checkm2 STRATEGY=na
```

ควรเห็น: `==> run <run-id> -> runs/<run-id>: 4 task(s), strategy na` → warm-up → `round N: launched ...` → `==> run <run-id> completed:` ·
ถ้าไม่ผ่าน: `run.json` (key `error`), `logs/`, `decisions.jsonl`

**5. สร้าง dataset** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make dataset RUN=<run-id>
```

ควรเห็น: `wrote runs/<run-id>/dataset.parquet` และสรุปจำนวนแถว · ถ้าไม่ผ่าน: [05](05-results.md)

### run ยาว: ใช้ tmux
ถ้า terminal ปิด `make run` จะหยุด — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
tmux new -s run        # สั่ง make run ข้างใน; กด Ctrl-b แล้ว d เพื่อออกโดยงานยังรัน
tmux attach -t run     # กลับเข้าไปดู
```

- อย่าให้เครื่อง sleep และอย่ารันสอง run พร้อมกัน (ใช้ agent node เดียวกัน ผลวัดจะปนกัน)
- หยุดกลางคันด้วย `Ctrl-C`: run เป็น `aborted`, Pod ถูกลบ, `make dataset` ของ run นั้นคาดว่าไม่ผ่าน; **ไม่มีคำสั่ง resume** ต้องรันใหม่
- ไม่บังคับ: เก็บ memory ของ agent node ในอีก terminal — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
cluster/agent-memstat.sh <run-id>      # -> runs/<run-id>/agent_memstat.jsonl จนกว่า run จบ
```

## ตารางคำสั่ง

| คำสั่ง | ทำอะไร | แก้สถานะ/เขียนไฟล์ | ป้าย |
|---|---|---|---|
| `make help` | แสดง target | ไม่ | `[รันตรวจแล้ว]` |
| `make venv` | สร้าง `.venv` | `.venv/` | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make check` | ตรวจเครื่อง | สร้าง `cluster/cluster.env` ถ้ายังไม่มี | `[รันตรวจแล้ว]` |
| `make test` / `make lint` | pytest / ruff | ไม่ (นอกจาก cache) | `[รันตรวจแล้ว]` |
| `make runs` | รายการ run | ไม่ | `[รันตรวจแล้ว]` |
| `make up` | สร้างหรือ start cluster + monitoring | cluster | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make down` | **ลบ cluster** | cluster | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make build WORKLOAD=<name>` | build + import image | image, `runs/images/` | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make build-dummy` | เท่ากับ build dummy | เหมือนข้างบน | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make smoke` | build dummy + ทดสอบ 3 Pod | `runs/<id>/` | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make run WORKLOAD= STRATEGY= [INPUT=] [PARAMS=]` | รันผ่าน engine | `runs/<id>/`, Pod | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make dataset RUN=<id>` หรือ `RUNS="<id1> <id2>" [OUT=name]` | สร้าง dataset | เขียนทับ `dataset.*` เดิม หรือ `runs/datasets/<OUT>.*` | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make host-spec [OUT=path]` | สเปกเครื่องเป็น JSON | `runs/host-spec.json` | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make ml` | ประเมินและ fit โมเดล | **เขียนทับไฟล์ใน git** | `[อ้างจากโค้ด ยังไม่ได้รัน]` |
| `make prometheus` / `make grafana` | port-forward (ค้าง terminal) | ไม่ | `[อ้างจากโค้ด ยังไม่ได้รัน]` |

## ดูสถานะระหว่างรัน

### kubectl
ใส่ `--context k3d-capstone` เสมอ — `[รันตรวจแล้ว]`

```bash
k3d cluster list
kubectl --context k3d-capstone get nodes
kubectl --context k3d-capstone get pods -A
kubectl --context k3d-capstone -n experiments get pods -L capstone/run-id,capstone/task-id
```

ติดตามต่อเนื่อง, log และเหตุการณ์ของ Pod — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
kubectl --context k3d-capstone -n experiments get pods -w
kubectl --context k3d-capstone -n experiments logs -f <pod> -c task
kubectl --context k3d-capstone -n experiments describe pod <pod>
```

engine ลบ Pod หลังจบแต่ละรอบ จึงเห็นเฉพาะรอบปัจจุบัน log ของรอบก่อนอยู่ใน `runs/<run-id>/logs/`
บรรทัด `CAPSTONE_PEAK {...}` ใน log คือ memory peak ที่เห็นจนถึงตอนนั้น

### ไฟล์ใน `runs/<run-id>/`

| ไฟล์ | เกิดเมื่อ | ดูอะไร |
|---|---|---|
| `run.json` | เริ่ม และอัปเดตเรื่อย ๆ | `status`, `attempts`, `warmup`, ค่าตั้ง, commit |
| `tasks.jsonl` | ตอนเริ่ม | task ทั้งหมดและ feature |
| `decisions.jsonl` | ทุกการตัดสินใจ | `action`, `reason`, `memory_bytes`, `predicted_memory_bytes` |
| `attempts.jsonl` | หลังจบแต่ละรอบ | ผลต่อครั้งที่ลอง |
| `logs/<pod>.log` | หลังจบแต่ละรอบ | log ของ Pod |
| `events.jsonl` | เฉพาะเมื่อเจอ Evicted / MemoryPressure | เหตุการณ์ผิดปกติ |
| `metrics/` | ตอนจบ run | export จาก Prometheus |

ดูความคืบหน้า: จำนวนบรรทัด `attempts.jsonl` เทียบ `tasks.jsonl` — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
wc -l runs/<run-id>/tasks.jsonl runs/<run-id>/attempts.jsonl
tail -n 3 runs/<run-id>/decisions.jsonl
```

### Prometheus
ที่ติดตั้ง: Prometheus, Grafana, kube-state-metrics, node-exporter, Prometheus operator (**ไม่มี Alertmanager**)

query โดยไม่ต้อง port-forward (สคริปต์ต้องการตัวแปร 3 ตัว) — `[รันตรวจแล้ว]`

```bash
export KUBE_CONTEXT=k3d-capstone MONITORING_NAMESPACE=monitoring PROM_SERVICE=kps-prometheus
python3 cluster/prom.py targets
python3 cluster/prom.py query 'kube_pod_labels{namespace="experiments",label_capstone_run_id!=""}'
```

หรือเปิดหน้าเว็บที่ <http://localhost:9090> — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make prometheus        # Ctrl-C เพื่อปิด
```

PromQL ตัวอย่าง (query ได้โดยไม่ error ตอนตรวจ `[รันตรวจแล้ว]`; ค่าของ container ว่างเมื่อไม่มี task รันอยู่)

| ดูอะไร | PromQL |
|---|---|
| target ที่ล่ม (ว่าง = ปกติ) | `up == 0` |
| memory ของ task (รวม page cache) | `container_memory_working_set_bytes{namespace="experiments",container="task"}` |
| memory ไม่รวม cache ไฟล์ | `container_memory_rss{namespace="experiments",container="task"}` |
| CPU (cores) | `rate(container_cpu_usage_seconds_total{namespace="experiments",container="task"}[1m])` |
| ถูกจำกัด CPU (throttling) | `rate(container_cpu_cfs_throttled_seconds_total{namespace="experiments"}[1m])` |
| Pod กับ label ของ run | `kube_pod_labels{namespace="experiments",label_capstone_run_id!=""}` |
| phase ของ Pod | `kube_pod_status_phase{namespace="experiments"} == 1` |

metrics หยาบกว่า wrapper (cAdvisor อัปเดตทุก ~5–8 วินาที) **อย่าใช้เป็น memory peak** และเก็บแค่ 24 ชั่วโมง

### Grafana
`[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make grafana           # http://localhost:3000, Ctrl-C เพื่อปิด
```

- user: ค่า `GRAFANA_ADMIN_USER` (เริ่มต้น `admin`); password: `GRAFANA_ADMIN_PASSWORD`
- ดูเฉพาะบนเครื่องตัวเอง ห้ามแปะลงแชตหรือ commit — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
grep '^GRAFANA_ADMIN_' cluster/cluster.env
```

มีแต่ dashboard ที่ติดมากับ chart (`defaultDashboardsEnabled`) รีโปนี้**ไม่มี dashboard ของโปรเจกต์เอง**

## หยุดและเปิดเครื่องต่อโดยข้อมูลไม่หาย

1. รอให้ run จบ (หรือ `Ctrl-C`) เพราะ run ต่อจากกลางคันไม่ได้
2. หยุด cluster โดยไม่ลบ (ไม่มี make target ใช้ k3d ตรง ๆ) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
k3d cluster stop capstone
```

3. เปิดต่อ: `make up` จะ start cluster เดิม — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make up
```

ควรเห็น: `cluster 'capstone' already exists; making sure it is running`

- `runs/` เป็นไฟล์บนเครื่อง อยู่ครบไม่ว่า cluster จะเป็นอย่างไร
- metrics ใน Prometheus เป็นที่เก็บชั่วคราวและมีอายุ 24 ชม. ของที่ถาวรคือ `runs/<run-id>/metrics/`
- การคงอยู่ของ metrics และ image ข้ามการ stop/start **ยังไม่ได้ทดสอบ**; ถ้า Pod ขึ้น `ErrImageNeverPull` ให้ `make build` ใหม่

## คำเตือน: คำสั่งที่ลบหรือเขียนทับข้อมูล

ทุกคำสั่งในตารางนี้: `[อ้างจากโค้ด ยังไม่ได้รัน]` (ไม่ได้รันตอนเขียนคู่มือ)

| คำสั่ง | สิ่งที่หาย |
|---|---|
| `make down` (หรือ `k3d cluster delete`) | cluster, metrics ใน Prometheus, image ที่ import (ต้อง `make build` ใหม่); `runs/` ไม่หาย |
| `make ml` | เขียนทับ `ml/results/`, `ml/models/linear_total_length.json`, `docs/reports/figures/ml-*.png` |
| `make_synthetic.py ... --out generated_bins/default` | เขียนทับ generated bins ถ้า seed/ค่าต่างจากเดิม dataset และ `make ml` เดิมจะอ้างไฟล์ไม่ตรง |
| `make dataset` | เขียนทับ `dataset.*` เดิม; `RUNS=` ที่ใช้ `OUT` ซ้ำทับ `runs/datasets/<OUT>.*` |
| `rm -rf runs/...`, `git clean -x` | **ผลการทดลองหายถาวร** (`data/results/` สำรองแค่ dataset กับ `run.json` ของ 4 run) และ `git clean -x` ลบข้อมูล workload ที่ ignore ด้วย |
| `docker system prune` | อาจลบ container/image ของ cluster ที่หยุดอยู่ |

ควรสำรองทั้ง `runs/` และข้อมูลใน `workloads/checkm2/` ไว้นอกเครื่อง

## ย้ายโฟลเดอร์รีโป

cluster ยัง mount path เดิม และ venv ฝัง path เดิม วิธีตรวจและแก้: [user-guide ข้อ 8](../user-guide.md)
