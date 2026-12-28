#!/bin/bash
# Build the Metal driver (NativeMetal fork with the onyx / A825 changes), strip it,
# ad-hoc sign it, and assemble a loadable bundle.
#
# Usage:
#   tools/build-nativemetal.sh <native-metal-source> <output-bundle-dir> [template-bundle]
#
# The source tree must contain build-stage2-ios26-arm64e.sh (the fork's build entry).
# If a template bundle is given, its Info.plist / resources are reused; otherwise the
# bundle is created with just the binary and a minimal Info.plist.
set -euo pipefail

SRC=${1:?usage: build-nativemetal.sh <source> <out-bundle> [template-bundle]}
OUT=${2:?usage: build-nativemetal.sh <source> <out-bundle> [template-bundle]}
TPL=${3:-}
NAME=NativeAdrenoMetalV2

echo "[1/4] building in $SRC"
( cd "$SRC" && ./build-stage2-ios26-arm64e.sh )

BIN="$SRC/build-onyx-a825-ios26-arm64e/$NAME.dylib"
[ -f "$BIN" ] || { echo "missing $BIN" >&2; exit 1; }

echo "[2/4] assembling bundle at $OUT"
rm -rf "$OUT"
if [ -n "$TPL" ] && [ -d "$TPL" ]; then
    cp -R "$TPL" "$OUT"
else
    mkdir -p "$OUT"
    cat > "$OUT/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>$NAME</string>
<key>CFBundleIdentifier</key><string>org.onyx.nativemetal</string>
<key>CFBundleName</key><string>$NAME</string>
<key>CFBundlePackageType</key><string>BNDL</string>
</dict></plist>
PLIST
fi
cp "$BIN" "$OUT/$NAME"
chmod +x "$OUT/$NAME"

echo "[3/4] strip + ad-hoc sign"
xcrun strip -x "$OUT/$NAME"
rm -rf "$OUT/_CodeSignature"
xcrun codesign -f -s - "$OUT"
xcrun codesign --verify --strict "$OUT"

echo "[4/4] done"
ls -l "$OUT/$NAME"
shasum -a 256 "$OUT/$NAME"
