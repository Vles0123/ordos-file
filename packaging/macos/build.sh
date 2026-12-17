#!/bin/bash
# Build the B application without changing a running service, its workspace or web/dist.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
OUT="${NEXUS_BUILD_DIR:-$ROOT/../mac-build}"
WEB="${NEXUS_WEB_DIR:-$ROOT/web/dist}"
PYTHON_BIN="${NEXUS_BUILD_PYTHON:-$OUT/.venv/bin/python}"
APP_NAME="脉络 Nexus 1.3.app"
ZIP_NAME="Nexus-1.3.1-macOS-arm64.zip"
if [[ "$(uname -s):$(uname -m)" != "Darwin:arm64" ]]; then
  echo "请使用配有 Xcode 命令行工具的 Apple 芯片 Mac。" >&2
  exit 1
fi
if [[ ! -x "$PYTHON_BIN" || "$OUT" != /* || "$PYTHON_BIN" != /* ]]; then
  echo "请为 1.3 版准备独立构建环境，并指定绝对构建目录和 Python 路径。" >&2
  exit 1
fi
for item in index.html mark.svg intake/invoice.pdf intake/delivery.png research/revisit.txt research/first-visit.csv research/visit-template.xlsx research/resources.json; do
  [[ -s "$WEB/$item" ]] || { echo "缺少前端文件 $item" >&2; exit 1; }
done
mkdir -p "$OUT"/{bin,logs,swift-cache,clang-cache,tmp,release.nosync}
OUT="$(cd "$OUT" && pwd)"
DEST="$OUT"
if [[ "${NEXUS_PREFLIGHT:-0}" == "1" ]]; then DEST="$OUT/preflight"; fi
mkdir -p "$DEST"
export NEXUS_BUILD_DIR="$OUT" NEXUS_BUILD_PYTHON="$PYTHON_BIN"
export TMPDIR="$OUT/release.nosync" CLANG_MODULE_CACHE_PATH="$OUT/clang-cache" SWIFT_MODULECACHE_PATH="$OUT/swift-cache"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH
# Use the per-user macOS temporary area while signing. Cloud file providers
# can re-apply FinderInfo to any file in a synced workspace between signing steps.
STAGE="$(mktemp -d "$(getconf DARWIN_USER_TEMP_DIR)/nexus-v13-sign.XXXXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
APP="$STAGE/$APP_NAME"
CONTENTS="$APP/Contents"
RESOURCES="$CONTENTS/Resources"
mkdir -p "$CONTENTS/MacOS" "$RESOURCES"
# Materialize a fresh license set in the independent build directory only.
"$PYTHON_BIN" -B "$ROOT/packaging/notices/generate.py" --output "$OUT/NOTICE"
"$PYTHON_BIN" -B "$ROOT/packaging/notices/generate.py" --output "$OUT/NOTICE" --check
bash "$HERE/freeze.sh"
/usr/bin/ditto --norsrc --noextattr "$OUT/python/NexusService" "$RESOURCES/Service"
/usr/bin/ditto --norsrc --noextattr "$WEB" "$RESOURCES/web"
/bin/cp -X "$HERE/Info.plist" "$CONTENTS/Info.plist"
/usr/bin/plutil -lint "$CONTENTS/Info.plist"
swift_flags=(-O -swift-version 5 -target arm64-apple-macosx13.0 -module-cache-path "$OUT/swift-cache" -framework AppKit)
xcrun swiftc -parse-as-library "${swift_flags[@]}" "$HERE/Launcher.swift" -o "$CONTENTS/MacOS/NexusLauncher"
xcrun swiftc "${swift_flags[@]}" "$HERE/Icon.swift" -o "$OUT/bin/IconBuilder"
"$OUT/bin/IconBuilder" "$RESOURCES/web/mark.svg" "$OUT/Nexus13.iconset"
/usr/bin/iconutil -c icns -o "$RESOURCES/Nexus13.icns" "$OUT/Nexus13.iconset"
"$PYTHON_BIN" -B "$HERE/release.py" "$APP" --prepare "$OUT/NOTICE"
# Sign a disposable extensionless bundle so a file provider cannot add Finder
# metadata between the cleanup and signing. Do not touch installed applications.
PAYLOAD="$STAGE/NewPayload"
mv "$APP" "$PAYLOAD"
for attr in com.apple.FinderInfo com.apple.ResourceFork; do
  /usr/bin/xattr -dr "$attr" "$PAYLOAD" 2>/dev/null || true
done
/usr/bin/codesign --force --sign - --timestamp=none "$PAYLOAD"
/usr/bin/codesign --verify --deep --strict "$PAYLOAD"
mv "$PAYLOAD" "$APP"
# Also test extraction outside cloud-backed directories, with strict signatures.
export TMPDIR="$STAGE"
"$PYTHON_BIN" -B "$HERE/release.py" "$APP" --archive "$STAGE/$ZIP_NAME"
"$PYTHON_BIN" -B "$HERE/smoke.py" "$STAGE/$ZIP_NAME"
if [[ -e "$DEST/$APP_NAME" ]]; then mv "$DEST/$APP_NAME" "$STAGE/previous.app"; fi
mv "$APP" "$DEST/$APP_NAME"
mv -f "$STAGE/$ZIP_NAME" "$DEST/$ZIP_NAME"
/usr/bin/shasum -a 256 "$DEST/$ZIP_NAME"
echo "已通过 1.3 版预检 $DEST/$APP_NAME"
echo "1.3 版分发压缩包 $DEST/$ZIP_NAME"
