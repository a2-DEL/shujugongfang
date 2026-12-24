# -*- coding: utf-8 -*-
"""
chart_center.py —— 图表可视化
"""

import os
import tempfile
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

KINDS = [
    ('bar', '柱状图', '看各类别数量对比',
     [('key', '分类字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum', 'mean']),
      ('top', '只画前几', 'entry', '15')]),
    ('barh', '条形图', '类别名长的时候用这个',
     [('key', '分类字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum', 'mean']),
      ('top', '只画前几', 'entry', '15')]),
    ('pie', '饼图', '看构成占比',
     [('key', '分类字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum']),
      ('top', '只画前几', 'entry', '8')]),
    ('donut', '环形图', '比饼图更清爽',
     [('key', '分类字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum']),
      ('top', '只画前几', 'entry', '8')]),
    ('line', '折线图', '看时间变化',
     [('time', '时间字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum', 'mean']),
      ('freq', '粒度', 'combo', ['year', 'month', 'quarter'])]),
    ('pareto', '帕累托图', '柱 + 累计占比，找重点',
     [('key', '分类字段', 'col'), ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum']),
      ('top', '只画前几', 'entry', '12')]),
    ('hist', '直方图', '看数值分布',
     [('col', '数值字段', 'num'), ('bins', '分几段', 'entry', '10')]),
    ('scatter', '散点图', '看两个数值的关系',
     [('x', 'X 字段', 'num'), ('y', 'Y 字段', 'num')]),
    ('stack', '堆叠柱状图', '两个维度交叉',
     [('row', '行维度', 'col'), ('col', '列维度', 'col'),
      ('metric', '指标字段（可不选）', 'col'),
      ('agg', '汇总', 'combo', ['count', 'sum'])]),
    ('heat', '热力图', '相关矩阵',
     [('cols', '数值字段（至少两个）', 'nums')]),
]


