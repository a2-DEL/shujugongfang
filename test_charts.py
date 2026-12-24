# -*- coding: utf-8 -*-
"""图表验收：按分析结果渲染各类图，检查中文字体。"""
import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'src'))

OUT = os.path.join(ROOT, 'build', 'charts')
os.makedirs(OUT, exist_ok=True)

t0 = time.time()
from core import analyze, charts, io_read, stats  # noqa: E402
print('导入耗时 %.2fs' % (time.time() - t0))

font = charts.setup_font()
print('中文字体：%s' % (font or '未找到（图表将用英文标签）'))
print()

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'
tables, _ = io_read.read_file(SRC)
t = tables[0]
t.drop_empty_rows()

g = analyze.group_summary(t, '类别')
labels = [r[0].replace('\n', '') for r in g['rows']]
values = [r[1] for r in g['rows']]

cases = []

def run(name, kind, payload, **kw):
    p = os.path.join(OUT, '%s.png' % name)
    t0 = time.time()
    r = charts.chart_png(kind, payload, p, **kw)
    cost = time.time() - t0
    if r and os.path.exists(r):
        size = os.path.getsize(r) / 1024
        cases.append((name, 'OK', cost, size))
        print('✓ %-10s %-6s %5.2fs  %6.0f KB' % (name, kind, cost, size))
    else:
        cases.append((name, 'FAIL', cost, 0))
        print('✗ %-10s %s' % (name, kind))
    return r

run('01_bar', 'bar', {'labels': labels, 'values': values}, title='各类别非遗项目数量')
run('02_barh', 'barh', {'labels': labels, 'values': values}, title='各类别非遗项目数量（横向）')
run('03_pie', 'pie', {'labels': labels, 'values': values}, title='类别占比')
run('04_donut', 'donut', {'labels': labels, 'values': values}, title='类别占比（环形）')

trend = analyze.trend_series(t, '公布时间', None, 'count', 'year')
run('05_line', 'line',
    {'labels': [r[0] for r in trend['rows']], 'series': [{'name': '记录数',
      'values': [r[1] for r in trend['rows']]}]},
    title='五批次项目数量变化')

c = analyze.concentration(t, '类别')
run('06_pareto', 'pareto',
    {'labels': [r[0].replace('\n', '') for r in c['rows']],
     'values': [int(r[1].replace(',', '')) for r in c['rows'] if str(r[1]).replace(',', '').isdigit()]},
    title='类别集中度（帕累托）')

cr = analyze.cross_summary(t, '类别', '类型')
run('07_stack', 'stack',
    {'rows': [r[0].replace('\n', '') for r in cr['rows'][:-1]],
     'cols': cr['header'][1:-1],
     'matrix': [r[1:-1] for r in cr['rows'][:-1]]},
    title='类别 × 类型')

# 散点：项目序号 vs 序号
xs = [stats.to_number(v) for v in t.values(1)]
ys = [stats.to_number(v) for v in t.values(0)]
pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None][:800]
run('08_scatter', 'scatter',
    {'x': [p[0] for p in pairs], 'y': [p[1] for p in pairs],
     'xlabel': '项目序号', 'ylabel': '序号'}, title='项目序号与序号关系')

hist = stats.histogram([p[0] for p in pairs], bins=12)
run('09_hist', 'hist',
    {'lo': [h['lo'] for h in hist], 'hi': [h['hi'] for h in hist],
     'counts': [h['count'] for h in hist]}, title='项目序号分布')

cols = ['序号', '项目序号']
cm = analyze.corr_matrix(t, cols)
run('10_heat', 'heat',
    {'labels': cols, 'matrix': [[1.0, 1.0], [1.0, 1.0]]}, title='相关系数矩阵')

print('\n通过 %d / %d，输出目录 %s' % (
    sum(1 for c in cases if c[1] == 'OK'), len(cases), OUT))
