# 2026-12-29：基于 `UniXNU` + `NativeMetal` 深度分析的 onyx（SM8735 / Adreno 825）iOS 26 移植适配方案

> 目标机：Redmi Turbo 4 Pro / POCO F7（`onyx`，SM8735，Adreno 825，16 GiB，1280×2772@120 Hz，NT38771），iPhone18,2 / iOS 26.6.2（23G90）/ XNU 12377.121.6。
> 证据基线：`onyx-ios26` `main = 87e4f5a`、内核树 `onyx-port = b2fd8d6`、`nativemetal-825` `feat/adreno825-ios26 = 85667e3`，以及 2026-12-29 10:24 前的 `diag35`–`diag42` 上机/外脑记录。
> 原则：一切硬件写入以原厂固件与真机只读采值为依据；不猜改；单变量上机；未验证项明确标注。

---

## 0. 总判断（先给结论）

**不要切换到 `UniXNU/Adreno740` + 上游 `NativeMetal` 主线，也不要推倒当前已 PASS 的 K90 Annibale GP GPU 栈。应采用「A 轨保交付 + B 轨做原生化」的双轨收敛方案。**

三条硬证据支撑：

1. **上游 NativeMetal 的编译与目标 GPU 是 A740，不是 A825**：`UniXNU/NativeMetal` `README.md`（`19d7e70`）明写 "Mainline native Metal -> Adreno 740/750"；`docs/drivers/native-metal.md` 给出 `chip_id = 0x43050a01`；`cpp/air-to-nir/src/ir3_pipeline.cpp` 固定 `ir3_shader_get_variant(0x43050a01)`；`manifests/mesa_pin.json` 钉住 Mesa `85fda3b36405`（A740 IR3 后端）。`docs/porting/gpu.md` §1 明确规定「另一代 GPU 需先实现匹配的内核后端与 PM4/编译器支持再启用前端」。
2. **本机 `nativemetal-825` fork 已完成 A825 真值层，但原生编译链未闭环**：`feat/adreno825-ios26 @ 85667e3` 新增 `cpp/pm4-a825`（`NM_A825_CHIP_ID 0x44030000`、`GMEM 0x260000`、`UCHE_TRAP_BASE 0x1fffffffff000`、UBWC 5、4 CCU、2 slices 等 live 真值）、`rust/backend-xnu-adreno/src/annibale.rs`、`metal-plan` A825 布局与 `schema` 契约；但 `cpp/air-to-nir/include/air_to_nir/air_to_nir_cabi.h:17` 明确注明 **"requires Mesa gen8 IR3 (not in pinned Mesa 85fda3b3)"**。即：常量/布局/PM4 真值已就位，`AIR → NIR → IR3(gen8)` 编译器仍缺后端。
3. **当前 K90 Annibale GP 路已在真机跑通关键判据，且领先同 SoC 的 UniXNU 社区方案**：`diag35` 与 `diag36g` 的 `check_capture.py` 为 PASS（`BO_FAIL=0`、`wrc=0` 83/77 次、`diag18 A825 TRUTH=3`、`Overlay didFinishFirstBoot=1`）。反观 UniXNU `devices.toml` 中同机型的 `Firef1yfly/UniXNU-onyx` 仍明确 "No boot into the UniXNU menu is claimed yet"，仅完成 ArmDTPlatform/ArmCpu/SoftwareAES/XnuPrelink/DarwinBoot 五个通用组件；同 SoC 的 `luming`（小米 Civi 5 Pro）、`m2582`（魅族 22，Adreno 825）均无 GPU 真机跑通记录（`m2582` 的 `record_state = "invalid"`）。

因此：**以 `AnnibaleGP + adreno8 + nativemetal-825` 作为唯一可验收主线；把 `UniXNU` 当作组件库、工程方法学与外设真值对照源；原生化按阶段做等价替换，每阶段都必须以既有 PASS 判据为回退门禁。**

---

## 1. 上游项目深度解剖（一手事实）

### 1.1 `UniXNU/NativeMetal`（HEAD `19d7e70`，204 个文件）

