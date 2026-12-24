# -*- coding: utf-8 -*-
"""
splash.py —— 全屏启动遮罩

为什么不用窗口淡入（-alpha）：Windows 上给含大量子控件的深色窗口逐帧改透明度，
合成器跟不上，就会出现黑块、控件重影、标题画到侧栏这类「变形」。

为什么启动屏要铺满整屏而不是居中小窗：
主窗口 deiconify 之后，即使立刻 update()，DWM 也可能先把「还没画东西」的窗口
合成上屏 —— 那一帧是系统默认的白底。居中小启动屏遮不住它，屏幕四周会露白。
所以这里做成全屏深色遮罩 + 居中卡片，主窗口在它后面把布局彻底算完、
强制重绘两帧之后才把遮罩撤掉，用户全程看不到任何半成品帧。

代价：启动时没有「窗口从中间弹出来」的观感，换来的是首帧就是成品。
"""

import time
import tkinter as tk

from . import theme as T


class Splash:
    """全屏深色遮罩 + 居中启动卡片。"""

    CARD_W, CARD_H = 440, 196

    def __init__(self, root, title='数据工坊',
                 subtitle='清洗 · 整理 · 分析 · 空间 · 产业 · 报告',
                 version='v1.1'):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.configure(bg=T.BG)
        # 先藏起来：Toplevel 一创建就会被映射，那一帧还没有内容（系统底色，
        # 实际是黑的）。等卡片全部摆好再显示，第一帧就是完整画面。
        self.win.withdraw()
        try:
            self.win.attributes('-topmost', True)
        except Exception:
            pass

        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        # 铺满整屏（比屏幕略大 2px，防止边缘漏底色）
        self.win.geometry('%dx%d+0+0' % (sw, sh))

        # 居中卡片
        wrap = tk.Frame(self.win, bg=T.PANEL, highlightbackground=T.LINE,
                        highlightthickness=1, bd=0,
                        width=self.CARD_W, height=self.CARD_H)
        wrap.place(relx=0.5, rely=0.5, anchor='center')
        wrap.pack_propagate(False)

        # logo
        logo = tk.Canvas(wrap, width=44, height=44, bg=T.PANEL,
                         highlightthickness=0, bd=0)
        logo.place(x=28, y=30)
        logo.create_rectangle(2, 2, 42, 42, fill=T.ACCENT, outline='')
        logo.create_text(22, 22, text='坊', fill=T.TXT_ON_ACCENT,
                         font=(T.FONT, 19, 'bold'))

        tk.Label(wrap, text=title, bg=T.PANEL, fg=T.TXT,
                 font=(T.FONT, 17, 'bold')).place(x=86, y=30)
        tk.Label(wrap, text=subtitle, bg=T.PANEL, fg=T.TXT3,
                 font=(T.FONT, 9)).place(x=87, y=62)

        # 进度条：自绘，避免 ttk 在无边框窗口里的主题开销
        self._bw = self.CARD_W - 56
        self.bar = tk.Canvas(wrap, width=self._bw, height=6, bg=T.BG,
                             highlightthickness=0, bd=0)
        self.bar.place(x=28, y=104)
        self._seg = 96
        self._pos = -self._seg
        self.bar.create_rectangle(0, 0, self._bw, 6, fill=T.BG, outline='')
        self._seg_id = self.bar.create_rectangle(0, 0, 1, 6, fill=T.ACCENT,
                                                 outline='')

        self.msg = tk.Label(wrap, text='正在启动…', bg=T.PANEL, fg=T.TXT2,
                            font=(T.FONT, 9), anchor='w')
        self.msg.place(x=28, y=124)
        tk.Label(wrap, text=version, bg=T.PANEL, fg=T.TXT3,
                 font=(T.MONO, 8), anchor='e').place(
            x=self.CARD_W - 28 - 60, y=126, width=60)

        self._alive = True
        # 排版先算完（此时窗口还藏着），再显示并连刷几帧。
        # 后面主线程要连续几百毫秒搭界面；如果遮罩在这一刻还没画完，
        # Windows 只能显示未绘制的黑底 —— 用户看到的就是启动瞬间黑一下。
        try:
            self.win.update_idletasks()
            self.win.deiconify()
            self.win.lift()
        except Exception:
            pass
        for _ in range(4):
            try:
                self.win.update()
            except Exception:
                break
            time.sleep(0.02)

    # ------------------------------------------------------------------

    def step(self, text=None, n=1):
        """推进 n 帧动画；可同时换文案。"""
        if not self._alive:
            return
        try:
            for _ in range(n):
                self._pos += 14
                if self._pos > self._bw:
                    self._pos = -self._seg
                a = max(0, self._pos)
                b = min(self._bw, self._pos + self._seg)
                if b <= a:
                    self.bar.coords(self._seg_id, 0, 0, 0, 6)
                else:
                    self.bar.coords(self._seg_id, a, 0, b, 6)
            if text:
                self.msg.configure(text=text)
            self.win.update()
        except Exception:
            self._alive = False

    def set_alpha(self, a):
        """调整遮罩自身不透明度。

        只改这一个纯色 Toplevel 的 alpha 是安全的：它没有复杂子控件，
        不会像主窗口那样出现合成跟不上、黑块重影的问题。
        """
        try:
            self.win.attributes('-alpha', max(0.0, min(1.0, a)))
            self.win.update()
        except Exception:
            pass

    def close(self):
        if not self._alive:
            return
        self._alive = False
        try:
            self.win.destroy()
        except Exception:
            pass
