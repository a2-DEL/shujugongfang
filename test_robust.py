# -*- coding: utf-8 -*-
"""健壮性测试：专测「乱用会不会崩」。

test_matrix.py 验的是「正确用法算得对」，test_ui_full.py 验的是「正常路径走得通」。
这个脚本验的是第三种情况：**没数据就点、数据很脏、手快连点、中途关窗**，
这些才是用户实际踩到崩溃 / 闪退 / 无反应的场景。

判定标准：任何一次调用都不允许把异常抛到事件循环之外。要么正常处理，
要么给出人能看懂的提示 —— 两者都算 PASS。

用法：
    python test_robust.py            全跑
    python test_robust.py 空数据      只跑某一组
"""
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'src'))
os.environ.setdefault('DW_ASSETS', os.path.join(HERE, 'assets'))
os.environ.setdefault('DW_FX', '0')

import tkinter as tk
from tkinter import messagebox

import pandas as pd

import app.widgets as W
from app.main_window import MainWindow
from core.table import Table

OUT = os.path.join(HERE, 'build', 'robust')
os.makedirs(OUT, exist_ok=True)

RESULTS = []
ERRORS = []
DIALOGS = []


def case(group, name):
    def deco(fn):
        RESULTS.append((group, name, fn))
        return fn
    return deco


def C(win, key):
    """切到某个中心并返回它（界面里没有 show_center 这个方法）。"""
    win.show(key)
    win.update()
    return win._centers[key]


# ---------------------------------------------------------------- 打补丁
def patch_dialogs():
    """把所有会弹模态框的入口接管掉，否则自动化会被卡死。"""
    def rec(kind):
        def f(title=None, message=None, **kw):
            DIALOGS.append((kind, str(title), str(message)))
            return 'ok'
        return f

    for name in ('showinfo', 'showwarning', 'showerror'):
        setattr(messagebox, name, rec(name))
    messagebox.askyesno = lambda *a, **k: True
    messagebox.askokcancel = lambda *a, **k: True

    W.ask_save = lambda *a, **k: os.path.join(OUT, 'x.xlsx')
    W.ask_open = lambda *a, **k: os.path.join(OUT, 'x.xlsx')


def patch_centers(win):
    """把后台异常收集起来，不让它悄悄消失。"""
    import app.centers.base as B
    orig = B.CenterBase._err

    def _err(self, msg):
        ERRORS.append(str(msg))
        try:
            orig(self, msg)
        except Exception:
            pass

    B.CenterBase._err = _err


# ---------------------------------------------------------------- 脏数据
def t_empty():
    return Table('空表', ['A', 'B', 'C'], [])


def t_onecol():
    return Table('单列', ['名称'], [['甲'], ['乙'], ['丙']])


def t_allnull():
    return Table('全空值', ['A', 'B'], [[None, None], ['', '  '], [None, '']])


def t_weird():
    rows = [
        ['😀表情😀', '一二三四五六七八九十' * 20, 1],
        ['\u200b零宽', '\u3000全角空格\u3000', 2],
        ['<script>alert(1)</script>', '引号"\'混用', 3],
        ['\x00控制符', '制表\t符\n换行', 4],
        ['𠀀生僻字', 'a' * 500, 5],
    ]
    return Table('怪字符', ['名称', '长文本', '数值'], rows)


def t_dupcol():
    return Table('重名列', ['A', 'A', 'B'], [[1, 2, 3], [4, 5, 6]])


def t_typo():
    return Table('类型混乱', ['混合'], [['1'], ['abc'], ['2024-01-01'], ['1.5万'], [None]])


DIRTY = [('空表', t_empty), ('单列', t_onecol), ('全空值', t_allnull),
         ('怪字符', t_weird), ('重名列', t_dupcol), ('类型混乱', t_typo)]


# ---------------------------------------------------------------- 组 1：无数据点按钮
@case('01 无数据', '导入页 读文件')
def _(win):
    c = C(win, 'import')
    # 导入页没有 _pick_file，真实入口是 _open / _read，按存在的方法挑
    for name in ('_open', '_read', '_pick', '_choose'):
        fn = getattr(c, name, None)
        if callable(fn):
            fn()
            return


@case('01 无数据', '体检 开始')
def _(win):
    c = C(win, 'diagnose')
    c.refresh()          # 没数据时 refresh 会提前返回，按钮压根不建
    c._run()


@case('01 无数据', '清洗 全部操作')
def _(win):
    from core import clean as CL
    c = C(win, 'clean')
    for fn in ('_apply', '_dedupe', '_build_plan',
               '_rollback_all', '_redo_diagnose', '_export'):
        getattr(c, fn)()
    c._select(True)
    c._select(False)
    # _manual 收的是 op key；op_catalog 返回 dict 列表
    for item in CL.op_catalog():
        c._manual(item['op'])
    c._fill()


