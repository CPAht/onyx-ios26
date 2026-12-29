# 2026-12-29：外部 API + GitHub 交叉分析后的 CP GPU 修复与合并驱动测试

## 1. 结论摘要

- **CP/GP GPU 致命链已切断**：`AnnibaleGPUMemory.inc` 的 `reap()` 对 `address=0` 未映射 buffer 调用 `gpuReleaseMapping(0, size)`，经 `adreno8_bo_unmap()` 升级为 `bo_fail("unmap range")`，永久关闭 BO 准入。修复为两处零地址守卫 + `NO_RANGE` 细因可见化；未改分配策略、未改 TLB 策略、未做猜测性硬件写。
- **diag35 单变量上机 PASS**：全部 GPU 零容忍项归零，`wrc=0` 83 次，`diag18 A825 TRUTH` 3 次，BootUI `Overlay didFinishFirstBoot=1`，`TouchEvents=139`、`tl: split=308`。
- **`NO_RANGE` 细因首次可见且证伪「碎片耗尽」**：唯一次 `refused (2)` 为 `reserve-at NO_RANGE why=conflict want=0x1bf9f0000 size=262144 va=0x1bf9f0000 pte=0x80000ad057cf47`，同时 `hold=411MB free=11877MB runs=88 longest=7340028KB`，即 PTE 冲突而非 IOVA 空间耗尽。
- **合并驱动臂已定位到开关本身**：diag36（四项全开）与 diag36a/36b/36c/36d/36e 单变量均捕获 0 字节、USB 无设备；diag36g 保留 diag35 原 cmdline 与中间 NUL、仅在 NUL 之后追加不可见的 ` probe=0`（条目 666→674 B）则 **PASS**（`wrc=0` 77、BootUI 首启完成）。因此排除了 cmdline 长度、repack 流程与 GPU 修复回退，0 字节由 `sensors_onyx=1` / `mesa_onyx=1` / `modem=1` 各自生效后引起；其中 `sensors_onyx` 与 `mesa_onyx` 的 init 均在 `annibale_usb_debug_init()` 之前，若挂死则 USBCDC 永不枚举。

## 2. 外部 API 接入与外脑结论

按用户提供的配置接入 `https://api.hzapi.vip/v1`（`wire_api=responses`，模型 `gpt-6.1-sol`，`store=false`，`disable_response_storage=true`）：

- 配置落盘 `~/.codex/config.toml`（权限 600），令牌存 `~/.workbuddy/onyx-api-token`（权限 600，不入仓库）。
- 只读分析工具 `tools/external_api_analyze.py`（`--prompt/--material/--out/--reasoning-effort`），不修改内核或项目源码。
- 首次请求 137,808 字符 + 默认高推理触发 HTTP 524 网关超时；改为打包 34,739 字符核心证据并设 `reasoning.effort=low` 后正常返回。另一次 `max_output_tokens=5000` 时推理耗尽预算导致正文仅 9 字符，调整至 9000 后稳定。

外脑输出（只读分析，具体修改由助手完成）：

1. `docs/external-api/2026-12-29-api-gpu-rootcause-plan.md`（GPU 根因与分级补丁）：
   - 第 1 优先：`reap()` 加 `left->address != 0` 守卫，与 `freeBuffer():119` 一致；这是已确认链路。
   - 第 2 优先：在 `adreno8_bo_unmap()` 前拦零地址；外脑建议返回 `false`，本项目采纳 `return true` 的 no-op 语义（避免调用方误判释放失败而保留资源），并加限流 `AnnibaleGPU[diag21]` 日志。
   - 第 3 优先：先诊断 `NO_RANGE` 细因，不先改分配策略；明确指出 `annibale_gpu_dispatch.c:118-124` 统计被置零。
   - 第 4 优先：现有证据不足以支持「写权限竞态」归因；diag26 是 `fault_bits=0x2, fsr=0x8`，与 `unmap range`（`fault_bits=0`）是两条不同故障，不应猜测性改 TLB 策略。
2. `docs/external-api/2026-12-29-api-b3-b2-analysis.md`（B3 AW8697 / B2 `dcs:`）：
   - AW8697 仍 `addr_w 0xb4` NACK：供电轨差异为最强未证实假设，波形/电气特性次之；拒绝猜测性 PMIC 写入，建议实测 VDD 与逻辑分析仪波形。
   - `dcs:` 13 → 0 条无法仅凭计数归因于量程补丁或硬件，需核对打印条件与采集窗口。

