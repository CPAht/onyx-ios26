<div align="center">

[简体中文](README.md) · **English**

# Native iOS 26 on Redmi Turbo 4 Pro

**`onyx-ios26` · XNU 12377.121.6 + stock iOS 26.6.2 (23G90)**

Porting [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel) (XNU + unmodified iOS userland) to the **Redmi Turbo 4 Pro / POCO F7（Snapdragon 8s Gen 4 / SM8735, codename `onyx`)**, keeping Android in its original slot.

[![status](https://img.shields.io/badge/status-bring--up-orange)]() ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) ![kernel](https://img.shields.io/badge/XNU-12377.121.6-blue) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Status](#1-status) · [Support matrix](#2-support-matrix) · [Reproduce on your device](#3-reproduce-on-your-device) · [FAQ](#4-faq) · [How it works](#5-how-it-works) · [Development](#6-development) · [Disclaimer](#7-disclaimer)

</div>

> **This is not a daily-driver yet.** What works today: booting iOS 26 on the real device through Android fastboot, SpringBoard running, home screen icons and wallpaper rendered, and every Metal command buffer completing. **Opening an app still gives a white card and a hang**, the BootUI overlay has not been dismissed, and Wi-Fi, audio, baseband, camera and sensors are not ported. All device testing is **RAM-only `fastboot boot`** — nothing is written to partitions, and a reboot returns to Android.

## 1. Status

As of 2026-12-28 the `diag17` image is built but **not yet tested on device** (the phone was not attached at the time).

- **Reaches the home screen**: `launchd` → `SpringBoard`, icons / Dock / wallpaper rendered.
- **First Metal frames work**: on `diag16` every fence from pid 35 / 27 / 228 returned `wrc=0`, with no runtime SMMU fault and no `wait_timeout`; SpringBoard's real draws completed frame after frame.
- **Five root causes closed**: GPU RSC base address, GMU firmware alias and speed bin, A8XX texture/sampler descriptor layout, LRZ base register, and the kernel 16 KB page vs. userspace 4 KB BO alignment conflict.
- **`diag17` batch fix**: every BO size/IOVA alignment path in `backend-xnu-adreno` now uses the runtime kernel page size (16 KB on onyx) instead of a hard-coded 4 KB, and the `DRAW-SKIP` debug gate (only the first draw per command buffer) is removed. Compile, sign, APFS injection and image packing all verified offline.
- **K90 v0.3.9 reverse engineering**: [`docs/analysis/2026-12-28-k90-v039-codebase-review.md`](docs/analysis/2026-12-28-k90-v039-codebase-review.md) walks all six K90 repositories and produces a three-tier portability matrix (usable as-is / usable after replacing hardware truth / not usable).
- **Test loop**: one command runs `adb reboot bootloader` → `fastboot boot` → capture of the USBCDC kernel log.

In one sentence: **what is left for "apps open" is the texture path and dismissing BootUI, not a GPU bring-up from scratch.**

## 2. Support matrix

✅ works　🟡 partial / unverified　❌ not ported

| Status | Item | Notes |
| :---: | --- | --- |
| ✅ | Boot chain | Android fastboot → `boot.img` (`ANDROID!` v1 with an `XNUP` payload) → Mu-Silicium UEFI → `xnuloader` → XNU |
| ✅ | OS version | userland from the iPhone18,2 iOS 26.6.2 (23G90) restore image; kernel XNU 12377.121.6 |
| 🟡 | Root filesystem | read-only APFS system volume mounts and SpringBoard runs; `/private/var` write path unverified |
| 🟡 | Partitions | `darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB created, only RAM-only tested |
| ❌ | Persistent boot | slot-B boot and a boot menu are not done |
| ❌ | Running apps | app launch shows a white card then hangs |
| 🟡 | Display | panel lit, desktop visible, 120 Hz mode; BootUI overlay still present |
| 🟡 | GPU (Adreno 825) | fences all complete; texture BO_MAP rejected by the kernel with `kIOReturnBadArgument`, fixed in `diag17`, not yet tested |
| 🟡 | Touch | works in BootUI and for taps; multi-touch / gestures unverified |
| ❌ | Brightness / True Tone / torch | not ported |
| ❌ | Audio and haptics | not ported |
| ❌ | Wi-Fi (WCN7750), Bluetooth, cellular, camera, sensors | not ported |
| 🟡 | USB | USBCDC debug serial works (`qcom-usb-debug=1`); `usbmux` and native USB device mode are not implemented |

## 3. Reproduce on your device

Same model (`onyx` / POCO F7) can reuse the chain directly; other models require replacing the hardware truth first. See the [user guide](docs/user-guide.md).

- **Phone**: bootloader unlocked and rooted (Magisk / KernelSU); at least 16 GiB free in `/data` plus the data-volume size you choose; never touch slot-A Android.
- **Computer**: macOS with Xcode command line tools, Python 3.10+, `adb` and `fastboot`. No Docker, no full Xcode IDE.
- **Flow**: decrypt the iPhone18,2 IPSW locally → build `system26.apfs` → compose `boot-ios.img` with your own device tree and firmware → **verify with RAM-only `fastboot boot`** → only then follow the [dual-boot manual](docs/plan/dual-boot-setup.md).

## 4. FAQ

- **Is it usable?** No. The desktop renders, apps do not open, there is no Wi-Fi or audio.
- **Can it brick Android?** Current testing is RAM-only; `fastboot boot` loads the image into memory and a reboot returns to Android. Partition writes happen only in the explicit dual-boot steps, and only on `darwin*` partitions.
- **Why no IPSW, firmware or ready-made images?** Apple system files and vendor firmware are not redistributed; the repository carries scripts, patches, log findings and checksums only.
- **Why `diagN`?** Those are bring-up diagnostic rounds. `diag12pad` is the first baseline that reaches the desktop; every later `diagN` changes one thing and keeps its log.
- **Why is K90 so much further along?** K90 (SM8750 / Adreno 830) has a mature upstream port and two years of work. onyx is SM8735 / Adreno 825 — a different A8XX descriptor generation — so descriptor layout, kernel page size and GMU firmware all had to be re-derived.

## 5. How it works

Host-side scripts decrypt the official iPhone18,2 IPSW locally and lay the iOS 26.6.2 userland into an APFS system volume, then pack the device tree, GPU firmware, a compiled XNU, `xnuloader` and UEFI into an Android boot image (`ANDROID!` plus a custom `XNUP` payload) which is booted from memory with `fastboot boot`.

The vendor LK bootloader is untouched and Android stays in slot A. The target shape is: LK boots Mu-Silicium UEFI and `xnuloader` from slot B, the boot menu enters this XNU, the `darwin` partition at the end of UFS LUN 0 is mounted read-only, `darwin_var` becomes `/private/var`, and `darwin_nvram` stores NVRAM and panic logs. See the [architecture overview](docs/plan/architecture.md).

## 6. Development

Building the kernel, userland and boot image needs macOS with Xcode command line tools; see the [development guide](docs/development.md).

- **Docs index**: [docs/README.md](docs/README.md).
- **`tools/`**: `repack_boot.py`, `capture_boot.py`, `apfs_inject.py`, `build-nativemetal.sh`, `survey/`.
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