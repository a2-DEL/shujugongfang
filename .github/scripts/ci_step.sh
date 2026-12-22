#!/usr/bin/env bash
# 数据工坊 · macOS CI 分步执行器
# 把原来 mac_check.sh 一趟跑完的各阶段拆成独立 workflow step：
#   每步独立超时、独立日志、独立成败，任何一步都能在 Actions 页面单独看到红/绿和末尾输出。
#
# 用法：DW_WORK=<解压目录> DW_OUT=<输出目录> PYBIN=<python> bash ci_step.sh <阶段>
# 阶段：selfcheck | matrix | probe | ui | build | collect
set -uo pipefail

ROOT="${DW_WORK:-${RUNNER_TEMP:-/tmp}/dw}/数据工坊"
KIT="$(dirname "$ROOT")"
DATA_XLSX="$KIT/数据/国家级非物质文化遗产代表性项目名录.xlsx"
PY="${PYBIN:?}"
OUT="${DW_OUT:-${RUNNER_TEMP:-/tmp}/out}"
LOGS="$OUT/logs"
mkdir -p "$LOGS"
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1
# 关键：stdout 重定向到日志文件时 Python 默认全缓冲，一旦步骤被超时杀掉，
# 缓冲区里的输出会全部丢失。强制行缓冲，保证被 kill 时日志已落盘。
export PYTHONUNBUFFERED=1

# run_to <秒> <日志文件> <命令...>：子进程放到新会话里跑，超时整组 SIGKILL，返回 124
run_to() {
    local t="$1" log="$2"; shift 2
    "$PY" - "$t" "$LOGS/$log" "$@" <<'PYEOF'
import os, signal, subprocess, sys
t = float(sys.argv[1]); log = sys.argv[2]; cmd = sys.argv[3:]
with open(log, "wb") as f:
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        rc = p.wait(timeout=t)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
        p.wait()
        rc = 124
sys.exit(rc)
PYEOF
}

mark() { echo "$2" > "$OUT/step_$1.rc"; }

STAGE="${1:-}"
cd "$ROOT" || exit 1

case "$STAGE" in
  selfcheck)
    run_to 300 04_selfcheck_src.log "$PY" src/main.py --selfcheck="$LOGS/selfcheck_src_macos.txt"
    rc=$?
    echo "----- 04_selfcheck_src.log (rc=$rc) -----"
    tail -n 12 "$LOGS/04_selfcheck_src.log" 2>/dev/null || true
    if [ $rc -eq 0 ] && { grep -q '全部通过' "$LOGS/selfcheck_src_macos.txt" 2>/dev/null || grep -q '全部通过' "$LOGS/04_selfcheck_src.log" 2>/dev/null; }; then
        mark selfcheck 0; exit 0
    fi
    [ $rc -eq 124 ] && echo "::error::源码自检超时（>300s）"
    tail -n 25 "$LOGS/selfcheck_src_macos.txt" 2>/dev/null || true
    mark selfcheck 1; exit 1
    ;;

  matrix)
    run_to 600 05_matrix.log "$PY" test_matrix.py
    rc=$?
    echo "----- 05_matrix.log (rc=$rc) -----"
    grep -E '合计|PASS.*FAIL|失败' "$LOGS/05_matrix.log" 2>/dev/null | tail -3 || true
    if [ $rc -eq 0 ]; then mark matrix 0; exit 0; fi
    [ $rc -eq 124 ] && echo "::error::功能矩阵超时（>600s）"
    tail -n 20 "$LOGS/05_matrix.log" 2>/dev/null || true
    mark matrix 1; exit 1
    ;;

  probe)
    cat > "$LOGS/ui_probe.py" <<PYEOF
import os, sys, time
ROOT = r'''$ROOT'''
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'src'))
os.environ.setdefault('DW_ASSETS', os.path.join(ROOT, 'assets'))
os.environ.setdefault('DW_FX', '0')
T0 = time.time()
def P(*a):
    print('[%6.2fs]' % (time.time() - T0), *a); sys.stdout.flush()

from app.main_window import MainWindow
win = MainWindow()
P('built; screen', win.winfo_screenwidth(), 'x', win.winfo_screenheight(),
  'geom', win.winfo_geometry())
CFG = [0]
_orig_cfg = win._on_configure
def cfg_hook(e=None):
    CFG[0] += 1
    return _orig_cfg(e)
win.bind('<Configure>', cfg_hook, add='+')
for _ in range(40):
    win.update(); time.sleep(0.05)
P('after warmup: resizing=%s job=%s settling=%s cfg_events=%d'
  % (win._resizing, win._resize_job is not None, win._settling, CFG[0]))

from core import io_read
from core.transform import filter_rows, Condition
tables, _ = io_read.read_file(r'''$DATA_XLSX''')
t = tables[0]
out, _st = filter_rows(t, [Condition('名称', 'not_empty')])
out = out.copy(); out.rows = out.rows[:3000]
win.state_.set_tables(r'''$DATA_XLSX''', [out])
for _ in range(10): win.update(); time.sleep(0.03)
P('imported %d rows; cfg_events=%d' % (out.n_rows, CFG[0]))

win.show('diagnose')
for _ in range(10): win.update(); time.sleep(0.03)
dc = win._centers['diagnose']
t1 = time.time()
dc._run()
P('diagnose started; resizing=%s' % win._resizing)
last = -999
while time.time() - t1 < 150:
    win.update(); time.sleep(0.05)
    el = time.time() - t1
    if el - last >= 5:
        last = el
        P('t=%3.0fs resizing=%-5s settling=%-5s running=%s q=%d issues=%d cfg=%d'
          % (el, win._resizing, win._settling, dc._running,
             dc._jobs.qsize(), len(win.state_.issues), CFG[0]))
    if dc.idle() and el > 0.5:
        break
