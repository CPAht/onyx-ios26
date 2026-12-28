# 2026-12-29：AW8697 I2C 分步失败、供电/复位真值与手机屏幕文字解读

## 1. diag32 分步诊断结果（已锁定两处驱动代码错误）

日志 `out/logs/diag32-r54-capture-20261229.log` 第 9–15 行：

```
aw8697: tlmm before reset sda12 cfg=0x203 io=0x3 scl13 cfg=0x203 io=0x3 reset38 cfg=0x203 io=0
aw8697: tlmm after reset (high 1500us, low 8000us) sda12_in=1 scl13_in=1 reset38 cfg=0x203 io=0
aw8697: i2c fail step=addr_w addr=0x5a reg=00 byte=0xb4 kind=3 sda_in=1 scl_in=1 cfg12=0x3 cfg13=0x203 io12=0x3 io13=0x3 io38=0
aw8697: no ACK at 0x5a on GPIO12/13
```

`aw_read_reg()` 的五步（start1 → addr_w `0xb4` → reg → start2 → addr_r `0xb5`）在**第 2 步 `addr_w`、字节 `0xb4`** 失败，`kind=3` = NACK；`start1` 已通过，说明 SDA/SCL 上拉存在、总线未被别的 owner 拉死。

### 错误 ①：`aw_line()` 从未把 SDA/SCL 拉低（根因）

SM8735 TLMM 寄存器布局（同内核 `annibale_touch_bus_private.h:40-41`、`annibale_battery.c:1096-1098,245-252` 已验证）：`CFG+0x0` 的 `[1:0]=pull, [5:2]=function, [9]=OUTPUT`；`IO+0x4` 的 `bit0=in, bit1=out`。

`annibale_aw8697.c` 的 `aw_gpio_init()` 把 `io12/io13` 初始化为 `0x3`（输出位=1），而旧 `aw_line(pin,false)` **只置 CFG 的 OUTPUT 位，从不写 IO 寄存器位 1 为 0**。于是「拉低」实际输出的是 IO=1（高电平）：START 条件、数据位低电平、SCL 低电平全部没有真正产生。diag32 失败瞬间的 `io12=0x3 io13=0x3 cfg13=0x203`（SCL OUTPUT 已置位且 IO=1）就是直接证据——SCL 正被驱动为高而不是低，故 `addr_w 0xb4` 必然 NACK。

对照 `annibale_battery.c:245-252` 的正确写法：`line(pin,false)` 通过 `wr(pin,4,0)` 清 IO 输出位后再开 OUTPUT。diag33 已按此修正 `aw_line()`（先 `aw_wr(pin,4,0u)` 再置 OUTPUT）。

### 错误 ②：GPIO38 复位结束电平与 DTS 真值相反

DTS 真值（`evidence/Turbo4Pro/dtb/live-merged.dts:20694-20703`）：

```
pinctrl-0 = <0x709>;   awinic_reset_reset   -> output-low, bias-disable, drive 2 (gpio38)
pinctrl-1 = <0x70a>;   awinic_reset_active  -> output-high, bias-disable, drive 2 (gpio38)
pinctrl-2 = <0x70b>;   awinic_interrupt_active -> gpio135 input, bias-pull-up
pinctrl-names = "awinic_reset_reset", "awinic_reset_active", "awinic_interrupt_active";
reset-gpio = <0x37 0x26 0x00>;   /* GPIO38 */
irq-gpio   = <0x37 0x87 0x00>;   /* GPIO135 */
```

原驱动时序为「high 1.5 ms → low 8 ms」并以 **low 结束**，正好把芯片保持在 `awinic_reset_reset` 态（低电平复位）。diag32 实测 `reset38 cfg=0x203 io=0` 证实结束时为低。diag33 改为按 DTS 先低 8 ms 复位、再拉高释放，等待 1.5 ms 后开始 I2C。

## 2. 供电轨核对（离线静态证据，边界明确）

