# -*- coding: utf-8 -*-
"""
state.py —— 全局应用状态

所有功能中心共享同一份状态。任何中心改动数据后必须调用 notify()，
让其他中心感知到数据变了（比如清洗后分析中心要重新选列）。
"""

import os
import threading


class AppState:
    """应用状态。UI 层只读，中心层通过方法修改。"""

    def __init__(self):
        # ---- 数据 ----
        self.source_path = ''
        self.tables = []            # 读取到的全部表（多工作表）
        self.table = None           # 当前选中的表（Table）
        self.session = None         # 清洗会话（CleanSession）
        self.issues = []            # 体检结果
        self.gdf = None             # 空间数据（GeoDataFrame）
        self.gdf_projected = None   # 投影后的空间数据

        # ---- 分析结果 ----
        self.results = []           # [(标题, 结果对象)]
        self.charts = []            # [(标题, 路径, 说明)]
        self.geo_index = None       # 地理编码索引（懒加载）

        # ---- 界面 ----
        self.listeners = []
        self.busy_count = 0
        self._lock = threading.Lock()

    # ---- 订阅 ----

    def subscribe(self, fn):
        if fn not in self.listeners:
            self.listeners.append(fn)

    def notify(self, what='data'):
        """what: data / clean / geo / result / chart"""
        for fn in list(self.listeners):
            try:
                fn(what)
            except Exception as e:
                print('[state] 监听器异常: %s' % e)

    # ---- 数据操作 ----

    def set_tables(self, path, tables):
        self.source_path = path
        self.tables = list(tables)
        self.table = tables[0] if tables else None
        self.session = None
        self.issues = []
        self.gdf = None
        self.gdf_projected = None
        self.results = []
        self.charts = []
        self.notify('data')

    def set_table(self, table):
        """切换工作表。"""
        self.table = table
        self.session = None
        self.issues = []
        self.gdf = None
        self.gdf_projected = None
        self.notify('data')

    def current(self):
        """当前要用的表：清洗过就用清洗后的。"""
        if self.session is not None:
            return self.session.table
        return self.table

    def ensure_session(self):
        if self.session is None and self.table is not None:
            from core import clean
            self.session = clean.CleanSession(self.table)
        return self.session

    def add_result(self, title, result):
        self.results.append((title, result))
        self.notify('result')

    def add_chart(self, title, path, note=''):
        self.charts.append((title, path, note))
        self.notify('chart')

    def set_gdf(self, gdf):
        self.gdf = gdf
        self.gdf_projected = None
        self.notify('geo')

    def projected(self):
        """拿投影后的 gdf（按需计算一次并缓存）。"""
        if self.gdf is None:
            return None
        if self.gdf_projected is None:
            from core import gis
            self.gdf_projected = gis.to_projected(self.gdf)
        return self.gdf_projected

    # ---- 元信息 ----

    def has_data(self):
        return self.table is not None

    def summary(self):
        t = self.current()
        if t is None:
            return {'文件': '未选择', '行': 0, '列': 0}
        return {
            '文件': os.path.basename(self.source_path) if self.source_path else '未命名',
            '表': t.name,
            '行': t.n_rows,
            '列': t.n_cols,
            '已清洗': self.session is not None and bool(self.session.log),
            '清洗步数': len(self.session.log) if self.session else 0,
            '空间数据': self.gdf is not None,
            '分析结果': len(self.results),
            '图表': len(self.charts),
        }

    def reset(self):
        self.__init__()
        self.notify('data')
