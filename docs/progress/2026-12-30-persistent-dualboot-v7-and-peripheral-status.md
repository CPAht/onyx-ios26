# 持久双系统引导修复、v7 镜像与无线/指纹现状（2026-12-30）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），A 槽 Android、B 槽 HackiOS，2026-12-30 的真机构建与排查记录。本文区分**已真机确认**、**仅离线构建**与**未验收**，不把构建成功写成功能可用。

> 2026-12-31 更新：指纹已从「仅完成取证与方案、尚未写适配代码」推进到 Touch ID 适配与 KeyMint Gatekeeper enroll 诊断，最新进展见[当前总体进展与 Touch ID v8–v18 状态](2026-12-31-touchid-v8-v18-status.md)。本文其余章节保持 2026-12-30 快照，不做回写。

## 1. 结论

- **已能从 B 槽进入 iOS**：v7-touch2 镜像写入 `boot_b` 并设置活动槽 `b` 后，真机出现双系统菜单并进入 iOS；用户已确认「可以进系统了」。
- **双系统菜单与持久化链路已打通**：修复了活动槽仍在 `_a`、loader 漏传 `PAYLOAD_BASE`、菜单触控校准只读 12 帧即放弃、点卡片直接启动等问题；安装 HyperOS 启动后自动切回 `b` 槽的 root 脚本。
- **SIM 已能在系统里显示**（用户反馈）；通话/数据/短信未在本轮验收。
- **Wi‑Fi 尚未修好**：开关可以开/关、`en0` 存在，但搜不到网络、连不上；本轮没有产生 Wi‑Fi 修复代码。
- **蓝牙尚未修好**：系统里打不开；旧日志停在发送 `ornbtfw10.tlv` 的 506 段之后，本轮完成了静态定位，修复代码尚未落地。
- **指纹只完成 Android 侧只读取证与 onyx 方案**，尚未写任何适配代码；详见[取证分析](../analysis/2026-12-30-onyx-goodix-fod-forensics.md)与[实施计划](../plan/2026-12-30-onyx-fingerprint-keymint-plan.md)。

## 2. 启动链修复

### 2.1 为什么重启后直接进 Android

- `boot_b` 镜像字节本身正确（SHA-256 `4d4a82d0…`），但手机活动槽是 `_a`，开机只读 `boot_a` 的 Android；`/data/adb/service.d` 当时为空，没有切槽脚本。
- 通过 Android `IBootControl` 将活动槽设为 `b`，并安装 `/data/adb/service.d/ios-hyper.sh`，重启即可进入 B 槽菜单。
- 自动切槽脚本（仓库副本：[`tools/dual-boot/ios-hyper-service-onyx.sh`](../../tools/dual-boot/ios-hyper-service-onyx.sh)，SHA-256 `9b38a4e8…`）在 HyperOS 启动完成 8 秒后检查 `boot_b` 8 MiB 处 `IOSHBOOT` 标记，再调用 `IBootControl` 方法 9 把活动槽设回 `b`；存在 `/data/adb/ios-hyper.off` 时不执行。

### 2.2 为什么刷了 v7 却进 `XNULOADER v3 | UEFI recovery / no XNUP payload`

- 重编 v7 loader 时漏传 `LOADER_CFLAGS="-DPAYLOAD_BASE=0xA8000000ULL"`。`conventions.h` 默认 `PAYLOAD_BASE=0xF0000000`，而 XNUP payload 实际放在 `0xA8000000`，loader 从 `0xF0000000` 读不到 magic，只能进入 USB recovery。
- 补上该编译参数后重编，反汇编确认出现 `movk w27, #0xa800`；重新用 `mkpayload.py --menu 0f100000:101:8 --autoboot boot_b` 打包为 `out-v7-touch2`，刷入 `boot_b` 并设置活动槽 `b` 后真机可进系统。

### 2.3 菜单与触控修复

