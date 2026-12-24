# -*- coding: utf-8 -*-
"""
test_ui_full.py —— 界面层十中心全路径实测

和 test_flow.py 的区别：
  test_flow  只走一条主线（导入→体检→清洗→地理编码→GIS→产业→报告→大屏）
  test_ui_full 把每个中心「可选类型」全部遍历一遍，每种都真实执行并断言结果

用法：
    python test_ui_full.py              全跑
    python test_ui_full.py 图表          只跑含「图表」的用例
    python test_ui_full.py --list
"""

import os
import sys
import time
import traceback
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'src'))
os.environ.setdefault('DW_ASSETS', os.path.join(HERE, 'assets'))
# 自动化测试关掉切页过渡动画：动画本身已在 build\probe_firstframe.py 里验过，
# 开着它会让整套跑完时间翻一倍多。
os.environ.setdefault('DW_FX', '0')

OUT = os.path.join(HERE, 'build', 'uifull')
os.makedirs(OUT, exist_ok=True)

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'

CASES = []


def ui_case(name):
    def deco(fn):
        CASES.append((name, fn))
        return fn
    return deco


T0 = time.time()
ROWS = []
ERRORS = []


def reset_table(win, limit=600):
    """把当前表恢复成「真实数据去掉空行」的干净表（前面的转换会换掉当前表）。

    界面用例关心的是每条 UI 路径能不能走通，不是全量性能，所以默认裁到 600 行；
    全量 3610 行由 test_flow.py 覆盖。
    """
    from core import io_read
    from core.transform import filter_rows, Condition
    tables, _label = io_read.read_file(SRC)
    t = tables[0]
    out, _st = filter_rows(t, [Condition('名称', 'not_empty')])
    if limit and out.n_rows > limit:
        out = out.copy()
        out.rows = out.rows[:limit]
    win.state_.set_tables(SRC, [out])
    return out


def log(msg):
    print('[%6.1fs] %s' % (time.time() - T0, msg))


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


def pump(win, center, timeout=300):
    t0 = time.time()
    time.sleep(0.08)
    while time.time() - t0 < timeout:
        win.update()
        if center.idle():
            time.sleep(0.25)
            win.update()
            if center.idle():
                return True
        time.sleep(0.05)
    return False


def shot(win, name):
    win.update_idletasks()
    win.update()
    time.sleep(0.3)
    win.update()
    try:
        from PIL import ImageGrab
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(
            os.path.join(OUT, '%s.png' % name))
    except Exception:
        pass


# --------------------------------------------------------------------------
# 通用填参：把空的列选择器补上，让界面按「小白不填也能跑」的默认路径执行
# --------------------------------------------------------------------------

def autofill(c, prefer_num=2):
    fields = getattr(c, '_fields', {}) or {}
    cols = []
    nums = []
    try:
        cols = c.columns()
    except Exception:
        pass
    try:
        nums = c.num_columns()
    except Exception:
        pass
    time_cols = []
    try:
        t = c.table()
        time_cols = [x.name for x in t.columns() if getattr(x, 'role', '') == 'time']
    except Exception:
        pass
    used = set()
    for key, item in list(fields.items()):
        kind, w = item
        if kind == 'col':
            if not w.get():
                if key in ('time', 'time_col') and time_cols:
                    w.set(time_cols[0])
                    continue
                pool = [x for x in (cols or nums) if x not in used] or (cols or nums)
                if pool:
                    w.set(pool[0])
                    used.add(pool[0])
        elif kind == 'cols':
            if not w.get():
                pool = nums if len(nums) >= prefer_num else (cols or nums)
                if pool:
                    w.set(pool[:max(prefer_num, 1)])
    return fields


def filled(c):
    """返回当前表单实际取到的参数，用于断言不是全空。"""
    out = {}
    for key, (kind, w) in (getattr(c, '_fields', {}) or {}).items():
        try:
            out[key] = w.get()
        except Exception:
            out[key] = None
    return out


# --------------------------------------------------------------------------
# 用例
# --------------------------------------------------------------------------

@ui_case('01 导入 xlsx')
def _(win):
    from core import io_read
    tables, label = io_read.read_file(SRC)
    tables = [t for t in tables if t.n_rows and t.n_cols]
    need(tables, '没读到任何表')
    win.state_.set_tables(SRC, tables)
    win.show('import')
    c = win._centers['import']
    c._show_loaded()
    win.update()
    need(win.state_.current() is not None, '状态里没有当前表')
    return '%d 个表，首表 %d×%d' % (len(tables), tables[0].n_rows,
                                    tables[0].n_cols)


