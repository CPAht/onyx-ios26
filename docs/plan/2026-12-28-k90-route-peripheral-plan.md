# 2026-12-28 转 K90 路线：外设驱动适配总表与批次计划

> 依据：`/Users/ht/Desktop/适配ios26/Turbo4Pro-混合路线逐项映射与AI提示词.md`（S3–S8）、`Turbo4Pro-全硬件与短焦指纹优化方案.md` §2、`K90-v0.3.9-iOS26适配与编译全景.md` §4.1，以及仓库 `docs/analysis/2026-12-28-k90-v039-codebase-review.md` 的三档矩阵。
> 现场证据：`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/`（120 文件，含 `dtb/live-merged.dts` 1.34 MB、`firmware/inventory.txt` 1176 项、`sensors/*`、`sysfs/*`、`fingerprint/*`）。

## 0. 决策（2026-12-28 20:20）

- **保存**：GPU diag17–26 全部证据、补丁、工具已提交 `onyx-ios26` `v0.3.2-diag26`（commit `10db14f`）与内核 `onyx-port`（commit `663a05b`）。本地提交，未 push。
- **GPU 按 K90 方案处理 / 暂停竞态修复**：
  - 保留 K90 路线的 gen8 内核驱动（`bsd/dev/adreno8`）与当前可用快照：干净轮次可完成桌面 + Metal fence + 纹理分配；失败轮次是已知的 SMMU 写权限竞态（TLB 假说完备度最高，`diag27-tlbiva0` 镜像留档待后续）。
  - 不再为 GPU 竞态新增试验轮次；后续如再动，按 `docs/backlog` G4–G8 与 `diag27` A/B 继续。
  - K90 方案里的降级兜底（GPU 失败时 CPU 软渲染保桌面可见）暂未实现，列入 backlog。
- **主线切到 K90 方案 S3–S8 的外设移植**：内核树里 `annibale_nvt.c / annibale_battery.c / annibale_input.c / annibale_ufs*.c / annibale_cpufreq.c / annibale_goodix.c` 已完成 onyx 适配；其余（音频、震动、亮度、传感器、Wi-Fi/BT、基带、相机、指纹）仍是 K90 代码或未接入，按批次推进。

## 1. 现状总表（代码状态 × onyx 硬件真值）

