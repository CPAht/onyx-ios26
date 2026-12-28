# K90 → 红米 Turbo 4 Pro（onyx）移植：评估与适配方案 v2

> 更新：2026-12-16。相对 v1 的关键变化是**起点大幅抬高**：找到了上游 onyx 的 UEFI 平台包、SM8735 的完整开源设备树、以及一份同机型的地址级移植草案。目标系统锁定 **iOS 26.6.2 (23G90)**，与 K90 母本完全一致。
> 详细调研见 `research/同平台项目调研.md`；FDT/固件包怎么给我见 `采集指引-FDT与固件包.md`。

## 1. 结论先行

**能做，而且比上一轮判断更接近"工程实现"而不是"可行性研究"。**

三个决定性的好消息：

1. **UEFI 不用从零做。** 上游 `Project-Silicium/Mu-Silicium` 已有 `Platforms/Xiaomi/onyxPkg`（POCO F7 / 同 SoC），`onyx.toml` + `MemoryMapLib` 已给出真实内存布局，且被第三个项目实测"构建成功"。v1 里最大的 🔴 项降级为 🟡。
2. **设备树不必只靠真机。** CRDroid 有 `android_kernel_xiaomi_sm8735-devicetrees`（7335 文件）开源树，含完整 onyx 专用 DTS；SoC 地址已逐项落地。
3. **同机型有人做过地址级草案。** `mkygraphics-dev/ONYXIOS_POCO_F7` 把 onyx 的 GIC、GPU、UFS、SMEM、CPU 拓扑、调频域全部从 DTS 抄进 profile 并附来源。它没上过真机，但省掉了最枯燥的一步。

同时，三条硬边界不变：

- **没有可刷成品**。厂商固件、iOS IPSW、出厂 MAC、解锁的真机，缺一不可；这些我无法离线生成。
- **锁屏 ≠ 日常可用**。蜂窝、蓝牙、App Store 登录、视频录制在 K90 本仓也仍是未完成项，onyx 只会更难。
- **这是按周推进的工程**。当前进度适合把目标定为"UEFI → loader → 内核日志 → 首帧锁屏"。

一句话：**可行性从"中高"上调为"高"；工作量从"重做前 60%"下调到"补齐设备层 + 调通首屏"，但后段外设仍是长期战。**

## 2. 硬件对照与纠错

| 项 | K90（annibale） | onyx（Turbo 4 Pro / POCO F7） | 影响 |
|---|---|---|---|
| SoC | SM8750 / 骁龙 8 至尊版 | SM8735 / 骁龙 8s Gen 4 | 同代高通，平台 `tuna`/`sun`，BootShim 与 UEFI 路线一致 |
| CPU | Oryon 2+6 | 8× Kryo，MPIDR `0x0..0x700`，core 7 prime（capacity 1157） | 小核位图应为 `0x7f`，不是 v1 写的 `0x0` |
| GPU | Adreno 830（A8xx，6CCU/3slice） | Adreno 825（A8xx，4CCU/2slice，chip_id `0x44030000`） | **同架构**，A8xx 驱动可直接作为基线 |
| GIC | `0x16000000` / `0x16080000` | `0x17100000` / `0x17180000`，ITS `0x17140000` | 必改 |
| 显示 | 1440×3200，splash `0xFC800000` | 面板 1220×2712 / 1280×2772（变体待定），`Display_Reserved 0xFC800000` | framebuffer 候选值已存在，待运行时确认 |
| 触摸 | Goodix（`touchscreen=2`） | **Novatek NVT-ts-spi**（SPI，GPIO 78 IRQ，19.2 MHz，两种面板变体） | v1 写的 Synaptics 是错的；ONYXIOS 写的 FocalTech 来自 QRD 参考设计，也不是 onyx |
| Wi‑Fi | 实测型号见母本 | WCN786x（Wi‑Fi 7）或 WCN7750（同为 SM8735 的不同机型用 7750） | 固件与 ath11k/ath12k 路径需实测 |
| UEFI | `annibalePkg`，FD `0xA7100000/0x300000` | **上游已有 `onyxPkg`**，同 FD 布局，`Kernel 0xA8000000`、`DXE_Heap 0xBAE40000` | 可直接复用，主要核对厂商驱动与 DTB |
| iOS | 26.6.2 (23G90) / iPhone 17 IPSW | 同左 | **用户态完全一致，无需改动** |

