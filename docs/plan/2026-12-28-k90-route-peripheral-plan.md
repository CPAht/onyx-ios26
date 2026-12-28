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
| 背光/手电（torch） | `pmxr2230_flash@ee00`（`qcom,qti-pm8350c-flash-led`，SPMI slave 1/PPID 0x1ee 同 K90）；torch0 `max=300mA` / `ires=5mA`、camera-flash0/1 `torch-source=<0x3d8>`（DTS 9366–9488、34703–34719） | 🟡 `annibale_torch.c` 已按 onyx 电流真值分支并开放平台门控，编译通过，待上机点亮（见 `docs/progress/2026-12-28-b2-torch-onyx-truth.md`） | B2 |
| 震动（haptic） | AW8697 @ `qupv3_se5_i2c: i2c@a94000` 地址 `0x5A`（DTS:20652），固件 `aw8697_haptic.bin` / `aw8697_rtp_1.bin`（inventory 4101/120000 B）；同总线另有 `sih_haptic_688X@6b` | ❌ K90 `annibale_haptic.c` 是 PMIC hv-haptics（PMIH010X），与 onyx 不同源，需新写 I2C 驱动 | B3 |
| 音频 | AW882XX 双功放 `@34/@35`（status=okay）+ SIA91xx `@6C/@6D` @ `qupv3_se15_i2c: i2c@89c000`（DTS:21303–21352）；WCD9378/WCD939X + SoundWire；固件 `aw882xx_acf.bin` (366832 B)、`sipa.bin` (4740 B) 已归档 | ❌ `annibale_speaker=0` 维持关闭；K90 `annibale_audio_amp.c` 为 TFA9865/6 + SIA9197x @6c/6e，结构性不同源，不硬套（见 `docs/analysis/2026-12-28-b3-audio-sia-aw882-truth.md`） | B3 |
| 传感器 | 5 颗：`lsm6dsv`（accel/gyro）、`qmc630x`（mag）、`tsl2522_fb`（ALS+prox）、`sip1328`（back_lux/flicker）、Goodix FOD（`sensors/*`） | 🟡 `annibale_sensors_onyx.c` 已离线移植并编译通过（`sensors_onyx=1`）；SE 引脚探测、ALS DAF 与 SPU 闭环待上机；FOD 归 B5 | B4（FOD→B5） |
| 指纹 | Goodix 光学短焦：`/dev/xiaomi-fp`、IRQ GPIO131 / RESET GPIO130、`pmxr2230_l16` 3.3V、AOI 中心 (646.5,2513) 椭圆 a=100 b=118（`fingerprint/aoi-calibration/aoi-result.json`） | 🟡 `annibale_fp_onyx.c` 阶段 1 已离线编译（K90 ABI 反汇编取证，`/dev/annibale-fp` 0600 + FOD/AOI/WAIT_FINGER）；Goodix QTEE TA 认证/录入/匹配未移植（`TA_BRIDGE_PENDING`） | B5 |
| Wi-Fi | WCN7750（DTS `qcom,wcn7750` + `wcn7750/wpss.mdt`），**实测 platform `icnss2` + `qca_cld3_wcn7750`（无 PCI 设备）** | ❌ **结构性不兼容（真机坐实）**：ath12k 仅 QCN9274 + WCN7850(`0x1107`) 且走 PCI；onyx 走 platform icnss2 + 12.5 MB 高通私有 qcacld-3.0 + CNSS QMI，总线与驱动家族全不同 | B6（阻塞/止损） |
| 蓝牙 | WCN7750 `/dev/ttyHS0`；独立分区 `/vendor/bt_firmware/image/` 含 `hmtbtfw20.tlv/.ver`、`hmtnv20.bin`+板级 NVM（HAMILTON 2.0.1）、`ornbtfw10.*`（ORNE 1.0.0） | 🟡 SE14 `0x898000` 同代，引脚 GPIO40–43 已编译；固件命名与 K90 `annibale_bt_hci.c` 同构已证实并归档，GCC `QUP2_S6` 偏移仍待 iOS 侧实证；`fw/` 打包待接 | B6 |
| 基带 | `remoteproc-mss@04080000`，MPSS.DE.7.0-CN 双卡；**实测无 MHI**；SMEM `0x81d00000/0x200000`、IPCC `0x406000`、GLINK IPCRTR、`modem.mdt`/`modem_dtb.mdt` 与 K90 相同；MPSS `0x88100000/0xcd00000`、DTB `0x94e00000/0x80000`、DSM1 `0x84a00000/0x3700000`，无 DSM2（DTS 152–229、3599–3634、7620） | 🟡 **纠错**：K90 本无 `annibale_mhi.c`，`annibale_modem.c` 同为 PAS+SMEM/GLINK/IPCC/QMI；已按 onyx 内存真值做平台分支并开放门控、编译通过；PAS ID 与 IPA/ADSP 闭环待上机（见 `docs/progress/2026-12-28-b7-modem-onyx-pas.md`） | B7 |
| 相机 | 6 组 sensormodule + 6 组 tuned + 14 个 sensor/actuator/eeprom `.so` 已归档；5 CSIPHY + 2 CCI；已取证 0x28 B 写寄存器结构、IMX882 `0x0b8e..0x0b95`、OV20B40 17 个曝光/增益寄存器 | ❌ 部分寄存器真值已证，完整上电/初始化表与 camcc/CSIPHY 时钟仍缺、驱动未移植；K90 `annibale_camera.c` 面向 OV50E/前置 OV20B，拓扑不同（见 `2026-12-28-b8-camera-sensormodule-truth.md`、`2026-12-28-b8-camera-register-truth.md`） | B8 |
| 持久双系统 | 分区已建（darwin 16G / darwin_var 240G / darwin_nvram 32M） | ❌ 仅 RAM-only | B9 |
| GPU | Adreno 825（真值已闭环） | 🟡 干净轮可用；SMMU 竞态暂停 | 冻结 |

