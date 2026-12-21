# 红米 Turbo 4 Pro iOS 移植——参考项目"怎么跑通"深度剖析

> 日期：2026-12-20　｜　对象：onyx / SM8735 / Adreno 825 / 目标 iOS 26.6.2
> 方法：直接读取 GitHub 仓库原始源码与文档（非二手笔记），逐层拆解显示、GPU、UFS、触控、启动链的真实实现。
> 证据口径：区分"作者自述实测"与"本轮读到的源码事实"；不把其他机型结果当成 onyx 真机证据。

---

## 0. 结论先行

我把三个项目 + 同机型失败仓库的真实源码拉下来逐行读了。核心结论有四条：

1. **真正"跑通到可见可交互桌面"的只有 marble 系**（尤其 sing0626 的 fork，12 月 16–20 日真机记录：锁屏/桌面、Wi‑Fi、VoLTE、6.5 小时唤醒、AppSync 装 IPA）。它不是靠"内核自己画屏"，而是靠一套**固件驻留 + GOP 交接 + 三缓冲 mailbox + DPU 直扫**的显示架构。

2. **onyx 现在走的显示路线和跑通的项目是两条完全不同的路。** onyx 的 `MiniIOMobileFramebuffer.cpp` 是从 iOS 16.5 反推的 user client 协议 + CPU 把像素 memcpy 到 boot framebuffer；而跑通的 marble 是让**驻留固件持续驱动 DPU 扫描物理面板**，内核只负责换 buffer 或翻转 slot。这正好解释了 onyx 现象："截图（内存 framebuffer）正常，物理屏无图"——因为 onyx 缺的是把内存里的画面交给物理 DPU/panel 持续扫描那一层。

3. **UFS OCS3 异常在新驱动里有对应解法思路**：marble 的 UFS 用 GIC SPI 中断 + 自适应混合等待（spin→pause→block）+ 5 ms 安全超时 + 完整 OCS/HCS/SMMU 诊断落盘。onyx 当前是静态表 + 离线轮询，缺中断完成路径和错误归因。

4. **可迁移的是"架构思想和方法学"，不是二进制/寄存器/固件**。onyx 应继续走原路线（U‑Boot 壳 + xnuloader，不切 UEFI），但要补上 marble 证明必需的那几层：固件驻留的显示交接、panel 电源控制、GPU 显示提交路径、中断式 UFS 完成。**Lavender 的 Novatek 触控驱动与 onyx 的 NT38771 同厂，是最直接可借鉴的源码。**

---

## 1. 四个项目的真实状态（先分级，避免误判）

| 项目 | 设备 / SoC | iOS / XNU | 真实状态 | 证据等级 |
|---|---|---|---|---|
| **FoXLinne/UniXNU_marble** | Redmi Note 12 Turbo / POCO F5，SM7475 + Adreno 725 | 18.7.11 / 22H384，XNU 11417.140.69 | 2026‑11‑11 用户停测。系统可进、显示/桌面/锁屏有运行证据、Wi‑Fi 扫描+WPA2+DHCP、UFS 迁移后可启动；但 GPU 渲染正确性、Safari、帧率仍待修 | 作者真机记录 + 完整源码树 |
| **sing0626/UniXNU-marble-ios18**（分支 `port/ios18.7.11-marble`） | 同上 | 同上 | **最先进**。12‑16~20 真机：锁屏/桌面 1080×2400、5G NSA + 双向 VoLTE、2.4/5GHz Wi‑Fi、6.5h 唤醒、AppSync 装未签名 IPA、双扬声器。GPU 有 3 个 NativeMetal 渲染修复补丁 | 作者逐日真机记录 + 源码 + 补丁 |
| **Chromitsune/UniXNU-Lavender** | Redmi Note 7，SDM660 + **eMMC（无 UFS）** | 目标 16.7.16 / 20H392 | Phase 2.5 通过（UEFI + UniXNU 启动链 5 项 PASS）；Phase 3–6 未做。**没有真正 XNU 桌面**。但 DarwinBoot + 大量 XNU 补丁 + Novatek 触控源码完整 | 脚手架，源码全，无 OS 启动证据 |
| **Firef1yfly/UniXNU-onyx**（同机型） | onyx / SM8735 | iPadOS 17.7.11 profile | 从没进可见菜单。DEBUG 字样→浅蓝→回 Android。UEFI DXE 派发就卡死 | 同机型失败记录，方法学价值高 |

