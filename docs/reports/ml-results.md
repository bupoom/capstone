# ผลการเทรนและประเมินโมเดลทำนาย memory

ข้อมูล: run `20261117t212859z-034a` (NA 2560Mi, generated bins 60 แถว สำเร็จทั้งหมด) · **ผลนี้เป็น proof of concept** บน bin สังเคราะห์จาก bin จริง 4 ไฟล์ ไม่ใช่หลักฐานว่าโมเดล generalize

## 1. สรุป

- **โมเดลที่แนะนำ: linear regression จาก `pre_total_length`** — ผิดพลาดน้อยสุดในการประเมินแบบ leave-source-out (A) และเป็นโมเดลที่ง่ายที่สุด
- `peak (MiB) = 1399.93 + 0.00033852 × total_length (bp) + margin`, margin ของโมเดล **64.2 MiB**
- **อัปเดต 2026-12-06: margin 64.2 MiB ลองรันจริงแล้ว OOM ในครั้งแรก 2 จาก 2 งาน** (run `20261204t211617z-d25a`,
  [predictive-margin-smoke.md](predictive-margin-smoke.md)) จึงใช้ **200Mi** แทน (ค่าเริ่มต้นของ `predictive.margin` ใน
  `config/strategies.yaml`) ค่า 200Mi **เลือกหลังเห็นผลนั้น** จาก run เดียว 2 งาน **ไม่ใช่ค่าที่ validate แล้ว**
  ไฟล์โมเดลยังเก็บ `margin_mib` 64.2 ไว้ตามเดิม
- ใน 5-fold (B) linear **แย่ที่สุด** โดย MLP ดีที่สุด แต่ B มี leakage และ MLP ไม่นิ่งใน A

## 2. วิธีการ

- X = คอลัมน์ `pre_*` ทั้ง 6 (`file_size_bytes`, `n_contigs`, `total_length`, `gc_content`, `n50`, `longest_contig`); linear ใช้ `pre_total_length` อย่างเดียว; y = `target_anon_peak_bytes` (หน่วย MiB)
- **XGBoost**: 200 trees, depth 3, learning rate 0.05, `reg_lambda` 1, seed 42
- **MLP** (PyTorch, CPU): 6 → 16 → 16 → 1, ReLU, AdamW lr 0.01, weight decay 0.001, 1000 epochs full batch, seed 42; standardize X และ y ด้วยสถิติของ train เท่านั้น
- hyperparameter กำหนดก่อนประเมินและไม่ได้ปรับหลังเห็นผล test
- ความผิดพลาด `under = actual − predicted`; **max under** = ค่า under ที่มากที่สุด; **ครั้งที่ต่ำ** = จำนวนแถวที่ under > 0; **margin ขั้นต่ำ** = ค่าที่บวกเพิ่มแล้วไม่มีแถวใดในชุดนั้นถูกทำนายต่ำ (MiB เท่ากับ max under; % คือคูณเพิ่ม)
- margin คำนวณย้อนหลังจากชุด test เอง จึง **ไม่ใช่การรับประกัน** กับ input ใหม่

## 3. A. Leave-source-out (เฉพาะ subsample)

subsample ของ `medium_bin1` (17 แถว) และ `ce1` (11 แถว) เทรนฝั่งหนึ่ง ทดสอบอีกฝั่ง

**ตรวจ contig ซ้ำข้ามฝั่ง** (อ่านจากไฟล์ที่ sha256 ตรงกับ dataset): contig ที่ไม่ซ้ำ 698 (`medium_bin1`) และ 609 (`ce1`); เหมือนกันทุกตัวอักษร (ทั้งสอง strand) **0**; contig ที่เป็นส่วนย่อยของ contig อีกฝั่ง **0** ทั้งสองทิศ
(ตรวจเฉพาะการตรงกันแบบ exact ไม่ได้ตรวจความคล้ายแบบ alignment)

