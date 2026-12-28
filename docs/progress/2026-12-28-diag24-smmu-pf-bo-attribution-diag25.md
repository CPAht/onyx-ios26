# 2026-12-28 diag24 真机：SMMU 写权限故障的 BO 归属 + 控制通道路由修正（diag25）

所有启动仍是 RAM-only `fastboot boot`（不写分区，断电回 Android）。

## 1. diag24-a 结果：复现失败，抓到故障归属

- 镜像：`out/boot-ios26-onyx-diag24.r54.img` sha256 `93df448874b3e0fa3cf85aa335750b00e4504cf30fa3dd16155ce9e4d8f65100`
- 日志：`out/logs/diag24-r54-capture-a.log`（767,598 字节，150 s）；自动判据 **FAIL**（IoKitError 125 / Failed to allocate 475 / A8-SNAP 1 / GPU has stopped 1 / BO_ALLOC not-ready 16）
- 825 真值行 `adreno8: diag18 A825 TRUTH` 3 次，与之前一致。

### 1.1 故障链（全部走 IOLog，完整送达）

```text
AnnibaleGPU[diag21]: gpu_fail what=power, HFI or translation check state=4
AnnibaleGPU[diag21]: BO_FAIL what=health check: commands state=1 fault_bits=0x2
AnnibaleGPU[diag21]: BO_FAIL smmu gpu ctx=0 fsr=0x8 far=0x1:0xff5041c0 fsynr0=0x50013 fsynr1=0x4 sctlr=0x27
AnnibaleGPU[diag21]: bo_stop from state=1
AnnibaleGPU[diag21]: GPU_REPORT why=faulted last=306 retired=305 smmu_fault=1
AnnibaleGPU[diag21]: hfi_failed step=23
AnnibaleGPU[diag21]: hwsched_start hfi 14 core firmware send failed
AnnibaleGPU[diag21]: RECOVER_ABORT stage=hwsched_start enabled=1 fault_bits=0x1
```

- FAR 合并：`0x1_ff5041c0` = **0x1ff5041c0**，落在 per-client **slot 3**（`0x1c0000000..0x200000000`）。
- FSR=0x8（Permission Fault）、FSYNR0=0x50013（WNR=1，写访问）——与 diag23-a 完全同一类故障。
- 第二个失败点也与 diag23-a 一致：恢复在 `hwsched_start` 的 `hfi 14 core firmware` 发送失败，`fault_bits=0x1`（只有 `memory_failed`，SMMU FSR 已清）。

### 1.2 新增：BO 归属（`bo_say_record` 走 IOLog）

```text
AnnibaleGPU[diag21]: fault 0x1ff5041c0: held by rw BO 0x1ff4f0000+0x18000 off=82368 pid=228 reserved_ms=1 released_ms=-1
AnnibaleGPU[diag21]: fault 0x1ff5041c0: held by rw BO 0x1ff500000+0x1c000 off=16832 pid=228 reserved_ms=492 released_ms=386
AnnibaleGPU[diag21]: fault 0x1ff5041c0: held by rw BO 0x1ff500000+0x14000 off=16832 pid=228 reserved_ms=1496 released_ms=815
AnnibaleGPU[diag21]: fault 0x1ff5041c0: held by rw BO 0x1ff4f0000+0x48000 off=82368 pid=228 reserved_ms=1712 released_ms=1526
AnnibaleGPU[diag21]: fault 0x1ff5041c0: nearest live below: rw BO 0x1ff430000+0xc0000 off=868800 pid=228 reserved_ms=1712 released_ms=-1
AnnibaleGPU[diag21]: fault 0x1ffb80000: IB1 ro BO 0x1ffb80000+0x40000 off=0 pid=228 reserved_ms=1743 released_ms=-1
AnnibaleGPU[diag21]: fault 0x1ffb80000: IB1 rw BO 0x1ffb70000+0x14000 off=65536 pid=228 reserved_ms=35361 released_ms=14470
AnnibaleGPU[diag21]: context inflight: SOP 306 EOP 305 last 306
AnnibaleGPU[diag21]: submit ctx 1 ts 306 pid 228 count 1 ib0 0x1ffb80000+0x484 ib_last 0x1ffb80000
```

