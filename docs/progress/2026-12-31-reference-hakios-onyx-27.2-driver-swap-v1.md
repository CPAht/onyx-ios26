# 2026-12-31 参考 defixoff/hakios-onyx-27.2 驱动替换第一版（ref-onyx-27.2-v1）

## 目标
按 `https://github.com/defixoff/hakios-onyx-27.2` 的成果与进展，把当前 iOS 27.2/24B119 的驱动整套换成参考仓库版本，先刷 `boot_b` 真机验证。

> **2026-12-31 更正（版本口径）**：本文原写「iOS 27.2/24B119（XNU 12377.121.6）」，是把两条版本轴并成一句，属未取证的说法——
> ① **用户态/系统卷版本** = iOS 27.2 `24B119`（本文构建 `ios27/`、`obj27` 的依据）；
> ② **内核源码基线** = XNU `12377.121.6`（与参考仓 `kernel/UPSTREAM` 的 `ac9718f` 一致，参考仓同样用它配 24B119 用户态）；
> ③ **24B119 的内核标签已取证（2026-12-31 晚）**：`Darwin Kernel Version 27.2.0 … root:xnu-**13432**.42.3~28/RELEASE_ARM64_T8030`
>   （iPhone12,1 24B119 kernelcache，用 `ipsw extract --kernel --remote` 只取 67.8 MB 成员）。
>   而 `12377.121.6` 属 Darwin **25**（26.6.2 `23G90` 的真机日志）。所以本仓与参考仓用的都是
>   **「Darwin 25 内核源码 + Darwin 27 用户态」的混合构建**，不是真 27.2 内核；这条必须写在明面上。
>   另：24B119 用户态新增 `air64_v29-apple-ios27.2.0`（26.0 是 v28），Metal 编译器 `2023.922.4`。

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

## v2 黑屏真因与 v3 修复（2026-12-31 16:05）
- v2 真机现象：选 iOS 后直接黑屏，无 Apple Logo，USB 不枚举。
- 从 Android 侧读回 v2 启动日志 `/tmp/logkeep_ref_v2.txt`（2702 B）：loader 正常显示菜单、加载内核并 `jumping to 8c35864a8`，但 `payload entry 'cmdline' size 19`（0x19=25 字节），日志原文为 `cmdline: debug=0x8 lowdma=0xca28d000 lowdma_mb=128 cpus=1 rd=md0 /tmp/ref-onyx-v3.cmdline`。
- 根因：`mkrecovery.py --cmdline` 接收的是字面 cmdline 字符串而不是文件路径；v2 打包时误传了 `/tmp/ref-onyx-v3.cmdline` 路径字符串（25 B），内核因此没有 `root_apfs=ufs_ios`、`ufs=2`、`ufs_native=1`、`display/gpu/touch` 等参数，loader 也只加了 `cpus=1`、`rd=md0`，内核跳转后找不到根和存储直接黑屏。
- 同时排查到参考内核/root 与当前旧菜单 loader 的兼容缺口：参考 loader 在设备树里写 `crypto-hash-method=sha2-384`、`security-domain=1`、空 `/chosen/manifest-properties`、CPU `cluster-type`（E/P）；旧菜单 loader 没写这些，参考 root 的 libimage4/cryptexd 会启动即挂。已在当前菜单 loader `refs/ios-onyx/arch/arm64/boot/src/run.c` 补齐这 4 项并重编（`LOADER_CFLAGS="-DPAYLOAD_BASE=0xA8000000ULL"`）：
  - `loader.efi` 3,635,712 B；`loader-menu-mi8-v8-dt.bin` 3,635,848 B，sha256 `8d5cbf9717b7c4d8c522c478e22c46d3b668b3020e563d2891ca97d3239e9c4f`，仍带 `--menu 0f100000:101:8 --autoboot boot_b`。
- v3 重打包：`out-ref-onyx-27.2-v3/boot-ios-avb.img`（100,663,296 B，sha256 `f6fb1a5fb78d73a516e41f6cfc6ee02a0bd5979325e4b9b68ef16345bd653468`，label `ref-onyx-27.2-drivers-v3`）；cmdline 为 471 字符真实参数串，payload entry size 0x1d8（含 NUL 472 B），加 loader 前缀 119 B 共 590 B ≤ 607 B。
- 已通过 Android root ADB 刷入 `boot_b` 并回读整分区 sha256 一致；未执行重启，等待用户手动重启后选 iOS 真机验证。
- 参考：v2 失败日志 `/tmp/logkeep_ref_v2.txt`；loader 设备树补丁 `docs/progress/patches/2026-12-31-menu-loader-reference-kernel-dt-props.patch`。

## v3 真机日志分析与 v4 调试镜像（2026-12-31 16:10）
- 从 Android 侧读回 v3 启动日志 `/tmp/logkeep_ref_v3.txt`（4570 B）：loader 菜单、触摸、分区、UFS 服务、identity、设备树、cmdline 全部正常。
- v3 关键日志：`payload entry 'cmdline' size 1d8`；完整 cmdline 为真实参数串（含 `root_apfs=ufs_ios ufs=2 ufs_native=1 ...`）；`device tree 8c8400000 len 4c2c, boot_args 8c8410000, top 8c8414000`；`the kernel will run on core 100 (this is core 0)`；`jumping to 8c35864a8`。
- 现象：`jumping to 8c35864a8` 之后日志没有 `kernel returned`、没有 `THE KERNEL HUNG`、没有早期异常记录；手机黑屏无 USB。说明 v3 已修好 loader 传参/设备树/结构体问题，内核成功被跳转执行，但在参考内核早期（显示初始化之前或期间）挂死/异常，未能返回 loader。
- 未捕获内核日志的原因：loader 的 hung 检测 `SILENCE_SECONDS=50`，黑屏后没等到 50 秒就强制重启，loader 没机会把内核日志写入 `boot_b` 的 `IOSHLOG2`。
- v4 调试镜像：将当前菜单 loader `refs/ios-onyx/arch/arm64/boot/src/othercore.c` 的 `SILENCE_SECONDS` 从 50 改为 8，重编 loader/payload/镜像，使内核无心跳 8 秒后 loader 自动抓取内核日志并写入 `boot_b`。
  - 镜像：`deploy27/out-ref-onyx-27.2-v4/boot-ios-avb.img`，sha256 `b2122f8b061a4ed9ec061d64c1b9cefa733a4e9991232523712d025a1ed31679`，label `ref-onyx-27.2-drivers-v4-hung8`。
  - 已刷入 `boot_b` 并回读 sha256 一致；未执行重启。
  - 下一步：用户重启选 iOS 后黑屏保持约 20 秒，等 loader 的 8 秒 hung 检测把内核日志落到 `boot_b`，再回 Android 读取内核日志定位参考内核早期挂点。
