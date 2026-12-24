# -*- coding: utf-8 -*-
"""
readers.py —— 多格式读取器

把 Excel(.xlsx/.xls) / CSV / Word(.docx/.doc) / PDF 统一读成 Table 模型，
供诊断与清洗引擎使用。

刻意不依赖 pandas：
  · 打包体积更小（省 60MB+）
  · 冷启动更快（1 秒级 vs 5~10 秒）
  · 逐单元格处理更可控，避免自动类型推断带来的数据变形
"""

from __future__ import annotations

import csv
import datetime
import io
import os
import re
import tempfile

from . import sysenv

__all__ = ['Table', 'ReadError', 'read_file', 'read_xlsx', 'read_xls',
           'read_csv', 'read_docx', 'read_doc', 'read_pdf', 'cell_text',
           'detect_encoding', 'SUPPORTED_EXTS', 'FILE_TYPE_LABEL']


class ReadError(Exception):
    """读取失败，消息直接面向用户展示。"""


SUPPORTED_EXTS = ('.xlsx', '.xlsm', '.xls', '.csv', '.txt', '.docx', '.doc', '.pdf')

FILE_TYPE_LABEL = {
    '.xlsx': 'Excel 工作簿', '.xlsm': 'Excel 工作簿（含宏）',
    '.xls': 'Excel 97-2003 工作簿',
    '.csv': 'CSV 文本表', '.txt': '纯文本',
    '.docx': 'Word 文档', '.doc': 'Word 97-2003 文档',
    '.pdf': 'PDF 文档',
}


# --------------------------------------------------------------------------
# 数据模型
# --------------------------------------------------------------------------

# Table 定义在 table.py，读取器只负责填充，不重复定义模型
from .table import Table


# --------------------------------------------------------------------------
# 单元格取值
# --------------------------------------------------------------------------

def cell_text(v):
    """把任意单元格值转成干净字符串。"""
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return '是' if v else '否'
    if isinstance(v, (datetime.datetime, datetime.date)):
        if isinstance(v, datetime.datetime):
            if v.hour == v.minute == v.second == 0:
                return v.strftime('%Y-%m-%d')
            return v.strftime('%Y-%m-%d %H:%M:%S')
        return v.strftime('%Y-%m-%d')
    if isinstance(v, float):
        # 避免 1.0 变成 "1.0"
        if v.is_integer() and abs(v) < 1e16:
            return str(int(v))
        return repr(v) if abs(v) < 1e-4 else ('%.10g' % v)
    return str(v)


def _row_is_blank(row):
    return all(cell_text(c).strip() == '' for c in row)


def _trim_trailing_empty(values):
    out = list(values)
    while out and cell_text(out[-1]).strip() == '':
        out.pop()
    return out


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------

def read_xlsx(path, progress=None):
    """读取 .xlsx / .xlsm，每个可见工作表一个 Table。"""
    try:
        import openpyxl
    except ImportError:
        raise ReadError('缺少 openpyxl 组件，无法读取 Excel 文件。')

    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise ReadError('无法打开这个 Excel 文件：%s' % exc)

    tables = []
    try:
        sheets = [ws for ws in wb.worksheets if ws.sheet_state == 'visible']
        total = len(sheets)
        for i, ws in enumerate(sheets, 1):
            if progress:
                progress('正在读取工作表 %d/%d：%s' % (i, total, ws.title))
            # 声明式尺寸可能不准，强制重算，避免读到一半被 max_row 截断
            try:
                ws.reset_dimensions()
            except Exception:
                pass

            raw = []
            try:
                for row in ws.iter_rows(values_only=True):
                    raw.append(list(row))
            except Exception as exc:
                tables.append(Table(name=ws.title, note='读取中断：%s' % exc))
                continue

            if not raw:
                tables.append(Table(name=ws.title, note='空工作表'))
                continue

            # 第一个非空行当表头（跳过标题行、装饰行）
            head_idx = 0
            while head_idx < len(raw) and _row_is_blank(raw[head_idx]):
                head_idx += 1
            if head_idx >= len(raw):
                tables.append(Table(name=ws.title, note='整表为空'))
                continue

            header = [cell_text(c) for c in raw[head_idx]]
            header = _trim_trailing_empty(header)
            if not header:
                tables.append(Table(name=ws.title, note='表头为空'))
                continue

            body = []
            for r in raw[head_idx + 1:]:
                cells = [cell_text(c) for c in r]
                if len(cells) < len(header):
                    cells.extend([''] * (len(header) - len(cells)))
                body.append(cells)

            tables.append(Table(
                name=ws.title, header=header, rows=body,
                leading_blank=head_idx, kind='sheet',
                meta={'physical_rows': len(raw), 'source': os.path.basename(path)},
            ))
    finally:
        try:
            wb.close()
        except Exception:
            pass

    if not tables:
        raise ReadError('这个文件里没有可读的工作表。')
    return tables


