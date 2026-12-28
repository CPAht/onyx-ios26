# 2026-12-29 上机：diag27 A/B 与 B2/B3 外设批（RAM-only）

> 设备：Redmi Turbo 4 Pro / onyx（ADB `8b882c23`），`fastboot boot` RAM-only，不写分区。
> 抓取：`tools/capture_boot.py` 监听 `/dev/cu.usbmodem*`，各 150 s；判据：`tools/check_capture.py`。
> 结论先行：**diag27 的 `adreno8_tlbiva=0` 消除了 SMMU 写权限故障但触发 `unmap range` BO 故障（仍 FAIL）；diag29/diag30 GPU 判据 PASS；B2 背光与 B3 AW8697 的外设判据本轮均未取得日志证据，不得记为已通过。**

## 1. 镜像与日志

| 轮次 | 镜像 | sha256 | 日志（主线 out/logs/） | 字节 |
|---|---|---|---|---:|
| diag27 A/B | `boot-ios26-onyx-diag27-tlbiva0.r54.img` | `9154f5739deb4b69aeb3a93d2344e56feac599a00f438a03a6cbdd41dd81cce5` | `diag27-r54-capture-20261229.log` | 1,110,206 |
| diag28（B2） | `boot-ios26-onyx-diag28.r54.img` | `4e07354b05a59b549db6fdc2cac40547ff981c3b47d1c62abe5a63b2ea0f8741` | `diag28-r54-capture-20261229.log` | 915,866 |
| diag29（B3-1） | `boot-ios26-onyx-diag29.r54.img` | `eb76e538e4d88b888e528a79672b862529bb903886b9d5d001b8cde4beebf9c9` | `diag29-r54-capture-20261229.log` | 829,041 |
| diag30（B3-2） | `boot-ios26-onyx-diag30.r54.img` | `805096110e5e0fcea9cf5e6bf120a3154a117f1f4d147f1ba5bf37679ce5529a` | `diag30-r54-capture-20261229.log` | 851,733 |

镜像均位于 `/Users/ht/Doubao/chats/2026-12-23/new-chat-21/turbo4pro-ios26/out/`，sha256 与 12-28 各 progress 文档记录逐项一致，未重建内核。

## 2. diag27 A/B：H1 成立，但不是唯一根因

对照 `diag26-r54-capture-a.log`（1,376,473 B，FAIL）与本轮 `diag27`（cmdline 仅新增 `adreno8_tlbiva=0`，已由日志 boot-args 核实）：

| 判据 | diag26 | diag27 |
|---|---:|---:|
| `diag21 SMMU snapshot` | 1 | **0** |
| `diag21 hfi_failed` | 3 | **0** |
| `diag21 gpu_fail` / `hwsched_start fail` | 1 / 1 | **0 / 0** |
| `diag21 GPU_REPORT` / `RECOVER_ABORT` | 2 / 1 | **0 / 0** |
| `diag21 fault describe` / `pte now` | 9 / 1 | **0 / 0** |
| `IoKitError` / `Failed to allocate` | 149 / 3596 | 179 / 251 |
| `compute bindless pool` | 0 | 118 |
| `GPU has stopped` / `BO_ALLOC not-ready` | 1 / 16 | 1 / 16 |
| `diag21 BO_FAIL` / `bo_stop` / `release-mapping fail` | 2 / 1 / 0 | 1 / 1 / 1 |
| `TouchEvents` / `tl: split` | 16 / 0 | 207 / 480 |
| `wrc=0` / `diag18 A825 TRUTH` | 70 / 3 | 71 / 3 |

- **结论**：整上下文 ASID 失效（`adreno8_tlbiva=0`）**清除了 diag26 的 SMMU 写权限故障链**（FSR=0x8 / FSYNR0=0x50013 / `hfi_failed step=23` / `hwsched_start hfi 14` 全消失），强支持 H1「VA 复用后旧 RO TLB 项未被逐页 `TLBIVA` 失效清掉」。
- **但未 PASS**：残余故障变为 `AnnibaleGPU[diag21]: BO_FAIL what=unmap range state=1 fault_bits=0` → `bo_stop from state=1` → `release-mapping fail addr=0 size=1490944 reported=0 ready=0` → `gGPUReported=1` 与 `BO_ALLOC not-ready=16`、`the GPU has stopped=1`。即 `adreno8_tlbiva=0` 不是可用修复，只把故障从 SMMU PF 转移为 BO unmap range 故障。GPU 仍维持冻结。

