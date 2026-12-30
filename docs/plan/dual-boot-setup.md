# 双系统分区与持久化部署

适用：onyx，A 槽 Android 已 root，目标是把 iOS 放在 B 槽与 `darwin*` 分区上，开机菜单可选。

> **当前状态（2026-12-30）：B 槽持久引导已真机跑通。** v7-touch2 镜像写入 `boot_b` 并设置活动槽 `b` 后，真机出现双系统菜单并可进入 iOS；HyperOS 启动 8 秒后由 `tools/dual-boot/ios-hyper-service-onyx.sh` 自动切回 `b` 槽。分区创建（`darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB）已完成；下面的通用步骤仍须逐条核对分区号与槽位。

## 1. 前置

- A 槽 Android 能正常启动、已 root（Magisk / KernelSU）；
- `adb` 可用，`/data` 剩余空间 ≥ 16 GiB + 你选的数据盘大小；
- 已按[体验说明](../user-guide.md)合成 `boot-ios.img` 与 `system26.apfs`；
- 已知可用回退镜像在手。

## 2. 确认槽位（不能跳）

```sh
adb shell getprop ro.boot.slot_suffix        # 当前运行槽，通常是 _a
adb shell ls -l /dev/block/by-name | grep -E 'boot|system'
```

**以运行中的 Android 所在槽为 A 槽**，不要把 `fastboot getvar current-slot` 当唯一依据——它在某些固件上会撒谎。

## 3. 划分 `darwin*`

在 Android 上操作（需要 root）：

```sh
adb shell su -c 'sgdisk -p /dev/block/sda' > before.txt      # 先存证
# 在 LUN 0 末尾划 16 GiB + 240 GiB + 32 MiB，类型码用 K90 同款（见 contracts/numbers.toml）
adb shell su -c 'sgdisk -p /dev/block/sda' > after.txt
```

要求：

- 只在 LUN 0 末尾追加，不移动既有分区；
- 记录划分前后的完整 `sgdisk -p` 输出，写进 `docs/progress/`；
- 若任何一步报错，停止并恢复，不要「再试一次」。

## 4. 写入系统卷

把 `system26.apfs` 写进 `darwin`，`darwin_var` 首次留空（由 iOS 侧初始化），`darwin_nvram` 清零。

```sh
adb push system26.apfs /data/local/tmp/
adb shell su -c 'dd if=/data/local/tmp/system26.apfs of=/dev/block/by-name/darwin bs=4M'
```

## 5. 引导镜像与槽位

- iOS 的 `boot-ios.img` 写入 **B 槽的 `boot` 分区**（不是 A 槽）；
- `xnuloader` 的开机菜单按槽位与镜像标记选择：A → Android，B → iOS；
- 安全模式与 Fastboot 恢复入口必须在菜单里可达（K90 的做法是用一次性 NVRAM 标志）。

## 6. 回滚

| 场景 | 做法 |
|---|---|
| iOS 起不来 | 菜单选 Android；或在 fastboot 下把 B 槽 `boot` 恢复成原厂镜像 |
| 分区表异常 | 用划分前的 `sgdisk -p` 输出重建，删掉 `darwin*` 三项即可恢复空间 |
| 想彻底卸载 | 删除三个 `darwin*` 分区，恢复 B 槽 `boot`，Android 数据不受影响 |

## 7. 当前状态与尚未解决

- 已解决：B 槽 96 MiB `boot_b` 可写 v7-touch2 镜像并启动；开机菜单与按键/触摸输入已接入（菜单触摸点击未单独抓日志验收）；
- 未解决：`darwin_var` 首次格式化的时机与 APFS 写入链路的真机验收；当前自动切回 B 槽依赖 Android 侧 root 脚本。
- 详细记录见[持久双系统引导与无线/指纹现状](../progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md)。