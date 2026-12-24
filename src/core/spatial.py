# -*- coding: utf-8 -*-
"""
spatial.py —— 空间聚类与空间统计

两类方法严格分开，界面上也必须分开呈现：

  A. 空间聚类（基于空间距离或密度）
     K-Means / DBSCAN / 层次聚类 / KDE 核密度
  B. 空间统计（空间自相关检验，不是聚类）
     Moran's I / LISA / Getis-Ord Gi* / Geary's C

依赖：sklearn / scipy / libpysal / esda
本模块只在用户进入空间分析时才 import。

关键约定：
  · DBSCAN 的 eps 单位是米，必须在投影坐标系下跑。
  · 权重矩阵必须显式指定类型；不连通时给警告，不静默计算。
  · 每个结果都带 params（参数）+ summary（样本量、显著性）+ note（怎么读）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .table import Table

# --------------------------------------------------------------------------
# 结果容器
# --------------------------------------------------------------------------

@dataclass
class SpatialResult:
    """空间分析结果，可直接进报告。"""

    kind: str
    table: Table = None
    summary: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    note: str = ''

    def as_dict(self):
        return {'kind': self.kind, 'summary': self.summary, 'params': self.params,
                'warnings': self.warnings, 'note': self.note}


class SpatialError(Exception):
    """空间分析错误，界面层直接展示 message。"""


def _make_table(name, dict_rows, columns):
    """dict 列表 → Table。

    全工程统一约定：Table.rows 是"列表的列表"，header 单独存。
    这里内部用 dict 计算（方便），出口必须转成统一形态，
    否则界面和报告层按列下标取值会拿到 dict。
    """
    cols = list(columns)
    return Table(name, cols, [[r.get(c, '') for c in cols] for r in dict_rows])


# --------------------------------------------------------------------------
# 空间权重矩阵
# --------------------------------------------------------------------------

WEIGHT_TYPES = {
    'knn': 'K 近邻（点数据常用）',
    'distance': '距离阈值（点/面通用）',
    'queen': 'Queen 邻接（面数据，共边或共点即邻居）',
    'rook': 'Rook 邻接（面数据，仅共边算邻居）',
}


def build_weights(gdf, wtype='knn', k=8, threshold=5000.0, transform='R'):
    """构建空间权重矩阵。

    wtype : knn / distance / queen / rook
    transform : 'R' 行标准化（默认） / 'B' 二值 / 'O' 不标准化
    """
    import libpysal

    if wtype not in WEIGHT_TYPES:
        raise SpatialError('不支持的权重类型：%s。可选：%s'
                           % (wtype, ' / '.join(WEIGHT_TYPES)))
    n = len(gdf)
    if n < 2:
        raise SpatialError('构建权重矩阵至少需要 2 个要素，当前只有 %d 个' % n)

    warnings = []
    try:
        if wtype == 'knn':
            kk = max(1, min(int(k), n - 1))
            if kk != int(k):
                warnings.append('k=%d 超过要素数，已自动调整为 %d' % (k, kk))
            w = libpysal.weights.KNN.from_dataframe(gdf, k=kk, silence_warnings=True)
        elif wtype == 'distance':
            if threshold is None or threshold <= 0:
                raise SpatialError('距离阈值必须大于 0（单位：米）')
            g = _ensure_projected(gdf)
            w = libpysal.weights.DistanceBand.from_dataframe(
                g, threshold=threshold, silence_warnings=True)
        elif wtype == 'queen':
            w = libpysal.weights.Queen.from_dataframe(
                gdf, silence_warnings=True, use_index=False)
        else:
            w = libpysal.weights.Rook.from_dataframe(
                gdf, silence_warnings=True, use_index=False)
    except Exception as e:
        raise SpatialError('构建权重矩阵失败：%s' % e)

    if transform:
        w.transform = transform

    # 连通性检查：不连通会影响空间统计的解释
    try:
        comps = w.n_components
        if comps > 1:
            warnings.append('权重矩阵不连通：存在 %d 个互不相连的分量。'
                            '空间自相关结果需谨慎解读，建议改用 K 近邻或增大距离阈值。' % comps)
    except Exception:
        comps = None

    islands = list(getattr(w, 'islands', []) or [])
    if islands:
        warnings.append('有 %d 个要素没有任何邻居（孤岛），它们会被排除在空间统计之外。'
                        % len(islands))

    info = {
        '类型': wtype, '类型说明': WEIGHT_TYPES[wtype],
        '要素数': w.n, '平均邻居数': round(float(w.mean_neighbors), 3),
        '最小邻居数': int(min(len(v) for v in w.neighbors.values())) if w.n else 0,
        '最大邻居数': int(max(len(v) for v in w.neighbors.values())) if w.n else 0,
        '连通分量数': comps, '孤岛数': len(islands), '标准化': transform,
        '参数': {'k': k, 'threshold': threshold},
    }
    return w, info, warnings


def export_weights(w, path, fmt='gal'):
    """导出权重矩阵，满足科研复现要求。

    fmt: gal（邻接）/ gwt（距离）
    """
    if fmt not in ('gal', 'gwt'):
        raise SpatialError('不支持的导出格式：%s（可选 gal / gwt）' % fmt)
    # build_weights 返回 (w, info)；允许把整包结果直接传进来
    if isinstance(w, tuple) and w:
        w = w[0]
    try:
        import libpysal
        libpysal.io.open(path, 'w').write(w)
    except Exception as e:
        raise SpatialError('导出权重矩阵失败：%s' % e)
    return path


def _ensure_projected(gdf):
    """距离类计算必须在投影坐标系（米）下做。"""
    if gdf.crs is None:
        raise SpatialError('数据没有坐标系信息，无法做距离计算。请先确认坐标系。')
    if gdf.crs.is_projected:
        return gdf
    return gdf.to_crs('EPSG:3857')


def _xy(gdf):
    g = _ensure_projected(gdf)
    import numpy as np
    return np.c_[g.geometry.x.values, g.geometry.y.values]


# --------------------------------------------------------------------------
# A. 空间聚类
# --------------------------------------------------------------------------

def kmeans_spatial(gdf, k=3, n_init=8, random_state=0, use_attrs=None):
    """K-Means 空间聚类。

    use_attrs : None 表示只用坐标聚类；给列名列表则坐标+属性联合聚类
                （属性会先做 z-score 标准化）。
    """
    from sklearn.cluster import KMeans
    import numpy as np

    if k < 2:
        raise SpatialError('聚类数 k 必须 ≥ 2')
    n = len(gdf)
    if n < k:
        raise SpatialError('要素数 %d 少于聚类数 %d' % (n, k))

    xy = _xy(gdf)
    feat = xy
    attr_names = []
    if use_attrs:
        for c in use_attrs:
            if c not in gdf.columns:
                raise SpatialError('未找到属性列：%s' % c)
        arr = []
        for c in use_attrs:
            v = np.array([_to_float(x) for x in gdf[c]], dtype=float)
            if np.isnan(v).all():
                raise SpatialError('属性列 %s 没有任何可用的数值' % c)
            mu, sd = np.nanmean(v), np.nanstd(v)
            arr.append((v - mu) / sd if sd else v - mu)
        attr_names = list(use_attrs)
        feat = np.c_[xy, np.column_stack(arr)]

    model = KMeans(n_clusters=k, n_init=n_init, random_state=random_state)
    labels = model.fit_predict(feat)
    centers = model.cluster_centers_

    rows = []
    for i, lab in enumerate(labels):
        rec = {'行号': i + 1, '簇编号': int(lab) + 1}
        rec['到簇中心距离(米)'] = round(float(np.linalg.norm(feat[i] - centers[lab])), 1)
        rows.append(rec)

    sizes = {int(l) + 1: int((labels == l).sum()) for l in sorted(set(labels))}
    centers_xy = centers[:, :2]
    summary = {
        '要素数': n, '聚类数': k,
        '各簇规模': sizes,
        '簇中心(投影坐标米)': {int(i) + 1: [round(float(centers_xy[i][0]), 1),
                                         round(float(centers_xy[i][1]), 1)]
                             for i in range(k)},
        '聚类依据': '仅空间坐标' if not use_attrs else '空间坐标 + %s' % '、'.join(attr_names),
        '惯性(簇内平方和)': round(float(model.inertia_), 2),
    }
    return SpatialResult(
        kind='K-Means 空间聚类',
        table=_make_table('KMeans聚类结果', rows,
                          ['行号', '簇编号', '到簇中心距离(米)']),
        summary=summary,
        params={'k': k, 'n_init': n_init, 'random_state': random_state,
                'use_attrs': attr_names},
        note='K-Means 假设簇是球形且大小相近。若簇形状不规则或密度差异大，改用 DBSCAN。',
    )


def suggest_eps(gdf, min_samples=5):
    """DBSCAN 的 eps 自动建议（k-距离曲线拐点法）。

    取每个点到第 min_samples 近邻的距离并升序排列，
    找曲线上离首尾连线最远的点作为拐点——拐点之后距离陡增，即簇边界。
    返回 (建议 eps, 说明, k-距离序列)
    """
    import numpy as np
    from scipy.spatial import cKDTree

    n = len(gdf)
    k = max(1, min(int(min_samples), n - 1))
    if n < k + 1:
        raise SpatialError('要素数 %d 太少，无法估计 eps（至少需要 %d 个）' % (n, k + 1))

    xy = _xy(gdf)
    tree = cKDTree(xy)
    dist, _ = tree.query(xy, k=k + 1)
    kdist = np.sort(dist[:, k])

    # 拐点：到首尾连线的最大垂直距离
    xs = np.arange(len(kdist), dtype=float)
    ys = kdist
    x0, y0, x1, y1 = xs[0], ys[0], xs[-1], ys[-1]
    denom = np.hypot(x1 - x0, y1 - y0)
    if denom == 0:
        return float(np.median(kdist)), '所有点间距相同，无法用拐点法，建议手动指定 eps', kdist
    d = np.abs((x1 - x0) * (y0 - ys) - (x0 - xs) * (y1 - y0)) / denom
    idx = int(np.argmax(d))
    eps = float(kdist[idx])

    note = ('k-距离曲线（k=%d）拐点位于第 %d 个点，对应 eps≈%.0f 米。'
            '拐点之后距离陡增，说明进入簇外稀疏区。'
            % (k, idx + 1, eps))
    return eps, note, kdist


def dbscan_spatial(gdf, eps=None, min_samples=5, metric='euclidean', auto_eps=False):
    """DBSCAN 密度聚类。

    eps : 单位米。auto_eps=True 时自动用拐点法给建议值并在 warnings 里说明。
    噪声点（簇编号 -1）单独统计，不算进簇数。
    """
    import numpy as np
    from sklearn.cluster import DBSCAN

    n = len(gdf)
    if n < 2:
        raise SpatialError('DBSCAN 至少需要 2 个要素')

    warnings = []
    if eps is None or auto_eps:
        sug, note, _ = suggest_eps(gdf, min_samples)
        warnings.append('eps 未指定，已用 k-距离曲线拐点法自动建议：%.0f 米。%s'
                        % (sug, note))
        eps = sug
    if eps is None or eps <= 0:
        raise SpatialError('eps 必须大于 0（单位：米）')

    xy = _xy(gdf)
    labels = DBSCAN(eps=float(eps), min_samples=int(min_samples),
                    metric=metric).fit_predict(xy)

    n_noise = int((labels == -1).sum())
    clusters = sorted(set(int(l) for l in labels if l != -1))
    rows = []
    for i, lab in enumerate(labels):
        rows.append({'行号': i + 1,
                     '簇编号': int(lab) + 1 if lab >= 0 else '噪声',
                     '是否噪声': '是' if lab < 0 else '否'})

    centers = {}
    sizes = {}
    for c in clusters:
        m = labels == c
        sizes[int(c) + 1] = int(m.sum())
        centers[int(c) + 1] = [round(float(xy[m][:, 0].mean()), 1),
                               round(float(xy[m][:, 1].mean()), 1)]

    summary = {
        '要素数': n, '簇数': len(clusters), '噪声点数': n_noise,
        '噪声占比': round(n_noise / n, 4) if n else 0,
        '各簇规模': sizes, '簇中心(投影坐标米)': centers,
        'eps(米)': round(float(eps), 1), 'min_samples': int(min_samples),
    }
    note = ('噪声点是密度不足以成簇的孤立点，不代表数据错误。'
            'eps 越小簇越碎、噪声越多；eps 越大簇越粗、可能把不同聚集区并在一起。')
    if n_noise == n:
        warnings.append('全部点都被判为噪声：eps=%.0f 米可能过小，或数据本身没有聚集结构。'
                        % eps)
    return SpatialResult(
        kind='DBSCAN 空间聚类',
        table=_make_table('DBSCAN聚类结果', rows, ['行号', '簇编号', '是否噪声']),
        summary=summary,
        params={'eps': round(float(eps), 1), 'min_samples': int(min_samples),
                'metric': metric, 'auto_eps': bool(auto_eps)},
        warnings=warnings, note=note,
    )


def kde_density(gdf, bandwidth=None, grid=None):
    """KDE 核密度估计。

    返回 (每个点的密度值, 网格密度表, 统计)。
    bandwidth : 带宽（米），None 时用 Scott 法则自动估计。
    """
    import numpy as np
    from sklearn.neighbors import KernelDensity

    n = len(gdf)
    if n < 2:
        raise SpatialError('核密度估计至少需要 2 个点')
    xy = _xy(gdf)

    bw = bandwidth
    if bw is None:
        # Scott 法则：n^(-1/(d+4)) × 坐标标准差
        sd = xy.std(axis=0).mean()
        bw = float(sd * n ** (-1.0 / 6))
        if bw <= 0:
            bw = 100.0

    kde = KernelDensity(kernel='gaussian', bandwidth=bw)
    kde.fit(xy)
    dens = np.exp(kde.score_samples(xy))

    gx0, gy0 = xy[:, 0].min(), xy[:, 1].min()
    gx1, gy1 = xy[:, 0].max(), xy[:, 1].max()
    pad_x, pad_y = (gx1 - gx0) * 0.05, (gy1 - gy0) * 0.05
    nx = ny = 120
    gxs = np.linspace(gx0 - pad_x, gx1 + pad_x, nx)
    gys = np.linspace(gy0 - pad_y, gy1 + pad_y, ny)
    gx, gy = np.meshgrid(gxs, gys)
    grid_pts = np.c_[gx.ravel(), gy.ravel()]
    gdens = np.exp(kde.score_samples(grid_pts)).reshape(ny, nx)

    grid_table = Table('核密度网格', ['y序号', 'x序号', 'x(米)', 'y(米)', '密度'],
                       [[j + 1, i + 1, round(float(gxs[i]), 1), round(float(gys[j]), 1),
                         float(gdens[j, i])]
                        for j in range(ny) for i in range(nx)])

    summary = {
        '点数': n, '带宽(米)': round(float(bw), 1),
        '点密度范围': [float(dens.min()), float(dens.max())],
        '网格': '%d×%d' % (nx, ny),
        '网格密度范围': [float(gdens.min()), float(gdens.max())],
        '密度最高点序号': int(np.argmax(dens)) + 1,
    }
    return dens, grid_table, summary


# --------------------------------------------------------------------------
# B. 空间统计
# --------------------------------------------------------------------------

def moran_global(gdf, value_col, wtype='knn', k=8, threshold=5000.0,
                 permutations=999, transform='R'):
    """全局 Moran's I 空间自相关检验。"""
    import numpy as np
    from esda.moran import Moran

    v = _value_array(gdf, value_col)
    w, winfo, warns = build_weights(gdf, wtype, k, threshold, transform)

    mi = Moran(v, w, permutations=permutations)
    sig = _sig_label(mi.p_sim)

    summary = {
        'Morans I': round(float(mi.I), 4),
        '期望值': round(float(mi.EI), 4),
        '标准差': round(float(mi.seI_sim), 4),
        'z值': round(float(mi.z_sim), 4),
        'p值(置换)': round(float(mi.p_sim), 4),
        '置换次数': permutations,
        '显著性': sig,
        '空间分布判断': _moran_label(mi.I, mi.p_sim),
        '权重矩阵': winfo,
        '有效要素数': int(len(v)),
    }
    note = ('Morans I 取值 -1~1：接近 1 表示相似值聚集（高高相邻、低低相邻），'
            '接近 -1 表示相异值相邻（高低交错），接近 0 表示随机分布。'
            'p 值小于 0.05 才认为空间自相关显著。')
    return SpatialResult(kind='全局 Morans I', summary=summary,
                         params={'value_col': value_col, 'wtype': wtype, 'k': k,
                                 'threshold': threshold, 'transform': transform,
                                 'permutations': permutations},
                         warnings=warns, note=note)


