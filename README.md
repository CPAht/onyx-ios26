<div align="center">

**简体中文** · [English](README.en.md)

# Redmi Turbo 4 Pro 运行原生 iOS 26

**`onyx-ios26` · XNU 12377.121.6 + 原版 iOS 26.6.2 (23G90)**

把 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **Redmi Turbo 4 Pro / POCO F7（骁龙 8s Gen 4 / SM8735，代号 `onyx`）**，Android 保留在原槽位，iOS 走另一槽位。

![status](https://img.shields.io/badge/status-bring--up-orange) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) ![kernel](https://img.shields.io/badge/XNU-12377.121.6-blue) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[现状](#1-现状2026-12-31) · [支持状态](#2-支持状态) · [在别人的手机上复现](#3-在别人的手机上复现) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **这一版还不是能日常用的系统。** 目前能做到：把 v7-touch2 基线之上的 Touch ID 诊断镜像写入 B 槽 `boot_b`，真机出现双系统菜单并进入 iOS 26，SpringBoard 起来、桌面图标和壁纸画出来、BootUI 覆盖层正常退出、Metal 纹理/命令缓冲连续分配并执行成功、触摸事件持续上报、SIM 卡可在系统内显示；设置页已显示「触控 ID 与密码」和「添加指纹…」，Touch ID 已推进到 KeyMint Gatekeeper enroll handler，但点击后仍立即失败（返回 `-30`）。**Wi‑Fi 能开关但搜不到/连不上，蓝牙打不开，指纹尚未录入成功、无模板与解锁，第三方 App 可用性、音频、相机、传感器仍未验收**。A 槽 Android 保持不动，iOS 走 B 槽；回滚可刷回 `boot_b-current-backup.img`。

## 1. 现状（2026-12-31）

双系统引导链已打通，v7-touch2 基线真机可进 iOS；截至 12-31 的主线是 Touch ID 适配与 KeyMint Gatekeeper enroll 诊断，其余无线问题仍待修：

- **双系统引导可用**：`boot_b` 写入 v7-touch2 基线镜像（SHA-256 `4d4a82d0…`）并把活动槽设为 `b`，真机出现 Mi8 风格菜单（Android / iOS / 高级）并进入 iOS；修复了活动槽仍在 `_a`、loader 漏传 `PAYLOAD_BASE=0xA8000000` 导致 `no XNUP payload`、菜单触控校准只读 12 帧即放弃、点卡片直接启动等问题。HyperOS 启动 8 秒后由 root 脚本自动把活动槽切回 `b`，见 [`tools/dual-boot/ios-hyper-service-onyx.sh`](tools/dual-boot/ios-hyper-service-onyx.sh)。
- **当前刷入镜像**：`out-v18-gkdiag/boot-ios-avb.img`（100,663,296 B，SHA-256 `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80`）于 2026-12-31 13:25 写入 `boot_b` 并回读一致，**v18 真机结果待反馈（未验证）**；v18 只增加 QTEE SFS listener / enroll 诊断，不改业务逻辑。最后一个有明确真机失败结论的是 v17：`[ui2] gd=10 ist=7/0 en=21/100 k=-30/1016/3 hm=0 g=-30`，说明已进入 KeyMint Gatekeeper enroll handler `0x5758`，返回 `-30`。
- **Touch ID 当前进展**：已落地 QTEE 兼容层、Goodix 光学 FOD 内核驱动（`/dev/xiaomi-fp`、`/dev/onyx-fp`）、Goodix `1000/1001/1002` 命令、KeyMint 3 HMAC sharing（真机 `hm=0`）、独立 uid=501 Gatekeeper 与 pre/post enroll 框架、`libBKDM1.dylib` / `libhakios-fod.dylib` 用户态注入；设置首页与二级页标题已改为「触控 ID 与密码」，二级页有「添加指纹…」。**点「添加指纹…」仍立即提示失败**，尚未生成模板、未验证/解锁。根因已收敛到 `gk_get_user_data_uid` → `gk_storage_init` → `gk_is_sfs_file_present`/`qsee_get_uptime`/`getDerivedKey(3)`；第一嫌疑是 FS listener 返回的 POSIX `ENOENT=2` 未被 TA 的 `qsee_sfs_error(0)==4` 创建分支接受。逐轮记录见[当前总体进展与 Touch ID v8–v18 状态](docs/progress/2026-12-31-touchid-v8-v18-status.md)，反汇编见 [KeyMint Gatekeeper enroll 路径](docs/analysis/2026-12-31-onyx-keymint-gatekeeper-enroll-path.md)。
- **Wi‑Fi 现状**：内核已链接 `wlfw.o`；开关可开/关、`en0` 存在，但搜不到网络、连不上；旧日志只有 `wifi: the radio is being brought up` 和 `apple80211 ... error 6 / REFUSED 102`，且旧日志来自 v7 之前的启动，需加 `wifi_loud=1` 取本次 `IOSHLOG2` 才能定位 `whole_thread` 卡点。
- **蓝牙现状**：系统里打不开；旧日志停在 `sending /fw/ornbtfw10.tlv ... 506 segments` 后，静态定位到 `receive_event()` 的 deadline 漏洞和 download mode 3 末段等待语义问题，修复代码尚未落地。
- **SIM 已显示**（用户反馈）；通话/数据/短信未验收。
- **GPU 与显示基线**：零地址解映射修复后 `diag35` / `diag36g` PASS（`BO_FAIL=0`、`wrc=0`）；当前 v7/v18 镜像沿用该基线。完整记录见[持久双系统引导与无线/指纹现状](docs/progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md)。

一句话：**现在能从双系统菜单持久进 iOS，Touch ID 已推进到 KeyMint Gatekeeper enroll（v17 返回 -30，v18 诊断待测），但指纹仍未录入成功；Wi‑Fi/蓝牙也还没修好，下一步先看 v18 结果定位 -30，再取新日志修 Wi‑Fi/蓝牙。**

## 2. 支持状态

✅ 可用　🟡 部分可用 / 未验收　❌ 未移植

### 系统、存储与引导

| 状态 | 项目 | 说明 |
| :---: | --- | --- |
| ✅ | 引导链 | Android fastboot → `boot.img`（`ANDROID!` v1，内含 XNUP 载荷）→ Mu-Silicium UEFI（`HackiOS UEFI`）→ `xnuloader` → XNU |
| ✅ | 系统版本 | 用户态来自 iPhone18,2 的 iOS 26.6.2（23G90）Restore IPSW，内核为 XNU 12377.121.6 |
| 🟡 | 根文件系统 | APFS 系统卷只读挂载、SpringBoard 可执行；synthetic 目录别名已修（`diag13`）；`/private/var` 可写链路未验收 |
| 🟡 | 分区 | `darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB 已建，[双系统部署](docs/plan/dual-boot-setup.md) 仍只做了 RAM-only 验证 |
| 🟡 | 持久启动 / 双系统菜单 | v7-touch2 已写入 `boot_b`，真机菜单可选 Android/iOS 并进入 iOS；HyperOS 启动后自动切回 `b` 槽；菜单触摸点击尚未单独抓日志验收 |
| 🟡 | 应用运行 | 纹理分配失败已在 `diag19`/`diag20` 清零；第三方 App 实开与稳定性未验收 |

### 显示、图形与交互

| 状态 | 项目 | 说明 |
| :---: | --- | --- |
| 🟡 | 显示输出 | 面板点亮、桌面可见、120 Hz 面板模式；BootUI 覆盖层在 `diag19`/`diag20` 已正常 dismiss |
| 🟡 | GPU（Adreno 825） | K90 GP 路零地址解映射修复后 `diag35`/`diag36g` PASS（`BO_FAIL=0`、`wrc=0`、BootUI 首启完成）；偶发 SMMU `fsr=0x8` 未归因，`NO_RANGE why=conflict` 非耗尽 |
| 🟡 | 触摸 | `[TouchEvents]` 与 `tl: split` 持续输出；多点、手势、长按落盘未验收 |
| 🟡 | 亮度 / 手电 | B2 背光量程（`0x0f`–`0x3fff`，init `0x4cc`）与手电 300 mA/5 mA 真值已入补丁；`dcs:` 0 条，未取得运行态验收 |
| 🟡 | 声音与触感 | B3 AW8697 驱动与 48 kHz 流契约已落地；iOS 侧 `addr_w 0xb4` NACK（Android `5-005a` 正常），待供电/波形取证 |

### 网络、通信与外设

| 状态 | 项目 | 说明 |
| :---: | --- | --- |
| 🟡 | Wi-Fi | 内核已编入 `wlfw.o`；系统里开关可开/关、`en0` 存在，但搜不到网络、连不上，未修复；需取 v7 新 `IOSHLOG2` |
| 🟡 | 蓝牙 | 系统里打不开；旧日志停在发送 `ornbtfw10.tlv` 506 段之后；`receive_event` deadline 与 mode 3 末段等待问题已定位，修复未落地 |
| 🟡 | 蜂窝 / 基带 | SIM 已能在系统内显示（用户反馈）；通话/数据/短信未验收 |
| 🟡 | 相机 | B8 QTI Chromatix/sensormodule 寄存器真值已取证，驱动未移植 |
| 🟡 | 传感器（IMU / ALS / 接近） | B4 四芯片驱动 `annibale_sensors_onyx.c` 已编译落地；`sensors_onyx=1` 臂 0 字节，未验收 |
| 🟡 | 指纹（Goodix 光学 FOD） | QTEE 兼容层、`/dev/xiaomi-fp`/`/dev/onyx-fp`、Goodix 命令与 KeyMint HMAC sharing 已落地，`hm=0`；设置页已显示「触控 ID 与密码」「添加指纹…」。v17 真机进入 KeyMint Gatekeeper enroll handler `0x5758` 但返回 `-30`，**尚未录入成功、无模板与解锁**；v18 诊断镜像已刷待测 |
| 🟡 | USB | USBCDC 调试串口与 SXNU1 控制通道可用（`qcom-usb-debug=1` / `qcom-usb-control=1`）；`usbmux` 与原生 USB 设备模式未做 |

## 3. 在别人的手机上复现

同机型（`onyx` / POCO F7）可以直接复用这条链路；不同机型必须先把硬件真值换成自己机器的。完整步骤见[体验说明](docs/user-guide.md)，要点：

- **手机**：已解锁 bootloader 并 root（Magisk / KernelSU）；`/data` 至少留出 16 GiB + 自选数据盘的空间；A 槽 Android **不要动**。
- **电脑**：macOS（需要 Xcode 命令行工具，`hdiutil`、`codesign`、Apple clang）；Python 3.10+；`adb` / `fastboot`。
- **不需要**：Xcode 完整 IDE、Docker、越狱工具。
- **流程**：本地从 Apple IPSW 提取 iPhone18,2 的用户态 → 合成 `system26.apfs` → 用本机固件/设备树合成 `boot-ios.img` → **先做 RAM-only `fastboot boot` 验证** → 通过后再按[双系统手册](docs/plan/dual-boot-setup.md)写 `darwin` 分区。

把下面这段发给 AI 编程助手，可以带着走完只读检查与合成：

```text
请先阅读 https://github.com/CPAht/onyx-ios26 的 docs/user-guide.md 和 docs/plan/architecture.md，
先向我确认电脑系统、手机型号与 /data 剩余空间，只读检查设备并提醒备份；合成镜像前逐步说明产物与校验值，
任何分区写入或 fastboot 操作前等我确认。默认只用 RAM-only fastboot boot 验证，不写 A 槽。
```

## 4. 常见问题

- **现在能当主力机用吗？** 不能。能进桌面、SIM 能显示，但应用仍打不开，Wi‑Fi 搜不到网络、蓝牙打不开，音频、相机、指纹都还没好。
- **会不会把 Android 弄坏？** 当前 Touch ID 轮次（v18 及 v7-touch2 基线）只写入 B 槽 `boot_b`，A 槽 Android 未改动；开机菜单选 Android 会进入原系统，HyperOS 启动后脚本自动切回 B 槽。回滚用 `boot_b-current-backup.img` 刷回 B 槽即可；分区写入只动 `darwin*` 与 `boot_b`。
- **为什么仓库里没有 IPSW、固件和成品镜像？** 不分发 Apple 系统文件与厂商固件；仓库只放脚本、补丁、日志结论与校验值。
- **为什么每个版本号都叫 `diagN`？** 这是 bring-up 阶段的诊断轮次编号，`diag12pad` 是第一个能稳定进桌面的基线，之后每个 `diagN` 只改一件事并留日志。
- **K90 已经能日常用了，为什么 onyx 这么慢？** K90（SM8750 / Adreno 830）有完整的上游移植和两年积累；onyx 是 SM8735 / Adreno 825（A8XX 描述符代际不同），GPU 描述符布局、内核页大小、GMU 固件都要重新对。差异清单见[K90 逆向分析](docs/analysis/2026-12-28-k90-v039-codebase-review.md)。

## 5. 工作原理

主机侧脚本在本地解密 Apple 官方 iPhone18,2 IPSW，把 iOS 26.6.2 的用户态装进一个 APFS 系统卷；再把本机读出的设备树、GPU 固件、编译好的 XNU 与 `xnuloader`、UEFI 一起塞进 Android boot 镜像格式（`ANDROID!` + 自定义 `XNUP` 载荷），用 `fastboot boot` 只在内存里跑。

手机端原厂 LK 引导不动，Android 留在 A 槽。iOS 侧最终形态是：LK 从 B 槽的 `boot` 分区启动 Mu-Silicium UEFI 与 `xnuloader`，经开机菜单进入本项目维护的 XNU；UFS LUN 0 末尾的 `darwin` 挂为只读系统卷，`darwin_var` 挂 `/private/var`，`darwin_nvram` 存 NVRAM 与 panic 日志。完整分层、内存布局与 GPU 数据流见[架构总览](docs/plan/architecture.md)。

## 6. 开发与仓库

从源码构建内核、用户态和引导镜像需要 macOS + Xcode 命令行工具，步骤见[开发指南](docs/development.md)。改驱动前先读[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

- **文档入口**：[docs/README.md](docs/README.md)，集中索引进度、待办、路线图、架构与专题分析。
- **`tools/`**：`repack_boot.py`（重打 boot 镜像）、`capture_boot.py`（自动刷机抓日志）、`apfs_inject.py`（把新的 dylib 原位注入 APFS 系统卷）、`build-nativemetal.sh`（构建 Metal 驱动）、`survey/`（从 Android 侧采集硬件真值）、`dual-boot/ios-hyper-service-onyx.sh`（HyperOS 启动后自动切回 B 槽）。
- **`patches/`**：内核与 UEFI 补丁。`patches/legacy-uefi/` 是早期 RAM-only 阶段的 UEFI/内核补丁，`patches/kernel/` 是当前 `onyx-port` 相对 K90 基线的 35 个补丁（编号 `0001`–`0024`、`0026`–`0036`，含 2026-12-29 的 B2–B7 与 GPU 修复；`0025` 在 `patches/usbcdc/`），`patches/usbcdc/` 为 USBCDC 控制通道补丁。

| 仓库 / 上游 | 内容 | 分支 |
|---|---|---|
| [CPAht/onyx-ios26](https://github.com/CPAht/onyx-ios26) | 本仓库：文档、脚本、补丁、校验值 | `main` |
| [UniXNU/NativeMetal](https://github.com/UniXNU/NativeMetal) | Metal 驱动上游；本项目在其上做 A825 / iOS 26 适配 | 本地分支 `onyx-a825-ios26` |
| [iola1999/hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | K90 v0.3.9，本项目的主要参考实现 | `main` |
| [oosexgang/hackios-xnu-kernel](https://github.com/oosexgang/hackios-xnu-kernel) | HackiOS 内核与 loader 上游 | `main` |
| [Project-Silicium](https://github.com/Project-Silicium) | Mu-Silicium UEFI（onyx 目标在 `Mu-Silicium` 的 onyxPkg） | — |

目前**没有**独立的公开内核仓库与用户态仓库：内核改动在本地 `onyx-port` 分支上，已导出为 `patches/kernel/`；Metal 驱动的改动以补丁和构建脚本形式给出。K90 那种「顶层仓库 + 三个子模块」的形态会在内核与用户态仓库整理干净后补上，理由见[路线图 §4](docs/plan/2026-12-28-roadmap.md#4-仓库形态演进)。

顶层仓库的原创脚本和文档采用 MIT 许可证；第三方材料的许可见各自的版权文件。

## 7. 免责声明

<details>

<summary>下载、构建、刷入或使用本项目，即表示你已阅读并同意以下条款（点击展开）</summary>

- 本项目处于 bring-up 阶段，按现状提供，不附带任何明示或默示的担保。
- 解锁 bootloader、修改 GPT 分区表、写入第三方引导镜像都有风险，可能导致数据丢失、设备无法启动或影响保修；操作前请完整备份并自行评估。
- 作者与贡献者不对因使用或误用本项目及其脚本产生的任何直接或间接损失负责。
- 本项目与 Apple Inc.、Xiaomi / Redmi、Qualcomm 无任何关联；仓库不分发任何 iOS 系统文件与厂商固件，相关文件由使用者自行合法获取并遵守对应许可协议。

</details>

## 8. Star History

[![Star History Chart](https://api.star-history.com/chart?repos=CPAht/onyx-ios26&type=date&legend=top-left)](https://www.star-history.com/?repos=CPAht%2Fonyx-ios26&type=date&legend=top-left)