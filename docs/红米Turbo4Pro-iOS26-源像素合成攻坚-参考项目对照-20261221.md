# 红米 Turbo 4 Pro（onyx）iOS 26.6.2 — 源像素合成攻坚：参考项目逐层对照

日期：2026-12-21　承接：run90 签名绕过突破 → 主线程转攻"源像素合成"
方法：真机 run90 日志 + 真正编译内核的源码基线 + 参考项目真实源码（marble/Polaris）三方可对照

## 一句话结论

run90 已经证明：签名、SpringBoard、DPU 扫描链都不是问题。UI 像素没上屏的**真正机制**是——onyx 关闭了 GPU（`adreno8=0`），CoreAnimation 走"软件 CPU 镜像"合成，一帧要 1.7~48 秒；360 秒内 backboardd 只提交了 **4 次 swap（0 帧/秒）**，屏幕一直停在 boot splash 或黑屏。对照 marble：人家做成的关键不是"扫描链"，而是**让 GPU 接管 surface（GPU handoff），把整帧直接交给显示，而不是 CPU 逐像素画**。这是 onyx 与"跑通"之间最后一道结构性差距。

## 一、先纠正一个认知：t15 那张"完整启动画面"不是 iOS UI

之前把 t15 的 Apple logo + "Handing display to iOS WindowServer" + 进度条 100% 当作"显示链正常"的证据。逐行核对时间线后必须更正：

| 事件 | 内核时间 | 说明 |
|---|---|---|
| t15 截图（有画面） | 08:00:32 | **固件 boot splash**，在第一次 swap 之前 |
| swap 1（iOS 首帧） | 08:00:42 | CoreAnimation 第一次提交 surface |
| t35 截图（全黑） | 08:00:55 | swap 之后 |
| swap 4（最后一帧） | 08:01:20 | 之后到 360s 再无 swap |

也就是说：**iOS 自己的 surface 一上屏（swap 1），屏幕就变黑**。boot splash 是固件画的，跟 iOS 的渲染路径无关。所以"显示链正常"的结论只对固件 splash 成立，对 iOS UI 不成立。

## 二、真正卡点的精确定位（源码级 + 日志级）

### 1. 绘制其实是成功的

源码基线 `research/xnu-baseline/xnu-12377.121.6/iokit/Kernel/MiniIOMobileFramebuffer.cpp`（1190 行，含全部日志字符串，就是真正编译进内核的那份）显示：

- `show()` → `showLayers()` → `drawLayer()` → `drawRows()` 这条路径是通的
- 日志 `tl: src N ... mode helper band 2772 surf N fmt 0x42475241(BGRA) p 1087@0` 证明：每帧把 surface 画了 2772 行（满屏），耗时约 2ms（内核侧拷贝）
- `mfb: zero-swap surface N drawn 0 ... zero 0` 里的 `drawn 0` 是 **GPU 提交计数器**（`AnnibaleGPU.cpp`），onyx 关了 GPU 所以恒为 0；而 `zero 0` 说明 surface **不是全零、有内容**。之前把 `drawn 0` 当成"没画像素"是误读——它是探针报警，不是根因。

### 2. 卡点在"谁来出帧、多快出帧"

```
annibalemetal[backboardd]: commit 1 took 1800 ms over 3 works
annibalemetal[backboardd]: commit 4 took 48324 ms over 3 works
MiniIOMobileFramebuffer: 4 frames in 78500 ms (0 a second), 2543 us each in the driver
annibalemetal[backboardd]: no AnnibaleGPU service (the gpu was not started)
annibaledrawable: no AnnibaleGPU service: booted without gpu=1, no GPU to give a surface to
surface plane 0 using software CPU mirror from 0x115184000
```

关键链条：

1. `adreno8=0` → 内核不启动 AnnibaleGPU 服务
2. backboardd 的 Metal 没有 GPU 可用 → surface 走 `software CPU mirror`（CPU 软件镜像）
3. 软件合成一帧要 1.7~48 秒（其中第一个 work "2 binds, 0 textures" 耗时 1675ms 是清屏/填充，纯 CPU 逐像素）
4. 360 秒只提交 4 次 swap，帧率 0/秒 → 屏幕停在旧帧/黑屏