def moran_local(gdf, value_col, wtype='knn', k=8, threshold=5000.0,
                permutations=999, alpha=0.05, transform='R'):
    """LISA 局部空间自相关，识别高-高/低-低/高-低/低-高四类集聚。"""
    import numpy as np
    from esda.moran import Moran_Local

    v = _value_array(gdf, value_col)
    w, winfo, warns = build_weights(gdf, wtype, k, threshold, transform)
    li = Moran_Local(v, w, permutations=permutations)

    quad = li.q          # 1 高-高 2 低-高 3 低-低 4 高-低
    lab_map = {1: '高-高', 2: '低-高', 3: '低-低', 4: '高-低'}
    rows = []
    for i in range(len(v)):
        sig = li.p_sim[i] < alpha
        rows.append({
            '行号': i + 1,
            '数值': round(float(v[i]), 4),
            '局部I': round(float(li.Is[i]), 4),
            'p值': round(float(li.p_sim[i]), 4),
            '集聚类型': lab_map.get(int(quad[i]), ''),
            '是否显著': '是' if sig else '否',
        })

    counts = {}
    for r in rows:
        if r['是否显著'] == '是':
            counts[r['集聚类型']] = counts.get(r['集聚类型'], 0) + 1
    summary = {
        '要素数': len(v), '显著性水平': alpha,
        '显著单元数': int(sum(1 for r in rows if r['是否显著'] == '是')),
        '显著单元占比': round(sum(1 for r in rows if r['是否显著'] == '是') / len(v), 4),
        '各类型显著单元数': counts,
        '权重矩阵': winfo,
    }
    note = ('高-高：该单元自身值高、邻居值也高，是热点核心；'
            '低-低：自身低、邻居也低，是冷点核心；'
            '高-低/低-高：自身与邻居差异大，是空间异常区。'
            '只有 p 值小于 %.2f 的单元才算显著。' % alpha)
    return SpatialResult(
        kind='LISA 局部空间自相关',
        table=_make_table('LISA结果', rows,
                          ['行号', '数值', '局部I', 'p值', '集聚类型', '是否显著']),
        summary=summary,
        params={'value_col': value_col, 'wtype': wtype, 'k': k, 'threshold': threshold,
                'permutations': permutations, 'alpha': alpha, 'transform': transform},
        warnings=warns, note=note,
    )


