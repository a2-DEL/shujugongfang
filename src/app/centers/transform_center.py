# -*- coding: utf-8 -*-
"""
transform_center.py —— 整理转换

左侧选操作 → 中间填参数 → 右侧看结果与步骤
"""

import tkinter as tk
from tkinter import ttk

from .. import theme as T
from .. import widgets as W
from .base import CenterBase

# --------------------------------------------------------------------------
# 操作注册表
#   fields: 参数表单项；type: col / cols / entry / combo / checks
# --------------------------------------------------------------------------

OPS = [
    # ---- 行列 ----
    dict(key='select', group='行列', label='保留字段',
         desc='只留下勾选的列，其余删掉',
         fields=[dict(key='names', label='要保留的列', type='cols')]),
    dict(key='rename', group='行列', label='重命名字段',
         desc='给某一列换个名字',
         fields=[dict(key='old', label='原名', type='col'),
                 dict(key='new', label='新名', type='entry')]),
    dict(key='sort', group='行列', label='排序',
         desc='可多列排序，先排的列优先',
         fields=[dict(key='cols', label='排序字段（按顺序）', type='cols'),
                 dict(key='desc', label='方向', type='combo',
                      values=['降序', '升序'])]),
    dict(key='filter', group='行列', label='筛选行',
         desc='一个条件，条件可以叠加',
         fields=[dict(key='col', label='列', type='col'),
                 dict(key='op', label='条件', type='combo',
                      values=['contains', 'not_contains', 'eq', 'ne',
                              'gt', 'gte', 'lt', 'lte', 'empty',
                              'not_empty', 'startswith', 'endswith']),
                 dict(key='value', label='值', type='entry'),
                 dict(key='more', label='再加条件', type='checks',
                      options=['同时满足（且）', '任一满足（或）'])]),
    dict(key='dedupe', group='行列', label='去重',
         desc='不勾选列则按整行判断',
         fields=[dict(key='cols', label='判重字段（可不选）', type='cols'),
                 dict(key='keep', label='保留', type='combo',
                      values=['first', 'last'])]),
    dict(key='sample', group='行列', label='抽样',
         desc='随机抽一部分行',
         fields=[dict(key='mode', label='方式', type='combo',
                      values=['按行数', '按比例']),
                 dict(key='n', label='行数', type='entry', default='100'),
                 dict(key='ratio', label='比例(0-1)', type='entry',
                      default='0.1')]),

    # ---- 字段 ----
    dict(key='split', group='字段', label='拆分字段',
         desc='按分隔符把一列拆成多列',
         fields=[dict(key='col', label='列', type='col'),
                 dict(key='sep', label='分隔符', type='entry', default=' '),
                 dict(key='keep', label='保留原列', type='combo',
                      values=['是', '否'])]),
    dict(key='merge', group='字段', label='合并字段',
         desc='把几列拼成一列',
         fields=[dict(key='cols', label='要合并的列', type='cols'),
                 dict(key='sep', label='连接符', type='entry', default='-'),
                 dict(key='new_name', label='新列名', type='entry',
                      default='合并列')]),
    dict(key='regex', group='字段', label='正则提取',
         desc='从文本里抠出想要的部分',
         fields=[dict(key='col', label='列', type='col'),
                 dict(key='pattern', label='正则表达式', type='entry',
                      default=r'(\d+)'),
                 dict(key='group', label='取第几组', type='entry',
                      default='1'),
                 dict(key='new_name', label='新列名', type='entry',
                      default='提取结果')]),
    dict(key='compute', group='字段', label='计算列',
         desc='两列做四则运算得到新列',
         fields=[dict(key='left', label='左列', type='col'),
                 dict(key='op', label='运算', type='combo',
                      values=['+', '-', '*', '/']),
                 dict(key='right', label='右列或数字', type='entry'),
                 dict(key='new_name', label='新列名', type='entry',
                      default='计算结果')]),
    dict(key='convert', group='字段', label='类型转换',
         desc='转成数值 / 文本 / 日期',
         fields=[dict(key='cols', label='列', type='cols'),
                 dict(key='target', label='目标类型', type='combo',
                      values=['number', 'text', 'date']),
                 dict(key='date_format', label='日期格式', type='entry',
                      default='%Y-%m-%d')]),
    dict(key='bin', group='字段', label='数值分箱',
         desc='把连续数值分成几档',
         fields=[dict(key='col', label='数值列', type='col'),
                 dict(key='bins', label='分几档', type='entry', default='5'),
                 dict(key='new_name', label='新列名', type='entry',
                      default='分档')]),
    dict(key='replace', group='字段', label='替换值',
         desc='把某个值换成另一个，逗号分隔',
         fields=[dict(key='col', label='列', type='col'),
                 dict(key='old', label='原值（逗号分隔）', type='entry'),
                 dict(key='new', label='新值', type='entry'),
                 dict(key='exact', label='匹配', type='combo',
                      values=['完全相同', '包含'])]),

    # ---- 汇总 ----
    dict(key='groupby', group='汇总', label='分组汇总',
         desc='按分类统计数量或指标',
         fields=[dict(key='keys', label='分组字段', type='cols'),
                 dict(key='metric', label='指标字段（可不选）', type='col'),
                 dict(key='agg', label='汇总方式', type='combo',
                      values=['sum', 'mean', 'count', 'max', 'min',
                              'median'])]),
    dict(key='pivot', group='汇总', label='数据透视',
         desc='行维度 × 列维度交叉表',
         fields=[dict(key='index', label='行字段', type='cols'),
                 dict(key='column', label='列字段', type='col'),
                 dict(key='value', label='指标字段（可不选）', type='col'),
                 dict(key='agg', label='汇总方式', type='combo',
                      values=['sum', 'mean', 'count'])]),
    dict(key='unpivot', group='汇总', label='逆透视',
         desc='把多列指标压成长表',
         fields=[dict(key='ids', label='保留字段', type='cols'),
                 dict(key='values', label='要转换的指标列', type='cols')]),

    # ---- 多表 ----
    dict(key='append', group='多表', label='追加表',
         desc='把另一个文件的表接到当前表后面',
         fields=[dict(key='file', label='另一个文件', type='file'),
                 dict(key='name', label='结果表名', type='entry',
                      default='合并结果')]),
    dict(key='join', group='多表', label='关联表',
         desc='按共同字段把两张表拼起来',
         fields=[dict(key='file', label='另一个文件', type='file'),
                 dict(key='on', label='关联字段（两表同名）', type='col'),
                 dict(key='how', label='方式', type='combo',
                      values=['left', 'inner', 'right', 'outer']),
                 dict(key='right_cols', label='取右表哪些列（可不选）',
                      type='cols')]),
]