| 层 | 路径 | 实际职责与关键边界 |
|---|---|---|
| Metal 前端 | `objc/NativeAdrenoMetalV2/NativeAdrenoMetalV2.mm`、`RustPacBoundary.c` | arm64e Objective-C++ Metal bundle（PAC 边界）；无 `metal2vulkan`、无 Turnip、无 `libLLVM` |
| 编译器 | `cpp/air-to-nir/` | Apple AIR 2.9 → Mesa NIR → **A740 IR3**；Format-v3 原子磁盘缓存；`ir3_pipeline.cpp` 传 `0x43050a01`；`HAVE_FUNC_ATTRIBUTE_PACKED=1` 是 Mesa `85fda3b3` ABI 硬要求 |
| 编译垫片 | `cpp/compiler-shim/` | 编译后端 C ABI 隔离 |
| 执行规划 | `rust/metal-plan/` | render-pass / GMEM / UBWC 4.0 / hazard / fence planner；本机 fork 已加 `a825_tests` |
| PM4 发射 | `cpp/pm4-a740/` | A740 专用 emitter；`third_party/mesa-registers/xml/adreno/` **已含 `a8xx_descriptors.xml`、`a8xx_enums.xml`、`a8xx_perfcntrs.xml`**（可复用寄存器 XML，不等于生成代码已适配） |
| XNU 后端 | `rust/backend-xnu-adreno/{abi,transport,lib}.rs` | `NativeAdrenoABI v2`、`Method 21 SubmitManifestFlex`、GopFramebuffer scanout；本机 fork 新增 `annibale.rs` |
| Linux 验证后端 | `rust/backend-linux-msm/` | 走 `drm/msm`，用于上机前的离线/真机 Linux 交叉验证 |
| 契约与工具 | `schema/`、`manifests/mesa_pin.json`、`tools/` | 4 份冻结 schema、Mesa pin 与 sha256 逐字节复现校验、离线测试套件 |

**离线验证五件套**（`docs/drivers/native-metal.md`）：`verify_schemas.py` → `run_cpp_tests.py` → `RUSTFLAGS="-D warnings" cargo test --workspace` → `verify_rust_cpp_e2e.py` → `run_air_tests.py`。

### 1.2 `UniXNU/UniXNU`（HEAD `71222d6`，2884 个文件）

- **组件目录**：`components.toml` 登记 50+ 组件（`Adreno740`、`NativeMetal`、`AdrenoMetal`[已弃用]、`ArmSmmu4K`、`AdrenoPM4`、`AdrenoFirmware`、`Sm8550Platform`、`ShengUfs`、`QcomDsiDcsDisplay`、`QcomPmicHaptics`、`QcomQshSensors`、`NativeTouchID`、`FuxiCamera`、`QcomBaseband` 等），`devices.toml` 登记 200+ 设备/分支记录，`feeds.toml` 管源。
- **默认页表**：`docs/porting/page-tables.md` = **16 KiB CPU + 4 KiB GPU/外设 SMMU 混合**（`CONFIG_XNU_ARM64_16K_PAGES=y`，`CONFIG_XNU_NATIVE_CS_HASH_CACHE=n`），由 `ArmSmmu4K` 将 16 KiB CPU 页展开为 4×4 KiB SMMU 描述符，支持 2 MiB block / 64 KiB contiguous。四条硬规则：不硬编码 4096/16384，一律 `PAGE_SIZE`/`ARM_PGSHIFT`；外设 SMMU 显式 4 KiB 对齐；16K CPU 下 DPU/GPU import 要处理 sub-page offset；签名与打包按目标 OS profile 页大小。
- **GPU 移植规范**：`docs/porting/gpu.md` 要求先完成 platform DMA、页表、基础显示，再按「匹配 GPU 代际 → 电源/固件 → 内存与提交 → 调度 → 构建 stage → 帧诊断」推进；`docs/porting/gpu-diagnostics.md` 给出 `log=1 gpu-trace=1 gpu-perf=1 diag-export=240` 与 `decode-gpu-trace.py` / `check-gpu-trace.py` 的统一时间线诊断。
- **主线性能契约**：`UniXNU/LLM-Docs` `native-metal/README.md` 规定 7 项前置工程契约与 120 Hz 三档验收（A 档 avg≥118 FPS、p99≤12.5 ms；B 档 Liquid Glass avg≥110 FPS；C 档重型 3D 60 Hz 稳 60 FPS），并要求 GPU/display PR 保持 Draft 至真机自测通过、与 LLM-Docs 互链。
- **明确弃用**：`AdrenoMetal` / `metal2vulkan` / Turnip 仅作历史回归基线，不用于新移植。