| ทิศ (train → test) | โมเดล | n test | MAE (MiB) | MAPE (%) | max under (MiB) | ครั้งที่ต่ำ | margin ขั้นต่ำ (MiB / %) |
|---|---|---|---|---|---|---|---|
| medium_bin1 → ce1 | linear | 11 | 27.50 | 1.49 | 39.51 | 11/11 | 39.51 / 2.20 |
| medium_bin1 → ce1 | XGBoost | 11 | 57.19 | 3.18 | 93.82 | 11/11 | 93.82 / 5.33 |
| medium_bin1 → ce1 | MLP | 11 | 66.93 | 3.66 | 112.03 | 11/11 | 112.03 / 6.78 |
| ce1 → medium_bin1 | linear | 17 | 28.92 | 1.56 | 1.08 | 1/17 | 1.08 / 0.07 |
| ce1 → medium_bin1 | XGBoost | 17 | 46.99 | 2.72 | 105.06 | 10/17 | 105.06 / 6.69 |
| ce1 → medium_bin1 | MLP | 17 | 105.95 | 5.97 | 93.42 | 1/17 | 93.42 / 6.69 |
| **รวมสองทิศ** | **linear** | 28 | **28.37** | **1.53** | **39.51** | 12/28 | **39.51 / 2.20** |
| รวมสองทิศ | XGBoost | 28 | 50.99 | 2.90 | 105.06 | 21/28 | 105.06 / 6.69 |
| รวมสองทิศ | MLP | 28 | 90.62 | 5.06 | 112.03 | 12/28 | 112.03 / 6.78 |

![actual vs predicted, leave-source-out](figures/ml-a-leave-source-out.png)

**ความไวต่อ seed ของ MLP** (seed 0–9; ตารางหลักใช้ seed 42):

| ทิศ | MAE ต่ำสุด / กลาง / สูงสุด (MiB) | max under ต่ำสุด / กลาง / สูงสุด (MiB) |
|---|---|---|
| medium_bin1 → ce1 | 26.8 / 69.6 / 123.0 | 55.2 / 106.5 / 178.3 |
| ce1 → medium_bin1 | 67.4 / 264.3 / 552.1 | 44.3 / 270.1 / 805.4 |

ข้อสังเกต
- ช่วงความยาวของสองฝั่งไม่เท่ากัน (`medium_bin1` 0.50–1.83 Mbp, `ce1` 0.65–1.53 Mbp) ทิศ ce1 → medium_bin1 จึงต้อง extrapolate; XGBoost ให้ค่าแบนนอกช่วง train
- linear มี bias ตามแหล่ง: เทรนจาก `medium_bin1` แล้วทำนาย `ce1` ต่ำกว่าจริงทุกแถว
- A ครอบคลุมเพียง 2 แหล่ง และความยาวไม่เกิน 1.83 Mbp **ไม่ได้ทดสอบ merge หรือช่วง 1.83–3.4 Mbp**

## 4. B. 5-fold บน 60 แถว — **optimistic เพราะ leakage**

KFold 5, shuffle, seed 42; ตัวเลขจาก out-of-fold prediction
ทุก fold มี contig ของชุด test **100%** อยู่ในชุด train ด้วย (merge และ subsample ใช้ contig ร่วมกัน; `input_group` เป็น sha256 จึงกันไม่ได้) **ห้ามใช้ตารางนี้อ้างความแม่นยำกับ input ใหม่**

| โมเดล | n | MAE (MiB) | MAPE (%) | max under (MiB) | ครั้งที่ต่ำ | margin ขั้นต่ำ (MiB / %) |
|---|---|---|---|---|---|---|
| linear | 60 | 40.59 | 2.10 | 64.19 | 35/60 | 64.19 / 3.37 |
| XGBoost | 60 | 22.49 | 1.18 | 67.93 | 51/60 | 67.93 / 4.22 |
| MLP | 60 | 11.68 | 0.66 | 22.88 | 30/60 | 22.88 / 1.20 |

![actual vs predicted, 5-fold](figures/ml-b-5fold.png)

## 5. โมเดลที่แนะนำ

