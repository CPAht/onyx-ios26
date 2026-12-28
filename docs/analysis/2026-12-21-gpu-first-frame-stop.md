# Phase 2 — GPU 首帧止损点执行报告

日期：2026-12-17
目标：在把 onyx（SM8735 / Adreno 825）的 GPU 接到 XNU 12377 之前，先立起可离线判定的"首帧止损点"——
明确什么算首帧成功、哪几项会让首帧必然失败、逐项修到 GO 才允许上真机。

> 边界：本刀仍**不产出可刷成品**。GPU 驱动主体（K90 的 14 模块骨架）本就存在，
> 本刀处理的是"让它能在 onyx 上真正跑到首帧判据"的接线与前置条件，并把判定标准固化成可复跑工具。

---

## 一、什么是"首帧"（止损判据的唯一锚点）

两版 GPU 代码里有一个**完全相同、可离线核对**的硬信号——让 GPU 执行一条 `CP_MEM_WRITE`，
把 magic word `0x600dc0de` 写进 scratch 页，再由 CPU 读回比对：

| 版本 | 函数 | 判据 |
|---|---|---|
| defixoff 8796（onyx 真机跑通） | `step_core_commands()`，`hakios.onyx_adreno.c:2741-2767` | `scratch[0] == 0x600dc0de` 才 `done=21` → `gpu_kept=true` → `HakiosGPUStart()` |
| K90 12377（母本） | `adreno8_gpu_scratch_test()`，`adreno8_gpu.c:861-884` | `data[0] == 0x600dc0de` 且全页其余为 0、`gpu_status_ok()` → `gpu_state=GPU_TESTED`（step 20） |

**止损定义**：GPU 首帧成功 = 内核日志出现 scratch 回读 `0x600dc0de`（即 K90 step 20 completed）。
在此之前的任何一步失败，都应该停在该 step 做逐项排查，不往下推进触摸/显示服务。
这是比"屏幕亮了"更早、更可判定的止损信号——屏幕亮还依赖 fb/GOP/panel，变量太多；scratch 回读只依赖 GPU 本身。

### 首帧分级（从早到晚，逐级止损）

| 级别 | 信号（内核日志关键字） | 含义 | 失败处置 |
|---|---|---|---|
| L0 | `adreno8: 1: ... 20: completed` | step 序列在跑 | 若 `未传 adreno8=N → 早退`：查 G1 |
| L1 | `adreno8: 10: gen80000 GMU firmware` 不报 missing | 固件加载成功 | 报 missing → 查 G2（固件名/别名） |
| L2 | step 14 `Prepare GPU buffers ... start HWSCHED` 完成 | GMU 起来、SMMU 映射好 | 失败 → GMU/SMMU 初始化，按 defixoff step 序列逐条比 |
| L3 | `adreno8: GPU CP wrote 0x600dc0de to scratch` | **首帧止损点达成（GO）** | 未出现 → 停在这里，禁止往下做触摸 |
| L4 | step 23 `publish the AnnibaleGPU service` | GPU 服务发布，可画图 | 需把 `adreno8=20` 上调到 `adreno8=23` |

---

## 二、离线止损验证：7 项检查

工具：`onyx/verify/verify_gpu_firstframe.py`（纯 Python，从源码/配置/DTB 实时抽事实，非硬编码结论）。

```bash
cd <workspace>
python3 turbo4pro-port/onyx/verify/verify_gpu_firstframe.py
# 退出码 0 = GO；1 = 存在 FAIL（止损）
```

### 首次运行（K90 母本现状）：**NO-GO — 2 项硬 FAIL**

