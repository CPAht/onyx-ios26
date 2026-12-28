# K90 v0.3.9 全量逆向与 onyx 移植矩阵

- 日期：2026-12-28
- 参照：`iola1999/hackios-redmi-k90-annibale` v0.3.9（2026-12-28）
- 目标：`onyx` / Redmi Turbo 4 Pro / SM8735 / Adreno 825 / 16 GiB / 1280×2772@120 Hz / NT38771 / iPhone18,2 iOS 26.6.2（23G90）
- 本地源码：`refs/k90-v0.3.9/{annibale,k90-kernel,k90-userland,k90-uefi,k90-trollstore,sapd-src,dist}`

> 本文对 v0.3.9 各仓库做全量文件清点与逐子系统功能/依赖/硬件绑定分析，并细读关键路径文件；不宣称逐行通读约 30 万行。结论以本地源码树与真机日志为依据，未实测项明确标注。

## 1. 源码清单与版本锚点

| 仓库 | 版本 / HEAD | 规模 | 内容 |
|---|---|---|---|
| 顶层发布仓库 | v0.3.9（子模块需单独 clone） | 665 文件 / 12 MB | 文档、脚本、发布物 |
| 内核 | `2e41e14`（tag `v0.3.9`） | 1246 文件 / 30 MB | XNU 源码覆盖 + 119 个补丁 + loader |
| 用户态 | `760a3f5` | 937 文件 / 17 MB | 镜像组装、注入库、图形工具 |
| UEFI / Mu-Silicium | `90721af`（loader-v17） | 2264 文件 / 289 MB | `annibalePkg`、`onyxPkg`、BootShim |
| TrollStore | `0dc765e` | 180 文件 / 2.4 MB | 应用安装器 |
| 发布包 | 2026-12-28 | — | `payload/loader-shell*.img`、`kernel.bin`、`flashboot.apfs`、`android/f2fs-resize` |
| sapd | `sapd` + `ipatool 2.7.0` | — | App Store 认证/下载工具链 |

### 1.1 一个必须记住的 Git 事实

本地 onyx fork 的旧提交与 K90 v0.3.9 的 `v0.3.9`（`2e41e14`）**没有共同祖先**。`git diff` 得到的 `692 files changed, 143199 insertions(+), 18426 deletions(-)` 只是两棵树的后代差异，**不是可以 merge 的提交区间**。

onyx fork 在旧版 K90 上已经合入私有支持：

- `annibale_cpufreq.c` 里有 `annibale_platform_is_onyx()` 与 `onyx_cpufreq_init()`（直连 EPSS）；
- 多个驱动/头文件含 `annibale_platform_is_onyx`、`annibale_platform_is_gpu` 分支；
- K90 上游树内搜不到 `onyx` / `sm8735`（UEFI 的 `onyxPkg` 是平台包）。

**结论：任何含 `platform_is_onyx` 或旧 onyx 改动的文件，都不能用 `git checkout v0.3.9 -- <file>` 整文件覆盖。** 可以整目录采用的前提是该目录的 onyx 私有改动只落在少数文件，且采用后能把补丁接回去（本轮 APFS 就是这样做的）。

## 2. 启动链与总体分层

```
LK（小米原厂）
  → Mu-Silicium UEFI（BootShim + annibalePkg / onyxPkg）
  → loader.efi（xnuloader：md0/md1、按槽位与镜像格式选择、ramfb、串口、身份注入）
  → XNU（xnu26 补丁树：机器型号、DT 解析、平台与驱动初始化）
  → stage0 挂 /annibale，初始化基础设备
  → init 挂 /dev/ufs_darwin 并 switch root
  → /private/var 挂 darwin_var，darwin_nvram 存 NVRAM 与 panic
```

v0.3.9 的几个工程特征值得单独记：

- **双系统保护**：A 槽 Android 不动，loader 有 `loader_06b_android_slot.inc`、`slot_choice.h`、安全模式一次性 NVRAM 标志。
- **镜像格式版本化**：支持 marked v3/v4 boot image（`26ac1be`），dist 里同时给 `loader-shell-v3.img` 与 `v4.img`。
- **身份生成**：`xnuloader/mkidentity.py` 从固件 DT 生成身份，`wifi_mac.py` 保留出厂地址。K90 默认 iPhone10,3 / iPhone18,3 体系，onyx 固定 iPhone18,2，身份文件不可直接套用。
- **内核构建**：`xnu26/patches/*.patch`（119 个）+ `xnu26/files/` 覆盖文件 + `xnu26/build-macos.sh` 同步到 `xnu-src/xnu-12377.121.6` 增量 make。

## 3. 内核逐模块

