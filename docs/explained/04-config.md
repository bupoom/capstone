# ส่วนที่ 4: Config ทุกค่า

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

[← ส่วนที่ 3](03-dummy.md)

> ตำแหน่ง file:line ทุกจุดในส่วนนี้ได้จากการค้นด้วย `grep -rnw <ชื่อ> cluster workloads/dummy Makefile config`
> (ตัดบรรทัดที่เป็น comment ออก) แล้วเปิดอ่านยืนยัน ค่า `lib.sh:40-46` หมายถึง "ถูกตรวจว่าไม่ว่างใน `require_var`"

---

## 4.1 config อยู่ที่ไหนบ้าง (แผนที่)

| แหล่ง | ไฟล์ | อยู่ใน git? | ใครอ่าน |
|---|---|---|---|
| เวอร์ชันที่ล็อก | `cluster/versions.env` | ✓ | `lib.sh:35` (source) |
| ค่าที่ปรับได้ (ต้นแบบ) | `config/cluster.env.example` | ✓ | `lib.sh:29` (copy ครั้งแรก) |
| ค่าที่ปรับได้ (ตัวจริง) | `cluster/cluster.env` | ✗ (gitignore) | `lib.sh:37` (source) |
| ค่าที่คำนวณ | `cluster/lib.sh:50-53` | ✓ | สคริปต์/Python ผ่าน env |
| พิมพ์เขียว cluster | `cluster/k3d-config.yaml` | ✓ | `k3d` (`up.sh:15`) |
| ค่า Helm chart | `cluster/monitoring-values.yaml` + `--set-string` | ✓ | `helm` (`install-monitoring.sh:30-35`) |
| ตัวแปร Makefile | `Makefile:5-12` | ✓ | `make` |
| Python project | `pyproject.toml` | ✓ | pip, pytest, ruff |
| build image | `workloads/dummy/Dockerfile`, `.dockerignore` | ✓ | `docker build` |
| argument ของ dummy | `workloads/dummy/stress.py:50-62` | ✓ | argparse |
| ค่าคงที่ในโค้ด | `smoke.py`, `host_spec.py`, `logging.py` | ✓ | — |
| git | `.gitignore`, `.gitattributes` | ✓ | git |

---

## 4.2 config ถูกโหลดอย่างไร และค่าไหนชนะ

### เส้นทางของค่าจาก `.env` ไปถึงทุกที่

```mermaid
flowchart TD
    ex[config/cluster.env.example] -- "cp ครั้งแรก<br/>lib.sh:29" --> ce[cluster/cluster.env]
    ve[cluster/versions.env] -- "source (set -a)<br/>lib.sh:35" --> shell
    ce -- "source (set -a)<br/>lib.sh:37 — ทับ versions.env" --> shell["ตัวแปรใน bash<br/>(export แล้ว)"]
    shell -- "lib.sh:50-53" --> derived["KUBE_CONTEXT, AGENT_NODE,<br/>PROM_SERVICE, GRAFANA_SERVICE"]
    shell --> bash["สคริปต์ bash ใช้ ${VAR}"]
    derived --> bash
    shell -- "env ของโปรเซสลูก" --> k3d["k3d แทน ${VAR}<br/>ใน k3d-config.yaml"]
    shell -- "env" --> py["Python: os.environ[...]<br/>prom.py, smoke.py, node_report.py,<br/>host_spec.py, heredoc ใน install-monitoring.sh"]
    bash -- "--set-string" --> helm["Helm values<br/>(ทับ monitoring-values.yaml)"]
    bash -- "--build-arg" --> docker["Dockerfile ARG"]
    py -- "manifest ของ Pod" --> pod["Pod: image, args,<br/>nodeSelector, tolerations"]
    bash -- "kubectl apply Secret" --> secret["Secret grafana-admin"]
```

### ลำดับความสำคัญ (ใครชนะ) แยกตามชั้น

**ชั้นที่ 1 — env var ของสคริปต์ใน `cluster/`** (จาก `lib.sh:33-38` และ comment `lib.sh:3-4`, `README.md:65`)
```
cluster/cluster.env   (ชนะสุด — source ทีหลัง)
  > cluster/versions.env
    > env var ที่มีอยู่แล้วใน shell ของผู้ใช้ (แพ้ทั้งสองไฟล์)
```
- ⇒ `CLUSTER_NAME=test make up` **ไม่มีผล** ถ้า `cluster.env` มีบรรทัด `CLUSTER_NAME=` อยู่ (ซึ่งมีโดยปริยาย)
- ⇒ ข้อยกเว้นที่ไม่ได้เขียนไว้ในเอกสาร: ถ้า **ลบ** บรรทัดนั้นออกจาก `cluster.env` ค่าใน shell จะถูกใช้ (เพราะไม่มีอะไรทับ และ `require_var` เห็นว่าไม่ว่าง) — อนุมานจากโค้ด ไม่ได้ทดลอง
- ⇒ ค่าที่คำนวณ (`KUBE_CONTEXT` ฯลฯ) ถูก `export` **หลัง** source (`lib.sh:50-53`) → ใส่ไว้ใน `cluster.env` ก็ถูกทับ

**ชั้นที่ 2 — ตัวแปร Makefile** (กฎของ GNU Make)
```
make OUT=x (บรรทัดคำสั่ง)  >  env var OUT=x (เฉพาะ ?=)  >  ค่าใน Makefile
```
มีแค่ `OUT` ที่ออกแบบให้ override; ตัวแปร Makefile **ไม่** ถูกส่งต่อเป็นค่าตั้งของ cluster

