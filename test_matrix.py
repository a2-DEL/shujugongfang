# -*- coding: utf-8 -*-
"""
数据工坊 · 全功能覆盖矩阵

目的：不是"打开界面点一遍"，而是对每个公开功能真实执行并断言输出结构。
每个用例都用自己的数据跑，失败会打印可定位的异常与上下文。

用法：
    python test_matrix.py              全部跑
    python test_matrix.py 地理         只跑分组名或用例名含"地理"的
    python test_matrix.py --list       只列用例

输出：
    控制台逐项 PASS/FAIL
    build/matrix/report.md   完整报告
    build/matrix/artifacts/  生成的图表/文档/大屏等产物
"""

import os
import shutil
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'src')
if SRC not in sys.path:
    sys.path.insert(0, SRC)
os.environ.setdefault('JOBLIB_MULTIPROCESSING', '0')
os.environ.setdefault('DW_ASSETS', os.path.join(HERE, 'assets'))

OUT = os.path.join(HERE, 'build', 'matrix')
ART = os.path.join(OUT, 'artifacts')
DATA = os.path.join(os.path.dirname(HERE), '数据')

CASES = []


def case(group, name):
    def deco(fn):
        CASES.append((group, name, fn))
        return fn
    return deco


# ==========================================================================
# 夹具
# ==========================================================================

_cache = {}


def real_table():
    """真实数据：7061 行 × 9 列（含尾部 3451 行空行）。"""
    if 'real' not in _cache:
        from core.io_read import read_file
        tables, _ = read_file(os.path.join(
            DATA, '国家级非物质文化遗产代表性项目名录.xlsx'))
        _cache['real'] = tables[0]
    return _cache['real'].copy()


def clean_table():
    """清洗后：3610 行有效数据。"""
    if 'clean' not in _cache:
        from core.transform import filter_rows, Condition
        t = real_table()
        out, _ = filter_rows(t, [Condition('名称', 'not_empty')])
        _cache['clean'] = out
    return _cache['clean'].copy()


def num_table():
    """数值夹具（真实派生）：每类别的项目数 / 名称数 / 保护单位数。"""
    if 'num' not in _cache:
        from core.table import Table
        t = clean_table()
        ic, nc, sc = (t.col_index('类别'), t.col_index('名称'),
                      t.col_index('保护单位'))
        agg = {}
        for r in t.rows:
            k = str(r[ic]).strip()
            a = agg.setdefault(k, [0, set(), set()])
            a[0] += 1
            a[1].add(str(r[nc]).strip())
            a[2].add(str(r[sc]).strip())
        rows = [[k, v[0], len(v[1]), len(v[2])] for k, v in agg.items()]
        rows.sort(key=lambda x: -x[1])
        _cache['num'] = Table('类别指标', ['类别', '项目数', '项目名称数',
                                          '保护单位数'], rows)
    return _cache['num'].copy()


def time_table():
    """时间夹具：公布时间 × 类别 的项目数。"""
    if 'time' not in _cache:
        from core.table import Table
        t = clean_table()
        ic, tc = t.col_index('类别'), t.col_index('公布时间')
        agg = {}
        for r in t.rows:
            key = (str(r[tc]).replace('\n', ' ').strip(), str(r[ic]).strip())
            agg[key] = agg.get(key, 0) + 1
        rows = [[k[0], k[1], v] for k, v in sorted(agg.items())]
        _cache['time'] = Table('批次结构', ['公布时间', '类别', '项目数'], rows)
    return _cache['time'].copy()


def geo_table():
    """地理编码后的表（只编码前 800 行，够验证结构）。"""
    if 'geo' not in _cache:
        from core.table import Table
        from core.geocode import geocode_table
        t = clean_table()
        rows = t.rows[:800]
        sub = Table('样本', t.header, [list(r) for r in rows])
        out, stat = geocode_table(sub, '申报地区或单位')
        _cache['geo'] = (out, stat)
    return _cache['geo'][0].copy(), dict(_cache['geo'][1])


def gdf_points(n=600):
    """空间点数据（真实经纬度）。"""
    key = 'gdf%d' % n
    if key not in _cache:
        from core.gis import table_to_gdf
        t, _ = geo_table()
        t = t.copy()
        t.rows = t.rows[:n]
        _cache[key] = table_to_gdf(t, '地理_经度', '地理_纬度', crs='WGS84')
    return _cache[key].copy()


def firm_table():
    """企业级夹具：3 区域 × 3 产业，用于 EG / Shift-Share。"""
    rows = []
    spec = {('河北', '陶瓷'): 40, ('河北', '纺织'): 25, ('河北', '食品'): 35,
            ('江苏', '陶瓷'): 30, ('江苏', '纺织'): 55, ('江苏', '食品'): 15,
            ('广东', '陶瓷'): 18, ('广东', '纺织'): 22, ('广东', '食品'): 60}
    for (area, ind), n in spec.items():
        for i in range(n):
            rows.append({'区域': area, '产业': ind,
                         '企业': '%s-%s-%02d' % (area, ind, i),
                         '产值': 100 + i * 3})
    return rows


def io_table(as_table=False):
    """投入产出表夹具：3 部门。as_table=True 时返回统一数据模型的 Table。"""
    import pandas as pd
    df = pd.DataFrame(
        [[20.0, 10.0, 5.0], [8.0, 30.0, 12.0], [4.0, 6.0, 25.0]],
        index=['农业', '工业', '服务'], columns=['农业', '工业', '服务'])
    if not as_table:
        return df
    from core.table import Table
    rows = [[idx] + ['%g' % v for v in df.loc[idx].tolist()]
            for idx in df.index]
    return Table('投入产出', ['部门'] + list(df.columns), rows)


def art(name):
    p = os.path.join(ART, name)
    d = os.path.dirname(p)
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    return p


def _tup(res):
    """transform 多数函数返回 (table, step)，统一取表。"""
    return res[0] if isinstance(res, tuple) else res


def need(cond, msg):
    if not cond:
        raise AssertionError(msg)


# ==========================================================================
# 01 文件读取
# ==========================================================================

@case('01 读取', 'xlsx 工作表与规模')
def _():
    t = real_table()
    need(t.n_rows == 7061, '行数应为 7061，实际 %d' % t.n_rows)
    need(t.n_cols == 9, '列数应为 9，实际 %d' % t.n_cols)
    need(t.header[3] == '名称', '第 4 列应为「名称」')
    return '%d 行 × %d 列' % (t.n_rows, t.n_cols)


@case('01 读取', 'csv 读取（UTF-8 与 GBK）')
def _():
    from core.io_read import read_file
    from core.table import Table
    t = clean_table()
    t.rows = t.rows[:50]
    outs = []
    for enc in ('utf-8-sig', 'gbk'):
        p = art('read/sample_%s.csv' % enc.replace('-', ''))
        import csv
        with open(p, 'w', encoding=enc, newline='') as f:
            w = csv.writer(f)
            w.writerow(t.header)
            for r in t.rows:
                w.writerow(r)
        got, label = read_file(p)
        need(len(got) >= 1, 'csv 未解析出表')
        need(got[0].n_rows == 50, '%s 读出行数应为 50，实际 %d'
             % (enc, got[0].n_rows))
        outs.append('%s=%d行' % (enc, got[0].n_rows))
    return ' '.join(outs)


@case('01 读取', 'txt 制表符分隔')
def _():
    from core.io_read import read_file
    t = clean_table()
    t.rows = t.rows[:20]
    p = art('read/sample.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\t'.join(t.header) + '\n')
        for r in t.rows:
            f.write('\t'.join(str(x).replace('\n', ' ') for x in r) + '\n')
    got, _ = read_file(p)
    need(got and got[0].n_rows == 20, 'txt 行数不符')
    return '20 行'


@case('01 读取', 'docx 表格提取')
def _():
    from docx import Document
    from core.io_read import read_file
    p = art('read/sample.docx')
    d = Document()
    d.add_paragraph('这是一份用于测试的文档。')
    tb = d.add_table(rows=3, cols=3)
    for i, row in enumerate([['城市', '项目数', '占比'],
                             ['唐山', '12', '0.30'],
                             ['苏州', '28', '0.70']]):
        for j, v in enumerate(row):
            tb.cell(i, j).text = v
    d.save(p)
    got, label = read_file(p)
    need(got, 'docx 未解析出表')
    need(got[0].n_rows == 2, 'docx 表应有 2 行数据，实际 %d' % got[0].n_rows)
    need(got[0].header[0] == '城市', 'docx 表头应为首列「城市」')
    return '2 行，标签=%s' % label


@case('01 读取', 'doc 旧格式（真实文件）')
def _():
    from core.io_read import read_file
    p = os.path.join(DATA, '国家级非物质文化遗产生产性保护示范基地名单.doc')
    if not os.path.exists(p):
        return '跳过：缺样本'
    t0 = time.time()
    got, label = read_file(p)
    need(got, 'doc 未解析出内容')
    n = sum(t.n_rows for t in got)
    need(n > 0, 'doc 解析出的表全为空')
    return '%d 张表 / %d 行 / %.1fs' % (len(got), n, time.time() - t0)