- **触控**：旧 `menu_touch.c` 的 `mt_frame_calibrate()` 固件启动后只读 12 帧（约 50 ms）就放弃，一旦 `mt_frame_base_ok=0`，`mt_frame_scan()` 永久直接返回；旧日志为 `menu touch: frame baseline missing (0 frames)`。现改为最长等 1.5 s 收帧、跳过明显有手指的帧，并在菜单扫描循环中每 20 ms 继续尝试校准。
- **启动逻辑**：`autoboot.c` 改为 Mi8 风格菜单（主页面 Android / iOS / 高级，高级页 Restart / Shut Down / Back）；触摸卡片只选中，点底部启动按钮才启动；电源键/音量键仍可用，保留前 2 秒电源键防误触。
- **证据边界**：真机实拍确认菜单能显示，用户确认能进入 iOS；菜单触摸点击尚未单独抓日志验收。

### 2.4 当前镜像与校验值

| 产物 | 大小 | SHA-256 |
|---|---:|---|
| `boot-ios-avb.img`（v7-touch2，已刷 `boot_b`） | 100,663,296 B | `4d4a82d0b7101fa4af7b116496879576c5f7f96b4199ab3c5505f48816b3c042` |
| `boot-ios-diag-avb.img`（诊断版，未刷） | 100,663,296 B | `9b2cd25f5e3060812e619ebaa9694db059cb9fcdf14f951be56e12aa6b85c9af` |
| `loader-menu-mi8-v7-touch2.bin` | — | `0fbf56f848be51345660fb87f0759eebed180584cc15dd9e722721cd38c1fe95` |
| `ios-hyper-service-onyx.sh` | — | `9b38a4e8a1713b045545b5941c9e8925a08cb375ba5d5e7ec4089680acc4d795` |
| 刷 v7 前 `boot_b` 备份 | 100,663,296 B | `9db60e3e0520283701349c32acca7ec851615515ba15f337940f830a183c57a5` |
| 内核 `mach.development.bcm2837`（12-30 14:47，含 `wlfw.o`） | 22,291,328 B | `19189a85e9d63d4914bff32958ede9000f2965487610e5a422739a790868ae8a` |
| `root26-darwin.apfs`（12-30 16:02 重建） | 29,126,656 B | `3a550c7c3bf8f3f74f7361c2f48e4d996ca5392234c719e2d804162825d8edaf` |

> 注意：v7-touch2 的嵌入内核版本串仍显示 `Dec 29 15:16:39 UTC 2026`，原因是构建树里的 `version.c` 没有随增量编译重生成；`kernel-build12-wlfw.log` 明确记录了 `CC wlfw.o` 并链接进内核。判断镜像是否含某项改动应以目标文件/符号为准，不要只看版本串。

## 3. Wi‑Fi / 蓝牙当前状态

### 3.1 Wi‑Fi

- 用户反馈：iOS 设置里 Wi‑Fi 开关能开、能关，但搜不到网络、连不上。
- 旧日志（`deploy27/current-bootlog.txt`，来自刷 v7 之前的启动）只有：
  - `wifi: the radio is being brought up beside the system's start (wifi=1)`；
  - 用户态 `net_test: wifi: en0 is there after 0.0 s`、`wifid` 启动；
  - `apple80211: configd gets 1 (SSID), value 0, 32 bytes: error 6`；
  - `apple80211: configd sets 560 (?), value 0, 4 bytes: REFUSED 102`。
- `wifi=1` 且未加 `wifi_loud=1` 时，`whole_thread()` 里的 `tell()` 被 `quiet` 保存到环形缓冲，只有失败才 `say_kept()`；旧日志没有 `THE RADIO DID NOT COME UP`，说明不能仅凭旧日志断定失败步骤，也不能确认线程是否已经跑完。
- **证据缺口**：旧日志的 `Darwin Kernel Version` 编译时间是 12-29，而当前内核是 12-30 14:47 且新链接了 `wlfw.o`（`CC wlfw.o`），所以旧日志不能当作 v7 的 Wi‑Fi 结论；当前手机在 iOS 中且没有 ADB/USB 网卡，尚未取到 v7 启动后的新 `IOSHLOG2`。
- 下一步：在诊断 cmdline 增加 `wifi_loud=1`，回到 Android 后读 `boot_b` 的 `IOSHLOG2`，按 step 1/2/6/7/8/9/10/11/12/13/14/15 定位卡点。

