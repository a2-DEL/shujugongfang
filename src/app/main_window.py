# -*- coding: utf-8 -*-
"""
main_window.py —— 主窗口

结构：
  顶栏   标题 + 数据摘要 + 依赖预热状态
  左栏   十个功能中心导航
  主区   当前中心
  底栏   状态提示
"""

import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import theme as T
from . import widgets as W
from .state import AppState
from core import sysenv

# 功能中心清单：(key, 名称, 说明)
CENTERS = [
    ('import',    '数据导入',   '选择文件，读进来'),
    ('diagnose',  '数据体检',   '找出问题，不改数据'),
    ('clean',     '数据清洗',   '逐条确认后处理'),
    ('transform', '整理转换',   '筛选、排序、拆分、合并'),
    ('stats',     '统计分析',   '描述统计与相关分析'),
    ('charts',    '图表可视化', '十种图表'),
    ('geocode',   '地理编码',   '地址转经纬度，离线'),
    ('gis',       'GIS 空间分析', '聚类、叠加、距离、空间统计'),
    ('industry',  '产业经济分析', '区位熵、集中度、集聚度'),
    ('report',    '报告与大屏', '导出 Word 与数据大屏'),
]

CENTERS_DICT = {k: n for k, n, _ in CENTERS}


class MainWindow(tk.Tk):
    def __init__(self, splash=True):
        super().__init__()
        # 先把窗口藏起来，等所有控件摆好、算完尺寸再显示。
        # 否则 Tk 会在布局过程中先画一帧，深色界面看起来就是「花屏 / 变形」。
        self.withdraw()
        # 字体必须在任何控件创建之前按平台确定（Windows 微软雅黑 / macOS 苹方 / Linux Noto、文泉驿）
        T.init_fonts(self)
        self.title('数据工坊')
        # 窗口尺寸按屏幕自适应：小屏笔记本也能完整显示
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        # 屏幕不宽时直接铺满可用区域，否则卡片里的按钮会被右边框切掉
        w = max(1100, min(1440, sw - 24))
        h = max(640, min(920, sh - 96))
        x = max(0, (sw - w) // 2)
        # macOS 顶部是系统菜单栏（约 25~28px），窗口起点往下让一点避免压住标题栏
        top_pad = 28 if sysenv.MACOS else 6
        y = max(top_pad, (sh - h) // 2 - 26)
        self.geometry('%dx%d+%d+%d' % (w, h, x, y))
        self.minsize(1040, 620)
        self.configure(bg=T.BG)
        # 图标：Windows 用 .ico，macOS / Linux 用 .png；缺失时静默跳过
        try:
            sysenv.set_window_icon(self, [os.path.join(os.path.dirname(
                os.path.abspath(__file__)), '..', '..', 'build')])
        except Exception:
            pass

        # 启动屏是唯一可见窗口；主窗口全程不参与绘制，避免首帧花屏
        self._splash = None
        if splash:
            try:
                from .splash import Splash
                self._splash = Splash(self)
                self._splash.step('正在启动…', 2)
            except Exception:
                self._splash = None

        self.style = T.apply(self)
        self.state_ = AppState()
        self.toast = W.Toast(self)
        self._centers = {}
        self._nav_btns = {}
        self._current = None
        self._warm = {}
        self._resize_job = None
        self._resizing = False
        self._settling = False        # 正在 _settle_layout 内：忽略自触发的事件
        self._resize_since = 0.0      # 本轮「缩放中」开始的时间戳（starvation  watchdog）
        self._last_settle_end = 0.0   # 上一次重排结束的时间戳（Expose/Map 节流）
        self._last_size = None
        self._scrollers = []
        # 过渡动画开关：自动化测试里关掉，省时间也避免动画帧干扰断言
        self._fx = os.environ.get('DW_FX', '1') != '0'

        self._splash_step('正在搭建界面…')
        self._build()
        self.state_.subscribe(self._on_state)

        self.bind('<Configure>', self._on_configure, add='+')
        # 从最小化 / 被遮挡状态回来时也会留残影，补一次完整重绘
        self.bind('<Map>', lambda e=None: self._on_expose_map(), add='+')
        # 注意：macOS 的 Aqua 在窗口重绘/激活/系统改标题栏时会反复派发 <Expose>，
        # 旧实现每次都 _schedule_settle 把 _resizing 置 True，重绘本身又触发下一轮
        # Expose，形成死循环 —— _poll 永远被「缩放中」挡住，所有后台结果都不落地，
        # 界面表现为点了按钮一直没反应。这里通过 _settling 保护 + 节流彻底断掉。
        self.bind('<Expose>', lambda e=None: self._on_expose_map(), add='+')
        self.after(200, self._prewarm)
        self._splash_step('正在加载功能模块…')
        self.show('import')
        # 布局完成后再显示
        self.after(80, self._reveal)

    # ------------------------------------------------------------------ 显示

    def _splash_step(self, text=None, n=3):
        sp = getattr(self, '_splash', None)
        if sp is not None:
            try:
                sp.step(text, n)
            except Exception:
                pass

    def _painted(self, pts=((0.5, 0.12), (0.5, 0.5), (0.2, 0.85))):
        """探测主窗口客户区是不是已经画上内容了。

        为什么要探而不是直接 sleep：sleep 短了可能还黑着，长了就白等。
        用 GetPixel 读窗口自己 DC 上的几个点，只要不是一片纯黑/纯白就说明
        Tk 已经把界面画进去了，这时撤掉启动遮罩才不会露出桌面。

        非 Windows 平台没有 GDI 这套接口（macOS 的 Aqua / Linux 的 X11 都是
        窗口管理器负责合成），这里直接返回 True，由 Tk 自己的 update() 保证绘制。
        """
        if not sysenv.WINDOWS:
            return True
        try:
            import ctypes
            from ctypes import wintypes
            user = ctypes.windll.user32
            gdi = ctypes.windll.gdi32
            hwnd = user.GetAncestor(self.winfo_id(), 2)  # GA_ROOT
            hdc = user.GetWindowDC(hwnd)
            if not hdc:
                return True
            try:
                rect = wintypes.RECT()
                user.GetClientRect(hwnd, ctypes.byref(rect))
                w, h = rect.right, rect.bottom
                vals = []
                for fx, fy in pts:
                    v = gdi.GetPixel(hdc, int(w * fx), int(h * fy))
                    if v == 0xFFFFFFFF:            # CLR_INVALID
                        continue
                    vals.append((v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF))
                if not vals:
                    return True
                dark = sum(1 for r, g, b in vals if r < 8 and g < 8 and b < 8)
                light = sum(1 for r, g, b in vals if r > 248 and g > 248
                            and b > 248)
                return not (dark == len(vals) or light == len(vals))
            finally:
                user.ReleaseDC(hwnd, hdc)
        except Exception:
            return True

    def _reveal(self):
        """布局算完再显示：首帧就是完整画面，不会先闪一下错位。

        不做透明度淡入 —— Windows 上给深色复杂窗口逐帧改 alpha 会出现黑块和重影。

        主窗口 deiconify 之后，DWM 有可能先把「还没画东西」的窗口合成上屏
        （那一帧是系统白底或全黑），哪怕紧接着就 update() 也来不及。所以启动遮罩
        全程盖在上面，直到探测到主窗口真的画出内容了，才把遮罩撤掉。
        """
        try:
            self.update_idletasks()
            # 小屏（笔记本 1366 / 1280）直接铺满：窗口够宽，卡片里的按钮才不会被边框切掉
            # 必须在 deiconify 之前切换，否则会先画出居中窗口再跳一下
            # 三端最大化方式不同：Windows state('zoomed')、macOS state('zoomed')/属性、Linux -zoomed
            if self.winfo_screenwidth() <= 1440:
                sysenv.maximize_window(self)
                self.update_idletasks()
            self._splash_step('正在准备就绪…', 4)
            self.deiconify()
            self.lift()
            # 第一帧完成控件映射，第二帧完成实际绘制
            self.update()
            self._settle_layout()
            self.update()
        except Exception:
            pass
        # 轮询到「确实画出来了」再撤遮罩；最多等 2 秒，绝不无限等
        self._splash_wait(0)

    def _splash_wait(self, n):
        sp = getattr(self, '_splash', None)
        if sp is None:
            return
        try:
            self.update()
        except Exception:
            pass
        if self._painted() or n >= 50:          # 50 × 40ms = 2s 上限
            self.after(30, self._drop_splash)
            return
        if n == 4:                              # 顺便把布局再收一次
            try:
                self._settle_layout()
            except Exception:
                pass
        self.after(40, self._splash_wait, n + 1)

    def _drop_splash(self):
        """撤遮罩：先确认主窗口画好，再做一次快速渐隐，绝不硬切。

        硬切（直接 destroy）的窗口期是：主窗口刚 deiconify、DWM 还没拿到完整画面，
        这一帧会被遮罩撤掉后暴露出来。渐隐用 3 帧、每帧 30ms 盖住这个过程；
        遮罩是纯色 Toplevel，改它自己的 alpha 不会引起主窗口的合成问题。
        """
        try:
            self.update()
            self._settle_layout()
            self.update()
        except Exception:
            pass

        sp = getattr(self, '_splash', None)
        if sp is None:
            return

        # 先把主窗口提到最前，保证渐隐期间露出来的是它而不是桌面
        try:
            self.lift()
        except Exception:
            pass

        steps = [(0.85, 28), (0.62, 28), (0.36, 28)]

        def step(i=0):
            if i < len(steps):
                a, delay = steps[i]
                try:
                    sp.set_alpha(a)
                except Exception:
                    pass
                self.after(delay, step, i + 1)
                return
            self._splash = None
            try:
                sp.close()
            except Exception:
                pass
            try:
                self.update()
            except Exception:
                pass

        step()

    def _schedule_settle(self, delay=90):
        # 重排过程中（_repaint 里 update()）触发的 Configure/Expose 不算数，
        # 否则会自己把自己重新标成「缩放中」，在 macOS 上无限循环
        if getattr(self, '_settling', False):
            return
        # 缩放进行中：标记一下，后台结果先不落地，等停手后统一处理
        if not self._resizing:
            self._resize_since = time.time()
        self._resizing = True
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(delay, self._settle_layout)

    def _on_expose_map(self):
        """Expose/Map 触发的补重绘：正在重排或刚重排完 1 秒内直接忽略。"""
        if getattr(self, '_settling', False):
            return
        if time.time() - getattr(self, '_last_settle_end', 0.0) < 1.0:
            return
        self._schedule_settle(60)

    def is_resizing(self):
        """供各中心 _poll 轮询判断「现在要不要暂缓落地后台结果」。

        带看门狗：_resizing 持续超过 1.5 秒一律强制收尾并放行，
        防止任何平台上的窗口事件异常把后台结果永久卡住（macOS 上踩过）。
        """
        if not self._resizing:
            return False
        t0 = getattr(self, '_resize_since', 0.0) or 0.0
        if t0 and (time.time() - t0) > 1.5:
            try:
                self._settle_layout()
            except Exception:
                pass
            return False
        return True

    def _on_configure(self, e=None):
        """窗口大小真的变了才重排：移动窗口、系统改标题栏都会发 <Configure>，
        旧实现只看事件不看尺寸，macOS 上会不停触发 settle 把界面卡死。"""
        if e is not None and e.widget is not self:
            return
        try:
            size = ((e.width, e.height) if e is not None
                    else (self.winfo_width(), self.winfo_height()))
        except Exception:
            size = None
        if size is not None and size == getattr(self, '_last_size', None):
            return
        self._last_size = size
        self._schedule_settle(90)

    def _settle_layout(self):
        """重排后强制完整重绘一遍，消掉缩放过程中的黑块与残影。

        注意必须用 update() 而不是 update_idletasks()：后者只算几何不重绘，
        拖动窗口时 Tk 实时重绘的半成品帧就留在了屏幕上。
        """
        if getattr(self, '_settling', False):
            return
        self._settling = True
        self._resize_job = None
        self._resizing = False
        self._resize_since = 0.0
        try:
            self.update_idletasks()
            for sf in list(self._scrollers):
                try:
                    if callable(getattr(sf, 'resync', None)):
                        if sf.winfo_exists():
                            sf.resync()
                    elif callable(sf):
                        sf()
                except Exception:
                    pass
            self.update_idletasks()
            self._repaint(self)
            self.update()
        except Exception:
            pass
        finally:
            self._settling = False
            self._last_settle_end = time.time()

    def _repaint(self, widget, depth=0):
        """递归强制重绘可见控件（Canvas / Treeview / Text 最容易留残影）。"""
        if depth > 6:
            return
        try:
            if not widget.winfo_exists():
                return
        except Exception:
            return
        try:
            cls = widget.winfo_class()
            if cls in ('Canvas', 'Treeview', 'Text', 'TCombobox', 'TNotebook'):
                widget.update_idletasks()
                widget.update()
        except Exception:
            pass
        try:
            kids = widget.winfo_children()
        except Exception:
            return
        for k in kids:
            self._repaint(k, depth + 1)

    def _icon_path(self):
        here = os.path.dirname(os.path.abspath(__file__))
        for p in (os.path.join(here, '..', '..', 'build', 'app.ico'),
                  os.path.join(here, '..', '..', '..', '非遗数据清洗工具',
                               'build', 'app.ico')):
            if os.path.exists(p):
                return os.path.abspath(p)
        return ''

    # ------------------------------------------------------------------ 布局

    def _build(self):
        # 顶栏：高度交给内容撑开，写死高度会把标题裁掉一半
        top = tk.Frame(self, bg=T.PANEL)
        top.pack(fill='x')
        inner = tk.Frame(top, bg=T.PANEL)
        inner.pack(fill='x', padx=16, pady=11)
        logo = tk.Canvas(inner, width=34, height=34, bg=T.PANEL,
                         highlightthickness=0, bd=0)
        logo.pack(side='left')
        logo.create_rectangle(2, 2, 32, 32, fill=T.ACCENT, outline='')
        logo.create_text(17, 17, text='坊', fill=T.TXT_ON_ACCENT,
                         font=(T.FONT, 15, 'bold'))
        tb = tk.Frame(inner, bg=T.PANEL)
        tb.pack(side='left', padx=(12, 0))
        tk.Label(tb, text='数据工坊', bg=T.PANEL, fg=T.TXT,
                 font=(T.FONT, 15, 'bold')).pack(anchor='w')
        tk.Label(tb, text='清洗 · 整理 · 分析 · 空间 · 产业 · 报告',
                 bg=T.PANEL, fg=T.TXT3, font=(T.FONT, 8)).pack(anchor='w')

        self.info_var = tk.StringVar(value='未选择文件')
        tk.Label(inner, textvariable=self.info_var, bg=T.PANEL, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(side='right', padx=2)

        self.warm_var = tk.StringVar(value='')
        self.warm_lbl = tk.Label(inner, textvariable=self.warm_var, bg=T.PANEL,
                                 fg=T.TXT3, font=(T.FONT, 8))
        self.warm_lbl.pack(side='right', padx=(0, 10))

        # 主体
        body = tk.Frame(self, bg=T.BG)
        body.pack(fill='both', expand=True)

        # 左栏导航
        nav = tk.Frame(body, bg=T.PANEL, width=196)
        nav.pack(side='left', fill='y')
        nav.pack_propagate(False)
        tk.Label(nav, text='功能中心', bg=T.PANEL, fg=T.TXT3,
                 font=(T.FONT, 8, 'bold')).pack(anchor='w', padx=18,
                                                pady=(16, 8))
        # 底部署名先占位，剩下的高度才给导航列表，否则窄窗口下最后一项会被压住
        tk.Label(nav, text='行政区划数据源\n阿里云 DataV.GeoAtlas',
                 bg=T.PANEL, fg=T.TXT3, font=(T.FONT, 8),
                 justify='left').pack(side='bottom', anchor='w',
                                      padx=18, pady=(8, 12))

        # 导航项放进滚动容器：小屏上十项放不下时可以滚动
        nav_scroll = W.ScrollFrame(nav, bg=T.PANEL)
        nav_scroll.pack(fill='both', expand=True)
        self._scrollers.append(nav_scroll)
        for i, (key, name, hint) in enumerate(CENTERS, 1):
            self._nav_btns[key] = self._make_nav(nav_scroll.body, key, i,
                                                 name, hint, nav_scroll)

        # 主区
        self.main = tk.Frame(body, bg=T.BG)
        self.main.pack(side='left', fill='both', expand=True)

        # 状态栏：同样交给内容撑开，避免固定高度把文字压掉
        bar = tk.Frame(self, bg=T.PANEL)
        bar.pack(fill='x')
        self.status_var = tk.StringVar(value='就绪')
        tk.Label(bar, textvariable=self.status_var, bg=T.PANEL, fg=T.TXT2,
                 font=(T.FONT, 9)).pack(side='left', padx=16, pady=6)
        self.pb = ttk.Progressbar(bar, mode='indeterminate', length=120)
        self.pb.pack(side='right', padx=16)

    def _make_nav(self, parent, key, idx, name, hint, scroller=None):
        f = tk.Frame(parent, bg=T.PANEL, cursor='hand2')
        f.pack(fill='x', padx=8, pady=1)
        bar = tk.Frame(f, bg=T.PANEL, width=3)
        bar.pack(side='left', fill='y')
        box = tk.Frame(f, bg=T.PANEL)
        box.pack(side='left', fill='both', expand=True, padx=(10, 8), pady=7)
        num = tk.Label(box, text='%02d' % idx, bg=T.PANEL, fg=T.TXT3,
                       font=(T.MONO, 8))
        num.pack(side='left', padx=(0, 8))
        txt = tk.Frame(box, bg=T.PANEL)
        txt.pack(side='left', fill='x', expand=True)
        nl = tk.Label(txt, text=name, bg=T.PANEL, fg=T.TXT2,
                      font=(T.FONT, 10), anchor='w')
        nl.pack(fill='x')
        hl = tk.Label(txt, text=hint, bg=T.PANEL, fg=T.TXT3,
                      font=(T.FONT, 8), anchor='w')
        hl.pack(fill='x')

        def click(_=None):
            self.show(key)

        def enter(_=None):
            if self._current != key:
                self._nav_tint(key, 1.0)

        def leave(_=None):
            if self._current != key:
                self._nav_tint(key, 0.0)

        for w in (f, bar, box, num, txt, nl, hl):
            w.bind('<Button-1>', click)
            w.bind('<Enter>', enter)
            w.bind('<Leave>', leave)
            if scroller is not None:
                scroller.bind_wheel(w)
        return {'frame': f, 'bar': bar, 'box': box, 'num': num, 'txt': txt,
                'name': nl, 'hint': hl}

    # ------------------------------------------------------------ 导航过渡动画

    def _nav_tint(self, key, t):
        """导航项悬停 / 取消悬停的底色过渡。"""
        d = self._nav_btns.get(key)
        if not d:
            return
        bg = T.mix(T.PANEL, T.CARD_HI, t)
        try:
            for w in ('frame', 'box', 'txt', 'num', 'name', 'hint'):
                d[w].configure(bg=bg)
        except Exception:
            pass

    def _nav_slide(self, key, n=7, delay=16):
        """选中指示条从透明渐显到主色，并把底色一起过渡过去。

        只做颜色插值，不碰窗口 alpha —— 逐帧改 alpha 在 Windows 上会出黑块。
        """
        d = self._nav_btns.get(key)
        if not d:
            return
        job = getattr(d.get('bar'), '_fade_job', None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass

        def step(i):
            if not d['bar'].winfo_exists():
                return
            t = i / float(n)
            t = 1 - (1 - t) ** 2          # ease-out
            try:
                d['bar'].configure(bg=T.mix(T.PANEL, T.ACCENT, t))
                bg = T.mix(T.PANEL, T.CARD, t)
                for w in ('frame', 'box', 'txt'):
                    d[w].configure(bg=bg)
                d['num'].configure(bg=bg, fg=T.mix(T.TXT3, T.ACCENT, t))
                d['name'].configure(bg=bg, fg=T.mix(T.TXT2, T.TXT, t))
                d['hint'].configure(bg=bg, fg=T.mix(T.TXT3, T.TXT2, t))
            except Exception:
                return
            if i < n:
                d['bar']._fade_job = self.after(delay, step, i + 1)
            else:
                d['bar']._fade_job = None

        step(0)

    def _page_slide(self, center, n=7, delay=16):
        """切页时内容从右侧滑入：靠逐帧收窄 pack 的 padx 实现，不改 alpha。"""
        try:
            if not center.winfo_exists():
                return
        except Exception:
            return
        span = 26
        job = getattr(center, '_slide_job', None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass

        def step(i):
            try:
                if not center.winfo_exists():
                    return
            except Exception:
                return
            t = i / float(n)
            t = 1 - (1 - t) ** 3          # ease-out
            try:
                center.pack_configure(padx=(20 + int(span * (1 - t)), 20))
            except Exception:
                return
            if i < n:
                center._slide_job = self.after(delay, step, i + 1)
            else:
                center._slide_job = None

        step(0)

    # ------------------------------------------------------------------ 切换

    def show(self, key):
        if key == self._current:
            return
        if self._current and self._current in self._centers:
            self._centers[self._current].pack_forget()
        c = self._centers.get(key)
        if c is None:
            c = self._build_center(key)
            self._centers[key] = c
        c.pack(fill='both', expand=True, padx=20, pady=18)
        self._current = key
        self._paint_nav(key)
        # 让新页面立刻算完布局再返回，切页时不会闪一帧空底
        try:
            self.update_idletasks()
        except Exception:
            pass
        # 过渡动画：导航指示条渐显 + 内容滑入（纯颜色/几何插值，不碰 alpha）
        if getattr(self, '_fx', True):
            self._nav_slide(key)
            self._page_slide(c)
        try:
            c.refresh()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.status('加载 %s 失败：%s' % (key, e))
            self.toast.show('「%s」加载失败：%s' % (CENTERS_DICT.get(key, key), e),
                            'bad', 5000)

    def _paint_nav(self, key):
        for k, d in self._nav_btns.items():
            on = (k == key)
            d['bar'].configure(bg=T.ACCENT if on else T.PANEL)
            for w in ('frame', 'box', 'txt'):
                d[w].configure(bg=T.CARD if on else T.PANEL)
            d['num'].configure(bg=T.CARD if on else T.PANEL,
                               fg=T.ACCENT if on else T.TXT3)
            d['name'].configure(bg=T.CARD if on else T.PANEL,
                                fg=T.TXT if on else T.TXT2)
            d['hint'].configure(bg=T.CARD if on else T.PANEL,
                                fg=T.TXT2 if on else T.TXT3)
        # 之前悬停在别的项上留下的底色要清掉
        if getattr(self, '_fx', True):
            self._nav_slide(key)

    def _build_center(self, key):
        if key == 'import':
            from .centers.import_center import ImportCenter
            return ImportCenter(self.main, self)
        if key == 'diagnose':
            from .centers.diagnose_center import DiagnoseCenter
            return DiagnoseCenter(self.main, self)
        if key == 'clean':
            from .centers.clean_center import CleanCenter
            return CleanCenter(self.main, self)
        if key == 'transform':
            from .centers.transform_center import TransformCenter
            return TransformCenter(self.main, self)
        if key == 'stats':
            from .centers.stats_center import StatsCenter
            return StatsCenter(self.main, self)
        if key == 'charts':
            from .centers.chart_center import ChartCenter
            return ChartCenter(self.main, self)
        if key == 'geocode':
            from .centers.geocode_center import GeocodeCenter
            return GeocodeCenter(self.main, self)
        if key == 'gis':
            from .centers.gis_center import GisCenter
            return GisCenter(self.main, self)
        if key == 'industry':
            from .centers.industry_center import IndustryCenter
            return IndustryCenter(self.main, self)
        if key == 'report':
            from .centers.report_center import ReportCenter
            return ReportCenter(self.main, self)
        raise ValueError('未知中心：%s' % key)

    # ------------------------------------------------------------------ 状态

    def _on_state(self, what):
        self._refresh_info()
        c = self._centers.get(self._current)
        if c is not None:
            try:
                c.refresh(what)
            except Exception as e:
                self.status('刷新失败：%s' % e)

    def _refresh_info(self):
        s = self.state_.summary()
        if not self.state_.has_data():
            self.info_var.set('未选择文件')
            return
        parts = ['%s' % s['文件']]
        if s['表']:
            parts.append('表：%s' % s['表'])
        parts.append('%d 行 × %d 列' % (s['行'], s['列']))
        if s['已清洗']:
            parts.append('已清洗 %d 步' % s['清洗步数'])
        if s['空间数据']:
            parts.append('含空间数据')
        if s['分析结果']:
            parts.append('分析 %d 项' % s['分析结果'])
        self.info_var.set('　｜　'.join(parts))

    # ------------------------------------------------------------------ 工具

    def status(self, text):
        self.status_var.set(text)

    def say(self, text, kind='info'):
        self.status(text)
        self.toast.show(text, kind)

    def busy(self, text='正在处理…'):
        return _BusyCtx(self, text)

    # ------------------------------------------------------------------ 预热

    def _prewarm(self):
        """后台预热重依赖，避免用户第一次点功能时卡住。

        线程纪律（三端一致，macOS 的 Tk 对此尤其严格）：
        工作线程只做纯 Python 的 import，**绝不调用任何 Tk 方法**（包括 after）。
        界面更新一律投递到线程安全队列 self._warm_q，由主线程的 _drain_warm
        通过 after 定时取出执行。旧实现在工作线程里直接 self.after(...)，
        在 Windows 上偶发把 Tcl 解释器弄崩（报 application has been destroyed），
        在 Linux/macOS 上会直接 segfault。
        """
        plan = [
            ('绘图', 'matplotlib', 'matplotlib.pyplot'),
            ('数据处理', 'pandas', 'pandas'),
            ('几何', 'shapely', 'shapely'),
            ('投影', 'pyproj', 'pyproj'),
            ('矢量', 'geopandas', 'geopandas'),
            ('聚类', 'sklearn', 'sklearn.cluster'),
            ('空间权重', 'libpysal', 'libpysal'),
            ('空间统计', 'esda', 'esda'),
            ('计量', 'statsmodels', 'statsmodels.api'),
        ]
        q = queue.Queue()
        self._warm_q = q
        self._warm_plan_n = len(plan)

        def work():
            def ui(fn):
                q.put(fn)                 # 线程安全队列，不碰 Tk

            for label, mod, imp in plan:
                if self._warm.get(mod):
                    continue
                try:
                    __import__(imp)
                    self._warm[mod] = True
                    n = len(self._warm)
                    ui(lambda l=label, n=n: self.warm_var.set(
                        '已就绪 %d/%d' % (n, len(plan))))
                except Exception as e:
                    self._warm[mod] = False
                    ui(lambda l=label, e=e: self.status(
                        '依赖 %s 不可用：%s' % (l, e)))
            ui(lambda: self.warm_var.set('依赖已全部就绪'))
            ui(lambda: self.after(4000, lambda: self.warm_var.set('')))

        threading.Thread(target=work, daemon=True).start()
        self._drain_warm()

    def _drain_warm(self):
        """主线程消费预热线程投递的界面回调。"""
        q = getattr(self, '_warm_q', None)
        if q is None:
            return
        while True:
            try:
                fn = q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                pass
        if len(self._warm or {}) >= getattr(self, '_warm_plan_n', 0) and q.empty():
            self._warm_job = None         # 预热结束，停止轮询
            return
        try:
            self._warm_job = self.after(60, self._drain_warm)
        except Exception:
            pass


class _BusyCtx:
    def __init__(self, win, text):
        self.win = win
        self.text = text

    def __enter__(self):
        self.win.pb.start(14)
        self.win.status(self.text)
        self.win.update_idletasks()
        return self

    def __exit__(self, *a):
        self.win.pb.stop()
        self.win.status('就绪')
        return False