## 3. diag28–30 外设批

| 轮次 | check_capture 判据 | 关键 GPU 计数 | 外设判据 |
|---|---|---|---|
| diag28（B2 背光真值） | **FAIL** | `BO_FAIL what=unmap range state=1 fault_bits=0`、`IoKitError`、`Failed to allocate` 非零；`wrc=0` 85 | `dcs:` 0 条 → 背光真值未获得上机证据 |
| diag29（B3 AW8697 阶段1） | **PASS** | 零容忍项全 0；`wrc=0` 79、`diag18 A825 TRUTH` 3、BootUI dismiss 1/1/1、`TouchEvents` 63 | `aw8697:` 0 条 → 未获得上机证据 |
| diag30（B3 AW8697 阶段2） | **PASS** | 零容忍项全 0；`wrc=0` 81、`diag18 A825 TRUTH` 3、BootUI dismiss 1/1/1、`TouchEvents` 74 | `aw8697:` / `audio_plugin_actuator` 0 条 → 未获得上机证据 |

diag29/diag30 的 PASS 仅表示 **GPU / Metal / BootUI 判据通过**，不表示背光或震动外设通过。

## 4. 为什么外设日志为空（代码级解释，不是推测驱动成功）

- `annibale_audio.c:537` 的 `annibale_aw8697_init()` 位于 `annibale_audio.c:541` 的 `annibale_usb_debug_init()` **之前**。所以 AW8697 的 `printf("aw8697: ...")` 发生在 USBCDC 枚举之前，不会被 `capture_boot.py` 的串口抓取捕获。`strings` 已确认 `mach.development.onyx-diag29` 含阶段1 字符串（`aw8697: /dev/onyx-haptic ready ...`）、`mach.development.onyx-diag30` 含阶段2 字符串（`aw8697: /dev/annibale-haptic (48 kHz PCM) and /dev/onyx-haptic (gain byte) ready`、`stream play/stop`），即源码确实编入内核，但**运行态 probe 结果未知**。
- `MiniFramebufferDCS.inc` 的 `dcs:` 日志在 `dcs_test()`/`dcs_run()` 中发出（默认 `fb_dcs=4`）。diag26 有 13 条 `51 xx xx` 写，diag28–30 为 0 条；同 cmdline 下差异不来自 boot-arg，原因待单独定位。**不能据此宣称 `0x0f..0x3fff` 量程已上机生效**。
- `sxnu_control.py REBOOT` 在 diag27 后 HELLO 无应答；各轮靠 `annibale_auto_reboot=300` 回 Android（diag29 端口消失、diag30 后由用户手动进入 fastboot）。控制通道在 diag27 日志中虽出现 `control enabled=1`，但本轮未能用其发帧，仍待查。

## 5. 下一步（按证据排序）

1. 若要继续 GPU：以 `BO_FAIL what=unmap range` 为新根因查 `adreno8_bo.c` / `annibale_gpu` 的 unmap range 路径；不要再把 `adreno8_tlbiva=0` 当修复。
2. 若要验收 B3 AW8697：把 probe 状态日志移到 USBCDC 之后，或用控制通道 `SHELL` 检查 `/dev/onyx-haptic`、`/dev/annibale-haptic` 与 `aw8697` sysctl，再单变量复跑 diag29/30。
3. 若要验收 B2 背光：先查明 `dcs:` 日志在 diag28–30 消失的原因，再复跑并核对 `51 3f ff` / `51 00 0f`。
4. 设备状态：diag30 抓取结束后 ADB/fastboot 均未列出设备，若仍停在 loader/XNU Debug，物理重启即可回 Android。