---

## 2. 延伸方案对照与可复用性裁决

| 方案 | 硬件 / OS | 实证状态（一手来源） | 对 onyx 的裁决 |
|---|---|---|---|
| `Firef1yfly/UniXNU-onyx` | **同机型 onyx / SM8735**，iPadOS 17.7.11 | `devices.toml` `onyx` + 仓库 README：UEFI 能进 dispatch 与菜单倒计时，但面板无菜单、复位回 Android；仅有 5 个通用组件；**重要板级发现**：stock `boot_a` 的 `text_offset=0`，写固件基址会使 ABL 计算 `jump=load+text_offset` 越界，导致 "Booting OKAY" 后不执行 | **借鉴板级事实**（`text_offset` 归零、Mu-Silicium `onyxPkg` 状态与时序测量法）；其 GPU/外设不可用 |
| `infinityEX-RSXQ/UniXNU-luming-f2-ci` | 同 SoC SM8735，小米 Civi 5 Pro，iPadOS 17 | 仅 `ArmDTPlatform/ArmCpu/SoftwareAES/LumingUfs/RamBlock/VerifiedRoot/XnuPrelink/DarwinBoot` | 仅作 SM8735 板级配置交叉对照 |
| `MEIZU-22-SM8735-Development/UniXNU-MEIZU-22` | 同 SoC SM8735 / **Adreno 825**，iOS 27.0.1 | `devices.toml` 标 `record_state = "invalid"`（`configuration: invalid status`）；无 GPU 组件 | 同 GPU 真值表（GMU/DT/固件路径）可作只读交叉核对，不作实现依据 |
| `Shad0w23333/Adreno830` + `UniXNU-Pagani_SM8750` | SM8750 / **Adreno 830（Gen8）**，iPadOS 17 | `docs/drivers/community-adreno830.md` 与 `Adreno830/docs/PROGRESS.md`：真机桌面 Metal 跑通、系统 App/Widget/控制中心渲染；走的是从 Adreno740 起步 + **参考 K90 annibale 的 Gen8 已验证序列**（SMMU SCTLR `0x27`/TCR `0x803519`/MAIR0 `0xf404ff44`、GMU 中断全屏蔽轮询、`AHB_FENCE_RANGE_0=0x80c808c0`、TCM 逐字回读、HFI 500 ms、首轮 4 档性能表），用户态当时为弃用 `AdrenoMetal`/Turnip；并用 ramoops 双区写日志 + 定时热复位实现免拍照快速回路 | **最有价值的 Gen8 工程参照**：借鉴其「逐段对照 annibale 真值 + 快速回路 + 180/180 寄存器主机比对」方法；具体 SMMU/GMU 常量必须先对 onyx A825 MMIO 实证，不可直接抄 |
| `UniXNU/UniXNU-sheng` + `UniXNU/NativeMetal` | SM8550 / **A740**，macOS 27.3 / iOS 27 | 主线真机 120 Hz 跑通（LLM-Docs `NATIVE_METAL_BRINGUP_REPORT_2026-11-30.md`、Minecraft R1–R12 报告） | **架构与工程门禁范本**：16K/4K 混合页表、schema 冻结、离线测试、120 Hz 三档验收；不搬 A740 PM4/寄存器 |
| `UniXNU/UniXNU-fuxi` / `nuwa` | SM8550 / A740，iOS 27 | `devices.toml` 有登记；`FuxiCamera`、`FuxiFtsTouch`、`QcomDsiDcsDisplay` 等衍生组件 | 外设分层与纯内核驱动架构可参考 |
| `zg7681/NativeAdreno-myron`（Adreno840 / SM8850，见 A830 PROGRESS） | Gen8 A840 | 社区经验：Turnip 整份进内核、用户 IB 前线程选 BOTH、A8XX 复位序言写两个 SRAM 初始化 | 仅作 A8XX 复位/提交序列的第三方交叉验证 |
| `iola1999/hackios-xnu-kernel` `k90-port`（K90 v0.3.9） | SM8750 / **Adreno 830（Gen8）**，iOS 26 | **本项目现存主线来源**；`bsd/dev/adreno8` + `AnnibaleGPU`，已在 onyx 上 `diag35` PASS | **继续作为内核 GPU 主线**，按 onyx 真值逐项校准 |
| `drm/msm` + Mesa 26.2.5 `a8xx_825` | Linux / Gen8 | NativeMetal XML 与本机 fork `pm4-a825_hw.h` 已交叉核对；`docs/analysis/2026-12-28-a8xx-descriptor-layout.md` 已按 Mesa 26.2.5 重排描述符 | **A825 寄存器/描述符真值权威来源** |

