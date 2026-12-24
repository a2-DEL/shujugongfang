# -*- coding: utf-8 -*-
"""
classify.py —— 字段角色识别、规则分类、无监督聚类

【能力边界，写死在代码注释里，界面上也要如实告知】
本模块不调用任何云端大模型，做的是：
  ① 基于统计特征与列名线索的**字段角色判定**（编号/时间/分类/数值/文本/布尔）
  ② 基于用户规则的**确定性分类**（关键词、枚举映射、数值区间、日期区间）
  ③ 基于距离的**无监督聚类**（数值 k-means、文本 TF-IDF 余弦）
它能做到"把 7000 行稳定分进 20 个类，且结果可复现、可审计"；
做不到"读一段话判断它的语义或情感"。产品文案不得宣称后者。
"""

from __future__ import annotations

import datetime
import re

from . import stats
from .table import (
    ROLE_BOOL, ROLE_DIM, ROLE_EMPTY, ROLE_ID, ROLE_LABEL, ROLE_METRIC,
    ROLE_TEXT, ROLE_TIME, Column, Table,
)

# --------------------------------------------------------------------------
# 列名线索
# --------------------------------------------------------------------------

NAME_TIME = ('日期', '时间', '年份', '年度', '年月', 'day', 'date', 'time', 'month', 'year')
NAME_ID = ('序号', '编号', '编码', '代码', 'id', 'no.', 'key', '单号', '流水号',
           '页码', '行号', '工号', '学号', '证号', '身份证', '手机号', '电话', '账号', '卡号')
NAME_BOOL = ('是否', '有无', 'flag', 'is')
BOOL_TRUE = {'是', 'y', 'yes', 'true', '1', '有', '√', '对', '真'}
BOOL_FALSE = {'否', 'n', 'no', 'false', '0', '无', '×', '错', '假'}

SAMPLE_LIMIT = 800      # 每列最多看多少个非空值来判断类型
SAMPLE_KEEP = 5         # 展示用样本数

_RE_YEAR = re.compile(r'(19|20)\d{2}')


def _looks_like_time_name(name):
    low = str(name).lower()
    return any(k in low for k in NAME_TIME)


def _looks_like_id_name(name):
    low = str(name).lower()
    return any(k in low for k in NAME_ID)


def _looks_like_bool_name(name):
    low = str(name).lower()
    return any(k in low for k in NAME_BOOL)


def _year_ratio(values):
    """值里能提取到 4 位年份的比例。用于识别「2006(第一批)」这种半结构化时间列。"""
    if not values:
        return 0.0
    hit = sum(1 for v in values[:SAMPLE_LIMIT] if _RE_YEAR.search(str(v)))
    return hit / min(len(values), SAMPLE_LIMIT)


def build_columns(table):
    """为一张表生成列画像与角色标签。"""
    n = table.n_rows
    cols = []
    for idx, name in enumerate(table.header):
        values = []
        for row in table.rows:
            v = row[idx] if idx < len(row) else ''
            s = '' if v is None else str(v).strip()
            if s:
                values.append(s)

        total = n
        nulls = total - len(values)
        uniq = len(set(values))
        probe = values[:SAMPLE_LIMIT]

        numeric_ratio = 0.0
        date_ratio = 0.0
        avg_len = 0.0
        if probe:
            nums = sum(1 for v in probe if stats.to_number(v, strict=True) is not None)
            numeric_ratio = nums / len(probe)
            dates = sum(1 for v in probe if stats.parse_date(v) is not None)
            date_ratio = dates / len(probe)
            avg_len = sum(len(v) for v in probe) / len(probe)

        samples = []
        seen = set()
        for v in values:
            if v in seen:
                continue
            seen.add(v)
            samples.append(v)
            if len(samples) >= SAMPLE_KEEP:
                break

        role, dtype = _decide_role(
            name, total, nulls, uniq, numeric_ratio, date_ratio, avg_len, probe)

        cols.append(Column(
            index=idx, name=str(name).strip() or '字段%d' % (idx + 1),
            role=role, dtype=dtype, total=total, nulls=nulls, uniques=uniq,
            numeric_ratio=round(numeric_ratio, 4), date_ratio=round(date_ratio, 4),
            avg_len=round(avg_len, 2), samples=samples,
        ))
    return cols