读法（代码锚点：`adreno8_bo.c:278 adreno8_bo_describe_fault` / `adreno8_gpu.c:645` hang dump）：

- 故障页在**当时 live 的 rw BO** 内：`0x1ff4f0000+0x18000`（98,304 字节 = 0x18000），offset 82368 = 0x141c0；`reserved_ms=1` 说明这个 BO 在打印故障报告前约 1 ms 才 reserve，`released_ms=-1` 说明仍 live。
- 同一 VA 区间在 1.7 s 内被反复复用：`0x1ff500000+0x1c000`（386 ms 前释放）、`0x1ff500000+0x14000`（815 ms 前释放）、`0x1ff4f0000+0x48000`（1526 ms 前释放）。全部是 **rw**。
- `IB1` 行是 hang dump 读 `CP_IB1_BASE` 寄存器后的归属查询：在途 IB1 = `0x1ffb80000`，属于 pid 228 的 256 KiB **只读** BO（0x40000 大小），没写错。
- pid 228 = `iconservicesagent`（日志 lsprobe：`iconservicesage=228`，同时 `[NM-V2 pid=228] PassCache active` / `DRAW-IDX` 大量 icon 绘制），故障发生在 boot overlay 退出、SpringBoard 刚接管屏幕的图标批量生成阶段（13:01:40.3，故障后 4.6 s 系统停摆）。
- 98,304 字节是用户态 `NativeAdrenoMetalV2` 的 **graphics bindless pool / transient BO**（`nm_v2_cb_desc_arena_slice_fast` → `_popTransientBOForKind:`），即 command buffer 级瞬态描述符池：分配/释放极快，VA 复用率极高。

### 1.3 与 diag23-a 的对照

| 项 | diag23-a | diag24-a |
|---|---|---|
| 故障地址 | 0x23fc54180（slot 4） | 0x1ff5041c0（slot 3） |
| 所属进程 | pid 251（图标绘制，rt0=132x92 大量 draw） | pid 228 = iconservicesagent |
| FSR / FSYNR0 | 0x8 / 0x50013（写权限故障） | 0x8 / 0x50013（写权限故障） |
| 第二失败点 | hwsched_start / hfi 14 / fault_bits=0x1 | 同左 |
| BO 归属 | 无（diag23 未埋） | live rw BO 0x1ff4f0000+0x18000，offset 0x141c0，1 ms 前 reserve；同 VA 历史 3 次 rw 复用 |

结论：**写权限故障打在一个当前页表为 RW 的 live BO 上**（`adreno8_bo.c` 的注释也把这类称为 G43 型现象）。当前证据下最可能的两条（假设，未定案）：

- **H1（TLB 陈旧）**：同一 VA 被瞬态 BO 高频复用；若某次旧映射是只读（或前次 unmap 的 range 失效不彻底），`TLBIVA` 逐页失效没有清掉旧 TLB 项，新 BO 虽然 PTE 是 RW，GPU 仍按旧的 RO 译码 → 写权限故障。内核现成 boot-arg `adreno8_tlbiva=0` 可强制整上下文失效（`adreno8_smmu_tlb_invalidate_range` 走 `adreno8_space_sync`），是一次干净的 A/B 判据。
- **H2（映射未发布先执行）**：若写发生在 map→publish 之前，应报 translation fault 而非 permission fault，但若旧 PTE 仍是 RO 残留也可能表现为 PF；需要 diag25 打出故障页当前 PTE 与完整 12 条历史 holder 进一步区分。

## 2. 截图「The loader asked for a restart」是什么

