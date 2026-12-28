# 架构总览

适用：`diag17`（2026-12-28）的 onyx 移植。整条链分四层：**引导层**（原厂 LK + Mu-Silicium UEFI + `xnuloader`）、**内核层**（XNU 12377.121.6 + onyx 平台驱动）、**图形层**（AnnibaleGPU 内核驱动 + NativeMetal V2 用户态 Metal 实现）、**用户态**（原版 iOS 26.6.2，含注入库与替换的 `launchd`）。

```
┌──────────────────────────────────────────────────────────────┐
│ SpringBoard / UIKit / QuartzCore / Metal 应用（原版 iOS 26）  │
├──────────────────────────────────────────────────────────────┤
│ Metal.framework → NativeAdrenoMetalV2.bundle（注入）          │
│   ObjC 层：MTLDevice / MTLCommandBuffer / MTLTexture          │
│   Rust 层：backend-xnu-adreno（BO、IOVA、PM4、A8XX 描述符）    │
├──────────────────────────────────────────────────────────────┤
│ IOKit：AnnibaleGPUUserClient（nativeAdrenoMethod）            │
│   BO_ALLOC / BO_MAP / BO_IMPORT / SUBMIT / FENCE              │
├──────────────────────────────────────────────────────────────┤
│ XNU 12377.121.6（16 KB 页）                                   │
│   AnnibaleGPU.kext、APFS、UFS、DPC/显示、USB CDC 调试          │
├──────────────────────────────────────────────────────────────┤
│ Mu-Silicium UEFI（onyxPkg）+ xnuloader                        │
├──────────────────────────────────────────────────────────────┤
│ 原厂 LK / ABL（A 槽 Android 保持不动）                         │
└──────────────────────────────────────────────────────────────┘
```

## 1. 引导链

1. **Android 侧**：`adb reboot bootloader`，设备进 fastboot。
2. **RAM-only 引导**：`fastboot boot boot-ios.img`，镜像只加载到内存。镜像有两种形态：
   - 早期：Mu-Silicium 的 `uefi.img`（`FAT` 分区里放 `loader.efi` 与 `xnuloader`）。
   - 当前：Android boot image v1（`ANDROID!`），kernel 段是 gzip 压缩的自定义 `XNUP` 载荷，尾部追加设备树。`XNUP` 内含 `loader.efi`、`kernel`、`ramdisk`、`resident`、`bootlogo`、`cmdline` 六个条目，由 `xnuloader` 逐条摆放。
3. **UEFI**：`loader.efi` 显示 `HackiOS UEFI`，按 `xnuloader` 的 8 步流程（`payload place` 等）把内核与盘放到内存，然后把控制权交给 XNU。
4. **XNU**：接管异常向量、页表、UFS、USB、显示；`launchd` 起用户态。

关键约束：`XNUP` 条目的对齐是按**条目自身长度**补齐到 16 字节，不是绝对偏移，改 `repack_boot.py` 时必须保持这一点（见脚本注释）。

## 2. 内存与分区

| 项 | 值 | 来源 |
|---|---|---|
| 物理内存 | 16 GiB（LPDDR5X） | 真机 |
| 内核页大小 | **16 KB**（`PAGE_SHIFT_CONST = PAGE_MAX_SHIFT = 14`） | `osfmk/arm/arm_init.c`：`memSize > 1 GB` 走 `PAGE_MAX_SHIFT` |
| `darwin` | 16 GiB，只读系统卷 | 本机划分 |
| `darwin_var` | 240 GiB，`/private/var` | 本机划分 |
| `darwin_nvram` | 32 MiB，NVRAM + panic | 本机划分 |
| 位置 | UFS LUN 0 末尾 | 见[分区进度](../progress/2026-12-24-partition-and-userland.md) |

> 16 KB 页是 onyx 与 K90 最大的隐性差异之一：K90 的 12 GiB 窗口配置与 4 KB 假设不能照搬。GPU 的 BO 尺寸、IOVA 对齐、IB 上传全部受它约束，见[16 KB 页专题](../analysis/2026-12-28-16k-page-bo-map.md)。

## 3. 图形层

### 3.1 内核侧

`AnnibaleGPU.kext`（源码 `iokit/Kernel/AnnibaleGPU*.inc`）提供 `AnnibaleGPUUserClient::nativeAdrenoMethod`，方法与语义：