关于 GPU 的纠错值得单独说：ONYXIOS 作者把 A825 写成 "a7xx"，但 Mesa/Turnip 把它注册为 `FD825 (gen8_6_0)`，属性链 `a7xx_base → a7xx_gen3 → a8xx_base → a8xx_825`，和 A830 同属 A8xx 切片家族。因此 K90 仓里 `xnu/files/bsd/dev/adreno8/` 的价值比那份草案估计的更高。

## 3. 分层复用评估（v2）

✅ 直接复用 / 🟡 需适配 / 🔴 需重建

| 层 | 状态 | 依据 |
|---|---|---|
| iOS 26.6.2 用户态 / 注入 / TrollStore | ✅ | 两个项目目标版本完全相同 |
| APFS 可写卷 / NVRAM / 双系统框架 | ✅ | 逻辑通用，按 onyx GPT 重算分区即可 |
| A8xx GPU 驱动 + Metal 翻译 | 🟡 | 同架构；改规模参数、寄存器、微码、调频表；`PAYLOAD_BASE` 无关 |
| GICv3 / timer / PSCI / 多核 | 🟡 | 地址表已齐，改 `platform_onyx` 即可 |
| UFS / 块设备 | 🟡 | 控制器 `0x1d84000`，分区与 LUN 按 onyx 重测 |
| Boot / UEFI（onyxPkg） | 🟡 | **上游已存在且构建通过**，核对 `Binaries/onyx` 与 DTB 变体 |
| 设备树 profile | 🟡 | 开源树 + onyx 草案已覆盖绝大多数地址；差分校验即可 |
| 显示 / framebuffer | 🟡 | GOP 候选 `0xFC800000`；面板时序/DSC/亮度需实测 |
| 触摸 | 🔴 | Novatek SPI 新驱动；K90 的 Goodix 驱动不可复用 |
| CPU 调频 / 温控 / 电池 / 充电 | 🔴 | EPSS 地址已知，但 PMIC arbiter 与电量计未闭环 |
| Wi‑Fi / 蓝牙 | 🔴 | 芯片型号二义，固件/HCI/MAC 需重建 |
| 相机 / 音频 / 传感器 / 震动 | 🔴 | sensor、macro、codec、haptic 均不同 |
| 基带 / 蜂窝 | 🔴 | K90 自身也未完全闭环，建议后置 |
| 厂商固件集合 | 🔴 | 必须从官方刷机包或手机提取 |

粗略：可复用/轻改约 **50–60%**，重约 **40–50%**。首屏路径（UEFI→loader→内核→framebuffer）现在大部分是"核对"而非"编写"。

## 4. 分阶段路线图（v2）

每阶段有过关条件，过不了就停，不堆不确定性。

### Phase 0 — 资料与采集（现在就能做）
- 现有：`k90-port-ref/`（母本 + 三子模块）、`research/sm8735-dt/`（设备树）、`research/`（onyx 草案与同 SoC 项目资料）。
- 你提供：官方澎湃 OS 4 线刷包（优先）**或** root 下的 `/sys/firmware/fdt`；iPhone 17 的 26.6.2 IPSW 本地留好。
- 过关条件：DTB/DTBO、固件清单、分区表齐全；`onyx/` 下 TODO 有来源。