---

## 3. onyx 原厂固件与真机读出的确定性真值

所有条目均来自原厂 Android 只读采集或 XNU 上机 MMIO/日志回读，原始输出在 `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/`。

| 域 | 真值 | 来源 |
|---|---|---|
| 身份 / OS | `Redmi/onyx/onyx:17/CP2A.260605.016/OS4.0.4.0.XOLCNXM`；DT root `model = "Qualcomm Technologies, Inc. Onyx based on SM8735"`、`compatible = "qcom,tuna-mtp","qcom,tuna","qcom,tunap-mtp","qcom,tunap","qcom,mtp"`、`msm-id = <0x2a9 0x10000 0x28f 0x10000>`；目标 iPhone18,2 / iOS 26.6.2 `23G90` | `Turbo4Pro-CPU与DTB现场裁决报告.md`、`docs/contracts/numbers.toml` |
| CPU | 1× Cortex-X4（`MIDR 0xd82`，cpu7）+ 7× Cortex-A720（`0xd81`，cpu0–6）；EPSS 4 个 freq-domain `2+3+2+1`（cpu0–1 / 2–4 / 5–6 / 7），`qcom,cpufreq-epss` `0x17d91000..0x17d94000`；**K90 的 `ANNIBALE_DUAL_CLUSTER`（Aff2 分簇）与 SCMI/GEMNOC 常量不可用** | 同上；`docs/analysis/2026-12-28-k90-v039-codebase-review.md` §1.1 |
| GPU（A825） | `chip_id=0x44030000`；`VA_START/VA_SIZE`、`GMEM 0x260000 / base 0x04000000`、`UCHE_TRAP_BASE 0x1fffffffff000`、`HIGHEST_BANK_BIT=16`、`UBWC_MODE=5 / SWIZZLE=6 / MACROTILE=1` 由 XNU MMIO 上电读回并与 Android KGSL UAPI、Mesa `a8xx_825` 一致；内核页 16 KiB、SMMU/BO 4 KiB 粒度，`max_buffers=8192`、`buffer_slot_bytes=56` | `docs/progress/2026-12-28-diag18-gpu-stop-rootcause.md`、`nativemetal-825/cpp/pm4-a825/include/pm4_a825/pm4_a825_hw.h`、`docs/contracts/numbers.toml` |
| 显示 / 触摸 | 面板 1280×2772 @120 Hz，BGRX8888 `stride=5120`，扫描帧 `14,192,640 B`；背光 DT `bl-min=0x0f / bl-max=0x3fff / init=0x4cc`；触摸 Novatek NT38771（K90 为 Goodix） | `resource_contract.h`、补丁 `0026`、`docs/analysis/2026-12-28-k90-v039-codebase-review.md` |
| Wi-Fi / BT | **无 PCI 设备**；`wlan0` 挂 `platform/soc/17110040.qcom,wcn7750`，driver `icnss2` + `qca_cld3_wcn7750`（12,533,760 B，qcacld-3.0 私有栈）+ `cnss2`/CNSS QMI；固件在 `/vendor/firmware_mnt/image/wcn7750/`（21.7 MB）。BT UART 为 `898000.qcom,qup_uart` GPIO40–43，独立 `/vendor/bt_firmware` 有 `hmtbtfw20.tlv/.ver`（HAMILTON 2.0.1）+ `hmtnv20.bin`，与 `annibale_bt_hci.c` 命名模板同构 | `docs/analysis/2026-12-28-live-android-capture-truth.md` §1、`docs/progress/2026-12-28-b6-bt-firmware-correction.md` |
| 基带 | **无 `/sys/class/mhi`**；走 `4080000.remoteproc-mss` + `soc:modem0-qmi`/`modem2-qmi` + SMP2P/IPCC `0x406000` + GLink + IPA/rmnet；SMEM `0x81d00000` | `docs/analysis/2026-12-28-live-android-capture-truth.md` §4、补丁 `0033` |
| 指纹 | Goodix `gfonyx.{mdt,b00..b08}`（另有 `fpapp.*`）；`gfonyx.mdt` sha256 `5b1f5933219cdadf93bb3b3aec6db87ae9712048d306b926468ef2411992e2bf`；`gfonyx.b01` 明文含 `qsee_spi_*` / `qsee_tlmm_gpio_id_out` / `gf_sz_algo`；QTEE UID 122、`GF_CMD_AUTH`；AOI 标定中心 `(646.5,2513)` | 同上 §2、`docs/analysis/2026-12-28-b5-gf-template-binary-layout.md` |
| 传感器 | 五组 disabled SE 候选 SE1(4/5)、SE2(8/9)、SE9(179/180)、SE12(32/33)、SE13(20/21) 在 Android 均 `MUX/GPIO UNCLAIMED` 且 TLMM CFG=0；SE5(12/13) 为 AW8697 总线；驱动 `annibale_sensors_onyx.c` 覆盖 4 芯片 | 同上 §3、补丁 `0029` |
| 触感 | AW8697 在 `a94000.i2c` 地址 `0x5a`；Android `awinic_haptic 5-005a` 正常；iOS 侧仍 `addr_w 0xb4` NACK | `docs/progress/2026-12-29-b3-step-diagnosis-and-diag26-rerun.md`、`evidence/Turbo4Pro/live-20261229/b3-haptic/` |
| 分区 / 引导 | `darwin` 16 GiB（只读系统卷）、`darwin_var` 240 GiB、`darwin_nvram` 32 MiB；boot 镜像 `ANDROID!` + `XNUP` 六条目；loader `payload_text()` **要求 cmdline 条目内含 NUL**，否则报 "payload entry 'cmdline' has no end to its text" 且 0 字节；内核在首个 NUL 停止解析 | `docs/contracts/numbers.toml`、`tools/repack_boot.py` 最新未提交注释、`docs/external-api/2026-12-29-api-diag37-zero-bytes-confounding.md` |

