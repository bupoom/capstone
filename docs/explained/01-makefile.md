# ส่วนที่ 1: Makefile (จุดเริ่มต้น)

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

[← ส่วนที่ 0](00-overview.md) · ถัดไป: [ส่วนที่ 2 โค้ดทีละส่วน →](02-code.md)

---

## 1.1 Makefile คืออะไร และในโปรเจกต์นี้ทำหน้าที่อะไร

[Make](00-overview.md#make) คือเครื่องมือที่อ่านไฟล์ชื่อ `Makefile` แล้วให้เราพิมพ์ `make <ชื่อ target>` แทนคำสั่งยาว ๆ
ในโปรเจกต์นี้ Makefile เป็นแค่ **"ทางเข้าบาง ๆ" (thin wrapper)** — บรรทัดแรกของไฟล์บอกไว้เอง (`Makefile:1-3`):
เกือบทุก target แค่เรียกสคริปต์ใน `cluster/` หนึ่งตัว งานจริงอยู่ในสคริปต์

**รูปแบบของ target หนึ่งตัว:**
```make
ชื่อtarget: สิ่งที่ต้องทำก่อน ## คำอธิบาย
	คำสั่งที่ 1      ← ต้องขึ้นต้นด้วย Tab (ไม่ใช่ space)
	คำสั่งที่ 2
```
- ส่วน `## คำอธิบาย` เป็นแค่ comment ที่ target `help` เอาไปแสดง
- `@` หน้าคำสั่ง = "ไม่ต้องพิมพ์ตัวคำสั่งออกจอก่อนรัน" (Make ปกติจะ echo คำสั่งก่อนรันทุกบรรทัด)

---

## 1.2 การตั้งค่าส่วนหัวของ Makefile (`Makefile:5-14`)

```make
SHELL := /usr/bin/env bash          # บรรทัด 5
.SHELLFLAGS := -euo pipefail -c     # บรรทัด 6
.DEFAULT_GOAL := help               # บรรทัด 7

VENV := .venv                       # บรรทัด 9
PY := $(VENV)/bin/python            # บรรทัด 10
OUT ?= runs/host-spec.json          # บรรทัด 12

.PHONY: help venv check up down smoke build-dummy host-spec test lint prometheus grafana   # บรรทัด 14
```

| บรรทัด | ความหมาย |
|---|---|
| `SHELL := /usr/bin/env bash` | ให้ Make รันคำสั่งใน recipe ด้วย Bash (ปกติ Make ใช้ `/bin/sh` ซึ่งความสามารถน้อยกว่า) `env bash` = หา bash จาก PATH |
| `.SHELLFLAGS := -euo pipefail -c` | ตัวเลือกที่ส่งให้ bash ทุกครั้ง: `-e` = เจอคำสั่งที่ล้มเหลวให้หยุดทันที, `-u` = ใช้ตัวแปรที่ไม่มีค่าให้ถือว่า error, `-o pipefail` = ใน pipe ถ้าคำสั่งไหนล้มก็ถือว่าทั้ง pipe ล้ม, `-c` = "รันข้อความถัดไปเป็นคำสั่ง" (Make ต้องการตัวนี้) |
| `.DEFAULT_GOAL := help` | พิมพ์ `make` เฉย ๆ → รัน `help` |
| `:=` | กำหนดค่าตัวแปรทันที (คำนวณครั้งเดียว) |
| `?=` | กำหนดค่า **เฉพาะเมื่อยังไม่มีค่า** → override ได้: `make host-spec OUT=runs/my.json` หรือ `OUT=... make host-spec` |
| `$(VENV)` | อ้างตัวแปร Make (ต่างจาก `${VAR}` ของ bash) |
| `.PHONY` | บอก Make ว่า target เหล่านี้ "ไม่ใช่ชื่อไฟล์" — ถ้ามีไฟล์ชื่อ `test` อยู่ใน repo Make จะไม่สับสนว่าเสร็จแล้ว |

### ตัวแปรของ Makefile ทั้งหมด

| ตัวแปร | ค่าเริ่มต้น | ใช้ที่ | override ได้ไหม |
|---|---|---|---|
| `SHELL` | `/usr/bin/env bash` | ทุก recipe | ได้ทางทฤษฎี (`make SHELL=...`) แต่ไม่ควร |
| `.SHELLFLAGS` | `-euo pipefail -c` | ทุก recipe | ไม่ควร |
| `.DEFAULT_GOAL` | `help` | ตอนพิมพ์ `make` เปล่า | — |
| `VENV` | `.venv` | `Makefile:19,21,22` | ได้ด้วย `make VENV=...` (`:=` ถูกทับได้จากบรรทัดคำสั่ง) |
| `PY` | `.venv/bin/python` | `Makefile:23,24,52,55` | ได้ แต่ไม่จำเป็น |
| `OUT` | `runs/host-spec.json` | `Makefile:43` | **ได้ — ออกแบบมาให้ override** (`Makefile:11` comment) |
| `MAKEFILE_LIST` | (Make สร้างเอง) รายชื่อ Makefile ที่อ่าน | `Makefile:17` | — |
| `$@` | (Make สร้างเอง) ชื่อ target ปัจจุบัน | `Makefile:25` | — |

> 📌 **สำคัญ:** ค่าตั้งของ cluster (เช่น `CLUSTER_NAME`, `AGENT_MEMORY`) **ไม่ได้อยู่ใน Makefile** และ
> **override ผ่าน `make ... CLUSTER_NAME=x` ไม่ได้** — สคริปต์จะโหลดจาก `cluster/cluster.env` ทับเสมอ
> (ดู [ส่วนที่ 4 ลำดับความสำคัญ](04-config.md#42-config-ถูกโหลดอย่างไร-และค่าไหนชนะ))

---

## 1.3 แผนภาพลำดับการเรียก (dependency graph)

```mermaid
flowchart TD
    classDef mk fill:#e3f2fd,stroke:#1565c0
    classDef sh fill:#fff3e0,stroke:#ef6c00
    classDef py fill:#e8f5e9,stroke:#2e7d32
    classDef cfg fill:#f3e5f5,stroke:#6a1b9a

    help[make help]:::mk
    venv[make venv]:::mk --> installed[".venv/.installed<br/>(ไฟล์ target)"]:::mk
    installed -. ขึ้นกับ .-> pyproject[pyproject.toml]:::cfg
    test[make test]:::mk --> venv
    lint[make lint]:::mk --> venv
    test --> pytest[pytest → tests/*.py]:::py
    lint --> ruff[ruff check .]:::py

    check[make check]:::mk --> chk[check-requirements.sh]:::sh
    up[make up]:::mk --> upsh[up.sh]:::sh
    upsh --> chk
    upsh --> k3dcfg[k3d-config.yaml]:::cfg
    upsh --> inst[install-monitoring.sh]:::sh
    inst --> mvals[monitoring-values.yaml]:::cfg
    inst --> prompy[prom.py targets]:::py
    upsh --> nrsh[node-report.sh]:::sh --> nrpy[node_report.py]:::py --> ku[kube_units.py]:::py

    down[make down]:::mk --> downsh[down.sh]:::sh
    bd[make build-dummy]:::mk --> bdsh[build-dummy.sh]:::sh --> dockerfile[workloads/dummy/Dockerfile]:::cfg
    smoke[make smoke]:::mk --> bd
    smoke --> smokesh[smoke.sh]:::sh --> smokepy[smoke.py]:::py --> prompy2[prom.py]:::py
    hs[make host-spec]:::mk --> hssh[host-spec.sh]:::sh --> hspy[host_spec.py]:::py
    prom[make prometheus]:::mk --> pfp[port-forward-prometheus.sh]:::sh
    graf[make grafana]:::mk --> pfg[port-forward-grafana.sh]:::sh

    lib[(lib.sh<br/>+ versions.env<br/>+ cluster.env)]:::cfg
    chk & upsh & inst & nrsh & downsh & bdsh & smokesh & hssh & pfp & pfg -. source .-> lib
```

**วิธีอ่าน:** ลูกศรทึบ = "เรียก/ขึ้นกับ"; ลูกศรประ `source` = สคริปต์ทุกตัวโหลด `lib.sh` (ซึ่งโหลด config) เป็นบรรทัดแรก ๆ
target ที่มีของต้องทำก่อนใน Makefile จริง ๆ มีแค่ 4 ตัว: `venv`→`.venv/.installed`, `test`→`venv`, `lint`→`venv`, `smoke`→`build-dummy`
(`Makefile:19,39,51,54`) — ส่วน `up`→`check-requirements.sh` เป็นการเรียกในสคริปต์ (`cluster/up.sh:6`) ไม่ใช่ใน Makefile

---

## 1.4 target ทีละตัว (ตามลำดับที่ใช้จริง)

ลำดับที่แนะนำใน `README.md:18-26`:
`make check` → แก้ `cluster/cluster.env` → `make up` → `make smoke` → `make grafana`/`make prometheus` → `make down`
ส่วน `venv`/`test`/`lint` ใช้ตอนแก้โค้ด, `host-spec` ใช้ตอนเก็บผลการทดลอง

---

### 1.4.1 `make help` — ดูรายการคำสั่ง

**ทำอะไร:** พิมพ์รายชื่อ target พร้อมคำอธิบาย  **ใช้ตอนไหน:** ครั้งแรกที่เจอโปรเจกต์ หรือจำชื่อคำสั่งไม่ได้
(และเป็นค่าเริ่มต้นเมื่อพิมพ์ `make` เปล่า, `Makefile:7`)

```make
help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'
```

| ชิ้นส่วน | ความหมาย |
|---|---|
| `grep -E '^[a-z-]+:.*## '` | หาบรรทัดที่ขึ้นต้นด้วยชื่อ (ตัวพิมพ์เล็กหรือ `-`), ตามด้วย `:` และมี `## ` — คือบรรทัดประกาศ target ที่มีคำอธิบาย (`-E` = ใช้ regex แบบขยาย) |
| `$(MAKEFILE_LIST)` | ชื่อไฟล์ Makefile ที่กำลังอ่าน (คือ `Makefile`) |
| `awk -F ':.*## '` | ตัดแต่ละบรรทัดออกเป็น 2 ส่วนด้วยตัวคั่น "`:` อะไรก็ได้ `## `" |
| `printf "  %-12s %s\n", $$1, $$2` | พิมพ์ชื่อ target ชิดซ้ายกว้าง 12 ช่อง แล้วตามด้วยคำอธิบาย; `$$` ใน Makefile = `$` ตัวเดียวที่ส่งให้ awk |

**ผลที่ควรเห็น:**
```
  help         List targets
  venv         Create .venv and install dev dependencies (pytest, ruff)
  check        Verify host requirements (tools, Docker, cgroup v2, memory budget)
  ...
```
บรรทัด `$(VENV)/.installed: pyproject.toml` ไม่ขึ้น เพราะขึ้นต้นด้วย `$` และไม่มี `##`

---

### 1.4.2 `make venv` — เตรียม Python สำหรับ test/lint

**ทำอะไร:** สร้าง [virtual environment](00-overview.md#venv) ที่ `.venv/` แล้วติดตั้ง pytest + ruff
**ทำไมต้องมี:** ข้อกำหนด "ห้ามติดตั้งของลง Python ของระบบ" (`docs/prompts/phase0.md:35-36`)
**ใช้ตอนไหน:** ไม่ต้องเรียกเองบ่อย — `make test`/`make lint` เรียกให้อัตโนมัติ
**สำคัญ:** สคริปต์ใน `cluster/` **ไม่ใช้** `.venv` เลย ใช้ `python3` ของเครื่อง (เพราะเขียนด้วย stdlib ล้วน, `README.md:153-154`)

```make
venv: $(VENV)/.installed ## Create .venv and install dev dependencies (pytest, ruff)     # บรรทัด 19

$(VENV)/.installed: pyproject.toml                                                      # บรรทัด 21
	python3 -m venv $(VENV)                                                             # 22
	$(PY) -m pip install --quiet --upgrade pip                                          # 23
	$(PY) -m pip install --quiet --editable '.[dev]'                                    # 24
	@touch $@                                                                           # 25
```

**กลไก "ไฟล์ตัวกั้น" (stamp file):**
- `venv` ไม่มีคำสั่งของตัวเอง แค่ขึ้นกับ target ชื่อไฟล์ `.venv/.installed`
- Make จะรันบรรทัด 22-25 **เฉพาะเมื่อ** ไฟล์ `.venv/.installed` ยังไม่มี **หรือ** `pyproject.toml` ถูกแก้ทีหลัง (เวลาแก้ไขไฟล์ใหม่กว่า)
- ถ้าไม่มีอะไรเปลี่ยน → `make venv` ไม่ทำอะไรเลย (เร็ว) → นี่คือเหตุผลที่ `test`/`lint` ขึ้นกับ `venv` ได้โดยไม่ช้า

| บรรทัด | คำสั่ง | ความหมายของ flag |
|---|---|---|
| 22 | `python3 -m venv .venv` | `-m venv` = รันโมดูล `venv` ของ Python เพื่อสร้างโฟลเดอร์ `.venv` ที่มี Python ส่วนตัว |
| 23 | `.venv/bin/python -m pip install --quiet --upgrade pip` | อัปเกรดตัวติดตั้งแพ็กเกจ `pip` ใน venv; `--quiet` = พิมพ์น้อย |
| 24 | `... pip install --quiet --editable '.[dev]'` | ติดตั้งโปรเจกต์นี้เอง (`.`) แบบ `--editable` (แก้โค้ดแล้วมีผลทันทีไม่ต้องติดตั้งใหม่) พร้อมกลุ่ม `[dev]` = `pytest==9.1.1`, `ruff==0.17.0` จาก `pyproject.toml:14-17`; ใส่ `'...'` เพราะ `[ ]` มีความหมายพิเศษใน bash |
| 25 | `touch $@` | สร้าง/อัปเดตเวลาไฟล์ `.venv/.installed` เพื่อบอกว่า "ติดตั้งเสร็จแล้ว" |

**ไล่ต่อ:** บรรทัด 24 อ่าน `pyproject.toml` → ติดตั้งแพ็กเกจชื่อ `capstone-scaler` ที่หาโค้ดใน `src/` (`pyproject.toml:19-20`) = `src/scaler/`

**ผลที่ควรเห็น:** มีแค่คำสั่งที่ถูก echo 3 บรรทัด (เพราะ `--quiet`) แล้วจบ
**error ที่พบบ่อย:**
- `The virtual environment was not created successfully because ensurepip is not available` → ระบบ Debian/Ubuntu ต้องมีแพ็กเกจ `python3-venv`
- `ERROR: Package 'capstone-scaler' requires a different Python` → `python3` เก่ากว่า 3.12 (`pyproject.toml:10`)

---

### 1.4.3 `make check` — ตรวจเครื่องก่อนเริ่ม

**ทำอะไร:** ตรวจว่าเครื่องพร้อม: มีเครื่องมือครบและเวอร์ชันพอ, Docker Engine ทำงาน, ใช้ cgroup v2, RAM พอ, ตั้งรหัสผ่าน Grafana แล้ว
**ใช้ตอนไหน:** ครั้งแรกสุด (มันจะสร้าง `cluster/cluster.env` ให้ด้วย) และเมื่อเปลี่ยนเครื่อง; `make up` เรียกให้อัตโนมัติอยู่แล้ว

```make
check: ## Verify host requirements (tools, Docker, cgroup v2, memory budget)    # บรรทัด 27
	@cluster/check-requirements.sh                                             # 28
```

**ไล่ต่อ:** `cluster/check-requirements.sh` → บรรทัด 4 `source lib.sh` → `load_env` (`cluster/lib.sh:70`) ซึ่ง
ถ้ายังไม่มี `cluster/cluster.env` จะ copy จาก `config/cluster.env.example` (`cluster/lib.sh:27-32`)
→ รายละเอียดการตรวจแต่ละข้อดู [ส่วนที่ 2.3](02-code.md#23-check-requirementssh--ตรวจเครื่อง)

**ผลที่ควรเห็น (สำเร็จ):**
```
==> tools
ok:   docker 29.9.0 (>= 24.0.0)
ok:   kubectl 1.37.1 (>= 1.35.0)
...
==> memory budget
ok:   server 3072 MiB + agent 6144 MiB + headroom 1536 MiB = 10752 MiB <= host 11xxx MiB
==> configuration
ok:   GRAFANA_ADMIN_PASSWORD is set
==> all requirement checks passed
```

**error ที่พบบ่อย:**
| ข้อความ | สาเหตุ / วิธีแก้ |
|---|---|
| `==> created cluster/cluster.env from config/cluster.env.example` แล้วตามด้วย `FAIL: GRAFANA_ADMIN_PASSWORD is empty` | **ปกติในการรันครั้งแรก** (`README.md:19`) → เปิด `cluster/cluster.env` ใส่รหัสผ่าน |
| `FAIL: Docker Engine is not reachable (is the daemon running, and is <user> in the docker group?)` | Docker ไม่ได้รัน หรือ user ไม่อยู่ในกลุ่ม `docker` |
| `FAIL: not enough memory: ...` | ลด `SERVER_MEMORY`/`AGENT_MEMORY` ใน `cluster/cluster.env` |
| `FAIL: host is not on cgroup v2` | ระบบเก่า/ตั้งค่า kernel ใช้ cgroup v1 |
| `WARNING: running under WSL: measurements ... DEVELOPMENT ONLY` | แค่เตือน ไม่ทำให้ล้ม |
| `ERROR: X is not set. Set it in cluster/cluster.env` | ลบค่าใน `cluster.env` ทิ้ง หรือ `cluster.env` เก่ากว่า example (ขาดค่าใหม่) |

---

### 1.4.4 `make up` — สร้าง cluster + ติดตั้ง monitoring

**ทำอะไร:** ทั้งกระบวนการ: ตรวจเครื่อง → สร้าง (หรือเปิด) cluster → รอ node → สร้าง namespace → ติดตั้ง Prometheus/Grafana →
รอจน target ทุกตัว up → พิมพ์ตารางทรัพยากรของ node → พิมพ์วิธีใช้งาน
**ทำไมต้องมี:** ให้สร้างสภาพแวดล้อมเดิมซ้ำได้ด้วยคำสั่งเดียว และรันซ้ำได้ปลอดภัย ([idempotent](00-overview.md#idempotent))
**ใช้ตอนไหน:** หลัง `make check` ผ่าน, หลังเปิดเครื่องใหม่ (cluster หยุดอยู่), หลัง `make down`

```make
up: ## Create the cluster and install monitoring (idempotent)    # บรรทัด 30
	@cluster/up.sh                                              # 31
```

**ไล่ต่อจนถึงโค้ดที่ทำงานจริง:**
```
cluster/up.sh
├─ source lib.sh                       (โหลด config, up.sh:4)
├─ check-requirements.sh               (up.sh:6)
├─ k3d cluster create --config k3d-config.yaml   (up.sh:15)  หรือ  k3d cluster start (up.sh:11)
├─ kubectl wait node --all             (up.sh:19)
├─ kubectl create namespace ... | kubectl apply   (up.sh:23-25)
├─ install-monitoring.sh               (up.sh:27)
│   ├─ สร้าง Secret grafana-admin       (install-monitoring.sh:11-23)
│   ├─ helm upgrade --install ... --values monitoring-values.yaml  (install-monitoring.sh:26-36)
│   ├─ รอ Prometheus / node-exporter / Grafana   (install-monitoring.sh:39-59)
│   └─ python3 prom.py targets --wait 600        (install-monitoring.sh:62)
└─ node-report.sh                      (up.sh:30)
    └─ kubectl get nodes -o json | python3 node_report.py  (node-report.sh:7)
         └─ from kube_units import ... (node_report.py:11)
```
คำอธิบายทีละบรรทัดอยู่ใน [ส่วนที่ 2.4–2.6](02-code.md#24-upsh--สร้าง-cluster)

**ผลที่ควรเห็น (ตัดย่อ):**
```
==> creating k3d cluster 'capstone' (rancher/k3s:v1.36.5-k3s1, server 3g, agent 6g)
... (ข้อความของ k3d) ...
==> waiting for nodes
==> namespaces
==> grafana admin secret
==> kube-prometheus-stack 92.3.0 (release kps, scrape interval 5s)
==> waiting for Prometheus
==> waiting for node-exporter on every node
==> waiting for Grafana to answer
==> waiting for all Prometheus targets to be up
JOB                          INSTANCE                 HEALTH   PATH
apiserver                    ...                      up       /metrics
...
all N Prometheus targets are up
==> node resources (Capacity / Allocatable)
NODE                          CPU cap CPU alloc     MEM capacity  MEM allocatable
k3d-capstone-agent-0 ...
Agent memory check (k3d-capstone-agent-0):
  AGENT_MEMORY (docker limit)         6144.0 MiB
  reported Capacity                   6291.5 MiB (+2.40% vs docker limit)
  ...
Cluster 'capstone' is ready.
  kubectl:     kubectl --context k3d-capstone get pods -A
  ...
```
(ตัวเลข Capacity 6291.5 MiB มาจาก `README.md:162-171`)

**ใช้เวลา:** ครั้งแรกหลายนาที (ดาวน์โหลด image k3s และ chart)

**error ที่พบบ่อย:**
| ข้อความ | สาเหตุ |
|---|---|
| `WARNING: node settings (memory, kubelet args, k3s image) are only applied at creation` | cluster มีอยู่แล้ว — ถ้าแก้ค่า node ต้อง `make down` ก่อน (`cluster/up.sh:10`) |
| `ERROR: StatefulSet prometheus-kps-prometheus was not created within 600s` | Prometheus Operator ทำงานไม่ทัน / server node RAM ไม่พอ |
| `ERROR: Grafana did not report healthy within 600s` | Grafana ช้า/OOM — ดู log ตามคำแนะนำในข้อความ |
| `ERROR: N of M Prometheus targets are not up` | มี target ที่ scrape ไม่ได้ (`cluster/prom.py:77`) |
| `ERROR: Capacity - Allocatable does not match kube-reserved + eviction-hard` | kubelet ไม่ได้รับค่า reservation ที่ตั้ง (`cluster/node_report.py:51-52`) → `make up` ล้ม **หลัง** ติดตั้งทุกอย่างแล้ว |
| `Error: ... port 6550 already in use` (จาก k3d) | มีอะไรใช้ `API_PORT` อยู่แล้ว |

---

### 1.4.5 `make build-dummy` — สร้าง image ของ dummy และยัดเข้า cluster

**ทำอะไร:** `docker build` image จาก `workloads/dummy/` → `k3d image import` เข้า node ทุกตัว → ตรวจว่ามีอยู่จริงบน agent
**ทำไมต้องมี:** Pod ใน cluster ต้องมี image; โปรเจกต์ไม่ใช้ registry จึงต้องยัด image เข้า node ตรง ๆ (`README.md:155-156`)
**ใช้ตอนไหน:** หลังแก้ `stress.py`/`Dockerfile`; `make smoke` เรียกให้ทุกครั้งอยู่แล้ว

```make
build-dummy: ## Build the dummy workload image and import it into the cluster    # บรรทัด 36
	@cluster/build-dummy.sh                                                     # 37
```

**ไล่ต่อ:** `cluster/build-dummy.sh` → `require_cluster` (ต้องมี cluster ก่อน, บรรทัด 5) → `docker build` ใช้
`workloads/dummy/Dockerfile` (บรรทัด 8-11) → `k3d image import` (บรรทัด 14) → `docker exec <agent> crictl images` ตรวจ (บรรทัด 17-23)
→ รายละเอียดใน [ส่วนที่ 2.8](02-code.md#28-build-dummysh--build-และ-import-image) และ [ส่วนที่ 3](03-dummy.md)

**ผลที่ควรเห็น:**
```
==> building capstone/dummy-stress:0.1.0 (base python:3.14.8-slim-bookworm)
==> importing capstone/dummy-stress:0.1.0 into cluster 'capstone'
==> image available on k3d-capstone-agent-0
```
**error ที่พบบ่อย:** `ERROR: cluster 'capstone' does not exist. Run 'make up' first.` · `ERROR: ... is not present on k3d-capstone-agent-0 after import`

---

### 1.4.6 `make smoke` — ทดสอบระบบทั้งหมดด้วย dummy 3 ตัว

**ทำอะไร:** build dummy ก่อน (เพราะ `smoke: build-dummy`) แล้วรัน Pod 3 ตัวบน agent:
`ok` (ต้องจบดี), `oom` (ต้องโดนฆ่าเพราะ RAM เกิน), `throttle` (ต้องจบดีแต่โดนจำกัด CPU) → ตรวจกับ Prometheus → พิมพ์ตาราง → ลบ Pod
**ทำไมต้องมี:** พิสูจน์ว่า (1) limit ของ Kubernetes ทำงานจริง (2) Pod ไปลง agent จริง (3) Prometheus เห็นตัวเลขของ Pod จริง
**ใช้ตอนไหน:** หลัง `make up` ครั้งแรก, หลังเปลี่ยนค่า monitoring/kubelet, ก่อนเริ่มเก็บข้อมูลจริง

```make
smoke: build-dummy ## Run the three smoke-test Pods and check Prometheus sees them    # บรรทัด 39
	@cluster/smoke.sh                                                               # 40
```

**ไล่ต่อ:** (1) Make รัน `build-dummy` ก่อน → (2) `cluster/smoke.sh` → `require_cluster` → `exec python3 cluster/smoke.py`
(`cluster/smoke.sh:7`) → `smoke.py` เรียก `kubectl` และ `prom.py` → ดู [ส่วนที่ 2.9](02-code.md#29-smokepy--smoke-test)

**ผลที่ควรเห็น:**
```
==> started smoke-ok: --mem-mb 200 --cpu-seconds 10 --hold-seconds 20 (limits cpu=1, memory=400Mi)
==> started smoke-oom: --mem-mb 512 --ramp-seconds 60 (limits cpu=1, memory=256Mi)
==> started smoke-throttle: --cpu-seconds 15 --cpu-workers 1 (limits cpu=500m, memory=128Mi)
==> smoke-ok: Succeeded / Completed
==> smoke-oom: Failed / OOMKilled
==> smoke-throttle: Succeeded / Completed

CASE      PHASE      REASON     NODE                    WALL s SELF PEAK MiB PROM PEAK MiB  RESULT
-------------------------------------------------------------------------------------------------
ok        Succeeded  Completed  k3d-capstone-agent-0      30.x         2xx.x         2xx.x  PASS
oom       Failed     OOMKilled  k3d-capstone-agent-0         -             -         1xx.x  PASS
throttle  Succeeded  Completed  k3d-capstone-agent-0      30.x          xx.x          xx.x  PASS
throttle CFS throttling (container cgroup): ... of ... periods throttled, ... s throttled
throttle CFS throttling (pod cgroup      ): ...
  (last sample Prometheus got; cAdvisor can miss the final seconds of a container)
==> smoke Pods deleted
smoke test passed (3/3)
```
(ตัวเลขจริงขึ้นกับเครื่อง; รูปแบบมาจาก `cluster/smoke.py:166-186,219`)

**ใช้เวลา:** ~1–3 นาที (oom ใช้ ~30s ก่อนโดนฆ่า, รอ metric สูงสุด 90s ต่อเคส)

**error ที่พบบ่อย:**
| ข้อความ | สาเหตุ |
|---|---|
| `FAIL oom: termination reason Completed, expected OOMKilled` | memory limit ไม่ถูกบังคับ (เช่น ไม่ใช่ cgroup v2) |
| `FAIL ...: Prometheus has no container_memory_working_set_bytes series` | Pod อายุสั้นเกิน cAdvisor ไม่ทันเก็บ หรือ scrape มีปัญหา |
| `FAIL throttle: Prometheus reports no CFS throttling ...` | metric throttling ถูกทิ้ง (ดู relabeling ใน `monitoring-values.yaml:35-59`) |
| `smoke-x did not finish within 240s` | Pod ติด `Pending` (เช่น image ไม่มี, node เต็ม) |
| `ErrImageNeverPull` (เห็นใน `kubectl describe`) | image ไม่อยู่บน agent → เพราะ `imagePullPolicy: Never` |

---

### 1.4.7 `make grafana` / `make prometheus` — เปิดหน้าเว็บดู

**ทำอะไร:** เปิด [port-forward](00-overview.md#port-forward) จาก `127.0.0.1:3000` → Grafana และ `127.0.0.1:9090` → Prometheus
**ใช้ตอนไหน:** อยากดูกราฟด้วยตาเอง; รันค้างไว้ (foreground) กด Ctrl-C เพื่อหยุด; ถ้าจะเปิดทั้งคู่ต้องเปิด 2 terminal

```make
prometheus: ## Port-forward Prometheus to localhost (foreground)    # บรรทัด 45
	@cluster/port-forward-prometheus.sh                             # 46

grafana: ## Port-forward Grafana to localhost (foreground)          # บรรทัด 48
	@cluster/port-forward-grafana.sh                                # 49
```

**ไล่ต่อ:** สคริปต์ `exec kubectl --context k3d-capstone -n monitoring port-forward --address 127.0.0.1 svc/kps-grafana 3000:80`
(`cluster/port-forward-grafana.sh:9-10`) — ดู [ส่วนที่ 2.11](02-code.md#211-port-forward-sh--เปิดหน้าเว็บ)

**ผลที่ควรเห็น:**
```
==> Grafana: http://localhost:3000  (Ctrl-C to stop)
Forwarding from 127.0.0.1:3000 -> 3000
```
เข้า Grafana ด้วย user `admin` และรหัสใน `cluster/cluster.env`
**error ที่พบบ่อย:** `unable to listen on port 3000: ... address already in use` → เปลี่ยน `GRAFANA_LOCAL_PORT`

---

### 1.4.8 `make host-spec` — บันทึกข้อมูลเครื่อง

**ทำอะไร:** เขียน JSON บรรยายเครื่อง (CPU, RAM, kernel, cgroup, WSL หรือไม่), เวอร์ชันเครื่องมือ, เวอร์ชันที่ pin, ค่า config สำคัญ,
commit ของ git, และข้อมูล node ใน cluster ลงไฟล์ `runs/host-spec.json`
**ทำไมต้องมี:** ในอนาคตทุกการทดลองจะเก็บไฟล์นี้ไว้คู่ผล → ไม่เอาผลจาก WSL ไปปนกับเครื่อง Linux จริงโดยไม่รู้ตัว (`cluster/host-spec.sh:2-3`)
**ใช้ตอนไหน:** ก่อน/หลังเก็บผลการทดลองแต่ละรอบ (ไม่ต้องมี cluster ก็ได้ — จะบันทึก `cluster_running: false`)

```make
host-spec: ## Write host/cluster description as JSON to $(OUT)    # บรรทัด 42
	@cluster/host-spec.sh $(OUT)                                 # 43
```
- `$(OUT)` → ค่าเริ่มต้น `runs/host-spec.json`; เปลี่ยนได้: `make host-spec OUT=runs/2026-11-08/host.json`

**ไล่ต่อ:** `cluster/host-spec.sh` → `python3 cluster/host_spec.py > ไฟล์ชั่วคราว` → `mv` เป็นชื่อจริง → [ส่วนที่ 2.10](02-code.md#210-host-specsh--host_specpy--บันทึกสเปกเครื่อง)

**ผลที่ควรเห็น:** `==> wrote runs/host-spec.json`
**error:** `ERROR: usage: host-spec.sh <output.json>` (ถ้าเรียกสคริปต์ตรงโดยไม่ใส่ path)

---

### 1.4.9 `make test` — รัน unit test

```make
test: venv ## Run unit tests      # บรรทัด 51
	$(PY) -m pytest               # 52
```
- `venv` ต้องเสร็จก่อน → แล้วรัน `.venv/bin/python -m pytest`
- pytest อ่านค่าจาก `pyproject.toml:22-25`: หา test ใน `tests/`, เพิ่ม `src`, `workloads/dummy`, `cluster` เข้า path (จึง `import stress` และ `import kube_units` ได้ตรง ๆ), `-ra` = สรุปเหตุผลของ test ที่ไม่ผ่าน/ข้าม
- test ที่มี: `tests/test_kube_units.py` (2 test), `tests/test_stress_args.py` (4 ฟังก์ชัน, หนึ่งในนั้นมี 8 กรณี) → [ส่วนที่ 2.13](02-code.md#213-tests--unit-test)
- **ไม่ต้องมี cluster**

**ผลที่ควรเห็น:** `============ 14 passed in 0.xxs ============` (2 + 2 + 8 + 2 = 14 กรณี — นับจากโค้ด
ในระหว่างเขียนเอกสารนี้ไม่ได้รัน `make test` จริง)
**error:** `ModuleNotFoundError: No module named 'stress'` → แก้ `pythonpath` ใน pyproject ผิด

---

### 1.4.10 `make lint` — ตรวจรูปแบบโค้ด

```make
lint: venv ## Run ruff            # บรรทัด 54
	$(PY) -m ruff check .         # 55
```
- `ruff check .` = ตรวจไฟล์ Python ทุกไฟล์ใต้โฟลเดอร์ปัจจุบัน
- กฎจาก `pyproject.toml:27-33`: บรรทัดยาวไม่เกิน 110, เป้าหมาย Python 3.12, เปิดชุดกฎ `E`/`W` (รูปแบบ pycodestyle), `F` (pyflakes: ตัวแปรไม่ใช้, import ผิด), `I` (เรียง import), `B` (bugbear: จุดที่มักเป็นบั๊ก), `UP` (ใช้ syntax ใหม่), `SIM` (เขียนให้ง่ายขึ้น)

**ผลที่ควรเห็น:** `All checks passed!`

---

### 1.4.11 `make down` — ลบทุกอย่าง

**ทำอะไร:** ลบ cluster และกวาดของที่ k3d ทิ้งไว้ (container, volume, network) — รันซ้ำได้ปลอดภัย
**ใช้ตอนไหน:** เลิกใช้งาน, อยากเปลี่ยนค่า node (memory, kubelet args, k3s image), cluster พัง

```make
down: ## Delete the cluster and all its k3d resources    # บรรทัด 33
	@cluster/down.sh                                     # 34
```

**ไล่ต่อ:** `cluster/down.sh` → `k3d cluster delete` (บรรทัด 11) → `docker rm -f` container ที่มี label `k3d.cluster=capstone` (17-22) →
`docker volume rm -f` (23-27) → `docker network rm k3d-capstone` (28-31) → [ส่วนที่ 2.12](02-code.md#212-downsh--ลบทุกอย่าง)

**ผลที่ควรเห็น:**
```
==> deleting k3d cluster 'capstone'
... (ข้อความของ k3d) ...
==> down complete
```
**ข้อควรรู้:** ไม่ลบ image dummy และ image ที่ดาวน์โหลดไว้ใน Docker ของเครื่อง (`README.md:201-202`); ข้อมูล Prometheus หายหมด (เก็บแบบ emptyDir)

---

## 1.5 ตารางสรุป

| target | ต้องมี cluster? | ทำก่อน (ใน Makefile) | สคริปต์ปลายทาง | รันซ้ำปลอดภัย? |
|---|---|---|---|---|
| `help` | ไม่ | — | (grep/awk) | ✓ |
| `venv` | ไม่ | `.venv/.installed` | pip | ✓ (ข้ามถ้าไม่เปลี่ยน) |
| `check` | ไม่ | — | `check-requirements.sh` | ✓ |
| `up` | ไม่ (สร้างเอง) | — | `up.sh` | ✓ |
| `build-dummy` | ใช่ | — | `build-dummy.sh` | ✓ |
| `smoke` | ใช่ | `build-dummy` | `smoke.sh` → `smoke.py` | ✓ (ลบ Pod เก่าก่อน) |
| `prometheus`/`grafana` | ใช่ | — | `port-forward-*.sh` | ✓ |
| `host-spec` | ไม่ | — | `host-spec.sh` → `host_spec.py` | ✓ (เขียนทับ) |
| `test` | ไม่ | `venv` | pytest | ✓ |
| `lint` | ไม่ | `venv` | ruff | ✓ |
| `down` | ไม่ | — | `down.sh` | ✓ |

---

## อ่านต่อ (เอกสารทางการ)

- GNU Make manual: <https://www.gnu.org/software/make/manual/make.html>
  - Phony targets: <https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html>
  - ตัวแปรและ `?=`: <https://www.gnu.org/software/make/manual/html_node/Setting.html>
  - Automatic variables (`$@`): <https://www.gnu.org/software/make/manual/html_node/Automatic-Variables.html>
- Bash `set` builtin (`-e`, `-u`, `-o pipefail`): <https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html>
- Python venv: <https://docs.python.org/3/library/venv.html>
- pip editable installs: <https://pip.pypa.io/en/stable/topics/local-project-installs/>
- pytest: <https://docs.pytest.org/> · ruff rules: <https://docs.astral.sh/ruff/rules/>

---

**สรุปส่วนที่ 1:** อธิบาย Makefile ทั้ง 11 target + ตัวแปร + กลไก stamp file ของ venv, ไล่ต่อถึงสคริปต์ปลายทาง,
ผลลัพธ์และ error ที่พบบ่อย พร้อม dependency graph
**ส่วนต่อไป:** [ส่วนที่ 2 — อธิบายโค้ดทีละส่วนตามเส้นทางที่รันจริง](02-code.md)