### Phase 1 — profile + loader 平台
- 以 `mkygraphics-dev/ONYXIOS_POCO_F7` 的 patch 与地址表为底，改写成 **K90 fork 的 struct 格式**（`core_mpidr[]`，不是草案的 `core_shift`）。
- 填 GIC `0x17100000/0x17180000`、8 核 MPIDR `0x0..0x700`、小核位图 `0x7f`、`FB_BASE=0xFC800000`（候选）。
- 过关条件：`xnuloader` 在 onyx 的 UEFI 上启动并打印屏幕/日志。

### Phase 2 — UEFI 验证（不再是新建）
- 从 Mu-Silicium 取 `onyxPkg`，核对 `onyx.toml`、`MemoryMapLib`、`Resources/DTBs/onyx.dtb`；替换/补齐 `Binaries/onyx` 厂商驱动。
- 若厂商驱动缺失，参考 `ios-nothing` 的 `docs/uefi.md` 做离线内存映射冲突校验。
- 过关条件：`fastboot boot Mu-onyx.img` 能进 UEFI 菜单与 loader。

### Phase 3 — 内核早期启动
- bootargs 从 `cpufreq=1 bootcpu=7 cpus=8` 起步，先不启用触摸；跑 verbose 内核日志。
- 过关条件：无早期 panic，日志稳定，能看到 GIC/CPU/UFS 识别。

### Phase 4 — 显示 + 触摸（锁屏里程碑）
- 确认面板变体（CSOT / 天马）、DSC 与分辨率；写 Novatek SPI 触摸驱动。
- 过关条件：出锁屏界面且触摸可用。这是仓库要求的"新设备必须建立锁屏结果"。

### Phase 5 — GPU / Metal（尽早验证）
- A825 规模参数、GMU/HFI、微码、调频表；先软件渲染出首帧，再开 GPU。
- 过关条件：桌面流畅。**建议 Phase 3 之后就做 GPU probe，别拖到最后**——如果 A825 的 A8xx 分支走不通，整个体验价值会大打折扣。

### Phase 6 — 外设与固件
- Wi‑Fi/BT、音频、相机、电池充电、震动、传感器逐项 bring-up，一次一个变量。
- 蜂窝放到最后，接受"无蜂窝可用桌面"作为阶段目标。

### Phase 7 — 持久化 / 打包 / 回归
- 按 onyx GPT 划 `darwin*` 分区、建 APFS、生成该机专用 `boot-ios.img`、TrollStore、升级/卸载流程。
- 过关条件：重启保留数据、Android 槽可切回。

## 5. 风险与止损点

- **变砖风险**：改 GPT/刷引导不可逆；操作前备份 GPT、boot、vendor_boot、uefi。
- **同 SoC 不等于同机器**：Mu-Silicium 的 onyxPkg 面向 POCO F7；Turbo 4 Pro 的面板、触摸、分区可能有国内版差异，必须用你的 DTBO/live FDT 校验。
- **草案作者的两处误判已纠正**（A825 代际、FocalTech 触摸来源），但草案仍未上真机，其地址表只能作为高可信起点而非结论。
- **A825 不确定性**：同架构但规模缩减；RB/GMU 数量、微码、功耗表都可能不同。早验证。
- **合规**：厂商固件和 Apple IPSW 不进 git、不随成品分发，全部在你本地处理。
- **时间**：按周，不按晚。

## 6. 立即可做的三件事

1. 下载官方澎湃 OS 4 **线刷包**，原样放进 `turbo4pro-port/onyx/capture/`，告诉我文件名。
2. 本地准备 iPhone 17 的 iOS 26.6.2 (23G90) IPSW（不用发给我）。
3. 如果手机已 root，顺手按 `采集指引-FDT与固件包.md` 路线 A 补一份 live fdt；没有 root 就跳过，不影响主线。

拿到 1 之后，我会更新 `onyx/onyx.conf` 与 `onyx/onyx.platform.c` 为实值，并给出第一版可构建的 patch 组合。
