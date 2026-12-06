#!/bin/bash
# Builds "Fat Loss Tracker.app" and the disk image dist/FatLossTracker-<version>.dmg.
#
#   packaging/build.sh
#
# The build environment and intermediate files live outside the project
# (~/Library/Caches/FatLossTracker-build by default, override with FLT_BUILD_DIR).
# Signing is ad-hoc by default. To distribute without Gatekeeper warnings set
#   FLT_SIGN_ID="Developer ID Application: Name (TEAMID)"
# and notarize the image after the build (xcrun notarytool submit … --wait; xcrun stapler staple …).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${FLT_BUILD_DIR:-$HOME/Library/Caches/FatLossTracker-build}"
VENV="$BUILD/venv"
NAME="Fat Loss Tracker"
SIGN_ID="${FLT_SIGN_ID:--}"

cd "$ROOT"
if [ ! -x "$VENV/bin/python" ]; then
  "${PYTHON:-python3}" -m venv "$VENV"
fi
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r packaging/requirements-build.txt

VERSION="$("$VENV/bin/python" -c 'from flt import __version__; print(__version__)')"
echo "== Fat Loss Tracker $VERSION: tests"
"$VENV/bin/python" -m unittest discover -s tests

build() {
  echo "== build (architecture: ${1:-same as Python})"
  FLT_TARGET_ARCH="$1" "$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --distpath "$BUILD/dist" --workpath "$BUILD/work" packaging/FatLossTracker.spec
}

# universal2 (Intel + Apple Silicon) when Python itself is universal; otherwise the current CPU only
ARCHS="$(lipo -archs "$("$VENV/bin/python" -c 'import os, sys; print(os.path.realpath(sys.executable))')")"
if [[ -z "${FLT_TARGET_ARCH:-}" && "$ARCHS" == *x86_64* && "$ARCHS" == *arm64* ]]; then
  build universal2 || { echo "universal2 build failed — building for the current CPU"; build ""; }
else
  build "${FLT_TARGET_ARCH:-}"
fi

APP="$BUILD/dist/$NAME.app"
echo "== signing ($SIGN_ID)"
if [ "$SIGN_ID" = "-" ]; then
  codesign --force --deep --sign - "$APP"
else
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_ID" "$APP"
fi
codesign --verify --deep --strict "$APP"

echo "== self-test of the built app"
TMPDATA="$(mktemp -d)"
FLT_DATA_DIR="$TMPDATA" "$APP/Contents/MacOS/$NAME" --selftest
rm -rf "$TMPDATA"

echo "== disk image"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cp "packaging/How to open.txt" "$STAGE/"
mkdir -p dist
DMG="dist/FatLossTracker-$VERSION.dmg"
hdiutil create -volname "$NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"
[ "$SIGN_ID" = "-" ] || codesign --sign "$SIGN_ID" "$DMG"

echo
echo "Done:"
echo "  app:   $APP ($(lipo -archs "$APP/Contents/MacOS/$NAME"))"
echo "  image: $ROOT/$DMG ($(du -h "$DMG" | cut -f1 | tr -d ' '))"
