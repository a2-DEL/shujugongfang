# -*- coding: utf-8 -*-
"""
geocode.py —— 离线地理编码内核

能力：
  · 省 / 地市 / 区县三级离线地址库（3713 个要素，全部带中心坐标）
  · 正向地理编码：地址 → 经纬度（层级下钻 + 最长匹配 + 别名表 + 置信度）
  · 逆向地理编码：经纬度 → 省市区（点落面，需懒加载边界）
  · 坐标体系互转：WGS84 ↔ GCJ-02 ↔ BD-09 ↔ CGCS2000
  · 批量编码：Table 的地址列 → 追加省/市/区/经度/纬度/置信度/状态七列
  · 失败清单 + 人工校正本地缓存

数据来源：阿里云 DataV.GeoAtlas 公开行政区划数据（https://datav.aliyun.com/portal/school/atlas/area_selector）
坐标系：GCJ-02（高德源）。软件内所有对外输出的坐标默认转成 WGS84。

能力边界（写死，不允许文案越界）：
  · 这是规则匹配，不是语义理解。识别不出就是识别不出，一律进失败清单。
  · 精度到区县级。门牌级需要联网地图服务，本模块不提供。
  · 逆地理编码精度受边界数据精度限制（约 100 米级）。
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field, asdict
from collections import defaultdict

# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))          # 数据工坊 根（仅源码布局）
# 打包后 _HERE 是 _MEIPASS/core，往上退会跑出程序目录，所以统一走 paths
try:
    from .paths import asset_dir, asset_path
except ImportError:                                       # 直接跑单文件时
    from paths import asset_dir, asset_path               # type: ignore

ASSETS = asset_dir()
INDEX_PATH = asset_path('geocode_index.json')
CACHE_PATH = asset_path('geocode_manual.json')

SOURCE_NOTE = ('行政区划数据来源：阿里云 DataV.GeoAtlas 公开数据（https://datav.aliyun.com/portal/school/atlas/area_selector），'
               '坐标系 GCJ-02，已转换为 WGS84 输出。')

# --------------------------------------------------------------------------
# 坐标体系互转（纯 Python，无依赖）
# --------------------------------------------------------------------------

_PI = math.pi
_A = 6378245.0            # 克拉索夫斯基椭球长半轴（GCJ-02 加密算法使用）
_EE = 0.00669342162296594323


def _transform_lat(x, y):
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * _PI) + 320.0 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x, y):
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return ret


def _out_of_china(lat, lon):
    return not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271)


def wgs84_to_gcj02(lat, lon):
    """WGS84 → GCJ-02。"""
    if _out_of_china(lat, lon):
        return lat, lon
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * _PI
    magic = math.sin(radlat)
    magic = 1 - _EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1 - _EE)) / (magic * sqrtmagic) * _PI)
    dlon = (dlon * 180.0) / (_A / sqrtmagic * math.cos(radlat) * _PI)
    return lat + dlat, lon + dlon


def gcj02_to_wgs84(lat, lon, iterations=4):
    """GCJ-02 → WGS84。迭代反解，4 次迭代精度约 1e-9 度。"""
    if _out_of_china(lat, lon):
        return lat, lon
    wlat, wlon = lat, lon
    for _ in range(iterations):
        glat, glon = wgs84_to_gcj02(wlat, wlon)
        wlat += lat - glat
        wlon += lon - glon
    return wlat, wlon


def gcj02_to_bd09(lat, lon):
    """GCJ-02 → BD-09（百度坐标）。

    百度官方公式的经度常量为 +0.0065、纬度为 +0.006；早前这里经度误写成
    +0.006，导致 BD→GCJ 反算（减 0.0065）无法闭合，往返固定偏 0.0005 度
    （约 50 米）。两个常量必须严格对应。
    """
    z = math.sqrt(lon * lon + lat * lat) + 0.00002 * math.sin(lat * _PI * 3000.0 / 180.0)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * _PI * 3000.0 / 180.0)
    return z * math.sin(theta) + 0.006, z * math.cos(theta) + 0.0065


def bd09_to_gcj02(lat, lon):
    """BD-09 → GCJ-02。"""
    x = lon - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * _PI * 3000.0 / 180.0)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * _PI * 3000.0 / 180.0)
    return z * math.sin(theta), z * math.cos(theta)


def wgs84_to_bd09(lat, lon):
    glat, glon = wgs84_to_gcj02(lat, lon)
    return gcj02_to_bd09(glat, glon)


def bd09_to_wgs84(lat, lon):
    glat, glon = bd09_to_gcj02(lat, lon)
    return gcj02_to_wgs84(glat, glon)


def convert(lat, lon, src, dst):
    """通用转换入口。

    src / dst 取值：'WGS84' | 'GCJ02' | 'BD09'
    CGCS2000 与 WGS84 差异在厘米级，本模块视为同一体系。
    """
    src = (src or 'WGS84').upper().replace('-', '').replace(' ', '')
    dst = (dst or 'WGS84').upper().replace('-', '').replace(' ', '')
    if src == 'CGCS2000':
        src = 'WGS84'
    if dst == 'CGCS2000':
        dst = 'WGS84'
    if src == dst:
        return lat, lon
    chain = {
        ('WGS84', 'GCJ02'): lambda a, b: wgs84_to_gcj02(a, b),
        ('GCJ02', 'WGS84'): lambda a, b: gcj02_to_wgs84(a, b),
        ('GCJ02', 'BD09'): lambda a, b: gcj02_to_bd09(a, b),
        ('BD09', 'GCJ02'): lambda a, b: bd09_to_gcj02(a, b),
        ('WGS84', 'BD09'): lambda a, b: wgs84_to_bd09(a, b),
        ('BD09', 'WGS84'): lambda a, b: bd09_to_wgs84(a, b),
    }
    fn = chain.get((src, dst))
    if fn is None:
        raise ValueError('不支持的坐标转换：%s -> %s' % (src, dst))
    return fn(lat, lon)


CRS_LABELS = {
    'WGS84': 'WGS84（GPS 原始坐标，EPSG:4326）',
    'GCJ02': 'GCJ-02（国测局加密坐标，高德/腾讯）',
    'BD09': 'BD-09（百度加密坐标）',
    'CGCS2000': 'CGCS2000（国家大地坐标系，EPSG:4490，与 WGS84 差异厘米级）',
}


# --------------------------------------------------------------------------
# 地址标准化
# --------------------------------------------------------------------------

_PUNCT = re.compile(r'[\s　,，。．;；:：、·\-—_/\\|\(\)（）\[\]【】"\'“”‘’<>《》]+')
_FULLWIDTH = {
    '０': '0', '１': '1', '２': '2', '３': '3', '４': '4',
    '５': '5', '６': '6', '７': '7', '８': '8', '９': '9',
}


def normalize_address(text):
    """地址标准化：全角转半角、去标点空白、统一后缀。"""
    if text is None:
        return ''
    s = str(text).strip()
    for k, v in _FULLWIDTH.items():
        s = s.replace(k, v)
    s = _PUNCT.sub('', s)
    return s


# 省级别名表：简称 / 旧称 → 标准全称
PROVINCE_ALIAS = {
    '北京': '北京市', '京': '北京市', '天津': '天津市', '津': '天津市',
    '上海': '上海市', '沪': '上海市', '重庆': '重庆市', '渝': '重庆市',
    '河北': '河北省', '冀': '河北省', '山西': '山西省', '晋': '山西省',
    '内蒙古': '内蒙古自治区', '内蒙': '内蒙古自治区',
    '辽宁': '辽宁省', '辽': '辽宁省', '吉林': '吉林省', '吉': '吉林省',
    '黑龙江': '黑龙江省', '黑': '黑龙江省',
    '江苏': '江苏省', '苏': '江苏省', '浙江': '浙江省', '浙': '浙江省',
    '安徽': '安徽省', '皖': '安徽省', '福建': '福建省', '闽': '福建省',
    '江西': '江西省', '赣': '江西省', '山东': '山东省', '鲁': '山东省',
    '河南': '河南省', '豫': '河南省', '湖北': '湖北省', '鄂': '湖北省',
    '湖南': '湖南省', '湘': '湖南省', '广东': '广东省', '粤': '广东省',
    '广西': '广西壮族自治区', '桂': '广西壮族自治区',
    '海南': '海南省', '琼': '海南省', '四川': '四川省', '川': '四川省', '蜀': '四川省',
    '贵州': '贵州省', '黔': '贵州省', '云南': '云南省', '滇': '云南省', '云': '云南省',
    '西藏': '西藏自治区', '藏': '西藏自治区',
    '陕西': '陕西省', '陕': '陕西省', '秦': '陕西省',
    '甘肃': '甘肃省', '甘': '甘肃省', '陇': '甘肃省',
    '青海': '青海省', '青': '青海省',
    '宁夏': '宁夏回族自治区', '宁': '宁夏回族自治区',
    '新疆': '新疆维吾尔自治区', '新': '新疆维吾尔自治区',
    '台湾': '台湾省', '台': '台湾省',
    '香港': '香港特别行政区', '港': '香港特别行政区',
    '澳门': '澳门特别行政区', '澳': '澳门特别行政区',
}

# 单字简称容易误伤，只在地址开头出现时才采用
_PROVINCE_SINGLE = {'京', '津', '沪', '渝', '冀', '晋', '辽', '吉', '黑', '苏', '浙',
                    '皖', '闽', '赣', '鲁', '豫', '鄂', '湘', '粤', '桂', '琼', '川',
                    '蜀', '黔', '滇', '藏', '陕', '秦', '甘', '陇', '青', '宁', '新', '台', '港', '澳'}

_CITY_SUFFIX = ('市', '地区', '自治州', '盟', '州')
_DISTRICT_SUFFIX = ('区', '县', '自治县', '旗', '自治旗', '县级市', '特区', '林区', '新区')

_ALL_SUFFIX = tuple(sorted(set(_CITY_SUFFIX + _DISTRICT_SUFFIX), key=len, reverse=True))


def _strip_suffix(name, suffixes):
    for s in sorted(suffixes, key=len, reverse=True):
        if name.endswith(s) and len(name) > len(s):
            return name[:-len(s)]
    return name


def _own_suffix(name):
    """要素全名自身的行政后缀，没有则返回空串。"""
    for suf in _ALL_SUFFIX:
        if name.endswith(suf) and len(name) > len(suf):
            return suf
    return ''


def _short_conflict(name, short, s):
    """短名在地址里后面紧跟的后缀，是否与要素全名的后缀冲突。

    地址写"朝阳区"就不该配到"朝阳县"：短名"朝阳"后面跟的是"区"，
    而要素全名后缀是"县"，二者不一致，判定为冲突。
    地址里根本没写后缀时（只写"朝阳"），不视为冲突。
    """
    pos = s.find(short)
    if pos < 0:
        return True
    tail = s[pos + len(short):]
    got = ''
    for suf in _ALL_SUFFIX:
        if tail.startswith(suf):
            got = suf
            break
    if not got:
        return False
    own = _own_suffix(name)
    if not own:
        return False
    return got != own


# --------------------------------------------------------------------------
# 结果结构
# --------------------------------------------------------------------------

@dataclass
class GeoResult:
    """单条地理编码结果。"""

    raw: str = ''                    # 原始地址
    level: str = 'none'              # province / city / district / none
    province: str = ''
    city: str = ''
    district: str = ''
    adcode: str = ''
    lon: float = 0.0                 # WGS84 经度
    lat: float = 0.0                 # WGS84 纬度
    confidence: float = 0.0          # 0~1
    status: str = 'fail'             # ok / partial / fail / manual
    reason: str = ''                 # 失败或降级原因
    candidates: list = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


# --------------------------------------------------------------------------
# 索引
# --------------------------------------------------------------------------

class GeoIndex:
    """省/市/区县三级离线索引。"""

    def __init__(self):
        self.provinces = {}      # adcode -> item
        self.cities = {}         # adcode -> item
        self.districts = {}      # adcode -> item
        self.city_by_prov = defaultdict(list)      # 省 adcode -> [市 item]
        self.dist_by_city = defaultdict(list)      # 市 adcode -> [区县 item]
        self.dist_by_prov = defaultdict(list)      # 省 adcode -> [直辖市区县 item]
        self.name_to_prov = defaultdict(list)      # 名称/别名 -> [省 item]
        self.name_to_city = defaultdict(list)      # 名称/别名 -> [市 item]
        self.name_to_dist = defaultdict(list)      # 名称/别名 -> [区县 item]
        self._manual = {}
        self._boundary_cache = {}
        self.meta = {}

    # ---- 构建 ----

    def build(self, assets=None):
        """从 assets 目录的原始 GeoJSON 构建索引。"""
        assets = assets or ASSETS
        for it in self._read_features(os.path.join(assets, 'cn_province.json')):
            if it['level'] == 'province':
                self._add_province(it)

        # 省下的地市 + 市下的区县（直辖市的区县直接挂在省下）
        dist_dir = os.path.join(assets, 'cn_district')
        if os.path.isdir(dist_dir):
            for fn in sorted(os.listdir(dist_dir)):
                if not fn.endswith('.json'):
                    continue
                for it in self._read_features(os.path.join(dist_dir, fn)):
                    if it['level'] == 'city':
                        self._add_city(it)
                    elif it['level'] == 'district':
                        self._add_district(it)
        return self

    @staticmethod
    def _parse_parent(v):
        """DataV 的 parent 可能是 dict({'adcode': 130000}) / str / int。"""
        if isinstance(v, dict):
            return str(v.get('adcode') or '').strip()
        return str(v or '').strip()

    @staticmethod
    def _read_features(path):
        if not os.path.isfile(path):
            return []
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return []
        out = []
        for feat in data.get('features', []):
            p = feat.get('properties') or {}
            center = p.get('center') or p.get('centroid')
            if not center or len(center) < 2:
                continue
            out.append({
                'name': str(p.get('name') or '').strip(),
                'adcode': str(p.get('adcode') or '').strip(),
                'level': str(p.get('level') or '').strip(),
                'parent': GeoIndex._parse_parent(p.get('parent')),
                'center': [float(center[0]), float(center[1])],
            })
        return out

    def _add_province(self, it):
        if not it['name'] or not it['adcode']:
            return
        self.provinces[it['adcode']] = it
        self._register(self.name_to_prov, it['name'], it)
        alias = PROVINCE_ALIAS.get(it['name'])
        if alias:
            self._register(self.name_to_prov, alias, it)
        short = _strip_suffix(it['name'], ('省', '市', '自治区', '特别行政区', '维吾尔自治区', '壮族自治区', '回族自治区'))
        if short and short != it['name']:
            self._register(self.name_to_prov, short, it)

    def _add_city(self, it, prov_code=None):
        if not it['name'] or not it['adcode']:
            return
        if prov_code:
            it['parent'] = prov_code
        self.cities[it['adcode']] = it
        self.city_by_prov[it['parent']].append(it)
        self._register(self.name_to_city, it['name'], it)
        short = _strip_suffix(it['name'], _CITY_SUFFIX)
        if short and short != it['name'] and len(short) >= 2:
            self._register(self.name_to_city, short, it)

    def _add_district(self, it, city_code=None):
        if not it['name'] or not it['adcode']:
            return
        if city_code:
            it['parent'] = city_code
        self.districts[it['adcode']] = it
        # parent 指向省 = 直辖市 / 省直辖县级；指向市 = 普通区县
        if it['parent'] in self.provinces:
            self.dist_by_prov[it['parent']].append(it)
        else:
            self.dist_by_city[it['parent']].append(it)
        self._register(self.name_to_dist, it['name'], it)
        short = _strip_suffix(it['name'], _DISTRICT_SUFFIX)
        if short and short != it['name'] and len(short) >= 2:
            self._register(self.name_to_dist, short, it)

    @staticmethod
    def _register(table, name, item):
        if not name:
            return
        if item not in table[name]:
            table[name].append(item)

    def _all_dists_of_prov(self, prov_adcode):
        """该省下辖的全部区县（省直辖 + 所有地市下辖）。

        地址省略地市时必须用它兜底，否则"贵州省台江县"会因为
        台江县的 parent 是黔东南州、而地址里没写黔东南州而匹配失败。
        结果按 adcode 缓存，避免批量编码时重复拼装。
        """
        cache = getattr(self, '_prov_dist_cache', None)
        if cache is None:
            cache = self._prov_dist_cache = {}
        if prov_adcode in cache:
            return cache[prov_adcode]
        out = list(self.dist_by_prov.get(prov_adcode, []))
        for c in self.city_by_prov.get(prov_adcode, []):
            out.extend(self.dist_by_city.get(c['adcode'], []))
        cache[prov_adcode] = out
        return out

    # ---- 存取 ----

    def save(self, path=None):
        """存成紧凑 JSON（短键名，约 0.5 MB）。"""
        path = path or INDEX_PATH
        data = {
            'meta': {
                'source': SOURCE_NOTE,
                'crs': 'GCJ-02',
                'output_crs': 'WGS84',
                'counts': {'province': len(self.provinces), 'city': len(self.cities),
                           'district': len(self.districts)},
            },
            'p': [[i['name'], i['adcode'], i['center'], i.get('parent', '')] for i in self.provinces.values()],
            'c': [[i['name'], i['adcode'], i['center'], i.get('parent', '')] for i in self.cities.values()],
            'd': [[i['name'], i['adcode'], i['center'], i.get('parent', '')] for i in self.districts.values()],
        }
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        return path

    @classmethod
    def load(cls, path=None):
        """从紧凑 JSON 加载（比 build 快一个数量级）。"""
        path = path or INDEX_PATH
        idx = cls()
        if not os.path.isfile(path):
            return idx.build()
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        idx.meta = data.get('meta', {})
        for name, adcode, center, parent in data.get('p', []):
            idx._add_province({'name': name, 'adcode': adcode, 'center': center,
                               'parent': parent, 'level': 'province'})
        for name, adcode, center, parent in data.get('c', []):
            idx._add_city({'name': name, 'adcode': adcode, 'center': center,
                           'parent': parent, 'level': 'city'}, parent)
        for name, adcode, center, parent in data.get('d', []):
            idx._add_district({'name': name, 'adcode': adcode, 'center': center,
                               'parent': parent, 'level': 'district'}, parent)
        return idx

    # ---- 人工校正缓存 ----

    def load_manual(self, path=None):
        path = path or CACHE_PATH
        if os.path.isfile(path):
            try:
                with open(path, encoding='utf-8') as f:
                    self._manual = json.load(f) or {}
            except Exception:
                self._manual = {}
        return self._manual

    def save_manual(self, path=None):
        path = path or CACHE_PATH
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(self._manual, f, ensure_ascii=False, indent=1)
        return path

    def set_manual(self, address, lon, lat, level='district', note=''):
        """人工校正：写入本地缓存，下次同地址直接命中。"""
        key = normalize_address(address)
        if not key:
            return False
        self._manual[key] = {'lon': float(lon), 'lat': float(lat),
                             'level': level, 'note': note}
        return True

    def remove_manual(self, address):
        key = normalize_address(address)
        return self._manual.pop(key, None) is not None

    # ---- 正向地理编码 ----

    def geocode(self, address):
        """地址 → 经纬度（WGS84）。"""
        raw = '' if address is None else str(address)
        res = GeoResult(raw=raw)
        s = normalize_address(raw)
        if not s:
            res.reason = '地址为空'
            return res

        # 0) 人工校正缓存
        man = self._manual.get(s)
        if man:
            res.level = man.get('level', 'district')
            res.lon, res.lat = float(man['lon']), float(man['lat'])
            res.confidence = 1.0
            res.status = 'manual'
            res.reason = '人工校正缓存'
            self._fill_names(res)
            return res

        # 1) 层级下钻：省 → 市 → 区县
        prov, prov_cands = self._match(self.name_to_prov, s)
        city = None
        city_cands = []
        dist = None
        dist_cands = []
        rename_hints = []     # 短名因后缀冲突被跳过的要素（疑似已改名）

        if prov is not None:
            cands = self.city_by_prov.get(prov['adcode'], [])
            city = self._match_in(cands, s) if cands else None
            if city is not None:
                dist = self._match_in(self.dist_by_city.get(city['adcode'], []), s,
                                      rename_hints)
                if dist is None:
                    # 地址写了市但没写区县（或区县名被市名遮蔽）：
                    # 退到全省范围找区县，避免漏掉"市+跨区"这类写法
                    dist = self._match_in(self._all_dists_of_prov(prov['adcode']), s,
                                          rename_hints)
            else:
                # 市级没命中，有两种情况：
                #   a) 直辖市 / 省直辖县级行政区 —— 区县直接挂在省下
                #   b) 地址省略了地市（如"贵州省台江县"，没写黔东南州）
                # 先查省直辖区县，再查该省所有市下辖的区县。
                dist = self._match_in(self.dist_by_prov.get(prov['adcode'], []), s,
                                      rename_hints)
                if dist is None:
                    dist = self._match_in(self._all_dists_of_prov(prov['adcode']), s,
                                          rename_hints)
                if dist is not None and not dist.get('parent') in self.provinces:
                    # 反推所属地市，保证结果里"市"这一列不空
                    city = self.cities.get(dist.get('parent', ''))
        else:
            # 地址里没写省：先全局找地市
            city, city_cands = self._match(self.name_to_city, s)
            if city is not None:
                prov = self.provinces.get(city.get('parent', ''))
                dist = self._match_in(self.dist_by_city.get(city['adcode'], []), s)
            else:
                # 再全局找区县（如只写"海淀区"）
                dist, dist_cands = self._match(self.name_to_dist, s)
                if dist is not None:
                    p = dist.get('parent', '')
                    city = self.cities.get(p)
                    if city is not None:
                        prov = self.provinces.get(city.get('parent', ''))
                    else:
                        prov = self.provinces.get(p)

        # 2) 组装结果，按最细层级输出
        if dist is not None:
            res.level = 'district'
            res.district = dist['name']
            res.adcode = dist['adcode']
            res.city = city['name'] if city else ''
            res.province = prov['name'] if prov else ''
            res.lon, res.lat = self._to_wgs(dist['center'])
            if prov is not None and len(dist_cands) <= 1:
                res.confidence = 1.0
                res.status = 'ok'
            elif len(dist_cands) > 1:
                # 无上级约束下命中重名区县：不能装作确定
                res.confidence = 0.5
                res.status = 'partial'
                res.reason = '该名称全国有 %d 个同名行政区，缺少上级信息无法唯一确定' % len(dist_cands)
                res.candidates = ['%s%s' % (
                    (self.provinces.get(c.get('parent', '')) or {}).get('name', ''), c['name'])
                    for c in dist_cands[:8]]
            else:
                res.confidence = 0.85
                res.status = 'partial'
                res.reason = '识别到区县，但缺少上级省市'
            return res

        if city is not None:
            res.level = 'city'
            res.city = city['name']
            res.adcode = city['adcode']
            res.province = prov['name'] if prov else ''
            res.lon, res.lat = self._to_wgs(city['center'])
            if len(city_cands) > 1:
                res.confidence = 0.55
                res.status = 'partial'
                res.reason = '该地市名称全国有 %d 个同名，缺少上级信息无法唯一确定' % len(city_cands)
                res.candidates = [c['name'] for c in city_cands[:8]]
            else:
                res.confidence = 0.8 if prov else 0.7
                res.status = 'partial'
                res.reason = '识别到地市，未识别到区县'
            return res

        if prov is not None:
            res.level = 'province'
            res.province = prov['name']
            res.adcode = prov['adcode']
            res.lon, res.lat = self._to_wgs(prov['center'])
            res.confidence = 0.6
            res.status = 'partial'
            res.reason = '仅识别到省级'
            if rename_hints:
                # 库里没有该区县，但存在只差后缀的同名要素 —— 多半是撤县设区/改名
                names = '、'.join(sorted(set(h['name'] for h in rename_hints))[:5])
                res.reason = ('仅识别到省级。地址里的区县名与库内 %s 只差后缀，'
                              '可能是行政区划已改名或撤销，请核对后用人工校正。' % names)
                res.candidates = [h['name'] for h in rename_hints[:8]]
            return res

        res.reason = '未识别到省/市/区名称'
        return res

    def _fill_names(self, res):
        """人工校正结果补全省市区名称。"""
        best = None
        best_d = 1e9
        for it in list(self.provinces.values()) + list(self.cities.values()) + list(self.districts.values()):
            d = (it['center'][0] - res.lon) ** 2 + (it['center'][1] - res.lat) ** 2
            if d < best_d:
                best_d, best = d, it
        if best is None:
            return
        if best['level'] == 'province':
            res.province = best['name']
        elif best['level'] == 'city':
            res.city = best['name']
            res.province = (self.provinces.get(best.get('parent', '')) or {}).get('name', '')
        else:
            res.district = best['name']
            res.city = (self.cities.get(best.get('parent', '')) or {}).get('name', '')
            prov = self.cities.get(best.get('parent', '')) or {}
            res.province = (self.provinces.get(prov.get('parent', '')) or {}).get('name', '')

    @staticmethod
    def _to_wgs(center):
        lon, lat = float(center[0]), float(center[1])
        glat, glon = gcj02_to_wgs84(lat, lon)
        return round(glon, 6), round(glat, 6)

    def _match(self, table, s):
        """在名称表里匹配，返回 (最优要素, 全部候选要素列表)。

        规则：最长名称优先；单字简称只在地址开头时才采用。
        调用方需根据候选数判断是否重名、是否要降置信度。
        """
        hits = []
        for name, items in table.items():
            if not name:
                continue
            if len(name) == 1 and name in _PROVINCE_SINGLE:
                if not s.startswith(name):
                    continue
            if name not in s:
                continue
            # 过滤掉后缀冲突的候选（"朝阳区"不该配到"朝阳县"）
            valid = []
            for it in items:
                if name == it['name'] or not _short_conflict(it['name'], name, s):
                    valid.append(it)
            if valid:
                hits.append((len(name), name, valid))
        if not hits:
            return None, []
        hits.sort(key=lambda x: -x[0])
        top_len = hits[0][0]
        merged = []
        for ln, _nm, items in hits:
            if ln != top_len:
                continue
            for it in items:
                if it not in merged:
                    merged.append(it)
        if not merged:
            return None, []
        return merged[0], merged

    @staticmethod
    def _match_in(items, s, hints=None):
        """在给定要素集合内匹配。

        两轮策略（避免短名误伤）：
          第一轮只用完整名称，最长优先；
          第一轮全无命中时，才用去后缀的短名。
        例：地址"新疆乌鲁木齐市天山区"里，"天山区"完整命中，
            不会被"乌鲁木齐县"的短名"乌鲁木齐"抢走。

        hints : 可选列表。短名因后缀冲突被跳过的要素会追加进来，
                供上层给出"疑似已改名"的提示（例如"田阳县"→"田阳区"）。
        """
        best, best_len = None, 0
        for it in items:
            name = it['name']
            if name and name in s and len(name) > best_len:
                best_len, best = len(name), it
        if best is not None:
            return best

        for it in items:
            name = it['name']
            short = _strip_suffix(name, _CITY_SUFFIX + _DISTRICT_SUFFIX)
            if not short or len(short) < 2 or short == name:
                continue
            if short not in s:
                continue
            if _short_conflict(name, short, s):
                if hints is not None and it not in hints:
                    hints.append(it)
                continue
            if len(short) > best_len:
                best_len, best = len(short), it
        return best

    # ---- 逆向地理编码 ----

    def reverse(self, lon, lat, assets=None, crs='WGS84'):
        """经纬度 → 省市区（点落面）。边界数据懒加载。

        crs：输入坐标的体系，默认 WGS84。
        """
        assets = assets or ASSETS
        if crs and crs.upper().replace('-', '') not in ('WGS84', 'CGCS2000'):
            lat2, lon2 = convert(lat, lon, crs, 'GCJ02')
            lon, lat = lon2, lat2

        try:
            from shapely.geometry import Point, shape
        except Exception:
            return {'ok': False, 'reason': '缺少 shapely，无法做点落面'}

        pt = Point(lon, lat)
        layers = [('district', os.path.join(assets, 'cn_district')),
                  ('city', os.path.join(assets, 'cn_city.json')),
                  ('province', os.path.join(assets, 'cn_province.json'))]

        for level, path in layers:
            for it in self._iter_with_geometry(path, level):
                geom = it.get('geom')
                if geom is None:
                    continue
                b = it.get('bounds')
                # 先用外接框粗筛，落在框外的直接跳过，省掉绝大部分 contains 计算
                if b and (lon < b[0] or lon > b[2] or lat < b[1] or lat > b[3]):
                    continue
                try:
                    if geom.contains(pt):
                        return self._hit(it, lon, lat)
                except Exception:
                    continue
        return {'ok': False, 'reason': '未落入任何行政区边界', 'lon': lon, 'lat': lat}

    def _hit(self, it, lon, lat):
        """命中一个要素后，按 adcode 判定层级并补齐省/市/区县三级。"""
        ad = str(it.get('adcode') or '')
        name = it.get('name') or ''
        province = it.get('province') or ''
        city = it.get('city') or ''
        district = it.get('district') or ''

        # adcode 规律：省 xxxx00，市 xxxx00（后两位 00），区县 6 位非 00
        tail2 = ad[4:6] if len(ad) == 6 else ''
        tail4 = ad[2:6] if len(ad) == 6 else ''

        def _pname(code):
            return (self.provinces.get(code) or {}).get('name', '')

        def _cname(code):
            return (self.cities.get(code) or {}).get('name', '')

        if tail4 == '0000':
            province = province or name
            city, district = '', ''
            level = 'province'
        elif tail2 == '00':
            city = city or name
            province = province or _pname(ad[:2] + '0000')
            district = ''
            level = 'city'
        else:
            district = district or name
            # 父级：先看索引里的 parent，再按 adcode 前缀推
            parent = (self.districts.get(ad) or {}).get('parent', '')
            if parent in self.cities:
                city = city or self.cities[parent]['name']
                province = province or _pname(
                    (self.cities[parent] or {}).get('parent', ''))
            elif parent in self.provinces:
                province = province or self.provinces[parent]['name']
            if not province:
                province = _pname(ad[:2] + '0000')
            if not city:
                city = _cname(ad[:4] + '00')
            level = 'district'

        return {'ok': True, 'level': level, 'name': name, 'adcode': ad,
                'province': province, 'city': city, 'district': district,
                'lon': lon, 'lat': lat}

    def _iter_with_geometry(self, path, level):
        """遍历带几何的要素。目录则遍历目录下所有 json。

        首次调用会读盘并解析几何，结果按 (路径, 层级) 缓存在内存里；
        否则每做一次点落面都要重新解析 300 多个 json，几百个点就会卡很久。
        """
        key = (path, level)
        cache = getattr(self, '_geom_cache', None)
        if cache is None:
            cache = self._geom_cache = {}
        if key in cache:
            for it in cache[key]:
                yield it
            return

        files = []
        if os.path.isdir(path):
            files = [os.path.join(path, f) for f in sorted(os.listdir(path)) if f.endswith('.json')]
        elif os.path.isfile(path):
            files = [path]
        items = []
        for fp in files:
            try:
                with open(fp, encoding='utf-8') as f:
                    data = json.load(f)
            except Exception:
                continue
            for feat in data.get('features', []):
                p = feat.get('properties') or {}
                g = feat.get('geometry')
                if not g:
                    continue
                try:
                    from shapely.geometry import shape
                    geom = shape(g)
                except Exception:
                    continue
                item = {'name': str(p.get('name') or ''), 'adcode': str(p.get('adcode') or ''),
                        'geom': geom, 'level': str(p.get('level') or level)}
                try:
                    item['bounds'] = geom.bounds      # (minx, miny, maxx, maxy)
                except Exception:
                    item['bounds'] = None
                # 资产里 parent 是 {"adcode": 110000} 这种嵌套对象，早期代码直接
                # str() 后拿去查索引，永远查不到，导致逆编码省市全空。
                raw_parent = p.get('parent')
                if isinstance(raw_parent, dict):
                    raw_parent = raw_parent.get('adcode')
                parent_code = str(raw_parent or '')
                if level == 'district':
                    c = self.cities.get(parent_code) or {}
                    item['city'] = c.get('name', '')
                    item['province'] = (self.provinces.get(c.get('parent', '')) or {}).get('name', '')
                elif level == 'city':
                    item['province'] = (self.provinces.get(parent_code) or {}).get('name', '')
                items.append(item)

        cache[key] = items
        for it in items:
            yield it


# --------------------------------------------------------------------------
# 批量编码
# --------------------------------------------------------------------------

_INDEX = None


def get_index(rebuild=False):
    """全局单例。首次调用加载，之后复用。"""
    global _INDEX
    if _INDEX is None or rebuild:
        _INDEX = GeoIndex.load()
        _INDEX.load_manual()
    return _INDEX


def geocode_table(table, addr_col, prefix='地理',
                  index=None, on_progress=None, out_crs='WGS84'):
    """对 Table 的地址列做批量地理编码，返回 (新表, 统计)。

    追加七列：省 / 市 / 区县 / 经度 / 纬度 / 置信度 / 状态
    """
    from .table import Table

    idx = index or get_index()
    ci = table.col_index(addr_col)
    if ci < 0:
        raise ValueError('未找到地址列：%s' % addr_col)

    header = list(table.header) + [prefix + '_省', prefix + '_市', prefix + '_区县',
                                   prefix + '_经度', prefix + '_纬度',
                                   prefix + '_置信度', prefix + '_状态']
    rows = []
    stat = {'total': 0, 'ok': 0, 'partial': 0, 'fail': 0, 'manual': 0, 'failed': []}

    for i, r in enumerate(table.rows):
        addr = r[ci] if ci < len(r) else ''
        res = idx.geocode(addr)
        stat['total'] += 1
        if res.status == 'ok':
            stat['ok'] += 1
        elif res.status == 'manual':
            stat['manual'] += 1
        elif res.status == 'partial':
            stat['partial'] += 1
        else:
            stat['fail'] += 1
            stat['failed'].append({'row': i + 1, 'address': str(addr), 'reason': res.reason})

        lon, lat = res.lon, res.lat
        if res.level != 'none' and out_crs:
            lat2, lon2 = convert(lat, lon, 'WGS84', out_crs)
            lon, lat = lon2, lat2

        new_r = list(r) + [
            res.province, res.city, res.district,
            lon if res.level != 'none' else '',
            lat if res.level != 'none' else '',
            round(res.confidence, 2),
            res.status,
        ]
        rows.append(new_r)
        if on_progress and (i % 200 == 0 or i == len(table.rows) - 1):
            try:
                on_progress(i + 1, len(table.rows))
            except Exception:
                pass

    out = Table(table.name + '_地理编码', header, rows, table.kind,
                table.leading_blank, table.note, dict(table.meta))
    out.meta['geocode'] = {
        'addr_col': addr_col, 'crs': out_crs, 'source': SOURCE_NOTE,
        'stat': {k: v for k, v in stat.items() if k != 'failed'},
    }
    return out, stat


def reverse_table(table, lon_col, lat_col, crs='WGS84', index=None):
    """对 Table 的经纬度列做逆地理编码，返回 (新表, 统计)。追加省/市/区县/状态四列。"""
    from .table import Table

    idx = index or get_index()
    li, ai = table.col_index(lon_col), table.col_index(lat_col)
    if li < 0 or ai < 0:
        raise ValueError('未找到经纬度列：%s / %s' % (lon_col, lat_col))

    header = list(table.header) + ['逆编码_省', '逆编码_市', '逆编码_区县', '逆编码_状态']
    rows = []
    stat = {'total': 0, 'ok': 0, 'fail': 0}
    for r in table.rows:
        try:
            lon = float(str(r[li]).strip())
            lat = float(str(r[ai]).strip())
        except Exception:
            rows.append(list(r) + ['', '', '', '坐标无效'])
            stat['total'] += 1
            stat['fail'] += 1
            continue
        res = idx.reverse(lon, lat, crs=crs)
        stat['total'] += 1
        if res.get('ok'):
            stat['ok'] += 1
            rows.append(list(r) + [res.get('province', ''), res.get('city', ''),
                                   res.get('district', ''), 'ok'])
        else:
            stat['fail'] += 1
            rows.append(list(r) + ['', '', '', res.get('reason', '未落入边界')])

    out = Table(table.name + '_逆地理编码', header, rows, table.kind,
                table.leading_blank, table.note, dict(table.meta))
    return out, stat


# --------------------------------------------------------------------------
# CLI：重建索引 / 自测
# --------------------------------------------------------------------------

def _selftest():
    idx = GeoIndex().build()
    print('省级 %d | 地市级 %d | 区县级 %d | 合计 %d'
          % (len(idx.provinces), len(idx.cities), len(idx.districts),
             len(idx.provinces) + len(idx.cities) + len(idx.districts)))
    p = idx.save()
    print('索引已写出：%s (%.1f KB)' % (p, os.path.getsize(p) / 1024))

    idx2 = GeoIndex.load()
    print('加载校验：省 %d 市 %d 区县 %d' % (len(idx2.provinces), len(idx2.cities), len(idx2.districts)))

    tests = ['河北省唐山市路北区某路', '唐山市丰南区', '河北唐山', '北京市海淀区',
             '浙江省杭州市西湖区', '内蒙古自治区呼和浩特市', '新疆乌鲁木齐市天山区',
             '深圳市南山区科技园', '上海浦东新区', '重庆渝北区', '不存在的地址XYZ',
             '唐山', '海淀区', '朝阳区', '河北省石家庄市', '广东省广州市天河区']
    ok = 0
    for t in tests:
        r = idx2.geocode(t)
        if r.level != 'none':
            ok += 1
        print('  %-24s -> %-8s %-6s (%s, %s) 置信=%.1f %s'
              % (t, r.level, r.district or r.city or r.province,
                 r.lon, r.lat, r.confidence, r.status))
    print('命中 %d / %d' % (ok, len(tests)))

    # 坐标转换校验
    lat, lon = 39.6309, 118.1802
    g = wgs84_to_gcj02(lat, lon)
    b = wgs84_to_bd09(lat, lon)
    w = gcj02_to_wgs84(*g)
    print('WGS84 (%.6f, %.6f)' % (lat, lon))
    print('  -> GCJ02 (%.6f, %.6f)  偏移 %.1f m' % (g[0], g[1],
          math.hypot((g[0] - lat) * 111000, (g[1] - lon) * 111000 * math.cos(math.radians(lat)))))
    print('  -> BD09  (%.6f, %.6f)' % (b[0], b[1]))
    print('  <- 往返误差 %.9f 度' % (abs(w[0] - lat) + abs(w[1] - lon)))


if __name__ == '__main__':
    import sys
    if '--build' in sys.argv:
        idx = GeoIndex().build()
        print(idx.save())
    else:
        _selftest()
