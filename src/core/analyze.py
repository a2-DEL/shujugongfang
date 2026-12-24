# -*- coding: utf-8 -*-
"""
analyze.py —— 分析层

输入一张 Table，输出结构化的分析结果（表格 + 结论文字 + 图表建议）。
不做任何绘图，绘图交给 charts.py；不做任何排版，排版交给 report_*。

每个分析函数返回 dict：
  {
    'key':      机器可读的标识
    'title':    中文标题
    'header':   [列名]
    'rows':     [[值]]
    'note':     一句话说明（口径）
    'chart':    图表建议 dict 或 None
    'findings': [结论文字]
  }
"""

from __future__ import annotations

import datetime

from . import stats
from .table import ROLE_METRIC, ROLE_TIME, ROLE_LABEL, Table

__all__ = [
    'describe_table', 'group_summary', 'cross_summary', 'corr_matrix',
    'trend_series', 'concentration', 'top_rows', 'distribution',
    'text_summary', 'overview', 'auto_analyses',
]


def _result(key, title, header=None, rows=None, note='', chart=None, findings=None):
    return {
        'key': key, 'title': title,
        'header': header or [], 'rows': rows or [],
        'note': note, 'chart': chart, 'findings': findings or [],
    }


def _numeric_values(table, col_index):
    out = []
    for row in table.rows:
        v = row[col_index] if col_index < len(row) else ''
        out.append(stats.to_number(v))
    return out


# --------------------------------------------------------------------------
# 概况
# --------------------------------------------------------------------------

def overview(table):
    """表级概况 + 字段角色统计。"""
    cols = table.columns()
    by_role = {}
    for c in cols:
        by_role[c.role] = by_role.get(c.role, 0) + 1

    empty_rows = 0
    for row in table.rows:
        if not any(str(v).strip() for v in row):
            empty_rows += 1

    header = ['项目', '数值']
    rows = [
        ['数据行数', table.n_rows],
        ['字段数', table.n_cols],
        ['全空行', empty_rows],
    ]
    for role, label in ROLE_LABEL.items():
        if by_role.get(role):
            rows.append(['%s字段' % label, by_role[role]])

    total_nulls = sum(c.nulls for c in cols)
    cells = table.n_rows * max(1, table.n_cols)
    rows.append(['空单元格', total_nulls])
    rows.append(['整体非空率', '%.1f%%' % ((1 - total_nulls / cells) * 100 if cells else 0)])

    findings = []
    findings.append('共 %d 行数据、%d 个字段，整体非空率 %.1f%%。'
                    % (table.n_rows, table.n_cols,
                       (1 - total_nulls / cells) * 100 if cells else 0))
    if empty_rows:
        findings.append('存在 %d 行完全空白，建议在清洗阶段删除。' % empty_rows)
    role_txt = []
    for role in ('dim', 'metric', 'time', 'text', 'id', 'bool'):
        if by_role.get(role):
            role_txt.append('%s %d 个' % (ROLE_LABEL[role], by_role[role]))
    if role_txt:
        findings.append('字段构成：%s。' % '，'.join(role_txt))

    return _result('overview', '数据概况', header, rows,
                   note='行数含全空行；非空率 = 非空单元格 / 全部单元格',
                   findings=findings)


# --------------------------------------------------------------------------
# 描述统计
# --------------------------------------------------------------------------

