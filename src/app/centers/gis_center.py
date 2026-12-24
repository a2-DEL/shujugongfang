# -*- coding: utf-8 -*-
"""
gis_center.py —— GIS 空间分析
"""

import os
import tempfile
import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

FUNCS = [
    ('prepare', '生成空间数据', '把经纬度列变成空间对象',
     [('lon', '经度列', 'col'), ('lat', '纬度列', 'col'),
      ('crs', '坐标系', 'combo', ['WGS84', 'GCJ02'])]),
    ('cluster', '空间聚类', 'K-Means 或 DBSCAN，找聚集区',
     [('algo', '算法', 'combo', ['DBSCAN（自动半径）', 'DBSCAN（手动半径）',
                                  'K-Means']),
      ('eps', '半径（米）', 'entry', ''),
      ('min_samples', '最少点数', 'entry', '5'),
      ('k', 'K 值', 'entry', '5')]),
    ('stat', '空间自相关', "Moran's I / LISA / Gi* / Geary's C",
     [('value', '分析字段（数值）', 'num'),
      ('wtype', '权重矩阵', 'combo', ['knn', 'queen', 'rook', 'distance']),
      ('k', 'KNN 邻居数', 'entry', '8'),
      ('threshold', '距离阈值（米）', 'entry', '5000')]),
    ('distance', '距离测算', '最近邻、距离矩阵、平均最近邻',
     [('method', '算法', 'combo', ['planar', 'geodesic']),
      ('k', '最近邻个数', 'entry', '1')]),
    ('buffer', '缓冲区', '按半径生成影响范围',
     [('radius', '半径（米）', 'entry', '1000'),
      ('dissolve', '合并', 'combo', ['否', '是'])]),
    ('overlay', '空间叠加', '统计每个行政区里有多少点',
     [('level', '行政区级别', 'combo', ['省', '地市', '区县']),
      ('value', '统计字段（可不选）', 'col')]),
    ('maps', '专题制图', '分级设色 / 热力 / 聚类 / 符号',
     [('value', '数值字段（可不选）', 'num'),
      ('label', '标签字段（可不选）', 'col')]),
]

W_CN = {'knn': 'K 近邻', 'queen': 'Queen 邻接', 'rook': 'Rook 邻接',
        'distance': '距离阈值'}


