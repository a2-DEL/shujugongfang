# -*- coding: utf-8 -*-
"""
report_center.py —— 报告与大屏
"""

import os
import tempfile
import tkinter as tk
import webbrowser
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase
from core import sysenv

SOURCE_NOTE = ('行政区划数据来源：阿里云 DataV.GeoAtlas（高德开放平台行政区划'
               '边界数据），坐标系 GCJ-02，软件内已转换为 WGS84。')


class ReportCenter(CenterBase):
    title = '报告与大屏'
    subtitle = '把前面做的所有分析导出成 Word 报告和三栏数据大屏'

    def _build(self):
        self._out_dir = os.path.join(tempfile.gettempdir(), 'dw_report')
        os.makedirs(self._out_dir, exist_ok=True)

        left, right = self.two_col(left_w=420)

        # 一键出口放最上面：小白不用找
        c0 = W.Card(left, title='最快用法', subtitle='一次生成两样')
        c0.pack(fill='x', pady=(0, 12))
        tk.Label(c0.inner, text='不想一项项点？直接按下面这个，Word 报告和数据大屏一次出。',
                 bg=T.CARD, fg=T.TXT2, font=(T.FONT, 9), anchor='w',
                 wraplength=360, justify='left').pack(fill='x', pady=(0, 8))
        ttk.Button(c0.inner, text='一键生成：报告 + 大屏', style='Accent.TButton',
                   command=self._build_all).pack(fill='x')

        # 已收集内容
        c = W.Card(left, title='已收集的内容', subtitle='会自动写进报告')
        c.pack(fill='x', pady=(0, 12))
        self.collect_box = tk.Frame(c.inner, bg=T.CARD)
        self.collect_box.pack(fill='x')

        # 报告
        c2 = W.Card(left, title='Word 报告', subtitle='八段式')
        c2.pack(fill='x', pady=(0, 12))
        self.rep_title = tk.StringVar(value='数据分析报告')
        r = tk.Frame(c2.inner, bg=T.CARD)
        r.pack(fill='x', pady=(0, 8))
        tk.Label(r, text='报告标题', bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9), width=8, anchor='w').pack(side='left')
        ttk.Entry(r, textvariable=self.rep_title).pack(side='left', fill='x',
                                                      expand=True)
        self.rep_sub = tk.StringVar(value='')
        r2 = tk.Frame(c2.inner, bg=T.CARD)
        r2.pack(fill='x', pady=(0, 10))
        tk.Label(r2, text='副标题', bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9), width=8, anchor='w').pack(side='left')
        ttk.Entry(r2, textvariable=self.rep_sub).pack(side='left', fill='x',
                                                       expand=True)
        ttk.Button(c2.inner, text='生成 Word 报告', style='Accent.TButton',
                   command=self._build_report).pack(fill='x')

        # 大屏
        c3 = W.Card(left, title='数据大屏', subtitle='三栏式 · 可交互联动')
        c3.pack(fill='x')
        ttk.Button(c3.inner, text='生成并打开大屏', style='Accent.TButton',
                   command=self._build_dash).pack(fill='x', pady=(0, 10))
        tk.Label(c3.inner, text='下面这些列不填也行，软件会自动按列名猜。',
                 bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8), anchor='w',
                 wraplength=360).pack(fill='x', pady=(0, 8))
        self.lon_col = W.ColumnPicker(c3.inner, '经度列', width=14)
        self.lon_col.pack(fill='x', pady=(0, 6))
        self.lat_col = W.ColumnPicker(c3.inner, '纬度列', width=14)
        self.lat_col.pack(fill='x', pady=(0, 6))
        self.name_col = W.ColumnPicker(c3.inner, '名称列', width=14)
        self.name_col.pack(fill='x', pady=(0, 6))
        self.ind_col = W.ColumnPicker(c3.inner, '产业/类别列', width=14)
        self.ind_col.pack(fill='x', pady=(0, 6))
        self.area_col = W.ColumnPicker(c3.inner, '区域列', width=14)
        self.area_col.pack(fill='x', pady=(0, 6))
        self.time_col = W.ColumnPicker(c3.inner, '时间列', width=14)
        self.time_col.pack(fill='x', pady=(0, 6))
        self.val_col = W.ColumnPicker(c3.inner, '数值列（可不选）', width=14)
        self.val_col.pack(fill='x', pady=(0, 10))

        # 右：输出
        rc = W.Card(right, title='输出')
        rc.pack(fill='both', expand=True)
        self.out_box = tk.Frame(rc.inner, bg=T.CARD)
        self.out_box.pack(fill='both', expand=True)
        W.EmptyState(self.out_box, icon='▤', title='还没有生成任何东西',
                     hint='左边点「生成 Word 报告」或「生成并打开大屏」').pack(
            fill='both', expand=True)

        self._outs = []

    # ------------------------------------------------------------------

    def _build_all(self):
        """一键出两样：报告 + 大屏。两个任务互不依赖，各自后台跑。"""
        self._build_report()
        self._build_dash()

    def refresh(self, what=None):
        if not self.require_data():
            return
        cols = self.columns()
        for w in (self.lon_col, self.lat_col, self.name_col, self.ind_col,
                  self.area_col, self.time_col):
            w.set_values(cols)
        self.val_col.set_values([''] + cols)
        g = self.guess_col(['经度', 'lon', 'lng'])
        if g:
            self.lon_col.set(g)
        g = self.guess_col(['纬度', 'lat'])
        if g:
            self.lat_col.set(g)
        g = self.guess_col(['名称', '项目', '名字'])
        if g:
            self.name_col.set(g)
        g = self.guess_col(['类别', '产业', '行业', '类型'])
        if g:
            self.ind_col.set(g)
        g = (self.guess_col(['地理_省']) or self.guess_col(['地理_市'])
             or self.guess_col(['省', '地区', '区域']))
        if g:
            self.area_col.set(g)
        g = self.guess_col(['时间', '日期', '年份', '公布'])
        if g:
            self.time_col.set(g)
        self._render_collect()

    def _render_collect(self):
        for w in self.collect_box.winfo_children():
            w.destroy()
        st = self.st
        t = st.current()
        items = [
            ('数据', '%s　%d 行 × %d 列'
             % (t.name if t else '未命名', t.n_rows if t else 0,
                t.n_cols if t else 0), T.TXT),
            ('体检', '%d 个问题' % len(st.issues), T.GOLD if st.issues
             else T.TXT3),
            ('清洗', '%d 步' % len(st.session.log) if st.session else '未做',
             T.GREEN if st.session and st.session.log else T.TXT3),
            ('分析结果', '%d 项' % len(st.results), T.ACCENT),
            ('图表', '%d 张' % len(st.charts), T.CYAN),
        ]
        for label, val, col in items:
            row = tk.Frame(self.collect_box, bg=T.CARD)
            row.pack(fill='x', pady=2)
            tk.Label(row, text=label, bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), width=8, anchor='w').pack(side='left')
            tk.Label(row, text=val, bg=T.CARD, fg=col,
                     font=(T.FONT, 9, 'bold'), anchor='w').pack(side='left')

    # ------------------------------------------------------------------ 报告

    def _build_report(self):
        st = self.st
        if not st.has_data():
            self.app.say('先导入数据', 'warn')
            return
        p = W.ask_save(self.app, '%s.docx' % self.rep_title.get() or '报告.docx',
                       exts=(('Word 文档', '*.docx'), ('所有文件', '*.*')))
        if not p:
            return
        from core import report_docx
        r_title = self.rep_title.get() or '数据分析报告'
        r_sub = self.rep_sub.get() or ''
        src_name = os.path.basename(st.source_path) if st.source_path else ''

        def job():
            return report_docx.build_report(
                p, title=r_title, subtitle=r_sub, source=src_name,
                table=st.current(),
                issues=st.issues or None,
                session=st.session,
                analyses=st.results or None,
                charts=st.charts or None,
                appendix=[SOURCE_NOTE],
                author='数据工坊')

        def done(res):
            size = os.path.getsize(p) if os.path.exists(p) else 0
            self._add_out('Word 报告', p, size)
            self.app.say('报告已生成：%s' % p, 'ok')

        self.run_bg(job, done, self._err, text='正在生成 Word 报告…')

    # ------------------------------------------------------------------ 大屏

    def _build_dash(self):
        st = self.st
        lon, lat = self.lon_col.get(), self.lat_col.get()
        if not lon or not lat:
            self.app.say('经度列和纬度列都要选。没有坐标先去「地理编码」',
                         'warn')
            return
        t = st.current()
        from core import dashboard

        p = os.path.join(self._out_dir, '数据工坊大屏.html')
        from core.paths import asset_dir
        assets = asset_dir()
        prov = os.path.join(assets, 'cn_province.json')

        # 参数在主线程读出来
        c_lon = self.lon_col.get()
        c_lat = self.lat_col.get()
        c_val = self.val_col.get() or None
        c_ind = self.ind_col.get() or None
        c_area = self.area_col.get() or None
        c_name = self.name_col.get() or None
        c_time = self.time_col.get() or None
        dash_title = self.rep_title.get() or '数据工坊 · 分析大屏'
        dash_sub = self.rep_sub.get() or ''

        def job():
            data = dashboard.prepare_data(
                t, c_lon, c_lat, value_col=c_val, industry_col=c_ind,
                area_col=c_area, name_col=c_name, time_col=c_time)
            geo = None
            if os.path.exists(prov):
                bb = data['stats'].get('经度范围')
                if bb:
                    bbox = (bb[0] - 0.5, data['stats']['纬度范围'][0] - 0.5,
                            bb[1] + 0.5, data['stats']['纬度范围'][1] + 0.5)
                    geo = dashboard.load_geo(prov, bbox=bbox,
                                             simplify_tol=0.02)
                else:
                    geo = dashboard.load_geo(prov, simplify_tol=0.02)
            dashboard.build_dashboard(
                p, data,
                title=dash_title,
                subtitle=dash_sub,
                geo=geo, source=SOURCE_NOTE)
            return data

        def done(data):
            size = os.path.getsize(p) if os.path.exists(p) else 0
            self._add_out('数据大屏', p, size,
                          note='%d 个点 · %d 个类别 · %d 个区域'
                          % (data['stats'].get('点数', 0),
                             data['stats'].get('产业数', 0),
                             data['stats'].get('区域数', 0)))
            try:
                webbrowser.open(sysenv.file_uri(p))
            except Exception as e:
                print('[report] 打开浏览器失败：%s' % e)
            self.app.say('大屏已生成并在浏览器打开', 'ok')

        self.run_bg(job, done, self._err, text='正在生成数据大屏…')

    # ------------------------------------------------------------------ 输出

    def _add_out(self, kind, path, size, note=''):
        self._outs.append((kind, path, size, note))
        for w in self.out_box.winfo_children():
            w.destroy()
        for k, p, s, n in self._outs:
            card = tk.Frame(self.out_box, bg=T.CARD, highlightbackground=T.LINE,
                            highlightthickness=1)
            card.pack(fill='x', pady=4)
            inner = tk.Frame(card, bg=T.CARD)
            inner.pack(fill='x', padx=14, pady=12)
            top = tk.Frame(inner, bg=T.CARD)
            top.pack(fill='x')
            W.Badge(top, k, 'info').pack(side='left', padx=(0, 8))
            tk.Label(top, text=os.path.basename(p), bg=T.CARD, fg=T.TXT,
                     font=(T.FONT, 10, 'bold'), anchor='w').pack(side='left',
                                                                fill='x',
                                                                expand=True)
            tk.Label(top, text='%.1f KB' % (s / 1024.0), bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9)).pack(side='right')
            tk.Label(inner, text=p, bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8),
                     anchor='w', justify='left', wraplength=640).pack(
                fill='x', pady=(4, 0))
            if n:
                tk.Label(inner, text=n, bg=T.CARD, fg=T.CYAN,
                         font=(T.FONT, 8), anchor='w').pack(fill='x',
                                                            pady=(4, 0))
            btn = tk.Frame(inner, bg=T.CARD)
            btn.pack(fill='x', pady=(8, 0))
            ttk.Button(btn, text='打开', style='TButton',
                       command=lambda pp=p: self._open(pp)).pack(side='left')
            ttk.Button(btn, text='打开所在文件夹', style='Ghost.TButton',
                       command=lambda pp=p: self._open_dir(pp)).pack(
                side='left', padx=(6, 0))

    def _open(self, path):
        try:
            if path.lower().endswith(('.html', '.htm')):
                webbrowser.open(sysenv.file_uri(path))
                return
            ok, err = sysenv.open_path(path)
            if not ok:
                self._err(Exception(err))
        except Exception as e:
            self._err(e)

    def _open_dir(self, path):
        try:
            ok, err = sysenv.reveal_path(path)
            if not ok:
                self._err(Exception(err))
        except Exception as e:
            self._err(e)