GROUPS = ['行列', '字段', '汇总', '多表']


class TransformCenter(CenterBase):
    title = '整理转换'
    subtitle = '筛选、排序、拆分、合并、汇总，每一步都能撤回'

    def _build(self):
        self._steps = []       # [(描述, 之前表)]
        self._cur_op = None
        self._fields = {}

        wrap = tk.Frame(self.body, bg=T.BG)
        wrap.pack(fill='both', expand=True)

        # 1) 操作列表
        c1 = tk.Frame(wrap, bg=T.BG, width=178)
        c1.pack(side='left', fill='y')
        c1.pack_propagate(False)
        card = W.Card(c1, title='操作')
        card.pack(fill='both', expand=True)
        self._op_btns = {}
        for g in GROUPS:
            tk.Label(card.inner, text=g, bg=T.CARD, fg=T.TXT3,
                     font=(T.FONT, 8, 'bold')).pack(anchor='w', pady=(8, 3))
            for op in [o for o in OPS if o['group'] == g]:
                b = tk.Label(card.inner, text=op['label'], bg=T.CARD,
                             fg=T.TXT2, font=(T.FONT, 10), anchor='w',
                             padx=8, pady=5, cursor='hand2')
                b.pack(fill='x')
                b.bind('<Button-1>', lambda e, o=op: self._pick(o))
                b.bind('<Enter>', lambda e, w=b: w.configure(bg=T.CARD_HI))
                b.bind('<Leave>', lambda e, w=b, o=op:
                       w.configure(bg=T.ACCENT if o is self._cur_op
                                   else T.CARD))
                self._op_btns[op['key']] = b

        # 2) 参数
        c2 = tk.Frame(wrap, bg=T.BG, width=380)
        c2.pack(side='left', fill='y', padx=(12, 12))
        c2.pack_propagate(False)
        self.form_card = W.Card(c2, title='参数', subtitle='选择左侧操作')
        self.form_card.pack(fill='both', expand=True)
        self.form = tk.Frame(self.form_card.inner, bg=T.CARD)
        self.form.pack(fill='both', expand=True)

        # 3) 结果
        c3 = tk.Frame(wrap, bg=T.BG)
        c3.pack(side='left', fill='both', expand=True)
        sc = W.Card(c3, title='已执行步骤', subtitle='可撤回')
        sc.pack(fill='x', pady=(0, 12))
        self.step_box = tk.Frame(sc.inner, bg=T.CARD)
        self.step_box.pack(fill='x')

        rc = W.Card(c3, title='当前数据')
        rc.pack(fill='both', expand=True)
        self.tbl = W.DataTable(rc.inner, columns=[], height=16)
        self.tbl.pack(fill='both', expand=True)

        row = tk.Frame(self.foot, bg=T.BG)
        row.pack(fill='x')
        row.after(0, lambda b=row: self._polish_bar(b))
        ttk.Button(row, text='导出当前数据…', style='TButton',
                   command=self._export).pack(side='left')
        ttk.Button(row, text='下一步：统计分析 →', style='Accent.TButton',
                   command=lambda: self.app.show('stats')).pack(side='right')

    # ------------------------------------------------------------------

    def refresh(self, what=None):
        if not self.require_data():
            return
        self._render_steps()
        self._render_table()

    def _pick(self, op):
        self._cur_op = op
        for k, b in self._op_btns.items():
            self._safe(b, bg=T.ACCENT if k == op['key'] else T.CARD,
                        fg=T.TXT_ON_ACCENT if k == op['key'] else T.TXT2)
        self._build_form(op)

    def _build_form(self, op):
        self.clear(self.form)
        self._fields = {}
        tk.Label(self.form, text=op['desc'], bg=T.CARD, fg=T.TXT2,
                 font=(T.FONT, 9), anchor='w', justify='left',
                 wraplength=330).pack(fill='x', pady=(0, 12))

        cols = self.columns()
        nums = self.num_columns()
        for f in op['fields']:
            box = tk.Frame(self.form, bg=T.CARD)
            box.pack(fill='x', pady=(0, 10))
            tk.Label(box, text=f['label'], bg=T.CARD, fg=T.TXT2,
                     font=(T.FONT, 9), anchor='w').pack(fill='x',
                                                       pady=(0, 4))
            t = f['type']
            if t == 'col':
                var = tk.StringVar()
                cb = ttk.Combobox(box, textvariable=var, values=cols,
                                  state='readonly')
                cb.pack(fill='x')
                if cols:
                    var.set(cols[0])
                self._fields[f['key']] = ('col', var)
            elif t == 'cols':
                mp = W.MultiColumnPicker(box, '')
                mp.set_values(cols)
                mp.pack(fill='x')
                self._fields[f['key']] = ('cols', mp)
            elif t == 'combo':
                var = tk.StringVar(value=f['values'][0])
                cb = ttk.Combobox(box, textvariable=var, values=f['values'],
                                  state='readonly')
                cb.pack(fill='x')
                self._fields[f['key']] = ('combo', var)
            elif t == 'entry':
                var = tk.StringVar(value=f.get('default', ''))
                e = ttk.Entry(box, textvariable=var)
                e.pack(fill='x')
                self._fields[f['key']] = ('entry', var)
            elif t == 'checks':
                vars_ = []
                hb = tk.Frame(box, bg=T.CARD)
                hb.pack(fill='x')
                for o in f['options']:
                    v = tk.BooleanVar(value=False)
                    ttk.Checkbutton(hb, text=o, variable=v,
                                    style='TCheckbutton').pack(side='left',
                                                               padx=(0, 12))
                    vars_.append(v)
                self._fields[f['key']] = ('checks', vars_)
            elif t == 'file':
                var = tk.StringVar()
                hb = tk.Frame(box, bg=T.CARD)
                hb.pack(fill='x')
                ttk.Entry(hb, textvariable=var).pack(side='left', fill='x',
                                                     expand=True,
                                                     padx=(0, 6))
                ttk.Button(hb, text='浏览', style='TButton',
                           command=lambda v=var: self._browse(v)).pack(
                    side='left')
                self._fields[f['key']] = ('file', var)

        tk.Frame(self.form, bg=T.CARD).pack(fill='both', expand=True)
        ttk.Button(self.form, text='执行', style='Accent.TButton',
                   command=self._exec).pack(fill='x')

    def _browse(self, var):
        p = W.ask_open(self.app, '选择要合并的文件')
        if p:
            var.set(p)

    def _val(self, key, default=None):
        it = self._fields.get(key)
        if not it:
            return default
        kind, w = it
        if kind == 'cols':
            return w.get()
        if kind == 'checks':
            return [v.get() for v in w]
        return w.get()

    # ------------------------------------------------------------------ 执行

    def _exec(self):
        op = self._cur_op
        if op is None:
            return
        t = self.table()
        key = op['key']
        try:
            args = self._build_args(key, t)
        except Exception as e:
            self.app.say(str(e), 'warn')
            return

        from core import transform as TF

        def job():
            fn = getattr(TF, args[0])
            return fn(*args[1:])

        def done(res):
            new_t, step = res if isinstance(res, tuple) else (res, None)
            self._steps.append((step.detail if step else '完成',
                                self.st.current()))
            self.st.table = new_t
            if self.st.session is not None:
                self.st.session.table = new_t
            self._render_steps()
            self._render_table()
            self.st.notify('transform')
            self.app.say('已执行：%s' % (step.detail if step else key), 'ok')

        self.run_bg(job, done, self._err, text='正在处理…')

    def _build_args(self, key, t):
        from core import transform as TF
        if t is None or getattr(t, 'n_cols', 0) == 0:
            raise ValueError('还没有数据，先到「数据导入」读一个文件')
        if key == 'select':
            names = self._val('names')
            if not names:
                raise ValueError('至少勾选一列')
            return ('select_columns', t, names)
        if key == 'rename':
            new = self._val('new').strip()
            if not new:
                raise ValueError('新字段名不能为空')
            return ('rename_column', t, self._val('old'), new)
        if key == 'sort':
            cols = self._val('cols')
            if not cols:
                raise ValueError('至少勾选一个排序字段')
            desc = self._val('desc') == '降序'
            return ('sort_rows', t, [(c, desc) for c in cols])
        if key == 'filter':
            if not self._val('col'):
                raise ValueError('先选一个筛选字段')
            cond = TF.Condition(self._val('col'), self._val('op'),
                                self._val('value'))
            logic = 'or' if any(self._val('more') or []) else 'and'
            return ('filter_rows', t, [cond], logic)
        if key == 'dedupe':
            cols = self._val('cols') or None
            return ('dedupe_rows', t, cols, self._val('keep'))
        if key == 'sample':
            if self._val('mode') == '按行数':
                return ('sample_rows', t, int(self._val('n') or 100), None,
                        'random', 42)
            return ('sample_rows', t, None, float(self._val('ratio') or 0.1),
                    'random', 42)
        if key == 'split':
            return ('split_column', t, self._val('col'),
                    self._val('sep') or ' ', None, None,
                    self._val('keep') == '是')
        if key == 'merge':
            cols = self._val('cols')
            if len(cols) < 2:
                raise ValueError('至少勾选两列')
            return ('merge_columns', t, cols, self._val('sep'),
                    self._val('new_name') or '合并列', True)
        if key == 'regex':
            return ('extract_regex', t, self._val('col'),
                    self._val('pattern'), int(self._val('group') or 1),
                    self._val('new_name') or '提取结果', True)
        if key == 'compute':
            return ('compute_column', t, self._val('new_name') or '计算结果',
                    self._val('left'), self._val('op'), self._val('right'))
        if key == 'convert':
            cols = self._val('cols')
            if not cols:
                raise ValueError('至少勾选一列')
            return ('convert_type', t, cols, self._val('target'),
                    self._val('date_format'))
        if key == 'bin':
            return ('bin_numeric', t, self._val('col'),
                    int(self._val('bins') or 5), None,
                    self._val('new_name') or '分档')
        if key == 'replace':
            olds = [s.strip() for s in self._val('old').split(',')
                    if s.strip()]
            if not olds:
                raise ValueError('原值不能为空')
            new = self._val('new')
            mapping = {o: new for o in olds}
            return ('replace_values', t, self._val('col'), mapping,
                    self._val('exact') == '完全相同')
        if key == 'groupby':
            keys = self._val('keys')
            if not keys:
                raise ValueError('至少勾选一个分组字段')
            metric = self._val('metric')
            aggs = [(metric, self._val('agg'))] if metric else [(None, 'count')]
            return ('group_by', t, keys, aggs)
        if key == 'pivot':
            idx = self._val('index')
            if not idx:
                raise ValueError('至少勾选一个行字段')
            return ('pivot', t, idx, self._val('column'),
                    self._val('value') or None, self._val('agg'), 0)
        if key == 'unpivot':
            vals = self._val('values')
            if not vals:
                raise ValueError('至少勾选一列指标')
            return ('unpivot', t, self._val('ids') or [], vals)
        if key == 'append':
            p = self._val('file')
            if not p:
                raise ValueError('先选另一个文件')
            from core import io_read
            others, _label = io_read.read_file(p)
            return ('append_tables', [t] + list(others),
                    self._val('name') or '合并结果')
        if key == 'join':
            p = self._val('file')
            if not p:
                raise ValueError('先选另一个文件')
            from core import io_read
            others, _label = io_read.read_file(p)
            if not others:
                raise ValueError('另一个文件里没有表')
            on = self._val('on')
            rc = self._val('right_cols') or None
            return ('join_tables', t, others[0], on, self._val('how'), rc)
        raise ValueError('未实现的操作：%s' % key)

    # ------------------------------------------------------------------ 展示

    def _render_steps(self):
        for w in self.step_box.winfo_children():
            w.destroy()
        if not self._steps:
            tk.Label(self.step_box, text='还没有执行任何步骤',
                     bg=T.CARD, fg=T.TXT3, font=(T.FONT, 9)).pack(anchor='w')
            return
        for i, (detail, _prev) in enumerate(self._steps, 1):
            row = tk.Frame(self.step_box, bg=T.CARD)
            row.pack(fill='x', pady=1)
            tk.Label(row, text='%02d' % i, bg=T.CARD, fg=T.TXT3,
                     font=(T.MONO, 8), width=3).pack(side='left')
            tk.Label(row, text=detail, bg=T.CARD, fg=T.TXT,
                     font=(T.FONT, 9), anchor='w').pack(side='left',
                                                       fill='x',
                                                       expand=True)
        tail = tk.Frame(self.step_box, bg=T.CARD)
        tail.pack(fill='x', pady=(8, 0))
        ttk.Button(tail, text='撤回上一步', style='Danger.TButton',
                   command=self._undo).pack(side='left')

    def _undo(self):
        if not self._steps:
            return
        _detail, prev = self._steps.pop()
        self.st.table = prev
        if self.st.session is not None:
            self.st.session.table = prev
        self._render_steps()
        self._render_table()
        self.st.notify('transform')
        self.app.say('已撤回上一步', 'ok')

    def _render_table(self):
        t = self.table()
        if t is None:
            return
        self.tbl.set_columns(list(t.header))
        self.tbl.set_rows([list(r) for r in t.rows[:300]], max_rows=300)

    def _export(self):
        t = self.table()
        if t is None:
            self.app.say('还没有数据，先到「数据导入」读一个文件', 'warn')
            return
        p = W.ask_save(self.app, '整理结果.xlsx')
        if not p:
            return
        from .clean_center import _write_table
        try:
            _write_table(t, p)
            self.app.say('已导出：%s' % p, 'ok')
        except Exception as e:
            self._err(e)
