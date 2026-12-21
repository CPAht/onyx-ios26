# 红米 Turbo 4 Pro（onyx）iOS 26.6.2 显示链移植实现方案

**日期**：2026-12-21
**基线**：onyx / SM8735（骁龙 8s Gen4）/ 1280×2772@120Hz / Novatek NT38771 / Adreno 825 / UFS 4.1
**参考项目**：FoXLinne/UniXNU_marble、sing0626/UniXNU-marble-ios18（port/ios18.7.11-marble）、Chromitsune/UniXNU-Lavender
**性质**：静态方案设计（本轮未操作真机）

---

## 0. 重要更正：上一轮结论需要修正

上一轮剖析文档里我写过"onyx 截图正常、物理屏无图的根因是缺 DPU 直扫 + 固件驻留 panel 维持这一层"。**本轮逐行核对实际部署源码和 run87 日志后，这个结论是错的，必须更正。**

事实是：**onyx 已经有一套完整、且在运行中的 DPU 直扫层**（`MiniFramebufferFlip.inc`），架构上与 marble 的换帧机制是同一类。run87 日志给出直接证据：

```
flip: mdss_gdsc f822f800 (on)          ← MDSS 电源域已开
flip: disp_cc_mdss_mdp_clk 00000001    ← DPU 时钟已开
flip: MDSS c0030000, DPU c0030000      ← DPU 版本寄存器读回有效
flip: ctl0: ... intf 00000002 fetch 00010000   ← ctl0 驱动 DSI 接口
flip: vig0: ... addr fc800000 stride 00001400  ← pipe 指向 boot framebuffer
flip: intf1: frames 1642 -> 1666 in 200 ms     ← 200ms 24 帧 ≈ 120Hz，面板在扫描
flip: ctl0, pipes 0x1 (flush 0x20001); frames flip between 0xfc800000 and 0xfd600000
                                       ← 双缓冲翻转已建立
```

所以"物理屏无图/黑屏"**不是**因为没有直扫，而是卡在更下游的环节。这个更正决定了整个方案的方向——我们不需要从零造直扫层，只需要补齐真正的缺口。

---

## 1. 两套显示架构对照（基于真实源码逐层）

| 层 | marble（真跑通，sing0626 fork） | onyx（当前状态） | 差距判定 |
|---|---|---|---|
| 固件驻留 + GOP 几何 | `MARBLE_SCANOUT` mailbox 放在 splash 尾部；内核 `PE_current_console` 取 GOP 几何并逐项校验 mailbox 的 base/span/width/height/stride | 固件同样在 splash(0xfc800000) 配好 DPU/panel 并持续扫描；内核 `flip_start()` 接管固件已配好的 pipe/ctl/intf | **等价**，onyx 用"寄存器探测"代替"mailbox 校验"，思路一致 |
| 双缓冲/三缓冲换帧 | 3 slot，`ownership.begin/latched` 状态机；`scanoutFlip` 写 SSPP 地址 + `CTL_FLUSH` | 2 缓冲 0xfc800000↔0xfd600000；`flip_point` 写 SSPP 地址 + `CTL_FLUSH` + 可选 `CTL_START` | **等价**，onyx 少一个缓冲，无 mailbox 分包 |
| DPU 寄存器基址 | MDSS 0xae00000 + MDP 0x1000；pipe 0x5000/0x7000...；CTL_FLUSH 0x16018 | MDSS 0x0ae00000 + MDP 0x1000；pipe 表 FLIP_PIPES=10；CTL_FLUSH 0x16018 | **同代同基址**，SM8450 vs SM8750 都是 DPU 直扫，寄存器布局高度相似 |
| 时钟/电源域 | 依赖固件已开（UEFI 交接） | `flip_start` 主动开 dispcc：GDSCR、mdss_ahb、mdss_mdp、vsync 时钟；日志确认 `mdss_gdsc on` | **onyx 更完整**（marble 靠固件，onyx 自己补了开时钟） |
| 背光/亮度 | `MARBLE_PANEL_BRIGHTNESS` 走 mailbox `request/completed` 委托固件；`MarbleBacklight.cpp` 做渐变 | `MiniFramebufferDCS.inc` 直接对 DSI0(0x0ae94000) 发 DCS 0x51；有完整 packet/ACK/超时/回读状态机，参照 SM8850/SM8750 同款面板序列 | **onyx 也有**，甚至更贴近 NT38771 的真机 DCS 序列 |
| **DPU SMMU 页表** | `dpuEnable()` 完整配置 stage-1：TTBR0、TCR2(SEP=7)、T0SZ32、MAIR、L1/L2/L3 页表；**这是修 fb bit31 越界 fault 的关键** | **完全没有**。onyx flip 直接把物理地址写进 SSPP_SRC0_ADDR，无任何 SMMU 配置 | **★ 真正的架构缺口** |
| 源像素供给 | IOSurface→三缓冲→DPU；`NativeMetal` 3 个补丁修 presentation identity/间接纹理堆/scheme-less metallib | `showLayers/drawLayer` 把 IOSurface 像素 CPU 拷到 panel buffer；`MiniFramebufferYuv.inc`；run87 修了 packed BGRA 的 plane gate | **onyx 潜在缺口**：源 surface 有效像素 / plane 处理 |
| 系统终态 | 桌面锁屏、Wi-Fi、5G VoLTE、6.5h 唤醒、AppSync 装 IPA（作者自述实测） | run88 到 SpringBoard + backboardd，约 64s 回 Android，无可见桌面，截图多为黑帧 | 差距在系统稳定性 + 显示源，非直扫层 |

