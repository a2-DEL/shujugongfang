# -*- coding: utf-8 -*-
"""
geocode_center.py —— 地理编码

正向：地址 → 经纬度（离线行政区划库）
逆向：经纬度 → 省市区
坐标转换：GCJ-02 / WGS84 / BD-09 互转
"""

import os
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase


class GeocodeCenter(CenterBase):
    title = '地理编码'
    subtitle = '地址转经纬度，完全离线，不联网、不限次'

    def _build(self):
        left, right = self.two_col(left_w=400)

        # 正向
        c = W.Card(left, title='正向地理编码', subtitle='地址 → 经纬度')
        c.pack(fill='x', pady=(0, 12))
        self.addr_col = W.ColumnPicker(c.inner, '地址列')
        self.addr_col.pack(fill='x', pady=(0, 8))
        self.out_crs = W.ColumnPicker(c.inner, '输出坐标系', width=10,
                                      values=['WGS84', 'GCJ02', 'BD09'])
        self.out_crs.pack(fill='x', pady=(0, 10))
        tk.Label(c.inner, text='会在表后面追加：省 / 市 / 区县 / 经度 / 纬度 / '
                              '置信度 / 状态 七列',
                 bg=T.CARD, fg=T.TXT3, font=(T.FONT, 8), anchor='w',
                 justify='left', wraplength=330).pack(fill='x', pady=(0, 10))
        ttk.Button(c.inner, text='开始编码', style='Accent.TButton',
                   command=self._forward).pack(fill='x')

        # 逆向
        c2 = W.Card(left, title='逆向地理编码', subtitle='经纬度 → 省市区')
        c2.pack(fill='x', pady=(0, 12))
        self.lon_col = W.ColumnPicker(c2.inner, '经度列')
        self.lon_col.pack(fill='x', pady=(0, 8))
        self.lat_col = W.ColumnPicker(c2.inner, '纬度列')
        self.lat_col.pack(fill='x', pady=(0, 10))
        ttk.Button(c2.inner, text='开始逆编码', style='TButton',
                   command=self._reverse).pack(fill='x')

        # 坐标转换
        c3 = W.Card(left, title='坐标系转换', subtitle='单点换算')
        c3.pack(fill='x')
        r = tk.Frame(c3.inner, bg=T.CARD)
        r.pack(fill='x')
        self.lon_var = tk.StringVar()
        self.lat_var = tk.StringVar()
        ttk.Entry(r, textvariable=self.lon_var, width=13).pack(side='left')
        ttk.Entry(r, textvariable=self.lat_var, width=13).pack(side='left',
                                                              padx=6)
        ttk.Button(r, text='换算', style='TButton',
                   command=self._convert).pack(side='left')
        self.conv_lbl = tk.Label(c3.inner, text='', bg=T.CARD, fg=T.TXT2,
                                 font=(T.MONO, 9), anchor='w', justify='left')
        self.conv_lbl.pack(fill='x', pady=(8, 0))

        # 右：结果
        rc = W.Card(right, title='编码结果')
        rc.pack(fill='both', expand=True)
        self.stat_row = tk.Frame(rc.inner, bg=T.CARD)
        self.stat_row.pack(fill='x', pady=(0, 10))
        self.tbl = W.DataTable(rc.inner, columns=[], height=16)
        self.tbl.pack(fill='both', expand=True)

        bar = tk.Frame(self.foot, bg=T.BG)
        bar.pack(fill='x', pady=(12, 0))
        bar.after(0, lambda b=bar: self._polish_bar(b))
        self.fail_lbl = tk.Label(bar, text='', bg=T.BG, fg=T.TXT2,
                                 font=(T.FONT, 9))
        self.fail_lbl.pack(side='left')
        ttk.Button(bar, text='导出失败清单…', style='Ghost.TButton',
                   command=self._export_fail).pack(side='left', padx=(10, 0))
        ttk.Button(bar, text='下一步：GIS 空间分析 →',
                   style='Accent.TButton',
                   command=lambda: self.app.show('gis')).pack(side='right')

        self._stats = None
        self._fails = []

    def refresh(self, what=None):
        if not self.require_data():
            return
        cols = self.columns()
        self.addr_col.set_values(cols)
        self.lon_col.set_values(cols)
        self.lat_col.set_values(cols)
        g = self.guess_col(['地址', '地点', '位置', '申报地区', '所属地区',
                            '省市区'])
        if g:
            self.addr_col.set(g)
        g = self.guess_col(['经度', 'lon', 'lng', 'x'])
        if g:
            self.lon_col.set(g)
        g = self.guess_col(['纬度', 'lat', 'y'])
        if g:
            self.lat_col.set(g)
        self._render_table()

    def _render_table(self):
        t = self.table()
        if t is None:
            return
        self.tbl.set_columns(list(t.header))
        self.tbl.set_rows([list(r) for r in t.rows[:300]], max_rows=300)

    # ------------------------------------------------------------------ 正向

    def _forward(self):
        col = self.addr_col.get()
        if not col:
            self.app.say('先选地址列', 'warn')
            return
        t = self.table()
        crs = self.out_crs.get() or 'WGS84'
        from core import geocode

        def job():
            idx = geocode.get_index()
            new_t, stat = geocode.geocode_table(t, col, index=idx,
                                                out_crs=crs)
            return new_t, stat

        def done(res):
            new_t, stat = res
            self.st.table = new_t
            if self.st.session is not None:
                self.st.session.table = new_t
            self._stats = stat
            self._fails = stat.get('failed') or []
            self._render_stats(stat)
            self._render_table()
            self.st.notify('geo')
            self.app.say('编码完成：成功 %d 条' % stat.get('ok', 0), 'ok')

        self.run_bg(job, done, self._err, text='正在地理编码…')

    def _render_stats(self, stat):
        for w in self.stat_row.winfo_children():
            w.destroy()
        total = stat.get('total', 0)
        ok = stat.get('ok', 0)
        partial = stat.get('partial', 0)
        manual = stat.get('manual', 0)
        fail = stat.get('fail', 0)
        rate = (ok + partial + manual) / total * 100 if total else 0
        for label, val, sub, col in (
                ('总地址数', str(total), '', T.TXT),
                ('完全命中', str(ok), '省市区齐全', T.GREEN),
                ('部分命中', str(partial + manual), '缺一级', T.GOLD),
                ('未命中', str(fail), '需要人工补', T.RED if fail else T.TXT3),
                ('成功率', '%.1f%%' % rate, '含部分命中', T.ACCENT)):
            k = W.KPI(self.stat_row, label, val, sub, col)
            k.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.fail_lbl.configure(
            text='%d 条地址没匹配上，可以导出清单后手动补坐标'
            % len(self._fails) if self._fails else '所有地址都匹配上了')

    def _export_fail(self):
        if not self._fails:
            self.app.say('没有失败记录', 'info')
            return
        p = W.ask_save(self.app, '地理编码失败清单.csv',
                       exts=(('CSV 文件', '*.csv'), ('所有文件', '*.*')))
        if not p:
            return
        import csv
        try:
            with open(p, 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.writer(f)
                w.writerow(['行号', '地址', '原因'])
                for it in self._fails:
                    if isinstance(it, dict):
                        w.writerow([it.get('row', ''), it.get('address', ''),
                                    it.get('reason', '')])
                    else:
                        w.writerow(['', str(it), ''])
            self.app.say('已导出 %d 条失败记录' % len(self._fails), 'ok')
        except Exception as e:
            self._err(e)

    # ------------------------------------------------------------------ 逆向

    def _reverse(self):
        lon, lat = self.lon_col.get(), self.lat_col.get()
        if not lon or not lat:
            self.app.say('经度列和纬度列都要选', 'warn')
            return
        t = self.table()
        from core import geocode

        def job():
            return geocode.reverse_table(t, lon, lat)

        def done(res):
            new_t = res[0] if isinstance(res, tuple) else res
            stat = res[1] if isinstance(res, tuple) and len(res) > 1 else {}
            self.st.table = new_t
            if self.st.session is not None:
                self.st.session.table = new_t
            self._render_stats(stat if stat else {
                'total': new_t.n_rows, 'ok': new_t.n_rows,
                'partial': 0, 'fail': 0, 'success_rate': 100})
            self._render_table()
            self.st.notify('geo')
            self.app.say('逆编码完成', 'ok')

        self.run_bg(job, done, self._err, text='正在逆地理编码…')

    # ------------------------------------------------------------------ 转换

    def _convert(self):
        try:
            lon = float(self.lon_var.get())
            lat = float(self.lat_var.get())
        except Exception:
            self.app.say('经纬度要填数字', 'warn')
            return
        from core import geocode
        lines = []
        for src, dst in (('WGS84', 'GCJ02'), ('GCJ02', 'WGS84'),
                         ('WGS84', 'BD09'), ('BD09', 'WGS84')):
            try:
                a, b = geocode.convert(lat, lon, src, dst)
                lines.append('%s → %s : %.6f, %.6f' % (src, dst, b, a))
            except Exception as e:
                lines.append('%s → %s : 失败 %s' % (src, dst, e))
        self.conv_lbl.configure(text='\n'.join(lines))