def getis_ord(gdf, value_col, wtype='knn', k=8, threshold=5000.0,
              permutations=999, alpha=0.05, transform='R', star=1.0):
    """Getis-Ord Gi* 热点分析。

    用的是 esda.getisord.G_Local，star 指定自权重：
      star=1.0  自身与邻居同等权重（GeoDa 默认做法）
      star=0.5  自身权重减半
      star=None 交给 esda 推断（不推荐，会出警告）
    """
    import numpy as np
    from esda.getisord import G_Local

    v = _value_array(gdf, value_col)
    w, winfo, warns = build_weights(gdf, wtype, k, threshold, transform)
    # Gi* 要求把自身也计入邻居。权重已行标准化时必须显式给自权重，
    # 否则 esda 只能按"行内最大权重"猜测，结果不可控。
    # n_jobs=1：esda 2.10 的 G_Local 默认 n_jobs=-1（走 joblib/loky 子进程），
    # 打包成 exe 后子进程会重新拉起 exe 并立刻崩溃（TerminatedWorkerError），
    # 所以这里强制串行。120 个要素 999 次置换串行约数秒，代价可接受。
    gi = G_Local(v, w, star=star, permutations=permutations, n_jobs=1)
    if star is None:
        warns.append('star 未指定，esda 会按行内最大权重推断自权重，结果可能不稳定。'
                     '建议显式指定 star（常用 1.0，即自身与邻居同等权重）。')

    zs = np.asarray(gi.Zs)
    rows = []
    for i in range(len(v)):
        z = float(zs[i])
        p = float(gi.p_sim[i])
        if p < alpha:
            lab = '热点' if z > 0 else '冷点'
        else:
            lab = '不显著'
        rows.append({'行号': i + 1, '数值': round(float(v[i]), 4),
                     'Gi* z值': round(z, 4), 'p值': round(p, 4), '类型': lab})

    hot = sum(1 for r in rows if r['类型'] == '热点')
    cold = sum(1 for r in rows if r['类型'] == '冷点')
    summary = {
        '要素数': len(v), '显著性水平': alpha,
        '热点数': hot, '冷点数': cold,
        '不显著数': len(v) - hot - cold,
        'z值范围': [round(float(zs.min()), 4), round(float(zs.max()), 4)],
        '权重矩阵': winfo,
    }
    note = ('Gi* 的 z 值大于 0 表示该单元及周边都是高值（热点），'
            '小于 0 表示都是低值（冷点）。'
            '只有 p 值小于 %.2f 才算显著热点/冷点。' % alpha)
    return SpatialResult(
        kind='Getis-Ord Gi* 热点分析',
        table=_make_table('Gi*结果', rows, ['行号', '数值', 'Gi* z值', 'p值', '类型']),
        summary=summary,
        params={'value_col': value_col, 'wtype': wtype, 'k': k, 'threshold': threshold,
                'permutations': permutations, 'alpha': alpha, 'transform': transform,
                'star': star},
        warnings=warns, note=note,
    )


