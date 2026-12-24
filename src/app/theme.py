# -*- coding: utf-8 -*-
"""
theme.py —— 界面配色与 ttk 样式

配色与数据大屏保持一致（深色），这样从软件切到大屏不会割裂。
"""

import tkinter as tk
from tkinter import ttk

# --------------------------------------------------------------------------
# 调色板
# --------------------------------------------------------------------------

BG = '#0f1420'            # 窗口底色
PANEL = '#161d2e'         # 侧栏 / 面板
CARD = '#1c2538'          # 卡片
CARD_HI = '#243049'       # 卡片悬停
LINE = '#2a3550'          # 分隔线
ACCENT = '#4aa3ff'        # 主强调
ACCENT_HI = '#6bb6ff'
CYAN = '#3fe0ff'
GOLD = '#ffc857'
GREEN = '#3ddc97'
RED = '#ff5d6c'
VIOLET = '#a78bfa'

TXT = '#e8f0ff'           # 主文字
TXT2 = '#9db0cf'          # 次要文字
TXT3 = '#6a7c9c'          # 弱化文字
TXT_ON_ACCENT = '#08101f'

SEV = {'高': RED, '中': GOLD, '低': TXT3}

# 字体由 init_fonts() 按操作系统与实际可用字体族确定：
#   Windows  微软雅黑 / Consolas
#   macOS    苹方（PingFang SC）/ Menlo
#   Linux    Noto Sans CJK SC 或文泉驿 / DejaVu Sans Mono
FONT = 'Microsoft YaHei UI'
FONT_FALLBACK = 'Microsoft YaHei'
MONO = 'Consolas'
_fonts_ready = False


def init_fonts(root=None):
    """在创建任何控件之前调用：按平台 + Tk 实际可用字体族选字体。

    可重复调用；只有第一次真正探测。root 为 None 时按平台默认值。
    """
    global FONT, FONT_FALLBACK, MONO, _fonts_ready
    if _fonts_ready:
        return FONT
    fams = None
    if root is not None:
        try:
            import tkinter.font as tkfont
            fams = set(tkfont.families(root))
        except Exception:
            fams = None
    try:
        from core import sysenv
        FONT = sysenv.pick_tk_font(fams)
        MONO = sysenv.pick_tk_mono(fams)
    except Exception:
        pass
    FONT_FALLBACK = FONT
    _fonts_ready = True
    return FONT


if not _fonts_ready:
    # 兼容模块级直接读取：先给出平台默认首选名（不依赖 Tk，不标记为已探测）
    try:
        from core import sysenv as _se
        FONT = _se.pick_tk_font(None)
        FONT_FALLBACK = FONT
        MONO = _se.pick_tk_mono(None)
    except Exception:
        pass


def _font(size=10, weight='normal', family=None):
    return (family or FONT, size, weight)


def mix(c1, c2, t):
    """两个 #rrggbb 颜色按 t（0~1）线性插值。

    用来做颜色过渡动画。注意：过渡动画只改控件的 bg / fg 颜色，
    绝不改窗口的 alpha —— 在 Windows 上给含大量子控件的深色窗口逐帧改
    alpha，合成器跟不上，会出现黑块和重影（这就是之前「画面变形」的根因）。
    """
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(round(a[i] + (b[i] - a[i]) * t))
                                   for i in range(3))