def describe_table(table):
    """每个字段一行描述统计。"""
    header = ['字段', '角色', '有效值', '缺失', '唯一值',
              '合计', '均值', '中位数', '最小', '最大', '标准差', '最常见取值']
    rows = []
    findings = []

    for c in table.columns():
        vals = table.values(c.index)
        d = stats.describe(vals)
        # 编号是标识不是指标，求和求均值没有业务含义，留空
        if c.role == 'id':
            rows.append([
                c.name, ROLE_LABEL.get(c.role, c.role), d['valid'], d['nulls'], d['uniques'],
                '', '', '', '', '', '',
                '%s（%d 次）' % (d['top'], d['top_freq']) if d.get('top') else '',
            ])
            continue
        if d.get('numeric'):
            rows.append([
                c.name, ROLE_LABEL.get(c.role, c.role), d['valid'], d['nulls'], d['uniques'],
                stats.fmt_num(d.get('sum')), stats.fmt_num(d.get('mean')),
                stats.fmt_num(d.get('median')), stats.fmt_num(d.get('min')),
                stats.fmt_num(d.get('max')), stats.fmt_num(d.get('stdev')),
                '',
            ])
        else:
            rows.append([
                c.name, ROLE_LABEL.get(c.role, c.role), d['valid'], d['nulls'], d['uniques'],
                '', '', '', '', '', '',
                '%s（%d 次）' % (d['top'], d['top_freq']) if d.get('top') else '',
            ])

        if c.role == ROLE_METRIC and d.get('numeric'):
            findings.append('「%s」合计 %s，均值 %s，中位数 %s，区间 %s ~ %s。'
                            % (c.name, stats.fmt_num(d['sum']), stats.fmt_num(d['mean']),
                               stats.fmt_num(d['median']), stats.fmt_num(d['min']),
                               stats.fmt_num(d['max'])))

    return _result('describe', '描述统计', header, rows,
                   note='数值字段统计基于可解析为数字的单元格；文本字段只统计频次',
                   findings=findings[:6])


# --------------------------------------------------------------------------
# 分组汇总
# --------------------------------------------------------------------------

def group_summary(table, key_col, metric_col=None, agg='sum', limit=20):
    """按一个维度分组，计数或汇总一个指标。"""
    ki = table.col_index(key_col)
    if ki < 0:
        return None

    mi = table.col_index(metric_col) if metric_col else -1

    buckets = {}
    for row in table.rows:
        r = row
        k = str(r[ki] if ki < len(r) else '').strip()
        if not k:
            continue
        if mi >= 0:
            v = stats.to_number(r[mi] if mi < len(r) else '')
            if v is None:
                continue
            buckets.setdefault(k, []).append(v)
        else:
            buckets.setdefault(k, []).append(1)

    if not buckets:
        return None

    total = sum(len(v) for v in buckets.values())
    items = []
    for k, vals in buckets.items():
        if mi >= 0:
            val = {'sum': sum(vals), 'mean': sum(vals) / len(vals),
                   'max': max(vals), 'min': min(vals),
                   'count': len(vals)}.get(agg, sum(vals))
        else:
            val = len(vals)
        items.append((k, val, len(vals)))

    items.sort(key=lambda x: x[1], reverse=True)
    grand = sum(v for _, v, _ in items) or 1

    header = [key_col, '计数', '占比']
    if mi >= 0:
        header.insert(1, '%s(%s)' % (metric_col, {'sum': '求和', 'mean': '平均',
                                                  'max': '最大', 'min': '最小',
                                                  'count': '计数'}.get(agg, agg)))

    rows = []
    shown = items[:limit]
    for k, val, cnt in shown:
        line = [k]
        if mi >= 0:
            line.append(stats.fmt_num(val))
        line.append(cnt)
        line.append('%s%%' % ('%.1f' % (val / grand * 100)))
        rows.append(line)

    if len(items) > limit:
        rest = items[limit:]
        rest_val = sum(v for _, v, _ in rest)
        rest_cnt = sum(c for _, _, c in rest)
        line = ['其他 %d 项' % len(rest)]
        if mi >= 0:
            line.append(stats.fmt_num(rest_val))
        line.append(rest_cnt)
        line.append('%s%%' % ('%.1f' % (rest_val / grand * 100)))
        rows.append(line)

    # 集中度与结论
    pareto = stats.pareto([(k, v) for k, v, _ in items])
    top_name, top_val, _ = items[0]
    findings = []
    unit = '条' if mi < 0 else ''
    findings.append('「%s」共 %d 个取值。%s 最多，为 %s%s，占 %.1f%%。'
                    % (key_col, len(items), top_name, stats.fmt_num(top_val), unit,
                       top_val / grand * 100))
    if len(items) >= 5:
        findings.append('前 5 项合计占比 %.1f%%（CR5）。' % (pareto['cr5'] * 100))
    if pareto['cr5'] > 0.7:
        findings.append('分布高度集中，少数几项占了大部分。')
    elif pareto['cr5'] < 0.35:
        findings.append('分布较为分散，没有明显的主导项。')

    chart = {
        'type': 'bar' if len(items) <= 12 else 'barh',
        'category': key_col,
        'value': header[1] if mi >= 0 else '计数',
        'top': min(len(items), 15),
    }

    return _result('group_%s' % key_col, '按 %s 分组' % key_col, header, rows,
                   note='按%s降序，最多显示 %d 项，其余合并为「其他」'
                        % ('数值' if mi >= 0 else '计数', limit),
                   chart=chart, findings=findings)