**Linear จาก total length** (`ml/models/linear_total_length.json`, เทรนใหม่บนทั้ง 60 แถว)

เหตุผล
1. ใน A ซึ่งเป็นการประเมินที่ไม่มี contig ร่วมกัน มี MAE และ max under ต่ำสุด (28.4 / 39.5 MiB)
2. ใช้ feature เดียว ตรวจสอบได้ และไม่ขึ้นกับ seed
3. XGBoost extrapolate ไม่ได้; MLP แกว่งมากตาม seed เมื่อข้อมูล train น้อย

**margin 64.2 MiB** = max under ที่มากที่สุดของ linear ใน A, B และ fit บนทั้ง 60 แถว (39.51, 64.19, 62.12) ปัดขึ้น
ใช้ 64.2 แทน 39.5 เพราะ A ไม่ครอบคลุม merge และช่วงความยาวบน

**ผลเมื่อลองจริง (หลังเขียนรายงานนี้):** margin 64.2 MiB ทำให้ attempt แรกถูก OOM-kill 2 จาก 2 งานบน bin จริงที่อยู่ในช่วงของโมเดล
สาเหตุที่น่าจะเป็น: margin นี้คิดจากความคลาดเคลื่อนของ anon peak เท่านั้น แต่ limit ต้องครอบคลุม memory ส่วนที่ไม่ใช่ anon ด้วย
(อนุมานจากตัวเลข ยังไม่ได้แยกด้วยการทดลอง) ตั้งแต่นั้นใช้ **200Mi** ซึ่งเลือกหลังเห็นผลนี้ ไม่ได้ค้นหาค่าต่ำสุดที่ไม่ OOM
และยังไม่มีชุดทดสอบอิสระ ([predictive-margin-smoke.md](predictive-margin-smoke.md), [predictive-vs-na.md](predictive-vs-na.md))

ข้อควรระวัง
- การเลือกโมเดลและ margin อาศัยผลประเมินเหล่านี้เอง ตัวเลขจึงเอนไปทางดี ยังไม่มีชุด test อิสระ
- ความสัมพันธ์ **ไม่เป็นเส้นตรงพอดี** ตลอดช่วง (กราฟ B): linear ทำนายสูงไปที่ปลายทั้งสองและต่ำไปช่วงกลาง; ใน fit บน 60 แถว ทำนายสูงไปมากสุด 124.8 MiB
- ที่ bin ใหญ่สุด ค่าทำนาย + margin = 2615.1 MiB **เกิน limit ของ NA (2560 MiB)** ทั้งที่ใช้จริงสูงสุด 2483.7 MiB; มี 4 จาก 60 แถวที่เกิน 2560 MiB (ค่าเฉลี่ยของคำขอทั้ง 60 แถว 2124.7 MiB)
- ใช้ได้เฉพาะ `total_length` 500,632–3,400,184 bp
- target เป็น anon peak ที่สุ่มทุก 0.5 วินาที (ขอบล่าง) จาก run เดียว บนเครื่องเดียว; margin นี้ยังไม่รวมความคลาดเคลื่อนส่วนนั้นหรือ headroom ของ page cache/kernel memory ลองรันจริงด้วย margin 64.2 แล้ว OOM 2/2 (ดูด้านบน)

## 6. ทำซ้ำ

```bash
python3 -m venv .venv-ml                                  # Python 3.15.2
.venv-ml/bin/pip install -r ml/requirements.lock
.venv-ml/bin/python ml/evaluate.py                        # ml/results/ และกราฟ
.venv-ml/bin/python ml/save_model.py                      # ml/models/
```

ต้องมี `runs/20261117t212859z-034a/` และ `workloads/checkm2/generated_bins/default/` ในเครื่อง (ไม่อยู่ใน git)
ใช้ `xgboost-cpu` (ไลบรารี XGBoost รุ่น CPU) รัน `evaluate.py` ซ้ำบนเครื่องนี้ได้ CSV เหมือนเดิมทุกไฟล์
