#!/usr/bin/env bash
# 数据工坊 · macOS 构建机一键验收脚本（v1.1.0）
#
# 在 Mac 上解压源码包后执行：
#     bash build/mac_check.sh              # 标准验收：环境 → 源码自检 → 功能矩阵 → 界面全路径 → 打包 .app
#     bash build/mac_check.sh --full       # 追加健壮性测试（约 10~15 分钟）
#     bash build/mac_check.sh --no-build   # 只跑测试，不打包
#
# 规则：源码自检 / 功能矩阵 / 界面全路径 任何一项没通过，脚本不会进入打包步骤，
#       避免把没测过的版本发出去。
# 产出：
#     build/release/mac_check_<时间戳>/        全部日志与报告
#     build/release/mac_验收材料_<时间戳>.zip   把这一份发回即可（不含 .app，体积小）
#
# 可选环境变量：
#     PYTHON=/opt/homebrew/bin/python3.13   指定解释器（默认 python3）

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
KIT="$(dirname "$ROOT")"
cd "$ROOT" || exit 1

PY="${PYTHON:-python3}"
VER="1.1.0"
STAMP="$(date +%Y%m%d_%H%M%S)"
REL="$ROOT/build/release"
OUT="$REL/mac_check_$STAMP"
DATA="$KIT/数据"
DATA_XLSX="$DATA/国家级非物质文化遗产代表性项目名录.xlsx"
FULL=0
NO_BUILD=0
for a in "$@"; do
    case "$a" in
        --full) FULL=1 ;;
        --no-build|--skip-build) NO_BUILD=1 ;;
        *) echo "未知参数: $a"; exit 2 ;;
    esac
done

mkdir -p "$OUT"
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1

PASS_ITEMS=()
FAIL_ITEMS=()
CONCLUDE=""

item() {  # item <状态: OK|NG> <名称> <说明>
    if [ "$1" = "OK" ]; then
        PASS_ITEMS+=("$2")
        printf '  [PASS] %-22s %s\n' "$2" "${3:-}"
    else
        FAIL_ITEMS+=("$2")
        printf '  [FAIL] %-22s %s\n' "$2" "${3:-}"
    fi
}

echo "================================================================"
echo " 数据工坊 v$VER · macOS 构建机验收"
echo " 源码目录: $ROOT"
echo " 日志目录: $OUT"
echo "================================================================"

# ---------- 1. 系统 / Python ----------
echo
echo "[1/6] 系统与 Python"
{
    echo "date: $(date)"
    sw_vers 2>/dev/null || uname -a
    echo "arch: $(uname -m)"
    echo "python: $PY -> $(command -v "$PY" 2>/dev/null || echo 未找到)"
    "$PY" --version 2>&1
    "$PY" -c 'import sys; print("executable:", sys.executable)' 2>&1
} | tee "$OUT/01_env.txt"
"$PY" --version >/dev/null 2>&1 || { item NG "Python 可用" "找不到 $PY，可用 PYTHON=... 指定"; }

# ---------- 2. Tk 与中文字体 ----------
echo
echo "[2/6] Tk 与中文字体"
"$PY" - > "$OUT/02_tk.txt" 2>&1 <<'PYEOF'
import sys
try:
    import tkinter as tk
    import tkinter.font as tkfont
except Exception as e:
    print("导入 tkinter 失败:", repr(e)); sys.exit(2)
print("TkVersion=%s TclVersion=%s" % (tk.TkVersion, tk.TclVersion))
try:
    r = tk.Tk()
    r.withdraw()
    fams = set(tkfont.families(r))
    want = ["PingFang SC", "Hiragino Sans GB", "STHeiti", "Heiti SC", "Songti SC", "Arial Unicode MS"]
    hit = [w for w in want if w in fams]
    print("字体族数量: %d" % len(fams))
    print("中文字体命中: %s" % (hit or "无"))
    r.destroy()
    sys.exit(0 if hit else 4)
except SystemExit:
    raise
except Exception as e:
    print("Tk 启动失败:", repr(e)); sys.exit(3)
PYEOF
tk_rc=$?
sed -n '1,6p' "$OUT/02_tk.txt" | sed 's/^/    /'
if [ $tk_rc -eq 0 ]; then
    item OK "Tk 与中文字体" "$(head -1 "$OUT/02_tk.txt")"
