# -*- coding: utf-8 -*-
"""
diagnose_center.py —— 数据体检
"""

import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

SEV_ORDER = {'高': 0, '中': 1, '低': 2}


class DiagnoseCenter(CenterBase):
    title = '数据体检'
    subtitle = '只找问题、不改数据。看完再决定要不要清洗'

    def _build(self):
        self.issue_box = None
        self._issues = []

    def refresh(self, what=None):
        if not self.require_data():
            return
        self.clear()
        t = self.table()

        bar = W.Card(self.body, title='体检', subtitle='%d 行 × %d 列'
                     % (t.n_rows, t.n_cols))
        bar.pack(fill='x', pady=(0, 12))
        bar.after(0, lambda b=bar: self._polish_bar(b))
        row = tk.Frame(bar.inner, bg=T.CARD)
        row.pack(fill='x')
# （这一行不是底栏动作条，不能重排，否则输入框会被压扁）
        self.btn_run = ttk.Button(row, text='开始体检', style='Accent.TButton',
                                  command=self._run)
        self.btn_run.pack(side='left')
        self.lbl_stat = tk.Label(row, text='点「开始体检」，软件会逐列检查一遍',
                                 bg=T.CARD, fg=T.TXT2, font=(T.FONT, 9))
        self.lbl_stat.pack(side='left', padx=(14, 0))

        self.kpi_row = tk.Frame(self.body, bg=T.BG)
        self.kpi_row.pack(fill='x', pady=(0, 12))

        self.list_wrap = tk.Frame(self.body, bg=T.BG)
        self.list_wrap.pack(fill='both', expand=True)

        if self.st.issues:
            self._issues = self.st.issues
            self._render()

    def _run(self):
        # 用 _set_busy：按钮可能还没建（没数据时 refresh 提前返回），直接取属性会 AttributeError
        self._set_busy('btn_run', True)
        self._sa('lbl_stat', text='检查中…')
        t = self.table()
        from core import clean

        def job():
            return clean.diagnose(t)

        def done(issues):
            self._set_busy('btn_run', False)
            self._issues = issues
            self.st.issues = issues
            self._render()
            n = len(issues)
            if n:
                self.app.say('发现 %d 个问题' % n, 'warn')
            else:
                self.app.say('没有发现明显问题', 'ok')

        self.run_bg(job, done, self._err, text='正在体检…')

    def _render(self):
        for w in self.kpi_row.winfo_children():
            w.destroy()
        for w in self.list_wrap.winfo_children():
            w.destroy()

        issues = self._issues
        hi = sum(1 for i in issues if i.severity == '高')
        mid = sum(1 for i in issues if i.severity == '中')
        low = sum(1 for i in issues if i.severity == '低')
        cells = sum(i.count for i in issues)

        for label, val, sub, col in (
                ('问题总数', str(len(issues)), '共 %d 处影响' % cells, T.TXT),
                ('高优先级', str(hi), '建议先处理', T.RED if hi else T.TXT3),
                ('中优先级', str(mid), '看情况处理', T.GOLD if mid else T.TXT3),
                ('低优先级', str(low), '可以先放着', T.TXT2)):
            k = W.KPI(self.kpi_row, label, val, sub, col)
            k.pack(side='left', fill='x', expand=True, padx=(0, 10))

        self._sa('lbl_stat', text='共发现 %d 个问题，涉及 %d 处' % (len(issues), cells)
            if issues else '没有发现明显问题')

        if not issues:
            W.EmptyState(self.list_wrap, icon='✓', title='数据比较干净',
                         hint='可以直接去「统计分析」或「整理转换」继续',
                         action=lambda: self.app.show('stats'),
                         action_text='去统计分析').pack(fill='both',
                                                        expand=True)
            return

        sf = W.ScrollFrame(self.list_wrap)
        sf.pack(fill='both', expand=True)

        for sev in ('高', '中', '低'):
            grp = [i for i in issues if i.severity == sev]
            if not grp:
                continue
            hd = W.SectionTitle(sf.body, '%s优先级问题' % sev,
                                '%d 项' % len(grp))
            hd.pack(fill='x', pady=(8, 6))
            for it in sorted(grp, key=lambda x: -x.count):
                self._issue_card(sf.body, it)

        btns = tk.Frame(self.foot, bg=T.BG)
        btns.pack(fill='x', pady=(12, 0))
        btns.after(0, lambda b=btns: self._polish_bar(b))
        ttk.Button(btns, text='下一步：数据清洗 →', style='Accent.TButton',
                   command=lambda: self.app.show('clean')).pack(side='right')
        if any(i.fix_op for i in issues):
            ttk.Button(btns, text='一键生成清洗方案', style='TButton',
                       command=lambda: self.app.show('clean')).pack(
                side='right', padx=(0, 8))

    def _issue_card(self, parent, it):
        card = tk.Frame(parent, bg=T.CARD, highlightbackground=T.LINE,
                        highlightthickness=1)
        card.pack(fill='x', pady=3)
        inner = tk.Frame(card, bg=T.CARD)
        inner.pack(fill='x', padx=14, pady=10)

        top = tk.Frame(inner, bg=T.CARD)
        top.pack(fill='x')
        W.Badge(top, it.severity, it.severity).pack(side='left',
                                                    padx=(0, 8))
        tk.Label(top, text=it.title, bg=T.CARD, fg=T.TXT,
                 font=(T.FONT, 11, 'bold'), anchor='w').pack(side='left',
                                                            fill='x',
                                                            expand=True)
        tk.Label(top, text='影响 %d 处' % it.count, bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(side='right')

        if it.message:
            tk.Label(inner, text=it.message, bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), anchor='w', justify='left',
                     wraplength=900).pack(fill='x', pady=(6, 0))

        if it.columns:
            cols = '、'.join(str(c) for c in it.columns[:8])
            if len(it.columns) > 8:
                cols += ' 等 %d 列' % len(it.columns)
            tk.Label(inner, text='涉及列：%s' % cols, bg=T.CARD, fg=T.TXT3,
                     font=(T.FONT, 8), anchor='w').pack(fill='x', pady=(4, 0))

        if it.sample:
            s = '  '.join('「%s」' % str(v)[:24] for v in it.sample[:4])
            tk.Label(inner, text='样例：%s' % s, bg=T.CARD, fg=T.CYAN,
                     font=(T.FONT, 8), anchor='w', justify='left',
                     wraplength=900).pack(fill='x', pady=(4, 0))

        bot = tk.Frame(inner, bg=T.CARD)
        bot.pack(fill='x', pady=(8, 0))
        if it.suggestion:
            tk.Label(bot, text='建议：%s' % it.suggestion, bg=T.CARD,
                     fg=T.GREEN, font=(T.FONT, 9), anchor='w',
                     justify='left', wraplength=760).pack(side='left',
                                                          fill='x',
                                                          expand=True)
        if it.fix_op:
            ttk.Button(bot, text='去修复', style='TButton',
                       command=lambda i=it: self._fix(i)).pack(side='right')

    def _fix(self, issue):
        self.app.show('clean')
        self.app.after(120, lambda: self.app._centers['clean'].focus_issue(issue))