- diag24 内核带 boot-arg `annibale_auto_reboot=185`：`annibale_audio.c` 用 `thread_call_enter_delayed` 到点调 `halt_all_cpus(TRUE)` → `PEHaltRestart(kPERestartCPU)` → `GenericARMPE.cpp` 调 `loader_return_for(false)` → `LOADER_INTENT_RESTART` 交回 loader。
- loader 收到 intent 后显示重启画面（`The loader asked for a restart` + `INITLOG hits=19 lines=2907`），随后重启进 Android。**这是自重启机制生效，不是崩溃/panic**（日志无 panic、无 `MACH Reboot`；用户态日志在 13:01:44.947 活跃绘制中骤停）。
- 观察：host 侧 19:36:23 fastboot → 19:38:23 端口消失 = 120 s，早于 185 s；系统内 `mach_absolute_time` 与真实时间的换算疑似有偏差（或 arming 时点不同），需专门核对（在 diag25 中改为 `annibale_auto_reboot=300` 以留出 150 s 抓取窗口）。`annibale-usb: delayed reboot` 行未出现在日志里，需看是否被 halt 前的 USB 写打断。
- 重启后设备回到 Android（adb `8b882c23` 可见）。

## 3. 控制通道（SXNU1 over USBCDC）为什么没回话

- 上机后在 UART 端口 `/dev/cu.usbmodem80101` 发了 `HELLO` + `STATUS`（`tools/sxnu_control.py`），抓到的是 console 流，没看到 `SXNU1R`；日志里 `SXNU1` 计数 0（`control_service` 从未被喂到数据）。
- 根因（源码核实）：`usbcdc/kernel/QcomXnuUsbDebug.c:203 acquire()` 要求 `cpu_number() == qcom_usb_debug_boot_cpu()`；diag24 的 `qcom_usb_debug_control_pump()` 挂在 `qcom_usb_debug_write()/putc()` 的 release 之后，而 console 写入大多不在 boot CPU → `acquire()` 失败 → `control_start()` 永远没被调用，`control_enabled=0`。
- 修法（diag25）：`annibale_usb_control_thread` 每 100 ms 用 `cpu_xcall(qcom_usb_debug_boot_cpu(), …)` 把 pump 放到 boot CPU 上跑；usbcdc 增加 `qcom_usb_debug_control_active()`，线程在状态变化时打印 `annibale-usb: control enabled=%d`。

## 4. diag25 改动（诊断为主 + 控制泵路由修正）

- `annibale_audio.c`：控制线程经 `cpu_xcall` 在 boot CPU 跑 pump，并打印 `control enabled=`。
- `QcomXnuUsbDebug.c`：新增 `qcom_usb_debug_control_active()`。
- `adreno8_bo.c`：`adreno8_bo_describe_fault` 打印上限 4→12 个 holder；报告末尾打印故障页当前 PTE：`fault %#llx: page pte now %#llx`。
- `AnnibaleGPUNative.inc`：`napBoMap` 的 `bo map ... ro=` 日志条件加上 `|| readOnly`（此前只有前 8 个 alloc 或 ≥4 MiB 才打），可完整看到每次只读映射的 VA/大小。

产物：

- `out/mach.development.onyx-diag25` sha256 `f3efd93d6f6d5b5cbece13eb5c30c4d534d9de1c2488701922eb19384735c184`
- `out/boot-ios26-onyx-diag25.r54.img` sha256 `f7692c1d1efc978ec01e46f2c1dd7cf5b5df79815e1ebec280d6eae4056a0a1e`（cmdline 654 字节，`qcom-usb-control=1 annibale_auto_reboot=300`）
- 补丁：`patches/kernel/0024-onyx-diag18-25-gpu-truth-fault-chain-usb-control-auto-reboot.patch`（16 文件 +379/-25）、`patches/usbcdc/0025-onyx-diag23-25-usbcdc-shell-reboot-pump.patch`（2 文件），均通过应用校验。

## 5. 下一步

1. 设备连回 adb（19:50 时 USB 上看不到手机）→ 跑 diag25 默认 cmdline 150 s 抓取。
2. 若复现：读 `fault ... held by` 第 5..12 条（含是否有 `ro`）、`page pte now`，验证 H1/H2；抓取结束后在设备存活窗口内测 `tools/sxnu_control.py STATUS / SHELL / REBOOT`（应看到 `control enabled=1` 与 `SXNU1R`）。
3. diag25 内核不加参数再跑 A/B：cmdline 加 `adreno8_tlbiva=0`（整上下文 TLB 失效）复跑 2–3 轮；若故障消失即锁定 TLB range 失效缺陷，按单根因修 `adreno8_smmu_tlb_invalidate_range`。

