#!/bin/bash
# onyx (Redmi Turbo 4 Pro / SM8735 / tuna) Android A-slot hardware survey.
# Run on macOS/Linux with adb connected to the *Android* system (A slot, rooted).
# iOS/XNU has no sysfs/procfs/kgsl; on iOS use CDC boot log + ioreg instead.
set -u
ADB=${ADB:-/Users/ht/android-tools/platform-tools/adb}
OUT=${OUT:-out/hardware-survey/$(date +%Y%m%d-%H%M%S)}
mkdir -p "$OUT"
say() { printf '[survey] %s\n' "$*" >&2; }

if ! "$ADB" get-state >/dev/null 2>&1; then
  echo "ERROR: adb device not found. Boot Android A slot and connect USB." >&2
  exit 1
fi
ROOT=0
if "$ADB" shell 'id -u' 2>/dev/null | tr -d '\r' | grep -qx 0; then ROOT=1; fi
run() { # run a shell command as root when available, capture to file
  local name=$1; shift
  local cmd="$*"
  if [ "$ROOT" = 1 ]; then "$ADB" shell "$cmd" >"$OUT/$name" 2>&1
  else "$ADB" shell "su -c '$cmd'" >"$OUT/$name" 2>&1 || "$ADB" shell "$cmd" >"$OUT/$name" 2>&1; fi
}
copy() { # copy a device file/dir listing
  local name=$1 path=$2
  if [ "$ROOT" = 1 ]; then "$ADB" exec-out "cat $path" >"$OUT/$name" 2>/dev/null
  else "$ADB" exec-out "su -c 'cat $path'" >"$OUT/$name" 2>/dev/null; fi
}

say "A. CPU"
run 01_cpu_online.txt 'cat /sys/devices/system/cpu/online; cat /sys/devices/system/cpu/possible; cat /sys/devices/system/cpu/present'
run 01_cpu_cpuinfo.txt 'cat /proc/cpuinfo'
run 01_cpu_cpufreq.txt 'for c in /sys/devices/system/cpu/cpu[0-9]*; do echo "== $c"; cat $c/cpufreq/cpuinfo_min_freq $c/cpufreq/cpuinfo_max_freq $c/cpufreq/scaling_available_frequencies $c/cpufreq/related_cpus 2>/dev/null; done'
run 01_cpu_idle.txt 'for s in /sys/devices/system/cpu/cpu0/cpuidle/state*; do echo "== $s"; cat $s/name $s/desc $s/exit_latency $s/power $s/usage 2>/dev/null; done; dmesg | grep -iE "psci|idle|cpu.*part|midr" | tail -100'

say "B. Memory"
run 02_meminfo.txt 'cat /proc/meminfo'
run 02_memory_log.txt 'dmesg | grep -iE "memory|memblock|reserved|cma|carveout" | head -300'
run 02_memmap.txt 'for f in /sys/firmware/memmap/*; do echo -n "$f "; cat $f/start $f/end $f/type 2>/dev/null | tr "\n" " "; echo; done'
run 02_iomem.txt 'cat /proc/iomem'
run 02_memblock.txt 'cat /sys/kernel/debug/memblock/memory 2>/dev/null; echo ---reserved; cat /sys/kernel/debug/memblock/reserved 2>/dev/null'
run 02_cmdline.txt 'cat /proc/cmdline'
run 02_bootargs_dt.txt 'cat /proc/device-tree/chosen/bootargs 2>/dev/null; echo; cat /proc/device-tree/memory/reg 2>/dev/null | xxd | head'