# --------------------------------------------------------------------------
# 交叉表
# --------------------------------------------------------------------------

def cross_summary(table, row_col, col_col, mode='count'):
    """两个维度的交叉表。mode: count / row_pct / col_pct。"""
    ri = table.col_index(row_col)
    ci = table.col_index(col_col)
    if ri < 0 or ci < 0:
        return None

    row_keys, col_keys = [], []
    seen_r, seen_c = set(), set()
    grid = {}

    for row in table.rows:
        r = str(row[ri] if ri < len(row) else '').strip()
        c = str(row[ci] if ci < len(row) else '').strip()
        if not r or not c:
            continue
        if r not in seen_r:
            seen_r.add(r)
            row_keys.append(r)
        if c not in seen_c:
            seen_c.add(c)
            col_keys.append(c)
        grid[(r, c)] = grid.get((r, c), 0) + 1

    if not row_keys or not col_keys:
        return None

    if len(col_keys) > 12:
        keep = sorted(col_keys, key=lambda k: -sum(grid.get((r, k), 0) for r in row_keys))[:12]
        rest = [k for k in col_keys if k not in keep]
        new_grid = {}
        for r in row_keys:
            for k in keep:
                new_grid[(r, k)] = grid.get((r, k), 0)
            new_grid[(r, '其他')] = sum(grid.get((r, k), 0) for k in rest)
        grid = new_grid
        col_keys = keep + ['其他']

    row_totals = {r: sum(grid.get((r, c), 0) for c in col_keys) for r in row_keys}
    col_totals = {c: sum(grid.get((r, c), 0) for r in row_keys) for c in col_keys}
    grand = sum(row_totals.values()) or 1

    header = [row_col] + col_keys + ['合计']
    rows = []
    for r in row_keys:
        line = [r]
        for c in col_keys:
            v = grid.get((r, c), 0)
            if mode == 'row_pct':
                line.append('%.1f%%' % (v / row_totals[r] * 100) if row_totals[r] else '—')
            elif mode == 'col_pct':
                line.append('%.1f%%' % (v / col_totals[c] * 100) if col_totals[c] else '—')
            else:
                line.append(v)
        line.append(row_totals[r])
        rows.append(line)

    total_line = ['合计']
    for c in col_keys:
        total_line.append(col_totals[c])
    total_line.append(grand)
    rows.append(total_line)

    # 找最强关联格子
    findings = []
    if mode == 'count' and len(row_keys) >= 2 and len(col_keys) >= 2:
        best = max(((r, c) for r in row_keys for c in col_keys),
                   key=lambda rc: grid.get(rc, 0))
        v = grid.get(best, 0)
        findings.append('「%s = %s」与「%s = %s」组合最集中，共 %d 条，占全部 %d 条的 %.1f%%。'
                        % (row_col, best[0], col_col, best[1], v, grand, v / grand * 100))
        # 独立性提示
        chi = _chi_square(grid, row_keys, col_keys, row_totals, col_totals, grand)
        if chi is not None:
            findings.append('两个字段%s（卡方值 %.1f）。'
                            % ('存在明显关联' if chi > 20 else '关联较弱', chi))

    chart = {
        'type': 'stack' if len(col_keys) <= 8 else 'heat',
        'row': row_col, 'col': col_col,
    }
    return _result('cross', '交叉分析：%s × %s' % (row_col, col_col), header, rows,
                   note={'count': '单元格为记录数', 'row_pct': '单元格为行内占比',
                         'col_pct': '单元格为列内占比'}[mode],
                   chart=chart, findings=findings)