- `aw8697_haptic@5A` 与 `sih6887_haptic@6B` 都位于 `qupv3_se5_i2c: i2c@a94000`（`live-merged.dts:20608`），两者**共用同一组 `reset-gpio` GPIO38 与 `irq-gpio` GPIO135**，是同板双供应商冗余 DTS 节点；哪一颗实际贴片需 Android 在线查 I2C 设备或 `dmesg` 确认（已有证据：`aw8697_haptic.bin` 4101 B 固件存在、`qcom_hv_haptics` 与 `synx_driver` 均加载，不能单凭这些断定）。
- 两个 haptic 节点均**没有 `vdd-supply` / `avdd-supply` 属性**，DTBO `fragment@136` 只把三路 pinctrl 清零，也没有补电源属性。DTS 中唯一震动供电相关的 regulator 是 `qcom,vibrator@df00`（`live-merged.dts:10026-10032`）：`compatible="qcom,qpnp-vibrator-ldo"`、`qcom,vib-ldo-volt-uv = <0x2dc6c0>` = **3.0 V**、`qcom,disable-overdrive`、`status="okay"`、phandle `0x5f1`，但全 DTS 中**无其他节点引用 `0x5f1`**。
- XNU 内核源码全树检索 `vibrator` / `0xdf00` / `2dc6c0` = 0 命中，即 **XNU 侧没有主动使能任何震动 PMIC LDO**；若 AW8697 VDD 来自该 LDO 或其他需软件使能的轨，则即使 bit-bang 与复位修好也可能仍无 ACK。但由于 `vdd-supply` 缺位，供电连接关系不能仅凭 DTS 定案，须 Android 在线只读补采 `/sys/kernel/debug/regulator/` 与 `/sys/bus/i2c/devices/` 后再判定。

SE5 I2C 默认 pinctrl（`live-merged.dts:4722-4750`）：GPIO12 `qup1_se5_l0`、GPIO13 `qup1_se5_l1`，`bias-pull-up` + `qcom,i2c_pull`。iOS 侧未初始化 QUP SE5，因此由 XNU 软件 bit-bang 接管这两根线；diag32 的 `sda_in=1 scl_in=1` 说明上拉与引脚接管有效。

## 3. 手机屏幕文字解读（用户 07:37 照片）

屏幕内容：

```
The loader asked for a restart
== INITLOG hits=19 lines=2905 ==
=== init: process 1, started as /annibale/
-- the iOS root volume on /dev/ufs_darwin
init: no CMCaptureResources/V57 in helper
init: library insertion: /annibale/lib/lib
init: up to 263168 vnodes
tzinit: Unable to locate data; resetting t
OpenDuet: reset asked
...
```

逐行语义：

| 屏幕行 | 含义 | 严重性 |
|---|---|---|
| `The loader asked for a restart` / `OpenDuet: reset asked` | `annibale_auto_reboot=300` 到点后 `annibale_audio.c` 调 `halt_all_cpus(TRUE)` → `PEHaltRestart(kPERestartCPU)` → `GenericARMPE.cpp` `loader_return_for(false)` → `LOADER_INTENT_RESTART`，OpenDuet/loader 显示重启提示并重启 | **自重启保护机制生效，不是 panic/kernel crash**（与 `docs/progress/2026-12-28-diag24-smmu-pf-bo-attribution-diag25.md` §2 已定位机制完全一致） |
| `== INITLOG hits=19 lines=2905 ==` | loader 打印上一轮早期 initlog 的命中计数与行数（2905 行；diag24 为 2907 行） | 正常诊断输出 |
| `=== init: process 1, started as /annibale/` / `-- the iOS root volume on /dev/ufs_darwin` | stage0 launchd 作为 PID 1 从 `/annibale/` 启动，iOS 根卷经 `/dev/ufs_darwin` 合成别名接受 | 正常，说明根卷挂载链已走通 |
| `init: no CMCaptureResources/V57 in helper` | helper-root 缺少 `CMCaptureResources/V57`（相机采集资源包） | 非致命；与 B8 相机资源缺失相关，后续需补 |
| `init: library insertion: /annibale/lib/lib`、`init: up to 263168 vnodes` | stage0 注入 `/annibale/lib` 注入库、提高 vnode 上限 | 正常 |
| `tzinit: Unable to locate data; resetting t` | 时区初始化找不到时区数据，回退默认 | 非致命（合成 rootfs 无 `/var/db/timezone`） |