## 2. 批次（每批独立上机、单变量、留证）

- **B1 触摸多点与手势**：用 `touchscreen=3` 现行驱动录 `input_fps` / 手势；对齐 K90 的 `gestures.py` 判据；不改硬件值。验收：5 点、≥120Hz、Back/Home/CC 手势生效。
- **B2 亮度 / 原彩 / 手电**：背光量程真值已改（diag28，`0x0f..0x3fff`，见 `docs/progress/2026-12-28-b2-backlight-onyx-range.md`）；手电已核实与 K90 同 PMIC 模块族并按 onyx torch0 `300 mA / 5 mA` 步进适配编译通过（`docs/progress/2026-12-28-b2-torch-onyx-truth.md`）；两者均待上机。原彩未做。
- **B3 震动 + 音频**：AW8697 I2C 阶段 1/2 已离线完成（diag29 + `/dev/annibale-haptic` 48 kHz PCM 契约，待上机，见 `docs/progress/2026-12-28-b3-aw8697-driver.md`、`...-ios-actuator-contract.md`）；音频真值已补采并裁决为 AW882XX@34/35 + SIA91xx@6C/6D，与 K90 TFA986X 不同源，维持 `annibale_speaker=0`（见 `docs/analysis/2026-12-28-b3-audio-sia-aw882-truth.md`）。
- **B4 传感器**：架构/硬件对照、真值补采与 **`annibale_sensors_onyx.c` 离线移植已完成**（`docs/analysis/2026-12-28-b4-sensors-onyx-plan.md`、`...-truth.md`、`docs/progress/2026-12-28-b4-sensors-onyx-driver.md`）：lsm6dsv=SPI(bus 3, CS0, 9600kHz, IRQ GPIO136)、qmc630x=I2C 0x2C(bus 2, IRQ 119)、tsl2522=I2C 0x39(bus 4, IRQ 154)、sip1328=I2C 0x5B(bus 8, IRQ 35)；三份官方数据手册已归档并裁决 QMC6308 寄存器冲突。XNU 编译链接通过（0 error/0 warning）；`boot-arg sensors_onyx=1` 启用，复用 K90 `/dev/annibale-sensors` 与 sysctl ABI。剩余上机项：bus_instance→SE 引脚 ACK/WHO_AM_I 定案、tsl2522 raw→lux DAF 关联与 SPU/HID 闭环、接近检测归属确认。
- **B5 指纹**：K90 真实节点经 `payload/kernel.bin` / `fptool` 反汇编取证为 `/dev/annibale-fp`（非早期文档中的 `/dev/turbo-fp`），门控 `mesa`、entitlement `com.apple.private.applemesa.allow`、`biometrickitd` 路径。阶段 1 `annibale_fp_onyx.c` 已完成并编译（`/dev/annibale-fp` ABI + GPIO130/131 + NVT 触摸 FOD AOI 联动 + `WAIT_FINGER` + sysctl）；阶段 2 的 TA 名 `gfonyx`、`GF_TARGET_*`/`GF_CMD_*` 精确编号已从 `libgf_hal.so` 反汇编取证（`docs/analysis/2026-12-28-b5-gfonyx-ta-protocol.md`）；续篇还原第二 TA `keymaster64` 路径 `/vendor/firmware_mnt/image` 与握手 `{0x205,0x2}`、`gfonyx.mdt` 小米三级 ECDSA P-256 签名链、DTS QSECom 20 MB/200 MB 保留内存（`...-keystore-signing.md`）；再续篇由 `tz.mbn`/`libQSEEComAPI.so`/`libminkdescriptor.so`/真机日志还原 Android 17 `/dev/smcinvoke` + compat apploader UID 122 + `op=2, arginfo=0x1011` + `/dev/dma_heap/qcom,qseecom(-ta)` 加载链，并纠正 `qsee_spi_*` 属安全世界 SVC 而非 HLOS listener（`...-qtee-apploader-spi-truth.md`）；最新补采纠正 `cmd_buf` 走 Ion carveout、64 B `sb_buf` 仅元数据，还原 `{cmd_class,id0}` 命令头、`GF_CMD_AUTH_*` 请求负载与模板容器/RPMB 存储体系（`...-gf-auth-payload-template.md`），并逐项对照 iOS 侧 UID 122 加载链 5 项缺口（`...-ios-uid122-apploader-chain.md`）；最新补采解出模板 28 B 头、IEEE CRC32 大端写回与 `auth_token` 9 B PDU（`...-gf-template-binary-layout.md`，`gfonyx` 全部分片已补齐），并形成 iOS 侧 5 项缺项的 P1–P5 实施方案（`...-b5-ios-uid122-implementation-plan.md`，尚未落内核代码）。仍缺模板内部加密布局、iOS 侧 UID 122 外部 TA 加载 / DMA heap / SMCInvoke 客户端与 QUP SE4/XPU/时钟门控，暂不接 MiniAKS/MiniACM。AOI 用已标定值 `(646.5,2513)` / `a=100,b=118` / `[546,2395,747,2631]`。
  - 2026-12-28 前置条件**已闭环**：本地 K90 v0.3.9 发布包不含 `annibale_fp.c/.h`，先从 `kernel.bin` + `fptool` 反汇编取证；随后按用户许可从上游 GitHub 内核子模块 `iola1999/hackios-xnu-kernel-redmi-k90-annibale` (`k90-port`, commit `dbeeae4b`) 取回官方 `annibale_fp.h` + `annibale_fp.c` + `_hw/_ids/_km.inc`（归档于 `evidence/Turbo4Pro/k90-upstream-fp/`）。12 个 ioctl 编号与反汇编 100% 吻合，但 `GET_STATUS` 结构字段布局与反汇编推定不同，已按官方头纠正为 `sys/annibale_fp_abi.h` 并重新编译验收。
