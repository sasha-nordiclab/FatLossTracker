#!/bin/bash
# Собирает «Fat Loss Tracker.app» и образ dist/FatLossTracker-<версия>.dmg.
#
#   packaging/build.sh
#
# Окружение сборки и промежуточные файлы создаются вне проекта
# (по умолчанию ~/Library/Caches/FatLossTracker-build, переменная FLT_BUILD_DIR).
# Подпись: по умолчанию ad-hoc. Для раздачи без предупреждений Gatekeeper задайте
#   FLT_SIGN_ID="Developer ID Application: Имя (TEAMID)"
# и после сборки нотаризуйте образ (xcrun notarytool submit … --wait; xcrun stapler staple …).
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
echo "== Fat Loss Tracker $VERSION: тесты"
"$VENV/bin/python" -m unittest discover -s tests

build() {
  echo "== сборка (архитектура: ${1:-как у Python})"
  FLT_TARGET_ARCH="$1" "$VENV/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --distpath "$BUILD/dist" --workpath "$BUILD/work" packaging/FatLossTracker.spec
}

# universal2 (Intel + Apple Silicon), если сам Python универсальный; иначе — под текущий процессор
ARCHS="$(lipo -archs "$("$VENV/bin/python" -c 'import os, sys; print(os.path.realpath(sys.executable))')")"
if [[ -z "${FLT_TARGET_ARCH:-}" && "$ARCHS" == *x86_64* && "$ARCHS" == *arm64* ]]; then
  build universal2 || { echo "universal2 не собрался — собираю под текущий процессор"; build ""; }
else
  build "${FLT_TARGET_ARCH:-}"
fi

APP="$BUILD/dist/$NAME.app"
echo "== подпись ($SIGN_ID)"
if [ "$SIGN_ID" = "-" ]; then
  codesign --force --deep --sign - "$APP"
else
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_ID" "$APP"
fi
codesign --verify --deep --strict "$APP"

echo "== самопроверка собранного приложения"
TMPDATA="$(mktemp -d)"
FLT_DATA_DIR="$TMPDATA" "$APP/Contents/MacOS/$NAME" --selftest
rm -rf "$TMPDATA"

echo "== образ диска"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cp "packaging/Как открыть.txt" "$STAGE/"
mkdir -p dist
DMG="dist/FatLossTracker-$VERSION.dmg"
hdiutil create -volname "$NAME" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"
[ "$SIGN_ID" = "-" ] || codesign --sign "$SIGN_ID" "$DMG"

echo
echo "Готово:"
echo "  приложение: $APP ($(lipo -archs "$APP/Contents/MacOS/$NAME"))"
echo "  образ:      $ROOT/$DMG ($(du -h "$DMG" | cut -f1 | tr -d ' '))"
