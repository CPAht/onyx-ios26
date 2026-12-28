# diag20-b / diag21：GPU 停止竞态复现，第一现场收敛到 submit 返回 fence=0 + 恢复卡 hwsched_start（2026-12-28 18:05–18:17）

- 适用：`onyx` / Redmi Turbo 4 Pro / iOS 26.6.2（23G90），全部 RAM-only `fastboot boot`
- 用户态：仍为 `NativeAdrenoMetalV2.diag17.dylib`（sha256 `ffb922d337981092d1cf3891fb8f00ae6c991b29455528b2c8d30c67135c4572`），四轮未变
- `diag20` 内核：sha256 `cb5d3feeb5c34a5ed2d12a866185a80620722136c58cf91af49a758029f3f3c0`
- `diag21` 内核：sha256 `0cc8ac5e2efe5fc65398612491cb0910445d8cf8635b4b6c7020862bd38e9921`；镜像 sha256 `cdd47502557dafb8d04db2782670e13c084b735031fbf130305d4f956e3948f7`
- `diag22` 内核：sha256 `f214a267f902ae9eaae9dd115f5133db6ea62f064f82aed31c088df71c7d3b47`；镜像 sha256 `f10de926b06019d739b0ca7174252e5e0cb651b03f12ab60ecbb5982bdeec752`（已构建，待上机）
- 日志：`diag20-r54-capture-b.log`（943,031 字节，sha256 `3a917be184be58b2e0a25090d20d700e85beb33db39b66a07d2a228fe2528645`）、`diag21-r54-capture-a.log`（1,057,045 字节，sha256 `36ea448dac6c82cca04489b69c9b1aa617529a649bc88040c3bb95dacbb54bef`）

## 1. diag20-b 复现失败，并发现 `adreno8_say` 后期断流

`diag20-r54-capture-b.log` 判据：`IoKitError=109`、`Failed to allocate=639`、`Failed to allocate MTLTexture=587`、`compute bindless pool=2`、`the GPU has stopped=1`、`BO_ALLOC not-ready=16`、`wrc=0=70`、`TouchEvents=11`、`tl: split=0`、overlay 仍正常 dismiss。**上一轮 diag20-a 的干净启动没有稳定复现**，确认为竞态。

关键新事实：该日志中 `adreno8:` 开头的行在 **line 6619** 之后完全消失（全日志 9833 行），而 `IOLog`（如 `[diag18] BO_ALLOC not-ready`、`AnnibaleGPU[native]`）在 line 7891 之后仍持续输出。也就是说 diag19/diag20 埋在 `adreno8_say/printf` 里的 `[diag19] BO_FAIL`、`[diag19] GPU REPORT`、`[diag19] GPU RECOVER ABORT` 在故障发生前就已无法送达，这是此前两轮「复现了却抓不到原因」的直接原因。

## 2. diag21：给 C 侧加 IOLog 诊断桥

1. `iokit/Kernel/AnnibaleGPU.cpp`：新增 `annibale_gpu_diag21(const char *fmt, ...)`，`vsnprintf` 后走 `IOLog("AnnibaleGPU[diag21]: %s\n", line)`；`bsd/dev/adreno8/adreno8_private.h` 声明。
2. `adreno8_bo.c`：`bo_fail()` 增加 `[diag21]: BO_FAIL what=... state=... fault_bits=...`，fault_bits 非零时调用 `adreno8_smmu_fault_snapshot("BO_FAIL")`；`adreno8_bo_stop()` 首次进入时打印 `bo_stop from state=`。
3. `adreno8_memory.c`：新增 `adreno8_memory_fault_bits()`（bit0 `memory_failed`，bit1/2/3 分别为 gpu/gmu/secure space FSR 置位）；`adreno8_smmu.c` 新增只读快照 `adreno8_smmu_fault_snapshot()`（FSR/FAR/FYSNR/SCTLR）。
4. `annibale_gpu_dispatch.c`：`GPU_REPORT` 与 `RECOVER_ABORT` 同步走 `annibale_gpu_diag21`（带 `fault_bits`）。
5. `AnnibaleGPUMemory.inc` `gpuReleaseMapping()` 失败时打印 `release-mapping fail addr/size/reported/ready`；`AnnibaleGPUSubmit.inc` `fence==0` 时打印 `submit fence0 pid/reported/slot/isolated`。

## 3. diag21-a 抓到第一现场

`diag21-r54-capture-a.log` 判据：`IoKitError=38`、`Failed to allocate=30`、`Failed to allocate MTLTexture=20`、`A8-SNAP=1`、`the GPU has stopped=1`、`BO_ALLOC not-ready=16`、`wrc=0=81`、`TouchEvents=190`、`tl: split=333`。关键行（按日志顺序）：

```text
[diag19] SUBMIT FENCE0 pid=35 slot=0 ibs=1 reported=0 ready=1
AnnibaleGPU[diag21]: GPU_REPORT why=the ring is full last=1390 retired=1389 smmu_fault=1
AnnibaleGPU[diag21]: RECOVER_ABORT stage=hwsched_start enabled=1 fault_bits=0x1
[A8-SNAP] reason=wait_timeout fence=1390 done=0 last=1390 retired=1390 irqs=1392 faults=0 prog=0 sig=0 elapsed_ms=72
AnnibaleGPU[diag21]: GPU_REPORT why=wait timeout last=1390 retired=1390 smmu_fault=1
```

同一轮 `[diag21]: BO_FAIL`、`bo_stop from state`、`release-mapping fail`、`submit fence0`、`SMMU snapshot` 均为 0。

