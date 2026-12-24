# -*- coding: utf-8 -*-
"""
widgets.py —— 可复用界面组件

所有组件都是 tk.Frame 的子类，构造时传入 parent，
自己负责布局与配色，不依赖外部样式设置。
"""

import tkinter as tk
from tkinter import ttk

from . import theme as T


# --------------------------------------------------------------------------
# 基础容器
# --------------------------------------------------------------------------

class Card(tk.Frame):
    """圆角感卡片容器（tkinter 没有真圆角，用高光边模拟）。"""

    def __init__(self, parent, title=None, subtitle=None, pad=14, **kw):
        super().__init__(parent, bg=T.CARD, highlightbackground=T.LINE,
                         highlightthickness=1, bd=0, **kw)
        self.inner = tk.Frame(self, bg=T.CARD)
        self.inner.pack(fill='both', expand=True, padx=pad, pady=pad)
        if title:
            h = tk.Frame(self.inner, bg=T.CARD)
            h.pack(fill='x', pady=(0, 8))
            tk.Frame(h, bg=T.ACCENT, width=3, height=16).pack(
                side='left', padx=(0, 8))
            tk.Label(h, text=title, bg=T.CARD, fg=T.TXT,
                     font=(T.FONT, 11, 'bold')).pack(side='left')
            if subtitle:
                tk.Label(h, text=subtitle, bg=T.CARD, fg=T.TXT3,
                         font=(T.FONT, 9)).pack(side='right')


class ScrollFrame(tk.Frame):
    """可滚动的容器。内容放 self.body。

    滚动条按需显示：内容比可视区矮时不占位置。
    """

    def __init__(self, parent, bg=None, auto_scroll=True, **kw):
        bg = bg or T.BG
        super().__init__(parent, bg=bg, **kw)
        self._auto = auto_scroll
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self._sb = ttk.Scrollbar(self, orient='vertical',
                                 command=self._canvas.yview)
        self.body = tk.Frame(self._canvas, bg=bg)
        self._win = self._canvas.create_window((0, 0), window=self.body,
                                               anchor='nw')
        self._canvas.configure(yscrollcommand=self._sb.set)
        self._canvas.pack(side='left', fill='both', expand=True)
        self._sb_shown = False

        self.body.bind('<Configure>', self._on_body)
        self._canvas.bind('<Configure>', self._on_canvas)
        for w in (self._canvas, self.body):
            w.bind('<MouseWheel>', self._wheel)
            w.bind('<Button-4>', self._wheel)
            w.bind('<Button-5>', self._wheel)

    def _on_body(self, _=None):
        try:
            self._canvas.configure(scrollregion=self._canvas.bbox('all'))
        except Exception:
            pass
        if not self._auto:
            return
        need = self.body.winfo_reqheight() > self._canvas.winfo_height() + 2
        if need and not self._sb_shown:
            self._sb.pack(side='right', fill='y')
            self._sb_shown = True
        elif not need and self._sb_shown:
            self._sb.pack_forget()
            self._sb_shown = False

    def _on_canvas(self, e):
        # 只同步宽度，这一步很快；滚动范围与滚动条显隐放到 resync 里做。
        # 拖动窗口时每帧都重算 bbox 会让整页跟着反复重排，残影和卡顿都来自这里。
        try:
            self._canvas.itemconfigure(self._win, width=max(e.width, 1))
        except Exception:
            pass

    def resync(self):
        """窗口缩放后重新对齐宽度与滚动范围。"""
        try:
            self._canvas.itemconfigure(self._win,
                                       width=max(self._canvas.winfo_width(), 1))
            self._on_body()
        except Exception:
            pass

    def _wheel(self, e):
        if e.num == 4:
            d = -1
        elif e.num == 5:
            d = 1
        else:
            d = -1 if e.delta > 0 else 1
        self._canvas.yview_scroll(d, 'units')

    def bind_wheel(self, widget):
        widget.bind('<MouseWheel>', self._wheel)
        widget.bind('<Button-4>', self._wheel)
        widget.bind('<Button-5>', self._wheel)


# --------------------------------------------------------------------------
# 展示型组件
# --------------------------------------------------------------------------

class KPI(tk.Frame):
    """指标卡：标题 + 大数字 + 副文本。"""

    def __init__(self, parent, label, value='—', sub='', color=T.TXT, **kw):
        super().__init__(parent, bg=T.CARD, highlightbackground=T.LINE,
                         highlightthickness=1, bd=0, **kw)
        pad = tk.Frame(self, bg=T.CARD)
        pad.pack(fill='both', expand=True, padx=12, pady=10)
        self.lbl = tk.Label(pad, text=label, bg=T.CARD, fg=T.TXT2,
                            font=(T.FONT, 9), anchor='w')
        self.lbl.pack(fill='x')
        self.val = tk.Label(pad, text=value, bg=T.CARD, fg=color,
                            font=(T.FONT, 18, 'bold'), anchor='w')
        self.val.pack(fill='x', pady=(3, 0))
        self.sub = tk.Label(pad, text=sub, bg=T.CARD, fg=T.TXT3,
                            font=(T.FONT, 8), anchor='w')
        self.sub.pack(fill='x')

    def set(self, value, sub=None):
        self.val.configure(text=value)
        if sub is not None:
            self.sub.configure(text=sub)