## 3. GitHub 同思路调研

完整清单与引用见 `docs/external-api/2026-12-29-github-gpu-research.md`。与本机最直接相关的三条：

| 项目 | 实证要点 | 对本机的意义 |
|---|---|---|
| `iola1999/hackios-redmi-k90-annibale` G33 RCA（同源 K90 代码） | `adreno8_bo.c:124` `BO_WINDOW 512 MiB` 游标回卷 + 单段连续 IOVA + 4 KiB 防护页；宿主复现隔段释放后 32 MiB 最长段拒绝 40 MiB 申请；`gpu_keep=0` 使 free runs 530→347 | 提供 `NO_RANGE` 的候选机制，但本轮 diag35 实测是 PTE 冲突而非耗尽，暂不采纳分配器改动 |
| `Shad0w23333/Adreno830`（Gen8 XNU，真机 Metal 跑通） | `sync_after_map` 每次 VM map 后一次 `TLBIASID + TLBSYNC=1`；annibale profile 采用 K90 序列 | 对应本机 `adreno8_space_sync()`（`adreno8_tlb_by_address=0`）；diag27 A/B 已验其可消除 SMMU 故障但当时仍被 unmap range 击穿，后续可单独 A/B |
| `YorkOrz/hakios-xnu-kernel` `gpu-display.md` + drm/msm `8c7bfd826231` | G13：free list 无 double-free 检查、TLB sync 结果忽略；drm/msm `Wire up tlb ops` 与 qcom `TLBIASID` 优化 | 本机 `adreno8_space_publish_range()` 已检查同步结果，非该缺陷；可观测性补丁补齐了 `NO_RANGE` 细因 |

## 4. 代码改动（内核提交 `b2fd8d6`）

仅改两文件、26 行新增 / 1 行删除，未动 GPU 架构、分配器或 TLB 策略：

1. `xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc:161`：
   ```c
   } else if (left->address != 0 && !gpuReleaseMapping(left->address, left->size)) {
   ```
2. `xnu/files/bsd/dev/adreno8/adreno8_bo.c`：
   - `adreno8_bo_unmap()`（约 `:568`）：`address == 0` 时限流输出 `AnnibaleGPU[diag21]: unmap skipped addr=0 size=...` 并 `return true`（no-op，不进入 `bo_range()`/`bo_fail()`）。
   - `bo_say_no_range()`（`:195`）：把原有的 `printf` 统计同步到 `annibale_gpu_diag21`，使 USBCDC 可见 `NO_RANGE ... hold/free/runs/longest/span`。
   - `adreno8_bo_reserve_at()`（`:409`、`:453`）：限流输出 `why=range` 或 `why=conflict`（含 `want/size/va/pte`）。

构建：`NO_WIFI=1 MAKE=/usr/bin/make ./xnu26/build-macos.sh`，`rc=0`。

## 5. 镜像与单变量上机（diag35）

- `mach.development.onyx-diag35` sha256 `fcc255017da0f324d86d0310d8987332ceff25774078de3f4968866fcb3b6844`
- `boot-ios26-onyx-diag35.r54.img` sha256 `5e71f7c6cf58aff552f2d311ba79bd21109bb06e0b16f0dad9277943e3375bab`
- 相对 diag34 **只替换 `kernel` 条目**，其余 loader/ramdisk/resident/bootlogo/cmdline 逐字节一致；`fastboot boot` RAM-only，150 s 抓 USBCDC。

`check_capture.py`：**PASS**。关键行计数：`IoKitError=0`、`Failed to allocate (total)=0`、`Failed to allocate MTLTexture=0`、`BO_ALLOC not-ready=0`、`diag19/21 BO_FAIL=0`、`diag21 release-mapping fail=0`、`diag21 SMMU snapshot=0`、`diag21 hfi_failed=0`、`SMMU fault=0`、`wrc=0` 83、`diag18 A825 TRUTH=3`、`Overlay didFinishFirstBoot=1`。