def read_xls(path, progress=None):
    """读取旧版 .xls（需 xlrd）。"""
    try:
        import xlrd
    except ImportError:
        raise ReadError('缺少 xlrd 组件，无法读取 .xls。建议在 Excel 里另存为 .xlsx。')

    try:
        book = xlrd.open_workbook(path)
    except Exception as exc:
        raise ReadError('无法打开这个 .xls 文件：%s' % exc)

    tables = []
    for i in range(book.nsheets):
        sh = book.sheet_by_index(i)
        if progress:
            progress('正在读取工作表 %d/%d：%s' % (i + 1, book.nsheets, sh.name))
        raw = []
        for r in range(sh.nrows):
            raw.append([cell_text(v) for v in sh.row_values(r)])
        head_idx = 0
        while head_idx < len(raw) and _row_is_blank(raw[head_idx]):
            head_idx += 1
        if head_idx >= len(raw):
            tables.append(Table(name=sh.name, note='整表为空'))
            continue
        header = _trim_trailing_empty(raw[head_idx])
        body = []
        for r in raw[head_idx + 1:]:
            cells = list(r)
            if len(cells) < len(header):
                cells.extend([''] * (len(header) - len(cells)))
            body.append(cells)
        tables.append(Table(name=sh.name, header=header, rows=body,
                            leading_blank=head_idx,
                            meta={'physical_rows': len(raw),
                                  'source': os.path.basename(path)}))
    if not tables:
        raise ReadError('这个文件里没有可读的工作表。')
    return tables


# --------------------------------------------------------------------------
# CSV / 纯文本
# --------------------------------------------------------------------------

_ENCODING_ALIAS = {
    'gb2312': 'gb18030', 'gbk': 'gb18030', 'gb18030': 'gb18030',
    'ascii': 'utf-8', 'utf-8': 'utf-8', 'utf8': 'utf-8',
    'utf-8-sig': 'utf-8-sig', 'big5': 'big5', 'shift_jis': 'shift_jis',
    'euc-jp': 'euc-jp', 'iso-8859-1': 'cp1252', 'windows-1252': 'cp1252',
    'windows-1254': 'cp1254', 'mac-roman': 'mac_roman',
}


def detect_encoding(data):
    """探测字节串编码，返回 (编码名, 置信度, 候选说明)。

    中文场景下 chardet 常把 GBK 误判成 ISO-8859-1 / Windows-1252，
    这里做针对性纠正：先按 utf-8 严格试解，再按 gb18030 试解，
    都失败才交给 chardet。
    """
    if not data:
        return 'utf-8', 1.0, '空文件'

    if data.startswith(b'\xef\xbb\xbf'):
        return 'utf-8-sig', 1.0, '带 BOM 的 UTF-8'

    for enc in ('utf-8', 'gb18030'):
        try:
            data.decode(enc)
            return enc, 1.0, '%s 严格解码通过' % enc
        except UnicodeDecodeError:
            continue

    try:
        import chardet
        det = chardet.detect(data[:400_000])
        raw = (det.get('encoding') or '').lower()
        conf = float(det.get('confidence') or 0)
        enc = _ENCODING_ALIAS.get(raw, raw or 'utf-8')
        return enc, conf, 'chardet 推断 %s（置信度 %.0f%%）' % (raw or '未知', conf * 100)
    except Exception:
        return 'utf-8', 0.0, '无法判定，按 UTF-8 处理'