elif [ $tk_rc -eq 4 ]; then
    item OK "Tk 可用（缺中文字体族）" "可选：sudo apt 不适用；brew install --cask font-noto-sans-cjk 或确认系统有苹方"
else
    item NG "Tk 启动" "见 $OUT/02_tk.txt；请在本机桌面「终端」里运行（不要用 ssh），并确认已装 python-tk（brew install python-tk@3.13）"
fi

# ---------- 3. 测试数据与依赖 ----------
echo
echo "[3/6] 测试数据与依赖"
if [ -f "$DATA_XLSX" ]; then
    item OK "测试数据" "$DATA_XLSX"
else
    item NG "测试数据" "缺少 $DATA_XLSX（源码包需与「数据」文件夹同级解压）"
fi
"$PY" - > "$OUT/03_deps.txt" 2>&1 <<'PYEOF'
import importlib
need = ["PyInstaller", "tkinter", "pandas", "numpy", "matplotlib", "openpyxl",
        "docx", "pymupdf", "geopandas", "shapely", "pyproj", "pyogrio",
        "libpysal", "esda", "sklearn", "statsmodels", "PIL", "xlrd",
        "chardet", "olefile"]
miss = []
for m in need:
    try:
        importlib.import_module(m)
    except Exception as e:
        miss.append("%s (%s)" % (m, type(e).__name__))
print("缺失依赖:", miss if miss else "无")
raise SystemExit(0 if not miss else 5)
PYEOF
dep_rc=$?
sed -n '1,3p' "$OUT/03_deps.txt" | sed 's/^/    /'
if [ $dep_rc -eq 0 ]; then
    item OK "依赖完整性" "20 个运行/打包依赖齐全"
else
    item NG "依赖完整性" "缺依赖：$PY -m pip install -r requirements.txt"
fi

# 前两步硬失败就没必要继续跑测试了
if [ ${#FAIL_ITEMS[@]} -gt 0 ]; then
    echo
    echo "环境前置检查未通过，已停止。先按上面提示处理，再重新执行本脚本。"
    printf '结论: 未通过（前置检查）\n' > "$OUT/验收结论.txt"
    exit 1
fi

# ---------- 4. 源码自检 ----------
echo
echo "[4/6] 源码自检（20 个模块导入 + 7 项算法实跑）"
"$PY" src/main.py --selfcheck="$OUT/selfcheck_src_macos.txt" > "$OUT/04_selfcheck_src.log" 2>&1
rc=$?
tail -3 "$OUT/04_selfcheck_src.log" | sed 's/^/    /'
if [ $rc -eq 0 ] && grep -q '全部通过' "$OUT/04_selfcheck_src.log"; then
    item OK "源码自检" "全部通过"
else
    item NG "源码自检" "exit=$rc，见 $OUT/04_selfcheck_src.log"
fi

# ---------- 5. 功能矩阵 + 界面全路径 ----------
echo
echo "[5/6] 功能矩阵 test_matrix.py（141 项）"
"$PY" test_matrix.py > "$OUT/05_matrix.log" 2>&1
rc=$?
grep -E '合计|PASS.*FAIL|失败' "$OUT/05_matrix.log" | tail -2 | sed 's/^/    /'
if [ $rc -eq 0 ]; then
    item OK "功能矩阵" "$(grep -E '合计' "$OUT/05_matrix.log" | tail -1)"
else
    item NG "功能矩阵" "exit=$rc，见 $OUT/05_matrix.log"
fi

echo
echo "        界面全路径 test_ui_full.py（21 项，真实数据 600 行）"
cat > "$OUT/run_ui_macos.py" <<PYEOF
import os, sys
ROOT = r'''$ROOT'''
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'src'))
os.environ.setdefault('DW_ASSETS', os.path.join(ROOT, 'assets'))
os.environ.setdefault('DW_FX', '0')
import test_ui_full as tu
tu.SRC = r'''$DATA_XLSX'''
tu.OUT = r'''$OUT/ui_out'''
os.makedirs(tu.OUT, exist_ok=True)
sys.exit(tu.run(''))
PYEOF
"$PY" "$OUT/run_ui_macos.py" > "$OUT/06_ui_full.log" 2>&1
rc=$?
grep -E '^[[:space:]]*(PASS|FAIL)[[:space:]]+[0-9]' "$OUT/06_ui_full.log" | sed 's/^/    /'
grep -E '界面全路径|合计' "$OUT/06_ui_full.log" | tail -1 | sed 's/^/    /'
if [ $rc -eq 0 ] && grep -q 'PASS 21 / FAIL 0' "$OUT/06_ui_full.log"; then
    item OK "界面全路径" "21 / 21 PASS"