| 方法 | 作用 | 关键检查 |
|---|---|---|
| `BO_ALLOC` | 分配 GPU buffer，返回 handle | 尺寸按 `round_page_64` 取整到内核页 |
| `BO_MAP` | 把 handle 映射进本 client 的 IOVA | `iova & PAGE_MASK == 0`、`permissions & 1`、slot 未被占用 |
| `BO_IMPORT` | 导入已存在的物理页（scanout / IOSurface） | 物理地址 4 KB 锚点契约 |
| `SUBMIT` | 提交 IB | IB 的 GPU 地址需在内核页边界 |
| `FENCE` | 等待完成 | 返回 `wrc`（写回计数），`0` 表示干净完成 |

每个 user client 有独立的 IOVA 槽表（`GPU_BUFFERS = 8192`，slot 56 字节），这是 `diag14` 引入的 per-client IOVA slot，避免多进程互相踩地址。

### 3.2 用户态

`NativeAdrenoMetalV2.bundle` 是 Metal 的替代实现：

- **ObjC 层**（`objc/NativeAdrenoMetalV2/`）：实现 `MTLDevice` / `MTLCommandQueue` / `MTLTexture` 等协议，把 Metal 调用翻译成后端请求；`chip_id = 0x44030000`（Adreno 825）决定走 A8XX 分支。
- **Rust 层**（`rust/backend-xnu-adreno/`）：BO 生命周期、IOVA 分配器、PM4 命令流、A8XX 描述符打包、sysmem 渲染路径。
- **C++ 层**（`cpp/pm4-a740/`）：PM4 包与描述符结构，`descriptors_a740.cpp` 同时承担 A7XX / A8XX 两套布局。

一次 `drawPrimitives` 的数据流：

```
Metal 调用 → ObjC 打包 render pass 描述 → Rust 建 BO（着色器、顶点、纹理、rendertarget）
→ 写 PM4（含 A8XX 纹理/采样描述符）→ SUBMIT → 内核调度 → FENCE 返回 wrc
→ 若 wrc != 0 或超时，ObjC 层记录 NM-VN 诊断行
```

### 3.3 显示

内核帧缓冲由 DSI/DPU 驱动直接扫描输出（`link_scanout_address` 走 4 KB 物理锚点契约，保持独立于 GPU 的 16 KB 页假设）。BootUI 覆盖层由 `backboardd` 管理，`Sustaining the boot overlay: pid 27` 表示它还在等 SpringBoard 的首个可用帧。

## 4. 用户态组装

`system26.apfs` 由主机脚本从 iPhone18,2 的 26.6.2 IPSW 组装：

1. 解开 IPSW，取 `rootfs`（只读 DMG）与 `dyld_shared_cache_arm64e`、cryptex（OS / App）。
2. 组装 sysroot：`rootfs` 硬链接 + cryptex 挂载点 + dyld 共享缓存。
3. 用 `stage0` 替换 `sbin/launchd`（iOS 的 `launchd` 需要 HackiOS 的启动语义）。
4. 注入 `libannibale*.dylib`（系统服务替换、SpringBoard 注入、存储、图形）。
5. 放入 `NativeAdrenoMetalV2.bundle` 到 `/lib/`，并保证 `Metal` 插件发现链能找到它。
6. 打成 APFS 卷（`apfs.py` 工具族），校验 inode 与 decmpfs 后写进 `ramdisk` 条目。

改动注入库后**不需要重建整个系统卷**：用 `tools/apfs_inject.py` 原位替换 `/lib/...` 下的文件即可，几十秒完成，并且可以用 `apfs.py` 读回校验 sha256。

## 5. 与 K90 的结构差异

| 维度 | K90（annibale / SM8750） | onyx（SM8735） |
|---|---|---|
| GPU | Adreno 830（A7XX 描述符 + A8XX 部分特性） | Adreno 825（A8XX 描述符，`0x44030000`） |
| 内核页 | 4 KB 假设贯穿驱动 | 16 KB（>1 GiB 内存触发） |
| GPU 驱动路线 | AnnibaleMetal / Mesa 定制 | NativeMetal V2（UniXNU）+ A825 适配 |
| 触摸 | Goodix | Novatek NT38771 |
| 无线 | WCN7850 | WCN7750 |
| 双系统 | 已持久化、开机菜单 | 分区已建，持久化未做 |

逐项可移植性见[K90 v0.3.9 逆向与移植矩阵](../analysis/2026-12-28-k90-v039-codebase-review.md)。