# onyx iOS26 移植 — 项目现状速览（2026-12-21）

一页看懂：机器是什么、走到哪了、卡在哪、怎么复现、下一步做什么。

## 1. 设备与目标

| 项 | 值 |
|---|---|
| 机型 | Redmi Turbo 4 Pro / POCO F7（代号 `onyx`） |
| SoC | 高通 SM8735 / 骁龙 8s Gen 4，8×Kryo |
| GPU | Adreno 825（A8xx / gen8_6_0，chip_id `0x44030000`） |
| 内存 / 存储 | 16GB / 1TB，UFS 4.1 |
| 面板 | 1280×2772 或 1220×2712（变体待确认） |
| 触摸 | Novatek NVT-ts-spi（SPI，GPIO 78 IRQ） |
| 目标系统 | iOS 26.6.2 (23G90)，与 K90 母本同版本 |
| 关键纠正 | onyx **不是**天玑；是骁龙 8s Gen4。onyx **已有** DPU 直扫，不缺 display 注册层 |

## 2. 启动链与方式

- U-Boot 壳 + xnuloader，从 Android fastboot **RAM-only** 临时引导。
- `xl reload/ramdisk/run` 流程；resident md0=`flashboot-ufs.apfs`，payload md1=`root-ramvar.apfs`。
- 每次跑完设备**安全回 Android**，不写分区、不刷机、不改内核（除重编验证那一次）。
- cmdline 基线：`rd=md0 rootdev=md0 root_apfs=ufs_darwin ufs=2 ufs_native=1 bootcpu=7 cpus=1 touchscreen=0 buttons=1 autounlock=1 adreno8=...`

## 3. run 时间线与结论（单变量推进）

| run | 变量 | 结论 |
|---|---|---|
| run88 | 基线 | 建立安全 RAM-only 基线 |
| run89 | 只读诊断 | 43s 回退 = `ContextService.xpc` 非平台二进制 panic |
| **run90** | 加三个签名参数 | **panic 消失，首次稳定跑满 360s，SpringBoard 真正起来** |
| run91 | `fbscale=2` | 像素量降到 44%，commit 时间减半，但仍 0 帧/秒、t35/t55 全黑 |
| run92 | `adreno8=20` | 6 秒 step1 panic（RSC 野地址） |
| **run93** | 重编内核修 RSC 基址 | **step1–14 全过，step14 后 HWSCHED ACK；step15 FAILED** |

三个签名参数（run90 突破点）：
```
amfi_get_out_of_my_way=1 cs_enforcement_disable=1 validation_disables=0x20000
```

## 4. 当前真实状态（不要高估）

- ✅ 系统启动到 launchd / SpringBoard，有 swap、有 commit，稳定跑满观察窗。
- ✅ GPU 从"死在 step1"推进到"step14 完成 + HWSCHED 启动"——**root cause 修复确认有效**。
- ⛔ **没有可见桌面**：t35 之后截图全黑（约 11KB 纯黑帧），与开 GPU 前一致。
- ⛔ 软件合成约 1.2s/帧，个别帧卡 23–57 秒。

**重要纠偏**：step1 修复 ≠ 显示修复。RSC abort 是启动早期 bug，与"像素能否送屏"是两件事。逐帧截图证明 run90（无 GPU）与 run93（有 GPU 修复）的 t15 画面几乎一样，t35 后都是纯黑。

## 5. 两个明确的卡点

### 卡点 A：GPU step15 — speed bin 242 不匹配（固件层）

```
adreno8: step 15: request 160 MHz and bandwidth index 2
adreno8: 15: HFI fatal message 100 data 0x3ec
adreno8: 15: HFI 100 word 0: ... 6f636572 65206472 726f7272  → "record error"
```
- step1 读 speed bin = 242（`0x40cc00f2`）；驱动只认 `bin==232` 用完整速度表，否则退回共享表。
- 源码注释："a speed this bin does not have would stop the bring-up at step 15"。
- 这是固件/速度表 bin 适配问题，不是再改一个地址能解决。

### 卡点 B：源像素合成（显示层）

- surface 的 UI 像素没有高效拷进 DPU 正在扫描的 framebuffer。
- 软件合成路径极慢；参考项目里有可迁移实现（docs/01、07、08）。

## 6. step1 根因与修复（已落地，值得复用）

| 平台 | SoC | Apps RSC 节点 | DRV2 基址 |
|---|---|---|---|
| K90（母本） | SM8750/sun | `rsc@16500000` | `0x16520000` ← 驱动硬编码 |
| onyx（真机） | SM8735/tuna | `rsc@17a00000` | `0x17a20000` ← 实际应为 |

- 精确符号化：`adreno8_rd`(adreno8.c:163 `ldr`) ← `adreno8_get`(:225) ← `adreno8_step_outside`(adreno8_cx.c:371)。
- `esr=0x96000010` = Synchronous external abort（访问无设备响应的物理地址）。
- 修复：`0x16520000` → `0x17a20000`，patch 见 `patches/phase2-gpu-rsc-base.patch`。
- 重编内核 28s 成功（UUID `7CFB69C7`→`C71F02B3`），run93 验证 step1 panic 消失。

## 7. 下一步

1. 攻 step15 的 bin 242 匹配（改源码重编再验）—— 工作量大，firmware fatal 可能不止一处。
2. 或止损：接受"系统跑着但黑屏"，转攻源像素合成（卡点 B）。
3. 低门槛贡献：跑长 run 看 swap 是否随时间累积到可见桌面。

详见 [README.md](../README.md) 与 [协作约定](../../AGENTS.md)。