@case('01 读取', 'pdf 文本与表格（真实文件）')
def _():
    from core.io_read import read_file
    p = os.path.join(DATA, '珍品宣传册.pdf')
    if not os.path.exists(p):
        return '跳过：缺样本'
    t0 = time.time()
    got, label = read_file(p)
    need(got, 'pdf 未解析出内容')
    chars = sum(len(str(c)) for t in got for r in t.rows for c in r)
    need(chars > 50, 'pdf 提取到的文字过少：%d 字' % chars)
    return '%d 张表 / %d 字 / %.1fs' % (len(got), chars, time.time() - t0)


@case('01 读取', '未知格式给出明确报错')
def _():
    from core.io_read import read_file, ReadError
    p = art('read/bad.xyz')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('x')
    try:
        read_file(p)
    except ReadError as e:
        return 'ReadError: %s' % str(e)[:40]
    except Exception as e:
        return '%s: %s' % (type(e).__name__, str(e)[:40])
    raise AssertionError('未知格式竟然没报错')


# ==========================================================================
# 02 字段识别与分类
# ==========================================================================

@case('02 字段识别', 'build_columns 角色判定')
def _():
    from core.classify import build_columns
    cols = build_columns(real_table())
    need(len(cols) == 9, '应识别 9 列')
    m = {c.name: c.role for c in cols}
    need(m['类别'] == 'dim', '类别 应为 dim，实际 %s' % m['类别'])
    need(m['公布时间'] == 'time', '公布时间 应为 time，实际 %s' % m['公布时间'])
    need(m['名称'] == 'text', '名称 应为 text，实际 %s' % m['名称'])
    need(m['序号'] == 'id', '序号 应为 id，实际 %s' % m['序号'])
    return ' '.join('%s=%s' % (k, v) for k, v in list(m.items())[:4])


@case('02 字段识别', '建议分组字段')
def _():
    from core.classify import suggest_group_columns
    g = suggest_group_columns(real_table())
    need(g, '没有给出任何建议的分组字段')
    names = [x if isinstance(x, str) else getattr(x, 'name', str(x)) for x in g]
    need(any('类别' in str(n) for n in names), '建议里应包含「类别」')
    return '、'.join(str(n) for n in names[:5])


@case('02 字段识别', '规则打标（关键词）')
def _():
    from core.classify import Rule, apply_rules
    t = clean_table()
    t.rows = t.rows[:200]
    r = Rule('含河北', '申报地区或单位', 'keyword', '地区标签', ['河北'])
    out = _tup(apply_rules(t, [r]))
    need('分类结果' in out.header, '未新增标签列：%s' % out.header[-3:])
    idx = out.col_index('分类结果')
    hit = sum(1 for row in out.rows if str(row[idx]).strip())
    need(hit > 0, '规则一条都没命中')
    return '命中 %d / %d 行' % (hit, out.n_rows)


@case('02 字段识别', '数值聚类（K-Means）')
def _():
    from core.classify import cluster_numeric
    res = cluster_numeric(num_table(), ['项目数', '项目名称数', '保护单位数'],
                          k=3)
    need(res, '聚类返回空')
    return '结果类型 %s' % type(res).__name__


@case('02 字段识别', '文本聚类')
def _():
    from core.classify import cluster_text
    t = clean_table()
    t.rows = t.rows[:120]
    res = cluster_text(t, '名称', k=4)
    return '结果类型 %s' % type(res).__name__


# ==========================================================================
# 03 统计基元
# ==========================================================================

@case('03 统计基元', 'describe 描述统计')
def _():
    from core import stats as S
    m = num_table()
    i = m.col_index('项目数')
    vals = [float(r[i]) for r in m.rows]
    d = S.describe(vals)
    need(isinstance(d, dict), 'describe 应返回 dict')
    need(abs(d.get('mean', -1) - sum(vals) / len(vals)) < 1e-9, '均值不符')
    return 'n=%d mean=%.2f sd=%.2f' % (len(vals), d['mean'],
                                       d.get('stdev') or 0)


@case('03 统计基元', 'pearson / spearman / linear_fit')
def _():
    from core import stats as S
    xs = [1, 2, 3, 4, 5, 6]
    ys = [2.1, 4.2, 5.9, 8.2, 9.8, 12.1]
    r = S.pearson(xs, ys)
    rs = S.spearman(xs, ys)
    slope, intercept, r2 = S.linear_fit(xs, ys)
    need(r > 0.99 and rs > 0.99, '相关系数异常：%.3f / %.3f' % (r, rs))
    need(abs(slope - 2.0) < 0.1, '斜率应约 2.0，实际 %.3f' % slope)
    return 'r=%.4f rho=%.4f slope=%.3f r2=%.4f' % (r, rs, slope, r2)


@case('03 统计基元', 'pareto / gini')
def _():
    from core import stats as S
    items = [('A', 50), ('B', 30), ('C', 15), ('D', 5)]
    pr = S.pareto(items)
    g = S.gini(items)
    need(isinstance(g, float) and 0 <= g < 1, '基尼系数异常：%s' % g)
    return 'gini=%.4f pareto 类型=%s' % (g, type(pr).__name__)


@case('03 统计基元', 'histogram 分箱')
def _():
    from core import stats as S
    vals = [i * 1.0 for i in range(1, 101)]
    bins = S.histogram(vals, bins=10)
    need(len(bins) == 10, '应分 10 箱，实际 %d' % len(bins))
    tot = sum(b['count'] for b in bins)
    need(tot == 100, '计数合计应为 100，实际 %d' % tot)
    return '10 箱，合计 %d' % tot


@case('03 统计基元', 'outliers 异常值')
def _():
    from core import stats as S
    vals = [10, 11, 12, 11, 10, 12, 11, 10, 1000]
    idx, note = S.outliers(vals)
    need(8 in idx, '明显异常值 1000 未被识别：%s' % idx)
    return '识别 %d 个异常点' % len(idx)


@case('03 统计基元', 'normalize_matrix / kmeans / choose_k')
def _():
    from core import stats as S
    rows = [[1.0, 100.0], [2.0, 102.0], [3.0, 98.0],
            [50.0, 10.0], [52.0, 12.0], [49.0, 9.0]]
    z = S.normalize_matrix(rows)
    need(len(z) == 6 and len(z[0]) == 2, '标准化维度错')
    labels, centers, inertia = S.kmeans(rows, 2)
    need(len(set(labels)) == 2, '应聚成 2 类，实际 %s' % set(labels))
    k = S.choose_k(rows, 2, 4)
    return 'kmeans 2 类 inertia=%.1f choose_k=%s' % (inertia, k)


@case('03 统计基元', 'tokenize / tfidf / cosine / top_keywords')
def _():
    from core import stats as S
    docs = ['苗族古歌流传于贵州台江', '苗族刺绣工艺精湛',
            '苏州评弹是江南曲艺', '昆曲与评弹同源江南']
    toks = S.tokenize(docs[0])
    need(toks, '分词结果为空')
    vocab, vecs = S.tfidf(docs)
    need(len(vocab) > 0 and len(vecs) == 4, 'TF-IDF 维度错')
    sim = S.cosine_sparse(vecs[2], vecs[3])
    need(0 <= sim <= 1.0001, '余弦相似度越界：%s' % sim)
    kw = S.top_keywords(docs, 5)
    return '词表 %d 词，同类相似度 %.3f，关键词 %s' % (
        len(vocab), sim, '、'.join(str(x[0] if isinstance(x, tuple) else x)
                                 for x in kw[:3]))


@case('03 统计基元', 'cluster_text 文本聚类')
def _():
    from core import stats as S
    docs = ['苗族古歌', '苗族刺绣', '苗族银饰', '昆曲唱腔', '昆曲身段', '京剧脸谱']
    res = S.cluster_text(docs, 2)
    return '结果类型 %s' % type(res).__name__


# ==========================================================================
# 04 整理转换（21 项）
# ==========================================================================

@case('04 整理转换', 'select_columns 选列')
def _():
    from core import transform as T
    out = _tup(T.select_columns(clean_table(), ['名称', '类别']))
    need(out.n_cols == 2 and out.header == ['名称', '类别'], '选列结果不符')
    return '2 列'


@case('04 整理转换', 'rename_column 重命名')
def _():
    from core import transform as T
    out = _tup(T.rename_column(clean_table(), '名称', '项目名称'))
    need('项目名称' in out.header, '新列名未生效')
    return '名称 → 项目名称'


@case('04 整理转换', 'filter_rows 筛选（含/空/数值比较）')
def _():
    from core import transform as T
    t = clean_table()
    out, _ = T.filter_rows(t, [T.Condition('类别', 'eq', '传统音乐')])
    need(0 < out.n_rows < t.n_rows, '筛选后行数不合理：%d' % out.n_rows)
    out2, _ = T.filter_rows(t, [T.Condition('类别', 'eq', '传统音乐'),
                                T.Condition('类型', 'eq', '新增项目')],
                            logic='and')
    need(out2.n_rows <= out.n_rows, '双条件筛选取交集应更少')
    return '单条件 %d 行 / 双条件 %d 行' % (out.n_rows, out2.n_rows)


@case('04 整理转换', 'sort_rows 多键排序')
def _():
    from core import transform as T
    out = _tup(T.sort_rows(clean_table(), [('类别', False), ('序号', True)]))
    ic = out.col_index('类别')
    first = str(out.rows[0][ic])
    need(first == min(str(r[ic]) for r in out.rows), '未按类别升序')
    return '首行类别=%s' % first