def _sniff_delimiter(sample):
    """猜分隔符：逗号/制表符/分号/竖线，取列数最稳定且最多的。"""
    candidates = [',', '\t', ';', '|']
    best, best_score = ',', -1
    lines = [ln for ln in sample.splitlines() if ln.strip()][:30]
    if not lines:
        return ','
    for d in candidates:
        counts = [ln.count(d) for ln in lines]
        if not counts or max(counts) == 0:
            continue
        mode = max(set(counts), key=counts.count)
        if mode == 0:
            continue
        consistency = counts.count(mode) / len(counts)
        score = mode * consistency
        if score > best_score:
            best, best_score = d, score
    return best


def read_csv(path, progress=None, encoding=None):
    """读取 CSV / TXT，自动识别编码与分隔符。"""
    if progress:
        progress('正在识别文件编码…')
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
    except Exception as exc:
        raise ReadError('无法读取文件：%s' % exc)

    if not data.strip():
        raise ReadError('文件是空的。')

    enc_used, conf, enc_note = detect_encoding(data)
    if encoding:
        enc_used = encoding
        enc_note = '用户指定 %s' % encoding

    try:
        text = data.decode(enc_used, errors='strict')
        decode_ok = True
    except UnicodeDecodeError:
        text = data.decode(enc_used, errors='replace')
        decode_ok = False
        enc_note += '，但有无法解码的字节（已用替换符占位）'

    # 去掉 BOM 残留
    if text.startswith('\ufeff'):
        text = text[1:]

    ext = os.path.splitext(path)[1].lower()
    delimiter = ',' if ext == '.csv' else '\t'
    if ext == '.csv':
        delimiter = _sniff_delimiter(text[:200_000])
    elif ext == '.txt':
        delimiter = _sniff_delimiter(text[:200_000])
        if delimiter == ',':
            delimiter = '\t'  # .txt 默认按制表符

    # 解析
    grid = []
    if delimiter == '\t' and ext == '.txt' and text.count('\t') == 0:
        # 纯文本无制表符：每行一个单元格
        grid = [[ln] for ln in text.splitlines()]
    else:
        try:
            reader = csv.reader(io.StringIO(text), delimiter=delimiter)
            grid = [list(r) for r in reader]
        except Exception:
            grid = [[ln] for ln in text.splitlines()]

    if not grid:
        raise ReadError('文件里没有可读的文本行。')

    head_idx = 0
    while head_idx < len(grid) and _row_is_blank(grid[head_idx]):
        head_idx += 1
    if head_idx >= len(grid):
        raise ReadError('文件里全是空行。')

    header = _trim_trailing_empty(grid[head_idx])
    if not header:
        header = ['列1']
    body = []
    for r in grid[head_idx + 1:]:
        cells = list(r)
        if len(cells) < len(header):
            cells.extend([''] * (len(header) - len(cells)))
        body.append(cells)

    name = os.path.splitext(os.path.basename(path))[0]
    return [Table(
        name=name, header=header, rows=body, leading_blank=head_idx,
        meta={
            'physical_rows': len(grid), 'source': os.path.basename(path),
            'encoding': enc_used, 'encoding_note': enc_note,
            'delimiter': {'\t': '制表符', ',': '逗号', ';': '分号', '|': '竖线'}.get(delimiter, delimiter),
            'decode_ok': decode_ok,
        },
    )]


# --------------------------------------------------------------------------
# Word
# --------------------------------------------------------------------------

