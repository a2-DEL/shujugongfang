# -*- coding: utf-8 -*-
"""
industry_center.py —— 产业经济分析

用户只需选三列：区域列 / 产业列 / 数值列（可空，为空则按计数）。
软件自动做交叉汇总，再跑各项产业分析。
"""

import os
import tempfile
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

FUNCS = [
    ('lq', '1. 哪里这个产业最强（区位熵 LQ）',
     '回答「哪个地区在这个产业上特别突出」。LQ 大于 1.25 就算专业化，数字越大越集中；'
     '适合先看整体格局。'),
    ('hhi', '2. 是不是被几家大头垄断（集中度 HHI / CRn）',
     '回答「这个行业是不是少数企业说了算」。HHI 越接近 1 越垄断，CR3/CR10 是前三/'
     '前十名占比；适合判断竞争激烈程度。'),
    ('gini', '3. 产业在地理上挤不挤（空间基尼）',
     '回答「这个产业是全国各地都有，还是挤在少数几个地方」。系数越接近 1 越集中；'
     '适合看产业布局是否失衡。'),
    ('eg', '4. 剔除偶然后的真实集聚（EG 指数）',
     '比空间基尼更严格：扣掉「企业本来就随机分布」的影响，看还剩多少真实集聚。'
     '需要每个企业一行（企业名不能是地区+产业拼出来的）。'),
    ('ss', '5. 增长靠什么（Shift-Share 偏离份额）',
     '把一段时间的增长拆成三块：大环境带来的、产业结构带来的、本地自身竞争力带来的。'
     '看第三块为正，说明这个地方真有两把刷子。需要基期和报告期两列数值。'),
    ('io', '6. 一个行业拉动多少上下游（投入产出）',
     '需要一张 n×n 的中间投入矩阵（每行每列是一个部门）。算直接消耗系数、'
     '里昂惕夫逆矩阵、感应度与影响力；适合判断哪个部门是关键卡点。'),
    ('ols', '7. 到底是谁在影响结果（回归 + 空间诊断）',
     '选一个「被解释」列和若干「解释」列，看哪些因素显著、方向正负，并检查残差有没有'
     '空间自相关。适合验证假设，不适合小样本硬套。'),
]


