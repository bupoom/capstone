# ส่วนที่ 2: อธิบายโค้ดทีละส่วน

> **หมายเหตุ:** เอกสารชุดนี้อธิบายโค้ดถึง **Phase 0** เท่านั้น (เขียน 2026-11) เลขบรรทัดและคำว่า "ยังไม่มี" อาจล้าสมัย
> สถานะปัจจุบัน: [README](../../README.md) · วิธีใช้งาน: [user guide](../user-guide.md)

[← ส่วนที่ 1](01-makefile.md) · ถัดไป: [ส่วนที่ 3 workload dummy →](03-dummy.md)

---

## 2.0 ก่อนเริ่ม: "entrypoint" ของ repo นี้คืออะไร

repo นี้ **ไม่มีโปรแกรมหลักตัวเดียวที่มี `main()`** แบบแอปทั่วไป (แพ็กเกจ `src/scaler/` ยังว่าง — ดู [2.14](#214-srcscaler--แพ็กเกจสำหรับอนาคต))
entrypoint จริง ๆ คือ **target ใน Makefile** แต่ละตัว ซึ่งเรียกสคริปต์ Bash แล้วสคริปต์ Bash เรียก Python ตัวช่วยอีกที

หัวข้อที่ template ขอให้อธิบายแต่ **ไม่มีในโค้ดตอนนี้**:
- การตัดสินใจ scale → **ยังไม่มีใน Phase 0**
- DAG engine → **ยังไม่มีใน Phase 0**
- การสร้าง Pod ผ่าน Kubernetes API แบบเป็นโปรแกรม → **ยังไม่มี**; ที่ใกล้เคียงที่สุดคือ `smoke.py` ซึ่งสร้าง Pod โดยส่ง
  manifest JSON ให้คำสั่ง `kubectl apply` (`cluster/smoke.py:199-200`) — ไม่ได้ใช้ไลบรารี Kubernetes client

**ภาษาที่ใช้:**
- Bash (`*.sh`) — ใช้ควบคุมลำดับขั้นตอนและเรียกเครื่องมือ (`k3d`, `kubectl`, `helm`, `docker`)
- Python (`*.py`) — ใช้แปลง JSON, คำนวณ, จัดตาราง (เพราะ Bash ทำพวกนี้ยาก) เขียนด้วย stdlib ล้วน ไม่ต้องติดตั้งอะไรเพิ่ม

### เส้นทางการทำงาน (ภาพรวม)

```mermaid
flowchart LR
    subgraph sh["Bash"]
        lib[lib.sh]
        chk[check-requirements.sh]
        up[up.sh]
        inst[install-monitoring.sh]
        nr[node-report.sh]
        bd[build-dummy.sh]
        sm[smoke.sh]
        hs[host-spec.sh]
        pf[port-forward-*.sh]
        dn[down.sh]
    end
    subgraph py["Python (stdlib)"]
        prom[prom.py]
        smpy[smoke.py]
        nrpy[node_report.py]
        ku[kube_units.py]
        hspy[host_spec.py]
    end
    up --> chk
    up --> inst --> prom
    up --> nr --> nrpy --> ku
    sm --> smpy --> prom
    hs --> hspy
    chk & up & inst & nr & bd & sm & hs & pf & dn -.source.-> lib
```

---

## 2.1 สัญลักษณ์ Bash ที่จะเจอบ่อย (อ่านก่อนเพื่อให้ตามโค้ดทัน)

| สัญลักษณ์ | ความหมาย |
|---|---|
| `#!/usr/bin/env bash` | บรรทัดแรกของสคริปต์: "รันไฟล์นี้ด้วย bash" |
| `set -euo pipefail` | หยุดทันทีเมื่อมี error / ใช้ตัวแปรที่ไม่ได้ตั้ง / คำสั่งใน pipe ล้ม (ทุกสคริปต์มีบรรทัดนี้) |
| `source ไฟล์` | อ่านไฟล์นั้นแล้วรันใน shell ปัจจุบัน (ตัวแปร/ฟังก์ชันที่ไฟล์นั้นสร้างจะใช้ต่อได้) |
| `"${VAR}"` | ค่าของตัวแปร (ใส่ `""` กันปัญหาช่องว่าง) |
| `${VAR:-}` | ค่าของตัวแปร หรือว่างถ้าไม่มี (กัน `-u` ฟ้อง) |
| `${!name}` | "ค่าของตัวแปรที่ชื่อเก็บอยู่ใน `name`" (indirect) |
| `${VAR#prefix}` / `${VAR%suffix}` | ตัดส่วนหน้า/หลังที่ตรงรูปแบบออก |
| `$(คำสั่ง)` | เอา stdout ของคำสั่งมาเป็นค่า |
| `cmd >/dev/null 2>&1` | ทิ้ง output ทั้ง stdout และ stderr |
| `cmd \|\| die "..."` | ถ้า cmd ล้มเหลวให้รัน `die` |
| `[[ ... ]]` | เงื่อนไขทดสอบ (เช่น `-f ไฟล์` = มีไฟล์ไหม, `-n` = ไม่ว่าง) |
| `(( ... ))` | คำนวณ/เปรียบเทียบตัวเลข |
| `exec cmd` | แทนที่โปรเซสสคริปต์ด้วย cmd (สคริปต์จบตรงนั้น cmd ได้ Ctrl-C ตรง ๆ) |
| `<<'PY' ... PY` | heredoc: ส่งข้อความหลายบรรทัดเป็น input; `'PY'` ในเครื่องหมายคำพูด = ไม่แทนค่าตัวแปร bash ข้างใน |
| `trap '...' EXIT` | สั่งให้รันคำสั่งนี้ตอนสคริปต์จบ (ใช้ลบไฟล์ชั่วคราว) |

---

## 2.2 `cluster/lib.sh` — หัวใจ: โหลด config + ฟังก์ชันกลาง

### หน้าที่
ไฟล์นี้คือ "สมุดคู่มือกลาง" ที่สคริปต์ทุกตัวต้องเปิดอ่านก่อน มันทำ 3 อย่าง: (1) หาว่าโฟลเดอร์ของโปรเจกต์อยู่ไหน
(2) โหลดค่าตั้งจาก `versions.env` และ `cluster.env` แล้ว "ประกาศ" ให้โปรแกรมลูกทุกตัวเห็น (รวมถึง Python และ k3d)
ถ้า `cluster.env` ยังไม่มีก็สร้างจากต้นแบบ และตรวจว่าค่าที่จำเป็นไม่ว่าง (3) มีฟังก์ชันสั้น ๆ ที่ใช้ร่วมกัน เช่น `log`, `die`, `k` (kubectl ที่ล็อก context)

### ถูกเรียกจากไหน
ทุกสคริปต์ `source` ไฟล์นี้ (ค้นด้วย `grep -n 'lib.sh' cluster/*.sh`):
`check-requirements.sh:4`, `up.sh:4`, `down.sh:4`, `install-monitoring.sh:4`, `node-report.sh:4`, `build-dummy.sh:4`,
`smoke.sh:4`, `host-spec.sh:5`, `port-forward-grafana.sh:5`, `port-forward-prometheus.sh:5`

### โค้ดทีละส่วน

**หาตำแหน่งโฟลเดอร์ (บรรทัด 8-12)**
```bash
CLUSTER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # 8: โฟลเดอร์ที่ lib.sh อยู่ = .../capstone/cluster
ROOT_DIR="$(cd "${CLUSTER_DIR}/.." && pwd)"                   # 9: โฟลเดอร์แม่ = .../capstone
VERSIONS_ENV="${CLUSTER_DIR}/versions.env"                    # 10
CLUSTER_ENV="${CLUSTER_DIR}/cluster.env"                      # 11
CLUSTER_ENV_EXAMPLE="${ROOT_DIR}/config/cluster.env.example"  # 12
```
- `BASH_SOURCE[0]` = path ของไฟล์ที่กำลังถูกอ่าน (lib.sh เอง แม้จะถูก source จากไฟล์อื่น) → ทำให้สคริปต์รันจากโฟลเดอร์ไหนก็ได้

**ฟังก์ชันพิมพ์ข้อความ (14-16)**
```bash
log()  { printf '==> %s\n' "$*"; }              # ข้อความปกติขึ้นต้น "==>"
warn() { printf 'WARNING: %s\n' "$*" >&2; }     # เตือน → stderr
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }  # error → stderr แล้วจบสคริปต์ด้วย exit code 1
```

**`require_var` (18-23)** — รับชื่อตัวแปรหลายตัว ถ้าตัวไหนว่าง → `die` พร้อมบอกให้ไปแก้ใน `cluster/cluster.env`
```bash
require_var() {
  local name
  for name in "$@"; do
    [[ -n "${!name:-}" ]] || die "${name} is not set. Set it in ${CLUSTER_ENV#"${ROOT_DIR}/"} (versions: ...)."
  done
}
```
- `${!name:-}` = ค่าของตัวแปรที่ชื่อ `$name`; `-n` = ไม่ว่าง
- `${CLUSTER_ENV#"${ROOT_DIR}/"}` = ตัด path หน้าออกให้เหลือ `cluster/cluster.env` (อ่านง่ายใน error)
- ⚠️ ตรวจแค่ "ว่าง/ไม่ว่าง" ไม่ได้ตรวจรูปแบบ (ดู [ข้อสังเกต](99-observations.md))

**`load_env` (25-54) — โหลด config** ← logic หลักของไฟล์
```bash
load_env() {
  [[ -f "${VERSIONS_ENV}" ]] || die "missing ${VERSIONS_ENV}"          # 26: ต้องมี versions.env (อยู่ใน git)
  if [[ ! -f "${CLUSTER_ENV}" ]]; then                                  # 27: ถ้ายังไม่มี cluster.env
    [[ -f "${CLUSTER_ENV_EXAMPLE}" ]] || die "missing ..."              # 28
    cp "${CLUSTER_ENV_EXAMPLE}" "${CLUSTER_ENV}"                        # 29: copy จากต้นแบบ
    chmod 600 "${CLUSTER_ENV}"                                          # 30: ให้เจ้าของอ่าน/เขียนได้คนเดียว (มีรหัสผ่าน)
    log "created cluster/cluster.env from config/cluster.env.example"   # 31
  fi
  set -a                                                                # 33: เปิดโหมด "ตัวแปรที่ตั้งต่อจากนี้ export อัตโนมัติ"
  source "${VERSIONS_ENV}"                                              # 35: อ่าน versions.env
  source "${CLUSTER_ENV}"                                               # 37: อ่าน cluster.env (ทับถ้าชื่อซ้ำ)
  set +a                                                                # 38: ปิดโหมด
  require_var K3S_IMAGE ... SMOKE_POD_TIMEOUT_SECONDS                   # 40-46: 25 ชื่อต้องไม่ว่าง
  [[ "${EXPERIMENT_NODE_LABEL}" == *=* ]] || die "... must look like key=value"   # 47
  export KUBE_CONTEXT="k3d-${CLUSTER_NAME}"                             # 50
  export AGENT_NODE="k3d-${CLUSTER_NAME}-agent-0"                       # 51
  export PROM_SERVICE="${HELM_RELEASE}-prometheus"                      # 52
  export GRAFANA_SERVICE="${HELM_RELEASE}-grafana"                      # 53
}
```
อธิบายจุดสำคัญ:
- **`set -a` + `source`**: ไฟล์ `.env` เป็นแค่บรรทัด `ชื่อ=ค่า` ซึ่ง bash อ่านเป็นการตั้งตัวแปรได้เลย; `set -a` ทำให้ตัวแปรทุกตัว
  ถูก **export** = โปรแกรมลูก (k3d, python3, helm) มองเห็นเป็น [env var](00-overview.md#env-var) → นี่คือวิธีที่ค่าเดินทางจากไฟล์ไปถึง Python และ `k3d-config.yaml`
- **ลำดับ**: `versions.env` ก่อน แล้ว `cluster.env` → ถ้าชื่อซ้ำ `cluster.env` ชนะ; และทั้งสองไฟล์ **ทับ** ค่าที่มีอยู่แล้วใน shell ของเรา (comment บรรทัด 3-4)
- **บรรทัด 40-46** มี 25 ชื่อ (4 จาก versions.env + 21 จาก cluster.env) — `GRAFANA_ADMIN_PASSWORD` และ `MIN_*_VERSION` ไม่อยู่ในรายการ (password ตรวจแยกใน `check-requirements.sh:97-101` และ `install-monitoring.sh:6`)
- **บรรทัด 50-53 "ชื่อที่คำนวณ"** — ตั้งชื่อตามแบบแผนของ k3d (`k3d-<ชื่อ>`, `k3d-<ชื่อ>-agent-0`) และของ Helm chart (`<release>-prometheus`)

**ฟังก์ชันคุยกับ cluster (58-59)**
```bash
k() { kubectl --context "${KUBE_CONTEXT}" "$@"; }   # 58: kubectl ที่ล็อกไว้กับ cluster นี้เสมอ
h() { helm --kube-context "${KUBE_CONTEXT}" "$@"; } # 59: helm เช่นกัน
```
- **ทำไม:** ถ้าผู้ใช้มี cluster อื่น (เช่น ของที่ทำงาน) เป็น context ปัจจุบัน สคริปต์จะไม่ไปแตะต้องเด็ดขาด (`README.md:28-30, 133-134`)
- `"$@"` = ส่งต่อ argument ทั้งหมด เช่น `k get nodes` → `kubectl --context k3d-capstone get nodes`

**ตรวจว่ามี cluster (61-68)**
```bash
cluster_exists() {
  k3d cluster list --no-headers 2>/dev/null | awk '{print $1}' | grep -qx "${CLUSTER_NAME}"
}
require_cluster() {
  cluster_exists || die "cluster '${CLUSTER_NAME}' does not exist. Run 'make up' first."
  k get --raw /readyz >/dev/null 2>&1 || die "cluster '${CLUSTER_NAME}' is not reachable. Run 'make up'."
}
```
- `k3d cluster list --no-headers` → รายการ cluster; `awk '{print $1}'` → เอาคอลัมน์แรก (ชื่อ); `grep -qx` → หาบรรทัดที่ตรงทั้งบรรทัด (`-x`) แบบเงียบ (`-q`) — ได้ exit code 0 ถ้าเจอ
- `k get --raw /readyz` = ถาม API server ตรง ๆ ว่า "พร้อมไหม"
- ถูกเรียกใน: `install-monitoring.sh:5`, `node-report.sh:5`, `build-dummy.sh:5`, `smoke.sh:5`, `port-forward-*.sh:6`; `cluster_exists` ใช้ใน `up.sh:8`, `down.sh:9`

**บรรทัด 70** `load_env` — เรียกทันทีเมื่อถูก source → แค่ `source lib.sh` ก็โหลด config เสร็จ

### ตัวอย่างสถานการณ์: ผู้ใช้ใหม่พิมพ์ `make check` ครั้งแรก
1. `check-requirements.sh` บรรทัด 4 source `lib.sh`
2. `lib.sh:8-12` คำนวณ path
3. `lib.sh:70` เรียก `load_env` → บรรทัด 27 พบว่าไม่มี `cluster/cluster.env` → copy + chmod + log `created cluster/cluster.env ...`
4. บรรทัด 33-38 โหลดทั้งสองไฟล์ → `GRAFANA_ADMIN_PASSWORD=""` (ว่าง)
5. บรรทัด 40-46 ผ่าน (password ไม่อยู่ในรายการ)
6. กลับไป `check-requirements.sh` ตรวจต่อ → บรรทัด 100 `FAIL: GRAFANA_ADMIN_PASSWORD is empty` → บรรทัด 104 `die` → exit 1

---

## 2.3 `check-requirements.sh` — ตรวจเครื่อง

### หน้าที่
ตรวจให้แน่ใจว่าเครื่องพร้อมก่อนแตะ cluster ทุกข้อที่ตรวจ ถ้าไม่ผ่านจะนับเป็น failure แล้ว **ตรวจต่อจนครบ** (เพื่อให้เห็นปัญหาทั้งหมดในครั้งเดียว)
แล้วค่อยล้มตอนท้าย ยกเว้นกรณี "ไม่มีเครื่องมือ" ซึ่งล้มทันที (เพราะตรวจข้ออื่นต่อไม่ได้)

**เรียกจาก:** `Makefile:28` (`make check`) และ `cluster/up.sh:6`  **เรียกต่อ:** `docker`, `kubectl`, `helm`, `k3d`, `python3`, `stat`, `awk`, `/proc/meminfo`

### ฟังก์ชันช่วย
| ฟังก์ชัน (บรรทัด) | รับ | ทำ | คืน |
|---|---|---|---|
| `fail` (7) | ข้อความ | พิมพ์ `FAIL: ...` และเพิ่ม `failures` | — |
| `ok` (8) | ข้อความ | พิมพ์ `ok:   ...` | — |
| `version_ge A B` (11) | 2 เวอร์ชัน | เรียงด้วย `sort -V` (เรียงแบบเวอร์ชัน) ถ้าตัวน้อยสุดคือ B แสดงว่า A ≥ B | exit 0/1 |
| `to_mib` (14-24) | ขนาดแบบ Docker (`3g`, `3072m`) | แปลงเป็น MiB; `${1,,}` = ทำเป็นตัวพิมพ์เล็ก; `${v%[bkmg]}` = ตัดหน่วยออก | ตัวเลข MiB |
| `check_tool name min version` (26-37) | ชื่อ, เวอร์ชันขั้นต่ำ, เวอร์ชันจริง | ตัด `v` นำหน้าและ `+...`/`-...` ท้าย แล้วเทียบ | พิมพ์ ok/FAIL |

ตัวอย่าง `version_ge 1.37.1 1.35.0`: `printf '1.35.0\n1.37.1\n' | sort -V | head -n1` → `1.35.0` == B → จริง

### ลำดับการตรวจ
| บรรทัด | ตรวจอะไร | ผลถ้าไม่ผ่าน |
|---|---|---|
| 40-43 | `bash docker kubectl helm k3d python3` อยู่ใน PATH (`command -v`) | **die ทันที** |
| 45-48 | `docker` ชี้ไปที่ `/mnt/...` ไหม (สัญญาณว่าใช้ Docker Desktop ของ Windows ใน WSL) | เตือน |
| 50-54 | เวอร์ชันเครื่องมือ ≥ `MIN_*_VERSION` จาก `versions.env` แต่ละตัวดึงเวอร์ชันต่างวิธี: `docker version --format '{{.Client.Version}}'`, `kubectl version --client -o json` + Python อ่าน `gitVersion`, `helm version --template '{{.Version}}'`, `k3d version` + awk, `python3 -c platform.python_version()` | FAIL |
| 57-71 | Docker daemon ตอบไหม (`docker version --format '{{.Server.Version}}'`), เป็น Docker Desktop ไหม (เตือน), `docker info --format '{{.CgroupVersion}}'` = 2 ไหม | FAIL / เตือน |
| 74-78 | `stat -fc %T /sys/fs/cgroup` = `cgroup2fs` (เครื่องใช้ cgroup v2) | FAIL |
| 81-83 | `/proc/sys/kernel/osrelease` มีคำว่า microsoft (= WSL) | เตือน |
| 86-94 | RAM: `SERVER_MEMORY + AGENT_MEMORY + HOST_MEMORY_HEADROOM_MIB ≤ MemTotal` | FAIL |
| 97-101 | `GRAFANA_ADMIN_PASSWORD` ไม่ว่าง | FAIL |
| 103-106 | ถ้า `failures > 0` → die; ไม่งั้น log ผ่าน | — |

**โค้ดสำคัญ: ตรวจ RAM (86-94)**
```bash
host_mib=$(( $(awk '/^MemTotal:/ {print $2}' /proc/meminfo) / 1024 ))   # MemTotal เป็น KiB → หาร 1024 = MiB
server_mib="$(to_mib "${SERVER_MEMORY}")"     # "3g" → 3072
agent_mib="$(to_mib "${AGENT_MEMORY}")"       # "6g" → 6144
needed_mib=$((server_mib + agent_mib + HOST_MEMORY_HEADROOM_MIB))   # 3072+6144+1536 = 10752
if (( needed_mib <= host_mib )); then ok ...; else fail ...; fi
```

### ตัวอย่างสถานการณ์: เครื่องมี RAM 8 GiB
`host_mib` ≈ 7800 → `needed_mib` 10752 > 7800 → `FAIL: not enough memory: ... Lower SERVER_MEMORY/AGENT_MEMORY in cluster/cluster.env.`
→ ตรวจข้ออื่นต่อ → บรรทัด 104 `ERROR: 1 requirement check(s) failed` → `make up` ไม่สร้าง cluster

---

## 2.4 `up.sh` — สร้าง cluster

### หน้าที่
ผู้กำกับของ `make up`: เรียกตรวจเครื่อง → สร้างหรือเปิด cluster → รอ node → สร้าง namespace → เรียกติดตั้ง monitoring → พิมพ์รายงาน node → พิมพ์วิธีใช้
ออกแบบให้รันซ้ำได้: ถ้ามี cluster อยู่แล้วก็แค่ start และทุกขั้นถัดไปเป็นแบบ "ทำให้เป็นแบบนี้" ไม่ใช่ "สร้างใหม่"

**เรียกจาก:** `Makefile:31`  **เรียกต่อ:** `check-requirements.sh` (6), `k3d` (11, 12, 15), `k` (19, 20, 24), `install-monitoring.sh` (27), `node-report.sh` (30)

### โค้ดทีละบรรทัด
```bash
"${CLUSTER_DIR}/check-requirements.sh"                                  # 6: ตรวจเครื่อง (ล้ม = หยุด เพราะ set -e)

if cluster_exists; then                                                 # 8
  log "cluster '${CLUSTER_NAME}' already exists; making sure it is running"
  warn "node settings (...) are only applied at creation; run 'make down' first to change them."   # 10
  k3d cluster start "${CLUSTER_NAME}" >/dev/null                        # 11: เปิด container ของ node (ถ้าหยุดอยู่)
  k3d kubeconfig merge "${CLUSTER_NAME}" --kubeconfig-merge-default --kubeconfig-switch-context=false >/dev/null  # 12
else
  log "creating k3d cluster ..."
  k3d cluster create --config "${CLUSTER_DIR}/k3d-config.yaml"         # 15: สร้างตามพิมพ์เขียว
fi
```
- บรรทัด 12: เขียนข้อมูลเชื่อมต่อ cluster ลง `~/.kube/config` (`--kubeconfig-merge-default`) แต่ **ไม่เปลี่ยน** context ปัจจุบันของผู้ใช้ (`--kubeconfig-switch-context=false`) — เผื่อ kubeconfig ถูกลบ/แก้ไปหลังสร้าง
- บรรทัด 15: k3d อ่าน `k3d-config.yaml` และ **แทนค่า `${VAR}`** จาก env ที่ `lib.sh` export ไว้ (ตาม comment ใน `k3d-config.yaml:1-2` และ `README.md:121-122`; ไม่ได้ทดลองรันยืนยันระหว่างเขียนเอกสารนี้)

```bash
k wait --for=condition=Ready node --all --timeout "${WAIT_TIMEOUT_SECONDS}s" >/dev/null   # 19
k get node "${AGENT_NODE}" >/dev/null 2>&1 || die "agent node ${AGENT_NODE} is missing"   # 20
```
- `kubectl wait --for=condition=Ready node --all` = รอจน node ทุกตัวรายงานว่าพร้อม; `--timeout 600s` ไม่งั้นล้ม
- บรรทัด 20 ตรวจว่า agent ชื่อตรงตามที่คาด (`k3d-capstone-agent-0`) เพราะสคริปต์อื่นอ้างชื่อนี้

```bash
for ns in "${MONITORING_NAMESPACE}" "${EXPERIMENTS_NAMESPACE}"; do                 # 23
  k create namespace "${ns}" --dry-run=client -o yaml | k apply -f - >/dev/null    # 24
done
```
- เทคนิค idempotent: `create --dry-run=client -o yaml` = "อย่าสร้างจริง แค่พิมพ์ manifest ออกมา" → ส่งให้ `apply -f -` (`-` = อ่านจาก stdin)
  ซึ่ง "สร้างถ้ายังไม่มี / ไม่ทำอะไรถ้ามีแล้ว" (ถ้าใช้ `create` ตรง ๆ รอบสองจะ error ว่ามีแล้ว)

```bash
"${CLUSTER_DIR}/install-monitoring.sh"   # 27 → หัวข้อ 2.5
"${CLUSTER_DIR}/node-report.sh"          # 30 → หัวข้อ 2.6
cat <<MSG ... MSG                        # 32-40: พิมพ์วิธีใช้ (heredoc ไม่มีเครื่องหมายคำพูด → แทนค่าตัวแปร)
```

### `cluster/k3d-config.yaml` — พิมพ์เขียว cluster (อ่านโดย `up.sh:15`)

| บรรทัด | ค่า | ความหมาย |
|---|---|---|
| 3-4 | `apiVersion: k3d.io/v1alpha5`, `kind: Simple` | รูปแบบไฟล์ config ของ k3d เวอร์ชัน 5 |
| 6 | `name: ${CLUSTER_NAME}` | ชื่อ cluster (`capstone`) |
| 7-8 | `servers: 1`, `agents: 1` | 1 server node + 1 agent node (ค่าตายตัว) |
| 9 | `image: ${K3S_IMAGE}` | image k3s ที่ใช้ทำ node (`rancher/k3s:v1.36.5-k3s1`) |
| 10-12 | `kubeAPI.hostIP: 127.0.0.1`, `hostPort: ${API_PORT}` | เปิด Kubernetes API ที่ `127.0.0.1:6550` เท่านั้น (เครื่องอื่นในเครือข่ายเข้าไม่ได้) |
| 15 | `wait: true` | k3d รอจน cluster พร้อมก่อนคืนค่า |
| 16 | `timeout: "${WAIT_TIMEOUT_SECONDS}s"` | รอได้นานสุด 600s |
| 19 | `disableLoadbalancer: true` | ไม่สร้าง container proxy ของ k3d (ไม่ต้องใช้ เพราะไม่มี Service แบบ LoadBalancer) |
| 21-22 | `updateDefaultKubeconfig: true`, `switchCurrentContext: false` | เขียนลง `~/.kube/config` แต่ไม่สลับ context |
| 24-25 | `serversMemory: ${SERVER_MEMORY}`, `agentsMemory: ${AGENT_MEMORY}` | จำกัด RAM ของ container แต่ละ node (Docker memory limit) |
| 28-30 | `--disable=traefik` บน `server:*` | ปิด Traefik (ตัวรับทราฟฟิกขาเข้า) ที่ k3s ติดตั้งมาให้ |
| 32-34 | `--node-taint=${EXPERIMENT_NODE_LABEL}:NoSchedule` บน `agent:*` | ติด [taint](00-overview.md#taint) `workload=experiment:NoSchedule` → Pod ที่ไม่มี toleration ห้ามลง agent |
| 35-37 | `--kubelet-arg=kube-reserved=memory=${AGENT_KUBE_RESERVED_MEMORY}` | กัน RAM 400Mi ให้ kubelet/containerd |
| 40-42 | `--kubelet-arg=eviction-hard=memory.available<${AGENT_EVICTION_HARD_MEMORY},nodefs.available<5%,imagefs.available<5%` | ถ้า RAM ว่าง < 200Mi หรือดิสก์ < 5% → kubelet เริ่มไล่ Pod; ต้องใส่ค่าดิสก์ซ้ำเพราะการตั้ง eviction-hard จะ **แทนที่** ค่าเริ่มต้นของ k3s ทั้งหมด (comment 38-39) |
| 45-47 | `--kubelet-arg=housekeeping-interval=${AGENT_CADVISOR_HOUSEKEEPING_INTERVAL}` | cAdvisor อัปเดตตัวเลข container ทุก 5s |
| 48-51 | `nodeLabels: ${EXPERIMENT_NODE_LABEL}` บน `agent:*` | ติด [label](00-overview.md#label) `workload=experiment` ให้ agent |

- `nodeFilters` = เลือกว่า argument นี้ใช้กับ node ไหน (`server:*` = server ทุกตัว, `agent:*` = agent ทุกตัว)
- **taint + label คู่กัน:** taint = "คนอื่นห้ามเข้า", label + nodeSelector = "Pod ทดลองต้องไปที่นี่" → ผลคือ agent มีแต่ Pod ทดลอง (+ DaemonSet ที่ทน taint ทุกชนิด เช่น node-exporter)

### ตัวอย่างสถานการณ์: รัน `make up` ครั้งที่ 2 ทั้งที่ cluster รันอยู่
`cluster_exists` จริง → warn → `k3d cluster start` (ไม่มีผลเพราะรันอยู่) → kubeconfig merge → wait node ผ่านเร็ว →
namespace `apply` ไม่เปลี่ยนอะไร → `helm upgrade --install` (2.5) อัปเกรด release เดิม → รอ → พิมพ์รายงาน → จบโดยไม่สร้างอะไรซ้ำ

---

## 2.5 `install-monitoring.sh` — ติดตั้ง Prometheus/Grafana

### หน้าที่
ติดตั้ง (หรืออัปเกรด) [kube-prometheus-stack](00-overview.md#kube-prometheus-stack) ด้วย Helm ลง namespace `monitoring`
แล้ว **รอจนทุกอย่างใช้งานได้จริง** — ไม่ใช่แค่ Pod ขึ้น แต่ Grafana ต้องตอบ health check และ Prometheus ต้อง scrape target ได้ครบทุกตัว

**เรียกจาก:** `up.sh:27`  **เรียกต่อ:** `python3` (สร้าง Secret), `h` (helm), `k` (kubectl), `prom.py` (62); อ่าน `monitoring-values.yaml`

### โค้ดทีละส่วน

**1) สร้าง Secret รหัสผ่าน Grafana (10-23)**
```bash
python3 - <<'PY' | k apply -f - >/dev/null
import json, os
print(json.dumps({
    "apiVersion": "v1", "kind": "Secret",
    "metadata": {"name": "grafana-admin", "namespace": os.environ["MONITORING_NAMESPACE"]},
    "type": "Opaque",
    "stringData": {"admin-user": os.environ["GRAFANA_ADMIN_USER"],
                   "admin-password": os.environ["GRAFANA_ADMIN_PASSWORD"]},
}))
PY
```
- `python3 -` = อ่านโปรแกรม Python จาก stdin (heredoc); Python อ่านค่าจาก env (ที่ `lib.sh` export) แล้วพิมพ์ manifest เป็น JSON → `kubectl apply`
- **ทำไมใช้ Python สร้าง JSON?** เพื่อให้รหัสผ่านที่มีอักขระพิเศษ (`"`, `\`) ถูก escape ถูกต้อง
- **ทำไมใช้ Secret ไม่ส่งผ่าน Helm?** ถ้าส่งเป็น values รหัสผ่านจะถูกเก็บในประวัติ release ของ Helm (`README.md:151-152`)
- `stringData` = ใส่ค่าเป็นข้อความธรรมดา Kubernetes จะเข้ารหัส base64 ให้เอง

**2) Helm install/upgrade (25-36)**
```bash
h upgrade --install "${HELM_RELEASE}" kube-prometheus-stack \
  --repo "${KUBE_PROMETHEUS_STACK_CHART_REPO}" \
  --version "${KUBE_PROMETHEUS_STACK_CHART_VERSION}" \
  --namespace "${MONITORING_NAMESPACE}" \
  --values "${CLUSTER_DIR}/monitoring-values.yaml" \
  --set-string "fullnameOverride=${HELM_RELEASE}" \
  --set-string "grafana.fullnameOverride=${GRAFANA_SERVICE}" \
  --set-string "prometheus.prometheusSpec.scrapeInterval=${PROM_SCRAPE_INTERVAL}" \
  --set-string "kubelet.serviceMonitor.cAdvisorInterval=${PROM_SCRAPE_INTERVAL}" \
  --set-string "prometheus.prometheusSpec.retention=${PROM_RETENTION}" \
  --wait --timeout "${timeout}" >/dev/null
```
| ส่วน | ความหมาย |
|---|---|
| `upgrade --install` | ถ้ายังไม่มี release → ติดตั้ง; มีแล้ว → อัปเกรด (idempotent) |
| `"${HELM_RELEASE}"` (`kps`) | ชื่อ release |
| `kube-prometheus-stack` | ชื่อ chart |
| `--repo URL` | ดึง chart จาก repo นี้ตรง ๆ (ไม่ต้อง `helm repo add` ก่อน) |
| `--version 92.3.0` | ล็อกเวอร์ชัน chart |
| `--namespace monitoring` | ติดตั้งลง namespace นี้ |
| `--values monitoring-values.yaml` | ไฟล์ปรับแต่ง (อธิบายด้านล่าง) |
| `--set-string key=value` | ทับค่าใน values ด้วยข้อความ; **มีลำดับความสำคัญสูงกว่า `--values`** |
| `fullnameOverride=kps` | prefix ชื่อของทุกอย่าง → Service ชื่อ `kps-prometheus` |
| `grafana.fullnameOverride=kps-grafana` | ชื่อ Service/Deployment ของ Grafana |
| `scrapeInterval=5s` | Prometheus ดึง metric ทุก 5 วินาที |
| `cAdvisorInterval=5s` | ดึง metric ของ cAdvisor ทุก 5 วินาที (chart ปกติล็อก 10s) |
| `retention=24h` | เก็บข้อมูลย้อนหลัง 24 ชม. |
| `--wait --timeout 600s` | รอจน resource ที่ chart สร้างพร้อม |

**3) รอ Prometheus (38-46)**
```bash
prom_sts="prometheus-${PROM_SERVICE}"                       # 40: ชื่อ StatefulSet = prometheus-kps-prometheus
deadline=$((SECONDS + WAIT_TIMEOUT_SECONDS))                # 41: SECONDS = ตัวแปรพิเศษของ bash นับวินาทีตั้งแต่สคริปต์เริ่ม
until k -n "${MONITORING_NAMESPACE}" get statefulset "${prom_sts}" >/dev/null 2>&1; do   # 42: วนจนกว่าจะมี StatefulSet
  (( SECONDS < deadline )) || die "StatefulSet ${prom_sts} was not created within ${timeout}"
  sleep 2
done
k -n ... rollout status "statefulset/${prom_sts}" --timeout "${timeout}" >/dev/null      # 46: รอจน Pod พร้อม
```
- **ทำไมต้องวนรอ?** StatefulSet ของ Prometheus ไม่ได้สร้างโดย Helm แต่สร้างโดย [Prometheus Operator](00-overview.md#operator) *หลังจาก* Helm จบ (comment 38) → `--wait` ของ Helm ไม่ครอบคลุม

**4) รอ node-exporter (48-50)** — `rollout status daemonset -l app.kubernetes.io/name=prometheus-node-exporter` (`-l` = เลือกด้วย label) รอจนรันครบทุก node

**5) รอ Grafana ตอบจริง (52-59)**
```bash
k -n ... rollout status "deployment/${GRAFANA_SERVICE}" ...                                       # 53
grafana_health="/api/v1/namespaces/${MONITORING_NAMESPACE}/services/http:${GRAFANA_SERVICE}:80/proxy/api/health"   # 54
until k get --raw "${grafana_health}" --request-timeout=10s 2>/dev/null | grep -q '"database"[[:space:]]*:[[:space:]]*"ok"'; do  # 56
  ...; sleep 3
done
```
- บรรทัด 54 ใช้ [service proxy](00-overview.md#service-proxy) ของ API server: path `/api/v1/namespaces/<ns>/services/http:<service>:<port>/proxy/<path>` = "ส่ง HTTP GET ไปที่ Service นั้น"
- ถาม `/api/health` ของ Grafana แล้วหาข้อความ `"database": "ok"` (`[[:space:]]*` = ช่องว่างกี่ตัวก็ได้)
- **ทำไม?** เคยเจอ Grafana ที่ Pod "Ready" แต่ไม่ตอบเพราะ RAM ไม่พอ (`README.md:148-150`)

**6) รอ Prometheus targets (61-62)** — `python3 prom.py targets --wait 600` → [2.7](#27-prompy--ถาม-prometheus)

### `cluster/monitoring-values.yaml` — ค่าปรับแต่ง chart

| บรรทัด | ค่า | ความหมาย / เหตุผล |
|---|---|---|
| 7 | `fullnameOverride: kps` | prefix ชื่อ — **ถูกทับ** ด้วย `--set-string fullnameOverride=${HELM_RELEASE}` เสมอ (`install-monitoring.sh:31`) |
| 9-10 | `alertmanager.enabled: false` | ปิดระบบแจ้งเตือน (ไม่ใช้) ประหยัด RAM |
| 14-21 | `kubeEtcd`, `kubeControllerManager`, `kubeScheduler`, `kubeProxy` = `false` | k3s รวมส่วนเหล่านี้ไว้ในโปรเซสเดียวและไม่เปิดให้ scrape → ถ้าเปิดไว้จะเป็น target ที่ "down" ตลอด → `make up` จะล้ม |
| 25-26 | `kubelet.enabled: true` | scrape kubelet (รวม cAdvisor) |
| 35-59 | `cAdvisorMetricRelabelings` | กฎทิ้ง metric ที่ไม่ใช้ (อธิบายด้านล่าง) |
| 60-63 | `kubeStateMetrics.enabled`, `nodeExporter.enabled` = `true` | เปิดตัววัดสถานะ object และตัววัดเครื่อง |
| 65-74 | `prometheus-node-exporter.tolerations: [{operator: Exists}]` + resources | ทน taint **ทุกชนิด** → รันบน agent ด้วย; requests cpu 20m / mem 32Mi, limit mem 64Mi |
| 76-82 | `kube-state-metrics.resources` | requests 20m/64Mi, limit 128Mi |
| 84-98 | `prometheusOperator.resources` + `prometheusConfigReloader.resources` | requests 50m/96Mi limit 192Mi; reloader 10m/32Mi limit 64Mi |
| 103 | `evaluationInterval: 30s` | ประเมิน rule ทุก 30s (ใช้แค่กับ dashboard ไม่ต้องถี่) |
| 106 | `storageSpec: {}` | ไม่ขอดิสก์ถาวร → ใช้ [emptyDir](00-overview.md#emptydir) → ข้อมูลหายเมื่อ `make down` |
| 108-109 | `serviceMonitorSelectorNilUsesHelmValues: false`, `podMonitorSelectorNilUsesHelmValues: false` | ให้ Prometheus หยิบ ServiceMonitor/PodMonitor จากทุก release ไม่ใช่เฉพาะของ chart นี้ (เตรียมไว้สำหรับ phase ถัดไป) |
| 110-115 | Prometheus resources | requests 200m/512Mi, limit 1Gi |
| 118 | `grafana.defaultDashboardsEnabled: true` | ติดตั้ง dashboard สำเร็จรูป |
| 119-123 | `grafana.admin.existingSecret: grafana-admin`, `userKey`, `passwordKey` | ให้ Grafana อ่าน user/password จาก Secret ที่สร้างในขั้นที่ 1 |
| 124-125 | `grafana.service.type: ClusterIP` | เข้าถึงได้เฉพาะในคลัสเตอร์ (ใช้ port-forward) |
| 129-134 | Grafana resources | requests 50m/384Mi, **limit 1Gi** (เคยตั้ง 256Mi แล้ว Grafana กิน CPU ~5 core ใน garbage collection จนไม่ตอบ, comment 126-128) |
| 135-141 | `grafana.sidecar.resources` | requests 10m/96Mi limit 192Mi |

**relabeling (35-59)** — แต่ละกฎ: ดู label ใน `sourceLabels` (ต่อกันด้วย `;`) ถ้าตรง `regex` ให้ `drop` (ทิ้ง)
| กฎ | ทิ้งอะไร |
|---|---|
| 36-38 | `container_cpu_load_average_10s` |
| 39-41 | metric I/O ดิสก์ละเอียดหลายตัว |
| 42-44 | `container_memory_mapped_file` |
| 45-47 | `container_file_descriptors`, `container_tasks_state`, `container_threads_max` |
| 48-50 | `container_memory_failures_total` ที่ `scope=hierarchy` |
| 51-53 | metric เครือข่ายของ interface เสมือน (cali, cilium, cni, ...) |
| 54-56 | `container_spec*` ทั้งหมด |
| 57-59 | `[id, pod]` regex `.+;` = มี `id` แต่ `pod` ว่าง → series ของ cgroup ที่ไม่ใช่ Pod (เช่น system slice) |

**สิ่งที่ "ไม่ได้" ทิ้ง (สำคัญ):** comment 31-34 บอกว่านี่คือชุดกฎตั้งต้นของ chart **ลบ 2 กฎ** ที่ทิ้ง
`container_cpu_cfs_throttled_seconds_total`, `container_cpu_user_seconds_total`, `container_cpu_system_seconds_total` และ `container_memory_swap`
→ เก็บไว้เพื่อวัด throttling และพิสูจน์ว่า Pod ไม่ใช้ swap (smoke test `throttle` ใช้ `container_cpu_cfs_throttled_seconds_total`)

### ตัวอย่างสถานการณ์: เปลี่ยน `PROM_SCRAPE_INTERVAL=10s` แล้ว `make up`
cluster มีอยู่ → ข้าม create → `helm upgrade` ส่ง `scrapeInterval=10s` และ `cAdvisorInterval=10s` → Operator อัปเดต config ของ Prometheus →
รอ rollout → `prom.py` รอ target ครบ → เสร็จ (ไม่ต้อง `make down` เพราะไม่ใช่ค่าของ node)

---

## 2.6 `node-report.sh` + `node_report.py` + `kube_units.py` — รายงานทรัพยากร node

### หน้าที่
พิมพ์ตาราง Capacity/Allocatable ของทุก node และ **ตรวจ** ว่า agent ถูกกันหน่วยความจำไว้ตามที่ตั้งจริง ๆ — ถ้า kubelet ไม่ได้รับค่า
`kube-reserved`/`eviction-hard` (ซึ่งตาม `docs/prompts/phase0.md:39-41` k3d ไม่ตั้งให้โดยปริยาย) จะล้มทันทีให้เห็น

**เรียกจาก:** `up.sh:30`  **เรียกต่อ:** `kubectl get nodes -o json` | `python3 node_report.py` (`node-report.sh:7`) → `kube_units` (`node_report.py:11`)

### `node_report.py`
| ส่วน (บรรทัด) | ทำอะไร |
|---|---|
| 15 | อ่าน JSON ของ node ทั้งหมดจาก stdin (`json.load(sys.stdin)["items"]`) |
| 16-25 | พิมพ์ตาราง ชื่อ / CPU capacity / CPU allocatable / mem capacity / mem allocatable (`:<28` = ชิดซ้ายกว้าง 28) |
| 27-31 | หา node ชื่อ `AGENT_NODE` ไม่เจอ → error, คืน 1 |
| 33-37 | แปลงค่าเป็น byte: `AGENT_MEMORY` (แบบ Docker), `AGENT_KUBE_RESERVED_MEMORY`, `AGENT_EVICTION_HARD_MEMORY`, capacity, allocatable (แบบ Kubernetes) |
| 38-48 | พิมพ์การเปรียบเทียบเป็น MiB |
| 50-57 | ตรวจ 2 ข้อ → คืน 1 ถ้ามีปัญหา |

**logic การตรวจ (50-54)**
```python
if abs((capacity - allocatable) - (reserved + eviction)) > 2**20:   # ส่วนที่ถูกหัก ≠ reserved+eviction (คลาดได้ไม่เกิน 1 MiB)
    problems.append("Capacity - Allocatable does not match kube-reserved + eviction-hard")
if allocatable >= limit:                                            # Allocatable ไม่ต่ำกว่า docker limit
    problems.append("Allocatable is not below AGENT_MEMORY")
```
เพราะ `up.sh` ใช้ `set -e` และ `node-report.sh` ใช้ `pipefail` → ถ้าคืน 1 → `make up` ล้ม

**ตัวเลขจริงจาก README (`README.md:166-171`)** ด้วยค่าเริ่มต้น:
| | MiB | มาจาก |
|---|---|---|
| AGENT_MEMORY | 6144.0 | `6g` |
| Capacity ที่ node รายงาน | 6291.5 | k3d หาร 1000 แทน 1024 → สูงไป ~2.4% |
| reserved + eviction | 600 | 400Mi + 200Mi |
| Allocatable | 5691.5 | 6291.5 − 600 |
| AGENT_MEMORY − Allocatable | 452.5 | |

### `kube_units.py` — แปลงหน่วย
| ฟังก์ชัน (บรรทัด) | รับ | คืน | วิธี |
|---|---|---|---|
| `parse_memory(quantity)` (7-14) | `"6442450Ki"`, `"256Mi"`, `"1G"`, `"1024"` | byte (int) | วนดูหน่วย `Ki Mi Gi Ti` (×1024ⁿ) แล้ว `k M G T` (×1000ⁿ); ถ้าลงท้าย `m` (milli) → หาร 1000; ไม่มีหน่วย → แปลงตรง |
| `parse_docker_memory(size)` (17-23) | `"6g"`, `"3072m"` | byte | `b k m g` ฐาน 1024 ไม่สนตัวพิมพ์ |
| `mib(num_bytes)` (26-27) | byte | MiB (float) | หาร 2²⁰ |

- ลำดับใน dict สำคัญ: `_BINARY | _DECIMAL` ทำให้ตรวจ `Mi` ก่อน `M` → `"256Mi"` ไม่ถูกตีความเป็น `M`
- **ใช้ที่:** `node_report.py:11,33-37`, `tests/test_kube_units.py` (ไม่ได้ใช้ใน `smoke.py`/`host_spec.py`)

---

## 2.7 `prom.py` — ถาม Prometheus

### หน้าที่
ตัวกลางถาม Prometheus จาก Python **โดยไม่ต้อง port-forward** — ใช้ `kubectl get --raw` ผ่าน [service proxy](00-overview.md#service-proxy) ของ API server
ใช้ได้ทั้งเป็นโปรแกรม (`python3 prom.py targets --wait N`, `python3 prom.py query 'up'`) และเป็นโมดูล (`import prom` ใน `smoke.py:17`)

**เรียกจาก:** `install-monitoring.sh:62` (โหมด targets), `smoke.py:100` (`prom.query`)

### ฟังก์ชัน
| ฟังก์ชัน (บรรทัด) | รับ | ทำ | คืน |
|---|---|---|---|
| `prom_get(path, params)` (19-37) | path ของ Prometheus API, dict พารามิเตอร์ | สร้าง URL proxy → รัน `kubectl --context ... get --raw URL` → แปลง JSON → ตรวจ `status == "success"` | ส่วน `data` ของคำตอบ; ล้ม → `RuntimeError` |
| `query(expr)` (40-42) | PromQL | GET `/api/v1/query?query=...` | list ผลลัพธ์ (instant vector) |
| `active_targets()` (45-46) | — | GET `/api/v1/targets?state=active` | list ของ target |
| `print_targets(targets)` (49-54) | list | พิมพ์ตาราง JOB / INSTANCE / HEALTH / PATH เรียงตาม job | — |
| `cmd_targets(wait)` (57-78) | วินาที | วนทุก 3 วินาทีจนกว่า target ทุกตัว `health == "up"` หรือหมดเวลา | 0 = ผ่าน, 1 = ไม่ผ่าน |
| `main()` (81-93) | argv | แยกคำสั่งย่อย `query` / `targets` ด้วย `argparse` | exit code |

**URL ที่สร้าง (บรรทัด 23):**
```
/api/v1/namespaces/monitoring/services/http:kps-prometheus:9090/proxy/api/v1/query?query=up
└────────────── ส่วนของ Kubernetes API (service proxy) ──────────────┘└── ส่วนของ Prometheus API ──┘
```
- `urlencode(params)` (25) แปลงอักขระพิเศษใน PromQL (`{`, `"`, `=`) ให้ปลอดภัยใน URL

**`cmd_targets` (57-78) ทีละขั้น:** ตั้ง deadline → ลูป: ขอ target (ถ้า error เก็บข้อความไว้, ถือว่าว่าง) → หาตัวที่ไม่ up →
ถ้ามี target และไม่มีตัวไหน down → พิมพ์ตาราง + `all N Prometheus targets are up` → คืน 0 → ถ้าหมดเวลา ออกจากลูป →
พิมพ์ error สุดท้ายหรือตารางพร้อมจำนวนที่ไม่ up → คืน 1

---

## 2.8 `build-dummy.sh` — build และ import image

### หน้าที่
สร้าง image ของ workload dummy แล้วยัดเข้า node ใน cluster และ **ตรวจซ้ำ** ว่าเข้าไปจริง (เพราะ k3d รายงานว่าสำเร็จแม้ node ไหนโหลดไม่ได้, comment 16)

**เรียกจาก:** `Makefile:37` และทางอ้อมจาก `make smoke` (`Makefile:39`)

```bash
require_cluster                                                          # 5
docker build --quiet \                                                   # 8: --quiet = พิมพ์แค่ ID ของ image (ถูกทิ้งด้วย >/dev/null)
  --build-arg "PYTHON_BASE_IMAGE=${PYTHON_BASE_IMAGE}" \                 # 9: ส่งค่าให้ ARG ใน Dockerfile
  --tag "${DUMMY_IMAGE}" \                                               # 10: ตั้งชื่อ image capstone/dummy-stress:0.1.0
  "${ROOT_DIR}/workloads/dummy" >/dev/null                               # 11: build context = โฟลเดอร์นี้
k3d image import "${DUMMY_IMAGE}" --cluster "${CLUSTER_NAME}" >/dev/null # 14: copy image จาก Docker ของเครื่องเข้า containerd ของทุก node
docker exec "${AGENT_NODE}" crictl images -o json \                      # 17: เข้าไปใน container ของ agent แล้วถามรายการ image
  | DUMMY_IMAGE="${DUMMY_IMAGE}" python3 -c '
import json, os, sys
want = os.environ["DUMMY_IMAGE"]
tags = [t for i in json.load(sys.stdin)["images"] for t in i.get("repoTags", [])]
sys.exit(0 if any(t == want or t.endswith("/" + want) for t in tags) else 1)' \
  || die "${DUMMY_IMAGE} is not present on ${AGENT_NODE} after import"   # 18-23
```
- บรรทัด 22: ยอมรับทั้งชื่อตรง ๆ และชื่อที่มี prefix registry เช่น `docker.io/capstone/dummy-stress:0.1.0` (containerd มักเติม `docker.io/` ให้)
- `DUMMY_IMAGE=... python3` = ตั้ง env var เฉพาะคำสั่งนี้

รายละเอียด Dockerfile → [ส่วนที่ 3](03-dummy.md)

---

## 2.9 `smoke.py` — smoke test

### หน้าที่
สร้าง Pod ทดสอบ 3 ตัวบน agent พร้อมกัน แต่ละตัวมี limit และพฤติกรรมที่ "รู้ผลล่วงหน้า" แล้วตรวจว่า (1) จบด้วยสถานะที่ถูก
(2) รันบน agent จริง (3) Prometheus มี metric หน่วยความจำของมัน (4) กรณี throttle — Prometheus เห็น CPU throttling จากนั้นพิมพ์สรุปและลบ Pod

**เรียกจาก:** `smoke.sh:7` (`exec python3 smoke.py`) ← `Makefile:40`
**เรียกต่อ:** `kubectl` (ผ่านฟังก์ชัน `kubectl()`), `prom.query` (`prom.py:40`)

### ข้อมูลหลัก
- `CONTAINER = "stress"` (19) — ชื่อ container ในทุก Pod
- `METRICS_WAIT_SECONDS = 90` (22) — รอ metric สูงสุด 90 วินาทีต่อการค้นหา
- `Case` (25-38) — dataclass เก็บ: ชื่อ, argument ของ stress.py, cpu/memory limit, phase/reason ที่คาด, ผล (`result`), ความล้มเหลว (`failures`); property `pod` = `smoke-<ชื่อ>`

**`CASES` (41-50) — 3 เคส**
| เคส | argument | limit | คาด | ทำไมได้ผลแบบนี้ |
|---|---|---|---|---|
| `ok` | `--mem-mb 200 --cpu-seconds 10 --hold-seconds 20` | cpu 1, mem 400Mi | `Succeeded` / `Completed` | 200 MiB < 400Mi, CPU 1 core เต็ม → ~10s CPU + 20s hold ≈ 30s |
| `oom` | `--mem-mb 512 --ramp-seconds 60` | cpu 1, mem 256Mi | `Failed` / `OOMKilled` | ค่อย ๆ ขึ้นไป 512 MiB ใน 60s → ข้าม 256Mi ราววินาทีที่ ~30 → kernel ฆ่า |
| `throttle` | `--cpu-seconds 15 --cpu-workers 1` | cpu 500m, mem 128Mi | `Succeeded` / `Completed` | ต้องการ CPU 15s แต่ได้แค่ครึ่ง core → ~30s wall และโดน throttle ตลอด |

### ฟังก์ชัน
| ฟังก์ชัน (บรรทัด) | รับ | ทำ | คืน |
|---|---|---|---|
| `kubectl(*args, stdin, check)` (53-60) | argument, ข้อความ stdin | รัน `kubectl --context $KUBE_CONTEXT ...`; ถ้า `check` และล้ม → `RuntimeError` | stdout |
| `pod_manifest(case, ns, key, value)` (63-84) | เคส + namespace + label | สร้าง dict manifest ของ Pod | dict |
| `wait_for_completion(case, ns, timeout)` (87-96) | | ถาม Pod ทุก 2 วินาที จน phase เป็น `Succeeded`/`Failed` หรือหมดเวลา | JSON ของ Pod |
| `prom_value(expr)` (99-101) | PromQL | query แล้วเอาค่าแรก | float หรือ None |
| `wait_for_series(expr, timeout)` (104-110) | | เรียก `prom_value` ทุก 3 วินาทีจนได้ค่าหรือหมดเวลา | float หรือ None |
| `evaluate(case, pod, ns, agent)` (113-159) | | ตรวจทุกเงื่อนไขของเคส ใส่ลง `case.result`/`case.failures` | — |
| `fmt(value, pattern)` (162-163) | | จัดรูปตัวเลข หรือ `-` ถ้า None | str |
| `print_summary(cases)` (166-186) | | พิมพ์ตาราง + throttling + รายการ FAIL | — |
| `main()` (189-220) | — | ควบคุมทั้งหมด | 0/1 |

### โค้ดสำคัญ 1: สร้าง Pod (`pod_manifest`, 63-84) — "การสร้าง Pod ผ่าน Kubernetes API" ในเวอร์ชันนี้
```python
resources = {"cpu": case.cpu_limit, "memory": case.memory_limit}
return {
    "apiVersion": "v1", "kind": "Pod",
    "metadata": {"name": case.pod, "namespace": namespace, "labels": {"app": "smoke"}},
    "spec": {
        "restartPolicy": "Never",                              # จบแล้วไม่รันใหม่ (งานแบตช์)
        "nodeSelector": {label_key: label_value},              # ไปเฉพาะ node ที่มี workload=experiment
        "tolerations": [{"key": label_key, "operator": "Equal",
                         "value": label_value, "effect": "NoSchedule"}],   # บัตรผ่าน taint ของ agent
        "containers": [{
            "name": CONTAINER,
            "image": os.environ["DUMMY_IMAGE"],
            "imagePullPolicy": "Never",                        # ห้ามดึงจาก registry (ใช้ที่ import ไว้)
            "args": case.args,                                 # ต่อท้าย ENTRYPOINT ของ image → python /app/stress.py <args>
            "resources": {"requests": resources, "limits": resources},   # requests == limits → QoS Guaranteed
        }],
    },
}
```
แล้ว `main` ส่งให้ API: `kubectl("apply", "-f", "-", stdin=json.dumps(manifest))` (200) — kubectl รับ JSON ได้เหมือน YAML

### โค้ดสำคัญ 2: `evaluate` (113-159)
```python
selector = f'namespace="{namespace}",pod="{case.pod}",container="{CONTAINER}"'      # 114: label สำหรับ PromQL
terminated = (status.get("containerStatuses") or [{}])[0].get("state", {}).get("terminated", {})   # 116
reason = terminated.get("reason", "?")                                              # 117: "Completed" / "OOMKilled"
node = pod["spec"].get("nodeName", "?")                                             # 118: node ที่ Pod ไปรัน
```
- 122-127: เทียบ phase, reason, node กับที่คาด → ไม่ตรงเพิ่มใน `failures`
- 129-135: อ่าน log ของ Pod บรรทัดสุดท้าย (JSON ที่ stress.py พิมพ์) → เอา `peak_memory_bytes` และ `wall_seconds`; ถ้าเคสที่ควรสำเร็จไม่มี JSON → fail
  (เคส oom โดน SIGKILL จึงไม่มี JSON — ยอมรับได้)
- 137-142: รอ metric `max_over_time(container_memory_working_set_bytes{...}[30m])` = ค่าสูงสุดในช่วง 30 นาทีที่ผ่านมา; ไม่มี → fail
- 144-159 (เฉพาะ throttle): ดึง 3 metric × 2 มุมมอง:
  - `container_cpu_cfs_throttled_periods_total` = จำนวนรอบ 100ms ที่โดนหยุด
  - `container_cpu_cfs_periods_total` = จำนวนรอบทั้งหมด
  - `container_cpu_cfs_throttled_seconds_total` = เวลาที่โดนหยุดรวม
  - มุมมอง `container` (container="stress") และ `pod` (container="" = cgroup ระดับ Pod ซึ่งอยู่นานกว่าเล็กน้อย จึงมักมีค่าสุดท้ายที่ใหม่กว่า, comment 145-147)
  - ถ้า throttled periods ของ container เป็น 0/None → fail (158-159)

### โค้ดสำคัญ 3: `main` (189-220)
```python
namespace = os.environ["EXPERIMENTS_NAMESPACE"]                         # 190
agent_node = os.environ["AGENT_NODE"]                                   # 191
label_key, label_value = os.environ["EXPERIMENT_NODE_LABEL"].split("=", 1)   # 192: "workload=experiment" → ("workload","experiment")
timeout = int(os.environ["SMOKE_POD_TIMEOUT_SECONDS"])                  # 193
kubectl("-n", namespace, "delete", "pod", *pods, "--ignore-not-found", "--wait=true")   # 196: ลบของค้างจากรอบก่อน
try:
    for case in CASES: ... kubectl("apply", ...)                        # 198-202: สร้างทั้ง 3 Pod ทันที (รันพร้อมกัน)
    for case in CASES:                                                  # 203-209: รอทีละตัวตามลำดับ แล้ว evaluate
        try: pod = wait_for_completion(...); evaluate(...)
        except RuntimeError as exc: case.failures.append(str(exc))
    print_summary(CASES)                                                # 210
finally:
    kubectl(... "delete", "pod", ..., check=False)                      # 212: ลบ Pod เสมอ แม้มี error
```

### ตัวอย่างสถานการณ์: 3 งาน (Pod) เข้ามา ส่วนนี้ทำอะไรทีละขั้น
1. วินาทีที่ 0: ลบ `smoke-ok/oom/throttle` ที่อาจค้าง → `apply` ทั้ง 3 → scheduler วางทั้ง 3 บน agent (มีแต่ agent ที่ตรง nodeSelector)
2. ทั้ง 3 รันพร้อมกันบน agent: limit รวม CPU 2.5 core, RAM 784Mi — อยู่ใน Allocatable (~5691 MiB)
3. ~วินาทีที่ 30: `smoke-oom` ใช้ RAM ข้าม 256Mi → kernel ฆ่า → phase `Failed`, reason `OOMKilled`
4. ~วินาทีที่ 30: `smoke-ok` และ `smoke-throttle` จบ → `Succeeded`
5. โปรแกรมรอ `smoke-ok` ก่อน (ลูปทุก 2s) → evaluate → ถาม Prometheus (มักได้ทันทีเพราะมี sample ระหว่างรัน)
6. รอ `smoke-oom` (จบไปแล้ว) → evaluate (ไม่มี JSON ใน log — ไม่ถือว่าผิด) → Prometheus peak ~186–198 MiB (ต่ำกว่า 256 เพราะ cAdvisor สุ่มวัดทุก ~5s ไม่ทันจับช่วงพีค, `README.md:190-196`)
7. รอ `smoke-throttle` → evaluate → ดึงตัวเลข throttling
8. พิมพ์ตาราง → `finally` ลบ Pod → คืน 0 (`smoke test passed (3/3)`)

---

## 2.10 `host-spec.sh` + `host_spec.py` — บันทึกสเปกเครื่อง

### หน้าที่
สร้างไฟล์ JSON ที่บอกว่า "ผลการทดลองนี้มาจากเครื่องแบบไหน ตั้งค่าอะไร" เพื่อไม่ให้เอาผลจากต่างสภาพแวดล้อมไปปนกัน

**เรียกจาก:** `Makefile:43`  **เรียกต่อ:** `python3 host_spec.py` ซึ่งเรียก `git`, `docker`, `k3d`, `kubectl`, `helm`

### `host-spec.sh` (7-16) — เขียนไฟล์แบบปลอดภัย
```bash
[[ $# -eq 1 ]] || die "usage: ..."              # 7: ต้องมี argument 1 ตัว ($# = จำนวน argument)
out="$1"; mkdir -p "$(dirname "${out}")"        # 8-9: สร้างโฟลเดอร์ปลายทางถ้ายังไม่มี
tmp="$(mktemp "${out}.XXXXXX")"                 # 11: ไฟล์ชั่วคราวชื่อสุ่มข้างไฟล์จริง
trap 'rm -f "${tmp}"' EXIT                      # 12: ถ้าล้มกลางทาง ลบไฟล์ชั่วคราว
python3 "${CLUSTER_DIR}/host_spec.py" > "${tmp}"   # 13
mv "${tmp}" "${out}"                            # 14: เปลี่ยนชื่อทีเดียว → ไฟล์จริงไม่เคยเป็นไฟล์ครึ่ง ๆ
trap - EXIT                                     # 15: ยกเลิก trap
```
- ⚠️ ไม่มี `require_cluster` → รันได้แม้ไม่มี cluster

### `host_spec.py`
| ฟังก์ชัน (บรรทัด) | คืน |
|---|---|
| `run(*cmd)` (22-28) | stdout (ตัดช่องว่าง) หรือ None ถ้าไม่มีคำสั่ง/ล้ม/เกิน 30s |
| `run_json(*cmd)` (31-36) | dict หรือ None |
| `cpu_model()` (39-43) | ชื่อ CPU จาก `/proc/cpuinfo` |
| `mem_total_bytes()` (46-50) | RAM จาก `/proc/meminfo` (KiB × 1024) |
| `cgroup_version()` (53-54) | 2 ถ้ามี `/sys/fs/cgroup/cgroup.controllers` ไม่งั้น 1 |
| `tool_versions()` (57-67) | dict เวอร์ชัน docker client/server, k3d, kubectl, helm, python |
| `cluster_nodes()` (70-89) | list ข้อมูล node (ชื่อ, role, เวอร์ชัน kubelet, runtime, taint, capacity, allocatable) หรือ None ถ้าต่อ cluster ไม่ได้ |
| `main()` (92-122) | พิมพ์ JSON (indent 2) |

**โครงสร้าง JSON (96-119):** `generated_at` (เวลา UTC), `git_commit`, `git_dirty` (มีไฟล์ยังไม่ commit ไหม), `host{...}` (รวม `is_wsl`),
`tools{...}`, `pinned{k3s_image, charts, python_base_image}`, `config{...}` (10 ค่าใน `RECORDED_CONFIG` บรรทัด 15-19 — **ตั้งใจไม่ใส่รหัสผ่าน**),
`cluster_running`, `nodes`

---

## 2.11 `port-forward-*.sh` — เปิดหน้าเว็บ

### หน้าที่
เปิดอุโมงค์จาก localhost เข้าหา Service ใน cluster ให้เบราว์เซอร์ (รวมถึงเบราว์เซอร์ Windows เมื่อใช้ WSL2) เข้าได้

```bash
# port-forward-grafana.sh
require_cluster                                                             # 6
log "Grafana: http://localhost:${GRAFANA_LOCAL_PORT}  (Ctrl-C to stop)"     # 8
exec kubectl --context "${KUBE_CONTEXT}" -n "${MONITORING_NAMESPACE}" port-forward \
  --address "${PORT_FORWARD_ADDRESS}" "svc/${GRAFANA_SERVICE}" "${GRAFANA_LOCAL_PORT}:80"   # 9-10
```
| ส่วน | ความหมาย |
|---|---|
| `exec` | แทนที่ bash ด้วย kubectl → Ctrl-C ไปถึง kubectl ตรง ๆ; ใช้ฟังก์ชัน `k` ไม่ได้เพราะ `exec` ต้องการโปรแกรมจริง จึงเขียน `--context` เอง |
| `-n monitoring` | namespace |
| `--address 127.0.0.1` | เปิดเฉพาะบนเครื่องตัวเอง |
| `svc/kps-grafana` | ปลายทางคือ Service (kubectl เลือก Pod ข้างหลังให้) |
| `3000:80` | port เครื่องเรา : port ของ Service |

`port-forward-prometheus.sh` เหมือนกันแต่ใช้ `svc/${PROM_SERVICE}` และ `${PROM_LOCAL_PORT}:9090`

---

## 2.12 `down.sh` — ลบทุกอย่าง

### หน้าที่
ลบ cluster และกวาดเศษที่อาจค้าง (เช่น จากการสร้างที่ล้มกลางทาง) ปลอดภัยที่จะรันซ้ำ — ถ้าไม่มีอะไรให้ลบก็แค่บอก

```bash
command -v k3d >/dev/null 2>&1 || die "k3d not found in PATH"          # 6
docker version >/dev/null 2>&1 || die "Docker Engine is not reachable" # 7
if cluster_exists; then k3d cluster delete "${CLUSTER_NAME}"; else log "... does not exist"; fi   # 9-14
filter="label=k3d.cluster=${CLUSTER_NAME}"                             # 17: k3d ติด label นี้ให้ของทุกชิ้นของ cluster
mapfile -t containers < <(docker ps -aq --filter "${filter}")          # 18: เก็บ ID container (ทั้งที่รัน/หยุด -a, แค่ ID -q) ลง array
(( ${#containers[@]} > 0 )) && docker rm -f "${containers[@]}"         # 19-22: บังคับลบ
mapfile -t volumes < <(docker volume ls -q --filter "${filter}")       # 23: volume
docker volume rm -f ...                                                # 26
docker network inspect "k3d-${CLUSTER_NAME}" && docker network rm ...  # 28-31: network ชื่อ k3d-capstone
```
- `mapfile -t arr < <(cmd)` = อ่าน output ของ cmd ทีละบรรทัดเข้า array (`<(...)` = process substitution)
- `${#arr[@]}` = จำนวนสมาชิก

---

## 2.13 `tests/` — unit test

| ไฟล์ | test | ทดสอบอะไร |
|---|---|---|
| `tests/test_kube_units.py:4-8` | `test_parse_memory` | `"6442450Ki"`, `"256Mi"`, `"1G"`, `"1024"` แปลงเป็น byte ถูก |
| `tests/test_kube_units.py:11-13` | `test_parse_docker_memory` | `"6g"`, `"3072m"` |
| `tests/test_stress_args.py:6-12` | `test_defaults` | ไม่ใส่ argument → ค่าเริ่มต้นทั้ง 5 ตัว |
| `tests/test_stress_args.py:15-27` | `test_all_arguments` | ใส่ครบ → อ่านค่าถูก |
| `tests/test_stress_args.py:30-43` | `test_invalid_arguments_are_rejected` (8 กรณี) | ค่าติดลบ, ทศนิยมใน int, `nan`, workers 0, ข้อความ, argument ไม่รู้จัก → `SystemExit(2)` |
| `tests/test_stress_args.py:46-49` | `test_peak_memory_prefers_cgroup_file` | ถ้ามีไฟล์ memory.peak ใช้ค่านั้น |
| `tests/test_stress_args.py:52-55` | `test_peak_memory_falls_back_to_getrusage` | ไม่มีไฟล์ → ใช้ getrusage |

- `import kube_units` / `import stress` ได้ตรง ๆ เพราะ `pyproject.toml:24` เพิ่ม `cluster` และ `workloads/dummy` ใน `pythonpath`
- `tmp_path` = fixture ของ pytest ให้โฟลเดอร์ชั่วคราว
- ไม่มี test สำหรับ `smoke.py`, `prom.py`, `node_report.py`, `host_spec.py`, สคริปต์ bash (ทดสอบผ่าน `make up`/`make smoke` จริงแทน)

---

## 2.14 `src/scaler/` — แพ็กเกจสำหรับอนาคต

- `src/scaler/__init__.py:1` — docstring อย่างเดียว: "placeholder; implemented in later phases"
- `src/scaler/logging.py`:
  | ส่วน (บรรทัด) | ความหมาย |
  |---|---|
  | `LOG_FORMAT` (7) | รูปแบบบรรทัด log: `เวลา ระดับ ชื่อ: ข้อความ` |
  | `DATE_FORMAT` (8) | `2026-11-08T12:00:00Z` |
  | `LEVEL_ENV_VAR = "SCALER_LOG_LEVEL"` (9) | ชื่อ env var สำหรับกำหนดระดับ |
  | `DEFAULT_LEVEL = "INFO"` (10) | ค่าเริ่มต้น |
  | `setup_logging(level)` (13-27) | ระดับจาก argument → ถ้าไม่มีใช้ `$SCALER_LOG_LEVEL` → ถ้าไม่มีใช้ INFO; เวลาเป็น UTC (`time.gmtime`, 24); เขียนลง stderr; `force=True` = ตั้งทับของเดิม |
  | `get_logger(name)` (30-31) | คืน logger ตามชื่อ |
- **ถูกเรียกจากไหน: ไม่มี** (ค้นด้วย `grep -rn "scaler\|setup_logging" --include=*.py --include=*.sh .` เจอแค่ในไฟล์ตัวเองและ `pyproject.toml:6`)

---

## 2.15 ไฟล์ตั้งค่าโปรเจกต์อื่น ๆ

**`pyproject.toml`**
| บรรทัด | ความหมาย |
|---|---|
| 1-3 | ใช้ setuptools ≥ 77 สร้างแพ็กเกจ |
| 6-11 | ชื่อ `capstone-scaler`, เวอร์ชัน `0.0.0`, ต้องการ Python ≥ 3.12, **ไม่มี dependency ตอนรัน** |
| 13-17 | กลุ่ม `[dev]`: `pytest==9.1.1`, `ruff==0.17.0` |
| 19-20 | หาแพ็กเกจใน `src/` |
| 22-25 | pytest: โฟลเดอร์ `tests`, path เพิ่ม `src`, `workloads/dummy`, `cluster`, ตัวเลือก `-ra` |
| 27-33 | ruff: บรรทัด ≤ 110, Python 3.12, ชุดกฎ `E F W I B UP SIM` |

**`.gitattributes`** — `* text=auto eol=lf` และ `*.sh text eol=lf` = เก็บไฟล์ข้อความด้วยการขึ้นบรรทัดแบบ Unix (LF) เสมอ
(ถ้าไฟล์ `.sh` มี CRLF แบบ Windows bash จะรันพัง — สำคัญเมื่อใช้ WSL)

**`.gitignore`**
| บรรทัด | ไม่ให้ git เก็บ |
|---|---|
| 1-9 | ไฟล์ของ Python: `.venv/`, `__pycache__/`, `*.pyc`, `*.egg-info/`, cache ของ pytest/ruff, `build/`, `dist/` |
| 11-13 | `runs/*` ยกเว้น `runs/.gitkeep` (เก็บโฟลเดอร์ไว้แต่ไม่เก็บผลลัพธ์) |
| 15-18 | `cluster/cluster.env` (มีรหัสผ่าน), `.env`, `*.env.local` |
| 20-22 | `docs/CODE_EXPLAINED.md`, `docs/explained/` — เอกสารชุดนี้ (เพิ่มตามคำขอเมื่อ 2026-11-08) |
| 24-26 | `workloads/*` ยกเว้น `!workloads/dummy/` — workload จริง (เช่น `checkm2`) ไม่เข้า git เก็บแค่ dummy (เพิ่มตามคำขอเมื่อ 2026-11-08) |

- `!` = ยกเว้นจากกฎก่อนหน้า; `workloads/*` (มี `*`) ทำให้ยกเว้นโฟลเดอร์ลูกได้ (ถ้าเขียน `workloads/` จะยกเว้นลูกไม่ได้)
- ตรวจแล้วด้วย `git check-ignore`: `workloads/checkm2/README.md` ถูก ignore, `workloads/dummy/stress.py` ไม่ถูก ignore

---

## อ่านต่อ (เอกสารทางการ)

- Bash reference manual: <https://www.gnu.org/software/bash/manual/bash.html>
- kubectl reference: <https://kubernetes.io/docs/reference/kubectl/> · `kubectl wait`: <https://kubernetes.io/docs/reference/kubectl/generated/kubectl_wait/>
- Accessing services via API server proxy: <https://kubernetes.io/docs/tasks/access-application-cluster/access-cluster-services/>
- Taints and tolerations: <https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/>
- Reserve compute resources (kube-reserved, eviction): <https://kubernetes.io/docs/tasks/administer-cluster/reserve-compute-resources/>
- Node-pressure eviction: <https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/>
- Pod QoS: <https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/>
- Resource management (requests/limits): <https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/>
- k3d config file: <https://k3d.io/stable/usage/configfile/> · k3d image import: <https://k3d.io/stable/usage/commands/k3d_image_import/>
- Helm upgrade: <https://helm.sh/docs/helm/helm_upgrade/>
- kube-prometheus-stack chart: <https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack>
- Prometheus HTTP API: <https://prometheus.io/docs/prometheus/latest/querying/api/> · relabeling: <https://prometheus.io/docs/prometheus/latest/configuration/configuration/#relabel_config>
- cAdvisor metrics: <https://github.com/google/cadvisor/blob/master/docs/storage/prometheus.md>
- Python argparse / subprocess / dataclasses: <https://docs.python.org/3/library/argparse.html> · <https://docs.python.org/3/library/subprocess.html> · <https://docs.python.org/3/library/dataclasses.html>
- gitignore: <https://git-scm.com/docs/gitignore> · gitattributes: <https://git-scm.com/docs/gitattributes>

---

**สรุปส่วนที่ 2:** อธิบายสคริปต์ทุกตัวใน `cluster/` (lib, check, up + k3d config, install-monitoring + values, node-report + kube_units, prom,
build-dummy, smoke, host-spec, port-forward, down), test, แพ็กเกจ `src/scaler` ที่ยังไม่ใช้ และไฟล์ตั้งค่าโปรเจกต์ พร้อม file:line และสถานการณ์ตัวอย่าง
**ส่วนต่อไป:** [ส่วนที่ 3 — workload dummy](03-dummy.md)
