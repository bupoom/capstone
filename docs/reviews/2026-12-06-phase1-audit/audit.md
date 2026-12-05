> สำเนาของรายงานตรวจสอบอิสระ (เดิมที่ `/tmp/audit.md`) ตามสภาพ repo ที่ commit `745c8b4`
> path ของเครื่องถูกแทนด้วย `<repo>` / `<old-repo-path>`; ไฟล์ใต้ `/tmp/audit-work/` ไม่อยู่ใน repo
> การแก้ไขตามรายงานนี้อยู่ใน commit ที่เพิ่มไฟล์นี้ (ข้อ C1 drift / 5661, C5 M16 / M25, C7 margin)

# รายงานตรวจสอบอิสระ: repo capstone, branch `phase1`

- วันที่ตรวจ: 2026-12-06
- ฐานที่ตรวจ: commit `745c8b4` (โค้ด ข้อมูล และรายงานทั้งหมด)
- ระหว่างตรวจมี commit ใหม่ `a164061` เข้ามาใน `phase1` (01:34 +0700) แก้เฉพาะ `docs/guide/*` และ README 1 บรรทัด (`git show --stat a164061`) ไม่แตะโค้ดหรือข้อมูล **เนื้อหาใน `docs/guide/` ยังไม่ได้ตรวจ**
- ข้อบังคับที่ทำตาม:
  - ไม่แก้ไฟล์ใน repo (`git status --short` ยังว่างหลังตรวจ) ไม่ commit/push ไม่แตะ cluster ไม่ใช้ sudo
  - ทดลองทั้งหมดทำใน clone ที่ `/tmp/audit-work/clone`
- สคริปต์ของผู้ตรวจอยู่ที่ `/tmp/audit-work/scripts/` และผลอยู่ที่ `/tmp/audit-work/*.out`
  - `recompute.py`: คำนวณตัวเลขในรายงานใหม่จาก raw (stdlib เท่านั้น ไม่ import โค้ด repo)
  - `ml_recompute.py`: เขียน ML ใหม่เอง (numpy, xgboost, torch, sklearn KFold)
  - `strategy_check.py`: คำนวณการตัดสินใจของทุกกลยุทธ์ด้วยมือ
  - `mutate.py`: mutation testing
- หมายเหตุ: ไฟล์ `/tmp/audit-work/r1.py` และ `/tmp/audit-work/recompute.py` (ระดับบนสุด เวลา 01:27) **ไม่ได้เขียนโดยผู้ตรวจ** น่าจะมาจาก session อื่นที่ใช้โฟลเดอร์เดียวกัน รายงานนี้ไม่ได้ใช้ไฟล์ทั้งสอง

---

## 1. ตารางเกณฑ์

| เกณฑ์ | ผล | สรุปหลักฐาน |
|---|---|---|
| C1 ตัวเลขตรงข้อมูลดิบ | **FAIL** (เล็ก) | ตรวจตัวเลขหลักราว 80 ตัวจาก raw ตรงภายในการปัดเศษเกือบทั้งหมด ไม่ตรง 2 จุด: (1) ประโยค "wall/CPU fell 1–2 %" ผิด (2) "5662 MiB" ที่ถูกคือ 5661 ส่วน "5659 MiB free" ไม่มีใน raw |
| C2 การวัดและ dataset | **PASS** | นิยาม target ตรงกับโค้ด status ที่ derive ใหม่ไม่ต่างเลย (0/330) target และ censor ตรง (0/330) feature จาก FASTA ตรง 60/60 dataset สร้างใหม่ได้ byte-identical และค่าหายทำให้ fail ไม่เงียบ |
| C3 กลยุทธ์ | **PASS** | คำนวณมือตรงทุกรายการ: NA 3480, VPA 2550, Predictive 889 (รวมนอกช่วง 10, cap 318, OOM bump 2) และ docs ตรงกับโค้ด |
| C4 ML | **FAIL** (เปิดเผยแล้ว) | leakage, scaler, `pre_*`, seed ผ่าน และรันซ้ำได้ byte-identical **แต่เลือกโมเดลและ margin จากผล test เอง** และไม่มี holdout อิสระ |
| C5 คุณภาพ test | **FAIL** (บางส่วน) | mutant 35 ตัว ฆ่าได้ 29 รอด 6 ตัวที่รอดรวมกฎ admission "หยุดที่ตัวแรกที่ไม่พอดี" ซึ่งข้อสรุปเรื่อง throughput อาศัยอยู่ |
| C6 ทำแค่ให้ผ่าน | **PASS** | ไม่พบ hard-code ผลลัพธ์ ไม่มี skip/xfail ไม่พบ tolerance ที่ผ่อน หรือ except ที่กลืน error แบบเงียบ มีชื่อ test ที่อ้างเกินสิ่งที่ทดสอบ 1 ตัว และจุดเงียบ 1 จุด |
| C7 คำกล่าวอ้าง | **FAIL** | `ml-results.md` ยังแนะนำ margin 64.2 MiB และเขียนว่า "ยังไม่ได้ทดลองรันจริง" ทั้งที่ทดลองแล้ว OOM 2/2 นอกจากนี้มีประโยค drift ผิด และข้อความ "Predictive untested" ที่ล้าสมัย |
| C8 ความยุติธรรมของการเทียบ | NA vs VPA **PASS** / Predictive vs NA **FAIL** (เปิดเผยแล้ว) | Predictive vs NA เป็น in-sample, margin เลือกหลังเห็นผล, n=1, kernel/commit/วันที่ต่างกัน และ CPU ต่องานสูงขึ้น 5% โดยไม่ทราบสาเหตุ ซึ่งมากกว่าผลที่วัด (~1 รอบใน 30) |
| C9 ทำซ้ำได้ | **PASS ถึงขั้น ML** | clone ใหม่ → `make venv` / `make test` (197 passed) / `make lint` / สร้าง synthetic ใหม่ (sha 60/60) / `make dataset` จาก raw / `evaluate.py` + `save_model.py` ได้ byte-identical **แต่**ต้องมี bin จริง 4 ไฟล์ (หาไม่ได้จาก repo) และ raw runs มีอยู่แค่ในเครื่องนี้ |
| C10 ตรงข้อเสนอ | **ตรวจไม่ได้** | ไม่มีไฟล์ข้อเสนอใน repo (`progress-report-1.md:42` ยอมรับเอง) และค้นทั้งเครื่องไม่พบ **ขอไฟล์ข้อเสนอจากคุณ** |