class IndustryCenter(CenterBase):
    title = '产业经济分析'
    subtitle = '看一个产业在哪些地方扎堆、扎得有多紧、增长靠什么'

    def _build(self):
        self._cur = FUNCS[0]
        self._out_dir = os.path.join(tempfile.gettempdir(), 'dw_ind')
        os.makedirs(self._out_dir, exist_ok=True)

        left, right = self.two_col(left_w=400)

        c = W.Card(left, title='第一步：选三列',
                   subtitle='告诉软件哪列是地区、哪列是产业')
        c.pack(fill='x', pady=(0, 12))
        self.area_col = W.ColumnPicker(c.inner, '地区列（省份 / 城市 / 区县）')
        self.area_col.pack(fill='x', pady=(0, 8))
        self.ind_col = W.ColumnPicker(c.inner, '产业列（行业 / 类别）')
        self.ind_col.pack(fill='x', pady=(0, 8))
        self.val_col = W.ColumnPicker(c.inner, '数值列（产值、人数…可不选）')
        self.val_col.pack(fill='x', pady=(0, 8))
        tk.Label(c.inner, text='数值列不选也可以：软件会按「地区 × 产业」数条数。',
                 bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8), anchor='w',
                 wraplength=330).pack(fill='x')

        c2 = W.Card(left, title='第二步：选一种分析',
                    subtitle='每种都配了大白话解释')
        c2.pack(fill='x', pady=(0, 12))
        self._fbtns = {}
        for f in FUNCS:
            b = tk.Label(c2.inner, text=f[1], bg=T.CARD, fg=T.TXT2,
                         font=(T.FONT, 10), anchor='w', padx=10, pady=6,
                         cursor='hand2')
            b.pack(fill='x', pady=1)
            b.bind('<Button-1>', lambda e, ff=f: self._pick(ff))
            self._fbtns[f[0]] = b
        self.desc_lbl = tk.Label(c2.inner, text='', bg=T.CARD, fg=T.TXT3,
                                 font=(T.FONT, 9), anchor='w', wraplength=340,
                                 justify='left')
        self.desc_lbl.pack(fill='x', pady=(8, 0))

        c3 = W.Card(left, title='可选：参照区域',
                    subtitle='留空 = 拿全表当参照')
        c3.pack(fill='x', pady=(0, 12))
        self.ref_box = W.MultiColumnPicker(c3.inner, '自定义参照区域')
        self.ref_box.pack(fill='x')
        tk.Label(c3.inner, text='「区位熵」和「Shift-Share」需要一个比较基准。'
                              '不选就用全部地区做基准。',
                 bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8), anchor='w',
                 wraplength=330).pack(fill='x', pady=(6, 0))

        rc = W.Card(right, title='分析结果')
        rc.pack(fill='both', expand=True)
        self.empty_result = W.EmptyState(
            rc.inner, icon='◧', title='还没有分析结果',
            hint='左边选好地区列和产业列，挑一种分析，\n再点「开始分析」')
        self.empty_result.pack(fill='both', expand=True)
        self.kpi_row = tk.Frame(rc.inner, bg=T.CARD)
        self.kpi_row.pack(fill='x', pady=(0, 10))
        self.note_lbl = W.NoteBox(rc.inner, height=6)
        self.note_lbl.pack(fill='x', pady=(0, 8))
        self.tbl = W.DataTable(rc.inner, columns=[], height=16)
        self.tbl.pack(fill='both', expand=True)

        bar = tk.Frame(self.foot, bg=T.BG)
        bar.pack(fill='x', pady=(12, 0))
        bar.after(0, lambda b=bar: self._polish_bar(b))
        self.btn_run = ttk.Button(bar, text='开始分析', style='Accent.TButton',
                                  command=self._run)
        self.btn_run.pack(side='left')
        ttk.Button(bar, text='加入报告', style='TButton',
                   command=self._add_report).pack(side='left', padx=(8, 0))
        ttk.Button(bar, text='下一步：报告与大屏 →', style='Accent.TButton',
                   command=lambda: self.app.show('report')).pack(side='right')

        self._last = None
        self._pick(FUNCS[0])

    # ------------------------------------------------------------------

    def refresh(self, what=None):
        if not self.require_data():
            return
        cols = self.columns()
        self.area_col.set_values(cols)
        self.ind_col.set_values(cols)
        self.val_col.set_values([''] + cols)
        g = (self.guess_col(['地理_省']) or self.guess_col(['地理_市'])
             or self.guess_col(['省', '地区', '区域', '城市', '市']))
        if g:
            self.area_col.set(g)
        g = self.guess_col(['类别', '产业', '行业', '类型', '分类'])
        if g:
            self.ind_col.set(g)
        g = self.guess_col(['项目数', '数量', '产值', '收入', '企业数'])
        if g:
            self.val_col.set(g)
        self._fill_refs()

    def _fill_refs(self):
        t = self.table()
        ac = self.area_col.get()
        if not ac or t is None:
            self.ref_box.set_values([])
            return
        i = t.col_index(ac)
        if i < 0:
            self.ref_box.set_values([])
            return
        vals = sorted({str(r[i]).strip() for r in t.rows
                       if i < len(r) and str(r[i]).strip()})
        self.ref_box.set_values(vals[:80])

    def _pick(self, f):
        self._cur = f
        for k, b in self._fbtns.items():
            on = (k == f[0])
            self._safe(b, bg=T.ACCENT if on else T.CARD,
                        fg=T.TXT_ON_ACCENT if on else T.TXT2)
        self._sa('desc_lbl', text=f[2])

    # ------------------------------------------------------------------ 汇总

    def _cross(self, ac, ic, vc):
        """把当前表汇总成 区域 × 产业 × 数值 的长表（dict 列表）。"""
        t = self.table()
        if not ac or not ic:
            raise ValueError('区域列和产业列都要选')
        ai, ii = t.col_index(ac), t.col_index(ic)
        vi = t.col_index(vc) if vc else -1
        from core import stats
        buckets = {}
        for r in t.rows:
            a = str(r[ai] if ai < len(r) else '').strip()
            b = str(r[ii] if ii < len(r) else '').strip()
            if not a or not b:
                continue
            key = (a, b)
            if vi < 0:
                buckets[key] = buckets.get(key, 0) + 1
            else:
                v = stats.to_number(r[vi] if vi < len(r) else None)
                if v is None:
                    continue
                buckets[key] = buckets.get(key, 0) + v
        if not buckets:
            raise ValueError('按这三列汇总不出数据')
        name = vc or '数量'
        return [{'区域': a, '产业': b, name: v}
                for (a, b), v in buckets.items()], name

    def _run(self):
        key = self._cur[0]
        from core import industry
        # 参数在主线程读出来
        ac = self.area_col.get()
        ic = self.ind_col.get()
        vc = self.val_col.get() or None
        refs = self.ref_box.get() or None

        def job():
            crows, vname = self._cross(ac, ic, vc)
            if key == 'lq':
                return industry.location_quotient(crows, '区域', '产业', vname,
                                                  ref_areas=refs), '区位熵'
            if key == 'hhi':
                return industry.hhi_cr(crows, '产业', vname, top_n=10), '集中度'
            if key == 'gini':
                return industry.spatial_gini(crows, '区域', '产业', vname), \
                    '空间基尼'
            if key == 'eg':
                raise ValueError('EG 指数需要企业级数据（区域 + 产业 + 企业 + '
                                 '数值），当前口径只有区域×产业汇总。'
                                 '请改用「空间基尼系数」。')
            if key == 'ss':
                raise ValueError('Shift-Share 需要基期和报告期两列数值。'
                                 '请先在「整理转换」里准备好两期数据。')
            if key == 'io':
                raise ValueError('投入产出分析需要完整的投入产出表。'
                                 '请在「整理转换」里用透视表准备好后，'
                                 '到「统计分析」里做相关分析。')
            if key == 'ols':
                return self._ols(), 'OLS 与空间诊断'
            raise ValueError('未实现：%s' % key)

        def done(res):
            r, title = res
            self._last = (title, r)
            self._render(r, title)
            self.app.say('%s 完成' % title, 'ok')

        self.run_bg(job, done, self._err, text='正在计算…')

    def _ols(self):
        gdf = self.st.gdf
        if gdf is None:
            raise ValueError('OLS 空间诊断需要空间数据。先在「GIS 空间分析」'
                             '里生成空间数据。')
        t = self.table()
        nums = self.num_columns()
        if len(nums) < 2:
            raise ValueError('至少需要两个数值字段')
        y = nums[0]
        xs = nums[1:4]
        from core import industry
        return industry.ols_spatial_diagnosis(gdf, y, xs)

    # ------------------------------------------------------------------ 展示

    def _render(self, r, title):
        w = getattr(self, 'empty_result', None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
            self.empty_result = None
        for w in self.kpi_row.winfo_children():
            w.destroy()
        s = getattr(r, 'summary', None) or {}
        items = list(s.items())[:5]
        for k, v in items:
            lab = W.KPI(self.kpi_row, str(k), str(v) if not isinstance(
                v, float) else ('%.4f' % v).rstrip('0').rstrip('.'))
            lab.pack(side='left', fill='x', expand=True, padx=(0, 8))

        note = getattr(r, 'note', '') or ''
        findings = getattr(r, 'findings', None) or []
        txt = '\n'.join(findings) if findings else note
        self.note_lbl.set_text(txt)

        tb = getattr(r, 'table', None)
        if tb is not None and hasattr(tb, 'header'):
            self.tbl.set_columns(list(tb.header))
            self.tbl.set_rows([list(x) for x in tb.rows], max_rows=800)
        else:
            self.tbl.set_columns([])
            self.tbl.set_rows([])

        self.st.add_result(title, r)

    def _add_report(self):
        if self._last is None:
            self.app.say('还没有分析结果', 'warn')
            return
        title, r = self._last
        self.st.add_result(title, r)
        self.app.say('已加入报告：%s' % title, 'ok')
