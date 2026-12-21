# onyx 移植调研整合 v3 — 双内核路线决策与真机成果

日期：2026-12-16　｜　目标系统：**iOS 26.6.2 (23G90) / XNU 12377**（用户锁定）

---

## 0. 一句话结论

固件包已解析、两个新项目已深挖、全网已扫。**出现了一个必须先决策的路线分叉**：

- 你要的 **iOS 26.6.2 (XNU 12377)** 只有 K90 母本（`iola1999`）在做，onyx 上没有先例；
- onyx 上**唯一真机跑通**的是 `defixoff/hakios-onyx`，但它跑的是 **iOS 16.5 (XNU 8796)**；
- 两者同源于上游 `oosexgang/hakios-xnu-kernel`，**硬件驱动层可跨版本复用**，用户态/内核 ABI 不行。

因此最优策略是：**以 K90 的 26.6.2 为内核/用户态母本，把 defixoff 在 onyx 真机验证过的驱动与硬件地址移植进去**。这条路有新证据支撑，比 v2 的"纯静态推导"可信度高一个量级。

---

## 1. 固件包解析结果（已完成）

`~/Downloads/onyx_global_images_OS4.0.2.0.XOLMIXM_17.0/`（另有 10G tgz），Android 17 / 澎湃 OS 4.0.2.0。

已提取并落盘：
- `firmware-extract/dt/onyx-stock.dtb`（440,268 字节）——**真机完整设备树**，来自 `dtbo.img` 的唯一 entry。
  - `strings` 确认：`Qualcomm Technologies, Inc. Onyx based on SM8735`、`qcom,tuna-mtp`、`xiaomi-touch`、`novatek,NVT-ts-spi`。
  - 面板物料：`qcom,mdss_dsi_o10u_36_02_0b_dsc_vid` / `o10u_42_02_0a`（与固件代号 XOLMIXM 的 O10U 一致），另含 vt-dr6130 fhd+ 144Hz 系列。
- 分区/引导资产（在 images/ 内，未复制）：`uefi.elf`(2.8M)、`abl.elf`、`vendor_boot.img`(100M)、`boot.img`(100M)、`dtbo.img`(18M)、`super.img`(9.8G sparse)、`rawprogram*.xml`、`partition_ext_o10u.xml`、`NON-HLOS.bin`、`MODEM-FW.bin`、各 `.mbn`(tz/hyp/aop/dsp 等)。

解析工具：`tools/fdt_parse.py`（纯 Python，无依赖）。vendor_boot v4 的 `dtb_size=0`（主 DTB 不在其中，在 dtbo），ramdisk 表字段在该固件上为空值——固件 blobs 主要在 `super.img` 的 vendor 分区，需要 `lpunpack`/`simg2img`（本机缺失，下一步在 Linux 环境或用 pip 工具处理）。

**结论：v2 里"必须 root 抠 fdt"的前提已解除**——真机 DTB 已从官方包离线拿到。

---

## 2. 两个专项项目深挖

### 2.1 `defixoff/hakios-onyx` —— 本次最有价值的发现

**真机已验证**（README 标 2026-12-15 v33–v35，设备页标 v17）。RAM-only `fastboot boot`，重启回 Android。

- 内核：**XNU 8796.121.2 / iOS 16.5**（`xnu-8796.121.2` tag）。
- 已工作子系统：引导链、显示（DPU v10 VIG0 + QSEED4 硬件缩放 1125×2436→1280×2772，120Hz，0 闪烁，最高 89 FPS）、GPU（Adreno 825 gen8_6_0，1150MHz，Metal-on-Vulkan/Turnip，0 fault）、Wi-Fi（**WCN7750 peach**，ath12k，GIC SPI 768–799，实机 Safari 上网）、CPU（**7 核：6×A720 + 1×X4**，bootcpu=1 cpus=7）、内存 55.3GB/s、电池（TI BQ27Z561）、触摸（**Novatek NT38771**，SPI，250Hz）、按键（SPMI arbiter v7）。
- 未做：UFS 写（baseband_guard 挡住）、音频/相机/基带/蓝牙/振动部分标为未移植（README 顶部比设备页更乐观，以 README 2026-12-15 为准）。
- 固件 blobs（需从自己手机提取，不入库）：`gen80600_gmu.bin`、`gen80000_sqe.fw`、`gen80000_aqe.fw`、`gen80000_zap.mbn`、`novatek_nt38771_o10u_fw_csot.bin`。**你的固件包里应有这些**，下一步可对照提取。

**已拉取到工作区**（`research/newprojects/hakios-onyx/`）：`devices/onyx/README.md`、`device.conf`、`soc.args`、`configs/onyx.config`、`CHANGELOG.md`、GPU 驱动 `hakios.onyx_adreno.c`(130KB)、触摸驱动 `hakios.onyx_touch.c`(105KB)、按键/调频/电池/温度驱动、`mkbootimg.py`。

