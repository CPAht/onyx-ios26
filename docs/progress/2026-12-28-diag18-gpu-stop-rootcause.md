# diag18：825 四项真值读回 + GPU 停止根因收敛（2026-12-28 17:33–17:36）

- 适用：`onyx` / iOS 26.6.2，`diag18` RAM-only `fastboot boot`，复用 `diag17` 用户态驱动
- 内核：`out/mach.development.onyx-diag18`，sha256 `da64970cc87c001271a48e4c91cad4cbf07eb819f6fa9db72539506800dacb85`
- 镜像：`out/boot-ios26-onyx-diag18.r54.img`，sha256 `489c206bed6ae59acf7a705d3436b6f43b1ec88f42f7bd7dee4cb17c936ee255`
- 日志：`out/logs/diag18-r54-capture.log`（1,357,148 字节 / 150 秒）

## 1. 四项真值由 XNU 上电读回，全部闭环

`adreno8: diag18 A825 TRUTH` 在真机 MMIO 读回（出现 3 次，每次一致）：

```text
va_start=0x100000000 va_size=0x300000000
gmem_base=0x4000000 gmem_bytes=0x260000
uche_trap_base=0x1fffffffff000 highest_bank_bit=16
ubwc_mode=5 ubwc_swizzle=6 macrotile_mode=1
MMIO gmem=0x4000000 sp_nc=0x6 tpl1_nc=0x6 gras_nc=0x60 rb_ccu_nc=0x6 rb_cmp_nc=0
```

- `VA_START/VA_SIZE` 与 `AnnibaleGPU.cpp:73-77`（`NAP_VA_BASE=0x100000000`、`NAP_VA_TOTAL=0x300000000`、12 槽×1 GiB）以及 `adreno8_memory_private.h:16-19` 一致；
- `UBWC_SWIZZLE=6` 与 MMIO `sp_nc=0x6 / tpl1_nc=0x6 / rb_ccu_nc=0x6` 逐位一致；`MACROTILE_MODE=1` 与 `napGetDeviceInfo` 一致；
- GMEM `0x260000` / `0x04000000`、trap base、highest bank bit 与 Android 侧 KGSL UAPI 实测和 Mesa `a8xx_825` 一致。
- 代码改动：`annibale_gpu_dispatch.c` 补齐 `annibale_gpu_parameter(0x0e/0x0f)`；`adreno8_gpu.c` 在 `gpu_register_config()` 读回 MMIO 并打印一行。

## 2. GPU 死亡的因果链（推翻「16 KB 页对齐是主因」）

`AnnibaleGPU[diag18]: BO_ALLOC not-ready` 共 16 条（限流上限），全部显示：

```text
pid=242 slot=1 gGPUReported=1 ready=0 accepting=0 size=98304 align_log2=14
```

关键时序：

1. line 8320：`MiniIOMobileFramebuffer: swap 48 and later ones with surfaces the GPU never finished are not shown: the GPU has stopped; the panel keeps its last frame`（来自 `MiniIOMobileFramebuffer.cpp:788`，由 `MiniIOSurfaceGPUStopped()` = `!annibale_gpu_ready() || gGPUReported` 触发）
2. line 8336 起：`BO_ALLOC not-ready ... gGPUReported=1 ready=0 accepting=0`；`accepting=0` 说明 `adreno8_bo_enabled()==false`（`bo_state=BO_FAILED`）
3. line 8361：`[A8-SNAP] reason=wait_timeout fence=377 done=0 last=378 retired=378 irqs=378 faults=0 prog=0 sig=0 elapsed_ms=633`
4. 之后 `wrc=0` 仅剩 pid 126 的 `fence=175 / ms=0.00 / draws=0` 空 fence；`backboardd` 持续 `Failed to allocate MTLTexture` / `Failed to allocate 1216x2624 surface texture`

**结论**：`diag17` 的 `newTextureWithDescriptor -> nil`、`IoKitError { method: 2, -536870184 }`、BootUI 不退出并非纹理页对齐问题，而是**内核先判定 GPU 停止（`gGPUReported=1` + `bo_state=BO_FAILED`），随之所有 BO_ALLOC/BO_MAP/SUBMIT 被 `kIOReturnNotReady` 拒绝**；`diag17` 修复的 `method: 3` 纹理错误已确实消失。

## 3. diag19 的定位改动

为区分「fence 等待超时触发恢复」与「submit fence=0 / bo health check 触发恢复」，并定位恢复失败的具体阶段，在 `adreno8_bo.c`、`annibale_gpu_dispatch.c`、`AnnibaleGPUNative.inc` 增加限流 `IOLog`：

- `[diag19] BO_FAIL what=...`
- `[diag19] GPU REPORT why=... last=... retired=... smmu_fault=...`
- `[diag19] SUBMIT FENCE0 pid=... slot=... ibs=...`
- `[diag19] GPU RECOVER ABORT stage=... enabled=...`（stage 细分到 12 个恢复步骤）

已知 `IOLog` 在 USBCDC 可靠送达，而部分 `adreno8_say/printf` 输出在后期会丢失，故本轮诊断统一走 `IOLog`。
