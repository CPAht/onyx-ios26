#!/bin/bash
# Assemble system26.apfs for iPhone18,2 / iOS 26.6.2 (23G90) from a locally extracted IPSW.
#
# This mirrors the K90 userland build's "system image" stage: hard-link the rootfs,
# mount cryptex + dyld shared cache, swap launchd for stage0, inject the hackios
# libraries, then pack with mkapfs.py.
#
# Override any of these with environment variables:
#   USERLAND   path to the userland working tree (contains obj/stage0 and sysroot/)
#   IOS        path to the extracted IPSW (contains rootfs/, cryptex/, system.manifest)
#   OUT        output directory
#   APFS_TOOLS path to the apfs tooling (mkapfs.py, check-image.sh); default: <USERLAND>/../tools/apfs
#
# The original script had these baked in as absolute paths; nothing else changed.
set -e
USERLAND=${USERLAND:-/path/to/hackios-xnu-userland/userland}
IOS=${IOS:-/path/to/ios26-iPhone18_2}
OUT=${OUT:-./out}
APFS_TOOLS=${APFS_TOOLS:-$(cd "$USERLAND/../tools/apfs" 2>/dev/null && pwd || echo /path/to/apfs-tools)}
# 绕过需要 iPhoneOS SDK 的注入库编译（本机无 SDK），用已编译的 obj/stage0 + 已提取的 cryptex。
set -e
CACHE="$IOS/23G90__iPhone18,2"
DSC=dyld_shared_cache_arm64e
V=26
U=$USERLAND
mkdir -p "$OUT"
cd "$U"

echo "[pre] 前置检查"
[ -f "$IOS/system.manifest" ] || { echo "no system.manifest" >&2; exit 1; }
[ -f "$CACHE/$DSC" ] || { echo "no dyld shared cache" >&2; exit 1; }
[ -f obj/stage0 ] || { echo "no obj/stage0" >&2; exit 1; }
[ -f "$IOS/full-system.py" ] || true
/usr/bin/python3 "$IOS/full-system.py" check "$IOS" || { echo "ios26 check failed" >&2; exit 1; }
echo "    OK"

echo "[1/7] 组装 sysroot (硬链接 rootfs 12G)"
rm -rf "$U/sysroot"
cp -al "$IOS/rootfs" sysroot
rm -rf "$U/sysroot"/System/Library/LaunchDaemons sysroot/System/Library/NanoLaunchDaemons \
    sysroot/System/Library/LaunchAngels sysroot/System/Library/xpc/launchd.plist
mkdir -p sysroot/System/Library/LaunchDaemons sysroot/annibale sysroot/sbin sysroot/System/Volumes/iOS
if [ -d sysroot/private/var/staged_system_apps ]; then
    mv sysroot/private/var/staged_system_apps/* sysroot/Applications/
    rm -rf sysroot/private/var
fi
echo "    sysroot: $(du -sh sysroot | cut -f1)"

echo "[2/7] 用 stage0 替换 sbin/launchd"
mv sysroot/sbin/launchd sysroot/sbin/launchd.ios
cp obj/stage0 sysroot/sbin/launchd
/usr/bin/codesign --force --sign - sysroot/sbin/launchd 2>/dev/null || codesign --force --sign - sysroot/sbin/launchd 2>/dev/null || true

echo "[3/7] 注入注入库（若 obj/ 有预编译）"
mkdir -p sysroot/annibale/lib
for l in libannibale.dylib libannibale-sb26.dylib libannibale-media.dylib libannibale-vt.dylib \
         libannibale-store.dylib libannibale-fairplay.dylib libannibale-app.dylib \
         libannibale-tweaks.dylib libannibalemetal.dylib libannibale-bb.dylib; do
    [ -f obj/$l ] && cp obj/$l sysroot/annibale/lib/ && echo "    + $l"
done

echo "[4/7] 挂 cryptex (OS + App) 和 dyld shared cache"
mkdir -p sysroot/System/Cryptexes
rm -rf "$U/sysroot"/System/Cryptexes/OS sysroot/System/Cryptexes/App
[ -d "$IOS/cryptex" ] && cp -al "$IOS/cryptex" sysroot/System/Cryptexes/OS
[ -d "$IOS/cryptex-app" ] && cp -al "$IOS/cryptex-app" sysroot/System/Cryptexes/App
D=sysroot/System/Cryptexes/OS/System/Library/Caches/com.apple.dyld
mkdir -p "$D"
for f in "$CACHE"/dyld_shared_cache_arm64*; do
    case "$f" in *.symbols) continue ;; esac
    ln -f "$f" "$D"/
done
echo "    sysroot+cryptex: $(du -sh sysroot | cut -f1)"

echo "[5/7] 删除 IDA 数据库等无关文件"
find sysroot -type f \( -name '*.i64' -o -name '*.idb' -o -name '*.id[0-2]' -o -name '*.nam' -o -name '*.til' \) -print -delete | head -5 || true

echo "[6/7] mkapfs.py 打包 system26.apfs (这一步最慢)"
/usr/bin/python3 "$APFS_TOOLS/mkapfs.py" -z -o $OUT/system26-iphone18,2.apfs "System=sysroot,manifest=$IOS/system.manifest" | tail -3

echo "[7/7] 校验 + 清理"
ls -lah "$OUT/system26-iphone18,2.apfs"
if [ -x "$APFS_TOOLS/check-image.sh" ]; then
    "$APFS_TOOLS/check-image.sh" "$OUT/system26-iphone18,2.apfs" "System=sysroot,manifest=$IOS/system.manifest" 2>&1 | tail -3 || true
fi
rm -rf "$U/sysroot"
echo "DONE: $OUT/system26-iphone18,2.apfs 已生成"