**关键判断**：前两个 marble 仓库是"参考架构的正确答案"，Lavender 是"补丁和驱动的素材库"，UniXNU‑onyx 是"同机型踩坑地图"。Polaris 包（MIX 2S / SDM845 / iOS 26.5）版本和引导链都错配，只能借启动参数和架构思路，不能整包移植。

---

## 2. marble 系：显示到底怎么点亮的（最核心）

这是 onyx 最缺的一层，我按源码逐层拆。

### 2.1 总体思路：固件驻留，内核交接

marble 的显示**不是内核从零初始化 DPU/panel**，而是：

- 启动固件（RootStage / UEFI）先把 DPU、panel、SMMU、时钟/电源配置好，把当前扫描输出状态打包成一个 `MARBLE_SCANOUT` mailbox，放在保留内存（splash region `0xb8000000`，大小 `0x2b00000`）的尾部。
- 内核起来后，`PE_current_console()` 拿到固件交接的 GOP framebuffer 几何（base/width/height/rowBytes/depth=32）。
- 内核**校验 mailbox 与 GOP 完全一致**（base、span、width、height、stride 全部比对），确认固件留的 pipeline 就是自己看到的那条。
- 之后内核只做两件事：换 buffer / 翻转 slot；以及通过 mailbox 委托固件控制 panel 电源、亮度、刷新率。

源码铁证（`MarbleScanout.cpp` `configure()`）：
```cpp
PE_Video video={};
if (PE_current_console(&video) || video.v_depth!=32 || video.v_rotate ||
    !marbleScanoutLayout(video.v_baseAddr,video.v_width,video.v_height,video.v_rowBytes,&layout) ||
    mailbox->base!=video.v_baseAddr || mailbox->span!=layout.slotBytes ||
    mailbox->width!=video.v_width || mailbox->height!=video.v_height || mailbox->stride!=video.v_rowBytes)
  {marble_scanout_state[1]=5;return false;}
```

### 2.2 三缓冲 scanout（为什么物理屏一直有图）

`MarbleScanout.h` 定义：buffer 0 是固件的 console 和 fallback，**slot 1–3 才给 XNU**。每个 slot 一帧，`MarbleScanoutOwnership` 用 `shown/pending` 状态机保证"从 GPU 交出到显示确认 latch 之前，slot 不可复用"，避免撕裂。

内核翻转一个 slot（`scanoutFlip`）：
```cpp
// 对每个活动 pipe，写 MDP 的 SSPP 源地址寄存器
scanoutMdp[(pipes[i]+0x14)/4] = uint32_t(address + registers[i][2] - mailbox->base);
dsb sy;
scanoutMdp[0x16018/4] = flush;   // 写 CTL_FLUSH 触发硬件换帧
dsb sy;
// 等 flush 位清零，50ms 超时
```
**这是物理屏有图的直接原因**：写的是真实 DPU 寄存器 + flush，DPU 持续扫描 panel。onyx 的 `MiniIOMobileFramebuffer` 只是把像素 memcpy 到 `vinfo` 指向的 boot framebuffer，没有这套"写 DPU pipe + CTL_FLUSH"的动作，也没有驻留固件维持 panel。

### 2.3 DPU 直扫（GPU surface 直接给 DPU，不经 CPU 拷贝）

`startDpu()` + `dpuEnable()` 配置 DPU 的 ARM SMMU stage‑1 页表：
- SMMU 基址 `0x15000000`，找到 stream ID `0x2800`（display）对应的 context bank。
- 建一张自引用的 L1/L2/L3 表，把 4 个 32 MiB 的 DPU window 映射到 `0x10000000 + slot*0x2000000`。
- 关键坑（源码注释）：TCR2 的 SEP 必须设 7，否则显示自己的 framebuffer（`0xb90f7500`）bit31 置位会被 SMMU 判为越界，第一次取址就 fault。
- 开 10ms（audit 时 50ms）观察窗盯 FSR  fault，一有 fault 立刻关翻译并回滚——**失败即隔离，绝不硬上**。
- `native_ufs_dpu_map()` 把 GPU/IOSurface 的物理页直接填进 DPU 的 L3 表，返回 DPU 可见的 IOVA。

### 2.4 panel 电源/亮度/刷新率：委托给驻留固件

