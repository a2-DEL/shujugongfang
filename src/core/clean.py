# -*- coding: utf-8 -*-
"""
clean.py —— 通用数据清洗层

三条硬规矩：
  1. 没有任何行业专用规则。不内置"非遗""物流"之类的任何判断，
     所有规则都来自数据本身的结构与格式特征。
  2. 发现问题和处理问题分开。diagnose() 只报告不修改；
     用户确认后由 CleanSession.apply() 逐条执行。
  3. 每一步都可追溯。每个操作生成一条 Action（含参数、影响范围、前后对比），
     直接进 Word 报告的"处理记录"章节。

清洗永远在副本上做，CleanSession 保留原始表快照，可随时 reset。
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass, field

from .table import Table, is_blank_row, is_blank_col

# --------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------

SEVERITY_HIGH = '高'
SEVERITY_MID = '中'
SEVERITY_LOW = '低'

# 不可见字符分两类，处理方式不同：
#   零宽/格式字符 —— 直接删掉。用户看不见，留着只会让匹配和去重失效。
#   类空格字符   —— 换成普通空格。不能删，删了「唐山　市」会粘成「唐山市」。
# 注意 U+200B（零宽空格）是最常见的一个，早期版本漏掉过。
_ZERO_WIDTH = ('\u200b\u200c\u200d\u200e\u200f'
               '\u202a\u202b\u202c\u202d\u202e'
               '\u2060\u2061\u2062\u2063\u2064'
               '\ufeff')
_SPACE_LIKE = '\u00a0\u3000'
_INVISIBLE = _ZERO_WIDTH + _SPACE_LIKE
_INVISIBLE_RE = re.compile('[%s]' % re.escape(_INVISIBLE))
_ZERO_WIDTH_RE = re.compile('[%s]' % re.escape(_ZERO_WIDTH))
_SPACE_LIKE_RE = re.compile('[%s]' % re.escape(_SPACE_LIKE))

# 千分位、货币符号、百分号
_NUM_NOISE_RE = re.compile(r'[¥$€£,，%％]')

# 数字 + 中文单位（"12.5万元"、"300人"）
_UNIT_RE = re.compile(r'^\s*[-+]?[\d,，.]+\s*(万元|亿元|元|人|个|台|吨|件|次|%|％)\s*$')

# 常见日期格式
DATE_PATTERNS = [
    (re.compile(r'^\d{4}-\d{1,2}-\d{1,2}$'), '%Y-%m-%d', 'YYYY-MM-DD'),
    (re.compile(r'^\d{4}/\d{1,2}/\d{1,2}$'), '%Y/%m/%d', 'YYYY/MM/DD'),
    (re.compile(r'^\d{4}\.\d{1,2}\.\d{1,2}$'), '%Y.%m.%d', 'YYYY.MM.DD'),
    (re.compile(r'^\d{4}年\d{1,2}月\d{1,2}日$'), '%Y年%m月%d日', 'YYYY年MM月DD日'),
    (re.compile(r'^\d{1,2}/\d{1,2}/\d{4}$'), '%m/%d/%Y', 'MM/DD/YYYY'),
    (re.compile(r'^\d{1,2}-\d{1,2}-\d{4}$'), '%d-%m-%Y', 'DD-MM-YYYY'),
    (re.compile(r'^\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{1,2}'), '%Y-%m-%d %H:%M', 'YYYY-MM-DD HH:MM'),
    (re.compile(r'^\d{8}$'), '%Y%m%d', 'YYYYMMDD'),
]

# 全角字符区间
_FULLWIDTH_OFFSET = 0xFEE0


# --------------------------------------------------------------------------
# 容器
# --------------------------------------------------------------------------

@dataclass
class Issue:
    """一个数据问题。"""

    kind: str                 # 问题类型标识
    title: str                # 一句话标题
    severity: str             # 高/中/低
    columns: list = field(default_factory=list)
    count: int = 0            # 影响行数或单元格数
    sample: list = field(default_factory=list)   # 样例值（最多 5 个）
    message: str = ''         # 说明
    suggestion: str = ''      # 建议怎么处理
    fix_op: str = ''          # 对应的清洗操作名（界面可直接调用）
    fix_params: dict = field(default_factory=dict)

    def as_dict(self):
        return {'kind': self.kind, 'title': self.title, 'severity': self.severity,
                'columns': self.columns, 'count': self.count, 'sample': self.sample,
                'message': self.message, 'suggestion': self.suggestion,
                'fix_op': self.fix_op, 'fix_params': self.fix_params}


@dataclass
class Action:
    """一步清洗操作的记录。"""

    op: str
    title: str
    params: dict = field(default_factory=dict)
    affected_rows: int = 0
    affected_cells: int = 0
    rows_before: int = 0
    rows_after: int = 0
    cols_before: int = 0
    cols_after: int = 0
    detail: str = ''
    note: str = ''

    def as_dict(self):
        return {'op': self.op, 'title': self.title, 'params': self.params,
                'affected_rows': self.affected_rows, 'affected_cells': self.affected_cells,
                'rows_before': self.rows_before, 'rows_after': self.rows_after,
                'cols_before': self.cols_before, 'cols_after': self.cols_after,
                'detail': self.detail, 'note': self.note}


class CleanError(Exception):
    """清洗错误，界面层直接展示 message。"""


# --------------------------------------------------------------------------
# 值级别工具
# --------------------------------------------------------------------------

def _s(v):
    """安全转字符串。"""
    if v is None:
        return ''
    return str(v)


def _has_invisible(s):
    return bool(_INVISIBLE_RE.search(s))


def _strip_invisible(s):
    s = _ZERO_WIDTH_RE.sub('', s)
    return _SPACE_LIKE_RE.sub(' ', s)


def _fullwidth_to_halfwidth(s):
    out = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:                    # 全角空格 → 半角空格
            out.append(' ')
        elif 0xFF01 <= code <= 0xFF5E:        # 全角 ASCII
            out.append(chr(code - _FULLWIDTH_OFFSET))
        else:
            out.append(ch)
    return ''.join(out)


def _looks_numeric(s):
    """是否像数字（含千分位/货币/百分号也算）。"""
    t = _s(s).strip()
    if not t:
        return False
    return bool(re.match(r'^[-+]?[\d,，.]+\s*%?$', t)
                or re.match(r'^[¥$€£]\s*[-+]?[\d,，.]+$', t)
                or _UNIT_RE.match(t))


def _parse_number(s):
    """把带噪声的数字字符串解析成 float，失败返回 None。"""
    t = _s(s).strip()
    if not t:
        return None
    t = _strip_invisible(t)
    # 单位换算：万元/亿元
    mult = 1.0
    m = re.match(r'^([-+]?[\d,，.]+)\s*(万元|亿元|元)$', t)
    if m:
        num, unit = m.group(1), m.group(2)
        mult = {'万元': 1e4, '亿元': 1e8, '元': 1.0}[unit]
    else:
        m = re.match(r'^([-+]?[\d,，.]+)\s*(人|个|台|吨|件|次)$', t)
        if m:
            num = m.group(1)
        else:
            num = t
    pct = num.endswith('%') or num.endswith('％')
    num = _NUM_NOISE_RE.sub('', num)
    try:
        val = float(num) * mult
    except ValueError:
        return None
    return val / 100.0 if pct else val


def _detect_date_format(s):
    """返回 (strptime 格式, 格式说明) 或 None。"""
    t = _s(s).strip()
    if not t:
        return None
    for rx, fmt, desc in DATE_PATTERNS:
        if rx.match(t):
            return fmt, desc
    return None


# --------------------------------------------------------------------------
# 体检（只报告，不修改）
# --------------------------------------------------------------------------

def diagnose(table, max_sample=5):
    """全面体检，返回 Issue 列表（按严重度排序）。

    绝不修改 table。
    """
    if table is None or (not table.header and not table.rows):
        return [Issue(kind='empty', title='表是空的', severity=SEVERITY_HIGH,
                      message='既没有表头也没有数据行。',
                      suggestion='请重新选择文件，或检查文件是否只有一个空工作表。')]

    issues = []
    n_rows, n_cols = len(table.rows), len(table.header)
    issues += _diag_structure(table)
    issues += _diag_blank(table)
    issues += _diag_duplicate(table, max_sample)
    issues += _diag_text(table, max_sample)
    issues += _diag_number(table, max_sample)
    issues += _diag_date(table, max_sample)
    issues += _diag_outlier(table, max_sample)

    order = {SEVERITY_HIGH: 0, SEVERITY_MID: 1, SEVERITY_LOW: 2}
    issues.sort(key=lambda i: (order.get(i.severity, 9), -i.count))
    return issues


def _diag_structure(table):
    out = []
    header = table.header

    # 表头问题
    empty_h = [i for i, h in enumerate(header) if not _s(h).strip()]
    if empty_h:
        out.append(Issue(
            kind='empty_header', title='表头有空列名', severity=SEVERITY_MID,
            columns=[header[i] or ('第%d列' % (i + 1)) for i in empty_h],
            count=len(empty_h),
            message='有 %d 列没有列名。' % len(empty_h),
            suggestion='给这些列起名，或直接删除。',
            fix_op='drop_column', fix_params={'columns': [header[i] for i in empty_h]}))

    seen, dup = {}, []
    for i, h in enumerate(header):
        k = _s(h).strip()
        if not k:
            continue
        if k in seen:
            dup.append(k)
        else:
            seen[k] = i
    if dup:
        out.append(Issue(
            kind='dup_header', title='表头有重名列', severity=SEVERITY_HIGH,
            columns=sorted(set(dup)), count=len(set(dup)),
            message='列名 %s 重复出现。' % '、'.join(sorted(set(dup))),
            suggestion='重名列会导致后续分析取错列，必须改名或删除。',
            fix_op='rename_column', fix_params={}))

    # 行长度不一致
    ragged = [i + 1 for i, r in enumerate(table.rows) if len(r) != len(header)]
    if ragged:
        out.append(Issue(
            kind='ragged_rows', title='行的列数与表头不一致', severity=SEVERITY_MID,
            count=len(ragged), sample=ragged[:5],
            message='有 %d 行的列数和表头（%d 列）对不上。' % (len(ragged), len(header)),
            suggestion='通常是源文件有合并单元格或尾部有多余分隔符，'
                       '补齐或截断到表头长度即可。',
            fix_op='fix_ragged', fix_params={}))
    return out


def _diag_blank(table):
    out = []
    rows = table.rows
    blank_idx = [i for i, r in enumerate(rows) if is_blank_row(r)]
    if blank_idx:
        # 区分尾部连续空行和中间空行
        tail = 0
        for i in range(len(rows) - 1, -1, -1):
            if is_blank_row(rows[i]):
                tail += 1
            else:
                break
        mid = len(blank_idx) - tail
        if tail:
            out.append(Issue(
                kind='tail_blank', title='表格末尾有 %d 行空行' % tail,
                severity=SEVERITY_MID, count=tail,
                message='末尾有 %d 行完全没有内容。' % tail,
                suggestion='直接删除。',
                fix_op='remove_empty_rows', fix_params={}))
        if mid:
            out.append(Issue(
                kind='mid_blank', title='表格中间有 %d 行空行' % mid,
                severity=SEVERITY_HIGH, count=mid, sample=blank_idx[:5],
                message='数据中间夹杂 %d 行空行，会把数据切成两段。' % mid,
                suggestion='删除空行。',
                fix_op='remove_empty_rows', fix_params={}))

    blank_cols = [i for i in range(len(table.header)) if is_blank_col(table, i)]
    if blank_cols:
        names = [table.header[i] or ('第%d列' % (i + 1)) for i in blank_cols]
        out.append(Issue(
            kind='blank_col', title='有 %d 列完全为空' % len(blank_cols),
            severity=SEVERITY_MID, columns=names, count=len(blank_cols),
            message='列 %s 没有任何内容。' % '、'.join(names),
            suggestion='删除这些列。',
            fix_op='remove_empty_cols', fix_params={}))

    # 缺失值（按列统计）。
    # 必须排除全空行：否则一张尾部带 3000 行空行的表会被报成"几万处缺失"，
    # 那是空行问题不是缺失问题，两者要分开报。
    data_rows = [r for r in rows if not is_blank_row(r)]
    if not data_rows:
        return out
    missing = []
    for i, h in enumerate(table.header):
        n = 0
        for r in data_rows:
            v = r[i] if i < len(r) else ''
            if not _s(v).strip():
                n += 1
        if n:
            missing.append((_s(h) or ('第%d列' % (i + 1)), n, n / len(data_rows)))
    if missing:
        missing.sort(key=lambda x: -x[1])
        worst = missing[0]
        sev = SEVERITY_HIGH if worst[2] > 0.3 else (SEVERITY_MID if worst[2] > 0.05
                                                    else SEVERITY_LOW)
        # 缺失值不给自动操作：填充方式（均值/中位数/众数/常数/删行）必须由用户决定，
        # 软件替用户选会直接改变分析结果。
        out.append(Issue(
            kind='missing', title='有 %d 列存在缺失值' % len(missing), severity=sev,
            columns=[m[0] for m in missing],
            count=sum(m[1] for m in missing),
            sample=['%s：%d 处（%.1f%%）' % (m[0], m[1], m[2] * 100) for m in missing[:5]],
            message='共 %d 个单元格为空（已排除全空行）。缺失最多的列是 %s（%d 处，%.1f%%）。'
                    % (sum(m[1] for m in missing), worst[0], worst[1], worst[2] * 100),
            suggestion='缺失率高（>30%）的列建议直接删除；'
                       '缺失率低的列请自己选填充方式：均值/中位数/众数/常数，'
                       '或者删除对应行。不同方式结果差别很大，软件不替你决定。',
            fix_op='', fix_params={}))
    return out


def _diag_duplicate(table, max_sample):
    out = []
    seen, dups = {}, []
    for i, r in enumerate(table.rows):
        key = tuple(_s(v).strip() for v in r)
        if not any(key):
            continue
        if key in seen:
            dups.append(i + 1)
        else:
            seen[key] = i + 1
    if dups:
        rate = len(dups) / len(table.rows) if table.rows else 0
        sev = SEVERITY_HIGH if rate > 0.1 else SEVERITY_MID
        out.append(Issue(
            kind='dup_rows', title='有 %d 行完全重复' % len(dups), severity=sev,
            count=len(dups), sample=dups[:max_sample],
            message='这些行与前面的行每个单元格都相同（占总行数 %.1f%%）。' % (rate * 100),
            suggestion='如果确实是重复记录就删除；'
                       '如果不同行只是恰好相同（比如不同时间的同一笔业务），保留并加业务主键区分。',
            fix_op='drop_duplicates', fix_params={'columns': None, 'keep': 'first'}))
    return out


def _diag_text(table, max_sample):
    out = []
    rows, header = table.rows, table.header

    ws_cols, ws_count, ws_sample = [], 0, []
    inv_cols, inv_count, inv_sample = [], 0, []
    fw_cols, fw_count, fw_sample = [], 0, []
    nl_cols, nl_count = [], 0

    for i, h in enumerate(header):
        name = _s(h) or ('第%d列' % (i + 1))
        c_ws = c_inv = c_fw = c_nl = 0
        for r in rows:
            v = _s(r[i] if i < len(r) else '')
            if not v:
                continue
            if v != v.strip():
                c_ws += 1
                if len(ws_sample) < max_sample:
                    ws_sample.append('%s: %r' % (name, v[:30]))
            if _has_invisible(v):
                c_inv += 1
                if len(inv_sample) < max_sample:
                    inv_sample.append('%s: %r' % (name, v[:30]))
            if any(0xFF01 <= ord(ch) <= 0xFF5E or ord(ch) == 0x3000 for ch in v):
                c_fw += 1
                if len(fw_sample) < max_sample:
                    fw_sample.append('%s: %r' % (name, v[:30]))
            if '\n' in v or '\r' in v:
                c_nl += 1
        if c_ws:
            ws_cols.append(name); ws_count += c_ws
        if c_inv:
            inv_cols.append(name); inv_count += c_inv
        if c_fw:
            fw_cols.append(name); fw_count += c_fw
        if c_nl:
            nl_cols.append(name); nl_count += c_nl

    if ws_count:
        out.append(Issue(
            kind='whitespace', title='有 %d 个单元格带首尾空格' % ws_count,
            severity=SEVERITY_MID, columns=ws_cols, count=ws_count, sample=ws_sample,
            message='首尾空格会让"北京"和"北京 "被当成两个不同的值，'
                    '导致分组统计和去重都出错。',
            suggestion='统一去除首尾空格。',
            fix_op='trim_whitespace', fix_params={'columns': ws_cols}))
    if inv_count:
        out.append(Issue(
            kind='invisible', title='有 %d 个单元格含不可见字符' % inv_count,
            severity=SEVERITY_HIGH, columns=inv_cols, count=inv_count, sample=inv_sample,
            message='包含零宽空格、不间断空格、全角空格等肉眼看不见的字符。'
                    '这是"看起来一样却匹配不上"的最常见原因。',
            suggestion='清除不可见字符。',
            fix_op='remove_invisible', fix_params={'columns': inv_cols}))
    if fw_count:
        out.append(Issue(
            kind='fullwidth', title='有 %d 个单元格含全角字符' % fw_count,
            severity=SEVERITY_MID, columns=fw_cols, count=fw_count, sample=fw_sample,
            message='全角数字/字母/空格（如"１２３"、"ＡＢＣ"）与半角不是同一个字符，'
                    '排序和匹配都会出问题。',
            suggestion='统一转成半角。',
            fix_op='fullwidth_to_halfwidth', fix_params={'columns': fw_cols}))
    if nl_count:
        out.append(Issue(
            kind='newline', title='有 %d 个单元格内含换行' % nl_count,
            severity=SEVERITY_LOW, columns=nl_cols, count=nl_count,
            message='单元格里有换行符（通常是 Excel 里按了 Alt+Enter）。',
            suggestion='把换行替换成空格或顿号，否则导出会错行。',
            fix_op='remove_newline', fix_params={'columns': nl_cols}))
    return out


def _diag_number(table, max_sample):
    out = []
    rows, header = table.rows, table.header

    noisy_cols, noisy_n, noisy_sample = [], 0, []
    mixed_cols, mixed_sample = [], []
    unit_cols, unit_n, unit_sample = [], 0, []

    for i, h in enumerate(header):
        name = _s(h) or ('第%d列' % (i + 1))
        n_num = n_txt = n_noise = n_unit = 0
        for r in rows:
            v = _s(r[i] if i < len(r) else '').strip()
            if not v:
                continue
            if re.match(r'^[-+]?\d+(\.\d+)?$', v):
                n_num += 1
                continue
            if _UNIT_RE.match(v):
                n_unit += 1
                if len(unit_sample) < max_sample:
                    unit_sample.append('%s: %r' % (name, v[:30]))
            if _looks_numeric(v):
                n_noise += 1
                if len(noisy_sample) < max_sample:
                    noisy_sample.append('%s: %r' % (name, v[:30]))
            else:
                n_txt += 1
        if n_noise:
            noisy_cols.append(name); noisy_n += n_noise
        if n_unit:
            unit_cols.append(name); unit_n += n_unit
        if n_num and n_txt and min(n_num, n_txt) / max(n_num, n_txt) > 0.02:
            mixed_cols.append(name)
            if len(mixed_sample) < max_sample:
                mixed_sample.append('%s：%d 个数字，%d 个文本' % (name, n_num, n_txt))

    if noisy_n:
        out.append(Issue(
            kind='num_noise', title='有 %d 个数字带千分位/货币符号/百分号' % noisy_n,
            severity=SEVERITY_MID, columns=noisy_cols, count=noisy_n, sample=noisy_sample,
            message='这些数字是文本形态（如"1,234.50"、"¥88"、"12.5%"），'
                    'Excel 里不能直接求和排序。',
            suggestion='转成纯数字。百分号会被换算成小数（12.5% → 0.125），'
                       '如果不需要换算请改用"仅去符号"。',
            fix_op='normalize_number', fix_params={'columns': noisy_cols}))
    if unit_n:
        out.append(Issue(
            kind='num_unit', title='有 %d 个数字带单位后缀' % unit_n,
            severity=SEVERITY_MID, columns=unit_cols, count=unit_n, sample=unit_sample,
            message='数字后面跟着单位（如"12.5万元"、"300人"），整列是文本。',
            suggestion='去掉单位转成数字。'
                       '注意："万元"会被换算成"元"（12.5万元 → 125000），'
                       '如果原表单位就是万元，请改用"仅去后缀"保持原数值。',
            fix_op='normalize_number', fix_params={'columns': unit_cols,
                                                    'unit_mode': 'keep'}))
    if mixed_cols:
        out.append(Issue(
            kind='mixed_type', title='有 %d 列数字与文本混在一起' % len(mixed_cols),
            severity=SEVERITY_HIGH, columns=mixed_cols, count=len(mixed_cols),
            sample=mixed_sample,
            message='同一列里既有数字又有文本，会导致该列整体被当成文本，'
                    '所有数值统计都失效。',
            suggestion='先看文本是"该填数字却填了说明文字"还是"本来就有备注"。'
                       '前者用"仅保留数字"处理，后者建议把该列拆成数值列+备注列。',
            fix_op='normalize_number', fix_params={'columns': mixed_cols,
                                                    'text_mode': 'to_blank'}))
    return out


def _diag_date(table, max_sample):
    out = []
    rows, header = table.rows, table.header
    for i, h in enumerate(header):
        name = _s(h) or ('第%d列' % (i + 1))
        fmts, n_date, n_other, sample = {}, 0, 0, []
        for r in rows:
            v = _s(r[i] if i < len(r) else '').strip()
            if not v:
                continue
            d = _detect_date_format(v)
            if d:
                n_date += 1
                fmts[d[1]] = fmts.get(d[1], 0) + 1
            else:
                n_other += 1
        if n_date < 3 or not fmts:
            continue
        if len(fmts) > 1:
            out.append(Issue(
                kind='date_mixed',
                title='列 %s 混用 %d 种日期格式' % (name, len(fmts)),
                severity=SEVERITY_HIGH, columns=[name], count=n_date,
                sample=['%s：%d 处' % (k, v) for k, v in
                        sorted(fmts.items(), key=lambda x: -x[1])[:max_sample]],
                message='同一列里出现多种日期写法，排序会乱、筛选会漏。',
                suggestion='统一成一种格式（推荐 YYYY-MM-DD）。',
                fix_op='normalize_date', fix_params={'columns': [name],
                                                     'out_format': '%Y-%m-%d'}))
        elif n_other and n_other / (n_date + n_other) > 0.02:
            out.append(Issue(
                kind='date_dirty', title='列 %s 有 %d 个值不是日期' % (name, n_other),
                severity=SEVERITY_MID, columns=[name], count=n_other,
                message='该列大部分是日期，但有 %d 个值不符合任何日期格式。' % n_other,
                suggestion='转日期时这些值会被置空，请在结果里检查。',
                fix_op='normalize_date', fix_params={'columns': [name],
                                                     'out_format': '%Y-%m-%d'}))
    return out


def _diag_outlier(table, max_sample):
    out = []
    rows, header = table.rows, table.header
    for i, h in enumerate(header):
        name = _s(h) or ('第%d列' % (i + 1))
        vals = []
        for r in rows:
            v = r[i] if i < len(r) else ''
            n = _parse_number(v)
            if n is not None:
                vals.append(n)
        if len(vals) < 10:
            continue
        vals.sort()
        q1 = vals[len(vals) // 4]
        q3 = vals[len(vals) * 3 // 4]
        iqr = q3 - q1
        if iqr <= 0:
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        outn = [v for v in vals if v < lo or v > hi]
        if outn and len(outn) / len(vals) > 0.005:
            out.append(Issue(
                kind='outlier', title='列 %s 有 %d 个疑似异常值' % (name, len(outn)),
                severity=SEVERITY_LOW, columns=[name], count=len(outn),
                sample=[round(v, 2) for v in sorted(outn)[:max_sample]],
                message='按四分位距法（Q1-1.5×IQR ~ Q3+1.5×IQR）判定，'
                        '合理区间是 %.2f ~ %.2f。' % (lo, hi),
                suggestion='异常值不一定是错的。先标记出来核对，'
                           '确认是录入错误再删除或替换。',
                fix_op='handle_outliers', fix_params={'columns': [name],
                                                      'method': 'iqr',
                                                      'action': 'flag'}))
    return out


# --------------------------------------------------------------------------
# 清洗会话
# --------------------------------------------------------------------------

class CleanSession:
    """清洗会话：在副本上逐条执行操作并记录全过程。

    用法：
        s = CleanSession(table)
        for issue in diagnose(table):
            if 用户确认:
                s.apply(issue.fix_op, **issue.fix_params)
        result = s.table
        s.log   # 处理记录，直接进报告
    """

    def __init__(self, table):
        if table is None:
            raise CleanError('没有可清洗的数据')
        self.original = table.copy()
        self.table = table.copy()
        self.log = []

    # ---- 快照与回滚 ----

    def snapshot(self):
        """存一个快照，返回快照号。"""
        self._snaps = getattr(self, '_snaps', {})
        idx = len(self._snaps) + 1
        self._snaps[idx] = self.table.copy()
        return idx

    def rollback(self, idx):
        snaps = getattr(self, '_snaps', {})
        if idx not in snaps:
            raise CleanError('没有编号为 %d 的快照' % idx)
        self.table = snaps[idx].copy()
        return self.table

    def reset(self):
        """回到最初状态，清空日志。"""
        self.table = self.original.copy()
        self.log = []
        self._snaps = {}
        return self.table

    # ---- 操作入口 ----

    def apply(self, op, **params):
        """执行一个清洗操作。未知操作会报 CleanError。"""
        fn = _OPS.get(op)
        if fn is None:
            raise CleanError('未知的清洗操作：%s。可用操作：%s'
                             % (op, '、'.join(sorted(_OPS))))
        before_r, before_c = self.table.n_rows, self.table.n_cols
        # 界面「手动清洗」统一把勾选的列以 columns= 传入，但部分操作只认
        # column=（单列）或根本不收列参数（如去空行/去空列/修复错行）。
        # 这里按被调函数的真实签名做一次适配：不接受的 columns 丢掉，
        # 只认 column 且恰好选了一列时转成 column=。
        params = dict(params)
        try:
            ps = inspect.signature(fn).parameters
            has_kw = any(p.kind == p.VAR_KEYWORD for p in ps.values())
            if not has_kw and 'columns' in params and 'columns' not in ps:
                cols = params.pop('columns')
                if ('column' in ps and 'column' not in params
                        and cols):
                    params['column'] = cols[0] if isinstance(cols, (list, tuple)) else cols
        except (TypeError, ValueError):
            pass
        stat = fn(self.table, **params) or {}
        self.table.invalidate()
        act = Action(
            op=op, title=_OP_TITLES.get(op, op), params=dict(params),
            affected_rows=stat.get('rows', 0), affected_cells=stat.get('cells', 0),
            rows_before=before_r, rows_after=self.table.n_rows,
            cols_before=before_c, cols_after=self.table.n_cols,
            detail=stat.get('detail', ''), note=stat.get('note', ''))
        self.log.append(act)
        return act

    def apply_all(self, plan):
        """批量执行 [(op, params), ...]，遇错即停并返回已完成部分。"""
        done = []
        for item in plan:
            # recommended_plan 返回的是 (op, params, 理由) 三元组，
            # 手工排的 plan 可能是 (op, params) 两元组，两种都要吃。
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                op, params = item[0], (item[1] or {})
            else:
                op, params = item, {}
            try:
                done.append(self.apply(op, **params))
            except CleanError as e:
                self.log.append(Action(op=op, title='（失败）' + _OP_TITLES.get(op, op),
                                       params=dict(params), note=str(e)))
                break
        return done

    def recommended_plan(self, issues=None, min_severity=SEVERITY_LOW):
        """根据体检结果生成推荐操作清单（不执行）。

        返回 [(op, params, 理由), ...]，按执行顺序排列。
        顺序原则：先结构、再重复、再格式、最后数值。
        """
        issues = issues if issues is not None else diagnose(self.original)
        rank = {SEVERITY_HIGH: 0, SEVERITY_MID: 1, SEVERITY_LOW: 2}
        if rank[min_severity] > 2:
            min_severity = SEVERITY_LOW
        keep = [i for i in issues if rank.get(i.severity, 9) <= rank[min_severity]]

        order = ['ragged_rows', 'empty_header', 'dup_header', 'tail_blank', 'mid_blank',
                 'blank_col', 'dup_rows', 'invisible', 'whitespace', 'fullwidth',
                 'newline', 'num_noise', 'num_unit', 'mixed_type', 'date_mixed',
                 'date_dirty', 'missing', 'outlier']
        plan = []
        for kind in order:
            for it in keep:
                if it.kind != kind:
                    continue
                if not it.fix_op:
                    continue
                plan.append((it.fix_op, dict(it.fix_params), it.title))

        # 合并同类操作：同一 op 且 columns 有重叠的合并成一条，避免重复执行
        merged = []
        for op, params, why in plan:
            hit = None
            for m in merged:
                if m[0] != op:
                    continue
                a = set(m[1].get('columns') or [])
                b = set(params.get('columns') or [])
                if not a or not b or a & b:
                    hit = m
                    break
            if hit is None:
                merged.append([op, dict(params), why])
                continue
            cols = list(dict.fromkeys((hit[1].get('columns') or [])
                                      + (params.get('columns') or [])))
            if cols:
                hit[1]['columns'] = cols
            # 细项参数冲突时不静默选边：一律退回默认行为，并在理由里点明
            conflict = None
            for k in ('unit_mode', 'text_mode', 'keep', 'method', 'action'):
                if hit[1].get(k) != params.get(k):
                    conflict = k
                    break
            if conflict:
                hit[1].pop(conflict, None)
                hit[2] = (hit[2] + '；' + why +
                          '（%s 存在冲突，已按默认方式处理，请确认）' % conflict)
            else:
                hit[2] = hit[2] + '；' + why
        return [(op, p, w) for op, p, w in merged]

    def summary(self):
        """清洗总览，用于界面和报告。"""
        return {
            '操作步数': len(self.log),
            '原始行数': self.original.n_rows, '当前行数': self.table.n_rows,
            '原始列数': self.original.n_cols, '当前列数': self.table.n_cols,
            '删除行数': self.original.n_rows - self.table.n_rows,
            '修改单元格数': sum(a.affected_cells for a in self.log),
            '涉及列': sorted(set(c for a in self.log
                                for c in (a.params.get('columns') or [])
                                if isinstance(c, str))),
        }


# --------------------------------------------------------------------------
# 具体操作
# --------------------------------------------------------------------------

def _resolve_cols(table, columns):
    """把列名列表解析成下标列表；None 表示全部列。"""
    if columns is None:
        return list(range(len(table.header)))
    idx = []
    for c in columns:
        i = table.col_index(c)
        if i < 0:
            raise CleanError('未找到列：%s' % c)
        idx.append(i)
    return idx


def _op_trim_whitespace(table, columns=None):
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r) and isinstance(r[i], str) and r[i] != r[i].strip():
                r[i] = r[i].strip()
                cells += 1
    return {'cells': cells, 'detail': '去除首尾空格 %d 个单元格' % cells}


def _op_remove_invisible(table, columns=None):
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r) and _has_invisible(_s(r[i])):
                r[i] = _strip_invisible(_s(r[i]))
                cells += 1
    return {'cells': cells, 'detail': '清除不可见字符 %d 个单元格' % cells}


def _op_fullwidth_to_halfwidth(table, columns=None):
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r):
                old = _s(r[i])
                new = _fullwidth_to_halfwidth(old)
                if new != old:
                    r[i] = new
                    cells += 1
    return {'cells': cells, 'detail': '全角转半角 %d 个单元格' % cells}


def _op_remove_newline(table, columns=None, replacement=' '):
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r):
                old = _s(r[i])
                new = old.replace('\r\n', replacement).replace('\n', replacement) \
                        .replace('\r', replacement)
                if new != old:
                    r[i] = new
                    cells += 1
    return {'cells': cells, 'detail': '替换换行符 %d 个单元格' % cells}


def _op_remove_empty_rows(table):
    before = len(table.rows)
    table.rows = [r for r in table.rows if not is_blank_row(r)]
    removed = before - len(table.rows)
    return {'rows': removed, 'detail': '删除全空行 %d 行' % removed}


def _op_remove_empty_cols(table):
    n = len(table.header)
    keep = [i for i in range(n) if not is_blank_col(table, i)]
    removed = n - len(keep)
    if removed:
        table.header = [table.header[i] for i in keep]
        table.rows = [[r[i] if i < len(r) else '' for i in keep] for r in table.rows]
    return {'detail': '删除全空列 %d 列' % removed}


def _op_fix_ragged(table):
    n = len(table.header)
    fixed = 0
    for r in table.rows:
        if len(r) < n:
            r.extend([''] * (n - len(r)))
            fixed += 1
        elif len(r) > n:
            del r[n:]
            fixed += 1
    return {'rows': fixed, 'detail': '补齐或截断 %d 行的列数到 %d 列' % (fixed, n)}


def _op_drop_duplicates(table, columns=None, keep='first'):
    if keep not in ('first', 'last'):
        raise CleanError('keep 只能是 first 或 last')
    idx = _resolve_cols(table, columns) if columns else list(range(len(table.header)))
    seen = set()
    out = []
    rows = table.rows if keep == 'first' else list(reversed(table.rows))
    for r in rows:
        key = tuple(_s(r[i] if i < len(r) else '').strip() for i in idx)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    if keep == 'last':
        out.reverse()
    removed = len(table.rows) - len(out)
    table.rows = out
    scope = '全部列' if not columns else '、'.join(map(str, columns))
    return {'rows': removed,
            'detail': '按%s去重，删除 %d 行，保留%s出现的一条'
                      % (scope, removed, '首次' if keep == 'first' else '末次')}


def _op_fill_missing(table, columns=None, method='constant', value=''):
    """method: constant / mean / median / mode / forward / drop"""
    idx = _resolve_cols(table, columns)
    if method not in ('constant', 'mean', 'median', 'mode', 'forward', 'drop'):
        raise CleanError('不支持的填充方式：%s' % method)

    if method == 'drop':
        before = len(table.rows)
        table.rows = [r for r in table.rows
                      if all(_s(r[i] if i < len(r) else '').strip() for i in idx)]
        removed = before - len(table.rows)
        return {'rows': removed, 'detail': '删除指定列有空值的 %d 行' % removed}

    cells, detail = 0, []
    for i in idx:
        name = table.header[i]
        vals = [_s(r[i] if i < len(r) else '').strip() for r in table.rows]
        fill = None
        if method == 'constant':
            fill = value
        elif method == 'forward':
            last = ''
            for k, r in enumerate(table.rows):
                if not vals[k]:
                    if last:
                        r[i] = last if i < len(r) else r[i]
                        cells += 1
                    continue
                last = vals[k]
            detail.append('%s 前向填充' % name)
            continue
        else:
            nums = [_parse_number(v) for v in vals]
            nums = [n for n in nums if n is not None]
            if method == 'mean' and nums:
                fill = sum(nums) / len(nums)
            elif method == 'median' and nums:
                s = sorted(nums)
                fill = s[len(s) // 2]
            elif method == 'mode':
                cnt = {}
                for v in vals:
                    if v:
                        cnt[v] = cnt.get(v, 0) + 1
                if cnt:
                    fill = max(cnt.items(), key=lambda x: x[1])[0]
            if fill is None:
                detail.append('%s 跳过（无有效数值）' % name)
                continue
        if isinstance(fill, float):
            fill = round(fill, 4)
        for k, r in enumerate(table.rows):
            if not vals[k]:
                if i < len(r):
                    r[i] = fill
                    cells += 1
        detail.append('%s → %s' % (name, fill if fill != '' else '（空串）'))
    return {'cells': cells, 'detail': '；'.join(detail) if detail else '无变化'}


def _op_normalize_number(table, columns=None, unit_mode='convert', text_mode='keep'):
    """把带噪声的数字文本转成真正的数字。

    unit_mode : convert  万元/亿元换算成元；keep 只去掉单位后缀保持原数值
    text_mode : keep     解析不了的保持原样
                to_blank 解析不了的置空
                to_zero   解析不了的置 0
    """
    idx = _resolve_cols(table, columns)
    cells, failed = 0, 0
    for r in table.rows:
        for i in idx:
            if i >= len(r):
                continue
            old = _s(r[i])
            if not old.strip():
                continue
            t = _strip_invisible(old).strip()
            if re.match(r'^[-+]?\d+(\.\d+)?$', t):
                if isinstance(r[i], str):
                    r[i] = float(t) if '.' in t else int(t)
                    cells += 1
                continue
            if unit_mode == 'keep':
                m = re.match(r'^([-+]?[\d,，.]+)\s*(万元|亿元|元|人|个|台|吨|件|次|%|％)\s*$', t)
                if m:
                    num = _NUM_NOISE_RE.sub('', m.group(1))
                    try:
                        r[i] = float(num) if '.' in num else int(num)
                        cells += 1
                        continue
                    except ValueError:
                        pass
            n = _parse_number(t)
            if n is None:
                failed += 1
                if text_mode == 'to_blank':
                    r[i] = ''
                elif text_mode == 'to_zero':
                    r[i] = 0
                continue
            r[i] = n
            cells += 1
    note = ''
    if failed:
        note = ('有 %d 个值无法解析成数字，按 text_mode=%s 处理。' % (failed, text_mode))
    return {'cells': cells, 'detail': '转换 %d 个单元格为数字' % cells, 'note': note}


def _op_normalize_date(table, columns=None, out_format='%Y-%m-%d'):
    from datetime import datetime
    idx = _resolve_cols(table, columns)
    cells, failed = 0, 0
    for r in table.rows:
        for i in idx:
            if i >= len(r):
                continue
            v = _s(r[i]).strip()
            if not v:
                continue
            d = _detect_date_format(v)
            if not d:
                # Excel 日期序列号
                if re.match(r'^\d{5}$', v):
                    try:
                        n = int(v)
                        if 20000 < n < 60000:
                            base = datetime(1899, 12, 30)
                            from datetime import timedelta
                            r[i] = (base + timedelta(days=n)).strftime(out_format)
                            cells += 1
                            continue
                    except Exception:
                        pass
                failed += 1
                continue
            try:
                r[i] = datetime.strptime(v, d[0]).strftime(out_format)
                cells += 1
            except ValueError:
                failed += 1
    note = ''
    if failed:
        note = '有 %d 个值不符合任何日期格式，已保持原样，请检查。' % failed
    return {'cells': cells, 'detail': '统一日期格式 %d 个单元格' % cells, 'note': note}


def _op_unify_case(table, columns=None, mode='upper'):
    if mode not in ('upper', 'lower', 'title'):
        raise CleanError('mode 只能是 upper / lower / title')
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r):
                old = _s(r[i])
                new = (old.upper() if mode == 'upper' else
                       old.lower() if mode == 'lower' else old.title())
                if new != old:
                    r[i] = new
                    cells += 1
    return {'cells': cells, 'detail': '统一大小写（%s）%d 个单元格' % (mode, cells)}


def _op_handle_outliers(table, columns=None, method='iqr', action='flag',
                        fill_value=None):
    """method: iqr / zscore   action: flag / drop / clip / blank"""
    idx = _resolve_cols(table, columns)
    if method not in ('iqr', 'zscore'):
        raise CleanError('method 只能是 iqr 或 zscore')
    if action not in ('flag', 'drop', 'clip', 'blank'):
        raise CleanError('action 只能是 flag / drop / clip / blank')

    bounds = {}
    for i in idx:
        vals = []
        for r in table.rows:
            n = _parse_number(r[i] if i < len(r) else '')
            if n is not None:
                vals.append(n)
        if len(vals) < 10:
            continue
        if method == 'iqr':
            s = sorted(vals)
            q1, q3 = s[len(s) // 4], s[len(s) * 3 // 4]
            iqr = q3 - q1
            if iqr <= 0:
                continue
            bounds[i] = (q1 - 1.5 * iqr, q3 + 1.5 * iqr)
        else:
            mu = sum(vals) / len(vals)
            sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
            if sd <= 0:
                continue
            bounds[i] = (mu - 3 * sd, mu + 3 * sd)

    if not bounds:
        return {'detail': '没有可用于判断异常值的列（每列至少需要 10 个数值）'}

    # 标记模式：同一行的多个异常值合并写进同一列，保证列数一致
    flag_col = None
    if action == 'flag':
        if '异常标记' in [_s(h) for h in table.header]:
            flag_col = table.col_index('异常标记')
        else:
            table.header.append('异常标记')
            flag_col = len(table.header) - 1
            for r in table.rows:
                r.append('')

    n_flag = 0
    drop_rows = set()
    for ri, r in enumerate(table.rows):
        marks = []
        for i, (lo, hi) in bounds.items():
            if i >= len(r):
                continue
            n = _parse_number(r[i])
            if n is None or lo <= n <= hi:
                continue
            n_flag += 1
            if action == 'drop':
                drop_rows.add(ri)
            elif action == 'clip':
                r[i] = round(lo if n < lo else hi, 4)
            elif action == 'blank':
                r[i] = ''
            elif action == 'flag':
                marks.append(_s(table.header[i]))
        if action == 'flag' and marks and flag_col is not None:
            r[flag_col] = '异常:' + '、'.join(marks)

    if drop_rows:
        table.rows = [r for ri, r in enumerate(table.rows) if ri not in drop_rows]

    label = {'flag': '标记', 'drop': '删除所在行', 'clip': '替换为边界值',
             'blank': '置空'}[action]
    detail = '按 %s 法发现 %d 个异常值，处理方式：%s' % (method, n_flag, label)
    if action == 'drop':
        detail += '（实际删除 %d 行）' % len(drop_rows)
    return {'cells': n_flag, 'rows': len(drop_rows), 'detail': detail}


def _op_split_column(table, column, sep=',', new_names=None, drop_original=True):
    i = table.col_index(column)
    if i < 0:
        raise CleanError('未找到列：%s' % column)
    if not sep:
        raise CleanError('分隔符不能为空')
    maxn = 0
    parts_all = []
    for r in table.rows:
        v = _s(r[i] if i < len(r) else '')
        parts = v.split(sep)
        parts_all.append(parts)
        maxn = max(maxn, len(parts))
    if maxn < 2:
        raise CleanError('列 %s 里没有任何值包含分隔符 %r' % (column, sep))
    if new_names and len(new_names) != maxn:
        raise CleanError('new_names 给了 %d 个名字，但实际拆出 %d 列'
                         % (len(new_names), maxn))
    names = new_names or ['%s_拆分%d' % (column, k + 1) for k in range(maxn)]

    table.header[i:i + 1] = ([] if drop_original else [table.header[i]]) + names
    for r, parts in zip(table.rows, parts_all):
        padded = parts + [''] * (maxn - len(parts))
        r[i:i + 1] = ([] if drop_original else [r[i]]) + padded
    return {'cells': len(table.rows) * maxn,
            'detail': '按 %r 拆分列 %s 为 %d 列：%s'
                      % (sep, column, maxn, '、'.join(names))}


def _op_merge_columns(table, columns, sep='', new_name=None, drop_original=True):
    idx = _resolve_cols(table, columns)
    if len(idx) < 2:
        raise CleanError('至少需要 2 列才能合并')
    name = new_name or '+'.join(map(str, columns))
    pos = min(idx)
    table.header.insert(pos, name)
    for r in table.rows:
        merged = sep.join(_s(r[i] if i < len(r) else '') for i in idx)
        r.insert(pos, merged)
    if drop_original:
        for i in sorted(idx, reverse=True):
            del table.header[i + 1]
            for r in table.rows:
                del r[i + 1]
    return {'cells': len(table.rows),
            'detail': '合并 %s 为 %s' % ('、'.join(map(str, columns)), name)}


def _op_rename_column(table, old_name=None, new_name=None, mapping=None):
    if mapping:
        for k, v in mapping.items():
            i = table.col_index(k)
            if i < 0:
                raise CleanError('未找到列：%s' % k)
            table.header[i] = v
        return {'detail': '重命名 %d 列' % len(mapping)}
    if not old_name or not new_name:
        raise CleanError('需要提供 old_name 和 new_name，或 mapping')
    i = table.col_index(old_name)
    if i < 0:
        raise CleanError('未找到列：%s' % old_name)
    table.header[i] = new_name
    return {'detail': '列 %s 改名为 %s' % (old_name, new_name)}


def _op_drop_column(table, columns=None):
    idx = _resolve_cols(table, columns)
    if not idx:
        raise CleanError('没有指定要删除的列')
    names = [table.header[i] for i in idx]
    keep = [i for i in range(len(table.header)) if i not in idx]
    table.header = [table.header[i] for i in keep]
    table.rows = [[r[i] if i < len(r) else '' for i in keep] for r in table.rows]
    return {'detail': '删除列 %s' % '、'.join(map(str, names))}


def _op_replace_values(table, column, mapping=None, regex=False):
    i = table.col_index(column)
    if i < 0:
        raise CleanError('未找到列：%s' % column)
    if not mapping:
        raise CleanError('需要提供 mapping')
    cells = 0
    for r in table.rows:
        if i >= len(r):
            continue
        v = _s(r[i])
        new = v
        if regex:
            for k, rep in mapping.items():
                new = re.sub(k, rep, new)
        else:
            for k, rep in mapping.items():
                if new == k:
                    new = rep
        if new != v:
            r[i] = new
            cells += 1
    return {'cells': cells, 'detail': '替换 %d 个单元格' % cells}


def _op_sort_rows(table, column, ascending=True):
    i = table.col_index(column)
    if i < 0:
        raise CleanError('未找到列：%s' % column)

    def key(r):
        v = _s(r[i] if i < len(r) else '').strip()
        n = _parse_number(v)
        return (0, n, '') if n is not None else (1, 0, v)

    table.rows.sort(key=key, reverse=not ascending)
    return {'detail': '按 %s %s排序' % (column, '升序' if ascending else '降序')}


def _op_standardize_spaces(table, columns=None):
    """把单元格内连续多个空格压成一个。"""
    idx = _resolve_cols(table, columns)
    cells = 0
    for r in table.rows:
        for i in idx:
            if i < len(r):
                old = _s(r[i])
                new = re.sub(r' {2,}', ' ', old)
                if new != old:
                    r[i] = new
                    cells += 1
    return {'cells': cells, 'detail': '压缩多余空格 %d 个单元格' % cells}


_OPS = {
    'trim_whitespace': _op_trim_whitespace,
    'remove_invisible': _op_remove_invisible,
    'fullwidth_to_halfwidth': _op_fullwidth_to_halfwidth,
    'remove_newline': _op_remove_newline,
    'remove_empty_rows': _op_remove_empty_rows,
    'remove_empty_cols': _op_remove_empty_cols,
    'fix_ragged': _op_fix_ragged,
    'drop_duplicates': _op_drop_duplicates,
    'fill_missing': _op_fill_missing,
    'normalize_number': _op_normalize_number,
    'normalize_date': _op_normalize_date,
    'unify_case': _op_unify_case,
    'handle_outliers': _op_handle_outliers,
    'split_column': _op_split_column,
    'merge_columns': _op_merge_columns,
    'rename_column': _op_rename_column,
    'drop_column': _op_drop_column,
    'replace_values': _op_replace_values,
    'sort_rows': _op_sort_rows,
    'standardize_spaces': _op_standardize_spaces,
}

_OP_TITLES = {
    'trim_whitespace': '去除首尾空格',
    'remove_invisible': '清除不可见字符',
    'fullwidth_to_halfwidth': '全角转半角',
    'remove_newline': '替换换行符',
    'remove_empty_rows': '删除空行',
    'remove_empty_cols': '删除空列',
    'fix_ragged': '统一行的列数',
    'drop_duplicates': '删除重复行',
    'fill_missing': '处理缺失值',
    'normalize_number': '数字规范化',
    'normalize_date': '日期规范化',
    'unify_case': '统一大小写',
    'handle_outliers': '处理异常值',
    'split_column': '拆分列',
    'merge_columns': '合并列',
    'rename_column': '重命名列',
    'drop_column': '删除列',
    'replace_values': '批量替换值',
    'sort_rows': '排序',
    'standardize_spaces': '压缩多余空格',
}


def op_catalog():
    """给界面用的操作清单。"""
    return [{'op': k, 'title': _OP_TITLES.get(k, k)} for k in sorted(_OPS)]


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    # 构造一张"什么毛病都有"的表
    header = ['编号', '名称', '类别', '金额', '日期', '数量']
    rows = [
        ['1', '甲公司', '制造业 ', '1,234.50', '2024-01-05', '12'],
        ['2', '乙公司', '制造业', '¥88.00', '2024/01/06', '15'],
        ['3', ' 丙公司', '服务业　', '12.5万元', '2024.01.07', '8'],
        ['4', '丁公司', '制造业', '2,000', '2024年1月8日', '20'],
        ['1', '甲公司', '制造业 ', '1,234.50', '2024-01-05', '12'],      # 完全重复
        ['5', '戊公司', '服务业', '', '2024-01-09', '9'],
        ['6', '己公司', '服务业', '3,500.00', '2024-01-10', '99999'],   # 异常值
        ['', '', '', '', '', ''],                                       # 中间空行
        ['7', '庚公司', '制造业', '900', '2024-01-11', '11'],
        ['8', '辛公司', '服务业', '1,100', '2024-01-12', '13'],
        ['9', '壬公司', '制造业', '1,800', '2024-01-13', '17'],
        ['10', '癸公司', '服务业', '2,600', '2024-01-14', '19'],
        ['11', '甲公司', '制造业', '1,500', '2024-01-15', '14'],
        ['12', '乙公司', '服务业', '1,700', '2024-01-16', '16'],
        ['13', '丙公司', '制造业', '1,900', '2024-01-17', '18'],
        ['14', '丁公司', '服务业', '2,200', '2024-01-18', '21'],
        ['15', '戊公司', '制造业', '2,400', '2024-01-19', '22'],
        ['16', '己公司', '服务业', '2,800', '2024-01-20', '23'],
    ]
    t = Table('脏数据测试', header, [list(r) for r in rows])
    # 加一个不可见字符和全角数字
    t.rows[2][1] = '丙公司'
    t.rows[3][5] = '２０'

    print('原始表: %d 行 × %d 列' % (t.n_rows, t.n_cols))
    issues = diagnose(t)
    print('体检发现 %d 个问题：' % len(issues))
    for i in issues:
        print('  [%s] %-34s 影响 %d %s'
              % (i.severity, i.title, i.count,
                 ('→ ' + i.fix_op) if i.fix_op else ''))

    print('\n推荐处理方案（按执行顺序）：')
    plan = CleanSession(t).recommended_plan(issues)
    for op, params, why in plan:
        print('  %-26s %s' % (op, why))

    s = CleanSession(t)
    done = s.apply_all([(op, p) for op, p, _ in plan])
    print('\n执行 %d 步：' % len(done))
    for a in s.log:
        print('  %-16s %s' % (a.title, a.detail or a.note))
    print('结果: %d 行 × %d 列  (原 %d × %d)'
          % (s.table.n_rows, s.table.n_cols, s.original.n_rows, s.original.n_cols))
    print('总览: %s' % s.summary())

    print('\n清洗后前 6 行：')
    for r in s.table.rows[:6]:
        print('  %s' % r)

    # 数字列应全部可解析
    ci = s.table.col_index('金额')
    bad = [r[ci] for r in s.table.rows if _parse_number(r[ci]) is None]
    print('\n金额列无法解析的剩余值: %d 个 %s' % (len(bad), bad[:3]))

    # 回滚验证
    s2 = CleanSession(t)
    snap = s2.snapshot()
    s2.apply('remove_empty_rows')
    n1 = s2.table.n_rows
    s2.rollback(snap)
    print('回滚验证: 删空行后 %d 行，回滚后 %d 行（原 %d 行）'
          % (n1, s2.table.n_rows, t.n_rows))
    s2.reset()
    print('reset 后 %d 行，日志 %d 条' % (s2.table.n_rows, len(s2.log)))

    # 操作目录
    print('\n可用操作 %d 个' % len(op_catalog()))
    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
