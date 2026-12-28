# 2026-12-28 B3 阶段2：AW8697 接 iOS /dev/annibale-haptic 触觉契约（diag30，待上机）

## K90 契约（从用户态源码核实）

`hackios-xnu-userland/userland/src/services/audio_plugin_actuator.inc`：
- `open("/dev/annibale-haptic", O_WRONLY | O_NONBLOCK)`；
- 每次写入一段 **单声道 48 kHz、16-bit little-endian PCM**（VirtualAudio 的 actuator_general 链把 iOS 触觉渲染成 Taptic Engine 驱动波形，双声道取峰值大的那一路；块 ≤ 4096 帧）。

K90 内核 `annibale_haptic.c`（PMIC hv-haptics）按 48 kHz 样本实时包络驱动马达；onyx 的 AW8697 没有可验证的 RTP 寄存器依据，因此阶段 2 采用“**同一设备契约 + AW8697 RAM 循环 + 增益包络**”的等效方案。

## 实现（`annibale_aw8697.c`）

- 同一 cdevsw 暴露两个节点：`/dev/annibale-haptic`（minor 0，K90 契约，48 kHz PCM）与 `/dev/onyx-haptic`（minor 1，bring-up 单字节增益）。
- write() 对 PCM 路径：16-bit LE 逐块读入，累计每 tick 内 `peak = max|sample|`（原子 CAS 更新）与帧数，并把非静音（peak≥24）时的时间戳记为 `aw_stream_last`。
- 内核服务循环（`aw8697_thread` 末尾，4 ms tick，`aw_serve_tick()`）：
  - `gain = peak >> 8`（饱和到 `0x80`），即 16-bit 峰值线性映射到 `DATDBG` 增益；
  - 若未在播：调用 `aw_play(gain)`（STOP → WAVSEQ1=1 / WAVSEQ2=0 / WAVLOOP1 seq1 无限循环 / DATDBG / SYSCTRL RAM+BOOST / GO=1），打印 `aw8697: stream play gain=N`；
  - 播放中增益变化：直接写 `DATDBG(0x39)`（不重走 stop/play）；
  - **60 ms 无有效样本** → `aw_stop()`，打印 `aw8697: stream stop`。
- 日志判据：`aw8697: stream play gain=N` / `aw8697: stream stop`。

## 限制（阶段 3 再做）

- 仅用 RAM 循环正弦 + 幅度增益，未复刻 iOS 波形（K90 的 PMIC DIRECT_PLAY 正弦/刹车/载波算法不适用于 AW8697）；
- 未用原厂 `aw8697_haptic.bin` / `aw8697_rtp_1.bin` 波形与 DTS `aw8697_vib_*`（bst_vol 0x0e、f0_pre 0x6a4 等）；
- 未做 F0 校准、电池电压补偿与 RTP 模式（需原厂驱动寄存器表补证）。

## 产物

- `out/mach.development.onyx-diag30` sha256 `e4b90ac1d2d21b3d7b1030fda8b970a229b052d123c1bf0ca78b703ebc3242d0`
- `out/boot-ios26-onyx-diag30.r54.img` sha256 `805096110e5e0fcea9cf5e6bf120a3154a117f1f4d147f1ba5bf37679ce5529a`
  （base diag29，同 cmdline 含 `aw_haptic=1`，无 `adreno8_tlbiva=0`）

## 上机判据（待验证）

1. 启动日志出现 `aw8697: /dev/annibale-haptic (48 kHz PCM) and /dev/onyx-haptic (gain byte) ready`；
2. 触发一次 iOS 系统反馈（如键盘/按钮触感）时出现 `stream play gain=N`，静默约 60 ms 后 `stream stop`；
3. 用户态 `audio_plugin_actuator` 不再打印 `(no /dev/annibale-haptic: not felt)`。