def _chi_square(grid, row_keys, col_keys, row_totals, col_totals, grand):
    if grand <= 0:
        return None
    chi = 0.0
    for r in row_keys:
        for c in col_keys:
            exp = row_totals[r] * col_totals[c] / grand
            if exp <= 0:
                continue
            obs = grid.get((r, c), 0)
            chi += (obs - exp) ** 2 / exp
    return chi


# --------------------------------------------------------------------------
# 相关分析
# --------------------------------------------------------------------------

def corr_matrix(table, cols, method='pearson'):
    cols = [c for c in cols if table.col_index(c) >= 0]
    if len(cols) < 2:
        return None

    series = {}
    for c in cols:
        i = table.col_index(c)
        series[c] = _numeric_values(table, i)

    header = ['字段'] + cols
    rows = []
    findings = []
    best = None

    for a in cols:
        line = [a]
        for b in cols:
            if a == b:
                line.append('1.000')
                continue
            fn = stats.pearson if method == 'pearson' else stats.spearman
            r = fn(series[a], series[b])
            line.append('—' if r is None else '%.3f' % r)
            if a < b and r is not None:
                if best is None or abs(r) > abs(best[2]):
                    best = (a, b, r)
        rows.append(line)

    if best:
        a, b, r = best
        findings.append('「%s」与「%s」相关性最强，%s相关系数 %.3f（%s%s）。'
                        % (a, b, '皮尔逊' if method == 'pearson' else '斯皮尔曼',
                           r, stats.corr_strength(r), '正相关' if r > 0 else '负相关'))
    findings.append('相关系数只反映线性关联强度，不代表因果关系。')

    return _result('corr', '相关分析', header, rows,
                   note='%s相关系数，范围 -1 ~ 1；绝对值越大关联越强'
                        % ('皮尔逊' if method == 'pearson' else '斯皮尔曼'),
                   chart={'type': 'heat', 'matrix': True},
                   findings=findings)


# --------------------------------------------------------------------------
# 趋势
# --------------------------------------------------------------------------

_RE_YEAR_IN_TEXT = None


def _period_key(value, freq='year'):
    """从任意值抽取时间周期。

    先尝试严格日期解析；失败再退化成"从文本里抓 4 位年份"。
    后者是为了兜住「2006\\n(第一批)」「二〇〇六年」清洗前的半结构化时间列——
    这类值在真实表格里极常见，解析不了就等于整个趋势分析失效。
    """
    global _RE_YEAR_IN_TEXT
    if _RE_YEAR_IN_TEXT is None:
        import re
        _RE_YEAR_IN_TEXT = re.compile(r'(19|20)\d{2}')

    d = stats.parse_date(value)
    if d is not None:
        if freq == 'year':
            return '%d' % d.year, d.year
        if freq == 'quarter':
            q = (d.month - 1) // 3 + 1
            return '%dQ%d' % (d.year, q), d.year * 10 + q
        return '%d-%02d' % (d.year, d.month), d.year * 100 + d.month

    if freq == 'year':
        m = _RE_YEAR_IN_TEXT.search(str(value))
        if m:
            y = int(m.group(0))
            return '%d' % y, y
    return None