---

## 2. หลักฐานรายเกณฑ์

### C1 ตัวเลขตรงข้อมูลดิบ

- คำสั่ง: `python3 -I /tmp/audit-work/scripts/recompute.py <repo>` (ผลที่ `/tmp/audit-work/recompute.out`) และ `ml_recompute.py` (ผลที่ `ml_recompute.out`)
- อ่านเฉพาะ `runs/<id>/{attempts,decisions,tasks}.jsonl`, `run.json`, FASTA และ `manifest.csv`

**`phase1-collection-results.md`: ตรงทั้งหมด ยกเว้นบรรทัด 30**

| ข้อความในรายงาน | คำนวณใหม่ |
|---|---|
| 100/100/50, 60/60/30, 100/100/50 | ตรง |
| 3.306 h / 2 h 12 min / 3.323 h | 11902.0 s = 3.306 h / 7940.1 s / 11962.0 s = 3.323 h |
| ช่วงต่อ bin 1412.6–1418.4 / 1437.9–1442.1 / 1992.2–1996.2 / 2071.9–2081.7 | ตรงทุกตัว |
| std 0.98–1.75 MiB | ตรง (ddof=1: 0.98, 1.09, 1.48, 1.75) |
| CPU std 1.66–5.70 s | ตรง (ddof=1) |
| 1444.6 / 2093.2 / 2483.7, margin 76.3 MiB ที่ 3,400,184 bp, 7 bin < 150 | ตรง |
| Pearson 0.9879, Spearman 0.9996 | ตรง (Spearman เขียนเองแบบ rank) |
| wall 181.3–325.1 s, CPU 179.8–323.0 s | ตรง |
| VPA: 2560 MiB ในรอบ 1–3 (6 งาน) แล้ว 2422 MiB, parallelism 2 ทุกรอบ | ตรง (47 รอบ × 2422 + 3 รอบ × 2560 ทุกรอบมี 2 Pod) |
| over-provision 828.7 MiB (52.6 %) / 699.1 MiB (44.9 %) | ตรง (% = ค่าเฉลี่ยของ (limit−peak)/peak ต่อแถว) |
| 260 attempts สำเร็จทั้งหมด, commit `7f29ad5` clean | ตรง |
| run 3 ตรงกับ run 1 ภายใน ~2 MiB | ค่าเฉลี่ยต่อ bin ต่างกัน ≤ 0.18 MiB ตรง แต่ **รายไฟล์ต่างกันได้ถึง 7.23 MiB** ถ้อยคำกำกวม |
| **บรรทัด 30: "Wall time per CPU time fell by 1–2 % … same direction for every bin"** | **ไม่ตรง** อัตราส่วน wall/CPU เปลี่ยน +0.10 / +0.01 / −0.18 / −0.14 % (5 ตัวแรกเทียบ 5 ตัวท้าย) และทิศไม่ตรงกัน ที่ลดลง 1.3–2.3 % ในทิศเดียวกันคือ wall time และ CPU time แต่ละตัวเอง |

**`ml-results.md`: ตรงทุกตัว**

| ข้อความในรายงาน | คำนวณใหม่ |
|---|---|
| ตาราง A ครบ 9 แถว (MAE, MAPE, max under, ครั้งที่ต่ำ, margin %) | ตรงทุกค่าที่ 2 ตำแหน่ง |
| ตาราง B ครบ 3 แถว | ตรงทุกค่าที่ 2 ตำแหน่ง |
| seed sweep 26.8/69.6/123.0, 55.2/106.5/178.3, 67.4/264.3/552.1, 44.3/270.1/805.4 | ตรง |
| contig 698 / 609 ไม่ซ้ำกัน 0 / 0 / 0 | ตรง (parser ของผู้ตรวจเอง) |
| leakage ใน B 100 % ทุก fold | ตรง |
| intercept 1399.93, slope 0.00033852 | ตรง |
| margin 64.2 = ceil(max(39.51, 64.19, 62.12)) | ตรง |
| ทำนายสูงเกินมากสุด 124.8 | 124.79 |
| 2615.1 MiB, 4/60 แถวเกิน 2560, ค่าเฉลี่ย 2124.7 | ตรง |

