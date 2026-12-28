# 2026-12-29：`unmap range` 根因取证 + B3 AW8697 probe 日志移位单变量复跑

## 1. 两条线并行结果

| 线 | 动作 | 结论 |
|---|---|---|
| A：`unmap range` | 反查 `adreno8_bo.c` / `AnnibaleGPUMemory.inc` / `AnnibaleGPUNative.inc` 与 diag27/28 日志 | 已定位根因：未映射 buffer（`address=0`）经 `reap()` 进入 `gpuReleaseMapping(0,size)` → `bo_fail("unmap range")` 永久关停 BO。GPU 代码未改，仍冻结。详见 [分析文档](../analysis/2026-12-29-gpu-unmap-range-rootcause.md) |
| B：B3 AW8697 | `annibale_audio.c` 把 `annibale_aw8697_init()` 移到 `annibale_usb_debug_init()` 之后；构建 diag31 并 RAM-only 上机 | **首次拿到运行态 probe 实证**：`aw8697: no ACK at 0x5a on GPIO12/13`（diag31 第 11 行）。AW8697 未完成 probe，设备节点未创建 |

## 2. B3 单变量改动与产物

唯一源码改动（`/Users/ht/WorkBuddy/2026-12-15-15-38-58/k90-port-ref/hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio.c`）：

```diff
 	annibale_haptic_init();
-	annibale_aw8697_init();
 	annibale_sensors_onyx_init();
 	annibale_buttons_init();
 	annibale_battery_init();
 	annibale_usb_debug_init();
+	annibale_aw8697_init();         /* boot-arg aw_haptic=1: after USB CDC so its probe lines can be captured */
 	annibale_auto_reboot_arm();
```

`annibale_aw8697_init()` 只 `kernel_thread_start(aw8697_thread)`，无跨调用数据依赖，移位只改变 probe 线程启动时刻。

构建：`NO_WIFI=1 MAKE=/usr/bin/make ./xnu26/build-macos.sh`，`rc=0`，38 s 增量编译，0 error。

| 产物 | sha256 |
|---|---|
| `out/mach.development.onyx-diag31` | `dd9291c85675ccd5a8d50dcf4b930abfda295c4ce17846155c1115e91b3993fc` |
| `out/boot-ios26-onyx-diag31.r54.img` | `23921025b7eb38b1d4d00ca80414dc7ffe229d1a7b98db614411801e3dc8b27c` |
| 对照 `out/boot-ios26-onyx-diag30.r54.img` | `805096110e5e0fcea9cf5e6bf120a3154a117f1f4d147f1ba5bf37679ce5529a` |

`XNUP` 载荷逐项校验（diag30 → diag31）：`loader.efi` / `ramdisk` / `resident` / `bootlogo` / `cmdline` 五项 sha256 完全一致（cmdline `ce49605cba0e`，含 `aw_haptic=1`、`qcom-usb-debug=1`、`annibale_auto_reboot=300`），**只有 `kernel` 条目变化**。基线说明：diag30 内核对应 commit `c6560dd`（20:42），diag31 内核在此基础上还含 12-28 晚间已提交的 5 个外设提交（`b9e2ed2` B4、`8c07e87` B5、`db37cd4` B6、`972c9ab` B5 ABI、`8d3eef5` B2/B7）与本轮 1 行移位；这 5 个提交不改 AW8697，但使内核不是严格相对 diag30 的「仅一行」差异，GPU 判据也受此影响。

## 3. 上机实测（RAM-only `fastboot boot`，150 s 抓取）

日志：`/Users/ht/Doubao/chats/2026-12-23/new-chat-21/turbo4pro-ios26/out/logs/diag31-r54-capture-20261229.log`（1,484,172 B）。

关键行（第 4–11 行）：

```
annibale-usb: qcom-usb-debug console=1 phase=3 err=0 core=0 ...
annibale-usb: control enabled=0
annibale-usb: control requested (SHELL/REBOOT over USBCDC)
annibale-usb: auto reboot in 300 s
daudio: built-in speaker disabled by annibale_speaker=0
dmic: initializing LPASS DMIC / VA Macro / AudioReach microphone subsystem...
dmic: registered /dev/annibale-mic (major 21)
aw8697: no ACK at 0x5a on GPIO12/13
```

判读：
- 移位达到目的：USBCDC 已枚举后打印 `aw8697: no ACK at 0x5a on GPIO12/13`，证明 `aw8697_thread` 确实运行且 `aw_tlmm = ml_io_map(0x0f100000, 0x100000)` 成功（否则会先打印 `tlmm map failed`）。
- `no ACK` 由 `annibale_aw8697.c:470-472` 打印，对应 `aw_read_reg(AW_REG_ID, &id)` 中 `aw_i2c_start() && aw_send_byte(0xb4) && aw_send_byte(0x00) && aw_i2c_start() && aw_send_byte(0xb5)` 任一环返回假（可能是无 ACK，也可能是 SCL 拉低超时），**不能单凭这一行区分具体失败的字节**。线程随即 return，因此无 `chip id`、无 `/dev/annibale-haptic` 与 `/dev/onyx-haptic`。
- 硬件真值对照（`evidence/Turbo4Pro/dtb/live-merged.dts:20608,20652-20703`）：AW8697 在 `qupv3_se5_i2c: i2c@a94000` 上，`reg=<0x5a>`，`compatible="awinic,awinic_haptic"`，`reset-gpio=<0x37 0x26>`（GPIO38），`irq-gpio=<0x37 0x87>`（GPIO135），pinctrl `0x709/0x70a/0x70b`。XNU 侧未初始化 QUP SE5，改用 GPIO12/13 软件 bit-bang，因此需逐项核实：供电轨（PMIC LDO 是否使能）、GPIO38 复位时序、SM8735 TLMM `CFG/IO` 寄存器偏移与内部上拉、bit-bang 时序。下一步应先把 `aw_read_reg` 的每步失败点分别打印（start / addr / reg / rstart / read-addr），再做真机只读补采。

`check_capture.py` 总体判据：**FAIL**（GPU 侧）。`diag21 hfi_failed step=23`、`fault_bits=0x1`、`SMMU snapshot=1`、`hwsched_start fail=1`、`gpu_fail=1`、`BO_FAIL=2`；与 diag26 已知的偶发 SMMU 竞态同型，与本轮 AW8697 日志移位无代码关联。GPU 保持冻结。

## 4. 边界

- B3 震动功能**未验收通过**：本轮仅证实 probe 失败点，硬件未响应；无 `chip id=0x97`、无 haptic 设备节点、无 play 实测。
- `unmap range` 的候选修复（`reap()` 加 `left->address != 0` 守卫 + `adreno8_bo_unmap` 对 `address==0` 不调 `bo_fail`）**未实施**，GPU 仍冻结；上游 `adreno8_bo_reserve_at()` 多次 `NO_RANGE` 的细因需先把 `adreno8_say` 的 `no_range`/conflict 行迁到 `IOLog` 后再取证。
- 本轮设备最后停在 iOS，`adb`/`fastboot` 均未列出；`annibale_auto_reboot=300` 会把手机带回 Android。