---

## 2. 真正缺口定位（按优先级）

### 缺口 A：源像素没有可靠地到达 panel buffer（第一优先）

run88 交接证据：
- backboardd surface 早期是 `BGRA 1206×2622, pl 1`，晚期是 `pl 0`；
- 截图 `t285.png` 全黑、`t408.png` 非黑像素仅 0.65%；
- 源码 `showLayers` 的旧 packed 路径只接受 `pl 0`，run87 虽补了 plane gate（离线 4 项测试通过），但**未真机验屏**。

也就是说：直扫层在跑、面板在 120Hz 扫描，但喂给它的 buffer 可能是黑/无效像素。这是"截图正常 vs 物理屏无图"矛盾的最可能解释——**截图读的是内存 framebuffer 的某个视图，物理屏显示的是 DPU 从另一个 buffer 扫出来的内容**。

**验证方法**（无需改直扫层）：
1. 用 `kern.annibale.display_activity` sysctl 读 `mdss_readable/intf/frames/tear/autorefresh`（源码已实现，见 MiniIOMobileFramebuffer.cpp:1120）——确认 DPU 和 INTF 状态。
2. 用 `fb_src_tl=1` 打开 source timeline，看 `tl: v/s/l` 行里 swap→ready→copy→drawn 各阶段时间。
3. 关键：在 `flip_present()` 前后对 panel buffer 采样校验和（源码已有 `flip_sample_refresh` / recording 机制），确认"扫出去的 buffer 到底是不是黑的"。
4. 用已知色块注入：找一个能触发纯色 framebuffer 的 boot-arg，绕开 IOSurface 源，直接看物理屏是否变色——若变色则证明直扫+panel 链路是好的，问题 100% 在源像素供给。

### 缺口 B：DPU SMMU stage-1 页表（架构级，需评估是否必需）