say "C. Storage (UFS)"
run 03_block_devices.txt 'ls -l /dev/block/by-name 2>/dev/null; cat /proc/partitions; lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT 2>/dev/null'
run 03_ufs_sysfs.txt 'for f in /sys/block/sd*/device/{model,vendor,rev,type,queue/logical_block_size,queue/physical_block_size,size} /sys/devices/platform/soc/*ufshc*/{ufs_version,dev_desc,model,manufacturer_name,health_descriptor,capabilities,clk_gating_state} /sys/class/ufs/ufshci*/{ufs_version,capabilities} 2>/dev/null; do [ -e "$f" ] && { echo "== $f"; cat "$f"; echo; }; done'
run 03_ufs_debug.txt 'find /sys/kernel/debug -maxdepth 3 -iname "*ufs*" -o -iname "*scsi*" 2>/dev/null | head -50'

say "D. GPU (Adreno 825)"
run 04_gpu_log.txt 'dmesg | grep -iE "adreno|kgsl|gen8|zap|gmu|firmware" | head -300'
run 04_kgsl_nodes.txt 'for f in /sys/class/kgsl/kgsl-3d0/{gpu_model,gpu_id,gpu_clock,gpu_count,mem,power/hw_thermal,devfreq/cur_freq,devfreq/available_frequencies,devfreq/governor}; do [ -e "$f" ] && { echo "== $f"; cat "$f"; echo; }; done; echo ---tree; find /sys/class/kgsl/kgsl-3d0 -maxdepth 3 2>/dev/null | sort'
run 04_gpu_firmware_list.txt 'ls -l /vendor/firmware /odm/firmware /vendor/firmware_mnt/image 2>/dev/null | grep -iE "gen8|zap|gmu|sqe|aqe|vpu35|adreno"'

say "E. Display / Touch / Sensors"
run 05_drm.txt 'for c in /sys/class/drm/card*; do echo "== $c"; for f in status enabled modes mode dpms; do [ -e "$c/$f" ] && { echo -n "$f: "; cat "$c/$f"; }; done; done; cat /sys/class/graphics/fb0/virtual_size /sys/class/graphics/fb0/bits_per_pixel 2>/dev/null'
run 05_panel_display.txt 'dumpsys display 2>/dev/null | grep -iE "mDisplayId|real |fps|refresh|mode|density" | head -80'
run 05_input_devices.txt 'cat /proc/bus/input/devices'
run 05_getevent.txt 'for e in /dev/input/event*; do getevent -lp $e 2>/dev/null; done | head -400'
run 05_sensors_i2c.txt 'for d in /sys/bus/i2c/devices/*; do echo "== $d"; cat $d/name 2>/dev/null; cat $d/of_node/compatible 2>/dev/null | tr "\0" " "; echo; done'
run 05_sensors_iio.txt 'for d in /sys/bus/iio/devices/iio:device*; do echo "== $d"; cat $d/name 2>/dev/null; ls $d 2>/dev/null | tr "\n" " "; echo; done'

say "F. Wireless / modem / power"
run 06_wifi_bt.txt 'dmesg | grep -iE "wcn|cnss|wlan|wifi|bluetooth|hmt|btfirmware|qcom,pcie|pcie" | head -300'
run 06_firmware_radio.txt 'find /vendor/firmware /odm/firmware -maxdepth 3 2>/dev/null | grep -iE "wcn|wpss|amss|modem|hmt|bdwlan|regdb|phy_ucode|vpu" | sort'
run 06_power.txt 'for p in /sys/class/power_supply/*; do echo "== $p"; cat $p/type $p/status $p/capacity $p/voltage_now $p/current_now $p/charge_full $p/charge_full_design 2>/dev/null; done; dmesg | grep -iE "pmic|pm8550|pm8010|charger|battery|usb" | head -200'

say "G. DTB"
copy onyx.fdt /sys/firmware/fdt
if [ -s "$OUT/onyx.fdt" ]; then
  if command -v dtc >/dev/null 2>&1; then dtc -I dtb -O dts -o "$OUT/onyx.dts" "$OUT/onyx.fdt" 2>"$OUT/dtc.err" || true; fi
  python3 tools/onyx_dtb_classify.py --dts "$OUT/onyx.dts" --out "$OUT/onyx_compatibles.md" 2>/dev/null || true
fi
say "done: $OUT"