对照：`drawLayer` 内核拷贝只花 2ms，瓶颈完全在用户态软件合成那 1.7~48 秒。所以问题**不在内核显示驱动，在 GPU 缺席导致的软件渲染**。

**补强证据（排除性，源码基线字符串 + run90 日志双向核对）**：内核里本有一条门控——`swap %u and later ones with surfaces the GPU never finished are not shown: the GPU has stopped; the panel keeps its last frame`（GPU 停止后拒绝显示后续 swap、面板冻结最后一帧）。在 run90 全部日志中**这条从未出现**，说明不是"内核主动拒绝显示"。更决定性的是内核帧统计原文：

```
MiniIOMobileFramebuffer: 4 frames in 78500 ms (0 a second), 2543 us each in the driver,
after 0 us waiting for the GPU ... 0 swaps waited for the frame before, 0 gave up
```

即内核侧每帧只花 2.5ms、**等待 GPU 用时 0 微秒**、0 次 swap 因等 GPU 而放弃。这把结论钉死：内核显示驱动完全不阻塞，19.6 秒/帧的时间**全部消耗在用户态出帧间隔**（与 `commit 4 took 48324ms` 吻合）。因此下一步应针对"降低用户态软件合成成本"（路线 A），而不是去改内核显示驱动或 GPU 门控。

### 3. 尺寸/scale 是次因，但已排除为主因

- 内核日志：`display 1206x2622 on a panel of 1280x2772`（逻辑尺寸已正确设为 1206×2622，surface 也是 1206×2622，映射 self-consistent）
- backboardd：`StartWindowServer: size:{1206,2622} scale:3`
- marble 专门有 `offline-legacy-unit-scale` + `MarbleScreenGeometry.m` hook `UIScreen._nativeScale` 处理 scale/nativeScale 不一致（"DynamicSplit 只在 nativeScale==scale 时正常"）。onyx 用户态已注入 `annibale-statusbar.dylib` 等同类库，这套机制大概率已有，故不作为主攻方向。

## 三、参考项目"做成了什么 + 具体怎么做"（按你的要求逐层拆）

### marble（真正跑通桌面/锁屏/WiFi 的 fork）

1. **固件驻留扫描**：splash 尾部放 `MARBLE_SCANOUT` mailbox，buffer0 固件 console，slot1-3 给 XNU；panel 电源/亮度/刷新率走 mailbox request/completed 协议委托固件。（已分析过）
2. **显示注册层**：`LegacyDisplayProbe.cpp` 通过 `native_root_block_register_display()` 把真实显示注册给 RootStage；`validateSwap()` 逐项校验 surface 的 width/height/format/planes/stride/allocation 与 canvas 尺寸、rotation、display-scale，只接受合规 swap——这就是"UI 像素能持续进 buffer"的关卡。
3. **swap 时间线可观测**：`SwapEvent{submitted, offered, done}` 记录每个 swap 从提交→交给 GPU copy→完成的时刻；`native_legacy_copy_timing_observed()` 统计像素拷贝次数/字节——人家把"有没有提交/有没有完成/完成有没有交给显示"全链条拆开可查。
4. **GPU handoff（最关键的差异）**：`sheng-fb-gpu=1` 时，`native_gop_gpu_offer()` 把 surface 直接交给 GPU handoff presenter（`NativeGOPPresenter`），显示驱动"offers frames instead of copying them"——**整帧交给显示，不走 CPU 逐像素**。这是 marble 能持续出帧、onyx 卡在软件合成的根本分野。
5. **失败也有退路**：`native_legacy_gpu_fallback_observed()` 记录 GPU offer 失败回退；即便回退，也是 copy 而非软件画。

### Polaris（iOS 26.5 通用安装包）

- `unixnu.toml`：`amfi_get_out_of_my_way=1 cs_enforcement_disable=1 validation_disables=0x20000 -apfs_shared_datavolume` —— 前三正是 run90 已验证生效的签名绕过；`apfs_shared_datavolume` 是 shared data 卷方案（onyx 单卷 System、无 Data，走 rd=md0 绕过，等价）
- 内核二进制含 `display-scale` / unit scale 相关实现，与 marble 同源思路
- 安装包价值在于"完整用户态 + 成熟的显示/scale 配置"，但其 dyld cache 绑定 iOS 26.5/Darwin 25.5.0，不能整包移植到 onyx 的 26.6.2/25.6.0

