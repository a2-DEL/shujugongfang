# -*- coding: utf-8 -*-
"""
industry.py —— 产业经济分析

七个板块，V1.0 全部实现（投入产出需用户自带投入产出表，没有则跳过）：

  1. 区位熵 LQ          —— 区域专业化程度，识别主导产业
  2. 赫芬达尔指数 HHI    —— 产业内企业规模集中度
  3. 行业集中度 CRn      —— 前 n 大企业份额
  4. 空间基尼系数 G      —— 产业空间分布不均衡程度
  5. EG 指数             —— 产业集聚度（剔除企业规模影响后的净集聚）
  6. Shift-Share 偏离份额 —— 区域增长的三分解
  7. 投入产出分析         —— 直接消耗系数、里昂惕夫逆矩阵、感应度/影响力系数

  附：空间计量基础（OLS + 空间相关性诊断）

重要约定：
  · 参照区域由用户指定（ref_areas），软件不预设。ref_areas=None 表示"全部区域作参照"。
  · EG 指数必须用企业级数据（企业 ID + 区域 + 产业 + 规模值），不能用区域汇总数据。
  · 每个结果都带 params + note，报告里要写清参照区域和口径。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .table import Table


@dataclass
class IndustryResult:
    kind: str
    table: Table = None
    table2: Table = None       # 副表（如区域汇总、里昂惕夫逆矩阵）
    table3: Table = None       # 第三张表（如感应度/影响力系数）
    summary: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    note: str = ''

    def as_dict(self):
        return {'kind': self.kind, 'summary': self.summary, 'params': self.params,
                'warnings': self.warnings, 'note': self.note}

    def tables(self):
        """按顺序返回所有非空表，供报告与界面使用。"""
        return [t for t in (self.table, self.table2, self.table3) if t is not None]


class IndustryError(Exception):
    """产业分析错误，界面层直接展示 message。"""


# --------------------------------------------------------------------------
# 通用工具
# --------------------------------------------------------------------------

def _to_float(x):
    try:
        return float(str(x).strip().replace(',', '').replace('%', ''))
    except Exception:
        return float('nan')


def _rows_as_dicts(rows):
    """统一输入为 dict 列表。

    接受三种形态：
      · Table（工程内部标准，header + list of list）
      · dict 列表（分析脚本常用）
      · list of list 且第一行是表头
    """
    if isinstance(rows, Table):
        h = list(rows.header)
        return [dict(zip(h, r)) for r in rows.rows]
    if not rows:
        return []
    if isinstance(rows[0], dict):
        return list(rows)
    if isinstance(rows[0], (list, tuple)):
        h = [str(c) for c in rows[0]]
        return [dict(zip(h, r)) for r in rows[1:]]
    raise IndustryError('无法识别的数据形态：请传入 Table、字典列表或含表头的二维列表')


def _make_table(name, dict_rows, columns=None):
    """dict 列表 → Table（与 gis/geocode 模块保持同一形态）。"""
    if not dict_rows:
        return Table(name, list(columns or []), [])
    cols = list(columns) if columns else list(dict_rows[0].keys())
    return Table(name, cols, [[r.get(c, '') for c in cols] for r in dict_rows])


def _table_dicts(t):
    """Table → dict 列表（读结果表时用）。"""
    if t is None:
        return []
    return [dict(zip(t.header, r)) for r in t.rows]


def _collect(rows, cols, key_cols):
    """按 key_cols 分组汇总 cols，返回 ({key_tuple: {col: sum}}, 首次出现顺序, 非数字个数)。

    注意参数顺序：cols 是被汇总的数值列，key_cols 是分组键。
    """
    if not rows:
        raise IndustryError('数据为空')
    rows = _rows_as_dicts(rows)
    for c in list(key_cols) + list(cols):
        if c not in rows[0]:
            raise IndustryError('未找到列：%s。可用列：%s' % (c, '、'.join(rows[0].keys())))
    agg = {}
    order = []
    bad = 0
    for r in rows:
        key = tuple(r.get(k) for k in key_cols)
        if key not in agg:
            agg[key] = {c: 0.0 for c in cols}
            order.append(key)
        for c in cols:
            v = _to_float(r.get(c))
            if v != v:      # NaN，不计入合计
                bad += 1
            else:
                agg[key][c] += v
    return agg, order, bad


def _pivot(rows, area_col, industry_col, value_col):
    """区域 × 产业 透视。

    返回 (区域列表, 产业列表, 值矩阵 dict[(区域,产业)] -> value, 缺失值条数)
    """
    rows = _rows_as_dicts(rows)
    areas, inds, mat = [], [], {}
    missing = 0
    for r in rows:
        a = r.get(area_col)
        i = r.get(industry_col)
        v = _to_float(r.get(value_col))
        if v != v:
            missing += 1
            continue
        if a not in areas:
            areas.append(a)
        if i not in inds:
            inds.append(i)
        mat[(a, i)] = mat.get((a, i), 0.0) + v
    if not areas:
        raise IndustryError('没有可用的数值（列 %s 全为空或非数字）' % value_col)
    return areas, inds, mat, missing


# --------------------------------------------------------------------------
# 1. 区位熵 LQ
# --------------------------------------------------------------------------

def location_quotient(rows, area_col, industry_col, value_col, ref_areas=None):
    """区位熵（Location Quotient）。

    LQ_ij = (区域i产业j / 区域i全部产业) / (参照区域产业j / 参照区域全部产业)

    ref_areas : None 表示用全部区域作参照；给列表则只用这些区域汇总作参照。
                参照区域是分析基准，必须在报告里写明。
    """
    areas, inds, mat, missing = _pivot(rows, area_col, industry_col, value_col)
    warnings = []
    if missing:
        warnings.append('列 %s 有 %d 个空值或非数字，已跳过。' % (value_col, missing))

    if ref_areas is None:
        ref = list(areas)
        ref_desc = '全部区域（共 %d 个）' % len(ref)
    else:
        ref = [a for a in ref_areas if a in areas]
        if not ref:
            raise IndustryError('指定的参照区域在数据里一个都没有：%s' % '、'.join(map(str, ref_areas)))
        miss = [a for a in ref_areas if a not in areas]
        if miss:
            warnings.append('以下参照区域不在数据中，已忽略：%s' % '、'.join(map(str, miss)))
        ref_desc = '指定区域：%s（共 %d 个）' % ('、'.join(map(str, ref)), len(ref))

    area_total = {a: sum(mat.get((a, i), 0.0) for i in inds) for a in areas}
    ref_ind_total = {i: sum(mat.get((a, i), 0.0) for a in ref) for i in inds}
    ref_total = sum(ref_ind_total.values())

    if ref_total <= 0:
        raise IndustryError('参照区域的数值合计为 0，无法计算区位熵')

    out = []
    for a in areas:
        if area_total[a] <= 0:
            continue
        for i in inds:
            v = mat.get((a, i), 0.0)
            if v == 0:
                continue
            lq = (v / area_total[a]) / (ref_ind_total[i] / ref_total)
            out.append({
                area_col: a, industry_col: i,
                value_col: round(v, 2),
                '区域占比': round(v / area_total[a], 4),
                '参照占比': round(ref_ind_total[i] / ref_total, 4),
                '区位熵LQ': round(lq, 3),
                '专业化判断': _lq_label(lq),
                '是否在参照区域': '是' if a in ref else '否',
            })

    # 按 LQ 降序
    out.sort(key=lambda r: -r['区位熵LQ'])
    n_spec = sum(1 for r in out if r['区位熵LQ'] >= 1.25)
    summary = {
        '区域数': len(areas), '产业数': len(inds), '结果行数': len(out),
        '参照区域': ref_desc, '参照区域数值合计': round(ref_total, 2),
        '专业化单元数(LQ≥1.25)': n_spec,
        '专业化单元占比': round(n_spec / len(out), 4) if out else 0,
        'LQ最大值': out[0]['区位熵LQ'] if out else None,
        'LQ最大值所在': '%s × %s' % (out[0][area_col], out[0][industry_col]) if out else None,
    }
    note = ('LQ 大于 1 表示该区域该产业的份额高于参照区域平均水平（相对专业化）；'
            '大于 1.25 通常认为是显著专业化，是主导产业候选；'
            '小于 0.8 表示该产业在该区域相对薄弱。'
            '注意：LQ 是相对指标，参照区域选得不同结论会变，报告里必须写明参照区域。')
    return IndustryResult(
        kind='区位熵 LQ',
        table=_make_table('区位熵', out,
                          [area_col, industry_col, value_col, '区域占比', '参照占比',
                           '区位熵LQ', '专业化判断', '是否在参照区域']),
        summary=summary,
        params={'area_col': area_col, 'industry_col': industry_col,
                'value_col': value_col, 'ref_areas': ref},
        warnings=warnings, note=note,
    )


def _lq_label(lq):
    if lq >= 2.0:
        return '高度专业化'
    if lq >= 1.25:
        return '显著专业化'
    if lq >= 0.8:
        return '一般水平'
    return '相对薄弱'


# --------------------------------------------------------------------------
# 2 & 3. HHI 与 CRn
# --------------------------------------------------------------------------

def hhi_cr(rows, firm_col, value_col, top_n=10):
    """赫芬达尔指数 HHI 与行业集中度 CRn。

    HHI = Σ(企业份额)²，取值 0~1（乘 10000 为传统口径）。
    CRn = 前 n 大企业份额之和。

    数据粒度必须是企业级（一个企业一行或按企业汇总）。
    """
    agg, order, bad = _collect(rows, [value_col], [firm_col])
    if bad:
        raise IndustryError('列 %s 有 %d 个非数字值，无法计算集中度' % (value_col, bad))

    firms = [(k[0], v[value_col]) for k, v in agg.items()]
    firms = [f for f in firms if f[1] > 0]
    if len(firms) < 2:
        raise IndustryError('有效企业数 %d 少于 2，无法计算集中度' % len(firms))

    total = sum(v for _, v in firms)
    shares = sorted((v / total for _, v in firms), reverse=True)
    hhi = sum(s * s for s in shares)

    n = len(shares)
    cr = {}
    for k in (3, 5, 10):
        if n >= k:
            cr['CR%d' % k] = round(sum(shares[:k]), 4)
        else:
            cr['CR%d' % k] = None

    top_rows = []
    ranked = sorted(firms, key=lambda f: -f[1])
    for idx, (name, v) in enumerate(ranked[:max(top_n, 10)], 1):
        top_rows.append({'排名': idx, firm_col: name, value_col: round(v, 2),
                         '份额': round(v / total, 4),
                         '累计份额': round(sum(x[1] for x in ranked[:idx]) / total, 4)})

    warnings = []
    if hhi < 0.01 and n > 100:
        warnings.append('HHI 极低（%.4f），说明企业数量多且规模接近，符合完全竞争特征。' % hhi)

    summary = {
        '企业数': n, '数值合计': round(total, 2),
        'HHI(0-1)': round(hhi, 4), 'HHI(0-10000)': round(hhi * 10000, 1),
        '市场结构判断': _hhi_label(hhi),
        **cr,
    }
    note = ('HHI 传统口径：小于 1500 为竞争型，1500~2500 为低寡占，'
            '大于 2500 为高寡占。CR3 小于 0.4 一般认为集中度较低，'
            '大于 0.7 为高度集中。份额口径为企业占全部企业合计的比重。')
    return IndustryResult(
        kind='HHI 与行业集中度',
        table=_make_table('企业份额排名', top_rows,
                          ['排名', firm_col, value_col, '份额', '累计份额']),
        summary=summary,
        params={'firm_col': firm_col, 'value_col': value_col, 'top_n': top_n},
        warnings=warnings, note=note,
    )


def _hhi_label(h):
    if h >= 0.25:
        return '高寡占型'
    if h >= 0.15:
        return '低寡占型'
    return '竞争型'


# --------------------------------------------------------------------------
# 4. 空间基尼系数
# --------------------------------------------------------------------------

def spatial_gini(rows, area_col, industry_col, value_col):
    """空间基尼系数（Gini 系数用于产业空间分布）。

    G = Σ_i (s_i − x_i)² / (1 − Σ_i x_i²)
      s_i : 区域 i 在该产业的份额
      x_i : 区域 i 在全部产业的份额

    取值 0~1，越大表示该产业空间分布越不均衡。
    """
    areas, inds, mat, missing = _pivot(rows, area_col, industry_col, value_col)
    warnings = []
    if missing:
        warnings.append('列 %s 有 %d 个空值或非数字，已跳过。' % (value_col, missing))

    area_total = {a: sum(mat.get((a, i), 0.0) for i in inds) for a in areas}
    grand = sum(area_total.values())
    if grand <= 0:
        raise IndustryError('数值合计为 0，无法计算空间基尼系数')

    x = {a: area_total[a] / grand for a in areas}
    x_sq = sum(v * v for v in x.values())
    if abs(1 - x_sq) < 1e-12:
        raise IndustryError('只有一个区域有数据，无法计算空间基尼系数')

    out = []
    for i in inds:
        ind_total = sum(mat.get((a, i), 0.0) for a in areas)
        if ind_total <= 0:
            continue
        g_num = sum((mat.get((a, i), 0.0) / ind_total - x[a]) ** 2 for a in areas)
        g = g_num / (1 - x_sq)
        out.append({industry_col: i, '数值合计': round(ind_total, 2),
                    '空间基尼系数': round(g, 4), '分布判断': _gini_label(g)})

    out.sort(key=lambda r: -r['空间基尼系数'])
    summary = {
        '区域数': len(areas), '产业数': len(out),
        '基尼系数最大值': out[0]['空间基尼系数'] if out else None,
        '基尼系数最高产业': out[0][industry_col] if out else None,
        '基尼系数均值': round(sum(r['空间基尼系数'] for r in out) / len(out), 4) if out else None,
    }
    note = ('空间基尼系数越大，该产业越集中在少数区域。'
            '它只反映分布不均衡，不区分"企业规模大造成的集中"和"企业扎堆造成的集中"——'
            '要区分这两者，用 EG 指数。')
    return IndustryResult(
        kind='空间基尼系数',
        table=_make_table('空间基尼系数', out,
                          [industry_col, '数值合计', '空间基尼系数', '分布判断']),
        summary=summary,
        params={'area_col': area_col, 'industry_col': industry_col, 'value_col': value_col},
        warnings=warnings, note=note,
    )


def _gini_label(g):
    if g >= 0.5:
        return '高度集中'
    if g >= 0.25:
        return '中度集中'
    if g >= 0.1:
        return '轻度集中'
    return '分布较均匀'


# --------------------------------------------------------------------------
# 5. EG 指数
# --------------------------------------------------------------------------

def ellison_glaeser(rows, area_col, industry_col, firm_col, value_col):
    """Ellison-Glaeser 产业集聚指数。

    EG = (G − (1 − Σs_i²)·H) / ((1 − Σs_i²)·(1 − H))

      G : 该产业的空间基尼系数
      H : 该产业的企业赫芬达尔指数
      s_i : 区域 i 的就业（规模）份额

    必须用企业级数据：每行一个企业，或按（企业×区域×产业）汇总。
    用区域汇总数据算出来的 EG 恒等于 G，没有意义——本函数会检测并拒绝。
    """
    rows = _rows_as_dicts(rows)

    # 检测是否误用汇总数据
    firms = set()
    for r in rows:
        f = r.get(firm_col)
        if f is None or f == '':
            raise IndustryError('列 %s 有空值，EG 指数需要每个企业都有标识' % firm_col)
        firms.add(f)

    areas = areas_of(rows, area_col)
    inds = inds_of(rows, industry_col)
    combos = set((r.get(area_col), r.get(industry_col)) for r in rows)

    # 判据一：企业名同时包含区域名和产业名 —— 明显是用"区域-产业"拼出来的假企业
    fake = 0
    for f in firms:
        s = str(f)
        if any(str(a) in s for a in areas) and any(str(i) in s for i in inds):
            fake += 1
    if fake == len(firms) and len(firms) > 0:
        raise IndustryError(
            '检测到企业列是由"区域+产业"拼接出来的（如"%s"），这不是真实企业标识。'
            'EG 指数必须用企业级数据（每行一个真实企业），'
            '用区域汇总数据算出来的结果恒等于空间基尼系数，没有分析意义。'
            '如果只有汇总数据，请改用空间基尼系数。'
            % str(sorted(firms)[0]))

    warnings = []
    # 判据二：每个（区域,产业）组合只有一个企业 —— 粒度可能不够，但不算错，只警告
    if len(firms) == len(combos):
        warnings.append(
            '企业数 %d 与（区域×产业）组合数 %d 完全相等，每个区域每个产业只有一家企业。'
            '这种情况下 HHI 恒为 1，EG 指数会失真。'
            '请确认数据确实是企业级，而不是区域汇总。'
            % (len(firms), len(combos)))

    # 企业 × 产业 的规模（一个企业可能跨产业，按产业分别算）
    out = []
    for i in inds:
        sub = [r for r in rows if r.get(industry_col) == i]
        if len(sub) < 2:
            continue
        firm_val = {}
        area_val = {}
        for r in sub:
            v = _to_float(r.get(value_col))
            if v != v or v <= 0:
                continue
            f = r.get(firm_col)
            a = r.get(area_col)
            firm_val[f] = firm_val.get(f, 0.0) + v
            area_val[a] = area_val.get(a, 0.0) + v
        if len(firm_val) < 2 or len(area_val) < 2:
            continue

        ind_total = sum(area_val.values())
        s = {a: v / ind_total for a, v in area_val.items()}
        s_sq = sum(v * v for v in s.values())

        firm_total = sum(firm_val.values())
        h = sum((v / firm_total) ** 2 for v in firm_val.values())

        # 全区域总份额（跨产业）
        all_area = {}
        for r in rows:
            v = _to_float(r.get(value_col))
            if v == v and v > 0:
                a = r.get(area_col)
                all_area[a] = all_area.get(a, 0.0) + v
        all_total = sum(all_area.values())
        x = {a: v / all_total for a, v in all_area.items()}
        x_sq = sum(v * v for v in x.values())
        if abs(1 - x_sq) < 1e-12:
            continue

        g = sum((s.get(a, 0.0) - x.get(a, 0.0)) ** 2 for a in set(list(s) + list(x))) / (1 - x_sq)
        denom = (1 - s_sq) * (1 - h)
        if abs(denom) < 1e-12:
            continue
        eg = (g - (1 - s_sq) * h) / denom

        out.append({
            industry_col: i, '企业数': len(firm_val), '区域数': len(area_val),
            '空间基尼G': round(g, 4), 'HHI(H)': round(h, 4),
            'EG指数': round(eg, 4), '集聚判断': _eg_label(eg),
        })

    if not out:
        raise IndustryError('没有任何产业满足计算条件（每个产业至少需要 2 个企业、2 个区域）')

    out.sort(key=lambda r: -r['EG指数'])
    summary = {
        '产业数': len(out),
        'EG最大值': out[0]['EG指数'], 'EG最大产业': out[0][industry_col],
        '显著集聚产业数(EG≥0.05)': sum(1 for r in out if r['EG指数'] >= 0.05),
    }
    note = ('EG 指数剔除了企业规模差异的影响，反映的是"企业是否扎堆"而非"企业是否很大"。'
            '判断标准（Ellison & Glaeser 1997）：EG < 0.02 无集聚，'
            '0.02~0.05 中度集聚，> 0.05 显著集聚。'
            '必须用企业级数据计算，用区域汇总数据算出来恒等于空间基尼系数。')
    return IndustryResult(
        kind='EG 产业集聚指数',
        table=_make_table('EG指数', out,
                          [industry_col, '企业数', '区域数', '空间基尼G', 'HHI(H)',
                           'EG指数', '集聚判断']),
        summary=summary,
        params={'area_col': area_col, 'industry_col': industry_col,
                'firm_col': firm_col, 'value_col': value_col},
        warnings=warnings, note=note,
    )


def areas_of(rows, area_col):
    seen = []
    for r in rows:
        a = r.get(area_col)
        if a not in seen:
            seen.append(a)
    return seen


def inds_of(rows, industry_col):
    seen = []
    for r in rows:
        i = r.get(industry_col)
        if i not in seen:
            seen.append(i)
    return seen


def _eg_label(eg):
    if eg >= 0.05:
        return '显著集聚'
    if eg >= 0.02:
        return '中度集聚'
    return '无明显集聚'


# --------------------------------------------------------------------------
# 6. Shift-Share 偏离份额分析
# --------------------------------------------------------------------------

def shift_share(rows, area_col, industry_col, base_col, report_col, ref_areas=None):
    """Shift-Share 偏离份额分析（增长的三分解）。

    每个区域每个产业的增长被分解为三项：
      全国份额分量 N   —— 假如该区域该产业按参照区域整体速度增长能增长多少
      产业结构分量 P   —— 参照区域该产业相对整体的速度差异带来的影响
      竞争力分量 D     —— 该区域该产业相对参照区域该产业的超速（正值即竞争优势）

    需要两列数值：基期 base_col 和报告期 report_col。
    ref_areas : None 表示全部区域作参照。
    """
    areas, inds, mat0, miss0 = _pivot(rows, area_col, industry_col, base_col)
    _, _, mat1, miss1 = _pivot(rows, area_col, industry_col, report_col)

    warnings = []
    if miss0 or miss1:
        warnings.append('基期有 %d 个、报告期有 %d 个空值或非数字，已跳过。'
                        % (miss0, miss1))

    if ref_areas is None:
        ref = list(areas)
        ref_desc = '全部区域（共 %d 个）' % len(ref)
    else:
        ref = [a for a in ref_areas if a in areas]
        if not ref:
            raise IndustryError('指定的参照区域在数据里一个都没有')
        ref_desc = '指定区域：%s（共 %d 个）' % ('、'.join(map(str, ref)), len(ref))

    # 参照区域汇总
    E_j0 = {i: sum(mat0.get((a, i), 0.0) for a in ref) for i in inds}
    E_j1 = {i: sum(mat1.get((a, i), 0.0) for a in ref) for i in inds}
    E0 = sum(E_j0.values())
    E1 = sum(E_j1.values())
    if E0 <= 0:
        raise IndustryError('参照区域基期合计为 0，无法分解')

    total_growth = E1 / E0 - 1.0

    out = []
    for a in areas:
        for i in inds:
            e0 = mat0.get((a, i), 0.0)
            e1 = mat1.get((a, i), 0.0)
            if e0 <= 0 and e1 <= 0:
                continue
            if e0 <= 0:
                # 基期为 0 无法分解，单列出来
                out.append({area_col: a, industry_col: i,
                            '基期': round(e0, 2), '报告期': round(e1, 2),
                            '总增长': round(e1 - e0, 2),
                            '全国份额分量N': None, '产业结构分量P': None,
                            '竞争力分量D': None, '说明': '基期为 0，无法分解'})
                continue

            N = e0 * total_growth
            if E_j0[i] > 0:
                P = e0 * ((E_j1[i] / E_j0[i]) - (E1 / E0))
                D = e0 * ((e1 / e0) - (E_j1[i] / E_j0[i]))
            else:
                P, D = 0.0, e0 * (e1 / e0 - 1.0)

            out.append({
                area_col: a, industry_col: i,
                '基期': round(e0, 2), '报告期': round(e1, 2),
                '总增长': round(e1 - e0, 2),
                '全国份额分量N': round(N, 2),
                '产业结构分量P': round(P, 2),
                '竞争力分量D': round(D, 2),
                '说明': '',
            })

    # 区域汇总
    area_sum = []
    for a in areas:
        sub = [r for r in out if r[area_col] == a and r['竞争力分量D'] is not None]
        if not sub:
            continue
        area_sum.append({
            area_col: a,
            '基期': round(sum(r['基期'] for r in sub), 2),
            '报告期': round(sum(r['报告期'] for r in sub), 2),
            '总增长': round(sum(r['总增长'] for r in sub), 2),
            '全国份额分量N': round(sum(r['全国份额分量N'] for r in sub), 2),
            '产业结构分量P': round(sum(r['产业结构分量P'] for r in sub), 2),
            '竞争力分量D': round(sum(r['竞争力分量D'] for r in sub), 2),
            '增长判断': _ss_label(sum(r['竞争力分量D'] for r in sub),
                                 sum(r['总增长'] for r in sub)),
        })
    area_sum.sort(key=lambda r: -r['竞争力分量D'])

    summary = {
        '区域数': len(areas), '产业数': len(inds), '参照区域': ref_desc,
        '参照区域基期合计': round(E0, 2), '参照区域报告期合计': round(E1, 2),
        '参照区域整体增长率': round(total_growth, 4),
        '有竞争优势的区域数(D>0)': sum(1 for r in area_sum if r['竞争力分量D'] > 0),
        '竞争力最强的区域': area_sum[0][area_col] if area_sum else None,
        '竞争力分量最大值': area_sum[0]['竞争力分量D'] if area_sum else None,
    }
    note = ('三项之和等于实际增长：总增长 = N + P + D。'
            'N 是"水涨船高"的部分（参照区域整体在增长），'
            'P 反映区域产业结构是否占优（结构分量正说明该区域偏重快增长产业），'
            'D 是真正的区域竞争力（正值表示该区域该产业跑赢参照区域）。'
            '分析结论应主要看 D。')
    return IndustryResult(
        kind='Shift-Share 偏离份额分析',
        table=_make_table('Shift-Share明细', out,
                          [area_col, industry_col, '基期', '报告期', '总增长',
                           '全国份额分量N', '产业结构分量P', '竞争力分量D', '说明']),
        summary=summary,
        params={'area_col': area_col, 'industry_col': industry_col,
                'base_col': base_col, 'report_col': report_col, 'ref_areas': ref},
        warnings=warnings, note=note,
        table2=_make_table('区域汇总', area_sum,
                           [area_col, '基期', '报告期', '总增长',
                            '全国份额分量N', '产业结构分量P', '竞争力分量D', '增长判断']),
    )


def _ss_label(D, G):
    if D > 0:
        return '有竞争优势' if G > 0 else '结构拖累但有竞争力'
    if D < 0:
        return '竞争力不足'
    return '与参照区域同步'


# --------------------------------------------------------------------------
# 7. 投入产出分析
# --------------------------------------------------------------------------

def input_output(z_table, x_row=None, sector_names=None):
    """投入产出分析。

    z_table : 中间投入矩阵，n×n。Table 的第一列是部门名，其余 n 列是对应部门的投入。
    x_row   : 总产出向量（可选）。给定时算完全需要系数矩阵和感应度/影响力系数；
              不给定时只能算直接消耗系数。

    输出：
      · 直接消耗系数矩阵 A = Z / x_j
      · 里昂惕夫逆矩阵 (I−A)^-1
      · 感应度系数 / 影响力系数（需要 x_row）
    """
    import numpy as np

    if z_table is None or not z_table.rows:
        raise IndustryError('中间投入矩阵为空')
    first = z_table.header[0]
    sectors = [r[0] for r in z_table.rows]
    n = len(sectors)
    val_cols = list(z_table.header[1:])
    if len(val_cols) != n:
        raise IndustryError('中间投入矩阵应为 n×n：检测到 %d 个部门、%d 个数值列，'
                           '请确认每行每列一一对应' % (n, len(val_cols)))

    Z = np.zeros((n, n))
    for i, r in enumerate(z_table.rows):
        for j in range(n):
            v = _to_float(r[j + 1] if j + 1 < len(r) else '')
            Z[i, j] = 0.0 if v != v else v
    if (Z < 0).any():
        raise IndustryError('中间投入矩阵出现负值，投入产出表不允许负数')

    warnings = []
    if x_row is None:
        # 用列合计近似总产出（只用于直接消耗系数）
        warnings.append('未提供总产出，用中间投入矩阵的列合计近似，'
                        '因此无法计算里昂惕夫逆矩阵和感应度/影响力系数。'
                        '要完整分析请提供总产出向量。')
        x = Z.sum(axis=0)
    else:
        x = np.array([_to_float(v) for v in x_row], dtype=float)
        if len(x) != n:
            raise IndustryError('总产出向量长度 %d 与部门数 %d 不一致' % (len(x), n))
        if np.isnan(x).any() or (x <= 0).any():
            raise IndustryError('总产出向量含空值或非正数')

    col_sum = x if x_row is not None else Z.sum(axis=0)
    if (col_sum <= 0).any():
        raise IndustryError('有部门的投入合计为 0，无法计算直接消耗系数')

    A = Z / col_sum
    rows = []
    for i in range(n):
        rec = {first: sectors[i]}
        for j in range(n):
            rec[val_cols[j]] = round(float(A[i, j]), 4)
        rows.append(rec)

    res = IndustryResult(
        kind='投入产出分析',
        table=_make_table('直接消耗系数矩阵A', rows, [first] + val_cols),
        summary={'部门数': n, '直接消耗系数最大值': round(float(A.max()), 4),
                 '直接消耗系数均值': round(float(A.mean()), 4)},
        params={'x_row': '列合计近似' if x_row is None else '用户提供'},
        warnings=warnings,
        note=('直接消耗系数 A[i][j] 表示部门 j 每产出 1 单位需要直接消耗部门 i 多少单位。'
              '提供总产出向量后可得里昂惕夫逆矩阵与感应度/影响力系数。'),
    )

    if x_row is not None:
        try:
            I = np.eye(n)
            B = np.linalg.inv(I - A)
        except np.linalg.LinAlgError:
            warnings.append('(I−A) 矩阵奇异，无法求逆。请检查矩阵是否满足可分解条件。')
            return res
        if (B < -1e-9).any():
            warnings.append('里昂惕夫逆矩阵出现负值，说明投入产出表数据可能有问题。')

        rows_b = []
        for i in range(n):
            rec = {first: sectors[i]}
            for j in range(n):
                rec[val_cols[j]] = round(float(B[i, j]), 4)
            rows_b.append(rec)

        # 感应度系数 = 该行合计 / 各行合计的平均；影响力系数 = 该列合计 / 各列合计的平均
        row_sums = B.sum(axis=1)
        col_sums = B.sum(axis=0)
        sens = row_sums / row_sums.mean()
        power = col_sums / col_sums.mean()

        coef_rows = []
        for i in range(n):
            coef_rows.append({
                '部门': sectors[i],
                '完全需要系数行合计': round(float(row_sums[i]), 4),
                '感应度系数': round(float(sens[i]), 4),
                '完全需要系数列合计': round(float(col_sums[i]), 4),
                '影响力系数': round(float(power[i]), 4),
                '判断': _io_label(sens[i], power[i]),
            })
        coef_rows.sort(key=lambda r: -r['感应度系数'])

        res.table2 = _make_table('里昂惕夫逆矩阵', rows_b, [first] + val_cols)
        res.table3 = _make_table('感应度与影响力系数', coef_rows,
                                 ['部门', '完全需要系数行合计', '感应度系数',
                                  '完全需要系数列合计', '影响力系数', '判断'])
        res.summary.update({
            '感应度系数最大值': round(float(sens.max()), 4),
            '感应度最高部门': sectors[int(sens.argmax())],
            '影响力系数最大值': round(float(power.max()), 4),
            '影响力最高部门': sectors[int(power.argmax())],
            '前向关联强部门数(感应度>1)': int((sens > 1).sum()),
            '后向关联强部门数(影响力>1)': int((power > 1).sum()),
        })
        res.note = ('直接消耗系数 A[i][j]：部门 j 每产出 1 单位需直接消耗部门 i 多少单位。'
                    '感应度系数大于 1 说明该部门被其他部门大量需求（前向关联强，是基础产业）；'
                    '影响力系数大于 1 说明该部门对其他部门拉动强（后向关联强，是主导产业候选）。')
    return res


def _io_label(sens, power):
    a = '前向关联强' if sens > 1 else '前向关联弱'
    b = '后向关联强' if power > 1 else '后向关联弱'
    return a + '、' + b


# --------------------------------------------------------------------------
# 空间计量基础（逐步深入，V1.0 只做 OLS + 空间诊断）
# --------------------------------------------------------------------------

def ols_spatial_diagnosis(gdf, y_col, x_cols, wtype='knn', k=8, threshold=5000.0):
    """OLS 回归 + 空间相关性诊断。

    做三件事：
      1. 跑 OLS，输出系数、标准误、t 值、p 值、R²
      2. 对残差算 Moran's I —— 残差仍有空间自相关说明模型漏掉了空间因素
      3. 给出下一步建议（该上 SAR 还是 SEM）

    V1.0 不直接上 SAR/SEM/SDM/空间面板，避免小白误用。
    """
    import numpy as np
    import statsmodels.api as sm
    from .spatial import build_weights, _value_array

    if not x_cols:
        raise IndustryError('至少需要一个自变量')
    for c in [y_col] + list(x_cols):
        if c not in gdf.columns:
            raise IndustryError('未找到列：%s' % c)

    y = _value_array(gdf, y_col)
    X = np.column_stack([_value_array(gdf, c) for c in x_cols])
    X = sm.add_constant(X, has_constant='add')
    names = ['常数项'] + list(x_cols)

    if len(y) <= X.shape[1] + 1:
        raise IndustryError('样本量 %d 不足以估计 %d 个参数'
                           % (len(y), X.shape[1]))

    model = sm.OLS(y, X).fit()

    coef_rows = []
    for i, nm in enumerate(names):
        coef_rows.append({
            '变量': nm, '系数': round(float(model.params[i]), 4),
            '标准误': round(float(model.bse[i]), 4),
            't值': round(float(model.tvalues[i]), 4),
            'p值': round(float(model.pvalues[i]), 4),
            '显著性': _p_label(model.pvalues[i]),
        })

    # 残差空间自相关
    resid = model.resid
    w, winfo, warns = build_weights(gdf, wtype, k, threshold, 'R')
    from esda.moran import Moran
    mi = Moran(resid, w, permutations=999)

    resid_sig = mi.p_sim < 0.05
    if resid_sig and mi.I > 0:
        advice = ('残差存在显著正空间自相关（I=%.4f, p=%.4f），说明 OLS 遗漏了空间因素，'
                  '系数估计有偏。下一步建议：先考虑加入空间滞后项（SAR）'
                  '或空间误差项（SEM）模型。' % (mi.I, mi.p_sim))
    elif resid_sig and mi.I < 0:
        advice = ('残差存在显著负空间自相关（I=%.4f, p=%.4f），'
                  '可能存在空间竞争或溢出效应。'
                  '下一步建议：考虑空间杜宾模型（SDM）。' % (mi.I, mi.p_sim))
    else:
        advice = ('残差无显著空间自相关（I=%.4f, p=%.4f），OLS 结果可以采信，'
                  '不需要上空间计量模型。' % (mi.I, mi.p_sim))

    summary = {
        '样本量': int(model.nobs), '自变量数': len(x_cols),
        'R²': round(float(model.rsquared), 4),
        '调整R²': round(float(model.rsquared_adj), 4),
        'F统计量': round(float(model.fvalue), 4),
        'F检验p值': round(float(model.f_pvalue), 6),
        '残差Morans I': round(float(mi.I), 4),
        '残差Morans I p值': round(float(mi.p_sim), 4),
        '残差空间自相关': '显著' if resid_sig else '不显著',
        '下一步建议': advice,
        '权重矩阵': winfo,
    }
    note = ('OLS 是最基础的回归。关键看两点：'
            '一是各自变量的 p 值（小于 0.05 才算显著）；'
            '二是残差的空间自相关——如果残差还有空间聚集，说明模型没抓住空间结构，'
            '必须换空间计量模型，否则结论不可靠。')
    return IndustryResult(
        kind='OLS 回归 + 空间诊断',
        table=_make_table('OLS系数', coef_rows,
                          ['变量', '系数', '标准误', 't值', 'p值', '显著性']),
        summary=summary,
        params={'y_col': y_col, 'x_cols': list(x_cols), 'wtype': wtype,
                'k': k, 'threshold': threshold},
        warnings=warns, note=note,
    )


def _p_label(p):
    if p < 0.01:
        return '***'
    if p < 0.05:
        return '**'
    if p < 0.1:
        return '*'
    return ''


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import numpy as np

    rng = np.random.default_rng(11)
    # 构造：唐山 12 个区县 × 6 个产业，两期数据，企业级
    areas = ['路北区', '丰南区', '丰润区', '古冶区', '开平区', '曹妃甸区',
             '滦南县', '乐亭县', '迁西县', '玉田县', '遵化市', '迁安市']
    inds = ['装备制造', '钢铁', '化工', '食品加工', '医药', '电子信息']
    base_w = {'装备制造': 900, '钢铁': 1200, '化工': 600,
              '食品加工': 400, '医药': 250, '电子信息': 180}

    rows = []
    fid = 1
    for a in areas:
        for i in inds:
            # 让钢铁、装备制造集中在路北/迁安，制造出真实集聚结构
            boost = 2.6 if (i in ('钢铁', '装备制造') and a in ('路北区', '迁安市')) else 1.0
            n_firms = max(2, int(rng.integers(3, 9)))
            for _ in range(n_firms):
                e0 = float(base_w[i] * boost * rng.uniform(0.5, 1.6))
                g = 0.28 if i in ('电子信息', '医药') else 0.12
                e1 = e0 * (1 + g * rng.uniform(0.6, 1.5))
                rows.append({'区县': a, '产业': i, '企业': 'F%04d' % fid,
                             '基期产值': round(e0, 1), '报告期产值': round(e1, 1)})
                fid += 1
    print('测试数据: %d 行企业级记录, %d 个区县 × %d 个产业, %d 家企业'
          % (len(rows), len(areas), len(inds), fid - 1))

    r = location_quotient(rows, '区县', '产业', '报告期产值')
    print('\n区位熵: %d 行结果, 专业化单元 %d 个'
          % (r.summary['结果行数'], r.summary['专业化单元数(LQ≥1.25)']))
    print('  最高: %s  LQ=%.3f  %s'
          % (r.summary['LQ最大值所在'], r.summary['LQ最大值'],
             _table_dicts(r.table)[0]['专业化判断']))

    r2 = location_quotient(rows, '区县', '产业', '报告期产值',
                           ref_areas=['路北区', '丰南区'])
    print('  自定义参照区域: %s' % r2.summary['参照区域'][:40])

    r = hhi_cr(rows, '企业', '报告期产值')
    print('\nHHI = %.4f (%s)  CR3=%s  CR5=%s'
          % (r.summary['HHI(0-1)'], r.summary['市场结构判断'],
             r.summary.get('CR3'), r.summary.get('CR5')))

    r = spatial_gini(rows, '区县', '产业', '报告期产值')
    print('\n空间基尼: 最高 %s = %.4f  均值 %.4f'
          % (r.summary['基尼系数最高产业'], r.summary['基尼系数最大值'],
             r.summary['基尼系数均值']))

    r = ellison_glaeser(rows, '区县', '产业', '企业', '报告期产值')
    print('\nEG 指数: %d 个产业, 最高 %s = %.4f, 显著集聚 %d 个'
          % (r.summary['产业数'], r.summary['EG最大产业'], r.summary['EG最大值'],
             r.summary['显著集聚产业数(EG≥0.05)']))
    print('  前三: %s' % ' | '.join('%s=%.3f' % (x['产业'], x['EG指数'])
                                   for x in _table_dicts(r.table)[:3]))

    # EG 误用汇总数据的拦截
    summ = []
    for a in areas:
        for i in inds:
            summ.append({'区县': a, '产业': i, '企业': '%s-%s' % (a, i),
                         '产值': sum(x['报告期产值'] for x in rows
                                    if x['区县'] == a and x['产业'] == i)})
    try:
        ellison_glaeser(summ, '区县', '产业', '企业', '产值')
        print('  [错误] 汇总数据没有被拦截！')
    except IndustryError as e:
        print('  拦截汇总数据: %s' % str(e)[:52])

    r = shift_share(rows, '区县', '产业', '基期产值', '报告期产值')
    print('\nShift-Share: 参照整体增长 %.2f%%, 有竞争优势区域 %d 个'
          % (r.summary['参照区域整体增长率'] * 100,
             r.summary['有竞争优势的区域数(D>0)']))
    print('  竞争力最强: %s  D=%.1f'
          % (r.summary['竞争力最强的区域'], r.summary['竞争力分量最大值']))
    # 验证 N+P+D = 总增长（各项已四舍五入到 2 位小数，容忍累积舍入误差）
    chk = [x for x in _table_dicts(r.table) if x['竞争力分量D'] not in (None, '')]
    err = max(abs((x['全国份额分量N'] + x['产业结构分量P'] + x['竞争力分量D'])
                  - x['总增长']) for x in chk)
    print('  分解闭合误差(应为0): %.6f %s' % (err, '通过' if err < 0.05 else '异常！'))

    # 投入产出：3 部门
    z = Table('中间投入', ['部门', '农业', '工业', '服务业'], [
        ['农业', 12.0, 45.0, 8.0],
        ['工业', 20.0, 320.0, 60.0],
        ['服务业', 6.0, 90.0, 70.0],
    ])
    r = input_output(z, x_row=[100.0, 500.0, 300.0])
    print('\n投入产出: %d 部门, A矩阵最大 %.4f'
          % (r.summary['部门数'], r.summary['直接消耗系数最大值']))
    print('  感应度最高: %s=%.3f   影响力最高: %s=%.3f'
          % (r.summary['感应度最高部门'], r.summary['感应度系数最大值'],
             r.summary['影响力最高部门'], r.summary['影响力系数最大值']))

    r = input_output(z)
    print('  不给总产出: %s' % r.warnings[0][:40])

    # OLS + 空间诊断
    import geopandas as gpd
    n = 120
    xy = rng.normal([118.2, 39.6], 0.15, (n, 2))
    x1 = rng.normal(50, 10, n)
    x2 = rng.normal(20, 5, n)
    # 让 y 依赖 x1 且带空间聚集噪声（制造残差空间自相关）
    noise = rng.normal(0, 1, n)
    for _ in range(3):
        noise = 0.6 * noise + 0.4 * np.roll(noise, 1)
    y = 3.0 + 0.8 * x1 + 0.5 * x2 + noise * 4
    gdf = gpd.GeoDataFrame({'产值': y.round(2), '研发投入': x1.round(2),
                            '从业人员': x2.round(2)},
                           geometry=gpd.points_from_xy(xy[:, 0], xy[:, 1]),
                           crs='EPSG:4326')
    r = ols_spatial_diagnosis(gdf, '产值', ['研发投入', '从业人员'])
    print('\nOLS: n=%d  R²=%.4f  调整R²=%.4f'
          % (r.summary['样本量'], r.summary['R²'], r.summary['调整R²']))
    print('  系数: %s' % ' | '.join('%s=%.3f(p=%.3f)' % (x['变量'], x['系数'], x['p值'])
                                   for x in _table_dicts(r.table)))
    print('  残差Morans I = %.4f  p=%.4f  → %s'
          % (r.summary['残差Morans I'], r.summary['残差Morans I p值'],
             r.summary['残差空间自相关']))
    print('  建议: %s' % r.summary['下一步建议'][:70])

    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
