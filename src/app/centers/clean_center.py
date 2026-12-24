# -*- coding: utf-8 -*-
"""
clean_center.py —— 数据清洗

左侧：推荐方案（可勾选）+ 手动操作
右侧：已执行记录 + 当前数据预览
"""

import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase


class CleanCenter(CenterBase):
    title = '数据清洗'
    subtitle = '每一步都看得见，改错了可以撤回'

    def _build(self):
        self._plan = []
        self._focus = None
        self.left, self.right = self.two_col(left_w=440)

    # ------------------------------------------------------------------

    def refresh(self, what=None):
        if not self.require_data():
            return
        if what == 'clean' and self._plan:
            self._render_log()
            return
        self._rebuild()

    def _rebuild(self):
        self.clear(self.left)
        self.clear(self.right)
        self._plan = []
        self.st.ensure_session()

        # ---- 左：方案 ----
        c = W.Card(self.left, title='推荐清洗方案',
                   subtitle='勾选要执行的步骤')
        c.pack(fill='x', pady=(0, 12))
        self.plan_box = tk.Frame(c.inner, bg=T.CARD)
        self.plan_box.pack(fill='x')

        # 主操作通栏一行，三个辅助按钮等宽平铺一行：卡片窄也不会把按钮裁掉
        box = tk.Frame(c.inner, bg=T.CARD)
        box.pack(fill='x', pady=(10, 0))
        self.btn_apply = ttk.Button(box, text='执行勾选的步骤',
                                    style='Accent.TButton',
                                    command=self._apply)
        self.btn_apply.pack(fill='x', pady=(0, 6))
        row = tk.Frame(box, bg=T.CARD)
        row.pack(fill='x')
        for i, (txt, cmd) in enumerate((
                ('全选', lambda: self._select(True)),
                ('全不选', lambda: self._select(False)),
                ('重新体检', self._redo_diagnose))):
            row.columnconfigure(i, weight=1, uniform='g')
            b = ttk.Button(row, text=txt, style='Ghost.TButton', command=cmd)
            b.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else 4, 0))

        self._build_plan()

        # 手动操作
        m = W.Card(self.left, title='手动清洗', subtitle='体检没覆盖到的')
        m.pack(fill='x')
        self._build_manual(m.inner)

        # ---- 右：记录 + 预览 ----
        lc = W.Card(self.right, title='处理记录',
                    subtitle='可撤回任意一步')
        lc.pack(fill='x', pady=(0, 12))
        self.log_box = tk.Frame(lc.inner, bg=T.CARD)
        self.log_box.pack(fill='x')
        self._render_log()

        pc = W.Card(self.right, title='当前数据',
                    subtitle=self._cur_sub())
        pc.pack(fill='both', expand=True)
        self.tbl = W.DataTable(pc.inner, columns=self.columns(), height=14)
        self.tbl.pack(fill='both', expand=True)
        self._render_table()

        # 底栏挂在 body 上，不跟着表格滚，窗口再矮也点得到
        btns = tk.Frame(self.foot, bg=T.BG)
        btns.pack(fill='x', pady=(12, 0))
        btns.after(0, lambda b=btns: self._polish_bar(b))
        ttk.Button(btns, text='导出清洗后的数据…', style='TButton',
                   command=self._export).pack(side='left')
        ttk.Button(btns, text='下一步：整理转换 →', style='Accent.TButton',
                   command=lambda: self.app.show('transform')).pack(
            side='right')

    def _cur_sub(self):
        t = self.table()
        return '%d 行 × %d 列' % (t.n_rows, t.n_cols) if t else ''

    # ------------------------------------------------------------------ 方案

    def _build_plan(self):
        box = getattr(self, 'plan_box', None)
        try:
            ok = box is not None and box.winfo_exists()
        except Exception:
            ok = False
        if not ok:                                   # 页面还没渲染出来
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        for w in box.winfo_children():
            w.destroy()
        self._plan = []
        sess = self.st.session
        if sess is None:
            tk.Label(box, text='还没有数据。先到「数据导入」读一个文件。',
                     bg=T.CARD, fg=T.TXT3, font=(T.FONT, 9),
                     anchor='w').pack(fill='x', pady=6)
            self._sa('btn_apply', state='disabled')
            return
        issues = self.st.issues
        if not issues:
            tk.Label(box,
                     text='还没有体检结果。点「重新体检」生成方案。',
                     bg=T.CARD, fg=T.TXT3, font=(T.FONT, 9),
                     anchor='w').pack(fill='x', pady=6)
            self._sa('btn_apply', state='disabled')
            return
        from core import clean
        try:
            plan = sess.recommended_plan(issues)
        except Exception as e:
            tk.Label(box, text='生成方案失败：%s' % e,
                     bg=T.CARD, fg=T.RED, font=(T.FONT, 9)).pack(anchor='w')
            return
        if not plan:
            tk.Label(box, text='没有可自动修复的问题',
                     bg=T.CARD, fg=T.GREEN, font=(T.FONT, 9)).pack(anchor='w')
            self._sa('btn_apply', state='disabled')
            return

        done_ops = set()
        for a in sess.log:
            done_ops.add((a.op, tuple(sorted((a.params.get('columns') or [])))))

        self._sa('btn_apply', state='normal')
        for op, params, why in plan:
            var = tk.BooleanVar(value=True)
            key = (op, tuple(sorted((params.get('columns') or []))))
            is_done = key in done_ops
            if is_done:
                var.set(False)
            item = tk.Frame(box, bg=T.CARD)
            item.pack(fill='x', pady=2)
            cb = ttk.Checkbutton(item, text='', variable=var,
                                 style='TCheckbutton')
            cb.pack(side='left')
            txt = tk.Frame(item, bg=T.CARD)
            txt.pack(side='left', fill='x', expand=True, padx=(4, 0))
            from core import clean as C
            title = C._OP_TITLES.get(op, op)
            tk.Label(txt, text=title, bg=T.CARD,
                     fg=T.TXT3 if is_done else T.TXT,
                     font=(T.FONT, 10), anchor='w').pack(fill='x')
            sub = why
            cols = params.get('columns')
            if cols:
                s = '、'.join(str(x) for x in cols[:4])
                if len(cols) > 4:
                    s += ' 等 %d 列' % len(cols)
                sub += '　｜　' + s
            tk.Label(txt, text=sub, bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8),
                     anchor='w', justify='left', wraplength=360).pack(fill='x')
            if is_done:
                W.Badge(txt, '已执行', 'ok').pack(anchor='w', pady=(2, 0))
            self._plan.append((var, op, params))

    def _select(self, on):
        for var, _, _ in self._plan:
            var.set(on)

    def _redo_diagnose(self):
        from core import clean
        try:
            sess = self.st.session
            if sess is None:
                self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
                return
            self.st.issues = clean.diagnose(sess.original)
            self._rebuild()
            self.app.say('已重新体检：%d 个问题' % len(self.st.issues), 'info')
        except Exception as e:
            self._err(e)

    def _apply(self):
        picks = [(op, params) for var, op, params in self._plan if var.get()]
        if not picks:
            self.app.say('没有勾选任何步骤', 'warn')
            return
        sess = self.st.session
        if sess is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        sess.snapshot()

        def job():
            return sess.apply_all(picks)

        def done(acts):
            self._plan = []
            self._render_log()
            self._render_table()
            self.app.say('执行了 %d 步清洗' % len(acts), 'ok')
            self.st.notify('clean')

        self.run_bg(job, done, self._err, text='正在清洗…')

    # ------------------------------------------------------------------ 手动

    def _build_manual(self, parent):
        self.man_cols = W.MultiColumnPicker(parent, '选择列（可多选）')
        self.man_cols.set_values(self.columns())
        self.man_cols.pack(fill='x', pady=(0, 8))

        ops = [
            ('trim_whitespace', '去掉首尾空格'),
            ('remove_invisible', '去掉不可见字符'),
            ('fullwidth_to_halfwidth', '全角转半角'),
            ('remove_newline', '去掉换行'),
            ('unify_case', '统一大小写'),
        ]
        g = tk.Frame(parent, bg=T.CARD)
        g.pack(fill='x')
        for i, (op, label) in enumerate(ops):
            ttk.Button(g, text=label, style='TButton',
                       command=lambda o=op: self._manual(o)).grid(
                row=i // 2, column=i % 2, sticky='ew', padx=3, pady=3)
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)

        # 缺失值填充
        f = tk.Frame(parent, bg=T.CARD)
        f.pack(fill='x', pady=(10, 0))
        tk.Label(f, text='缺失值填充', bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(anchor='w', pady=(0, 4))
        r = tk.Frame(f, bg=T.CARD)
        r.pack(fill='x')
        self.fill_method = tk.StringVar(value='constant')
        cb = ttk.Combobox(r, textvariable=self.fill_method, width=10,
                          state='readonly',
                          values=['constant', 'mean', 'median', 'mode',
                                  'forward', 'empty'])
        cb.pack(side='left')
        self.fill_value = ttk.Entry(r, width=12)
        self.fill_value.pack(side='left', padx=6)
        self.fill_value.insert(0, '未知')
        ttk.Button(r, text='填充', style='TButton',
                   command=self._fill).pack(side='left')

        # 去重
        d = tk.Frame(parent, bg=T.CARD)
        d.pack(fill='x', pady=(10, 0))
        tk.Label(d, text='去重', bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(anchor='w', pady=(0, 4))
        r2 = tk.Frame(d, bg=T.CARD)
        r2.pack(fill='x')
        self.dup_keep = tk.StringVar(value='first')
        ttk.Combobox(r2, textvariable=self.dup_keep, width=10,
                     state='readonly',
                     values=['first', 'last']).pack(side='left')
        ttk.Button(r2, text='按所选列去重', style='TButton',
                   command=self._dedupe).pack(side='left', padx=6)
        ttk.Button(r2, text='整行去重', style='Ghost.TButton',
                   command=lambda: self._dedupe(all_rows=True)).pack(
            side='left')

    def _manual(self, op):
        # 选择器还没建（没数据 / 面板未展开）时不要炸，直接当没选列
        picker = getattr(self, 'man_cols', None)
        cols = picker.get() if picker is not None else None
        if not cols:
            cols = None
        sess = self.st.session
        if sess is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        # 依赖列的打开操作先给出明确指引，不要让后台线程抛 TypeError
        if op in ('split_column', 'replace_values', 'sort_rows') and not cols:
            self.app.say('「%s」需要先在「选择列」里勾选 1 列' % op, 'warn')
            return
        if op == 'merge_columns' and (not cols or len(cols) < 2):
            self.app.say('「合并列」需要先在「选择列」里勾选至少 2 列', 'warn')
            return

        def job():
            return sess.apply(op, columns=cols)

        def done(act):
            self._render_log()
            self._render_table()
            self.app.say('%s：%s' % (act.title, act.detail or '完成'), 'ok')
            self.st.notify('clean')

        self.run_bg(job, done, self._err, text='正在处理…')

    def _fill(self):
        picker = getattr(self, 'man_cols', None)
        cols = (picker.get() if picker is not None else None) or None
        m = self.fill_method.get() if getattr(self, 'fill_method', None) else 'constant'
        v = self.fill_value.get() if getattr(self, 'fill_value', None) else ''
        sess = self.st.session
        if sess is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return

        def job():
            if m == 'constant':
                return sess.apply('fill_missing', columns=cols,
                                  method='constant', value=v)
            return sess.apply('fill_missing', columns=cols, method=m)

        def done(act):
            self._render_log()
            self._render_table()
            self.app.say('填充完成：%s' % (act.detail or ''), 'ok')
            self.st.notify('clean')

        self.run_bg(job, done, self._err, text='正在填充…')

    def _dedupe(self, all_rows=False):
        picker = getattr(self, 'man_cols', None)
        cols = None if all_rows else ((picker.get() if picker is not None else None)
                                      or None)
        if not all_rows and not cols:
            self.app.say('先在上面勾选用于判断重复的列', 'warn')
            return
        sess = self.st.session
        if sess is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        keep = self.dup_keep.get() if getattr(self, 'dup_keep', None) else 'first'

        def job():
            return sess.apply('drop_duplicates', columns=cols, keep=keep)

        def done(act):
            self._render_log()
            self._render_table()
            self.app.say('去重：%s' % (act.detail or ''), 'ok')
            self.st.notify('clean')

        self.run_bg(job, done, self._err, text='正在去重…')

    # ------------------------------------------------------------------ 记录

    def _render_log(self):
        for w in self.log_box.winfo_children():
            w.destroy()
        sess = self.st.session
        if sess is None or not sess.log:
            tk.Label(self.log_box, text='还没有执行任何清洗',
                     bg=T.CARD, fg=T.TXT3, font=(T.FONT, 9)).pack(anchor='w')
            return
        for i, a in enumerate(sess.log, 1):
            row = tk.Frame(self.log_box, bg=T.CARD)
            row.pack(fill='x', pady=1)
            tk.Label(row, text='%02d' % i, bg=T.CARD, fg=T.TXT3,
                     font=(T.MONO, 8), width=3).pack(side='left')
            tk.Label(row, text=a.title, bg=T.CARD, fg=T.TXT,
                     font=(T.FONT, 9), anchor='w').pack(side='left')
            det = a.detail or ''
            if a.rows_before != a.rows_after:
                det += '　%d → %d 行' % (a.rows_before, a.rows_after)
            tk.Label(row, text=det, bg=T.CARD, fg=T.TXT2, font=(T.FONT, 8),
                     anchor='w').pack(side='left', padx=(8, 0),
                                      fill='x', expand=True)
        tail = tk.Frame(self.log_box, bg=T.CARD)
        tail.pack(fill='x', pady=(8, 0))
        ttk.Button(tail, text='全部撤回', style='Danger.TButton',
                   command=self._rollback_all).pack(side='left')

    def _rollback_all(self):
        sess = self.st.session
        if sess is None:
            return
        sess.reset()
        self._plan = []
        self._rebuild()
        self.app.say('已恢复到清洗前的状态', 'ok')
        self.st.notify('clean')

    def _render_table(self):
        t = self.table()
        if t is None:
            return
        self.tbl.set_columns(list(t.header))
        self.tbl.set_rows([list(r) for r in t.rows[:300]], max_rows=300)

    # ------------------------------------------------------------------ 外部

    def focus_issue(self, issue):
        """从体检中心跳过来：高亮对应步骤。"""
        for var, op, params in self._plan:
            if op == issue.fix_op:
                var.set(True)
        self.app.say('已定位到「%s」对应的清洗步骤' % issue.title, 'info')

    def _export(self):
        t = self.table()
        if t is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        p = W.ask_save(self.app, '清洗结果.xlsx')
        if not p:
            return
        from core import io_read
        try:
            io_read.write_table(t, p) if hasattr(io_read, 'write_table') else None
        except Exception:
            pass
        try:
            _write_table(t, p)
            self.app.say('已导出：%s' % p, 'ok')
        except Exception as e:
            self._err(e)


def _write_table(table, path):
    """把 Table 写成 xlsx 或 csv。"""
    import os
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.csv', '.txt', '.tsv'):
        import csv
        sep = '\t' if ext == '.tsv' else ','
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=sep)
            w.writerow(list(table.header))
            for r in table.rows:
                w.writerow(['' if v is None else v for v in r])
        return
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = (table.name or '数据')[:31]
    ws.append(list(table.header))
    for r in table.rows:
        ws.append(['' if v is None else v for v in r])
    for c in range(1, len(table.header) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color='FFFFFF', size=10)
        cell.fill = PatternFill('solid', fgColor='2F5597')
        cell.alignment = Alignment(horizontal='center', vertical='center')
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = 18
    ws.freeze_panes = 'A2'
    wb.save(path)
