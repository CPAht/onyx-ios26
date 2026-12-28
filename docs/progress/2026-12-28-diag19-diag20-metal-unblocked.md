# diag19 / diag20：Metal 纹理链路解封、BootUI 退出与真机复验（2026-12-28 17:39–17:55）

- 适用：`onyx` / Redmi Turbo 4 Pro / iOS 26.6.2（23G90），全部为 RAM-only `fastboot boot`，不写分区
- 用户态：`NativeAdrenoMetalV2.diag17.dylib`（sha256 `ffb922d337981092d1cf3891fb8f00ae6c991b29455528b2c8d30c67135c4572`）+ `root26-helper-onyx-fw-diag17.apfs`（sha256 `ea81bba475acadc05d5401cd3dda49a15ae39373a662bf489902d5a88fc5d2fb`）未变
- `diag19` 内核：`mach.development.onyx-diag19` sha256 `cb6286a7e16aad62a2a731b07d38f96733acf7c0b3c29fece4a940db735822c9`；镜像 `boot-ios26-onyx-diag19.r54.img` sha256 `ba8ea7678e66c267c76d3c93e0a8edbdfe960c75eaa7fd8b8eb8a911363eac3b`
- `diag20` 内核：`mach.development.onyx-diag20` sha256 `cb5d3feeb5c34a5ed2d12a866185a80620722136c58cf91af49a758029f3f3c0`；镜像 `boot-ios26-onyx-diag20.r54.img` sha256 `4270e92bbe9bbb032467492dcec0ddd3d332203230d49ce376bd5e72ae92af66`
- 日志：`out/logs/diag17-r54-capture.log`、`diag18-r54-capture.log`、`diag19-r54-capture.log`、`diag20-r54-capture-a.log`（均在豆包本地主线 `turbo4pro-ios26/out/logs/`）

## 1. 四轮真机判据对照（全部为 USBCDC 原始计数）

| 判据 | diag17 | diag18 | diag19 | diag20-a |
|---|---:|---:|---:|---:|
| `IoKitError` | 135 | 74 | **0** | **0** |
| `Failed to allocate`（总） | 1683 | 3343 | **0** | **0** |
| `Failed to allocate MTLTexture` | 418 | 2480 | **0** | **0** |
| `Failed to allocate 1216x2624 surface texture` | 32 | 752 | **0** | **0** |
| `failed to allocate compute bindless pool` | 0 | 769 | **0** | **0** |
| `[A8-SNAP] reason=wait_timeout` | 1 | 1 | **0** | **0** |
| `the GPU has stopped` | 1 | 1 | **0** | **0** |
| `BO_ALLOC not-ready` | 0 | 16 | **0** | **0** |
| `wrc=0` fence | 69 | 90 | 69 | 81 |
| `SMMU fault` / `DRAW-SKIP` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| `[TouchEvents]` 行 | 56 | 19 | **372** | 131 |
| `tl: split` 行 | 43 | 23 | **714** | 255 |
| `removeOverlayWithAnimationSettings` | 1 | 1 | 1 | 1 |
| `Dismissing overlay: didFinishFirstBoot` | 1 | 1 | 1 | 1 |
| `Dismissing overlay: shell launched` | 1 | 1 | 1 | 1 |
| `Sustaining the boot overlay`（瞬时保持 tick） | 4 | 2 | 2 | 2 |

### 1.1 对上一轮解读的订正

`Sustaining the boot overlay: pid 27/243` 不是「覆盖层一直没退出」，而是 backboardd 在 SpringBoard 切换期间对 interstitial 覆盖层的**瞬时保持计数**；真正判据是后续是否出现 `removeOverlayWithAnimationSettings` / `didFinishFirstBoot` / `shell launched`。四轮均出现这三条，说明 overlay 实际都会 dismiss；diag17/18/19/20 的差别在于 **dismiss 之后能否持续拿到可用的 Metal 帧与纹理**：

- diag17/18：overlay dismiss 后 `backboardd` 持续刷 `Failed to allocate ...`，GPU `wait_timeout` + BO 门禁拒绝；
- diag19/20：overlay dismiss 后无一次分配失败，`TouchEvents` 与 `tl: split` 持续出现，说明 SpringBoard + backboardd 已进入可交互主屏状态。

