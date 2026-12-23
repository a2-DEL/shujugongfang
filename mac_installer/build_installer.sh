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
cat > "$DBG/t1.applescript" <<'AS1'
on run
    set copied to false
    if not copied then
        repeat
            try
                do shell script "true" with administrator privileges
                set copied to true
                exit repeat
            on error em number en
                if en is -128 then
                    set btn to "a"
                else
                    set btn to "b"
                end if
                if btn is "x" then return
            end try
        end repeat
    end if
    return "ok"
end run
AS1
osacompile -o "$DBG/t1.scpt" "$DBG/t1.applescript" 2>&1 || true
cat > "$DBG/t2.applescript" <<'AS2'
on run
    set copyCmd to "true"
    do shell script copyCmd with administrator privileges
end run
AS2
osacompile -o "$DBG/t2.scpt" "$DBG/t2.applescript" 2>&1 || true
{ echo 'on run'; sed -n '269,291p' "$SRC"; echo 'end run'; } > "$DBG/t4.applescript"
osacompile -o "$DBG/t4.scpt" "$DBG/t4.applescript" 2>&1 || true
echo "---- dbg: real file 268-300 ----"
sed -n '268,300p' "$SRC" | cat -n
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
