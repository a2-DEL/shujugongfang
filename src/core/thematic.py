# -*- coding: utf-8 -*-
"""
thematic.py —— GIS 专题制图

六种专题图，全部输出 PNG（可进 Word 报告）：

  1. 分级设色图 choropleth      —— 面数据的数值分布
  2. 比例符号图 proportional    —— 点数据的数值大小
  3. 点密度图 dot_density       —— 面内点的分布
  4. KDE 热力图 heatmap         —— 点密度连续表达
  5. 聚类结果图 cluster_map     —— DBSCAN / K-Means 结果
  6. 缓冲区图 buffer_map        —— 距离圈

地图要素（必须有的三样）：
  · 指北针
  · 比例尺
  · 图例 + 数据来源标注

坐标系：底图绘制前统一转 EPSG:4326；比例尺按纬度做米/度换算。
"""

from __future__ import annotations

import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager, patches, patheffects

# --------------------------------------------------------------------------
# 中文字体
# --------------------------------------------------------------------------

_CN_FONTS = ['Microsoft YaHei', '微软雅黑', 'SimHei', '黑体',
             'PingFang SC', 'Hiragino Sans GB', 'STHeiti',
             'Noto Sans CJK SC', 'Noto Sans SC', 'Source Han Sans SC',
             'WenQuanYi Micro Hei', 'Droid Sans Fallback']


def setup_font():
    """让 matplotlib 能显示中文。只做一次。返回是否找到可用中文字体。

    字体探测与登记统一复用 charts.setup_font()（已覆盖 Windows / macOS / Linux
    三个平台的字体文件与字体族名），这里只同步 rcParams，避免两处实现不一致。
    """
    if getattr(setup_font, '_done', False):
        return getattr(setup_font, '_ok', True)
    ok = False
    try:
        from . import charts
        name = charts.setup_font()
        if name:
            plt.rcParams['font.sans-serif'] = [name] + [
                f for f in plt.rcParams['font.sans-serif'] if f != name]
            ok = True
    except Exception:
        # 兜底：至少保证负号不是方块
        try:
            have = {f.name for f in font_manager.fontManager.ttflist}
            for name in _CN_FONTS:
                if name in have:
                    plt.rcParams['font.sans-serif'] = [name] + plt.rcParams['font.sans-serif']
                    ok = True
                    break
        except Exception:
            ok = False
    plt.rcParams['axes.unicode_minus'] = False
    setup_font._done = True
    setup_font._ok = ok
    return ok


class ThematicError(Exception):
    """制图错误。"""


# --------------------------------------------------------------------------
# 地图装饰
# --------------------------------------------------------------------------

def _north_arrow(ax, x=0.93, y=0.90, size=0.07):
    """指北针。"""
    ax.annotate('', xy=(x, y + size), xytext=(x, y),
                xycoords='axes fraction',
                arrowprops=dict(arrowstyle='-|>', color='#2c3e50', lw=1.6))
    ax.text(x, y + size + 0.015, 'N', transform=ax.transAxes,
            ha='center', va='bottom', fontsize=11, fontweight='bold',
            color='#2c3e50')


def _scale_bar(ax, km=10, loc='lower left', pad=0.04):
    """按当前坐标范围画比例尺。必须在等距投影（EPSG:4326）下用。"""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    lat_mid = (y0 + y1) / 2.0
    import math
    deg_per_km = 1.0 / (111.32 * math.cos(math.radians(lat_mid)))
    if deg_per_km * km > (x1 - x0) * 0.45:
        # 太长就自动缩短
        for cand in (50, 20, 10, 5, 2, 1, 0.5):
            if deg_per_km * cand <= (x1 - x0) * 0.3:
                km = cand
                break
    dx = deg_per_km * km
    if loc == 'lower left':
        sx, sy = x0 + (x1 - x0) * pad, y0 + (y1 - y0) * pad
    else:
        sx, sy = x1 - (x1 - x0) * pad - dx, y0 + (y1 - y0) * pad
    ax.plot([sx, sx + dx], [sy, sy], color='#2c3e50', lw=3, solid_capstyle='butt',
            zorder=6)
    ax.text(sx + dx / 2, sy + (y1 - y0) * 0.012, '%g 公里' % km,
            ha='center', va='bottom', fontsize=8.5, color='#2c3e50', zorder=7,
            path_effects=[patheffects.withStroke(linewidth=2.6, foreground='white')])
    return km


