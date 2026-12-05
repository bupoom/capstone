# 06 — เทรนโมเดลและดูการทำนาย

อ่านไฟล์นี้เมื่อ... จะเข้าใจ เทรนซ้ำ หรือประเมินโมเดลทำนาย memory

[← 05](05-results.md) · ถัดไป: [07 แก้ปัญหา →](07-troubleshooting-and-glossary.md)

## ศัพท์

- **train/test** = ข้อมูลที่ใช้สอนโมเดล / ข้อมูลที่กันไว้วัดผล
- **data leakage** = ข้อมูลของ test รั่วเข้า train ทำให้ผลดูดีเกินจริง
- **linear regression** = เส้นตรง `y = a + b·x`; **XGBoost** = ต้นไม้ตัดสินใจหลายต้น; **MLP** = neural network ขนาดเล็ก
- **margin** = memory ที่บวกเพิ่มจากค่าทำนายกัน OOM; **in-sample** = ทดสอบบนข้อมูลที่ใช้เทรน
- **extrapolate** = ทำนายนอกช่วงข้อมูลที่เคยเห็น

## เส้นทางจาก run ถึงการใช้โมเดล

| ขั้น | สถานะ |
|---|---|
| run → `make dataset RUN=<id>` | มี |
| รวมหลาย run: `make dataset RUNS="..." OUT=name` | มี แต่ **`ml/` ยังไม่อ่านไฟล์รวม** |
| เทรน/ประเมิน: `make ml` | มี แต่ผูกกับ run `20261117t212859z-034a` ตายตัว |
| โมเดล → strategy `predictive` ตอนรันจริง | มี (เฉพาะโมเดล linear หนึ่ง feature เป็นไฟล์ JSON) |
| เทรนระหว่าง run / online learning | **ยังไม่ implement** |
| ใช้ XGBoost/MLP ตอนรันจริง | **ยังไม่ implement** |
| ทำนาย CPU หรือเวลา | **ยังไม่ implement** (ทำนาย memory อย่างเดียว) |

## เทรน

### input ที่ต้องมี
- `runs/20261117t212859z-034a/dataset.parquet` — ต้องมี 60 แถวและ `succeeded` ทั้งหมด
- `workloads/checkm2/generated_bins/default/` — ไฟล์ต้องมี sha256 ตรงกับ dataset (ใช้ตรวจ contig ซ้ำ)

ถ้าเครื่องไม่มี `runs/` ให้คัดลอกสำเนากลับ (`-n` = ไม่ทับของเดิม) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
mkdir -p runs/20261117t212859z-034a
cp -n data/results/20261117t212859z-034a/dataset.parquet runs/20261117t212859z-034a/
```

### คำสั่ง
**เขียนทับไฟล์ใน git** — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make ml
git diff --stat
```

1. สร้าง `.venv-ml` จาก `ml/requirements.lock` (ครั้งแรกดาวน์โหลด รวม torch รุ่น CPU; lock สร้างบน Python 3.15.2 ยังไม่ได้ทดสอบเวอร์ชันอื่น)
2. `ml/evaluate.py` → `ml/results/` และกราฟ
3. `ml/save_model.py` → `ml/models/linear_total_length.json`

ควรเห็น: ตาราง metric, JSON ของโมเดล และ `git diff` ว่างหรือเปลี่ยนเฉพาะที่คาด ([ml-results.md ข้อ 6](../reports/ml-results.md)
บันทึกว่ารันซ้ำบนเครื่องเดิมได้ CSV เหมือนเดิม) · ถ้าไม่ผ่าน: `FileNotFoundError` = ขาด input; `expected 60 succeeded rows`
หรือ `input file changed` = ข้อมูลไม่ตรง

## โมเดลที่มีจริง (`ml/common.py`)

| โมเดล | feature | ค่าตั้ง | บันทึกเป็นไฟล์ |
|---|---|---|---|
| linear | `pre_total_length` | — | **ใช่** |
| xgboost | `pre_*` ทั้ง 6 | 200 trees, depth 3, lr 0.05, seed 42 | ไม่ |
| mlp (PyTorch) | `pre_*` ทั้ง 6 | 6→16→16→1, 1000 epochs, seed 42 | ไม่ |

