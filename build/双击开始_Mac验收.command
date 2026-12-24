#!/bin/bash
# 数据工坊 · macOS 验收一键启动器（在 Finder 里双击本文件）
#
# 做的事：
#   1. 自动找一个带 tkinter 的 python3（Homebrew / python.org / 系统）
#   2. 缺依赖时自动 pip install -r requirements.txt
#   3. 调 build/mac_check.sh：自检 → 141 项功能矩阵 → 21 项界面全路径 → 打包 .app
#   4. 结束后自动打开 build/release 文件夹，zip 材料在里面

cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1

pause() { echo; read -n 1 -s -r -p "按任意键关闭这个窗口…"; echo; }

printf '\n================================================================\n'
printf ' 数据工坊 v1.1.0 · macOS 验收\n'
printf ' 源码目录：%s\n'
printf '================================================================\n\n' "$ROOT"

# ---------- 1. 找一个带 tkinter 的 Python ----------
LATEST=$(ls -d /Library/Frameworks/Python.framework/Versions/3.1*/bin/python3 2>/dev/null | sort -r | head -1)
PY=""
for cand in "${PYTHON:-}" "$LATEST" /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3 /usr/local/bin/python3.13 /usr/local/bin/python3.12 /usr/local/bin/python3 /usr/bin/python3 python3; do
    [ -n "$cand" ] || continue
    if command -v "$cand" >/dev/null 2>&1 || [ -x "$cand" ]; then
        if "$cand" -c "import tkinter, sys; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)" >/dev/null 2>&1; then
            PY="$cand"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "【需要先装 Python】在这台 Mac 上没有找到带可用 tkinter（Tk 8.6 及以上）的 python3。"
    echo
    echo "做法一（没装过 Homebrew 的人推荐）："
    echo "  1) 用 Safari 打开 https://www.python.org/downloads/macos/"
    echo "  2) 下载 Python 3.13 的 macOS 安装包（.pkg），双击一路下一步装好"
    echo "  3) 回到这里，重新双击本文件"
    echo
    echo "做法二（已装 Homebrew）："
    echo "  打开「终端」，粘贴执行下面两行，然后再重新双击本文件："
    echo "    brew install python@3.13 python-tk@3.13"
    echo "    /opt/homebrew/bin/python3.13 -m pip install -r \"$ROOT/requirements.txt\""
    echo
    pause
    exit 1
fi
echo "使用 Python：$PY"
"$PY" --version
"$PY" -c "import tkinter; print('tkinter 版本：', tkinter.TkVersion)"

# ---------- 2. 依赖不全就自动装 ----------
if ! "$PY" -c "import pandas, numpy, matplotlib, openpyxl, docx, pymupdf, geopandas, shapely, pyproj, pyogrio, libpysal, esda, sklearn, statsmodels, PIL, xlrd, chardet, olefile, PyInstaller" >/dev/null 2>&1; then
    echo
    echo "检测到依赖不完整，正在安装 requirements.txt（需要联网，约 2~5 分钟）…"
    "$PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
    if ! "$PY" -m pip install -r "$ROOT/requirements.txt"; then
        echo
        echo "依赖安装失败：请把上面最后几行红字截图/复制发回。"
        pause
        exit 1
    fi
fi

# ---------- 3. 跑验收 ----------
echo
echo "开始验收（约 15~30 分钟）：期间请不要关闭本窗口、不要让电脑休眠/合盖。"
echo
PYTHON="$PY" bash "$ROOT/build/mac_check.sh" "$@"
RC=$?

echo
if [ $RC -eq 0 ]; then
    echo "======== 验收通过 ========"
    echo "可以外发的 Mac 包：build/release/数据工坊_v1.1.0_macos_*.zip"
    echo "请把 build/release/ 下的「mac_验收材料_*.zip」发回存档。"
else
    echo "======== 验收未通过 ========"
    echo "请把 build/release/ 下的「mac_验收材料_*.zip」发回排查，暂时不要外发。"
fi
open "$ROOT/build/release" 2>/dev/null || true
pause
exit $RC