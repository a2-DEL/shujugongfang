# -*- mode: python ; coding: utf-8 -*-
"""
数据工坊 —— PyInstaller 打包配置（跨平台 onedir）

三端共用这一份 spec：
    Windows   build\\build_win.ps1   → build\\dist\\数据工坊\\数据工坊.exe  → Inno Setup 出安装包
    macOS     build/build_unix.sh    → build/dist/数据工坊.app             → zip 分发
    Linux     build/build_unix.sh    → build/dist/数据工坊/数据工坊        → tar.gz 分发

交付形态：onedir 目录（不要 onefile）。
不用 onefile 的原因：依赖未压缩 418MB，onefile 每次启动都要解压，
实测 38MB 的 v1 都要 12~30 秒，418MB 会到分钟级。

要点：
  1. 科学计算栈（pandas/numpy/scipy/sklearn/geopandas/pyproj/libpysal/esda/
     statsmodels/shapely/networkx/pyogrio）是功能本体，一个都不能 exclude
  2. 无关大件（IPython/jupyter/pytest/torch/PyQt/wx）必须 exclude，否则体积翻倍
  3. pymupdf 没有官方 hook，平台原生二进制手动带（collect_all 会卡死）
  4. pyproj 的 proj.db、matplotlib 字体、openpyxl/docx 模板都是数据文件
  5. assets 目录整体带入（行政区划边界 + ECharts + 应用图标 app.png/app.ico）
  6. PyInstaller 不能跨平台编译：要哪个平台的包，就在哪个平台（或对应 CI 机）上跑
"""

import glob
import os
import sys

from PyInstaller.utils.hooks import (collect_data_files,
                                     collect_submodules)

IS_WIN = sys.platform.startswith('win')
IS_MAC = sys.platform == 'darwin'

APP_NAME = '数据工坊'
APP_VERSION = '1.1.0'

ROOT = os.path.dirname(os.path.abspath(SPECPATH))
SRC = os.path.join(ROOT, 'src')
ASSETS = os.path.join(ROOT, 'assets')

binaries = []
datas = []
hiddenimports = []

# ---- 平台图标 ----
if IS_WIN:
    ICON = os.path.join(ROOT, 'build', 'app.ico')
elif IS_MAC:
    ICON = os.path.join(ROOT, 'build', 'app.icns')
else:
    ICON = None
if ICON and not os.path.isfile(ICON):
    print('[warn] 找不到图标文件，按无图标继续打包:', ICON)
    ICON = None

# ---- pymupdf：精确带原生二进制，不 collect_all ----
try:
    import pymupdf
    _d = os.path.dirname(pymupdf.__file__)
    if IS_WIN:
        for _f in ('_mupdf.pyd', '_extra.pyd', 'mupdfcpp64.dll'):
            _p = os.path.join(_d, _f)
            if os.path.exists(_p):
                binaries.append((_p, 'pymupdf'))
            else:
                print('[warn] 缺少 pymupdf 组件:', _f)
    else:
        # macOS / Linux：.so / .dylib（可能带 ABI 后缀，如 _mupdf.cpython-313-x86_64-linux-gnu.so）
        _picked = set()
        for _pat in ('*.so', '*.so.*', '*.dylib', '*.pyd', '*.dll'):
            for _p in glob.glob(os.path.join(_d, _pat)):
                if _p not in _picked:
                    _picked.add(_p)
                    binaries.append((_p, 'pymupdf'))
        if not _picked:
            print('[warn] pymupdf 目录下没有找到原生库:', _d)
except Exception as _exc:
    print('[warn] 定位 pymupdf 失败:', _exc)

# ---- 资源 ----
datas.append((ASSETS, 'assets'))

# ---- 数据文件 ----
for _pkg in ('openpyxl', 'docx', 'pyproj', 'pyogrio', 'geopandas',
             'matplotlib', 'sklearn', 'libpysal', 'esda', 'statsmodels',
             'shapely', 'networkx', 'PIL'):
    try:
        datas += collect_data_files(_pkg)
    except Exception as _exc:
        print('[warn] collect_data_files(%s) 失败: %s' % (_pkg, _exc))

