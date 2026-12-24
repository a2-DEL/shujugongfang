# -*- coding: utf-8 -*-
"""
import_center.py —— 数据导入
"""

import os
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase


class ImportCenter(CenterBase):
    title = '数据导入'
    subtitle = '选择文件 → 自动识别格式与表 → 预览确认'

    def _build(self):
        # 上半：选择区
        pick = W.Card(self.body, title='选择数据文件')
        pick.pack(fill='x', pady=(0, 14))

        row = tk.Frame(pick.inner, bg=T.CARD)
        row.pack(fill='x')
        # 先摆固定宽度的按钮、再让输入框吃掉剩余宽度，窄窗口也不会把按钮挤出去
        ttk.Button(row, text='清空', style='Ghost.TButton',
                   command=self._reset).pack(side='right')
        ttk.Button(row, text='浏览…', style='Accent.TButton',
                   command=self._pick).pack(side='right', padx=(0, 8))
        self.path_var = tk.StringVar(value='未选择文件')
        ttk.Entry(row, textvariable=self.path_var,
                  state='readonly').pack(side='left', fill='x', expand=True)

        tips = tk.Frame(pick.inner, bg=T.CARD)
        tips.pack(fill='x', pady=(10, 0))
        for txt, col in (('Excel', T.GREEN), ('CSV / TXT', T.GREEN),
                         ('Word 表格', T.CYAN), ('PDF 表格', T.CYAN),
                         ('JSON', T.TXT2), ('DBF', T.TXT2)):
            tk.Label(tips, text=txt, bg=T.CARD, fg=col,
                     font=(T.FONT, 8), padx=8, pady=2).pack(side='left',
                                                           padx=(0, 4))

        # 下半：表选择 + 预览
        self.lower = tk.Frame(self.body, bg=T.BG)
        self.lower.pack(fill='both', expand=True)

        self._show_empty()

    # ------------------------------------------------------------------

    def _show_empty(self):
        self.clear(self.lower)
        W.EmptyState(self.lower, icon='▤', title='还没有读入数据',
                     hint='支持 Excel / CSV / Word 表格 / PDF 表格 / JSON / DBF\n'
                          '直接点「浏览…」选文件即可，不需要先打开软件',
                     action=self._pick, action_text='选择文件').pack(
            fill='both', expand=True)

    def refresh(self, what=None):
        if not self.st.has_data():
            self._show_empty()
            return
        self._show_loaded()

    def _pick(self):
        p = W.ask_open(self.app)
        if not p:
            return
        self._load(p)

    def _load(self, path):
        self.path_var.set(path)
        self.clear(self.lower)
        box = W.Card(self.lower, title='正在读取', subtitle=os.path.basename(path))
        box.pack(fill='x')
        msg = tk.Label(box.inner, text='读取中，大文件可能要几秒…',
                       bg=T.CARD, fg=T.TXT2, font=(T.FONT, 10))
        msg.pack(anchor='w')
        pb = ttk.Progressbar(box.inner, mode='indeterminate', length=300)
        pb.pack(anchor='w', pady=(8, 0))
        pb.start(14)

        from core import io_read

        def job():
            tables, label = io_read.read_file(path)
            return tables, label

        def done(res):
            tables, label = res
            tables = [t for t in tables if t.n_rows > 0 and t.n_cols > 0]
            if not tables:
                raise ValueError('文件里没有找到有内容的表格')
            self.st.set_tables(path, tables)
            self.app.say('读入 %d 个表（%s）' % (len(tables), label), 'ok')

        def err(e, tb=None):
            self.clear(self.lower)
            W.EmptyState(self.lower, icon='✕', title='读取失败',
                         hint=str(e),
                         action=self._pick, action_text='换个文件').pack(
                fill='both', expand=True)
            self.app.say('读取失败：%s' % e, 'bad')
            if tb:
                print(tb)

        self.run_bg(job, done, err, text='正在读取文件…')

    def _reset(self):
        self.st.reset()
        self.path_var.set('未选择文件')
        self._show_empty()

    # ------------------------------------------------------------------

    def _show_loaded(self):
        self.clear(self.lower)
        tables = self.st.tables
        cur = self.st.table

        # 左：表列表
        left, right = self.two_col(left_w=280)
        lc = W.Card(left, title='数据表', subtitle='%d 个' % len(tables))
        lc.pack(fill='both', expand=True)
        self._tbl_btns = {}
        for t in tables:
            on = (t is cur)
            b = tk.Frame(lc.inner, bg=T.CARD_HI if on else T.CARD,
                         cursor='hand2')
            b.pack(fill='x', pady=2)
            inner = tk.Frame(b, bg=b['bg'])
            inner.pack(fill='x', padx=10, pady=8)
            tk.Label(inner, text=t.name, bg=b['bg'],
                     fg=T.TXT if on else T.TXT2,
                     font=(T.FONT, 10, 'bold' if on else 'normal'),
                     anchor='w').pack(fill='x')
            tk.Label(inner, text='%d 行 × %d 列' % (t.n_rows, t.n_cols),
                     bg=b['bg'], fg=T.TXT3, font=(T.FONT, 8),
                     anchor='w').pack(fill='x')
            b.bind('<Button-1>', lambda e, tt=t: self._switch(tt))
            for w in inner.winfo_children():
                w.bind('<Button-1>', lambda e, tt=t: self._switch(tt))
            self._tbl_btns[id(t)] = b

        # 右：预览
        rc = W.Card(right, title='数据预览',
                    subtitle='前 200 行 · %d 列' % cur.n_cols)
        rc.pack(fill='both', expand=True)
        self.tbl = W.DataTable(rc.inner, columns=list(cur.header), height=18)
        self.tbl.pack(fill='both', expand=True)
        self._fill_preview()

        # 字段类型
        fc = W.Card(right, title='字段识别', subtitle='自动判断，可用于后续分析')
        fc.pack(fill='x', pady=(12, 0))
        self.field_box = tk.Frame(fc.inner, bg=T.CARD)
        self.field_box.pack(fill='x')
        self._fill_fields()

        btns = tk.Frame(self.lower, bg=T.BG)
        btns.pack(fill='x', pady=(12, 0))
        btns.after(0, lambda b=btns: self._polish_bar(b))
        ttk.Button(btns, text='下一步：数据体检 →', style='Accent.TButton',
                   command=lambda: self.app.show('diagnose')).pack(side='right')

    def _switch(self, t):
        self.st.set_table(t)
        self.app.say('切换到表：%s' % t.name, 'info')

    def _fill_preview(self):
        cur = self.st.table
        rows = [list(r) for r in cur.rows[:200]]
        self.tbl.set_columns(list(cur.header))
        self.tbl.set_rows(rows, max_rows=200)

    def _fill_fields(self):
        for w in self.field_box.winfo_children():
            w.destroy()
        cur = self.st.table
        from core import classify
        try:
            cols = classify.build_columns(cur)
        except Exception as e:
            tk.Label(self.field_box, text='字段识别失败：%s' % e,
                     bg=T.CARD, fg=T.RED, font=(T.FONT, 9)).pack(anchor='w')
            return
        role_cn = {'metric': '数值', 'numeric': '数值', 'dim': '分类',
                   'text': '文本', 'time': '时间', 'date': '日期',
                   'id': '编号', 'bool': '是/否', 'empty': '空列'}
        role_col = {'metric': T.ACCENT, 'numeric': T.ACCENT, 'dim': T.CYAN,
                    'text': T.TXT2, 'time': T.GOLD, 'date': T.GOLD,
                    'id': T.VIOLET, 'bool': T.GOLD, 'empty': T.RED}
        wrap = tk.Frame(self.field_box, bg=T.CARD)
        wrap.pack(fill='x')
        for i, c in enumerate(cols):
            cell = tk.Frame(wrap, bg=T.CARD)
            cell.grid(row=i // 3, column=i % 3, sticky='w', padx=(0, 18),
                      pady=3)
            tk.Label(cell, text=c.name, bg=T.CARD, fg=T.TXT,
                     font=(T.FONT, 9), anchor='w').pack(side='left')
            tk.Label(cell, text=role_cn.get(c.role, c.role), bg=T.CARD,
                     fg=role_col.get(c.role, T.TXT3),
                     font=(T.FONT, 8, 'bold')).pack(side='left', padx=(6, 0))
            tk.Label(cell, text='%d 唯一' % getattr(c, 'uniques', 0),
                     bg=T.CARD, fg=T.TXT3,
                     font=(T.FONT, 8)).pack(side='left', padx=(6, 0))
        wrap.columnconfigure(0, weight=1)