def geary_c(gdf, value_col, wtype='knn', k=8, threshold=5000.0,
            permutations=999, transform='R'):
    """Geary's C 空间自相关（补充指标）。"""
    from esda.geary import Geary

    v = _value_array(gdf, value_col)
    w, winfo, warns = build_weights(gdf, wtype, k, threshold, transform)
    gc = Geary(v, w, permutations=permutations)
    summary = {
        'Gearys C': round(float(gc.C), 4),
        '期望值': round(float(gc.EC), 4),
        'z值': round(float(gc.z_sim), 4),
        'p值(置换)': round(float(gc.p_sim), 4),
        '显著性': _sig_label(gc.p_sim),
        '空间分布判断': _geary_label(gc.C, gc.p_sim),
        '权重矩阵': winfo,
    }
    note = ('Gearys C 与 Morans I 相反：小于 1 表示正空间自相关（相似值聚集），'
            '大于 1 表示负空间自相关，接近 1 表示随机。')
    return SpatialResult(kind='Gearys C', summary=summary,
                         params={'value_col': value_col, 'wtype': wtype, 'k': k,
                                 'threshold': threshold, 'permutations': permutations,
                                 'transform': transform},
                         warnings=warns, note=note)


def _value_array(gdf, value_col):
    import numpy as np
    if value_col not in gdf.columns:
        raise SpatialError('未找到数值列：%s' % value_col)
    v = np.array([_to_float(x) for x in gdf[value_col]], dtype=float)
    bad = int(np.isnan(v).sum())
    if bad == len(v):
        raise SpatialError('数值列 %s 没有任何可用数值' % value_col)
    if bad:
        # 用均值填充缺失，避免整行丢失
        v = np.where(np.isnan(v), np.nanmean(v), v)
    return v


