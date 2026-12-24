# -*- coding: utf-8 -*-
"""
report_docx.py —— Word 报告生成

八段式结构（顺序固定，每段都可为空但不能跳过标题，否则报告读起来会断层）：

  1. 封面        —— 标题、副标题、生成时间、数据来源
  2. 摘要        —— 自动从各章节提炼关键结论
  3. 数据概况    —— 行列数、字段清单、字段角色
  4. 数据质量    —— 体检发现的问题
  5. 处理记录    —— 清洗会话的每一步
  6. 统计分析    —— 分析结果表
  7. 图表        —— 图片
  8. 附录        —— 方法说明、数据来源、参数清单

三条硬规矩：
  · 每个数字都必须带出处（哪个表、哪一列、怎么算的），不写没有来源的结论。
  · 空间/产业分析的参数（权重矩阵、参照区域、eps）必须写进报告，否则结论不可复现。
  · 行政区划数据源要标注来源。
"""

from __future__ import annotations

import os
from datetime import datetime

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

# --------------------------------------------------------------------------
# 样式常量
# --------------------------------------------------------------------------

FONT_CN = '微软雅黑'
FONT_EN = 'Segoe UI'
COLOR_TITLE = RGBColor(0x1F, 0x38, 0x64)     # 深蓝
COLOR_HEAD = RGBColor(0x2E, 0x5C, 0x8A)
COLOR_MUTED = RGBColor(0x66, 0x66, 0x66)
COLOR_WARN = RGBColor(0xC0, 0x39, 0x2B)
COLOR_OK = RGBColor(0x1E, 0x7A, 0x45)

SEVERITY_COLOR = {'高': COLOR_WARN, '中': RGBColor(0xC7, 0x7A, 0x0B), '低': COLOR_MUTED}

GEO_SOURCE_NOTE = ('行政区划数据来源：阿里云 DataV.GeoAtlas（高德开放平台行政区划边界数据），'
                   '坐标系 GCJ-02，软件内已转换为 WGS84。')


class ReportError(Exception):
    """报告生成错误。"""


# --------------------------------------------------------------------------
# 底层排版工具
# --------------------------------------------------------------------------

def _set_font(run, size=10.5, bold=False, color=None, cn=FONT_CN, en=FONT_EN):
    run.font.name = en
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = rpr.makeelement(qn('w:rFonts'), {})
        rpr.append(rf)
    rf.set(qn('w:ascii'), en)
    rf.set(qn('w:hAnsi'), en)
    rf.set(qn('w:eastAsia'), cn)