**ชั้นที่ 3 — Helm values** (กฎของ Helm)
```
--set-string (install-monitoring.sh:31-35)  >  --values monitoring-values.yaml  >  ค่าเริ่มต้นของ chart 92.3.0
```

**ชั้นที่ 4 — k3d config**: k3d แทน `${VAR}` จาก env ตอน `k3d cluster create` (ตาม comment `k3d-config.yaml:1-2`) — ค่าถูก "แช่แข็ง" ลง node ตอนสร้าง
→ เปลี่ยนทีหลังต้อง `make down && make up` (`up.sh:10`, `README.md:67-69`)

**ชั้นที่ 5 — dummy**: `args:` ใน Pod (`smoke.py:79`) > ค่าเริ่มต้นของ argparse (`stress.py:52-61`)

**ชั้นที่ 6 — log level ของ scaler**: argument ของ `setup_logging()` > `$SCALER_LOG_LEVEL` > `"INFO"` (`logging.py:19-20`)

### ค่าไหนถูกส่งต่อไปที่ไหน (สรุป)
| ปลายทาง | ค่าที่ส่งไป | ทาง |
|---|---|---|
| **k3d / node (Kubernetes)** | `CLUSTER_NAME`, `K3S_IMAGE`, `API_PORT`, `WAIT_TIMEOUT_SECONDS`, `SERVER_MEMORY`, `AGENT_MEMORY`, `EXPERIMENT_NODE_LABEL`, `AGENT_KUBE_RESERVED_MEMORY`, `AGENT_EVICTION_HARD_MEMORY`, `AGENT_CADVISOR_HOUSEKEEPING_INTERVAL` | `${VAR}` ใน `k3d-config.yaml` |
| **Helm (manifest ของ monitoring)** | `HELM_RELEASE`, `GRAFANA_SERVICE`, `PROM_SCRAPE_INTERVAL`, `PROM_RETENTION`, `MONITORING_NAMESPACE`, `KUBE_PROMETHEUS_STACK_CHART_*` | argument ของ `helm` |
| **Kubernetes Secret** | `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`, `MONITORING_NAMESPACE` | `install-monitoring.sh:11-23` |
| **Kubernetes Namespace** | `MONITORING_NAMESPACE`, `EXPERIMENTS_NAMESPACE` | `up.sh:23-25` |
| **Pod manifest** | `DUMMY_IMAGE`, `EXPERIMENT_NODE_LABEL`, `EXPERIMENTS_NAMESPACE` | `smoke.py:63-84` |
| **Docker** | `PYTHON_BASE_IMAGE`, `DUMMY_IMAGE` | `build-dummy.sh:8-11` |
| **Makefile** | — (ไม่มีค่าใดจาก `.env` ไหลกลับไป Makefile) | — |

---

## 4.3 ตาราง: `cluster/versions.env` (เวอร์ชันที่ล็อก)

| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย (ภาษาคน) | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `K3S_IMAGE` | `cluster/versions.env:5` | `rancher/k3s:v1.36.5-k3s1` | image ที่ใช้ทำ node = เวอร์ชัน Kubernetes | `lib.sh:40`, `k3d-config.yaml:9`, `up.sh:14` (log), `host_spec.py:112` | Kubernetes เวอร์ชันอื่น; มีผลเฉพาะตอนสร้าง cluster ใหม่ (`make down && make up`); เวอร์ชันที่ไม่มีอยู่จริง → k3d ดึง image ไม่ได้ |
| `KUBE_PROMETHEUS_STACK_CHART_REPO` | `cluster/versions.env:8` | `https://prometheus-community.github.io/helm-charts` | ที่อยู่คลัง chart | `lib.sh:40`, `install-monitoring.sh:27` | URL ผิด → `helm` ล้ม |
| `KUBE_PROMETHEUS_STACK_CHART_VERSION` | `cluster/versions.env:9` | `92.3.0` | เวอร์ชัน chart monitoring | `lib.sh:40`, `install-monitoring.sh:25` (log), `:28`, `host_spec.py:113` | `make up` จะ `helm upgrade` เป็นเวอร์ชันใหม่ทันที (ไม่ต้อง down); ชื่อ key ใน `monitoring-values.yaml` อาจไม่ตรงกับ chart ใหม่ |
| `PYTHON_BASE_IMAGE` | `cluster/versions.env:12` | `python:3.14.8-slim-bookworm` | image ฐานของ dummy | `lib.sh:41`, `build-dummy.sh:7` (log), `:9` (`--build-arg`) → `Dockerfile:3-4`, `host_spec.py:114` | `make build-dummy` สร้าง image บนฐานใหม่; image ที่ไม่มี `groupadd`/`useradd` (เช่น alpine) → build พังที่ `Dockerfile:9-10` |
| `MIN_DOCKER_VERSION` | `cluster/versions.env:15` | `24.0.0` | Docker ขั้นต่ำ | `check-requirements.sh:50` | สูงกว่าที่มี → `make check`/`up` ล้ม |
| `MIN_KUBECTL_VERSION` | `cluster/versions.env:16` | `1.35.0` | kubectl ขั้นต่ำ | `check-requirements.sh:51` | เช่นเดียวกัน |
| `MIN_HELM_VERSION` | `cluster/versions.env:17` | `3.14.0` | Helm ขั้นต่ำ | `check-requirements.sh:52` | เช่นเดียวกัน |
| `MIN_K3D_VERSION` | `cluster/versions.env:18` | `5.7.0` | k3d ขั้นต่ำ | `check-requirements.sh:53` | เช่นเดียวกัน |
| `MIN_PYTHON_VERSION` | `cluster/versions.env:19` | `3.12.0` | python3 ขั้นต่ำ | `check-requirements.sh:54` | เช่นเดียวกัน (ไม่ผูกกับ `requires-python` ใน `pyproject.toml:10` — ต้องแก้คู่กันเอง) |