| 子系统 | onyx 硬件真值（证据锚点） | 内核树现状 | 批次 |
|---|---|---|---|
| 触摸 | Novatek NT38771，`NVT-ts-spi@a90000`（`live-merged.dts:20535`），IRQ 78；`annibale_nvt.c` 已 onyx 化，`ONYX_NVT_MAX_TOUCHES=10`，`touchscreen=3` | ✅ 驱动在跑（日志 `onyx-touch: firmware ready`），触点/手势链未验收 | B1 |
| 电量/充电 | `ti,bq27z561_master@55`（DTS:21123）、`smb1398_1_iin` | ✅ `annibale_battery.c` onyx 化，`battery=1` 日志 `BQ27Z561 SOC=67% V=4062mV` | B0 已通 |
| 显示 | 面板 `o10u_42_02_0a_dsc_vid` 1280×2772@120Hz DSC 640×12，背光 14-bit max 0x3fff（o10u 节点：bl-min 0x0f / bl-max 0x3fff / fac 0x2aae / init 0x4cc / inverted-dbv） | 🟡 MiniFramebuffer 点亮桌面，`bl_force_on=1`；**B2 diag28 已把 DCS/Backlight 量程从 K90 的 5..0x1a5e 改为 0x0f..0x3fff**，待上机 | B2 |
| 背光/手电（torch） | K90：PMIC SPMI flash；onyx：DTS `led/flash` 节点待核实（`annibale_torch.c` 现为 K90 PMIC 通道） | ❌ 未接入 | B2 |
| 震动（haptic） | AW8697 @ `qupv3_se5_i2c: i2c@a94000` 地址 `0x5A`（DTS:20652），固件 `aw8697_haptic.bin` / `aw8697_rtp_1.bin`（inventory 4101/120000 B）；同总线另有 `sih_haptic_688X@6b` | ❌ K90 `annibale_haptic.c` 是 PMIC hv-haptics（PMIH010X），与 onyx 不同源，需新写 I2C 驱动 | B3 |
| 音频 | 功放 SIA91xx：`sipa_i2c_L@6C` / `sipa_i2c_R@6D` @ `qupv3_se15_i2c: i2c@89c000`（DTS:21303/21311），固件 `sipa.bin`、`aw882xx_acf.bin`；K90 是 TFA9866 + Codec，不同 | ❌ `annibale_speaker=0` 显式关闭；K90 amp/Codec 拓扑不适用 | B3 |
| 传感器 | 5 颗：`lsm6dsv`（accel/gyro）、`qmc630x`（mag）、`tsl2522_fb`（ALS+prox）、`sip1328`（back_lux/flicker）、Goodix FOD（`sensors/*`） | 🟡 `annibale_sensors_onyx.c` 已离线移植并编译通过（`sensors_onyx=1`）；SE 引脚探测、ALS DAF 与 SPU 闭环待上机；FOD 归 B5 | B4（FOD→B5） |
| 指纹 | Goodix 光学短焦：`/dev/xiaomi-fp`、IRQ GPIO131 / RESET GPIO130、`pmxr2230_l16` 3.3V、AOI 中心 (646.5,2513) 椭圆 a=100 b=118（`fingerprint/aoi-calibration/aoi-result.json`） | 🟡 `annibale_fp_onyx.c` 阶段 1 已离线编译（K90 ABI 反汇编取证，`/dev/annibale-fp` 0600 + FOD/AOI/WAIT_FINGER）；Goodix QTEE TA 认证/录入/匹配未移植（`TA_BRIDGE_PENDING`） | B5 |
| Wi-Fi | WCN7750（DTS `qcom,wcn7750` + `wcn7750/wpss.mdt`），**实测 platform `icnss2` + `qca_cld3_wcn7750`（无 PCI 设备）** | ❌ **结构性不兼容（真机坐实）**：ath12k 仅 QCN9274 + WCN7850(`0x1107`) 且走 PCI；onyx 走 platform icnss2 + 12.5 MB 高通私有 qcacld-3.0 + CNSS QMI，总线与驱动家族全不同 | B6（阻塞/止损） |
| 蓝牙 | WCN7750 `/dev/ttyHS0`、`hci_version 6.0`（`sysfs/net-bt-input.txt`） | 🟡 SE14 `0x898000` 同代，引脚已按 onyx DTB 改为 GPIO40–43 并编译；固件名/GCC 时钟偏移待补采 | B6 |
| 基带 | `qcom,tuna-modem-pas@04080000`，MPSS.DE.7.0（X75 代），双卡 IMEI 并存；**实测无 MHI**（`/sys/class/mhi` 不存在），走 PAS + SMP2P/IPCC + QMI + IPA/rmnet | ❌ K90 `annibale_mhi.c` 路径不适用；SMEM `0x81d00000`/IPCC `0x406000`/PAS `0x04080000` 底层窗口与 K90 相同，差异在 MPSS 固件与 QMI 服务 | B7 |
| 相机 | 6 个 sensormodule：`onyx_aac_imx882_wide_ii`、`onyx_ofilm_imx882_wide_i`、`onyx_aac_ov08f_ultra_i`、`onyx_sunny_ov08f_ultra_ii`、`onyx_aac_ov20b40_front_i`、`onyx_sunny_ov20b40_front_ii` + GT9764 对焦、GT24P 系 EEPROM（inventory） | ❌ K90 `camsensor.py`/`annibale_camera.c` 为 K90 模组 | B8 |
| 持久双系统 | 分区已建（darwin 16G / darwin_var 240G / darwin_nvram 32M） | ❌ 仅 RAM-only | B9 |
| GPU | Adreno 825（真值已闭环） | 🟡 干净轮可用；SMMU 竞态暂停 | 冻结 |

## 2. 批次（每批独立上机、单变量、留证）