- **B6 Wi-Fi / BT**：真值与差异见 `docs/analysis/2026-12-28-b6-wcn7750-truth-gaps.md`、`2026-12-28-live-android-capture-truth.md` §1 与纠错文档 `docs/progress/2026-12-28-b6-bt-firmware-correction.md`。Wi-Fi 无 PCI，走 `icnss2` + `qca_cld3_wcn7750` + CNSS QMI，结构性不兼容坐实，禁止改 ath12k ID。BT UART 已按 onyx DTB 适配 GPIO40–43；**补采纠错**：独立 `/vendor/bt_firmware` 分区存在 `hmtbtfw20.tlv/.ver`、`hmtnv20.bin`/板级 NVM，命名与 `annibale_bt_hci.c` 同构，不再「固件名待定」；GCC `QUP2_S6` 偏移与 `fw/` 打包仍待实证。
- **B7 基带**：**纠错**：K90 实际并无 `annibale_mhi.c`，`annibale_modem.c` 本就是 PAS + SMEM GLINK IPCRTR + IPCC + SMP2P + QMI，与 onyx 同构（SMEM `0x81d00000` / IPCC `0x406000` / PAS `0x04080000` / `modem.mdt` 全同）。已按 onyx DTS 的 MPSS `0x88100000/0xcd00000`、DTB `0x94e00000/0x80000`、DSM1 `0x84a00000/0x3700000`、无 DSM2 做平台分支并编译通过；PAS ID 与 IPA/ADSP 闭环待上机（见 `docs/progress/2026-12-28-b7-modem-onyx-pas.md`）。
- **B8 相机**：6 组 sensormodule + 6 组 tuned + 14 个驱动 `.so` 已归档；已解码 sensormodule 容器与 QTI 0x28 B 写寄存器结构，实证 IMX882 模式切换 `0x0b8e..0x0b95` 与 OV20B40 曝光/增益寄存器 17 个，并证伪日志行号/参数 ID 伪寄存器表（`docs/analysis/2026-12-28-b8-camera-sensormodule-truth.md`、`...-register-truth.md`）；完整初始化表仍缺，驱动未移植。
- **B9 持久双系统**：B 槽写入、开机菜单、NVRAM/panic 持久化。

## 3. 纪律

1. 每个驱动只改「硬件真值 / 节点 / boot-arg 开关」，不照搬 K90 常量；真值必须落到行级证据（DTS 行号、sysfs 文件、inventory 路径）。
2. 每个批次留一份 `docs/progress/` 记录 + 判据进 `tools/check_capture.py`；未上机的一律标「待验证」。
3. 前一批未过判据不启下一批；GPU 相关改动冻结。