def apply(root):
    """给 root 套上全套样式。返回 Style 对象。"""
    init_fonts(root)
    st = ttk.Style(root)
    st.theme_use('clam')

    root.configure(bg=BG)
    root.option_add('*Font', _font(10))
    root.option_add('*TCombobox*Listbox.background', CARD)
    root.option_add('*TCombobox*Listbox.foreground', TXT)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
    root.option_add('*TCombobox*Listbox.selectForeground', TXT_ON_ACCENT)

    # ---- Frame / Label ----
    st.configure('TFrame', background=BG)
    st.configure('Panel.TFrame', background=PANEL)
    st.configure('Card.TFrame', background=CARD)
    st.configure('TLabel', background=BG, foreground=TXT, font=_font(10))
    st.configure('Panel.TLabel', background=PANEL, foreground=TXT)
    st.configure('Card.TLabel', background=CARD, foreground=TXT)
    st.configure('H1.TLabel', background=BG, foreground=TXT,
                 font=_font(17, 'bold'))
    st.configure('H2.TLabel', background=BG, foreground=TXT,
                 font=_font(13, 'bold'))
    st.configure('H3.TLabel', background=BG, foreground=TXT2,
                 font=_font(11, 'bold'))
    st.configure('Muted.TLabel', background=BG, foreground=TXT2, font=_font(9))
    st.configure('CardMuted.TLabel', background=CARD, foreground=TXT2,
                 font=_font(9))
    st.configure('Dim.TLabel', background=BG, foreground=TXT3, font=_font(9))
    st.configure('CardDim.TLabel', background=CARD, foreground=TXT3,
                 font=_font(9))
    st.configure('Big.TLabel', background=CARD, foreground=TXT,
                 font=_font(20, 'bold'))
    st.configure('Accent.TLabel', background=BG, foreground=ACCENT,
                 font=_font(10, 'bold'))
    st.configure('Good.TLabel', background=BG, foreground=GREEN, font=_font(10))
    st.configure('Warn.TLabel', background=BG, foreground=GOLD, font=_font(10))
    st.configure('Bad.TLabel', background=BG, foreground=RED, font=_font(10))

    # ---- Button ----
    st.configure('TButton', background=CARD, foreground=TXT,
                 borderwidth=0, focusthickness=0, padding=(14, 7),
                 font=_font(10))
    st.map('TButton',
           background=[('pressed', LINE), ('active', CARD_HI),
                       ('disabled', BG)],
           foreground=[('disabled', TXT3)])

    st.configure('Accent.TButton', background=ACCENT, foreground='#ffffff',
                 font=_font(10, 'bold'), padding=(18, 9), borderwidth=0,
                 focusthickness=0, focuscolor=ACCENT, relief='flat')
    st.map('Accent.TButton',
           background=[('disabled', '#243049'), ('pressed', '#2b6fb3'),
                       ('active', ACCENT_HI)],
           foreground=[('disabled', TXT3), ('pressed', '#ffffff'),
                       ('active', '#ffffff')])

    st.configure('Ghost.TButton', background=BG, foreground=TXT2,
                 padding=(12, 7))
    st.map('Ghost.TButton',
           background=[('active', CARD), ('disabled', BG)],
           foreground=[('active', TXT), ('disabled', TXT3)])

    st.configure('Danger.TButton', background='#3a1f28', foreground=RED,
                 padding=(14, 7))
    st.map('Danger.TButton',
           background=[('active', '#4d2733'), ('disabled', BG)],
           foreground=[('disabled', TXT3)])

    # ---- Entry / Combobox ----
    st.configure('TEntry', fieldbackground=CARD, background=CARD,
                 foreground=TXT, bordercolor=LINE, lightcolor=LINE,
                 darkcolor=LINE, insertcolor=TXT, borderwidth=1,
                 padding=(8, 6))
    st.map('TEntry', bordercolor=[('focus', ACCENT)],
           fieldbackground=[('disabled', BG)])

    st.configure('TCombobox', fieldbackground=CARD, background=CARD,
                 foreground=TXT, bordercolor=LINE, arrowcolor=TXT2,
                 borderwidth=1, padding=(8, 5))
    st.map('TCombobox', fieldbackground=[('readonly', CARD)],
           bordercolor=[('focus', ACCENT)],
           foreground=[('readonly', TXT)])

    # ---- Notebook ----
    st.configure('TNotebook', background=BG, borderwidth=0, tabmargins=0)
    st.configure('TNotebook.Tab', background=PANEL, foreground=TXT2,
                 padding=(16, 8), borderwidth=0, font=_font(10))
    st.map('TNotebook.Tab',
           background=[('selected', CARD), ('active', CARD_HI)],
           foreground=[('selected', TXT), ('active', TXT)])

    # ---- Treeview ----
    st.configure('Treeview', background=CARD, fieldbackground=CARD,
                 foreground=TXT, borderwidth=0, rowheight=26,
                 font=_font(9))
    st.configure('Treeview.Heading', background=PANEL, foreground=TXT2,
                 borderwidth=0, font=_font(9, 'bold'), padding=(6, 6))
    st.map('Treeview',
           background=[('selected', ACCENT)],
           foreground=[('selected', TXT_ON_ACCENT)])
    st.map('Treeview.Heading', background=[('active', CARD_HI)])

    # ---- Scrollbar ----
    st.configure('Vertical.TScrollbar', background=PANEL, troughcolor=BG,
                 bordercolor=BG, arrowcolor=TXT3, borderwidth=0,
                 width=10)
    st.map('Vertical.TScrollbar', background=[('active', LINE)])
    st.configure('Horizontal.TScrollbar', background=PANEL, troughcolor=BG,
                 bordercolor=BG, arrowcolor=TXT3, borderwidth=0, height=10)

    # ---- Progressbar ----
    st.configure('TProgressbar', background=ACCENT, troughcolor=PANEL,
                 bordercolor=PANEL, lightcolor=ACCENT, darkcolor=ACCENT,
                 borderwidth=0, thickness=6)
    st.configure('Green.Horizontal.TProgressbar', background=GREEN,
                 troughcolor=PANEL, bordercolor=PANEL, thickness=6)

    # ---- Checkbutton / Radiobutton ----
    st.configure('TCheckbutton', background=CARD, foreground=TXT,
                 indicatorcolor=BG, focusthickness=0, font=_font(10))
    st.map('TCheckbutton',
           background=[('active', CARD)],
           indicatorcolor=[('selected', ACCENT)])
    st.configure('TRadiobutton', background=CARD, foreground=TXT,
                 indicatorcolor=BG, font=_font(10))
    st.map('TRadiobutton', background=[('active', CARD)],
           indicatorcolor=[('selected', ACCENT)])

    # ---- Separator ----
    st.configure('TSeparator', background=LINE)

    # ---- LabelFrame ----
    st.configure('TLabelframe', background=BG, bordercolor=LINE,
                 borderwidth=1, relief='flat')
    st.configure('TLabelframe.Label', background=BG, foreground=TXT2,
                 font=_font(10, 'bold'))

    return st


def style_treeview_rows(tree, even=CARD, odd='#192133'):
    """给 Treeview 加隔行底色。"""
    tree.tag_configure('even', background=even)
    tree.tag_configure('odd', background=odd)
    tree.tag_configure('hi', background='#3a2a12', foreground=GOLD)
    tree.tag_configure('bad', background='#331c22', foreground=RED)
    tree.tag_configure('good', background='#162b24', foreground=GREEN)
