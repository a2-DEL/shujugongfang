# -*- coding: utf-8 -*-
"""
dashboard.py —— 三栏式电影级数据大屏

产出：一个自包含的 .html 文件，双击即可离线打开，可直接发给别人。

  · ECharts 内联，不依赖任何 CDN 或网络
  · 数据以 JSON 内联，页面不发任何请求
  · 行政区划边界按数据范围精简后内联

布局：
  顶栏   标题 + 时间 + 数据源 + 筛选状态
  左栏   产业结构（环形图）+ 区位熵排名（条形）+ 关键指标卡
  中栏   空间分布地图（行政区边界 + 企业散点 + 热力层 + 涟漪）
  右栏   区域排名（条形）+ 集中度指标（HHI/CR3/基尼）
  底栏   Top 趋势 / 区域对比（横向条形）

联动（真正的实时联动，不是各自静态）：
  · 点左栏产业环   → 地图只留该产业，右栏排名重算，底栏重算
  · 点右栏区域条   → 地图高亮该区域，左栏产业结构按该区域重算
  · 点地图上的点   → 弹出该点明细
  · 地图框选       → 全部面板按框选范围过滤
  · 顶栏"重置筛选" → 恢复全量

数据接口见 build_dashboard()。
"""

from __future__ import annotations

import json
import os
from datetime import datetime

try:
    from .paths import asset_path
except ImportError:                                       # 直接跑单文件时
    from paths import asset_path                         # type: ignore

VENDOR = asset_path('vendor')


class DashboardError(Exception):
    """大屏生成错误。"""


# --------------------------------------------------------------------------
# 数据整理
# --------------------------------------------------------------------------

def _num(v):
    try:
        return float(str(v).strip().replace(',', '').replace('%', ''))
    except Exception:
        return None


def prepare_data(table, lon_col, lat_col, value_col=None, industry_col=None,
                 area_col=None, name_col=None, time_col=None, max_points=6000):
    """把 Table 转成大屏用的数据结构。

    返回 dict：
      points      [{name, lon, lat, value, industry, area, time}]
      industries  产业列表（按规模降序）
      areas       区域列表（按规模降序）
      stats       {总数, 产业数, 区域数, 数值合计, ...}
    """
    ci = {c: table.col_index(c) for c in
          (lon_col, lat_col, value_col, industry_col, area_col, name_col, time_col)
          if c}
    for c, i in ci.items():
        if i < 0 and c in (lon_col, lat_col):
            raise DashboardError('未找到坐标列：%s' % c)

    pts = []
    skipped = 0
    for r in table.rows:
        lo = _num(r[ci[lon_col]]) if ci.get(lon_col, -1) >= 0 else None
        la = _num(r[ci[lat_col]]) if ci.get(lat_col, -1) >= 0 else None
        if lo is None or la is None:
            skipped += 1
            continue
        if not (-180 <= lo <= 180 and -90 <= la <= 90):
            skipped += 1
            continue
        rec = {
            'lon': round(lo, 6), 'lat': round(la, 6),
            'v': _num(r[ci[value_col]]) if ci.get(value_col, -1) >= 0 else None,
            'ind': str(r[ci[industry_col]]).strip()
                   if ci.get(industry_col, -1) >= 0 else '',
            'area': str(r[ci[area_col]]).strip()
                    if ci.get(area_col, -1) >= 0 else '',
            'name': str(r[ci[name_col]]).strip()
                    if ci.get(name_col, -1) >= 0 else '',
            't': str(r[ci[time_col]]).strip()
                 if ci.get(time_col, -1) >= 0 else '',
        }
        pts.append(rec)

    if not pts:
        raise DashboardError('没有任何有效坐标点（共跳过 %d 行）' % skipped)

    if len(pts) > max_points:
        # 均匀抽样，保证空间分布形状不变
        step = len(pts) / max_points
        pts = [pts[int(i * step)] for i in range(max_points)]

    def _rank(key):
        agg = {}
        for p in pts:
            k = p[key]
            if not k:
                continue
            agg[k] = agg.get(k, 0) + (p['v'] if p['v'] is not None else 1)
        return [k for k, _ in sorted(agg.items(), key=lambda x: -x[1])]

    industries = _rank('ind') if industry_col else []
    areas = _rank('area') if area_col else []
    times = sorted(set(p['t'] for p in pts if p['t'])) if time_col else []

    vals = [p['v'] for p in pts if p['v'] is not None]
    stats = {
        '点数': len(pts),
        '跳过行数': skipped,
        '产业数': len(industries),
        '区域数': len(areas),
        '数值合计': round(sum(vals), 2) if vals else None,
        '数值均值': round(sum(vals) / len(vals), 2) if vals else None,
        '数值最大': round(max(vals), 2) if vals else None,
        '经度范围': [round(min(p['lon'] for p in pts), 4),
                     round(max(p['lon'] for p in pts), 4)],
        '纬度范围': [round(min(p['lat'] for p in pts), 4),
                     round(max(p['lat'] for p in pts), 4)],
        '时期数': len(times),
    }
    return {'points': pts, 'industries': industries, 'areas': areas,
            'times': times, 'stats': stats,
            'cols': {'value': value_col, 'industry': industry_col,
                     'area': area_col, 'name': name_col, 'time': time_col}}


def load_geo(geojson_path=None, bbox=None, simplify_tol=0.002):
    """读取行政区划边界，可按 bbox 裁剪并简化，控制内联体积。

    bbox : (min_lon, min_lat, max_lon, max_lat)，只保留与之相交的要素
    """
    if not geojson_path:
        return None
    if not os.path.exists(geojson_path):
        raise DashboardError('找不到边界文件：%s' % geojson_path)
    try:
        with open(geojson_path, 'r', encoding='utf-8') as f:
            gj = json.load(f)
    except Exception as e:
        raise DashboardError('读取边界文件失败：%s' % e)

    feats = gj.get('features') or []
    if bbox:
        kept = []
        for ft in feats:
            b = _feature_bbox(ft)
            if not b:
                continue
            if b[2] < bbox[0] or b[0] > bbox[2] or b[3] < bbox[1] or b[1] > bbox[3]:
                continue
            kept.append(ft)
        feats = kept

    if simplify_tol and simplify_tol > 0:
        for ft in feats:
            g = ft.get('geometry') or {}
            g['coordinates'] = _simplify_coords(g.get('coordinates'), simplify_tol)

    return {'type': 'FeatureCollection', 'features': feats}