`panelControl()` 通过 mailbox 的 `request/completed` 序列号协议，把 operation（POWER/BRIGHTNESS/REFRESH）交给固件执行：
```cpp
mailbox->slot=slot; dmb ishst; mailbox->requested=sequence;
dc cvac, mailbox+64; dsb sy; sev;      // 唤醒驻留固件
do { refresh(); if (mailbox->completed==sequence) return ...; sev; } while (ns<timeout);
```
休眠时 `parkScanout()` 停 timing engine + 关 DSI video engine；唤醒 `resumeScanout()` 恢复，并补一帧 deferred flip。亮度范围 4–4095，刷新率 90/120Hz 要靠 panel 事务成功后才发布。

### 2.5 GPU / Metal：Adreno 725 内核态 bringup

`MarbleAdreno.cpp` + `MarbleMetal.c`：
- GPU 寄存器 `0x3d00000`，SMMU `0x3da0000`，用 4 条 stream（SID 1/2/0x400/0x401）。
- 系统 cache 分区重配（`0x19a00000`），GMU 固件 + SQE 固件加载。
- 抢占（preempt）模式 2 + AHB fence 重试 + keepalive vote 管理电源切换。
- 用户态 Metal：arm64e Turnip + Rust 桥接 + Metal 插件 + owner trust cache + NGPUADD2 addon。
- 配置：580MHz / BW11、双优先级 ring、CP 页表切换、GPU 中断唤醒、IOSurface 映射复用、GPU 扫描缓冲搬运。
- **渲染修复三补丁**（sing0626 的 `patches/nativemetal/`）：IOSurface presentation/program identity 同步、间接纹理堆、去 scheme 的 metallib 路径，外加 A725 同步路径适配。这直接对应 onyx 的"花屏/渲染正确性"问题——花屏在跑通的项目里是**一个个补丁修出来的**，不是天赋。

### 2.6 UFS：中断式完成 + 自适应等待 + 完整诊断（对应 onyx 的 OCS3）

`MarbleUfs.cpp`，源码头注释就写明了架构：
> "SM7475 UFS transport: multi-slot concurrent command queue, GIC SPI 265 completion interrupt with adaptive hybrid wait, zero-copy PRDT DMA"

- 完成中断：GIC SPI 265（DT 里的 `0x109`），电平高触发。
- 自适应等待 `hostWaitCompletion()`：先 spin（`wfe`）→ pause（`IODelay(2)`）→ block（`assert_wait_timeout` 5ms 安全超时）→ 5ms 内没中断就按超时处理，不虚假唤醒。
- 错误诊断 `recordTransport()`：失败时把 HCS/HCE/doorbell/interrupt/list/runStop/AHIT + UIC + SMMU 的 GFSR/GSYN/FSR/FAR 全部落到一个诊断结构。**OCS 单独记录**——这正是定位 onyx "OCS 3 读异常"需要的手段。
- 缓存一致性区分 `cacheCivac`（clean+invalidate）/ `cacheClean`（clean）/ `cacheInvalidate`（只 invalidate，防设备 DMA 结果被写回覆盖）三种语义。
- DMA 前 `dsb ishst` release，DMA 后 `dsb ish` acquire。
- SMMU 保护：UFS 控制器也要过 SMMU，防止越界 DMA。

### 2.7 CPU 归属：为什么 onyx 的 `bootcpu=7 cpus=1` 是权宜之计

`MarbleCpu.cpp` / `MarbleCpuOwnership.h` / `MarbleCpuIdlePolicy.h`：
- 驻留固件（USB 服务核）用 MPIDR `0x100`（效率核），XNU 用 `0x000`、`0x200`..`0x700`（大核，2.9184GHz）。
- `getvar:usb-affinity` 读处理 USB 的核，打包清单记录双方归属，避免固件和 XNU 抢同一个核。
- boot args 里 `cpus=7 sheng-smp=1 armcpu-self-ipi=1` —— 把高频核全部交给 XNU，并开 SMP + self‑IPI。
- onyx 现在是 `bootcpu=7 cpus=1`（只启 1 个核），这是早期为避免多核 panic 的保守值；marble 证明**要把 SMP 和大核正确打开才能谈帧率**。

### 2.8 身份与 UI：伪装成 iPhone 15 Pro Max

