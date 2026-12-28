<div align="center">

**简体中文** · [English](README.en.md)

# Redmi Turbo 4 Pro 运行原生 iOS 26

**`onyx-ios26` · XNU 12377.121.6 + 原版 iOS 26.6.2 (23G90)**

把 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **Redmi Turbo 4 Pro / POCO F7（骁龙 8s Gen 4 / SM8735，代号 `onyx`）**，Android 保留在原槽位，iOS 走另一槽位。

![status](https://img.shields.io/badge/status-bring--up-orange) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) ![kernel](https://img.shields.io/badge/XNU-12377.121.6-blue) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[现状](#1-现状) · [支持状态](#2-支持状态) · [在别人的手机上复现](#3-在别人的手机上复现) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **这一版还不是能日常用的系统。** 目前能做到：真机从 Android fastboot 临时引导进 iOS 26，SpringBoard 起来、桌面图标和壁纸画出来、BootUI 覆盖层正常退出、Metal 纹理/命令缓冲连续分配并执行成功、触摸事件持续上报；**第三方 App 可用性、持久启动、无线、音频、基带、相机、传感器仍未移植或未验收**。所有真机验证都是 **RAM-only `fastboot boot`**，不写分区，断电即回 Android。

## 1. 现状

截至 2026-12-28，`diag19`、`diag20-a` 连续两轮真机通过 Metal 关键判据，但 `diag20-b`、`diag21-a` 又复现 GPU 停止，确认这是**时序竞态**而非确定性缺陷；第一现场已收敛到 `napSubmit` 返回 `fence=0` → `GPU_REPORT why=the ring is full` → `RECOVER_ABORT stage=hwsched_start fault_bits=0x1`（详见 [`docs/progress/2026-12-28-diag19-diag20-metal-unblocked.md`](docs/progress/2026-12-28-diag19-diag20-metal-unblocked.md) 与 [`docs/progress/2026-12-28-diag20b-diag21-fault-chain.md`](docs/progress/2026-12-28-diag20b-diag21-fault-chain.md)）：

- **BootUI 已真正退出**：`diag19` / `diag20` 均出现 `removeOverlayWithAnimationSettings`、`didFinishFirstBoot`、`shell launched (SpringBoard.243)`，之后 `[TouchEvents]` 与 `tl: split` 持续输出；此前把 `Sustaining the boot overlay` 当成「覆盖层不退出」属误读，它只是 SpringBoard 切换期的瞬时保持计数。
- **Metal 纹理链路在干净轮次全通**：`diag19` / `diag20-a` 中 `IoKitError`、`Failed to allocate`、`Failed to allocate MTLTexture`、`compute bindless pool`、`A8-SNAP wait_timeout`、`GPU has stopped`、`BO_ALLOC not-ready` **全部为 0**，`wrc=0` 分别 69 / 81 次，无 SMMU fault、无 `DRAW-SKIP`。失败轮次（`diag20-b` / `diag21-a`）则出现 109/38 次 IoKitError 与 639/30 次分配失败。
- **825 四项真值由 XNU MMIO 上电读回闭环**：`VA_START/VA_SIZE`、`GMEM 0x260000 / base 0x04000000`、`UCHE_TRAP_BASE 0x1fffffffff000`、`HIGHEST_BANK_BIT=16`、`UBWC_MODE=5 / SWIZZLE=6 / MACROTILE=1`，与 Android 侧 KGSL UAPI 实测及 Mesa `a8xx_825` 一致。
- **根因链已走完五段**：GPU RSC 基址野地址 → GMU 固件别名与 speed bin → A8XX 纹理/采样描述符布局 → LRZ base 寄存器 → 内核 16KB 页与用户态 4KB BO 对齐冲突。每一段都有可复现的日志证据与源码依据。
- **`diag17` 的批量修复**：把 `backend-xnu-adreno` 全路径的 BO 尺寸/IOVA 对齐从硬编码 4 KB 换成运行时内核页（onyx 为 16 KB），并移除 `DRAW-SKIP` 调试门（此前每个 command buffer 只画第一条 draw）。`diag18` 补齐 `annibale_gpu_parameter(0x0e/0x0f)` 与 MMIO 读回；`diag19` 增加恢复阶段诊断；`diag20` 将 BO 健康检查拆成 5 个精确失败谓词；`diag21` 增加 C 侧 IOLog 诊断桥并抓到 `SUBMIT FENCE0 → RECOVER_ABORT stage=hwsched_start`；`diag22` 进一步把 `context_fail what=` 与 `hwsched_start` 具体失败分支改成 IOLog（已构建，待上机）。
- **K90 v0.3.9 全量逆向**：[`docs/analysis/2026-12-28-k90-v039-codebase-review.md`](docs/analysis/2026-12-28-k90-v039-codebase-review.md) 逐目录拆了 K90 的六个仓库，给出「能直接用 / 改硬件真值后用 / 不能直接用」三档移植矩阵，后续按这张表批量推进。
- **验证闭环**：`tools/capture_boot.py` 一条命令完成 `adb reboot bootloader` → `fastboot boot` → 抓 USBCDC 内核日志；`tools/check_capture.py` 自动给出 PASS/FAIL 与逐项计数。
- **iOS 下 USBCDC 控制通道（diag23，待上机）**：`qcom-usb-control=1` 启用 SXNU1 控制通道，`tools/sxnu_control.py` 支持 `STATUS` / `SHELL <cmd>`（写入 `kern.annibale.cmd` 交给 rootfs 中已在运行的 `annsh` 执行）/ `REBOOT`（`halt_all_cpus(TRUE)` 返回 loader）。详见 [`docs/progress/2026-12-28-diag23-usb-control-shell.md`](docs/progress/2026-12-28-diag23-usb-control-shell.md)。

一句话：**系统主屏与 Metal 已在部分轮次跑通，当前主线是定位并修掉 GPU 停止竞态，然后再做 App 实测与其余硬件驱动；iOS 侧的类 adb 控制通道已在 diag23 中实现，待上机验证。**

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
| 🟡 | GPU（Adreno 825） | 干净轮次 `wrc=0`、纹理分配与 IoKitError 均为 0；`diag20-b`/`diag21-a` 复现 GPU 停止竞态，第一现场为 `napSubmit fence=0 → GPU_REPORT the ring is full → RECOVER_ABORT hwsched_start`，`diag22` 待上机锁定具体 `context_fail what` |
| 🟡 | 触摸 | `[TouchEvents]` 与 `tl: split` 在 `diag19`/`diag20` 持续输出；多点、手势、长按落盘未验收 |
| ❌ | 亮度 / 原彩 / 手电 | 未移植 |
| ❌ | 声音与触感 | 未移植 |

### 网络、通信与外设

| 状态 | 项目 | 说明 |
| :---: | --- | --- |
| ❌ | Wi-Fi（WCN7750） | 未移植；需要先从原厂固件取板级参数 |
| ❌ | 蓝牙 | 未移植 |
| ❌ | 蜂窝 / 基带 | 未移植 |
| ❌ | 相机 / 视频编解码 | 未移植 |
| ❌ | 传感器（IMU / ALS / 接近） | 未移植 |
| 🟡 | USB | USBCDC 调试串口可用（`qcom-usb-debug=1`），日志实时回读；`usbmux` 与原生 USB 设备模式未做 |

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
- **`patches/`**：内核与 UEFI 补丁。`patches/legacy-uefi/` 是早期 RAM-only 阶段的 UEFI/内核补丁，`patches/kernel/` 是当前 `onyx-port` 相对 K90 基线的 23 个提交导出的补丁序列。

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