โมเดลที่บันทึก: `memory (MiB) ≈ 1399.93 + 0.00033852 × total_length (bp)`, `margin_mib` 64.2,
ช่วงที่ใช้ได้ 500,632–3,400,184 bp, เทรนจาก 60 แถว

## การแบ่ง train/test

**ทำไมต้องแบ่งตาม `input_group`:** ถ้าไฟล์เดียวกันอยู่ทั้ง train และ test โมเดลแค่จำคำตอบได้ ตัวอย่างชัดคือ copy bin
100 ไฟล์ที่มีเนื้อหาจริงแค่ 4 แบบ `input_group` (เริ่มต้น = sha256 ของไฟล์) บอกว่าแถวไหนต้องอยู่ฝั่งเดียวกัน

**แต่โค้ดจริง `ml/evaluate.py` ไม่ได้แบ่งด้วย `input_group`** และสำหรับ generated bins 60 ไฟล์ sha256 ไม่ซ้ำกันเลย
การแบ่งตามกลุ่มจึงไม่ช่วย เพราะ subsample และ merge ใช้ contig ร่วมกัน สิ่งที่โค้ดทำคือ

| การประเมิน | วิธีแบ่ง | เชื่อได้แค่ไหน |
|---|---|---|
| **A** leave-source-out | เฉพาะ subsample: เทรนจาก `medium_bin1` (17) ทดสอบ `ce1` (11) และกลับกัน; โค้ดตรวจว่าไม่มี contig ซ้ำแบบ exact | ดีกว่า แต่แค่ 28 แถว 2 แหล่ง ไม่เกิน 1.83 Mbp |
| **B** 5-fold สุ่ม | `KFold(5, shuffle=True, seed 42)` บน 60 แถว | **optimistic**: contig ของ test อยู่ใน train 100% ทุก fold |

ถ้าจะนำข้อมูล copy bins (run 1, 3) มาเทรน ต้องเพิ่มการแบ่งตาม `input_group` ในโค้ดก่อน (**ยังไม่ implement**)

## เทรนใหม่เมื่อมีข้อมูลเพิ่ม

**ยังไม่มีคำสั่งหรือ parameter** ต้องแก้โค้ดใน `ml/common.py`:
`RUN_ID`/`DATASET` (run ที่ใช้), `load()` (บังคับ 60 แถวสำเร็จทั้งหมด), `SOURCES` (บังคับ 17 และ 11 แถว), `BINS`
(โฟลเดอร์ input) และ `save_model.py` อ่าน `ml/results/metrics.csv` จาก `evaluate.py` เพื่อคำนวณ margin

ใช้ไฟล์โมเดลอื่นตอนรันได้โดยไม่แก้โค้ด (ต้องเป็น format เดียวกับไฟล์ JSON เดิม) — `[อ้างจากโค้ด ยังไม่ได้รัน]`

```bash
make run WORKLOAD=checkm2 STRATEGY=predictive PARAMS="predictive.model=ml/models/<file>.json predictive.margin=200Mi"
```

## ผลการประเมิน

| ไฟล์ | เนื้อหา |
|---|---|
| `ml/results/metrics.csv` | metric ต่อ `evaluation` (A/B), `split`, `model` |
| `ml/results/predictions.csv` | ค่าจริงเทียบทำนายต่อ input: `task_id`, `total_length`, `actual_mib`, `predicted_mib` |
| `ml/results/mlp_seeds.csv` | MLP ใน A เมื่อเปลี่ยน seed 0–9 |
| `ml/results/info.json` | feature, hyperparameter, การตรวจ contig ซ้ำ, ช่วงข้อมูล |
| `docs/reports/figures/ml-a-leave-source-out.png`, `ml-b-5fold.png` | กราฟ จุดใต้เส้นประ = ทำนายต่ำ |

| Metric | อ่านอย่างไร (น้อย = ดี) |
|---|---|
| `n` | จำนวนแถวทดสอบ |
| `mae_mib` | ผิดเฉลี่ย (MiB) |
| `mape_pct` | ผิดเฉลี่ยเป็น % ของค่าจริง |
| `max_under_mib` | ทำนาย**ต่ำ**กว่าจริงมากสุด (ทิศที่ทำให้ OOM) |
| `n_under` | จำนวนแถวที่ทำนายต่ำ |
| `margin_mib` / `margin_pct` | ค่าบวก/คูณเพิ่มขั้นต่ำที่จะไม่มีแถวต่ำในชุดนั้น (คิดย้อนหลัง ไม่ใช่การรับประกัน) |

