#!/usr/bin/env bash
# 数据工坊 · macOS / Linux 打包脚本（两个平台共用；PyInstaller 不能跨平台编译）
#
# 用法：
#     bash build/build_unix.sh
#
# 可选环境变量：
#     PYTHON=/path/to/python3   指定解释器（默认 python3）
#
# 产出：
#     macOS   build/dist/数据工坊.app
#             build/release/数据工坊_v1.1.0_macos_<arch>.zip
#     Linux   build/dist/数据工坊/数据工坊
#             build/release/数据工坊_v1.1.0_linux_<arch>.tar.gz
#     两端都有 build/release/selfcheck_<os>.txt（打包产物自检结果）

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT"

PY="${PYTHON:-python3}"
OS="$(uname -s)"
ARCH="$(uname -m)"
VER="1.1.0"

echo "[数据工坊] 平台: $OS ($ARCH)  Python: $("$PY" --version 2>&1)"
if [ "$OS" != "Darwin" ] && [ "$OS" != "Linux" ]; then
    echo "不支持的平台: $OS（本脚本只处理 macOS 与 Linux）" >&2
    exit 1
fi

echo "[数据工坊] 1/4 检查打包依赖…"
"$PY" - <<'EOF'
import importlib, sys
need = ["PyInstaller", "tkinter", "pandas", "numpy", "matplotlib", "openpyxl",
        "docx", "pymupdf", "geopandas", "shapely", "pyproj", "pyogrio",
        "libpysal", "esda", "sklearn", "statsmodels", "PIL", "xlrd",
        "chardet", "olefile"]
miss = []
for m in need:
    try:
        importlib.import_module(m)
    except Exception as e:
        miss.append("%s (%s)" % (m, e))
if miss:
    sys.exit("缺少依赖，请先 pip install：\n  " + "\n  ".join(miss))
print("  依赖齐全")
EOF

echo "[数据工坊] 2/4 生成图标与启动画面…"
"$PY" make_assets.py

echo "[数据工坊] 3/4 PyInstaller 打包（约 10~20 分钟）…"
"$PY" -m PyInstaller build/build_v3.spec --noconfirm --clean \
    --distpath build/dist --workpath build/work

mkdir -p build/release

if [ "$OS" = "Darwin" ]; then
    APP="build/dist/数据工坊.app"
    BIN="$APP/Contents/MacOS/数据工坊"
    if [ ! -d "$APP" ]; then
        echo "未找到 $APP" >&2
        exit 1
    fi
    echo "[数据工坊] 4/4 自检并打包 .app…"
    "$BIN" --selfcheck="$ROOT/build/release/selfcheck_macos.txt"
    # 清掉自检写进包内的临时文件，避免打进 zip
    rm -f "$APP/Contents/MacOS/selfcheck.txt"
    (cd build/dist && zip -qry -y "../release/数据工坊_v${VER}_macos_${ARCH}.zip" "数据工坊.app")
    echo "[数据工坊] 完成：build/release/数据工坊_v${VER}_macos_${ARCH}.zip"
else
    BIN="build/dist/数据工坊/数据工坊"
    if [ ! -x "$BIN" ]; then
        echo "未找到 $BIN" >&2
        exit 1
    fi
    echo "[数据工坊] 4/4 自检并打包 tar.gz…"
    "$BIN" --selfcheck="$ROOT/build/release/selfcheck_linux.txt"
    rm -f "build/dist/数据工坊/selfcheck.txt"
    # 附带的本机安装脚本与桌面图标
    cp build/linux_install.sh "build/dist/数据工坊/安装到本机.sh"
    chmod +x "build/dist/数据工坊/安装到本机.sh"
    cp build/app.png "build/dist/数据工坊/数据工坊.png"
    tar -C build/dist -czf "build/release/数据工坊_v${VER}_linux_${ARCH}.tar.gz" "数据工坊"
    echo "[数据工坊] 完成：build/release/数据工坊_v${VER}_linux_${ARCH}.tar.gz"
    echo "  解压后执行里面的「安装到本机.sh」，即可出现在应用菜单"
fi