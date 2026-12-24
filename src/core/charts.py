# -*- coding: utf-8 -*-
"""
charts.py —— 图表

两条输出通道：
  ① to_png()      matplotlib（Agg 后端）渲染 PNG，给 Word 报告用
  ② to_excel()    openpyxl 原生图表，给 Excel 报告用（体积零增加，Excel 里可继续编辑）

配色与界面一致：中国红主色 + 低饱和辅助色，白底、弱网格，不花哨。
"""

from __future__ import annotations

import os

__all__ = ['setup_font', 'chart_png', 'add_excel_chart', 'PALETTE', 'PRIMARY']

PRIMARY = '#B01E23'
PALETTE = ['#B01E23', '#D9704A', '#E3A857', '#7A9A6E', '#4A7C9E',
           '#8B6A9E', '#5D8A8A', '#B0877A', '#9E9E9E', '#C4956A']

_FONT_READY = None
_FONT_NAME = None


def setup_font():
    """注册中文字体。返回实际使用的字体名，找不到返回 None。

    三端候选：
      Windows  微软雅黑 / 黑体 / 等线 / 宋体（C:\\Windows\\Fonts）
      macOS    苹方 PingFang SC / 冬青黑体 Hiragino Sans GB / 华文黑体
      Linux    Noto Sans CJK SC / 文泉驿微米黑 / 文泉驿正黑 / Droid Sans Fallback
    都不在时退化成英文标签，绝不出现"□□□"这种方块字。
    """
    global _FONT_READY, _FONT_NAME
    if _FONT_READY is not None:
        return _FONT_NAME

    try:
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib import font_manager, rcParams
    except ImportError:
        _FONT_READY = False
        return None

    rcParams['axes.unicode_minus'] = False

    try:
        from .sysenv import cjk_font_files, cjk_font_names
        files = cjk_font_files()
        names = cjk_font_names()
    except Exception:
        files, names = [], []

    # 1) 直接按字体文件注册（最稳：不依赖 matplotlib 自己的系统字体缓存）
    for p in files:
        if not os.path.exists(p):
            continue
        try:
            font_manager.fontManager.addfont(p)
            name = font_manager.FontProperties(fname=p).get_name()
            if not name:
                continue
            rcParams['font.sans-serif'] = [name] + [
                f for f in rcParams['font.sans-serif'] if f != name]
            _FONT_READY = True
            _FONT_NAME = name
            return name
        except Exception:
            continue

    # 2) 字体文件没命中，再看 matplotlib 已经扫描到的字体族名
    try:
        have = {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        have = set()
    for name in names:
        if name in have:
            rcParams['font.sans-serif'] = [name] + [
                f for f in rcParams['font.sans-serif'] if f != name]
            _FONT_READY = True
            _FONT_NAME = name
            return name

    _FONT_READY = False
    return None


def _new_fig(width=7.2, height=4.0):
    import matplotlib.pyplot as plt
    from matplotlib import rcParams

    setup_font()
    rcParams['figure.facecolor'] = 'white'
    rcParams['axes.facecolor'] = 'white'
    rcParams['axes.edgecolor'] = '#DDDDDD'
    rcParams['axes.labelcolor'] = '#444444'
    rcParams['xtick.color'] = '#555555'
    rcParams['ytick.color'] = '#555555'
    rcParams['font.size'] = 10

    fig, ax = plt.subplots(figsize=(width, height))
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y', color='#EEEEEE', linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def _save(fig, out_path, dpi=160):
    fig.tight_layout()
    fig.savefig(out_path, dpi=dpi, bbox_inches='tight', facecolor='white')
    import matplotlib.pyplot as plt
    plt.close(fig)
    return out_path


def _short(label, limit=12):
    s = str(label).replace('\n', '').replace('\r', '')
    return s if len(s) <= limit else s[:limit - 1] + '…'


def _wrap(label, width=5):
    """长标签折成多行，避免相邻标签互相压住（如「传统体育、游艺与杂技」）。"""
    s = str(label).replace('\n', '').replace('\r', '')
    if len(s) <= width:
        return s
    return '\n'.join(s[i:i + width] for i in range(0, len(s), width))


# --------------------------------------------------------------------------
# 各类图
# --------------------------------------------------------------------------

def chart_png(kind, payload, out_path, title='', width=7.2, height=4.0, **kw):
    """统一入口。payload 结构随 kind 不同而不同。

    kind:
      bar / barh      {'labels': [...], 'values': [...]}
      line            {'labels': [...], 'series': [{name, values}]}
      pie / donut     {'labels': [...], 'values': [...]}
      scatter         {'x': [...], 'y': [...], 'xlabel','ylabel'}
      hist            {'lo': [...], 'hi': [...], 'counts': [...]}
      stack           {'rows': [...], 'cols': [...], 'matrix': [[...]]}
      heat            {'labels': [...], 'matrix': [[...]]}
      pareto          {'labels': [...], 'values': [...]}
    """
    setup_font()
    fn = {
        'bar': _bar, 'barh': _barh, 'line': _line, 'pie': _pie, 'donut': _pie,
        'scatter': _scatter, 'hist': _hist, 'stack': _stack,
        'heat': _heat, 'pareto': _pareto,
    }.get(kind)
    if fn is None:
        return None

    fig, ax = _new_fig(width, height)
    try:
        fn(ax, payload, **kw)
    except Exception:
        import matplotlib.pyplot as plt
        plt.close(fig)
        return None

    if title:
        ax.set_title(title, fontsize=12.5, color='#1F1F1F', pad=12, fontweight='bold')
    return _save(fig, out_path)


def _bar(ax, p, top=None):
    labels = [_wrap(x) for x in p['labels']]
    values = p['values']
    if top and len(labels) > top:
        labels, values = labels[:top], values[:top]
    colors = [PRIMARY] + [PALETTE[i % len(PALETTE)] for i in range(1, len(labels))]
    bars = ax.bar(labels, values, color=colors[:len(labels)], width=0.62)
    ax.grid(axis='x', visible=False)
    for b, v in zip(bars, values):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), _fmt(v),
                ha='center', va='bottom', fontsize=8.5, color='#555555')
    ax.set_ylim(0, max(values) * 1.18 if values and max(values) > 0 else 1)
    ax.tick_params(axis='x', labelrotation=0, labelsize=8.5)