def read_docx(path, progress=None):
    """读取 .docx：文档表格各成一个 Table，正文段落合成一个 Table。"""
    try:
        import docx
    except ImportError:
        raise ReadError('缺少 python-docx 组件，无法读取 Word 文件。')

    if progress:
        progress('正在解析 Word 文档…')
    try:
        d = docx.Document(path)
    except Exception as exc:
        raise ReadError('无法打开这个 Word 文件：%s' % exc)

    tables = []
    base = os.path.splitext(os.path.basename(path))[0]

    for ti, t in enumerate(d.tables, 1):
        if progress:
            progress('正在解析第 %d 个表格（共 %d 个）' % (ti, len(d.tables)))
        grid = []
        for row in t.rows:
            grid.append([cell_text(c.text) for c in row.cells])
        if not grid:
            continue

        head_idx = 0
        while head_idx < len(grid) and _row_is_blank(grid[head_idx]):
            head_idx += 1
        if head_idx >= len(grid):
            continue

        header = _trim_trailing_empty(grid[head_idx])
        if not header:
            header = ['列%d' % (i + 1) for i in range(len(grid[0]))]
        body = []
        for r in grid[head_idx + 1:]:
            cells = list(r)
            if len(cells) < len(header):
                cells.extend([''] * (len(header) - len(cells)))
            body.append(cells)
        tables.append(Table(
            name='表格%d' % ti, header=header, rows=body, leading_blank=head_idx,
            meta={'physical_rows': len(grid), 'source': os.path.basename(path)},
        ))

    # 正文段落（含标题），一行为一条
    paras = []
    for p in d.paragraphs:
        txt = p.text
        if txt.strip() == '':
            continue
        style = ''
        try:
            style = p.style.name or ''
        except Exception:
            pass
        paras.append([str(len(paras) + 1), txt.strip(), style])
    if paras:
        tables.append(Table(
            name='正文段落', header=['序号', '段落文本', '样式'], rows=paras,
            kind='paragraph', meta={'source': os.path.basename(path)},
        ))

    if not tables:
        raise ReadError('这个 Word 文档里既没有表格也没有正文段落。')
    return tables


def _doc_extract_raw_text(path):
    """纯 Python 解析旧版 .doc 的文本流（不依赖 Word）。

    .doc 是 OLE 复合文档：
      · WordDocument 流里是正文
      · FIB（文件信息块）给出文本范围与 piece table 位置
      · 有 piece table 时，文本按 piece 分布，可能一部分是 8-bit 压缩、一部分是 16-bit
    文本内的控制字符：\\r 段落结束，\\x07 单元格/行结束，\\x0b 单元格内换行。
    """
    import struct

    try:
        import olefile
    except ImportError:
        raise ReadError('缺 olefile 组件，无法解析 .doc。')

    try:
        ole = olefile.OleFileIO(path)
    except Exception as exc:
        raise ReadError('这不是有效的 .doc 文件（OLE 结构打不开）：%s' % exc)

    try:
        d = ole.openstream('WordDocument').read()
        flags = struct.unpack_from('<H', d, 0x0A)[0]
        nfib = struct.unpack_from('<H', d, 2)[0]
        fc_min, fc_mac = struct.unpack_from('<II', d, 0x18)

        tbl_name = '1Table' if (flags >> 9) & 1 else '0Table'
        try:
            tbl = ole.openstream(tbl_name).read()
        except Exception:
            tbl = b''

        text = ''

        # --- 优先按 piece table 还原 ---
        if tbl and nfib >= 193:
            try:
                fc_clx, lcb_clx = struct.unpack_from('<II', d, 0x01A2)
                if lcb_clx and fc_clx + lcb_clx <= len(tbl):
                    clx = tbl[fc_clx:fc_clx + lcb_clx]
                    pieces = []
                    i = 0
                    while i < len(clx):
                        if clx[i] == 1:          # Prc：属性块，跳过
                            cb = struct.unpack_from('<h', clx, i + 1)[0]
                            i += 3 + cb
                        elif clx[i] == 2:        # Pcdt：piece table
                            lcb = struct.unpack_from('<I', clx, i + 1)[0]
                            plc = clx[i + 5:i + 5 + lcb]
                            n = (lcb - 4) // 12
                            cps = [struct.unpack_from('<I', plc, 4 * k)[0]
                                   for k in range(n + 1)]
                            for k in range(n):
                                off = 4 * (n + 1) + 8 * k
                                fc = struct.unpack_from('<I', plc, off + 2)[0]
                                compressed = bool(fc & 0x40000000)
                                realfc = fc & 0x3FFFFFFF
                                if compressed:
                                    realfc //= 2
                                pieces.append((cps[k], cps[k + 1], realfc, compressed))
                            break
                        else:
                            break

                    if pieces:
                        buf = []
                        for cp_s, cp_e, fc, comp in pieces:
                            ln = cp_e - cp_s
                            if ln <= 0:
                                continue
                            if comp:
                                buf.append(d[fc:fc + ln].decode('cp1252', 'replace'))
                            else:
                                buf.append(d[fc:fc + ln * 2].decode('utf-16-le', 'replace'))
                        text = ''.join(buf)
            except Exception:
                text = ''

        # --- 兜底：直接取 fcMin..fcMac ---
        if not text:
            text = d[fc_min:fc_mac].decode('utf-16-le', 'replace')

        return text
    finally:
        try:
            ole.close()
        except Exception:
            pass


