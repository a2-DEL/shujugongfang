# -*- coding: utf-8 -*-
"""
端到端真实数据验证：非遗名录 → 清洗 → 地理编码 → 空间分析 → 产业分析
                  → 专题图 → 三栏大屏 → Word 报告

这是 v3 方案里"V1.0 第一版范围"的完整链路，验证八个核心模块能串起来跑通。
"""
import os, sys, time
sys.path.insert(0, r'D:\非遗物流\数据工坊\src')

from core import (io_read, clean, geocode, gis, spatial, industry,
                  thematic, dashboard, report_docx)
from core.table import Table

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'
OUT = r'D:\非遗物流\数据工坊\build\e2e'
os.makedirs(OUT, exist_ok=True)
T0 = time.time()


def step(n, title):
    print('\n' + '=' * 66)
    print('[%d] %s' % (n, title))
    print('=' * 66)


# ---------------------------------------------------------------- 1 读取
step(1, '读取数据')
t0 = time.time()
tables, meta = io_read.read_file(SRC)
t = tables[0]
print('  %.2fs  %d 行 × %d 列' % (time.time() - t0, t.n_rows, t.n_cols))
print('  表头: %s' % ' | '.join(map(str, t.header)))

# ---------------------------------------------------------------- 2 体检 + 清洗
step(2, '体检与清洗')
t0 = time.time()
issues = clean.diagnose(t)
print('  体检 %.2fs，发现 %d 个问题' % (time.time() - t0, len(issues)))
for i in issues:
    print('    [%s] %-34s 影响 %d' % (i.severity, i.title, i.count))

sess = clean.CleanSession(t)
plan = sess.recommended_plan(issues)
print('  推荐方案 %d 条' % len(plan))
t0 = time.time()
sess.apply_all([(op, p) for op, p, _ in plan])
print('  执行 %.2fs' % (time.time() - t0))
for a in sess.log:
    print('    %-14s %s' % (a.title, (a.detail or a.note)[:56]))
print('  结果: %d 行 × %d 列' % (sess.table.n_rows, sess.table.n_cols))
cleaned = sess.table

# ---------------------------------------------------------------- 3 地理编码
step(3, '离线地理编码')
t0 = time.time()
geo_table, stat = geocode.geocode_table(cleaned, '申报地区或单位')
print('  %.2fs  %d 条' % (time.time() - t0, stat['total']))
print('  ok=%d partial=%d fail=%d  成功率 %.1f%%'
      % (stat['ok'], stat['partial'], stat['fail'],
         (stat['ok'] + stat['partial']) / stat['total'] * 100))
if stat['failed']:
    print('  失败样例: %s' % stat['failed'][0]['address'][:40])

# ---------------------------------------------------------------- 4 转空间数据
step(4, '转空间数据 + 坐标系')
t0 = time.time()
gdf = gis.table_to_gdf(geo_table, lon_col='地理_经度', lat_col='地理_纬度',
                       crs='WGS84', drop_invalid=True)
print('  %.2fs  %d 个有效点' % (time.time() - t0, len(gdf)))
det = gis.detect_crs(geo_table, '地理_经度', '地理_纬度')
print('  坐标系检测: %s' % (det[1] if isinstance(det, tuple) else det))
gp = gis.to_projected(gdf)
print('  投影后 CRS: %s' % gp.crs.to_string())

# ---------------------------------------------------------------- 5 空间分析
step(5, '空间聚类与空间统计')
t0 = time.time()
eps, note, kd = spatial.suggest_eps(gp, min_samples=5)
print('  eps 自动建议: %.0f 米' % eps)
db = spatial.dbscan_spatial(gp, eps=None, min_samples=5, auto_eps=True)
print('  DBSCAN: %d 簇，噪声 %d 个（%.1f%%）'
      % (db.summary['簇数'], db.summary['噪声点数'],
         db.summary['噪声占比'] * 100))
for w in db.warnings:
    print('    警告: %s' % w[:70])

