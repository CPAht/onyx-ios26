# 如何参与 onyx iOS26 移植

一个人能走到 step14，剩下的路需要更多人。这里说明怎么参与最有效。

## 先读什么

按顺序读 `docs/` 下的文档，先建立共同认知：

1. `01-参考项目跑通机制深度剖析.md` —— 别人（同机型 / 同 SoC）是怎么跑通的，哪些是已验证的现成方案。
2. `10-GPU-step1野地址根因与修复.md` —— **最新进展**，理解 step1 为什么 panick、怎么修的、现在卡在哪。
3. `09-ABC三路线结论.md` —— A/B/C 三条路线分别验证到什么程度，避免重复踩坑。

## 参与方式（按门槛从低到高）

### 1. 有真机，愿意跑验证（最需要）

`scripts/` 下是完整的 RAM-only 验证脚本（run88 → run93）。特点：

- 从 Android fastboot 临时引导，**不写分区、不改内核、不刷机**，跑完安全回 Android。
- 每个脚本的 cmdline 差异都在注释里写清楚，可单变量对照。
- 需要：解锁的 onyx / POCO F7、Android 电量 >30%、一根数据线。

跑完把内核日志（`xl log` 输出）和截图发到 Issue，格式：

```
机型：Redmi Turbo 4 Pro / POCO F7 / 其他
面板：CSOT / 天马（如已知）
脚本：runXX-xxx.sh
电量：起跑 / 结束
日志：（贴关键段或附件）
截图：（t15 / t35 / t55）
```

### 2. 熟悉 Adreno A8xx / GMU / HFI / RPMh（当前最卡的地方）

GPU step15 的现场：

```
adreno8: step 15: request 160 MHz and bandwidth index 2
adreno8: 15: HFI fatal message 100 data 0x3ec
adreno8: 15: HFI 100 word 0: ... 6f636572 65206472 726f7272   → "record error"
adreno8: 15: the GMU's log ... deadba55（成片）
```

已知线索：
- step1 读到 speed bin = **242**（`0x40cc00f2` 低 9 位）。
- 驱动 `adreno8_cx.c:342` 只在 `bin==232` 时用完整速度表，否则退回共享表；`adreno8_speed=14` 被 clamp 到 10。
- 源码注释自己写着 "a speed this bin does not have would stop the bring-up at step 15"。

期待：确认 onyx 的 A825 真实 speed bin 语义 / 速度表 / 电压点，给出把 242 正确纳管的 patch。

### 3. 熟悉 IOSurface / CoreAnimation / framebuffer 合成

当前软件合成约 1.2s/帧，帧率 0。参考项目里已有可迁移的"源像素 → framebuffer"拷贝实现，见 `docs/07`、`docs/08`。需要有人把它做高效。

### 4. 熟悉触摸 / 显示面板

- 触摸：Novatek NVT-ts-spi，SPI 19.2MHz，GPIO 78 IRQ，两种面板变体（CSOT / 天马）。
- 显示：面板 1280×2772 / 1220×2712，DSC、亮度都待实测。

## 提交规范

- **一个 Issue / PR 只做一件事**，便于单变量归因。
- 改内核源码的 patch：说明改了哪个文件哪一行、为什么、真机验证结果。
- 真机日志：贴关键段 + 附件，不要只贴结论。
- 不确定的地方明确标"待验证"，不要当结论传播 —— 这个项目已经因为过早下结论返工过几次。

## 行为准则

- 友好协作，就事论事。
- 不分发厂商固件、Apple IPSW、他人出厂 MAC 等受版权 / 合规约束的内容。
- 所有真机操作自行承担风险；本项目不对设备损坏负责。

## 当前分工建议

| 卡点 | 认领状态 |
|---|---|
| GPU step15 speed bin 242 适配 | **空缺，急招** |
| 源像素合成提速 | **空缺，急招** |
| Novatek 触摸驱动 | 有骨架（`phase4-touch-nvt-wiring.patch`），待真机 |
| Wi-Fi / BT (WCN786x) | 空缺 |
| 长 run 验证 swap 是否累积到可见桌面 | 空缺，门槛低 |

想认领就在 Issue 标题写 `[认领] xxx`。