@case('04 整理转换', 'dedupe_rows 去重')
def _():
    from core import transform as T
    out = _tup(T.dedupe_rows(clean_table(), keys=['类别']))
    need(out.n_rows == 10, '按类别去重后应 10 行，实际 %d' % out.n_rows)
    return '10 行'


@case('04 整理转换', 'split_column 拆分')
def _():
    from core import transform as T
    out = _tup(T.split_column(clean_table(), '编号', sep='-',
                              new_names=['部类', '序号']))
    need('部类' in out.header, '未生成拆分列：%s' % out.header[-4:])
    return '示例：%s | %s' % (out.rows[0][out.col_index('部类')],
                             out.rows[0][out.col_index('序号')])


@case('04 整理转换', 'merge_columns 合并')
def _():
    from core import transform as T
    t = clean_table()
    t.rows = t.rows[:20]
    out = _tup(T.merge_columns(t, ['类别', '类型'], sep='-',
                               new_name='组合'))
    need('组合' in out.header, '合并列未生成')
    return '示例：%s' % out.rows[0][out.col_index('组合')]


@case('04 整理转换', 'extract_regex 正则提取')
def _():
    from core import transform as T
    t = clean_table()
    t.rows = t.rows[:30]
    out = _tup(T.extract_regex(t, '编号', r'([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)',
                               group=1, new_name='部类'))
    need('部类' in out.header, '未生成提取列')
    return '示例：%s' % out.rows[0][out.col_index('部类')]


@case('04 整理转换', 'compute_column 计算列')
def _():
    from core import transform as T
    m = num_table()
    out = _tup(T.compute_column(m, '占比', '项目数', 'div',
                                '项目名称数', decimals=4))
    need('占比' in out.header, '未生成计算列')
    need(all(str(r[out.col_index('占比')]) for r in out.rows), '有空结果')
    return '示例：%s' % out.rows[0][out.col_index('占比')]


@case('04 整理转换', 'convert_type 类型转换（文本→数字/日期）')
def _():
    from core import transform as T
    from core.table import Table
    t = Table('t', ['金额', '日期'],
              [['1,200', '2024-01-05'], ['3500', '2024/02/06']])
    out = _tup(T.convert_type(t, ['金额'], 'number'))
    v = out.rows[0][0]
    need(str(v).replace('.0', '') in ('1200', '1200.0'), '千分位未转数字：%s' % v)
    return '金额 %s' % v


@case('04 整理转换', 'bin_numeric 分箱')
def _():
    from core import transform as T
    out = _tup(T.bin_numeric(num_table(), '项目数', bins=3,
                             new_name='规模档'))
    need('规模档' in out.header, '未生成分箱列')
    return '3 档'


@case('04 整理转换', 'group_by 分组汇总')
def _():
    from core import transform as T
    out = _tup(T.group_by(clean_table(), ['类别'], [(None, 'count')]))
    need(out.n_rows == 10, '按类别分 10 组，实际 %d' % out.n_rows)
    need(out.n_cols == 2, '应为 类别 + 计数 两列')
    return '10 组'


@case('04 整理转换', 'pivot 透视（含合计行）')
def _():
    from core import transform as T
    out = _tup(T.pivot(time_table(), ['类别'], '公布时间', '项目数',
                       agg='sum'))
    need(out.n_rows == 11, '10 类 + 1 合计行 = 11 行，实际 %d' % out.n_rows)
    need(out.n_cols >= 3, '透视后列数应 ≥3，实际 %d' % out.n_cols)
    need(str(out.rows[-1][0]) == '合计', '末行应为合计行')
    return '%d 行 × %d 列（含合计）' % (out.n_rows, out.n_cols)


@case('04 整理转换', 'unpivot 逆透视')
def _():
    from core import transform as T
    m = num_table()
    out = _tup(T.unpivot(m, ['类别'], ['项目数', '项目名称数', '保护单位数']))
    need(out.n_cols == 3, '逆透视后应 3 列，实际 %d' % out.n_cols)
    need(out.n_rows == 30, '10 类 × 3 指标 = 30 行，实际 %d' % out.n_rows)
    return '30 行'


@case('04 整理转换', 'append_tables 纵向合并')
def _():
    from core import transform as T
    a = clean_table()
    a.rows = a.rows[:10]
    b = clean_table()
    b.rows = b.rows[10:25]
    out = _tup(T.append_tables([a, b]))
    need(out.n_rows == 25, '合并后应 25 行，实际 %d' % out.n_rows)
    return '25 行'


@case('04 整理转换', 'join_tables 关联')
def _():
    from core import transform as T
    from core.table import Table
    right = Table('指标', ['类别', '等级'], [['民间文学', 'A'],
                                             ['传统音乐', 'B']])
    t = clean_table()
    t.rows = t.rows[:60]
    out = _tup(T.join_tables(t, right, '类别', how='left'))
    need('等级' in out.header, '未关进来右表字段')
    need(out.n_rows == 60, '左关联不应改变行数')
    matched = sum(1 for r in out.rows if str(r[out.col_index('等级')]))
    need(matched > 0, '一条都没匹配上')
    return '匹配 %d / 60' % matched


@case('04 整理转换', 'sample_rows 抽样')
def _():
    from core import transform as T
    out = _tup(T.sample_rows(clean_table(), n=100))
    need(out.n_rows == 100, '应抽 100 行，实际 %d' % out.n_rows)
    return '100 行'


@case('04 整理转换', 'fill_missing 填充')
def _():
    from core import transform as T
    from core.table import Table
    t = Table('t', ['甲', '乙'], [['1', ''], ['', '2'], ['3', '4']])
    out = _tup(T.fill_missing(t, ['甲'], mode='const', const='0'))
    need(str(out.rows[1][0]) == '0', '空值未填充：%r' % out.rows[1][0])
    out2 = _tup(T.fill_missing(t, ['甲'], mode='drop'))
    need(out2.n_rows == 2, 'drop 后应 2 行，实际 %d' % out2.n_rows)
    return '填充 + 删除 均正常'


@case('04 整理转换', 'replace_values 替换')
def _():
    from core import transform as T
    t = clean_table()
    t.rows = t.rows[:40]
    out = _tup(T.replace_values(t, '类别', {'民间文学': '文学类'}, exact=True))
    hits = sum(1 for r in out.rows
               if str(r[out.col_index('类别')]) == '文学类')
    need(hits > 0, '替换一条都没生效')
    return '替换 %d 行' % hits


# ==========================================================================
# 05 清洗（8 类体检 + 20 个操作）
# ==========================================================================

def dirty_table():
    """脏表夹具：一次覆盖空格/全角/换行/空行/重复/缺失/单位/日期/大小写/
    不可见字符/参差行。"""
    from core.table import Table
    rows = [
        [' 张三 ', '1,200元', '2024/1/5', '  正常  ', 'ab'],
        ['李四', '３５００', '2024年2月6日', '', 'CD'],
        ['李四', '3.5万', '2024.03.07', '有\n换行', 'ef'],
        ['', '', '', '', ''],
        ['王五', 'abc', '', '   多余   空格   ', 'GH'],
        ['王五', 'abc', '', '   多余   空格   ', 'GH'],
        ['赵六', '１２３', '二〇二四年四月八日', '\u200b隐藏', 'ij', '多一列'],
    ]
    return Table('脏数据', ['姓名', '金额', '日期', '备注', '代码'], rows)


@case('05 清洗', 'diagnose 八类体检')
def _():
    from core.clean import diagnose
    issues = diagnose(dirty_table())
    need(len(issues) >= 5, '脏表至少应报 5 个问题，实际 %d' % len(issues))
    kinds = {i.kind for i in issues}
    for i in issues:
        need(i.title, '问题缺标题：%r' % i)
        need(i.severity in ('高', '中', '低'),
             'severity 应是 高/中/低，实际 %r' % i.severity)
    return '%d 个问题：%s' % (len(issues), '、'.join(sorted(kinds))[:60])


@case('05 清洗', '真实数据体检')
def _():
    from core.clean import diagnose
    issues = diagnose(real_table())
    need(len(issues) >= 3, '真实数据应报出空行等问题')
    tail = [i for i in issues if i.kind == 'tail_blank']
    need(tail, '应识别出尾部空行')
    need(tail[0].count == 3451, '尾部空行应为 3451，实际 %d' % tail[0].count)
    return '%d 个问题，尾部空行 %d' % (len(issues), tail[0].count)


@case('05 清洗', '推荐方案 + 一键执行 + 回滚')
def _():
    from core.clean import diagnose, CleanSession
    t = real_table()
    issues = diagnose(t)
    s = CleanSession(t)
    plan = s.recommended_plan(issues)
    need(plan, '未给出推荐方案')
    before = s.table.n_rows
    snap = s.snapshot()
    s.apply_all(plan)
    after = s.table.n_rows
    need(after == 3610, '清洗后应 3610 行，实际 %d' % after)
    need(len(s.log) == len(plan), '处理记录条数不符')
    s.rollback(snap)
    need(s.table.n_rows == before, '回滚后行数应恢复为 %d' % before)
    return '%d 步方案，%d → %d 行，回滚正常' % (len(plan), before, after)