ผลหลัก (`pooled`): A — linear MAE 28.4 / max under 39.5, XGBoost 51.0 / 105.1, MLP 90.6 / 112.0 ·
B — linear 40.6 / 64.2, XGBoost 22.5 / 67.9, MLP 11.7 / 22.9 · อภิปรายเต็ม: [ml-results.md](../reports/ml-results.md)

## ดู prediction ต่อ input เทียบค่าจริง

ยังไม่มี make target สำหรับดู ใช้ pandas ด้วย `.venv/bin/python`

**ผลประเมิน (ทุกโมเดล)** — `[รันตรวจแล้ว]`

```python
import pandas as pd

p = pd.read_csv("ml/results/predictions.csv")
p["under_mib"] = p.actual_mib - p.predicted_mib          # บวก = ทำนายต่ำ
a = p.query("evaluation == 'A' and model == 'linear'")
print(a.sort_values("under_mib", ascending=False).head(10).to_string(index=False))
```

**ค่าที่ใช้ตอนรันจริง (run แบบ predictive)** — `[รันตรวจแล้ว]`

```python
import pandas as pd

run = "runs/20261205t050833z-e777"        # ไฟล์ decisions.jsonl ไม่มีใน data/results/
df = pd.read_parquet(f"{run}/dataset.parquet")
d = pd.read_json(f"{run}/decisions.jsonl", lines=True).query("action == 'launched'")
m = df.merge(d[["task", "attempt", "predicted_memory_bytes"]].rename(columns={"task": "task_id"}),
             on=["task_id", "attempt"])
MiB = 2**20
m["pred_mib"] = m.predicted_memory_bytes / MiB           # ไม่รวม margin
m["limit_mib"] = m.applied_memory_bytes / MiB            # หลังบวก margin และจำกัดเพดาน
m["actual_mib"] = m.target_anon_peak_bytes / MiB
m["under_mib"] = m.actual_mib - m.pred_mib
print(m[["task_id", "status", "pre_total_length", "pred_mib", "limit_mib", "actual_mib", "under_mib"]]
      .head(10).to_string(index=False))
```

ยังไม่มี: ไฟล์ prediction ต่อ input ของโมเดลที่บันทึก (final fit) และคอลัมน์ค่าทำนายใน dataset

## Predictive ทำงานอย่างไรตอนรัน

`limit = min(ปัดขึ้นเป็น MiB(ทำนาย + margin), 2560Mi)` · ถ้า feature หายหรืออยู่นอกช่วง ใช้ 2560Mi ·
ถ้า OOM เพิ่มเป็น max(เดิม×1.2, เดิม+100Mi) ซึ่งเกินเพดานได้

## ข้อจำกัดของผล

- ข้อมูลจริงมีแค่ 4 bin และซ้อนกัน (SemiBin2 ทั้งสองอยู่ใน `metabat2_rice_medium_bin1`) ทุก generated bin มาจากชุดนี้ ไม่สมจริงทางชีววิทยา
- ช่วงที่เชื่อถือได้: **0.5–3.4 Mbp** (500,632–3,400,184 bp) ห้าม extrapolate; bin SemiBin2 จริงสองไฟล์ (~0.43, 0.46 Mbp) อยู่นอกช่วง
- เทรนจาก run เดียว เครื่องเดียว CheckM2 `--lowmem` 1 CPU เท่านั้น เปลี่ยนเงื่อนไขแล้วใช้ต่อไม่ได้โดยไม่ตรวจ
- เลือกโมเดลและ margin จากผลประเมินเดียวกัน ยังไม่มีชุด test อิสระ → เป็น **proof of concept**
- margin 64.2 MiB ทำให้ OOM จริง; 200Mi ยังไม่ validate
- การเทียบกับ NA เป็น in-sample: limit เฉลี่ยลด 2560 → 2241 MiB, ไม่มี OOM, แต่เวลารวม**นานขึ้น 1.7%** ([รายงาน](../reports/predictive-vs-na.md))