km = spatial.kmeans_spatial(gp, k=4)
print('  K-Means k=4: 各簇 %s' % km.summary['各簇规模'])

# 数值列：按类别计数
import numpy as np
cnt = gdf.groupby('类别').size().to_dict()
gdf['类别规模'] = gdf['类别'].map(cnt).astype(float)
gp = gis.to_projected(gdf)
mi = spatial.moran_global(gp, '类别规模', wtype='knn', k=8)
print('  Morans I = %.4f  p=%.4f  %s'
      % (mi.summary['Morans I'], mi.summary['p值(置换)'],
         mi.summary['空间分布判断']))
lisa = spatial.moran_local(gp, '类别规模', wtype='knn', k=8)
print('  LISA: 显著单元 %d 个  %s'
      % (lisa.summary['显著单元数'], lisa.summary['各类型显著单元数']))
gi = spatial.getis_ord(gp, '类别规模', wtype='knn', k=8)
print('  Gi*: 热点 %d 冷点 %d' % (gi.summary['热点数'], gi.summary['冷点数']))
print('  空间分析合计 %.2fs' % (time.time() - t0))

# ---------------------------------------------------------------- 6 产业分析
step(6, '产业经济分析')
t0 = time.time()
rows = [dict(zip(geo_table.header, r)) for r in geo_table.rows]
# 区县 × 类别 交叉
import pandas as pd
df = pd.DataFrame(rows)
cross = (df.groupby(['地理_省', '类别'], dropna=True)
           .size().reset_index(name='项目数'))
cross = cross[cross['地理_省'].astype(str).str.strip() != '']
cross = cross[cross['类别'].astype(str).str.strip() != '']
crows = cross.to_dict('records')
print('  交叉表: %d 行（省 × 类别）' % len(crows))

lq = industry.location_quotient(crows, '地理_省', '类别', '项目数')
print('  区位熵: %d 个单元，显著专业化 %d 个'
      % (lq.summary['结果行数'], lq.summary['专业化单元数(LQ≥1.25)']))
print('    最高: %s  LQ=%.3f'
      % (lq.summary['LQ最大值所在'], lq.summary['LQ最大值']))
top3 = [dict(zip(lq.table.header, r)) for r in lq.table.rows[:3]]
for r in top3:
    print('      %s × %s  LQ=%.3f  %s'
          % (r['地理_省'], r['类别'], r['区位熵LQ'], r['专业化判断']))

gini = industry.spatial_gini(crows, '地理_省', '类别', '项目数')
print('  空间基尼: 最高 %s = %.4f'
      % (gini.summary['基尼系数最高产业'], gini.summary['基尼系数最大值']))
print('  产业分析合计 %.2fs' % (time.time() - t0))

# ---------------------------------------------------------------- 7 专题图
step(7, '专题制图')
t0 = time.time()
# db.table 的 header 是 ['行号','簇编号','是否噪声']，rows 是列表的列表
if len(db.table.rows) == len(gdf):
    gdf['簇'] = [('噪声' if str(r[1]) == '噪声' else str(r[1]))
                 for r in db.table.rows]
else:
    print('  警告: 聚类结果行数 %d 与点数 %d 不一致，簇列留空'
          % (len(db.table.rows), len(gdf)))
    gdf['簇'] = '1'
made = []
try:
    p = os.path.join(OUT, 'map_heat.png')
    thematic.heatmap(gdf, p, title='非遗项目核密度分布')
    made.append(('非遗项目核密度分布', p))
    print('  热力图 OK')
except Exception as e:
    print('  热力图失败: %s' % e)
try:
    p = os.path.join(OUT, 'map_cluster.png')
    thematic.cluster_map(gdf, '簇', p, title='非遗项目空间聚类')
    made.append(('非遗项目空间聚类', p))
    print('  聚类图 OK')
except Exception as e:
    print('  聚类图失败: %s' % e)
