# GitHub 同类项目 GPU 修法调研（2026-12-29，只读）

目标：为 onyx / SM8735 / Adreno 825 的 K90 gen8/GP 路线（`bsd/dev/adreno8` + `AnnibaleGPU`）寻找可借鉴的 SMMU / IOVA / BO 生命周期修复思路。所有条目均为公开仓库/文档只读检索结果，未照搬代码，硬件效果均以本机实测为准。

## 1. 与本项目同源的 K90 项目（最高相关）

**`iola1999/hackios-redmi-k90-annibale/docs/analysis/2026-12-01-rca-g33-gpu-address-space.md`**（分支 `k90-port`，与本项目同源 adreno8 代码）：

- `adreno8_bo.c:124` `BO_WINDOW (512u << 20)`；323 行 `bo_free_from` 游标越过 `IOVA_START + 512 MB` 即回卷，分配密集聚集低 512 MiB 窗口。
- `adreno8_bo_reserve` 要求**单段连续 IOVA**，长度为 `size + 4 KiB` 尾部防护页；first-fit 搜索无大尺寸对齐压缩、无跨段拼接、无搬迁压缩（用户态缓存 IOVA）。
- 宿主回归（内核 `247f0d9b`）：用实际 BO 分配器越过低 512 MiB 游标窗，隔段释放后总空闲仍足够、最长连续段 32 MiB，`40 MiB + 4 KiB` 申请返回 `NO_RANGE`；手动释放隔段后同尺寸申请成功。
- `gpu_keep=0` 单变量对照：free runs 峰值 530 → 347（降 35%），低窗 free 不足 1 MiB 的记录 6/45 → 0/52；低窗撕碎缓解但未消除。
- `annibale_gpu_dispatch.c:33` 把 `gpu_va` 硬置 0，导致 `AnnibaleGPUSubmit.inc:405-420` 地址空间统计不输出。
- 修复方向排序：`gpu_keep=0` 对照 → 大 BO 高位隔离分配探针 → 按进程分页表（SMMU context 4/5 "implemented but unused by HLOS"）→ 评估 `0xe0000000..0xeffff000` 256 MiB 未用段（TZ/HYP 保留未核实）。
- 回收漏重试（第 11 节）：所选 fence 等待失败后直接返回空间不足，未检查等待期间其他已完成的 fence；修复为等待失败后再检查各客户端并重试分配。宿主夹具 `tools/tests/test-annibale-gpu-lifetime.py` 与 `test-adreno8-bo.py`。

**启示**：本机 diag27/28/34 的 `bo map handle ... refused (2)`（`NO_RANGE`）并非孤例，而是同源 K90 代码已知的 IOVA 碎片/窗口回卷机制；`reap()` 对 `address==0` 解映射是紧随其后的二级故障放大器。

## 2. UniXNU 系列（XNU 上真实跑通 Metal 的 Adreno 8 代）

- **`Shad0w23333/Adreno830`**（A830 Gen8 `0x44050001`，SM8750，一加 13T，iPadOS 17.7.11 真机 Metal 跑通桌面）：
  - Bring-up profile `annibale` 明确采用 REDMI K90 端口经实机验证的序列；
  - SMMU 模块的关键差异：「**one `TLBIASID` + `TLBSYNC = 1` after every VM map through the programmer's `sync_after_map`**」；
  - 诊断：`pagani-gpu-status=2|3` + ramoops `BootProgress` 记录每次寄存器访问与 SMC（`g<S>.<step> <block> w|r <phys>`），挂死时最后一行即定位总线挂起寄存器。
- **`UniXNU/Adreno740`**（SM8550）+ **`UniXNU/ArmSmmu4K`**（XNU 上 4 KiB GPU SMMU 页表，被 Adreno740/UFS/display/PCIe 共用）：
  - 映射/解映射在一个事务中完成：一次页表发布、一次 TLB 同步、一次范围复核；
  - 对齐连续范围提升为 2 MiB block / 64 KiB contiguous，降低大缓冲 SMMU TLB 压力；
  - `unmap ≤512 页`逐页 `TLBIVAL`；`>512 页`改用 ASID 失效；
  - `Submission No unconditional TLB invalidation; stalled fences invalidate during recovery`；
  - 每个 client 独立 address space / queue range，mapping handle 索引化，unmap 时失效受影响 translation。
- **`UniXNU-fairlady`（`Osilvfe/UniXNU-fairlady` run176，SM8850 Adreno 840v2）**：
  - 同一 IOVA 换物理 BO、双 context 同步、short TBU halt 覆盖更新窗口；直接更新真实 L3 页，`DC CVAC + DSB` 发布，再分别对两个 context `TLBIALL/TLBSYNC`；任一 halt/sync 不确定就 poison VM，不释放可能仍被 DMA 引用的内存。
