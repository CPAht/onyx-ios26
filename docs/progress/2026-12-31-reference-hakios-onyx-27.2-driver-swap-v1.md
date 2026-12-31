# 2026-12-31 参考 defixoff/hakios-onyx-27.2 驱动替换第一版（ref-onyx-27.2-v1）

## 目标
按 `https://github.com/defixoff/hakios-onyx-27.2` 的成果与进展，把当前 iOS 27.2/24B119（XNU 12377.121.6）的驱动整套换成参考仓库版本，先刷 `boot_b` 真机验证。

## 参考仓库盘点
- 参考仓库 HEAD `90766d1`（main），`kernel/UPSTREAM` 与当前同为 XNU `12377.121.6`（`ac9718f`）。
- 参考 `drivers/board` 相对当前 `refs/ios-onyx`：独有 23 个文件（`bt_wcn6750.c`、`camera_sm8735.c` 及 IMX882/OV20B40 头、`adsp_spf*` 语音/麦克风图、`ssc.c`、`fastrpc.c`、`nt38771.c`、`goodix.c`、`fts.c`、`ft5x06.c`、`adreno_a8xx.c`、`mpss_sm8735.h` 等）；当前独有 Touch ID（`onyx_fp*` / `onyx_qtee*`）及 `adreno_gen8.*` 等本地定制。
- 参考 README 声称 Wi‑Fi/BT/ADSP 双 AW88261 扬声器+双 WCD9378 麦克风/摄像头/SSC/触感/手电/电量/充电/App Store 均已真机验证；但其 `inj26.sh` 实际只构建了 29 个用户态库/程序（`obj27`，52 项），README 提到的 `libhakios-audiotune`、`libhakios-volume`、`libhakios-sms`、`libhakios-bt`、`libhakios-cellular`、`libhakios-calls`、`libhakios-motion`、`libhakios-wifid`、`HakiosMetal`、`libvulkan_freedreno` 并未在脚本里构建/注入（源码在 `components/`）。

## 本次实际替换内容
- 内核：用参考 `kernel/build.sh` 重建（原 12-29 `hakios-kernel` 与当前 loader 的 `loader_block` 分区数不一致，不能用旧二进制）。对参考仓库做了 3 处必要本地补丁：
  1. `drivers/board/ufs.c`: `BLOCK_MAX_PARTS 160 -> 192`（当前 loader v3 页有 132 分区 + 6 unit，保持 `struct loader_block` 大小一致），并把 `UFS_VAR_FIRST` 设为 `4194304ULL`（16 GiB 数据卷起点）。
  2. `arch/arm64/boot/dts/onyx/board.dts`: `storage` 改为当前机器实际 GPT `first-lba=190671872`、`last-lba=257780728`、`write-first=4194304`，生成 `board_table.h` 中 `.blocks=67108857ULL`。
  3. `kernel/build.sh`: 两处 `-nostdinc` 编译加上 `-I$XNUDEPS/sdkinc`（TargetConditionals.h 路径）。
- 内核板级配置：参考 onyx `board_table.h`，features = `cpu... touch-nt38771 gpu-a8xx battery-bq27z561 torch-pm8350c adsp speaker-aw88261 haptic-aw86927 camera-sm8735 wifi-wcn6750 bluetooth-wcn-uart`。
- 根镜像：用参考 `darwin/userland/root26-darwin.sh` + 合成 `ios27/`（最小 BuildManifest 27.2/24B119、SystemVersion、var.skel、dummy app Info.plist、dummy LaunchDaemons plist 供 mkjobs 通过）+ 现有 34 个 fw 文件重建；额外生成：
  - `board.bin` = `bd_o10ugl.elf`（参考 wifi 读取 `board.bin`）；
  - `ornnv10.p00` = 按当前驱动 fit 逻辑改过 tag17/tag27 的 NVM（tag17 1515→1500，tag27 0101→0000）；并复制 `msbtfw10/11.tlv`、`msnv10/11.bin` 兼容备份。
  - 产物：`ios27/root26-darwin.apfs`（12,079,104 B）、`ios27/flashboot.apfs`（4,194,304 B）。
- 系统 APFS 保持当前 `system27-v10.sparse.img` 未动。
- 启动 cmdline：在 `/tmp/fp2.cmdline` 基础上按参考 boot-args 调整：去掉 `ufs_write=1 vbat=1 spk=1 ssc=3 cam=5 gpu8_stock/llcc/iocoherent touch_spi`，加入 `adreno_speed=11 gpu_keep=2 gpu_recover=1 gpu8_gov=1 touchscreen=1 battery=1 sensors=1 sound=4 mic=3 cam8=7`；无 `ufs_write`/`var_store`（本次只读根 + 内存 var）。

## 打包与刷入
- 输出目录：`/Users/ht/WorkBuddy/ios-onyx-build/deploy27/out-ref-onyx-27.2-v1/`
  - `boot-ios.img` 46,903,296 B
  - `boot-ios-avb.img` 100,663,296 B，sha256 `1d13a950545fc52519871b4e926c0a9b22ef111824bd89acc4c301d1c02dd5c7`
