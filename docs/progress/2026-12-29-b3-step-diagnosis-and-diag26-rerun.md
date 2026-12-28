# 2026-12-29：AW8697 分步诊断 / 两处驱动修正 + diag26 SMMU 竞态复跑

## 1. 本轮四轮上机与产物

| 轮次 | 目标 | 产物 sha256（boot 镜像） | 结果 |
|---|---|---|---|
| diag31（前轮） | AW8697 日志移到 USBCDC 后 | `23921025b7eb38b1…` | 抓到 `no ACK at 0x5a on GPIO12/13`；GPU FAIL（SMMU 竞态） |
| diag32 | `aw_read_reg` 五步失败点 + TLMM/GPIO38 状态打印 | `40e16d0f1bde2856845e2e620435e1fbec8b86941e7b636e083f814c78c5dd75` | `step=addr_w byte=0xb4 kind=3`（NACK）；GPU 零容忍项全 0 |
| diag26 复跑 | 同一镜像单独验证 SMMU 竞态 | `805096110e5e0fcea9cf5e6bf120a3154a117f1f4d147f1ba5bf37679ce5529a` | **PASS**，零 GPU 故障 |
| diag33 | 修正 `aw_line()` IO 位 + GPIO38 复位结束高电平 | `d2af883f0cd7d816999428108a2b2ecf41d4596e19f73b094f1e592b1a5b6815` | `step=addr_w byte=0xb4 kind=3` **仍 NACK**；GPU FAIL（无 SMMU snapshot） |
| diag34 | `aw_bus_delay()` 2→5 µs（I²C tLOW ≥4.7 µs） | `c079d5204f28848b42a7b316317dbb0f5001f5123655526c78846e34c7ecd4bd` | `addr_w 0xb4 kind=3` **仍 NACK**；GPU FAIL 于 `unmap range`（复现根因） |

内核 sha256：`mach.development.onyx-diag32` = `7b359d9aeb0d26cac03e9da2e697f1686672302ad73d67827e29b64eeb3fc3ff`；`mach.development.onyx-diag33` = `59409126c5a1a112d564c4e4e171ec966d7018cfdb08556394fecd479e90d61e`；`mach.development.onyx-diag34` = `b89f0bff8ef054e7ff28f8e069f208a46ca488ea9562d9fa9d702e6e82ec021c`。delta 均只替换 `kernel` 条目，其余 5 项与 diag30 逐字节一致。

## 2. diag32 → diag33：分步实证与两处修正

diag32（`out/logs/diag32-r54-capture-20261229.log:9-15`）：

```
aw8697: tlmm before reset sda12 cfg=0x203 io=0x3 scl13 cfg=0x203 io=0x3 reset38 cfg=0x203 io=0
aw8697: tlmm after reset (high 1500us, low 8000us) sda12_in=1 scl13_in=1 reset38 cfg=0x203 io=0
aw8697: i2c fail step=addr_w addr=0x5a reg=00 byte=0xb4 kind=3 sda_in=1 scl_in=1 cfg12=0x3 cfg13=0x203 io12=0x3 io13=0x3 io38=0
```

定位两处代码错误并已在 diag33 修正：

1. `aw_line()` 只改 CFG OUTPUT 位、不清 IO bit1，导致「拉低」实际驱动高电平；diag32 `io12=io13=0x3`、`cfg13=0x203` 为直接证据。改法对照 `annibale_battery.c:245-252`，拉低前先 `aw_wr(pin,4,0u)`。
2. GPIO38 原时序以低结束，与 DTS `pinctrl-0 0x709 awinic_reset_reset=output-low` / `pinctrl-1 0x70a awinic_reset_active=output-high` 相反（diag32 `io38=0`）。改为先低 8 ms、再高释放 1.5 ms。

diag33（`out/logs/diag33-r54-capture-20261229.log:9-16`）：

```
aw8697: tlmm before reset sda12 cfg=0x203 io=0x3 scl13 cfg=0x203 io=0x3 reset38 cfg=0x203 io=0
aw8697: i2c fail step=addr_w addr=0x5a reg=00 byte=0xb4 kind=3 sda_in=1 scl_in=0 cfg12=0x3 cfg13=0x203 io12=0x1 io13=0 io38=0x3
aw8697: tlmm after reset (low 8000us, high 1500us) sda12_in=1 scl13_in=1 reset38 cfg=0x203 io=0x3
```

