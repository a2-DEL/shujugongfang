# -*- coding: utf-8 -*-
"""
transform.py —— 整理层

十四个操作，每个都是 (tables, params) -> (Table, Step)，返回新表，不改原表。
所有操作都记一条 Step，写进报告里的「处理记录」，可追溯。

设计原则：
  · 宁可多给一个明确的参数，也不做隐式猜测
  · 任何操作失败抛 TransformError，消息直接面向用户
  · 涉及数值的操作用 stats.to_number 宽松解析（"1,234"、"12%" 都能算）
"""

from __future__ import annotations

import datetime
import re

from . import stats
from .table import Table

__all__ = [
    'TransformError', 'Step', 'Condition',
    'select_columns', 'rename_column', 'filter_rows', 'sort_rows', 'dedupe_rows',
    'split_column', 'merge_columns', 'extract_regex', 'compute_column',
    'convert_type', 'bin_numeric', 'group_by', 'pivot', 'unpivot',
    'append_tables', 'join_tables', 'sample_rows', 'fill_missing', 'replace_values',
]


class TransformError(Exception):
    """整理操作失败，消息面向用户。"""


# --------------------------------------------------------------------------
# 操作记录
# --------------------------------------------------------------------------

class Step:
    """一步整理操作的记录，写进报告。"""

    __slots__ = ('op', 'label', 'detail', 'rows_before', 'rows_after',
                 'cols_before', 'cols_after', 'table_name')

    def __init__(self, op, label, detail='', rows_before=0, rows_after=0,
                 cols_before=0, cols_after=0, table_name=''):
        self.op = op
        self.label = label
        self.detail = detail
        self.rows_before = rows_before
        self.rows_after = rows_after
        self.cols_before = cols_before
        self.cols_after = cols_after
        self.table_name = table_name

    def as_dict(self):
        return {
            'op': self.op, 'label': self.label, 'detail': self.detail,
            'rows_before': self.rows_before, 'rows_after': self.rows_after,
            'cols_before': self.cols_before, 'cols_after': self.cols_after,
            'table_name': self.table_name,
        }

    def text(self):
        delta_r = self.rows_after - self.rows_before
        delta_c = self.cols_after - self.cols_before
        bits = []
        if delta_r:
            bits.append('行 %+d' % delta_r)
        if delta_c:
            bits.append('列 %+d' % delta_c)
        tail = '（%s）' % '，'.join(bits) if bits else ''
        return '%s%s%s' % (self.label, ('：' + self.detail) if self.detail else '', tail)


def _mk_step(op, label, detail, before, after, table_name=''):
    return Step(op, label, detail, before.n_rows, after.n_rows,
                before.n_cols, after.n_cols, table_name)


def _require_col(table, name):
    i = table.col_index(name)
    if i < 0:
        raise TransformError('找不到字段「%s」，当前表里有：%s'
                             % (name, '、'.join(str(h) for h in table.header[:12])))
    return i


def _pad(row, n):
    if len(row) < n:
        return list(row) + [''] * (n - len(row))
    return list(row[:n])


# --------------------------------------------------------------------------
# 1. 选字段
# --------------------------------------------------------------------------