def _frame(ax, title='', source='', note=''):
    ax.set_title(title, fontsize=14, fontweight='bold', pad=12, color='#1f3864')
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    for s in ('left', 'bottom'):
        ax.spines[s].set_color('#c8d0da')
    ax.tick_params(labelsize=8, colors='#7a8591', length=2)
    # 默认的 "Geodetic longitude [degree]" 是英文，必须换掉
    ax.set_xlabel('经度', fontsize=9, color='#7a8591', labelpad=2)
    ax.set_ylabel('纬度', fontsize=9, color='#7a8591', labelpad=2)
    if source:
        ax.text(0.0, -0.105, source, transform=ax.transAxes, fontsize=7.5,
                color='#8a929c', va='top')
    if note:
        ax.text(1.0, -0.105, note, transform=ax.transAxes, fontsize=7.5,
                color='#8a929c', va='top', ha='right')


def _finish(fig, path, dpi=160):
    if not path:
        raise ThematicError('必须指定输出路径')
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    fig.tight_layout()
    try:
        fig.savefig(path, dpi=dpi, bbox_inches='tight', facecolor='white')
    except Exception as e:
        plt.close(fig)
        raise ThematicError('保存图片失败：%s' % e)
    plt.close(fig)
    return path


def _as_wgs(gdf):
    """转成 EPSG:4326 用于绘图。"""
    if gdf.crs is None:
        raise ThematicError('数据没有坐标系信息，无法制图。请先确认坐标系。')
    if gdf.crs.to_epsg() == 4326:
        return gdf
    return gdf.to_crs('EPSG:4326')


def _numeric(gdf, col):
    import numpy as np
    if col not in gdf.columns:
        raise ThematicError('未找到列：%s' % col)
    v = []
    for x in gdf[col]:
        try:
            v.append(float(str(x).strip().replace(',', '')))
        except Exception:
            v.append(float('nan'))
    return np.array(v)


# --------------------------------------------------------------------------
# 1. 分级设色图
# --------------------------------------------------------------------------

def choropleth(gdf, value_col, path, title='', scheme='quantile', k=5,
               cmap='YlOrRd', base=None, source='', legend_title=None):
    """面数据分级设色图。

    scheme : quantile 等频 / equal 等距 / jenks 自然间断（无第三方库时退化为等距）
    """
    setup_font()
    import numpy as np
    import geopandas as gpd

    g = _as_wgs(gdf)
    vals = _numeric(g, value_col)
    valid = vals[~np.isnan(vals)]
    if len(valid) == 0:
        raise ThematicError('列 %s 没有任何可用数值' % value_col)

    if scheme == 'quantile':
        qs = np.linspace(0, 100, k + 1)
        breaks = [np.percentile(valid, q) for q in qs]
    else:
        breaks = list(np.linspace(valid.min(), valid.max(), k + 1))
    breaks = sorted(set(round(float(b), 6) for b in breaks))
    if len(breaks) < 3:
        breaks = [float(valid.min()), float(valid.mean()), float(valid.max())]
    k = len(breaks) - 1

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass

    # 分级绘制，天然形成图例
    cmap_obj = plt.get_cmap(cmap)
    labels = []
    for i in range(k):
        lo, hi = breaks[i], breaks[i + 1]
        if i == k - 1:
            sel = (vals >= lo) & (vals <= hi)
            lab = '%g ~ %g' % (lo, hi)
        else:
            sel = (vals >= lo) & (vals < hi)
            lab = '%g ~ %g' % (lo, hi)
        color = cmap_obj((i + 0.5) / k)
        sub = g[sel]
        if len(sub):
            sub.plot(ax=ax, color=color, edgecolor='#ffffff', linewidth=0.6)
        labels.append((lab, color, int(sel.sum())))

    handles = [patches.Patch(facecolor=c, edgecolor='#ffffff', label='%s（%d 个）' % (l, n))
               for l, c, n in labels]
    # 图例放图外右侧，避免压住右下角的要素
    ax.legend(handles=handles, title=legend_title or value_col,
              loc='center left', bbox_to_anchor=(1.01, 0.5),
              fontsize=8.5, title_fontsize=9, frameon=True, framealpha=0.95,
              edgecolor='#d5dbe3')

    ax.set_xlim(g.total_bounds[0] - (g.total_bounds[2] - g.total_bounds[0]) * 0.05,
                g.total_bounds[2] + (g.total_bounds[2] - g.total_bounds[0]) * 0.05)
    ax.set_ylim(g.total_bounds[1] - (g.total_bounds[3] - g.total_bounds[1]) * 0.05,
                g.total_bounds[3] + (g.total_bounds[3] - g.total_bounds[1]) * 0.05)
    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '%s 空间分布' % value_col, source,
           '分级方式：%s，共 %d 级' % ('等频' if scheme == 'quantile' else '等距', k))
    return _finish(fig, path)


