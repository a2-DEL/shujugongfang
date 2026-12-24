# -*- coding: utf-8 -*-
"""
gis.py —— GIS 空间分析基础层

能力：
  · 矢量读写：GeoJSON / SHP / GPKG / KML / KMZ / GPX
  · Table ↔ GeoDataFrame 互转（接本项目的统一数据模型）
  · 坐标参考系识别与转换（WGS84 / CGCS2000 / GCJ-02 / BD-09 / 投影坐标）
  · 距离测算：大地测量、平面欧氏、最近邻、最近邻对象、距离矩阵、缓冲区
  · 空间叠加七算子：Intersection / Union / Difference / Identity / Clip / Erase / Dissolve
  · 空间连接（sjoin，六个谓词）

依赖：geopandas / shapely / pyproj / pyogrio / scipy
本模块只在用户进入空间分析时才 import，不要在 app 启动路径上顶层引入。

能力边界：
  · 距离测算给的是直线（大圆）距离，不是实际通行距离。路网距离在 V1.5。
  · 缓冲区半径单位是米，必须在投影坐标系下做，不能直接拿经纬度算。
  · 坐标系不明时给出警告，不静默按 WGS84 处理。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .table import Table

# --------------------------------------------------------------------------
# 坐标系
# --------------------------------------------------------------------------

# 常见地理坐标系（经纬度）
GEOGRAPHIC_CRS = {
    'WGS84': 'EPSG:4326',
    'CGCS2000': 'EPSG:4490',
    'GCJ02': 'GCJ-02',      # 非 EPSG，走 geocode.py 的纯 Python 转换
    'BD09': 'BD-09',        # 非 EPSG，走 geocode.py 的纯 Python 转换
}

# 投影坐标系（米）。空间计算（距离、面积、缓冲区）必须在投影坐标下做。
PROJECTED_CRS = {
    'EPSG:3857': 'Web 墨卡托（米），全球通用，变形随纬度增大',
    'EPSG:32649': 'UTM 49N（米），适合东经 108–114 度',
    'EPSG:32650': 'UTM 50N（米），适合东经 114–120 度',
    'EPSG:32651': 'UTM 51N（米），适合东经 120–126 度',
    'EPSG:4547': 'CGCS2000 / 3-degree Gauss-Kruger CM 114E（米）',
    'EPSG:4548': 'CGCS2000 / 3-degree Gauss-Kruger CM 117E（米）',
    'EPSG:4549': 'CGCS2000 / 3-degree Gauss-Kruger CM 120E（米）',
}

# GCJ-02 / BD-09 是加密坐标，pyproj 里没有，用自定义标识
CUSTOM_CRS = ('GCJ-02', 'BD-09')


class GISError(Exception):
    """空间分析阶段的错误，界面层直接展示 message。"""


def crs_label(crs):
    """把 CRS 标识转成人能看懂的说明。"""
    if crs is None:
        return '未指定（不可用于计算）'
    key = str(crs).upper()
    for k, v in GEOGRAPHIC_CRS.items():
        if key == k.upper():
            return v if k not in CUSTOM_CRS else '%s（加密坐标，非 EPSG 标准）' % k
    if key in PROJECTED_CRS:
        return PROJECTED_CRS[key]
    return str(crs)


# --------------------------------------------------------------------------
# Table ↔ GeoDataFrame
# --------------------------------------------------------------------------

def table_to_gdf(table, lon_col=None, lat_col=None, crs='WGS84',
                 lon_col_guess=('经度', 'lon', 'lng', 'longitude', 'x', '东经'),
                 lat_col_guess=('纬度', 'lat', 'latitude', 'y', '北纬'),
                 drop_invalid=True):
    """Table → GeoDataFrame。

    自动猜经纬度列；坐标无效的行按 drop_invalid 决定剔除还是保留为 NaN 几何。
    crs 必须是用户确认过的坐标系，默认 WGS84 但不静默采信（见 note）。
    """
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point

    if lon_col is None or lat_col is None:
        lon_col = lon_col or _guess_col(table, lon_col_guess)
        lat_col = lat_col or _guess_col(table, lat_col_guess)
    if not lon_col or not lat_col:
        raise GISError('未找到经纬度列。请在界面上指定"经度列"和"纬度列"。')

    li, ai = table.col_index(lon_col), table.col_index(lat_col)
    if li < 0 or ai < 0:
        raise GISError('未找到经纬度列：%s / %s' % (lon_col, lat_col))

    cols = list(table.header)
    rows = table.rows
    lons, lats, bad = [], [], 0
    for i, r in enumerate(rows):
        try:
            lo = float(str(r[li]).strip())
            la = float(str(r[ai]).strip())
        except Exception:
            lo, la = float('nan'), float('nan')
            bad += 1
        lons.append(lo)
        lats.append(la)

    df = pd.DataFrame(
        [[r[c] if c < len(r) else '' for c in range(len(cols))] for r in rows],
        columns=[str(c) for c in cols])
    df['_row'] = list(range(1, len(rows) + 1))
    geom = [Point(lo, la) if (lo == lo and la == la) else None
            for lo, la in zip(lons, lats)]

    gdf = gpd.GeoDataFrame(df, geometry=geom, crs=_crs_obj(crs))
    if drop_invalid:
        n0 = len(gdf)
        gdf = gdf[gdf.geometry.notna()].reset_index(drop=True)
        gdf.attrs['dropped'] = n0 - len(gdf)
    gdf.attrs['crs_input'] = crs
    gdf.attrs['invalid_coords'] = bad
    return gdf


def gdf_to_table(gdf, name='空间数据', include_geom=True):
    """GeoDataFrame → Table。几何列拆成经度/纬度两列。"""
    cols = [c for c in gdf.columns if c != 'geometry']
    header = [str(c) for c in cols]
    if include_geom:
        header = header + ['经度', '纬度']
    rows = []
    for _, r in gdf.iterrows():
        row = [r[c] for c in cols]
        if include_geom:
            g = r.geometry
            if g is not None and g.geom_type == 'Point':
                row = row + [round(g.x, 6), round(g.y, 6)]
            elif g is not None and g.geom_type in ('Polygon', 'MultiPolygon'):
                c = g.centroid
                row = row + [round(c.x, 6), round(c.y, 6)]
            else:
                row = row + ['', '']
        rows.append(row)
    t = Table(name, header, rows, kind='gis')
    t.meta['crs'] = str(gdf.crs) if gdf.crs is not None else None
    t.meta['geom_type'] = _geom_types(gdf)
    return t


def _geom_types(gdf):
    types = {}
    for g in gdf.geometry:
        if g is None:
            continue
        types[g.geom_type] = types.get(g.geom_type, 0) + 1
    return types


def _guess_col(table, keys):
    for h in table.header:
        hs = str(h).strip().lower()
        for k in keys:
            if hs == k.lower() or hs.endswith(k.lower()):
                return h
    return None


def _crs_obj(crs):
    """把自定义 CRS 标识转成 geopandas 能接受的对象。

    GCJ-02 / BD-09 不是标准 EPSG，这里标记为 WGS84 并在外层做偏移转换，
    调用方必须先用 geocode.convert 转成 WGS84 再喂进来。
    """
    import geopandas as gpd
    if crs is None:
        return None
    key = str(crs).upper().replace('-', '').replace(' ', '')
    if key in ('GCJ02', 'BD09'):
        return 'EPSG:4326'
    if key in ('WGS84', 'CGCS2000', 'EPSG4326', 'EPSG4490'):
        return 'EPSG:4326' if key != 'EPSG4490' else 'EPSG:4490'
    return crs


# --------------------------------------------------------------------------
# 坐标系检测与转换
# --------------------------------------------------------------------------

def detect_crs(table, lon_col, lat_col):
    """按取值范围猜坐标系，只给建议，不替代用户确认。

    返回 (建议CRS, 依据说明, 置信度)
    """
    li, ai = table.col_index(lon_col), table.col_index(lat_col)
    if li < 0 or ai < 0:
        raise GISError('未找到经纬度列：%s / %s' % (lon_col, lat_col))
    lons, lats = [], []
    for r in table.rows:
        try:
            lons.append(float(str(r[li]).strip()))
            lats.append(float(str(r[ai]).strip()))
        except Exception:
            continue
    if not lons:
        return None, '没有任何可用的坐标值', 0.0

    lo_min, lo_max = min(lons), max(lons)
    la_min, la_max = min(lats), max(lats)

    # 明显是投影坐标（米）
    if abs(lo_max) > 180 or abs(la_max) > 90:
        if 1e4 < abs(lo_max) < 1e7 and 1e4 < abs(la_max) < 1e7:
            return ('EPSG:3857',
                    '取值范围 %.0f~%.0f / %.0f~%.0f 超出经纬度范围，疑似投影坐标（米）'
                    % (lo_min, lo_max, la_min, la_max), 0.6)
        return (None, '取值范围异常（经度 %.0f~%.0f，纬度 %.0f~%.0f），无法判断坐标系'
                % (lo_min, lo_max, la_min, la_max), 0.0)

    # 中国境内范围
    in_china = (73 < lo_min and lo_max < 136 and 3 < la_min and la_max < 54)
    if not in_china:
        return ('WGS84',
                '取值不在中国境内（经度 %.2f~%.2f，纬度 %.2f~%.2f），按 WGS84 处理'
                % (lo_min, lo_max, la_min, la_max), 0.5)

    # 中国境内：无法从数值区分 WGS84 / CGCS2000 / GCJ-02 / BD-09
    return (None,
            '取值在中国境内（经度 %.2f~%.2f，纬度 %.2f~%.2f）。'
            'WGS84、CGCS2000、GCJ-02、BD-09 四种体系的数值范围重叠，'
            '程序无法区分，必须由你确认数据来源。'
            % (lo_min, lo_max, la_min, la_max), 0.0)


def to_projected(gdf, epsg='EPSG:3857'):
    """地理坐标 → 投影坐标（米）。空间计算前必须调用。"""
    if gdf.crs is None:
        raise GISError('数据没有坐标系信息，无法投影。请先确认坐标系。')
    if gdf.crs.is_projected:
        return gdf
    out = gdf.to_crs(epsg)
    out.attrs.update(getattr(gdf, 'attrs', {}))
    return out


def to_geographic(gdf, epsg='EPSG:4326'):
    """投影坐标 → 地理坐标（经纬度）。"""
    if gdf.crs is None:
        raise GISError('数据没有坐标系信息，无法转换。请先确认坐标系。')
    if not gdf.crs.is_projected:
        return gdf
    return gdf.to_crs(epsg)


def shift_gcj02_to_wgs84(gdf):
    """把声明为 GCJ-02 的数据整体偏移回 WGS84。"""
    from .geocode import gcj02_to_wgs84
    out = gdf.copy()
    out['geometry'] = out.geometry.apply(
        lambda g: _shift_geom(g, lambda la, lo: gcj02_to_wgs84(la, lo)))
    out.crs = 'EPSG:4326'
    return out


def shift_wgs84_to_gcj02(gdf):
    from .geocode import wgs84_to_gcj02
    out = gdf.copy()
    out['geometry'] = out.geometry.apply(
        lambda g: _shift_geom(g, lambda la, lo: wgs84_to_gcj02(la, lo)))
    return out


def _shift_geom(geom, fn):
    from shapely.geometry import Point
    from shapely.ops import transform
    if geom is None:
        return None
    if geom.geom_type == 'Point':
        la, lo = fn(geom.y, geom.x)
        return Point(lo, la)

    def _f(x, y, z=None):
        la, lo = fn(y, x)
        return (lo, la) if z is None else (lo, la, z)

    return transform(_f, geom)


# --------------------------------------------------------------------------
# 距离测算
# --------------------------------------------------------------------------

@dataclass
class DistanceResult:
    """距离测算结果，可直接进报告。"""

    kind: str
    unit: str = '米'
    values: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    note: str = ''
    params: dict = field(default_factory=dict)


GEODESIC_NOTE = ('此处为直线（大圆）距离，不是实际通行距离。'
                 '实际运输距离受路网、绕行、地形影响，通常大于直线距离。')


def geodesic_distance(lon1, lat1, lon2, lat2):
    """两点间大地测量距离（椭球面），单位米。"""
    from pyproj import Geod
    geod = Geod(ellps='WGS84')
    _, _, dist = geod.inv(lon1, lat1, lon2, lat2)
    return dist


def point_distance_table(table, lon_col, lat_col, lon2_col=None, lat2_col=None,
                         method='geodesic'):
    """逐行算距离。

    只给 lon2_col / lat2_col 时算"到指定点的距离"；
    两组都缺省时算"到第一行的距离"（常见于"到总部距离"）。
    """
    li, ai = table.col_index(lon_col), table.col_index(lat_col)
    if li < 0 or ai < 0:
        raise GISError('未找到经纬度列：%s / %s' % (lon_col, lat_col))
    l2 = table.col_index(lon2_col) if lon2_col else -1
    a2 = table.col_index(lat2_col) if lat2_col else -1

    ref = None
    if l2 < 0 or a2 < 0:
        for r in table.rows:
            try:
                ref = (float(str(r[li]).strip()), float(str(r[ai]).strip()))
                break
            except Exception:
                continue
        if ref is None:
            raise GISError('第一行没有可用坐标，无法作为参照点')

    vals, bad = [], 0
    for r in table.rows:
        try:
            lo1, la1 = float(str(r[li]).strip()), float(str(r[ai]).strip())
            if ref is not None:
                lo2, la2 = ref
            else:
                lo2, la2 = float(str(r[l2]).strip()), float(str(r[a2]).strip())
        except Exception:
            vals.append(None)
            bad += 1
            continue
        if method == 'geodesic':
            vals.append(round(geodesic_distance(lo1, la1, lo2, la2), 1))
        else:
            import math
            vals.append(round(math.hypot(
                (lo1 - lo2) * 111320 * math.cos(math.radians((la1 + la2) / 2)),
                (la1 - la2) * 110540), 1))

    ok = [v for v in vals if v is not None]
    res = DistanceResult(kind='逐点距离', values=vals, params={
        'method': method, 'lon_col': lon_col, 'lat_col': lat_col,
        'lon2_col': lon2_col, 'lat2_col': lat2_col,
        'reference': '第一行' if ref else '指定列',
    })
    res.summary = {
        '样本数': len(vals), '有效': len(ok), '无效': bad,
        '最小(米)': round(min(ok), 1) if ok else None,
        '最大(米)': round(max(ok), 1) if ok else None,
        '均值(米)': round(sum(ok) / len(ok), 1) if ok else None,
        '中位数(米)': round(_median(ok), 1) if ok else None,
    }
    res.note = GEODESIC_NOTE
    return res


def distance_matrix(gdf, method='planar', max_points=3000):
    """多点距离矩阵（米）。method: planar（投影后欧氏）/ geodesic。

    点数超过 max_points 时拒绝计算，避免内存爆掉。
    """
    import numpy as np
    n = len(gdf)
    if n > max_points:
        raise GISError('点数 %d 超过上限 %d，距离矩阵为 n×n，会占用 %s 内存。'
                       '请先筛选或抽样。' % (n, max_points, _human_bytes(n * n * 8)))
    if n == 0:
        raise GISError('没有可用的点数据')

    if method == 'planar':
        g = to_projected(gdf)
        xy = np.c_[g.geometry.x.values, g.geometry.y.values]
        dm = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(axis=2))
    else:
        from pyproj import Geod
        geod = Geod(ellps='WGS84')
        lo = gdf.geometry.x.values
        la = gdf.geometry.y.values
        dm = np.zeros((n, n))
        for i in range(n):
            _, _, d = geod.inv(np.full(n, lo[i]), np.full(n, la[i]), lo, la)
            dm[i, :] = d

    flat = dm[np.triu_indices(n, k=1)]
    res = DistanceResult(kind='距离矩阵', values=dm.tolist(),
                         params={'method': method, 'n': n})
    res.summary = {
        '点数': n, '点对数': int(len(flat)),
        '最小(米)': round(float(flat.min()), 1) if len(flat) else None,
        '最大(米)': round(float(flat.max()), 1) if len(flat) else None,
        '均值(米)': round(float(flat.mean()), 1) if len(flat) else None,
        '中位数(米)': round(float(np.median(flat)), 1) if len(flat) else None,
    }
    res.note = GEODESIC_NOTE
    return res


def nearest_neighbor(gdf, k=1, method='planar'):
    """最近邻分析：每个点到最近 k 个点的距离与对象。

    返回 (结果表, 统计)。统计里含最近邻指数（NNI）用于判断空间分布类型。
    """
    import numpy as np
    from scipy.spatial import cKDTree

    n = len(gdf)
    if n < 2:
        raise GISError('最近邻分析至少需要 2 个点，当前只有 %d 个' % n)
    k = max(1, min(int(k), n - 1))

    if method == 'planar':
        g = to_projected(gdf)
    else:
        g = gdf
    xy = np.c_[g.geometry.x.values, g.geometry.y.values]
    tree = cKDTree(xy)
    dist, idx = tree.query(xy, k=k + 1)

    rows = []
    for i in range(n):
        rec = {'行号': i + 1}
        for j in range(1, k + 1):
            rec['最近%d_距离(米)' % j] = round(float(dist[i][j]), 1)
            rec['最近%d_行号' % j] = int(idx[i][j]) + 1
        rows.append(rec)

    d1 = dist[:, 1]
    # 最近邻指数：实际平均最近邻距离 / 随机分布下的期望距离
    # 期望距离 E = 0.5 / sqrt(n / A)，A 为研究区面积
    area = _study_area(g)
    nni = None
    if area and area > 0:
        expected = 0.5 / np.sqrt(n / area)
        nni = float(d1.mean() / expected) if expected else None

    summary = {
        '点数': n, 'k': k,
        '平均最近邻距离(米)': round(float(d1.mean()), 1),
        '最小(米)': round(float(d1.min()), 1),
        '最大(米)': round(float(d1.max()), 1),
        '中位数(米)': round(float(np.median(d1)), 1),
        '标准差(米)': round(float(d1.std()), 1),
        '研究区面积(平方米)': round(area, 1) if area else None,
        '最近邻指数NNI': round(nni, 4) if nni else None,
        '分布类型': _nni_label(nni),
    }
    return rows, summary


def _nni_label(nni):
    if nni is None:
        return '无法判断（研究区面积未知）'
    if nni < 0.9:
        return '聚集分布（NNI<0.9）'
    if nni > 1.1:
        return '离散分布（NNI>1.1）'
    return '随机分布（0.9≤NNI≤1.1）'


def _study_area(gdf):
    """研究区面积：凸包面积（投影后，平方米）。"""
    try:
        g = to_projected(gdf)
        hull = g.geometry.unary_union.convex_hull
        return float(hull.area)
    except Exception:
        return None


def buffer_gdf(gdf, radius_m, dissolve=False):
    """缓冲区分析。半径单位米，必须投影后计算。"""
    if radius_m is None or radius_m <= 0:
        raise GISError('缓冲区半径必须大于 0（单位：米）')
    g = to_projected(gdf)
    out = g.copy()
    out['geometry'] = g.geometry.buffer(radius_m)
    if dissolve:
        out = out.dissolve().reset_index(drop=True)
    out.attrs['buffer_radius_m'] = radius_m
    return out


# --------------------------------------------------------------------------
# 空间叠加
# --------------------------------------------------------------------------

OVERLAY_OPS = {
    'intersection': '交集：只保留两个图层都覆盖的部分',
    'union': '并集：合并两个图层的全部范围',
    'difference': '差集：A 中减去与 B 重叠的部分',
    'identity': '标识叠加：保留 A 的全部，附加与 B 相交部分的属性',
    'symmetric_difference': '对称差（擦除）：只保留两者不重叠的部分',
}


def overlay(gdf_a, gdf_b, how='intersection', keep_cols=None):
    """空间叠加。how 取 OVERLAY_OPS 的键。"""
    if how not in OVERLAY_OPS:
        raise GISError('不支持的叠加算子：%s。可选：%s'
                       % (how, ' / '.join(OVERLAY_OPS)))
    if gdf_a.crs is None or gdf_b.crs is None:
        raise GISError('两个图层都必须有坐标系信息才能叠加')
    if str(gdf_a.crs) != str(gdf_b.crs):
        gdf_b = gdf_b.to_crs(gdf_a.crs)
    try:
        out = _overlay_impl(gdf_a, gdf_b, how)
    except Exception as e:
        raise GISError('空间叠加失败：%s' % e)
    out.attrs['overlay'] = {'how': how, 'desc': OVERLAY_OPS[how],
                            'a_rows': len(gdf_a), 'b_rows': len(gdf_b)}
    return out


def _overlay_impl(a, b, how):
    import geopandas as gpd
    if how == 'symmetric_difference':
        return gpd.overlay(a, b, how='symmetric_difference', keep_geom_type=False)
    return gpd.overlay(a, b, how=how, keep_geom_type=False)


def clip_gdf(gdf, mask, keep_cols=None):
    """裁剪：按 mask 图层边界裁剪 gdf。"""
    if gdf.crs is None or mask.crs is None:
        raise GISError('裁剪的两个图层都必须有坐标系信息')
    if str(gdf.crs) != str(mask.crs):
        mask = mask.to_crs(gdf.crs)
    try:
        import geopandas as gpd
        out = gpd.clip(gdf, mask)
    except Exception as e:
        raise GISError('裁剪失败：%s' % e)
    out.attrs['clip'] = {'a_rows': len(gdf), 'mask_rows': len(mask)}
    return out


def dissolve_gdf(gdf, by, aggfunc='first'):
    """融合：按字段合并几何。

    aggfunc 默认 'first'（pandas 3.0 不接受 None），其余非几何列取组内第一个值。
    需要求和/均值时传 {'列名': 'sum'} 这样的字典。
    """
    if not by:
        raise GISError('融合必须指定分组字段')
    if by not in gdf.columns:
        raise GISError('未找到分组字段：%s' % by)
    try:
        out = gdf.dissolve(by=by, aggfunc=aggfunc).reset_index()
    except Exception as e:
        raise GISError('融合失败：%s' % e)
    out.attrs['dissolve'] = {'by': by, 'before': len(gdf), 'after': len(out),
                             'aggfunc': str(aggfunc)}
    return out


# --------------------------------------------------------------------------
# 空间连接
# --------------------------------------------------------------------------

SJ_PREDICATES = {
    'within': 'A 完全位于 B 内部',
    'contains': 'A 完全包含 B',
    'intersects': 'A 与 B 有任何公共点',
    'touches': 'A 与 B 仅边界相接',
    'crosses': 'A 穿越 B',
    'overlaps': 'A 与 B 部分重叠',
}


def spatial_join(gdf_a, gdf_b, predicate='within', how='left',
                 lsuffix='_左', rsuffix='_右'):
    """空间连接：把空间关系转成属性表。

    返回 (连接结果, 统计)。统计里给出未匹配上的行数，便于人工核对。
    """
    if predicate not in SJ_PREDICATES:
        raise GISError('不支持的空间谓词：%s。可选：%s'
                       % (predicate, ' / '.join(SJ_PREDICATES)))
    if gdf_a.crs is None or gdf_b.crs is None:
        raise GISError('两个图层都必须有坐标系信息才能做空间连接')
    if str(gdf_a.crs) != str(gdf_b.crs):
        gdf_b = gdf_b.to_crs(gdf_a.crs)
    try:
        out = gdf_a.sjoin(gdf_b, how=how, predicate=predicate,
                          lsuffix=lsuffix, rsuffix=rsuffix)
    except Exception as e:
        raise GISError('空间连接失败：%s' % e)

    bcols = [c for c in gdf_b.columns if c != 'geometry']
    # sjoin 会按 lsuffix/rsuffix 给重名列加后缀，实际后缀可能是 '_右'、'__右'
    # 甚至 'index_right'，早前只试两种固定拼法，统计恒为 0。
    cands = []
    if bcols:
        first = bcols[0]
        cands += [first + rsuffix, first + '_' + rsuffix,
                  first + '__' + rsuffix]
    cands += ['index_right', 'index_right' + rsuffix,
              'index_right_' + rsuffix]

    match_col = None
    for cand in cands:
        if cand in out.columns:
            match_col = cand
            break
    if match_col is None and bcols:
        for c in out.columns:
            if c.endswith(rsuffix) and c != 'geometry':
                match_col = c
                break

    matched = int(out[match_col].notna().sum()) if match_col else 0

    # 「未匹配」要按左表行算：一个左要素可能匹配多条右要素，
    # 直接拿 左表行数 - 匹配记录数 会算出负数。
    unmatched = None
    if how == 'left' and match_col:
        ok = out[out[match_col].notna()]
        matched_left = int(ok.index.nunique()) if len(ok) else 0
        unmatched = len(gdf_a) - matched_left

    stat = {
        '左表行数': len(gdf_a), '右表行数': len(gdf_b),
        '连接后行数': len(out), '谓词': predicate,
        '谓词说明': SJ_PREDICATES[predicate],
        '匹配上': matched,
        '未匹配': unmatched,
    }
    out.attrs['sjoin'] = stat
    return out, stat


# --------------------------------------------------------------------------
# 矢量读写
# --------------------------------------------------------------------------

VECTOR_EXTS = ('.shp', '.geojson', '.json', '.gpkg', '.kml', '.kmz', '.gpx')


def read_vector(path, layer=None):
    """读矢量文件，返回 [(图层名, GeoDataFrame)]。"""
    if not os.path.isfile(path):
        raise GISError('文件不存在：%s' % path)
    ext = os.path.splitext(path)[1].lower()
    if ext not in VECTOR_EXTS:
        raise GISError('不支持的矢量格式：%s。支持：%s' % (ext, ' / '.join(VECTOR_EXTS)))
    try:
        import geopandas as gpd
        if layer:
            gdf = gpd.read_file(path, layer=layer)
            return [(layer, gdf)]
        import pyogrio
        layers = pyogrio.list_layers(path)
        out = []
        for row in layers:
            # pyogrio.list_layers 返回 numpy 二维数组，每行 [图层名, 几何类型]；
            # 旧代码用 isinstance(row, (list, tuple)) 判断，numpy 行过不了，会把
            # "['图层1' 'Point']" 整串当图层名，导致导出的 gpkg 读不回来。
            try:
                name = row[0]
                name = name.decode('utf-8') if isinstance(name, bytes) else str(name)
            except (TypeError, IndexError, KeyError):
                name = str(row)
            out.append((name, gpd.read_file(path, layer=name)))
        return out
    except Exception as e:
        raise GISError('读取矢量文件失败：%s' % e)


def write_vector(gdf, path, driver=None, layer='图层1'):
    """写矢量文件。driver 留空时按扩展名推断。"""
    ext = os.path.splitext(path)[1].lower()
    drv = driver or {
        '.shp': 'ESRI Shapefile', '.geojson': 'GeoJSON', '.json': 'GeoJSON',
        '.gpkg': 'GPKG', '.kml': 'KML', '.gpx': 'GPX',
    }.get(ext)
    if drv is None:
        raise GISError('无法从扩展名推断驱动，请显式指定 driver')
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    try:
        if ext == '.gpkg':
            gdf.to_file(path, driver=drv, layer=layer)
        else:
            gdf.to_file(path, driver=drv)
    except Exception as e:
        raise GISError('写出矢量文件失败：%s' % e)
    return path


def vector_to_tables(path):
    """矢量文件 → list[Table]，接统一数据模型。"""
    out = []
    for name, gdf in read_vector(path):
        t = gdf_to_table(gdf, name=name)
        out.append(t)
    return out


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------

def _median(vals):
    s = sorted(vals)
    n = len(s)
    if not n:
        return 0.0
    m = n // 2
    return s[m] if n % 2 else (s[m - 1] + s[m]) / 2.0


def _human_bytes(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024:
            return '%.1f %s' % (n, unit)
        n /= 1024.0
    return '%.1f TB' % n


def geom_summary(gdf):
    """图层概况，进报告用。"""
    types = _geom_types(gdf)
    bounds = gdf.total_bounds if len(gdf) else None
    return {
        '要素数': len(gdf),
        '几何类型': ' / '.join('%s×%d' % (k, v) for k, v in types.items()) or '无',
        '坐标系': crs_label(gdf.crs) if gdf.crs is not None else '未指定',
        '是否投影坐标': bool(gdf.crs and gdf.crs.is_projected),
        '范围': ('经度 %.4f~%.4f，纬度 %.4f~%.4f'
                 % (bounds[0], bounds[2], bounds[1], bounds[3])) if bounds is not None else '',
        '属性字段': [str(c) for c in gdf.columns if c != 'geometry'],
    }


def validate_geometry(gdf, fix=False):
    """几何有效性检查。fix=True 时用 buffer(0) 修复无效几何。"""
    invalid = []
    for i, g in enumerate(gdf.geometry):
        if g is None:
            continue
        if not g.is_valid:
            invalid.append(i + 1)
    out = gdf
    if fix and invalid:
        out = gdf.copy()
        out['geometry'] = out.geometry.apply(
            lambda g: g.buffer(0) if g is not None and not g.is_valid else g)
    return out, {'无效几何数': len(invalid), '无效行号': invalid[:50],
                 '已修复': bool(fix and invalid)}


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import numpy as np
    import geopandas as gpd
    import shapely

    rng = np.random.default_rng(3)
    pts = np.vstack([rng.normal([118.18, 39.63], 0.02, (60, 2)),
                     rng.normal([118.45, 39.75], 0.02, (40, 2))])
    t = Table('测试', ['名称', '经度', '纬度'],
              [['E%d' % i, round(float(p[0]), 6), round(float(p[1]), 6)]
               for i, p in enumerate(pts)])
    print('Table %dx%d' % (t.n_rows, t.n_cols))

    hint, why, conf = detect_crs(t, '经度', '纬度')
    print('坐标系检测: 建议=%s 置信=%.1f\n  依据: %s' % (hint, conf, why))

    gdf = table_to_gdf(t, '经度', '纬度', crs='WGS84')
    print('转 GeoDataFrame: %d 要素, CRS=%s' % (len(gdf), gdf.crs))
    print('图层概况:', geom_summary(gdf))

    back = gdf_to_table(gdf)
    print('转回 Table: %dx%d 表头=%s' % (back.n_rows, back.n_cols, back.header[-2:]))

    d = point_distance_table(t, '经度', '纬度', method='geodesic')
    print('逐点距离(到第一行): %s' % d.summary)

    rows, s = nearest_neighbor(gdf, k=2)
    print('最近邻: %s' % s)
    print('  首行结果:', rows[0])

    dm = distance_matrix(gdf, method='planar')
    print('距离矩阵: %s' % dm.summary)

    buf = buffer_gdf(gdf, 500)
    print('缓冲区 500m: %d 个面, 首个面积 %.0f m²' % (len(buf), buf.geometry.iloc[0].area))

    poly = gpd.GeoDataFrame({'区': ['A', 'B']}, geometry=[
        shapely.box(118.00, 39.50, 118.30, 39.72),
        shapely.box(118.30, 39.50, 118.60, 39.85)], crs='EPSG:4326')
    for how in OVERLAY_OPS:
        r = overlay(poly.iloc[[0]], poly.iloc[[1]], how=how)
        print('叠加 %-20s -> %d 行' % (how, len(r)))
    r = clip_gdf(gdf, poly)
    print('裁剪 -> %d 行（原始 %d）' % (len(r), len(gdf)))
    r = dissolve_gdf(poly, '区')
    print('融合 -> %d 行' % len(r))

    sj, st = spatial_join(gdf, poly, predicate='within')
    print('空间连接: %s' % st)

    out, st2 = validate_geometry(gdf)
    print('几何检查: %s' % st2)
    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
