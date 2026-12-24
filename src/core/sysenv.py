# -*- coding: utf-8 -*-
"""
sysenv.py —— 跨平台系统适配层（Windows / macOS / Linux 唯一出口）

界面层与内核层都不直接判断操作系统，统一调用本模块：

    · 平台常量            WINDOWS / MACOS / LINUX / PLATFORM
    · 界面字体            pick_tk_font() / pick_tk_mono()
    · 绘图与制图中文字体  cjk_font_files() / cjk_font_names()
    · 窗口最大化          maximize_window(win)
    · 窗口图标            set_window_icon(win)
    · 用系统程序打开文件  open_path(path) / reveal_path(path) / file_uri(path)
    · 旧版 .doc 兜底转换  convert_doc_to_docx(src, out) / doc_convert_hint()

原则：
    1. 任何平台分支都不允许在 import 阶段失败（ctypes.windll 只在 WINDOWS 分支里 import）
    2. 找不到字体 / 外部程序时返回空值或明确提示，不抛裸异常
    3. 调用方拿到 False / 空字符串时自行决定降级策略
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WINDOWS = os.name == 'nt'
MACOS = sys.platform == 'darwin'
LINUX = not WINDOWS and not MACOS
PLATFORM = 'Windows' if WINDOWS else ('macOS' if MACOS else (
    'Linux' if LINUX else sys.platform))

VERSION = '1.1.0'


# --------------------------------------------------------------------------
# 字体
# --------------------------------------------------------------------------

# 界面字体：按平台优先级排列。Windows 用微软雅黑，macOS 用苹方，Linux 用 Noto/文泉驿
_TK_FONT_CANDIDATES = {
    'win': ['Microsoft YaHei UI', 'Microsoft YaHei', '微软雅黑', 'SimHei',
            'DengXian', 'SimSun'],
    'mac': ['PingFang SC', 'Hiragino Sans GB', 'Heiti SC', 'STHeiti',
            'Songti SC', 'Arial Unicode MS'],
    'linux': ['Noto Sans CJK SC', 'Noto Sans SC', 'Source Han Sans SC',
              'Source Han Sans CN', 'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei',
              'Droid Sans Fallback', 'AR PL UMing CN', 'DejaVu Sans'],
}

_TK_MONO_CANDIDATES = {
    'win': ['Consolas', 'Cascadia Mono', 'Courier New'],
    'mac': ['Menlo', 'SF Mono', 'Monaco', 'Courier New'],
    'linux': ['DejaVu Sans Mono', 'Noto Sans Mono', 'Liberation Mono',
              'Ubuntu Mono', 'Courier New'],
}

# 绘图（matplotlib）与图标生成（PIL）用的中文字体文件，按优先级排列
_FONT_FILES = {
    'win': [
        r'C:\Windows\Fonts\msyh.ttc',
        r'C:\Windows\Fonts\msyhbd.ttc',
        r'C:\Windows\Fonts\simhei.ttf',
        r'C:\Windows\Fonts\simsun.ttc',
        r'C:\Windows\Fonts\Deng.ttf',
        r'C:\Windows\Fonts\msyh.ttf',
    ],
    'mac': [
        '/System/Library/Fonts/PingFang.ttc',
        '/System/Library/Fonts/Hiragino Sans GB.ttc',
        '/System/Library/Fonts/STHeiti Medium.ttc',
        '/System/Library/Fonts/STHeiti Light.ttc',
        '/System/Library/Fonts/Supplemental/Songti.ttc',
        '/Library/Fonts/Arial Unicode.ttf',
        '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
    ],
    'linux': [
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf',
        '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
        '/usr/share/fonts/wqy-microhei/wqy-microhei.ttc',
        '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
        '/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc',
        '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
        '/usr/share/fonts/truetype/arphic/uming.ttc',
        '/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf',
    ],
}

_FONT_NAME_CANDIDATES = [
    'Microsoft YaHei', '微软雅黑', 'SimHei', '黑体', 'DengXian', '等线',
    'PingFang SC', 'Hiragino Sans GB', 'STHeiti', 'Heiti SC', 'Songti SC',
    'Noto Sans CJK SC', 'Noto Sans CJK JP', 'Noto Sans SC', 'Source Han Sans SC',
    'Source Han Sans CN', 'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei',
    'Droid Sans Fallback', 'Arial Unicode MS',
]


def _plat_key():
    return 'win' if WINDOWS else ('mac' if MACOS else 'linux')


def _existing(paths):
    return [p for p in paths if p and os.path.isfile(p)]


def cjk_font_files():
    """返回本机存在的中文字体文件列表（按优先级）。"""
    out = list(_existing(_FONT_FILES.get(_plat_key(), [])))
    # 兜底：在常见字体目录里按文件名关键字扫一遍
    dirs = []
    if LINUX:
        dirs = ['/usr/share/fonts', '/usr/local/share/fonts',
                os.path.expanduser('~/.fonts'),
                os.path.expanduser('~/.local/share/fonts')]
    elif MACOS:
        dirs = ['/Library/Fonts', os.path.expanduser('~/Library/Fonts'),
                '/System/Library/Fonts']
    if dirs:
        keys = ('notosanscjk', 'notoserifcjk', 'wqy', 'sourcehan', 'droidsansfallback',
                'msyh', 'simhei', 'simsun', 'pingfang', 'hiragino', 'arphic')
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for ext in ('ttc', 'otf', 'ttf'):
                for p in glob.glob(os.path.join(d, '**', '*.' + ext), recursive=True):
                    low = os.path.basename(p).lower().replace('-', '').replace('_', '')
                    if any(k in low for k in keys) and p not in out:
                        out.append(p)
    return out


def cjk_font_names():
    return list(_FONT_NAME_CANDIDATES)


def pick_tk_font(available=None, platform_key=None):
    """在 Tk 实际可用的字体族里挑一个界面字体；都没有时返回平台默认首选名。"""
    key = platform_key or _plat_key()
    cands = _TK_FONT_CANDIDATES.get(key) or _TK_FONT_CANDIDATES['linux']
    if available:
        # Tk 的 families 大小写不敏感
        low = {str(f).lower(): f for f in available}
        for c in cands:
            if c.lower() in low:
                return low[c.lower()]
        # 名字带空格的别名（如 "Noto Sans CJK SC Regular"）
        for c in cands:
            for k, real in low.items():
                if k.startswith(c.lower()):
                    return real
    return cands[0]


def pick_tk_mono(available=None, platform_key=None):
    key = platform_key or _plat_key()
    cands = _TK_MONO_CANDIDATES.get(key) or _TK_MONO_CANDIDATES['linux']
    if available:
        low = {str(f).lower(): f for f in available}
        for c in cands:
            if c.lower() in low:
                return low[c.lower()]
    return cands[0]


# --------------------------------------------------------------------------
# 窗口
# --------------------------------------------------------------------------

def maximize_window(win):
    """把窗口铺满可用桌面（三端各自的原生做法，失败静默降级）。"""
    if WINDOWS:
        try:
            win.state('zoomed')
            return True
        except Exception:
            pass
    elif MACOS:
        # macOS Tk 8.6 支持 state('zoomed')；老版本用 -zoomed 属性
        try:
            win.state('zoomed')
            return True
        except Exception:
            pass
        try:
            win.attributes('-zoomed', True)
            return True
        except Exception:
            pass
    else:
        try:
            win.attributes('-zoomed', True)
            return True
        except Exception:
            pass
        try:
            win.state('zoomed')
            return True
        except Exception:
            pass
    # 最后兜底：直接按屏幕尺寸铺满
    try:
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        win.geometry('%dx%d+0+0' % (sw, sh))
        return True
    except Exception:
        return False


def _icon_candidates(extra_dirs=()):
    dirs = []
    for d in extra_dirs:
        if d:
            dirs.append(d)
    try:
        from .paths import asset_dir
        dirs.append(asset_dir())
    except Exception:
        pass
    # 源码布局：src/core/sysenv.py → 根 / build
    here = os.path.dirname(os.path.abspath(__file__))
    dirs.append(os.path.join(os.path.dirname(os.path.dirname(here)), 'build'))
    dirs.append(os.path.join(os.path.dirname(os.path.dirname(here)), 'assets'))
    return dirs


def set_window_icon(win, extra_dirs=()):
    """给窗口设置任务栏/标题栏图标。

    Windows 用 .ico（iconbitmap），macOS / Linux 用 .png（iconphoto）。
    找不到图标静默返回 False，绝不因为图标缺失挡住启动。
    """
    dirs = _icon_candidates(extra_dirs)
    if WINDOWS:
        for d in dirs:
            p = os.path.join(d, 'app.ico')
            if os.path.isfile(p):
                try:
                    win.iconbitmap(p)
                    return True
                except Exception:
                    continue

    # PNG 通道：Tk 8.6 原生支持
    for d in dirs:
        for name in ('app.png', 'app_icon.png', 'icon.png'):
            p = os.path.join(d, name)
            if not os.path.isfile(p):
                continue
            try:
                import tkinter as tk
                img = tk.PhotoImage(file=p)
                win.iconphoto(True, img)
                try:
                    win._dw_icon = img        # 保持引用，否则图片被回收
                except Exception:
                    pass
                return True
            except Exception:
                continue

    if WINDOWS:
        for d in dirs:
            p = os.path.join(d, 'app.ico')
            if os.path.isfile(p):
                try:
                    win.iconbitmap(p)
                    return True
                except Exception:
                    continue
    return False


# --------------------------------------------------------------------------
# 打开文件 / 文件夹
# --------------------------------------------------------------------------

def file_uri(path):
    """把本地路径转成规范的 file:// URI（兼容 Windows 盘符、中文、空格）。"""
    try:
        return Path(os.path.abspath(path)).as_uri()
    except Exception:
        p = os.path.abspath(path).replace('\\', '/')
        if not p.startswith('/'):
            p = '/' + p
        return 'file://' + p