---

## 4. 与当前进展的差距和真实卡点

| 卡点 | 已证实事实 | 未证实 / 禁止猜测 |
|---|---|---|
| GPU 致命链 | `reap()` 零地址解映射 → `bo_fail("unmap range")` 已修（`b2fd8d6`，补丁 `0036`）；`diag35`/`diag36g` PASS；`NO_RANGE why=conflict want=0x1bf9f0000`、`free=11877MB` 证伪碎片耗尽 | 偶发 SMMU `fsr=0x8`（`diag26` 单独复跑 PASS）未归因；不改 TLB 策略做猜测性修复 |
| 0 字节与合并臂 | `diag36`/36a–36e 0 字节；`diag36g` PASS 排除长度/打包；最新查明 loader 要求 cmdline 含 NUL，`repack_boot.py` 已改为单 NUL 输出，`diag37`–`diag42` 正在逐项验证（`diag42a` 使用 `sensors_onyx=1 sensors_onyx_probe_readonly=1`） | 0 字节本身不等于 panic 或 kernel hang；须结合 USBCDC 阶段 breadcrumb 与 ramoops/持久记录定位 |
| 传感器 early init | `diag37j` 日志止于 `sensors_onyx_init done`，缺 `battery_init enter` 与 `start enter`；外脑排序第一为 `annibale_sensors_init()` 同步尾段/`kernel_thread_start` 边界，其次 CDC 丢批 | **不得**直接断言 TLMM stride / eGPIO 位错误或写 PMIC；先加只读模式与成对 breadcrumb |
| B3 AW8697 | `addr_w addr=0x5a reg=00 byte=0xb4` NACK；已修开漏 IO bit、GPIO38 极性、5 µs 延时；Android 侧芯片正常 | 供电轨 VDD/波形为最强未证实假设，需实测，不做猜测性 PMIC 写入 |
| B2 背光 | 量程真值已入补丁；`dcs:` 0 条 | 无法仅凭计数归因于硬件或采集窗口，须核对打印条件 |
| 外设适配 | B4/B5/B6/B7/B8 离线落地与取证完成（补丁 `0026`–`0035`） | 均无有效运行态验收；B6 Wi-Fi 为结构性不可移植 |