@case('05 清洗', 'op: trim_whitespace 去首尾空格')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('trim_whitespace', columns=['姓名', '备注'])
    v = s.table.rows[0][0]
    need(v == '张三', '首行姓名应为「张三」，实际 %r' % v)
    return '张三'


@case('05 清洗', 'op: remove_invisible 清不可见字符')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('remove_invisible', columns=['备注'])
    v = str(s.table.rows[6][3])
    need('\u200b' not in v, '零宽字符仍在：%r' % v)
    return '已清除'


@case('05 清洗', 'op: fullwidth_to_halfwidth 全角转半角')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('fullwidth_to_halfwidth', columns=['金额'])
    v = str(s.table.rows[1][1])
    need('３５００' not in v, '全角数字未被转换：%r' % v)
    return '３５００ → %s' % v


@case('05 清洗', 'op: remove_newline 去换行')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('remove_newline', columns=['备注'])
    v = str(s.table.rows[2][3])
    need('\n' not in v, '换行仍在：%r' % v)
    return '%r' % v


@case('05 清洗', 'op: remove_empty_rows 删空行')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    n0 = s.table.n_rows
    s.apply('remove_empty_rows')
    need(s.table.n_rows == n0 - 1, '应删除 1 行，%d → %d'
           % (n0, s.table.n_rows))
    return '%d → %d 行' % (n0, s.table.n_rows)


@case('05 清洗', 'op: remove_empty_cols 删空列')
def _():
    from core.clean import CleanSession
    from core.table import Table
    t = Table('t', ['甲', '', '丙'], [['1', '', '3'], ['4', '', '6']])
    s = CleanSession(t)
    s.apply('remove_empty_cols')
    need(s.table.n_cols == 2, '应删到 2 列，实际 %d' % s.table.n_cols)
    return '3 列 → 2 列'


@case('05 清洗', 'op: fix_ragged 统一列数')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('fix_ragged')
    widths = {len(r) for r in s.table.rows}
    need(len(widths) == 1, '仍有参差行：宽度 %s' % widths)
    return '全部 %d 列' % s.table.n_cols


@case('05 清洗', 'op: drop_duplicates 去重')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    n0 = s.table.n_rows
    s.apply('drop_duplicates')
    need(s.table.n_rows == n0 - 1, '应去重 1 行，%d → %d'
           % (n0, s.table.n_rows))
    return '%d → %d 行' % (n0, s.table.n_rows)


@case('05 清洗', 'op: fill_missing 缺失填充（常量/删除）')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('fill_missing', columns=['备注'], method='constant', value='无')
    need(str(s.table.rows[1][3]) == '无', '未填充：%r' % s.table.rows[1][3])

    s2 = CleanSession(dirty_table())
    n0 = s2.table.n_rows
    s2.apply('fill_missing', columns=['金额'], method='drop')
    need(s2.table.n_rows < n0, 'drop 模式没删行')
    return '常量填充 + 删行 均正常'


@case('05 清洗', 'op: normalize_number 数字规范化（含单位）')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('normalize_number', columns=['金额'], unit_mode='convert')
    vals = [str(r[1]) for r in s.table.rows[:3]]
    need('1,200' not in vals[0], '千分位未处理：%r' % vals[0])
    return '前 3 行：%s' % ' | '.join(vals)


@case('05 清洗', 'op: normalize_date 日期规范化')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('normalize_date', columns=['日期'], out_format='%Y-%m-%d')
    v = str(s.table.rows[0][2])
    need(v.startswith('2024-01'), '日期未规范为 YYYY-MM-DD：%r' % v)
    return '首行 %s' % v


@case('05 清洗', 'op: unify_case 统一大小写')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('unify_case', columns=['代码'], mode='upper')
    need(str(s.table.rows[0][4]) == 'AB', '未转大写：%r' % s.table.rows[0][4])
    return 'ab → AB'


@case('05 清洗', 'op: handle_outliers 异常值标记')
def _():
    from core.clean import CleanSession
    from core.table import Table
    vals = [10, 11, 12, 10, 11, 12, 11, 10, 12, 11,
            9, 10, 11, 12, 10, 11, 10, 12, 11, 500]
    t = Table('t', ['值'], [[str(v)] for v in vals])
    s = CleanSession(t)
    s.apply('handle_outliers', columns=['值'], method='iqr', action='flag')
    need('异常标记' in s.table.header, '未新增异常标记列：%s' % s.table.header)
    flags = [str(r[-1]) for r in s.table.rows]
    hit = [f for f in flags if f.strip()]
    need(hit, '未标记出异常值')
    return '标记 %d 个：%s' % (len(hit), hit[0][:20])


@case('05 清洗', 'op: split_column 拆列')
def _():
    from core.clean import CleanSession
    from core.table import Table
    t = Table('t', ['地址'], [['河北省|唐山市'], ['江苏省|苏州市']])
    s = CleanSession(t)
    s.apply('split_column', column='地址', sep='|',
            new_names=['省', '市'], drop_original=True)
    need('省' in s.table.header and '市' in s.table.header,
         '拆列未生成：%s' % s.table.header)
    return '省/市'


@case('05 清洗', 'op: merge_columns 合列')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('merge_columns', columns=['姓名', '代码'], sep='-',
            new_name='标识', drop_original=True)
    need('标识' in s.table.header, '合列未生成')
    return '标识'


@case('05 清洗', 'op: rename_column / drop_column')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('rename_column', old_name='姓名', new_name='姓名2')
    need('姓名2' in s.table.header, '改名未生效')
    n = s.table.n_cols
    s.apply('drop_column', columns=['代码'])
    need(s.table.n_cols == n - 1, '删列未生效')
    return '%d → %d 列' % (n, s.table.n_cols)


@case('05 清洗', 'op: replace_values 批量替换')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('replace_values', column='代码', mapping={'ab': 'XX'})
    need(str(s.table.rows[0][4]) == 'XX', '替换未生效：%r' % s.table.rows[0][4])
    return 'ab → XX'


@case('05 清洗', 'op: sort_rows 排序')
def _():
    from core.clean import CleanSession
    from core.table import Table
    t = Table('t', ['n'], [['3'], ['1'], ['2']])
    s = CleanSession(t)
    s.apply('sort_rows', column='n', ascending=True)
    need([str(r[0]) for r in s.table.rows] == ['1', '2', '3'], '升序不符')
    return '1,2,3'


@case('05 清洗', 'op: standardize_spaces 压空格')
def _():
    from core.clean import CleanSession
    s = CleanSession(dirty_table())
    s.apply('standardize_spaces', columns=['备注'])
    v = str(s.table.rows[4][3])
    need('    ' not in v, '多余空格仍在：%r' % v)
    return '%r' % v


@case('05 清洗', '20 个操作全部可调用')
def _():
    from core.clean import CleanSession, op_catalog
    failed = []
    for it in op_catalog():
        op = it['op']
        s = CleanSession(dirty_table())
        try:
            if op == 'drop_column':
                s.apply(op, columns=['代码'])
            elif op == 'rename_column':
                s.apply(op, old_name='姓名', new_name='X')
            elif op == 'split_column':
                s.apply(op, column='日期', sep='/',
                        new_names=['Y1', 'M1', 'D1'])
            elif op == 'merge_columns':
                s.apply(op, columns=['姓名', '代码'], sep='-', new_name='M')
            elif op == 'replace_values':
                s.apply(op, column='代码', mapping={'ab': 'XX'})
            elif op == 'sort_rows':
                s.apply(op, column='姓名', ascending=True)
            elif op == 'fill_missing':
                s.apply(op, columns=['备注'], method='constant', value='无')
            elif op in ('handle_outliers',):
                s.apply(op, columns=['金额'], method='iqr', action='flag')
            elif op == 'normalize_number':
                s.apply(op, columns=['金额'])
            elif op == 'normalize_date':
                s.apply(op, columns=['日期'])
            elif op == 'unify_case':
                s.apply(op, columns=['代码'], mode='upper')
            elif op in ('trim_whitespace', 'remove_invisible',
                        'fullwidth_to_halfwidth', 'standardize_spaces'):
                s.apply(op, columns=['备注'])
            elif op == 'remove_newline':
                s.apply(op, columns=['备注'])
            elif op == 'drop_duplicates':
                s.apply(op)
            else:
                s.apply(op)
        except Exception as e:
            failed.append('%s(%s)' % (op, e))
    need(not failed, '失败：%s' % '; '.join(failed))
    return '20/20 可调用'


# ==========================================================================
# 06 统计分析（12 项）
# ==========================================================================

@case('06 统计分析', 'overview 表级概况')
def _():
    from core import analyze as A
    o = A.overview(clean_table())
    need(o, 'overview 返回空')
    txt = str(o)
    need(len(txt) > 10, 'overview 内容过少')
    return '%d 字符' % len(txt)


@case('06 统计分析', 'describe_table 字段描述')
def _():
    from core import analyze as A
    d = A.describe_table(num_table())
    need(d, 'describe_table 返回空')
    return '%s' % (str(d)[:60])


@case('06 统计分析', 'group_summary 分组汇总')
def _():
    from core import analyze as A
    g = A.group_summary(clean_table(), '类别', None, 'count')
    need(g is not None, '返回空')
    return '%s' % (str(g)[:60])


