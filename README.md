<div align="center">

**简体中文** · [English](README.en.md)

# Redmi Turbo 4 Pro 运行原生 iOS 26

**`onyx-ios26` · XNU 12377.121.6 + 原版 iOS 26.6.2 (23G90)**

把 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **Redmi Turbo 4 Pro / POCO F7（骁龙 8s Gen 4 / SM8735，代号 `onyx`）**，Android 保留在原槽位，iOS 走另一槽位。

![status](https://img.shields.io/badge/status-bring--up-orange) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) ![kernel](https://img.shields.io/badge/XNU-12377.121.6-blue) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[现状](#1-现状) · [支持状态](#2-支持状态) · [在别人的手机上复现](#3-在别人的手机上复现) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **这一版还不是能日常用的系统。** 目前能做到：真机从 Android fastboot 临时引导进 iOS 26，SpringBoard 起来、桌面图标和壁纸画出来、BootUI 覆盖层正常退出、Metal 纹理/命令缓冲连续分配并执行成功、触摸事件持续上报；**第三方 App 可用性、持久启动、无线、音频、基带、相机、传感器仍未验收**。所有真机验证都是 **RAM-only `fastboot boot`**，不写分区，断电即回 Android。

## 1. 现状（2026-12-29）

主线已按 **K90 v0.3.9 全源码逆向 / GP GPU 路线**推进，GPU 致命故障链 `unmap range` 已定位并修复，BootUI / Metal 判据连续通过：

- **GPU 零地址解映射致命链已切断**：`AnnibaleGPUMemory.inc` 的 `reap()` 把未映射 buffer 的 `address=0` 送入 `gpuReleaseMapping()`，经 `adreno8_bo_unmap()` 升级为 `bo_fail("unmap range")`，永久关闭 BO 准入。现加零地址守卫并让 `NO_RANGE` 细因 USBCDC 可见（内核 [补丁 `0036`](patches/kernel/0036-onyx-stop-zero-address-reap-unmap-from-killing-BO-st.patch)）；未改分配器与 TLB 策略。详见 [`docs/analysis/2026-12-29-gpu-unmap-range-rootcause.md`](docs/analysis/2026-12-29-gpu-unmap-range-rootcause.md)。
- **`diag35` / `diag36g` 真机 PASS**：`check_capture.py` 零容忍项全 0、`wrc=0`（83 / 77 次）、`diag18 A825 TRUTH`、`Overlay didFinishFirstBoot=1`、`TouchEvents` 持续上报；唯一次 `NO_RANGE why=conflict`（PTE 冲突）且 `free=11877MB`，证伪「IOVA 碎片耗尽」。
- **偶发 SMMU `fsr=0x8` 竞态未归因**：`diag26` 单独复跑 PASS，与 `unmap range`（`fault_bits=0`）是不同故障链，暂不猜测性改 TLB 策略。
- **K90 路线外设已离线落地 11 个内核提交**：`0026`–`0035` 覆盖 B2 背光/手电真值、B3 AW8697、B4 传感器岛、B5 短焦指纹 ABI 与 TA 取证、B6 BT UART GPIO40–43、B7 基带 PAS 区；但 **B2/B3 无有效运行态验收**（AW8697 仍 `addr_w 0xb4` NACK，Android 侧 `5-005a` 正常），B4/B5/B7 的合并开关臂 `diag36` 系列 0 字节、未通过，已排除 cmdline 长度与打包因素，归因到 `sensors_onyx=1` / `mesa_onyx=1` / `modem=1` 开关本身。详见 [`docs/progress/2026-12-29-gpu-fix-api-github-merged-test.md`](docs/progress/2026-12-29-gpu-fix-api-github-merged-test.md)。
- **取证与外脑闭环**：外部 API `gpt-6.1-sol` 只读分析 + GitHub 同思路项目调研（`iola1999/hackios-redmi-k90-annibale` G33 RCA、`Shad0w23333/Adreno830` `sync_after_map`、drm/msm TLB ops），全部落盘于 `docs/external-api/`；具体修改均由本地完成。
- **历史根因链（2026-12-28）**：GPU RSC 基址野地址 → GMU 固件别名与 speed bin → A8XX 纹理/采样描述符布局 → LRZ base 寄存器 → 内核 16 KB 页与用户态 4 KB BO 对齐冲突（`diag17` 批量修复）；`diag18`–`diag23` 的故障链与控制通道见 [`docs/README.md`](docs/README.md)。
- **验证闭环**：`tools/capture_boot.py` / `tools/check_capture.py`、`tools/sxnu_control.py`（USBCDC SXNU1 `STATUS`/`SHELL`/`REBOOT`）与 `tools/external_api_analyze.py`（只读外脑分析）。

一句话：**GPU 零地址解映射致命链已修并在 `diag35`/`diag36g` 两轮上机 PASS；当前主线是 B2/B3 供电与 I²C 现场取证，以及把 B4/B5/B7 开关逐项单变量解耦后再做合并验收。**

## 2. 支持状态

✅ 可用　🟡 部分可用 / 未验收　❌ 未移植

### 系统、存储与引导

| 状态 | 项目 | 说明 |
| :---: | --- | --- |
| ✅ | 引导链 | Android fastboot → `boot.img`（`ANDROID!` v1，内含 XNUP 载荷）→ Mu-Silicium UEFI（`HackiOS UEFI`）→ `xnuloader` → XNU |
| ✅ | 系统版本 | 用户态来自 iPhone18,2 的 iOS 26.6.2（23G90）Restore IPSW，内核为 XNU 12377.121.6 |
| 🟡 | 根文件系统 | APFS 系统卷只读挂载、SpringBoard 可执行；synthetic 目录别名已修（`diag13`）；`/private/var` 可写链路未验收 |
| 🟡 | 分区 | `darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB 已建，[双系统部署](docs/plan/dual-boot-setup.md) 仍只做了 RAM-only 验证 |
| ❌ | 持久启动 | B 槽持久启动与开机菜单切换未完成；当前每次都要连电脑 |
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
| ❌ | Wi-Fi（WCN7750） | 未移植；`ath12k` 不支持 WCN7750，需另取板级/固件方案 |
| 🟡 | 蓝牙 | B6 UART 引脚真值 GPIO40–43（K90 为 24–27）已入补丁，未验收 |
| 🟡 | 蜂窝 / 基带 | B7 PAS 内存区与只读调查模式已入补丁；`modem=1` 臂 0 字节，未验收 |
| 🟡 | 相机 | B8 QTI Chromatix/sensormodule 寄存器真值已取证，驱动未移植 |
| 🟡 | 传感器（IMU / ALS / 接近） | B4 四芯片驱动 `annibale_sensors_onyx.c` 已编译落地；`sensors_onyx=1` 臂 0 字节，未验收 |
| 🟡 | 指纹（短焦） | B5 `/dev/annibale-fp` ABI 对齐上游官方头、QTEE UID 122 / `gfonyx` 取证完成；`mesa_onyx=1` 臂 0 字节，未验收 |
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

- **现在能当主力机用吗？** 不能。桌面能看，应用打不开，无线和音频都没有。
- **会不会把 Android 弄坏？** 当前所有验证都是 RAM-only，`fastboot boot` 只把镜像加载进内存，重启即回 Android；分区写入只在[双系统手册](docs/plan/dual-boot-setup.md)的显式步骤里发生，且只动 `darwin*` 分区。
- **为什么仓库里没有 IPSW、固件和成品镜像？** 不分发 Apple 系统文件与厂商固件；仓库只放脚本、补丁、日志结论与校验值。
- **为什么每个版本号都叫 `diagN`？** 这是 bring-up 阶段的诊断轮次编号，`diag12pad` 是第一个能稳定进桌面的基线，之后每个 `diagN` 只改一件事并留日志。
- **K90 已经能日常用了，为什么 onyx 这么慢？** K90（SM8750 / Adreno 830）有完整的上游移植和两年积累；onyx 是 SM8735 / Adreno 825（A8XX 描述符代际不同），GPU 描述符布局、内核页大小、GMU 固件都要重新对。差异清单见[K90 逆向分析](docs/analysis/2026-12-28-k90-v039-codebase-review.md)。

## 5. 工作原理

主机侧脚本在本地解密 Apple 官方 iPhone18,2 IPSW，把 iOS 26.6.2 的用户态装进一个 APFS 系统卷；再把本机读出的设备树、GPU 固件、编译好的 XNU 与 `xnuloader`、UEFI 一起塞进 Android boot 镜像格式（`ANDROID!` + 自定义 `XNUP` 载荷），用 `fastboot boot` 只在内存里跑。

手机端原厂 LK 引导不动，Android 留在 A 槽。iOS 侧最终形态是：LK 从 B 槽的 `boot` 分区启动 Mu-Silicium UEFI 与 `xnuloader`，经开机菜单进入本项目维护的 XNU；UFS LUN 0 末尾的 `darwin` 挂为只读系统卷，`darwin_var` 挂 `/private/var`，`darwin_nvram` 存 NVRAM 与 panic 日志。完整分层、内存布局与 GPU 数据流见[架构总览](docs/plan/architecture.md)。

## 6. 开发与仓库

从源码构建内核、用户态和引导镜像需要 macOS + Xcode 命令行工具，步骤见[开发指南](docs/development.md)。改驱动前先读[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

- **文档入口**：[docs/README.md](docs/README.md)，集中索引进度、待办、路线图、架构与专题分析。
- **`tools/`**：`repack_boot.py`（重打 boot 镜像）、`capture_boot.py`（自动刷机抓日志）、`apfs_inject.py`（把新的 dylib 原位注入 APFS 系统卷）、`build-nativemetal.sh`（构建 Metal 驱动）、`survey/`（从 Android 侧采集硬件真值）。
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