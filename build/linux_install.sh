#!/usr/bin/env bash
# 数据工坊 · Linux 本机安装脚本
#
# 在解压后的「数据工坊」目录里执行：
#     bash 安装到本机.sh
#
# 做的事（全部在用户目录，不需要 sudo）：
#     1. 把程序目录复制到 ~/.local/share/数据工坊
#     2. 写入应用菜单入口 ~/.local/share/applications/数据工坊.desktop
#     3. 当前桌面会话里刷新菜单缓存（如果系统有 update-desktop-database）

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/数据工坊"
DESK_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if [ ! -x "$HERE/数据工坊" ]; then
    echo "当前目录里没有可执行的「数据工坊」，请在解压后的目录内运行本脚本。" >&2
    exit 1
fi

mkdir -p "$(dirname "$APP_HOME")"
if [ "$HERE" != "$APP_HOME" ]; then
    rm -rf "$APP_HOME"
    cp -a "$HERE" "$APP_HOME"
fi
chmod +x "$APP_HOME/数据工坊"
# 安装脚本自身不用复制过去，清掉减少困惑
rm -f "$APP_HOME/安装到本机.sh"

mkdir -p "$DESK_DIR"
cat > "$DESK_DIR/数据工坊.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=数据工坊
Name[en]=Data Workshop
Comment=清洗 · 整理 · 分析 · 空间 · 产业 · 报告
Exec="$APP_HOME/数据工坊" %F
Icon=$APP_HOME/数据工坊.png
Terminal=false
Categories=Office;Science;Education;
StartupNotify=true
EOF

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DESK_DIR" >/dev/null 2>&1 || true

echo "已安装到：$APP_HOME"
echo "应用菜单里搜索「数据工坊」即可启动；也可以直接运行："
echo "    $APP_HOME/数据工坊"