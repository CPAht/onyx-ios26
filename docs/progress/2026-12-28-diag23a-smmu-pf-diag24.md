# diag23-a：GPU SMMU 写权限故障定案（FAR 0x23fc54180，slot 4）+ diag24 控制泵与自动重启

- 日期：2026-12-28 19:22–19:35
- 适用：`onyx` / Redmi Turbo 4 Pro / iOS 26.6.2（23G90），RAM-only `fastboot boot`

## 1. diag23-a 复现并抓到单根因

- 镜像：`out/boot-ios26-onyx-diag23.r54.img`（sha256 `2fbd6188efdb25e00ffa001d1f5ab58073e0657281990b5f7c7047725554cff4`）
- 日志：`out/logs/diag23-r54-capture-a.log`（1,340,437 字节）
- 判据：`IoKitError=116`、`Failed to allocate=2683`、`MTLTexture=1557`、`A8-SNAP=1`、`the GPU has stopped=1`、`BO_ALLOC not-ready=16`、`wrc=0=78`、overlay 正常 dismiss → **FAIL**（复现）
- 关键诊断（全部 IOLog，完整未截断）：

```text
AnnibaleGPU[diag21]: gpu_fail what=power, HFI or translation check state=4
AnnibaleGPU[diag21]: BO_FAIL what=health check: commands state=1 fault_bits=0x2
AnnibaleGPU[diag21]: BO_FAIL smmu gpu ctx=0 fsr=0x8 far=0x2:0x3fc54180 fsynr0=0x50013 fsynr1=0x4 sctlr=0x27
AnnibaleGPU[diag21]: bo_stop from state=1
AnnibaleGPU[diag21]: GPU_REPORT why=faulted last=285 retired=284 smmu_fault=1
AnnibaleGPU[diag21]: hfi_failed step=23
AnnibaleGPU[diag21]: hwsched_start hfi 14 core firmware send failed
AnnibaleGPU[diag21]: RECOVER_ABORT stage=hwsched_start enabled=1 fault_bits=0x1
[A8-SNAP] reason=wait_timeout fence=285 done=0 last=285 retired=285 irqs=286 faults=0 prog=0 sig=0 elapsed_ms=47
```

### 1.1 位域解码（ARM SMMUv2 / MMU-500）

- `FSR=0x8` → bit3 **PF（Permission Fault）**（Linux arm-smmu.h：`FSR_PF BIT(3)`；`FSR_TF BIT(1)`）。
- `FSYNR0=0x50013` → bit4 **WNR=1（写访问）**，PLVL=3，S1CBNDX=5；`FSYNR1=0x4`；`SCTLR=0x27`。
- `FAR=0x2:0x3fc54180` = IOVA `0x23fc54180`。该地址位于 per-client VA slot 4（基址 `0x200000000`、1 GiB，对应 pid 251，日志中 `BO_ALLOC not-ready pid=251 slot=4`）。
- 该地址不在日志中任何已打印的 BO 映射区间内（slot 4 中可打印的映射最低从 `0x23fd20000` 起；小于 4 MiB 的早期映射不打印，见 `AnnibaleGPUNative.inc` 的打印条件）。

### 1.2 因果链（单根因）

1. GPU 对 IOVA `0x23fc54180` 发起**写**访问 → SMMU context 0 报 PF（`fault_bits=0x2` = gpu space FSR 置位）。
2. `adreno8_gpu_commands_ready()` → `gpu_status_ok()` → `gpu_accessible()` 的 translation check 失败 → `gpu_fail("power, HFI or translation check")`（`adreno8_gpu.c:189-204`）。
3. `adreno8_bo_ready()` 健康检查在 `adreno8_gpu_commands_ready()` 失败 → `bo_fail("health check: commands")` → `bo_state=BO_FAILED`、`adreno8_bo_stop()`。
4. `gpuWait` / submit 看到 gate 关闭 → `annibale_gpu_report("faulted")`；`gpu_recover=1` 尝试恢复，但 `hfi_failed step=23` → `hwsched_start` 的 `hfi 14 core firmware` 发送失败 → `RECOVER_ABORT stage=hwsched_start`，`gGPUReported=1`。
5. 之后所有 `BO_ALLOC` 返回 `kIOReturnNotReady`，纹理分配失败、`nm_v2_batch_commit failed`、面板停在最后一帧。

