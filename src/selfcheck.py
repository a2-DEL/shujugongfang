# -*- coding: utf-8 -*-
"""
数据工坊 · 打包产物自检

用途：在打包后的 exe 里验证「所有内核模块都能导入、关键算法都能真跑」。
因为 PyInstaller 是静态分析，漏掉的动态导入、误 exclude 的依赖只有在
exe 运行时才会暴露 —— 界面状态栏只会给一行「xx 不可用」，不够。

用法（打包后）：
    数据工坊.exe --selfcheck            结果写到 exe 同目录 selfcheck.txt
    数据工坊.exe --selfcheck=路径.txt   指定输出文件

退出码：0 全部通过；1 有失败项。
"""

import os
import sys
import tempfile
import time
import traceback


# (模块, 说明) —— 覆盖全部内核 + 界面层
MODULES = [
    ('core.sysenv', '跨平台适配'),
    ('core.table', '数据表内核'),
    ('core.io_read', '文件读取'),
    ('core.classify', '字段识别'),
    ('core.clean', '通用清洗'),
    ('core.transform', '整理转换'),
    ('core.stats', '描述统计'),
    ('core.analyze', '统计分析'),
    ('core.charts', '统计图表'),
    ('core.geocode', '离线地理编码'),
    ('core.gis', 'GIS 基础'),
    ('core.spatial', '空间统计与聚类'),
    ('core.industry', '产业经济分析'),
    ('core.thematic', '专题制图'),
    ('core.report_docx', 'Word 报告'),
    ('core.dashboard', '数据大屏'),
    ('app.theme', '界面主题'),
    ('app.widgets', '界面组件'),
    ('app.state', '全局状态'),
    ('app.main_window', '主窗口'),
]

# 真正跑一遍算法，不只是 import。返回 (是否通过, 详情)
def _nrows(res):
    """SpatialResult 的行数：table 可能为 None（纯标量结果）。"""
    t = getattr(res, 'table', None)
    return len(t.rows) if t is not None else 0


def _fn_spatial():
    """DBSCAN + 四项空间自相关：验证 libpysal/esda/sklearn 整条链。"""
    import numpy as np
    from core.table import Table
    from core.gis import table_to_gdf
    from core.spatial import (moran_global, moran_local, getis_ord, geary_c,
                             dbscan_spatial)
    rng = np.random.default_rng(7)
    # 造三团点，保证聚类与自相关都有意义
    centers = [(116.0, 39.0), (121.0, 31.0), (113.0, 23.0)]
    pts = np.vstack([rng.normal(c, 0.3, (40, 2)) for c in centers])
    val = np.concatenate([rng.normal(m, 5, 40) for m in (50, 80, 20)])
    t = Table('自检点', ['名称', '经度', '纬度', '数值'],
              [['P%d' % i, float(pts[i][0]), float(pts[i][1]), float(val[i])]
               for i in range(len(pts))])
    gdf = table_to_gdf(t, '经度', '纬度', crs='WGS84')
    r1 = moran_global(gdf, '数值')
    r2 = moran_local(gdf, '数值')
    r3 = getis_ord(gdf, '数值')
    r4 = geary_c(gdf, '数值')
    r5 = dbscan_spatial(gdf, min_samples=5, auto_eps=True)
    return True, ('Moran I=%s / LISA=%d 行 / Gi*=%d 行 / Geary=%d 行 / '
                  'DBSCAN 簇数=%s' % (r1.summary.get('Morans I', '?'),
                                     _nrows(r2), _nrows(r3), _nrows(r4),
                                     r5.summary.get('簇数', '?')))


def _fn_industry():
    """区位熵 + HHI/CRn：验证产业模块。"""
    from core.industry import location_quotient, hhi_cr
    rows = []
    for area, n in (('河北', 30), ('江苏', 50), ('广东', 40)):
        for ind, k in (('A', 0.6), ('B', 0.3), ('C', 0.1)):
            for i in range(max(1, int(n * k))):
                rows.append({'区域': area, '产业': ind, '企业': '%s-%s-%d'
                             % (area, ind, i), '产值': 10 + i})
    lq = location_quotient(rows, '区域', '产业', '产值')
    hh = hhi_cr(rows, '企业', '产值', top_n=3)
    return True, '区位熵 %d 行 / HHI %d 行' % (len(lq.table.rows),
                                             len(hh.table.rows))


def _fn_geocode():
    """正向地理编码 + 坐标转换：验证行政区划索引。"""
    from core.geocode import get_index, convert
    idx = get_index()
    r = idx.geocode('河北省唐山市路北区')
    lat, lon = convert(39.6309, 118.1802, 'WGS84', 'GCJ02')
    ok = r.status in ('ok', 'partial')
    return ok, 'status=%s 省=%s 市=%s 区县=%s / WGS84→GCJ02 偏移=%.6f,%.6f' % (
        r.status, r.province, r.city, r.district,
        lat - 39.6309, lon - 118.1802)


def _fn_gis():
    """距离测算 + 缓冲区：验证 shapely/pyproj/geopandas。"""
    from core.table import Table
    from core.gis import geodesic_distance, table_to_gdf, buffer_gdf
    d = geodesic_distance(116.40, 39.90, 121.47, 31.23)
    t = Table('点', ['经度', '纬度'], [[116.40, 39.90], [121.47, 31.23]])
    gdf = table_to_gdf(t, '经度', '纬度', crs='WGS84')
    buf = buffer_gdf(gdf, 1000.0)
    return True, ('北京→上海 大地距离 %.1f km / 缓冲区 %d 个面'
                  % (d / 1000.0, len(buf)))