| 检查 | 结论 | 要点 |
|---|---|---|
| G0 首帧判据锚点 | ✅ PASS | 两版都有 `0x600dc0de` scratch 判据 |
| **G1 GPU boot-arg 门控** | ❌ **FAIL** | onyx.conf 写 `gpu=1`（defixoff 8796 自动启动语义），但 K90 12377 只解析 `adreno8=N`（`adreno8.c:384` 未传即早退）→ `gpu=1` 被忽略，GPU 一步都不跑 |
| **G2 GMU 固件名** | ❌ **FAIL** | 真机 DTB `qcom,gpu-model=Adreno825`（gen8_6_0），defixoff 读 `gen80600_gmu.bin`；K90 `adreno8_gmu.c:331` 读 `gen80000_gmu.bin`（830/gen8.0.0 遗留名）→ step 10 找不到固件失败 |
| G3 辅助固件 blob 名 | ✅ PASS | `gen80000_sqe.fw` / `gen80000_aqe.fw` / `gen80000_zap.mbn` 两版一致 |
| G4 GPU 基址 | ✅ PASS | K90 `adreno8_gpu base=0x3d00000`，与 onyx 真机 DTB 及 Phase 0 一致 |
| G5 首帧步骤覆盖 | ✅ PASS | defixoff 22 步 / K90 22 步，fuses→gmu fw→gmu start→zap→scratch→service 链完整 |
| G6 speed 参数名 | ✅ PASS | （配置修复后）无残留 defixoff 语义参数 |

### 修复后：**GO — 7 PASS**（已实测闭环）

- G1：改 `onyx.conf` BOOTARGS，`gpu=1` → `adreno8=20 adreno8_keep=1`，`adreno_speed=11` 删除（K90 认 `adreno8_speed`，先用默认档跑首帧）。
- G2：产出补丁 `onyx/phase2-gpu-firmware-alias.patch`，给 `adreno8_image_file()` 加 `gen80600_gmu.bin` 回落（只在主名缺失时尝试，K90 母本行为不变）。
- 验证：补丁 `git apply --check` PASS；隔离编译新增代码块零警告、运行 PASS；
  验证器 `--gmu-src <应用补丁的文件>` 复跑 → GO（7 PASS）。

---

## 三、逐 step 差异对照（8796 真机 22 步 ↔ 12377 母本 23 步）

两个 step 数组都是"顺序执行、首步失败即停"，但语义分组不同：defixoff 是 22 步单文件，
K90 注释里写 23 步（`each[]` 抽取到 22 个函数，第 23 步 service 由 `adreno8_step_service` 承担）。

| # | defixoff (onyx 8796) | K90 (12377) | 对首帧的意义 | 处理 |
|---|---|---|---|---|
| 1 | step_outside | adreno8_step_outside | 环境/QFPROM | ✅ 同名 |
| 2 | **step_fuses** | （并入 K90 step1/4 注释） | qfprom speed_bin | ⚠️ K90 把 fuses 读放进 step1（`QFPROM speed_bin`），需在真机日志确认确实读到，非缺失 |
| 3 | step_gpucc | adreno8_step_gpucc | GPUCC | ✅ |
| 4 | step_cx_power | adreno8_step_cx_power | CX 电 | ✅ |
| 5 | step_clocks | adreno8_step_cx_awake + step_clocks | clock/RSCC | 🟡 顺序微调：K90 多一步 cx_awake |
| 6 | step_first_words | adreno8_step_first_words | 首字读 | ✅ |
| 7 | step_rscc | （并入 K90 step4 注释） | RSCC 读 | ⚠️ 同上，K90 在 step4 注释里含 RSCC |
| 8 | step_smmu / 9 step_smmu_context | adreno8_step_smmu_read | SMMU | 🟡 K90 合并为单步 |
| 10 | step_gmu_memory | adreno8_step_gmu_memory | GMU 内存 | ✅ |
| 11 | step_trustzone | （分散在 step18 zap） | SCM/TZ | 🟡 顺序不同，K90 把 zap 认证放后段 |
| 12 | step_zap_signature | adreno8_step_firmware(部分) | zap 签名 | 🟡 送 TZ 时机不同 |
| 13 | step_gmu_space | adreno8_step_gmu_space | GMU SMMU 空间 | ✅ |
| 14 | step_gmu_firmware | adreno8_step_firmware | **GMU 固件** | 🔴 **G2 固件名分裂，本刀已修（别名补丁）** |
| 15 | step_gmu_start | adreno8_step_gmu_start | GMU 启动 | ✅ |
| 16 | step_gmu_queues | adreno8_step_queues | HFI 队列 | ✅ |
| 17 | step_core_power | adreno8_step_tables + step_core_start | core 上电 | 🟡 K90 多 perf/bw tables 步 |
| 18 | step_core_space | adreno8_gpu_prepare(step14 内) | sqe/aqe/scratch | ✅ 固件名一致 |
| 19 | step_zap_load | adreno8_step_zap | PAS 13 zap | ✅ 同名固件 |
| 20 | step_core_start | adreno8_step_gx_power/memory_verify/cp_init | core start | 🟡 细化 |
| 21 | **step_core_commands (0x600dc0de)** | **adreno8_gpu_scratch_test (0x600dc0de)** | **首帧判据** | ✅ **统一锚点** |
| 22 | step_gpu_submit | adreno8_context_test | 命令提交自检 | 🟡 语义相近 |
| — | （keep 在 init 尾部判断） | **adreno8_step_service** (step23) | 发布 GPU 服务 | 🟡 K90 更显式：`adreno8=23` 才发布 |