**真机实证硬件地址（比 DTS 推导更可信）**：
```
GPU:     gpu@0x3d00000        gmu@0x3d37000(0x68000)   rscc@0x3d50000
         smmu@0x3da0000       gpucc@0x3d90000          gx_clkctl@0x3d68000
         qfprom@0x221c8000    gcc@0x100000             cmd_db@0x81c60000
         llcc_bcast_or@0x26800000 / and@0x26c00000    cx_misc@0x3d9e000
         chip_id 0x44030000 (A8xx gen8_6_0，与 K90 的 A830 同代)
SoC:     IPA@0x3e40000  GSI@0x3e04000  IPCC@0x406000  RSS@0x17a20000
         APPS_SMMU@0x15000000  SMEM@0x81d00000  IMEM@0x14600000
         WPSS@0x97000000(size 0x1900000)  wifi_sid=0x1400  MSI=0x17110040  SPI=768
触摸:    TLMM@0x0f100000  GCC@0x100000  QUPv3 SE4@0x00a90000  GPI1@0x00a00000
         NT38771 PID 0x5998, 控制器 0x031400, TE=GPIO78, SPI GPIO16-19
```

**关键 cmdline（真机验证过，可直接引用）**：
```
rd=md0 bootcpu=1 cpus=7 small_cores=0 cpufreq=1 ddr=2 gpu=1 adreno_speed=11
metal=1 metal_m2v=1 gpu_recover=1 gpu_hub_mhz=600 fb_hz=120 fb_ca_hz=120
buttons=1 buttons_board=onyx touchscreen=1 wifi=1 wifi_again=1 thermal=1 battery=1
fb_direct=1 wallpaper_freeze=1
```

### 2.2 `Firef1yfly/UniXNU-onyx` —— UEFI 启动的实战排错宝库

目标 iPadOS 17.7.11 (21H461)/UniXNU，**未进菜单**（legend：DEBUG 文本后变浅蓝、10 秒自动重启回 Android）。全部 `fastboot boot`，从未刷机。冻结在 2026-12-06。

价值不在"能启动"，而在它把 onyx 的 UEFI 启动陷阱逐条实测清楚了：
- **text_offset 陷阱（最重要）**：stock `boot_a` 的 `text_offset=0`，打包器输出错填 `0xa7100000`（固件基址），ABL 按 `jump=load+text_offset` 跳到 RAM 之外 → 显示 Booting OKAY 但从不执行。打包后必须清零该字段。脚本 `scripts/make-menu-image.py --fd --dtb --ramdisk` 已处理。
- **复位语义**：`ResetSystem(EfiResetCold)` 在 onyx 是 no-op（PSCI SMC 不复位）；SError/总线错误约 57s 复位；CpuDeadLoop 130s 内不返回 → 判定卡点靠"时间线"而非屏幕。
- **显示 GDSC 门控**：MDSS 基址 `mdss_mdp@0xae00000`（与 DTS 一致），DISP_CC GDSCR 默认 collapse，访问前须清 `SW_COLLAPSE` 并 poll `POWER_ON`（patch 0030→0031→0032）。面板是 `dsi_cmd_mode`，自刷新 ABL 最后一帧，所以"灰屏"不能证明崩在哪。
- 完整 UEFI patch 系列 0001–0032（BootShim FDT 保持、SEC handoff guard、PreBoot 注入点颜色编码等），`patches/uefi/`。
- 有 `dts/onyx.dts`、`dts/onyx.dtb`（最小 bring-up DTS，DRAM 故意留 0，不从别 machine 推断）、`porting.toml`（135KB，逐项记录证据）、`proprietary-files.txt`（空模板，等你填）。

**已拉取**：`board.toml`、`porting.toml`、`dts/onyx.dts`(API 返回 0 字节，需 raw)、`configs/onyx_defconfig`、`docs/TAKEOVER-UEFI.md`(102KB)、`proprietary-files.txt`。

### 2.3 全网其它项目

| 项目 | 平台/版本 | 状态 | 可借鉴 |
|---|---|---|---|
| `mkygraphics-dev/ONYXIOS_POCO_F7` | 目标 26.6.2（K90 fork） | 草案、未上真机、patch 打不到 K90 母本 | onyx 地址表（但触摸误标 FocalTech，实为 Novatek） |
| `Project-Silicium/Mu-Silicium` | UEFI | 有 `onyxPkg`/`onyx.toml`/`onyx.dtb`，第三方构建成功 | FD_BASE=0xA7100000/SIZE=0x300000 |
| `namvunhatle/ios-nothing` | SM8735/iOS 27 | G0–G3 离线完成，BL 未解锁 | 从 onyxPkg 派生的 UEFI 路线 |
| `Fcaing/hakios-pkr110-ios26` | SM8750/iOS 26.6.2 | — | 用户态第二参考 |
| `crdroidandroid/android_kernel_xiaomi_sm8735-devicetrees` | 源码 DTS | 7335 文件，已下载 | `qcom/onyx-*.dtsi`、`tuna*.dtsi` |
| `MEIZU-22-SM8735-Development/*`、`Firef1yfly/UniXNU-sm8735-common` | SM8735/UniXNU | 11月，早期 | `dts/sm8735.dtsi` 通用层，可对照 GIC/内存 |