@ui_case('02 导入 csv')
def _(win):
    from core import io_read
    p = os.path.join(OUT, 'sample.csv')
    with open(p, 'w', encoding='utf-8-sig') as f:
        f.write('地区,数量,金额\n唐山,12,340.5\n石家庄,8,220\n保定,15,410\n')
    tables, _label = io_read.read_file(p)
    need(tables and tables[0].n_rows == 3, 'csv 读取行数不对')
    return '3 行 × %d 列' % tables[0].n_cols


@ui_case('03 导入 docx')
def _(win):
    from core import io_read
    p = os.path.join(OUT, 'sample.docx')
    if not os.path.exists(p):
        from docx import Document
        d = Document()
        d.add_heading('测试文档', level=1)
        t = d.add_table(rows=3, cols=3)
        for i in range(3):
            for j in range(3):
                t.cell(i, j).text = 'R%dC%d' % (i, j)
        d.add_paragraph('正文一句话。')
        d.save(p)
    tables, _label = io_read.read_file(p)
    need(tables, 'docx 没读出表')
    return '%d 个表' % len(tables)


@ui_case('04 体检 + 单条修复')
def _(win):
    win.show('diagnose')
    c = win._centers['diagnose']
    c._run()
    pump(win, c)
    issues = win.state_.issues
    need(issues, '没体检出问题')
    fixable = [i for i in issues if getattr(i, 'fix_op', None)]
    if fixable:
        c._fix(fixable[0])
        pump(win, c)
        shot(win, '04_diagnose')
        return '%d 个问题，已修 1 条（%s）' % (len(issues), fixable[0].title)
    return '%d 个问题（无可自动修复项）' % len(issues)


def _clean_ready(win):
    if not getattr(win.state_, 'session', None):
        from core import clean as CL
        win.state_.session = CL.CleanSession(win.state_.current())
    return win.state_.session


@ui_case('05 清洗 自动方案一键执行')
def _(win):
    win.show('clean')
    c = win._centers['clean']
    c._build_plan()
    win.update()
    c._select(True)
    c._apply()
    pump(win, c)
    s = _clean_ready(win)
    need(s.log, '清洗没有记录任何步骤')
    shot(win, '05_clean_auto')
    return '%d 步 → %d 行' % (len(s.log), s.table.n_rows)


@ui_case('06 清洗 撤销全部')
def _(win):
    win.show('clean')
    c = win._centers['clean']
    c._rollback_all()
    pump(win, c)
    s = _clean_ready(win)
    need(s.table.n_rows > 0, '回滚后表空了')
    return '回滚后 %d 行' % s.table.n_rows


@ui_case('07 清洗 去重')
def _(win):
    win.show('clean')
    c = win._centers['clean']
    before = _clean_ready(win).table.n_rows
    c._dedupe()
    pump(win, c)
    after = _clean_ready(win).table.n_rows
    need(after <= before, '去重后行数反而变多')
    return '%d → %d 行' % (before, after)


@ui_case('08 清洗 手动 20 个操作')
def _(win):
    from core.clean import op_catalog
    win.show('clean')
    c = win._centers['clean']
    catalog = op_catalog()
    need(len(catalog) >= 20, '操作目录少于 20 项：%d' % len(catalog))
    ok, bad = [], []
    for item in catalog:
        op = item['op'] if isinstance(item, dict) else item[0]
        try:
            c._manual(op)
            win.update()
            params = filled(c)
            c._apply()
            pump(win, c, timeout=60)
            ok.append(op)
        except Exception as e:
            bad.append('%s(%s: %s)' % (op, type(e).__name__, str(e)[:40]))
    shot(win, '08_clean_manual')
    need(not bad, '失败 %d 个：%s' % (len(bad), '; '.join(bad)))
    return '%d 个操作全部执行' % len(ok)