**`predictive-vs-na.md`: ตรงเกือบทั้งหมด**

| ข้อความในรายงาน | คำนวณใหม่ |
|---|---|
| sha 60/60, ลำดับเดียวกัน | ตรง |
| 7940 s vs 8076 s (+1.7 %) | 7940.1 / 8075.5 s (+1.71 %) |
| 30 vs 29 รอบ, ≥ 3 Pod ในรอบ 1–2 | ตรง |
| 2241 (1770–2560), −12.5 % | 2241.0, −12.46 % |
| 4637 / 5120 | 4636.5 / 5120 |
| 499.5 (27.0 %) / 180.4 (9.2 %) | ตรง |
| 76.3 / 78.3, 7 / 14 | ตรง |
| CPU 15478 / 16207 (+4.7 %), wall/CPU 1.008 / 1.007 | ตรง (+4.71 %) |
| ratio ต่องาน 1.05 (0.99–1.16), anon ≤ 3.3 | 1.050 (0.994–1.158), 3.27 |
| cap 12 (7 ตัว < 150, min 78.3 ที่ 3,400,184), ไม่ cap 48 (7 ตัว < 150, min 137.2), fallback 0 | ตรง |
| **บรรทัด 53: "next three decisions summed to 5662 MiB against 5659 MiB free"** | ผลรวมจริง 1871 + 1887 + 1903 = **5661 MiB** ส่วน free Allocatable **ไม่ถูกบันทึกใน raw** ค่า 5659 อนุมานจาก Allocatable 5691.46 − node-exporter 32 MiB ซึ่งสอดคล้องกับพฤติกรรม admission: free=5659.46 ทำนาย launch/defer ตรง 0 mismatch แต่ free=5691.46 ผิด 1 จุดที่รอบ 3 |

**`predictive-margin-smoke.md`: ตรงทั้งหมด**

- 1928.8 / 2022.1, 1993 / 2087 OOM → 2392 / 2505
- anon 1993.4 / 2084.0 / 1990.5 / 2075.3
- ส่วนต่างที่เหลือ ≈ 0 / 3 และ 138 / 148 MiB

### C2 การวัดและการสร้าง dataset

- **นิยาม target:** `measurement.py:352` ให้ target = anon สูงสุดจาก final line ของ wrapper เฉพาะ `status == succeeded` และ `anon_src == wrapper` ตรงกับ glossary และ `measurement.md`
- **ตรวจ dataset ที่เก็บไว้กับ raw:** ทุกแถวของ 6 runs (330 แถว) target, censor bound และ censored ตรงกับ `wrapper_final.anon_peak_bytes` / `applied_memory_bytes` / `status` (mismatch 0)
- **OOM จริงใน run `d25a`:** 2 แถว censored=True, target ว่าง, bound = limit
  - ไม่มี final line เพราะ container ถูกฆ่าทั้งกลุ่ม จับได้ด้วย `termination_reason=OOMKilled` (`measurement.py:296-300`)
- **re-derive status ด้วยกฎของผู้ตรวจเอง** (`recompute.py: my_status`): ตรงกับที่เก็บไว้ 330/330
- **feature:** คำนวณจาก FASTA เอง 6 ตัว × 60 ไฟล์ ตรงกับที่เก็บไว้ 0 mismatch และ sha256 ตรง 60/60
- **ค่าหาย:**
  - แถว succeeded ที่ไม่มี wrapper line → target ว่าง → `check_rows` fail (`dataset.py:213-214, 221-223`)
  - `pre_*` ว่าง → fail (`dataset.py:210-212`)
  - ไม่เงียบ
- **สร้าง dataset ใหม่จาก raw ใน clone:** `python -m scaler dataset --run <id>` × 6 ได้ exit 0
  - parquet และ csv byte-identical กับของเดิมทั้ง 6
  - `columns.csv` ต่าง 1 บรรทัดใน 3 runs เก่า เป็นคำอธิบาย `strategy` ที่ถูกแก้ภายหลัง
- **ข้อจำกัด (เปิดเผยแล้ว):**
  - target เป็นขอบล่าง (สุ่มทุก 0.5 s, `measure.sh:82-91`) ไม่นับ kernel/shmem
  - smoke run แสดงว่า limit ต้องเกิน anon peak ไปอีกบางส่วน (> 3 MiB และ ≤ 138 MiB) จึงจะไม่ OOM
  - `memory.peak` ≈ limit เสมอ (เช่น 2505 MiB = limit) จึงใช้หา "ความต้องการจริง" ไม่ได้
