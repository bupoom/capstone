# สำรองผลการทดลอง

สำเนาจาก `runs/<run-id>/` (ซึ่งไม่อยู่ใน git) โค้ดยังอ่าน/เขียนที่ `runs/` เหมือนเดิม ไม่มีโค้ดใดอ่านโฟลเดอร์นี้

| Run id | เนื้อหา | แถว |
|---|---|---|
| `20261117t144835z-b015` | NA, copy bins 100 ไฟล์ (collection run 1) | 100 |
| `20261117t212859z-034a` | NA 2560Mi, generated bins 60 ไฟล์ (run 2, ใช้เทรนโมเดล) | 60 |
| `20261118t032242z-c3dc` | VPA-analog, copy bins 100 ไฟล์ (run 3) | 100 |
| `20261205t050833z-e777` | Predictive `margin=200Mi`, generated bins 60 ไฟล์ | 60 |

แต่ละโฟลเดอร์มี `dataset.parquet`, `dataset.csv`, `dataset.columns.csv` (คำอธิบายคอลัมน์) และ `run.json`
ไม่ได้สำรอง `attempts.jsonl`, `decisions.jsonl`, `logs/`, `metrics/` จึงรัน `make dataset` ซ้ำจากสำเนานี้ไม่ได้

- สำเนา `run.json` ถูกแก้จากต้นฉบับ 2 อย่าง: path ของ repo บนเครื่องเป็น `<repo>` และ hostname เป็น `<redacted>`
  (รหัสผ่าน Grafana ถูก redact ตั้งแต่ตอนรัน) ไฟล์ dataset เหมือนต้นฉบับ
- ตรวจสำเนา: `cd data/results && sha256sum -c SHA256SUMS`
- ผลและข้อจำกัด: `docs/methodology/phase1-collection-results.md`, `docs/reports/ml-results.md`,
  `docs/reports/predictive-vs-na.md` (เปรียบเทียบแบบ in-sample)

ใช้ `make ml` บนเครื่องที่ไม่มี `runs/`: คัดลอก dataset กลับไปที่ path เดิม (ต้องมี generated bins ด้วย)

```bash
mkdir -p runs/20261117t212859z-034a
cp -n data/results/20261117t212859z-034a/dataset.parquet runs/20261117t212859z-034a/
```