| 模块 | 规模 | 职责 | 对 onyx 的意义 |
|---|---|---|---|
| `bsd/dev/adreno8` | 31 文件 / ~12.7k 行 | GPU 内核驱动：GMU、HFI、SMMU、IB、fence、调频 | **协议层可复用**，寄存器基址与 speed bin 必须换 SM8735 真值 |
| `bsd/dev/annibale` | 213 文件 / ~100k 行 | 平台驱动：DPU/DSI、触摸、充电、传感器、基带、USB、温控、指纹 | 大部分是 K90 硬件绑定，只能当结构范本 |
| `bsd/miscfs/apfs` | 51 文件 / ~25k 行 | 可写 APFS：事务、clonefile、readdir、回滚、mmap | **通用，已整目录移植并编译通过**（注意 `apfs.h`/`apfs_vfsops.c` 的 onyx 私有改动） |
| `iokit/Kernel` | 96 文件 / ~50.9k 行 | 显示、IOSurface、GPU user client、USB、电源 | 通用接口可借鉴，硬件地址不可搬 |
| `osfmk` | 32 文件 / ~10k 行 | 调度、commpage、计时、内存 | 通用补丁可 3-way 合并 |
| `xnu26/patches` | 119 个 | EL0 计时器、work interval、路由、APFS 等 | 逐个判定是否依赖 SM8750 |
| `xnuloader` | 34 文件 / ~14k 行 | 镜像解析、槽位选择、ramfb、串口、身份 | **结构可复用**，槽位/分区名要按 onyx 重算 |
| `bsd/dev/mhi`、`ramfs`、`libkern` | ~4.4k 行 + 若干 | 基带通道、内存盘 | MHI 仅作协议参考 |

### 3.1 已经实际移植的部分

| 项 | 做法 | 状态 |
|---|---|---|
| APFS v0.3.9 整模块 | 整目录采用 + 用补丁接回 onyx 私有改动 | 已编译、`diag13` 真机验证过挂载与目录读取 |
| EL0 `CNTVCT`/`CNTFRQ` 策略 | 移植 `arm64_el0_cntkctl_policy.h` 并同步 `xnu-src` | 已编译；`patch 42` 与 `xnu-src` 有历史差异，尚未直接覆盖 |
| per-client GPU IOVA slot | 按 K90 思路给每个 user client 独立 IOVA 槽表 | 已编译，`diag14` 真机生效 |
| GPU A8XX 描述符 | 按 Mesa 26.2.5 的 A8XX 布局重写 packer | 已编译，`diag16` 真机 fence 全通 |
| 16 KB 页 BO 对齐 | 用户态改用运行时内核页 | 已构建 `diag17`，待上机 |

## 4. 用户态

`k90-userland` 由五块组成：`ios26/`（IPSW 解包与系统卷组装）、`userland/`（注入库与 `stage0`）、`tools/`（APFS 工具族、AIR 工具、镜像打包）、`firmware-gen8/`（Adreno 8 系固件处理）、`docs/`。

对 onyx 直接有用的：

- `tools/apfs/{apfs.py,apfs_reader.py,apfs_super.py}`：纯 Python 的 APFS 读写与 Foster 校验，本项目的 `tools/apfs_inject.py` 就建立在它上面。**可以直接用。**
- `ios26/` 的 IPSW 解包与 `system` 卷组装流程：本项目 `build-system26-iphone18,2.sh` 就是按它的构建段复刻的。**结构可用，路径要改成 iPhone18,2。**
- `userland/` 的注入库（`libannibale*`）：K90 专用，不能直接用；但注入方式和 `stage0` 语义可以参考。
- `firmware-gen8/`：A8XX 固件处理工具，固件文件本身必须来自 onyx 原厂。

## 5. UEFI / 发布包 / TrollStore / sapd

- **UEFI**：`k90-uefi` 是 Mu-Silicium 的副本，`Platforms/Xiaomi/annibalePkg` 与 `onyxPkg` 并存。onyx 已经有可用的 `loader.efi`，**替换前必须先做差分构建与 RAM-only 回归**，不要直接覆盖。
- **发布包**：`dist/hackios-k90-v0.3.9` 的 `payload/loader-shell-v3.img`、`kernel.bin`、`flashboot.apfs` 是 K90 专用二进制，只能用来对照结构。
- **TrollStore**：应用安装器与 `trollstorehelper`，与硬件无关，**可以在 onyx 上直接用**（前提是用户态签名与 `amfi` 绕过链路一致）。
- **sapd**：App Store 认证/下载工具链，与设备身份强绑定，K90 的证书不能用；协议与流程可参考。

## 6. 三档移植矩阵

### 6.1 可以直接用（与硬件无关）

| 项 | 说明 |
|---|---|
| APFS 工具族 | `apfs.py` / `apfs_reader.py` / `apfs_super.py`，本项目已直接使用 |
| APFS 内核模块 | 已整目录移植，只需处理两个私有文件 |
| TrollStore | 安装器本体 |
| 构建脚本骨架 | `build-macos.sh` 的补丁应用/同步机制 |
| 文档与调试方法 | 真机轮次、判据、日志口径 |

