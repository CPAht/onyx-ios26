# 双系统分区与持久化部署

适用：onyx，A 槽 Android 已 root，目标是把 iOS 放在 B 槽与 `darwin*` 分区上，开机菜单可选。

> **当前状态：本手册的持久化部分尚未在 onyx 上完成验收。** 已验收的是分区创建（`darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB）与 RAM-only 引导。下面的写入步骤来自 K90 的成熟流程，**在 onyx 上执行前必须逐条核对分区号与槽位**。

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

## 7. 尚未解决

- onyx 的 B 槽 `boot` 分区大小是否够放当前镜像（`diag17` 为 96 MiB 级）；
- 开机菜单的 UI 与输入（触摸在 UEFI 下可用，但手势未验收）；
- `darwin_var` 首次格式化的时机与 APFS 写入链路的真机验收。

这些做完之前，日常验证仍然只用 RAM-only `fastboot boot`。