@case('01 无数据', '转换 全部操作')
def _(win):
    from app.centers.transform_center import OPS
    c = C(win, 'transform')
    for o in OPS:
        c._pick(o)       # _pick 收整个 dict，不是 key
        c._exec()
    c._export()
    c._undo()


@case('01 无数据', '统计 智能+逐个')
def _(win):
    from app.centers.stats_center import ANALYSES
    c = C(win, 'stats')
    c._auto()
    for a in ANALYSES:
        c.type_var.set(a[1])
        c._on_type()
        c._run()
    c._clear()


@case('01 无数据', '图表 十种')
def _(win):
    from app.centers.chart_center import KINDS
    c = C(win, 'charts')
    for k in KINDS:
        c._pick(k)
        c._draw()
    c._save()


@case('01 无数据', '地理编码 三项')
def _(win):
    c = C(win, 'geocode')
    c._forward()
    c._reverse()
    c._convert()
    c._export_fail()


@case('01 无数据', 'GIS 生成+七项+导出')
def _(win):
    from app.centers.gis_center import FUNCS
    c = C(win, 'gis')
    c._prepare()
    for f in FUNCS:
        c._pick(f)
        c._run()
    c._export_gdf()


@case('01 无数据', '产业 七项')
def _(win):
    from app.centers.industry_center import FUNCS
    c = C(win, 'industry')
    for f in FUNCS:
        c._pick(f)
        c._run()
    c._add_report()


@case('01 无数据', '报告 一键生成')
def _(win):
    c = C(win, 'report')
    c._build_all()


# ---------------------------------------------------------------- 组 2：脏数据
def _load(win, tbl):
    win.state_.set_tables('脏数据.xlsx', [tbl])


@case('02 脏数据', '空表 体检+清洗+统计+图表')
def _(win):
    from app.centers.chart_center import KINDS
    from app.centers.stats_center import ANALYSES
    _load(win, t_empty())
    d = C(win, 'diagnose')
    d._run()
    c = C(win, 'clean')
    c._build_plan()
    c._apply()
    s = C(win, 'stats')
    s._auto()
    for a in ANALYSES:
        s.type_var.set(a[1])
        s._on_type()
        s._run()
    ch = C(win, 'charts')
    for k in KINDS:
        ch._pick(k)
        ch._draw()


@case('02 脏数据', '单列表 全链路')
def _(win):
    from app.centers.chart_center import KINDS
    from app.centers.transform_center import OPS
    _load(win, t_onecol())
    C(win, 'diagnose')._run()
    c = C(win, 'transform')
    # _pick 收整个 dict
    c._pick([o for o in OPS if o['key'] == 'filter'][0])
    c._exec()
    s = C(win, 'stats')
    s._auto()
    ch = C(win, 'charts')
    for k in KINDS:
        ch._pick(k)
        ch._draw()


@case('02 脏数据', '全空值表 全链路')
def _(win):
    _load(win, t_allnull())
    C(win, 'diagnose')._run()
    c = C(win, 'clean')
    c._build_plan()
    c._apply()
    C(win, 'stats')._auto()
    C(win, 'charts')._draw()


@case('02 脏数据', '怪字符表 全链路')
def _(win):
    from app.centers.chart_center import KINDS
    _load(win, t_weird())
    C(win, 'diagnose')._run()
    c = C(win, 'clean')
    c._build_plan()
    c._apply()
    s = C(win, 'stats')
    s._auto()
    ch = C(win, 'charts')
    for k in KINDS:
        ch._pick(k)
        ch._draw()
    C(win, 'transform')._exec()


@case('02 脏数据', '重复列名 全链路')
def _(win):
    _load(win, t_dupcol())
    C(win, 'diagnose')._run()
    C(win, 'stats')._auto()
    C(win, 'charts')._draw()
    from app.centers.transform_center import OPS as TOPS
    t = C(win, 'transform')
    t._pick([o for o in TOPS if o['key'] == 'dedupe'][0])
    t._exec()


@case('02 脏数据', '类型混乱列 全链路')
def _(win):
    from app.centers.chart_center import KINDS
    _load(win, t_typo())
    C(win, 'diagnose')._run()
    s = C(win, 'stats')
    s._auto()
    ch = C(win, 'charts')
    for k in KINDS:
        ch._pick(k)
        ch._draw()


# ---------------------------------------------------------------- 组 3：手快连点
@case('03 连点', '统计 连点 12 次')
def _(win):
    s = C(win, 'stats')
    for _i in range(12):
        s._auto()
        win.update()
    # 必须收尾：后台任务跑完，界面回到空闲
    t0 = time.time()
    while not s.idle() and time.time() - t0 < 120:
        win.update()
        time.sleep(0.05)
    if not s.idle():
        raise RuntimeError('后台任务 120 秒未收尾')