def _barh(ax, p, top=15):
    labels = [_short(x, 20) for x in p['labels']]
    values = p['values']
    if len(labels) > top:
        labels, values = labels[:top], values[:top]
    labels = labels[::-1]
    values = values[::-1]
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
    colors[-1] = PRIMARY
    bars = ax.barh(labels, values, color=colors, height=0.66)
    ax.grid(axis='x', color='#EEEEEE', linewidth=0.8)
    ax.grid(axis='y', visible=False)
    for b, v in zip(bars, values):
        ax.text(b.get_width(), b.get_y() + b.get_height() / 2, '  ' + _fmt(v),
                va='center', fontsize=8.5, color='#555555')
    ax.set_xlim(0, max(values) * 1.15 if values and max(values) > 0 else 1)
    ax.tick_params(axis='y', labelsize=9)


def _line(ax, p):
    labels = [_short(x) for x in p['labels']]
    series = p.get('series') or [{'name': '', 'values': p.get('values', [])}]
    for i, s in enumerate(series):
        color = PALETTE[i % len(PALETTE)]
        ax.plot(labels, s['values'], marker='o', markersize=4.5, linewidth=2,
                color=color, label=s.get('name') or None)
        for x, y in zip(labels, s['values']):
            if len(labels) <= 12:
                ax.text(x, y, _fmt(y), ha='center', va='bottom',
                        fontsize=8, color='#666666')
    ax.grid(axis='x', visible=False)
    if len(series) > 1 or (series and series[0].get('name')):
        ax.legend(frameon=False, fontsize=9)
    ax.tick_params(axis='x', labelrotation=0 if len(labels) <= 8 else 45, labelsize=9)
    vals = [v for s in series for v in s['values'] if isinstance(v, (int, float))]
    if vals:
        ax.set_ylim(min(vals) * 0.9 if min(vals) > 0 else min(vals) * 1.1,
                    max(vals) * 1.12)