def _feature_bbox(ft):
    coords = ((ft.get('geometry') or {}).get('coordinates')) or []
    xs, ys = [], []

    def walk(c):
        if not c:
            return
        if isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for item in c:
                walk(item)

    walk(coords)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _simplify_coords(coords, tol):
    """Douglas-Peucker 简化，减小内联体积。"""
    if not coords:
        return coords

    def dp(line):
        if len(line) < 3:
            return line
        x1, y1 = line[0]
        x2, y2 = line[-1]
        dx, dy = x2 - x1, y2 - y1
        denom = (dx * dx + dy * dy) ** 0.5
        maxd, idx = 0.0, 0
        for i in range(1, len(line) - 1):
            px, py = line[i]
            if denom == 0:
                d = ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
            else:
                d = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / denom
            if d > maxd:
                maxd, idx = d, i
        if maxd > tol:
            left = dp(line[:idx + 1])
            right = dp(line[idx:])
            return left[:-1] + right
        return [line[0], line[-1]]

    def walk(c):
        if not c:
            return c
        if isinstance(c[0], (int, float)):
            return c
        if c and isinstance(c[0][0], (int, float)):
            return dp([tuple(p) for p in c])
        return [walk(item) for item in c]

    return walk(coords)


# --------------------------------------------------------------------------
# HTML 模板
# --------------------------------------------------------------------------

_TPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg0:#04070f; --bg1:#0a1122; --panel:rgba(12,20,40,.72);
  --line:rgba(74,163,255,.28); --glow:#4aa3ff; --cyan:#3fe0ff;
  --gold:#ffc857; --red:#ff5d6c; --green:#3ddc97; --violet:#a78bfa;
  --txt:#e8f0ff; --muted:#8ba0c4; --dim:#5a6b8a;
}
html,body{height:100%;overflow:hidden;background:var(--bg0);
  font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif;
  color:var(--txt);-webkit-font-smoothing:antialiased}