- **จุดเปราะ:** `dataset.py:54-67` `_manifest` อ่าน `manifest.csv` จาก `host_path` แบบ absolute ที่เก็บไว้ใน `tasks.jsonl`
  - path ที่เก็บคือ `<old-repo-path>/...` ใช้ได้เพราะมี symlink ไปยัง `Documents/Projects/capstone`
  - บนเครื่องอื่นจะคืน `{}` **อย่างเงียบ** คอลัมน์ `diag_manifest_*` หายไป และ `ml/common.py:42-44` จะ assert fail

### C3 กลยุทธ์ (`strategy_check.py`, ผลที่ `strategy_check.out`)

- **NA:** 3480 decisions (run 1 + 2) เป็น 2560 MiB / 1000m ทั้งหมด
- **VPA (run `c3dc`):** 2550 decisions ตรงสูตรที่เขียนใหม่ 0 mismatch
  - สูตร: bucket แบบ binary search (ไม่ใช่สูตร log ของ repo), น้ำหนัก 2^(−age/24h), ปลาย bucket, ×1.15, ceil MiB, cold start < 5
  - P90 ของ 100 ตัวอย่าง = ปลาย bucket 2105.86 MiB × 1.15 = 2421.74 → 2422 MiB
  - ตัวอย่างที่ตรวจ: รอบ 1 (cold, 0/5), รอบ 4 (P90 ของ 6), รอบท้าย (P90 ของ 98)
- **Predictive:** ตรวจ 889 decisions ใน 3 runs ได้ 0 mismatch
  - model 557 รายการ
  - **cap 318 รายการ** (e777 เช่น syn_048: 2368.1 + 200 → cap 2560)
  - **นอกช่วง 10 รายการ** (semibin2 428,652 / 463,394 bp < 500,632 → 2560)
  - **OOM bump 2 รายการ** (1993 × 1.2 = 2391.6 → 2392, 2087 × 1.2 = 2504.4 → 2505 > +100)
  - `predicted_memory_bytes` = ceil(ค่าทำนาย) ตรงทุกตัว
- **OOM bump ของ VPA:** ใช้ฟังก์ชัน `oom_bump` ตัวเดียวกัน (`strategy.py:169-171`) ตรวจมือ 1024 → 1229, 200 → 300, 2560 → 3072 ตรงกับ `tests/test_vpa.py:268`
  - **ไม่มี OOM จริงใน run ของ VPA** (acceptance 4a ยังไม่ได้ทำ)
- **admission:** จำลองกฎ "ตามลำดับ หยุดที่ตัวแรกที่ไม่พอดี ไม่เกิน parallelism" ด้วย free 5659.46 MiB ได้ action ตรงทุกรายการใน 6 runs
- **docs ตรงกับโค้ด:** `strategies.md:40-81` เทียบกับ `strategy.py:187-350` ตรงกัน (สูตร, fallback, cap, bump, parallelism ที่ขอ)

### C4 ML