- 使用 loader：`deploy27/loader-menu-mi8-v7-touch2.bin`，`boot_b-base-head.img`，`/tmp/onyx-stock-vbmeta.bin`。
- Android root 下 `adb push` → `dd of=/dev/block/by-name/boot_b bs=1048576 conv=fsync` → `sha256sum` 回读一致，已 `adb reboot`，等用户在 loader 菜单选 `Boot into iOS` 真机测试。

## 已知未做到 / 风险
- 本次未开启 `ufs_write=1`/`var_store=1`，`/private/var` 走内存（重启重置）；参考旧 `ufs.c` 的写分支只认 `"darwin"` 分区，未适配当前 GPT `"ios"` 名称（读根通过 `root_apfs=ufs_ios` 正常）。
- 参考内核/根不含本地 `onyx_fp*`/`onyx_qtee*`/`fod_hud`/`bkdm1`/Touch ID 诊断，Touch ID 功能在本版不可用（回到 v18 才恢复）。
- 参考 `root26-darwin.apfs` 用户态仅 29 个库，未含 README 宣称的 audiotune/volume/sms/bt/cellular/calls/motion/wifid/HakiosMetal/libvulkan_freedreno；若音频无声/无震动/无 Wi‑Fi，需要下一步补齐这些库或改回当前 root+vendor 补丁。
- 回退：`deploy27/out-v18-gkdiag/boot-ios-avb.img`（sha256 `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80`），同样 dd 回 `boot_b`。

## v1 真机失败排查与 v2 修复（2026-12-31 14:50）
- 现象：loader 菜单选 `Boot into iOS` 后直接重启回到双系统选择界面，iOS 启动不了。
- 从 Android 侧读回 `boot_b` 93 MiB 处的 `IOSHLOG2` 启动日志（`/tmp/logkeep_ref_v1.txt`，3847 B）：内核尚未执行。日志在 `ufs: block service ...` 之后出现：
  - `payload entry 'cmdline' size 20f`（0x20f = 527，含结尾 NUL，即 526 字节 cmdline）
  - `the boot arguments are ... past ...: not started`（`run.c` 提示 cmdline 超出装载缓冲）
  - `UEFI EXCEPTION type=0 elr=a10032b0 esr=96000007 far=26`，loader 崩溃被菜单捕获后重启。
- 根因 1（直接原因）：当前 loader `loader-menu-mi8-v7-touch2.bin` 编译布局是 `BOOT_LINE_LENGTH=608`；loader 还会在用户 cmdline 前追加 `debug=0x8 lowdma=... lowdma_mb=128 rd=md0 ufs_shared_pa=...`（82 字节），且因为 cmdline 里有 `battery=1` 再追加 `battery_shared_pa=0x...`（37 字节），总计前缀 119 字节。v1 用户 cmdline 526 字节，526+119=645 > 607，`run.c` 直接 `return 0` 不启动内核。
- 根因 2（结构体布局不一致）：参考内核 `pexpert/pexpert/arm64/boot.h` 仍为 upstream `BOOT_LINE_LENGTH 1024`，参考 loader `xnu.h` 也是 1024；当前 loader 是 608。`struct boot_args` 的 `commandLine[BOOT_LINE_LENGTH]` 之后的 `bootFlags`/`memSizeActual` 偏移相差 416 字节，即使 cmdline 缩短到 607 以内，内核也会读到错误偏移导致首秒 panic。
- v2 修复：
  1. 参考仓库 `kernel/patches/0002-platform-arm64.patch`：把 `#define BOOT_LINE_LENGTH 1024` 改为 `#define BOOT_LINE_LENGTH 608`，与当前 loader 行布局一致；`kernel/assemble.sh --update --discard` 重新组装源码树并用参考 `kernel/build.sh` 重编内核（22,235,920 B，sha256 `ab33ba1fc285586b5dc438b2d5511b166621a4d681d9c5d4ac5a05c925d2660b`）。
  2. cmdline 精简为 `/tmp/ref-onyx-v3.cmdline`（471 字节）：在 v2 候选（482 B）基础上去掉参考内核未消费的 `cpu_live=2`；保留 `battery=1`、`adreno_speed=11`、`gpu_keep=2`、`gpu_recover=1`、`gpu8_gov=1`、`touchscreen=1`、`sensors=1`、`sound=4`、`mic=3`、`cam8=7` 等参考参数。471 + loader 前缀 119 = 590 ≤ 607，余量 17 字节。
  3. 用同一 loader、重建后的参考内核、参考 root26-darwin.apfs/flashboot.apfs 重打包为 `out-ref-onyx-27.2-v2/boot-ios-avb.img`（100,663,296 B，sha256 `417adacb1b9bf4508077d8350d5d280e015d33ec16e078f4332773ef622a8402`，label `ref-onyx-27.2-drivers-v2`）。
  4. 已通过 Android root ADB 刷入 `boot_b` 并回读整分区 sha256 一致；未改 `boot_a`，未执行重启，等待用户从双系统菜单手动选择 iOS 真机验证。
- v2 尚未验证：真机是否进入 iOS、参考内核板级驱动（Wi‑Fi/蓝牙/ADSP/摄像头/SSC/触感/充电等）是否工作、参考 root 的 29 个用户态库是否足够，均待本轮真机结果确认。
- 回退镜像不变：`deploy27/out-v18-gkdiag/boot-ios-avb.img`（sha256 `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80`）。