def _doc_text_to_tables(text, base):
    """把 .doc 文本流切成「表格」与「正文段落」两类表。"""
    # 1. 去掉域代码（如页码域 \x13 PAGE ... \x15）
    text = re.sub(r'\x13.*?\x15', '', text, flags=re.S)
    # 2. 软换行 -> 真换行；单元格标记先保留
    text = text.replace('\x0b', '\n').replace('\x0c', '\r')
    # 3. 清掉其余控制字符（保留 \r 和 \x07）
    text = re.sub(r'[\x00-\x06\x08\x0e-\x12\x14\x16-\x1f]', '', text)

    paras = text.split('\r')

    # 4. 按「含单元格标记 / 纯正文」切成块
    blocks = []
    table_buf = []
    for p in paras:
        if '\x07' in p:
            table_buf.append(p)
        else:
            if table_buf:
                blocks.append(('table', ''.join(table_buf)))
                table_buf = []
            blocks.append(('para', p))
    if table_buf:
        blocks.append(('table', ''.join(table_buf)))

    tables = []
    para_rows = []
    ti = 0

    for kind, payload in blocks:
        if kind == 'para':
            s = payload.strip()
            if s and '\n' not in s[:0]:   # 保留内容，空段忽略
                if s:
                    para_rows.append([str(len(para_rows) + 1), s])
            continue

        # 解析表格：\x07 分隔单元格，连续两个 \x07 表示一行结束
        parts = payload.split('\x07')
        grid = []
        cur = []
        for cell in parts:
            cell = cell.replace('\r', '').strip()
            if cell == '':
                if cur:
                    grid.append(cur)
                    cur = []
            else:
                cur.append(cell)
        if cur:
            grid.append(cur)
        if not grid:
            continue

        ti += 1
        # 列数取众数，避免个别行多出空列
        widths = [len(r) for r in grid]
        ncol = max(set(widths), key=widths.count) if widths else 0
        if ncol == 0:
            continue

        norm = []
        for r in grid:
            if len(r) < ncol:
                r = r + [''] * (ncol - len(r))
            elif len(r) > ncol:
                r = r[:ncol]
            norm.append(r)

        header = norm[0]
        header = [h for h in header]
        body = norm[1:]
        tables.append(Table(
            name='表格%d' % ti, header=header, rows=body, leading_blank=0,
            meta={'source': base, 'from': 'doc-binary'},
        ))

    if para_rows:
        tables.insert(0, Table(
            name='正文段落', header=['序号', '段落文本'], rows=para_rows,
            kind='paragraph', meta={'source': base, 'from': 'doc-binary'},
        ))

    return tables