# --------------------------------------------------------------------------
# 2. 比例符号图
# --------------------------------------------------------------------------

def proportional_symbols(gdf, value_col, path, title='', cmap='Blues',
                         base=None, source='', size_scale=420):
    """点数据按数值大小画圆。"""
    setup_font()
    import numpy as np

    g = _as_wgs(gdf)
    vals = _numeric(g, value_col)
    if np.isnan(vals).all():
        raise ThematicError('列 %s 没有任何可用数值' % value_col)
    vmax = np.nanmax(vals)
    vmin = np.nanmin(vals)
    rng = vmax - vmin if vmax > vmin else 1.0

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass

    g.plot(ax=ax, color='#c9d3de', markersize=6, alpha=0.6)
    sizes = (vals - vmin) / rng * size_scale + 18
    sizes = np.where(np.isnan(vals), 0, sizes)
    sc = ax.scatter(g.geometry.x, g.geometry.y, s=sizes, c=vals, cmap=cmap,
                    alpha=0.78, edgecolors='#ffffff', linewidths=0.6, zorder=3)
    cb = fig.colorbar(sc, ax=ax, shrink=0.72, pad=0.02)
    cb.set_label(value_col, fontsize=9)
    cb.ax.tick_params(labelsize=8)

    ax.set_xlim(g.total_bounds[0] - (g.total_bounds[2] - g.total_bounds[0]) * 0.08,
                g.total_bounds[2] + (g.total_bounds[2] - g.total_bounds[0]) * 0.08)
    ax.set_ylim(g.total_bounds[1] - (g.total_bounds[3] - g.total_bounds[1]) * 0.08,
                g.total_bounds[3] + (g.total_bounds[3] - g.total_bounds[1]) * 0.08)
    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '%s 规模分布' % value_col, source,
           '圆面积与数值成正比，共 %d 个要素' % len(g))
    return _finish(fig, path)


# --------------------------------------------------------------------------
# 3. KDE 热力图
# --------------------------------------------------------------------------

