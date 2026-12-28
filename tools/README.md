# 工具

所有脚本都是纯 Python 3 / bash，无第三方 Python 依赖。`--help` 或脚本头部注释即文档。

| 脚本 | 作用 |
|---|---|
| `capture_boot.py IMG LOG [SECONDS]` | `adb reboot bootloader` → `fastboot boot` → 抓 USBCDC 内核日志。RAM-only，不写分区 |
| `repack_boot.py` | 重打 `ANDROID!` + `XNUP` 载荷的 boot 镜像（换 loader / kernel / ramdisk / 入口） |
| `apfs_inject.py` | 把新的 dylib 原位注入 APFS 系统卷（重写 decmpfs + ResourceFork，读回校验） |
| `build-nativemetal.sh` | 构建 NativeMetal → strip → ad-hoc 签名 → 组装 bundle |
| `build-system26-iphone18.2.sh` | 从解开的 IPSW 组装 `system26.apfs`（环境变量覆盖路径） |
| `extract_ipsw.py` | 解开 iPhone18,2 的 Restore IPSW |
| `check-docs.py` | 校验 Markdown 本地链接与标题锚点 |
| `apfs/` | APFS 读写与打包工具（来自 K90 userland，MIT）：`apfs.py`、`apfs_reader.py`、`apfs_super.py`、`mkapfs.py` |
| `survey/` | 从 Android 侧只读采集硬件真值：`onyx_survey.sh`、`onyx_dtb_classify.py`、`logdump.c` |
| `legacy-ram-only/` | 2026-12-21 阶段的 `run88`～`run93` 刷机脚本，历史参考 |

## 典型流程

```sh
# 1) 改驱动 → 构建 → 注入 → 打包
tools/build-nativemetal.sh ../native-metal-onyx /tmp/bundle ../helper-root-ios26/lib/NativeAdrenoMetalV2.bundle
python3 tools/apfs_inject.py --image out/root-diag16-pad.apfs \
    --path /lib/NativeAdrenoMetalV2.bundle/NativeAdrenoMetalV2 \
    --binary /tmp/bundle/NativeAdrenoMetalV2 --output out/root-diag17.apfs
python3 tools/repack_boot.py --base out/boot-ios26-onyx-diag12pad.r54.img \
    --kernel out/mach.development.onyx-diag14 --ramdisk out/root-diag17.apfs \
    --output out/boot-ios26-onyx-diag17.r54.img

# 2) 上机
python3 tools/capture_boot.py out/boot-ios26-onyx-diag17.r54.img out/logs/diag17.log 180

# 3) 查文档链接
python3 tools/check-docs.py
```

## 约定

- 脚本不许写 A 槽（`boot_a` / `system_a` / `userdata`）；
- 真机默认 `fastboot boot`，不 `flash`；
- 大产物（镜像、日志）留在本地 `out/`，不进仓库。