def open_path(path):
    """用系统默认程序打开文件或文件夹。返回 (成功, 错误信息)。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return False, '路径不存在：%s' % path
    try:
        if WINDOWS:
            os.startfile(path)                       # noqa: S606  Windows 专用
            return True, ''
        if MACOS:
            subprocess.Popen(['open', path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True, ''
        # Linux / 其他类 Unix
        opener = shutil.which('xdg-open')
        if opener:
            subprocess.Popen([opener, path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True, ''
        return False, '系统里找不到 xdg-open，无法打开文件'
    except Exception as exc:
        return False, str(exc)


def reveal_path(path):
    """打开文件所在文件夹。"""
    return open_path(os.path.dirname(os.path.abspath(path)))


# --------------------------------------------------------------------------
# 旧版 .doc 兜底转换（二进制直读失败时才用）
# --------------------------------------------------------------------------

def find_soffice():
    """定位 LibreOffice 可执行文件；没装返回 None。"""
    for n in ('soffice', 'libreoffice', 'soffice.exe'):
        exe = shutil.which(n)
        if exe:
            return exe
    cands = []
    if WINDOWS:
        for env in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            base = os.environ.get(env)
            if base:
                cands.append(os.path.join(base, 'LibreOffice', 'program', 'soffice.exe'))
    elif MACOS:
        cands += ['/Applications/LibreOffice.app/Contents/MacOS/soffice',
                  os.path.expanduser('~/Applications/LibreOffice.app/Contents/MacOS/soffice')]
    else:
        cands += ['/usr/bin/soffice', '/usr/lib/libreoffice/program/soffice',
                  '/snap/bin/libreoffice', '/var/lib/flatpak/exports/bin/org.libreoffice.LibreOffice']
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return None


def _convert_via_word_com(src, out, timeout):
    """Windows：调用本机 Microsoft Word（COM）。"""
    ps = (
        "$ErrorActionPreference='Stop';"
        "$src=$env:NDC_SRC;$out=$env:NDC_OUT;"
        "$w=New-Object -ComObject Word.Application;"
        "$w.Visible=$false;$w.DisplayAlerts=0;"
        "try{"
        "$d=$w.Documents.Open($src,$false,$true);"
        "$d.SaveAs([ref]$out,[ref]16);"
        "$d.Close($false);"
        "}finally{$w.Quit()}"
    )
    env = dict(os.environ)
    env['NDC_SRC'] = src
    env['NDC_OUT'] = out
    try:
        proc = subprocess.run(
            ['powershell', '-NoProfile', '-NonInteractive', '-Command', ps],
            env=env, capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except FileNotFoundError:
        return False, '系统里找不到 PowerShell'
    except subprocess.TimeoutExpired:
        return False, 'Word 转换超时（超过 %d 秒）' % timeout
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return True, ''
    msg = (proc.stderr or b'').decode('utf-8', 'ignore')[:300]
    return False, msg.strip() or 'Word 未能转换该文件'


def _convert_via_soffice(soffice, src, out, timeout):
    """跨平台：LibreOffice 无界面转换。"""
    tmpdir = tempfile.mkdtemp(prefix='dw_soffice_')
    try:
        cmd = [soffice, '--headless', '--norestore', '--convert-to', 'docx',
               '--outdir', tmpdir, src]
        env = dict(os.environ)
        env.setdefault('HOME', tempfile.gettempdir())   # 无 HOME 的受限环境兜底
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return False, 'LibreOffice 转换超时（超过 %d 秒）' % timeout
        except OSError as exc:
            return False, 'LibreOffice 启动失败：%s' % exc
        made = os.path.join(tmpdir, os.path.splitext(os.path.basename(src))[0] + '.docx')
        if not os.path.exists(made):
            got = glob.glob(os.path.join(tmpdir, '*.docx'))
            made = got[0] if got else ''
        if made and os.path.exists(made):
            shutil.copyfile(made, out)
            return True, ''
        msg = (proc.stderr or b'').decode('utf-8', 'ignore')[:300]
        return False, msg.strip() or 'LibreOffice 未能转换该文件'
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _convert_via_textutil(src, out, timeout):
    """macOS 自带 textutil，作为 LibreOffice 缺失时的最后兜底。"""
    exe = shutil.which('textutil')
    if not exe:
        return False, '系统里找不到 textutil'
    try:
        proc = subprocess.run([exe, '-convert', 'docx', '-output', out, src],
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, 'textutil 转换超时'
    except OSError as exc:
        return False, str(exc)
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return True, ''
    msg = (proc.stderr or b'').decode('utf-8', 'ignore')[:300]
    return False, msg.strip() or 'textutil 未能转换该文件'


def convert_doc_to_docx(src, out, timeout=180):
    """把 .doc 转成 .docx，返回 (成功, 错误信息)。

    转换器按平台尝试：
        Windows          Word COM → LibreOffice
        macOS            LibreOffice → textutil
        Linux            LibreOffice
    """
    errors = []
    tried = False

    if WINDOWS:
        tried = True
        ok, err = _convert_via_word_com(src, out, timeout)
        if ok:
            return True, ''
        errors.append('Word：%s' % err)
        if os.path.exists(out) and os.path.getsize(out) == 0:
            try:
                os.remove(out)
            except OSError:
                pass

    soffice = find_soffice()
    if soffice:
        tried = True
        ok, err = _convert_via_soffice(soffice, src, out, timeout)
        if ok:
            return True, ''
        errors.append('LibreOffice：%s' % err)

    if MACOS:
        tried = True
        ok, err = _convert_via_textutil(src, out, timeout)
        if ok:
            return True, ''
        errors.append('textutil：%s' % err)

    if not tried:
        return False, '本机没有可用的 .doc 转换器（未安装 %s）' % (
            'Microsoft Word 或 LibreOffice' if WINDOWS else 'LibreOffice')
    return False, '；'.join(errors) or '未知错误'


def doc_convert_hint():
    """.doc 转换失败时给用户的平台化建议。"""
    if WINDOWS:
        return ('通常是因为本机没有安装 Microsoft Word 或 LibreOffice。\n'
                '请在 Word 或 WPS 里打开它，另存为 .docx 后再导入。')
    if MACOS:
        return ('通常是因为本机没有安装 LibreOffice 或 Microsoft Word。\n'
                '请在 Word、WPS 或「文本编辑」里打开它，另存为 .docx 后再导入'
                '（或执行 brew install --cask libreoffice 安装 LibreOffice 后重试）。')
    return ('通常是因为本机没有安装 LibreOffice。\n'
            '请安装 LibreOffice（Ubuntu/Debian：sudo apt install libreoffice；'
            'Fedora：sudo dnf install libreoffice），'
            '或在 WPS 里打开它，另存为 .docx 后再导入。')


# --------------------------------------------------------------------------
# 自描述（自检 / 报错用）
# --------------------------------------------------------------------------

def describe():
    return ('platform=%s  sys.platform=%s  python=%s  frozen=%s' % (
        PLATFORM, sys.platform, sys.version.split()[0],
        bool(getattr(sys, 'frozen', False))))