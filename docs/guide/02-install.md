# 02 — ติดตั้งจากเครื่องเปล่าจน `make check` ผ่าน

อ่านไฟล์นี้เมื่อ... จะตั้งเครื่อง Linux ใหม่ให้ใช้โปรเจกต์นี้ได้

[← 01](01-repo-map.md) · ถัดไป: [03 workloads →](03-workloads.md)

## ศัพท์ที่ใช้

- **container** = โปรแกรมที่รันแยกจากเครื่อง โดยมี **image** เป็นต้นแบบ
- **Kubernetes** = ระบบจัดการ container; หน่วยที่รันคือ **Pod**; **node** คือเครื่อง (จริงหรือจำลอง) ที่ Pod รันอยู่
- **k3s** = Kubernetes ขนาดเล็ก; **k3d** = เครื่องมือรัน k3s ใน Docker; **cluster** = ชุด node ที่ได้
- **kubectl** = คำสั่งคุยกับ cluster; **Helm** = ตัวติดตั้งแพ็กเกจบน Kubernetes
- **cgroup v2** = กลไกของ Linux kernel ที่จำกัดและนับ CPU/memory ของ container

## ความต้องการของเครื่อง

| ทรัพยากร | ความต้องการ | หลักฐาน |
|---|---|---|
| RAM | ≥ 10,752 MiB ตามค่าเริ่มต้น (`SERVER_MEMORY` 3g + `AGENT_MEMORY` 6g + headroom 1536 MiB) | `cluster/check-requirements.sh` |
| Disk | ไม่มีค่าขั้นต่ำรวมกำหนดไว้ ดูขนาดที่ใช้จริงข้างล่าง; `make build` ต้องมีที่ว่างใน agent ≥ 2×ขนาด image + 5% ของดิสก์ + 1 GiB | `cluster/build-workload.sh` |
| CPU | ไม่มีค่าขั้นต่ำกำหนดไว้; CheckM2 ใช้ 1 CPU ต่อ Pod และ NA รัน 2 Pod พร้อมกัน | `workflow.yaml`, `config/strategies.yaml` |
| สถาปัตยกรรม | image ของ CheckM2 ใช้ Miniforge `Linux-x86_64` | `workloads/checkm2/Dockerfile` |

เครื่องที่ใช้ทดลองจริง: Fedora, 8 cores, 15.4 GiB RAM, SELinux enforcing ([step0-findings](../methodology/step0-findings.md))

ขนาดที่วัดบนเครื่องนั้น: ฐานข้อมูล CheckM2 ~2.9 GiB · image CheckM2 ~3.1 GB · image dummy ~183 MB ·
`.venv` ~528 MB · `.venv-ml` ~1.6 GB · ข้อมูล bin ทุกชุดรวม ~245 MB (ยังไม่นับ image ของ k3s และ monitoring)

## สิ่งที่ต้องมี

เวอร์ชันขั้นต่ำอ่านจาก `cluster/versions.env` คอลัมน์ "ตรวจ" เป็นคำสั่งดูว่าติดตั้งแล้ว

| เครื่องมือ | ขั้นต่ำ | ตรวจ | ป้าย | เอกสารติดตั้ง |
|---|---|---|---|---|
| Docker **Engine** (ไม่ใช่ Docker Desktop) | 24.0.0 | `docker --version` | `[รันตรวจแล้ว]` | <https://docs.docker.com/engine/install/> |
| kubectl | 1.35.0 | `kubectl version --client` | `[อ้างจากโค้ด ยังไม่ได้รัน]` | <https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/> |
| Helm | 3.14.0 | `helm version --short` | `[รันตรวจแล้ว]` | <https://helm.sh/docs/intro/install/> |
| k3d | 5.7.0 | `k3d version` | `[รันตรวจแล้ว]` | <https://k3d.io/> |
| Python (มีโมดูล `venv`) | 3.12.0 | `python3 -V` | `[รันตรวจแล้ว]` | <https://docs.python.org/3/using/unix.html> |
| bash, make, git | ไม่กำหนด | `make --version` | `[อ้างจากโค้ด ยังไม่ได้รัน]` | <https://www.gnu.org/software/make/>, <https://git-scm.com/downloads> |
| tmux (ไม่บังคับ ใช้กับ run ยาว) | ไม่กำหนด | `tmux -V` | `[อ้างจากโค้ด ยังไม่ได้รัน]` | <https://github.com/tmux/tmux/wiki/Installing> |

เครื่องที่ตรวจคู่มือนี้: Docker 29.9.3, kubectl 1.37.2, Helm 4.3.1, k3d 5.9.0, Python 3.15.2

เวอร์ชันที่ pin และระบบดึงเอง (ไม่ต้องติดตั้ง): k3s `rancher/k3s:v1.36.5-k3s1`, kube-prometheus-stack `92.3.0`,
base image ของ workload (`cluster/versions.env`), แพ็กเกจ Python (`pyproject.toml`, `ml/requirements.lock`)
โปรเจกต์ต้องต่ออินเทอร์เน็ตตอน `make venv`, `make up`, `make build`, `make ml` ครั้งแรก

## สิ่งที่ต่างกันตามเครื่อง

### user กับ Docker
user ต้องเรียก `docker` ได้โดยไม่ใช้ `sudo` (อยู่ในกลุ่ม docker): <https://docs.docker.com/engine/install/linux-postinstall/>
คำสั่ง `make` ของโปรเจกต์ไม่ใช้ `sudo`

### cgroup v2
ต้องเป็น cgroup v2 ทั้งเครื่องและ Docker — ต้องได้ `cgroup2fs` และ `2` — `[รันตรวจแล้ว]`