def trend_series(table, time_col, metric_col=None, agg='count', freq='year'):
    ti = table.col_index(time_col)
    if ti < 0:
        return None
    mi = table.col_index(metric_col) if metric_col else -1

    buckets = {}
    order = {}
    skipped = 0

    for row in table.rows:
        raw = row[ti] if ti < len(row) else ''
        key = _period_key(raw, freq)
        if key is None:
            if str(raw).strip():
                skipped += 1
            continue
        label, sort_key = key
        order[label] = sort_key
        if mi >= 0:
            v = stats.to_number(row[mi] if mi < len(row) else '')
            if v is None:
                continue
            buckets.setdefault(label, []).append(v)
        else:
            buckets.setdefault(label, []).append(1)

    if not buckets:
        return None

    labels = sorted(buckets, key=lambda k: order[k])
    header = [{'year': '年份', 'quarter': '季度', 'month': '月份'}[freq],
              '记录数' if mi < 0 else '%s(%s)' % (metric_col, agg), '占比', '环比']
    rows = []
    raw_vals = {}
    prev = None
    total = sum(len(v) for v in buckets.values()) or 1
    for lab in labels:
        vals = buckets[lab]
        val = len(vals) if mi < 0 else {
            'sum': sum(vals), 'mean': sum(vals) / len(vals),
            'max': max(vals), 'min': min(vals), 'count': len(vals),
        }.get(agg, sum(vals))
        raw_vals[lab] = val
        mom = ''
        if prev is not None and prev != 0:
            mom = '%+.1f%%' % ((val - prev) / prev * 100)
        rows.append([lab, stats.fmt_num(val),
                     '%.1f%%' % (val / total * 100), mom])
        prev = val

    findings = []
    peak_lab = max(labels, key=lambda l: raw_vals[l])
    findings.append('时间范围 %s ~ %s，共 %d 个%s。'
                    % (labels[0], labels[-1], len(labels),
                       {'year': '年份', 'quarter': '季度', 'month': '月份'}[freq]))
    findings.append('%s 数值最高（%s）。' % (peak_lab, stats.fmt_num(raw_vals[peak_lab])))
    if skipped:
        findings.append('有 %d 条记录的时间无法解析，未计入趋势。' % skipped)

    return _result('trend', '趋势：按%s' % {'year': '年', 'quarter': '季度', 'month': '月'}[freq],
                   header, rows,
                   note='时间从「%s」解析；无法解析的记录不计入' % time_col,
                   chart={'type': 'line', 'x': header[0], 'y': header[1]},
                   findings=findings)


# --------------------------------------------------------------------------
# 集中度
# --------------------------------------------------------------------------

def concentration(table, key_col, metric_col=None, top=10):
    ki = table.col_index(key_col)
    if ki < 0:
        return None
    mi = table.col_index(metric_col) if metric_col else -1

    buckets = {}
    for row in table.rows:
        k = str(row[ki] if ki < len(row) else '').strip()
        if not k:
            continue
        if mi >= 0:
            v = stats.to_number(row[mi] if mi < len(row) else '')
            if v is None:
                continue
            buckets[k] = buckets.get(k, 0.0) + v
        else:
            buckets[k] = buckets.get(k, 0.0) + 1

    if len(buckets) < 3:
        return None

    p = stats.pareto(list(buckets.items()))
    header = [key_col, '数值', '占比', '累计占比']
    rows = []
    for it in p['items'][:top]:
        rows.append([it['name'], stats.fmt_num(it['value']),
                     '%.1f%%' % (it['share'] * 100),
                     '%.1f%%' % (it['cum_share'] * 100)])
    if len(p['items']) > top:
        rows.append(['其余 %d 项' % (len(p['items']) - top), '', '',
                     '%.1f%%' % (p['items'][top - 1]['cum_share'] * 100)])

    g = stats.gini(list(buckets.items()))
    findings = [
        '共 %d 个取值，前 %d 项合计占 %.1f%%。' % (len(buckets), min(top, len(buckets)),
                                            p['items'][min(top, len(buckets)) - 1]['cum_share'] * 100),
        '前 1 项占 %.1f%%，前 5 项占 %.1f%%，前 10 项占 %.1f%%。'
        % (p['top1'] * 100, p['cr5'] * 100, p['cr10'] * 100),
    ]
    if g is not None:
        level = '高度集中' if g > 0.6 else ('较为集中' if g > 0.4 else '相对均衡')
        findings.append('基尼系数 %.3f，分布%s。' % (g, level))

    return _result('concentration', '集中度：%s' % key_col, header, rows,
                   note='按数值降序，累计占比用于判断「少数项占大头」的程度',
                   chart={'type': 'pareto', 'x': key_col, 'y': '数值'},
                   findings=findings)