def _pie(ax, p, donut=False, top=8):
    labels = [_short(x, 10) for x in p['labels']]
    values = p['values']
    if len(labels) > top:
        labels = labels[:top] + ['其他']
        values = values[:top] + [sum(values[top:])]
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
    wedges, _t, autotexts = ax.pie(
        values, labels=labels, colors=colors, autopct='%1.1f%%',
        startangle=90, counterclock=False,
        wedgeprops={'width': 0.42 if donut else 1.0, 'edgecolor': 'white', 'linewidth': 1.2},
        textprops={'fontsize': 9},
    )
    for t in autotexts:
        t.set_fontsize(8.5)
        t.set_color('#333333')
    ax.axis('equal')


def _scatter(ax, p):
    ax.scatter(p['x'], p['y'], s=26, color=PRIMARY, alpha=0.55, edgecolors='white',
               linewidths=0.5)
    ax.grid(axis='both', color='#EEEEEE', linewidth=0.8)
    if p.get('xlabel'):
        ax.set_xlabel(p['xlabel'], fontsize=9.5)
    if p.get('ylabel'):
        ax.set_ylabel(p['ylabel'], fontsize=9.5)


def _hist(ax, p):
    counts = p['counts']
    labels = ['%s~%s' % (_short(p['lo'][i], 7), _short(p['hi'][i], 7))
              for i in range(len(counts))]
    bars = ax.bar(range(len(counts)), counts, color=PRIMARY, width=0.82, alpha=0.88)
    ax.set_xticks(range(len(counts)))
    ax.set_xticklabels(labels, rotation=45 if len(labels) > 6 else 0,
                       ha='right' if len(labels) > 6 else 'center', fontsize=8.5)
    ax.grid(axis='x', visible=False)
    for b, v in zip(bars, counts):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), str(v),
                ha='center', va='bottom', fontsize=8, color='#555555')


def _stack(ax, p):
    rows = [_short(r, 10) for r in p['rows']]
    cols = p['cols']
    matrix = p['matrix']
    bottom = [0] * len(rows)
    for j, c in enumerate(cols):
        vals = [matrix[i][j] for i in range(len(rows))]
        ax.bar(rows, vals, bottom=bottom, color=PALETTE[j % len(PALETTE)],
               label=_short(c, 8), width=0.62)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.grid(axis='x', visible=False)
    ax.legend(frameon=False, fontsize=8.5, ncol=min(4, len(cols)),
              loc='upper right')
    ax.tick_params(axis='x', labelrotation=0 if len(rows) <= 6 else 30, labelsize=9)


def _heat(ax, p):
    """热力矩阵。

    payload 两种写法：
      方阵（相关矩阵）    {'labels': [...], 'matrix': n×n}
      一般矩阵（行列不同） {'row_labels': [...], 'col_labels': [...], 'matrix': r×c}
    """
    matrix = p.get('matrix') or []
    nrows = len(matrix)
    ncols = len(matrix[0]) if nrows else 0

    col_labels = p.get('col_labels') or p.get('labels') or []
    row_labels = p.get('row_labels') or []

    if not col_labels:
        col_labels = ['列%d' % (j + 1) for j in range(ncols)]
    if not row_labels:
        # 旧用法只有 labels：方阵时行列同名，否则按行编号
        row_labels = (col_labels if len(col_labels) == nrows
                      else ['第%d行' % (i + 1) for i in range(nrows)])

    data = []
    for i in range(nrows):
        line = []
        for j in range(ncols):
            v = matrix[i][j] if j < len(matrix[i]) else None
            if v is None or v == '':
                line.append(0.0)
                continue
            try:
                line.append(float(v))
            except (TypeError, ValueError):
                line.append(0.0)
        data.append(line)

    vals = [v for row in data for v in row]
    vmax = max(abs(v) for v in vals) if vals else 1
    vmax = vmax or 1

    ax.imshow(data, cmap='RdBu_r', vmin=-vmax, vmax=vmax, aspect='auto')
    ax.set_xticks(range(ncols))
    ax.set_yticks(range(nrows))
    ax.set_xticklabels([_short(l, 8) for l in col_labels[:ncols]],
                       rotation=45, ha='right', fontsize=8.5)
    ax.set_yticklabels([_short(l, 8) for l in row_labels[:nrows]], fontsize=8.5)
    ax.grid(False)

    # 单元格太密时不写字，避免糊成一片
    show_text = nrows * ncols <= 200
    for i in range(nrows):
        for j in range(ncols):
            v = data[i][j]
            if not show_text:
                continue
            ax.text(j, i, _fmt(v), ha='center', va='center', fontsize=7.5,
                    color='white' if abs(v) > vmax * 0.6 else '#333333')


