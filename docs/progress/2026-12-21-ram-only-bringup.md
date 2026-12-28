# RAM-only bring-up 第一轮（2026-12-21）

- 镜像：`run88`～`run93` 系列 RAM-only UEFI 镜像（`patches/legacy-uefi/` 对应补丁）
- 设备：onyx / 16 GiB / Android A 槽
- 结论：从 Android fastboot 临时引导 iOS 26 用户态，跑到 GPU step14，卡在 step15（GMU HFI fatal 100）

## 1. 打通的链路

| 阶段 | 结果 | 关键点 |
|---|---|---|
| U-Boot / `xnuloader` | ✅ | RAM-only loader，从 Android fastboot 临时引导 |
| UFS / APFS（`rd=md0`） | ✅ | 静态 GPT + W-LUN `0xd0`，ramdisk 从 md0 加载 |
| pthread / workqueue | ✅ | 从 stub 改为真实回调，修掉 `workq_create_threadstack` 返回 NULL |
| 签名绕过 | ✅ | 三个 boot-arg 消掉 `ContextService.xpc` panic，系统首次稳定跑满 360 s |
| SpringBoard / launchd | ✅ | pid 6 SpringBoard 持续运行，有 swap、有 commit |
| GPU step1 野地址 | ✅ | K90 遗留 RSC 基址 `0x16520000` → onyx `0x17a20000` |
| GPU step2–14 | ✅ | 固件加载（`gen80600` 别名）、HFI、SMMU、GMU、`HWSCHED START acknowledged` |
| GPU step15 | ⛔ | GMU 回 `HFI fatal message 100` / `record error`；speed bin 242 不在驱动 SKU 表 |
| 可见桌面 | ⛔ | 软件合成约 1.2 s/帧，t35 之后全黑 |

## 2. 当时的判断

「离能用的桌面还差一个能跑的 GPU」。这个判断在 12-24 之后被推翻了一部分：真正的形态是 GPU 能跑命令流（fence 完成），但纹理分配与描述符代际不匹配。详见[diag14～16](2026-12-28-diag14-16-springboard-draw.md)。

## 3. 留档价值

- `patches/legacy-uefi/` 的六个补丁（8 核拓扑、GPU 固件别名、RSC 基址、平台门控、Novatek 触摸接线、固件白名单）记录了最早一轮硬件拉通的必要改动，其中 **RSC 基址与固件别名** 在后续内核里仍然有效。
- `tools/legacy-ram-only/` 的 `run88`～`run93` 脚本展示了 RAM-only 刷写节奏：每次只换一个变量、失败立即回 Android。
- 这一轮的教训：**GPU 固件加载成功 ≠ GPU 能用**。step14 全过之后仍然可能是描述符层面的静默错误，必须靠 fence 与 SMMU fault 的组合判据。