- **`yzddmr6/onepluspad-2pro-macos`**（SM8750 Adreno 830，macOS）：`drivers/soc/gpu/Sm8750Gpu/adreno830/` 负责上电、固件、调频、SMMU、命令环，含 hang recovery、fault attribution、reset、replay、client VM teardown。
- **`Snapintosh/Snapintosh` + `Snapintosh/SnapAdreno`**（Adreno X2-90）：EL2 监控器协调 GPU ring 与 SMMU mediation，建模 Apple DART。

## 3. HakiOS 代码审查（直接对应 IOVA/BO 竞态）

**`YorkOrz/hakios-xnu-kernel/docs/driver-review/gpu-display.md`**（同系 `hakios.adreno.c` / `hakios.gpu.cpp`，3843 + 1192 行）：
- G13：`adreno.c:3314-3336` GPU address free list 无 double-free 检查；`adreno.c:3362` `hakios_gpu_unmap()` 轮询 `TLBSTATUS` 最多 1000 次但**忽略结果**，随后调用方立即释放内存 → 失效未完成时 TLB 可指向已释放内存。
- G17：`gpu.cpp:538-575` 请求与 `clientClose()` 竞争，cleanup 循环之后仍可创建 buffer，`free()` 不会释放它。
- G12：GMU firmware 32-bit 地址+大小可在范围检查中回绕。
- G1：用户 command buffer 未校验进入 GPU，与内核 ring/fence page 同 SMMU 上下文且可写；建议 ring/scratch/microcode 用 privileged 属性 + CP_PROTECT 表 + 每 client 独立 IOVA 范围 + hang 超时复位。

## 4. Linux drm/msm & iommu/arm-smmu 上游修法

- `drm/msm: Wire up tlb ops`（`8c7bfd826231`，Fixes `b145c6e65eb0`）：仅用 `iommu_flush_iotlb_all()` 不足；map 时 table PTE 换 block entry 也必须 TLB invalidation，否则出现「看似合法」的 IOVA fault。
- 2022-08 Rob Clark tlbinv 5-patch 系列：每 pgtables 独立 ASID；unmap 非当前 pgtables 时跳过 tlbinv，依赖 `CP_SMMU_TABLE_UPDATE` 失效；设备未上电时跳过 tlbinv。
- `iommu/arm-smmu: Optimize ->tlb_flush_walk() for qcom implementation`（`ef75702d6d65`）：大 scatter-gather unmap 用 ASID 级 `TLBIASID`（Qualcomm SMMU 有 wait-for-safe 优化），代价是 over-invalidation。
- `iommu/arm-smmu-qcom: Work around SDM845 Adreno SMMU w/ 16K pages`（`2d42d3b`）：隐藏硬件虚报的 16K/32M 页支持。
- `iommu/arm-smmu: fix out of bound iova fault handling`：S1 fault handling 中未 resume stalled CB 导致 TLB sync timeout。
- `drm/msm/gem: defer shared GPU VM teardown until last VMA user`（Vladimir Bely）：`vma_ref` 归零再 teardown，锁内二次检查防止 concurrent `msm_gem_vma_get()` 与 teardown race。
- `drm/msm: Fix missing VM_BIND offset/range validation`、`drm/msm/gem: Fix VM_BIND range check`（`size_add()` 防溢出）、`drm/msm: fix cmdstream size check`（`198725337ef1`）：BO range 校验范式。
- `drm/msm: Support IO_PGTABLE_QUIRK_NO_WARN_ON`：unmap 路径不因错误提前退出，避免留下 dangling pages。

## 5. Adreno 825 用户态（旁证，非 XNU 内核）

- Mesa/Turnip `tu_gen8.patch` 注册 `FD825`（chip_id `0x44030000`，4 CCU/2 slice）；`The412Banner/Banners-Turnip` 与 `lfdevs/mesa-for-android-container` 收录 A8xx 825 实验支持。属于用户态 KGSL 路径，不直接解决 XNU SMMU 问题。

## 6. 可借鉴思路小结（待与本机实证交叉验证）

1. **每次 VM map 后明确做一次 ASID 级失效 + TLBSYNC**（Adreno830 `sync_after_map` / qcom `TLBIASID`），替代或补充当前 `adreno8_tlbiva` 开关；同时检查 unmap 时 TLBSYNC 返回值是否被忽略（HakiOS G13）。
2. **映射/解映射事务化**：页表发布 → TLB 同步 → 范围复核；失败时 poison/不释放仍可能被 DMA 引用的内存。
3. **上层消除 `address=0` 解映射**：`reap()` 加 `address != 0` 守卫，`adreno8_bo_unmap()` 对零地址不升级为 `bo_fail()`；这是本机 diag27/28/34 已复现的直接链路。
4. **上游 `NO_RANGE` 分流**：低 512 MiB 窗口回卷/碎片时，大 BO 走高位隔离分配或在等待失败后重扫已完成 fence 再重试（K90 RCA 第 6、11 节）；`gpu_keep=0` 可作单变量对照。
5. **诊断可观测性**：补全 `adreno8_bo.c` 在 USBCDC 之后可见的日志、恢复 `AnnibaleGPUSubmit.inc` 的地址空间统计，避免把 `NO_RANGE` 细因隐藏在 early printf 中。