- **B1 触摸多点与手势**：用 `touchscreen=3` 现行驱动录 `input_fps` / 手势；对齐 K90 的 `gestures.py` 判据；不改硬件值。验收：5 点、≥120Hz、Back/Home/CC 手势生效。
- **B2 亮度 / 原彩 / 手电**：量程真值已改（diag28，`0x0f..0x3fff`，见 `docs/progress/2026-12-28-b2-backlight-onyx-range.md`），待上机；原彩/手电未做，下一步核 DTS `led/flash` 节点决定 `annibale_torch.c` 复用还是新写。
- **B3 震动 + 音频**：AW8697 I2C 驱动**阶段 1 已完成**（diag29：探测/初始化/RAM 波形/`/dev/onyx-haptic` 增益播放，待上机，见 `docs/progress/2026-12-28-b3-aw8697-driver.md`）；阶段 2 接 iOS `/dev/annibale-haptic` 契约；音频 SIA91xx 双功放调研未开始。
- **B4 传感器**：架构/硬件对照、真值补采与 **`annibale_sensors_onyx.c` 离线移植已完成**（`docs/analysis/2026-12-28-b4-sensors-onyx-plan.md`、`...-truth.md`、`docs/progress/2026-12-28-b4-sensors-onyx-driver.md`）：lsm6dsv=SPI(bus 3, CS0, 9600kHz, IRQ GPIO136)、qmc630x=I2C 0x2C(bus 2, IRQ 119)、tsl2522=I2C 0x39(bus 4, IRQ 154)、sip1328=I2C 0x5B(bus 8, IRQ 35)；三份官方数据手册已归档并裁决 QMC6308 寄存器冲突。XNU 编译链接通过（0 error/0 warning）；`boot-arg sensors_onyx=1` 启用，复用 K90 `/dev/annibale-sensors` 与 sysctl ABI。剩余上机项：bus_instance→SE 引脚 ACK/WHO_AM_I 定案、tsl2522 raw→lux DAF 关联与 SPU/HID 闭环、接近检测归属确认。
- **B5 指纹**：K90 真实节点经 `payload/kernel.bin` / `fptool` 反汇编取证为 `/dev/annibale-fp`（非早期文档中的 `/dev/turbo-fp`），门控 `mesa`、entitlement `com.apple.private.applemesa.allow`、`biometrickitd` 路径。阶段 1 `annibale_fp_onyx.c` 已完成并编译（`/dev/annibale-fp` ABI + GPIO130/131 + NVT 触摸 FOD AOI 联动 + `WAIT_FINGER` + sysctl）；阶段 2 待从真机 `/vendor/firmware`/QTEE 提取 Goodix TA app/UUID 与 `GF_CMD_*`，复用 `annibale_qtee.c` 做 TA 桥，再接 MiniAKS/MiniACM。AOI 用已标定值 `(646.5,2513)` / `a=100,b=118` / `[546,2395,747,2631]`。
  - 2026-12-28 前置条件**已闭环**：本地 K90 v0.3.9 发布包不含 `annibale_fp.c/.h`，先从 `kernel.bin` + `fptool` 反汇编取证；随后按用户许可从上游 GitHub 内核子模块 `iola1999/hackios-xnu-kernel-redmi-k90-annibale` (`k90-port`, commit `dbeeae4b`) 取回官方 `annibale_fp.h` + `annibale_fp.c` + `_hw/_ids/_km.inc`（归档于 `evidence/Turbo4Pro/k90-upstream-fp/`）。12 个 ioctl 编号与反汇编 100% 吻合，但 `GET_STATUS` 结构字段布局与反汇编推定不同，已按官方头纠正为 `sys/annibale_fp_abi.h` 并重新编译验收。
- **B6 Wi-Fi / BT**：真值与差异见 `docs/analysis/2026-12-28-b6-wcn7750-truth-gaps.md` 与 `2026-12-28-live-android-capture-truth.md` §1。真机实测无 PCI 设备，WCN7750 走 `icnss2` 平台驱动 + `qca_cld3_wcn7750`（qcacld-3.0，12.5 MB）+ CNSS QMI；Wi-Fi 结构性不兼容坐实，禁止改 ath12k ID 硬套。BT UART 已按 onyx DTB 适配 GPIO40–43（`annibale_bt_uart.c` 编译通过），全固件目录未见 WCN7750 BT rampatch/NVM，固件名与 GCC `QUP2_S6` 偏移维持待定案。
- **B7 基带**：真机实测无 MHI，K90 `annibale_mhi.c` 不适用；SMEM `0x81d00000` / IPCC `0x406000` / PAS `0x04080000` 与 K90 同窗口，后续走 PAS remoteproc + SMP2P/IPCC + QMI + IPA/rmnet + 双卡 WDS。
- **B8 相机**：从 6 个 `onyx_*` sensormodule 提取寄存器表，ISP/CSID 按 DTS 重写。
- **B9 持久双系统**：B 槽写入、开机菜单、NVRAM/panic 持久化。

## 3. 纪律

1. 每个驱动只改「硬件真值 / 节点 / boot-arg 开关」，不照搬 K90 常量；真值必须落到行级证据（DTS 行号、sysfs 文件、inventory 路径）。
2. 每个批次留一份 `docs/progress/` 记录 + 判据进 `tools/check_capture.py`；未上机的一律标「待验证」。
3. 前一批未过判据不启下一批；GPU 相关改动冻结。
