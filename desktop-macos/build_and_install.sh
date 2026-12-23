#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
BUILD_DIR="$SCRIPT_DIR/build"
APP_BUNDLE="/Applications/HomyCafe.app"
ICONSET_DIR="$BUILD_DIR/AppIcon.iconset"
ICNS_PATH="$BUILD_DIR/AppIcon.icns"

mkdir -p "$BUILD_DIR"

echo "1) Generating AppIcon.icns..."
rm -rf "$ICONSET_DIR"
"$PROJECT_ROOT/.venv/bin/python" "$SCRIPT_DIR/make_icon.py" "$ICONSET_DIR"
if command -v iconutil >/dev/null 2>&1; then
  iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"
fi

echo "2) Compiling native Swift/WKWebView binary..."
swiftc -O -swift-version 5 \
  -framework Cocoa \
  -framework WebKit \
  "$SCRIPT_DIR/Sources/main.swift" \
  -o "$BUILD_DIR/HomyCafe"

echo "3) Assembling $APP_BUNDLE..."
rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
cp "$BUILD_DIR/HomyCafe" "$APP_BUNDLE/Contents/MacOS/HomyCafe"
chmod +x "$APP_BUNDLE/Contents/MacOS/HomyCafe"
cp "$SCRIPT_DIR/Info.plist" "$APP_BUNDLE/Contents/Info.plist"
if [ -f "$ICNS_PATH" ]; then
  cp "$ICNS_PATH" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
fi

echo "4) Ad-hoc signing $APP_BUNDLE..."
codesign --force --deep --sign - "$APP_BUNDLE"
codesign --verify --deep --strict "$APP_BUNDLE"

echo "5) Ensuring default config.json exists..."
CFG_DIR="$HOME/Library/Application Support/HomyCafe"
mkdir -p "$CFG_DIR"
if [ ! -f "$CFG_DIR/config.json" ]; then
  cat > "$CFG_DIR/config.json" <<'JSON'
{
  "displayFullscreen": false,
  "displayMonitorIndex": 1,
  "manageUrl": "http://127.0.0.1:8000/admin/",
  "menuUrl": "http://127.0.0.1:8000/display/",
  "openAdminOnStart": true,
  "openDisplayOnStart": true
}
JSON
fi

echo "DONE:"
ls -lh "$APP_BUNDLE/Contents/MacOS/HomyCafe"