def _decide_role(name, total, nulls, uniq, num_ratio, date_ratio, avg_len, values):
    """判定顺序很重要：先排除、再定性、最后兜底。

    踩过的坑：
      · 项目序号（1~1557，重复出现）纯数字，会被误判成数值指标 —— 靠列名优先判编号解决
      · 推荐企业名称（99 个全唯一）会被"唯一率高即 ID"规则误判成编号 —— 改用高基数文本
      · 公布时间（"2006\\n(第一批)"）解析不出日期，会被判成分类 —— 补年份提取兜底
    """
    if total == 0:
        return ROLE_EMPTY, 'text'
    non_null = total - nulls
    if non_null == 0 or nulls / total > 0.95:
        return ROLE_EMPTY, 'text'

    unique_rate = uniq / non_null if non_null else 0.0

    # 1. 时间
    if date_ratio >= 0.9:
        return ROLE_TIME, 'date'
    if _looks_like_time_name(name):
        if date_ratio >= 0.5:
            return ROLE_TIME, 'date'
        if _year_ratio(values) >= 0.8:
            return ROLE_TIME, 'text'      # 如「2006(第一批)」，可拆分但不规范

    # 2. 布尔
    if uniq <= 3 and values:
        low = {v.lower() for v in values[:50]}
        if low <= (BOOL_TRUE | BOOL_FALSE) and len(low) <= 2:
            return ROLE_BOOL, 'bool'

    # 3. 编号：列名说了算。序号类字段哪怕重复率高（同一项目多条申报）也是编号
    if _looks_like_id_name(name):
        return ROLE_ID, 'number' if num_ratio >= 0.9 else 'text'

    # 4. 长文本：再高的唯一率也是文本，不是编号
    if avg_len >= 25:
        return ROLE_TEXT, 'text'

    # 5. 数值指标
    if num_ratio >= 0.9:
        return ROLE_METRIC, 'number'

    # 6. 高基数文本（名称、单位名这类）
    if unique_rate >= 0.9:
        return ROLE_TEXT, 'text'

    # 7. 低基数 → 分类维度
    if uniq <= 50 or unique_rate <= 0.5:
        return ROLE_DIM, 'text'

    return ROLE_TEXT, 'text'


APPROX_DIM_MAX = 300     # 超过这个唯一值数，认为不适合直接当维度分组


def suggest_group_columns(table, limit=8):
    """推荐可作分组维度的列（唯一值不太多）。"""
    cols = [c for c in table.columns()
            if c.role in (ROLE_DIM, ROLE_BOOL, ROLE_TIME) and 1 < c.uniques <= APPROX_DIM_MAX]
    cols.sort(key=lambda c: (c.role != ROLE_DIM, -c.uniques))
    return cols[:limit]


# --------------------------------------------------------------------------
# 规则分类
# --------------------------------------------------------------------------

KIND_KEYWORD = 'keyword'      # 字段包含任一关键词 → 该标签
KIND_MAP = 'map'              # 字段取值在映射表中 → 该标签
KIND_RANGE = 'range'          # 数值落在区间 → 该标签
KIND_DATE = 'date_range'      # 日期落在区间 → 该标签

KIND_LABEL = {
    KIND_KEYWORD: '关键词',
    KIND_MAP: '取值映射',
    KIND_RANGE: '数值区间',
    KIND_DATE: '日期区间',
}