def _to_float(x):
    try:
        return float(str(x).strip().replace(',', ''))
    except Exception:
        return float('nan')


def _sig_label(p):
    if p is None:
        return '无法判断'
    if p < 0.01:
        return '极显著（p<0.01）'
    if p < 0.05:
        return '显著（p<0.05）'
    if p < 0.1:
        return '弱显著（p<0.1）'
    return '不显著'


def _moran_label(I, p):
    if p is None or p >= 0.05:
        return '无显著空间自相关（随机分布）'
    if I > 0:
        return '显著正空间自相关：相似值趋于聚集'
    return '显著负空间自相关：相异值趋于相邻'


def _geary_label(C, p):
    if p is None or p >= 0.05:
        return '无显著空间自相关'
    if C < 1:
        return '显著正空间自相关：相似值趋于聚集'
    return '显著负空间自相关：相异值趋于相邻'


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import numpy as np
    import geopandas as gpd
    import shapely

    rng = np.random.default_rng(5)
    # 构造两簇 + 一个明显的空间自相关变量
    c1 = rng.normal([118.18, 39.63], 0.02, (70, 2))
    c2 = rng.normal([118.45, 39.75], 0.02, (50, 2))
    pts = np.vstack([c1, c2])
    val = np.concatenate([rng.normal(8000, 900, 70), rng.normal(3000, 600, 50)])
    gdf = gpd.GeoDataFrame({'名称': ['E%d' % i for i in range(120)],
                            '产值': val.round(1)},
                           geometry=gpd.points_from_xy(pts[:, 0], pts[:, 1]),
                           crs='EPSG:4326')
    print('测试数据: %d 个点' % len(gdf))

    for wt, kw in (('knn', {'k': 8}), ('distance', {'threshold': 4000})):
        w, info, warns = build_weights(gdf, wt, **kw)
        print('权重 %-9s: 平均邻居 %.2f, 连通分量 %s, 孤岛 %d %s'
              % (wt, info['平均邻居数'], info['连通分量数'], info['孤岛数'],
                 ('警告: ' + warns[0][:40]) if warns else ''))

    r = kmeans_spatial(gdf, k=2)
    print('K-Means k=2: 各簇规模 %s' % r.summary['各簇规模'])

    eps, note, kd = suggest_eps(gdf, min_samples=5)
    print('eps 自动建议: %.0f 米  %s' % (eps, note[:60]))

    r = dbscan_spatial(gdf, eps=None, min_samples=5, auto_eps=True)
    print('DBSCAN: 簇数 %d 噪声 %d (%.1f%%) eps=%.0f 米'
          % (r.summary['簇数'], r.summary['噪声点数'],
             r.summary['噪声占比'] * 100, r.summary['eps(米)']))
    if r.warnings:
        print('  警告: %s' % r.warnings[0][:70])

    dens, grid, s = kde_density(gdf)
    print('KDE: 带宽 %.0f 米, 网格 %s, 密度范围 %.2e~%.2e'
          % (s['带宽(米)'], s['网格'], s['点密度范围'][0], s['点密度范围'][1]))

    r = moran_global(gdf, '产值', wtype='knn', k=8)
    print('Morans I = %.4f  z=%.2f  p=%.4f  %s'
          % (r.summary['Morans I'], r.summary['z值'], r.summary['p值(置换)'],
             r.summary['空间分布判断']))

    r = moran_local(gdf, '产值', wtype='knn', k=8)
    print('LISA: 显著单元 %d 个, 类型分布 %s'
          % (r.summary['显著单元数'], r.summary['各类型显著单元数']))

    r = getis_ord(gdf, '产值', wtype='knn', k=8)
    print('Gi*: 热点 %d 冷点 %d 不显著 %d'
          % (r.summary['热点数'], r.summary['冷点数'], r.summary['不显著数']))

    r = geary_c(gdf, '产值', wtype='knn', k=8)
    print('Gearys C = %.4f  p=%.4f  %s'
          % (r.summary['Gearys C'], r.summary['p值(置换)'], r.summary['空间分布判断']))

    # 面数据的 Queen/Rook
    poly = gpd.GeoDataFrame({'区': ['A', 'B', 'C', 'D']}, geometry=[
        shapely.box(118.00, 39.50, 118.20, 39.65),
        shapely.box(118.20, 39.50, 118.40, 39.65),
        shapely.box(118.00, 39.65, 118.20, 39.80),
        shapely.box(118.20, 39.65, 118.40, 39.80)], crs='EPSG:4326')
    for wt in ('queen', 'rook'):
        w, info, warns = build_weights(poly, wt)
        print('权重 %-5s: 邻居数 %d~%d'
              % (wt, info['最小邻居数'], info['最大邻居数']))

    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
