# -*- coding: utf-8 -*-
"""
table.py —— 统一数据模型

整个工具只有一种数据结构：Table。
  · 读文件得到 list[Table]
  · 体检、清洗、整理、分析全部在 Table 上做
  · 写出时再从 Table 转成 xlsx / docx / html

刻意不使用 pandas：pandas 会自动把 "0001" 读成 1、把日期读成 Timestamp，
这类静默变形在数据清洗场景里是灾难。这里一律保留源文本，类型只在分析时临时转换。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# 字段角色
# --------------------------------------------------------------------------

ROLE_ID = 'id'          # 编号：唯一标识，不参与统计分析
ROLE_TIME = 'time'      # 时间：可解析为日期
ROLE_DIM = 'dim'        # 维度：分类/枚举，用于分组
ROLE_METRIC = 'metric'  # 指标：数值，用于统计
ROLE_TEXT = 'text'      # 文本：自由文本
ROLE_BOOL = 'bool'      # 布尔：是/否
ROLE_EMPTY = 'empty'    # 空列

ALL_ROLES = (ROLE_ID, ROLE_TIME, ROLE_DIM, ROLE_METRIC, ROLE_TEXT, ROLE_BOOL, ROLE_EMPTY)

ROLE_LABEL = {
    ROLE_ID: '编号',
    ROLE_TIME: '时间',
    ROLE_DIM: '分类',
    ROLE_METRIC: '数值',
    ROLE_TEXT: '文本',
    ROLE_BOOL: '布尔',
    ROLE_EMPTY: '空列',
}

ROLE_HINT = {
    ROLE_ID: '唯一标识，不参与统计',
    ROLE_TIME: '可解析为日期，用于趋势分析',
    ROLE_DIM: '分类维度，用于分组对比',
    ROLE_METRIC: '数值指标，可求和求均值',
    ROLE_TEXT: '自由文本，可做词频',
    ROLE_BOOL: '是非取值，按二元维度处理',
    ROLE_EMPTY: '几乎全空',
}

# 界面配色（胶囊底色 / 字色）
ROLE_COLOR = {
    ROLE_ID: ('#EFEBE6', '#6B6B6B'),
    ROLE_TIME: ('#E4EEF9', '#1F5C9E'),
    ROLE_DIM: ('#E6F3EA', '#1D7A46'),
    ROLE_METRIC: ('#FBEFDF', '#A8611A'),
    ROLE_TEXT: ('#F1EAF7', '#6B3E9E'),
    ROLE_BOOL: ('#E2F2F3', '#17727A'),
    ROLE_EMPTY: ('#F0F0F0', '#999999'),
}

NUMERIC_ROLES = (ROLE_METRIC,)
GROUP_ROLES = (ROLE_DIM, ROLE_BOOL, ROLE_TIME)


# --------------------------------------------------------------------------
# 列
# --------------------------------------------------------------------------

@dataclass
class Column:
    """一列的画像信息。由 classify.build_columns 填充。"""

    index: int
    name: str
    role: str = ROLE_DIM
    dtype: str = 'text'           # 存储类型：text / number / date / bool
    total: int = 0
    nulls: int = 0
    uniques: int = 0
    numeric_ratio: float = 0.0    # 可转数字的比例
    date_ratio: float = 0.0       # 可解析日期的比例
    avg_len: float = 0.0
    samples: list = field(default_factory=list)

    @property
    def non_null(self):
        return max(0, self.total - self.nulls)

    @property
    def null_rate(self):
        return self.nulls / self.total if self.total else 0.0

    @property
    def unique_rate(self):
        base = self.non_null
        return self.uniques / base if base else 0.0

    def as_dict(self):
        return {
            'index': self.index,
            'name': self.name,
            'role': self.role,
            'role_label': ROLE_LABEL.get(self.role, self.role),
            'dtype': self.dtype,
            'total': self.total,
            'nulls': self.nulls,
            'null_rate': round(self.null_rate, 4),
            'uniques': self.uniques,
            'unique_rate': round(self.unique_rate, 4),
            'samples': self.samples[:5],
        }


# --------------------------------------------------------------------------
# 表
# --------------------------------------------------------------------------

class Table:
    """一张表：表头 + 行。

    rows 里保留尾部空行（[[''] * n]）—— 体检需要看到它们才能报"尾部空行"，
    清洗阶段再把它们删掉。这样"发现问题"和"处理问题"是两件事，可分别确认。
    """

    __slots__ = ('name', 'header', 'rows', 'kind', 'leading_blank', 'note', 'meta', '_cols')

    def __init__(self, name='数据', header=None, rows=None, kind='sheet',
                 leading_blank=0, note='', meta=None):
        self.name = name
        self.header = list(header or [])
        self.rows = rows if rows is not None else []
        self.kind = kind
        self.leading_blank = leading_blank
        self.note = note
        self.meta = dict(meta or {})
        self._cols = None

    # ---- 基本属性 ----

    @property
    def n_rows(self):
        return len(self.rows)

    @property
    def n_cols(self):
        return len(self.header)

    @property
    def ncols(self):
        """兼容读取器里的旧写法。"""
        return len(self.header)

    @property
    def is_empty(self):
        return not self.header and not self.rows

    def __repr__(self):
        return '<Table %s %dx%d>' % (self.name, self.n_rows, self.n_cols)

    # ---- 列画像 ----

    def columns(self):
        if self._cols is None:
            from .classify import build_columns
            self._cols = build_columns(self)
        return self._cols

    def invalidate(self):
        """改动数据后必须调用，否则列画像是旧的。"""
        self._cols = None

    def col_index(self, name):
        for i, h in enumerate(self.header):
            if i == 0 and str(h).strip() == name:
                return i
        for i, h in enumerate(self.header):
            if str(h).strip() == str(name).strip():
                return i
        return -1

    def col(self, name):
        i = self.col_index(name)
        return None if i < 0 else self._cols[i] if self._cols else None

    # ---- 数据访问 ----

    def cell(self, r, c):
        try:
            return self.rows[r][c]
        except IndexError:
            return ''

    def values(self, col_index):
        """取一列的原始值列表（含空串）。"""
        out = []
        for row in self.rows:
            out.append(row[col_index] if col_index < len(row) else '')
        return out

    def matrix(self):
        """表头 + 全部行，用于写出。"""
        return [list(self.header)] + [list(r) for r in self.rows]

    def to_dicts(self, limit=None):
        rows = self.rows if limit is None else self.rows[:limit]
        keys = [str(h) for h in self.header]
        return [dict(zip(keys, r)) for r in rows]

    # ---- 复制与裁剪 ----

    def copy(self):
        t = Table(self.name, self.header, [list(r) for r in self.rows],
                  self.kind, self.leading_blank, self.note, dict(self.meta))
        return t

    def select_columns(self, indexes):
        """按列下标新建一张表。"""
        header = [self.header[i] for i in indexes]
        rows = []
        for r in self.rows:
            rows.append([r[i] if i < len(r) else '' for i in indexes])
        return Table(self.name, header, rows, self.kind, self.leading_blank, self.note,
                     dict(self.meta))

    def drop_empty_rows(self, keep_tail=False):
        """删除全空行。默认连尾部一起删。"""
        rows = []
        for r in self.rows:
            if any(str(v).strip() for v in r):
                rows.append(r)
            elif keep_tail:
                rows.append(r)
        self.rows = rows
        self.invalidate()

    # ---- 统计辅助 ----

    def metric_columns(self):
        return [c for c in self.columns() if c.role == ROLE_METRIC]

    def group_columns(self):
        return [c for c in self.columns() if c.role in GROUP_ROLES]

    def find_column(self, name):
        for c in self.columns():
            if c.name == name:
                return c
        return None


def is_blank_row(row):
    if not row:
        return True
    for v in row:
        if v is None:
            continue
        if str(v).strip():
            return False
    return True


def is_blank_col(table, index):
    for row in table.rows:
        if index < len(row) and str(row[index]).strip():
            return False
    return True