else
    item NG "界面全路径" "exit=$rc，见 $OUT/06_ui_full.log"
fi

if [ $FULL -eq 1 ]; then
    echo
    echo "        健壮性 test_robust.py（23 项，约 10~15 分钟）"
    "$PY" test_robust.py > "$OUT/07_robust.log" 2>&1
    rc=$?
    grep -E '^[[:space:]]*(PASS|FAIL)[[:space:]]+[0-9]' "$OUT/07_robust.log" | tail -5 | sed 's/^/    /'
    grep -E '健壮性：合计' "$OUT/07_robust.log" | tail -1 | sed 's/^/    /'
    if [ $rc -eq 0 ]; then
        item OK "健壮性测试" "$(grep -E '健壮性：合计' "$OUT/07_robust.log" | tail -1)"
    else
        item NG "健壮性测试" "exit=$rc，见 $OUT/07_robust.log"
    fi
fi

# ---------- 6. 打包 .app ----------
if [ $NO_BUILD -eq 1 ]; then
    echo
    echo "[6/6] 已指定 --no-build，跳过打包"
elif [ ${#FAIL_ITEMS[@]} -gt 0 ]; then
    echo
    echo "[6/6] 测试未全部通过，按规则不进入打包步骤"
else
    echo
    echo "[6/6] 打包 .app（bash build/build_unix.sh，约 10~20 分钟）"
    PYTHON="$PY" bash build/build_unix.sh > "$OUT/08_build.log" 2>&1
    rc=$?
    tail -6 "$OUT/08_build.log" | sed 's/^/    /'
    APP="$ROOT/build/dist/数据工坊.app"
    ZIP=$(ls -1 "$REL"/数据工坊_v${VER}_macos_*.zip 2>/dev/null | tail -1)
    if [ $rc -eq 0 ] && [ -d "$APP" ] && [ -n "$ZIP" ]; then
        cp -f "$REL"/selfcheck_macos.txt "$OUT/selfcheck_macos.txt" 2>/dev/null || true
        SZ=$(du -sh "$ZIP" | awk '{print $1}')
        item OK "打包 .app" "$(basename "$ZIP")（$SZ）"
    else
        item NG "打包 .app" "exit=$rc，见 $OUT/08_build.log"
    fi
fi

# ---------- 结论与打包验收材料 ----------
echo
{
    echo "数据工坊 v$VER · macOS 构建机验收结论"
    echo "时间: $(date)"
    echo "机器: $(uname -m) / $(sw_vers -productVersion 2>/dev/null || uname -s)"
    echo "Python: $("$PY" --version 2>&1)"
    echo
    echo "通过项:"
    for x in "${PASS_ITEMS[@]}"; do echo "  [PASS] $x"; done
    if [ ${#FAIL_ITEMS[@]} -gt 0 ]; then
        echo "未通过项:"
        for x in "${FAIL_ITEMS[@]}"; do echo "  [FAIL] $x"; done
        echo
        echo "结论: 未通过 —— 禁止外发，请把本目录打成的 zip 发回排查"
    else
        echo "未通过项: 无"
        echo
        echo "结论: 全部通过 —— 可以外发（首次打开未签名 .app 需 右键→打开 或 xattr -dr com.apple.quarantine）"
    fi
} > "$OUT/验收结论.txt"
cat "$OUT/验收结论.txt"

(cd "$REL" && zip -qry "mac_验收材料_$STAMP.zip" "mac_check_$STAMP" >/dev/null 2>&1)
ZIP_OUT="$REL/mac_验收材料_$STAMP.zip"
echo
if [ ${#FAIL_ITEMS[@]} -gt 0 ]; then
    echo "验收未通过。日志与结论已打包：$ZIP_OUT"
    exit 1
else
    echo "验收全部通过。日志与结论已打包（把它发回即可）：$ZIP_OUT"
    exit 0
fi