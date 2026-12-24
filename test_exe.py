# -*- coding: utf-8 -*-
"""
test_exe.py —— 打包产物冒烟测试

启动 exe → 等待窗口出现 → 截图 → 验证进程存活 → 结束进程
"""

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, 'build', 'dist', '数据工坊', '数据工坊.exe')
# 第二个参数可以指定别的 exe（例如安装后的目录）：
#   python test_exe.py 55 "C:\path\to\数据工坊.exe"
if len(sys.argv) > 2:
    EXE = sys.argv[2]
OUT = os.path.join(HERE, 'build', 'exe_test')
os.makedirs(OUT, exist_ok=True)

WAIT = int(sys.argv[1]) if len(sys.argv) > 1 else 45


def grab(name):
    try:
        from PIL import ImageGrab
        im = ImageGrab.grab()
        p = os.path.join(OUT, name)
        im.save(p)
        print('  截图 %s (%dx%d)' % (p, im.width, im.height))
        return p
    except Exception as e:
        print('  截图失败：%s' % e)
        return None


def alive(pid):
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'PID eq %d' % pid, '/NH'],
            capture_output=True, text=True, timeout=10)
        return str(pid) in out.stdout
    except Exception:
        return False


def main():
    if not os.path.exists(EXE):
        print('找不到 exe：%s' % EXE)
        return 1
    print('启动 %s' % EXE)
    t0 = time.time()
    proc = subprocess.Popen([EXE])
    print('  PID %d，等待 %d 秒…' % (proc.pid, WAIT))

    for i in range(WAIT):
        time.sleep(1)
        if i in (5, 12, 20, 30, WAIT - 1):
            grab('t_%02ds.png' % (i + 1))
        if not alive(proc.pid):
            print('  !! 进程在第 %d 秒退出' % (i + 1))
            return 2

    ok = alive(proc.pid)
    print('  进程存活：%s，用时 %.0f 秒' % (ok, time.time() - t0))
    try:
        proc.terminate()
        time.sleep(1.5)
        if alive(proc.pid):
            proc.kill()
    except Exception:
        pass
    print('测试结束')
    return 0 if ok else 3


if __name__ == '__main__':
    sys.exit(main())