class GisCenter(CenterBase):
    title = 'GIS 空间分析'
    subtitle = '聚类、空间统计、距离、缓冲区、叠加、专题图'

    def _build(self):
        self._fields = {}
        self._cur = None
        self._out_dir = os.path.join(tempfile.gettempdir(), 'dw_gis')
        os.makedirs(self._out_dir, exist_ok=True)
        self._last_gdf = None

        left, right = self.two_col(left_w=390)

        c = W.Card(left, title='空间数据', subtitle='先做这一步')
        c.pack(fill='x', pady=(0, 12))
        self.gdf_lbl = tk.Label(c.inner, text='还没有空间数据',
                                bg=T.CARD, fg=T.TXT2, font=(T.FONT, 9),
                                anchor='w', justify='left', wraplength=330)
        self.gdf_lbl.pack(fill='x')
        self.btn_prep = ttk.Button(c.inner, text='生成空间数据',
                                   style='Accent.TButton',
                                   command=self._prepare)
        self.btn_prep.pack(fill='x', pady=(8, 0))

        c2 = W.Card(left, title='分析功能', subtitle='6 项')
        c2.pack(fill='x', pady=(0, 12))
        grid = tk.Frame(c2.inner, bg=T.CARD)
        grid.pack(fill='x')
        self._fbtns = {}
        for i, f in enumerate(FUNCS[1:]):
            b = tk.Label(grid, text=f[1], bg=T.CARD, fg=T.TXT2,
                         font=(T.FONT, 10), anchor='w', padx=8, pady=6,
                         cursor='hand2', width=11)
            b.grid(row=i // 2, column=i % 2, sticky='ew', padx=2, pady=2)
            b.bind('<Button-1>', lambda e, ff=f: self._pick(ff))
            self._fbtns[f[0]] = b
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        c3 = W.Card(left, title='参数')
        c3.pack(fill='x')
        self.form = tk.Frame(c3.inner, bg=T.CARD)
        self.form.pack(fill='x')

        rc = W.Card(right, title='结果')
        rc.pack(fill='both', expand=True)
        self.empty_result = W.EmptyState(
            rc.inner, icon='◎', title='还没有结果',
            hint='左边先点「生成空间数据」，再选一项分析，最后点「执行」')
        self.empty_result.pack(fill='both', expand=True)
        self.note_lbl = W.NoteBox(rc.inner, height=6)
        self.note_lbl.pack(fill='x', pady=(0, 8))
        self.img_box = tk.Frame(rc.inner, bg=T.CARD)
        self.img_box.pack(fill='x')
        self.tbl = W.DataTable(rc.inner, columns=[], height=12)
        self.tbl.pack(fill='both', expand=True)

        bar = tk.Frame(self.foot, bg=T.BG)
        bar.pack(fill='x', pady=(12, 0))
        bar.after(0, lambda b=bar: self._polish_bar(b))
        ttk.Button(bar, text='执行', style='Accent.TButton',
                   command=self._run).pack(side='left')
        ttk.Button(bar, text='导出空间数据…', style='TButton',
                   command=self._export_gdf).pack(side='left', padx=(8, 0))
        ttk.Button(bar, text='下一步：产业经济分析 →',
                   style='Accent.TButton',
                   command=lambda: self.app.show('industry')).pack(
            side='right')

    # ------------------------------------------------------------------

    def refresh(self, what=None):
        if not self.require_data():
            return
        cols = self.columns()
        nums = self.num_columns()
        if self._cur:
            self._pick(self._cur)
        g = self.st.gdf
        if g is not None:
            self.gdf_lbl.configure(
                text='已有空间数据：%d 个要素，坐标系 %s'
                % (len(g), str(g.crs)))
        else:
            self.gdf_lbl.configure(text='还没有空间数据。点下面的按钮生成。')

    def _pick(self, f):
        self._cur = f
        for k, b in self._fbtns.items():
            on = (k == f[0])
            self._safe(b, bg=T.ACCENT if on else T.CARD,
                        fg=T.TXT_ON_ACCENT if on else T.TXT2)
        self.clear(self.form)
        self._fields = {}
        tk.Label(self.form, text=f[2], bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9), anchor='w', wraplength=330).pack(
            fill='x', pady=(0, 10))
        cols = self.columns()
        nums = self.num_columns()
        for spec in f[3]:
            key, label, kind = spec[0], spec[1], spec[2]
            default = spec[3] if len(spec) > 3 else None
            box = tk.Frame(self.form, bg=T.CARD)
            box.pack(fill='x', pady=(0, 8))
            tk.Label(box, text=label, bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), anchor='w').pack(fill='x', pady=(0, 3))
            if kind in ('col', 'num'):
                var = tk.StringVar()
                vals = (nums if kind == 'num' else cols) or cols
                ttk.Combobox(box, textvariable=var, values=vals,
                             state='readonly').pack(fill='x')
                if vals:
                    var.set(vals[0])
                self._fields[key] = ('col', var)
            elif kind == 'combo':
                var = tk.StringVar(value=default[0])
                ttk.Combobox(box, textvariable=var, values=default,
                             state='readonly').pack(fill='x')
                self._fields[key] = ('combo', var)
            else:
                var = tk.StringVar(value=default or '')
                ttk.Entry(box, textvariable=var).pack(fill='x')
                self._fields[key] = ('entry', var)

    def _val(self, key, default=None):
        it = self._fields.get(key)
        if not it:
            return default
        return it[1].get()

    # ------------------------------------------------------------------ 准备

    def _prepare(self):
        t = self.table()
        lon = self.guess_col(['经度', 'lon', 'lng'])
        lat = self.guess_col(['纬度', 'lat'])
        if not lon or not lat:
            self.app.say('表里没有经纬度列。先去「地理编码」把地址转成坐标',
                         'warn')
            return
        crs = self._val('crs', 'WGS84') if self._cur and \
            self._cur[0] == 'prepare' else 'WGS84'
        from core import gis

        def job():
            return gis.table_to_gdf(t, lon, lat, crs=crs)

        def done(gdf):
            self.st.set_gdf(gdf)
            self._last_gdf = gdf
            self.gdf_lbl.configure(text='已有空间数据：%d 个要素，坐标系 %s'
                                  % (len(gdf), str(gdf.crs)))
            self.app.say('空间数据就绪：%d 个点' % len(gdf), 'ok')

        self.run_bg(job, done, self._err, text='正在生成空间数据…')

    def _need_gdf(self):
        if self.st.gdf is None:
            self._prepare()
            return None
        return self.st.gdf

    # ------------------------------------------------------------------ 执行

    def _run(self):
        f = self._cur
        if f is None:
            self.app.say('先选一个功能', 'warn')
            return
        key = f[0]
        if key == 'prepare':
            self._prepare()
            return
        gdf = self._need_gdf()
        if gdf is None:
            return
        from core import gis, spatial, thematic

        # 参数必须在主线程读出来，后台线程不能碰 tkinter 变量
        params = {k: self._val(k) for k in self._fields}

        def job():
            return self._dispatch(key, gdf, gis, spatial, thematic, params)

        def done(res):
            try:
                kind = res.get('kind')
                if kind == 'table':
                    self._show_table(res['header'], res['rows'],
                                     res.get('note', ''))
                elif kind == 'image':
                    self._show_image(res['path'], res.get('note', ''))
                    if res.get('title'):
                        self.st.add_chart(res['title'], res['path'],
                                          res.get('note', ''))
                elif kind == 'both':
                    self._show_image(res['path'], res.get('note', ''))
                    self._show_table(res['header'], res['rows'], '')
                    if res.get('title'):
                        self.st.add_chart(res['title'], res['path'], '')
                self.app.say(res.get('msg', '完成'), 'ok')
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.app.say('结果显示失败：%s' % e, 'bad')

        def err(e, tb=None):
            import traceback
            traceback.print_exc()
            self._err(e, tb)

        self.run_bg(job, done, err, text='正在计算…')

    def _dispatch(self, key, gdf, gis, spatial, thematic, p):
        def v(name, default=None):
            return p.get(name, default)

        if key == 'cluster':
            algo = v('algo')
            ms = int(v('min_samples') or 5)
            if algo.startswith('K-Means'):
                k = int(v('k') or 5)
                r = spatial.kmeans_spatial(gdf, k=k)
                return self._pack(r, 'K-Means 聚类')
            auto = algo.startswith('DBSCAN（自动')
            eps = None
            if not auto:
                eps = float(v('eps') or 1000)
            r = spatial.dbscan_spatial(gdf, eps=eps, min_samples=ms,
                                       auto_eps=auto)
            return self._pack(r, 'DBSCAN 聚类')

        if key == 'stat':
            col = v('value')
            if not col:
                raise ValueError('请选择分析字段')
            wt = v('wtype', 'knn')
            k = int(v('k') or 8)
            th = float(v('threshold') or 5000)
            res = []
            g1 = spatial.moran_global(gdf, col, wtype=wt, k=k, threshold=th)
            res.append(('全局 Moran\'s I', g1))
            g2 = spatial.moran_local(gdf, col, wtype=wt, k=k, threshold=th)
            res.append(('局部 LISA', g2))
            g3 = spatial.getis_ord(gdf, col, wtype=wt, k=k, threshold=th)
            res.append(('Getis-Ord Gi*', g3))
            g4 = spatial.geary_c(gdf, col, wtype=wt, k=k, threshold=th)
            res.append(("Geary's C", g4))
            return self._pack_multi(res, '空间自相关（%s）' % W_CN.get(wt, wt))

        if key == 'distance':
            m = v('method', 'planar')
            k = int(v('k') or 1)
            r = spatial_dummy(gdf, gis, m, k)
            return r

        if key == 'buffer':
            radius = float(v('radius') or 1000)
            dis = v('dissolve') == '是'
            buf = gis.buffer_gdf(gdf, radius, dissolve=dis)
            path = os.path.join(self._out_dir, 'buffer.png')
            thematic.buffer_map(gdf, buf, path, title='%d 米缓冲区' % radius)
            return {'kind': 'image', 'path': path,
                    'title': '%d 米缓冲区' % radius,
                    'note': '缓冲区共 %d 个要素，合并=%s' % (len(buf), dis),
                    'msg': '缓冲区生成完成'}

        if key == 'overlay':
            return self._overlay(gdf, gis, v('level', '省'),
                                 v('value') or None)

        if key == 'maps':
            val = v('value') or None
            lab = v('label') or None
            src = gdf
            extra = ''
            n_total = len(gdf)
            # 点位太多时抽样出图：几千个点画上去既慢又糊，看不出规律
            if n_total > 1500 and 'Point' in set(gdf.geom_type.unique()):
                try:
                    src = gdf.sample(1500, random_state=42)
                    extra = '（原始 %d 个点，为出图清晰随机抽样 1500 个）' % n_total
                except Exception:
                    src = gdf
            out = thematic.auto_maps(src, self._out_dir, prefix='map',
                                     value_col=val, label_col=lab)
            if not out:
                raise ValueError('当前数据画不出专题图')
            title, path = out[0]
            return {'kind': 'image', 'path': path, 'title': title,
                    'note': '共生成 %d 张，这里显示第一张%s' % (len(out), extra),
                    'msg': '已生成 %d 张专题图' % len(out)}

        raise ValueError('未实现的功能：%s' % key)

    # ------------------------------------------------------------------ 打包

    def _pack(self, r, title):
        """SpatialResult → 界面可展示的结构。"""
        header = getattr(r, 'header', None) or []
        rows = getattr(r, 'rows', None) or []
        note = _as_text(getattr(r, 'note', ''))
        summary = _as_text(getattr(r, 'summary', ''))
        return {'kind': 'table', 'header': header, 'rows': rows,
                'note': (summary + '\n' + note).strip(), 'msg': title}

    def _pack_multi(self, items, title):
        header = None
        rows = []
        notes = []
        for name, r in items:
            if r is None:
                continue
            h = getattr(r, 'header', None) or []
            rr = getattr(r, 'rows', None) or []
            s = _as_text(getattr(r, 'summary', ''))
            n = _as_text(getattr(r, 'note', ''))
            notes.append('【%s】%s' % (name, s))
            if n:
                notes.append('　' + n)
            if rr:
                if header is None:
                    header = ['项目'] + list(h)
                rows.append(['— %s —' % name] + [''] * (len(header) - 1))
                for row in rr[:40]:
                    row = list(row)[:len(header) - 1]
                    row += [''] * (len(header) - 1 - len(row))
                    rows.append([name] + row)
        if header is None:
            header = ['项目', '结果']
            for name, r in items:
                if r is not None:
                    rows.append([name, _as_text(getattr(r, 'summary', ''))[:300]])
        return {'kind': 'table', 'header': header, 'rows': rows,
                'note': '\n'.join(notes), 'msg': title}

    def _overlay(self, gdf, gis, level='省', value=None):
        """点落面统计：每个行政区有多少点。"""
        import geopandas as gpd
        from core import gis as G
        from core.paths import asset_dir
        assets = asset_dir()
        path = {'省': os.path.join(assets, 'cn_province.json'),
                '地市': os.path.join(assets, 'cn_city.json')}.get(level)
        if not path or not os.path.exists(path):
            raise ValueError('找不到%s级边界文件' % level)
        # read_vector 返回 [(图层名, GeoDataFrame)]，这里只要第一层的表
        layers = G.read_vector(path)
        if not layers:
            raise ValueError('%s级边界文件里没有图层' % level)
        poly = layers[0][1]
        poly = G.to_geographic(poly)
        pts = G.to_geographic(gdf)
        joined = gpd.sjoin(pts, poly, how='left', predicate='within')
        name_col = None
        for c in ('name', 'NAME', '市', '省'):
            if c in joined.columns:
                name_col = c
                break
        if name_col is None:
            name_col = poly.columns[0]
        counts = joined[name_col].astype(str).value_counts()
        rows = [[k, int(v)] for k, v in counts.items()]
        return {'kind': 'table', 'header': ['行政区', '点数'], 'rows': rows,
                'note': '共覆盖 %d 个%s' % (len(rows), level),
                'msg': '叠加完成：%d 个%s' % (len(rows), level)}

    # ------------------------------------------------------------------ 展示

    def _clear_empty(self):
        w = getattr(self, 'empty_result', None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.destroy()
            except Exception:
                pass
            self.empty_result = None

    def _show_table(self, header, rows, note=''):
        self._clear_empty()
        self.note_lbl.set_text(note or '')
        self.tbl.set_columns(list(header))
        self.tbl.set_rows([list(r) for r in rows], max_rows=600)

    def _show_image(self, path, note=''):
        self._clear_empty()
        for w in self.img_box.winfo_children():
            w.destroy()
        self.note_lbl.set_text(note or '')
        if not os.path.exists(path):
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(path)
            im.thumbnail((780, 400))
            ph = ImageTk.PhotoImage(im)
            lbl = tk.Label(self.img_box, image=ph, bg=T.CARD)
            lbl.image = ph
            lbl.pack(pady=4)
        except Exception as e:
            tk.Label(self.img_box, text='预览失败：%s' % e, bg=T.CARD,
                     fg=T.RED, font=(T.FONT, 9)).pack()

    def _export_gdf(self):
        if self.st.gdf is None:
            self.app.say('还没有空间数据', 'warn')
            return
        p = W.ask_save(self.app, '空间数据.geojson',
                       exts=(('GeoJSON', '*.geojson'), ('Shapefile', '*.shp'),
                             ('所有文件', '*.*')))
        if not p:
            return
        from core import gis
        try:
            gis.write_vector(self.st.gdf, p)
            self.app.say('已导出：%s' % p, 'ok')
        except Exception as e:
            self._err(e)


def spatial_dummy(gdf, gis, method, k):
    """距离测算打包。"""
    r = gis.nearest_neighbor(gdf, k=k, method=method)
    header = getattr(r, 'header', None) or []
    rows = getattr(r, 'rows', None) or []
    note = _as_text(getattr(r, 'note', ''))
    summary = _as_text(getattr(r, 'summary', ''))
    return {'kind': 'table', 'header': header, 'rows': rows,
            'note': (summary + '\n' + note).strip(), 'msg': '距离测算完成'}


def _as_text(v, max_items=10):
    """把结果对象的摘要字段统一转成可显示的文本。

    嵌套的 dict / list（例如权重矩阵详情、簇中心坐标）不展开，
    否则一行文字会撑爆界面。
    """
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        parts = []
        for k, x in v.items():
            if isinstance(x, (dict, list, tuple)):
                continue
            parts.append('%s：%s' % (k, _fmt_num(x)))
            if len(parts) >= max_items:
                break
        return '　'.join(parts)
    if isinstance(v, (list, tuple)):
        return '　'.join(_as_text(x) for x in v[:max_items])
    return str(v)


def _fmt_num(v):
    if isinstance(v, float):
        return ('%.4f' % v).rstrip('0').rstrip('.')
    return str(v)