---

## 5. 分阶段移植适配路线（P0–P4）

### P0 — 恢复可观测与 cmdline 基线（当前，1–2 轮）

- **动作**：将 `tools/repack_boot.py` 单 NUL 修复落盘并提交；以 `diag42a`（`sensors_onyx=1 sensors_onyx_probe_readonly=1`）为起点，严格记录完整 cmdline 原始字节、host USB 枚举时间、首字节时间与捕获字节数。
- **判据**：`check_capture.py` PASS、USBCDC 非零字节、无 `payload entry 'cmdline' has no end to its text`。
- **回退**：`diag35` 原 cmdline + 原 `repack_boot.py` 行为。
- **依据**：`tools/repack_boot.py` diff、`docs/external-api/2026-12-29-api-diag37-zero-bytes-confounding.md`。

### P1 — 早期 init 解耦与单变量逐开关验收（2–4 轮）

- **动作**（按外脑 `diag38` 与 `api-sensors-onyx-reset-and-modem-gate.md`）：
  1. 在 `annibale_sensors_init()` 的 `cdevsw_add` / `devfs_make_node` / `kernel_thread_start` 前后加**成对**阶段 breadcrumb，并引入 `sensors_onyx_probe_readonly=1`（只记录候选 pin func，跳过所有改 pin 与发波形的 ACK probe）；
  2. 对 `sensors_onyx=1` → `mesa_onyx=1 fp_onyx_log=1` → `modem=1` 按单变量顺序上机，每次仅新增一个开关；
  3. 如 CDC 丢批持续，按 `Shad0w23333/Adreno830` 的 ramoops 双区（行号 + CRC32）写日志思路加持久兜底；XNU 内存图须把该区域设为保留，写前只在 Android 只读核对 `console-ramoops-0` 地址与保留性。
- **判据**：每个开关单独 PASS 且 `battery_init enter` 等相邻 breadcrumb 完整；无静默复位。
- **禁止**：每条 `printf` 后加 delay、提前改 TLMM stride/eGPIO 位、在 early boot 手搓 DWC3 寄存器。

### P2 — B2/B3 真机验收与合并臂（2–4 轮）

- **动作**：
  - B3：在 Android 与 iOS 两侧实测 AW8697 VDD/供电轨、I²C SCL/SDA 波形（对比 `addr_w 0xb4` NACK 与 `5-005a` ACK 的电气差异），再决定是否调 PMIC/时序；只借鉴 `UniXNU/QcomPmicHaptics` 的供电/时钟/复位**分层方法**，不套 PM8550B/HAP525_HV 寄存器。
  - B2：核对 `dcs:` 打印条件与采集窗口，再判断背光量程补丁是否生效。
  - 合并臂：P1 全部单变量 PASS 后，一次性打开 `sensors_onyx=1 mesa_onyx=1 modem=1`，以 `diag35` 零容忍 GPU 判据 + 各外设 breadcrumb 共同验收。