def heatmap(gdf, path, bandwidth=None, title='', base=None, source='',
            cmap='YlOrRd', grid_n=160):
    """点密度热力图。带宽单位米。"""
    setup_font()
    import numpy as np
    from sklearn.neighbors import KernelDensity

    g = _as_wgs(gdf)
    if g.crs.to_epsg() != 4326:
        g = gdf.to_crs('EPSG:4326')
    gp = gdf.to_crs('EPSG:3857') if gdf.crs.is_projected is False else gdf
    xy = np.c_[gp.geometry.x.values, gp.geometry.y.values]
    n = len(xy)
    if n < 2:
        raise ThematicError('热力图至少需要 2 个点')

    bw = bandwidth
    if bw is None:
        sd = xy.std(axis=0).mean()
        bw = float(sd * n ** (-1.0 / 6))
        if bw <= 0:
            bw = 100.0
    kde = KernelDensity(kernel='gaussian', bandwidth=bw).fit(xy)
    dens = np.exp(kde.score_samples(xy))

    x0, y0, x1, y1 = xy[:, 0].min(), xy[:, 1].min(), xy[:, 0].max(), xy[:, 1].max()
    padx, pady = (x1 - x0) * 0.08 or 100, (y1 - y0) * 0.08 or 100
    gxs = np.linspace(x0 - padx, x1 + padx, grid_n)
    gys = np.linspace(y0 - pady, y1 + pady, grid_n)
    gx, gy = np.meshgrid(gxs, gys)
    gd = np.exp(kde.score_samples(np.c_[gx.ravel(), gy.ravel()])).reshape(grid_n, grid_n)

    # 网格（米）→ 经纬度
    from pyproj import Transformer
    tr = Transformer.from_crs('EPSG:3857', 'EPSG:4326', always_xy=True)
    lo, la = tr.transform(gx, gy)

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass
    im = ax.pcolormesh(lo, la, gd, cmap=cmap, shading='auto', alpha=0.88, zorder=2)
    g.plot(ax=ax, color='#1f3864', markersize=5, alpha=0.55, zorder=3)
    cb = fig.colorbar(im, ax=ax, shrink=0.72, pad=0.02)
    cb.set_label('核密度（相对值）', fontsize=9)
    cb.ax.tick_params(labelsize=8)

    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '核密度热力图', source,
           '带宽 %d 米，共 %d 个点' % (round(bw), n))
    return _finish(fig, path)


# --------------------------------------------------------------------------
# 4. 聚类结果图
# --------------------------------------------------------------------------

def cluster_map(gdf, label_col, path, title='', base=None, source='',
               noise_label='噪声'):
    """聚类结果图。噪声点单独用灰色叉号。"""
    setup_font()
    import numpy as np

    g = _as_wgs(gdf)
    if label_col not in g.columns:
        raise ThematicError('未找到列：%s' % label_col)

    labs = [str(v) for v in g[label_col]]
    uniq = sorted(set(l for l in labs if l != noise_label))
    palette = plt.get_cmap('tab10')
    colors = {l: palette(i % 10) for i, l in enumerate(uniq)}

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass

    handles = []
    for l in uniq:
        sub = g[[x == l for x in labs]]
        if len(sub):
            sub.plot(ax=ax, color=colors[l], markersize=26, alpha=0.82,
                     edgecolor='#ffffff', linewidth=0.5, zorder=3)
        handles.append(patches.Patch(facecolor=colors[l], label='簇 %s（%d 个）'
                                     % (l, sum(1 for x in labs if x == l))))
    noise = g[[x == noise_label for x in labs]]
    if len(noise):
        ax.scatter(noise.geometry.x, noise.geometry.y, marker='x', s=28,
                   color='#9aa3ad', linewidths=0.9, zorder=2)
        handles.append(patches.Patch(facecolor='#9aa3ad', label='%s（%d 个）'
                                     % (noise_label, len(noise))))

    ax.legend(handles=handles, loc='lower right', fontsize=8.5, frameon=True,
              framealpha=0.92, edgecolor='#d5dbe3')
    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '空间聚类结果', source,
           '共 %d 个簇，%d 个噪声点' % (len(uniq), len(noise)))
    return _finish(fig, path)


# --------------------------------------------------------------------------
# 5. 缓冲区图
# --------------------------------------------------------------------------

def buffer_map(gdf, buffer_gdf, path, title='', base=None, source='',
               fill='#3b82f6'):
    """缓冲区图：原要素 + 缓冲圈。"""
    setup_font()
    g = _as_wgs(gdf)
    b = _as_wgs(buffer_gdf)

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass
    b.plot(ax=ax, color=fill, alpha=0.22, edgecolor=fill, linewidth=0.9, zorder=2)
    g.plot(ax=ax, color='#1f3864', markersize=22, zorder=3)
    ax.legend(handles=[
        patches.Patch(facecolor=fill, alpha=0.35, label='缓冲区'),
        patches.Patch(facecolor='#1f3864', label='原始要素'),
    ], loc='lower right', fontsize=8.5, frameon=True, framealpha=0.92,
        edgecolor='#d5dbe3')
    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '缓冲区分析', source, '共 %d 个要素' % len(g))
    return _finish(fig, path)