---

## 4.4 ตาราง: `config/cluster.env.example` → `cluster/cluster.env` (ค่าที่ปรับได้)

> "ไฟล์ที่กำหนด" = บรรทัดใน `config/cluster.env.example`; ค่าที่ใช้จริงอยู่ใน `cluster/cluster.env` (สำเนา) ที่บรรทัดเดียวกันถ้าไม่ได้แก้ไฟล์

### หมวด Cluster
| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `CLUSTER_NAME` | `config/cluster.env.example:6` | `capstone` | ชื่อ cluster | `lib.sh:41,50,51,62,66,67`; `k3d-config.yaml:6`; `up.sh:9,11,12,14,34`; `down.sh:10,11,13,17,28,29,30`; `build-dummy.sh:13,14`; `host_spec.py:16` (บันทึก) | เปลี่ยนชื่อ context (`k3d-<ชื่อ>`), ชื่อ agent node, ชื่อ network; **cluster เดิมจะกลายเป็น "กำพร้า"** — `make down` หลังเปลี่ยนชื่อจะหา cluster เดิมไม่เจอ ต้อง down ก่อนเปลี่ยน |
| `API_PORT` | `config/cluster.env.example:8` | `6550` | port ของ Kubernetes API บน `127.0.0.1` | `lib.sh:41`, `k3d-config.yaml:12` | ต้องสร้าง cluster ใหม่; port ชนกับโปรแกรมอื่น → k3d สร้างไม่ได้ |
| `SERVER_MEMORY` | `config/cluster.env.example:11` | `3g` | เพดาน RAM ของ container server (หน่วย Docker) | `lib.sh:41`; `check-requirements.sh:87,93`; `k3d-config.yaml:24`; `up.sh:14` (log); `host_spec.py:16` | ต้องสร้างใหม่; ต่ำเกิน → Prometheus (limit 1Gi) + Grafana (limit 1Gi) + control plane อาจ OOM; สูงเกิน → `make check` ฟ้อง RAM ไม่พอ |
| `AGENT_MEMORY` | `config/cluster.env.example:12` | `6g` | เพดาน RAM ของ container agent (ที่ Pod ทดลองใช้) | `lib.sh:41`; `check-requirements.sh:88,93`; `k3d-config.yaml:25`; `up.sh:14` (log); `node_report.py:33`; `host_spec.py:16` | ต้องสร้างใหม่; Allocatable ของ agent เปลี่ยน; **ต้องปรับ `AGENT_KUBE_RESERVED_MEMORY` ตาม** (~256Mi + 2.4% ของค่านี้, `README.md:173-177`) |
| `HOST_MEMORY_HEADROOM_MIB` | `config/cluster.env.example:14` | `1536` | RAM (MiB) ที่ต้องเหลือให้เครื่องเอง | `lib.sh:41`; `check-requirements.sh:89,91,93` | ใช้แค่ในการตรวจ — ลดลงทำให้ผ่าน check ง่ายขึ้นแต่เครื่องอาจ swap/ค้าง; ไม่มีผลกับ cluster โดยตรง |
| `AGENT_KUBE_RESERVED_MEMORY` | `config/cluster.env.example:19` | `400Mi` | RAM ที่กันไว้ให้ kubelet/containerd บน agent | `lib.sh:42`; `k3d-config.yaml:35`; `node_report.py:34`; `host_spec.py:16` | ต้องสร้างใหม่; มากขึ้น → Allocatable ลด; น้อยเกิน → เพราะ k3d รายงาน RAM เกิน ~2.4% kubelet/containerd อาจเหลือที่น้อยจนถูก OOM (`README.md:173-177`) |
| `AGENT_EVICTION_HARD_MEMORY` | `config/cluster.env.example:20` | `200Mi` | ถ้า RAM ว่างของ agent ต่ำกว่านี้ kubelet ไล่ Pod | `lib.sh:42`; `k3d-config.yaml:40`; `node_report.py:35`; `host_spec.py:17` | ต้องสร้างใหม่; Allocatable เปลี่ยน; สูงเกิน → Pod ถูก evict ง่าย |
| `AGENT_CADVISOR_HOUSEKEEPING_INTERVAL` | `config/cluster.env.example:24` | `5s` | cAdvisor อัปเดตตัวเลข container ถี่แค่ไหน | `lib.sh:42`; `k3d-config.yaml:45`; `host_spec.py:17` | ต้องสร้างใหม่; ถี่ขึ้น = metric ละเอียดขึ้นแต่ใช้ CPU มากขึ้น; `10s` = metric หยาบขึ้น, Pod อายุ < ~15s อาจไม่มี series (`README.md:183-189`) |
| `EXPERIMENT_NODE_LABEL` | `config/cluster.env.example:27` | `workload=experiment` | label (และ taint) ของ agent ต้องเป็น `key=value` | `lib.sh:43,47` (ตรวจรูปแบบมี `=`); `k3d-config.yaml:32` (taint), `:49` (label); `smoke.py:192`; `host_spec.py:17` | ต้องสร้างใหม่; smoke ใช้ค่าใหม่อัตโนมัติ; ค่าที่ไม่มี `=` → `lib.sh:47` die |