- **判据**：`BO_FAIL=0`、`wrc=0`、`didFinishFirstBoot=1` 不回退；B2 `dcs:` 与 B3 `aw_read_reg` 成功读回。

### P3 — 显示/Metal 性能与第三方 App（持续）

- **动作**：引入 `UniXNU` 帧诊断方法（借鉴 `log=1 gpu-trace=1 gpu-perf=1 diag-export=240` 与 `decode-gpu-trace.py` 的统一时间线思想，落到 onyx 现有 USBCDC/SXNU1 通道）；建立 onyx 1280×2772@120 Hz 自身的基线后再谈 A/B/C 三档门槛（**不照搬 `sheng` 3048×2032 的 FPS 数字**）。
- **判据**：第三方 App 实开与稳定性、120 Hz flip/触摸延迟分布、无 SMMU fault、无 `BO_ALLOC not-ready`。

### P4 — A825 原生化与持久化（并行低风险，不阻塞 P0–P3）

| 子项 | 动作 | 门禁 |
|---|---|---|
| **gen8 IR3 编译链** | 在 `nativemetal-825` 上把 `cpp/air-to-nir/src/ir3_pipeline.cpp` 的 `0x43050a01` 参数化到 `NM_A825_CHIP_ID 0x44030000`；以 Mesa 26.2.5 `src/freedreno/ir3` gen8 后端替代钉住的 `85fda3b3`；保留 `HAVE_FUNC_ATTRIBUTE_PACKED=1` ABI 断言与 Format-v3 缓存 | 先在 Linux `backend-linux-msm` + `cpp/air-to-nir/tools/run_air_tests.py` 全通，再单变量切 XNU |
| **A825 PM4 / GMEM / UBWC 5** | 以 `cpp/pm4-a825` 真值层逐步替换 `pm4-a740` 发射路径；对照 `a8xx_descriptors.xml` 与 `docs/analysis/2026-12-28-a8xx-descriptor-layout.md`；GMEM `0x260000` / usable `0x23B000` 预算经 `nm_pm4_a825_gmem_block_budget` 校验 | 主机 `run_cpp_tests.py`（含 `pm4_a825_test`）+ `cargo test --workspace` + `verify_rust_cpp_e2e.py` 全 PASS |
| **页表与 SMMU** | 保持 16 KiB CPU + 4 KiB GPU 混合；按 `docs/porting/page-tables.md` 四条规则清除硬编码页长；借鉴 `ArmSmmu4K` 的「≤512 页 TLBIVAL / 大范围 ASID」与「无无条件 TLB invalidate」，但 **必须先证实 `adreno8_tlbiva` 与偶发 `fsr=0x8` 的关系** | 每次只改一项，GPU 零容忍判据不回退 |
| **内核 ABI 等价替换** | 仅当 `Adreno825` 内核后端在寄存器/GMU/HFI/SMMU 全部真机对齐后，才评估以 `NativeAdrenoABI v2` 替换 `AnnibaleGPU` user client | 双栈可回退；`diag35` 判据作为不可回退底线 |
| **持久启动** | 参照 `Firef1yfly/UniXNU-onyx` 的 `text_offset=0` 板级事实，在差分构建与 RAM-only 回归后才写 `darwin*` 分区 | A 槽 Android 绝对不动 |

---

## 6. 子系统适配决策矩阵