marble 的 `dpuEnable()` 有一段关键注释和修复：
> SEP 0 takes IA[31] as the sign bit, so every address with bit 31 set but zero above it (the display's own framebuffer at 0xb90f7500) is out of TTBR0's range and faults at level 0.

onyx 的 framebuffer 在 `0xfc800000`（bit31=1，高位为 0），**正好命中 marble 描述的 fault 条件**。onyx 目前没有配 SMMU，DPU 直接物理访问——这在固件旁路（bypass）下能工作，但一旦 SMMU 被打开（例如 GPU/Metal 初始化时），DPU 取帧就会 fault。

这里存在两种可能，需要真机确认：
- **可能 1**：onyx 的 DPU stream 一直处于 SMMU bypass，`flip` 直接物理地址是对的，不需要 marble 那套页表 → 无需移植。
- **可能 2**：SMMU 某阶段被打开导致 DPU 取帧 fault → 需要移植 `dpuEnable()` 的 stage-1 页表，并把 SEP=7/T0SZ32 按 SM8750 的 stream ID 重配。

**判定方法**：读 apps SMMU（0x15000000）的 GFSR（0x048）和 GFSYNR0/1，看 DPU 的 stream ID 有没有 fault 记录；对照 `flip` 日志里 `MDSS c0030000` 之后 INTF 的 frame count 是否持续增长（当前日志显示在增长，倾向于可能 1）。

### 缺口 C：约 64 秒回 Android（独立于显示）

run88 在 t+64s 回 Android，交接文档明确"未见 panic、复位原因记录"。这个问题与显示链正交，但会中断任何显示验证。需要：
- 补齐复位原因记录（watchdog / panic / 用户空间主动 reboot）；
- USB 采样窗口提前到 75s 之前（当前采样点太晚，错过了回退时刻）。

---

## 3. 分阶段实现方案

### 阶段 0：离线取证（本轮已完成后半，剩余部分不需要真机）
- [x] 逐行核对 marble 真实源码（已完成，`case-study/src/marble/` 15 个文件）
- [x] 逐行核对 onyx 实际部署源码（已完成，flip/DCS/MiniIOMobileFramebuffer）
- [x] 核对 run87 日志确认直扫在运行（已完成）
- [ ] 静态审计 `showLayers/drawLayer` 对 `pl 0/pl 1`、bytes-per-element、planeCount 的处理，列出所有"源有效但目标仍黑"的路径

### 阶段 1：色块注入验证（下一次真机的第一步，单变量）
目标：把"直扫+panel"与"源像素"解耦，判定问题归属。
- 保留 run88 全部启动参数，只增加一个 boot-arg 让 framebuffer 在 `flip_present` 前写入已知色块（红/绿/蓝交替）；
- 观测：物理屏是否出现色块（需用户拍物理屏照片，截图不算）。
- 通过标准：物理屏出现色块 → 缺口 A 定位为源像素问题；无色块 → 回查缺口 B（SMMU）。

### 阶段 2：源像素链路修复（依阶段 1 结果）
- 若源像素问题：对同一 surface ID、同一 swap 核对"源有效像素→drawLayer/dirtyBand→panel buffer 非黑"全链路（交接文档 B 方案的通过条件）；
- 复用 marble 的 `native_gop_scanout_snapshot()` 思路：加一个从 panel buffer 读回的校验和 output，让每次 flip 都可离线核对。

### 阶段 3：SMMU 页表（仅当阶段 1 判定需要时）
- 移植 `MarbleScanout.cpp:dpuEnable()` 的 stage-1 页表框架到 onyx；
- 关键差异：SM8750 的 DPU stream ID 与 marble 不同，需从 DT（`ae00000.qcom,mdss_mdp` 的 iommus 属性）读取实际 stream ID，不能硬编码 marble 的 0x2800/0x400；
- 保留 marble 的失败即回滚机制（读回 TTBR/TCR 校验、10ms fault 监听、undo 恢复原寄存器）；
- boot-arg 门控（如 `onyx-dpu-audit=1`），失败自动回退 bypass，不引入新黑屏风险。

### 阶段 4：稳定性（与显示并行）
- 补复位原因记录；
- 修 UFS OCS3 读异常（marble 的 GIC SPI 中断 + 自适应 spin/pause/block + 5ms 超时可借鉴，但属于另一条工作线）。

---

## 4. 能迁移 / 不能迁移清单

**能迁移（架构与方法）**：
- mailbox 式"固件驻留 + 几何校验"的**思路**（onyx 已用寄存器探测实现同等功能，无需照抄）
- `native_gop_scanout_snapshot()` 的 panel buffer 读回校验方法
- `dpuEnable()` 的 stage-1 页表 + SEP=7 + 失败回滚框架（按需）
- 3 个 NativeMetal 渲染补丁的**思路**（修 presentation identity / 间接纹理堆 / scheme-less metallib）——花屏问题，按用户要求后置
- Lavender 的 Novatek 触控驱动（与 onyx NT38771 同厂，可直接借鉴）

**不能迁移（硬件/版本绑定）**：
- 具体寄存器地址、pipe 偏移、TCSR 配置（SM8450 vs SM8750 不同）
- SMMU stream ID（按 onyx DT 重取）
- dyld shared cache、iOS 18 身份、签名票据（onyx 是 iOS 26.6.2 / Darwin 25.6.0）
- marble 的固件 mailbox 二进制布局（onyx 固件不含该协议）

---

## 5. 结论与建议

1. **更正上一轮误判**：onyx 已有 DPU 直扫层且在 120Hz 运行，不缺"直扫+panel 维持"这一层。
2. **真正卡点前移到源像素供给**：截图正常但物理屏无图，最可能是 DPU 扫描的 buffer 里是黑/无效像素，而非扫描链本身坏了。
3. **下一步最高价值动作**：色块注入单变量真机 run（阶段 1），用物理屏照片判定问题归属——这一步能把显示问题从"猜测"变成"二选一定位"。
4. **SMMU 页表是架构级保险**：当前倾向 bypass 可用（frame count 在涨），但需读 GFSR 确认，作为阶段 3 备选。
5. **64s 回 Android 是独立问题**，必须在任何显示验证前补齐复位原因记录和采样时序。

### 源码归属说明（重要，避免后续找错文件）

本方案核对的"带 flip 的显示源码"位于 `k90-port-ref/hackios-xnu-kernel/xnu/files/iokit/Kernel/`（`MiniFramebufferFlip.inc` 779 行、`MiniFramebufferDCS.inc`、`MiniIOMobileFramebuffer.cpp` 12-19 版）。需要注意：**`uboot-work/hakios-xnu-kernel-main/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp` 是 11-02 的旧版、不含 flip**，全盘也没有在该树找到 Flip.inc/DCS.inc。但部署内核 `hakios-kernel`（SHA `42f0ebec...`，与 run87 交接一致）的二进制里**确实含完整 flip 代码**（15 条 `flip:` 字符串，`1218-pre-workq` 备份同样有），run87 日志也实际打出 flip 行。

结论：实际编译时取的源码不是 uboot-work 树里那份旧 cpp，而是从别处（k90-port-ref 或专门 build 树）拉的新版——两处源码树与最终二进制之间存在不一致。**后续改显示代码前，必须先确认真正的编译输入路径**，否则改了 uboot-work 里的文件不会进内核。这一点需要在下一次上机前用构建日志/时间戳核实。

**证据边界**：marble 的"跑通"是其仓库作者自述实测，本轮只读源码与文档未独立复现；onyx 的结论基于实际部署二进制字符串 + run87 日志 + 带 flip 的源码副本，属静态分析，仍需真机验证。