# --------------------------------------------------------------------------
# Top N
# --------------------------------------------------------------------------

def top_rows(table, sort_col, n=10, desc=True, cols=None):
    si = table.col_index(sort_col)
    if si < 0:
        return None

    rows = []
    for row in table.rows:
        r = list(row) + [''] * (table.n_cols - len(row))
        v = stats.to_number(r[si])
        rows.append((v, r))

    numeric_ok = sum(1 for v, _ in rows if v is not None) > len(rows) * 0.5
    if numeric_ok:
        rows.sort(key=lambda x: (x[0] is None, -(x[0] or 0) if desc else (x[0] or 0)))
    else:
        rows.sort(key=lambda x: str(x[1][si]), reverse=desc)

    pick = rows[:n]
    show_cols = cols or list(table.header)
    idxs = [table.col_index(c) for c in show_cols]
    idxs = [i for i in idxs if i >= 0]

    out_rows = [[r[i] for i in idxs] for _, r in pick]
    return _result('top', 'Top %d：按 %s' % (n, sort_col),
                   show_cols, out_rows,
                   note='按%s%s排序取前 %d 行' % (sort_col, '降序' if desc else '升序', n),
                   findings=[])


# --------------------------------------------------------------------------
# 分布
# --------------------------------------------------------------------------

def distribution(table, col, bins=10):
    ci = table.col_index(col)
    if ci < 0:
        return None
    vals = _numeric_values(table, ci)
    valid = [v for v in vals if v is not None]
    if len(valid) < 5:
        return None

    hist = stats.histogram(valid, bins=bins)
    header = ['区间', '数量', '占比']
    rows = [['%s ~ %s' % (stats.fmt_num(h['lo']), stats.fmt_num(h['hi'])),
             h['count'], '%.1f%%' % (h['ratio'] * 100)] for h in hist]

    d = stats.describe([v for v in table.values(ci)], numeric=True)
    findings = []
    sk = d.get('skew')
    if sk is not None:
        if abs(sk) < 0.5:
            shape = '接近对称'
        elif sk > 0:
            shape = '右偏（大部分值偏小，少数高值拉长尾部）'
        else:
            shape = '左偏（大部分值偏大，少数低值拉低尾部）'
        findings.append('分布%s，偏度 %.2f。' % (shape, sk))
    findings.append('四分位区间 %s ~ %s，中位数 %s。'
                    % (stats.fmt_num(d.get('p25')), stats.fmt_num(d.get('p75')),
                       stats.fmt_num(d.get('median'))))

    return _result('dist_%s' % col, '分布：%s' % col, header, rows,
                   note='等宽分箱，共 %d 组' % bins,
                   chart={'type': 'hist', 'col': col},
                   findings=findings)


# --------------------------------------------------------------------------
# 文本
# --------------------------------------------------------------------------

def text_summary(table, col, topn=20):
    ci = table.col_index(col)
    if ci < 0:
        return None
    texts = [str(r[ci]) for r in table.rows if ci < len(r) and str(r[ci]).strip()]
    if not texts:
        return None

    kw = stats.top_keywords(texts, topn)
    if not kw:
        return None

    header = ['词', '出现次数']
    rows = [[w, n] for w, n in kw]
    lengths = [len(t) for t in texts]

    findings = [
        '共 %d 条非空文本，平均长度 %.1f 字，最长 %d 字。'
        % (len(texts), sum(lengths) / len(lengths), max(lengths)),
        '高频词：%s。' % '、'.join(w for w, _ in kw[:8]),
    ]
    return _result('text_%s' % col, '文本高频词：%s' % col, header, rows,
                   note='中文按单字与二元组切分，已去掉常见虚词；仅反映词频，不代表语义',
                   chart={'type': 'barh', 'category': '词', 'value': '出现次数'},
                   findings=findings)


