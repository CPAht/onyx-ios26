# 体验说明：在另一台手机上复现

本文面向「有一台同型号手机、想把 iOS 26 跑起来看看」的人。默认场景是 **Redmi Turbo 4 Pro / POCO F7（onyx）**；其它机型看 §8。

> 当前版本不能当日常机用：桌面能看，应用打不开，无线音频都没有。所有真机步骤默认 **RAM-only**（只把镜像加载进内存），重启就回 Android。

## 1. 你需要什么

| 项 | 要求 |
|---|---|
| 手机 | onyx（Turbo 4 Pro / POCO F7），bootloader 已解锁，已 root（Magisk / KernelSU） |
| 手机空间 | `/data` 至少 16 GiB + 你为数据盘预留的空间（建议 ≥ 64 GiB） |
| 电脑 | macOS，装了 Xcode 命令行工具（`xcode-select --install`），Python 3.10+ |
| 工具 | `adb`、`fastboot`（Android platform-tools） |
| 网络 | 能下载 Apple 的 iPhone18,2 iOS 26.6.2（23G90）Restore IPSW（约 10 GB） |
| 时间 | 首次合成 1–2 小时（主要花在解 IPSW 和打包 APFS） |

不需要：Docker、完整 Xcode IDE、越狱工具、K90 的成品镜像。

## 2. 先备份

- Android 侧重要数据备份到电脑或云；
- 记录 `adb shell su -c 'sgdisk -p /dev/block/sda'` 的输出；
- 确认你知道怎么进 fastboot、怎么强制重启（长按电源）。

## 3. 解 IPSW

```sh
python3 tools/extract_ipsw.py --ipsw iPhone18,2_26.6.2_23G90_Restore.ipsw \
    --out ios26-iPhone18_2
```

产出：`rootfs`（只读系统）、`dyld_shared_cache_arm64e`、`cryptex/`（OS）、`cryptex-app/`、`system.manifest`。

> 仓库不提供 IPSW，也不提供解出来的系统文件。请自行从 Apple 官方渠道获取。

## 4. 合成系统卷

```sh
# 编辑脚本顶部的路径（userland 工作区、IPSW 解包目录、输出目录）
./tools/build-system26-iphone18.2.sh
```

这一步做的是：组装 sysroot（`rootfs` 硬链接 + cryptex + dyld 缓存）→ 用 `stage0` 替换 `launchd` → 注入 `libannibale*` 与 `NativeAdrenoMetalV2.bundle` → 打成 `system26-iphone18,2.apfs`。

判据：脚本最后的 `mkapfs.py` 校验通过，产物大小与 `system.manifest` 一致。

## 5. 合成引导镜像

```sh
python3 tools/repack_boot.py \
    --base out/boot-ios26-onyx-diag12pad.r54.img \
    --kernel out/mach.development.onyx-diag14 \
    --ramdisk out/system26-iphone18,2.apfs \
    --output out/boot-ios26-onyx-mine.r54.img
```

- `--base` 用仓库 Release 里的基线镜像（含 `loader.efi`、`resident`、`bootlogo`、`cmdline` 与设备树）；
- `--kernel` 是你自己编译的 XNU（或直接用基线的）；
- `--ramdisk` 换成你刚合成的系统卷。

判据：脚本打印各条目大小，`kernel sha256` 与你的内核一致；镜像总大小与基线同量级（约 96 MiB）。

## 6. RAM-only 验证

```sh
# 手机在 Android，插在电脑上
python3 tools/capture_boot.py out/boot-ios26-onyx-mine.r54.img \
    out/logs/mine-capture.log 180
```

看屏幕：出现 `HackiOS UEFI` → Apple Logo/进度 → 桌面。看日志：

- `launchd` 起、`SpringBoard` 持续运行；
- fence 全 `wrc=0`；
- 没有 `SMMU fault`。

失败就重启回 Android，什么都不会坏（RAM-only 不写分区）。

## 7. 之后（可选）

- 想改驱动：用 `tools/apfs_inject.py` 原位替换 `/lib/...` 里的 dylib，不用重打整个系统卷；
- 想持久化：读[双系统手册](plan/dual-boot-setup.md)，**该流程在 onyx 上尚未验收**，执行前必须核对分区号与槽位。

## 8. 其它机型

链路是通用的，硬件真值不是。换成别的机器至少要重做：

1. **设备树与身份**：从你自己的 `vendor_boot` / `dtbo` 取，身份文件按目标 iPhone 型号重生成；
2. **GPU**：chip_id 与描述符代际（A7XX / A8XX）决定 packer 走哪条分支；
3. **内核页大小**：内存 > 1 GiB 的机器是 16 KB 页，但部分配置会不同，必须实测；
4. **显示 / 触控 / 无线 / 音频**：寄存器基址、GPIO、固件名全部要按本机 DT 重取。

K90 的六个仓库可以作为结构范本（见[逆向分析](analysis/2026-12-28-k90-v039-codebase-review.md)），但**不能整文件覆盖**带 `platform_is_onyx` 的文件。

## 9. 卸载 / 回退

- RAM-only 阶段：什么都不用做，重启即回 Android。
- 做过双系统：删掉 `darwin` / `darwin_var` / `darwin_nvram` 三个分区，恢复 B 槽 `boot` 原厂镜像即可。

## 10. 已知问题

| 现象 | 说明 |
|---|---|
| 桌面能看，应用白屏 | 纹理创建失败，`diag17` 修完待验证 |
| BootUI 覆盖层不消失 | `backboardd` 在等首个可用帧 |
| 手机黑屏无反应 | 检查是否在 fastboot 模式（音量下 + 电源）；插电脑看 `fastboot devices` |
| `no USB driver for this phone`（UEFI 屏） | 早期 loader 的 USB 枚举问题，换当前基线镜像 |