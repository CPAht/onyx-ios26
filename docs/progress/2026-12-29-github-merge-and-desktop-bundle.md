# 2026-12-29：进展合并到 GitHub 与桌面归档整理

## 1. 合并范围

目标仓库：`https://github.com/CPAht/onyx-ios26`（分支 `main`）。
合并前远端 `main = 45111cfb251967001b7d3fe41566741cd77505ac`，本地工作库在此基础上 ahead 24 个提交（最新 `66f2821`），为 fast-forward 合并，无冲突、无强推。

除本地 24 个已提交进展外，本次把内核树 `onyx-port` 在 `663a05b..HEAD` 的 **11 个尚未入库提交**补导出到 `patches/kernel/0026`–`0036`，补齐「文档 + 补丁 + 工具」的一致视图：

| 补丁 | 内核提交 | 内容 |
|---|---|---|
| `0026` | `12e9646` | B2 背光量程真值（`bl-min 0x0f / bl-max 0x3fff / init 0x4cc`） |
| `0027` | `938bed1` | B3 AW8697 stage1 驱动（`annibale_aw8697.c`） |
| `0028` | `c6560dd` | B3 AW8697 stage2 48 kHz `/dev/annibale-haptic` 流契约 |
| `0029` | `b9e2ed2` | B4 传感器岛驱动 `annibale_sensors_onyx.c`（4 芯片、SE 探测、出厂标定） |
| `0030` | `8c07e87` | B5 Goodix FOD stage1 `annibale_fp_onyx.c`（GPIO130/131、AOI、WAIT_FINGER） |
| `0031` | `db37cd4` | B6 BT UART GPIO40–43 真值与 SE14 `0x898000` 平台选择 |
| `0032` | `972c9ab` | B5 `/dev/annibale-fp` ABI 对齐上游官方 `annibale_fp.h`（`dbeeae4b`），修 GET_STATUS 布局 |
| `0033` | `8d3eef5` | B2 手电 300 mA/5 mA 真值 + B7 基带 PAS 内存区 |
| `0034` | `1f2e5c8` | AW8697 probe 移至 `annibale_usb_debug_init()` 之后 |
| `0035` | `8236a73` | AW8697 I²C 分步诊断、开漏 IO bit、GPIO38 复位极性、5 µs 时序 |
| `0036` | `b2fd8d6` | GPU 零地址解映射致命链修复 + `NO_RANGE why=range|conflict` 细因 |

编号 `0025` 已在 `patches/usbcdc/`，`patches/kernel/` 从 `0026` 续接，不冲突。

## 2. 同步更新的索引

- `patches/README.md`：补丁表更新至编号 `0036`（本目录 35 个，`0025` 在 `usbcdc/`），写明 `0024` 与 `0026`–`0036` 的应用顺序，移除「内核改动未导出」的过时说明；
- `README.md`：§1 现状改为 2026-12-29 结论（GPU 致命链切断、`diag35`/`diag36g` PASS、B2–B7 离线落地但未验收），§2 支持状态按实证修正，§6 补丁数量改为 36；
- `CHANGELOG.md`：追加 `diag35`/`diag36g`、`diag26`/`diag31`–`34`、`diag27`–`30`、`diag18`–`26` 与 K90 外设阶段条目，含关键 sha256 与判据；
- `docs/README.md`：保持 12-29 各专题入口最新。

## 3. 验收边界（不得误读）

- **通过**：`diag35`、`diag36g` GPU/Metal/BootUI 判据；`diag26` SMMU 竞态复跑 PASS（偶发，未归因）；内核构建 `rc=0`。
- **未通过 / 未验收**：B2 背光/手电（`dcs:` 0 条）、B3 AW8697（`addr_w 0xb4` NACK）、B4/B5/B7 合并开关臂（diag36 系列 0 字节）。合并驱动**不能**称为统一验收通过。
- 所有上机为 RAM-only `fastboot boot`，未写分区、未刷写镜像。

## 4. 桌面归档

桌面整理目录：`/Users/ht/Desktop/onyx-ios26-进展汇总-2026-12-29/`，按「总览 → 文档 → 补丁 → 工具 → 元数据 → 完整仓库副本 → 证据索引」分层，便于离线翻阅与直接继续开发；原始 250 MB 证据目录仍留在 `/Users/ht/Desktop/适配ios26/evidence/`，归档中只给索引与关键路径，不复制大文件。
