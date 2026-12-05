# คู่มือโปรเจกต์: Predictive Autoscaling สำหรับ batch workload บน Kubernetes

อ่านไฟล์นี้เมื่อ... เพิ่งรู้จักโปรเจกต์ และอยากรู้ว่าคืออะไร ถึงไหนแล้ว และควรอ่านอะไรต่อ

## แก้ปัญหาอะไร
งาน **batch** (เริ่ม ทำ แล้วจบ) บน **Kubernetes** (ระบบจัดการ container; หน่วยที่รันเรียก **Pod**) ต้องกำหนด memory ล่วงหน้า
ให้น้อยไป งานถูกฆ่า (**OOM**) ให้มากไป เครื่องว่างเปล่า ๆ และรันพร้อมกันได้น้อย โปรเจกต์นี้สร้างระบบรันงาน วัดการใช้จริง
และเทียบวิธีกำหนดขนาด (**strategy**) รวมถึงการทำนายจากขนาด input งานอ้างอิงคือ CheckM2 (ประเมินคุณภาพ genome)

## ระบบทำงานอย่างไร
**engine/DAG ของเราเอง** (DAG = ลำดับงานว่าใครรอใคร) สร้าง Pod ผ่าน Kubernetes API โดยตรง **ไม่ใช้ Argo Workflows**
ทำงานเป็นรอบ: strategy เสนอขนาด → engine รับเท่าที่ใส่ node ได้ → รอทุก Pod จบ → บันทึกผล → รอบถัดไป
ทั้งหมดรันบน cluster จำลองในเครื่องเดียว (k3d) มี Prometheus/Grafana คอยเก็บและแสดง metrics

```mermaid
flowchart TD
    W["workloads/name: workflow.yaml + input files"] --> F["features.py: pre-run features"]
    W --> B["make build: image into agent node"]
    F --> E["engine (make run)"]
    B --> E
    C["config/strategies.yaml + PARAMS"] --> E
    E -->|ready tasks| S["strategy: na / vpa / predictive"]
    M["ml/models/linear_total_length.json"] --> S
    S -->|decisions| A["admission: fit in free Allocatable"]
    A --> P["Pods on agent node + measure.sh"]
    P -->|OOM: retry| E
    P --> R["runs/run-id: json, logs"]
    P -.metrics.-> Q["Prometheus / Grafana"]
    Q -.export.-> R
    R --> D["make dataset: parquet/csv + checks"]
    D --> T["make ml (fixed to one run)"]
    T --> M
```

## สถานะ (2026-12-06)

| ส่วน | สถานะ |
|---|---|
| cluster + monitoring, smoke test | เสร็จ (บาง acceptance ยังไม่ได้ตรวจซ้ำ) |
| engine/DAG, การวัด, `make dataset` | เสร็จ; check 3 ข้อใน spec **ยังไม่ implement** |
| workload `dummy`, `checkm2` | เสร็จ |
| strategy NA, VPA-analog | เสร็จ, เก็บข้อมูลแล้ว |
| strategy Predictive (linear จากความยาวรวม) | เสร็จ v1; เทียบกับ NA แบบ in-sample 1 ครั้ง; margin ยังไม่ validate |
| strategy HPA-analog | **ยังไม่ implement** (มีแต่นิยาม) |
| โมเดล XGBoost / MLP ตอนรันจริง | **ยังไม่ implement** (ใช้ประเมินเท่านั้น) |
| เทรนใหม่กับข้อมูลอื่นโดยไม่แก้โค้ด, แบ่งตาม `input_group` | **ยังไม่ implement** |
| เปรียบเทียบ 4 strategy | **ยังไม่ได้ทำ** |
| forced-OOM acceptance run | **ยังไม่ได้ทำ** |

## ลำดับการอ่าน

| ผู้อ่าน | อ่าน |
|---|---|
| เจ้าของโปรเจกต์ (เริ่มจากศูนย์) | หน้านี้ → 02 → 03 → 04 → 05 → 06; เปิด 07 เมื่อติด |
| เพื่อนในทีม / ผู้รับงานต่อ | หน้านี้ → 01 → 02 → 03 (รวมการเพิ่ม workload) → 04 → 07 |
| อาจารย์ที่ปรึกษา | หน้านี้ → 06 (ผลและข้อจำกัด) → 07 (จุดที่ต่างจาก proposal) → [predictive-vs-na](../reports/predictive-vs-na.md) |

## สารบัญ

1. [แผนที่รีโป](01-repo-map.md)
2. [ติดตั้ง](02-install.md)
3. [Workloads](03-workloads.md)
4. [รันและเฝ้าดู](04-run-and-monitor.md)
5. [ผลลัพธ์](05-results.md)
6. [เทรนและทำนาย](06-train-and-predict.md)
7. [แก้ปัญหา ข้อจำกัด อภิธานศัพท์](07-troubleshooting-and-glossary.md)

ป้ายคำสั่ง: `[รันตรวจแล้ว]` = รันจริงตอนเขียนคู่มือ · `[อ้างจากโค้ด ยังไม่ได้รัน]` = อ่านจากโค้ด
คำสั่งที่เอ่ยสั้น ๆ ในข้อความ (เช่น `make up`) ใช้ป้ายตาม [ตารางคำสั่งใน 04](04-run-and-monitor.md)
ถ้าคู่มือขัดกับโค้ด ให้ยึดโค้ด