修正生效：`scl_in=0`、`io13=0` 证明 SCL 被真正拉低；`io38=0x3` 证明复位已释放为高。diag34 进一步把 `aw_bus_delay()` 2→5 µs（对照 `annibale_battery.c:234` 的 5 µs，满足标准模式 tLOW≥4.7 µs），仍为 `addr_w 0xb4 kind=3` NACK。

**Android 在线只读补采（07:50，证据 `evidence/Turbo4Pro/live-20261229/b3-haptic/android-haptic-readonly.txt`）**：
- `5-005a` = `awinic_haptic` / `aw8697_haptic@5A`，`aw8697_haptic.bin` 4101 B 加载与校验通过 → **板上确为 AW8697@0x5a，Android 下供电与通信正常**；
- `5-006b` = `sih_haptic_688X`，`dmesg: i2c 5-006b: deferred probe pending` → SI6887 未生效；
- `5-005a` 无 `vdd-supply`/`avdd-supply` 属性、`regulator/*` 为空；XNU 全树无 vibrator/PMIC LDO 使能代码。

因此排除地址错误、开漏 IO 位错误、复位电平错误、bit-bang 时序不足；**最大嫌疑为 iOS 启动链未使能 AW8697 VDD 固定/Bootloader 管理供电轨**，或需改走 QUP SE5 硬件 I2C。须先取得 PMIC 供电真值，不做猜测性写入。

附带印证：diag34 日志 10984–10998 行完整复现 `bo map ... refused (2)` → `[NAP-FREE] iova=0` → `BO_FAIL what=unmap range state=1 fault_bits=0` → `release-mapping fail addr=0 size=81920`，与 `docs/analysis/2026-12-29-gpu-unmap-range-rootcause.md` 逐跳吻合。

## 3. diag26 SMMU 竞态复跑：PASS

同一镜像 `boot-ios26-onyx-diag26.r54.img` 重跑 150 s（`out/logs/diag26-r54-capture-rerun-20261229.log`，870,779 B）：`check_capture.py` **PASS**，零容忍项全 0（含 `SMMU fault=0`、`diag21 SMMU snapshot=0`、`hfi_failed=0`、`BO_FAIL=0`），`wrc=0` 81 次、`diag18 A825 TRUTH` 3 次、`Overlay didFinishFirstBoot` 1 次、`TouchEvents` 149。

结合首轮 diag26 FAIL（`fault_bits=0x2` / `fsr=0x8` 写权限故障）、diag31 FAIL（同型竞态）、diag29/30/32 PASS，确认**同一镜像存在偶发 SMMU 竞态**，与先前「干净轮可用、偶发竞态」判断一致；GPU 仍按 12-28 决策冻结，本轮不改任何 GPU 代码。

## 4. 手机屏幕文字（07:37 照片）

是 `annibale_auto_reboot=300` 到点后交回 loader 的自动重启画面，**不是 panic**：`The loader asked for a restart` + `OpenDuet: reset asked` 来自 `PEHaltRestart(kPERestartCPU)` → `loader_return_for(false)` → `LOADER_INTENT_RESTART`；`== INITLOG hits=19 lines=2905 ==` 是上一轮 initlog 摘要；`init: process 1, started as /annibale/`、`/dev/ufs_darwin`、`library insertion`、`up to 263168 vnodes` 均为 stage0 launchd 正常日志；`init: no CMCaptureResources/V57 in helper`（相机资源包缺失）与 `tzinit: Unable to locate data; resetting t`（时区数据缺失回退）为非致命告警。详见 [分析文档](../analysis/2026-12-29-aw8697-i2c-step-diagnosis-and-screen.md) §3。

## 5. 边界

- B3 震动仍未验收通过：diag33/34 均在 `addr_w 0xb4` NACK，无 `chip id`，无 haptic 设备节点；下一步需先确认 iOS 侧 VDD 供电轨真值或改 QUP SE5 硬件 I2C。
- `sxnu_control.py REBOOT` 仍失败（`OSError: [Errno 6] Device not configured`），本轮回收设备靠 `annibale_auto_reboot=300`。
- GPU 仍冻结；`unmap range` 根因与候选修复见 `docs/analysis/2026-12-29-gpu-unmap-range-rootcause.md`，未实施。