class WrapLabel(tk.Label):
    """宽度自适应换行的标签。文字再长也不会撑破卡片。"""

    def __init__(self, parent, **kw):
        kw.setdefault('justify', 'left')
        kw.setdefault('anchor', 'w')
        super().__init__(parent, **kw)
        self._wrap_w = 0
        self.bind('<Configure>', self._on_cfg)

    def _on_cfg(self, e):
        w = max(160, e.width - 6)
        if abs(w - self._wrap_w) > 6:
            self._wrap_w = w
            self.configure(wraplength=w)


class NoteBox(tk.Text):
    """固定高度、按宽度自动换行的只读说明框。

    比 Label 稳：不会因为文字太长把父容器撑破，也不会挤压下面的表格。
    """

    def __init__(self, parent, height=6, **kw):
        kw.setdefault('bg', T.CARD)
        kw.setdefault('fg', T.TXT2)
        kw.setdefault('font', (T.FONT, 9))
        kw.setdefault('wrap', 'char')
        kw.setdefault('width', 1)
        kw.setdefault('padx', 2)
        kw.setdefault('pady', 2)
        kw.setdefault('relief', 'flat')
        kw.setdefault('highlightthickness', 0)
        kw.setdefault('bd', 0)
        kw.setdefault('cursor', 'arrow')
        super().__init__(parent, height=height, **kw)
        self.configure(state='disabled')
        for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.bind(seq, self._wheel)

    def _wheel(self, e):
        num = getattr(e, 'num', None)
        if num == 4:
            d = -1
        elif num == 5:
            d = 1
        else:
            delta = getattr(e, 'delta', 0)
            d = -1 if delta > 0 else 1
        self.yview_scroll(d, 'units')
        return 'break'

    def set_text(self, text):
        self.configure(state='normal')
        self.delete('1.0', 'end')
        if text:
            self.insert('1.0', text)
        self.configure(state='disabled')
        self.yview_moveto(0)

    def set_height(self, lines):
        self.configure(height=max(2, min(14, lines)))


class Badge(tk.Label):
    """小标签。"""

    COLORS = {
        '高': (T.RED, '#3a1f28'),
        '中': (T.GOLD, '#3a2f14'),
        '低': (T.TXT2, T.PANEL),
        'ok': (T.GREEN, '#163026'),
        'warn': (T.GOLD, '#3a2f14'),
        'bad': (T.RED, '#3a1f28'),
        'info': (T.CYAN, '#12303a'),
        'muted': (T.TXT3, T.PANEL),
    }

    def __init__(self, parent, text, kind='muted', **kw):
        fg, bg = self.COLORS.get(kind, self.COLORS['muted'])
        super().__init__(parent, text=text, bg=bg, fg=fg,
                         font=(T.FONT, 8, 'bold'), padx=7, pady=2, **kw)


class EmptyState(tk.Frame):
    """空态提示：图标 + 主副文案 + 可选按钮。"""

    def __init__(self, parent, icon='◍', title='还没有数据',
                 hint='', action=None, action_text='', **kw):
        super().__init__(parent, bg=T.BG, **kw)
        box = tk.Frame(self, bg=T.BG)
        box.place(relx=0.5, rely=0.45, anchor='center')
        tk.Label(box, text=icon, bg=T.BG, fg=T.TXT3,
                 font=(T.FONT, 34)).pack()
        tk.Label(box, text=title, bg=T.BG, fg=T.TXT,
                 font=(T.FONT, 13, 'bold')).pack(pady=(8, 4))
        if hint:
            tk.Label(box, text=hint, bg=T.BG, fg=T.TXT2,
                     font=(T.FONT, 10), justify='center').pack(pady=(0, 14))
        if action and action_text:
            ttk.Button(box, text=action_text, style='Accent.TButton',
                       command=action).pack()


