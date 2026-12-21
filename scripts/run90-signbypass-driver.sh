#!/bin/bash
# RAM-only diagnostic run 90: SINGLE-VARIABLE change vs run89.
# ONLY change: add 3 signature-bypass boot-args to cmdline.
#   amfi_get_out_of_my_way=1 cs_enforcement_disable=1 validation_disables=0x20000
# Rationale: run89 panic = userspace panic "unexpected exec of non-platform binary:
#   ContextService.xpc (com.apple.siri.context.service)" -> AMFI platform-binary gate.
# Sampling extended to 15/35/55/80/110s to capture post-panic-bypass state.
# Sampling affects observation only, not kernel behavior -> attribution unaffected.
# No fastboot flash, no GPT switch, no physical UFS write, no kernel rebuild.
# Uses exact run88 artifacts (hashes pinned below). All else identical to run89.
set -u
D=/Users/ht/WorkBuddy/2026-12-15-15-38-58/turbo4pro-port/onyx/ramonly-run88
W=/Users/ht/WorkBuddy/2026-12-15-15-38-58/uboot-work/hakios-xnu-kernel-main
ROOT=/Users/ht/Doubao/chats/2026-12-18/new-chat/ramdisk-work/root-ramvar-splitio-run84.apfs
LOG=$D/run90-driver.out
SCREEN=$D/run90-shots
mkdir -p "$SCREEN"
exec >"$LOG" 2>&1
printf 'run90 sign-bypass diag started %s\n' "$(date)"
sha_check() {
    expected="$1"; file="$2"
    actual=$(shasum -a 256 "$file" | awk '{print $1}')
    if [ "$actual" != "$expected" ]; then printf 'hash mismatch: %s (got %s)\n' "$file" "$actual"; exit 22; fi
    printf 'hash ok: %s\n' "$file"
}
sha_check 8690db6e85fa4888fcb02cb51337d897721f271664ee264af26191d3bee6f222 "$D/xnuloader/loader.efi"
sha_check 767e0fea7988dcabe0f8d2742c3c3d9ad1578a78e3945e1131dc29379d6f3264 "$D/hakios-kernel"
sha_check 1a534c79bc9a30814b86187146c86a0b2d6ff6696cf3070f3ce4ae660a5635f4 "$D/onyx-run88-usb.img"
sha_check 4ab0bf84e0aa9390bb27b7b6d58ceec2b6ed8834f0dec72b08c918967d9f1c4b "$ROOT"
PT="$W/tools/macos-bin/platform-tools"
if [ "$("$D/xl" state)" != android ]; then printf 'device not in Android, stopping\n'; exit 23; fi
if [ "$("$PT/adb" shell getprop ro.product.device | tr -d '\r')" != onyx ]; then printf 'wrong device\n'; exit 24; fi
if [ "$("$PT/adb" shell getprop ro.build.version.incremental | tr -d '\r')" != OS4.0.4.0.XOLCNXM ]; then printf 'OS changed, stopping\n'; exit 25; fi
if [ "$("$PT/adb" shell getprop ro.boot.slot_suffix | tr -d '\r')" != _a ]; then printf 'slot changed, stopping\n'; exit 26; fi
level=$("$PT/adb" shell dumpsys battery | awk '/level:/ {print $2;exit}')
if [ -z "$level" ] || [ "$level" -lt 30 ]; then printf 'battery %s <30, stopping (let it charge)\n' "$level"; exit 27; fi
printf 'battery ok: %s%%\n' "$level"
if ! "$W/tools/macos-bin/flock" -n /tmp/darwin-hakios-phone.run true; then printf 'another run holds phone lock\n'; exit 28; fi
cd "$D" || exit 29
export XL_FIRMWARE=u-boot DEVICE=onyx
printf 'enter RAM loader at %s\n' "$(date)"
./xl enter
rc=$?; printf 'enter rc=%s state=%s\n' "$rc" "$(./xl state)"
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
if [ "$(./xl state)" != loader ]; then exit 30; fi
./xl ramdisk "$W/userland/flashboot-ufs.apfs"
rc=$?; printf 'ramdisk bootstrap rc=%s\n' "$rc"
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
export XL_RAMDISK="$ROOT"
# run89 cmdline verbatim + 3 signature-bypass args appended at the end (only change).
export XL_CMDLINE='rd=md0 rootdev=md0 root_apfs=ufs_darwin usertrap=1 ufs=2 ufs_native=1 bootcpu=7 cpus=1 cpufreq=1 touchscreen=0 buttons=1 autounlock=1 annibale_speaker=0 adreno8=0 onyx_persona=0 launchd_unsecure_cache=1 annibale_env=SpringBoard:RWA_SOFTWARE=1,backboardd:RWA_SOFTWARE=1 fb_rows=0 touch_lat=1 fb_src_tl=1 rec_start=0 rec_secs=250 rec_ring=1 rec_mb=96 rec_step=6 surfprobe=1 amfi_get_out_of_my_way=1 cs_enforcement_disable=1 validation_disables=0x20000'
export XL_SECS=360 XL_FOLLOW=3 XL_FOLLOW_KEEP=1
# Sampling 15/35/55 (inside run89 window) + 80/110 (post-bypass: capture if it lives longer).
(
    last=0
    for second in 15 35 55 80 110; do
        sleep "$((second - last))"
        last=$second
        if [ "$(./xl state)" = loader ]; then
            ./xl screenshot "$SCREEN/t${second}.png" || printf 'snapshot t+%s failed\n' "$second"
            ./xl log > "$D/run90-log-t${second}.txt" 2>&1 || printf 'log t+%s failed\n' "$second"
            printf 'captured screenshot+log at t+%s\n' "$second"
        else
            printf 'snapshot t+%s skipped (state=%s)\n' "$second" "$(./xl state)"
        fi
    done
) > "$D/run90-capture.out" 2>&1 & cap_pid=$!
printf 'run kernel at %s\n' "$(date)"
./xl run
rc=$?; printf 'run rc=%s state=%s at %s\n' "$rc" "$(./xl state)" "$(date)"
kill "$cap_pid" 2>/dev/null || :
wait "$cap_pid" 2>/dev/null || :
if [ "$(./xl state)" = loader ]; then
    ./xl screenshot "$SCREEN/after-run.png"
    printf 'after-run snapshot rc=%s\n' "$?"
    XL_REC_KEEP=1 ./xl recording "$D/run90-recording.mp4"
    printf 'recording rc=%s\n' "$?"
    ./xl reboot
    printf 'reboot rc=%s\n' "$?"
fi
printf 'final state=%s\n' "$(./xl state)"
exit "$rc"
