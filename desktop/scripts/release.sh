#!/bin/bash
# Reproducible release layout; no changes to a global Go configuration.
set -euo pipefail
export COPYFILE_DISABLE=1
export MACOSX_DEPLOYMENT_TARGET=13.0
export GOTOOLCHAIN=local
export GOTELEMETRY=off
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
if [[ $# != 1 || "$(uname -s)" != Darwin ]]; then
  printf 'Usage on macOS: bash scripts/release.sh /absolute/build-directory\n' >&2
  exit 2
fi
mkdir -p "$1"
BUILD="$(cd "$1" && pwd)"
STAGE="$(mktemp -d "$BUILD/staging-XXXXXXXX")"
DIST="$BUILD/release"
mkdir -p "$DIST" "$STAGE/icons" "$STAGE/crosswin/ui" "$STAGE/packages"
export TMPDIR="$STAGE/tmp" GOCACHE="${GOCACHE:-$BUILD/gocache}" GOTMPDIR="$STAGE/tmp"
export CLANG_MODULE_CACHE_PATH="${CLANG_MODULE_CACHE_PATH:-$BUILD/clang-cache}"
mkdir -p "$TMPDIR"
printf 'Building in %s\n' "$STAGE"
go version
go vet ./...
go test -race -count=1 -cover ./...
swiftc -module-cache-path "$BUILD/swift-cache" packaging/icon.swift -o "$STAGE/icon-renderer"
"$STAGE/icon-renderer" "$STAGE/icons"
iconutil --convert icns --output "$STAGE/icons/NexusDesk.icns" "$STAGE/icons/NexusDesk.iconset"
plutil -lint packaging/Info.plist
GOBASE="$(go env GOROOT)"
{
  for f in "$GOBASE/LICENSE" "$GOBASE"/src/vendor/golang.org/x/{crypto,net,sys,text}/LICENSE; do
    if [[ -f "$f" ]]; then
      printf '%s\n' "${f#"$GOBASE"/}"
      cat "$f"
      printf '\n\n'
    fi
  done
} > "$STAGE/NOTICE.txt"

stage_bundle() {
  PACKAGE_NAME="$1"
  PACKAGE="$STAGE/packages/$PACKAGE_NAME"
  mkdir -p "$PACKAGE"
  cp "$STAGE/NOTICE.txt" "$PACKAGE/NOTICE.txt"
  cp "$HERE/USER-GUIDE.md" "$PACKAGE/README.md"
  cp -R "$HERE/示例工作目录" "$PACKAGE/示例工作目录"
}
archive_zip() {
  python3 -B packaging/archive.py "$PACKAGE" "$STAGE/$PACKAGE_NAME.zip"
  unzip -tq "$STAGE/$PACKAGE_NAME.zip"
  mv "$STAGE/$PACKAGE_NAME.zip" "$DIST/"
}
for cpu in arm64 amd64; do
  stage_bundle "NexusDesk-1.3-macos-$cpu"
  # A file provider can attach Finder metadata when the .app name first
  # appears. Sign the bundle before applying the final extension.
  app="$STAGE/MacPayload-$cpu"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  cp packaging/Info.plist "$app/Contents/Info.plist"
  cp "$STAGE/icons/NexusDesk.icns" "$app/Contents/Resources/"
  GOOS=darwin GOARCH="$cpu" CGO_ENABLED=1 go build -buildvcs=false -trimpath -ldflags='-s -w -buildid=' -o "$app/Contents/MacOS/NexusDesk13" .
  codesign --force --sign - --timestamp=none "$app"
  codesign --verify --strict --verbose=2 "$app"
  file "$app/Contents/MacOS/NexusDesk13"
  if [[ "${NEXUS_DESK_13_VERIFY_UI:-0}" == 1 && "$(go env GOHOSTARCH)" == "$cpu" ]]; then
    NEXUS_DESK_13_HOME="$STAGE/desk-check" "$app/Contents/MacOS/NexusDesk13" --smoke-test
  fi
  mv "$app" "$PACKAGE/脉络桌面助手 1.3.app"
  archive_zip
done
stage_bundle NexusDesk-1.3-windows-amd64
cp ./*.go go.mod "$STAGE/crosswin/"
cp ./ui/* "$STAGE/crosswin/ui/"
go run packaging/winres.go -icons "$STAGE/icons" -out "$STAGE/crosswin/nexus_windows_amd64.syso"
(
  cd "$STAGE/crosswin"
  export GOOS=windows GOARCH=amd64 CGO_ENABLED=0
  go vet ./...
  go build -buildvcs=false -trimpath -ldflags='-s -w -buildid= -H=windowsgui' -o "$PACKAGE/NexusDesk13.exe" .
)
go run packaging/winres.go -icons "$STAGE/icons" -verify "$PACKAGE/NexusDesk13.exe"
file "$PACKAGE/NexusDesk13.exe"
archive_zip
for cpu in amd64 arm64; do
  stage_bundle "NexusDesk-1.3-linux-$cpu"
  CGO_ENABLED=0 GOOS=linux GOARCH="$cpu" go vet ./...
  CGO_ENABLED=0 GOOS=linux GOARCH="$cpu" go build -buildvcs=false -trimpath -ldflags='-s -w -buildid=' -o "$PACKAGE/nexus-desk-13" .
  file "$PACKAGE/nexus-desk-13"
  python3 -B packaging/archive.py "$PACKAGE" "$STAGE/$PACKAGE_NAME.tar.gz"
  tar -tzf "$STAGE/$PACKAGE_NAME.tar.gz" >/dev/null
  mv "$STAGE/$PACKAGE_NAME.tar.gz" "$DIST/"
done
cp USER-GUIDE.md "$DIST/桌面助手 1.3 版使用说明.md"
(
 cd "$DIST"
 shasum -a 256 NexusDesk-1.3-macos-{arm64,amd64}.zip NexusDesk-1.3-windows-amd64.zip NexusDesk-1.3-linux-{amd64,arm64}.tar.gz > SHA256SUMS
 shasum -a 256 -c SHA256SUMS
)
printf 'Release files are in %s\n' "$DIST"