try:
    p = os.path.join(OUT, 'map_symbols.png')
    thematic.proportional_symbols(gdf, '类别规模', p, title='各类别项目规模分布')
    made.append(('各类别项目规模分布', p))
    print('  比例符号图 OK')
except Exception as e:
    print('  比例符号图失败: %s' % e)
print('  制图 %.2fs' % (time.time() - t0))

# ---------------------------------------------------------------- 8 大屏
step(8, '三栏式数据大屏')
t0 = time.time()
gdf2 = gdf.copy()
gdf2['经度'] = gdf2.geometry.x
gdf2['纬度'] = gdf2.geometry.y
hdr = list(gdf2.columns)
dash_rows = []
for _, r in gdf2.iterrows():
    dash_rows.append([r[c] for c in hdr])
dash_table = Table('非遗项目', hdr, dash_rows)

data = dashboard.prepare_data(
    dash_table, '经度', '纬度',
    value_col='类别规模', industry_col='类别',
    area_col='地理_省', name_col='名称', time_col='公布时间')
print('  数据点 %d，产业 %d，区域 %d，时期 %d'
      % (data['stats']['点数'], data['stats']['产业数'],
         data['stats']['区域数'], data['stats']['时期数']))

geo = None
bbox = (data['stats']['经度范围'][0] - 0.5, data['stats']['纬度范围'][0] - 0.5,
        data['stats']['经度范围'][1] + 0.5, data['stats']['纬度范围'][1] + 0.5)
prov_json = r'D:\非遗物流\数据工坊\assets\cn_province.json'
if os.path.exists(prov_json):
    try:
        geo = dashboard.load_geo(prov_json, bbox=bbox, simplify_tol=0.02)
        print('  边界: %d 个省级要素' % len(geo['features']))
    except Exception as e:
        print('  边界加载失败: %s' % e)

dash_path = os.path.join(OUT, '非遗项目空间分析大屏.html')
dashboard.build_dashboard(
    dash_path, data, title='国家级非遗项目空间分析大屏',
    subtitle='%d 个项目 · %d 个类别 · %d 个省份'
             % (data['stats']['点数'], data['stats']['产业数'],
                data['stats']['区域数']),
    geo=geo, source='国家级非物质文化遗产代表性项目名录')
print('  大屏 %.2fs  %.2f MB'
      % (time.time() - t0, os.path.getsize(dash_path) / 1024 / 1024))

# ---------------------------------------------------------------- 9 报告
step(9, 'Word 报告')
t0 = time.time()
rep_path = os.path.join(OUT, '非遗项目空间分析报告.docx')
report_docx.build_report(
    rep_path,
    title='国家级非物质文化遗产代表性项目空间分析报告',
    subtitle='基于离线地理编码与空间统计',
    source=SRC,
    table=cleaned, issues=issues, session=sess,
    analyses=[('DBSCAN 空间聚类', db), ('K-Means 空间聚类', km),
              ('全局 Morans I', mi), ('LISA 局部自相关', lisa),
              ('Getis-Ord Gi* 热点', gi),
              ('区位熵分析', lq), ('空间基尼系数', gini)],
    charts=made,
    appendix=[('数据说明',
               '数据为国家级非物质文化遗产代表性项目名录，'
               '地理坐标由申报地区或单位经离线行政区划库匹配得到，'
               '未匹配到区县的记录以省级中心点代替，'
               '因此空间分析结果反映的是申报地分布而非项目实际所在地。')])
print('  报告 %.2fs  %.1f KB'
      % (time.time() - t0, os.path.getsize(rep_path) / 1024))

# ---------------------------------------------------------------- 汇总
print('\n' + '=' * 66)
print('端到端完成，总耗时 %.1f 秒' % (time.time() - T0))
print('=' * 66)
for f in sorted(os.listdir(OUT)):
    fp = os.path.join(OUT, f)
    print('  %-34s %8.1f KB' % (f, os.path.getsize(fp) / 1024))