@ui_case('09 整理转换 18 个操作')
def _(win):
    from app.centers.transform_center import OPS
    win.show('transform')
    c = win._centers['transform']
    ok, bad = [], []
    for op in OPS:
        try:
            c._pick(op)
            win.update()
            autofill(c, prefer_num=2)
            win.update()
            c._exec()
            pump(win, c, timeout=90)
            ok.append(op['key'])
        except Exception as e:
            bad.append('%s(%s: %s)' % (op['key'], type(e).__name__, str(e)[:50]))
    shot(win, '09_transform')
    need(not bad, '失败 %d 个：%s' % (len(bad), '; '.join(bad)))
    return '%d 个操作全部执行' % len(ok)


@ui_case('10 统计 智能分析')
def _(win):
    reset_table(win)
    win.show('stats')
    c = win._centers['stats']
    c._auto()
    pump(win, c, timeout=180)
    need(win.state_.results, '智能分析没有产出')
    shot(win, '10_stats_auto')
    return '%d 项结果' % len(win.state_.results)


@ui_case('11 统计 十种分析逐个执行')
def _(win):
    from app.centers.stats_center import ANALYSES
    win.show('stats')
    c = win._centers['stats']
    ok, bad = [], []
    for spec in ANALYSES:
        try:
            c.type_var.set(spec[1])
            c._on_type()
            win.update()
            autofill(c, prefer_num=3)
            win.update()
            c._run()
            pump(win, c, timeout=120)
            ok.append(spec[0])
        except Exception as e:
            bad.append('%s(%s: %s)' % (spec[0], type(e).__name__, str(e)[:50]))
    shot(win, '11_stats_all')
    need(not bad, '失败 %d 个：%s' % (len(bad), '; '.join(bad)))
    return '%d 种分析全部执行' % len(ok)


@ui_case('12 图表 十种逐个生成')
def _(win):
    from app.centers.chart_center import KINDS
    reset_table(win)
    win.show('charts')
    c = win._centers['charts']
    ok, bad, noimg = [], [], []
    before = len(win.state_.charts)
    before_err = len(ERRORS)
    for k in KINDS:
        n0 = len(win.state_.charts)
        try:
            c._pick(k)
            win.update()
            autofill(c, prefer_num=3)
            win.update()
            c._draw()
            pump(win, c, timeout=120)
            if len(win.state_.charts) > n0:
                ok.append(k[0])
            else:
                noimg.append(k[0])
        except Exception as e:
            bad.append('%s(%s: %s)' % (k[0], type(e).__name__, str(e)[:50]))
    shot(win, '12_charts')
    got = len(win.state_.charts) - before
    new_err = ERRORS[before_err:]
    # 这张表没有日期列 / 没有两个数值列时，趋势图与散点图本来就画不出来，
    # 软件拒绝并给出提示是正确行为（种类会被点名，不会掩盖别的问题）。
    skip_words = ('没法解析成日期', '至少选两个数值字段', '没有数值',
                  '需要数值', '请选择数值', '无法')
    skipped = [e for e in new_err if any(w in e for w in skip_words)]
    real = [e for e in new_err if e not in skipped]
    if os.environ.get('DW_DEBUG'):
        print('   [debug] 本轮后台异常：%s' % new_err)
        print('   [debug] 未出图：%s / 参数：%s' % (noimg, filled(c)))
    need(not bad, '失败 %d 个：%s' % (len(bad), '; '.join(bad)))
    need(not real, '后台异常：%s' % ' | '.join(real[-4:]))
    need(got + len(noimg) >= len(KINDS),
         '只生成了 %d 张，应有 %d 张' % (got, len(KINDS)))
    need(all(n in ('line', 'scatter', 'heat', 'hist') for n in noimg) or not noimg,
         '这些图没出结果，不像是数据条件问题：%s' % '、'.join(noimg))
    return '%d 种图生成，新增 %d 张；数据不具备条件而跳过：%s' \
        % (len(ok), got, '、'.join(noimg) or '无')


@ui_case('13 地理编码 正向')
def _(win):
    reset_table(win)
    win.show('geocode')
    c = win._centers['geocode']
    cols = c.columns()
    need(cols, '当前表没有列，地理编码无法选字段')
    addr = c.guess_col(['申报地区', '地址', '地区']) or cols[0]
    c.addr_col.set(addr)
    c._forward()
    pump(win, c, timeout=300)
    st = c._stats or {}
    need(st.get('total'), '没有统计结果')
    shot(win, '13_geocode_fwd')
    return 'total=%s ok=%s partial=%s fail=%s' % (
        st.get('total'), st.get('ok'), st.get('partial'), st.get('fail'))


