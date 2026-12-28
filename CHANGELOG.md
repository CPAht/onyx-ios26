# 更新日志

## 1. 版本策略

- 当前处于 bring-up 阶段，每次真机轮次一个版本，版本号与镜像名里的 `diagN` 对应；
- 版本号只反映「这一轮改了什么」，不代表可用性；
- 每个版本记录：改动、产物 sha256、真机判据结论、已知问题；
- 已上机与未上机必须分开写，未上机的版本标 **未验证**。

## 2. 版本

### v0.3.0-diag17（2026-12-28，**未验证**）

**改动**

- `backend-xnu-adreno` 全路径改用运行时内核页（onyx 16 KB）：IOVA 分配器、owned/host import、PM4 ring、IB1/IB2 上传、`align_log2`；
- 删除 `NativeAdrenoMetalV2.mm` 的 `DRAW-SKIP` / `DRAW-SKIP-IDX` 调试门；
- 新增 `tools/apfs_inject.py`，把 dylib 原位注入 APFS 系统卷。

**产物**

| 产物 | sha256 |
|---|---|
| `NativeAdrenoMetalV2.diag17.dylib`（16,402,832 B） | `ffb922d337981092d1cf3891fb8f00ae6c991b29455528b2c8d30c67135c4572` |
| `root26-helper-onyx-fw-diag17.apfs` | 读回校验与 dylib 一致 |
| `boot-ios26-onyx-diag17.r54.img`（100,663,296 B） | `d7f2318a7a0cdec7431d5c5b5e4aa2ffb728c16cb77ee33e6f5b6e8ec4dddcf7` |

**判据（待上机）**：`-> nil` = 0、`method: 3` 错误消失、`DRAW-SKIP` = 0、fence 全 `wrc=0`、无 SMMU fault、BootUI 是否退出。

### v0.2.2-diag16（2026-12-28，已验证）

- A8XX 纹理/采样描述符全量重排（对照 Mesa 26.2.5），`chip_id = 0x44030000` 传入 air 编译；
- 结果：无 SMMU fault、无 `wait_timeout`，pid 35/27/228 全部 fence `wrc=0`；
- 遗留：200 条纹理 `-> nil`、137 次 `DRAW-SKIP`。

### v0.2.1-diag15（2026-12-28，已验证）

- 修正 LRZ base 寄存器写入；SMMU fault 从固定 `FAR` 变为消失。

### v0.2.0-diag14（2026-12-28，已验证）

- per-client GPU IOVA slot 表（`diag14` 内核）；
- BootUI / 触控 / Metal bundle 接线；
- 结果：SpringBoard 起来、桌面图标可见；首个真实 draw fence=10 hang + SMMU fault（转 diag15/16）。

### v0.1.1-diag13（2026-12-28，已验证）

- APFS synthetic 目录恢复「已存在即接受」语义（内核 `825ba15`）；
- 移植 K90 v0.3.9 APFS 整模块、EL0 `CNTVCT` 策略。

### v0.1.0-diag12pad（2026-12-28，已验证）

- 第一个能稳定进桌面的基线：软合成出图、SpringBoard 持续运行；
- 作为所有后续轮次的回退镜像。

### v0.0.x-run88～run93（2026-12-21，已验证）

- RAM-only 从 Android fastboot 引导 iOS 26：UFS/APFS、pthread/workqueue、签名绕过、GPU step1–14；
- 卡在 GPU step15（GMU HFI fatal 100）。

## 3. 升级说明

- **diag12pad → diag17**：只需换 `ramdisk`（系统卷）与用户态 dylib，内核可继续用 `mach.development.onyx-diag14`；
- **跨 iOS 版本**：必须重新解 IPSW、重新合成系统卷，不能复用旧盘；
- **APFS 系统卷**：不要用整盘 `dd` 覆盖，优先 `apfs_inject.py` 原位替换；
- 回退：任何失败都 `fastboot boot` 回 `diag12pad`。