# 真机调试手册

适用：onyx（16 GiB / A 槽 Android）。所有步骤默认 RAM-only，不写分区。

## 1. 准备

| 项 | 值 |
|---|---|
| `adb` | `/Users/ht/android-tools/platform-tools/adb`（或用 PATH 里的） |
| `fastboot` | 同上目录 |
| 日志串口 | `/dev/cu.usbmodem*`（USBCDC，`qcom-usb-debug=1` 时枚举） |
| 已知可用基线 | `boot-ios26-onyx-diag12pad.r54.img` |
| 当前实验 | `boot-ios26-onyx-diag17.r54.img` |

## 2. 一轮验证的标准动作

```sh
# 一条命令：切 fastboot → 引导 → 抓 180 秒日志
python3 tools/capture_boot.py out/boot-ios26-onyx-diag17.r54.img \
    out/logs/diag17-capture.log 180
```

`capture_boot.py` 做的事：`adb reboot bootloader` → 等 fastboot 设备（最多 40 s）→ `fastboot boot <img>` → 监听所有 `/dev/cu.usbmodem*`、按 1 MiB 粒度落盘 → 结束时打印各端口字节数。

如果设备已经在 fastboot：`ALREADY_FASTBOOT=1 python3 tools/capture_boot.py ...`。

## 3. 判据（按顺序）

| 步骤 | 看什么 | 通过标准 |
|---|---|---|
| 1 | UEFI 是否显示 `HackiOS UEFI` | 出现，且不报 `Stopped at step N of 8` |
| 2 | 内核是否启动 | 日志出现 XNU banner |
| 3 | 用户态 | `launchd` 起、`SpringBoard` 持续运行 |
| 4 | GPU | fence 全 `wrc=0`；无 `SMMU fault`、无 `wait_timeout` |
| 5 | 纹理 | `newTextureWithDescriptor: -> nil` 为 0 |
| 6 | 绘制 | `DRAW-SKIP` 为 0 |
| 7 | BootUI | `Sustaining the boot overlay` 消失 |
| 8 | 桌面 | 图标可见；点开应用有内容 |

## 4. 失败处理

- **UEFI 卡住**：看屏幕报错行（`payload place` / `0xd0000000` / `kernel and ramdisk overlap`），这是载荷布局问题，回 `repack_boot.py` 检查条目大小与对齐。
- **内核 panic**：`darwin_nvram` 里的 panic 日志，或 USBCDC 最后 200 行。
- **SMMU fault**：先看 `FAR` 是否固定。固定 → 寄存器/常量写错；随机 → 分配器或页对齐。
- **fence 超时**：先确认 IB 是否真的提交（`SUBMIT` 日志），再看 GPU 是否在跑（fence 前的 `wrc` 变化）。
- 任何失败：`fastboot boot` 回 `diag12pad`，不要在失败镜像上继续叠改动。

## 5. 抓日志的硬件前提

- 手机必须插在 Mac 上，且 UEFI/内核里 USBCDC 已枚举；若 `/dev/cu.usbmodem*` 不存在，先确认线材与端口（曾出现「只有开机时插着的线才枚举」）。
- `fastboot boot` 之后设备会重新枚举，`capture_boot.py` 会在整个窗口内持续扫描新端口。

## 6. 记录规范

每轮结束后写 `docs/progress/YYYY-MM-DD-主题.md`，至少包含：镜像名与 sha256、改动内容、日志关键行、判据逐项结论、下一步。原始日志留在本地 `out/logs/`，不提交。