### หมวด Namespace
| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `MONITORING_NAMESPACE` | `config/cluster.env.example:30` | `monitoring` | ห้องของ Prometheus/Grafana | `lib.sh:44`; `up.sh:23`; `install-monitoring.sh:16,29,42,46,49,53,54,57`; `prom.py:21`; `port-forward-grafana.sh:9`; `port-forward-prometheus.sh:9` | `make up` สร้าง namespace ใหม่ + ติดตั้งชุดใหม่ที่นั่น; ชุดเก่าใน namespace เดิมยังค้าง (ไม่มีโค้ดลบ) |
| `EXPERIMENTS_NAMESPACE` | `config/cluster.env.example:31` | `experiments` | ห้องของ Pod ทดลอง | `lib.sh:44`; `up.sh:23`; `smoke.py:190` | `make up` สร้าง namespace ใหม่; smoke ใช้ที่ใหม่ |

### หมวด Monitoring
| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `HELM_RELEASE` | `config/cluster.env.example:35` | `kps` | ชื่อ release Helm และ prefix ชื่อ Service | `lib.sh:44,52,53`; `install-monitoring.sh:25` (log), `:26`, `:31` | ติดตั้ง release ใหม่ **ซ้อน** กับตัวเก่า (ตัวเก่าไม่ถูกลบ) → ใช้ RAM 2 เท่าบน server; ชื่อ Service เปลี่ยนตาม (`<release>-prometheus`) |
| `PROM_SCRAPE_INTERVAL` | `config/cluster.env.example:36` | `5s` | Prometheus ดึง metric ถี่แค่ไหน (รวม cAdvisor) | `lib.sh:44`; `install-monitoring.sh:25` (log), `:33`, `:34`; `host_spec.py:18` | `make up` อัปเดตได้โดยไม่ต้อง down; ถี่กว่า housekeeping ไม่ช่วยให้ละเอียดขึ้น (`config/cluster.env.example:21-23`) |
| `PROM_RETENTION` | `config/cluster.env.example:37` | `24h` | เก็บข้อมูลนานแค่ไหน | `lib.sh:44`; `install-monitoring.sh:35`; `host_spec.py:18` | นานขึ้น → ใช้ RAM/ดิสก์ของ Prometheus มากขึ้น (limit 1Gi, emptyDir) |
| `GRAFANA_ADMIN_USER` | `config/cluster.env.example:38` | `admin` | ชื่อผู้ใช้ Grafana | `lib.sh:45`; `install-monitoring.sh:19` (ใส่ Secret); `up.sh:37` (แสดง) | Secret อัปเดตตอน `make up` [ไม่แน่ใจ] ว่า Grafana ที่รันอยู่จะรับค่าใหม่เองหรือต้องรีสตาร์ต — ขึ้นกับพฤติกรรมของ Grafana/chart ไม่ได้ทดสอบ |
| `GRAFANA_ADMIN_PASSWORD` | `config/cluster.env.example:40` | *(ว่าง — บังคับตั้ง)* | รหัสผ่าน Grafana | `check-requirements.sh:97` (ตรวจไม่ว่าง); `install-monitoring.sh:6` (`require_var`), `:20` (ใส่ Secret); `up.sh:37` แค่พิมพ์ **ชื่อ** ตัวแปรไม่พิมพ์ค่า; ตั้งใจไม่บันทึกใน `host_spec.py:14` | ว่าง → `make check`/`up` ล้ม; เปลี่ยน → [ไม่แน่ใจ] เหมือน user ข้างบน |
| `PORT_FORWARD_ADDRESS` | `config/cluster.env.example:43` | `127.0.0.1` | ที่อยู่ที่ port-forward เปิดรับ | `lib.sh:45`; `port-forward-grafana.sh:10`; `port-forward-prometheus.sh:10` | `0.0.0.0` → เครื่องอื่นในเครือข่ายเข้า Grafana/Prometheus ได้ (เสี่ยง) |
| `PROM_LOCAL_PORT` | `config/cluster.env.example:44` | `9090` | port บนเครื่องสำหรับ Prometheus | `lib.sh:45`; `up.sh:36` (แสดง); `port-forward-prometheus.sh:8` (log), `:10` | ใช้เมื่อ 9090 ชนโปรแกรมอื่น |
| `GRAFANA_LOCAL_PORT` | `config/cluster.env.example:45` | `3000` | port บนเครื่องสำหรับ Grafana | `lib.sh:45`; `up.sh:37` (แสดง); `port-forward-grafana.sh:8` (log), `:10` | ใช้เมื่อ 3000 ชน |

### หมวด Workload และ Timeout
| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `DUMMY_IMAGE` | `config/cluster.env.example:48` | `capstone/dummy-stress:0.1.0` | ชื่อ+tag ของ image dummy | `lib.sh:45`; `build-dummy.sh:7` (log), `:10` (`--tag`), `:13-14` (import), `:18` → `:20` (ตรวจใน Python), `:23` (error); `smoke.py:77`; `host_spec.py:18` | build/import/smoke ใช้ชื่อใหม่อัตโนมัติ; image เก่ายังค้างใน Docker |
| `WAIT_TIMEOUT_SECONDS` | `config/cluster.env.example:52` | `600` | เวลารอสูงสุด (วินาที) ของการสร้าง cluster/Helm/rollout | `lib.sh:46`; `k3d-config.yaml:16`; `up.sh:19`; `install-monitoring.sh:8` (→ ตัวแปร `timeout` ใช้ที่ `:36,43,46,50,53,57`), `:41`, `:55`, `:62` (→ `prom.py --wait`) | เครื่องช้า/เน็ตช้าต้องเพิ่ม; น้อยเกิน → `make up` ล้มก่อนเสร็จ |
| `SMOKE_POD_TIMEOUT_SECONDS` | `config/cluster.env.example:54` | `240` | เวลารอสูงสุดให้ Pod smoke แต่ละตัวจบ | `lib.sh:46`; `smoke.py:193` → `wait_for_completion` (`smoke.py:205`) | น้อยกว่า ~30-60s → เคสจะ fail ว่าไม่จบทัน (นับจากเวลาที่เริ่มรอแต่ละตัว ไม่ใช่จากตอนสร้าง Pod) |