@case('06 统计分析', 'cross_summary 交叉表（三种模式）')
def _():
    from core import analyze as A
    out = []
    for mode in ('count', 'row_pct', 'col_pct'):
        c = A.cross_summary(clean_table(), '类别', '类型', mode=mode)
        need(c is not None, '%s 模式返回空' % mode)
        out.append(mode)
    return '、'.join(out)


@case('06 统计分析', 'corr_matrix 相关矩阵')
def _():
    from core import analyze as A
    c = A.corr_matrix(num_table(), ['项目数', '项目名称数', '保护单位数'])
    need(c is not None, '返回空')
    return '%s' % (str(c)[:60])


@case('06 统计分析', 'trend_series 时间趋势')
def _():
    from core import analyze as A
    t = A.trend_series(clean_table(), '公布时间', None, 'count', 'year')
    need(t is not None, '返回空')
    return '%s' % (str(t)[:60])


@case('06 统计分析', 'concentration 集中度（含帕累托）')
def _():
    from core import analyze as A
    c = A.concentration(clean_table(), '类别', None, top=10)
    need(c is not None, '返回空')
    return '%s' % (str(c)[:60])


@case('06 统计分析', 'top_rows 排行')
def _():
    from core import analyze as A
    r = A.top_rows(num_table(), '项目数', n=5)
    need(r is not None, '返回空')
    return '%s' % (str(r)[:60])


@case('06 统计分析', 'distribution 分布')
def _():
    from core import analyze as A
    d = A.distribution(num_table(), '项目数', bins=5)
    need(d is not None, '返回空')
    return '%s' % (str(d)[:60])


@case('06 统计分析', 'text_summary 文本摘要')
def _():
    from core import analyze as A
    s = A.text_summary(clean_table(), '名称', topn=10)
    need(s is not None, '返回空')
    return '%s' % (str(s)[:60])


@case('06 统计分析', 'auto_analyses 自动选分析')
def _():
    from core import analyze as A
    plan = A.auto_analyses(clean_table(), max_items=8)
    need(plan, '未给出任何分析建议')
    need(len(plan) <= 8, '超出 max_items')
    return '%d 项建议' % len(plan)


@case('06 统计分析', 'run_plan 按计划执行')
def _():
    from core import analyze as A
    plan = A.auto_analyses(clean_table(), max_items=4)
    res = A.run_plan(clean_table(), plan)
    need(res, '执行结果为空')
    need(len(res) == len(plan), '结果数 %d 与计划 %d 不符'
         % (len(res), len(plan)))
    return '%d 项结果' % len(res)


# ==========================================================================
# 07 图表（10 种）
# ==========================================================================

def _chart(kind, payload, name):
    from core import charts as C
    p = art('charts/%s.png' % name)
    C.chart_png(kind, payload, p, title='测试')
    need(os.path.exists(p), '文件未生成')
    sz = os.path.getsize(p)
    need(sz > 3000, '图片过小，可能空白：%d 字节' % sz)
    return '%d KB' % (sz / 1024)


@case('07 图表', 'bar 柱状图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('bar', {'labels': [r[0] for r in m.rows],
                          'values': [r[i] for r in m.rows]}, 'bar')


@case('07 图表', 'barh 条形图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('barh', {'labels': [r[0] for r in m.rows],
                           'values': [r[i] for r in m.rows]}, 'barh')


@case('07 图表', 'line 折线图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('line', {'labels': [r[0] for r in m.rows],
                           'series': [{'name': '项目数',
                                       'values': [r[i] for r in m.rows]}]},
                  'line')


@case('07 图表', 'pie 饼图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('pie', {'labels': [r[0] for r in m.rows],
                          'values': [r[i] for r in m.rows]}, 'pie')


@case('07 图表', 'donut 环形图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('donut', {'labels': [r[0] for r in m.rows],
                            'values': [r[i] for r in m.rows]}, 'donut')


@case('07 图表', 'scatter 散点图')
def _():
    m = num_table()
    return _chart('scatter', {'x': [r[1] for r in m.rows],
                              'y': [r[2] for r in m.rows],
                              'xlabel': '项目数', 'ylabel': '名称数'},
                  'scatter')


@case('07 图表', 'hist 直方图')
def _():
    from core import stats as S
    m = num_table()
    bins = S.histogram([float(r[1]) for r in m.rows], bins=5)
    return _chart('hist', {'lo': [b['lo'] for b in bins],
                           'hi': [b['hi'] for b in bins],
                           'counts': [b['count'] for b in bins]}, 'hist')


@case('07 图表', 'stack 堆叠柱')
def _():
    tt = time_table()
    rows = sorted({r[0] for r in tt.rows})
    cols = sorted({r[1] for r in tt.rows})
    mat = []
    for rv in rows:
        line = []
        for cv in cols:
            line.append(sum(r[2] for r in tt.rows
                            if r[0] == rv and r[1] == cv))
        mat.append(line)
    return _chart('stack', {'rows': rows, 'cols': cols, 'matrix': mat},
                  'stack')


@case('07 图表', 'heat 热力图（一般行列矩阵）')
def _():
    tt = time_table()
    rows = sorted({r[0] for r in tt.rows})
    cols = sorted({r[1] for r in tt.rows})
    mat = [[sum(r[2] for r in tt.rows if r[0] == rv and r[1] == cv)
            for cv in cols] for rv in rows]
    p = art('charts/heat.png')
    from core import charts as C
    C.chart_png('heat', {'row_labels': rows, 'col_labels': cols,
                         'matrix': mat}, p, title='批次 × 类别')
    need(os.path.exists(p), '文件未生成')
    need(os.path.getsize(p) > 3000, '图片过小')
    return '%d × %d，%d KB' % (len(rows), len(cols),
                               os.path.getsize(p) / 1024)


@case('07 图表', 'heat 热力图（方阵相关矩阵）')
def _():
    from core import analyze as A
    from core import charts as C
    c = A.corr_matrix(num_table(), ['项目数', '项目名称数', '保护单位数'])
    labels = [h for h in c['header'][1:]]
    mat = [[float(x) for x in r[1:]] for r in c['rows']]
    p = art('charts/heat_square.png')
    C.chart_png('heat', {'labels': labels, 'matrix': mat}, p,
                title='相关矩阵')
    need(os.path.exists(p), '文件未生成')
    return '%d × %d' % (len(mat), len(mat[0]))


@case('07 图表', 'pareto 帕累托图')
def _():
    m = num_table()
    i = m.col_index('项目数')
    return _chart('pareto', {'labels': [r[0] for r in m.rows],
                             'values': [r[i] for r in m.rows]}, 'pareto')


@case('07 图表', 'Excel 内嵌图表')
def _():
    from openpyxl import Workbook
    from core import charts as C
    wb = Workbook()
    ws = wb.active
    ds = wb.create_sheet('数据')
    m = num_table()
    ds.append(['类别', '项目数'])
    for r in m.rows:
        ds.append([r[0], r[1]])
    C.add_excel_chart(ws, {'type': 'bar', 'cat_col': 'A',
                           'val_col': 'B', 'cat_range': 'A2:A11',
                           'val_range': 'B2:B11'},
                      ds, anchor='B2', title='测试图')
    p = art('charts/excel_chart.xlsx')
    wb.save(p)
    need(os.path.getsize(p) > 4000, 'Excel 文件异常')
    return '%d KB' % (os.path.getsize(p) / 1024)


# ==========================================================================
# Runner
# ==========================================================================

# ==========================================================================
# 08 地理编码
# ==========================================================================

@case('08 地理编码', 'WGS84 ↔ GCJ02 往返')
def _():
    from core import geocode as G
    lat, lon = 39.6309, 118.1802
    g = G.wgs84_to_gcj02(lat, lon)
    need(abs(g[0] - lat) > 0 and abs(g[1] - lon) > 0, '未产生偏移，转换可能没生效')
    back = G.gcj02_to_wgs84(*g)
    err = abs(back[0] - lat) + abs(back[1] - lon)
    need(err < 1e-6, '往返误差过大：%.9f 度' % err)
    return '往返误差 %.9f 度' % err


@case('08 地理编码', 'WGS84 ↔ BD09 往返')
def _():
    from core import geocode as G
    lat, lon = 39.6309, 118.1802
    b = G.wgs84_to_bd09(lat, lon)
    back = G.bd09_to_wgs84(*b)
    err = abs(back[0] - lat) + abs(back[1] - lon)
    need(err < 1e-4, '往返误差过大：%.6f 度' % err)
    return '往返误差 %.6f 度' % err


@case('08 地理编码', 'convert 体系互转')
def _():
    from core import geocode as G
    a = G.convert(39.6309, 118.1802, src='GCJ02', dst='WGS84')
    b = G.gcj02_to_wgs84(39.6309, 118.1802)
    need(abs(a[0] - b[0]) < 1e-9, 'convert 与直连函数结果不一致')
    return 'GCJ02→WGS84 (%.6f, %.6f)' % a


@case('08 地理编码', 'normalize_address 地址规整')
def _():
    from core import geocode as G
    s = G.normalize_address('  河北省　唐山市\n路南区  ')
    need(not s.startswith(' ') and '\u3000' not in s, '未清理空白：%r' % s)
    need('河北省' in s and '唐山市' in s, '丢失地名片段：%r' % s)
    return s