**结论**：真正阻塞首帧的只有 G2 一处固件名；其余都是顺序/分组差异，不改变"能不能算出首帧"，
只需在真机日志里按 L0→L4 逐级对照。fuses/RSCC 虽在 defixoff 是独立 step、K90 是合并进 step1/4，
但 K90 注释明确读 QFPROM/RSCC，**不是缺失**，不必补写。

---

## 四、交付物

| 文件 | 用途 |
|---|---|
| `phase2-GPU首帧止损点报告.md` | 本报告 |
| `onyx/verify/verify_gpu_firstframe.py` | 7 项离线止损验证器（母本 NO-GO / 补丁后 GO，已实测） |
| `onyx/phase2-gpu-firmware-alias.patch` | GMU 固件名别名补丁（`git apply -p1`，含参数化验证 `--gmu-src`） |
| `onyx/onyx.conf` | 已修 GPU bootargs：`adreno8=20 adreno8_keep=1`，删 defixoff 语义参数 |

---

## 五、上真机前的剩余前置（不阻塞本刀的 GO 判定，但阻塞实际首帧）

1. **固件 blob 提取**：4 个 GPU blob（`gen80600_gmu.bin` / `gen80000_sqe.fw` / `gen80000_aqe.fw` / `gen80000_zap.mbn`）
   需从官方包的 `super.img` 提取到 `fw-gpu/`。本机无 `lpunpack/simg2img`，需在 Linux 上跑。
   当前 `firmware-extract/` 只有 DTB，无任何 blob——这是实际首帧的硬前置。
2. **补丁应用顺序**：先 `phase1-8core-topology.patch`（xnuloader 根，`git apply -p1`），
   再 `phase2-gpu-firmware-alias.patch`（内核树 xnu/files 覆盖层，`git apply -p1`）。
3. **首帧现场操作**：先用 `adreno8=20 adreno8_keep=1` 跑到 L3（scratch 回读）；
   确认后再改 `adreno8=23` 到 L4（发布服务）。每级失败对照第一节的分级表停在此级排查。
4. **两处运行期确认**：`fb_base`（需 UEFI GOP 日志）、speed 档位上限（`adreno8_speed` 先用默认，勿照搬 11）。

## 六、边界

- 本刀把"首帧止损点"从概念变成**可离线判定 + 可复跑**的工程关卡，并修掉两个会导致首帧必然失败的配置/固件名问题。
- 主板级 GPU 初始化是否真能在 onyx 上跑通，**仍以真机 L3 scratch 回读为准**；本刀不给"一定能出首帧"的结论。
- 若 L3 失败，按 defixoff 22 步逐条对 K90 对应 step 做寄存器级 diff（尤其 GMU/RPMh/TrustZone 投票序列），
  不要越过止损点去做触摸或显示服务。