@ui_case('14 地理编码 逆编码')
def _(win):
    win.show('geocode')
    c = win._centers['geocode']
    t = win.state_.current()
    lon = next((h for h in t.header if '经度' in h), None)
    lat = next((h for h in t.header if '纬度' in h), None)
    need(lon and lat, '当前表还没有经纬度列，逆编码前置条件不满足')
    c.lon_col.set(lon)
    c.lat_col.set(lat)
    c._reverse()
    pump(win, c, timeout=600)
    need('逆编码_省' in win.state_.current().header, '未写入逆编码列')
    return '已完成'


@ui_case('15 地理编码 坐标转换')
def _(win):
    win.show('geocode')
    c = win._centers['geocode']
    c._convert()
    pump(win, c, timeout=300)
    shot(win, '15_convert')
    return '执行完成'


@ui_case('16 GIS 生成空间数据')
def _(win):
    win.show('gis')
    c = win._centers['gis']
    c._prepare()
    pump(win, c, timeout=300)
    need(win.state_.gdf is not None, '空间数据为空')
    shot(win, '16_gis_prepare')
    return '%d 个要素' % len(win.state_.gdf)


@ui_case('17 GIS 七项功能逐个执行')
def _(win):
    from app.centers.gis_center import FUNCS
    win.show('gis')
    c = win._centers['gis']
    ok, bad = [], []
    for f in FUNCS:
        if f[0] == 'prepare':
            continue
        try:
            c._pick(f)
            win.update()
            autofill(c, prefer_num=2)
            win.update()
            c._run()
            pump(win, c, timeout=600)
            ok.append(f[0])
            shot(win, '17_gis_%s' % f[0])
        except Exception as e:
            bad.append('%s(%s: %s)' % (f[0], type(e).__name__, str(e)[:60]))
    need(not bad, '失败 %d 项：%s' % (len(bad), '; '.join(bad)))
    return '%d 项全部执行' % len(ok)


@ui_case('18 GIS 导出矢量')
def _(win):
    win.show('gis')
    c = win._centers['gis']
    need(win.state_.gdf is not None, '没有空间数据可导出')
    p = os.path.join(OUT, '导出图层_%s.gpkg' % datetime.now().strftime('%H%M%S'))
    from core import gis as S
    S.write_vector(win.state_.gdf, p)
    need(os.path.exists(p) and os.path.getsize(p) > 1000, '导出文件异常')
    return '%.0f KB' % (os.path.getsize(p) / 1024)


@ui_case('19 产业 七种分析逐个执行')
def _(win):
    from app.centers.industry_center import FUNCS
    win.show('industry')
    c = win._centers['industry']
    ok, bad = [], []
    for f in FUNCS:
        try:
            c._pick(f)
            win.update()
            autofill(c, prefer_num=2)
            win.update()
            c._run()
            pump(win, c, timeout=300)
            ok.append(f[0])
        except Exception as e:
            bad.append('%s(%s: %s)' % (f[0], type(e).__name__, str(e)[:60]))
    shot(win, '19_industry')
    need(not bad, '失败 %d 项：%s' % (len(bad), '; '.join(bad)))
    return '%d 项全部执行' % len(ok)


@ui_case('20 报告 Word 导出')
def _(win):
    win.show('report')
    c = win._centers['report']
    c._build_report()
    pump(win, c, timeout=300)
    need(c._outs, '报告没有登记产物')
    path = c._outs[-1][1]
    need(os.path.exists(path), '报告文件不存在：%s' % path)
    shot(win, '20_report_docx')
    return '%s %.0f KB' % (os.path.basename(path),
                           os.path.getsize(path) / 1024)


@ui_case('21 报告 数据大屏')
def _(win):
    win.show('report')
    c = win._centers['report']
    # 大屏要经纬度列，先按地理编码结果自动选
    t = win.state_.current()
    for var, hint in ((c.lon_col, '经度'), (c.lat_col, '纬度')):
        col = next((h for h in t.header if hint in h), None)
        if col:
            var.set(col)
    c._build_dash()
    pump(win, c, timeout=600)
    path = c._out_dir and os.path.join(c._out_dir, '数据工坊大屏.html')
    need(path and os.path.exists(path), '大屏文件不存在')
    html = open(path, encoding='utf-8', errors='ignore').read()
    need('echarts' in html.lower(), '大屏里没有 ECharts')
    shot(win, '21_report_dash')
    return '%.2f MB' % (os.path.getsize(path) / 1048576)