P('diagnose end: idle=%s elapsed=%.2fs issues=%d'
  % (dc.idle(), time.time() - t1, len(win.state_.issues)))
P('cfg_events_total=%d' % CFG[0])
# 再测一次纯 run_bg 回调（不涉及任何业务逻辑），验证结果能否落地
res = []
t2 = time.time()
dc.run_bg(lambda: 42, lambda r: res.append(r))
while time.time() - t2 < 20:
    win.update(); time.sleep(0.05)
    if res:
        break
P('run_bg roundtrip: got=%s waited=%.2fs resizing=%s' % (res, time.time() - t2, win._resizing))
try: win.destroy()
except Exception: pass
PYEOF
    run_to 300 07_ui_probe.log "$PY" "$LOGS/ui_probe.py"
    rc=$?
    echo "----- 07_ui_probe.log (rc=$rc) -----"
    cat "$LOGS/07_ui_probe.log" 2>/dev/null || true
    mark probe $rc; exit $rc
    ;;

  ui)
    cat > "$LOGS/run_ui_macos.py" <<PYEOF
import os, sys
ROOT = r'''$ROOT'''
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'src'))
os.environ.setdefault('DW_ASSETS', os.path.join(ROOT, 'assets'))
os.environ.setdefault('DW_FX', '0')
import test_ui_full as tu
tu.SRC = r'''$DATA_XLSX'''
tu.OUT = r'''$LOGS/ui_out'''
os.makedirs(tu.OUT, exist_ok=True)
sys.exit(tu.run(''))
PYEOF
    run_to 3000 06_ui_full.log "$PY" "$LOGS/run_ui_macos.py"
    rc=$?
    echo "----- 06_ui_full.log (rc=$rc) -----"
    grep -E '^[[:space:]]+(PASS|FAIL)[[:space:]]' "$LOGS/06_ui_full.log" 2>/dev/null | tail -25 || true
    tail -n 5 "$LOGS/06_ui_full.log" 2>/dev/null || true
    if [ $rc -eq 0 ] && grep -q 'PASS 21 / FAIL 0' "$LOGS/06_ui_full.log"; then
        mark ui 0; exit 0
    fi
    [ $rc -eq 124 ] && echo "::error::界面全路径超时（>3000s），卡在 06_ui_full.log 最后一条记录之后"
    mark ui 1; exit 1
    ;;

  build)
    export PYTHON="$PY"
    run_to 5400 08_build.log bash build/build_unix.sh
    rc=$?
    echo "----- 08_build.log (rc=$rc) -----"
    tail -n 15 "$LOGS/08_build.log" 2>/dev/null || true
    APP="$ROOT/build/dist/数据工坊.app"
    ZIP=$(ls -1 "$ROOT/build/release"/数据工坊_v*_macos_*.zip 2>/dev/null | tail -1 || true)
    if [ $rc -eq 0 ] && [ -d "$APP" ] && [ -n "$ZIP" ]; then
        cp -f "$ROOT/build/release/selfcheck_macos.txt" "$LOGS/selfcheck_macos.txt" 2>/dev/null || true
        du -sh "$ZIP" || true
        mark build 0; exit 0
    fi
    [ $rc -eq 124 ] && echo "::error::PyInstaller 打包超时（>5400s）"
    mark build 1; exit 1
    ;;

  collect)
    ARCH="${ARCH:?}"
    "$PY" - "$ARCH" "$OUT" <<'PYEOF'
import os, platform, subprocess, sys, time
arch = sys.argv[1]; out = sys.argv[2]
def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip() or '?'
    except Exception:
        return '?'
def rc(name):
    try:
        return open(os.path.join(out, 'step_%s.rc' % name)).read().strip()
    except Exception:
        return 'missing'
L = []
L.append('数据工坊 · macOS 真机验收结论（%s）' % arch)
L.append('时间: ' + time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime()))
L.append('机器: %s / macOS %s' % (platform.machine(), sh('sw_vers -productVersion')))
L.append('芯片: ' + sh('sysctl -n machdep.cpu.brand_string'))
L.append('Python: ' + sys.version.split()[0])
L.append('')
for s in ['selfcheck', 'matrix', 'probe', 'ui', 'build']:
    L.append('  [%s] %s' % ('PASS' if rc(s) == '0' else 'FAIL', s))
L.append('')
if all(rc(s) == '0' for s in ['selfcheck', 'matrix', 'ui', 'build']):
    L.append('结论: 全部通过 —— 可以外发（首次打开未签名 .app 需 右键→打开 或 xattr -dr com.apple.quarantine）')
else:
    L.append('结论: 未通过 —— 禁止外发（四步必须全 PASS 且打包成功）')
L.append('')
L.append('--- 诊断 ---')
try:
    L.append('OUT 内容: ' + ', '.join(sorted(os.listdir(out))))
except Exception as e:
    L.append('OUT 读取失败: %r' % (e,))
txt = '\n'.join(L) + '\n'
try:
    with open(os.path.join(out, 'verdict_%s.txt' % arch), 'w', encoding='utf-8') as f:
        f.write(txt)
    os.makedirs(os.path.join(out, 'logs'), exist_ok=True)
    with open(os.path.join(out, 'logs', '验收结论.txt'), 'w', encoding='utf-8') as f:
        f.write(txt)
    print(txt)
    sys.exit(0)
except Exception as e:
    print('collect failed: %r' % (e,))
    sys.exit(1)
PYEOF
    exit $?
    ;;

  *)
    echo "未知阶段: $STAGE"; exit 2 ;;
esac