def _fn_report():
    """Word 报告：验证 python-docx。"""
    import tempfile
    from core.table import Table
    from core.report_docx import build_report
    t = Table('自检表', ['名称', '数值'], [['甲', 1], ['乙', 2]])
    p = os.path.join(tempfile.gettempdir(), 'dw_selfcheck.docx')
    build_report(p, '自检报告', '打包自检', '数据工坊', t, [], None, [], [],
                 [], None, '数据工坊')
    sz = os.path.getsize(p)
    os.remove(p)
    return True, '报告 %.1f KB' % (sz / 1024.0)


def _fn_dashboard():
    """大屏：验证 ECharts 资源与模板拼接。"""
    import tempfile
    from core.table import Table
    from core.dashboard import prepare_data, build_dashboard
    t = Table('自检表', ['名称', '经度', '纬度', '类别', '区域'],
              [['甲', 116.4, 39.9, 'A', '北京'],
               ['乙', 121.5, 31.2, 'B', '上海'],
               ['丙', 113.2, 23.1, 'A', '广州']])
    data = prepare_data(t, '经度', '纬度', None, '类别', '区域', '名称', None,
                        10)
    p = os.path.join(tempfile.gettempdir(), 'dw_selfcheck.html')
    build_dashboard(p, data, '自检大屏', '打包自检', None, '自检', True, '')
    sz = os.path.getsize(p)
    os.remove(p)
    return True, '大屏 %.0f KB' % (sz / 1024.0)


def _fn_clean():
    """清洗：验证体检与清洗会话。"""
    from core.table import Table
    from core.clean import diagnose, CleanSession
    t = Table('自检表', ['名称', '金额'],
              [['甲', '1,200'], ['乙', None], ['丙', 'abc']])
    issues = diagnose(t)
    s = CleanSession(t)
    plan = s.recommended_plan(issues)
    return True, '体检 %d 个问题 / 推荐方案 %d 步' % (len(issues), len(plan))


FUNCS = [
    ('清洗与体检', _fn_clean),
    ('离线地理编码', _fn_geocode),
    ('GIS 距离测算', _fn_gis),
    ('空间统计与聚类', _fn_spatial),
    ('产业经济分析', _fn_industry),
    ('Word 报告', _fn_report),
    ('数据大屏', _fn_dashboard),
]


def run(out_path=None):
    lines = []
    ok_all = True

    def w(s=''):
        lines.append(s)
        try:
            print(s)
        except Exception:
            pass

    w('数据工坊 打包产物自检')
    w('时间：%s' % time.strftime('%Y-%m-%d %H:%M:%S'))
    w('frozen=%s  exe=%s' % (getattr(sys, 'frozen', False),
                             sys.executable))
    try:
        from core import sysenv
        w('平台：%s' % sysenv.describe())
        w('中文字体：%s' % (sysenv.cjk_font_files()[:1] or '(未找到字体文件)'))
    except Exception as exc:
        w('平台信息获取失败：%s' % exc)
    w('DW_ASSETS=%s' % os.environ.get('DW_ASSETS', '(未设置)'))
    w()

    w('== 一、模块导入 ==')
    for mod, desc in MODULES:
        try:
            __import__(mod)
            w('  [OK]   %-22s %s' % (mod, desc))
        except Exception as exc:
            ok_all = False
            w('  [FAIL] %-22s %s -> %s: %s' % (mod, desc,
                                               type(exc).__name__, exc))
            for ln in traceback.format_exc().splitlines()[-6:]:
                w('         ' + ln)
    w()

    w('== 二、算法实跑 ==')
    for desc, fn in FUNCS:
        t0 = time.time()
        try:
            ok, detail = fn()
            if not ok:
                ok_all = False
            w('  [%s] %-16s %s  (%.2fs)' % ('OK' if ok else 'FAIL', desc,
                                            detail, time.time() - t0))
        except Exception as exc:
            ok_all = False
            w('  [FAIL] %-16s -> %s: %s' % (desc, type(exc).__name__, exc))
            for ln in traceback.format_exc().splitlines()[-8:]:
                w('         ' + ln)
    w()

    w('== 结论：%s ==' % ('全部通过' if ok_all else '存在失败项'))

    if not out_path:
        base = (os.path.dirname(sys.executable)
                if getattr(sys, 'frozen', False)
                else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        out_path = os.path.join(base, 'selfcheck.txt')
    try:
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
    except Exception as exc:
        # macOS .app 装在 /Applications 或只读挂载的 DMG 里时程序目录可能不可写：
        # 退到系统临时目录，绝不因为写不了结果文件而让自检失败
        fallback = os.path.join(tempfile.gettempdir(), 'selfcheck.txt')
        try:
            with open(fallback, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines) + '\n')
            print('结果目录不可写（%s），已改写到：%s' % (exc, fallback))
        except Exception:
            lines.append('写结果失败：%s' % exc)
    return 0 if ok_all else 1


if __name__ == '__main__':
    _arg = None
    for _a in sys.argv[1:]:
        if _a.startswith('--selfcheck='):
            _arg = _a.split('=', 1)[1]
    sys.exit(run(_arg))