---

## 4.5 ตาราง: ค่าที่คำนวณใน `cluster/lib.sh`

| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `KUBE_CONTEXT` | `cluster/lib.sh:50` | `k3d-${CLUSTER_NAME}` = `k3d-capstone` | ชื่อ context ใน kubeconfig | `lib.sh:58` (`k()`), `:59` (`h()`) → ทุกการเรียก `k`/`h`; `up.sh:35`; `port-forward-*.sh:9`; `prom.py:27`; `smoke.py:55`; `host_spec.py:71` | เปลี่ยนตรง ๆ ไม่ได้ (ถูกคำนวณทับ) — เปลี่ยนผ่าน `CLUSTER_NAME` |
| `AGENT_NODE` | `cluster/lib.sh:51` | `k3d-capstone-agent-0` | ชื่อ agent node (ตามแบบแผน k3d) | `up.sh:20`; `build-dummy.sh:17,23,24`; `node_report.py:27`; `smoke.py:191` | เช่นเดียวกัน |
| `PROM_SERVICE` | `cluster/lib.sh:52` | `kps-prometheus` | ชื่อ Service ของ Prometheus | `install-monitoring.sh:40`; `prom.py:22`; `port-forward-prometheus.sh:10` | เปลี่ยนผ่าน `HELM_RELEASE` |
| `GRAFANA_SERVICE` | `cluster/lib.sh:53` | `kps-grafana` | ชื่อ Service/Deployment ของ Grafana | `install-monitoring.sh:32` (ส่งเป็น `grafana.fullnameOverride`), `:53,54,57`; `port-forward-grafana.sh:10` | เปลี่ยนผ่าน `HELM_RELEASE` |
| `CLUSTER_DIR`, `ROOT_DIR`, `VERSIONS_ENV`, `CLUSTER_ENV`, `CLUSTER_ENV_EXAMPLE` | `cluster/lib.sh:8-12` | path ตามที่อยู่ไฟล์ | path ของโฟลเดอร์/ไฟล์ | ทุกสคริปต์ (เช่น `up.sh:6,15,27,30`) | ไม่ใช่ค่าที่ควรเปลี่ยน (ไม่ export) |

---

## 4.6 ตาราง: ค่าใน `cluster/k3d-config.yaml` ที่ตายตัว (ไม่มาจาก env)

| ชื่อค่า | ไฟล์ที่กำหนด | ค่า | ความหมาย | ถูกใช้ | ถ้าเปลี่ยน |
|---|---|---|---|---|---|
| `servers` | `k3d-config.yaml:7` | `1` | จำนวน server node | k3d | หลาย server = HA; ใช้ RAM เพิ่ม; ข้อจำกัด RAM ใน check ไม่นับ |
| `agents` | `k3d-config.yaml:8` | `1` | จำนวน agent node | k3d | สคริปต์อ้าง `agent-0` ตัวเดียว (`lib.sh:51`) และ check คิด RAM แค่ 1 agent (`check-requirements.sh:89`) → agent ที่ 2 ไม่ถูกตรวจ/รายงาน |
| `kubeAPI.hostIP` | `k3d-config.yaml:11` | `127.0.0.1` | API เปิดเฉพาะเครื่องตัวเอง | k3d | `0.0.0.0` → เปิดให้เครือข่าย |
| `options.k3d.wait` | `k3d-config.yaml:15` | `true` | k3d รอจนพร้อม | k3d | — |
| `disableLoadbalancer` | `k3d-config.yaml:19` | `true` | ไม่สร้าง proxy container | k3d | `false` → มี container เพิ่ม 1 ตัว |
| `updateDefaultKubeconfig` / `switchCurrentContext` | `k3d-config.yaml:21-22` | `true` / `false` | เขียน kubeconfig แต่ไม่สลับ context | k3d | `switchCurrentContext: true` → `kubectl` เปล่า ๆ ของผู้ใช้จะชี้มาที่ cluster นี้ |
| `--disable=traefik` | `k3d-config.yaml:28` | — | ปิด Traefik | k3s server | เอาออก → Traefik กิน RAM บน server |
| `nodefs.available<5%,imagefs.available<5%` | `k3d-config.yaml:40` | `5%` | เกณฑ์ไล่ Pod เมื่อดิสก์เหลือน้อย | kubelet agent | — |

---

## 4.7 ตาราง: ค่าใน `cluster/monitoring-values.yaml`

