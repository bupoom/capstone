# ส่วนที่ 0: ภาพรวมแบบคนทั่วไป

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

ถัดไป: [ส่วนที่ 1 Makefile →](01-makefile.md)

---

## 0.1 ระบบนี้คืออะไร

**เป้าหมายสุดท้ายของโปรเจกต์** (จาก `README.md:3-6`): สร้างโปรแกรมตัวเดียวที่รับ "งานแบตช์"
(batch workload — งานที่เริ่ม ทำ แล้วจบ เช่น วิเคราะห์ไฟล์ DNA หนึ่งไฟล์) ไปรันบน Kubernetes
โดยมีตัวจัดลำดับงานของตัวเอง ([DAG](#dag) engine) และส่วนตัดสินใจว่าจะให้ทรัพยากร (CPU, หน่วยความจำ)
แต่ละงานเท่าไร แล้วเปรียบเทียบหลายวิธี: ให้ค่าคงที่ (fixed), แบบ HPA, แบบ VPA และแบบใช้ ML ทำนาย

**สถานะของ repo ตอนนี้คือ "Phase 0" เท่านั้น** (`README.md:8-10`): มีแค่ฐานราก ได้แก่

1. **cluster จำลองในเครื่อง** — Kubernetes ขนาดเล็กที่รันอยู่ใน Docker บนเครื่องเรา สร้าง/ลบซ้ำได้เหมือนเดิมทุกครั้ง
2. **ระบบ monitoring** — Prometheus (เก็บตัวเลขการใช้ทรัพยากร) และ Grafana (หน้าจอกราฟ)
3. **workload dummy** — โปรแกรมปลอมที่ใช้ CPU/หน่วยความจำ "ตามที่สั่ง" เป๊ะ ๆ เพื่อเช็กว่าระบบวัดถูก
4. **smoke test** — ชุดทดสอบที่รัน dummy 3 แบบ แล้วเช็กว่าผลออกมาตามคาด และ Prometheus เห็นจริง

> ⚠️ **ยังไม่มี**: DAG engine, ตัวตัดสินใจ scale, โค้ดที่สร้าง Pod ผ่าน Kubernetes API แบบเป็นระบบ,
> ML ใด ๆ — ทั้งหมดนี้เป็นงานของ phase ถัดไป โฟลเดอร์ `src/scaler/` มีแค่ไฟล์ตั้งค่า logging ที่ยังไม่ถูกเรียกใช้
> (ดู [ข้อสังเกต](99-observations.md))

### ทำไมต้องมี Phase 0 แยก?
เพราะในอนาคตจะเอา "ตัวเลขการใช้ทรัพยากร" มาเปรียบเทียบกลยุทธ์ต่าง ๆ ถ้าเครื่องมือวัดเพี้ยน ผลเปรียบเทียบทั้งหมดก็เชื่อไม่ได้
Phase 0 จึงเน้น **"วัดให้ถูก และสร้างสภาพแวดล้อมซ้ำได้เหมือนเดิม"** มากกว่าฟีเจอร์ (`docs/prompts/phase0.md:7-8`)

---

## 0.2 เปรียบเทียบกับชีวิตจริง: "ครัวทดลองของร้านอาหาร"

ลองนึกถึงร้านอาหารเครือใหญ่ที่อยากหาว่า "แต่ละเมนูควรจัดพ่อครัวกี่คน กินพื้นที่เตาเท่าไร" ก่อนจะทำแบบนี้ได้
ต้องสร้าง **ครัวทดลอง** ที่วัดผลได้แม่นก่อน

| ในโลกจริง | ในระบบนี้ |
|---|---|
| ตึกทั้งหลังที่สร้างใหม่ได้ทุกครั้งตามพิมพ์เขียว | **cluster** ที่ `make up` สร้าง / `make down` ทุบทิ้ง |
| พิมพ์เขียวตึก | `cluster/k3d-config.yaml` |
| สมุดตั้งค่า (ขนาดห้อง, ชื่อห้อง, รหัสผ่าน) | `cluster/cluster.env` (ค่าที่ปรับได้) |
| ใบสั่งซื้ออุปกรณ์รุ่นที่ระบุแน่นอน | `cluster/versions.env` (เวอร์ชันที่ล็อกไว้) |
| **ห้องผู้จัดการ** (สำนักงาน, กล้องวงจรปิด, จอมอนิเตอร์) | **server node** — รันระบบควบคุมและ monitoring |
| **ห้องครัวทดลอง** ที่มีป้าย "เฉพาะพ่อครัวทดลองเท่านั้น" | **agent node** — ติด taint ให้รับแค่ Pod ทดลอง |
| พ่อครัวหนึ่งคนกับโต๊ะของเขา | **Pod** / **container** |
| สูตรอาหารที่พิมพ์ไว้ แจกให้พ่อครัวคนไหนก็ทำได้เหมือนกัน | **image** (`capstone/dummy-stress:0.1.0`) |
| พ่อครัวหุ่นยนต์ที่ "ใช้เตา 10 นาที กินพื้นที่ 200 ตร.ซม." ตามที่สั่งเป๊ะ | **workload dummy** (`stress.py`) |
| กล้องวงจรปิดที่จดว่าใครใช้เตาเท่าไรทุก 5 วินาที | **Prometheus** + **cAdvisor** |
| จอทีวีแสดงกราฟในห้องผู้จัดการ | **Grafana** |
| ผู้ตรวจที่ส่งหุ่นยนต์ 3 ตัวเข้าครัว: ตัวปกติ, ตัวกินที่เกินโต๊ะ (ต้องโดนไล่ออก), ตัวที่โดนจำกัดเวลาใช้เตา (ต้องช้าลง) | **smoke test** (`cluster/smoke.py`) |
| ป้ายหน้าห้องว่า "ห้องนี้ใช้ไฟได้ 6 kW, กันไว้ให้ระบบไฟของห้องเอง 0.6 kW" | `kube-reserved` + `eviction-hard` ของ agent |
| ประตูหน้าต่างที่เปิดให้ลูกค้ามองเข้ามาดูจอ | `kubectl port-forward` (`make grafana`, `make prometheus`) |
| ผู้จัดการทั่วไปที่เราสั่งงานผ่านคำสั่งสั้น ๆ | **Makefile** (`make up`, `make smoke`, ...) |

---

## 0.3 แผนภาพส่วนประกอบหลักและการไหลของข้อมูล

```mermaid
flowchart LR
    subgraph Host["เครื่องของเรา (Linux / WSL2)"]
        User(["คนพิมพ์คำสั่ง make ..."])
        Make["Makefile"]
        Scripts["cluster/*.sh<br/>+ cluster/*.py"]
        Env[("cluster/versions.env<br/>cluster/cluster.env")]
        DockerBuild["docker build<br/>workloads/dummy"]
        Browser(["เบราว์เซอร์<br/>localhost:3000 / 9090"])
    end

    subgraph Docker["Docker Engine"]
        subgraph Cluster["k3d cluster 'capstone'"]
            subgraph Server["server node (3g)"]
                API["Kubernetes API<br/>127.0.0.1:6550"]
                Prom["Prometheus"]
                Graf["Grafana"]
                KSM["kube-state-metrics"]
            end
            subgraph Agent["agent node (6g)<br/>taint: workload=experiment"]
                Kubelet["kubelet + cAdvisor"]
                NE["node-exporter"]
                Pods["Pod smoke-ok / smoke-oom /<br/>smoke-throttle<br/>(image dummy-stress)"]
            end
        end
    end

    User --> Make --> Scripts
    Env -. อ่านค่า .-> Scripts
    Scripts -- "k3d cluster create" --> Cluster
    Scripts -- "helm upgrade --install" --> API
    Scripts --> DockerBuild -- "k3d image import" --> Agent
    Scripts -- "kubectl apply (Pod)" --> API
    API --> Kubelet --> Pods
    Kubelet -- "metrics ทุก 5s" --> Prom
    NE -- metrics --> Prom
    KSM -- metrics --> Prom
    Prom --> Graf
    Scripts -- "kubectl get --raw<br/>(service proxy)" --> Prom
    Browser -- "kubectl port-forward" --> Graf
    Browser -- "kubectl port-forward" --> Prom
```

**อ่านแผนภาพแบบภาษาคน:**
1. เราพิมพ์ `make ...` → Makefile เรียกสคริปต์ใน `cluster/`
2. สคริปต์ทุกตัวอ่านค่าตั้งจาก `versions.env` และ `cluster.env` ก่อนเสมอ
3. สคริปต์สั่ง k3d สร้าง cluster (container Docker 2 ตัว = 2 node)
4. สคริปต์ติดตั้ง Prometheus/Grafana ผ่าน Helm ลงใน server node
5. สคริปต์ build image ของ dummy แล้วยัดเข้า agent node โดยตรง (ไม่ผ่าน registry)
6. smoke test สร้าง Pod 3 ตัวบน agent → kubelet/cAdvisor วัดการใช้ทรัพยากร → Prometheus เก็บ
7. smoke test ถาม Prometheus ผ่าน Kubernetes API (ไม่ต้องเปิด port-forward) แล้วสรุปผล
8. ถ้าอยากดูกราฟเอง ให้รัน `make grafana` แล้วเปิดเบราว์เซอร์

---

## 0.4 อภิธานศัพท์

> เรียงตามหมวด แต่ละคำอธิบายสั้น ๆ แบบภาษาคน ในเอกสารส่วนอื่นจะลิงก์กลับมาที่นี่

### เครื่องมือพื้นฐาน

| ศัพท์ | ความหมายแบบภาษาคน |
|---|---|
| <a id="terminal"></a>**Terminal / Shell / Bash** | หน้าต่างพิมพ์คำสั่ง; Bash คือ "ภาษา" ที่ใช้พิมพ์คำสั่งในหน้าต่างนั้น ไฟล์ `.sh` คือคำสั่ง Bash ที่เขียนเก็บไว้รันทีเดียว |
| <a id="script"></a>**Script (สคริปต์)** | ไฟล์ที่รวมคำสั่งหลายบรรทัดไว้ รันแล้วทำทีละบรรทัด เหมือนสูตรอาหารที่ทำตามลำดับ |
| <a id="make"></a>**Make / Makefile** | เครื่องมือที่ทำให้พิมพ์คำสั่งสั้น ๆ (`make up`) แทนคำสั่งยาว; Makefile คือไฟล์ที่บอกว่าแต่ละคำสั่งสั้นหมายถึงทำอะไร |
| <a id="target"></a>**Target** | ชื่อคำสั่งใน Makefile เช่น `up`, `smoke` |
| <a id="python"></a>**Python** | ภาษาโปรแกรมที่ใช้เขียนตัวช่วยใน `cluster/*.py` และ dummy |
| <a id="venv"></a>**venv (virtual environment)** | โฟลเดอร์ `.venv` ที่เก็บ Python + ไลบรารีของโปรเจกต์นี้แยกออกมา ไม่ไปปนกับ Python ของเครื่อง |
| <a id="stdlib"></a>**Standard library (stdlib)** | ไลบรารีที่มากับ Python อยู่แล้ว ไม่ต้องติดตั้งเพิ่ม (สคริปต์ใน repo นี้ใช้แค่ stdlib) |
| <a id="pytest"></a>**pytest** | เครื่องมือรัน unit test ของ Python |
| <a id="ruff"></a>**ruff** | เครื่องมือตรวจรูปแบบโค้ด Python (lint) ว่าเขียนเรียบร้อย ไม่มีจุดผิดที่เห็นได้ง่าย |
| <a id="lint"></a>**Lint** | การตรวจโค้ดแบบอัตโนมัติโดยไม่รัน เพื่อหาความผิดพลาด/ความไม่เป็นระเบียบ |
| <a id="unit-test"></a>**Unit test** | โค้ดเล็ก ๆ ที่เรียกฟังก์ชันหนึ่งแล้วเช็กว่าผลตรงคาดไหม |
| <a id="smoke-test"></a>**Smoke test** | การทดสอบแบบ "เปิดเครื่องดูว่ามีควันไหม" — รันจริงทั้งระบบแบบง่าย ๆ เพื่อดูว่าโดยรวมใช้งานได้ |
| <a id="env-var"></a>**Environment variable (env var)** | ตัวแปรที่ระบบปฏิบัติการส่งให้โปรแกรม เช่น `CLUSTER_NAME=capstone` โปรแกรมลูกที่ถูกเรียกต่อจะเห็นค่าด้วย |
| <a id="env-file"></a>**.env file** | ไฟล์ข้อความที่มีบรรทัด `ชื่อ=ค่า` ใช้เก็บ env var ไว้โหลดทีเดียว |
| <a id="json"></a>**JSON** | รูปแบบข้อความเก็บข้อมูลแบบมีโครงสร้าง `{"ชื่อ": ค่า}` อ่านได้ทั้งคนและโปรแกรม |
| <a id="yaml"></a>**YAML** | รูปแบบไฟล์ตั้งค่าที่ใช้การย่อหน้าแทนวงเล็บ อ่านง่ายกว่า JSON (Kubernetes ใช้มาก) |
| <a id="git"></a>**Git / .gitignore** | Git = ระบบเก็บประวัติไฟล์; `.gitignore` = รายชื่อไฟล์ที่ไม่ให้ Git เก็บ |
| <a id="idempotent"></a>**Idempotent** | รันซ้ำกี่รอบก็ได้ผลเหมือนรันครั้งเดียว ไม่พัง ไม่สร้างซ้ำ (`make up`, `make down` ออกแบบให้เป็นแบบนี้) |
| <a id="stdout"></a>**stdout / stderr** | "ช่องพูด" 2 ช่องของโปรแกรม: stdout = ผลลัพธ์ปกติ, stderr = ข้อความ error/เตือน |
| <a id="exit-code"></a>**Exit code** | ตัวเลขที่โปรแกรมคืนตอนจบ: `0` = สำเร็จ, ค่าอื่น = ล้มเหลว Make และ Bash ใช้ค่านี้ตัดสินว่าจะทำต่อไหม |
| <a id="pipe"></a>**Pipe (`\|`)** | ส่ง stdout ของคำสั่งซ้ายเป็น input ของคำสั่งขวา เช่น `kubectl get nodes -o json \| python3 node_report.py` |

### Container และ Docker

| ศัพท์ | ความหมายแบบภาษาคน |
|---|---|
| <a id="container"></a>**Container** | กล่องที่รันโปรแกรมแยกจากส่วนอื่นของเครื่อง มีไฟล์ของตัวเอง ถูกจำกัด CPU/RAM ได้ เหมือนห้องเช่าเล็ก ๆ ในตึกเดียวกัน |
| <a id="image"></a>**Image** | "แม่พิมพ์" ของ container: รวมระบบไฟล์ + โปรแกรม + คำสั่งเริ่มต้น สร้าง container จาก image เดียวกันกี่ตัวก็ได้ |
| <a id="docker"></a>**Docker / Docker Engine** | โปรแกรมที่สร้าง image และรัน container; Docker Engine คือตัวที่รันเบื้องหลัง (daemon) |
| <a id="docker-desktop"></a>**Docker Desktop** | Docker แบบมีหน้าจอสำหรับ Windows/Mac — โปรเจกต์นี้ *ไม่* ใช้ (ต้องการ Docker Engine ล้วน ๆ) |
| <a id="dockerfile"></a>**Dockerfile** | สูตรสร้าง image ทีละขั้น (`FROM`, `COPY`, `RUN`, ...) |
| <a id="registry"></a>**Registry** | คลังเก็บ image บนอินเทอร์เน็ต (เช่น Docker Hub) — โปรเจกต์นี้ *ไม่ใช้* สำหรับ dummy แต่ import เข้า node ตรง ๆ |
| <a id="tag"></a>**Tag** | ชื่อ/เวอร์ชันของ image เช่น `capstone/dummy-stress:0.1.0` |
| <a id="cgroup"></a>**cgroup (control group)** | กลไกของ Linux ที่จำกัดและนับการใช้ CPU/RAM ของกลุ่มโปรเซส — หัวใจที่ทำให้ container ถูกจำกัดทรัพยากรได้ |
| <a id="cgroup-v2"></a>**cgroup v2** | เวอร์ชันใหม่ของ cgroup (รวมเป็นลำดับชั้นเดียว) โปรเจกต์นี้บังคับใช้ v2 เพราะต้องอ่านไฟล์ `memory.peak` |
| <a id="memory-peak"></a>**memory.peak** | ไฟล์ใน cgroup v2 ที่ kernel จดค่า "หน่วยความจำสูงสุดเท่าที่เคยใช้" ของกลุ่มนั้น — แม่นกว่าการสุ่มวัด |
| <a id="wsl"></a>**WSL / WSL2** | Windows Subsystem for Linux — รัน Linux บน Windows; ใช้พัฒนาได้แต่ตัวเลขวัดผลไม่น่าเชื่อถือเท่าเครื่อง Linux จริง |
| <a id="crictl"></a>**crictl** | เครื่องมือดู container/image ภายใน node ของ Kubernetes (คล้าย `docker` แต่สำหรับ containerd) |
| <a id="containerd"></a>**containerd** | ตัวรัน container ที่ Kubernetes (k3s) ใช้ภายใน node |

### Kubernetes

| ศัพท์ | ความหมายแบบภาษาคน |
|---|---|
| <a id="kubernetes"></a>**Kubernetes (K8s)** | ระบบที่จัดการ container จำนวนมากบนหลายเครื่อง: ตัดสินว่า container ไหนไปรันเครื่องไหน, รีสตาร์ตถ้าพัง, จำกัดทรัพยากร |
| <a id="cluster"></a>**Cluster** | กลุ่มเครื่อง (node) ที่ Kubernetes ดูแลรวมกัน |
| <a id="node"></a>**Node** | เครื่องหนึ่งเครื่องใน cluster (ในโปรเจกต์นี้แต่ละ node คือ container Docker หนึ่งตัว) |
| <a id="server-node"></a>**Server node (control plane)** | node ที่รัน "สมอง" ของ Kubernetes (API server, scheduler) |
| <a id="agent-node"></a>**Agent node (worker)** | node ที่มีไว้รันงาน; ในโปรเจกต์นี้มีไว้ให้ Pod ทดลองเท่านั้น |
| <a id="pod"></a>**Pod** | หน่วยเล็กที่สุดที่ Kubernetes รัน = container หนึ่งตัวหรือมากกว่าที่อยู่ด้วยกัน |
| <a id="namespace"></a>**Namespace** | "ห้อง" ใน cluster สำหรับแยกกลุ่มของ เช่น `monitoring` กับ `experiments` |
| <a id="api"></a>**API** | ช่องทางให้โปรแกรมคุยกับโปรแกรม; Kubernetes API คือประตูที่ทุกคำสั่ง (สร้าง Pod, ดูสถานะ) ต้องผ่าน |
| <a id="kubectl"></a>**kubectl** | โปรแกรมบรรทัดคำสั่งสำหรับคุยกับ Kubernetes API |
| <a id="kubeconfig"></a>**kubeconfig / context** | ไฟล์ `~/.kube/config` เก็บที่อยู่ + กุญแจของแต่ละ cluster; "context" คือชื่อเรียก cluster หนึ่งในไฟล์นั้น (ที่นี่คือ `k3d-capstone`) |
| <a id="manifest"></a>**Manifest** | เอกสาร YAML/JSON ที่บรรยาย "ของที่อยากให้มี" ใน cluster เช่น Pod หน้าตาแบบนี้ แล้ว `kubectl apply` ส่งไป |
| <a id="kubelet"></a>**kubelet** | โปรแกรมผู้ดูแลประจำแต่ละ node: รับคำสั่งจาก API แล้วสั่ง containerd รัน container, รายงานสถานะ |
| <a id="cadvisor"></a>**cAdvisor** | ส่วนหนึ่งใน kubelet ที่วัดการใช้ CPU/RAM ของแต่ละ container เป็นระยะ ๆ (housekeeping interval) |
| <a id="housekeeping"></a>**Housekeeping interval** | ความถี่ที่ cAdvisor อัปเดตตัวเลขของ container (ที่นี่ตั้ง 5s; ค่าปกติ 10s) |
| <a id="k3s"></a>**k3s** | Kubernetes ฉบับย่อขนาดเบา ทำโดย Rancher |
| <a id="k3d"></a>**k3d** | เครื่องมือที่รัน k3s ไว้ใน container Docker → สร้าง cluster หลาย node บนเครื่องเดียวได้ในไม่กี่นาที |
| <a id="taint"></a>**Taint / Toleration** | Taint = ป้าย "ห้ามเข้า" ที่ติดบน node; Toleration = บัตรผ่านที่ Pod ต้องมีถึงจะเข้า node ที่ติด taint ได้ |
| <a id="label"></a>**Label / nodeSelector** | Label = ป้ายชื่อ `key=value` บนของใน cluster; nodeSelector = Pod บอกว่า "ฉันจะไปเฉพาะ node ที่มี label นี้" |
| <a id="requests-limits"></a>**Requests / Limits** | Requests = ทรัพยากรที่ Pod "จองไว้" (ใช้ตัดสินว่าวางที่ node ไหนได้); Limits = เพดานสูงสุด ห้ามเกิน |
| <a id="qos"></a>**QoS Guaranteed** | ระดับความสำคัญของ Pod เมื่อ requests = limits ทุกค่า → โดนไล่ (evict) ทีหลังสุด และแยกจากกันชัดเจน |
| <a id="millicore"></a>**CPU millicore (`500m`)** | หน่วย CPU: `1000m` = 1 core; `500m` = ครึ่ง core |
| <a id="quantity"></a>**Quantity (`256Mi`, `1G`)** | วิธีเขียนขนาดใน Kubernetes: `Mi`/`Gi` = ฐาน 1024 (MiB/GiB), `M`/`G` = ฐาน 1000 |
| <a id="capacity"></a>**Capacity / Allocatable** | Capacity = ทรัพยากรทั้งหมดที่ node รายงาน; Allocatable = ส่วนที่ Pod ใช้ได้จริง (หลังหักส่วนกันไว้) |
| <a id="kube-reserved"></a>**kube-reserved** | หน่วยความจำที่กันไว้ให้ kubelet/containerd เอง ไม่ให้ Pod ใช้ |
| <a id="eviction"></a>**Eviction / eviction-hard** | เมื่อหน่วยความจำ node เหลือน้อยกว่าเกณฑ์ (`eviction-hard`) kubelet จะไล่ Pod ออกเพื่อรักษา node |
| <a id="oomkilled"></a>**OOMKilled** | Out-Of-Memory Killed — kernel ฆ่าโปรแกรมทันทีเพราะใช้ RAM เกิน limit |
| <a id="throttling"></a>**CPU throttling (CFS)** | เมื่อ container ใช้ CPU ครบโควตาในรอบเวลาหนึ่ง (period 100ms) kernel จะ "หยุดพัก" มันจนจบรอบ → โปรแกรมช้าลงแต่ไม่ตาย |
| <a id="phase"></a>**Pod phase** | สถานะของ Pod: `Pending` → `Running` → `Succeeded` (จบดี) หรือ `Failed` (จบไม่ดี) |
| <a id="restart-policy"></a>**restartPolicy: Never** | ถ้า container จบ (ดีหรือพัง) ไม่ต้องรันใหม่ — เหมาะกับงานแบตช์ |
| <a id="imagepullpolicy"></a>**imagePullPolicy: Never** | ห้ามไปดาวน์โหลด image จาก registry ใช้แค่ที่มีอยู่ใน node แล้ว |
| <a id="daemonset"></a>**DaemonSet** | ชนิดของงานที่รัน Pod "หนึ่งตัวต่อหนึ่ง node" เช่น node-exporter |
| <a id="deployment"></a>**Deployment / StatefulSet** | ชนิดของงานที่รัน Pod ค้างไว้ตลอด (Grafana = Deployment, Prometheus = StatefulSet) |
| <a id="rollout"></a>**Rollout status** | คำสั่งรอจนกว่า Deployment/StatefulSet/DaemonSet พร้อมใช้งานทุกตัว |
| <a id="service"></a>**Service / ClusterIP** | ชื่อ + ที่อยู่คงที่ใน cluster ที่ชี้ไปหา Pod; ClusterIP = เข้าถึงได้เฉพาะภายใน cluster |
| <a id="service-proxy"></a>**Service proxy** | ฟีเจอร์ของ API server ที่ส่งต่อ HTTP request ไปยัง Service ข้างใน — สคริปต์ใช้ถาม Prometheus โดยไม่ต้อง port-forward |
| <a id="port-forward"></a>**Port-forward** | เปิดอุโมงค์จาก port บนเครื่องเรา (เช่น 3000) เข้าไปถึง Service ใน cluster |
| <a id="secret"></a>**Secret** | ของใน Kubernetes ที่เก็บข้อมูลลับ เช่น รหัสผ่าน Grafana |
| <a id="load-balancer"></a>**LoadBalancer / Traefik** | ตัวรับทราฟฟิกจากภายนอกเข้า cluster — โปรเจกต์นี้ปิดทั้งคู่ เพราะไม่ต้องใช้ |
| <a id="helm"></a>**Helm / chart / release / values** | Helm = ตัวติดตั้งแพ็กเกจสำหรับ Kubernetes; chart = แพ็กเกจ; release = การติดตั้งหนึ่งครั้ง (ที่นี่ชื่อ `kps`); values = ไฟล์ปรับแต่ง chart |
| <a id="operator"></a>**Operator** | โปรแกรมใน cluster ที่คอยสร้าง/ดูแลของบางอย่างให้อัตโนมัติ (Prometheus Operator สร้าง StatefulSet ของ Prometheus) |

### Monitoring และ metric

| ศัพท์ | ความหมายแบบภาษาคน |
|---|---|
| <a id="metric"></a>**Metric** | ตัวเลขที่วัดเป็นระยะ เช่น "หน่วยความจำที่ Pod นี้ใช้ ณ วินาทีนี้" |
| <a id="time-series"></a>**Time series / series** | ชุดของค่า metric หนึ่งตัวตามเวลา (มี label แยก เช่น pod="smoke-ok") |
| <a id="prometheus"></a>**Prometheus** | ฐานข้อมูลที่ "ไปดึง (scrape)" metric จากเป้าหมายทุก ๆ N วินาทีแล้วเก็บไว้ |
| <a id="scrape"></a>**Scrape / scrape interval / target** | Scrape = การไปดึง metric; interval = ดึงถี่แค่ไหน (5s); target = ปลายทางที่ไปดึง |
| <a id="promql"></a>**PromQL** | ภาษาถาม Prometheus เช่น `max_over_time(container_memory_working_set_bytes{pod="smoke-ok"}[30m])` |
| <a id="grafana"></a>**Grafana** | เว็บแสดงกราฟจากข้อมูลใน Prometheus |
| <a id="kube-prometheus-stack"></a>**kube-prometheus-stack** | Helm chart ชุดใหญ่ที่รวม Prometheus, Grafana, exporter และ dashboard สำเร็จรูป |
| <a id="node-exporter"></a>**node-exporter** | ตัววัดระดับเครื่อง (CPU/RAM/ดิสก์ของ node ทั้งเครื่อง) |
| <a id="kube-state-metrics"></a>**kube-state-metrics** | ตัวแปลง "สถานะของ object ใน Kubernetes" (Pod กี่ตัว อยู่ phase ไหน) เป็น metric |
| <a id="servicemonitor"></a>**ServiceMonitor** | ของใน cluster ที่บอก Prometheus ว่า "ไป scrape Service นี้ด้วย" |
| <a id="relabeling"></a>**Relabeling (metric relabelings)** | กฎกรอง/แก้ label ของ metric ก่อนเก็บ — ที่นี่ใช้ทิ้ง metric ที่ไม่ต้องการ |
| <a id="working-set"></a>**Working set** | หน่วยความจำที่ container "ใช้อยู่จริง" ตามที่ Kubernetes นับ (ตัวเลขที่ใช้ตัดสินว่าจะ OOM/evict) |
| <a id="retention"></a>**Retention** | เก็บข้อมูลย้อนหลังนานแค่ไหน (24h) |
| <a id="emptydir"></a>**emptyDir** | พื้นที่เก็บชั่วคราวที่หายไปเมื่อ Pod หาย — Prometheus ที่นี่เก็บข้อมูลแบบนี้ |

### ศัพท์ของเป้าหมายในอนาคต (ยังไม่มีในโค้ด)

| ศัพท์ | ความหมายแบบภาษาคน |
|---|---|
| <a id="batch"></a>**Batch workload** | งานที่เริ่ม-ทำ-จบ ไม่ได้รันค้างตลอด เช่น ประมวลผลไฟล์หนึ่งชุด |
| <a id="dag"></a>**DAG (Directed Acyclic Graph)** | แผนผังงานที่บอกว่างานไหนต้องเสร็จก่อนงานไหน โดยไม่มีวงวน — เหมือนสูตรอาหาร "ต้มน้ำก่อน แล้วค่อยลวกเส้น" |
| <a id="autoscaling"></a>**Autoscaling** | ปรับทรัพยากรอัตโนมัติตามภาระงาน |
| <a id="hpa"></a>**HPA (Horizontal Pod Autoscaler)** | scale แบบ "เพิ่มจำนวน Pod" |
| <a id="vpa"></a>**VPA (Vertical Pod Autoscaler)** | scale แบบ "ขยาย CPU/RAM ของ Pod เดิม" |
| <a id="workload"></a>**Workload** | โปรแกรม/งานที่เอามารันในระบบ (ที่นี่: dummy และ workload จริงอื่นที่ไม่ได้อธิบาย) |

---

## 0.5 แผนที่ไฟล์ใน repo

```
capstone/
├── Makefile                  ← จุดเริ่มต้น: คำสั่ง make ทั้งหมด (ส่วนที่ 1)
├── README.md                 ← คู่มือฉบับย่อของผู้เขียน
├── pyproject.toml            ← ตั้งค่า Python project, pytest, ruff
├── .gitignore / .gitattributes
├── config/
│   └── cluster.env.example   ← ต้นแบบค่าตั้ง (ถูก copy เป็น cluster/cluster.env)
├── cluster/                  ← โค้ดหลักของ Phase 0 ทั้งหมด (ส่วนที่ 2)
│   ├── versions.env          ← เวอร์ชันที่ล็อกไว้
│   ├── cluster.env           ← (สร้างอัตโนมัติ, ไม่อยู่ใน git) ค่าตั้งของเรา
│   ├── lib.sh                ← ฟังก์ชันกลาง + โหลด config (ทุกสคริปต์ source ไฟล์นี้)
│   ├── k3d-config.yaml       ← พิมพ์เขียว cluster
│   ├── monitoring-values.yaml← ค่าปรับแต่ง kube-prometheus-stack
│   ├── check-requirements.sh, up.sh, down.sh, install-monitoring.sh,
│   │   node-report.sh, build-dummy.sh, smoke.sh, host-spec.sh,
│   │   port-forward-grafana.sh, port-forward-prometheus.sh
│   └── prom.py, smoke.py, node_report.py, kube_units.py, host_spec.py
├── src/scaler/               ← แพ็กเกจสำหรับ phase ถัดไป (ตอนนี้มีแค่ logging.py)
├── tests/                    ← unit test (pytest)
├── workloads/
│   ├── dummy/                ← workload dummy (ส่วนที่ 3)
│   └── checkm2/              ← workload จริง — ไม่อธิบายในเอกสารนี้ (ถูก .gitignore)
├── docs/
│   ├── prompts/phase0.md     ← spec/prompt ของงาน Phase 0
│   ├── CODE_EXPLAINED.md     ← index ของเอกสารนี้ (ถูก .gitignore)
│   └── explained/            ← เอกสารนี้ (ถูก .gitignore)
└── runs/                     ← ที่เก็บผลลัพธ์ เช่น host-spec.json (เนื้อหาถูก .gitignore)
```

**workload อื่นที่ไม่อธิบาย:** `workloads/checkm2/` (มี `Dockerfile.checkm2-standalone`, `process_one_bin.sh`,
`README.md`, ข้อมูล `bins/`, `synthetic_bins_for_scaling/`, `checkm2_database/`) — เป็น workload จริงสำหรับ
phase ถัดไป ไม่มีไฟล์ใดในระบบหลัก (`Makefile`, `cluster/`, `src/`, `tests/`) อ้างถึงมัน
(ตรวจด้วย `grep -rn checkm2 Makefile cluster src tests` → ไม่พบ)

**เกี่ยวกับ `docs/prompts/phase0.md`:** เป็นเอกสาร "โจทย์" ที่ใช้สั่งงานสร้าง Phase 0 (บอกข้อกำหนด, ข้อจำกัด,
เกณฑ์ผ่าน) ไม่ใช่โค้ด ไม่มีโปรแกรมใดอ่านมัน มีประโยชน์สำหรับเข้าใจ "ทำไม" ของหลายการตัดสินใจ

---

## อ่านต่อ (เอกสารทางการ)

- Kubernetes concepts: <https://kubernetes.io/docs/concepts/>
- Kubernetes glossary: <https://kubernetes.io/docs/reference/glossary/>
- Docker overview: <https://docs.docker.com/get-started/docker-overview/>
- k3d: <https://k3d.io/> · k3s: <https://docs.k3s.io/>
- Prometheus overview: <https://prometheus.io/docs/introduction/overview/>
- Grafana: <https://grafana.com/docs/grafana/latest/>
- Mermaid (ภาษาวาดแผนภาพที่ใช้ในเอกสารนี้): <https://mermaid.js.org/>

---

**สรุปส่วนที่ 0:** อธิบายว่าระบบเป็นฐานรากสำหรับวัดทรัพยากรของงานแบตช์บน Kubernetes,
เปรียบเทียบกับครัวทดลอง, วาดแผนภาพส่วนประกอบ, อภิธานศัพท์ ~90 คำ และแผนที่ไฟล์
**ส่วนต่อไป:** [ส่วนที่ 1 — Makefile ทีละ target](01-makefile.md)