class DataTable(ttk.Treeview):
    """带滚动条、自动列宽、隔行底色的表格。

    用法：
        t = DataTable(parent, columns=['a','b'])
        t.set_rows(rows)
    """

    def __init__(self, parent, columns=None, height=12, stretch=True,
                 max_col_width=340, **kw):
        self._frame = tk.Frame(parent, bg=T.CARD)
        super().__init__(self._frame, columns=columns or [], show='headings',
                         height=height, selectmode='browse', **kw)
        self._max_w = max_col_width
        self._stretch = stretch
        ysb = ttk.Scrollbar(self._frame, orient='vertical', command=self.yview)
        xsb = ttk.Scrollbar(self._frame, orient='horizontal', command=self.xview)
        self.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        ttk.Treeview.grid(self, row=0, column=0, sticky='nsew')
        ysb.grid(row=0, column=1, sticky='ns')
        xsb.grid(row=1, column=0, sticky='ew')
        self._frame.rowconfigure(0, weight=1)
        self._frame.columnconfigure(0, weight=1)
        self._cols = list(columns or [])
        self._set_headings()
        T.style_treeview_rows(self)

    def pack(self, **kw):
        self._frame.pack(**kw)

    def grid(self, **kw):
        self._frame.grid(**kw)

    def place(self, **kw):
        self._frame.place(**kw)

    def _set_headings(self):
        for c in self._cols:
            self.heading(c, text=str(c), anchor='w')
            self.column(c, anchor='w', width=110, stretch=self._stretch)

    def set_columns(self, columns):
        self._cols = list(columns)
        self.configure(columns=self._cols)
        for c in self._cols:
            self.heading(c, text=str(c), anchor='w')
            self.column(c, anchor='w', width=110, stretch=self._stretch)

    def set_rows(self, rows, tags=None, auto_width=True, max_rows=2000):
        """rows: list of list。tags: {行号: tag}。"""
        self.delete(*self.get_children())
        n = min(len(rows), max_rows)
        for i in range(n):
            vals = [self._fmt(v) for v in rows[i]]
            tag = (tags or {}).get(i, 'even' if i % 2 == 0 else 'odd')
            self.insert('', 'end', values=vals, tags=(tag,))
        if auto_width:
            self._autofit(rows[:n])
        return n

    def _fmt(self, v):
        if v is None:
            return ''
        if isinstance(v, float):
            if v == int(v) and abs(v) < 1e15:
                return str(int(v))
            return ('%.4f' % v).rstrip('0').rstrip('.')
        s = str(v)
        # 单元格里带换行/制表会撑破行高、显示成乱码，统一压成空格
        if '\n' in s or '\r' in s or '\t' in s:
            s = s.replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
            while '  ' in s:
                s = s.replace('  ', ' ')
            s = s.strip()
        return s if len(s) <= 120 else s[:118] + '…'

    def _autofit(self, rows):
        """按内容算列宽（按字符数估算，中文算 2）。"""
        for ci, c in enumerate(self._cols):
            w = len(str(c)) * 2
            for r in rows[:200]:
                if ci < len(r):
                    s = str(r[ci]) if r[ci] is not None else ''
                    w = max(w, _disp_len(s))
            self.column(c, width=min(max(64, int(w * 8.5)), self._max_w))

    def clear(self):
        self.delete(*self.get_children())


def _disp_len(s):
    n = 0
    for ch in str(s):
        n += 2 if ord(ch) > 127 else 1
    return n


# --------------------------------------------------------------------------
# 交互型组件
# --------------------------------------------------------------------------

