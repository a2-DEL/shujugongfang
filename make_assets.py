# -*- coding: utf-8 -*-
"""
make_assets.py —— 生成应用图标与启动画面（Windows / macOS / Linux 通用）

产物：
    build/app.ico      Windows 可执行文件图标 + 窗口图标
    build/app.png      通用 PNG 图标（macOS / Linux 窗口图标、.icns 素材）
    build/app.icns     macOS 应用图标（在 macOS 上调用 iconutil 生成）
    build/splash.png   启动画面预览
    assets/app.png     随包携带，运行时供窗口 iconphoto 使用
    assets/app.ico     随包携带，Windows 运行时供 iconbitmap 使用

字体按平台自动探测：Windows 微软雅黑 / macOS 苹方 / Linux Noto Sans CJK、文泉驿。
"""

import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'build')
ASSETS = os.path.join(HERE, 'assets')
os.makedirs(OUT, exist_ok=True)
os.makedirs(ASSETS, exist_ok=True)

# 让 make_assets 也能复用内核的字体探测
_SRC = os.path.join(HERE, 'src')
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

try:
    from core import sysenv
    FONT_CANDIDATES = sysenv.cjk_font_files()
except Exception:
    FONT_CANDIDATES = []

# 兜底候选：即使是精简系统也能出图
FONT_CANDIDATES += [
    r'C:\Windows\Fonts\msyhbd.ttc',
    r'C:\Windows\Fonts\msyh.ttc',
    r'C:\Windows\Fonts\simhei.ttf',
    '/System/Library/Fonts/PingFang.ttc',
    '/System/Library/Fonts/STHeiti Medium.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
]

BG = '#0f1420'
PANEL = '#161d2e'
ACCENT = '#4aa3ff'
TXT = '#e8f0ff'
TXT2 = '#9db0cf'
TXT3 = '#6a7c9c'


def pick_font(size, bold=False):
    """挑一个能画中文的字体；粗体优先粗体文件。"""
    files = list(FONT_CANDIDATES)
    if bold:
        # 粗体文件排前（msyhbd / 带 Bold 的）
        files.sort(key=lambda p: 0 if ('bd' in os.path.basename(p).lower()
                                       or 'bold' in os.path.basename(p).lower()) else 1)
    for p in files:
        if p and os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def rounded(size, radius, fill):
    im = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=fill)
    return im


def _make_icon_image(size=256):
    im = rounded(size, int(size * 0.22), ACCENT)
    d = ImageDraw.Draw(im)
    f = pick_font(int(size * 0.56), bold=True)
    box = d.textbbox((0, 0), '坊', font=f)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), '坊',
           font=f, fill=BG)
    return im


def make_icon(path, size=256):
    """生成 .ico / .png（按扩展名自动选择）。"""
    im = _make_icon_image(size)
    low = path.lower()
    if low.endswith('.ico'):
        im.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64),
                             (128, 128), (256, 256)])
    else:
        im.save(path)
    print('图标 -> %s' % path)
    return im


def make_icns(path):
    """macOS：用 Pillow 出 iconset，再调 iconutil 打成 .icns。"""
    if sys.platform != 'darwin' or not shutil.which('iconutil'):
        print('跳过 .icns（非 macOS 或缺少 iconutil）')
        return False
    iconset = os.path.join(OUT, 'app.iconset')
    if os.path.isdir(iconset):
        shutil.rmtree(iconset)
    os.makedirs(iconset, exist_ok=True)
    base = _make_icon_image(1024)
    spec = [(16, 'icon_16x16.png'), (32, 'icon_16x16@2x.png'),
            (32, 'icon_32x32.png'), (64, 'icon_32x32@2x.png'),
            (128, 'icon_128x128.png'), (256, 'icon_128x128@2x.png'),
            (256, 'icon_256x256.png'), (512, 'icon_256x256@2x.png'),
            (512, 'icon_512x512.png'), (1024, 'icon_512x512@2x.png')]
    for px, name in spec:
        base.resize((px, px), Image.LANCZOS).save(os.path.join(iconset, name))
    try:
        subprocess.run(['iconutil', '-c', 'icns', iconset, '-o', path],
                       check=True)
        print('macOS 图标 -> %s' % path)
        return True
    except Exception as exc:
        print('生成 .icns 失败：%s' % exc)
        return False
    finally:
        shutil.rmtree(iconset, ignore_errors=True)


def make_splash(path, w=520, h=300):
    im = Image.new('RGB', (w, h), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w, 4), fill=ACCENT)

    logo = rounded(72, 16, ACCENT)
    ld = ImageDraw.Draw(logo)
    lf = pick_font(42, bold=True)
    box = ld.textbbox((0, 0), '坊', font=lf)
    lw, lh = box[2] - box[0], box[3] - box[1]
    ld.text(((72 - lw) / 2 - box[0], (72 - lh) / 2 - box[1]), '坊',
            font=lf, fill=BG)
    im.paste(logo, (40, 46), logo)

    d.text((132, 52), '数据工坊', font=pick_font(34, bold=True), fill=TXT)
    d.text((132, 100), '清洗 · 整理 · 分析 · 空间 · 产业 · 报告',
           font=pick_font(13), fill=TXT2)

    d.line((40, 150, w - 40, 150), fill='#2a3550', width=1)
    d.text((40, 172), '正在启动…', font=pick_font(15), fill=TXT)
    d.text((40, 200), '首次启动要加载分析引擎，约需十几秒，请稍候',
           font=pick_font(12), fill=TXT3)
    d.text((40, h - 34), '行政区划数据来源：阿里云 DataV.GeoAtlas',
           font=pick_font(10), fill=TXT3)
    im.save(path)
    print('启动画面 -> %s' % path)


if __name__ == '__main__':
    ico = os.path.join(OUT, 'app.ico')
    png = os.path.join(OUT, 'app.png')
    make_icon(ico)
    make_icon(png)
    make_splash(os.path.join(OUT, 'splash.png'))
    if sys.platform == 'darwin':
        make_icns(os.path.join(OUT, 'app.icns'))

    # 随包资源：运行时窗口图标（assets 会整体打进安装包）
    shutil.copyfile(ico, os.path.join(ASSETS, 'app.ico'))
    shutil.copyfile(png, os.path.join(ASSETS, 'app.png'))

    # 预览
    ic = Image.open(ico)
    ic.resize((128, 128)).save(os.path.join(OUT, 'app_icon_preview.png'))
    print('完成')