| 子系统 | 决策 | 依据 |
|---|---|---|
| 引导 / UEFI | **保现有 K90 链路 + 借鉴板级事实** | 当前已稳定进入 XNU；`Firef1yfly` 的 `text_offset` 与时序测量法仅作对照 |
| GPU 内核态 | **沿用 `adreno8` + `AnnibaleGPU`，单变量吸收 Gen8 真值** | `diag35` PASS；`Shad0w23333/Adreno830` 证实 Gen8 可借 annibale 序列但须逐项实证 |
| GPU 用户态 | **沿用 `nativemetal-825` fork，补 gen8 IR3** | 已有 A825 真值层；上游主线仅 A740 |
| 显示 / 背光 | **沿用 onyx 量程 + 借鉴 `QcomDsiDcsDisplay` 结构** | `dcs:` 0 条未归因，先观测 |
| 触摸 | **沿用 NT38771** | 与 K90 Goodix 不同，不搬代码 |
| B3 触感 | **AW8697 实测供电/波形后再动** | Android `5-005a` 正常，iOS `0xb4` NACK |
| B4 传感器 | **只读模式 + 成对 breadcrumb + deferred start 诊断** | 外脑 diag38 排序第一为 init/线程边界 |
| B5 指纹 | **仅借鉴 `NativeTouchID` 的 QTEE/ShmBridge 架构** | onyx 是 Goodix `gfonyx` + QSEE SPI/TLMM，与 FPC1020 不同 |
| B6 Wi-Fi | **结构性止损（不移植）** | `icnss2` + 12.5 MB `qca_cld3_wcn7750` 私有栈，无 PCI；与 `Ath12kWifi`（WCN7850 PCIe）路线不同 |
| B6 BT | **继续移植** | GPIO40–43 + `hmtbtfw20.tlv`/`hmtnv20.bin` 同构 |
| B7 基带 | **QMI/IPA/SMP2P 路线，不套 MHI** | 无 `/sys/class/mhi`；仅借鉴 `QcomBaseband` 分层 |
| B8 相机 | **只做架构参考** | `FuxiCamera`/`QcomCamera` 面向 SM8550 Titan 780 |

---

## 7. 工程门禁（写进协作契约）

1. **单变量**：一轮只改一个可归因因素；完整记录 cmdline 原始字节、镜像 sha256、USB 枚举时间线。
2. **三遍验收**：离线静态/主机测试 → 构建与产物校验 → RAM-only `fastboot boot` + `check_capture.py` PASS/FAIL；未上机一律标 **未验证**。
3. **证据分级**：原厂固件/DTB/sysfs/MMIO 读回 > 真机 USBCDC 日志 > 反汇编/官方源码 > 社区经验 > 推测；推测不得直接落代码。
4. **禁止整文件覆盖**：含 `platform_is_onyx` / onyx 私有改动的文件不可 `git checkout v0.3.9 -- <file>`。
5. **不分发受版权保护二进制**：Apple IPSW、厂商固件、预编译镜像不入库；只放脚本、补丁、结论与 sha256。
6. **PR/提交门禁**：GPU/显示改动未真机自测通过前标 Draft（借鉴 `UniXNU/LLM-Docs` `CONTRIBUTING.md`），并同步本仓库进度文档。

---

## 8. 主要引用

- `https://github.com/UniXNU/NativeMetal`（`19d7e70`）：`README.md`、`cpp/air-to-nir/README.md`、`cpp/air-to-nir/include/air_to_nir/air_to_nir_cabi.h`、`manifests/mesa_pin.json`
- `https://github.com/UniXNU/UniXNU`（`71222d6`）：`components.toml`、`devices.toml`、`docs/porting/{gpu,gpu-diagnostics,page-tables,display,audio}.md`、`docs/drivers/{native-metal,adreno740,community-adreno830}.md`
- `https://github.com/UniXNU/LLM-Docs`：`native-metal/README.md`、`NATIVE_METAL_BRINGUP_REPORT_2026-11-30.md`
- `https://github.com/Firef1yfly/UniXNU-onyx`（`e7962aa`）：`README.md`（`text_offset` 板级事实、UEFI 状态）
- `https://github.com/Shad0w23333/Adreno830`：`docs/PROGRESS.md`；`https://github.com/Shad0w23333/UniXNU-Pagani_SM8750`：`README.md`
- 本地：`/Users/ht/WorkBuddy/onyx-ios26/docs/{analysis,progress,external-api,contracts}/`、`/Users/ht/WorkBuddy/nativemetal-825`（`85667e3`）、`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/`

> 配套可直接执行的 AI 协作提示词见 [`2026-12-29-unixnu-adaptation-ai-prompts.md`](2026-12-29-unixnu-adaptation-ai-prompts.md)。