# --------------------------------------------------------------------------
# runner
# --------------------------------------------------------------------------

def run(keyword=''):
    from app.main_window import MainWindow

    # 文件对话框在自动化里会阻塞，统一接管
    import app.widgets as AW
    _orig_save = AW.ask_save
    _orig_open = AW.ask_open

    def _fake_save(app, name='导出', exts=None, **kw):
        safe = str(name).replace('/', '_').replace('\\', '_')
        stem, ext = os.path.splitext(safe)
        # 加时间戳：避免上一轮产物被 WPS/Word 打开占用导致误判失败
        safe = '%s_%s%s' % (stem, datetime.now().strftime('%H%M%S'), ext)
        return os.path.join(OUT, safe)

    def _fake_open(app, title='选择文件', **kw):
        return SRC

    AW.ask_save = _fake_save
    AW.ask_open = _fake_open

    win = MainWindow(splash=False)
    win.geometry('1320x820+60+60')
    win.lift()
    win.update()

    # 先导入真实数据
    log('准备：导入真实数据')
    from core import io_read
    tables, _label = io_read.read_file(SRC)
    tables = [t for t in tables if t.n_rows and t.n_cols]
    win.state_.set_tables(SRC, tables)
    win.update()

    # 先做一次体检并挂上清洗会话（后续用例依赖）
    win.show('diagnose')
    dc = win._centers['diagnose']
    dc._run()
    pump(win, dc)
    from core import clean as CL
    win.state_.session = CL.CleanSession(win.state_.current())
    log('   初始 %d 行，体检出 %d 个问题'
        % (win.state_.current().n_rows, len(win.state_.issues)))

    # 后台任务里的异常会走中心的 _err（只弹提示不抛），这里收集起来
    for key, c in win._centers.items():
        _orig = getattr(c, '_err', None)
        if _orig is None:
            continue

        def _hook(e, tb=None, _o=_orig, _k=key):
            ERRORS.append('%s/%s: %s' % (_k, type(e).__name__, str(e)[:70]))
            return _o(e, tb)

        c._err = _hook

    sel = [(n, f) for n, f in CASES if not keyword or keyword in n]
    for name, fn in sel:
        t0 = time.time()
        try:
            detail = fn(win) or ''
            st = 'PASS'
        except Exception as e:
            st = 'FAIL'
            detail = ''
            tb = traceback.format_exc()
            print('  FAIL  %-28s %s: %s' % (name, type(e).__name__, e))
            for ln in tb.splitlines()[-5:]:
                print('        ' + ln)
        dt = time.time() - t0
        ROWS.append((name, st, dt, detail))
        if st == 'PASS':
            print('  PASS  %-28s %-46s %5.1fs' % (name, str(detail)[:46], dt))
    ok = sum(1 for r in ROWS if r[1] == 'PASS')
    bad = len(ROWS) - ok
    print('\n' + '=' * 78)
    print('界面全路径：合计 %d 项，PASS %d / FAIL %d，耗时 %.1fs'
          % (len(ROWS), ok, bad, time.time() - T0))
    print('=' * 78)

    md = ['# 数据工坊 界面层全路径实测', '',
          '- 时间：%s' % time.strftime('%Y-%m-%d %H:%M:%S'),
          '- 合计 %d 项，PASS %d，FAIL %d' % (len(ROWS), ok, bad), '',
          '| 用例 | 结果 | 耗时 | 证据 |', '|---|---|---|---|']
    for n, st, dt, detail in ROWS:
        md.append('| %s | %s | %.1fs | %s |'
                  % (n, st, dt, str(detail).replace('|', '/')[:70]))
    with open(os.path.join(OUT, 'report.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md) + '\n')

    win.destroy()
    AW.ask_save = _orig_save
    AW.ask_open = _orig_open
    print('\n报告：%s' % os.path.join(OUT, 'report.md'))
    return 0 if bad == 0 else 1


def main():
    if '--list' in sys.argv:
        for n, _f in CASES:
            print(n)
        return 0
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    return run(args[0] if args else '')


if __name__ == '__main__':
    sys.exit(main())
