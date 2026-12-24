# -*- coding: utf-8 -*-
"""用真实名录数据验证清洗层与地理编码批量接口。"""
import sys, time
sys.path.insert(0, r'D:\非遗物流\数据工坊\src')

from core import io_read, clean, geocode
from core.table import Table

PATH = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'

t0 = time.time()
tables, meta = io_read.read_file(PATH)
t = tables[0]
print('读取: %.2fs  %s  %d行 × %d列' % (time.time() - t0, t.name, t.n_rows, t.n_cols))
print('表头: %s' % t.header)

t0 = time.time()
issues = clean.diagnose(t)
print('\n体检: %.2fs  发现 %d 个问题' % (time.time() - t0, len(issues)))
for i in issues:
    print('  [%s] %-36s 影响 %-6d %s' % (i.severity, i.title, i.count,
                                        ('→ ' + i.fix_op) if i.fix_op else ''))
    if i.sample:
        print('       样例: %s' % ' | '.join(map(str, i.sample[:3])))

s = clean.CleanSession(t)
plan = s.recommended_plan(issues)
print('\n推荐方案 %d 条' % len(plan))
for op, params, why in plan:
    print('  %-24s %s' % (op, why[:70]))

t0 = time.time()
done = s.apply_all([(op, p) for op, p, _ in plan])
print('\n执行: %.2fs  完成 %d 步' % (time.time() - t0, len(done)))
for a in s.log:
    print('  %-14s %s' % (a.title, (a.detail or a.note)[:70]))
print('结果: %d 行 × %d 列（原 %d × %d）'
      % (s.table.n_rows, s.table.n_cols, s.original.n_rows, s.original.n_cols))
print('总览: %s' % s.summary())

# 地理编码批量接口验证
print('\n' + '=' * 60)
col = '申报地区或单位'
if s.table.col_index(col) < 0:
    print('没有列 %s，现有：%s' % (col, s.table.header))
else:
    ci = s.table.col_index(col)
    vals = [r[ci] for r in s.table.rows if str(r[ci]).strip()]
    print('地址列 %s：%d 个非空值' % (col, len(vals)))
    print('样例: %s' % vals[:5])
    t0 = time.time()
    try:
        geo_table, stat = geocode.geocode_table(s.table, col)
        el = time.time() - t0
        print('批量地理编码: %.2fs' % el)
        print('结果表 %d 行 × %d 列' % (geo_table.n_rows, geo_table.n_cols))
        print('追加列: %s' % geo_table.header[-7:])
        print('统计: total=%d ok=%d partial=%d fail=%d manual=%d'
              % (stat['total'], stat['ok'], stat['partial'], stat['fail'], stat['manual']))
        if stat['total']:
            print('成功率: %.1f%%'
                  % ((stat['ok'] + stat['partial']) / stat['total'] * 100))
        if stat['failed']:
            print('失败清单（前 8 条）:')
            for f in stat['failed'][:8]:
                print('  第%d行 %r → %s' % (f['row'], f['address'], f['reason']))
        print('前 5 行结果:')
        for r in geo_table.rows[:5]:
            print('  %s' % r[-7:])
        # 覆盖的省市区
        pi = geo_table.col_index('地理_省')
        ci2 = geo_table.col_index('地理_区县')
        provs = sorted(set(r[pi] for r in geo_table.rows if str(r[pi]).strip()))
        dists = sorted(set(r[ci2] for r in geo_table.rows if str(r[ci2]).strip()))
        print('覆盖: %d 个省级, %d 个区县' % (len(provs), len(dists)))
        print('省级列表: %s' % '、'.join(provs[:12]))
    except Exception as e:
        import traceback
        print('批量地理编码失败: %s' % e)
        traceback.print_exc()
