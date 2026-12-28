# 分区重建与用户态组装（2026-12-24）

- 设备：onyx / 16 GiB + 1 TiB / UFS 4.1 / A 槽 Android
- 结论：清掉 iOS 18 时代的 `darwin*` 残留，按 iOS 26 重新划分；用户态以 iPhone18,2 的 26.6.2 重建

## 1. 为什么要清

早期 iOS 18 实验留下的 `darwin` / `darwin_var` / `darwin_nvram` 数据与 iOS 26 的卷结构不兼容：

- 旧 Data 卷残留会让 `launchd` 读到上一版的 `com.apple.*` 状态，表现为「每次开机都是首次开机」或直接卡在某个 daemon；
- 旧 NVRAM bank 里存着 iOS 18 的机型标识（`iPhone17,x` 之类），会让用户态走错分支。

因此固定为：**清空旧数据、重新划分、只用 iOS 26.6.2（23G90）用户态**。

## 2. 当前分区

| 分区 | 大小 | 用途 | 文件系统 |
|---|---|---|---|
| `darwin` | 16 GiB | 只读系统卷 | APFS |
| `darwin_var` | 240 GiB | `/private/var` | APFS |
| `darwin_nvram` | 32 MiB | NVRAM + panic 日志 | 原始 |

位置在 UFS LUN 0 末尾，A 槽 Android 的分区表项没有改动。

## 3. 用户态组装

1. 从 iPhone18,2 的 `iPhone18,2_26.6.2_23G90_Restore.ipsw` 解出 `rootfs`（只读 DMG）、`dyld_shared_cache_arm64e`、cryptex（OS / App）。
2. 按 `build-system26-iphone18,2.sh` 组装 sysroot：硬链接 `rootfs` → 挂 cryptex 与 dyld 缓存 → 删 `LaunchDaemons` 等由注入库接管的目录 → 用 `stage0` 替换 `sbin/launchd`。
3. 注入 `libannibale*.dylib` 与 `NativeAdrenoMetalV2.bundle`。
4. 打成 APFS 卷，校验后塞进 boot 镜像的 `ramdisk` 条目。

## 4. 踩过的坑

- **IPSW 版本不能混**：用 iOS 18 的用户态配 iOS 26 的内核，会在 `launchd` 早期就以 `EXC_BAD_INSTRUCTION` 挂掉；用 iOS 26 的用户态必须配 iPhone18,2 的身份文件。
- **APFS synthetic 目录**：`/System/Volumes/...` 的合成目录在 `diag13` 之前会 `EEXIST` 失败，导致 staged apps 挂不上；修法是恢复「已存在即接受」的语义（`825ba15`）。
- **不要用 `dd` 覆盖整个 `darwin`**：240 GiB 的 `darwin_var` 一旦写错偏移，恢复要重来；`tools/apfs_inject.py` 只改 inode 与 ResourceFork，风险小得多。

## 5. 现状

分区已建、系统卷能挂、SpringBoard 能起；**持久启动（B 槽 + 开机菜单）还没做**，当前全部靠 RAM-only `fastboot boot`，见[双系统手册](../plan/dual-boot-setup.md)。