class ChartCenter(CenterBase):
    title = '图表可视化'
    subtitle = '十种图表，画完可以直接进报告'

    def _build(self):
        self._fields = {}
        self._cur = None
        self._out_dir = os.path.join(tempfile.gettempdir(), 'dw_charts')
        os.makedirs(self._out_dir, exist_ok=True)

        left, right = self.two_col(left_w=380)

        c = W.Card(left, title='选择图表', subtitle='十种')
        c.pack(fill='x', pady=(0, 12))
        grid = tk.Frame(c.inner, bg=T.CARD)
        grid.pack(fill='x')
        self._kind_btns = {}
        for i, k in enumerate(KINDS):
            b = tk.Label(grid, text=k[1], bg=T.CARD, fg=T.TXT2,
                         font=(T.FONT, 10), anchor='w', padx=10, pady=6,
                         cursor='hand2', width=10)
            b.grid(row=i // 2, column=i % 2, sticky='ew', padx=2, pady=2)
            b.bind('<Button-1>', lambda e, kk=k: self._pick(kk))
            self._kind_btns[k[0]] = b
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        c2 = W.Card(left, title='参数', subtitle='选完图表再填')
        c2.pack(fill='x')
        self.form = tk.Frame(c2.inner, bg=T.CARD)
        self.form.pack(fill='x')
        tk.Label(c2.inner,
                 text='提示：趋势图要有日期列，直方图和散点图要有数值列。'
                      '表里没有数值列，就先到「整理转换」用「计算列」造一列。',
                 bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8), anchor='w',
                 justify='left', wraplength=330).pack(fill='x', pady=(6, 0))

        rc = W.Card(right, title='图表预览', subtitle='可保存或加入报告')
        rc.pack(fill='both', expand=True)
        self.preview = tk.Frame(rc.inner, bg=T.CARD)
        self.preview.pack(fill='both', expand=True)
        W.EmptyState(self.preview, icon='◷', title='还没有图表',
                     hint='左边选图表类型 → 填参数 → 点「生成图表」').pack(
            fill='both', expand=True)

        bar = tk.Frame(self.foot, bg=T.BG)
        bar.pack(fill='x', pady=(12, 0))
        bar.after(0, lambda b=bar: self._polish_bar(b))
        ttk.Button(bar, text='生成图表', style='Accent.TButton',
                   command=self._draw).pack(side='left')
        self.lbl_count = tk.Label(bar, text='已生成 0 张', bg=T.BG,
                                  fg=T.TXT2, font=(T.FONT, 9))
        self.lbl_count.pack(side='left')
        ttk.Button(bar, text='保存图表…', style='TButton',
                   command=self._save).pack(side='right')
        ttk.Button(bar, text='下一步：地理编码 →', style='Accent.TButton',
                   command=lambda: self.app.show('geocode')).pack(
            side='right', padx=(0, 8))

    def refresh(self, what=None):
        if not self.require_data():
            return
        self._sa('lbl_count', text='已生成 %d 张' % len(self.st.charts))
        if self._cur:
            self._pick(self._cur)

    def _pick(self, k):
        self._cur = k
        for key, b in self._kind_btns.items():
            on = (key == k[0])
            self._safe(b, bg=T.ACCENT if on else T.CARD,
                        fg=T.TXT_ON_ACCENT if on else T.TXT2)
        self.clear(self.form)
        self._fields = {}
        tk.Label(self.form, text=k[2], bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9), anchor='w').pack(fill='x', pady=(0, 10))
        cols = self.columns()
        nums = self.num_columns()
        # 默认值别一股脑选第一列：分类字段挑取值适中的维度列，
        # 时间字段挑真正的日期列，数值字段挑数值列。否则新手点一下
        # 「生成图表」拿到的常常是报错或者没意义的图。
        try:
            info = self.table().columns()
            dim_pool = [x.name for x in info
                        if x.role in ('dim', 'bool') and 2 <= (x.uniques or 0) <= 50]
            time_pool = [x.name for x in info if x.role == 'time']
            num_pool = [x.name for x in info if x.role == 'metric']
        except Exception:
            dim_pool, time_pool, num_pool = [], [], []
        dim_pool = [x for x in dim_pool if x in cols]
        time_pool = [x for x in time_pool if x in cols]
        num_pool = [x for x in num_pool if x in nums]
        dim_i = [0]      # 分类字段按顺序取，避免行列都落在同一列

        for spec in k[3]:
            key, label, kind = spec[0], spec[1], spec[2]
            default = spec[3] if len(spec) > 3 else None
            box = tk.Frame(self.form, bg=T.CARD)
            box.pack(fill='x', pady=(0, 8))
            tk.Label(box, text=label, bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), anchor='w').pack(fill='x', pady=(0, 3))
            if kind == 'col':
                var = tk.StringVar()
                ttk.Combobox(box, textvariable=var, values=cols,
                             state='readonly').pack(fill='x')
                pick = ''
                if '可不选' in (label or ''):
                    pick = ''          # 标着「可不选」的字段默认留空
                elif key in ('time', 'time_col'):
                    pick = time_pool[0] if time_pool else ''
                elif key in ('key', 'row', 'col'):
                    if dim_pool:
                        pick = dim_pool[dim_i[0] % len(dim_pool)]
                        dim_i[0] += 1
                elif key == 'metric':
                    pick = num_pool[0] if num_pool else ''
                if not pick and cols:
                    pick = cols[0]
                if pick:
                    var.set(pick)
                self._fields[key] = ('col', var)
            elif kind == 'num':
                var = tk.StringVar()
                ttk.Combobox(box, textvariable=var, values=nums,
                             state='readonly').pack(fill='x')
                if num_pool:
                    var.set(num_pool[0])
                elif nums:
                    var.set(nums[0])
                self._fields[key] = ('col', var)
            elif kind == 'nums':
                mp = W.MultiColumnPicker(box, '')
                mp.set_values(nums)
                mp.pack(fill='x')
                self._fields[key] = ('cols', mp)
            elif kind == 'combo':
                var = tk.StringVar(value=default[0])
                ttk.Combobox(box, textvariable=var, values=default,
                             state='readonly').pack(fill='x')
                self._fields[key] = ('combo', var)
            else:
                var = tk.StringVar(value=default or '')
                ttk.Entry(box, textvariable=var).pack(fill='x')
                self._fields[key] = ('entry', var)

    def _val(self, key, default=None):
        it = self._fields.get(key)
        if not it:
            return default
        kind, w = it
        return w.get()

    # ------------------------------------------------------------------ 出图

    def _draw(self):
        k = self._cur
        if k is None:
            self.app.say('先选一个图表类型', 'warn')
            return
        t = self.table()
        kind = k[0]
        title = k[1]
        p = {kk: self._val(kk) for kk in self._fields}

        def job():
            payload, ttl = self._payload(kind, t, p)
            from core import charts
            import time
            out = os.path.join(self._out_dir,
                               '%s_%d.png' % (kind, int(time.time())))
            charts.chart_png(kind, payload, out, title=ttl)
            if not os.path.exists(out):
                raise ValueError('出图失败：数据可能不满足图表要求')
            return out, ttl

        def done(res):
            path, ttl = res
            self._show(path, ttl)
            self.st.add_chart(ttl, path, '')
            self._sa('lbl_count', text='已生成 %d 张' % len(self.st.charts))
            self.app.say('已生成：%s' % ttl, 'ok')

        self.run_bg(job, done, self._err, text='正在出图…')

    def _payload(self, kind, t, p):
        from core import analyze, stats

        def v(name, default=None):
            return p.get(name, default)

        if kind in ('bar', 'barh', 'pie', 'donut', 'pareto'):
            key = v('key')
            if not key:
                raise ValueError('请选择分类字段')
            metric = v('metric') or None
            agg = v('agg', 'count')
            top = int(v('top') or 15)
            ki = t.col_index(key)
            mi = t.col_index(metric) if metric else -1
            buckets = {}
            for r in t.rows:
                kk = str(r[ki] if ki < len(r) else '').strip()
                if not kk:
                    continue
                if mi < 0:
                    buckets[kk] = buckets.get(kk, 0) + 1
                else:
                    v = stats.to_number(r[mi] if mi < len(r) else None)
                    if v is None:
                        continue
                    buckets.setdefault(kk, []).append(v)
            if not buckets:
                raise ValueError('这个字段没有可用的数据')
            if mi >= 0:
                fn = {'sum': sum, 'mean': lambda x: sum(x) / len(x),
                      'count': len}.get(agg, sum)
                items = [(k_, fn(v)) for k_, v in buckets.items()]
            else:
                items = list(buckets.items())
            items.sort(key=lambda x: -x[1])
            items = items[:top]
            labels = [a for a, _ in items]
            values = [b for _, b in items]
            m = metric or '数量'
            return ({'labels': labels, 'values': values},
                    '%s × %s' % (key, m))

        if kind == 'line':
            tc = v('time')
            if not tc:
                raise ValueError('请选择时间字段')
            metric = v('metric') or None
            res = analyze.trend_series(t, tc, metric, v('agg', 'count'),
                                       v('freq', 'year'))
            if not res or not res.get('rows'):
                raise ValueError('「%s」这一列读不出日期。请换一列时间，'
                                 '或先到「整理转换」把日期格式统一' % tc)
            h = res['header']
            li = h.index('时间') if '时间' in h else 0
            vi = 1 if len(h) > 1 else 0
            labels = [str(r[li]) for r in res['rows']]
            values = [stats.to_number(r[vi]) or 0 for r in res['rows']]
            return ({'labels': labels,
                     'series': [{'name': h[vi] if vi < len(h) else '',
                                 'values': values}]},
                    res.get('title', '时间趋势'))

        if kind == 'hist':
            c = v('col')
            if not c:
                raise ValueError('请选择数值字段')
            res = analyze.distribution(t, c, int(v('bins') or 10))
            if not res:
                raise ValueError('这个字段的数值太少，画不出直方图')
            rows = res['rows']
            lo, hi, cnt = [], [], []
            for r in rows:
                s = str(r[0])
                if '~' in s:
                    a, b = s.split('~', 1)
                elif '-' in s[1:]:
                    a, b = s.split('-', 1)
                else:
                    a, b = s, s
                lo.append(a.strip())
                hi.append(b.strip())
                cnt.append(int(stats.to_number(r[1]) or 0))
            return ({'lo': lo, 'hi': hi, 'counts': cnt},
                    '%s 分布' % c)

        if kind == 'scatter':
            xc, yc = v('x'), v('y')
            if not xc or not yc:
                raise ValueError('X 和 Y 都要选')
            xi, yi = t.col_index(xc), t.col_index(yc)
            xs, ys = [], []
            for r in t.rows:
                a = stats.to_number(r[xi] if xi < len(r) else None)
                b = stats.to_number(r[yi] if yi < len(r) else None)
                if a is not None and b is not None:
                    xs.append(a)
                    ys.append(b)
            if len(xs) < 3:
                raise ValueError('有效的成对数值太少')
            return ({'x': xs, 'y': ys, 'xlabel': xc, 'ylabel': yc},
                    '%s × %s' % (xc, yc))

        if kind == 'stack':
            rc, cc = v('row'), v('col')
            if not rc or not cc:
                raise ValueError('行维度和列维度都要选')
            metric = v('metric') or None
            res = analyze.cross_summary(t, rc, cc, 'count')
            if not res:
                raise ValueError('交叉表做不出来')
            h = res['header']
            rows = res['rows']
            cols = [str(x) for x in h[1:]]
            rlabels = [str(r[0]) for r in rows]
            matrix = [[stats.to_number(r[j + 1]) or 0
                       for j in range(len(cols))] for r in rows]
            return ({'rows': rlabels[:20], 'cols': cols[:12],
                     'matrix': [m[:12] for m in matrix[:20]]},
                    '%s × %s' % (rc, cc))

        if kind == 'heat':
            cols = v('cols') or []
            if not cols or len(cols) < 2:
                raise ValueError('至少选两个数值字段')
            res = analyze.corr_matrix(t, cols)
            if not res:
                raise ValueError('相关矩阵算不出来')
            h = res['header']
            rows = res['rows']
            labels = [str(x) for x in h[1:]]
            matrix = [[stats.to_number(r[j + 1]) for j in range(len(labels))]
                      for r in rows]
            return ({'labels': labels, 'matrix': matrix}, '相关矩阵')

        raise ValueError('未实现的图表：%s' % kind)

    def _show(self, path, title):
        for w in self.preview.winfo_children():
            w.destroy()
        tk.Label(self.preview, text=title, bg=T.CARD, fg=T.TXT,
                 font=(T.FONT, 11, 'bold')).pack(pady=(4, 6))
        try:
            from PIL import Image, ImageTk
            im = Image.open(path)
            im.thumbnail((820, 460))
            ph = ImageTk.PhotoImage(im)
            lbl = tk.Label(self.preview, image=ph, bg=T.CARD)
            lbl.image = ph
            lbl.pack(pady=4)
        except Exception as e:
            tk.Label(self.preview, text='预览失败：%s\n%s' % (e, path),
                     bg=T.CARD, fg=T.RED, font=(T.FONT, 9)).pack()
        tk.Label(self.preview, text=path, bg=T.CARD, fg=T.TXT3,
                 font=(T.FONT, 8)).pack(pady=(4, 0))

    def _save(self):
        if not self.st.charts:
            self.app.say('还没有图表', 'warn')
            return
        title, path, _ = self.st.charts[-1]
        p = W.ask_save(self.app, '%s.png' % title,
                       exts=(('PNG 图片', '*.png'), ('所有文件', '*.*')))
        if not p:
            return
        import shutil
        try:
            shutil.copyfile(path, p)
            self.app.say('已保存：%s' % p, 'ok')
        except Exception as e:
            self._err(e)
