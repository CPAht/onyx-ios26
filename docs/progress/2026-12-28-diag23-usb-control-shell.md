# diag22-a 与 diag23：iOS 下 USBCDC 控制通道（SHELL/REBOOT）与 annsh 桥接

- 日期：2026-12-28 18:23–18:32
- 适用：`onyx` / Redmi Turbo 4 Pro / iOS 26.6.2（23G90），RAM-only `fastboot boot`

## 1. diag22-a 上机结果（未复现）

- 镜像：`out/boot-ios26-onyx-diag22.r54.img`（内核 sha256 `f214a267f902ae9eaae9dd115f5133db6ea62f064f82aed31c088df71c7d3b47`）
- 日志：`out/logs/diag22-r54-capture-a.log`（774,664 字节）
- 判据：`IoKitError=0`、`Failed to allocate=0`、`A8-SNAP=0`、`GPU has stopped=0`、`BO_ALLOC not-ready=0`、`wrc=0=79`、`TouchEvents=14`、`tl: split=2`、overlay 正常 dismiss（`removeOverlayWithAnimationSettings` / `didFinishFirstBoot` / `shell launched` 各 1），`tools/check_capture.py` 结论 **PASS**。
- 结论：竞态未被触发，`context_fail what=` 等 diag22 埋点未产生输出；需要继续多轮压测。竞态在 diag19–diag22 的 6 轮里出现 3 次（diag20-b、diag21-a 失败，diag19、diag20-a、diag22-a 通过）。

## 2. iOS 下为什么不能直接用 adb

- `ONYX XNU Debug`（VID `0x1209` / PID `0x316f`）是 `usbcdc/kernel/QcomXnuUsbDebug.c` 实现的 **双端口 CDC ACM**，macOS 枚举为 `/dev/cu.usbmodem80101` 与 `/dev/cu.usbmodem80103`；它不是 Android adbd 的 USB 设备，所以 `adb devices` 不会列出它。
- 内核里本来就有 `kern.annibale.cmd` / `kern.annibale.inbox` / `kern.annibale.outbox` 邮箱与 rootfs 中的 `/annibale/bin/annsh`（rc.jobs 里已在跑，日志中 `annsh: ready, last command 0`，pid 52），设计上由 loader 的 `oem sh` 写入；但当前 onyx 的 `XNULOADER v3` 镜像里没有 `oem sh`/`XNULIVE` 邮箱实现（loader 只支持自身 adb 模式与 `oem log/stop/recording/screenshot` 等），所以 annsh 一直空等。

## 3. diag23：USBCDC 控制通道 + SHELL 邮箱 + REBOOT

全部由 boot-arg `qcom-usb-control=1` 门控（未带该参数时启动路径与 diag22 完全一致）。

1. `xnu/files/bsd/dev/annibale/annibale_audio.c`
   - `annibale_usb_debug_init()` 在 `qcom_usb_debug_init()` 之后调用 `qcom_usb_debug_control_start()`，并启动内核线程 `annibale_usb_control_thread`。
   - 线程每 100 ms 调 `qcom_usb_debug_control_take_reboot()`；为真时 `qcom_usb_debug_control_arm_reboot()` 后调用 `halt_all_cpus(TRUE)`，走 XNU 正常重启路径（`PEHaltRestart` → 失败则 `MiniIOMobileFramebufferPowerOff` + `loader_return()` 返回 xnuloader；loader 返回后会进入其自带 adb 模式）。
2. `xnu/files/bsd/dev/annibale/annibale_threads.c`
   - 新增 `annibale_usb_command_set()` 与 `annibale_usb_cmd[128]`/`annibale_usb_cmd_seq`。
   - `annibale_cmd_sysctl`（`kern.annibale.cmd`）优先返回 USBCDC 邮箱的 `seq text`，未写入时回退 `loader_live_command()`。`annsh` 主循环无需改动即可消费。
3. `usbcdc/kernel/QcomUsbControl.h`
   - 新增 `SXNU_CONTROL_VERB_SHELL`；`sxnu_control_frame` 增加 `arg_len` / `arg[80]`；`sxnu_control_parse` 支持 `SXNU1 <session> <seq> SHELL <hex-command> <crc>`（行上限 127 字节，故命令最长 40 字节）；`accept/commit` 范围检查同步。
4. `usbcdc/kernel/QcomXnuUsbDebug.c`
   - `control_handle_frame` 新增 SHELL 分支：非空则 `annibale_usb_command_set(frame->arg)` 并回复 `OK state=queued`，空则 `ERR state=empty`。
5. 工具：`tools/sxnu_control.py` 支持 `HELLO / PING / STATUS / REBOOT / SHELL <cmd> / SCREENSHOT`；SHELL 走 hex 编码参数。

离线验证：用 C 程序直接包含 `QcomUsbControl.h` 解析 `sxnu_control.py` 生成的 HELLO / SHELL / REBOOT 三种帧，`parse=1`，`arg='ls /annibale/bin'`、`arg_len=16`，CRC 与序列号校验通过。

## 4. 产物

- `mach.development.onyx-diag23` sha256 `115ea971b6810a47e9f8c33a2a619192b6a603aed70f9c7a77abefacd51fa950`
- `boot-ios26-onyx-diag23.r54.img` sha256 `2fbd6188efdb25e00ffa001d1f5ab58073e0657281990b5f7c7047725554cff4`
- `cmdline` 在 diag22 基础上把 ` qcom-usb-control=1` 插在首个 NUL 之前（`...0x18d qcom-usb-control=1\0 wifi_mac=...`，629 字节）；XNU 的 boot-arg 解析按 C 字符串读到 NUL 为止，若追加在 NUL 之后会被忽略
- usbcdc 库：`xnu-deps/build/usbcdc-onyx/libOnyxUsbCdc.a` sha256 `d360256742008e9bf65d7f5816ba09e4e8b588f9fde41145c733dfca2c570ceb`
- 补丁：`patches/kernel/0024-onyx-diag18-24-gpu-truth-fault-chain-usb-control-auto-reboot.patch`、`patches/usbcdc/0025-onyx-diag23-24-usbcdc-shell-reboot-pump.patch`（见 `2026-12-28-diag23a-smmu-pf-diag24.md`，二者均通过应用校验）

## 5. 用法（待上机验证）

```sh
# 设备控制（任一 usbmodem 端口）
python3 tools/sxnu_control.py STATUS
python3 tools/sxnu_control.py SHELL ls /annibale/bin
python3 tools/sxnu_control.py REBOOT
```

`SHELL` 的命令由 `annsh` 执行，输出以 `annsh <seq> ...` 行出现在 USBCDC 日志里；常用 annsh 子命令：`ls / cat / ps / process PID / maps / threads / sysctl NAME [VALUE] / setenv / restart NAME / outbox / inbox / pull / bg`。

## 6. 仍未做（真正的 adb/usbmux 身份）

- 若要让 macOS 的 `usbmuxd` / Xcode 把设备当成 iPhone（`adb` 本身仍不会出现，iOS 没有 adbd），需要实现 Apple 的 USB 设备模式描述符与 usbmuxd 协议栈，并让 iOS 用户态的 `usbmuxd`/`lockdownd` 通过新的 USB 接口通信；这是独立的大工程，当前未启动。
- 现阶段「类 adb」能力由 USBCDC 控制通道（HELLO/STATUS/SHELL/REBOOT）+ annsh 提供；文件推送可用 annsh 的 `outbox/inbox` 与 sysctl 邮箱，尚未做主机侧打包工具。