@case('08 地理编码', 'geocode_table 批量编码')
def _():
    from core import geocode as G
    t = clean_table()
    t.rows = t.rows[:40]
    out, stat = G.geocode_table(t, '申报地区或单位')
    need('地理_经度' in out.header, '未写入经度列：%s' % out.header[-6:])
    need('地理_省' in out.header, '未写入省份列')
    hit = stat.get('ok', 0) + stat.get('partial', 0)
    need(hit >= 35, '命中率过低：%s' % stat)
    return '命中 %d / %s（完全 %s + 部分 %s）' % (
        hit, stat.get('total'), stat.get('ok'), stat.get('partial'))


@case('08 地理编码', 'reverse_table 逆编码')
def _():
    from core import geocode as G
    g = geo_table()[0]
    g.rows = g.rows[:25]
    out, stat = G.reverse_table(g, '地理_经度', '地理_纬度')
    need(stat['ok'] >= 20, '逆编码命中太少：%s' % stat)
    pi = out.col_index('逆编码_省')
    need(sum(1 for r in out.rows if str(r[pi]).strip()) >= 20,
         '省份列为空，命名层级没落到位')
    return '命中 %s / %s，省份列已填' % (stat['ok'], stat['total'])


# ==========================================================================
# 09 GIS
# ==========================================================================

@case('09 GIS', 'geom_summary 几何概览')
def _():
    from core import gis as S
    s = S.geom_summary(gdf_points(60))
    need(isinstance(s, dict) and s.get('要素数') == 60,
         '要素数不对：%s' % (s.get('要素数') if isinstance(s, dict) else s))
    need(s.get('几何类型'), '缺几何类型')
    return '%s / %s' % (s.get('要素数'), s.get('几何类型'))


@case('09 GIS', 'table_to_gdf / gdf_to_table 双向')
def _():
    from core import gis as S
    g = geo_table()[0]
    g.rows = g.rows[:30]
    gdf = S.table_to_gdf(g, '地理_经度', '地理_纬度')
    need(len(gdf) == 30, '转 GeoDataFrame 丢行：%d' % len(gdf))
    need(str(gdf.crs) == 'EPSG:4326', '坐标系不对：%s' % gdf.crs)
    back = S.gdf_to_table(gdf)
    need(back.n_rows == 30, '回转丢行：%d' % back.n_rows)
    return '30 行往返一致'


@case('09 GIS', 'to_projected 投影转换')
def _():
    from core import gis as S
    p = S.to_projected(gdf_points(30), 'EPSG:3857')
    need(p.crs.to_string() == 'EPSG:3857', '未转换到 3857')
    label = S.crs_label(p.crs)
    need(label and ('墨卡托' in label or '米' in label or 'EPSG' in label),
         '坐标系标签异常：%r' % label)
    return label


@case('09 GIS', 'validate_geometry 几何体检')
def _():
    from core import gis as S
    r = S.validate_geometry(gdf_points(30))
    need(r is not None, '体检返回空')
    return type(r).__name__


@case('09 GIS', 'buffer_gdf 缓冲区')
def _():
    from core import gis as S
    p = gdf_points(30)
    one = S.buffer_gdf(p, 5000, dissolve=True)
    need(len(one) >= 1, '融合后应至少 1 个面')
    many = S.buffer_gdf(p, 5000, dissolve=False)
    need(len(many) == len(p), '不融合时应与点数一致：%d vs %d' % (len(many), len(p)))
    return '融合 %d 个 / 不融合 %d 个' % (len(one), len(many))


@case('09 GIS', 'dissolve_gdf 按字段融合')
def _():
    from core import gis as S
    d = S.dissolve_gdf(gdf_points(40), '地理_省')
    need(len(d) >= 3, '融合后要素过少：%d' % len(d))
    return '%d 个省 → %d 个面' % (len(gdf_points(40)), len(d))


@case('09 GIS', 'nearest_neighbor 最近邻')
def _():
    from core import gis as S
    r = S.nearest_neighbor(gdf_points(30), k=3)
    need(isinstance(r, (list, tuple)) and len(r) > 0, '无返回')
    return '%d 条' % len(r)


@case('09 GIS', 'distance_matrix 距离矩阵')
def _():
    from core import gis as S
    r = S.distance_matrix(gdf_points(25), max_points=60)
    need(r.values and len(r.values) == 25,
         '矩阵行数不对：%s' % len(getattr(r, 'values', [])))
    need(all(v == 0.0 for v in r.values[0][:1]), '对角线不为 0')
    return '%d×%d，单位 %s' % (len(r.values), len(r.values), r.unit)


@case('09 GIS', 'distance_matrix 超限保护')
def _():
    from core import gis as S
    try:
        S.distance_matrix(gdf_points(80), max_points=60)
    except Exception as e:
        need('超过上限' in str(e), '报错文案不明确：%s' % e)
        return '已拦截：%s' % str(e)[:26]
    raise AssertionError('80 点超过 60 上限却没有拦截')


@case('09 GIS', 'spatial_join 空间连接')
def _():
    from core import gis as S
    p = gdf_points(40)
    out, stat = S.spatial_join(p, p, 'intersects', how='left')
    need(len(out) >= len(p), '左连接不应少于左表行数：%d vs %d' % (len(out), len(p)))
    need(stat.get('匹配上') >= len(p), '自连接匹配数应 ≥ 左表行数：%s'
         % stat.get('匹配上'))
    need(stat.get('未匹配') == 0, '自连接不该有未匹配：%s' % stat.get('未匹配'))
    return '%d 行，全部匹配' % len(out)


@case('09 GIS', 'overlay 叠加分析')
def _():
    from core import gis as S
    p = gdf_points(30)
    a = S.buffer_gdf(p, 6000, dissolve=True)
    b = S.buffer_gdf(p, 9000, dissolve=True)
    r = S.overlay(b, a, 'intersection')
    need(len(r) >= 1, '叠加结果为空')
    return '%d 个面片' % len(r)


@case('09 GIS', 'clip_gdf 裁剪')
def _():
    from core import gis as S
    p = gdf_points(40)
    mask = S.buffer_gdf(p, 15000, dissolve=True)
    r = S.clip_gdf(p, mask)
    need(len(r) <= len(p), '裁剪后不应变多')
    return '%d → %d 点' % (len(p), len(r))


@case('09 GIS', 'point_distance_table 逐点距离')
def _():
    from core import gis as S
    g = geo_table()[0]
    g.rows = g.rows[:20]
    r = S.point_distance_table(g, '地理_经度', '地理_纬度')
    need(len(r.values) == 20, '距离条数不对：%d' % len(r.values))
    need(r.unit == '米', '单位应为米')
    return '%d 条，首条 %.0f 米' % (len(r.values), r.values[0])


@case('09 GIS', 'geodesic_distance 大圆距离')
def _():
    from core import gis as S
    d = S.geodesic_distance(118.18, 39.63, 118.50, 39.63)
    need(26000 < d < 29000, '唐山→约 27km，实际 %.0f' % d)
    return '%.0f 米' % d


@case('09 GIS', 'shift_wgs84_to_gcj02 整体纠偏')
def _():
    from core import gis as S
    p = gdf_points(20)
    a = S.shift_wgs84_to_gcj02(p)
    b = S.shift_gcj02_to_wgs84(a)
    need(len(a) == len(p) and len(b) == len(p), '纠偏丢行')
    dx = abs(a.geometry.x.iloc[0] - p.geometry.x.iloc[0])
    need(dx > 0, '坐标没有变化')
    return '偏移 %.5f 度' % dx


@case('09 GIS', 'detect_crs 坐标系识别')
def _():
    from core import gis as S
    g = geo_table()[0]
    g.rows = g.rows[:30]
    epsg, note, conf = S.detect_crs(g, '地理_经度', '地理_纬度')
    need(note, '没有给出判断说明')
    return (note or '')[:40]


@case('09 GIS', 'write_vector / read_vector 往返')
def _():
    from core import gis as S
    p = gdf_points(25)
    path = art('gis/roundtrip.gpkg')
    S.write_vector(p, path)
    need(os.path.exists(path), '文件未生成')
    back = S.read_vector(path)
    need(len(back) == 1, '图层数应为 1：%d' % len(back))
    name, gdf = back[0]
    need(len(gdf) == 25, '读回行数不对：%d' % len(gdf))
    tb = S.vector_to_tables(path)
    need(len(tb) == 1 and tb[0].n_rows == 25, 'vector_to_tables 行数不对')
    return '图层「%s」，25 行往返一致' % name


# ==========================================================================
# 10 空间统计
# ==========================================================================

def _sp_gdf(n=100):
    p = gdf_points(n)
    p = p.copy()
    p['指标'] = [float(i % 13 + 1) for i in range(len(p))]
    return p


@case('10 空间统计', 'build_weights KNN')
def _():
    from core import spatial as SP
    w, info, _warn = SP.build_weights(_sp_gdf(80), 'knn', k=6)
    need(info['要素数'] >= 70, '要素数异常：%s' % info['要素数'])
    need(info.get('平均邻居数') == 6, '平均邻居数应为 6：%s' % info.get('平均邻居数'))
    return '%s 个要素，平均 %.1f 邻居' % (info['要素数'], info['平均邻居数'])


