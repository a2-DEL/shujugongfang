# -*- coding: utf-8 -*-
"""在三份真实数据上验证字段角色识别是否正确。"""
import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from core import io_read
from core.table import ROLE_LABEL  # noqa: E402

DATA = r'D:\非遗物流\数据'
FILES = [
    '国家级非物质文化遗产代表性项目名录.xlsx',
    '国家级非物质文化遗产生产性保护示范基地名单.doc',
    '珍品宣传册.pdf',
]

for fn in FILES:
    p = os.path.join(DATA, fn)
    if not os.path.exists(p):
        print('缺文件', p)
        continue
    t0 = time.time()
    tables, label = io_read.read_file(p)
    read_s = time.time() - t0
    print('\n' + '=' * 78)
    print('%s  [%s]  读取 %.2fs  共 %d 张表' % (fn, label, read_s, len(tables)))
    for t in tables:
        t0 = time.time()
        cols = t.columns()
        cost = time.time() - t0
        print('  · %s  %d 行 × %d 列  列画像 %.2fs' % (t.name, t.n_rows, t.n_cols, cost))
        for c in cols:
            print('      [%-2s] %-22s dtype=%-6s 非空率=%5.1f%% 唯一=%5d 数字=%4.0f%% 日期=%4.0f%% 均长=%5.1f'
                  % (ROLE_LABEL.get(c.role, c.role), c.name[:22], c.dtype,
                     (1 - c.null_rate) * 100, c.uniques,
                     c.numeric_ratio * 100, c.date_ratio * 100, c.avg_len))
print('\ndone')