`NO_RANGE` 细因（diag35 第 7700–7703 行）：
```
AnnibaleGPU[diag21]: reserve-at NO_RANGE why=conflict want=0x1bf9f0000 size=262144 va=0x1bf9f0000 pte=0x80000ad057cf47
AnnibaleGPU[diag21]: NO_RANGE reserve size=256KB hold=411MB free=11877MB runs=88 longest=7340028KB span=260KB fence=0 more=0
AnnibaleGPU[native]: bo map handle 187 iova 0x1bf9f0000 refused (2)
[NAP-FREE] handle=187 iova=0 bytes=262144 action=release-unmapped
```
另有 2 次 `NAP-FREE iova=0`（handle 137/138，各 12,763,136 B），均被新守卫安全回收，`BO_FAIL=0`。`unmap skipped` 计数为 0（守卫在 `reap()` 层已生效，未再调用 `adreno8_bo_unmap(0)`）。

## 6. 合并驱动测试臂（已定位，未通过）

目标：在 diag35 修复内核上把 B4/B5/B7 的 boot-arg 开关一起打开验证；对应开关为 `sensors_onyx=1`（`annibale_sensors_onyx.c:817`）、`mesa_onyx=1 fp_onyx_log=1`（`annibale_fp_onyx.c:568`）、`modem=1`（`annibale_modem.c:1216`，只读调查模式，`>=3` 才 PAS 认证）。B1/B2/B3/B6 已在 diag35 cmdline 中生效开关（`bl_force_on=1`、`aw_haptic=1`、`bt_probe=1` 等）。

| 镜像 | cmdline 变化 | 结果 |
|---|---|---|
| `diag35` | 原 666 B（NUL 在 638 B 处，`wifi_mac` 在 NUL 后） | **PASS**（GPU 修复单变量） |
| `diag36` | 归一化单 NUL + 四项全开（714 B） | 0 字节，USB 无设备 |
| `diag36a` | 归一化 + `sensors_onyx=1`（680 B） | 0 字节 |
| `diag36b` | 归一化 + `mesa_onyx=1 fp_onyx_log=1`（691 B） | 0 字节 |
| `diag36c` | 归一化 + `modem=1`（673 B） | 0 字节 |
| `diag36d` | **保留 diag35 原 NUL 布局**，仅在 NUL 前加 `sensors_onyx=1`（681 B） | 0 字节 |
| `diag36e` | 精简 4 项诊断参数至 594 B + 四项全开（去掉尾部 NUL/`wifi_mac`） | 0 字节（同时改了参数集，不用于单独归因） |
| `diag36g` | **diag35 原 cmdline 字节完全不变**，仅在 NUL 后追加不可见 ` probe=0`（674 B） | **PASS**（`wrc=0` 77、BootUI 首启完成；`probe=0` 未出现在 boot-args） |

**归因结论**：`diag36g` 排除了 cmdline 长度（666→674 B）与打包流程因素，也证明 NUL 之后的 token 对内核不可见（这正是旧 cmdline 中 `wifi_mac=20:99:52:2f:ed:f3` 从未生效的原因）。`diag36d` 在保留原布局下只增加 `sensors_onyx=1` 即 0 字节；`diag36b`（`mesa_onyx=1`）与 `diag36c`（`modem=1`）在排除长度因素后同样各自导致 0 字节。代码位置佐证：`annibale_sensors_onyx_init()`（`annibale_audio.c:537`）与 `annibale_fp_onyx_init()`（`annibale_input.c:491`）均早于 `:541` 的 `annibale_usb_debug_init()`，任一早期挂死都会让 USBCDC 永不枚举；`modem=1` 走 `annibale_battery.c:1235 → annibale_modem_init()`，在 USBCDC 之后，其 0 字节原因尚需单独取证（不猜测早期 PAS 影响）。

因此「所有驱动一起打开」的合并臂**实测不可用**，不能声称合并验收通过；后续应逐开关单变量补采失败现场（例如把 sensors/fp 的 init 日志移到 USBCDC 之后，或缩短 `annibale_auto_reboot` 以便回收），再重新合并。

## 7. 边界

- diag35 / diag36g 两轮 PASS 只证明 GPU/Metal/BootUI 判据通过；B2 背光、B3 震动仍未取得有效运行态验收（B3 `addr_w 0xb4` NACK；B2 `dcs:` 0 条）；B4/B5/B7 合并臂 0 字节，均未验收通过。
- 偶发 SMMU `fsr=0x8` 故障未归因，本轮不改 TLB 策略；如需验证 `adreno8_tlbiva=0`（等价 `adreno8_space_sync`），应在 diag35 基础上仅改 boot-arg 做 A/B。
- 全部上机为 RAM-only `fastboot boot`，未刷写分区，未解锁 GPU 冻结决策中的架构改动边界。