`CURRENT.json` 里 marble 伪装成 `iPhone16,2`（iPhone 15 Pro Max / D84AP），artwork subtype 2796、logical 375×812、native 1125×2436、display_scale=3。onyx 现在的目标是 iOS 26.6.2 / iPhone18,3（从 IPSW 看），但还需按真机面板几何（1280×2772）和 UI 身份解耦——marble 的经验是**物理分辨率和 UI 逻辑分辨率可以不同，靠 scale + QSEED 缩放对齐**。

---

## 3. Lavender：脚手架，但两份源码对 onyx 直接有用

虽没跑通 OS，但两个模块值得抄思路：

1. **`drivers/NativeNovatekTouch/`**（`NvtProtocol.c` / `NvtTouchCore.c`）：Novatek 触控，和 onyx 的 NT38771 同厂。分层推进：只读资源快照 → 电源/总线 → 芯片 ID → FIFO/HID。onyx 现在 `touchscreen=0` 完全关掉，这是最终要恢复的。
2. **`drivers/DarwinBoot/`**（`DarwinBoot.c` 55KB）：DarwinBoot 交接、BootArgs、BootVideo、WindowSize、LogRing（RAM ring 日志）、PackedRamdisk。onyx 用的 U‑Boot/xnuloader 是另一条链，但 **LogRing 的"崩溃后从 RAM 环形缓冲取日志"思路**可借鉴（onyx 现在靠串口/USB 日志，掉线就拿不到）。

Lavender 的 XNU 补丁目录（`patches/xnu/`）也是素材库：`source-pthread-bootstrap.patch`、`native-4k-*` 系列、`offline-native-gpu-broker.patch`、`non-apple-iommu-bootstrap.patch`、`native-video-framebuffer-map.patch.disabled` 等——onyx 之前修 pthread/workqueue 时遇到的问题，这里可能有同构补丁。

---

## 4. UniXNU-onyx（同机型失败地图）：为什么它没跑通

`TAKEOVER-UEFI.md` 是一本血泪账，几个关键坑对 onyx 有直接警示：

- **`text_offset` 坑**：ABL 把跳转地址算成 load address + text_offset。UniXNU 镜像把 firmware base `0xa7100000` 写进 text_offset，导致跳到 RAM 外——`Booting OKAY` 只是传输成功，代码根本没执行。修法：打包后把 text_offset 清零。**这说明"fastboot boot 成功"不等于"我们的代码跑了"。**
- **DXE 派发卡死**：用彩色背景 + 黑条标记 checkpoint 定位到 dispatch 停在第 45–55 个模块附近；`BdsDxe` 是延迟模块，FV 位置≠派发时机；一堆 fallback 驱动因为依赖/事件时序根本触发不了。
- **屏幕状态不是信号**：连 stock boot 都不亮 Redmi logo，二阶段才点亮。所以"黑屏"不能反推"没跑"。
- **framebuffer 几何错配**：panel 是 1440×3200，但 loader 交接的 framebuffer 是 1280×2772，后者才是对的——**panel 物理尺寸 ≠ framebuffer 几何**。

marble 能成、UniXNU‑onyx 不能成，最大差别就是：marble 有**驻留固件把显示 pipeline 全程管起来**，UniXNU‑onyx 在 UEFI DXE 阶段就卡死，根本没到能交接显示的程度。

---

## 5. onyx 现状 vs 跑通架构：逐项差距

| 机制 | marble（跑通） | onyx（现状） | 差距性质 |
|---|---|---|---|
| 显示驱动 | 固件驻留 + GOP 交接 + mailbox + DPU 直扫 | `MiniIOMobileFramebuffer` CPU memcpy 到 boot fb（iOS 16.5 协议） | **架构级**：缺 DPU/panel 交接层 |
| 换帧 | 写 DPU pipe 地址 + CTL_FLUSH，硬件扫描 | memcpy 后靠 Swift 回调，SWAP_HELD_MS=700 | onyx 没有真正硬件换帧 |
| 缓存一致性 | `dc civac/cvac/ivac` 三语义 + dsb | 部分有，但未系统化 | 需补 |
| UFS 完成 | GIC SPI 中断 + 自适应等待 + 5ms 超时 | 静态 GPT + 离线轮询，OCS3 未归因 | **功能性**：缺中断路径 |
| UFS 诊断 | OCS/HCS/SMMU/FAR 全落盘 | 仅日志里一条 OCS3 | 需补归因 |
| GPU | A725 内核 bringup + Turnip/Metal + 3 渲染补丁 | `adreno8=0` 关闭 | onyx 还没启用 GPU |
| 触控 | 固件驻留 + HID 请求字 | `touchscreen=0` 关闭 | 待恢复 |
| CPU | `cpus=7 sheng-smp=1`，大核全给 XNU | `bootcpu=7 cpus=1` | 权宜值，需解 SMP |
| 身份/UI | iPhone16,2 + scale 对齐 | iPhone18,3 / 26.6.2，几何待解耦 | 需对齐 |
| 引导链 | Mu‑Silicium UEFI + RootStage 驻留 | U‑Boot 壳 + xnuloader | 路线不同，不互换 |