## 6. diag25 panic 与 diag26-a 结果（2026-12-28 20:00）

- **diag25 上机即 panic**（`out/logs/diag25-r54-capture-a.log` 仅 1,775 字节）：
  `panic(cpu 2 caller 0xfffffff007561078): cpu_xcall_internal: cannot have null func/param: 0xfffffff0075f4a20 0 @cpu_common.c:389`。
  原因：`cpu_xcall_internal` 用 `param != NULL` 表示 xcall 参数就绪（`osfmk/arm/cpu_common.c:387-390`），diag25 传了 `NULL`。
  修复（diag26）：`cpu_xcall(boot_cpu, pump_call, (void *)(uintptr_t)1)`。
- **diag26-a**（`out/logs/diag26-r54-capture-a.log` 1,376,473 字节，FAIL）：控制通道已验证生效——日志出现 `annibale-usb: control enabled=0` → `control enabled=1`。故障再次复现，且这次直接抓到最关键的时序：
  - `bo map handle 108 262144 bytes at 0x1ff3d0000 ro=1`（IB 环，256 KiB 只读）
  - 故障 holder：`fault 0x1ff3d0e80: held by ro BO 0x1ff3d0000+0x40000 off=3712 pid=226 reserved_ms=300 released_ms=8`（8 ms 前刚释放）
  - 同一帧报告：`held by rw BO 0x1ff3d0000+0x10000 off=3712 pid=226 reserved_ms=5 released_ms=-1`（3 ms 后又以同 VA 映射 64 KiB rw BO）
  - `fault 0x1ff3d0e80: page pte now 0x80000aa2788f47` → bit55 EXTERNAL=1 为已映射标记，bit7=0 可写，bit0/1/10/11、bit9/8/2、bit6(用户) 与 `READ|EXEC|WRITE`（coherent）完全吻合 → **报告时页表确实是 RW**
  - `submit ctx 1 ts 48 pid 226 count 1 ib0 0x1ff3d0000+0x2511`（IB 来自 0x1ff3d0000 的 RO 环）；`GPU_REPORT why=faulted last=61 retired=60`；`hfi_failed step=23` / `hwsched_start hfi 14 core firmware send failed` / `RECOVER_ABORT fault_bits=0x1` 同前。
  - 结论：同一 VA 在 8 ms 前是只读 IB 环、5 ms 前刚被新 rw BO 复用，GPU 对该页的写被 SMMU 判成权限故障，而页表此刻是 RW —— **强烈支持 H1：VA 复用后旧 RO TLB 项未被 `TLBIVA` 逐页失效清掉**。
  - 该轮设备在故障后一段时间控制台静默、`annibale_auto_reboot=300` 到点后也未回 Android（adb 无设备，USB 仍枚举 `ONYX XNU Debug`），需手动重启；自动重启为何这两轮表现不一致仍待查。
- **diag27 测试镜像**（不改内核）：`boot-ios26-onyx-diag27-tlbiva0.r54.img` sha256 `9154f573…`，内容 = diag26 内核 + cmdline 增加 `adreno8_tlbiva=0`（`adreno8.c:427` 的现成开关，强制 `adreno8_space_sync` 整上下文 ASID 失效），用于 H1 的 A/B。
- `tools/sxnu_control.py` 已改为从 HELLO 回复解析 `session=` + `last_seq=`，后续动词用 `last_seq+1`（`QcomUsbControl.h:265 sxnu_control_accept` 要求严格递增）。
- 外脑 API：`api.hzapi.vip` 本轮先 502/503，20:05 返回 `HTTP 403 {"code":"GROUP_DELETED","message":"API Key 所属分组已删除"}` —— 该 key 分组已被网关侧删除，需要用户换 key/分组。