@case('10 空间统计', 'build_weights 距离阈值')
def _():
    from core import spatial as SP
    w, info, _warn = SP.build_weights(_sp_gdf(80), 'distance', threshold=150000)
    need(info['要素数'] >= 70, '要素数异常')
    need(info.get('平均邻居数', 0) > 0, '没有邻居，距离阈值可能无效')
    return '平均 %.2f 邻居' % info['平均邻居数']


@case('10 空间统计', 'moran_global 全局莫兰')
def _():
    from core import spatial as SP
    r = SP.moran_global(_sp_gdf(80), '指标', permutations=99)
    need('Morans I' in r.summary, '缺 Moran I：%s' % list(r.summary)[:5])
    need('p值(置换)' in r.summary, '缺 p 值')
    need(-1.1 < r.summary['Morans I'] < 1.1, 'I 超出 [-1,1]')
    return 'I=%.4f，p=%.3f' % (r.summary['Morans I'], r.summary['p值(置换)'])


@case('10 空间统计', 'moran_local LISA')
def _():
    from core import spatial as SP
    r = SP.moran_local(_sp_gdf(80), '指标', permutations=99)
    need(r.table is not None and r.table.n_rows > 0, 'LISA 结果表为空')
    need('显著单元数' in r.summary, '缺显著性统计')
    return '%d 行，显著 %s 个' % (r.table.n_rows, r.summary['显著单元数'])


@case('10 空间统计', 'geary_c 吉尔里系数')
def _():
    from core import spatial as SP
    r = SP.geary_c(_sp_gdf(80), '指标', permutations=99)
    need('Gearys C' in r.summary, '缺 C 值')
    need(0 <= r.summary['Gearys C'] <= 2.5, 'C 超出合理范围')
    return 'C=%.4f' % r.summary['Gearys C']


@case('10 空间统计', 'getis_ord 热点分析')
def _():
    from core import spatial as SP
    r = SP.getis_ord(_sp_gdf(80), '指标', permutations=99)
    need(r.table is not None and r.table.n_rows > 0, 'Gi* 结果表为空')
    need('热点数' in r.summary, '缺热点统计')
    return '热点 %s / 冷点 %s' % (r.summary['热点数'], r.summary['冷点数'])


@case('10 空间统计', 'dbscan_spatial 空间聚类')
def _():
    from core import spatial as SP
    r = SP.dbscan_spatial(_sp_gdf(80), min_samples=3, auto_eps=True)
    need(r.table is not None and r.table.n_rows > 0, '聚类结果为空')
    need('簇数' in r.summary, '缺簇数统计')
    return '%d 簇，噪声 %s 个' % (r.summary['簇数'], r.summary['噪声点数'])


@case('10 空间统计', 'suggest_eps 自动推荐')
def _():
    from core import spatial as SP
    eps, note, curve = SP.suggest_eps(_sp_gdf(80))
    need(eps > 0, 'eps 非正：%s' % eps)
    need(note, '没有给出推荐说明')
    return 'eps≈%.0f 米' % eps


@case('10 空间统计', 'kde_density 核密度')
def _():
    from core import spatial as SP
    dens, grid_tb, summary = SP.kde_density(_sp_gdf(80))
    need(getattr(dens, 'size', 0) > 0, '密度数组为空')
    need(summary.get('点数'), '缺统计摘要')
    return '栅格 %s，点数 %s' % (getattr(dens, 'shape', ''), summary.get('点数'))


@case('10 空间统计', 'kmeans_spatial 空间聚类')
def _():
    from core import spatial as SP
    r = SP.kmeans_spatial(_sp_gdf(80), k=4)
    need(r.table is not None and r.table.n_rows > 0, '结果表为空')
    need(r.summary.get('聚类数') == 4, '聚类数不对：%s' % r.summary.get('聚类数'))
    return '4 类，%d 行' % r.table.n_rows


@case('10 空间统计', 'export_weights 导出权重')
def _():
    from core import spatial as SP
    w = SP.build_weights(_sp_gdf(50), 'knn', k=5)
    path = art('gis/weights.gal')
    SP.export_weights(w, path)
    need(os.path.exists(path) and os.path.getsize(path) > 200,
         '权重文件未生成或过小')
    return '%d 字节' % os.path.getsize(path)


# ==========================================================================
# 11 产业经济
# ==========================================================================

def eg_rows():
    """企业级夹具：企业名不携带区域/产业信息，避免被 EG 的防伪检查拦下。"""
    if 'eg' in _cache:
        return list(_cache['eg'])
    import random
    rnd = random.Random(20261208)
    prefix = ['恒', '瑞', '鑫', '嘉', '泰', '华', '正', '宏', '中', '新']
    mid = ['盛', '达', '和', '源', '信', '远', '通', '润', '成', '立']
    tail = ['业', '科', '工', '贸', '实业', '集团']
    rows = []
    k = 0
    for area in ['河北', '江苏', '广东']:
        for ind in ['陶瓷', '纺织', '食品']:
            for i in range(40):
                k += 1
                name = (prefix[rnd.randrange(10)] + mid[rnd.randrange(10)]
                        + tail[rnd.randrange(6)] + '%03d' % k)
                base = {'河北': 90, '江苏': 130, '广东': 170}[area]
                boost = {'陶瓷': 1.0, '纺织': 1.4, '食品': 0.8}[ind]
                rows.append({'区域': area, '产业': ind, '企业': name,
                             '产值': round(base * boost * (0.6 + rnd.random()))})
    _cache['eg'] = rows
    return list(rows)


@case('11 产业经济', 'areas_of / inds_of 维度枚举')
def _():
    from core import industry as I
    rows = eg_rows()
    a = I.areas_of(rows, '区域')
    b = I.inds_of(rows, '产业')
    need(len(a) == 3, '区域数应为 3：%s' % a)
    need(len(b) == 3, '产业数应为 3：%s' % b)
    return '%s | %s' % ('、'.join(a), '、'.join(b))


@case('11 产业经济', 'location_quotient 区位熵')
def _():
    from core import industry as I
    r = I.location_quotient(eg_rows(), '区域', '产业', '产值')
    need(r.table is not None and r.table.n_rows == 9, '应为 3×3=9 行，实际 %s'
         % (r.table.n_rows if r.table else 0))
    need('专业化单元数(LQ≥1.25)' in r.summary, '缺 LQ 统计')
    return '9 行，专业化 %s 个' % r.summary['专业化单元数(LQ≥1.25)']


@case('11 产业经济', 'shift_share 偏离份额')
def _():
    from core import industry as I
    r = I.shift_share(eg_rows(), '区域', '产业', '产值', '产值')
    need(r.table is not None and r.table.n_rows == 9, '明细表行数不对')
    need(r.table2 is not None and r.table2.n_rows == 3, '区域汇总表行数不对')
    return '明细 %d 行 + 汇总 %d 行' % (r.table.n_rows, r.table2.n_rows)


@case('11 产业经济', 'ellison_glaeser EG 指数')
def _():
    from core import industry as I
    r = I.ellison_glaeser(eg_rows(), '区域', '产业', '企业', '产值')
    need(r.table is not None and r.table.n_rows == 3, 'EG 表应为 3 个产业')
    return '%d 个产业' % r.table.n_rows


@case('11 产业经济', 'EG 防伪：拼接企业名被拦')
def _():
    from core import industry as I
    try:
        I.ellison_glaeser(firm_table(), '区域', '产业', '企业', '产值')
    except Exception as e:
        need('拼接' in str(e), '报错未指出拼接问题：%s' % e)
        return '已拦截拼接企业名'
    raise AssertionError('区域+产业拼接的企业名应被拦截，却放行了')


@case('11 产业经济', 'hhi_cr 集中度')
def _():
    from core import industry as I
    r = I.hhi_cr(firm_table(), '企业', '产值', top_n=10)
    need(r.table is not None and r.table.n_rows == 10, 'Top10 表行数不对')
    need('HHI(0-10000)' in r.summary, '缺 HHI')
    return 'HHI=%.1f，CR3=%.3f' % (r.summary['HHI(0-10000)'], r.summary['CR3'])


@case('11 产业经济', 'spatial_gini 空间基尼')
def _():
    from core import industry as I
    r = I.spatial_gini(firm_table(), '区域', '产业', '产值')
    need(r.table is not None and r.table.n_rows == 3, '应为 3 个产业')
    need('基尼系数均值' in r.summary, '缺均值')
    return '均值 %.4f' % r.summary['基尼系数均值']


@case('11 产业经济', 'input_output 投入产出')
def _():
    from core import industry as I
    r = I.input_output(io_table(as_table=True), x_row=[32, 46, 42])
    need(r.table is not None and r.table.n_rows == 3, 'A 矩阵行数不对')
    need(r.table2 is not None, '缺里昂惕夫逆矩阵')
    need(r.table3 is not None and r.table3.n_rows == 3, '缺感应度/影响力系数')
    return 'A / 逆矩阵 / 系数 三表齐全'


