# B1–B9 离线移植三遍验收快照（2026-12-28 22:00）

> 范围：GPU 冻结（保留 `v0.3.2-diag26` / `diag27-tlbiva0` 证据），本表只覆盖 K90 外设路线 B0–B9。
> **全部条目均为离线代码/真值补采与编译验收，未上机运行 iOS**；任何「已实现」仅指源码与静态编译通过。

## 第一遍：源码与真值对照（行级证据）

| 批次 | 代码落地 | 真值锚点 | 结论 |
|---|---|---|---|
| B0 电量/充电 | `annibale_battery.c` onyx 化 | `ti,bq27z561_master@55`（DTS 21123） | 真机已跑 `BQ27Z561 SOC=67%` |
| B1 触摸 | `annibale_nvt.c` onyx 化，`touchscreen=3`；B5 增加原始坐标 FOD 钩子 | NT38771 @ `NVT-ts-spi@a90000`（DTS 20535），IRQ 78 | 驱动在跑，多点/手势待验 |
| B2 背光 | `MiniFramebufferDCS.inc` / `MiniAppleARMBacklight.cpp`：`0x0f..0x3fff`，DCS_TEST `0x4cc` | `o10u` 面板节点 | diag28 待上机 |
| B2 手电 | `annibale_torch.c` onyx 分支：`300 mA / 5 mA/步 / IRESOLUTION bit0=1`，门控开放 | DTS 9366–9488、34703–34719、8808–8810 | 本轮新增，编译通过，待上机 |
| B3 震动 | `annibale_aw8697.c` 阶段 1 + 48 kHz PCM `/dev/annibale-haptic` 契约 | AW8697 `0x5a` @ `a94000.i2c`，`aw8697_haptic.bin` | diag29/diag30 待上机 |
| B3 音频 | 维持 `annibale_speaker=0`，不改 `annibale_audio_amp.c` | AW882XX@34/35 + SIA91xx@6C/6D（DTS 21303–21352） | 本轮裁决为不同源；固件已归档 |
| B4 传感器 | `annibale_sensors_onyx.c`（`sensors_onyx=1`），复用 `/dev/annibale-sensors` + sysctl ABI | 4 芯片 DTS/odm-config + 三份官方数据手册 | 编译通过；SE→bus 待 iOS ACK |
| B5 指纹 | `annibale_fp_onyx.c` + `annibale_fp_abi.h`（`mesa_onyx=1`），12 ioctl 与上游 100% 吻合 | GPIO130/131，AOI `(646.5,2513)`，`gfonyx` TA；已从 `libgf_hal.so` 还原 `GF_TARGET_*`/`GF_CMD_*`、`{cmd_class,id0}` 命令头与 Ion/`sb_buf` 分工、`GF_CMD_AUTH_*` 请求负载、模板 28 B 头与 IEEE CRC32 大端写回、`auth_token` 9 B PDU 与 RPMB 体系、`keymaster64` 握手 `{0x205,0x2}`、`.mdt` 小米三级 ECDSA P-256 签名链（全部分片已补齐）、DTS QSECom 20 MB/200 MB；由 `tz.mbn`/`libQSEEComAPI.so`/`libminkdescriptor.so` 还原 Android 17 `/dev/smcinvoke` + UID 122 加载调用约定与安全世界 SPI，真机 FOD props 与 `FP_IOC_*_SPI_CLK` | 阶段 1 编译通过；加载链与模板外层已证但 iOS 侧 UID 122 五项缺项只有实施方案、未落代码，模板内部加密布局仍缺，ENROLL/MATCH 仍 `EOPNOTSUPP` |
| B6 Wi-Fi | 不改 ath12k | 无 PCI；`icnss2` + `qca_cld3_wcn7750`（12.5 MB qcacld-3.0） | 结构性不可移植，止损 |
| B6 蓝牙 | `annibale_bt_uart.c` GPIO40–43；`annibale_bt_hci.c` 固件模板不改 | `/vendor/bt_firmware/image/hmtbtfw20.tlv` 等 + SE14 `0x898000` | 本轮补采纠错：固件同构已证；GCC 偏移待验 |
| B7 基带 | `annibale_modem.c` + `_boot.inc` onyx 内存真值分支，门控开放，默认 `modem=0` | SMEM `0x81d00000`/IPCC `0x406000`/PAS `0x04080000`/MPSS `0x88100000`/DTB `0x94e00000`/DSM1 `0x84a00000` | 本轮新增，编译通过；PAS ID 待 TZ 实证 |
| B8 相机 | 未写驱动 | 6 sensormodule + 6 tuned + 14 驱动 `.so` 已归档；本轮取证 0x28 B 寄存器结构、IMX882 `0x0b8e..0x0b95`、OV20B40 17 个曝光/增益寄存器、sensormodule 容器与参数表，证伪伪寄存器常量 | 部分寄存器真值已证，完整初始化表仍缺，驱动未移植 |
| B9 持久双系统 | 未实现 | 分区 `darwin 16G / darwin_var 240G / darwin_nvram 32M` | 待做 |