def read_doc(path, progress=None):
    """读取旧版 .doc。

    先用纯 Python 直接解析 OLE 二进制（毫秒级，无需安装 Word）；
    只有在二进制解析拿不到内容时，才回退到调用本机 Word 转换。
    """
    base = os.path.basename(path)

    if progress:
        progress('正在解析 Word 97-2003 文档…')

    try:
        text = _doc_extract_raw_text(path)
        if text and text.strip():
            tables = _doc_text_to_tables(text, base)
            if tables:
                return tables
    except ReadError:
        raise
    except Exception:
        pass

    # 兜底：调用本机 Office 转换（Windows Word COM / LibreOffice / macOS textutil）
    if progress:
        progress('二进制解析未取到内容，改用本机 Office 转换（可能需要 10–30 秒）…')

    tmpdir = tempfile.mkdtemp(prefix='ndclean_')
    out = os.path.join(tmpdir, 'converted.docx')

    ok, msg = sysenv.convert_doc_to_docx(path, out, timeout=180)
    if not ok:
        try:
            os.rmdir(tmpdir)
        except Exception:
            pass
        raise ReadError(
            '无法转换这个 .doc 文件。\n%s\n（系统信息：%s）'
            % (sysenv.doc_convert_hint(), msg.strip() or '未知错误')
        )

    try:
        return read_docx(out, progress)
    finally:
        try:
            os.remove(out)
            os.rmdir(tmpdir)
        except Exception:
            pass


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------

def read_pdf(path, progress=None):
    """读取 PDF：每页拆成多行，一行一条记录。

    拆成行而不是整页一坨，是因为清洗（去乱码、去多余空格、修断行）
    在行级别才做得动；整页文本没有可操作的粒度。
    """
    try:
        import pymupdf
    except ImportError:
        raise ReadError('缺少 PyMuPDF 组件，无法读取 PDF 文件。')

    if progress:
        progress('正在打开 PDF…')
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise ReadError('无法打开这个 PDF：%s' % exc)

    rows = []
    try:
        n = doc.page_count
        for i, page in enumerate(doc, 1):
            if progress:
                progress('正在解析第 %d/%d 页' % (i, n))
            try:
                text = page.get_text('text', sort=True)
            except Exception:
                text = ''
            lines = [ln.rstrip() for ln in text.splitlines()]
            for j, ln in enumerate(lines, 1):
                if ln.strip() == '':
                    continue
                rows.append([str(i), str(j), ln.strip()])
        meta = dict(doc.metadata or {})
    finally:
        try:
            doc.close()
        except Exception:
            pass

    if not rows:
        raise ReadError(
            '这个 PDF 没有可提取的文字层。\n'
            '它可能是扫描件或整页图片——需要先做 OCR 识别。'
        )

    name = os.path.splitext(os.path.basename(path))[0]
    return [Table(
        name='PDF文本', header=['页码', '行号', '文本'], rows=rows, kind='page',
        meta={
            'source': os.path.basename(path),
            'pages': n,
            'title': meta.get('title', ''),
            'producer': meta.get('producer', ''),
            'creator': meta.get('creator', ''),
            'created': meta.get('creationDate', ''),
        },
    )]


# --------------------------------------------------------------------------
# 统一入口
# --------------------------------------------------------------------------

def read_file(path, progress=None):
    """按扩展名分发读取，返回 (tables, file_type_label)。"""
    if not os.path.exists(path):
        raise ReadError('文件不存在：%s' % path)

    size_mb = os.path.getsize(path) / 1024 / 1024
    if size_mb > 300:
        raise ReadError('文件超过 300MB（%.0fMB），超出本工具的处理范围。' % size_mb)

    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED_EXTS:
        raise ReadError(
            '不支持这种文件类型：%s\n'
            '目前支持：Excel(.xlsx/.xls)、CSV、TXT、Word(.docx/.doc)、PDF' % (ext or '无扩展名')
        )

    label = FILE_TYPE_LABEL.get(ext, ext.upper())

    if ext in ('.xlsx', '.xlsm'):
        return read_xlsx(path, progress), label
    if ext == '.xls':
        return read_xls(path, progress), label
    if ext in ('.csv', '.txt'):
        return read_csv(path, progress), label
    if ext == '.docx':
        return read_docx(path, progress), label
    if ext == '.doc':
        return read_doc(path, progress), label
    if ext == '.pdf':
        return read_pdf(path, progress), label

    raise ReadError('不支持的文件类型：%s' % ext)
