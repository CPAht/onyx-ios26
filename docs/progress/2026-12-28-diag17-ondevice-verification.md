# diag17 真机验收与根因收敛（2026-12-28 17:24–17:27）

- 适用：`onyx` / Redmi Turbo 4 Pro / iOS 26.6.2，`diag17` RAM-only `fastboot boot`
- 镜像：`out/boot-ios26-onyx-diag17.r54.img`，sha256 `d7f2318a7a0cdec7431d5c5b5e4aa2ffb728c16cb77ee33e6f5b6e8ec4dddcf7`
- 日志：`out/logs/diag17-r54-capture.log`（1,207,356 字节，180 秒 USBCDC）
- 结论：**diag17 已修掉旧纹理错误与 DRAW-SKIP，但暴露新的内核门禁错误 `BO_ALLOC / kIOReturnNotReady`；同时确认最后四个 825 寄存器真值已在内核源码与 `napGetDeviceInfo` 中落地。**

## 1. 六项判据逐条结果

| 判据 | diag16 | diag17 实测 | 结论 |
|---|---|---|---|
| `newTextureWithDescriptor: -> nil` | 200 | **3**（另有 2 条 `newLinearTextureWithDescriptor: -> nil`） | 显著下降，但非零，未达标 |
| `IoKitError` | 200（`method: 3, -536870206`） | **134**，全部为 `method: 2, status: -536870184` | 错误码迁移，未达标 |
| `DRAW-SKIP` / `DRAW-SKIP-IDX` | 137 | **0** | ✅ 已清零 |
| `Sustaining the boot overlay: pid N` | 持续 | **4**（pid 27 → 266 → 274，BootUI 仍在） | ❌ 未退出 |
| `wait_timeout` / `SMMU fault` | 0 / 0 | **1 / 0**（line 7310 `A8-SNAP reason=wait_timeout fence=141 done=0 last=141 retired=141`） | 无 SMMU fault；一次 fence 轮询超时 |
| `wrc=0` | 3 | **69**（pid 35/27/230/243 等） | ✅ GPU 命令流仍在执行 |

## 2. 新根因：`BO_ALLOC` 返回 `kIOReturnNotReady`

典型行（日志 line 7488 起，pid 128 = `cameracaptured`）：

```text
[NM-V2 pid=128] newLinearTextureWithDescriptor: -> nil (... detail=allocate_or_import failed:
    IoKitError { method: 2, status: -536870184 } ...)
[NM-V2 pid=128] submit #2 rc=-2 fence=0 draws=0 ... detail=submit_ibs failed:
    IoKitError { method: 2, status: -536870184 }
```

- `method: 2` = `method::BO_ALLOC`（`native-metal-onyx/rust/backend-xnu-adreno/src/abi.rs:30`）
- `-536870184` = `0xE00002D8` = `kIOReturnNotReady`（`xnu-12377.121.6/iokit/IOKit/IOReturn.h:171`）
- 唯一对应内核路径：`iokit/Kernel/AnnibaleGPUNative.inc:306-309`
  `if (gGPUReported || !annibale_gpu_ready()) { ... return kIOReturnNotReady; }`
- 静态排查未见 `adreno8: external BO health check failed` 或 `adreno8: GPU recovery completed; submissions resumed`；且 line 7528 之后仍有 `bo import` 成功，故需内核态一次性诊断输出区分 `gGPUReported` 与 `annibale_gpu_ready()` 哪一项触发。

## 3. 最后四个 825 寄存器真值（源码与运行时双向确认，不需要再猜）

真实内核源码 `xnu/files/iokit/Kernel/AnnibaleGPUNative.inc:236-254` 的 `napGetDeviceInfo` 已将四项真值返回到用户态，且与 `adreno8_gpu.c:467-492`、`adreno8_memory_private.h:12-19`、`AnnibaleGPU.cpp:73-77` 一致：

| 项 | 真值 | 依据 |
|---|---|---|
| `VA_START` | `0x100000000 + slot × 0x40000000`（per-client 1 GiB 槽，共 12 槽 / 12 GiB 窗口） | `AnnibaleGPU.cpp:73-77`、`AnnibaleGPUNative.inc:247` |
| `VA_SIZE` | `0x40000000`（1 GiB/客户端）；全局 BO 窗口 `[0x100000000, 0x400000000)` = 12 GiB | `AnnibaleGPUNative.inc:248`、`adreno8_memory_private.h:16-19` |
| `UBWC_SWIZZLE` | `6` | `adreno8_gpu.c:484-488` `GEN8_SP_NC_MODE_CNTL=6`、`GEN8_RB_CCU_NC_MODE_CNTL=6`、`GEN8_TPL1_NC_MODE_CNTL=6` |
| `MACROTILE_MODE` | `1` | `AnnibaleGPUNative.inc:251`、`native-metal-onyx/schema/rust/src/resource.rs:36` |

另：Android 侧 KGSL UAPI 实测 `GMEM=0x260000`(2432 KiB)、`GMEM_BASE=0x04000000`、`UCHE_TRAP_BASE=0x1fffffffff000`、`HIGHEST_BANK_BIT=16`、`UBWC_MODE=5`、`MIN_ACCESS_LENGTH=32`、`CHIP_ID=0x44030000`，与内核和 Mesa 26.2.5 `a8xx_825` 闭环。

## 4. diag18 内核诊断改动（同轮合并，一次上机结案）

1. `xnu/files/bsd/dev/annibale/annibale_gpu_dispatch.c`：`annibale_gpu_parameter()` 补齐 `0x0e = VA_START`、`0x0f = VA_SIZE`。
2. `xnu/files/bsd/dev/adreno8/adreno8_gpu.c`：`gpu_register_config()` 读回 `GEN8_UCHE_CCHE_GC_GMEM_RANGE_MIN_LO/HI`、`GEN8_SP_NC_MODE_CNTL`、`GEN8_TPL1_NC_MODE_CNTL`、`GEN8_GRAS_NC_MODE_CNTL`、`GEN8_RB_CCU_NC_MODE_CNTL`、`GEN8_RB_CMP_NC_MODE_CNTL`，打印 `diag18 A825 TRUTH` 一行。
3. `xnu/files/iokit/Kernel/AnnibaleGPUNative.inc`：`napBoAlloc` 门前增加限流 16 条的 `[diag18] BO_ALLOC not-ready` 日志（pid / slot / gGPUReported / ready / accepting / size / align_log2）。

验证目标：上机后 `diag18 A825 TRUTH` 与上述真值逐项一致；`BO_ALLOC not-ready` 指明具体门控来源，据此做单根因修复。