---

## 6. 可迁移结论：走原路线，但该补的层要补

**继续走 U‑Boot + xnuloader 路线，不切 UEFI**（原因：UEFI 路线在 onyx 上 DXE 就卡死，比现在更远）。但把跑通项目证明必需的能力，用 xnuloader 现有的壳补上：

1. **显示交接层（最高优先级）**：在 xnuloader 里建立类似 `MARBLE_SCANOUT` 的 mailbox——固件侧把 DPU 当前 pipeline（pipe 地址、stride、flush mask、base）和 panel 电源状态打包，内核侧校验并接管。这是把"内存画面"变成"物理屏画面"的关键。onyx 的 U‑Boot 壳已经在改 BGRA 单 plane，方向对，但缺 DPU 寄存器写入和 flush 动作。

2. **panel 电源/亮度委托**：通过 mailbox 的 request/completed 协议让驻留固件控制 Novatek panel（onyx 是 NT38771），而不是内核直接摸 PMIC/DSI。亮度、休眠唤醒都要走这条。

3. **UFS 中断完成路径**：给 onyx 的 UFS 驱动接上 GIC SPI 完成中断 + 自适应等待，并把 OCS/HCS/SMMU FAR 落盘，先把那条 OCS3 异常归因清楚。注意 onyx 的 UFS 在 `0x1d84000`，stream/寄存器与 marble 不同，只能抄**方法**不能抄**地址**。

4. **CPU/SMP**：在 `cpus=1` 稳定后，逐步试 `sheng-smp` 式的多核 + self‑IPI，把高频核交给 XNU，为帧率打基础。

5. **GPU 后置但留路**：先保持 `adreno8=0` 进系统；渲染修复补丁（IOSurface presentation identity、间接纹理堆）先存档，等显示链稳了再上。花屏在跑通项目里是补丁修的，不是无解。

6. **触控**：Lavender 的 Novatek 驱动是最接近的参考，恢复 `touchscreen=0` 时优先看它的分层推进法。

**不能迁移的**：marble 的 SM7475 寄存器地址、DPU stream ID、panel 几何、iOS 18 dyld cache / launchd / trust cache、iPhone16,2 身份、UEFI 固件二进制、Polaris 的 iOS 26.5 用户态。版本 ABI 和板级常数强绑定，混用必崩。

---

## 7. 证据边界

- 本轮**只做静态源码分析**，没有操作手机（按用户要求，真机验证暂停）。
- marble 的"跑通"是**仓库作者的自述真机记录**，本轮读到的是源码与文档，未独立复现其开机。
- 源码已下载的本地副本在：`research/newprojects/case-study/src/marble/`（13 个驱动文件 + 2 个头文件），可逐行复核。
- 关键事实（mailbox 校验、三缓冲、DPU SMMU、UFS 中断等待）都来自实际源码，不是推测；对 onyx 的建议是"基于跑通架构的迁移推断"，需实机验证。

---

## 附：关键源码位置（本地副本）

- `MarbleScanout.cpp/.h` — 显示 mailbox、三缓冲、DPU 直扫、panel 委托
- `MarbleDisplay.cpp` — 固件 GOP 交接、display nub 注册、backboardd/SpringBoard sandbox grant
- `LegacyDisplayProbe.cpp` — IOSurface→framebuffer 桥、swap 校验、vtable hook 观测
- `MarbleUfs.cpp` — UFS 中断等待、OCS 诊断、SMMU/DMA、缓存一致性
- `MarbleAdreno.cpp` / `MarbleMetal.c` — GPU bringup、抢占、Metal 插件
- `MarbleCpu.cpp` — CPU 归属、SMP
- `MarbleTouch.cpp` / `NativeHomeInput.cpp` — 触控
- `MarbleDisplayFeatures.h` — 显示特性门控