## 四、onyx 与"跑通"的最后差距（一张表）

| 环节 | marble（跑通） | onyx（run90） | 差距性质 |
|---|---|---|---|
| 签名校验 | 绕过参数 | 已绕过（run90 验证） | 已消除 |
| SpringBoard | 正常 | pid 6 正常启动、壁纸/checkIn | 已消除 |
| DPU 扫描 | 固件 mailbox + DPU 直扫 | flip 层 120Hz 在跑 | 已消除 |
| 显示注册/swap 校验 | RootStage register + validateSwap | 无对应层，backboardd 认到 display 但只提交 4 次 swap | **缺** |
| **surface 出帧** | **GPU handoff，整帧交显示** | **`adreno8=0`，CPU 软件镜像，1.7~48s/帧** | **核心差距** |
| 帧率 | 持续 60/120Hz | 0 帧/秒 | 结果 |

## 五、下一步（按风险从低到高）

### 路线 A（最低风险，先做）：提高软件合成效率，让"能看见"先成立
不改 GPU、不改内核，只调 boot-arg / 用户态：
- `fb_threads=8`（当前默认，软件 `drawRows` 用多线程分摊）——确认是否已满配
- 降低逻辑分辨率减轻 CPU 合成负担：`fbscale=2`（把 375×812 逻辑点按 2 像素/点，而非 3），surface 像素数降到 (2/3)²≈44%，软件合成与 CPU 拷贝都大幅加速。这直接针对"1.7s/帧"的瓶颈，且是纯 boot-arg 单变量、可归因。marble 也有 Standard(375pt)/Display Zoom(320pt) 两档的同类处理。
- 观察 swap 频率是否从 0/秒上升、色块之外的 UI 是否出现。

### 路线 B（中期）：让 GPU 真正接管 surface
- 参照 12-17 的止损路径，重新验证 `adreno8=N adreno8_keep=1` 在 onyx 上能否过 scratch 判据（GMU/SMMU/fence），确认后再考虑发布服务
- 目标是把 `software CPU mirror` 换成 GPU surface，帧率从 0/秒提到可用
- 风险高：12-17 之后又退回 `adreno8=0`，说明当时没过止损；开 GPU 必须单独完成 SoC 地址/DMA 保留区/固件来源/故障恢复验证（交接文档 nuwa-impl-notes 明确要求）

### 路线 C（对标 marble 架构）：补显示注册/swap 校验层
- 在 xnuloader 侧或内核里补 RootStage 式的 display 注册 + validateSwap 观测，把"有没有提交/完成/交给显示"拆开可查
- 这是长期结构补齐，不是本轮能落地的改动

## 六、给本轮的建议

先走**路线 A 的 `fbscale=2`**：它是纯 boot-arg 单变量、零风险、直接针对已确认的瓶颈（软件合成 1.7~48s/帧），且 marble 有同类成功先例。若 swap 频率上升、UI 出现，则证明方向正确，再决定要不要投入路线 B 的 GPU 攻坚。

## 七、证据与边界

证据文件：`ramonly-run88/run90-log-t110.txt`、`run90-shots/*.png`、`run90-driver.out`
源码：`research/xnu-baseline/xnu-12377.121.6/iokit/Kernel/{MiniIOMobileFramebuffer.cpp,MiniFramebufferRows.inc,MiniFramebufferFlip.inc,MiniFramebufferYuv.inc}`、`research/newprojects/case-study/src/marble/{LegacyDisplayProbe.cpp,MarbleScreenGeometry.m,MarbleScanout.cpp}`

边界：所有 onyx 结论基于真机日志 + 真正编译源码的静态分析，可复核；`fbscale=2` 的效果是推断，需真机验证。marble 的"跑通"是仓库作者自述实测，本轮只读源码未独立复现。本轮未操作真机、未写分区、未改内核。