### 6.2 换硬件真值后可用（同代协议 / 通用框架）

| 项 | 需要替换的真值 | onyx 真值来源 |
|---|---|---|
| GPU 内核驱动 | RSC/GMU/GBIF 基址、speed bin、SMMU SID | 原厂 `vendor_boot` DT + `/sys/class/kgsl` |
| GPU 用户态 | A8XX 描述符（已按 Mesa 对齐）、GMEM 配置 | Mesa 26.2.5 + 真机 |
| 显示 | DPU/DSI 基址、面板 XML、PCC 表 | 原厂 DT + 面板初始化序列 |
| 触摸 | Novatek NT38771（K90 是 Goodix） | 原厂 DT + 驱动源码 |
| UFS | UFSHC 寄存器、48-bit LBA、分频 | 原厂 DT |
| USB | DWC3 基址、PHY、UCSI | 原厂 DT + 现有 CDC 日志链 |
| 音频 | ADSP 地址、AU 接口、mixer 拓扑 | 原厂 DT + ACDB |
| Wi-Fi / BT | WCN7750（K90 是 WCN7850）PCIe/MHI 参数 | 原厂固件 + `cnss2` 日志 |
| 基带 | MHI/IPA/QMI 地址与通道 | 原厂 DT + `dmesg` |
| 相机 | sensor 型号、Iris 固件、CSID/ISP | 原厂 `vendor` 库 |
| 电源/充电/温控 | PMIC ADC 通道、charge pump 型号 | 原厂 DT |

### 6.3 不能直接用

| 项 | 原因 |
|---|---|
| `annibale_cpufreq.c` | onyx 已有 `onyx_cpufreq_init()` 直连 EPSS，整文件覆盖会丢 |
| K90 的 loader 二进制 / `kernel.bin` / `flashboot.apfs` | 硬件与身份都不同 |
| K90 身份文件（iPhone10,3 / iPhone18,3） | onyx 固定 iPhone18,2 |
| K90 指纹 / NFC / 红外 / 触控固件 | 硬件型号不同 |
| K90 面板 XML、DPU 寄存器序列 | 面板与 DPU 版本不同 |
| K90 的 Wi-Fi 出厂地址 / 固件 blob | 一机一码，且型号不同 |

## 7. 与 K90 现状的差距（v0.3.9 → onyx）

| 能力 | K90 v0.3.9 | onyx 现在 |
|---|---|---|
| 桌面 | 完整可用、120 Hz | 图标与壁纸可见，BootUI 未退出 |
| 应用 | 可开、可装 IPA | 白屏/卡死 |
| GPU | 游戏可跑 | fence 全通，纹理 BO_MAP 修复待验证 |
| 双系统 | 持久化 + 开机菜单 | 分区已建，仅 RAM-only |
| 网络/音频/相机 | 可用 | 未移植 |

## 8. 下一批工作（批处理，不逐点试）

**批次 A（上机，当前）**
1. `diag17` RAM-only 验证：`newTextureWithDescriptor -> nil` 是否清零、`DRAW-SKIP` 是否消失、fence 是否仍 `wrc=0`、无 SMMU fault。
2. 若纹理恢复，检查 BootUI 是否 dismiss、应用是否还白屏；失败立即回退 `diag12pad`。

**批次 B（离线，通用）**
3. 同步 `xnu26/patches/42` 的 EL0 计时器改动，保证 clean rebuild 可复现。
4. 从 119 个补丁里筛出不依赖 SM8750 的（commpage、work interval、路由、APFS mmap），做 3-way 合并并保留 onyx 分支。
5. `xnuloader` 的 NVRAM boot-arg、安全模式、marked v3/v4 源码级合并（先独立构建 + 差分测试，不动当前 loader 二进制）。
6. 调度：把 FramePhase / launch_boost 手工并入 onyx 的 `annibale_cpufreq.c`，默认 opt-in。

**批次 C（硬件真值采集）**
7. 建立 onyx 硬件映射表：每个驱动一行（K90 参考文件 → onyx DT/sysfs/固件真值 → 状态），顺序：GPU SMMU/IOVA → UFS → 显示/触控 → 音频 → USB → Wi-Fi/BT → Modem/IPA → 相机 → 电源 → 安全。
8. 每项用 Android 侧只读采集（`/proc/device-tree`、`/sys`、`/vendor/firmware`、`dmesg`）落盘后再写驱动。

## 9. 风险

- 整文件覆盖带 `platform_is_onyx` 的文件会静默丢 onyx 支持，编译能过但真机行为会变。
- K90 的 UEFI 与 loader 二进制不可直接替换，必须先做 RAM-only 差分回归。
- 十六进制地址类真值（RSC、DPU、SMMU SID）一旦用错，表现为 SMMU fault 或静默 hang，不会在编译期暴露。