def _pareto(ax, p, top=12):
    labels = [_wrap(x, 5) for x in p['labels'][:top]]
    values = p['values'][:top]
    total = sum(values) or 1
    cum = []
    acc = 0.0
    for v in values:
        acc += v
        cum.append(acc / total * 100)

    bars = ax.bar(labels, values, color=PRIMARY, width=0.6, alpha=0.9)
    ax.set_ylabel('数值', fontsize=9.5, color='#666666')
    for b, v in zip(bars, values):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), _fmt(v),
                ha='center', va='bottom', fontsize=8, color='#555555')

    ax2 = ax.twinx()
    ax2.plot(labels, cum, color='#4A7C9E', marker='o', markersize=4, linewidth=1.8)
    ax2.set_ylim(0, 108)
    ax2.set_ylabel('累计占比 %', fontsize=9.5, color='#4A7C9E')
    ax2.tick_params(axis='y', colors='#4A7C9E', labelsize=8.5)
    ax2.spines['top'].set_visible(False)
    for x, y in zip(labels, cum):
        ax2.text(x, y, '%.0f%%' % y, ha='center', va='bottom',
                 fontsize=7.5, color='#4A7C9E')
    ax.grid(axis='x', visible=False)
    ax.tick_params(axis='x', labelrotation=0 if len(labels) <= 6 else 30, labelsize=9)


def _fmt(v):
    if isinstance(v, float):
        return ('%.2f' % v).rstrip('0').rstrip('.')
    if isinstance(v, int):
        return '{:,}'.format(v)
    return str(v)


# --------------------------------------------------------------------------
# Excel 原生图表
# --------------------------------------------------------------------------

def add_excel_chart(ws, spec, data_ws, anchor='J2', title=None):
    """在 ws 上插入一个引用 data_ws 区域的 openpyxl 原生图表。

    约定：data_ws 的 A 列是类别，B 列（及以后）是数值，第 1 行是表头。
    """
    try:
        from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    except ImportError:
        return None

    kind = spec.get('type', 'bar')
    n_rows = spec.get('_rows', 0)
    n_cols = spec.get('_cols', 2)
    if n_rows <= 0:
        return None

    data = Reference(data_ws, min_col=2, max_col=max(2, n_cols), min_row=1, max_row=n_rows + 1)
    cats = Reference(data_ws, min_col=1, min_row=2, max_row=n_rows + 1)

    try:
        if kind in ('pie', 'donut'):
            ch = PieChart()
        elif kind == 'line':
            ch = LineChart()
        else:
            ch = BarChart()
            ch.type = 'col' if kind != 'barh' else 'bar'
            ch.style = 2

        ch.add_data(data, titles_from_data=True)
        ch.set_categories(cats)
        ch.title = title or spec.get('title', '')
        ch.height = 8.5
        ch.width = 16
        if hasattr(ch, 'y_axis'):
            ch.y_axis.majorGridlines = None
        ws.add_chart(ch, anchor)
        return ch
    except Exception:
        return None
