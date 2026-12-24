# -*- coding: utf-8 -*-
"""分析层验收：在真实名录数据上跑自动分析计划。"""
import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from core import analyze, io_read  # noqa: E402

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'

tables, _ = io_read.read_file(SRC)
t = tables[0]
t.drop_empty_rows()
print('基础表 %d 行 × %d 列\n' % (t.n_rows, t.n_cols))

t0 = time.time()
plan = analyze.auto_analyses(t)
print('自动分析计划（%.2fs）：' % (time.time() - t0))
for name, kw in plan:
    print('   %-14s %s' % (name, kw))
print()

t0 = time.time()
results = analyze.run_plan(t, plan)
print('执行 %d 项分析，耗时 %.2fs\n' % (len(results), time.time() - t0))

for r in results:
    print('─' * 74)
    print('【%s】' % r['title'])
    print('说明：%s' % r['note'])
    if r['header']:
        print(' | '.join(str(h)[:12] for h in r['header']))
        for row in r['rows'][:8]:
            print(' | '.join(str(v)[:12] for v in row))
        if len(r['rows']) > 8:
            print(' … 共 %d 行' % len(r['rows']))
    if r['chart']:
        print('图表建议：%s' % r['chart'])
    for f in r['findings']:
        print('  · %s' % f)
    print()
