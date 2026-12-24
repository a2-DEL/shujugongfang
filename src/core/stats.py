# -*- coding: utf-8 -*-
"""
stats.py —— 纯 Python 统计函数

不依赖 numpy / pandas。所有函数接受普通 list，返回普通 dict 或 float。
数据量在 10 万行以内性能足够（描述统计全列跑一遍约 0.3 秒）。
"""

from __future__ import annotations

import datetime
import math
import re

# --------------------------------------------------------------------------
# 值解析
# --------------------------------------------------------------------------

_RE_NUM = re.compile(r'^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$')
_RE_NUM_LOOSE = re.compile(r'[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[+-]?\d+(?:\.\d+)?')

_CURRENCY = '¥$€£￥'
_UNIT_WAN = {'万': 10000, '亿': 100000000, '千': 1000, '百': 100}


def to_number(value, strict=False):
    """把值转成 float，转不了返回 None。

    strict=True  只接受纯数字（可带千分位、正负号、小数），用于判断"这列是不是数值列"
    strict=False 宽松提取，用于统计计算（会剥离货币符号、百分号、单位、括号负数）
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
        return float(value)

    s = str(value).strip()
    if not s:
        return None

    if strict:
        s2 = s.replace(' ', '')
        if _RE_NUM.match(s2):
            try:
                return float(s2.replace(',', ''))
            except ValueError:
                return None
        return None

    # 负数：会计格式 (123) → -123
    neg = False
    if s.startswith('(') and s.endswith(')'):
        neg = True
        s = s[1:-1].strip()
    if s.startswith('（') and s.endswith('）'):
        neg = True
        s = s[1:-1].strip()

    pct = s.endswith('%')
    if pct:
        s = s[:-1].strip()

    s = s.strip(_CURRENCY).strip()

    scale = 1.0
    for u, mul in _UNIT_WAN.items():
        if s.endswith(u):
            scale = mul
            s = s[:-1].strip()
            break

    m = _RE_NUM_LOOSE.search(s.replace(' ', ''))
    if not m:
        return None
    try:
        v = float(m.group(0).replace(',', '')) * scale
    except ValueError:
        return None
    if pct:
        v = v  # 百分比保留数字本身（12% → 12），更符合业务直觉
    return -v if neg else v


_RE_DATE_PATTERNS = [
    (re.compile(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$'), 'ymd'),
    (re.compile(r'^(\d{4})年(\d{1,2})月(\d{1,2})日?$'), 'ymd'),
    (re.compile(r'^(\d{4})(\d{2})(\d{2})$'), 'ymd'),
    (re.compile(r'^(\d{4})[-/.](\d{1,2})$'), 'ym'),
    (re.compile(r'^(\d{4})年(\d{1,2})月$'), 'ym'),
    (re.compile(r'^(\d{4})年$'), 'y'),
    (re.compile(r'^(\d{4})$'), 'y'),
]


def parse_date(value):
    """解析日期，返回 datetime.date；只有年月时按当月 1 日；不可解析返回 None。"""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value

    s = str(value).strip()
    if not s:
        return None

    for pat, kind in _RE_DATE_PATTERNS:
        m = pat.match(s)
        if not m:
            continue
        try:
            if kind == 'ymd':
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if not (1900 <= y <= 2200 and 1 <= mo <= 12 and 1 <= d <= 31):
                    return None
                return datetime.date(y, mo, d)
            if kind == 'ym':
                y, mo = int(m.group(1)), int(m.group(2))
                if not (1900 <= y <= 2200 and 1 <= mo <= 12):
                    return None
                return datetime.date(y, mo, 1)
            if kind == 'y':
                y = int(m.group(1))
                if not (1900 <= y <= 2200):
                    return None
                return datetime.date(y, 1, 1)
        except ValueError:
            return None

    # 带时间的
    m = re.match(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})[ T]\d{1,2}:\d{2}', s)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None

    return None


def is_blank(value):
    return value is None or not str(value).strip()


# --------------------------------------------------------------------------
# 描述统计
# --------------------------------------------------------------------------

def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    n = len(xs)
    if not n:
        return None
    mid = n // 2
    return xs[mid] if n % 2 else (xs[mid - 1] + xs[mid]) / 2.0


def quantile(xs, q):
    """线性插值分位数（与 Excel PERCENTILE.INC 一致）。"""
    xs = sorted(x for x in xs if x is not None)
    n = len(xs)
    if not n:
        return None
    if n == 1:
        return float(xs[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(xs[lo])
    frac = pos - lo
    return xs[lo] * (1 - frac) + xs[hi] * frac


def variance(xs, sample=True):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    ss = sum((x - m) ** 2 for x in xs)
    return ss / (n - 1 if sample else n)


def stdev(xs, sample=True):
    v = variance(xs, sample)
    return math.sqrt(v) if v is not None else None


def skewness(xs):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    s = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if s == 0:
        return 0.0
    return sum(((x - m) / s) ** 3 for x in xs) / n


def kurtosis(xs):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n < 4:
        return None
    m = sum(xs) / n
    s = math.sqrt(sum((x - m) ** 2 for x in xs) / n)
    if s == 0:
        return 0.0
    return sum(((x - m) / s) ** 4 for x in xs) / n - 3


def mode(values):
    """众数。并列时返回出现次数最多的第一个。"""
    counts = {}
    for v in values:
        k = str(v).strip()
        if not k:
            continue
        counts[k] = counts.get(k, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: kv[1])[0]


def describe(values, numeric=None):
    """一列的描述统计。numeric=None 时自动判断。"""
    raw = [v for v in values if not is_blank(v)]
    n = len(values)
    n_valid = len(raw)

    counts = {}
    for v in raw:
        k = str(v).strip()
        counts[k] = counts.get(k, 0) + 1

    out = {
        'count': n,
        'valid': n_valid,
        'nulls': n - n_valid,
        'null_rate': round((n - n_valid) / n, 4) if n else 0.0,
        'uniques': len(counts),
        'top': None,
        'top_freq': 0,
    }
    if counts:
        top, freq = max(counts.items(), key=lambda kv: kv[1])
        out['top'] = top
        out['top_freq'] = freq
        out['top_rate'] = round(freq / n_valid, 4) if n_valid else 0.0

    if numeric is None:
        nums = [to_number(v, strict=True) for v in raw]
        numeric = bool(raw) and sum(1 for x in nums if x is not None) / len(raw) > 0.9
    else:
        nums = [to_number(v) for v in raw] if numeric else []

    if numeric:
        xs = [x for x in nums if x is not None]
        if xs:
            out.update({
                'numeric': True,
                'sum': round(sum(xs), 6),
                'mean': round(mean(xs), 6),
                'median': round(median(xs), 6),
                'stdev': round(stdev(xs) or 0.0, 6),
                'variance': round(variance(xs) or 0.0, 6),
                'min': round(min(xs), 6),
                'max': round(max(xs), 6),
                'p25': round(quantile(xs, 0.25), 6),
                'p75': round(quantile(xs, 0.75), 6),
                'range': round(max(xs) - min(xs), 6),
            })
            cv = out['stdev'] / out['mean'] if out['mean'] else None
            out['cv'] = round(cv, 4) if cv is not None else None
            sk = skewness(xs)
            ku = kurtosis(xs)
            out['skew'] = round(sk, 4) if sk is not None else None
            out['kurt'] = round(ku, 4) if ku is not None else None
            out['numeric'] = True
            return out

    out['numeric'] = False
    return out


# --------------------------------------------------------------------------
# 相关分析
# --------------------------------------------------------------------------

def _ranks(xs):
    """平均秩（处理并列）。"""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    rx = _ranks([p[0] for p in pairs])
    ry = _ranks([p[1] for p in pairs])
    return pearson(rx, ry)


def corr_strength(r):
    if r is None:
        return '无'
    a = abs(r)
    if a >= 0.8:
        return '极强'
    if a >= 0.6:
        return '强'
    if a >= 0.4:
        return '中等'
    if a >= 0.2:
        return '弱'
    return '几乎无'


def linear_fit(xs, ys):
    """最小二乘直线拟合，返回 (slope, intercept, r2)。"""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    if sxx == 0:
        return None
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    k = sxy / sxx
    b = my - k * mx
    r = pearson([p[0] for p in pairs], [p[1] for p in pairs])
    return k, b, (r * r if r is not None else 0.0)


# --------------------------------------------------------------------------
# 来源集中度
# --------------------------------------------------------------------------

def pareto(items):
    """items: [(名称, 数值)]，返回按值降序的累计占比序列与 CR 指标。"""
    items = sorted(items, key=lambda kv: kv[1] or 0, reverse=True)
    total = sum(v or 0 for _, v in items)
    out = []
    cum = 0.0
    for name, v in items:
        v = v or 0
        cum += v
        out.append({
            'name': name,
            'value': v,
            'share': (v / total) if total else 0.0,
            'cum_share': (cum / total) if total else 0.0,
        })
    def _cr(k):
        if not out:
            return 0.0
        return out[min(k, len(out)) - 1]['cum_share']
    return {
        'items': out,
        'total': total,
        'cr5': _cr(5),
        'cr10': _cr(10),
        'top1': out[0]['share'] if out else 0.0,
    }


def gini(items):
    """基尼系数（0 完全平均，1 极端集中）。"""
    vals = sorted((v or 0) for _, v in items)
    n = len(vals)
    if n < 2:
        return None
    total = sum(vals)
    if total <= 0:
        return None
    cum = 0.0
    for i, v in enumerate(vals, 1):
        cum += i * v
    return (2 * cum) / (n * total) - (n + 1) / n


# --------------------------------------------------------------------------
# 分箱
# --------------------------------------------------------------------------

def histogram(values, bins=10, mode='width'):
    """直方图分箱，返回 [{lo, hi, count, ratio}]。"""
    xs = [x for x in values if x is not None]
    if not xs:
        return []
    lo, hi = min(xs), max(xs)
    if lo == hi:
        return [{'lo': lo, 'hi': hi, 'count': len(xs), 'ratio': 1.0}]

    edges = []
    if mode == 'width':
        step = (hi - lo) / bins
        edges = [lo + step * i for i in range(bins + 1)]
    else:
        qs = [quantile(xs, i / bins) for i in range(bins + 1)]
        edges = qs

    counts = [0] * bins
    for x in xs:
        placed = False
        for i in range(bins):
            left, right = edges[i], edges[i + 1]
            last = (i == bins - 1)
            if (x >= left and x < right) or (last and x <= right):
                counts[i] += 1
                placed = True
                break
        if not placed:
            counts[-1] += 1

    total = len(xs)
    return [{
        'lo': round(edges[i], 6),
        'hi': round(edges[i + 1], 6),
        'count': counts[i],
        'ratio': round(counts[i] / total, 4) if total else 0.0,
    } for i in range(bins)]


def outliers(values, method='iqr'):
    """返回异常值下标（相对传入列表）与阈值说明。"""
    idx_vals = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(idx_vals) < 8:
        return [], {}
    xs = [v for _, v in idx_vals]
    if method == 'iqr':
        q1 = quantile(xs, 0.25)
        q3 = quantile(xs, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    else:
        m = mean(xs)
        s = stdev(xs) or 0.0
        lo, hi = m - 3 * s, m + 3 * s
    hits = [i for i, v in idx_vals if v < lo or v > hi]
    return hits, {'lo': round(lo, 6), 'hi': round(hi, 6), 'method': method}


# --------------------------------------------------------------------------
# 聚类：k-means
# --------------------------------------------------------------------------

def _dist2(a, b):
    s = 0.0
    for i in range(len(a)):
        d = a[i] - b[i]
        s += d * d
    return s


def normalize_matrix(rows):
    """按列 z-score 标准化，返回新矩阵。"""
    if not rows:
        return []
    n_cols = len(rows[0])
    means = [0.0] * n_cols
    stds = [1.0] * n_cols
    for j in range(n_cols):
        col = [r[j] for r in rows]
        means[j] = sum(col) / len(col)
        var = sum((x - means[j]) ** 2 for x in col) / max(1, len(col) - 1)
        stds[j] = math.sqrt(var) or 1.0
    return [[(r[j] - means[j]) / stds[j] for j in range(n_cols)] for r in rows]


def kmeans(rows, k, restarts=8, max_iter=60):
    """k-means++ 初始化 + 多次重启。返回 (labels, centers, inertia)。"""
    import random

    n = len(rows)
    if n == 0 or k <= 0:
        return [], [], 0.0
    k = min(k, n)
    if k == 1:
        c = [sum(r[j] for r in rows) / n for j in range(len(rows[0]))]
        return [0] * n, [c], sum(_dist2(r, c) for r in rows)

    best = None
    for _ in range(restarts):
        # k-means++
        centers = [list(rows[random.randrange(n)])]
        while len(centers) < k:
            d2 = []
            for r in rows:
                d2.append(min(_dist2(r, c) for c in centers))
            total = sum(d2)
            if total <= 0:
                centers.append(list(rows[random.randrange(n)]))
                continue
            target = random.random() * total
            acc = 0.0
            pick = n - 1
            for i, v in enumerate(d2):
                acc += v
                if acc >= target:
                    pick = i
                    break
            centers.append(list(rows[pick]))

        labels = [0] * n
        for _it in range(max_iter):
            changed = False
            for i, r in enumerate(rows):
                best_c, best_d = 0, float('inf')
                for ci, c in enumerate(centers):
                    d = _dist2(r, c)
                    if d < best_d:
                        best_d, best_c = d, ci
                if labels[i] != best_c:
                    labels[i] = best_c
                    changed = True
            sums = [[0.0] * len(centers[0]) for _ in centers]
            counts = [0] * len(centers)
            for i, r in enumerate(rows):
                ci = labels[i]
                counts[ci] += 1
                for j in range(len(r)):
                    sums[ci][j] += r[j]
            for ci in range(len(centers)):
                if counts[ci]:
                    centers[ci] = [sums[ci][j] / counts[ci] for j in range(len(centers[ci]))]
            if not changed:
                break

        inertia = sum(_dist2(rows[i], centers[labels[i]]) for i in range(n))
        if best is None or inertia < best[2]:
            best = (labels, centers, inertia)

    return best


def choose_k(rows, k_min=2, k_max=8):
    """肘部法选 k：取相邻 inertia 下降幅度明显变缓的位置。"""
    n = len(rows)
    if n < 4:
        return 1
    k_max = min(k_max, n - 1)
    if k_max < k_min:
        return 1
    inertias = {}
    for k in range(k_min, k_max + 1):
        _, _, inertia = kmeans(rows, k, restarts=3, max_iter=40)
        inertias[k] = inertia
    ks = sorted(inertias)
    best_k = ks[0]
    for i in range(1, len(ks) - 1):
        prev, cur, nxt = inertias[ks[i - 1]], inertias[ks[i]], inertias[ks[i + 1]]
        if prev - cur < (prev - nxt) * 0.35:
            best_k = ks[i]
            break
    else:
        best_k = ks[-1]
    return best_k


# --------------------------------------------------------------------------
# 文本：TF-IDF 与余弦
# --------------------------------------------------------------------------

_RE_CN = re.compile(r'[\u4e00-\u9fff]')
_RE_EN = re.compile(r'[a-zA-Z]{2,}')
_RE_DIGIT = re.compile(r'\d+')

STOP_CHARS = set('的了和是在有与及或对为把被从到以之其这那个一不我你他她它')


def tokenize(text):
    """中文按 单字 + 二元组，英文按单词，数字忽略。"""
    s = str(text)
    if not s:
        return []
    tokens = []
    cn = _RE_CN.findall(s)
    for ch in cn:
        if ch not in STOP_CHARS:
            tokens.append(ch)
    for i in range(len(cn) - 1):
        bigram = cn[i] + cn[i + 1]
        if not (cn[i] in STOP_CHARS or cn[i + 1] in STOP_CHARS):
            tokens.append(bigram)
    tokens.extend(w.lower() for w in _RE_EN.findall(s))
    return tokens


def tfidf(docs):
    """返回 (词表, 每篇的稀疏向量 list[dict])。"""
    tokenized = [tokenize(d) for d in docs]
    df = {}
    for toks in tokenized:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    n = len(docs) or 1

    vectors = []
    for toks in tokenized:
        tf = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        vec = {}
        for t, c in tf.items():
            vec[t] = (c / len(toks)) * math.log((1 + n) / (1 + df[t])) + 1e-9
        vectors.append(vec)
    vocab = sorted(df.keys())
    return vocab, vectors


def cosine_sparse(a, b):
    if not a or not b:
        return 0.0
    small, large = (a, b) if len(a) <= len(b) else (b, a)
    dot = 0.0
    for k, v in small.items():
        if k in large:
            dot += v * large[k]
    if dot == 0:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def cluster_text(docs, k):
    """文本聚类：TF-IDF → 余弦 → 简化 k-means（用余弦距离）。"""
    import random

    _, vectors = tfidf(docs)
    n = len(vectors)
    if n == 0:
        return [], []
    k = max(1, min(k, n))

    # 用质心向量近似（稀疏 dict 求平均）
    def centroid(idxs):
        acc = {}
        for i in idxs:
            for kk, v in vectors[i].items():
                acc[kk] = acc.get(kk, 0.0) + v
        c = len(idxs) or 1
        return {kk: v / c for kk, v in acc.items()}

    best = None
    for _ in range(4):
        seeds = random.sample(range(n), k)
        labels = [0] * n
        for i, v in enumerate(vectors):
            sims = [cosine_sparse(v, vectors[s]) for s in seeds]
            labels[i] = max(range(k), key=lambda j: sims[j])
        centers = []
        for ci in range(k):
            members = [i for i in range(n) if labels[i] == ci]
            centers.append(centroid(members) if members else vectors[seeds[ci]])
        for _it in range(15):
            new_labels = []
            for v in vectors:
                sims = [cosine_sparse(v, c) for c in centers]
                new_labels.append(max(range(k), key=lambda j: sims[j]))
            if new_labels == labels:
                break
            labels = new_labels
            for ci in range(k):
                members = [i for i in range(n) if labels[i] == ci]
                if members:
                    centers[ci] = centroid(members)
        score = sum(cosine_sparse(vectors[i], centers[labels[i]]) for i in range(n))
        if best is None or score > best[2]:
            best = (labels, centers, score)

    return best[0], best[1]


def top_keywords(texts, n=10):
    """一组文本的高频词（用于聚类结果画像）。

    排序时二元组优先于单字：中文单字频率天然更高（"艺""技"），
    但它们作为关键词的解释力远不如"技艺""制作"，所以要压一压。
    """
    counts = {}
    for t in texts:
        for tok in set(tokenize(t)):
            counts[tok] = counts.get(tok, 0) + 1
    items = sorted(counts.items(),
                   key=lambda kv: (len(kv[0]) >= 2, kv[1]),
                   reverse=True)
    return items[:n]


# --------------------------------------------------------------------------
# 格式化
# --------------------------------------------------------------------------

def fmt_num(v, digits=2):
    if v is None:
        return '—'
    if isinstance(v, bool):
        return '是' if v else '否'
    if isinstance(v, int):
        return '{:,}'.format(v)
    if isinstance(v, float):
        if abs(v) >= 1000:
            return '{:,.{d}f}'.format(v, d=digits)
        if v == int(v):
            return '{:,}'.format(int(v))
        return ('%.' + str(digits) + 'f') % v
    return str(v)


def fmt_pct(v, digits=1):
    if v is None:
        return '—'
    return ('%.' + str(digits) + 'f%%') % (v * 100)
