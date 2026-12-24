# -*- coding: utf-8 -*-
"""
数据工坊 · 启动入口（Windows / macOS / Linux 通用）

直接运行：python src/main.py
打包后：Windows 数据工坊.exe｜macOS 数据工坊.app｜Linux 数据工坊

自检模式（打包后验证算法是否真的能跑）：
    数据工坊 --selfcheck
    结果写到程序同目录 selfcheck.txt（目录不可写时自动落到系统临时目录）
"""

import os
import sys

# ---- 必须在 import 任何科学计算包之前设置 ----
# joblib 的多进程后端（loky）在打包后会拉起子进程执行任务，而子进程会重新
# 启动 exe、拿不到正确的引导参数，直接崩溃（TerminatedWorkerError）。把并行
# 关掉，全部走串行。
os.environ.setdefault('JOBLIB_MULTIPROCESSING', '0')
os.environ.setdefault('LOKY_MAX_CPU_COUNT', '1')
# 减少 OpenBLAS/MKL 多线程在受限环境里自旋抢核
os.environ.setdefault('OMP_NUM_THREADS', '4')


def _setup_path():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    return here


def main():
    here = _setup_path()

    # 打包后 datas 落在 _MEIPASS（onedir 就是 _internal）；源码运行则是 根/assets
    base = getattr(sys, '_MEIPASS', os.path.dirname(here))
    os.environ.setdefault('DW_ASSETS', os.path.join(base, 'assets'))

    # 自检模式：数据工坊.exe --selfcheck[=输出路径]
    for arg in sys.argv[1:]:
        if arg == '--selfcheck' or arg.startswith('--selfcheck='):
            out = arg.split('=', 1)[1] if '=' in arg else None
            try:
                from selfcheck import run
                code = run(out)
            except Exception:
                # 窗口程序没有控制台，异常不会出现在终端里；把堆栈追加进自检结果文件
                import traceback
                code = 2
                target = out
                if not target:
                    import tempfile
                    target = os.path.join(tempfile.gettempdir(), 'selfcheck.txt')
                try:
                    with open(target, 'a', encoding='utf-8') as f:
                        f.write('\n[自检异常]\n' + traceback.format_exc())
                except Exception:
                    pass
            # 自检是命令行用途，必须确定退出：joblib/sklearn 可能留有非守护
            # 线程把进程吊住，所以用 os._exit 硬退。
            # 注意：打包成窗口程序后没有控制台，sys.stdout / sys.stderr 是 None，
            # 直接 .flush() 会在自检完成后抛 AttributeError 并弹出「Unhandled exception」对话框。
            for _s in (sys.stdout, sys.stderr):
                try:
                    if _s is not None:
                        _s.flush()
                except Exception:
                    pass
            os._exit(code)

    from app.main_window import MainWindow
    win = MainWindow()
    win.mainloop()


if __name__ == '__main__':
    main()
