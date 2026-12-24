# -*- coding: utf-8 -*-
"""
base.py —— 功能中心基类

每个中心继承 CenterBase，实现 refresh(what)。基类提供：
  · 统一的标题区
  · 需要数据时的空态拦截
  · 后台线程跑耗时任务
  · 常见的列选择器刷新
"""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W


class CenterBase(tk.Frame):
    title = ''
    subtitle = ''

    def __init__(self, parent, app):
        super().__init__(parent, bg=T.BG)
        self.app = app
        self.st = app.state_
        self._jobs = queue.Queue()
        self._after_id = None
        self._running = 0

        if self.title:
            head = tk.Frame(self, bg=T.BG)
            head.pack(fill='x', pady=(0, 12))
            tk.Label(head, text=self.title, bg=T.BG, fg=T.TXT,
                     font=(T.FONT, 17, 'bold')).pack(side='left')
            if self.subtitle:
                tk.Label(head, text=self.subtitle, bg=T.BG, fg=T.TXT3,
                         font=(T.FONT, 10)).pack(side='left', padx=(12, 0))
        # 底部操作条单独留一条固定区域：内容再长也不会把「下一步」挤出可视区
        self.foot = tk.Frame(self, bg=T.BG)
        self.foot.pack(side='bottom', fill='x', padx=18, pady=(4, 10))

        self.body = tk.Frame(self, bg=T.BG)
        self.body.pack(fill='both', expand=True)

        self._build()
        self._poll()

    # ---- 子类实现 ----

    def _build(self):
        pass

    def refresh(self, what=None):
        pass

    # ---- 工具 ----

    def table(self):
        return self.st.current()

    def columns(self):
        t = self.table()
        return list(t.header) if t is not None else []

    def num_columns(self):
        t = self.table()
        if t is None:
            return []
        from core import classify
        try:
            cols = classify.build_columns(t)
            return [c.name for c in cols
                    if c.role in ('metric', 'numeric')]
        except Exception:
            out = []
            for i, name in enumerate(t.header):
                vals = [t.rows[r][i] for r in range(min(200, t.n_rows))]
                nums = 0
                for v in vals:
                    try:
                        float(str(v).replace(',', ''))
                        nums += 1
                    except Exception:
                        pass
                if vals and nums / len(vals) > 0.8:
                    out.append(name)
            return out

    def guess_col(self, keys):
        """按关键字猜列名。"""
        for c in self.columns():
            s = str(c)
            for k in keys:
                if k in s:
                    return c
        return ''

    def require_data(self):
        """没数据时显示空态，返回 False。"""
        if self.st.has_data():
            self.hide_empty()
            return True
        self.show_empty()
        return False

    def show_empty(self):
        """显示「还没有数据」的空态。

        关键：用**覆盖层**盖住，不要去销毁 body 里的控件。
        原来这里是 destroy 掉全部子控件，于是 self.form / self.step_box / self.tbl
        这些引用全部变成悬空对象；用户导入数据后再切回这个页面，
        refresh() 一碰旧引用就抛 TclError（bad window path name），
        表现就是「切过去一片空白 / 点了没反应」。
        改成覆盖层后，底层控件始终活着，有数据时直接隐藏即可。
        """
        old = getattr(self, '_empty_layer', None)
        if old is not None:
            try:
                if old.winfo_exists():
                    return
            except Exception:
                pass
        layer = tk.Frame(self.body, bg=T.BG)
        layer.place(relx=0, rely=0, relwidth=1, relheight=1)
        W.EmptyState(layer, icon='◍', title='还没有数据',
                     hint='先到「数据导入」选择文件，读进来之后\n'
                          '所有功能中心都会自动可用',
                     action=lambda: self.app.show('import'),
                     action_text='去导入数据').pack(fill='both', expand=True)
        self._empty_layer = layer
        try:
            layer.lift()
        except Exception:
            pass

    def hide_empty(self):
        layer = getattr(self, '_empty_layer', None)
        if layer is None:
            return
        try:
            if layer.winfo_exists():
                layer.destroy()
        except Exception:
            pass
        self._empty_layer = None


    # ---- 后台任务 ----

    def run_bg(self, fn, on_done=None, on_error=None, text='正在处理…'):
        """在后台线程跑 fn，完成后回到主线程调 on_done(result)。"""
        self.app.status(text)
        self._running += 1

        def work():
            try:
                res = fn()
                self._jobs.put((on_done, res, None))
            except Exception as e:
                import traceback
                self._jobs.put((on_error, e, traceback.format_exc()))
            finally:
                self._running -= 1

        threading.Thread(target=work, daemon=True).start()

    def idle(self):
        """后台任务是否全部结束且结果已处理完。"""
        return self._running <= 0 and self._jobs.empty()

    def _safe(self, w, **kw):
        """给「可能已经被销毁」的控件赋值。

        切页、重新渲染都会把控件 destroy 掉，但后台回调 / after 定时器
        可能还拿着旧引用。直接 configure 会抛 TclError，而 TclError 会把
        整条回调链打断 —— 用户看到的就是「点了一下没反应」。
        这里统一兜住：控件没了就当没这回事。
        """
        try:
            if w is not None and w.winfo_exists():
                w.configure(**kw)
                return True
        except Exception:
            pass
        return False

    def _sa(self, name, **kw):
        """按属性名安全赋值：属性本身可能还没建出来（没数据时页面没渲染）。"""
        return self._safe(getattr(self, name, None), **kw)

    def _set_busy(self, name, busy):
        """把某个按钮置灰 / 恢复，控件不在了也不会报错。"""
        w = getattr(self, name, None)
        return self._safe(w, state='disabled' if busy else 'normal')

    def _poll(self):
        # 关键：单个结果回调抛异常不能中断这条轮询链，否则此后所有后台任务
        # 的结果都不再处理 —— 表现就是「点了按钮一直没反应」。
        try:
            # 窗口正在被拖动缩放时先不落地结果：这时屏幕上是半成品帧，
            # 再往上叠表格/图片只会让残影更明显。等停手后统一处理。
            # 走 app.is_resizing()：带 1.5 秒看门狗，macOS 的窗口事件再怪
            # 也不会把后台结果永久卡在队列里（界面「点了没反应」）。
            _rz = getattr(self.app, 'is_resizing', None)
            if callable(_rz):
                if _rz():
                    return
            elif getattr(self.app, '_resizing', False):
                return
            while True:
                try:
                    cb, res, err = self._jobs.get_nowait()
                except queue.Empty:
                    break
                try:
                    if err is not None:
                        if cb:
                            cb(res, err)
                        else:
                            self.app.say('出错了：%s' % res, 'bad')
                    elif cb:
                        cb(res)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    try:
                        self.app.say('结果处理出错：%s' % e, 'bad')
                    except Exception:
                        pass
        finally:
            try:
                self._after_id = self.after(60, self._poll)
            except tk.TclError:
                pass

    def _err(self, e, tb=None):
        self.app.status('失败：%s' % e)
        self.app.say('处理失败：%s' % e, 'bad')
        if tb:
            print(tb)

    # ---- 布局辅助 ----

    def clear(self, parent=None):
        parent = parent or self.body
        for w in parent.winfo_children():
            w.destroy()

    def two_col(self, left_w=340, right_min=400):
        """左参数、右结果的两栏布局。返回 (left, right)。

        左栏套一层竖向滚动：窗口不高时也能把「参数」和「开始分析」按钮滚出来，
        不然内容一多按钮就被挤出可视区，用户会以为功能缺了。
        """
        wrap = tk.Frame(self.body, bg=T.BG)
        wrap.pack(fill='both', expand=True)

        holder = tk.Frame(wrap, bg=T.BG, width=left_w + 14)
        holder.pack(side='left', fill='y', padx=(0, 12))
        holder.pack_propagate(False)

        canvas = tk.Canvas(holder, bg=T.BG, highlightthickness=0, bd=0,
                           width=left_w)
        sb = ttk.Scrollbar(holder, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)

        left = tk.Frame(canvas, bg=T.BG)
        win = canvas.create_window((0, 0), window=left, anchor='nw')

        def _sync(_e=None):
            # 拖动窗口时每帧都重算 bbox 会让整栏反复重排，残影和卡顿都来自这里；
            # 缩放期间跳过，停手后由 _resync 统一补上。
            if getattr(self.app, '_resizing', False):
                return
            try:
                canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception:
                pass

        def _fit(e):
            canvas.itemconfigure(win, width=max(e.width, 1))
            if not getattr(self.app, '_resizing', False):
                canvas.configure(scrollregion=canvas.bbox('all'))

        left.bind('<Configure>', _sync)
        canvas.bind('<Configure>', _fit)

        def _resync(cv=canvas, w=win):
            """窗口缩放后重新对齐：内容宽度跟随画布，滚动范围重算。"""
            try:
                cv.itemconfigure(w, width=max(cv.winfo_width(), 1))
                cv.configure(scrollregion=cv.bbox('all'))
            except Exception:
                pass

        try:
            self.app._scrollers.append(_resync)
        except Exception:
            pass
        # 首帧就把滚动范围算好，否则内容一多底部按钮滚不出来
        canvas.after(120, _resync)

        def _wheel(e):
            # Windows / macOS 走 <MouseWheel>（delta 正负表方向）；
            # Linux X11 走 <Button-4>/<Button-5>（没有 delta）
            num = getattr(e, 'num', None)
            if num == 4:
                d = -1
            elif num == 5:
                d = 1
            else:
                delta = getattr(e, 'delta', 0)
                d = -1 if delta > 0 else 1
            canvas.yview_scroll(d, 'units')

        def _bind(_e=None):
            canvas.bind_all('<MouseWheel>', _wheel)
            canvas.bind_all('<Button-4>', _wheel)
            canvas.bind_all('<Button-5>', _wheel)

        def _unbind(_e=None):
            canvas.unbind_all('<MouseWheel>')
            canvas.unbind_all('<Button-4>')
            canvas.unbind_all('<Button-5>')

        canvas.bind('<Enter>', _bind)
        canvas.bind('<Leave>', _unbind)

        right = tk.Frame(wrap, bg=T.BG)
        right.pack(side='left', fill='both', expand=True)
        return left, right

    def _polish_bar(self, bar):
        """把底栏重排成 grid：左侧动作靠左、下一步固定贴右，窄窗口也不被裁。"""
        if bar is None or not bar.winfo_exists():
            return
        kids = list(bar.winfo_children())
        if not kids:
            return
        for w in kids:
            w.pack_forget()
        left, right = [], []
        for w in kids:
            txt = ''
            try:
                txt = str(w.cget('text'))
            except Exception:
                pass
            (right if '下一步' in txt else left).append(w)
        bar.columnconfigure(0, weight=1)
        for i, w in enumerate(left):
            w.grid(row=0, column=i + 1, sticky='w', padx=(0, 8))
        bar.columnconfigure(len(left) + 1, weight=1)
        for j, w in enumerate(right):
            w.grid(row=0, column=len(left) + 2 + j, sticky='e', padx=(8, 0))

    def result_tabs(self, parent):
        """结果区：标签页 + 内容区。返回 (notebook, dict)。"""
        nb = ttk.Notebook(parent)
        nb.pack(fill='both', expand=True)
        return nb

    def add_tab(self, nb, title, kind='table'):
        f = tk.Frame(nb, bg=T.BG)
        nb.add(f, text=title)
        return f


def result_to_rows(result):
    """把各种结果对象统一成 (header, rows, note)。"""
    if result is None:
        return [], [], ''
    if hasattr(result, 'header') and hasattr(result, 'rows'):
        note = getattr(result, 'note', '') or ''
        return list(result.header), list(result.rows), note
    if isinstance(result, dict):
        h = list(result.keys())
        rows = [[result[k] for k in h]]
        return h, rows, ''
    if isinstance(result, (list, tuple)) and result and isinstance(
            result[0], (list, tuple)):
        return [], list(result), ''
    return ['值'], [[result]], ''


def fmt_stat(v):
    if isinstance(v, float):
        if v != v:
            return '—'
        if abs(v) >= 1e6 or (0 < abs(v) < 1e-4):
            return '%.4g' % v
        return ('%.4f' % v).rstrip('0').rstrip('.')
    return str(v)