## 第二遍：编译与产物一致性

- 最终镜像 `mach.development.bcm2837` sha256
  `c8f03fa074713b69110aa6ed4294bc240d5fe6934abed7eb5b23561f287744b4`（含 B2 手电 + B7 基带）。
- 单独 B2 手电验收镜像 sha256 `9e8f7f8f8155f91589d6f42642297ec742836bde6d219e6a77a0f1c34f4dc1d7`；
  B4 传感器 `29ce309c...`、B5 ABI 纠错 `ad6bd092...` 均已归档在对应 progress 文档。
- `./xnu26/build-macos.sh` 最终 `rc=0`；本轮新增代码 0 error / 0 warning
  （`annibale_modem_dev.inc` 的 `-Wshorten-64-to-32` / `-Wcast-align` 与 `annibale_modem_init`
  无原型告警为 K90 原有代码风格，非本轮引入）。
- `xnu26/prepare-build-root.py` 幂等小修，仅将 `mkdir(exist_ok=True)` 改为先判 `is_dir()`。

## 第三遍：前后逻辑与发布边界

- 已消除的两处旧结论矛盾（全文 Grep 无残留）：
  1. B6 BT 固件「未见 / 命名待定案」→ 补采 `/vendor/bt_firmware` 后证实同构；
  2. B7「K90 `annibale_mhi.c` 不适用」→ K90 本无该文件，实际为 PAS/SMEM/IPCC/QMI 同构路径。
- 明确不伪造的能力：B5 Goodix `gfonyx` TA 桥与 ENROLL/MATCH（命令号、UID 122 加载链、AUTH 负载与模板外层容器已证 ≠ 认证可用）、B6 Wi-Fi `wlan0`、B3 音频输出、B8 相机成像（部分寄存器已证 ≠ 初始化表完整）、B9 双系统持久化。
- 本轮新增八份文档：`docs/analysis/2026-12-28-b5-gfonyx-ta-protocol.md`、
  `docs/analysis/2026-12-28-b5-gfonyx-keystore-signing.md`、
  `docs/analysis/2026-12-28-b5-qtee-apploader-spi-truth.md`、
  `docs/analysis/2026-12-28-b5-gf-auth-payload-template.md`、
  `docs/analysis/2026-12-28-b5-ios-uid122-apploader-chain.md`、
  `docs/analysis/2026-12-28-b5-gf-template-binary-layout.md`、
  `docs/plan/2026-12-28-b5-ios-uid122-implementation-plan.md`、
  `docs/analysis/2026-12-28-b8-camera-register-truth.md`；旧文档 B5/B8 结论已同步更新并纠正
  `0x205` 握手包高半字误读、「缺 QSEE SPI listener」层级误判，以及 `sendCommand` 把 `cmd_buf`
  误写到 `sb_buf` 与命令头未拆 `{cmd_class,id0}` 的问题，无「仍缺 `GF_CMD_*` 数值」「仍缺
  `GF_CMD_AUTH_*` 负载」「不猜寄存器表」等过期断言残留。
- 所有 `boot-arg` 默认关闭新增 onyx 路径（除已上机验证的 `touchscreen=3` / `battery=1` / `bl_force_on=1`），
  统一上机时按 B1→B9 逐批单变量开启并留证。