所以照片**不是故障转储**，而是 diag31/diag32 因 GPU 未完全就绪、300 s 自动重启交回 loader 的循环画面。这也解释了当时 `adb`/`fastboot` 都看不到设备、USB 只显示 `ONYX XNU Debug`。

## 4. diag32 的 GPU 附带观察

`check_capture.py diag32` 为零容忍 GPU 项全 0（`diag21 BO_FAIL` / `SMMU snapshot` / `hfi_failed` / `gpu_fail` / `bo_stop` 全部 0，`wrc=0` 65 次），仅 `Overlay didFinishFirstBoot` 未出现（150 s 抓取窗口内 BootUI 尚未走完）。与 diag29/30 一致，进一步印证 diag26/31 的 SMMU 故障为**偶发竞态**。

## 5. Android 在线只读补采（2026-12-29 07:50）与 diag33/34 结果

证据文件：`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261229/b3-haptic/android-haptic-readonly.txt`。

- `/sys/bus/i2c/devices/5-005a` → `name=awinic_haptic`，`of_node=.../i2c@a94000/aw8697_haptic@5A`，`driver=awinic_haptic`；`dmesg` 显示 `aw8697_haptic.bin`（4101 B）加载、校验和 `0x5266` 通过、RAM 更新完成。**板上确实是 AW8697@0x5a，供电与硬件在 Android 下正常**。
- `5-006b` → `name=sih_haptic_688X`，`dmesg: i2c 5-006b: deferred probe pending`，说明 SI6887 未贴片/未响应，双供应商 DTS 中实际生效的是 AW8697。
- `5-005a` 的设备树属性中**无任何 `vdd-supply`/`avdd-supply`**，`/sys/bus/i2c/devices/5-005a/regulator/*` 为空；即 AW8697 供电不由 Linux regulator 框架管理，应为固定/Bootloader 预使能轨。XNU 侧也无任何 vibrator/PMIC LDO 使能代码。

diag33（修正 `aw_line()` + GPIO38 结束高）与 diag34（再加 `aw_bus_delay()` 2→5 µs）实测：

```
diag33: aw8697: i2c fail step=addr_w addr=0x5a reg=00 byte=0xb4 kind=3 sda_in=1 scl_in=0 cfg12=0x3 cfg13=0x203 io12=0x1 io13=0 io38=0x3
diag34: aw8697: i2c fail step=addr_w addr=0x5a reg=00 byte=0xb4 kind=3 sda_in=1 scl_in=0 cfg12=0x3 cfg13=0x203 io12=0x1 io13=0 io38=0x3
```

三项修正均生效（SCL 真正拉低、GPIO38 释放高、tLOW ≥ 4.7 µs），但 `addr_w 0xb4` 仍 NACK。排除贴片地址错误、开漏 IO 位错误、复位结束电平错误、I2C 低速时序不足；**当前最大嫌疑是 iOS 启动链未使能 AW8697 VDD 固定供电轨**（Android ABL 已使能而 OpenDuet/loader 未配置），或需要改用 QUP SE5 硬件 I2C 而非 GPIO bit-bang。须先取得供电轨原理图/PMIC 寄存器真值再动，不做猜测性 PMIC 写入。

附带证据：diag34 独立复现 `refused (2)` → `[NAP-FREE] iova=0` → `BO_FAIL what=unmap range state=1 fault_bits=0` → `release-mapping fail addr=0 size=81920`，与 `2026-12-29-gpu-unmap-range-rootcause.md` 的链路完全吻合。

## 6. 下一步

1. 若继续 B3：查清 AW8697 VDD 供电轨的 PMIC 输出（对比 Android ABL 与 OpenDuet 启动的 PMIC 配置），或移植 QUP SE5 硬件 I2C；在取得真值前不再猜测性改 PMIC；
2. GPU 仍冻结；`unmap range` 最小修复点已确认（`reap()` 加 `address != 0` 守卫），按用户决策择机实施；
3. diag26 同镜像单独复跑已 PASS，确认 SMMU 写权限竞态为偶发。