class Rule:
    """一条分类规则。"""

    __slots__ = ('name', 'source', 'kind', 'output', 'value', 'priority')

    def __init__(self, name, source, kind, output, value, priority=0):
        self.name = name          # 规则说明
        self.source = source      # 依据哪个字段
        self.kind = kind
        self.output = output      # 命中后打的标签
        self.value = value        # keyword: [str] / map: {k:v} / range: (lo,hi) / date: (y1,m1,y2,m2)
        self.priority = priority

    def match(self, raw):
        if raw is None:
            return False
        s = str(raw).strip()
        if not s:
            return False

        if self.kind == KIND_KEYWORD:
            words = self.value or []
            return any(w and w in s for w in words)

        if self.kind == KIND_MAP:
            table = self.value or {}
            if s in table:
                return True
            low = s.lower()
            for k in table:
                if str(k).lower() == low:
                    return True
            return False

        if self.kind == KIND_RANGE:
            v = stats.to_number(s)
            if v is None:
                return False
            lo, hi = self.value
            if lo is not None and v < lo:
                return False
            if hi is not None and v > hi:
                return False
            return True

        if self.kind == KIND_DATE:
            d = stats.parse_date(s)
            if d is None:
                return False
            y1, m1, y2, m2 = self.value
            left = datetime.date(y1, m1, 1)
            right = datetime.date(y2, m2, 28)
            return left <= d <= right

        return False

    def display_value(self):
        if self.kind == KIND_KEYWORD:
            return '、'.join(self.value or [])
        if self.kind == KIND_MAP:
            return '共 %d 条映射' % len(self.value or {})
        if self.kind == KIND_RANGE:
            lo, hi = self.value
            return '%s ~ %s' % ('-' if lo is None else lo, '+' if hi is None else hi)
        if self.kind == KIND_DATE:
            y1, m1, y2, m2 = self.value
            return '%d-%02d ~ %d-%02d' % (y1, m1, y2, m2)
        return ''

    def as_dict(self):
        return {
            'name': self.name, 'source': self.source, 'kind': self.kind,
            'output': self.output, 'value': self.value, 'priority': self.priority,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(d.get('name', ''), d.get('source', ''), d.get('kind', KIND_KEYWORD),
                   d.get('output', ''), d.get('value'), d.get('priority', 0))


DEFAULT_LABEL = '其他'


def apply_rules(table, rules, out_col='分类结果'):
    """按规则给每行打标签，返回 (新表, 统计 dict)。

    多条规则命中时取 priority 最高的；都没命中归为「其他」。
    """
    if not table.header:
        return table.copy(), {}

    src_idx = {}
    for r in rules:
        if r.source not in src_idx:
            src_idx[r.source] = table.col_index(r.source)

    ordered = sorted(rules, key=lambda r: -r.priority)

    new = table.copy()
    new.header = list(table.header) + [out_col]
    new.rows = []

    counts = {}
    for row in table.rows:
        label = DEFAULT_LABEL
        for r in ordered:
            i = src_idx.get(r.source, -1)
            if i < 0:
                continue
            raw = row[i] if i < len(row) else ''
            if r.match(raw):
                if r.kind == KIND_MAP:
                    # 映射表可以给出精确目标值
                    s = str(raw).strip()
                    label = (r.value or {}).get(s) or (r.value or {}).get(s.lower()) or r.output
                else:
                    label = r.output
                break
        counts[label] = counts.get(label, 0) + 1
        new.rows.append(list(row) + [label])

    new.invalidate()
    return new, counts


# --------------------------------------------------------------------------
# 聚类
# --------------------------------------------------------------------------

def cluster_numeric(table, col_names, k=None):
    """对若干数值列做 k-means，返回 (新表, 每群画像 list, k)。"""
    idxs = [table.col_index(n) for n in col_names]
    idxs = [i for i in idxs if i >= 0]
    if not idxs:
        return table.copy(), [], 0

    rows = []
    row_ptr = []
    for ri, row in enumerate(table.rows):
        vec = []
        ok = True
        for i in idxs:
            v = stats.to_number(row[i] if i < len(row) else '')
            if v is None:
                ok = False
                break
            vec.append(v)
        if ok:
            rows.append(vec)
            row_ptr.append(ri)

    if len(rows) < 4:
        return table.copy(), [], 0

    norm = stats.normalize_matrix(rows)
    if k is None:
        k = stats.choose_k(norm)
    labels, centers, _ = stats.kmeans(norm, k)

    # 每个簇的原始尺度画像
    profiles = []
    for ci in range(k):
        members = [rows[i] for i in range(len(rows)) if labels[i] == ci]
        if not members:
            profiles.append({'cluster': ci, 'count': 0})
            continue
        prof = {'cluster': ci, 'count': len(members)}
        for j, name in enumerate(col_names):
            col = [m[j] for m in members]
            prof[name] = {
                'mean': round(stats.mean(col), 4),
                'min': round(min(col), 4),
                'max': round(max(col), 4),
            }
        profiles.append(prof)

    new = table.copy()
    new.header = list(table.header) + ['群体']
    new.rows = []
    lab_map = {row_ptr[i]: labels[i] + 1 for i in range(len(rows))}
    for ri, row in enumerate(table.rows):
        lab = lab_map.get(ri)
        new.rows.append(list(row) + [('第%d群' % lab) if lab else ''])
    new.invalidate()
    return new, profiles, k


def cluster_text(table, col_name, k=5):
    """对一列文本聚类，返回 (新表, 每群画像 list, k)。"""
    idx = table.col_index(col_name)
    if idx < 0 or not table.rows:
        return table.copy(), [], 0

    docs = []
    row_ptr = []
    for ri, row in enumerate(table.rows):
        s = str(row[idx] if idx < len(row) else '').strip()
        if not s:
            continue
        docs.append(s)
        row_ptr.append(ri)

    if len(docs) < k * 2:
        return table.copy(), [], 0

    labels, _ = stats.cluster_text(docs, k)

    profiles = []
    for ci in range(k):
        texts = [docs[i] for i in range(len(docs)) if labels[i] == ci]
        profiles.append({
            'cluster': ci,
            'count': len(texts),
            'keywords': stats.top_keywords(texts, 8),
            'sample': texts[0] if texts else '',
        })

    new = table.copy()
    new.header = list(table.header) + ['文本群体']
    new.rows = []
    lab_map = {row_ptr[i]: labels[i] + 1 for i in range(len(docs))}
    for ri, row in enumerate(table.rows):
        lab = lab_map.get(ri)
        new.rows.append(list(row) + [('第%d群' % lab) if lab else ''])
    new.invalidate()
    return new, profiles, k
