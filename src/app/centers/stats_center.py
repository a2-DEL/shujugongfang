# -*- coding: utf-8 -*-
"""
stats_center.py —— 统计分析
"""

import os
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

ANALYSES = [
    ('overview', '数据概况', '行数、列数、字段角色分布', []),
    ('describe', '描述统计', '每个字段的均值、中位数、标准差等', []),
    ('group', '分组汇总', '按一个维度统计数量或指标',
     [('key', '分组字段', 'col', ''),
      ('metric', '指标字段（可不选）', 'col', ''),
      ('agg', '汇总方式', 'combo', ['sum', 'mean', 'count', 'max', 'min',
                                    'median'])]),
    ('cross', '交叉表', '两个维度交叉，可选占比',
     [('row', '行字段', 'col', ''),
      ('col', '列字段', 'col', ''),
      ('mode', '显示', 'combo', ['count', 'row_pct', 'col_pct'])]),
    ('corr', '相关分析', '多个数值字段的相关矩阵',
     [('cols', '数值字段（至少两个）', 'cols', ''),
      ('method', '方法', 'combo', ['pearson', 'spearman'])]),
    ('trend', '时间趋势', '按时间统计变化',
     [('time', '时间字段', 'col', ''),
      ('metric', '指标字段（可不选）', 'col', ''),
      ('agg', '汇总方式', 'combo', ['count', 'sum', 'mean']),
      ('freq', '粒度', 'combo', ['year', 'month', 'quarter'])]),
    ('conc', '集中度', '头部占比与基尼系数',
     [('key', '分类字段', 'col', ''),
      ('metric', '指标字段（可不选）', 'col', ''),
      ('top', '取前几', 'entry', '10')]),
    ('dist', '分布直方图', '数值字段的区间分布',
     [('col', '数值字段', 'col', ''),
      ('bins', '分几段', 'entry', '10')]),
    ('text', '文本高频词', '文本字段的关键词统计',
     [('col', '文本字段', 'col', ''),
      ('topn', '取前几', 'entry', '20')]),
    ('top', '排行', '按某个字段取前 N 行',
     [('sort', '排序字段', 'col', ''),
      ('n', '取几行', 'entry', '10'),
      ('desc', '方向', 'combo', ['降序', '升序'])]),
]