# ---- 动态导入的子模块 ----
for _pkg in ('core', 'app', 'libpysal', 'esda', 'spreg', 'sklearn',
             'statsmodels', 'geopandas', 'pyogrio'):
    try:
        subs = collect_submodules(_pkg)
        # 过滤掉测试模块：geopandas.tests / sklearn.conftest 这类白占体积
        subs = [s for s in subs
                if not any(x in s for x in ('.tests', '.test_', '.conftest',
                                            '._test', '.benchmark'))]
        hiddenimports += subs
    except Exception as _exc:
        print('[warn] collect_submodules(%s) 失败: %s' % (_pkg, _exc))

hiddenimports += [
    'openpyxl', 'openpyxl.styles', 'openpyxl.utils', 'openpyxl.chart',
    'xlrd', 'chardet', 'docx', 'olefile', 'PIL', 'PIL.Image', 'PIL.ImageTk',
    'matplotlib.backends.backend_agg',
    'shapely', 'shapely.geometry', 'shapely.ops',
    'pyproj', 'pyproj.datadir',
    'pyogrio', 'pyogrio._ogr', 'pyogrio._osr',
    'networkx', 'networkx.algorithms',
    'scipy', 'scipy.spatial', 'scipy.stats', 'scipy.cluster',
    'numpy', 'pandas',
    'pymupdf', 'pymupdf.mupdf', 'pymupdf._mupdf', 'pymupdf._extra',
    'pymupdf.utils',
    'tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox',
    'tkinter.font',
]

EXCLUDES = [
    # 交互式环境与测试框架，运行时用不到
    'IPython', 'jupyter', 'jupyter_client', 'jupyter_core', 'notebook',
    'nbformat', 'nbconvert', 'nbclient', 'ipykernel', 'ipywidgets',
    'pytest', 'hypothesis', 'sphinx', 'tox', 'coverage',
    # 打包与安装工具
    # 注意：不能 exclude distutils —— PyInstaller 自带 hook-distutils，
    # 把它写进 excludes 会报 "already imported as ExcludedModule"
    'setuptools', 'pip', 'wheel', 'pkg_resources', 'lib2to3',
    # 其他 GUI 框架（只用 tkinter）
    'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'wx', 'gi', 'kivy',
    # 深度学习与图像处理大件
    'torch', 'tensorflow', 'keras', 'jax', 'cv2', 'skimage',
    # 与本软件无关的科学包
    'sympy', 'sqlalchemy', 'bokeh', 'plotly', 'seaborn', 'folium',
    'pymc', 'stan', 'torchvision',
    # geopandas 的可选 DataFrame 后端：单这一个就 160MB，本软件不用
    'polars', 'pyarrow', 'dask',
    # 注意：requests / urllib3 / certifi 不能 exclude！
    # libpysal/__init__.py 第 27 行是 `from . import cg, examples, graph, io, weights`，
    # examples.base 顶层 `import requests`，esa→libpysal 整条链都会挂，
    # 表现是界面状态栏报「空间统计 不可用: No module named 'requests'」。
    # 实测这四个包加起来不到 8MB，不值得为它牺牲空间。
]

a = Analysis(
    [os.path.join(SRC, 'main.py')],
    pathex=[SRC],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

# ---- macOS：组装成标准 .app（双击启动，带 Dock 图标与菜单栏名称） ----
if IS_MAC:
    app = BUNDLE(
        coll,
        name=APP_NAME + '.app',
        icon=ICON,
        version=APP_VERSION,
        bundle_identifier='cn.sjgf.shujugongfang',
        info_plist={
            'CFBundleName': APP_NAME,
            'CFBundleDisplayName': APP_NAME,
            'CFBundleShortVersionString': APP_VERSION,
            'CFBundleVersion': APP_VERSION,
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '11.0',
            'NSRequiresAquaSystemAppearance': False,
        },
    )