| เรื่อง | ผล | หลักฐาน |
|---|---|---|
| scaler fit เฉพาะ train | ผ่าน | `ml/common.py:88-90` คำนวณ mu/sd จาก `x` ที่ส่งเข้า `fit_mlp` ซึ่งเป็น train เท่านั้น |
| ใช้เฉพาะ `pre_*` | ผ่าน | `common.py:36-37` และ `info.json` มี 6 คอลัมน์ ไม่มี diag/posthoc |
| seed | ผ่าน | 42 คงที่, `use_deterministic_algorithms` ตั้งไว้ และรันซ้ำได้ผลเดิม |
| รันซ้ำใน /tmp | ผ่าน | `cd clone/ml && python evaluate.py && python save_model.py` แล้ว `cmp` ได้ metrics/predictions/mlp_seeds/info.json/model json/**PNG 2 รูป byte-identical** และ `.venv-ml` ตรงกับ `requirements.lock` ทุกตัว |
| implementation อิสระ | ผ่าน | ตัวเลข A/B/seed ตรงทุกตัว (`ml_recompute.out`) |
| leakage ใน A | ผ่าน (เฉพาะ exact) | contig ร่วม 0 แต่ไม่ได้ตรวจความคล้ายแบบ alignment (เปิดเผยที่ `ml-results.md:25`) |
| leakage ใน B | เปิดเผยแล้ว | 100 % ทุก fold (`ml-results.md:56`) |
| **เลือกโมเดลจาก test set** | **ใช่** | `ml-results.md:71` เลือก linear เพราะ A (ชุด test) ดีที่สุด |
| **เลือก margin จาก test set** | **ใช่** | `save_model.py:274-278` margin = max ของ max-under จาก A, B และ in-sample ไม่มี holdout อิสระ (เปิดเผยที่ `ml-results.md:79`) |
| "hyperparameter กำหนดก่อนประเมิน" | **ตรวจไม่ได้** | โค้ดกับผลอยู่ใน commit เดียว (`0ecef7d`) ไม่มีประวัติให้ดู |
| ขนาดข้อมูล | ข้อจำกัด | A ทดสอบ 11 + 17 แถวจาก 2 แหล่งที่ยาวไม่เกิน 1.83 Mbp ไม่ครอบคลุม merge และช่วง 1.83–3.4 Mbp |

### C5 คุณภาพ test (`mutate.py`, ผลที่ `mutate.out`)

- baseline: clone ใหม่ `make test` ได้ 197 passed
- mutant 35 ตัว ฆ่าได้ 29 ตัว
- ฆ่าได้ครบทุกตัวในกลุ่มต่อไปนี้:
  - margin (ตัด, ×2, หน่วย bytes/MiB)
  - cap
  - ช่วง valid (strict, ตัดทิ้ง)
  - OOM bump (min, เฉพาะ factor, base = cap)
  - ceil → floor
  - VPA (ปลาย bucket, ไม่ decay, ใช้แถว OOM, cold start off-by-one, ตัด margin)
  - retry (เกิน 1 ครั้ง, retry failed)
  - censoring (OOM มี target, bound = anon, censored=False, ไม่สน k8s reason)
  - check 10, 2, 6, 7 ของ dataset
  - wrapper (เก็บ min แทน max, ไม่สุ่ม)

**mutant ที่รอด:**

| Mutant | ตำแหน่ง | ความหมาย |
|---|---|---|
| M16 admission เติมช่องว่างแทนการหยุดที่ตัวแรกที่ไม่พอดี | `engine.py:234` ตัด `stopped or` | **ไม่มี test ล็อกกฎนี้** แต่ข้อสรุปข้อ 6 ของ collection-results และคำอธิบาย throughput ใน predictive-vs-na อาศัยกฎนี้ |
| M25 evicted มาก่อน oom | `measurement.py:321-324` | test ชื่อ `test_classify_oom_precedes_evicted_and_timeout_...` (`tests/test_measurement.py:174`) **ไม่ได้ทดสอบ Evicted เลย** ทดสอบแค่ DeadlineExceeded |
| M33 wrapper อ่าน `oom` แทน `oom_kill` | `measure.sh:105` | fixture ตั้ง `oom` = `oom_kill` เสมอ (`tests/test_measure_sh.py:26`) จึงแยกกันไม่ออก |
| M26 ใช้ progress line แทน final บนแถวสำเร็จ | `measurement.py:304-305` | ผลต่ำ (โค้ดระบุว่า "cannot happen") |
| M27 ตัด check `censored == (status == oom)` | `dataset.py:217` | เปิดเผยแล้วว่าไม่มี test (`measurement.md` §6 ข้อ 9) |
| M29 ตัด check `memory.max == applied` | `dataset.py:232-234` | เปิดเผยแล้ว (ข้อ 15) |

### C6 ทำแค่ให้ผ่าน

- `grep skip|xfail|approx|mock tests/`: ไม่มี skip/xfail ส่วน `approx` ใช้กับค่าทศนิยมที่สมเหตุสมผล 4 จุด
- engine test ใช้ `FakeCluster`: ทดสอบตรรกะ engine ได้จริง แต่เส้นทาง Kubernetes จริง (`kube.py`) ไม่มี unit test ซึ่งเป็นธรรมชาติของงาน
- **except:**
  - `cli.py:105` จับ Exception กว้าง แต่บันทึก `run.json` status=failed, error และ exit 1 ไม่เงียบ
  - `kube.py:84-86` คืน log ว่างเมื่อ API error แต่ถ้าเป็นแถวสำเร็จจะไม่มี target และ dataset check จะ fail ไม่เงียบ
  - จุดที่เงียบจริงคือ `_manifest` (ดู C2)
- **ตัวเลขในรายงานไม่ได้ hard-code:** คำนวณใหม่จาก raw ได้ตรง และสคริปต์ ML สร้าง CSV ใหม่ได้ byte-identical
- **tolerance:** `checks.prom_rss_tolerance` ไม่มีโค้ดใช้ แต่เปิดเผยแล้ว (`measurement.md:154`) ไม่พบการผ่อน tolerance ใน test
- **ชื่อ test ที่อ้างเกินสิ่งที่ทดสอบ:** `tests/test_measurement.py:174` (ดู M25)
- `save_model.py:285` assert ว่าไม่มีแถวที่ทำนายต่ำ ซึ่งเป็น tautology (margin ≥ max under ในชุดเดียวกันอยู่แล้ว) ไม่ผิด แต่ไม่ได้พิสูจน์อะไร

### C7 คำกล่าวอ้างที่เกินหลักฐานหรือล้าสมัย

1. **`docs/reports/ml-results.md:8, 75-76, 83`** แนะนำ "margin 64.2 MiB" และเขียนว่า "ยังไม่ได้ทดลองรันจริงด้วยค่าที่ทำนาย"
   - แต่ run `d25a` (`predictive-margin-smoke.md:14`) แสดงว่า margin นี้ OOM ครั้งแรก 2/2
   - `ml-results.md` ไม่ถูกแก้ตั้งแต่ `0ecef7d` (`git diff 0ecef7d 745c8b4 -- docs/reports/ml-results.md` ว่าง)
   - ค่าเริ่มต้นใน `config/strategies.yaml:386` (`margin: null` = 64.2) ยังเป็นค่าที่รู้แล้วว่า OOM ป้องกันไว้แค่คำเตือนใน `user-guide.md:88`
2. **`phase1-collection-results.md:30`** ประโยค drift ผิด (ดู C1)
3. **`phase1-collection-results.md:63, 90`** บอกว่าสมมติฐาน Predictive / การใส่งานที่ 3 "untested: Phase 2" แต่ตอนนี้ทดสอบแบบ in-sample แล้ว (`predictive-vs-na.md`) ไม่มี cross-reference
4. **`progress-report-1.md:12`** "วัดการใช้ memory … อย่างแม่นยำ" เกินหลักฐาน: target เป็นขอบล่างและไม่รวม memory ที่ไม่ใช่ anon ซึ่ง smoke run แสดงว่าทำให้ OOM ได้
5. **`predictive-vs-na.md:53`** 5662 → 5661 และ "5659 MiB free" นำเสนอเหมือนค่าวัด แต่ไม่ได้บันทึกไว้
6. ส่วนที่เขียนดี:
   - ข้อจำกัดเรื่อง in-sample, n=1, 4 bin ที่ซ้อนกัน, leakage ใน B และ eviction ที่ยังไม่ได้พิสูจน์ ถูกเปิดเผยชัดเจนในเกือบทุกรายงาน
   - progress report (24 พ.ย.) ถูกต้องตามสถานะ ณ วันนั้น

### C8 ความยุติธรรมของการเปรียบเทียบ

| | NA vs VPA (run 1 vs 3) | NA vs Predictive (034a vs e777) |
|---|---|---|
| input | 100 ไฟล์เดียวกัน | sha 60/60 ลำดับเดียวกัน |
| image | sha256:40020ab… เดียวกัน | เดียวกัน |
| node / Allocatable | 6g / 5828050Ki | เดียวกัน |
| commit | `7f29ad5` ทั้งคู่ | `7f29ad5` vs `1abdb4e` (measure.sh ต่างแค่ comment, engine 1 บรรทัด) |
| kernel | 7.3.3 ทั้งคู่ | **7.3.3 vs 7.3.6** |
| วันที่ | ติดกัน | **ห่าง 18 วัน** |
| `max_attempts` | 3 / 3 | **1 / 3** (ไม่มีผลเพราะไม่มี OOM) |
| จำนวน run | 1 / 1 | 1 / 1 |
| in-sample | ไม่เกี่ยว | **โมเดลเทรนบน 60 แถวเดียวกันนี้** |
| margin | ไม่เกี่ยว | **เลือกหลังเห็น smoke** บน bin ที่เป็นต้นทางของข้อมูลเทรน |

- CPU ต่องานใน Predictive สูงขึ้น 5.0 % (0.99–1.16) โดยรายงานบอกว่าไม่ทราบสาเหตุ
- จากการดูของผู้ตรวจ: ส่วนที่เพิ่มอยู่ใน user time (×1.05) มีความสัมพันธ์กับ round = −0.51 คือรอบแรกที่มี 3 Pod สูงกว่า **ไม่สนับสนุน**สมมติฐานเรื่อง page cache ภายใต้ limit ที่เล็กลง
- ความต่างนี้ (~5 %) ใหญ่กว่าผลที่กำลังวัด (1 รอบจาก 30 ≈ 3 %) ข้อสรุป "throughput ไม่ดีขึ้น" จึงแยกจาก noise ไม่ได้
- ตัวเลข memory (−12.5 %, ไม่มี OOM) ใช้ได้เฉพาะ in-sample

### C9 ทำซ้ำได้ (clone ใหม่ใน /tmp)

| ขั้น | ผล |
|---|---|
| `git clone` + `make venv` (pip ดาวน์โหลด 40 s) | ✅ |
| `make test` | ✅ 197 passed |
| `make lint` | ✅ All checks passed |
| bin จริง 4 ไฟล์ | ❌ ไม่มีใน repo `user-guide.md:31` เขียนว่า "ขอจากเจ้าของโปรเจกต์" (ผู้ตรวจใช้สำเนาในเครื่อง) |
| `sha256sum -c DATA.sha256` | ✅ 105/105 OK (ตรวจในที่ ไม่แก้ไฟล์) |
| `make_synthetic.py set … --seed 42` | ✅ sha 60/60 ตรง และ manifest identical |
| `make dataset` จาก raw | ⚠ ได้ byte-identical แต่ raw (`attempts.jsonl`, `logs/`, `metrics/`) **ไม่อยู่ใน git และไม่ได้สำรอง** มีสำเนาเดียวในเครื่องนี้ |
| ML จาก backup `data/results` | ✅ `evaluate.py` + `save_model.py` ได้ byte-identical (ใช้ `.venv-ml` เดิมที่ตรง lock ไม่ได้ดาวน์โหลด torch ใหม่) |
| `make up` / `make run` / `make smoke` | ไม่ได้ทำ (ห้ามแตะ cluster) |

### C10 ตรงข้อเสนอโครงงาน

- ไม่พบไฟล์ข้อเสนอ: ค้นทั้งเครื่อง `find / -iname "*proposal*" -o -iname "*ข้อเสนอ*"` ไม่พบ และ `progress-report-1.md:42` เขียนว่า "ข้อเสนอฉบับเต็มไม่อยู่ใน repo"
- สิ่งที่มีให้เทียบเป็นแค่สรุปใน `docs/prompts/phase1.md` ซึ่งเป็นสเปกที่ AI เขียน ใช้แทนข้อเสนอไม่ได้
- **ต้องได้ไฟล์ข้อเสนอจากคุณ**

---

## 3. ปัญหาเรียงตามความรุนแรง

### Critical

- ไม่พบ: ไม่มีตัวเลขปลอม ไม่มี test ที่ถูกโกง และไม่มีข้อมูลที่ถูกแก้ ตัวเลขหลักคำนวณซ้ำจาก raw ได้

### Major

1. **ไม่มีการทดสอบอิสระของ Predictive เลย**
   - โมเดลและ margin 64.2 เลือกจากผล test เอง (C4)
   - margin 200Mi เลือกหลังเห็น OOM บน bin 2 ไฟล์ที่เป็นต้นทางของข้อมูลเทรน
   - การเทียบกับ NA เป็น in-sample บน 60 ไฟล์เดียวกับที่เทรน
   - เปิดเผยแล้ว แต่ผลคือ "Predictive ประหยัด memory 12.5 % โดยไม่ OOM" ยังไม่มีความหมายกับ input ใหม่
2. **`ml-results.md` ล้าสมัยในจุดสำคัญ**
   - แนะนำ margin 64.2 และบอกว่ายังไม่ได้ลองจริง ทั้งที่ลองแล้ว OOM 2/2
   - config default ยังเป็นค่านี้
   - ผู้อ่านที่อ่านแค่ ml-results จะเข้าใจผิด
3. **กฎ admission "หยุดที่ตัวแรกที่ไม่พอดี" ไม่มี test** (M16 รอด) ทั้งที่ข้อสรุปเรื่อง throughput อาศัยกฎนี้ (ผู้ตรวจยืนยันจาก raw แล้วว่าพฤติกรรมตรงกับกฎ)
4. **การเทียบ throughput ระหว่าง Predictive กับ NA ถูกรบกวน** ด้วยความต่างของ CPU ต่องาน +5 % ที่ไม่ทราบสาเหตุ (ต่าง kernel, commit, วันที่ และ n=1)

### Minor

5. `phase1-collection-results.md:30` ประโยค wall/CPU drift ผิด
6. `predictive-vs-na.md:53` 5662 → 5661 และ "5659 free" ไม่ได้บันทึก (ควรบันทึก free Allocatable ต่อรอบลง `decisions.jsonl`)
7. ข้อความล้าสมัย `phase1-collection-results.md:63, 90` และคำว่า "แม่นยำ" ใน `progress-report-1.md:12`
8. ชื่อ test อ้างเกิน (`test_measurement.py:174`) และ fixture `oom` = `oom_kill` (M33)
9. dataset check 9, 15 ไม่มี test (เปิดเผยแล้ว) และ 3 checks ตามสเปกยังไม่ implement (เปิดเผยแล้ว)
10. `_manifest` คืนค่าว่างแบบเงียบเมื่อ path absolute ไม่มี และทำงานได้เพราะ symlink ในเครื่องนี้
11. raw run files มีสำเนาเดียวในเครื่อง (`data/results` สำรองแค่ dataset)
12. ที่มาของ bin จริง 4 ไฟล์ยังไม่ยืนยัน และ step ดาวน์โหลดไม่ได้บันทึกไว้
13. "run 3 ตรงกับ run 1 ภายใน ~2 MiB" ถูกในระดับค่าเฉลี่ยต่อ bin แต่รายไฟล์ต่างได้ถึง 7.2 MiB
14. คำกล่าว "hyperparameter กำหนดก่อนประเมิน" ตรวจไม่ได้

## 4. อะไรทำให้ตัวเลขในรายงานเชื่อไม่ได้ (หรือเชื่อได้แค่ในขอบเขตแคบ)

- **ตัวเลขทางคณิตศาสตร์เชื่อได้:** คำนวณซ้ำจาก raw ได้ตรง รันซ้ำ byte-identical และการตัดสินใจทุกรายการตรงสูตร
- **ความหมายของตัวเลขแคบมาก** เพราะ:
  1. ข้อมูลชีวภาพมีแค่ 4 bin ที่ซ้อนกัน synthetic ทั้งหมดมาจาก 4 bin นี้ และ copy bin เป็นการซ้ำของเดิม
  2. ผล Predictive เป็น in-sample และ margin เลือกหลังเห็นผล
  3. ทุกเงื่อนไขรันแค่ 1 ครั้งบนเครื่องเดียว จึงไม่มีความแปรปรวนระหว่าง run ของ wall time และ throughput
  4. target เป็นขอบล่าง และ smoke แสดงว่า limit ต้องเผื่อส่วนที่ไม่ใช่ anon ซึ่งไม่มีในข้อมูลเทรน
  5. free Allocatable ไม่ได้ถูกบันทึก ตัวเลขเรื่อง "พอดีหรือไม่" จึงเป็นค่าอนุมาน
  6. raw data มีสำเนาเดียว ถ้าเครื่องเสีย การตรวจ C1 แบบนี้จะทำไม่ได้อีก

## 5. อะไรต้องตรวจด้วยคนหรือต้องรันจริง

- เทียบกับข้อเสนอโครงงาน (C10) **ต้องได้ไฟล์จากคุณ**
- forced-OOM run ของ NA และ VPA (acceptance 4a, 4b, 7b): เส้นทาง censoring และ OOM bump ของ VPA ยังไม่เคยเกิดใน run จริง
- ทดสอบ Predictive บน input ที่ไม่เคยใช้เทรน (bin จริงใหม่) พร้อม margin ที่ fix ไว้ก่อน
- รันซ้ำ NA และ Predictive อย่างน้อย 3 ครั้งต่อเงื่อนไข บน kernel/commit เดียวกันในช่วงเวลาใกล้กัน เพื่อแยก throughput ออกจาก noise
- `make down && make up && make build` จากศูนย์ และ `make smoke` บนโค้ดปัจจุบัน
- วิเคราะห์ `agent_memstat.jsonl` เพื่อยืนยันว่าไม่มี MemoryPressure ระหว่างการอ่าน node condition
- ยืนยัน free Allocatable จริงด้วย `kubectl describe node k3d-capstone-agent-0` (ผู้ตรวจไม่ได้แตะ cluster)
- ยืนยันที่มาของ bin 4 ไฟล์กับผู้สนับสนุน

## 6. 5 จุดที่ควรเปิดดูด้วยตาตัวเอง (พร้อมวิธีดู)

1. **OOM จริงที่ margin 64.2 MiB**

   ```bash
   jq -c 'select(.status=="oom") | {task_id, applied_memory_bytes, termination_reason, wrapper_peak_anon_max}' \
     runs/20261204t211617z-d25a/attempts.jsonl
   ```

   - จากนั้นเปิด `runs/20261204t211617z-d25a/logs/*-a2.log` ดูบรรทัดสุดท้าย `CAPSTONE_MEASURE`
   - คาดว่าจะเห็น limit 1993/2087 MiB ถูก OOMKilled ส่วน attempt 2 มี anon 1993.4/2084.0
   - แล้วเปิด `docs/reports/ml-results.md` §5 คู่กันเพื่อดูว่ายังแนะนำ 64.2 อยู่

2. **ประโยค drift ใน run 1** (`phase1-collection-results.md:30`)

   ```bash
   python3 -I /tmp/audit-work/scripts/recompute.py <repo> | sed -n '/RUN 1 per/,/RUN 3 per/p'
   ```

   - คอลัมน์ "wall/cpu … first5->last5" คือการเปลี่ยนของอัตราส่วน
   - อีกวิธีที่ไม่ต้องใช้สคริปต์: เปิด `runs/20261117t144835z-b015/dataset.csv` ใน spreadsheet
   - เรียงตาม `round` แล้วพล็อต `diag_wall_seconds/diag_cpu_seconds` แยกตาม `input_sha256`
   - คาดว่าจะเห็นเส้นแบน (อัตราส่วนไม่ลด) ขณะที่ `diag_cpu_seconds` เองลดลง ~2 %

3. **กฎ admission และ test ที่ขาด**
   - เปิด `src/scaler/engine.py:233-237` (ตัวแปร `stopped`)
   - เปิด `tests/test_engine.py:178-195` จะเห็นว่าไม่มีกรณี "ตัวที่ 2 ไม่พอดีแต่ตัวที่ 3 พอดี"
   - ลองใน clone:

   ```bash
   cd /tmp/audit-work/clone && sed -i 's/if stopped or not fits/if not fits/' src/scaler/engine.py \
     && .venv/bin/python -m pytest -q; git checkout src/scaler/engine.py
   ```

   คาดว่า test จะผ่านทั้งหมด

4. **รอบที่ 3 ของ Predictive (5661 vs 5662 และ free ที่ไม่ถูกบันทึก)**

   ```bash
   jq -c 'select(.round==3) | [.task, (.memory_bytes/1048576), .action]' \
     runs/20261205t050833z-e777/decisions.jsonl | head -4
   ```

   - คาดว่าจะเห็น 1871 + 1887 (launched) และ 1903 (deferred) จะเห็นด้วยว่าใน `decisions.jsonl` ไม่มีฟิลด์ free memory

5. **CPU ต่องานที่สูงขึ้น 5 % ใน Predictive**
   - เปิด `data/results/20261117t212859z-034a/dataset.csv` และ `data/results/20261205t050833z-e777/dataset.csv`
   - join ด้วย `input_sha256` แล้วดู `diag_cpu_seconds` คู่กันเรียงตาม `round` ของ Predictive
   - คาดว่าจะเห็นอัตราส่วน ~1.05 สูงสุดในรอบต้น ๆ ซึ่งเป็นรอบที่มี 3 Pod
   - ใช้ตัดสินว่าข้อสรุป "throughput ไม่ดีขึ้น" ยังพูดได้หรือไม่
