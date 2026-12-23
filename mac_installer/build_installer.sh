#!/usr/bin/env bash
# 构建「数据工坊安装器.app」并打成可分发的 zip（必须在 macOS 上运行）
#   ICNS=/path/to/app.icns bash mac_installer/build_installer.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/mac_installer/installer.applescript"
OUT="$ROOT/mac_installer/out"
APP="$OUT/数据工坊安装器.app"
PB=/usr/libexec/PlistBuddy

# ---- 调试：定位 AppleScript 编译报错（定位后删除本段） ----
DBG="${TMPDIR:-/tmp}/sjgf_dbg"; mkdir -p "$DBG"
echo "== V1: 1..291 + end run =="
{ sed -n '1,291p' "$SRC"; echo 'end run'; } > "$DBG/v1.applescript"
osacompile -o "$DBG/v1.scpt" "$DBG/v1.applescript" 2>&1 || true
echo "== V2: 22..356 (仅 on run 块) =="
sed -n '22,356p' "$SRC" > "$DBG/v2.applescript"
osacompile -o "$DBG/v2.scpt" "$DBG/v2.applescript" 2>&1 || true
echo "== V3: 1..291 但 277 行换成占位语句 =="
{ sed -n '1,276p' "$SRC"; echo '                set x to 1'; sed -n '278,291p' "$SRC"; echo 'end run'; } > "$DBG/v3.applescript"
osacompile -o "$DBG/v3.scpt" "$DBG/v3.applescript" 2>&1 || true
echo "== V4: 1..291 但 274-290 整块换成占位 =="
{ sed -n '1,273p' "$SRC"; echo '    set copied to true'; echo 'end run'; } > "$DBG/v4.applescript"
osacompile -o "$DBG/v4.scpt" "$DBG/v4.applescript" 2>&1 || true
echo "== V5: 1..291 但 259-291 换成占位 =="
{ sed -n '1,258p' "$SRC"; echo '    set copied to true'; echo 'end run'; } > "$DBG/v5.applescript"
osacompile -o "$DBG/v5.scpt" "$DBG/v5.applescript" 2>&1 || true
echo "== V6: 1..291 但 209-291 换成占位 =="
{ sed -n '1,207p' "$SRC"; echo '    set copied to true'; echo 'end run'; } > "$DBG/v6.applescript"
osacompile -o "$DBG/v6.scpt" "$DBG/v6.applescript" 2>&1 || true
# ---- 调试结束 ----

rm -rf "$OUT"
mkdir -p "$OUT"
osacompile -o "$APP" "$SRC"

PL="$APP/Contents/Info.plist"
set_key() { # key type value
  $PB -c "Set :$1 $3" "$PL" 2>/dev/null || $PB -c "Add :$1 $2 $3" "$PL"
}
set_key CFBundleIdentifier string "cn.sjgf.installer"
set_key CFBundleName string "数据工坊安装器"
set_key CFBundleDisplayName string "数据工坊安装器"
set_key CFBundleShortVersionString string "1.1.0"
set_key CFBundleVersion string "1.1.0"
set_key LSMinimumSystemVersion string "11.0"

if [ -n "${ICNS:-}" ] && [ -f "$ICNS" ]; then
  cp "$ICNS" "$APP/Contents/Resources/applet.icns"
  set_key CFBundleIconFile string "applet"
  echo "已使用图标: $ICNS"
else
  echo "未提供 ICNS，使用系统默认图标"
fi

touch "$APP"
codesign --force --deep --sign - "$APP" 2>&1 || true
codesign -dv "$APP" 2>&1 | head -6 || true

( cd "$OUT" && rm -f "数据工坊_Mac安装器.zip" && ditto -c -k --sequesterRsrc --keepParent "数据工坊安装器.app" "数据工坊_Mac安装器.zip" )
ls -la "$OUT"