# --------------------------------------------------------------------------
# 自动推荐分析组合
# --------------------------------------------------------------------------

def auto_analyses(table, max_items=8):
    """按字段角色自动挑出这张表值得做的分析。"""
    from .classify import suggest_group_columns, APPROX_DIM_MAX

    cols = table.columns()
    dims = [c for c in cols if c.role in ('dim', 'bool') and 1 < c.uniques <= APPROX_DIM_MAX]
    metrics = [c for c in cols if c.role == ROLE_METRIC]
    times = [c for c in cols if c.role == ROLE_TIME]

    dims.sort(key=lambda c: c.uniques)
    plan = []

    # 1. 最有解释力的维度（取值 3~12 最佳）
    best_dim = None
    for c in dims:
        if 3 <= c.uniques <= 12:
            best_dim = c
            break
    if best_dim is None and dims:
        best_dim = dims[0]

    if best_dim:
        plan.append(('group', {'key_col': best_dim.name, 'metric_col': None}))
        if metrics:
            plan.append(('group', {'key_col': best_dim.name, 'metric_col': metrics[0].name,
                                   'agg': 'sum'}))

    # 2. 第二个维度与第一个交叉
    others = [c for c in dims if c is not best_dim and c.uniques <= 30]
    if best_dim and others and len(plan) < max_items:
        plan.append(('cross', {'row_col': best_dim.name, 'col_col': others[0].name}))

    # 3. 趋势
    if times and len(plan) < max_items:
        plan.append(('trend', {'time_col': times[0].name, 'metric_col': None, 'freq': 'year'}))

    # 4. 描述统计
    if len(plan) < max_items:
        plan.append(('describe', {}))

    # 5. 集中度（值最多的维度）
    if best_dim and len(plan) < max_items:
        plan.append(('concentration', {'key_col': best_dim.name, 'metric_col': None}))

    # 6. 数值分布与相关
    if metrics and len(plan) < max_items:
        plan.append(('distribution', {'col': metrics[0].name}))
    if len(metrics) >= 2 and len(plan) < max_items:
        plan.append(('corr', {'cols': [c.name for c in metrics[:4]]}))

    # 7. 文本词频
    texts = [c for c in cols if c.role == 'text' and c.avg_len >= 4]
    if texts and len(plan) < max_items:
        plan.append(('text', {'col': texts[0].name}))

    return plan[:max_items]


def run_plan(table, plan):
    """按 auto_analyses 给出的计划执行，返回结果列表。"""
    out = []
    for name, kwargs in plan:
        try:
            if name == 'group':
                r = group_summary(table, kwargs['key_col'],
                                  kwargs.get('metric_col'), kwargs.get('agg', 'sum'))
            elif name == 'cross':
                r = cross_summary(table, kwargs['row_col'], kwargs['col_col'])
            elif name == 'trend':
                r = trend_series(table, kwargs['time_col'], kwargs.get('metric_col'),
                                 kwargs.get('agg', 'count'), kwargs.get('freq', 'year'))
            elif name == 'describe':
                r = describe_table(table)
            elif name == 'concentration':
                r = concentration(table, kwargs['key_col'], kwargs.get('metric_col'))
            elif name == 'distribution':
                r = distribution(table, kwargs['col'])
            elif name == 'corr':
                r = corr_matrix(table, kwargs['cols'])
            elif name == 'text':
                r = text_summary(table, kwargs['col'])
            else:
                r = None
            if r:
                out.append(r)
        except Exception:
            continue
    return out