与 diag21-a（`RECOVER_ABORT stage=hwsched_start fault_bits=0x1`、`smmu_fault=1`）相比，这次直接拿到了 SMMU FSR/FAR，确认两次都是同一类 **SMMU 故障 → BO 门禁关闭 → 恢复失败**；diag21-a 那次只是 `adreno8_bo_describe_fault` 走 printf 未送达而没看到 FAR。

## 2. 控制通道为什么没通（diag23-a 复盘）

- `annibale-usb: control channel=...` 那行 printf 写在 `annibale_usb_debug_console = ...` 之前，此时 USBCDC 控制台尚未 tee，输出丢失（并不代表没执行）。
- 进一步核实：`qcom_usb_debug_poll()`（唯一读取 SXNU1 字节并调用 `control_service()` 的地方）在整个内核里**没有任何调用方**；console 写入路径只调用 `poll_owned()`（只做 log 排空 + dwc3_poll）。
- `acquire()` 还要求调用方位于 boot CPU（`cpu_number() != qcom_usb_debug_boot_cpu()` 直接返回 0），所以移植侧直接调用 `qcom_usb_debug_control_start()` 也不能保证成功。

## 3. diag24 改动

1. `usbcdc/kernel/QcomXnuUsbDebug.c`
   - 新增 `control_requested` 与 `qcom_usb_debug_control_request()`（任意 CPU 可调用）。
   - 新增 `qcom_usb_debug_control_pump()`：在 boot CPU（`acquire` 成功）上按需启动 `qcom_usb_debug_control_start()`，读取 `dwc3_read()` 控制字节并在释放 `usb_busy` 后调用 `control_service()`（回复可正常排队）。
   - `qcom_usb_debug_write()` / `qcom_usb_debug_putc()` 在 `release(flags)` 之后调用该泵。
2. `bsd/dev/annibale/annibale_audio.c`
   - 改为调用 `qcom_usb_debug_control_request()`；在 console 就绪后打印 `annibale-usb: control requested (SHELL/REBOOT over USBCDC)`，确保日志可见。
   - 新增 `annibale_auto_reboot=N` boot-arg（`thread_call` 延迟，到点 `halt_all_cpus(TRUE)` 返回 loader），用于无人值守多轮测试。
3. `adreno8_bo.c` / `adreno8_context.c`（故障归属走 IOLog）
   - `bo_say_record()` 与 `adreno8_bo_describe_fault()` 的 "held by / nearest live below/above / no BO" 输出增加 `annibale_gpu_diag21("fault ...")`。
   - `adreno8_context_describe_inflight()` 的 SOP/EOP 与最近 16 条 submit 历史增加 `annibale_gpu_diag21("submit ctx ...")`。
   - 目的：下一次复现直接读出故障地址属于哪个 BO（pid、读写属性、reserved/released 时间），区分「向只读 BO 写」「已释放 BO 被 GPU 使用」或「越界写」。

## 4. diag24 产物与 boot-arg

- `mach.development.onyx-diag24` sha256 `842a6cffb250706ddf2213cdf25740a90f92e7384a9546e73e9b5677fd3175e0`
- `boot-ios26-onyx-diag24.r54.img` sha256 `93df448874b3e0fa3cf85aa335750b00e4504cf30fa3dd16155ce9e4d8f65100`
- cmdline（654 字节）在首个 NUL 前追加：`qcom-usb-control=1 annibale_auto_reboot=185`
- usbcdc 库：`libOnyxUsbCdc.a` sha256 `ac47d12ae9f58b6a28b96440604ff0eeb36ef90f312d07f15d8aec3b5b3ac8dd`

## 5. 待验证

- diag24 上机后确认日志出现 `annibale-usb: control requested`，`tools/sxnu_control.py STATUS` / `SHELL ls /` / `REBOOT` 可用；185 秒后自动 `halt_all_cpus(TRUE)` 返回 loader，宿主可用 adb 重新切 fastboot 实现多轮自动压测。
- 若再次出现 SMMU PF，读取 `AnnibaleGPU[diag21]: fault 0x23fc54180: held by ... BO ... pid=... reserved_ms=... released_ms=...` 锁定是只读 BO 写入、释放后使用还是越界。