# --------------------------------------------------------------------------
# 6. 点密度图
# --------------------------------------------------------------------------

def dot_density(gdf, value_col, path, title='', base=None, source='',
                dot_value=1.0, dot_size=1.2, seed=0):
    """点密度图：每个点代表 dot_value 个单位。"""
    setup_font()
    import numpy as np

    g = _as_wgs(gdf)
    vals = _numeric(g, value_col)
    if np.isnan(vals).all():
        raise ThematicError('列 %s 没有任何可用数值' % value_col)

    rng = np.random.default_rng(seed)
    xs, ys = [], []
    for geom, v in zip(g.geometry, vals):
        if np.isnan(v) or v <= 0 or geom is None or geom.is_empty:
            continue
        n = max(1, int(round(v / dot_value)))
        minx, miny, maxx, maxy = geom.bounds
        try:
            pts = []
            for _ in range(n * 12):
                if len(pts) >= n:
                    break
                x = rng.uniform(minx, maxx)
                y = rng.uniform(miny, maxy)
                if geom.contains(_pt(x, y)):
                    pts.append((x, y))
            xs.extend(p[0] for p in pts)
            ys.extend(p[1] for p in pts)
        except Exception:
            continue

    fig, ax = plt.subplots(figsize=(10, 8))
    if base is not None:
        try:
            _as_wgs(base).plot(ax=ax, color='#f2f4f7', edgecolor='#d5dbe3', linewidth=0.5)
        except Exception:
            pass
    g.plot(ax=ax, facecolor='none', edgecolor='#9aa3ad', linewidth=0.7, zorder=2)
    ax.scatter(xs, ys, s=dot_size, color='#c0392b', alpha=0.7, zorder=3, linewidths=0)
    ax.legend(handles=[patches.Patch(facecolor='#c0392b',
                                     label='每点代表 %g 个单位' % dot_value)],
              loc='lower right', fontsize=8.5, frameon=True, framealpha=0.92,
              edgecolor='#d5dbe3')
    _north_arrow(ax)
    _scale_bar(ax)
    _frame(ax, title or '%s 点密度图' % value_col, source,
           '共绘制 %d 个点' % len(xs))
    return _finish(fig, path)


def _pt(x, y):
    from shapely.geometry import Point
    return Point(x, y)


# --------------------------------------------------------------------------
# 批量出图
# --------------------------------------------------------------------------