### 3.2 蓝牙

- 用户反馈：蓝牙在系统里打不开。
- 旧日志：`bt-uart` 完成电源/时钟/UART 初始化、`HCI_Reset`、`EDL_PATCH_GETVER`（product `0x20`，patch `0x7304`，ROM `0x100`，SoC `0x40262100`），打印 `sending /fw/ornbtfw10.tlv: a TLV patch, 122755 bytes in 506 segments (download mode 3, ...)` 后没有任何 `taken` / `segment ... no answer` / `bring-up failed`；到 326 秒关机时只有 `bt-uart: BT_EN low at quiesce`，`bt_done` 一直没置位。
- 静态核对发现两个直接嫌疑（**尚未改码、尚未上机验证**）：
  1. `bt_uart.c` 的 `receive_event()` 外层 `for (;;)` 只在非包字节分支检查 deadline；控制器持续发调试日志（ACL `0x2edc`）时 `receive_byte()` 持续有数据返回，等待不会超时。最后一次 `wait_segment(505)` 可能因此永远回不来。
  2. `download()` 在 download mode 3 下仍要求最后一段收到明确的 segment answer；K90 的 `annibale_bt_hci.c` 在非逐段应答模式下发完所有段后只等一次 1 s 的事件，没收到也继续往下走（`no event after the last piece` 非致命）。
- 下一步：先修 `receive_event()` 的 deadline 与 `download()` 的末段等待语义，重新编译并抓 `bt-uart` 全量日志；之后核对 `ornnv10.bin` 的 tag 17/27 补丁与 NVM 逐段应答。

### 3.3 本轮已完成的离线构建

- 生成 `wlfw_ath11k.h`（从 ath11k 的 QMI 消息表提取）并编译 `wlfw.o`，内核构建日志 `kernel-build12-wlfw.log` 显示成功链接；
- `lx`/`ath12k` 目标文件已构建（`ath12k-ahb.o -> ath11k.o`，3 个 stub）；
- `root26-darwin.apfs` 重建完成（12-30 16:02）。
- 以上只证明**编译和打包成功**，不等于 Wi‑Fi/蓝牙在真机上通过。

## 4. 指纹进展

- 已完成 Android 侧只读取证：onyx 是 **Goodix 光学 FOD**（`xiaomi_fingerprint`，GPIO130 复位、GPIO131 中断、L16B 3.3 V），HAL 为 `mfp-daemon` + `fingerprint.goodix_fod.so` + `libgf_hal.so`，TA 为 `fpapp` + `gfonyx`（QTEE）；KeyMint TA 在 `keymaster_a.img`（ELF64，QTEE）。
- 与 K90 的关键差异：K90 是 QFS4008 超声 + `fingerpr_ann`，不能照搬超声代码；可复用 K90 的 QTEE / KeyMint / 持久化架构，但 onyx 需要补 QTEE 基础层、`/dev/xiaomi-fp` 等价驱动、Goodix HAL 与 FOD 局部 HBM 同步协议。
- **尚未开始写适配代码**，仅完成取证和方案；详见[取证分析](../analysis/2026-12-30-onyx-goodix-fod-forensics.md)和[实施计划](../plan/2026-12-30-onyx-fingerprint-keymint-plan.md)。

## 5. 未完成与下一步（按序）

1. 取 v7 启动后的 `IOSHLOG2`（加 `wifi_loud=1`），确认 Wi‑Fi `whole_thread` 卡在哪一步；
2. 修蓝牙 `receive_event` deadline 与 mode 3 末段等待，编译后真机验证 `ornbtfw10.tlv` 506 段 + `ornnv10.bin`；
3. 指纹按计划先落 QTEE 基础层与 `/dev/xiaomi-fp` 等价驱动，再验证手指按下→HBM→采集链路；
4. 所有真机验证继续保护 A 槽 Android，未经明确通知不主动刷写或重启。