(คำอธิบายละเอียดแต่ละค่าอยู่ใน [ส่วนที่ 2.5](02-code.md#25-install-monitoringsh--ติดตั้ง-prometheusgrafana) — ตารางนี้เน้น "ใช้ที่ไหน/เปลี่ยนแล้วเป็นอย่างไร")

| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `fullnameOverride` | `monitoring-values.yaml:7` | `kps` | prefix ชื่อ | Helm — **แต่ถูกทับเสมอ** โดย `install-monitoring.sh:31` | แก้ในไฟล์นี้ **ไม่มีผล**; ต้องแก้ `HELM_RELEASE` |
| `alertmanager.enabled` | `:10` | `false` | ระบบแจ้งเตือน | Helm | `true` → ใช้ RAM เพิ่มบน server |
| `kubeEtcd/kubeControllerManager/kubeScheduler/kubeProxy.enabled` | `:15,17,19,21` | `false` | monitor ส่วน control plane | Helm | `true` → target down ถาวร → `prom.py targets` ล้ม → `make up` ล้ม |
| `kubelet.enabled` | `:26` | `true` | scrape kubelet/cAdvisor | Helm | `false` → ไม่มี metric container → smoke ล้ม |
| `kubelet.serviceMonitor.cAdvisorMetricRelabelings` | `:35-59` | 8 กฎ drop | ทิ้ง metric ที่ไม่ใช้ | Prometheus | ใส่กฎที่ทิ้ง `container_cpu_cfs_*` → smoke เคส throttle ล้ม |
| `kubelet.serviceMonitor.cAdvisorInterval` | (ไม่มีในไฟล์) | ส่งจาก `install-monitoring.sh:34` | ความถี่ scrape cAdvisor | Prometheus | — (มาจาก `PROM_SCRAPE_INTERVAL`) |
| `kubeStateMetrics.enabled` / `nodeExporter.enabled` | `:61,63` | `true` | ตัววัดสถานะ/เครื่อง | Helm | `false` → dashboard บางอันว่าง |
| `prometheus-node-exporter.tolerations` | `:67-68` | `operator: Exists` | ทน taint ทุกชนิด | scheduler | เอาออก → node-exporter ไม่รันบน agent |
| resources (node-exporter, ksm, operator, reloader) | `:69-74, 77-82, 85-98` | ดูไฟล์ | จอง/จำกัด CPU/RAM | kubelet server | limit ต่ำเกิน → OOM / ตอบช้า |
| `prometheus.prometheusSpec.evaluationInterval` | `:103` | `30s` | ความถี่ประเมิน rule | Prometheus | ถี่ขึ้น → CPU เพิ่ม |
| `prometheus.prometheusSpec.storageSpec` | `:106` | `{}` | ไม่มีดิสก์ถาวร | Operator | ใส่ PVC → ต้องมี StorageClass (ขัด constraint ของ phase 0) |
| `serviceMonitorSelectorNilUsesHelmValues` / `podMonitorSelectorNilUsesHelmValues` | `:108-109` | `false` | รับ monitor จากทุก release | Operator | `true` → monitor ที่ phase ถัดไปสร้างเองจะไม่ถูก scrape |
| `prometheus.prometheusSpec.resources` | `:110-115` | req 200m/512Mi, lim 1Gi | ทรัพยากร Prometheus | kubelet | — |
| `prometheus.prometheusSpec.scrapeInterval` / `retention` | (ไม่มีในไฟล์) | ส่งจาก `install-monitoring.sh:33,35` | — | — | — |
| `grafana.defaultDashboardsEnabled` | `:118` | `true` | dashboard สำเร็จรูป | Helm | — |
| `grafana.admin.existingSecret/userKey/passwordKey` | `:121-123` | `grafana-admin`, `admin-user`, `admin-password` | อ่านรหัสจาก Secret | Grafana | ต้องตรงกับ `install-monitoring.sh:16,19,20` (ชื่อซ้ำ 2 ที่ ไม่มีตัวแปรกลาง) |
| `grafana.service.type` | `:125` | `ClusterIP` | ภายในเท่านั้น | Kubernetes | `LoadBalancer` → ขัด constraint (ปิด LB ไว้) |
| `grafana.resources` | `:129-134` | req 50m/384Mi, lim 1Gi | ทรัพยากร Grafana | kubelet | limit ต่ำกว่า ~500Mi → GC หนักจนไม่ตอบ (`:126-128`) |
| `grafana.sidecar.resources` | `:135-141` | req 10m/96Mi, lim 192Mi | ทรัพยากร sidecar | kubelet | — |

---

## 4.8 ตาราง: ค่าอื่น ๆ (Makefile, pyproject, Dockerfile, ค่าคงที่ในโค้ด)

| ชื่อค่า | ไฟล์ที่กำหนด | ค่าเริ่มต้น | ความหมาย | ถูกอ่าน/ใช้ที่ไหน | ถ้าเปลี่ยนค่า |
|---|---|---|---|---|---|
| `SHELL` / `.SHELLFLAGS` | `Makefile:5-6` | `bash` / `-euo pipefail -c` | shell ของ recipe | ทุก recipe | ถอด `-e` → recipe หลายบรรทัด (venv) ไปต่อแม้ล้ม |
| `.DEFAULT_GOAL` | `Makefile:7` | `help` | target ตอน `make` เปล่า | Make | — |
| `VENV` | `Makefile:9` | `.venv` | โฟลเดอร์ venv | `Makefile:10,19,21,22` | venv ใหม่ที่อื่น; `.gitignore:2` ไม่ครอบคลุมชื่อใหม่ |
| `PY` | `Makefile:10` | `.venv/bin/python` | python ของ venv | `Makefile:23,24,52,55` | — |
| `OUT` | `Makefile:12` | `runs/host-spec.json` | ไฟล์ผลของ host-spec | `Makefile:43` → `host-spec.sh:8` | path นอก `runs/` → ไม่ถูก gitignore |
| `name` / `version` | `pyproject.toml:6-7` | `capstone-scaler` / `0.0.0` | ชื่อแพ็กเกจ | pip | — |
| `requires-python` | `pyproject.toml:10` | `>=3.12` | Python ขั้นต่ำของ venv | pip | ไม่ผูกกับ `MIN_PYTHON_VERSION` |
| `dependencies` | `pyproject.toml:11` | `[]` | ไม่มี dependency ตอนรัน | pip | — |
| `[dev]` | `pyproject.toml:14-17` | `pytest==9.1.1`, `ruff==0.17.0` | เครื่องมือพัฒนา | `Makefile:24` | แก้ไฟล์นี้ → `make venv` ติดตั้งใหม่อัตโนมัติ (stamp file) |
| `packages.find.where` | `pyproject.toml:20` | `["src"]` | ที่หาแพ็กเกจ | pip | — |
| `testpaths` / `pythonpath` / `addopts` | `pyproject.toml:23-25` | `tests` / `src, workloads/dummy, cluster` / `-ra` | ตั้งค่า pytest | `make test` | ลบ `cluster` จาก pythonpath → `import kube_units` ล้ม |
| `line-length` / `target-version` / `src` / `select` | `pyproject.toml:28-33` | `110` / `py312` / 4 โฟลเดอร์ / `E F W I B UP SIM` | ตั้งค่า ruff | `make lint` | — |
| `ARG PYTHON_BASE_IMAGE` | `workloads/dummy/Dockerfile:3` | *(ไม่มี — ตั้งใจ)* | image ฐาน | `Dockerfile:4` ← `build-dummy.sh:9` | build ด้วย `docker build` ตรง ๆ โดยไม่ส่ง arg → `FROM` ว่าง → ล้ม |
| `PYTHONUNBUFFERED` / `PYTHONDONTWRITEBYTECODE` | `Dockerfile:6-7` | `1` / `1` | พิมพ์ทันที / ไม่สร้าง .pyc | Python ใน container | ถอด UNBUFFERED → JSON อาจค้างใน buffer (แต่ `stress.py:150` ใช้ `flush=True` อยู่แล้ว) |
| uid/gid | `Dockerfile:9-10,15` | `10001` | ผู้ใช้ไม่ใช่ root | container runtime | — |
| `--mem-mb` ฯลฯ | `stress.py:52-61` | ดู [ส่วนที่ 3.2](03-dummy.md#32-ทำงานอย่างไร-stresspy) | argument ของ dummy | `smoke.py:41-50` ส่งผ่าน `args:` | — |
| `CGROUP_MEMORY_PEAK` | `stress.py:26` | `/sys/fs/cgroup/memory.peak` | ไฟล์ peak memory | `stress.py:110,113` | — |
| `CONTAINER` | `smoke.py:19` | `stress` | ชื่อ container ใน Pod smoke | `smoke.py:76,114` | — |
| `METRICS_WAIT_SECONDS` | `smoke.py:22` | `90` | รอ metric สูงสุด | `smoke.py:138` | น้อยเกิน → fail "no series" |
| `CASES` | `smoke.py:41-50` | 3 เคส | นิยามการทดสอบ | `smoke.py:194,198,203,210,215` | — |
| ช่วง `[30m]` ใน PromQL | `smoke.py:138,151` | `30m` | หน้าต่างหา max | Prometheus | ดู [ข้อสังเกต](99-observations.md) เรื่องปนกับรอบก่อน |
| รอบการ poll | `smoke.py:96` (2s), `:110` (3s); `prom.py:72` (3s); `install-monitoring.sh:44` (2s), `:58` (3s) | — | ความถี่ตรวจซ้ำ | — | — |
| `RECORDED_CONFIG` | `host_spec.py:15-19` | 10 ชื่อ | ค่าที่บันทึกลง host-spec | `host_spec.py:116` | — |
| timeout ของ `run` | `host_spec.py:25` | `30` วินาที | เวลาสูงสุดของคำสั่งย่อย | `host_spec.py:25` | — |
| `SCALER_LOG_LEVEL` | (ไม่มีไฟล์ใดประกาศ) อ่านที่ `src/scaler/logging.py:9,20` | `INFO` (`logging.py:10`) | ระดับ log ของ scaler | `setup_logging` — ซึ่งไม่มีใครเรียก | ตอนนี้ไม่มีผลใด ๆ |
| `.gitignore` | `.gitignore:1-26` | ดู [2.15](02-code.md#215-ไฟล์ตั้งค่าโปรเจกต์อื่น-ๆ) | ไฟล์ที่ git ไม่เก็บ | git | — |
| `.gitattributes` | `.gitattributes:1-2` | `eol=lf` | ขึ้นบรรทัดแบบ LF | git | ถอด → `.sh` บน Windows อาจได้ CRLF แล้ว bash พัง |

---

## 4.9 สิ่งที่น่าสงสัย

### ก. ประกาศไว้แต่ไม่ถูกใช้ (หรือถูกทับจนไม่มีผล)
1. **`fullnameOverride: kps`** (`monitoring-values.yaml:7`) — ถูกทับด้วย `--set-string fullnameOverride=${HELM_RELEASE}` ทุกครั้ง (`install-monitoring.sh:31`); comment บรรทัด 5-6 ยอมรับว่าซ้ำ ถ้าแก้ที่ไฟล์นี้อย่างเดียวจะงงว่าทำไมไม่มีผล
2. **`SCALER_LOG_LEVEL`, `setup_logging`, `get_logger`, `LOG_FORMAT`, `DATE_FORMAT`** (`src/scaler/logging.py`) — ไม่มีโค้ดไหนเรียก (ตั้งใจเป็นของเตรียมไว้ phase ถัดไป, `src/scaler/__init__.py:1`)
3. **แพ็กเกจ `capstone-scaler`** (`pyproject.toml:6`) — ติดตั้งเข้า venv (`Makefile:24`) แต่ไม่มี test/สคริปต์ไหน import `scaler`
4. **`.env` และ `*.env.local`** (`.gitignore:17-18`) — ถูก ignore แต่ไม่มีโค้ดใดอ่านไฟล์เหล่านี้ (ค้น `grep -rn '\.env\.local\|"\.env"' cluster src` ไม่พบ)
5. **`container_memory_swap`** — ตั้งใจเก็บไว้ (`monitoring-values.yaml:31-34`) "เพื่อพิสูจน์ว่าไม่ swap" แต่ไม่มีสคริปต์ใด query metric นี้ (ค้น `grep -rn memory_swap cluster` เจอแค่ comment)

### ข. ถูกใช้แต่ไม่ได้ประกาศ (หรือประกาศไม่ครบ)
1. **`SCALER_LOG_LEVEL`** — อ่านจาก env (`logging.py:20`) แต่ไม่อยู่ใน `.env` ไฟล์ใด
2. **`MIN_*_VERSION` ไม่อยู่ใน `require_var`** (`lib.sh:40-46`) — มีผล 2 แบบ:
   - **ลบบรรทัดทิ้ง:** `"${MIN_DOCKER_VERSION}"` ที่ `check-requirements.sh:50` ทำให้ `set -u` หยุดสคริปต์ด้วย error ดิบของ bash
     (`MIN_DOCKER_VERSION: unbound variable`) แทนข้อความที่อ่านง่ายของ `require_var`
   - **ตั้งเป็นค่าว่าง** (`MIN_DOCKER_VERSION=`): `version_ge X ""` คืนจริงเสมอ (`sort -V` เอาค่าว่างขึ้นก่อน) → การตรวจเวอร์ชันถูกปิดไปเงียบ ๆ
   - (ทั้งสองแบบทดลองด้วย bash snippet ที่ใช้ฟังก์ชัน `version_ge` เดียวกับ `check-requirements.sh:11`)
3. **ชื่อ Secret `grafana-admin` และ key `admin-user`/`admin-password`** — เขียนตายตัว 2 ที่ (`install-monitoring.sh:16,19,20` และ `monitoring-values.yaml:121-123`) ไม่มีตัวแปรกลาง
4. **port ของ Service** `9090` (Prometheus) และ `80` (Grafana) — เขียนตายตัวใน `prom.py:23`, `port-forward-prometheus.sh:10`, `port-forward-grafana.sh:10`, `install-monitoring.sh:54` (มาจากค่าเริ่มต้นของ chart)
5. **ชื่อ `agent-0`** (`lib.sh:51`) ผูกกับ `agents: 1` (`k3d-config.yaml:8`) โดยไม่มีตัวแปรร่วม
6. **ค่าคงที่ของ smoke test** (`CASES`, `METRICS_WAIT_SECONDS`, `[30m]`) อยู่ในโค้ด ไม่อยู่ใน config — ขัดเล็กน้อยกับหลัก "tunables ทั้งหมดอยู่ใน env" (`docs/prompts/phase0.md:31-32`) แต่สมเหตุสมผลเพราะเป็นนิยามของการทดสอบ
7. **ค่าที่คำนวณ** (`KUBE_CONTEXT` ฯลฯ) ถ้าผู้ใช้ใส่ใน `cluster.env` จะถูกทับเงียบ ๆ (`lib.sh:50-53`)

### ค. ค่าที่ไม่ถูกตรวจรูปแบบ
`require_var` ตรวจแค่ "ไม่ว่าง" — ค่าอย่าง `API_PORT=abc`, `PROM_SCRAPE_INTERVAL=5`, `AGENT_KUBE_RESERVED_MEMORY=400MB` จะผ่านไปพังที่ k3d/helm/kubelet แทน ด้วย error ที่อ่านยากกว่า
ยกเว้น `EXPERIMENT_NODE_LABEL` (ตรวจ `=`, `lib.sh:47`) และ `SERVER_MEMORY`/`AGENT_MEMORY` (ตรวจใน `to_mib`, `check-requirements.sh:17`)

---

## อ่านต่อ (เอกสารทางการ)

- Bash `set -a` (allexport): <https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html>
- GNU Make — overriding variables: <https://www.gnu.org/software/make/manual/html_node/Overriding.html>
- Helm values precedence: <https://helm.sh/docs/chart_template_guide/values_files/>
- k3d config file (env var substitution): <https://k3d.io/stable/usage/configfile/>
- kubelet configuration flags: <https://kubernetes.io/docs/reference/command-line-tools-reference/kubelet/>
- Kubernetes resource units: <https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/#resource-units-in-kubernetes>
- pyproject.toml spec: <https://packaging.python.org/en/latest/specifications/pyproject-toml/>

---

**สรุปส่วนที่ 4:** ตาราง config ครบทุกแหล่ง (versions.env 9 ค่า, cluster.env 22 ค่า, ค่าคำนวณ 4+5, k3d ตายตัว, Helm values, Makefile, pyproject,
Dockerfile, ค่าคงที่ในโค้ด) พร้อม file:line ทุกจุดที่อ่าน, เส้นทางการโหลด, ลำดับความสำคัญ 6 ชั้น และหัวข้อสิ่งที่น่าสงสัย
**ส่วนต่อไป:** [ข้อสังเกต](99-observations.md) (ส่วนที่ 5 ไม่ได้เขียน)