def _para(doc, text='', size=10.5, bold=False, color=None, align=None,
          space_before=0, space_after=4, indent=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.35
    if indent is not None:
        pf.left_indent = Cm(indent)
    if text:
        _set_font(p.add_run(text), size, bold, color)
    return p


def _rich(doc, parts, size=10.5, align=None, space_after=4, indent=None):
    """parts: [(文本, 是否加粗, 颜色), ...]"""
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.35
    if indent is not None:
        p.paragraph_format.left_indent = Cm(indent)
    for item in parts:
        txt = item[0]
        bold = item[1] if len(item) > 1 else False
        color = item[2] if len(item) > 2 else None
        _set_font(p.add_run(txt), size, bold, color)
    return p


def _h1(doc, text):
    _para(doc, text, size=16, bold=True, color=COLOR_TITLE,
          space_before=14, space_after=8)
    return doc.paragraphs[-1]


def _h2(doc, text):
    _para(doc, text, size=13, bold=True, color=COLOR_HEAD,
          space_before=10, space_after=6)
    return doc.paragraphs[-1]


def _h3(doc, text):
    _para(doc, text, size=11.5, bold=True, color=COLOR_HEAD,
          space_before=8, space_after=4)
    return doc.paragraphs[-1]


def _bullet(doc, text, level=0, color=None):
    p = doc.add_paragraph(style='List Bullet' if level == 0 else 'List Bullet 2')
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.3
    _set_font(p.add_run(text), 10.5, False, color)
    return p


def _kv(doc, pairs, indent=0.5):
    """键值对列表，两列对齐感（用制表符近似）。"""
    for k, v in pairs:
        _rich(doc, [('%s：' % k, True), (str(v), False)],
              size=10.5, indent=indent, space_after=2)


def _table(doc, header, rows, max_rows=60, max_cols=14, caption=None,
           note=None, font_size=9):
    """插入表格。行数超限会截断并在下方注明。"""
    if caption:
        _para(doc, caption, size=10, bold=True, color=COLOR_HEAD,
              space_before=6, space_after=3)

    header = [str(h) for h in header][:max_cols]
    rows = rows[:max_rows]
    t = doc.add_table(rows=1, cols=len(header))
    t.style = 'Light Grid Accent 1'
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = True

    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ''
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(1)
        _set_font(p.add_run(h), font_size, True)

    for r in rows:
        cells = t.add_row().cells
        for i in range(len(header)):
            v = r[i] if i < len(r) else ''
            cells[i].text = ''
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(1)
            _set_font(p.add_run(_fmt(v)), font_size)

    if len(rows) == max_rows:
        _para(doc, '（表格仅展示前 %d 行，完整结果见导出文件）' % max_rows,
              size=8.5, color=COLOR_MUTED, space_after=2)
    if note:
        _para(doc, note, size=8.5, color=COLOR_MUTED, space_after=6)
    return t


def _col_values(table, idx):
    """取一列的非空文本值。"""
    out = []
    for r in table.rows:
        if idx >= len(r):
            continue
        v = r[idx]
        if v is None:
            continue
        s = str(v).strip()
        if s:
            out.append(s)
    # 6) 高基数列的 Top 排名（比如地区、单位、项目名）
    if not dims and not nums:
        pass
    highs = [c for c in cols
             if c.role in ('dim', 'text') and 20 < (c.uniques or 0) <= 3000
             and c.nulls < max(c.total, 1)]
    if highs:
        c = highs[0]
        vc = _value_counts(table, c.index, top=12)
        if len(vc) >= 2:
            _emit('barh', {'labels': [k for k, _ in vc],
                           'values': [v for _, v in vc]},
                  '%s 出现次数 Top%d' % (c.name, len(vc)),
                  '按「%s」计数排前 %d 位，用来找集中度最高的对象。'
                  % (c.name, len(vc)))

    return out


def _value_counts(table, idx, top=10):
    """按值计数，返回 [(值, 次数)]，降序。"""
    from collections import Counter
    c = Counter(_col_values(table, idx))
    return c.most_common(top)


def _numbers(table, idx):
    """尽量把一列读成数字。"""
    out = []
    for v in _col_values(table, idx):
        s = v.replace(',', '').replace('，', '').replace(' ', '')
        s = s.rstrip('%')
        try:
            out.append(float(s))
        except Exception:
            continue
    return out


def _auto_charts(table, out_dir):
    """按字段角色自动配图，返回 [(标题, 路径, 说明)]。"""
    from . import charts as C

    out = []
    if table is None or not table.rows:
        return out
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        return out

    try:
        cols = table.columns()
    except Exception:
        return out

    dims = [c for c in cols
            if c.role in ('dim', 'text') and 2 <= (c.uniques or 0) <= 20
            and c.nulls < max(c.total, 1)]
    times = [c for c in cols if c.role == 'time']
    nums = [c for c in cols if c.role == 'metric']
    seq = [0]

    def _emit(kind, payload, title, note):
        seq[0] += 1
        p = os.path.join(out_dir, 'auto_%02d.png' % seq[0])
        try:
            C.chart_png(kind, payload, p, title=title)
        except Exception:
            return
        if os.path.exists(p):
            out.append((title, p, note))

    # 1) 分类构成（条形）
    if dims:
        c = dims[0]
        vc = _value_counts(table, c.index, top=12)
        if len(vc) >= 2:
            _emit('bar', {'labels': [k for k, _ in vc],
                          'values': [v for _, v in vc]},
                  '%s 构成' % c.name,
                  '按「%s」统计的记录条数，前 %d 类。' % (c.name, len(vc)))

    # 2) 占比（饼图，类别不超过 10 个才画）
    if dims:
        c = dims[0]
        vc = _value_counts(table, c.index, top=10)
        if 2 <= len(vc) <= 10:
            _emit('pie', {'labels': [k for k, _ in vc],
                          'values': [v for _, v in vc]},
                  '%s 占比' % c.name,
                  '同一维度的比例视图，看结构是否集中。')

    # 3) 时间趋势
    if times:
        c = times[0]
        vc = sorted(_value_counts(table, c.index, top=50),
                    key=lambda kv: kv[0])
        if len(vc) >= 2:
            _emit('line', {'labels': [k for k, _ in vc],
                           'series': [{'name': '记录数',
                                       'values': [v for _, v in vc]}]},
                  '%s 的变化' % c.name,
                  '按「%s」分组的记录数随时间变化。' % c.name)

    # 4) 数值分布
    if nums:
        c = nums[0]
        vals = _numbers(table, c.index)
        if len(vals) >= 5:
            lo, hi = min(vals), max(vals)
            if hi > lo:
                bins = 10
                width = (hi - lo) / bins
                counts = [0] * bins
                for v in vals:
                    k = int((v - lo) / width) if width else 0
                    counts[min(max(k, 0), bins - 1)] += 1
                los = [lo + i * width for i in range(bins)]
                his = [lo + (i + 1) * width for i in range(bins)]
                _emit('hist', {'lo': los, 'hi': his, 'counts': counts},
                      '%s 分布' % c.name,
                      '数值落在各区间的条数，判断是否偏态、有无极端值。')

    # 5) 维度 × 数值 的均值对比
    if dims and nums:
        dc, nc = dims[0], nums[0]
        acc = {}
        for r in table.rows:
            if dc.index >= len(r) or nc.index >= len(r):
                continue
            k = str(r[dc.index]).strip()
            s = str(r[nc.index]).replace(',', '').strip()
            try:
                v = float(s)
            except Exception:
                continue
            a = acc.setdefault(k, [0.0, 0])
            a[0] += v
            a[1] += 1
        if len(acc) >= 2:
            items = sorted(((k, a[0] / a[1]) for k, a in acc.items()
                            if a[1] > 0), key=lambda kv: -kv[1])[:12]
            _emit('barh', {'labels': [k for k, _ in items],
                           'values': [round(v, 2) for _, v in items]},
                  '%s 的平均 %s' % (dc.name, nc.name),
                  '每个类别下「%s」的平均值，用于横向比较高低。' % nc.name)

    # 6) 高基数列的 Top 排名（比如地区、单位、项目名）
    highs = [c for c in cols
             if c.role in ('dim', 'text') and 20 < (c.uniques or 0) <= 3000
             and c.nulls < max(c.total, 1)]
    if highs:
        c = highs[0]
        vc = _value_counts(table, c.index, top=12)
        if len(vc) >= 2:
            _emit('barh', {'labels': [k for k, _ in vc],
                           'values': [v for _, v in vc]},
                  '%s 出现次数 Top%d' % (c.name, len(vc)),
                  '按「%s」计数排前 %d 位，用来找集中度最高的对象。'
                  % (c.name, len(vc)))

    return out


def _fmt(v):
    if v is None:
        return ''
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return ('%.4f' % v).rstrip('0').rstrip('.')
    return str(v)


def _table_from(doc, table, caption=None, note=None, **kw):
    """从 core.table.Table 插入。"""
    if table is None:
        return None
    return _table(doc, list(table.header), table.rows, caption=caption, note=note, **kw)


def _image(doc, path, width_cm=15.0, caption=None):
    if not path or not os.path.exists(path):
        return False
    try:
        doc.add_picture(path, width=Cm(width_cm))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    except Exception as e:
        _para(doc, '（图片插入失败：%s）' % e, size=9, color=COLOR_WARN)
        return False
    if caption:
        _para(doc, caption, size=9, color=COLOR_MUTED,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    return True


def _page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# --------------------------------------------------------------------------
# 报告主体
# --------------------------------------------------------------------------

class _RawTable:
    """最小的表结构，供 _table_from 读取 header/rows。"""

    def __init__(self, header, rows, name=''):
        self.header = list(header or [])
        self.rows = [list(r) for r in (rows or [])]
        self.name = name


class _DictResult:
    """把 analyze 模块返回的 result dict 包成对象，供报告模板统一读取。"""

    def __init__(self, d):
        d = d or {}
        self._d = d
        self.kind = d.get('title') or d.get('key') or '分析结果'
        self.findings = d.get('findings') or []
        self.note = d.get('note') or ''
        self.params = d.get('params') or {}
        self.warnings = d.get('warnings') or []
        self.summary = d.get('summary') or {}
        h = d.get('header') or []
        r = d.get('rows') or []
        self.table = _RawTable(h, r, d.get('title') or '') if h else None

    def get(self, k, default=None):
        return self._d.get(k, default)


class ReportBuilder:
    """报告构造器。

    用法：
        rb = ReportBuilder('数据分析报告', subtitle='某某项目')
        rb.set_source('xxx.xlsx')
        rb.add_overview(table)
        rb.add_quality(issues)
        rb.add_clean_log(session)
        rb.add_analysis(result)        # 可多次
        rb.add_chart('图1', 'charts/01.png')
        rb.save('out.docx')
    """

    def __init__(self, title='数据分析报告', subtitle='', author='数据工坊'):
        self.title = title
        self.subtitle = subtitle
        self.author = author
        self.source = ''
        self.created = datetime.now()

        self._overview = None
        self._quality = []
        self._clean = None
        self._analyses = []       # [(标题, 结果对象)]
        self._charts = []         # [(标题, 路径, 说明)]
        self._tables = []         # [(标题, Table, 说明)]
        self._appendix = []       # [(标题, 文本)]

        self.doc = Document()
        self._setup()

    def _setup(self):
        st = self.doc.styles['Normal']
        st.font.name = FONT_EN
        st.font.size = Pt(10.5)
        st.element.rPr.rFonts.set(qn('w:eastAsia'), FONT_CN)
        sec = self.doc.sections[0]
        sec.top_margin = Cm(2.4)
        sec.bottom_margin = Cm(2.2)
        sec.left_margin = Cm(2.6)
        sec.right_margin = Cm(2.6)

    # ---- 内容收集 ----

    def set_source(self, path):
        self.source = path
        return self

    def add_overview(self, table):
        self._overview = table
        return self

    def add_quality(self, issues):
        self._quality = list(issues or [])
        return self

    def add_clean_log(self, session):
        self._clean = session
        return self

    def add_analysis(self, result, title=None):
        """result: SpatialResult / IndustryResult / analyze 的 dict / 任何带 summary+note 的对象。"""
        if result is None:
            return self
        if isinstance(result, dict):
            result = _DictResult(result)
        self._analyses.append((title or getattr(result, 'kind', '分析结果'), result))
        return self

    def add_chart(self, title, path, note=''):
        self._charts.append((title, path, note))
        return self

    def add_table(self, title, table, note=''):
        self._tables.append((title, table, note))
        return self

    def add_appendix(self, title, text):
        self._appendix.append((title, text))
        return self

    # ---- 生成 ----

    def build(self):
        doc = self.doc
        self._cover()
        _page_break(doc)
        self._summary()
        _page_break(doc)
        self._sec_overview()
        self._sec_quality()
        self._sec_clean()
        _page_break(doc)
        self._sec_analysis()
        self._sec_findings()
        self._sec_tables()
        self._sec_charts()
        _page_break(doc)
        self._sec_appendix()
        return doc

    def save(self, path):
        self.build()
        folder = os.path.dirname(os.path.abspath(path))
        try:
            os.makedirs(folder, exist_ok=True)
            self.doc.save(path)
        except PermissionError:
            raise ReportError(
                '保存失败：文件正被其他程序占用。如果这份报告已经在 '
                'WPS / Word 里打开，请先关掉它，或者换个文件名再存一次。\n'
                '目标文件：%s' % path)
        except Exception as e:
            raise ReportError('保存报告失败：%s' % e)
        return path

    # ---- 各章节 ----

    def _cover(self):
        doc = self.doc
        for _ in range(4):
            _para(doc, '')
        _para(doc, self.title, size=26, bold=True, color=COLOR_TITLE,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)
        if self.subtitle:
            _para(doc, self.subtitle, size=14, color=COLOR_HEAD,
                  align=WD_ALIGN_PARAGRAPH.CENTER, space_after=24)
        _para(doc, '', space_after=40)
        _para(doc, '生成时间：%s' % self.created.strftime('%Y年%m月%d日 %H:%M'),
              size=11, color=COLOR_MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
        _para(doc, '生成工具：%s' % self.author,
              size=11, color=COLOR_MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
        if self.source:
            _para(doc, '数据来源：%s' % os.path.basename(self.source),
                  size=11, color=COLOR_MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)

    def _summary(self):
        """摘要：只写能直接从前面章节算出来的事实，不做推断。"""
        doc = self.doc
        _h1(doc, '一、摘要')
        points = []

        if self._overview is not None:
            t = self._overview
            points.append('本次分析的数据共 %d 行、%d 列。' % (t.n_rows, t.n_cols))

        if self._quality:
            hi = [i for i in self._quality if i.severity == '高']
            mid = [i for i in self._quality if i.severity == '中']
            lo = [i for i in self._quality if i.severity == '低']
            points.append('数据体检发现 %d 个问题：严重 %d 个、中等 %d 个、轻微 %d 个。'
                          % (len(self._quality), len(hi), len(mid), len(lo)))
            if hi:
                points.append('需要优先处理的是：%s。'
                              % '；'.join(i.title for i in hi[:3]))

        if self._clean is not None and self._clean.log:
            s = self._clean.summary()
            points.append('共执行 %d 步清洗操作，删除 %d 行，修改 %d 个单元格；'
                          '数据从 %d 行变为 %d 行。'
                          % (s['操作步数'], s['删除行数'], s['修改单元格数'],
                             s['原始行数'], s['当前行数']))

        for title, res in self._analyses:
            key = self._headline(res)
            if key:
                points.append('%s：%s' % (title, key))

        if self._charts:
            points.append('报告包含 %d 张图表。' % len(self._charts))

        if not points:
            points.append('本报告未包含分析内容。')

        for p in points:
            _bullet(doc, p)

        _para(doc, '', space_after=6)
        _para(doc, '说明：本报告所有数字均由软件自动计算生成，参数与数据来源见附录。',
              size=9, color=COLOR_MUTED)

    @staticmethod
    def _headline(res):
        """从结果对象的 summary / findings 里提取一句结论。"""
        fs = getattr(res, 'findings', None) or []
        sm = getattr(res, 'summary', None)
        if not sm:
            return str(fs[0]) if fs else ''
        for k in ('空间分布判断', '市场结构判断', '下一步建议', '专业化单元数(LQ≥1.25)',
                  '显著单元数', '热点数', '簇数', '集聚判断'):
            if k in sm and sm[k] not in (None, ''):
                v = sm[k]
                if isinstance(v, dict):
                    v = '、'.join('%s=%s' % (a, b) for a, b in list(v.items())[:4])
                return '%s：%s' % (k, v)
        if fs:
            return str(fs[0])
        return ''

    def _sec_overview(self):
        if self._overview is None:
            return
        doc = self.doc
        t = self._overview
        _h1(doc, '二、数据概况')
        _kv(doc, [
            ('数据名称', t.name),
            ('行数', '%d' % t.n_rows),
            ('列数', '%d' % t.n_cols),
        ])
        if self.source:
            _kv(doc, [('源文件', os.path.basename(self.source))])

        _h2(doc, '字段清单')
        try:
            cols = t.columns()
            rows = []
            for c in cols:
                rows.append([c.name, c.role, c.uniques, _fmt(c.null_rate),
                             (str(c.sample[0]) if getattr(c, 'sample', None) else '')])
            _table(doc, ['字段名', '识别角色', '不同取值数', '缺失率', '取值样例'], rows,
                   caption=None, max_rows=40,
                   note='角色由软件根据取值特征自动识别，可在界面上手动修改。')
        except Exception:
            _table(doc, list(t.header), t.rows[:5], caption='前 5 行数据预览',
                   note='（字段角色识别不可用，仅展示原始数据）')

        _h2(doc, '数据预览')
        _table(doc, list(t.header), t.rows[:8], max_rows=8,
               note='仅展示前 8 行。')

    def _sec_quality(self):
        if not self._quality:
            return
        doc = self.doc
        _h1(doc, '三、数据质量')
        _para(doc, '体检只报告问题、不修改数据。以下问题按严重程度排序。', size=10)

        rows = []
        for i in self._quality:
            rows.append([i.severity, i.title, i.count,
                         '、'.join(map(str, i.columns[:3])) or '—'])
        _table(doc, ['严重度', '问题', '影响数量', '涉及列'], rows, max_rows=40)

        _h2(doc, '问题明细与处理建议')
        for i in self._quality:
            col = SEVERITY_COLOR.get(i.severity, COLOR_MUTED)
            _rich(doc, [('【%s】' % i.severity, True, col), (i.title, True)],
                  size=11, space_after=2)
            if i.message:
                _para(doc, i.message, size=10, indent=0.5, space_after=2)
            if i.sample:
                _para(doc, '样例：%s' % ' | '.join(map(str, i.sample[:4])),
                      size=9, color=COLOR_MUTED, indent=0.5, space_after=2)
            if i.suggestion:
                _para(doc, '建议：%s' % i.suggestion, size=10, indent=0.5, space_after=6)

    def _sec_clean(self):
        if self._clean is None or not self._clean.log:
            return
        doc = self.doc
        s = self._clean
        sm = s.summary()
        _h1(doc, '四、处理记录')
        _kv(doc, [
            ('执行步数', '%d' % sm['操作步数']),
            ('行数变化', '%d → %d（删除 %d 行）'
             % (sm['原始行数'], sm['当前行数'], sm['删除行数'])),
            ('列数变化', '%d → %d' % (sm['原始列数'], sm['当前列数'])),
            ('修改单元格', '%d 个' % sm['修改单元格数']),
        ])

        rows = []
        for n, a in enumerate(s.log, 1):
            rows.append([n, a.title, a.detail or a.note,
                         '%d→%d' % (a.rows_before, a.rows_after)])
        _table(doc, ['序号', '操作', '处理详情', '行数变化'], rows, max_rows=60)

        notes = [a.note for a in s.log if a.note]
        if notes:
            _h2(doc, '处理提示')
            for n in notes:
                _bullet(doc, n, color=COLOR_WARN)

    def _sec_analysis(self):
        if not self._analyses:
            return
        doc = self.doc
        _h1(doc, '五、分析结果')
        for idx, (title, res) in enumerate(self._analyses, 1):
            _h2(doc, '%d. %s' % (idx, title))
            self._render_result(res)

    def _render_result(self, res):
        doc = self.doc
        sm = getattr(res, 'summary', None) or {}
        if sm:
            _h3(doc, '关键指标')
            rows = []
            for k, v in sm.items():
                if isinstance(v, dict):
                    v = '、'.join('%s=%s' % (a, _fmt(b)) for a, b in list(v.items())[:6])
                elif isinstance(v, list):
                    v = '、'.join(map(str, v[:6]))
                rows.append([k, _fmt(v)])
            _table(doc, ['指标', '数值'], rows, max_rows=40)

        params = getattr(res, 'params', None) or {}
        if params:
            _h3(doc, '参数设置')
            rows = []
            for k, v in params.items():
                if isinstance(v, (list, tuple)):
                    v = '、'.join(map(str, v[:8])) or '—'
                rows.append([k, _fmt(v)])
            _table(doc, ['参数', '取值'], rows, max_rows=20,
                   note='参数决定结果，必须随报告一起留存，否则结论无法复现。')

        warns = getattr(res, 'warnings', None) or []
        if warns:
            _h3(doc, '需要注意')
            for w in warns:
                _bullet(doc, w, color=COLOR_WARN)

        note = getattr(res, 'note', '')
        findings = getattr(res, 'findings', None) or []
        if findings:
            _h3(doc, '结论')
            for f in findings[:6]:
                _bullet(doc, f)
        if note:
            _h3(doc, '结果解读')
            _para(doc, note, size=10, indent=0.3)

        # 结果表（可能有多张）
        tables = []
        for attr in ('table', 'table2', 'table3'):
            t = getattr(res, attr, None)
            if t is not None:
                tables.append(t)
        if not tables and hasattr(res, 'tables'):
            try:
                tables = res.tables()
            except Exception:
                tables = []
        for k, t in enumerate(tables, 1):
            cap = t.name if getattr(t, 'name', '') else ('结果表 %d' % k)
            _table_from(doc, t, caption=cap, max_rows=50, max_cols=12)

    def _sec_findings(self):
        """把各分析的结论和数据特征汇成一节「主要结论与建议」。"""
        doc = self.doc
        points = []

        for title, res in self._analyses:
            for f in (getattr(res, 'findings', None) or [])[:3]:
                if f and f not in points:
                    points.append(str(f))
            if len(points) >= 8:
                break

        t = self._overview
        if t is not None and len(points) < 8:
            try:
                cols = t.columns()
                dims = [c for c in cols
                        if c.role in ('dim', 'text') and 2 <= (c.uniques or 0) <= 50]
                nums = [c for c in cols if c.role == 'metric']
                if dims:
                    c = dims[0]
                    cnt = _value_counts(t, c.index, top=1)
                    if cnt:
                        name, n = cnt[0]
                        points.append('「%s」中「%s」出现最多，共 %d 条，占全表 %.1f%%。'
                                      % (c.name, name, n, n * 100.0 / max(t.n_rows, 1)))
                if nums:
                    c = nums[0]
                    vals = _numbers(t, c.index)
                    if vals:
                        points.append('「%s」平均 %.2f，中位数 %.2f，最大 %.2f，最小 %.2f。'
                                      % (c.name, sum(vals) / len(vals),
                                         sorted(vals)[len(vals) // 2],
                                         max(vals), min(vals)))
            except Exception:
                pass

        if not points:
            return
        _h1(doc, '六、主要结论与建议')
        for n, p in enumerate(points, 1):
            _para(doc, '%d. %s' % (n, p), size=10.5, space_after=4,
                  indent=0.4)
        _para(doc, '', space_after=4)
        _para(doc, '建议：先按「数据质量」一节处理高风险问题，再用同一口径重跑分析；'
                   '涉及区域对比时，优先看专业化程度（LQ）与集聚程度（基尼/EG），'
                   '两者结合能区分「摊得广」和「扎得深」。',
              size=10, color=COLOR_MUTED)

    def _sec_tables(self):
        if not self._tables:
            return
        doc = self.doc
        _h1(doc, '六、数据表')
        for title, t, note in self._tables:
            _table_from(doc, t, caption=title, note=note or None, max_rows=80)

    def _sec_charts(self):
        if not self._charts:
            return
        doc = self.doc
        _h1(doc, '七、图表')
        ok = 0
        for n, (title, path, note) in enumerate(self._charts, 1):
            _h2(doc, '图 %d　%s' % (n, title))
            if _image(doc, path, width_cm=15.5):
                ok += 1
            if note:
                _para(doc, note, size=9.5, color=COLOR_MUTED)
        if ok < len(self._charts):
            _para(doc, '（有 %d 张图片未能插入，请检查文件路径）'
                  % (len(self._charts) - ok), size=9, color=COLOR_WARN)

    def _sec_appendix(self):
        doc = self.doc
        _h1(doc, '八、附录')

        _h2(doc, '方法说明')
        _para(doc, '本报告由数据工坊自动生成，流程为：读取数据 → 体检 → 清洗 → '
                   '分析 → 制图 → 成文。每个数字都来自软件的实际计算，未做人工调整。',
              size=10)
        _bullet(doc, '体检与清洗：只处理格式与结构问题（空格、不可见字符、全角、'
                     '重复行、空行、数字格式、日期格式），不改业务含义。')
        _bullet(doc, '缺失值处理方式由用户指定，软件不自动填充。')
        _bullet(doc, '异常值默认只标记不删除，需用户确认后处理。')

        _h2(doc, '地理数据来源')
        _para(doc, GEO_SOURCE_NOTE, size=10)
        _para(doc, '空间距离与面积计算统一在投影坐标系（EPSG:3857）下进行，'
                   '单位为米。', size=10)

        _h2(doc, '参数清单')
        rows = []
        for title, res in self._analyses:
            for k, v in (getattr(res, 'params', None) or {}).items():
                if isinstance(v, (list, tuple)):
                    v = '、'.join(map(str, v[:8]))
                rows.append([title, k, _fmt(v)])
        if rows:
            _table(doc, ['分析', '参数', '取值'], rows, max_rows=40)
        else:
            _para(doc, '本次分析未使用额外参数。', size=10)

        for title, text in self._appendix:
            _h2(doc, title)
            _para(doc, text, size=10)

        _h2(doc, '报告信息')
        _kv(doc, [
            ('生成时间', self.created.strftime('%Y-%m-%d %H:%M:%S')),
            ('生成工具', self.author),
            ('源文件', os.path.basename(self.source) if self.source else '—'),
        ])


# --------------------------------------------------------------------------
# 便捷入口
# --------------------------------------------------------------------------

def build_report(path, title='数据分析报告', subtitle='', source='',
                 table=None, issues=None, session=None, analyses=None,
                 charts=None, extra_tables=None, appendix=None,
                 auto_charts=True, chart_dir=None, auto_analyses=True,
                 author='数据工坊'):
    """一步生成报告。

    analyses : [(标题, 结果对象), ...] 或 [结果对象, ...]
    charts   : [(标题, 图片路径, 说明), ...]
    """
    rb = ReportBuilder(title=title, subtitle=subtitle, author=author)
    if source:
        rb.set_source(source)
    if table is not None:
        rb.add_overview(table)
    if issues:
        rb.add_quality(issues)
    if session is not None:
        rb.add_clean_log(session)
    if auto_analyses and table is not None and not analyses:
        # 用户没跑分析就出报告：自动补一组基础分析，避免报告是空壳
        try:
            from . import analyze as _an
            plan = _an.auto_analyses(table, max_items=6)
            analyses = [(r.get('title'), r)
                        for r in _an.run_plan(table, plan) if r]
        except Exception:
            analyses = list(analyses or [])
    for item in (analyses or []):
        if isinstance(item, (list, tuple)) and len(item) == 2:
            rb.add_analysis(item[1], item[0])
        else:
            rb.add_analysis(item)
    for c in (charts or []):
        rb.add_chart(*c)
    if auto_charts and table is not None:
        # 没手动给图，或者手动给的太少，就按字段角色自动补几张
        if len(rb._charts) < 3:
            try:
                out_dir = chart_dir or os.path.join(
                    os.path.dirname(os.path.abspath(path)) or '.', '_report_charts')
                for item in _auto_charts(table, out_dir):
                    rb.add_chart(*item)
            except Exception:
                pass
    for t in (extra_tables or []):
        # 允许 {'title':..., 'table':..., 'note':...} 或 (标题, 表[, 注]) 两种写法
        if isinstance(t, dict):
            rb.add_table(t.get('title') or '数据表', t.get('table'),
                         t.get('note', ''))
        elif isinstance(t, (list, tuple)):
            rb.add_table(*t)
        else:
            rb.add_table('数据表', t)
    for a in (appendix or []):
        # 允许三种写法：[('标题','正文')] / ['一段正文'] / '一段正文'
        if isinstance(a, str):
            rb.add_appendix('附录', a)
        elif isinstance(a, (list, tuple)):
            if len(a) >= 2:
                rb.add_appendix(*a)
            elif len(a) == 1:
                rb.add_appendix('附录', str(a[0]))
            else:
                continue
        else:
            rb.add_appendix('附录', str(a))
    return rb.save(path)


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
    from core.table import Table
    from core import clean, industry

    out_dir = r'D:\非遗物流\数据工坊\build'
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, 'report_selftest.docx')

    # 构造数据
    header = ['编号', '名称', '区县', '产业', '产值']
    rows = []
    for i in range(40):
        rows.append(['%d' % (i + 1), '企业%02d' % (i + 1),
                     ['路北区', '丰南区', '迁安市', '遵化市'][i % 4],
                     ['装备制造', '钢铁', '化工', '食品加工'][i % 4],
                     str(round(500 + i * 37.5, 1))])
    rows.append(['40', '企业40', '路北区 ', '装备制造', '1,234.5'])
    rows.append(['', '', '', '', ''])
    t = Table('企业调研数据', header, rows)

    issues = clean.diagnose(t)
    sess = clean.CleanSession(t)
    sess.apply_all([(op, p) for op, p, _ in sess.recommended_plan(issues)])

    # 产业分析
    dict_rows = [dict(zip(sess.table.header, r)) for r in sess.table.rows]
    lq = industry.location_quotient(dict_rows, '区县', '产业', '产值')
    hhi = industry.hhi_cr(dict_rows, '名称', '产值')

    charts = []
    chart_dir = os.path.join(out_dir, 'charts')
    if os.path.isdir(chart_dir):
        for fn in sorted(os.listdir(chart_dir))[:3]:
            if fn.lower().endswith('.png'):
                charts.append((fn, os.path.join(chart_dir, fn), '自动生成的图表。'))

    path = build_report(
        out, title='产业空间分布分析报告', subtitle='自测用例',
        source=r'D:\非遗物流\数据\示例数据.xlsx',
        table=sess.table, issues=issues, session=sess,
        analyses=[('区位熵分析', lq), ('企业集中度', hhi)],
        charts=charts,
        appendix=[('数据口径', '产值单位为万元，统计口径为规上工业企业。')],
    )
    print('报告已生成: %s' % path)
    print('大小: %.1f KB' % (os.path.getsize(path) / 1024))

    # 验证结构
    from docx import Document as D
    d = D(path)
    heads = [p.text for p in d.paragraphs if p.text.strip()
             and p.runs and p.runs[0].font.size
             and p.runs[0].font.size.pt >= 16]
    print('一级标题 %d 个: %s' % (len(heads), ' / '.join(heads)))
    print('段落 %d 个, 表格 %d 张, 图片 %d 张'
          % (len(d.paragraphs), len(d.tables), len(d.inline_shapes)))
    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