def select_columns(table, names):
    if not names:
        raise TransformError('至少要保留一列。')
    idxs = [_require_col(table, n) for n in names]
    out = table.select_columns(idxs)
    return out, _mk_step('select', '保留字段',
                         '留下 %d 列，去掉 %d 列' % (len(names), table.n_cols - len(names)),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 2. 重命名
# --------------------------------------------------------------------------

def rename_column(table, old, new):
    i = _require_col(table, old)
    new = str(new).strip()
    if not new:
        raise TransformError('新字段名不能为空。')
    out = table.copy()
    out.header = list(out.header)
    out.header[i] = new
    out.invalidate()
    return out, _mk_step('rename', '重命名字段', '%s → %s' % (old, new), table, out, table.name)


# --------------------------------------------------------------------------
# 3. 筛选行
# --------------------------------------------------------------------------

COND_OPS = {
    'eq': '等于', 'ne': '不等于', 'contains': '包含', 'not_contains': '不包含',
    'gt': '大于', 'ge': '大于等于', 'lt': '小于', 'le': '小于等于',
    'between': '介于', 'empty': '为空', 'not_empty': '不为空',
    'in': '属于', 'not_in': '不属于',
}


class Condition:
    __slots__ = ('col', 'op', 'value')

    def __init__(self, col, op='contains', value=''):
        if op not in COND_OPS:
            raise TransformError('不支持的筛选条件：%s' % op)
        self.col = col
        self.op = op
        self.value = value

    def test(self, raw):
        s = '' if raw is None else str(raw).strip()
        op = self.op

        if op == 'empty':
            return s == ''
        if op == 'not_empty':
            return s != ''

        if op in ('eq', 'ne'):
            same = (s == str(self.value).strip())
            if not same:
                a, b = stats.to_number(s), stats.to_number(self.value)
                if a is not None and b is not None:
                    same = abs(a - b) < 1e-9
            return same if op == 'eq' else not same

        if op == 'contains':
            return str(self.value) in s
        if op == 'not_contains':
            return str(self.value) not in s

        if op in ('gt', 'ge', 'lt', 'le', 'between'):
            a = stats.to_number(s)
            if a is None:
                return False
            if op == 'between':
                lo, hi = self.value
                lo = None if lo in ('', None) else float(lo)
                hi = None if hi in ('', None) else float(hi)
                return (lo is None or a >= lo) and (hi is None or a <= hi)
            b = stats.to_number(self.value)
            if b is None:
                return False
            return {'gt': a > b, 'ge': a >= b, 'lt': a < b, 'le': a <= b}[op]

        if op in ('in', 'not_in'):
            pool = self.value
            if isinstance(pool, str):
                pool = [x.strip() for x in re.split(r'[,，;；\s]+', pool) if x.strip()]
            hit = s in {str(x).strip() for x in pool}
            return hit if op == 'in' else not hit

        return False

    def text(self):
        if self.op == 'between':
            lo, hi = self.value
            return '%s 介于 %s ~ %s' % (self.col, lo or '不限', hi or '不限')
        if self.op in ('empty', 'not_empty'):
            return '%s %s' % (self.col, COND_OPS[self.op])
        if self.op in ('in', 'not_in'):
            pool = self.value
            if isinstance(pool, str):
                pool = re.split(r'[,，;；\s]+', pool)
            return '%s %s [%s]' % (self.col, COND_OPS[self.op],
                                   '、'.join(str(x) for x in pool if str(x).strip()))
        return '%s %s %s' % (self.col, COND_OPS[self.op], self.value)


def filter_rows(table, conditions, logic='and'):
    if not conditions:
        return table.copy(), None
    idxs = [(c, _require_col(table, c.col)) for c in conditions]

    out = table.copy()
    keep = []
    for row in table.rows:
        hits = [c.test(row[i] if i < len(row) else '') for c, i in idxs]
        ok = all(hits) if logic == 'and' else any(hits)
        if ok:
            keep.append(row)
    out.rows = keep
    out.invalidate()

    detail = (' 且 ' if logic == 'and' else ' 或 ').join(c.text() for c in conditions)
    return out, _mk_step('filter', '筛选行', detail, table, out, table.name)


# --------------------------------------------------------------------------
# 4. 排序
# --------------------------------------------------------------------------

def sort_rows(table, keys):
    """keys: [(字段名, 是否降序)]

    用「从次要键到主要键依次稳定排序」的方式实现多键排序，
    避免自定义比较对象在混合数值/文本时的坑。
    """
    if not keys:
        return table.copy(), None

    out = table.copy()
    rows = list(out.rows)

    for col, desc in reversed(keys):
        i = _require_col(table, col)

        def _key(row, i=i):
            v = row[i] if i < len(row) else ''
            n = stats.to_number(v)
            if n is not None:
                return (0, n, '')
            return (1, 0.0, str(v))

        rows.sort(key=_key, reverse=bool(desc))

    out.rows = rows
    out.invalidate()
    detail = '、'.join('%s%s' % (k, '降序' if d else '升序') for k, d in keys)
    return out, _mk_step('sort', '排序', detail, table, out, table.name)


# --------------------------------------------------------------------------
# 5. 去重
# --------------------------------------------------------------------------

def dedupe_rows(table, keys=None, keep='first'):
    """keys 为空表示整行判重。keep: first / last。"""
    if keys:
        idxs = [_require_col(table, k) for k in keys]
    else:
        idxs = list(range(table.n_cols))

    if keep == 'last':
        seq = list(reversed(table.rows))
    else:
        seq = list(table.rows)

    seen = set()
    kept = []
    for row in seq:
        sig = tuple(str(row[i]).strip() if i < len(row) else '' for i in idxs)
        if sig in seen:
            continue
        seen.add(sig)
        kept.append(row)

    if keep == 'last':
        kept.reverse()

    out = table.copy()
    out.rows = kept
    out.invalidate()
    detail = ('按 %s 判重' % '、'.join(keys)) if keys else '整行判重'
    detail += '，保留%s一条' % ('最后' if keep == 'last' else '最前')
    return out, _mk_step('dedupe', '去重', detail, table, out, table.name)


# --------------------------------------------------------------------------
# 6. 拆分列
# --------------------------------------------------------------------------

def split_column(table, col, sep=None, regex=None, positions=None,
                 new_names=None, keep_original=True, max_parts=0):
    """三种拆法：分隔符 / 正则 / 固定位置。"""
    i = _require_col(table, col)
    values = table.values(i)

    parts_all = []
    for v in values:
        s = '' if v is None else str(v)
        if regex:
            m = re.split(regex, s)
            parts = m
        elif positions:
            bounds = [0] + list(positions) + [len(s)]
            parts = [s[bounds[k]:bounds[k + 1]] for k in range(len(bounds) - 1)]
        elif sep:
            parts = s.split(sep)
        else:
            raise TransformError('拆分需要指定分隔符、正则或位置。')
        if max_parts:
            if len(parts) > max_parts:
                parts = parts[:max_parts - 1] + [sep.join(parts[max_parts - 1:])] if sep else parts[:max_parts]
        parts_all.append([p.strip() for p in parts])

    width = max((len(p) for p in parts_all), default=1)
    width = max(1, min(width, 12))

    if new_names:
        names = list(new_names)[:width]
        while len(names) < width:
            names.append('%s_%d' % (col, len(names) + 1))
    else:
        names = ['%s_%d' % (col, k + 1) for k in range(width)]

    out = table.copy()
    drop = [] if keep_original else [i]
    header = []
    for ci, h in enumerate(table.header):
        header.append(h)
        if ci == i:
            header.extend(names)

    rows = []
    for row, parts in zip(table.rows, parts_all):
        r = list(row)
        if len(r) < table.n_cols:
            r += [''] * (table.n_cols - len(r))
        new_row = []
        for ci in range(table.n_cols):
            if ci == i:
                if keep_original:
                    new_row.append(r[ci])
                new_row.extend(parts + [''] * (width - len(parts)))
            else:
                new_row.append(r[ci])
        rows.append(new_row)

    out.header = header
    out.rows = rows
    out.invalidate()

    how = ('按分隔符「%s」' % sep) if sep else ('按正则「%s」' % regex if regex else '按固定位置')
    return out, _mk_step('split', '拆分字段',
                         '%s 拆成 %d 列（%s）' % (col, width, how),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 7. 合并列
# --------------------------------------------------------------------------

def merge_columns(table, cols, sep='', new_name=None, drop_sources=True):
    if len(cols) < 2:
        raise TransformError('合并字段至少要选两列。')
    idxs = [_require_col(table, c) for c in cols]
    new_name = new_name or '合并列'

    stay = [i for i in range(table.n_cols) if i not in idxs] if drop_sources else list(range(table.n_cols))
    header = [table.header[i] for i in stay] + [new_name]

    rows = []
    for row in table.rows:
        r = _pad(row, table.n_cols)
        vals = [str(r[i]).strip() for i in idxs]
        vals = [v for v in vals if v]
        rows.append([r[i] for i in stay] + [str(sep).join(vals)])

    out = table.copy()
    out.header = header
    out.rows = rows
    out.invalidate()
    return out, _mk_step('merge', '合并字段',
                         '%s 用「%s」拼接成「%s」' % ('、'.join(cols), sep, new_name),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 8. 正则提取
# --------------------------------------------------------------------------

def extract_regex(table, col, pattern, group=1, new_name=None, keep_original=True):
    i = _require_col(table, col)
    try:
        pat = re.compile(pattern)
    except re.error as exc:
        raise TransformError('正则表达式有误：%s' % exc)

    new_name = new_name or ('%s_提取' % col)
    out = table.copy()
    header = list(table.header)
    insert_at = len(header)
    header.append(new_name)

    rows = []
    hit = 0
    for row in table.rows:
        r = _pad(row, table.n_cols)
        s = str(r[i])
        m = pat.search(s)
        val = ''
        if m:
            try:
                val = m.group(group)
            except Exception:
                val = m.group(0)
            val = '' if val is None else str(val).strip()
            if val:
                hit += 1
        rows.append(r + [val])

    out.header = header
    out.rows = rows
    out.invalidate()
    return out, _mk_step('extract', '正则提取',
                         '从「%s」提取到「%s」，%d 行命中' % (col, new_name, hit),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 9. 计算列
# --------------------------------------------------------------------------

COMPUTE_OPS = {
    'add': '加', 'sub': '减', 'mul': '乘', 'div': '除',
    'pct': '占比(%)', 'ratio': '比值',
}


def compute_column(table, new_name, left, op, right, right_is_const=False,
                   decimals=2, drop_blank=True):
    li = _require_col(table, left)
    # 容错：右边不是字段名但能转成数字时，自动当常量（小白常直接输入 100、1.5）
    if not right_is_const and table.col_index(str(right)) < 0:
        if stats.to_number(right) is not None:
            right_is_const = True
        else:
            raise TransformError('找不到字段「%s」，也不是一个数字。可选字段：%s'
                                 % (right, '、'.join(str(h) for h in table.header[:10])))
    ri = -1 if right_is_const else _require_col(table, str(right))
    if op not in COMPUTE_OPS:
        raise TransformError('不支持的计算：%s' % op)
    if not str(new_name).strip():
        raise TransformError('新字段名不能为空。')

    rows = []
    ok = 0
    for row in table.rows:
        r = _pad(row, table.n_cols)
        a = stats.to_number(r[li])
        b = stats.to_number(right) if right_is_const else stats.to_number(r[ri] if ri >= 0 else '')
        val = ''
        if a is not None and b is not None:
            try:
                if op == 'add':
                    val = a + b
                elif op == 'sub':
                    val = a - b
                elif op == 'mul':
                    val = a * b
                elif op == 'div':
                    val = '' if b == 0 else a / b
                elif op == 'pct':
                    val = '' if b == 0 else a / b * 100
                elif op == 'ratio':
                    val = '' if b == 0 else a / b
            except (ZeroDivisionError, OverflowError, ValueError):
                val = ''
        if isinstance(val, float):
            val = round(val, decimals)
        if val != '':
            ok += 1
        rows.append(r + [val])

    out = table.copy()
    out.header = list(table.header) + [str(new_name).strip()]
    out.rows = rows
    out.invalidate()

    right_txt = str(right) if right_is_const else str(right)
    detail = '%s = %s %s %s，%d 行算出结果' % (
        new_name, left, COMPUTE_OPS[op], right_txt, ok)
    return out, _mk_step('compute', '计算列', detail, table, out, table.name)


# --------------------------------------------------------------------------
# 10. 类型转换
# --------------------------------------------------------------------------

def convert_type(table, cols, target, date_format='%Y-%m-%d'):
    """target: number / text / date"""
    if isinstance(cols, str):
        cols = [cols]
    idxs = [_require_col(table, c) for c in cols]

    out = table.copy()
    rows = []
    ok = 0
    for row in table.rows:
        r = _pad(row, table.n_cols)
        for i in idxs:
            v = r[i]
            if target == 'number':
                n = stats.to_number(v)
                r[i] = '' if n is None else (int(n) if float(n).is_integer() else round(n, 6))
            elif target == 'date':
                d = stats.parse_date(v)
                r[i] = d.strftime(date_format) if d else str(v)
            else:
                r[i] = str(v)
            if str(r[i]).strip():
                ok += 1
        rows.append(r)

    out.rows = rows
    out.invalidate()
    label = {'number': '数值', 'text': '文本', 'date': '日期'}.get(target, target)
    return out, _mk_step('convert', '类型转换',
                         '%s 转为%s，%d 个单元格有效' % ('、'.join(cols), label, ok),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 11. 数值分箱
# --------------------------------------------------------------------------

def bin_numeric(table, col, bins=5, labels=None, new_name=None, edges=None):
    i = _require_col(table, col)
    nums = [stats.to_number(v) for v in table.values(i)]
    valid = [x for x in nums if x is not None]
    if not valid:
        raise TransformError('字段「%s」里没有可用的数值。' % col)

    if edges:
        cuts = sorted(float(x) for x in edges)
    else:
        cuts = [stats.quantile(valid, k / bins) for k in range(bins + 1)]

    if labels:
        names = list(labels)
        while len(names) < len(cuts) - 1:
            names.append('第%d档' % (len(names) + 1))
    else:
        names = []
        for k in range(len(cuts) - 1):
            names.append('%s ~ %s' % (stats.fmt_num(cuts[k], 2), stats.fmt_num(cuts[k + 1], 2)))

    new_name = new_name or ('%s_分档' % col)

    rows = []
    for row, v in zip(table.rows, nums):
        r = _pad(row, table.n_cols)
        tag = ''
        if v is not None:
            for k in range(len(cuts) - 1):
                if k == len(cuts) - 2:
                    if cuts[k] <= v <= cuts[k + 1]:
                        tag = names[k]
                        break
                elif cuts[k] <= v < cuts[k + 1]:
                    tag = names[k]
                    break
        rows.append(r + [tag])

    out = table.copy()
    out.header = list(table.header) + [new_name]
    out.rows = rows
    out.invalidate()
    return out, _mk_step('bin', '数值分档',
                         '%s 分成 %d 档：%s' % (col, len(names), ' / '.join(names[:4]) + ('…' if len(names) > 4 else '')),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 12. 分组汇总
# --------------------------------------------------------------------------

AGG_FUNCS = {
    'count': '计数', 'sum': '求和', 'mean': '平均', 'median': '中位数',
    'max': '最大', 'min': '最小', 'nunique': '去重计数', 'first': '首值',
}


def group_by(table, keys, aggs):
    """keys: [字段名]；aggs: [(字段名, 聚合函数)] 或 [(None,'count')] 表示数行数。"""
    if not keys:
        raise TransformError('分组汇总至少要选一个分组字段。')
    kidx = [(k, _require_col(table, k)) for k in keys]

    buckets = {}
    order = []
    for row in table.rows:
        r = _pad(row, table.n_cols)
        sig = tuple(str(r[i]).strip() for _, i in kidx)
        if sig not in buckets:
            buckets[sig] = []
            order.append(sig)
        buckets[sig].append(r)

    header = list(keys)
    agg_meta = []
    for col, fn in aggs:
        if col is None:
            header.append('行数')
            agg_meta.append((None, 'count', '行数'))
        else:
            _require_col(table, col)
            name = '%s_%s' % (col, AGG_FUNCS.get(fn, fn))
            header.append(name)
            agg_meta.append((col, fn, name))

    rows = []
    for sig in order:
        members = buckets[sig]
        out_row = list(sig)
        for col, fn, _name in agg_meta:
            if col is None:
                out_row.append(len(members))
                continue
            ci = table.col_index(col)
            vals = [m[ci] if ci < len(m) else '' for m in members]
            out_row.append(_aggregate(vals, fn))
        rows.append(out_row)

    out = table.copy()
    out.header = header
    out.rows = rows
    out.kind = 'grouped'
    out.invalidate()

    agg_txt = '、'.join('%s(%s)' % (AGG_FUNCS.get(f, f), c or '行数') for c, f, _ in agg_meta)
    return out, _mk_step('group', '分组汇总',
                         '按 %s 分组，计算 %s，得到 %d 组' % ('、'.join(keys), agg_txt, len(rows)),
                         table, out, table.name)


def _aggregate(values, fn):
    raw = [v for v in values if str(v).strip()]

    if fn == 'count':
        return len(raw)
    if fn == 'nunique':
        return len({str(v).strip() for v in raw})
    if fn == 'first':
        return raw[0] if raw else ''
    if fn == 'last':
        return raw[-1] if raw else ''

    nums = [stats.to_number(v) for v in raw]
    nums = [x for x in nums if x is not None]
    if not nums:
        return ''
    if fn == 'sum':
        s = sum(nums)
        return int(s) if float(s).is_integer() else round(s, 6)
    if fn == 'mean':
        return round(sum(nums) / len(nums), 6)
    if fn == 'median':
        v = stats.median(nums)
        return round(v, 6) if v is not None else ''
    if fn == 'max':
        return max(nums)
    if fn == 'min':
        return min(nums)
    return ''


# --------------------------------------------------------------------------
# 13. 透视
# --------------------------------------------------------------------------

def pivot(table, index_cols, column_col, value_col=None, agg='sum', fill=0):
    """行维度 × 列维度 × 指标。value_col 为空时按计数。"""
    if isinstance(index_cols, str):
        index_cols = [index_cols]
    kidx = [(k, _require_col(table, k)) for k in index_cols]
    cidx = _require_col(table, column_col)
    vidx = _require_col(table, value_col) if value_col else -1

    col_vals = []
    seen = set()
    for row in table.rows:
        r = _pad(row, table.n_cols)
        v = str(r[cidx]).strip()
        if v not in seen:
            seen.add(v)
            col_vals.append(v)
    col_vals.sort()

    buckets = {}
    order = []
    for row in table.rows:
        r = _pad(row, table.n_cols)
        sig = tuple(str(r[i]).strip() for _, i in kidx)
        if sig not in buckets:
            buckets[sig] = {c: [] for c in col_vals}
            order.append(sig)
        cv = str(r[cidx]).strip()
        val = r[vidx] if vidx >= 0 else 1
        buckets[sig][cv].append(val)

    header = list(index_cols) + col_vals + ['合计']
    rows = []
    for sig in order:
        row_out = list(sig)
        total_vals = []
        for c in col_vals:
            cells = buckets[sig][c]
            if not cells:
                row_out.append(fill)
                continue
            row_out.append(_aggregate(cells, agg if vidx >= 0 else 'count'))
            total_vals.extend(cells)
        if total_vals:
            row_out.append(_aggregate(total_vals, agg if vidx >= 0 else 'count'))
        else:
            row_out.append(fill)
        rows.append(row_out)

    # 合计行
    total_row = ['合计'] + [''] * (len(index_cols) - 1)
    for c in col_vals:
        cells = []
        for sig in order:
            cells.extend(buckets[sig][c])
        total_row.append(_aggregate(cells, agg if vidx >= 0 else 'count') if cells else fill)
    all_cells = []
    for sig in order:
        for c in col_vals:
            all_cells.extend(buckets[sig][c])
    total_row.append(_aggregate(all_cells, agg if vidx >= 0 else 'count') if all_cells else fill)
    rows.append(total_row)

    out = table.copy()
    out.header = header
    out.rows = rows
    out.kind = 'pivot'
    out.invalidate()

    return out, _mk_step('pivot', '透视',
                         '%s × %s，指标 %s(%s)' % ('、'.join(index_cols), column_col,
                                                AGG_FUNCS.get(agg, agg), value_col or '行数'),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 14. 宽表转长表（逆透视）
# --------------------------------------------------------------------------

def unpivot(table, id_cols, value_cols, name_col='指标', value_name='数值'):
    if isinstance(id_cols, str):
        id_cols = [id_cols]
    if not value_cols:
        raise TransformError('至少要选一个需要转换的指标列。')
    iidx = [(c, _require_col(table, c)) for c in id_cols]
    vidx = [(c, _require_col(table, c)) for c in value_cols]

    header = list(id_cols) + [name_col, value_name]
    rows = []
    for row in table.rows:
        r = _pad(row, table.n_cols)
        base = [r[i] for _, i in iidx]
        for col, i in vidx:
            rows.append(base + [col, r[i]])

    out = Table(table.name, header, rows, 'unpivot', table.leading_blank, table.note, dict(table.meta))
    out.invalidate()
    return out, _mk_step('unpivot', '宽表转长表',
                         '%d 列指标展开成 %d 行' % (len(value_cols), len(rows)),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 15. 纵向合并
# --------------------------------------------------------------------------

def append_tables(tables, name='合并结果'):
    if len(tables) < 2:
        raise TransformError('纵向合并至少需要两张表。')
    header = list(tables[0].header)
    rows = []

    for t in tables:
        mapping = []
        for h in header:
            mapping.append(t.col_index(h))
        for row in t.rows:
            r = _pad(row, t.n_cols)
            if not any(str(x).strip() for x in r):
                continue
            rows.append([str(r[i]).strip() if i >= 0 else '' for i in mapping])

    out = Table(name, header, rows, 'appended')
    out.invalidate()
    step = Step('append', '纵向合并',
                '%d 张表按 %d 个字段对齐，共 %d 行' % (len(tables), len(header), len(rows)),
                0, len(rows), 0, len(header), name)
    return out, step


# --------------------------------------------------------------------------
# 16. 横向关联
# --------------------------------------------------------------------------

def join_tables(left, right, on, how='left', right_cols=None, suffix='_右'):
    """按 on（单键或 [(左键, 右键)]）关联。"""
    if isinstance(on, str):
        pairs = [(on, on)]
    else:
        pairs = list(on)

    lidx = [_require_col(left, a) for a, _ in pairs]
    ridx = [_require_col(right, b) for _, b in pairs]

    if right_cols:
        take = [(c, _require_col(right, c)) for c in right_cols]
    else:
        keep_names = {b for _, b in pairs}
        take = [(h, i) for i, h in enumerate(right.header) if h not in keep_names]

    # 右侧建索引（同键多行保留全部，左连接会展开）
    index = {}
    for row in right.rows:
        r = _pad(row, right.n_cols)
        sig = tuple(str(r[i]).strip() for i in ridx)
        index.setdefault(sig, []).append(r)

    header = list(left.header) + [name + suffix if name in left.header else name
                                  for name, _ in take]
    rows = []
    matched = 0
    for row in left.rows:
        lr = _pad(row, left.n_cols)
        sig = tuple(str(lr[i]).strip() for i in lidx)
        hits = index.get(sig)
        if hits:
            for hr in hits:
                rows.append(lr + [hr[i] for _, i in take])
                matched += 1
        elif how == 'left':
            rows.append(lr + [''] * len(take))

    if how == 'inner':
        pass  # 只保留匹配上的

    out = Table(left.name, header, rows, 'joined')
    out.invalidate()
    return out, Step('join', '横向关联',
                     '以 %s 关联，匹配 %d 行' % ('、'.join(a for a, _ in pairs), matched),
                     left.n_rows, len(rows), left.n_cols, len(header), left.name)


# --------------------------------------------------------------------------
# 17. 抽样
# --------------------------------------------------------------------------

def sample_rows(table, n=None, ratio=None, mode='random', seed=42):
    import random
    total = table.n_rows
    if total == 0:
        return table.copy(), None

    if ratio is not None:
        n = max(1, int(total * float(ratio)))
    if not n:
        raise TransformError('请指定抽样条数或比例。')
    n = min(int(n), total)

    if mode == 'head':
        keep = list(table.rows[:n])
    elif mode == 'tail':
        keep = list(table.rows[-n:])
    else:
        rnd = random.Random(seed)
        keep = rnd.sample(list(table.rows), n)

    out = table.copy()
    out.rows = keep
    out.invalidate()
    label = {'head': '取前 %d 行' % n, 'tail': '取后 %d 行' % n,
             'random': '随机抽取 %d 行' % n}[mode]
    return out, _mk_step('sample', '抽样', label, table, out, table.name)


# --------------------------------------------------------------------------
# 18. 缺失值填充
# --------------------------------------------------------------------------

FILL_MODES = {
    'mean': '均值', 'median': '中位数', 'mode': '众数',
    'prev': '上一行同列的值', 'const': '固定值', 'drop': '删除该行',
}


def fill_missing(table, cols, mode='const', const=''):
    if isinstance(cols, str):
        cols = [cols]
    idxs = [_require_col(table, c) for c in cols]

    out = table.copy()
    rows = [list(_pad(r, table.n_cols)) for r in table.rows]

    if mode == 'drop':
        keep = []
        for r in rows:
            if all(str(r[i]).strip() for i in idxs):
                keep.append(r)
        out.rows = keep
        out.invalidate()
        return out, _mk_step('fill', '缺失值处理',
                             '%s 有空值即删除该行，删掉 %d 行' % ('、'.join(cols), len(rows) - len(keep)),
                             table, out, table.name)

    filled = 0
    for i in idxs:
        col_vals = [r[i] for r in rows]
        valid = [v for v in col_vals if str(v).strip()]

        if mode == 'mean':
            nums = [x for x in (stats.to_number(v) for v in valid) if x is not None]
            target = round(sum(nums) / len(nums), 6) if nums else const
        elif mode == 'median':
            nums = [x for x in (stats.to_number(v) for v in valid) if x is not None]
            m = stats.median(nums)
            target = round(m, 6) if m is not None else const
        elif mode == 'mode':
            target = stats.mode(valid) or const
        elif mode == 'prev':
            target = None
        else:
            target = const

        prev = ''
        for r in rows:
            if str(r[i]).strip():
                prev = r[i]
                continue
            if mode == 'prev':
                r[i] = prev
            else:
                r[i] = target
            filled += 1

    out.rows = rows
    out.invalidate()
    return out, _mk_step('fill', '缺失值填充',
                         '%s 用「%s」填充 %d 个空值' % ('、'.join(cols), FILL_MODES.get(mode, mode), filled),
                         table, out, table.name)


# --------------------------------------------------------------------------
# 19. 值替换
# --------------------------------------------------------------------------

def replace_values(table, col, mapping, exact=True):
    """mapping: {旧: 新}；exact=False 时按包含匹配。"""
    i = _require_col(table, col)
    out = table.copy()
    rows = []
    hit = 0
    pairs = [(str(k), str(v)) for k, v in (mapping or {}).items() if str(k)]

    for row in table.rows:
        r = _pad(row, table.n_cols)
        s = str(r[i])
        for k, v in pairs:
            if (exact and s.strip() == k) or (not exact and k in s):
                r[i] = v
                hit += 1
                break
        rows.append(r)

    out.rows = rows
    out.invalidate()
    return out, _mk_step('replace', '值替换',
                         '%s 按 %d 条映射替换 %d 处' % (col, len(pairs), hit),
                         table, out, table.name)