class ColumnPicker(tk.Frame):
    """列选择下拉。带标签。"""

    def __init__(self, parent, label, values=None, width=18,
                 on_change=None, **kw):
        super().__init__(parent, bg=T.BG, **kw)
        tk.Label(self, text=label, bg=T.BG, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(side='left', padx=(0, 6))
        self.var = tk.StringVar()
        self.cb = ttk.Combobox(self, textvariable=self.var, values=values or [],
                               width=width, state='readonly')
        self.cb.pack(side='left')
        self._on_change = on_change
        if on_change:
            self.cb.bind('<<ComboboxSelected>>',
                         lambda e: on_change(self.var.get()))

    def set_values(self, values, keep=True):
        cur = self.var.get()
        self.cb.configure(values=list(values))
        if keep and cur in values:
            self.var.set(cur)
        elif values:
            self.var.set(values[0])
        else:
            self.var.set('')

    def get(self):
        return self.var.get()

    def set(self, v):
        self.var.set(v)


class MultiColumnPicker(tk.Frame):
    """多列勾选。"""

    def __init__(self, parent, label, values=None, **kw):
        super().__init__(parent, bg=T.BG, **kw)
        tk.Label(self, text=label, bg=T.BG, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(anchor='w', pady=(0, 4))
        self.box = tk.Frame(self, bg=T.CARD, highlightbackground=T.LINE,
                            highlightthickness=1)
        self.box.pack(fill='both', expand=True)
        self._vars = {}
        self._scroll = None
        self.set_values(values or [])

    def set_values(self, values):
        for w in self.box.winfo_children():
            w.destroy()
        self._vars.clear()
        for v in values:
            var = tk.BooleanVar(value=False)
            self._vars[v] = var
            ttk.Checkbutton(self.box, text=str(v), variable=var,
                            style='TCheckbutton').pack(anchor='w', padx=8, pady=1)

    def get(self):
        return [k for k, v in self._vars.items() if v.get()]

    def set(self, values):
        for k, v in self._vars.items():
            v.set(k in (values or []))

    def select_all(self):
        for v in self._vars.values():
            v.set(True)

    def clear(self):
        for v in self._vars.values():
            v.set(False)


class SectionTitle(tk.Frame):
    """区块标题：竖条 + 文字 + 说明。"""

    def __init__(self, parent, title, hint='', bg=None, **kw):
        bg = bg or T.BG
        super().__init__(parent, bg=bg, **kw)
        tk.Frame(self, bg=T.ACCENT, width=3, height=16).pack(
            side='left', padx=(0, 8))
        self.lbl = tk.Label(self, text=title, bg=bg, fg=T.TXT,
                            font=(T.FONT, 12, 'bold'))
        self.lbl.pack(side='left')
        if hint:
            tk.Label(self, text=hint, bg=bg, fg=T.TXT3,
                     font=(T.FONT, 9)).pack(side='left', padx=(10, 0))

    def set(self, text):
        self.lbl.configure(text=text)


class Toast:
    """右下角浮动提示。"""

    def __init__(self, root):
        self.root = root
        self._win = None

    def show(self, text, kind='info', ms=2600):
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:
                pass
        fg, bg = {
            'info': (T.TXT, '#16233a'),
            'ok': (T.GREEN, '#143024'),
            'warn': (T.GOLD, '#3a2f14'),
            'bad': (T.RED, '#3a1f28'),
        }.get(kind, (T.TXT, '#16233a'))
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes('-topmost', True)
        f = tk.Frame(w, bg=bg, highlightbackground=fg, highlightthickness=1)
        f.pack(fill='both', expand=True)
        tk.Label(f, text=text, bg=bg, fg=fg, font=(T.FONT, 10),
                 padx=16, pady=10, justify='left').pack()
        w.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        ww, wh = w.winfo_width(), w.winfo_height()
        w.geometry('+%d+%d' % (sw - ww - 24, sh - wh - 64))
        self._win = w
        self.root.after(ms, lambda: self._close(w))

    @staticmethod
    def _close(w):
        try:
            w.destroy()
        except Exception:
            pass


class Busy:
    """忙碌指示：遮罩 + 文案 + 进度条。"""

    def __init__(self, parent, text='正在处理…'):
        self.parent = parent
        self.text = text
        self._win = None

    def __enter__(self):
        self._win = tk.Toplevel(self.parent)
        self._win.overrideredirect(True)
        self._win.attributes('-topmost', True)
        self._win.configure(bg=T.CARD)
        f = tk.Frame(self._win, bg=T.CARD, highlightbackground=T.ACCENT,
                     highlightthickness=1)
        f.pack(fill='both', expand=True)
        tk.Label(f, text=self.text, bg=T.CARD, fg=T.TXT,
                 font=(T.FONT, 11, 'bold'), padx=26, pady=(18, 8)).pack()
        self._pb = ttk.Progressbar(f, mode='indeterminate', length=220)
        self._pb.pack(padx=26, pady=(0, 18))
        self._pb.start(14)
        self._center()
        self._win.update_idletasks()
        return self

    def _center(self):
        p = self.parent
        try:
            x = p.winfo_rootx() + p.winfo_width() // 2 - 130
            y = p.winfo_rooty() + p.winfo_height() // 2 - 50
        except Exception:
            x, y = 500, 300
        self._win.geometry('+0+0')
        self._win.update_idletasks()
        ww, wh = self._win.winfo_width(), self._win.winfo_height()
        self._win.geometry('+%d+%d' % (max(0, x), max(0, y)))

    def set_text(self, text):
        self.text = text

    def __exit__(self, *a):
        if self._win is not None:
            try:
                self._pb.stop()
                self._win.destroy()
            except Exception:
                pass
            self._win = None
        return False


def ask_save(parent, default_name='结果.xlsx', exts=(('Excel 文件', '*.xlsx'),
                                                 ('CSV 文件', '*.csv'),
                                                 ('所有文件', '*.*'))):
    from tkinter import filedialog
    return filedialog.asksaveasfilename(parent=parent, title='保存到',
                                        initialfile=default_name,
                                        defaultextension=exts[0][1],
                                        filetypes=list(exts))


def ask_open(parent, title='选择文件', exts=None):
    from tkinter import filedialog
    if exts is None:
        exts = [('数据文件', '*.xlsx *.xls *.csv *.tsv *.txt *.json *.dbf'),
                ('Excel', '*.xlsx *.xls'), ('CSV', '*.csv *.tsv'),
                ('所有文件', '*.*')]
    return filedialog.askopenfilename(parent=parent, title=title,
                                     filetypes=exts)