@case('11 产业经济', 'ols_spatial 空间回归诊断')
def _():
    from core import industry as I
    g = gdf_points(60)
    g = g.copy()
    g['被解释'] = [float(i % 11 + 2) for i in range(len(g))]
    r = I.ols_spatial_diagnosis(g, '被解释', ['序号'])
    need(r.table is not None, '系数表为空')
    need('R²' in r.summary, '缺 R²')
    return 'R²=%.4f，n=%s' % (r.summary['R²'], r.summary.get('样本量'))


# ==========================================================================
# 12 专题制图
# ==========================================================================

def map_gdf(n=120):
    g = gdf_points(n)
    g = g.copy()
    g['数值'] = [float(i % 15 + 1) for i in range(len(g))]
    return g


@case('12 专题制图', 'choropleth 分级设色')
def _():
    from core import thematic as TH
    p = art('maps/choropleth.png')
    TH.choropleth(map_gdf(), '数值', p, title='分级设色')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'proportional_symbols 分级符号')
def _():
    from core import thematic as TH
    p = art('maps/symbols.png')
    TH.proportional_symbols(map_gdf(), '数值', p, title='分级符号')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'heatmap 核密度')
def _():
    from core import thematic as TH
    p = art('maps/heat.png')
    TH.heatmap(map_gdf(), p, title='核密度')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'cluster_map 聚类图')
def _():
    from core import thematic as TH
    p = art('maps/cluster.png')
    TH.cluster_map(map_gdf(), '类别', p, title='聚类')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'buffer_map 缓冲区图')
def _():
    from core import thematic as TH
    from core import gis as S
    g = map_gdf(40)
    buf = S.buffer_gdf(S.to_projected(g, 'EPSG:3857'), 8000, dissolve=True)
    p = art('maps/buffer.png')
    TH.buffer_map(g, buf.to_crs('EPSG:4326'), p, title='缓冲区')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'dot_density 点密度')
def _():
    from core import thematic as TH
    p = art('maps/dots.png')
    TH.dot_density(map_gdf(), '数值', p, title='点密度')
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '图未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


@case('12 专题制图', 'auto_maps 一键出图')
def _():
    from core import thematic as TH
    d = os.path.join(ART, 'maps', 'auto')
    os.makedirs(d, exist_ok=True)
    out = TH.auto_maps(map_gdf(), d, 'auto')
    need(out and len(out) >= 1, '没有产出任何图')
    for _t, p in out:
        need(os.path.exists(p), '声明产出但文件不存在：%s' % p)
    return '%d 张：%s' % (len(out), '、'.join(t for t, _p in out))


# ==========================================================================
# 13 Word 报告
# ==========================================================================

@case('13 Word 报告', 'build_report 基础版')
def _():
    from core import analyze as A
    from core import report_docx as R
    t = clean_table()
    t.rows = t.rows[:300]
    plans = A.auto_analyses(t)
    res = A.run_plan(t, plans[:4])
    p = art('report/basic.docx')
    R.build_report(p, title='非遗数据分析报告', subtitle='功能测试',
                   source='国家级非物质文化遗产代表性项目名录',
                   table=t, analyses=res)
    need(os.path.exists(p) and os.path.getsize(p) > 10000, '文档未生成或过小')
    return '%d KB / %d 项分析' % (os.path.getsize(p) // 1024, len(res))


@case('13 Word 报告', 'build_report 全量版')
def _():
    from core import analyze as A
    from core import clean as CL
    from core import report_docx as R
    t = real_table()
    issues = CL.diagnose(t)
    s = CL.CleanSession(t)
    plan = s.recommended_plan(issues)
    s.apply_all(plan)
    res = A.run_plan(s.table, A.auto_analyses(s.table)[:5])
    p = art('report/full.docx')
    R.build_report(p, title='非遗数据分析报告（全量）', subtitle='含清洗记录',
                   source='国家级名录', table=s.table, issues=issues,
                   session=s, analyses=res,
                   extra_tables=[{'title': '类别汇总', 'table': num_table()}],
                   appendix=[('附录一：口径说明', '本文所有指标口径见正文脚注。')])
    need(os.path.exists(p) and os.path.getsize(p) > 20000, '文档未生成或过小')
    return '%d KB' % (os.path.getsize(p) // 1024)


# ==========================================================================
# 14 数据大屏
# ==========================================================================

@case('14 数据大屏', 'prepare_data 数据装配')
def _():
    from core import dashboard as D
    g = geo_table()[0]
    data = D.prepare_data(g, '地理_经度', '地理_纬度', industry_col='类别',
                          area_col='地理_省', name_col='名称',
                          time_col='公布时间')
    for k in ('points', 'industries', 'areas', 'times', 'stats'):
        need(k in data, '缺字段 %s：%s' % (k, list(data)))
    need(len(data['points']) > 0, '点位为空')
    return '点位 %d / 行业 %d / 区域 %d' % (len(data['points']),
                                           len(data['industries']),
                                           len(data['areas']))


@case('14 数据大屏', 'load_geo 省界底图')
def _():
    from core import dashboard as D
    from core import paths
    base = os.path.join(paths.asset_dir(), 'cn_province.json')
    need(os.path.exists(base), '省界文件缺失：%s' % base)
    geo = D.load_geo(base, simplify_tol=0.01)
    need(geo and geo.get('features'), '底图为空')
    return '%d 个省级面' % len(geo['features'])


@case('14 数据大屏', 'build_dashboard 三栏大屏')
def _():
    from core import dashboard as D
    from core import paths
    g = geo_table()[0]
    data = D.prepare_data(g, '地理_经度', '地理_纬度', industry_col='类别',
                          area_col='地理_省', name_col='名称',
                          time_col='公布时间')
    geo = D.load_geo(os.path.join(paths.asset_dir(), 'cn_province.json'),
                     simplify_tol=0.01)
    p = art('dashboard/index.html')
    D.build_dashboard(p, data, title='数据工坊 · 分析大屏', subtitle='功能测试',
                      geo=geo, source='国家级名录')
    need(os.path.exists(p) and os.path.getsize(p) > 200000, '大屏未生成或过小')
    html = open(p, encoding='utf-8').read()
    need('echarts' in html.lower(), '页面里没有 ECharts')
    need('</html>' in html[-200:].lower(), 'HTML 结尾被截断')
    return '%d KB' % (os.path.getsize(p) // 1024)

def run(keyword=''):
    os.makedirs(ART, exist_ok=True)
    picked = [(g, n, f) for g, n, f in CASES
              if not keyword or keyword in g or keyword in n]
    if not picked:
        print('没有匹配的用例：%r' % keyword)
        return 1

    print('=' * 78)
    print('数据工坊 · 全功能覆盖矩阵   用例 %d 项   %s'
          % (len(picked), time.strftime('%Y-%m-%d %H:%M:%S')))
    print('=' * 78)

    rows = []
    cur_group = None
    for g, n, f in picked:
        if g != cur_group:
            print('\n【%s】' % g)
            cur_group = g
        t0 = time.time()
        try:
            detail = f() or ''
            dt = time.time() - t0
            rows.append((g, n, 'PASS', dt, str(detail), ''))
            print('  PASS  %-30s %-52s %5.1fs' % (n, str(detail)[:52], dt))
        except Exception as e:
            dt = time.time() - t0
            tb = traceback.format_exc()
            rows.append((g, n, 'FAIL', dt, '', '%s: %s' % (type(e).__name__, e)))
            print('  FAIL  %-30s %s' % (n, '%s: %s' % (type(e).__name__, e)))
            for ln in tb.splitlines()[-6:]:
                print('        ' + ln)

    ok = sum(1 for r in rows if r[2] == 'PASS')
    bad = len(rows) - ok
    print('\n' + '=' * 78)
    print('合计 %d 项：PASS %d / FAIL %d   总耗时 %.1fs'
          % (len(rows), ok, bad, sum(r[3] for r in rows)))
    print('=' * 78)

    # markdown 报告
    md = ['# 数据工坊 全功能覆盖矩阵', '',
          '- 时间：%s' % time.strftime('%Y-%m-%d %H:%M:%S'),
          '- 合计 %d 项，PASS %d，FAIL %d' % (len(rows), ok, bad), '']
    if bad:
        md += ['## 失败项', '']
        for g, n, st, dt, detail, err in rows:
            if st == 'FAIL':
                md += ['### %s / %s' % (g, n), '', '```', err, '```', '']
    md += ['## 全部结果', '', '| 分组 | 用例 | 结果 | 耗时 | 证据 |',
           '|---|---|---|---|---|']
    for g, n, st, dt, detail, err in rows:
        md.append('| %s | %s | %s | %.1fs | %s |'
                  % (g, n, st, dt, str(detail).replace('|', '/')[:80]))
    with open(os.path.join(OUT, 'report.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md) + '\n')

    # 按分组统计
    print('\n分组汇总：')
    groups = {}
    for g, n, st, dt, detail, err in rows:
        a = groups.setdefault(g, [0, 0])
        a[0 if st == 'PASS' else 1] += 1
    for g, (p, f_) in groups.items():
        print('  %-14s PASS %2d / FAIL %2d' % (g, p, f_))

    print('\n报告：%s' % os.path.join(OUT, 'report.md'))
    return 0 if bad == 0 else 1


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if '--list' in sys.argv:
        for g, n, _f in CASES:
            print('%s\t%s' % (g, n))
        return 0
    return run(args[0] if args else '')


if __name__ == '__main__':
    sys.exit(main())

