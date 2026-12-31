<div align="center">

[简体中文](README.md) · **English**

# Native iOS 26 on Redmi Turbo 4 Pro

**`onyx-ios26` · XNU 12377.121.6 + stock iOS 26.6.2 (23G90)**

Porting [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel) (XNU + unmodified iOS userland) to the **Redmi Turbo 4 Pro / POCO F7（Snapdragon 8s Gen 4 / SM8735, codename `onyx`)**, keeping Android in its original slot.

![status](https://img.shields.io/badge/status-bring--up-orange) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) ![kernel](https://img.shields.io/badge/XNU-12377.121.6-blue) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Status](#1-status-2026-12-31) · [Support matrix](#2-support-matrix) · [Reproduce on your device](#3-reproduce-on-your-device) · [FAQ](#4-faq) · [How it works](#5-how-it-works) · [Development](#6-development) · [Disclaimer](#7-disclaimer)

</div>

> **This is not a daily-driver yet.** What works today: the Touch ID diagnostic image on top of the v7-touch2 baseline is written to slot-B `boot_b`, the phone shows the dual-boot menu and boots iOS 26, SpringBoard runs, icons and wallpaper render, the BootUI overlay dismisses normally, Metal command buffers complete, touch events keep reporting, and the SIM card is shown in the system. Settings now shows "Touch ID & Passcode" and "Add Fingerprint…", and Touch ID has reached the KeyMint Gatekeeper enroll handler, but tapping it still fails immediately with status `-30`. **Wi‑Fi toggles on/off but finds no networks and cannot connect, Bluetooth cannot be turned on, fingerprint enrollment/templates/unlock are not working yet, and app usability, audio, camera and sensors are still unverified.** Slot-A Android is untouched and iOS lives in slot B; rollback is restoring `boot_b-current-backup.img`.

## 1. Status (2026-12-31)

The dual-boot boot chain now works on the real device (v7-touch2 baseline boots into iOS); as of 12-31 the main line is Touch ID adaptation and KeyMint Gatekeeper enroll diagnosis, while the wireless issues remain open:

- **Dual-boot menu works**: the v7-touch2 baseline (SHA-256 `4d4a82d0…`) was written to `boot_b` and slot `b` made active; the phone shows a Mi8-style menu (Android / iOS / Advanced) and boots iOS. Fixes include: active slot still on `_a`, the loader missing `PAYLOAD_BASE=0xA8000000` (causing `no XNUP payload`), menu touch calibration giving up after reading 12 frames, and tapping a card launching directly. After HyperOS boots, a root script re-arms slot `b` 8 seconds later; see [`tools/dual-boot/ios-hyper-service-onyx.sh`](tools/dual-boot/ios-hyper-service-onyx.sh).
- **Currently flashed image**: `out-v18-gkdiag/boot-ios-avb.img` (100,663,296 B, SHA-256 `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80`) was written to `boot_b` on 2026-12-31 13:25 and verified by read-back; **v18's real-device result is still pending (unverified)**. v18 only adds QTEE SFS listener / enroll diagnostics and does not change logic. The last version with a definitive failure result is v17: `[ui2] gd=10 ist=7/0 en=21/100 k=-30/1016/3 hm=0 g=-30`, proving it reaches KeyMint Gatekeeper enroll handler `0x5758` and gets `-30`.
- **Touch ID progress**: the QTEE compatibility layer, Goodix optical FOD kernel driver (`/dev/xiaomi-fp`, `/dev/onyx-fp`), Goodix `1000/1001/1002` commands, KeyMint 3 HMAC sharing (device `hm=0`), independent uid=501 Gatekeeper and pre/post-enroll flow, and `libBKDM1.dylib` / `libhakios-fod.dylib` userland injection are in place. Settings titles show "Touch ID & Passcode", and the secondary page has "Add Fingerprint…". **Tapping "Add Fingerprint…" still fails immediately**, no template has been created, and verify/unlock has not run. The failure has been narrowed to `gk_get_user_data_uid` → `gk_storage_init` → `gk_is_sfs_file_present` / `qsee_get_uptime` / `getDerivedKey(3)`; the leading suspect is that the FS listener returns POSIX `ENOENT=2` while the TA only enters its create branch when `qsee_sfs_error(0)==4`. See [current status and Touch ID v8–v18](docs/progress/2026-12-31-touchid-v8-v18-status.md) and [KeyMint Gatekeeper enroll path](docs/analysis/2026-12-31-onyx-keymint-gatekeeper-enroll-path.md).
- **Wi‑Fi status**: `wlfw.o` is linked into the kernel; the toggle works and `en0` exists, but no networks appear and connections fail. The old log only shows `wifi: the radio is being brought up` and `apple80211 ... error 6 / REFUSED 102`, and it predates v7; a fresh `IOSHLOG2` with `wifi_loud=1` is still needed to locate the stuck step in `whole_thread`.
- **Bluetooth status**: cannot be enabled in the system; the old log stops after `sending /fw/ornbtfw10.tlv ... 506 segments`. Static review found a deadline bug in `receive_event()` and the download-mode-3 last-segment wait semantics; the fix is not landed yet.
- **SIM is shown** (user feedback); calls/data/SMS are unverified.
- **GPU/display baseline**: after the zero-address unmap fix, `diag35` / `diag36g` PASS (`BO_FAIL=0`, `wrc=0`); the current v7/v18 images keep that baseline. Full record: [persistent dual-boot, v7 and peripheral status](docs/progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md).

In one sentence: **the dual-boot menu now persistently boots iOS and Touch ID has reached KeyMint Gatekeeper enroll (v17 returns `-30`, v18 diagnostic result pending), but fingerprint enrollment still fails; Wi‑Fi/Bluetooth are still broken. Next is reading the v18 result to locate `-30`, then capturing fresh logs for Wi‑Fi/Bluetooth.**

## 2. Support matrix

✅ works　🟡 partial / unverified　❌ not ported

| Status | Item | Notes |
| :---: | --- | --- |
| ✅ | Boot chain | Android fastboot → `boot.img` (`ANDROID!` v1 with an `XNUP` payload) → Mu-Silicium UEFI → `xnuloader` → XNU |
| ✅ | OS version | userland from the iPhone18,2 iOS 26.6.2 (23G90) restore image; kernel XNU 12377.121.6 |
| 🟡 | Root filesystem | read-only APFS system volume mounts and SpringBoard runs; `/private/var` write path unverified |
| 🟡 | Partitions | `darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB created, only RAM-only tested |
| 🟡 | Persistent boot / dual-boot menu | v7-touch2 baseline written to `boot_b`, menu boots Android/iOS on device; root script re-arms slot `b` after HyperOS; menu touch taps not separately logged yet |
| 🟡 | Applications | texture allocation failure cleared in `diag19`/`diag20`; third-party app launch and stability unverified |
| 🟡 | Display | panel lit, desktop visible, 120 Hz panel mode; BootUI overlay dismissed normally in `diag19`/`diag20` |
| 🟡 | GPU (Adreno 825) | zero-address unmap fix: `diag35`/`diag36g` PASS (`BO_FAIL=0`, `wrc=0`, BootUI first-boot done); occasional SMMU `fsr=0x8` not attributed, `NO_RANGE` is a conflict, not exhaustion |
| 🟡 | Touch | `[TouchEvents]` and `tl: split` keep outputting; multi-touch, gestures and long-press not accepted |
| 🟡 | Brightness / torch | B2 backlight range (`0x0f`–`0x3fff`, init `0x4cc`) and torch 300 mA/5 mA truth in patches; `dcs:` 0 lines, runtime acceptance not obtained |
| 🟡 | Audio and haptics | B3 AW8697 driver and 48 kHz stream contract landed; iOS `addr_w 0xb4` NACK (Android `5-005a` is normal), power/waveform evidence pending |
| 🟡 | Wi-Fi | `wlfw.o` linked into kernel; toggle works and `en0` exists, but no scan results / no connection — not fixed; needs fresh v7 `IOSHLOG2` |
| 🟡 | Bluetooth | cannot be enabled; old log stops after `ornbtfw10.tlv` 506 segments; `receive_event` deadline and mode-3 last-segment wait issues located, fix not landed |
| 🟡 | Cellular / baseband | SIM shown in the system (user feedback); calls/data/SMS unverified |
| 🟡 | Camera | B8 QTI Chromatix/sensormodule register truth captured; driver not ported |
| 🟡 | Sensors (IMU / ALS / proximity) | B4 four-chip driver `annibale_sensors_onyx.c` compiled; `sensors_onyx=1` arm is 0 bytes and unverified |
| 🟡 | Fingerprint (Goodix optical FOD) | QTEE compatibility layer, `/dev/xiaomi-fp`/`/dev/onyx-fp`, Goodix commands and KeyMint HMAC sharing landed (`hm=0`); Settings shows "Touch ID & Passcode" and "Add Fingerprint…". v17 reached KeyMint Gatekeeper enroll handler `0x5758` but got `-30`; **no successful enrollment, template or unlock yet**; v18 diagnostic image flashed, pending test |
| 🟡 | USB | USBCDC debug serial and SXNU1 control channel work (`qcom-usb-debug=1` / `qcom-usb-control=1`); `usbmux` and native USB device mode not done |

## 3. Reproduce on your device

Same model (`onyx` / POCO F7) can reuse the chain directly; other models require replacing the hardware truth first. See the [user guide](docs/user-guide.md).

- **Phone**: bootloader unlocked and rooted (Magisk / KernelSU); at least 16 GiB free in `/data` plus the data-volume size you choose; never touch slot-A Android.
- **Computer**: macOS with Xcode command line tools, Python 3.10+, `adb` and `fastboot`. No Docker, no full Xcode IDE.
- **Flow**: decrypt the iPhone18,2 IPSW locally → build `system26.apfs` → compose `boot-ios.img` with your own device tree and firmware → **verify with RAM-only `fastboot boot`** → only then follow the [dual-boot manual](docs/plan/dual-boot-setup.md).

## 4. FAQ

- **Is it usable?** No. It reaches the desktop and shows the SIM, but apps do not open, Wi‑Fi finds no networks, Bluetooth cannot be enabled, and audio, camera and fingerprint are not ready.
- **Can it brick Android?** The current Touch ID rounds (v18 and the v7-touch2 baseline) are written only to slot-B `boot_b`; slot-A Android is untouched. Choosing Android in the menu boots the original system, and after HyperOS boots a script re-arms slot B. Restore `boot_b-current-backup.img` to roll back; partition writes touch only `darwin*` and `boot_b`.
- **Why no IPSW, firmware or ready-made images?** Apple system files and vendor firmware are not redistributed; the repository carries scripts, patches, log findings and checksums only.
- **Why `diagN`?** Those are bring-up diagnostic rounds. `diag12pad` is the first baseline that reaches the desktop; every later `diagN` changes one thing and keeps its log.
- **Why is K90 so much further along?** K90 (SM8750 / Adreno 830) has a mature upstream port and two years of work. onyx is SM8735 / Adreno 825 — a different A8XX descriptor generation — so descriptor layout, kernel page size and GMU firmware all had to be re-derived.

## 5. How it works

Host-side scripts decrypt the official iPhone18,2 IPSW locally and lay the iOS 26.6.2 userland into an APFS system volume, then pack the device tree, GPU firmware, a compiled XNU, `xnuloader` and UEFI into an Android boot image (`ANDROID!` plus a custom `XNUP` payload) which is booted from memory with `fastboot boot`.

The vendor LK bootloader is untouched and Android stays in slot A. The target shape is: LK boots Mu-Silicium UEFI and `xnuloader` from slot B, the boot menu enters this XNU, the `darwin` partition at the end of UFS LUN 0 is mounted read-only, `darwin_var` becomes `/private/var`, and `darwin_nvram` stores NVRAM and panic logs. See the [architecture overview](docs/plan/architecture.md).

## 6. Development

Building the kernel, userland and boot image needs macOS with Xcode command line tools; see the [development guide](docs/development.md).

- **Docs index**: [docs/README.md](docs/README.md).
- **`tools/`**: `repack_boot.py`, `capture_boot.py`, `apfs_inject.py`, `build-nativemetal.sh`, `survey/`, `dual-boot/ios-hyper-service-onyx.sh`.
- **`patches/`**: `legacy-uefi/` for the early RAM-only UEFI/kernel patches, `kernel/` for the 23-commit `onyx-port` series relative to the K90 baseline.

| Repository | Content | Branch |
|---|---|---|
| [CPAht/onyx-ios26](https://github.com/CPAht/onyx-ios26) | this repo: docs, scripts, patches, checksums | `main` |
| [UniXNU/NativeMetal](https://github.com/UniXNU/NativeMetal) | Metal driver upstream, adapted here for A825 / iOS 26 | local `onyx-a825-ios26` |
| [iola1999/hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | K90 v0.3.9, the main reference implementation | `main` |
| [oosexgang/hackios-xnu-kernel](https://github.com/oosexgang/hackios-xnu-kernel) | HackiOS kernel and loader upstream | `main` |
| [Project-Silicium](https://github.com/Project-Silicium) | Mu-Silicium UEFI | — |

There are **no separate public kernel and userland repositories yet**; kernel work lives on a local `onyx-port` branch and is exported under `patches/kernel/`. The K90-style layout with submodules will follow once those trees are cleaned up — see [roadmap §4](docs/plan/2026-12-28-roadmap.md#4-仓库形态演进).

Original scripts and documents in this top-level repository are MIT licensed.

## 7. Disclaimer

<details>

<summary>By downloading, building, flashing or using this project you agree to the following (click to expand)</summary>

- The project is in a bring-up stage and is provided as-is, without warranty of any kind.
- Unlocking the bootloader, editing the GPT and flashing third-party boot images are risky and may cause data loss, a non-booting device or warranty issues; back up first and assess the risk yourself.
- The authors and contributors are not liable for any direct or indirect damage caused by using or misusing the project or its scripts.
- This project is not affiliated with Apple Inc., Xiaomi / Redmi or Qualcomm. No iOS system files or vendor firmware are redistributed here.

</details>