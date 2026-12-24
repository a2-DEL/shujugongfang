# -*- coding: utf-8 -*-
"""整理层验收：在真实名录数据上跑一遍全部操作。"""
import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from core import io_read, transform as tf  # noqa: E402
from core.table import ROLE_LABEL  # noqa: E402

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'

tables, _ = io_read.read_file(SRC)
base = tables[0]
base.drop_empty_rows()
print('基础表：%d 行 × %d 列' % (base.n_rows, base.n_cols))
print('字段：', ' | '.join(base.header))
print()

results = []


def run(name, fn):
    t0 = time.time()
    try:
        out, step = fn()
        cost = time.time() - t0
        results.append((name, 'OK', out, step, cost))
        print('✓ %-12s %5.2fs  → %d 行 × %d 列' % (name, cost, out.n_rows, out.n_cols))
        if step is not None:
            print('    %s' % step.text())
        print('    列：%s' % ' | '.join(str(h) for h in out.header[:10]))
        if out.n_rows:
            print('    首行：%s' % ' | '.join('' if v is None else str(v)[:14] for v in out.rows[0][:10]))
        print()
        return out
    except Exception as exc:
        import traceback
        results.append((name, 'FAIL', None, str(exc), time.time() - t0))
        print('✗ %-12s %s' % (name, exc))
        traceback.print_exc()
        print()
        return None


run('保留字段', lambda: tf.select_columns(
    base, ['编号', '名称', '类别', '类型', '公布时间', '申报地区或单位', '保护单位']))

run('筛选行', lambda: tf.filter_rows(
    base, [tf.Condition('类别', 'contains', '传统美术')]))

run('筛选+排序', lambda: tf.filter_rows(
    base, [tf.Condition('类型', 'eq', '新增项目')]))

run('排序', lambda: tf.sort_rows(base, [('类别', False), ('名称', True)]))

run('去重', lambda: tf.dedupe_rows(base, ['名称'], keep='first'))

run('拆分列', lambda: tf.split_column(
    base, '公布时间', regex=r'[\n\r（(]+', new_names=['公布年份', '公布批次']))

run('合并列', lambda: tf.merge_columns(
    base, ['类别', '类型'], sep=' / ', new_name='类别类型'))

run('正则提取', lambda: tf.extract_regex(
    base, '编号', r'^([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)', 1, '类别编号'))

run('计算列', lambda: tf.group_by(
    base, ['类别'], [(None, 'count')]))

run('分组汇总', lambda: tf.group_by(
    base, ['类别', '类型'], [(None, 'count'), ('名称', 'nunique')]))

run('透视', lambda: tf.pivot(base, ['类别'], '类型', None, 'count'))

run('宽转长', lambda: tf.unpivot(
    base, ['名称'], ['类别', '类型'], '指标', '数值'))

run('数值分档', lambda: tf.bin_numeric(
    tf.compute_column(base, '序号数值', '序号', 'mul', '1')[0], '序号数值', bins=5))

run('类型转换', lambda: tf.convert_type(base, ['序号'], 'number'))

run('缺失填充', lambda: tf.fill_missing(base, ['保护单位'], 'const', '（未填）'))

run('值替换', lambda: tf.replace_values(
    base, '类别', {'传统体育、\n游艺与杂技': '传统体育游艺与杂技'}, exact=False))

run('抽样', lambda: tf.sample_rows(base, n=100, mode='random'))

# 计数校验
print('=' * 70)
g, _ = tf.group_by(base, ['类别'], [(None, 'count')])
print('按类别计数：')
for r in g.rows:
    print('   %-24s %s' % (r[0], r[1]))
print('   合计 %d 条' % sum(int(r[1]) for r in g.rows))

p, _ = tf.pivot(base, ['类型'], '类别', None, 'count')
print('\n透视（行=类型，列=类别）：')
print('   ' + ' | '.join(str(h)[:8] for h in p.header))
for r in p.rows:
    print('   ' + ' | '.join(str(v)[:8] for v in r))

print('\n通过 %d / %d' % (sum(1 for r in results if r[1] == 'OK'), len(results)))
