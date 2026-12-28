# onyx / 红米 Turbo 4 Pro — iOS 26.6.2 攻坚：A/B/C 三路线实测结论

日期：2026-12-21
设备：Redmi Turbo 4 Pro（onyx，SM8735 / 骁龙 8s Gen4，16GB+1TB，UFS 4.1）
基线：run90（签名绕过已验证生效，SpringBoard 真正起来，系统稳定跑满 360s）
本次三轮全部 RAM-only，不写分区、不改内核、不改文件系统，设备每次均安全回到 Android。

---

## 〇、一句话结论

**A 缓解但不根治；B 在 step1 固定 panic、走不通；C 的前提（缺 display 注册层）不成立、变体也不治本。**
系统当前实际状态是：SpringBoard 已经起来、有 swap、有 commit，**但软件合成慢到约 1.2 秒/帧、个别帧卡 23–57 秒，肉眼看到的是黑屏**。离"能正常用的桌面"还差一个能跑的 GPU 或一次渲染架构级改造。

---

## 一、路线 A：fbscale=2（降软件合成像素量）—— 部分生效

**改动**：run90 的 cmdline 末尾只加 `fbscale=2`（程序精确 diff：仅新增该参数，无丢失）。

**生效证据（说明方向对）**：
- `display 750x1624 on a panel of 1280x2772`（原 1206×2622）
- surface 750×1624 BGRA，bytes/row 4864 → 3072，像素量降到约 44%
- commit 1：1800ms → 658ms；commit 2/3：1800ms → 1196ms；commit 4：48324ms → 28738ms

**未根治**：
- 帧率仍 `4 frames in 59941 ms (0 a second)`，swap 仍只有 5 次
- t35/t55 截图仍全黑

**判断**：降像素量确实把软件合成时间减半，证明"软件合成是瓶颈"的判断正确；但没有改变"第 4/5 帧卡住几十秒"的模式。A 是缓解，不是根治。副作用：fbscale 会改写 DT 的 display-scale=2 和 375×812 逻辑点体系（与 onyx 真实 402×874@3 不同），但 backboardd 认到了 `size{750,1624} scale:2`，系统未崩，尺寸体系错乱不是致命问题。

---

## 二、路线 B：GPU 止损（adreno8=20）—— 固定 panic，L0 未过

**改动**：基于 run90，只改 GPU 相关（diff 验证）：`adreno8=0` → `adreno8=20 adreno8_keep=1`，删 `RWA_SOFTWARE=1`，不加 `gpu_log=1`（避开 run76 的日志溢出疑点）。

**结果**：10:25:46 起内核，10:25:52 返回——**6 秒即 panic**。

```
adreno8: step 1: read the GPU speed bin ...（step 1 正常）
adreno8: 1: RPMh has "gfx.lvl"/"cx.lvl"/"mx.lvl"/"SH0"/"MC0"/"ACV"/"CN0"（资源表读完）
FAULT: Unhandled implementation specific error esr=0x96000010 far=0xfffffff2ff5c8000
```

符号化（run87-unstripped + nm/atos）：panic 落在 `_get` / `adreno8_get` 这一组"读 GPU 资源后访问内存"的辅助函数，不是 GPU 硬件初始化本身。

**与历史 run76（12-19）对照**：
- run76：`adreno8=23 + gpu_log=1`，pc=`adreno8_say+0x90` / lr=`adreno8_get+0x64`
- run92（本次）：`adreno8=20`，无 gpu_log，pc=`_get+0x2d8` / lr=`_get+0x5a0`
- 两次都在 step 1 读 RPMh 之后 abort，far 地址不同（野地址）

**判断**：panic 与日志量无关（有无 gpu_log 都 panic）、与 adreno8=20/23 无关（都 panic）。这是**当前内核 + 当前 loader 环境下 GPU 路径的结构性障碍**，不是参数问题。12-17 定的 `adreno8=20` 止损方案也没用——step 1 是必经之路，躲不过。GPU 在这条路上暂时无解，除非改 GPU 驱动源码（超出本次范围）。

---

## 三、路线 C：RootStage display 注册层 —— 前提不成立，变体不治本

**原定义**：补 RootStage 式 display 注册 + validateSwap 层，让 CoreAnimation 持续出帧。

**核查发现 onyx 并不缺这些**：
- display 注册：backboardd `iomfb_populate_matched_displays` + `StartWindowServer: main display info ... size ... scale`（已认到屏幕）
- VSync 基础设施：`registerNotificationPort` / `kFBNotifyVSync=5` / `vsyncFired` / `armVSync` 齐全
- DPU 直扫：flip 层全程正常（run87/90 已证实）

**新发现（可作为后续假设）**：run91 日志只有 `notification port for type 7`，没有 type 5（VSync）注册——backboardd 在这套 IOMobileFramebuffer 架构下不走 VSync 出帧路径。marble 则有完整的 `sheng-vsync`（六类计数）。

**但变体（补 VSync type5 注册）不治本**：瓶颈是软件合成 1.2 秒/帧、commit 4/5 卡 23–57 秒；VSync 只提供节奏，不能让软件渲染变快。所以硬做这个改动预计无效。

**判断**：C 的原始前提不成立，最有希望的变体也不解决核心瓶颈。不建议按原定义投入。

---

## 四、全局判断：系统其实"在进"，只是慢到像黑屏

run91 的完整证据（不是快照误读）：
- 11 次 commit、5 次 swap，时间戳 40.8 / 42.0 / 43.2 / 100.7 / 124.1 秒
- commit 4 = 28.7s、commit 5 = 23.3s（卡顿），但 commit 6 已降到 630ms（管线在恢复）
- 内核帧统计"4 frames in 59941ms (0 a second)"是 t110 抓取时那 60 秒窗口的快照，不是全程
- t15 是完整 iOS 启动画面（Apple logo + Handing display to WindowServer + 进度条），t35/t55 全黑是软件合成卡顿期

也就是说：**SpringBoard 起来了、backboardd 在出帧、系统没死，只是帧率低到肉眼看起来是黑屏**。这比"完全进不去系统"更接近目标，但离"能用"还差得远。

---

## 五、下一步建议（按价值排序）

1. **修 GPU step1 panic（真正的根治）**：符号化已把 panic 定位到 `_get`/`adreno8_get` 读资源后的野地址访问。下一步应从源码查 step1 之后第一个 GPU 寄存器读的地址来源，对照 DTB 的 GPU base 与 SMMU 映射——这是唯一能让软件合成从 1.2s/帧降到实时的路。需改源码重编，工作量大但方向明确。
2. **延长 run 观察是否"最终出帧"**：run91 显示 commit 6 已降到 630ms，管线在恢复。可跑一次 15 分钟的 RAM-only run，看 swap 是否随时间累积到可见桌面。若成立，则"慢"可接受，先达成"能进系统"。
3. **补 VSync type5 注册（低优先，预计无效）**：仅在想验证"节奏是否影响出帧"时做，不解决慢的根本。

---

## 六、证据与边界

- 证据文件：`ramonly-run88/run91-*`（路线A）、`run92-*`（路线B）、`logs/101426-run.log`、`logs/102547-run.log`
- 符号化：run87-unstripped + nm/atos，panic 地址可复核
- 边界：A/B/C 结论均来自本次真机 run 日志 + 源码静态分析，可复核；第五条建议中的"延长 run"和"修 GPU"是推断，需真机验证。
- 参考项目（marble/Lavender/Polaris）的"跑通"是仓库作者自述，本轮只读源码未独立复现。