def auto_maps(gdf, path_dir, prefix='map', value_col=None, label_col=None,
              base=None, source=''):
    """能画什么就画什么，返回 [(标题, 路径), ...]。"""
    out = []
    os.makedirs(path_dir, exist_ok=True)
    geom_types = set(gdf.geom_type.unique())

    try:
        if value_col and ('Polygon' in geom_types or 'MultiPolygon' in geom_types):
            p = os.path.join(path_dir, '%s_choropleth.png' % prefix)
            choropleth(gdf, value_col, p, title='%s 空间分布' % value_col,
                       base=base, source=source)
            out.append(('%s 空间分布' % value_col, p))
    except ThematicError as e:
        out.append(('%s 空间分布（失败）' % value_col, str(e)))

    try:
        if value_col and ('Point' in geom_types):
            p = os.path.join(path_dir, '%s_symbols.png' % prefix)
            proportional_symbols(gdf, value_col, p, title='%s 规模分布' % value_col,
                                 base=base, source=source)
            out.append(('%s 规模分布' % value_col, p))
    except ThematicError as e:
        out.append(('%s 规模分布（失败）' % value_col, str(e)))

    try:
        if 'Point' in geom_types and len(gdf) >= 10:
            p = os.path.join(path_dir, '%s_heat.png' % prefix)
            heatmap(gdf, p, title='核密度热力图', base=base, source=source)
            out.append(('核密度热力图', p))
    except ThematicError as e:
        out.append(('核密度热力图（失败）', str(e)))

    try:
        # 类别太多时逐一配色既慢又看不清，超过 20 类就不画分类图
        if label_col and 'Point' in geom_types:
            try:
                n_cat = int(gdf[label_col].astype(str).nunique())
            except Exception:
                n_cat = 0
            if 0 < n_cat <= 20:
                p = os.path.join(path_dir, '%s_cluster.png' % prefix)
                cluster_map(gdf, label_col, p, title='空间聚类结果', base=base, source=source)
                out.append(('空间聚类结果', p))
    except ThematicError as e:
        out.append(('空间聚类结果（失败）', str(e)))

    return out


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import numpy as np
    import geopandas as gpd
    import shapely

    setup_font()
    out_dir = r'D:\非遗物流\数据工坊\build\maps'
    os.makedirs(out_dir, exist_ok=True)
    print('中文字体: %s' % ('已启用' if setup_font() else '未找到，标题可能显示为方块'))

    rng = np.random.default_rng(3)
    # 12 个区县面
    boxes, names, vals = [], [], []
    for i in range(3):
        for j in range(4):
            x0, y0 = 118.0 + j * 0.12, 39.5 + i * 0.10
            boxes.append(shapely.box(x0, y0, x0 + 0.12, y0 + 0.10))
            names.append('区%02d' % (i * 4 + j + 1))
            vals.append(round(float(rng.uniform(200, 2000)), 1))
    poly = gpd.GeoDataFrame({'区县': names, '产值': vals}, geometry=boxes, crs='EPSG:4326')

    # 200 个企业点，两簇
    c1 = rng.normal([118.20, 39.62], 0.03, (110, 2))
    c2 = rng.normal([118.42, 39.72], 0.03, (90, 2))
    pts = np.vstack([c1, c2])
    pv = np.concatenate([rng.normal(800, 200, 110), rng.normal(400, 120, 90)])
    pt = gpd.GeoDataFrame({'企业': ['E%03d' % i for i in range(200)],
                           '产值': pv.round(1),
                           '簇': ['1' if i < 110 else '2' for i in range(200)]},
                          geometry=gpd.points_from_xy(pts[:, 0], pts[:, 1]),
                          crs='EPSG:4326')

    made = []
    p = os.path.join(out_dir, '01_choropleth.png')
    choropleth(poly, '产值', p, title='各区县产值分布', base=poly)
    made.append(p); print('  分级设色图 OK')

    p = os.path.join(out_dir, '02_symbols.png')
    proportional_symbols(pt, '产值', p, title='企业产值规模分布', base=poly)
    made.append(p); print('  比例符号图 OK')

    p = os.path.join(out_dir, '03_heat.png')
    heatmap(pt, p, title='企业核密度热力图', base=poly)
    made.append(p); print('  热力图 OK')

    p = os.path.join(out_dir, '04_cluster.png')
    cluster_map(pt, '簇', p, title='企业空间聚类结果', base=poly)
    made.append(p); print('  聚类结果图 OK')

    p = os.path.join(out_dir, '05_buffer.png')
    buf = pt.copy()
    buf['geometry'] = pt.to_crs('EPSG:3857').geometry.buffer(2500).to_crs('EPSG:4326')
    buffer_map(pt.head(30), buf.head(30), p, title='企业 2.5 公里缓冲区', base=poly)
    made.append(p); print('  缓冲区图 OK')

    p = os.path.join(out_dir, '06_dotdensity.png')
    dot_density(poly, '产值', p, title='产值点密度图', dot_value=50)
    made.append(p); print('  点密度图 OK')

    print('\n生成 %d 张图：' % len(made))
    for f in made:
        print('  %-52s %.1f KB' % (os.path.basename(f), os.path.getsize(f) / 1024))
    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