全网再搜 `onyx ios xnu` / `sm8735 hackios` / `poco f7 ios` 等关键词均为 0 结果——**onyx 上的 Darwin 移植目前就是上面这几家，没有遗漏的大项目**。

---

## 3. 关键矛盾与决策建议

### 3.1 版本冲突（必须你来拍板）

| 路线 | 内核 | 用户态 | onyx 真机基础 | 工作量 |
|---|---|---|---|---|
| **A（你指定的 26.6.2）** | XNU 12377 | iOS 26.6.2 | 无先例；需把 defixoff 的 8796 驱动改写适配 12377 ABI | 大（内核 API 差异 + 26 用户态） |
| **B（跟随真机成果）** | XNU 8796 | iOS 16.5 | 全套驱动真机验证，开箱即用 | 小（但有现成 16.5 用户态） |
| **C（双轨）** | 先 B 验证硬件，再 A | — | 用 B 摸清 onyx 硬件，再喂给 A | 最稳，但周期最长 |

**我的建议：走 C。** 理由：defixoff 的 16.5 成果是唯一真机证据，先把它跑起来验证你的机器/固件包与驱动一致（尤其触摸固件、面板变体、GPU），把"硬件层是否 OK"这个最大不确定性消掉；同时并行做 A 的内核 ABI 适配。直接冲 A 的风险是：26 用户态 + 新内核 ABI + 未验证硬件，三个变量叠在一起，出问题无法定位。

如果你坚持只要 A，我继续，但要明确：**K90 的 26.6.2 用户态是 iPhone18,3/V57AP 那一套，iOS 26 的 backboardd/SpringBoard 对驱动 MIG 接口、entitlement 的要求与 16.5 不同，defixoff 的驱动不能二进制复用，只能作为"硬件寄存器操作参考"重写。**

### 3.2 需要修正的既有结论

- **CPU 拓扑**：v2 profile 写的 8 核 (1+7)、`bootcpu=7` 是错的。defixoff 真机是 **7 核 (1×X4 prime + 6×A720)、`bootcpu=1 cpus=7 small_cores=0`**。DTS 里虽有 8 个 cpu 节点（含一个可能 disabled 的），但真机可用是 7 核。profile 已据此更新。
- **触摸**：确认 Novatek NT38771（不是 FocalTech，也不是 Synaptics）。defixoff 真机驱动可直用。
- **Wi-Fi**：确认 WCN7750（peach），不是早期猜的 WCN7850。
- **GPU**：确认 A825 = A8xx gen8_6_0，chip_id 0x44030000，**与 K90 的 A830 同代**——K90 的 `adreno8/` 驱动可作 26.6.2 基线，defixoff 的 `onyx_adreno.c` 提供 onyx 专属时钟/电压/SMMU 序列。

---

## 4. 下一步行动（按优先级）

1. **决策版本路线**（A / B / C）——这是唯一需要你拍板的事。
2. 从固件包 `super.img` 提取 GPU/Wi-Fi/触摸固件 blobs（需 `lpunpack`；可装 Python `android-simg2img`/`lpunpack` 或在 Linux 跑）。对照 defixoff 的 5 个 blob 名 + UniXNU 的 Wi-Fi 固件清单。
3. 若走 A：做 defixoff 驱动 → 12377 的 API 差异分析（我先出一份逐驱动对照表）。
4. 若走 B/C：直接以 defixoff 为母本，用你的 O10U 面板固件跑一次真机验证。
5. K90 母本 `adreno8.c` 与 defixoff `onyx_adreno.c` 合并，产出 onyx 26.6.2 的 GPU 驱动初稿。

---

## 5. 资产清单

```
turbo4pro-port/
├── 调研整合-v3-双内核路线决策.md   ← 本文
├── 评估与适配方案.md               （v2，策略部分以本文为准）
├── research/同平台项目调研.md      （v2 调研）
├── 采集指引-FDT与固件包.md
├── phase0-checklist.md
├── hardware-delta.csv
├── firmware-extract/dt/onyx-stock.dtb  ← 真机 DTB（新）
├── tools/fdt_parse.py                  ← 解析工具（新）
├── onyx/onyx.conf, onyx.platform.c     ← profile（已按真机数据修正）
research/newprojects/
├── hakios-onyx/     ← defixoff 驱动 + 配置（新）
└── UniXNU-onyx/     ← UEFI 排错文档 + 配置（新）
```
