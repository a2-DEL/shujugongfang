# -*- coding: utf-8 -*-
"""
test_flow.py —— 界面层全链路实测

在真实窗口里点按钮，走完：导入 → 体检 → 清洗 → 地理编码 →
GIS 聚类/空间统计 → 产业分析 → Word 报告 → 数据大屏
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'src'))
os.environ.setdefault('DW_FX', '0')     # 自动化测试关掉切页过渡动画

SRC = r'D:\非遗物流\数据\国家级非物质文化遗产代表性项目名录.xlsx'
OUT = os.path.join(HERE, 'build', 'flow')
os.makedirs(OUT, exist_ok=True)

from app.main_window import MainWindow
from core import io_read, clean

T0 = time.time()
LOG = []


def log(msg):
    print('[%6.1fs] %s' % (time.time() - T0, msg))
    LOG.append(msg)


def pump(win, center, timeout=300):
    """驱动主循环直到后台任务真正结束。"""
    t0 = time.time()
    time.sleep(0.1)
    while time.time() - t0 < timeout:
        win.update()
        if center.idle():
            time.sleep(0.3)
            win.update()
            if center.idle():
                return True
        time.sleep(0.05)
    log('  !! 等待超时')
    return False


def shot(win, name):
    win.update_idletasks()
    win.update()
    time.sleep(0.4)
    win.update()
    try:
        from PIL import ImageGrab
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(
            os.path.join(OUT, '%s.png' % name))
    except Exception as e:
        log('  截图失败 %s' % e)


def main():
    win = MainWindow(splash=False)
    win.geometry('1320x820+60+60')
    win.lift()
    win.attributes('-topmost', True)
    win.update()

    # 1 导入
    log('① 导入')
    tables, label = io_read.read_file(SRC)
    tables = [t for t in tables if t.n_rows and t.n_cols]
    win.state_.set_tables(SRC, tables)
    win.show('import')
    win.update()
    log('   %d 个表，%d 行 × %d 列'
        % (len(tables), tables[0].n_rows, tables[0].n_cols))

    # 2 体检
    log('② 体检')
    win.show('diagnose')
    c = win._centers['diagnose']
    c._run()
    pump(win, c)
    log('   %d 个问题' % len(win.state_.issues))
    shot(win, '02_diagnose')

    # 3 清洗
    log('③ 清洗')
    win.show('clean')
    c = win._centers['clean']
    c._select(True)
    c._apply()
    pump(win, c)
    t = win.state_.current()
    log('   执行 %d 步 → %d 行 × %d 列'
        % (len(win.state_.session.log), t.n_rows, t.n_cols))
    shot(win, '03_clean')

    # 4 地理编码
    log('④ 地理编码')
    win.show('geocode')
    c = win._centers['geocode']
    addr = c.guess_col(['申报地区', '地址', '地区'])
    if not addr:
        addr = t.header[3] if len(t.header) > 3 else t.header[0]
    c.addr_col.set(addr)
    log('   地址列 = %s' % addr)
    c._forward()
    pump(win, c)
    st = c._stats or {}
    log('   total=%d ok=%d partial=%d fail=%d'
        % (st.get('total', 0), st.get('ok', 0), st.get('partial', 0),
           st.get('fail', 0)))
    shot(win, '04_geocode')

    # 5 GIS
    log('⑤ GIS')
    win.show('gis')
    c = win._centers['gis']
    c._prepare()
    pump(win, c)
    if win.state_.gdf is None:
        log('   !! 空间数据生成失败')
    else:
        log('   空间数据 %d 点' % len(win.state_.gdf))
        c._pick([f for f in __import__('app.centers.gis_center', fromlist=[
            'FUNCS']).FUNCS if f[0] == 'cluster'][0])
        c._run()
        pump(win, c)
        log('   聚类完成')
        shot(win, '05_cluster')

        c._pick([f for f in __import__('app.centers.gis_center', fromlist=[
            'FUNCS']).FUNCS if f[0] == 'stat'][0])
        c._run()
        pump(win, c)
        log('   空间统计完成')
        shot(win, '05_stat')

    # 6 产业
    log('⑥ 产业分析')
    win.show('industry')
    c = win._centers['industry']
    c._run()
    pump(win, c)
    log('   完成，结果数 %d' % len(win.state_.results))
    shot(win, '06_industry')

    # 7 报告 + 大屏
    log('⑦ Word 报告')
    win.show('report')
    c = win._centers['report']
    p = os.path.join(OUT, '界面实测报告.docx')
    from core import report_docx
    report_docx.build_report(
        p, title='数据工坊界面实测报告',
        source=os.path.basename(SRC),
        table=win.state_.current(),
        issues=win.state_.issues or None,
        session=win.state_.session,
        analyses=win.state_.results or None,
        charts=win.state_.charts or None)
    log('   %s  %.1f KB' % (p, os.path.getsize(p) / 1024))

    log('⑧ 数据大屏')
    c._build_dash()
    pump(win, c)
    dash = os.path.join(c._out_dir, '数据工坊大屏.html')
    if os.path.exists(dash):
        log('   %s  %.2f MB' % (dash, os.path.getsize(dash) / 1048576))
    else:
        log('   !! 大屏未生成')
    shot(win, '08_report')

    log('全链路完成，用时 %.1f 秒' % (time.time() - T0))
    win.destroy()


if __name__ == '__main__':
    main()