diag19 关键时序（原始日志）：
```text
13:00:45.125 [BootUI] systemShellChangedWithPrimary: SpringBoard.27
13:00:57.415 [BootUI] Sustaining the boot overlay: pid 27
13:01:17.435 [BootUI] Sustaining the boot overlay: pid 243
13:01:49.478 [BootUI] removeOverlayWithAnimationSettings: Removing the overlay
13:01:49.478 [RenderOverlay] Dismissing render overlay ... AppleLogo
13:01:49.919 [BootUI] updateOverlay: Dismissing overlay: didFinishFirstBoot
13:01:49.919 [BootUI] updateOverlay: Dismissing overlay: shell launched (SpringBoard.243 ...)
... 13:02:43 [TouchEvents] contact 9 presence: touching / Touch entered
... tl: split n 740 type 2 ok 1 ... kr 0/0/0
```

`diag20-a` 同样出现 `removeOverlayWithAnimationSettings=1`、`didFinishFirstBoot=1`、`shell launched=1`，且 0 次分配失败、81 次 `wrc=0`。**连续两轮不同内核构建都复现了干净启动**，说明 diag17/18 的 GPU 停止/BO 拒绝不是稳定复现的确定性故障，而与启动时序或硬件初始化竞态相关。

## 2. 四项 825 寄存器真值在 diag20 仍闭环

`adreno8: diag18 A825 TRUTH` 在 diag20 出现 3 次且完全一致：
```text
va_start=0x100000000 va_size=0x300000000
gmem_base=0x4000000 gmem_bytes=0x260000
uche_trap_base=0x1fffffffff000 highest_bank_bit=16
ubwc_mode=5 ubwc_swizzle=6 macrotile_mode=1
MMIO gmem=0x4000000 sp_nc=0x6 tpl1_nc=0x6 gras_nc=0x60 rb_ccu_nc=0x6 rb_cmp_nc=0
```

## 3. diag20 的精确埋点（只影响失败分支）

`xnu/files/bsd/dev/adreno8/adreno8_bo.c` 的 `adreno8_bo_ready()` 把原来笼统的 `bo_fail("health check")` 按**原有短路顺序**拆成 5 个互斥原因，正常路径无额外开销、无行为变化：

```c
if (!adreno8_gpu_commands_ready()) return bo_fail("health check: commands");
if (!adreno8_gpu_memory_ready()) return bo_fail("health check: memory");
if (!adreno8_hwsched_ready()) return bo_fail("health check: hwsched");
if (!adreno8_hfi_poll()) return bo_fail("health check: hfi_poll");
if (adreno8_gpu_faulted()) return bo_fail("health check: gpu_faulted");
```

本轮未触发 `[diag19] BO_FAIL`，故尚未取得具体失败谓词；若后续复现，将直接定位到具体一项。

## 4. 现存代码疑点与下一步（尚未修改，等待证据）

`xnu/files/iokit/Kernel/AnnibaleGPUWait.inc:92-107` 中 `[A8-SNAP]` 诊断块在 **`gpuWait()` 任意失败路径**都会无条件调用 `annibale_gpu_report("wait timeout")`。diag17 实测 `elapsed_ms=1` 的短等待也触发了该报告（随后 `annibale_gpu_report` 最多轮询 HFI 3 秒并做 hang dump）。这是误报风险点，但本轮 diag19/20 未触发，暂不改动；待复现后与 `annibale_gpu_parameter` / `bo_fail` 的具体谓词一起单根因修复。

另一个固定现象（四轮均有，不影响本轮启动）：boot 阶段 `adreno8: 14: secure translation 3a ready: context 3 enabled, stream 2 still faulted, root PA 0x...`（`adreno8_translation.c:203`），属安全上下文残留 fault，需单独评估。

## 5. 复跑阻塞与环境备注

- `diag20` 第二轮上机时，手机仍停留在 iOS 的 `ONYX XNU Debug`（VID `0x1209` / PID `0x316f`）USBCDC 状态，既不在 Android ADB，也不在 fastboot，因此 `capture_boot.py` 报 `no fastboot device`。恢复方式：让手机回到 fastboot（物理按住音量下+电源，或在已启用控制通道的构建上用 `tools/sxnu_control.py REBOOT`）。
- 新增 `tools/sxnu_control.py` 实现 `QcomUsbControl.h` 的 `SXNU1` 帧协议（HELLO/STATUS/REBOOT/SCREENSHOT）；当前内核树声明了 `qcom_usb_debug_control_start()` 但没有调用点，`control_enabled=0`，故该工具暂不能在此构建上重启设备，等后续显式启用控制通道后可用。
