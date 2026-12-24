# -*- coding: utf-8 -*-
"""资源目录定位（唯一入口，不要在别处再算路径）。

源码运行时的布局：
    数据工坊/assets/
    数据工坊/src/core/paths.py

PyInstaller onedir 打包后的布局：
    数据工坊/数据工坊.exe
    数据工坊/_internal/assets/...        ← datas 落在这里
    _internal/core/paths.py（编译进 PYZ，__file__ 指向 _MEIPASS/core）

所以「源码里往上退三级」在打包后是错的（会退到 exe 目录的上一级），
必须按 frozen 状态分别判断。本模块统一处理：

    优先 DW_ASSETS 环境变量
    其次 sys._MEIPASS/assets
    再其次 exe 同级 assets、exe/_internal/assets
    最后回退源码布局

用法：
    from .paths import asset_dir, asset_path
    ASSETS = asset_dir()
    INDEX = asset_path('geocode_index.json')
"""

from __future__ import annotations

import os
import sys

_cache = []


def _candidates():
    out = []

    env = os.environ.get('DW_ASSETS')
    if env:
        out.append(env)

    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        out.append(os.path.join(meipass, 'assets'))

    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        out.append(os.path.join(exe_dir, 'assets'))
        out.append(os.path.join(exe_dir, '_internal', 'assets'))
        # macOS .app：可执行文件在 Contents/MacOS，资源目录 PyInstaller 会放到
        # Contents/Frameworks 或 Contents/Resources（不同版本布局不同，两个都查）
        if sys.platform == 'darwin':
            contents = os.path.dirname(exe_dir)
            out.append(os.path.join(contents, 'Frameworks', 'assets'))
            out.append(os.path.join(contents, 'Resources', 'assets'))
            out.append(os.path.join(contents, 'Resources', 'assets', 'assets'))

    # 源码布局：src/core/paths.py → 根 / assets
    out.append(os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), 'assets'))

    return out


def asset_dir():
    """返回实际存在的 assets 目录；全都不存在时返回源码布局那个（便于报错定位）。"""
    if _cache:
        return _cache[0]
    cands = _candidates()
    for c in cands:
        if c and os.path.isdir(c):
            _cache.append(c)
            return c
    _cache.append(cands[-1])
    return cands[-1]


def asset_path(*parts):
    """assets 下的某个文件/子目录。"""
    return os.path.join(asset_dir(), *parts)


def reset():
    """测试用：清缓存。"""
    _cache.clear()