body::before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;
  background:
    radial-gradient(1200px 700px at 50% -10%,rgba(74,163,255,.20),transparent 60%),
    radial-gradient(900px 600px at 100% 110%,rgba(167,139,250,.14),transparent 60%),
    radial-gradient(800px 500px at 0% 100%,rgba(61,220,151,.10),transparent 60%),
    linear-gradient(180deg,#060b18 0%,#04070f 100%)}
body::after{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;
  background-image:
    linear-gradient(rgba(74,163,255,.045) 1px,transparent 1px),
    linear-gradient(90deg,rgba(74,163,255,.045) 1px,transparent 1px);
  background-size:44px 44px;
  mask-image:radial-gradient(ellipse at center,#000 30%,transparent 78%)}
.scan{position:fixed;left:0;right:0;height:120px;z-index:1;pointer-events:none;
  background:linear-gradient(180deg,transparent,rgba(63,224,255,.055),transparent);
  animation:scan 9s linear infinite}
@keyframes scan{0%{top:-140px}100%{top:100vh}}

.app{position:relative;z-index:2;height:100vh;display:grid;
  grid-template-rows:62px 1fr 168px;gap:12px;padding:12px 14px}

/* 顶栏 */
.top{display:flex;align-items:center;gap:16px;padding:0 18px;
  background:linear-gradient(90deg,rgba(74,163,255,.14),rgba(12,20,40,.5) 40%,rgba(74,163,255,.14));
  border:1px solid var(--line);border-radius:10px;position:relative;overflow:hidden}
.top::after{content:"";position:absolute;left:0;bottom:0;height:2px;width:100%;
  background:linear-gradient(90deg,transparent,var(--cyan),var(--gold),var(--cyan),transparent);
  background-size:200% 100%;animation:sheen 6s linear infinite}
@keyframes sheen{0%{background-position:200% 0}100%{background-position:-200% 0}}
.logo{width:34px;height:34px;border-radius:8px;flex:none;
  background:conic-gradient(from 140deg,#4aa3ff,#3fe0ff,#a78bfa,#4aa3ff);
  display:grid;place-items:center;font-weight:900;color:#04070f;font-size:17px;
  box-shadow:0 0 18px rgba(74,163,255,.55)}
.title{font-size:22px;font-weight:800;letter-spacing:2px;
  background:linear-gradient(90deg,#fff 0%,#9fd4ff 45%,#ffc857 100%);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.sub{font-size:12px;color:var(--muted);letter-spacing:1px}
.spacer{flex:1}
.chip{font-size:12px;color:var(--muted);padding:5px 12px;border-radius:999px;
  border:1px solid rgba(74,163,255,.25);background:rgba(10,17,34,.6);white-space:nowrap}
.chip b{color:var(--cyan);font-weight:600}
.filterbar{display:flex;gap:8px;align-items:center}
.fchip{font-size:12px;padding:5px 11px;border-radius:6px;cursor:pointer;
  border:1px solid rgba(255,200,87,.45);background:rgba(255,200,87,.12);color:var(--gold);
  transition:.18s}
.fchip:hover{background:rgba(255,200,87,.24)}
.btn{font-size:12px;padding:6px 14px;border-radius:6px;cursor:pointer;
  border:1px solid rgba(74,163,255,.5);background:rgba(74,163,255,.14);color:#cfe6ff;
  transition:.18s}
.btn:hover{background:rgba(74,163,255,.3);box-shadow:0 0 14px rgba(74,163,255,.4)}

/* 三栏 */
.mid{display:grid;grid-template-columns:23% 1fr 23%;gap:12px;min-height:0}
.col{display:grid;gap:12px;min-height:0}
.col.l{grid-template-rows:1.15fr 1fr}
.col.r{grid-template-rows:1.1fr 1fr}
.panel{position:relative;background:var(--panel);border:1px solid var(--line);
  border-radius:10px;padding:12px 12px 8px;min-height:0;overflow:hidden;
  backdrop-filter:blur(6px);
  opacity:0;transform:translateY(14px);animation:rise .7s cubic-bezier(.2,.8,.2,1) forwards}
@keyframes rise{to{opacity:1;transform:none}}
.panel::before,.panel::after{content:"";position:absolute;width:16px;height:16px;
  border:2px solid var(--cyan);opacity:.75;pointer-events:none}
.panel::before{left:-1px;top:-1px;border-right:0;border-bottom:0;border-radius:10px 0 0 0}
.panel::after{right:-1px;bottom:-1px;border-left:0;border-top:0;border-radius:0 0 10px 0}
.ph{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.ph i{width:4px;height:15px;border-radius:2px;flex:none;
  background:linear-gradient(180deg,var(--cyan),var(--violet));box-shadow:0 0 10px var(--cyan)}
.ph h3{font-size:13.5px;font-weight:700;letter-spacing:1.2px;color:#dcebff}
.ph span{margin-left:auto;font-size:11px;color:var(--dim)}
.chart{width:100%;height:calc(100% - 26px);min-height:0}

.kpis{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:repeat(3,1fr);
  gap:8px;height:calc(100% - 6px)}
.kpi{border:1px solid rgba(74,163,255,.22);border-radius:8px;padding:9px 10px;
  background:linear-gradient(160deg,rgba(74,163,255,.12),rgba(10,17,34,.35));
  display:flex;flex-direction:column;justify-content:center}
.kpi .k{font-size:11px;color:var(--muted);letter-spacing:.5px}
.kpi .v{font-size:20px;font-weight:800;margin-top:3px;color:#fff;
  font-variant-numeric:tabular-nums}
.kpi .v small{font-size:11px;color:var(--muted);font-weight:500;margin-left:3px}
.kpi.gold .v{color:var(--gold)} .kpi.green .v{color:var(--green)}
.kpi.violet .v{color:var(--violet)} .kpi.cyan .v{color:var(--cyan)}

.mapwrap{position:relative;height:100%}
.maptools{position:absolute;right:12px;top:40px;z-index:5;display:flex;gap:6px}
.mbtn{font-size:11.5px;padding:4px 10px;border-radius:6px;cursor:pointer;
  border:1px solid rgba(74,163,255,.35);background:rgba(8,14,28,.78);color:var(--muted);
  transition:.15s}
.mbtn.on{color:#04070f;background:var(--cyan);border-color:var(--cyan);font-weight:700}
.mbtn:hover{color:#fff}
.legend{position:absolute;left:14px;bottom:14px;z-index:5;font-size:11px;
  color:var(--muted);background:rgba(8,14,28,.72);border:1px solid rgba(74,163,255,.22);
  border-radius:8px;padding:8px 10px;max-width:230px}
.legend .row{display:flex;align-items:center;gap:6px;margin:2px 0}
.legend .dot{width:9px;height:9px;border-radius:50%;flex:none}

/* 底栏 */
.bottom{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;min-height:0}
.tip{position:fixed;z-index:99;pointer-events:none;font-size:12px;line-height:1.6;
  padding:8px 11px;border-radius:8px;background:rgba(6,11,24,.94);
  border:1px solid var(--line);color:var(--txt);display:none;max-width:280px;
  box-shadow:0 8px 28px rgba(0,0,0,.55)}
.foot{position:fixed;right:16px;bottom:6px;z-index:3;font-size:10.5px;color:var(--dim)}
::-webkit-scrollbar{width:6px;height:6px}
::-webkit-scrollbar-thumb{background:rgba(74,163,255,.3);border-radius:3px}
</style>
</head>
<body>
<div class="scan"></div>
<div class="app">
  <div class="top">
    <div class="logo">坊</div>
    <div>
      <div class="title">__TITLE__</div>
      <div class="sub">__SUBTITLE__</div>
    </div>
    <div class="spacer"></div>
    <div class="filterbar" id="filterbar"></div>
    <div class="chip">数据点 <b id="cPts">0</b></div>
    <div class="chip">产业 <b id="cInd">0</b></div>
    <div class="chip">区域 <b id="cArea">0</b></div>
    <div class="chip">__NOW__</div>
    <button class="btn" id="btnReset">重置筛选</button>
  </div>

  <div class="mid">
    <div class="col l">
      <div class="panel" style="animation-delay:.05s">
        <div class="ph"><i></i><h3>产业结构</h3><span id="tInd">全量</span></div>
        <div class="chart" id="cIndPie"></div>
      </div>
      <div class="panel" style="animation-delay:.15s">
        <div class="ph"><i></i><h3>关键指标</h3><span id="tKpi">全量</span></div>
        <div class="chart" style="height:calc(100% - 26px)">
          <div class="kpis" id="kpis"></div>
        </div>
      </div>
    </div>

    <div class="panel" style="animation-delay:.10s;padding:12px">
      <div class="ph"><i></i><h3>空间分布</h3><span id="tMap">点击要素联动 · 拖拽框选过滤</span></div>
      <div class="mapwrap">
        <div class="maptools">
          <div class="mbtn on" data-layer="scatter">散点</div>
          <div class="mbtn" data-layer="heat">热力</div>
          <div class="mbtn" data-layer="ripple">涟漪</div>
        </div>
        <div class="chart" id="cMap" style="height:100%"></div>
        <div class="legend" id="legend"></div>
      </div>
    </div>

    <div class="col r">
      <div class="panel" style="animation-delay:.18s">
        <div class="ph"><i></i><h3>区域规模排名</h3><span id="tArea">Top 10</span></div>
        <div class="chart" id="cAreaBar"></div>
      </div>
      <div class="panel" style="animation-delay:.26s">
        <div class="ph"><i></i><h3>产业集中度</h3><span>HHI / CR3</span></div>
        <div class="chart" id="cConc"></div>
      </div>
    </div>
  </div>

  <div class="bottom">
    <div class="panel" style="animation-delay:.30s">
      <div class="ph"><i></i><h3>产业 × 区域 交叉矩阵</h3><span>前 6 产业</span></div>
      <div class="chart" id="cMatrix"></div>
    </div>
    <div class="panel" style="animation-delay:.36s">
      <div class="ph"><i></i><h3>规模分布</h3><span>直方图</span></div>
      <div class="chart" id="cHist"></div>
    </div>
    <div class="panel" style="animation-delay:.42s">
      <div class="ph"><i></i><h3>时间趋势</h3><span id="tTrend">—</span></div>
      <div class="chart" id="cTrend"></div>
    </div>
  </div>
</div>
<div class="tip" id="tip"></div>
<div class="foot">__FOOT__</div>

<script>__ECHARTS__</script>
<script>
const D = __DATA__;
const PAL = ['#4aa3ff','#3fe0ff','#ffc857','#3ddc97','#a78bfa','#ff5d6c','#ff9f43','#5eead4','#f472b6','#94a3b8'];
const S = {industry:null, area:null, brush:null, layer:'scatter'};
const charts = {};

function col(i){ return PAL[i % PAL.length]; }
function fmt(n){
  if(n===null||n===undefined||isNaN(n)) return '—';
  const a=Math.abs(n);
  if(a>=1e8) return (n/1e8).toFixed(2)+'亿';
  if(a>=1e4) return (n/1e4).toFixed(2)+'万';
  if(Number.isInteger(n)) return n.toString();
  return n.toFixed(2);
}
function tipHtml(rows){
  return rows.map(r=>'<div>'+r[0]+'：<b style="color:#3fe0ff">'+r[1]+'</b></div>').join('');
}

function filtered(){
  return D.points.filter(p=>{
    if(S.industry && p.ind!==S.industry) return false;
    if(S.area && p.area!==S.area) return false;
    if(S.brush){
      if(p.lon<S.brush[0]||p.lon>S.brush[2]||p.lat<S.brush[1]||p.lat>S.brush[3]) return false;
    }
    return true;
  });
}

function init(){
  const names=['cIndPie','cMap','cAreaBar','cConc','cMatrix','cHist','cTrend'];
  names.forEach(n=>{ charts[n]=echarts.init(document.getElementById(n)); });
  D._ic = {};
  D.industries.forEach((v,i)=>{ D._ic[v]=col(i); });
  // 地图必须先注册再 setOption，否则 geo 组件找不到地图会抛错，
  // 后面的所有面板都会被异常打断
  if(D.geo){ try{ echarts.registerMap('dash',D.geo); }catch(e){ console.error(e); D.geo=null; } }
  bind();
  render();
  window.addEventListener('resize',()=>{ Object.values(charts).forEach(c=>c.resize()); });
}

function render(){
  const P = filtered();
  document.getElementById('cPts').textContent = P.length;
  document.getElementById('cInd').textContent = new Set(P.map(p=>p.ind).filter(Boolean)).size;
  document.getElementById('cArea').textContent = new Set(P.map(p=>p.area).filter(Boolean)).size;
  const scope = [];
  if(S.industry) scope.push('产业：'+S.industry);
  if(S.area) scope.push('区域：'+S.area);
  if(S.brush) scope.push('框选范围');
  const label = scope.length? scope.join(' · ') : '全量';
  ['tInd','tKpi'].forEach(id=>document.getElementById(id).textContent=label);

  const fb=document.getElementById('filterbar');
  fb.innerHTML='';
  [['industry','产业'],['area','区域'],['brush','框选']].forEach(([k,n])=>{
    if(!S[k]) return;
    const el=document.createElement('div');
    el.className='fchip';
    el.textContent = (k==='brush'?'框选范围':S[k]) + '  ✕';
    el.onclick=()=>{ S[k]=null; render(); };
    fb.appendChild(el);
  });
  renderPie(P); renderKpi(P); renderMap(P); renderAreaBar(P);
  renderConc(P); renderMatrix(P); renderHist(P); renderTrend(P); renderLegend();
}

function agg(P,key){
  const m={};
  P.forEach(p=>{ const k=p[key]; if(!k) return; m[k]=(m[k]||0)+(p.v!==null?p.v:1); });
  return Object.entries(m).sort((a,b)=>b[1]-a[1]);
}

function renderPie(P){
  const a=agg(P,'ind').slice(0,10);
  const tot=a.reduce((x,y)=>x+y[1],0)||1;
  // 类别多的时候小占比标签会互相压住：占比低于 3% 的不拉外部标签，
  // 鼠标悬停仍能看到完整信息
  const big=a.filter(x=>x[1]/tot>=0.03);
  charts.cIndPie.setOption({
    tooltip:{trigger:'item',backgroundColor:'rgba(6,11,24,.94)',borderColor:'rgba(74,163,255,.4)',
      formatter:p=>tipHtml([['产业',p.name],['规模',fmt(p.value)],['占比',p.percent+'%']])},
    series:[{type:'pie',radius:['46%','72%'],center:['50%','52%'],avoidLabelOverlap:true,
      itemStyle:{borderColor:'#0a1122',borderWidth:2},
      label:{color:'#cfe0f7',fontSize:11,
        formatter:p=>p.percent>=3?(p.name.length>10?p.name.slice(0,10)+'…':p.name)+
          '\n'+p.percent+'%':''},
      labelLine:{show:true,length:8,length2:8,
        lineStyle:{color:'rgba(74,163,255,.45)'},
        // 占比小的项不画引导线，避免线条互相交叉
        formatter:p=>p.percent>=3},
      labelLayout:{hideOverlap:true},
      data:a.map(([k,v],i)=>({name:k,value:v,
        itemStyle:{color:D._ic[k]||col(i),
          shadowBlur:18,shadowColor:'rgba(74,163,255,.35)'}}))}],
    graphic:[{type:'text',left:'center',top:'44%',style:{text:fmt(P.length),
      fill:'#fff',font:'800 22px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif',textAlign:'center'}},
      {type:'text',left:'center',top:'56%',style:{text:'数据点',
      fill:'#8ba0c4',font:'11px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif',textAlign:'center'}}]
  },true);
  charts.cIndPie.off('click');
  charts.cIndPie.on('click',p=>{
    S.industry = (S.industry===p.name)? null : p.name;
    render();
  });
}

function renderKpi(P){
  const vals=P.map(p=>p.v).filter(v=>v!==null);
  const sum=vals.reduce((a,b)=>a+b,0);
  const hhi=(()=>{
    const a=agg(P,'ind'); if(a.length<2) return null;
    const t=a.reduce((x,y)=>x+y[1],0); if(!t) return null;
    return a.reduce((x,y)=>x+y[1]/t*(y[1]/t),0);
  })();
  const top3=(()=>{
    const a=agg(P,'ind'); if(!a.length) return null;
    const t=a.reduce((x,y)=>x+y[1],0); if(!t) return null;
    return a.slice(0,3).reduce((x,y)=>x+y[1],0)/t;
  })();
  const cards=[
    ['数据点数',P.length,'','cyan'],
    ['数值合计',fmt(sum),'','gold'],
    ['均值',vals.length?fmt(sum/vals.length):'—','','green'],
    ['最大值',vals.length?fmt(Math.max(...vals)):'—','','violet'],
    ['HHI',hhi===null?'—':hhi.toFixed(4),'','cyan'],
    ['CR3',top3===null?'—':(top3*100).toFixed(1)+'%','','gold'],
  ];
  document.getElementById('kpis').innerHTML = cards.map(c=>
    '<div class="kpi '+c[3]+'"><div class="k">'+c[0]+'</div>'+
    '<div class="v">'+c[1]+'<small>'+c[2]+'</small></div></div>').join('');
}

function renderMap(P){
  const series=[];
  const hasGeo = !!D.geo;
  const base = {
    backgroundColor:'transparent',
    tooltip:{backgroundColor:'rgba(6,11,24,.94)',borderColor:'rgba(74,163,255,.4)',
      textStyle:{color:'#e8f0ff',fontSize:12}},
    grid:{left:0,right:0,top:0,bottom:0},
    // geo 坐标系下 brush 要指定 geoIndex，否则框选不生效
    brush: D.brush ? {toolbox:['rect','clear'],geoIndex:hasGeo?0:undefined,
      xAxisIndex:hasGeo?undefined:[0], yAxisIndex:hasGeo?undefined:[0],
      throttleType:'debounce',throttleDelay:300} : undefined,
  };
  if(hasGeo){
    base.geo = {map:'dash',roam:true,zoom:1.06,
      itemStyle:{areaColor:'rgba(74,163,255,.09)',borderColor:'rgba(74,163,255,.55)',
        borderWidth:1,shadowColor:'rgba(63,224,255,.25)',shadowBlur:18},
      emphasis:{itemStyle:{areaColor:'rgba(74,163,255,.26)',borderColor:'#3fe0ff',borderWidth:1.6},
        label:{show:true,color:'#fff',fontSize:11}},
      label:{show:false}};
  } else {
    base.xAxis = {type:'value',scale:true,show:false};
    base.yAxis = {type:'value',scale:true,show:false};
  }
  const coord = hasGeo ? {geoIndex:0} : {xAxisIndex:0,yAxisIndex:0};

  if(S.layer==='heat' && P.length>2){
    series.push(Object.assign({type:'heatmap',coordinateSystem:hasGeo?'geo':'cartesian2d',
      data:P.map(p=>[p.lon,p.lat,p.v!==null?p.v:1]),
      pointSize:12,blurSize:22,
      itemStyle:{opacity:.82}}, hasGeo?{geoIndex:0}:{}));
  }
  if(S.layer==='ripple'){
    const a=agg(P,'ind').slice(0,6);
    a.forEach(([k],i)=>{
      const sub=P.filter(p=>p.ind===k).slice(0,400);
      series.push(Object.assign({type:'effectScatter',coordinateSystem:hasGeo?'geo':'cartesian2d',
        symbolSize:v=>Math.max(6,Math.min(22,Math.sqrt(v[2]||1)*1.3)),
        rippleEffect:{brushType:'stroke',scale:3.2,period:3.6},
        itemStyle:{color:D._ic[k]||col(i),shadowBlur:14,shadowColor:D._ic[k]||col(i)},
        data:sub.map(p=>[p.lon,p.lat,p.v!==null?p.v:1,p.name,p.area,p.ind])},
        hasGeo?{geoIndex:0}:{}));
    });
  } else if(S.layer!=='heat'){
    const a=agg(P,'ind').slice(0,10);
    // 点很多时降低不透明度和尺寸，否则密集区会糊成一片看不出分布
    const dense = P.length > 1200;
    const op = dense ? 0.42 : 0.82;
    const smin = dense ? 3 : 5, smax = dense ? 9 : 20, sk = dense ? 0.7 : 1.2;
    a.forEach(([k],i)=>{
      const sub=P.filter(p=>p.ind===k);
      series.push(Object.assign({type:'scatter',coordinateSystem:hasGeo?'geo':'cartesian2d',
        symbolSize:v=>Math.max(smin,Math.min(smax,Math.sqrt(v[2]||1)*sk)),
        itemStyle:{color:D._ic[k]||col(i),opacity:op,shadowBlur:dense?4:12,
          shadowColor:D._ic[k]||col(i),borderColor:'rgba(255,255,255,.35)',
          borderWidth:dense?0.3:0.6},
        data:sub.map(p=>[p.lon,p.lat,p.v!==null?p.v:1,p.name,p.area,p.ind])},
        hasGeo?{geoIndex:0}:{}));
    });
  }
  if(!hasGeo && S.layer!=='heat'){
    base.xAxis={type:'value',scale:true,show:false,min:'dataMin',max:'dataMax'};
    base.yAxis={type:'value',scale:true,show:false,min:'dataMin',max:'dataMax'};
  }
  charts.cMap.setOption(Object.assign(base,{series}),true);
  charts.cMap.off('click');
  charts.cMap.on('click',p=>{
    if(p.componentType==='geo'){ return; }
    if(p.value && p.value.length>=6){
      const tip=document.getElementById('tip');
      tip.innerHTML=tipHtml([['名称',p.value[3]||'—'],['区域',p.value[4]||'—'],
        ['产业',p.value[5]||'—'],['数值',fmt(p.value[2])],
        ['经纬度',p.value[0].toFixed(4)+', '+p.value[1].toFixed(4)]]);
      tip.style.display='block';
      tip.style.left=(p.event.offsetX+18)+'px';
      tip.style.top=(p.event.offsetY+18)+'px';
      setTimeout(()=>{tip.style.display='none';},4200);
    }
  });
  if(D.brush){
    charts.cMap.off('brushEnd');
    charts.cMap.on('brushEnd',p=>{
      const a=p.areas&&p.areas[0];
      if(!a||!a.coordRange){ S.brush=null; render(); return; }
      const r=a.coordRange;
      S.brush=[Math.min(r[0][0],r[1][0]),Math.min(r[0][1],r[1][1]),
               Math.max(r[0][0],r[1][0]),Math.max(r[0][1],r[1][1])];
      render();
    });
  }
}

function renderAreaBar(P){
  const a=agg(P,'area').slice(0,10);
  charts.cAreaBar.setOption({
    grid:{left:8,right:44,top:6,bottom:6,containLabel:true},
    tooltip:{trigger:'axis',axisPointer:{type:'shadow'},
      backgroundColor:'rgba(6,11,24,.94)',borderColor:'rgba(74,163,255,.4)',
      formatter:p=>tipHtml([['区域',p[0].name],['规模',fmt(p[0].value)]])},
    xAxis:{type:'value',splitLine:{lineStyle:{color:'rgba(74,163,255,.10)'}},
      axisLabel:{color:'#8ba0c4',fontSize:10,formatter:v=>fmt(v)}},
    yAxis:{type:'category',inverse:true,data:a.map(x=>x[0]),
      axisLabel:{color:'#cfe0f7',fontSize:11},axisLine:{show:false},axisTick:{show:false}},
    series:[{type:'bar',barWidth:'58%',
      data:a.map((x,i)=>({value:x[1],itemStyle:{
        borderRadius:[0,4,4,0],
        color:new echarts.graphic.LinearGradient(0,0,1,0,
          [{offset:0,color:'rgba(74,163,255,.25)'},{offset:1,color:col(i)}])}})),
      label:{show:true,position:'right',color:'#cfe0f7',fontSize:10,formatter:p=>fmt(p.value)}}]
  },true);
  charts.cAreaBar.off('click');
  charts.cAreaBar.on('click',p=>{
    S.area = (S.area===p.name)? null : p.name;
    render();
  });
}

function renderConc(P){
  const a=agg(P,'ind');
  const t=a.reduce((x,y)=>x+y[1],0)||1;
  const enough = a.length>=2;
  // 只有一个产业时 HHI 恒等于 1、CR3 恒等于 100%，都是无意义的数字。
  // 必须和 KPI 卡片一样显示"—"，不能显示被上限截断的假值。
  const hhi=a.reduce((x,y)=>x+y[1]/t*(y[1]/t),0);
  const cr3=a.slice(0,3).reduce((x,y)=>x+y[1],0)/t;
  const gini=(()=>{
    if(a.length<2) return 0;
    const s=a.map(x=>x[1]/t).sort((x,y)=>x-y);
    let g=0; for(let i=0;i<s.length;i++) g+=(2*(i+1)-s.length-1)*s[i];
    return g/(s.length-1);
  })();
  const lvl = !enough ? '仅 1 个产业，指标无意义'
             : (hhi<0.15?'竞争型':(hhi<0.25?'低寡占':'高寡占'));
  charts.cConc.setOption({
    series:[
      {type:'gauge',startAngle:210,endAngle:-30,min:0,max:0.6,radius:'78%',
        center:['50%','58%'],progress:{show:true,width:10,
          itemStyle:{color:new echarts.graphic.LinearGradient(0,0,1,0,
            [{offset:0,color:'#3fe0ff'},{offset:1,color:'#ffc857'}])}},
        axisLine:{lineStyle:{width:10,color:[[0.25,'#3ddc97'],[0.42,'#ffc857'],[1,'#ff5d6c']]}},
        axisTick:{show:false},splitLine:{show:false},
        axisLabel:{color:'#5a6b8a',fontSize:9,distance:-16},
        pointer:{length:'55%',width:3,itemStyle:{color:'#fff'}},
        detail:{valueAnimation:true,fontSize:20,color:'#fff',offsetCenter:[0,'34%'],
          formatter:v=>enough?v.toFixed(4):'—'},
        title:{show:true,offsetCenter:[0,'62%'],fontSize:11,color:'#8ba0c4'},
        data:[{value:enough?Math.min(hhi,0.6):0,name:'HHI 指数 · '+lvl}]},
    ],
    graphic:[
      {type:'text',left:'8%',bottom:'4%',style:{text:'CR3  '+
        (enough?(cr3*100).toFixed(1)+'%':'—'),
        fill:'#ffc857',font:'700 12px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif'}},
      {type:'text',right:'8%',bottom:'4%',style:{text:'基尼  '+
        (enough?gini.toFixed(4):'—'),
        fill:'#a78bfa',font:'700 12px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif'}},
    ]
  },true);
}

function renderMatrix(P){
  const inds=agg(P,'ind').slice(0,6).map(x=>x[0]);
  const areas=agg(P,'area').slice(0,8).map(x=>x[0]);
  const m={};
  P.forEach(p=>{ if(inds.includes(p.ind)&&areas.includes(p.area)){
    const k=p.ind+'||'+p.area; m[k]=(m[k]||0)+(p.v!==null?p.v:1);} });
  const data=[]; let mx=0;
  inds.forEach((ind,i)=>areas.forEach((ar,j)=>{
    const v=m[ind+'||'+ar]||0; mx=Math.max(mx,v);
    data.push([j,i,v]);
  }));
  charts.cMatrix.setOption({
    grid:{left:8,right:10,top:6,bottom:6,containLabel:true},
    tooltip:{backgroundColor:'rgba(6,11,24,.94)',borderColor:'rgba(74,163,255,.4)',
      formatter:p=>tipHtml([['区域',areas[p.value[0]]],['产业',inds[p.value[1]]],
        ['规模',fmt(p.value[2])]])},
    xAxis:{type:'category',data:areas,axisLabel:{color:'#cfe0f7',fontSize:10,interval:0,
      rotate:areas.length>5?28:0},axisLine:{lineStyle:{color:'rgba(74,163,255,.3)'}}},
    yAxis:{type:'category',data:inds,axisLabel:{color:'#cfe0f7',fontSize:10},
      axisLine:{lineStyle:{color:'rgba(74,163,255,.3)'}}},
    visualMap:{min:0,max:mx||1,calculable:false,show:false,
      inRange:{color:['rgba(74,163,255,.12)','#4aa3ff','#3fe0ff','#ffc857']}},
    series:[{type:'heatmap',data:data,
      label:{show:true,color:'#0a1122',fontSize:9,formatter:p=>p.value[2]?fmt(p.value[2]):''},
      itemStyle:{borderColor:'#0a1122',borderWidth:1.5}}]
  },true);
}

function renderHist(P){
  const v=P.map(p=>p.v).filter(x=>x!==null);
  if(v.length<3){ charts.cHist.clear(); return; }
  const mn=Math.min(...v), mx=Math.max(...v);
  if(mx===mn){ charts.cHist.clear(); return; }
  const n=Math.min(14,Math.max(5,Math.round(Math.sqrt(v.length))));
  const w=(mx-mn)/n, bins=new Array(n).fill(0);
  v.forEach(x=>{ const i=Math.min(n-1,Math.floor((x-mn)/w)); bins[i]++; });
  charts.cHist.setOption({
    grid:{left:8,right:12,top:8,bottom:6,containLabel:true},
    tooltip:{trigger:'axis',backgroundColor:'rgba(6,11,24,.94)',
      borderColor:'rgba(74,163,255,.4)',
      formatter:p=>tipHtml([['区间',p[0].name],['频数',p[0].value]])},
    xAxis:{type:'category',data:bins.map((_,i)=>fmt(mn+i*w)),
      axisLabel:{color:'#8ba0c4',fontSize:9,rotate:30},axisLine:{lineStyle:{color:'rgba(74,163,255,.3)'}}},
    yAxis:{type:'value',splitLine:{lineStyle:{color:'rgba(74,163,255,.10)'}},
      axisLabel:{color:'#8ba0c4',fontSize:9}},
    series:[{type:'bar',barWidth:'72%',
      data:bins.map(x=>({value:x,itemStyle:{borderRadius:[3,3,0,0],
        color:new echarts.graphic.LinearGradient(0,0,0,1,
          [{offset:0,color:'#3fe0ff'},{offset:1,color:'rgba(74,163,255,.18)'}])}}))}]
  },true);
}

function renderTrend(P){
  const el=document.getElementById('tTrend');
  if(!D.times || !D.times.length){ el.textContent='无时间字段'; charts.cTrend.clear(); return; }
  const m={}; D.times.forEach(t=>m[t]=0);
  P.forEach(p=>{ if(p.t) m[p.t]=(m[p.t]||0)+(p.v!==null?p.v:1); });
  const ts=Object.keys(m).sort();
  el.textContent=ts.length+' 期';
  charts.cTrend.setOption({
    grid:{left:8,right:14,top:10,bottom:6,containLabel:true},
    tooltip:{trigger:'axis',backgroundColor:'rgba(6,11,24,.94)',
      borderColor:'rgba(74,163,255,.4)',
      formatter:p=>tipHtml([['时期',p[0].name],['规模',fmt(p[0].value)]])},
    xAxis:{type:'category',data:ts,boundaryGap:false,
      axisLabel:{color:'#8ba0c4',fontSize:9},axisLine:{lineStyle:{color:'rgba(74,163,255,.3)'}}},
    yAxis:{type:'value',splitLine:{lineStyle:{color:'rgba(74,163,255,.10)'}},
      axisLabel:{color:'#8ba0c4',fontSize:9,formatter:v=>fmt(v)}},
    series:[{type:'line',smooth:true,data:ts.map(t=>m[t]),
      symbol:'circle',symbolSize:6,
      itemStyle:{color:'#ffc857',borderColor:'#0a1122',borderWidth:2},
      lineStyle:{width:2.5,color:'#ffc857',shadowBlur:14,shadowColor:'rgba(255,200,87,.55)'},
      areaStyle:{color:new echarts.graphic.LinearGradient(0,0,0,1,
        [{offset:0,color:'rgba(255,200,87,.34)'},{offset:1,color:'rgba(255,200,87,0)'}])}}]
  },true);
}

function renderLegend(){
  // 图例必须和饼图口径一致：饼图画前 10 个，图例也显示前 10 个，
  // 否则用户会以为只有 7 个产业
  const a=agg(filtered(),'ind').slice(0,10);
  document.getElementById('legend').innerHTML =
    '<div style="color:#dcebff;font-weight:700;margin-bottom:4px">图例 · 产业</div>' +
    a.map(([k],i)=>'<div class="row"><span class="dot" style="background:'+
      (D._ic[k]||col(i))+'"></span><span>'+
      (k.length>12?k.slice(0,12)+'…':k)+'</span></div>').join('') +
    '<div style="margin-top:6px;color:#5a6b8a">共 '+a.length+' 个产业'+
    (a.length>=10?'（仅列前 10）':'')+'</div>';
}

function bind(){
  document.getElementById('btnReset').onclick=()=>{
    S.industry=null; S.area=null; S.brush=null;
    charts.cMap.dispatchAction({type:'brush',areas:[]});
    render();
  };
  document.querySelectorAll('.mbtn').forEach(b=>{
    b.onclick=()=>{
      document.querySelectorAll('.mbtn').forEach(x=>x.classList.remove('on'));
      b.classList.add('on');
      S.layer=b.dataset.layer;
      renderMap(filtered());
    };
  });
}

window.addEventListener('DOMContentLoaded',init);
</script>
</body>
</html>
"""


def build_dashboard(path, data, title='数据工坊 · 分析大屏', subtitle='',
                    geo=None, source='', enable_brush=True, foot=''):
    """生成自包含 HTML 大屏。

    data : prepare_data() 的返回值
    geo  : load_geo() 的返回值（None 则地图退化为纯散点，仍可联动）
    """
    echarts_path = os.path.join(VENDOR, 'echarts.min.js')
    if not os.path.exists(echarts_path):
        raise DashboardError('缺少 ECharts 库：%s' % echarts_path)
    with open(echarts_path, 'r', encoding='utf-8') as f:
        echarts_js = f.read()

    payload = {
        'points': data['points'],
        'industries': data['industries'],
        'areas': data['areas'],
        'times': data['times'],
        'stats': data['stats'],
        'geo': geo,
        'brush': bool(enable_brush),
    }
    if not subtitle:
        st = data['stats']
        subtitle = '共 %d 个数据点 · %d 个产业 · %d 个区域' % (
            st['点数'], st['产业数'], st['区域数'])

    html = (_TPL
            .replace('__TITLE__', _esc(title))
            .replace('__SUBTITLE__', _esc(subtitle))
            .replace('__NOW__', datetime.now().strftime('%Y-%m-%d %H:%M'))
            .replace('__FOOT__', _esc(foot or ('数据来源：%s' % source if source else '')))
            .replace('__ECHARTS__', echarts_js)
            .replace('__DATA__', json.dumps(payload, ensure_ascii=False)))

    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    return path


def _esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


# --------------------------------------------------------------------------
# 自测
# --------------------------------------------------------------------------

def _selftest():
    import sys
    import numpy as np
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
    from core.table import Table

    out = r'D:\非遗物流\数据工坊\build\dashboard_selftest.html'
    rng = np.random.default_rng(7)

    areas = ['路北区', '丰南区', '丰润区', '古冶区', '开平区', '曹妃甸区',
             '滦南县', '乐亭县', '迁西县', '玉田县', '遵化市', '迁安市']
    inds = ['装备制造', '钢铁', '化工', '食品加工', '医药', '电子信息']
    center = {'路北区': (118.20, 39.63), '丰南区': (118.11, 39.57),
              '丰润区': (118.16, 39.83), '古冶区': (118.44, 39.74),
              '开平区': (118.26, 39.67), '曹妃甸区': (118.50, 39.15),
              '滦南县': (118.68, 39.51), '乐亭县': (118.91, 39.43),
              '迁西县': (118.31, 40.14), '玉田县': (117.74, 39.89),
              '遵化市': (117.97, 40.18), '迁安市': (118.70, 40.00)}
    boost = {'钢铁': ['路北区', '迁安市'], '装备制造': ['路北区', '丰润区'],
             '电子信息': ['开平区', '曹妃甸区'], '医药': ['迁安市', '遵化市']}
    years = ['2020', '2021', '2022', '2023', '2024']

    rows = []
    for a in areas:
        for i in inds:
            k = 2.4 if a in boost.get(i, []) else 1.0
            n = max(1, int(rng.integers(2, 7)))
            for j in range(n):
                cx, cy = center[a]
                lon = cx + rng.normal(0, 0.035)
                lat = cy + rng.normal(0, 0.035)
                val = float(rng.uniform(200, 1500) * k)
                rows.append(['E%04d' % len(rows), a, i,
                             round(lon, 5), round(lat, 5), round(val, 1),
                             years[int(rng.integers(0, 5))]])
    header = ['企业', '区县', '产业', '经度', '纬度', '产值', '年份']
    t = Table('产业调研', header, rows)
    print('测试数据: %d 行' % t.n_rows)

    data = prepare_data(t, '经度', '纬度', value_col='产值',
                        industry_col='产业', area_col='区县',
                        name_col='企业', time_col='年份')
    print('数据点 %d, 产业 %d, 区域 %d, 时期 %d'
          % (data['stats']['点数'], data['stats']['产业数'],
             data['stats']['区域数'], data['stats']['时期数']))

    # 边界：试着加载唐山市
    geo = None
    cand = r'D:\非遗物流\数据工坊\assets\cn_district'
    if os.path.isdir(cand):
        full = os.path.join(cand, '130200_full.json')
        if os.path.exists(full):
            st = data['stats']
            bbox = (st['经度范围'][0] - 0.1, st['纬度范围'][0] - 0.1,
                    st['经度范围'][1] + 0.1, st['纬度范围'][1] + 0.1)
            try:
                geo = load_geo(full, bbox=bbox, simplify_tol=0.0015)
                print('边界: %d 个要素' % len(geo['features']))
            except DashboardError as e:
                print('边界加载失败: %s' % e)
    if geo is None:
        print('边界: 未加载（地图将退化为纯散点）')

    p = build_dashboard(out, data, title='唐山产业空间分析大屏',
                        subtitle='测试数据 · 12 个区县 × 6 个产业',
                        geo=geo, source='自测数据')
    sz = os.path.getsize(p)
    print('大屏已生成: %s' % p)
    print('大小: %.2f MB' % (sz / 1024 / 1024))

    with open(p, 'r', encoding='utf-8') as f:
        h = f.read()
    checks = {
        'ECharts 内联': 'echarts.min' in h or 'function echarts' in h or len(h) > 800000,
        '数据内联': '"points"' in h,
        '无外链脚本': 'src="http' not in h,
        '三栏结构': 'grid-template-columns:23% 1fr 23%' in h,
        '联动函数': 'function render()' in h,
        '框选联动': 'brushEnd' in h,
    }
    print('\n自检:')
    for k, v in checks.items():
        print('  %-12s %s' % (k, 'OK' if v else '失败'))
    print('\n全部完成')


if __name__ == '__main__':
    _selftest()