@case('03 连点', '图表 连点 12 次')
def _(win):
    from app.centers.chart_center import KINDS
    ch = C(win, 'charts')
    bar = [k for k in KINDS if k[0] == 'bar'][0]
    ch._pick(bar)
    for _i in range(12):
        ch._draw()
        win.update()
    t0 = time.time()
    while not ch.idle() and time.time() - t0 < 120:
        win.update()
        time.sleep(0.05)
    if not ch.idle():
        raise RuntimeError('后台任务 120 秒未收尾')


@case('03 连点', '切页 十中心快速往返 3 轮')
def _(win):
    from app.main_window import CENTERS
    for _r in range(3):
        for item in CENTERS:
            win.show(item[0])
            win.update()


@case('03 连点', '缩放 40 次')
def _(win):
    w0, h0 = win.winfo_width(), win.winfo_height()
    for i in range(40):
        dw = -60 + (i % 7) * 20
        dh = -40 + (i % 5) * 20
        try:
            win.geometry('%dx%d' % (w0 + dw, h0 + dh))
        except Exception:
            pass
        win.update()
    win.geometry('%dx%d' % (w0, h0))
    win.update()


# ---------------------------------------------------------------- 组 4：后台未完成就切走
@case('04 中途切走', '分析跑到一半切页')
def _(win):
    from app.main_window import CENTERS
    s = C(win, 'stats')
    s._auto()
    for item in CENTERS[:6]:
        win.show(item[0])
        win.update()
    win.show('stats')
    t0 = time.time()
    while not s.idle() and time.time() - t0 < 120:
        win.update()
        time.sleep(0.05)


@case('04 中途切走', 'GIS 生成中途切页')
def _(win):
    g = C(win, 'gis')
    g._prepare()
    win.show('industry')
    win.update()
    win.show('gis')
    t0 = time.time()
    while not g.idle() and time.time() - t0 < 180:
        win.update()
        time.sleep(0.05)


# ---------------------------------------------------------------- 组 5：窗口关闭
@case('05 关闭', '后台任务进行中直接销毁窗口')
def _(win):
    s = C(win, 'stats')
    s._auto()
    win.update()
    win.destroy()          # 后台线程还在跑，窗口先没了
    # 给后台线程一点时间收尾，确认不会因为往已销毁控件 post 而崩
    time.sleep(2.0)
    return 'closed'


# ---------------------------------------------------------------- runner
def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    patch_dialogs()

    win = MainWindow(splash=False)
    patch_centers(win)
    win.geometry('1280x820+40+30')
    win.update()

    done = fail = 0
    t_all = time.time()
    print('=' * 78)
    print('数据工坊 · 健壮性测试（乱用会不会崩）')
    print('=' * 78)

    for group, name, fn in RESULTS:
        if only and only not in group:
            continue
        ERRORS.clear()
        DIALOGS.clear()
        t0 = time.time()
        status = 'PASS'
        detail = ''
        try:
            r = fn(win)
            if r == 'closed':
                # 这个用例自己把窗口关了，后面的用例要换新窗口
                win = MainWindow(splash=False)
                patch_centers(win)
                win.geometry('1280x820+40+30')
                win.update()
                detail = '窗口已销毁且未崩溃'
        except Exception as e:
            status = 'FAIL'
            detail = '%s: %s' % (type(e).__name__, e)
            traceback.print_exc()
        dt = time.time() - t0
        if ERRORS:
            detail = (detail + ' | 后台报错 %d 条: %s'
                      % (len(ERRORS), '; '.join(ERRORS[:2]))).strip(' |')
        if status == 'PASS':
            done += 1
        else:
            fail += 1
        print('  %-6s %-14s %-28s %6.1fs  %s'
              % (status, group, name, dt, detail))

    try:
        win.destroy()
    except Exception:
        pass

    total = time.time() - t_all
    print('=' * 78)
    print('健壮性：合计 %d 项，PASS %d / FAIL %d，耗时 %.1fs'
          % (done + fail, done, fail, total))

    rp = os.path.join(OUT, 'report.md')
    with open(rp, 'w', encoding='utf-8') as f:
        f.write('# 数据工坊 · 健壮性测试\n\n')
        f.write('合计 %d 项：PASS %d / FAIL %d，耗时 %.1fs\n\n'
                % (done + fail, done, fail, total))
        f.write('判定：任何调用都不允许把异常抛到事件循环之外。'
                '要么正常处理，要么给出人能看懂的提示。\n\n')
    print('报告：%s' % rp)
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