```bash
stat -fc %T /sys/fs/cgroup
docker info --format '{{.CgroupVersion}}'
```

ถ้าไม่ใช่ ให้ดูเอกสารของ distro ที่ใช้ (พื้นฐาน: <https://docs.kernel.org/admin-guide/cgroup-v2.html>)

### SELinux
(ระบบควบคุมสิทธิ์เพิ่มเติม เปิดโดยปริยายบน Fedora/RHEL) ดูโหมด — `[รันตรวจแล้ว]`

```bash
getenforce
```

- ถ้า `Enforcing`: ไม่ต้อง relabel และไม่ต้องทำอะไรเพิ่ม เพราะ node ของ k3d รันแบบ privileged อยู่แล้ว
  นี่เป็นข้อเบี่ยงเบนที่บันทึกไว้ ([measurement.md ข้อ 4](../methodology/measurement.md))
- ถ้ารัน image ของ workload ด้วย `docker run` เอง ต้องเพิ่ม `--security-opt label=disable` เฉพาะ container ทดสอบนั้น
- ถ้าไม่มีคำสั่ง `getenforce` แปลว่าเครื่องไม่มี SELinux

### WSL
`make check` จะเตือน ผลวัดบน WSL ใช้เพื่อพัฒนาเท่านั้น

## ขั้นตอน

**1. ดึงโค้ด** (งานอยู่บน branch `phase1`) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
git clone -b phase1 https://github.com/bupoom/capstone.git
cd capstone
```

ควรเห็น: โฟลเดอร์ `cluster/`, `src/`, `workloads/` · ถ้าไม่ผ่าน: ตรวจสิทธิ์เข้าถึงรีโปบน GitHub
(commit ที่ยังไม่ push จะไม่มีใน clone ให้ขอเจ้าของโปรเจกต์ push ก่อน)

**2. สร้าง virtual environment** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make venv
```

ควรเห็น: โฟลเดอร์ `.venv/` · ถ้าไม่ผ่าน: ตรวจว่า `python3` ≥ 3.12 และมีโมดูล `venv`
(บน Python 3.15 แพ็กเกจ PyYAML ถูก build จาก source ตามหมายเหตุใน `pyproject.toml`)

**3. ตรวจเครื่องครั้งแรก (คาดว่า fail)** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make check
```

ควรเห็น: `created cluster/cluster.env from config/cluster.env.example` แล้ว
`FAIL: GRAFANA_ADMIN_PASSWORD is empty`

**4. ตั้งรหัส Grafana** — เปิด `cluster/cluster.env` แล้วใส่ค่าหลัง `GRAFANA_ADMIN_PASSWORD=`
(ตั้งเองได้ ไฟล์นี้ไม่เข้า git และ**ห้าม commit**) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
${EDITOR:-nano} cluster/cluster.env
```

**5. ตรวจอีกครั้ง** — `[รันตรวจแล้ว]`

```bash
make check
```

ควรเห็น: บรรทัด `ok:` ทุกหมวด และจบด้วย `all requirement checks passed`

| ถ้าเห็น `FAIL:` | ดูตรงไหน |
|---|---|
| `<tool> not found` / `is older than` | ตารางสิ่งที่ต้องมี |
| `Docker Engine is not reachable` | เปิด Docker daemon, ตรวจกลุ่ม docker |
| `host is not on cgroup v2` | หัวข้อ cgroup v2 |
| `not enough memory` | ลด `SERVER_MEMORY`/`AGENT_MEMORY` ใน `cluster/cluster.env` (CheckM2 ใช้ limit 2560Mi ต่อ Pod; ค่าที่เปลี่ยนทำให้ผลเทียบกับ run เดิมไม่ได้) |
| `WORKLOAD_DATA_DIR ... does not exist` | สร้างโฟลเดอร์ หรือแก้ค่าใน `cluster/cluster.env` |

**6. รัน unit test และ lint** (ไม่ต้องมี cluster) — `[รันตรวจแล้ว]`

```bash
make test
make lint
```

ควรเห็น: `197 passed` และ `All checks passed!` (จำนวน test เปลี่ยนได้เมื่อโค้ดเปลี่ยน) ·
ถ้าไม่ผ่าน: อ่านชื่อ test ที่ fail ใน `tests/`

## ค่าตั้งของ cluster ที่ควรรู้ (`cluster/cluster.env`)

| Key | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `CLUSTER_NAME` / `API_PORT` | `capstone` / `6550` | ชื่อ cluster และ port ของ API บน `127.0.0.1` |
| `SERVER_MEMORY` / `AGENT_MEMORY` | `3g` / `6g` | memory ของ node ควบคุม และ node ที่รันงานทดลอง |
| `WORKLOAD_DATA_DIR` | `workloads` | โฟลเดอร์ข้อมูลของ workload บนเครื่อง |
| `WORKLOAD_DATA_NODE_DIR` | `/capstone-data` | path เดียวกันเมื่อมองจากใน agent node |
| `PROM_SCRAPE_INTERVAL` / `PROM_RETENTION` | `5s` / `24h` | ความถี่และอายุของ metrics |
| `PROM_LOCAL_PORT` / `GRAFANA_LOCAL_PORT` | `9090` / `3000` | port ตอน port-forward |

ค่าของ node และ mount ใช้ตอน**สร้าง** cluster เท่านั้น ถ้าเปลี่ยนต้องลบแล้วสร้างใหม่ (ดูคำเตือนใน [04](04-run-and-monitor.md))
ค่าอื่นอธิบายไว้เป็น comment ใน `config/cluster.env.example`
