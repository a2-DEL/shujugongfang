# -*- coding: utf-8 -*-
"""
test_ui.py —— 界面冒烟测试

构造主窗口 → 载入真实数据 → 逐个切换十个中心 → 截图 → 退出
不进入 mainloop，全部同步完成。
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'src'))
os.environ.setdefault('DW_FX', '0')     # 自动化测试关掉切页过渡动画

OUT = os.path.join(HERE, 'build', 'ui')
os.makedirs(OUT, exist_ok=True)

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'

from app.main_window import MainWindow, CENTERS


def shot(win, name):
    win.update_idletasks()
    win.update()
    time.sleep(0.6)
    win.update()
    try:
        from PIL import ImageGrab
        x = win.winfo_rootx()
        y = win.winfo_rooty()
        w = win.winfo_width()
        h = win.winfo_height()
        im = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        p = os.path.join(OUT, '%s.png' % name)
        im.save(p)
        print('  截图 %s  (%dx%d)' % (p, w, h))
        return p
    except Exception as e:
        print('  截图失败：%s' % e)
        return None


def main():
    print('启动窗口…')
    win = MainWindow(splash=False)
    win.geometry('1320x820+40+30')
    win.update()
    shot(win, '00_empty')

    if os.path.exists(SRC):
        print('载入数据：%s' % SRC)
        from core import io_read
        tables, label = io_read.read_file(SRC)
        win.state_.set_tables(SRC, tables)
        win.update()
        print('  表 %d 个，首表 %d 行 × %d 列'
              % (len(tables), tables[0].n_rows, tables[0].n_cols))
    else:
        print('找不到源文件，跳过数据载入')

    # 体检 + 清洗
    from core import clean
    t = win.state_.current()
    if t is not None:
        win.state_.issues = clean.diagnose(t)
        print('  体检 %d 个问题' % len(win.state_.issues))

    for i, (key, name, _hint) in enumerate(CENTERS, 1):
        print('切换中心 %02d %s' % (i, name))
        try:
            win.show(key)
            win.update()
            shot(win, '%02d_%s' % (i, key))
        except Exception as e:
            import traceback
            print('  !! %s 失败：%s' % (key, e))
            traceback.print_exc()

    print('全部中心切换完成')
    win.destroy()


if __name__ == '__main__':
    main()
