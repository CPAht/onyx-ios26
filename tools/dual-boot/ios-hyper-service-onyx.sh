#!/system/bin/sh
# ios-hyper-service-onyx.sh (2026-12-30): after HyperOS has started on slot a, make slot b
# (the ios-hyper boot menu) active again so the next power-on shows the menu.
#
# KernelSU runs scripts in /data/adb/service.d at every Android start.  Without this file, choosing
# "Boot into HyperOS" in the menu (which switches boot to slot a) leaves Android as the permanent
# boot target until someone runs fastboot --set-active=b again.
#
# Plain HyperOS: touch /data/adb/ios-hyper.off (next boot does not arm slot b).
S=android.hardware.boot.IBootControl/default
LOG=/data/adb/ios-hyper.log
(
	until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done
	sleep 8
	[ -e /data/adb/ios-hyper.off ] && exit 0
	# only arm when boot_b really holds the ios-hyper image (IOSHBOOT bundle at 8 MiB)
	MAGIC=$(dd if=/dev/block/by-name/boot_b bs=1M skip=8 count=1 2>/dev/null | head -c 8)
	[ "$MAGIC" = IOSHBOOT ] || exit 0
	service call $S 9 i32 1 >/dev/null 2>&1
	sleep 1
	ACTIVE=$(service call $S 1 2>/dev/null | tr -d '\n')
	echo "$(date) armed slot b: $ACTIVE" >> $LOG
) &