class StatsCenter(CenterBase):
    title = '统计分析'
    subtitle = '点「智能分析」自动挑重点，也可以自己选分析类型'

    def _build(self):
        self._fields = {}
        self._cur = None

        left, right = self.two_col(left_w=380)

        # 一键
        c = W.Card(left, title='智能分析', subtitle='自动挑出值得看的')
        c.pack(fill='x', pady=(0, 12))
        tk.Label(c.inner, text='软件会按字段类型自动判断：哪些是分类、哪些是指标、'
                              '哪些是时间，然后挑出最有价值的分析。',
                 bg=T.CARD, fg=T.TXT2, font=(T.FONT, 9), anchor='w',
                 justify='left', wraplength=320).pack(fill='x', pady=(0, 10))

        # 手动
        c2 = W.Card(left, title='自己选分析', subtitle='选类型 → 填参数')
        c2.pack(fill='x')
        self.type_var = tk.StringVar()
        cb = ttk.Combobox(c2.inner, textvariable=self.type_var,
                          state='readonly',
                          values=[a[1] for a in ANALYSES])
        cb.pack(fill='x')
        cb.bind('<<ComboboxSelected>>', lambda e: self._on_type())
        self.form = tk.Frame(c2.inner, bg=T.CARD)
        self.form.pack(fill='x', pady=(10, 0))

        # 结果
        rc = W.Card(right, title='分析结果', subtitle='可加入报告')
        rc.pack(fill='both', expand=True)
        self.empty_result = W.EmptyState(
            rc.inner, icon='◔', title='还没有分析结果',
            hint='左边点「开始智能分析」自动挑重点，\n或者选一种分析类型再点「执行分析」')
        self.empty_result.pack(fill='both', expand=True)
        self.nb = ttk.Notebook(rc.inner)
        self.nb.pack(fill='both', expand=True)
        self._tabs = {}

        btns = tk.Frame(self.foot, bg=T.BG)
        btns.pack(fill='x', pady=(12, 0))
        btns.after(0, lambda b=btns: self._polish_bar(b))
        ttk.Button(btns, text='开始智能分析', style='Accent.TButton',
                   command=self._auto).pack(side='left')
        ttk.Button(btns, text='执行分析', style='TButton',
                   command=self._run).pack(side='left', padx=(8, 0))
        ttk.Button(btns, text='清空结果', style='Ghost.TButton',
                   command=self._clear).pack(side='left', padx=(8, 0))
        ttk.Button(btns, text='下一步：图表可视化 →', style='Accent.TButton',
                   command=lambda: self.app.show('charts')).pack(side='right')

    # ------------------------------------------------------------------

    def refresh(self, what=None):
        if not self.require_data():
            return
        if self._cur:
            self._on_type()

    def _on_type(self):
        name = self.type_var.get()
        spec = next((a for a in ANALYSES if a[1] == name), None)
        self._cur = spec
        self.clear(self.form)
        self._fields = {}
        if spec is None:
            return
        cols = self.columns()
        nums = self.num_columns()
        # ANALYSES 每项是 (key, 名称, 说明, 字段定义列表)，字段定义在第 4 位。
        # 早期这里写成 spec[2]（说明文字），选任何类型都会按字符解包崩掉。
        for key, label, kind, values in (spec[3] if len(spec) > 3 else []):
            box = tk.Frame(self.form, bg=T.CARD)
            box.pack(fill='x', pady=(0, 8))
            tk.Label(box, text=label, bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), anchor='w').pack(fill='x', pady=(0, 3))
            if kind == 'col':
                var = tk.StringVar()
                vals = nums if spec[0] in ('corr', 'dist') else cols
                ttk.Combobox(box, textvariable=var, values=vals,
                             state='readonly').pack(fill='x')
                self._fields[key] = ('col', var)
            elif kind == 'cols':
                mp = W.MultiColumnPicker(box, '')
                mp.set_values(nums or cols)
                mp.pack(fill='x')
                self._fields[key] = ('cols', mp)
            elif kind == 'combo':
                var = tk.StringVar(value=values[0])
                ttk.Combobox(box, textvariable=var, values=values,
                             state='readonly').pack(fill='x')
                self._fields[key] = ('combo', var)
            else:
                var = tk.StringVar(value=values)
                ttk.Entry(box, textvariable=var).pack(fill='x')
                self._fields[key] = ('entry', var)

    def _val(self, key, default=None):
        it = self._fields.get(key)
        if not it:
            return default
        kind, w = it
        return w.get() if kind == 'cols' else w.get()

    # ------------------------------------------------------------------ 执行

    def _auto(self):
        t = self.table()
        from core import analyze

        def job():
            plan = analyze.auto_analyses(t, max_items=8)
            return analyze.run_plan(t, plan)

        def done(res):
            res = [r for r in (res or []) if r]
            if not res:
                self.app.say('这张表没有找到适合自动分析的内容', 'warn')
                return
            for r in res:
                self._show(r)
            self.app.say('完成 %d 项智能分析' % len(res), 'ok')

        self.run_bg(job, done, self._err, text='正在智能分析…')

    def _run(self):
        spec = self._cur
        if spec is None:
            self.app.say('先选一个分析类型', 'warn')
            return
        t = self.table()
        from core import analyze
        key = spec[0]
        # 参数必须在主线程读出来
        p = {k: self._val(k) for k in self._fields}

        def job():
            if key == 'overview':
                return analyze.overview(t)
            if key == 'describe':
                return analyze.describe_table(t)
            if key == 'group':
                k = p.get('key')
                if not k:
                    raise ValueError('请选择分组字段')
                return analyze.group_summary(t, k, p.get('metric') or None,
                                             p.get('agg'))
            if key == 'cross':
                r, c = p.get('row'), p.get('col')
                if not r or not c:
                    raise ValueError('行字段和列字段都要选')
                return analyze.cross_summary(t, r, c, p.get('mode'))
            if key == 'corr':
                cols = p.get('cols') or []
                if len(cols) < 2:
                    raise ValueError('至少选两个数值字段')
                return analyze.corr_matrix(t, cols, p.get('method'))
            if key == 'trend':
                tc = p.get('time')
                if not tc:
                    raise ValueError('请选择时间字段')
                return analyze.trend_series(t, tc, p.get('metric') or None,
                                            p.get('agg'), p.get('freq'))
            if key == 'conc':
                k = p.get('key')
                if not k:
                    raise ValueError('请选择分类字段')
                return analyze.concentration(t, k, p.get('metric') or None,
                                             int(p.get('top') or 10))
            if key == 'dist':
                c = p.get('col')
                if not c:
                    raise ValueError('请选择数值字段')
                return analyze.distribution(t, c, int(p.get('bins') or 10))
            if key == 'text':
                c = p.get('col')
                if not c:
                    raise ValueError('请选择文本字段')
                return analyze.text_summary(t, c, int(p.get('topn') or 20))
            if key == 'top':
                s = p.get('sort')
                if not s:
                    raise ValueError('请选择排序字段')
                return analyze.top_rows(t, s, int(p.get('n') or 10),
                                        p.get('desc') == '降序')
            raise ValueError('未实现的分析：%s' % key)

        def done(r):
            if not r:
                self.app.say('这个分析做不了：数据不满足条件', 'warn')
                return
            self._show(r)
            self.app.say('已完成：%s' % r.get('title', spec[1]), 'ok')

        self.run_bg(job, done, self._err, text='正在分析…')

    # ------------------------------------------------------------------ 展示

    def _show(self, r):
        title = r.get('title', '分析结果')
        w = getattr(self, 'empty_result', None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
            self.empty_result = None
        if title in self._tabs:
            try:
                self.nb.forget(self._tabs[title])
            except Exception:
                pass
        f = tk.Frame(self.nb, bg=T.BG)
        self.nb.add(f, text=title[:16])
        self._tabs[title] = f
        self.nb.select(f)

        # 结论
        findings = r.get('findings') or []
        if findings:
            box = tk.Frame(f, bg=T.CARD, highlightbackground=T.LINE,
                           highlightthickness=1)
            box.pack(fill='x', padx=8, pady=(8, 6))
            inner = tk.Frame(box, bg=T.CARD)
            inner.pack(fill='x', padx=12, pady=10)
            tk.Label(inner, text='结论', bg=T.CARD, fg=T.ACCENT,
                     font=(T.FONT, 9, 'bold'), anchor='w').pack(fill='x')
            for line in findings:
                row = tk.Frame(inner, bg=T.CARD)
                row.pack(fill='x', pady=(3, 0))
# （这一行不是底栏动作条，不能重排，否则输入框会被压扁）
                tk.Label(row, text='·', bg=T.CARD, fg=T.ACCENT,
                         font=(T.FONT, 10)).pack(side='left', padx=(0, 6))
                tk.Label(row, text=line, bg=T.CARD, fg=T.TXT,
                         font=(T.FONT, 9), anchor='w', justify='left',
                         wraplength=760).pack(side='left', fill='x',
                                              expand=True)

        # 图表
        chart = r.get('chart')
        if chart:
            self._chart(f, r, chart)

        # 表格
        rows = r.get('rows') or []
        header = r.get('header') or []
        if header or rows:
            tbl = W.DataTable(f, columns=header, height=12)
            tbl.pack(fill='both', expand=True, padx=8, pady=(6, 8))
            tbl.set_rows(rows, max_rows=500)

        note = r.get('note') or ''
        if note:
            tk.Label(f, text=note, bg=T.BG, fg=T.TXT3, font=(T.FONT, 8),
                     anchor='w', justify='left', wraplength=820).pack(
                fill='x', padx=12, pady=(0, 8))

        # 加入报告
        bar = tk.Frame(f, bg=T.BG)
        bar.pack(fill='x', padx=8, pady=(0, 8))
        ttk.Button(bar, text='加入报告', style='TButton',
                   command=lambda rr=r: self._add_to_report(rr)).pack(
            side='left')

        self.st.add_result(title, r)

    def _chart(self, parent, r, chart):
        """分析结果自带图表时，直接出图。"""
        import tempfile
        from core import charts
        out = os.path.join(tempfile.gettempdir(),
                           'dw_%s.png' % abs(hash(r.get('title', ''))))
        spec = dict(chart)
        kind = spec.pop('kind', 'bar')
        try:
            charts.chart_png(kind, spec, out, title=r.get('title', ''))
        except Exception as e:
            print('[stats] 出图失败：%s' % e)
            return
        if not os.path.exists(out):
            return
        self._show_image(parent, out)
        self.st.add_chart(r.get('title', '图表'), out, r.get('note', ''))

    def _show_image(self, parent, path):
        try:
            from PIL import Image, ImageTk
            im = Image.open(path)
            im.thumbnail((760, 420))
            ph = ImageTk.PhotoImage(im)
            lbl = tk.Label(parent, image=ph, bg=T.BG)
            lbl.image = ph
            lbl.pack(pady=(4, 6))
        except Exception as e:
            print('[stats] 预览失败：%s' % e)

    def _add_to_report(self, r):
        if ('报告', r) not in self.st.results:
            self.st.add_result(r.get('title', '分析'), r)
        self.app.say('已加入报告：%s' % r.get('title', ''), 'ok')

    def _clear(self):
        for f in self._tabs.values():
            try:
                self.nb.forget(f)
            except Exception:
                pass
        self._tabs = {}
        self.st.results = []
        self.app.say('已清空分析结果', 'info')
