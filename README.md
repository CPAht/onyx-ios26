# iOS 26 on Redmi Turbo 4 Pro / POCO F7 (onyx)

> 社区协作项目：把 **iOS 26.6.2 (23G90)** 跑到 **Redmi Turbo 4 Pro / POCO F7**（代号 `onyx`，高通 **SM8735 / 骁龙 8s Gen 4**，16GB+1TB，UFS 4.1）上。
>
> **状态**：系统已启动到 launchd / SpringBoard，但还没有可见桌面（软件合成极慢，肉眼黑屏）。GPU bring-up 已推进到 step14，卡在 step15。
>
> 本仓库汇集到目前为止的**实测日志结论、可复现脚本、内核 patch 和移植分析文档**，希望同机型的开发者一起接着做。

---

## 📌 当前进展（截至 2026-12-21）

| 阶段 | 状态 | 证据 |
|---|---|---|
| U-Boot + xnuloader 启动链 | ✅ 跑通 | RAM-only loader，可从 Android fastboot 临时引导 |
| UFS / APFS（`rd=md0`） | ✅ 跑通 | 静态 GPT + W-LUN `0xd0`，ramdisk 从 md0 加载 |
| pthread / workqueue | ✅ 修好 | 从 stub 改为真实回调，修复 `workq_create_threadstack` NULL |
| **签名绕过** | ✅ 突破 | 三个 boot-arg 消除 `ContextService.xpc` panic，系统首次稳定跑满 360s |
| **SpringBoard / launchd** | ✅ 起来 | pid6 SpringBoard 持续运行，有 swap、有 commit |
| GPU step1 野地址 panic | ✅ 根治 | 定位为 K90 遗留 RSC 基址 `0x16520000`→ onyx `0x17a20000`，重编内核验证通过 |
| GPU step2–14 | ✅ 通过 | 固件加载（gen80600 别名）、HFI、SMMU、GMU、`HWSCHED START acknowledged` |
| **GPU step15** | ⛔ 卡点 | GMU 回 `HFI fatal message 100` / `"record error"`；speed bin=242 不在驱动预期 SKU 表 |
| **可见桌面 / 首帧** | ⛔ 未达成 | 软件合成约 1.2s/帧，t35 后全黑；逐帧截图与未开 GPU 时一致 |

**一句话**：离"能用的桌面"还差一个能跑的 GPU，或一次渲染架构级改造。

---

## 📂 仓库内容

```
docs/                                  分析文档（按阅读顺序）
  01-参考项目跑通机制深度剖析.md         ← 先看这个：别人怎么跑通的
  02-评估与适配方案.md                   K90→onyx 分层复用评估
  03-硬件规格对账.md                     真机 DTB 地址逐项核对
  04-UBOOT-启动壳-续作手册.md            启动链搭建与续作
  05-BRINGUP-完整执行手册.md             全流程操作手册
  06-签名绕过突破-run90.md               签名 panic 的突破过程
  07-显示链移植实现方案.md               源像素→framebuffer 方案
  08-源像素合成攻坚.md                   参考项目对照
  09-ABC三路线结论.md                    A/B/C 三条路线的实测判定
  10-GPU-step1野地址根因与修复.md         ★ 最新、最完整的根因与修复
  11-GPU首帧止损点报告.md                 L0–L4 判据与验证器
  12-双内核路线决策.md                   技术路线选择
patches/                               内核 / loader patch（git apply -p1）
  phase1-8core-topology.patch            8 核拓扑
  phase2-gpu-firmware-alias.patch        GMU 固件名别名 gen80600
  phase2-gpu-rsc-base.patch              ★ RSC 基址修复 0x16520000→0x17a20000
  phase3-platform-gate.patch             平台门控
  phase4-touch-nvt-wiring.patch          Novatek 触摸接线
  phase4b-firmware-allowlist.patch       固件白名单
scripts/                               RAM-only 真机验证脚本（run88→run93）
  run88-safe-driver.sh  ...  run93-gpu-rscfix-driver.sh
CONTRIBUTING.md                        如何参与（重点看）
```

> 注：为保证可读性，本仓库文件名使用了编号前缀或英文名，内容与桌面中文原文档一致。

---

## 🎯 最需要帮手的地方

1. **GPU step15 的 speed bin 242 适配**（最高优先级）
   - 驱动 `adreno8_cx.c` 只在 `bin==232` 时用完整速度表，否则退回共享表；onyx 读到 242。
   - 源码注释明确写着"bin 不匹配会在 step15 停住"。需要查 onyx 真实 GPU speed bin 语义，把 242 纳入正确速度表。
   - 相关：`adreno8_cx.c:342` speed bin 判定、`adreno8_hfi.c:682` 速度表构造。
2. **源像素合成**：surface 的 UI 像素如何高效拷进 DPU 正在扫描的 framebuffer。当前软件合成 1.2s/帧。参考项目里有可迁移实现（见 docs/07、08）。
3. **触摸驱动**：Novatek NVT-ts-spi（SPI，GPIO 78 IRQ，两种面板变体），K90 的 Goodix 驱动不可复用。
4. **Wi-Fi / 蓝牙**：WCN786x / WCN7750 二义，固件与 ath11k/ath12k 路径待实测。
5. **任何一项的真机验证**：只要有同机型设备 + 耐心，按 scripts/ 里的脚本就能复现。

---

## ⚠️ 边界与合规

- **RAM-only**：所有验证都从 Android fastboot 临时引导，不写分区、不改内核、不改文件系统，设备每次安全回到 Android。不提供也无法提供可刷成品。
- **固件与 IPSW 不入库**：厂商固件 blob、Apple IPSW、出厂 MAC 等请自行从官方渠道获取，本地处理，不随本仓库分发。
- **同 SoC ≠ 同机器**：Turbo 4 Pro 与 POCO F7 的面板、触摸、分区可能有国内版差异，必须用真机 DTBO / live FDT 校验。
- **这不是稳定系统**：蜂窝、蓝牙、App Store 登录、相机、视频录制等均未闭环。目标当前是"进桌面"。

---

## 🤝 一起做

如果你是：
- 有 **onyx / POCO F7 / 同 SM8735 机型** 且愿意跑真机验证的 —— 欢迎开 Issue 认领一个卡点。
- 熟悉 **Adreno A8xx / GMU / HFI / RPMh** 固件的 —— step15 的 speed bin 问题需要你。
- 熟悉 **IOSurface / CoreAnimation / framebuffer 合成** 的 —— 源像素合成需要你。
- 只想围观学习的 —— Star 一下，进展会更新在这里。

具体参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 🙏 致谢

母本项目 K90（annibale）移植、defixoff/onyx 8796、UniXNU 系列、Polaris iOS 26.5、Mu-Silicium onyxPkg，以及所有公开设备树与固件资料的作者。站在你们肩上，这条路才走得动。

---

*本仓库为技术研究与社区协作而建，与任何商业实体无关。iOS、macOS、Snapdragon、Adreno 等商标归各自所有者。*