### 3.1 因果链（代码锚点 + 日志对应）

1. `[diag19] SUBMIT FENCE0 ... reported=0 ready=1`（`AnnibaleGPUNative.inc:570-575`）：`napSubmit` 调用 `annibale_gpu_submit_slot()` 返回 0，而此时 `gGPUReported=0`、`annibale_gpu_ready()=1`。
2. 返回 0 的下一行即 `annibale_gpu_report("the ring is full")`（`AnnibaleGPUNative.inc:577-579`），与 `GPU_REPORT why=the ring is full` 对应。此时 `smmu_fault=1` 说明 `adreno8_gpu_faulted()` 已为真。
3. `gGPUReported = !annibale_gpu_recover()`，恢复在 `hwsched_start` 阶段失败：`RECOVER_ABORT stage=hwsched_start enabled=1 fault_bits=0x1`（`annibale_gpu_dispatch.c:416-425`）。
4. `fault_bits=0x1` 仅 bit0：`adreno8_memory_failed=true`，三个 SMMU space 的 FSR 均未置位（否则会有 `BO_FAIL smmu` 快照）。`adreno8_memory_failed` 会在 `adreno8_hwsched_memory_failed()`（`adreno8_memory.c:494-509`，仅在 `SECURE_MODE_TRANSLATION_B` 下生效，本机正是 3b）被置位；`context_fail()`（`adreno8_context.c:140-150`）与 `adreno8_hfi_failed()`（`adreno8_hfi.c:112-118`）都会调用它。
5. 因为 `context_failed` / `memory_failed` 已置位，`adreno8_context_submit_slot()`（`adreno8_context.c:580-670`）返回 0 是自洽的；但**最先触发 `context_fail` / `memory_failed` 的具体 `what`** 仍被 `printf` 吞掉。
6. 此后 `gGPUReported=1` + `annibale_gpu_recover_abort()` 调 `adreno8_bo_stop()` 使 `bo_state=BO_FAILED`，于是 `BO_ALLOC` 一律 `kIOReturnNotReady`（`BO_ALLOC not-ready ... gGPUReported=1 ready=0 accepting=0`），`nm_v2_batch_commit failed`，overlay 之后虽 dismiss 但画面停在最后一帧。
7. `[A8-SNAP] fence=1390 done=0 last=1390 retired=1390 ... elapsed_ms=72`：fence 已 retired 却 `done=0`，与 `adreno8_context_done()` 在 `context_failed` 时直接返回 false 一致（`adreno8_context.c:337`）；该等待在 `gGPUReported` 置位后跳出循环，属于故障的**结果**而非起点。

### 3.2 为什么恢复会卡在 `hwsched_start`

`adreno8_hwsched_start()`（`adreno8_hwsched.c:136-170`）在恢复时先由 `adreno8_hwsched_reset_for_recovery()` 清 `attempted/started`、`adreno8_hfi_reset_for_recovery()` 清 `gmu_talks/hfi_tables_sent`，随后恢复流程重跑了 `step_firmware → step_gmu_start → step_queues → step_tables`。因此 `hwsched_start` 失败只可能来自：

- 前置条件：`adreno8_direct_ring || adreno8_hwsched_attempted || !adreno8_cx_ready() || !adreno8_gmu_talks || !adreno8_hfi_tables_sent || !adreno8_gpu8_keep || adreno8_gpu8_return`；
- 5 条 HFI 发送（feature ×3、14、11 preemption、11 aqe、10 START）任一失败；
- `!adreno8_clock_started()`。

前两类中的前置条件分支与 clock 分支都会调用 `adreno8_hwsched_memory_failed()`，与 `fault_bits=0x1` 吻合。

## 4. diag22：把最后两处 `printf` 盲区改成 IOLog

已编入 `mach.development.onyx-diag22`（待上机）：

- `adreno8_context.c`：`context_fail()` 打印 `context_fail what=`；`context_slot_fail()` 打印 `context_slot_fail slot/what`；`context_health()` 失败时打印 `context_health fail commands/hwsched/memory/faulted/fault_bits`。
- `adreno8_hwsched.c`：`adreno8_hwsched_start()` 前置条件失败打印 7 项布尔值，5 条 HFI 发送各自打印失败标签，`clock_started` 失败打印标签。
- `adreno8_gpu.c`：`gpu_fail()` 打印 `gpu_fail what/state`。
- `adreno8_hfi.c`：`adreno8_hfi_failed()` 打印 `hfi_failed step`。

预期下一次复现即可直接读出「`context_fail what=...`」或「`context_health fail ...`」或「`hwsched_start precondition ...`」之一，从而锁定单根因。

## 5. 备注

- 曾尝试在 `annibale_audio.c` 里调用 `qcom_usb_debug_control_start()` 以启用 USBCDC 的 SXNU1 控制通道，但确认 `qcom_usb_debug_control_take_reboot()` 在内核中**没有任何调用方**，`REBOOT` 帧不会真正重启；为不改变启动时序已撤回该调用。
- `tools/check_capture.py` 已把 `[diag19] SUBMIT FENCE0`、`[diag21]: context_fail / context_slot_fail / context_health fail / hwsched_start / gpu_fail / hfi_failed / bo_stop` 纳入零容忍判据。
- 外部网关 `api.hzapi.vip` 在 18:02–18:17 期间 `/v1/models` 正常，但 `/v1/responses` 对全部模型返回 502/503 `Service temporarily unavailable`，本轮未能取得外脑分析。
