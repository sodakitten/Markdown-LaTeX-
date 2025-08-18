# convert_math_gui_text.py
# -*- coding: utf-8 -*-
r"""
Markdown/LaTeX 转换与批量查找替换（极简规则版）
- 保留：$…$/$$…$$ 到 \(…\)/\[…\]、标题 ##/###/#### 修复、数学空格→{}、符号替换、
        圆圈数字 ①..⑳/⓪ 智能处理（数学外自动包 \(...\)，数学内不二次包）
- 规则UI（极简）：
  * “添加规则”弹窗仅含：查找、替换为、正则表达式、忽略大小写、匹配整个单词
  * 列表显示为 “查找内容 -> 替换内容”，并用 [re][ic][ww] 标注选项
  * 支持多选：一键全选、运行选中、全部运行、删除选中
  * 自动持久化：~/.convert_math_gui_text_rules.json
- 本版要求：“忽略大小写”默认不勾选
"""
import re, sys, os, json, traceback, tkinter as tk
from tkinter import ttk, messagebox

# ========================= 基础正则与保护 =========================
INLINE_CODE_RGX = re.compile(r"`[^`\n]*?`")
FENCED_CODE_BLOCK_RGX = re.compile(r"```[\s\S]*?```")
PH_FENCE = "@@FENCE{}@@"; PH_INLINE = "@@CODE{}@@"

def protect_segments(text: str, protect_fence=True, protect_inline=True):
    fences, inlines = [], []
    if protect_fence:
        def _rf(m): fences.append(m.group(0)); return PH_FENCE.format(len(fences)-1)
        text = FENCED_CODE_BLOCK_RGX.sub(_rf, text)
    if protect_inline:
        def _ri(m): inlines.append(m.group(0)); return PH_INLINE.format(len(inlines)-1)
        text = INLINE_CODE_RGX.sub(_ri, text)
    return text, fences, inlines

def restore_segments(text: str, fences, inlines):
    text = re.sub(r"@@CODE(\d+)@@", lambda m: inlines[int(m.group(1))], text)
    text = re.sub(r"@@FENCE(\d+)@@", lambda m: fences[int(m.group(1))], text)
    return text

# ====== $ 与 $$ 修复/合并 ======
MERGE_EQ_INLINE_SINGLELINE_BLOCK = re.compile(r"\$([^$\n]*?=)[ \t]*\n?[ \t]*\$\$([^\n]*?)\$\$")
MERGE_INLINE_PLUS_SINGLELINE_BLOCK_GENERIC = re.compile(r"(?<!\\)(?<!\$)\$([^$\n]*?)[ \t]*\n?[ \t]*\$\$([^\n]*?)\$\$(?!\$)")
FIX_HALF_CLOSED_INLINE_BLOCK = re.compile(r"(?<!\\)\$\$([^$\n]*?)\$(?!\$)")
BLOCK_DOLLAR_RGX = re.compile(r"(?<!\\)\$\$([\s\S]*?)\$\$(?!\$)")
INLINE_DOLLAR_RGX = re.compile(r"(?<!\\)(?<!\$)\$([^$\n]+?)\$(?!\$)")

# ====== 标题修复（##/###/####）======
HEADING_FIX_PATTERN = re.compile(r'^([ ]{0,3})([# \t]{2,})(.*)$', re.MULTILINE)
def _fix_headings(text: str) -> tuple[str, int]:
    cnt = 0
    def repl(m: re.Match) -> str:
        nonlocal cnt
        indent, raw, rest = m.group(1), m.group(2), m.group(3)
        marker = re.sub(r"[ \t]", "", raw); n = marker.count("#")
        if n < 2 or n > 4: return (indent + raw + rest).rstrip()
        rest = rest.lstrip().rstrip()
        out = f"{indent}{'#'*n}" + (f" {rest}" if rest else "")
        if out != m.group(0).rstrip(): cnt += 1
        return out
    return HEADING_FIX_PATTERN.sub(repl, text), cnt

# ====== 数学环境：符号替换 + 空格→{} ======
LATEX_TO_SYMBOL = {r"\div":"÷", r"\times":"×", r"\ast":"*", r"\leqslant":"≤", r"\geqslant":"≥",
                   r"\neq":"≠", r"\leq":"≤", r"\geq":"≥", r"\pm":"±"}
_LATEX_CMD_PATTERN = re.compile(r"\\(div|times|ast|leqslant|geqslant|neq|leq|geq|pm)\b")
_MATH_ENV_PATTERN = re.compile(r"(\\\([^)]*?\\\))|(\\\[[\s\S]*?\\\])", re.DOTALL)
_WHITESPACE_IN_MATH = re.compile(r"[ \t]+")

def _process_math_env(text: str) -> tuple[str, int, int]:
    total_cmd = 0; total_spaces = 0
    def replace_in_one_math_env(m: re.Match) -> str:
        nonlocal total_cmd, total_spaces
        seg = m.group(0)
        seg, n_cmd = _LATEX_CMD_PATTERN.subn(lambda mc: LATEX_TO_SYMBOL.get("\\"+mc.group(1), mc.group(0)), seg)
        total_cmd += n_cmd
        def ws(wm: re.Match) -> str:
            nonlocal total_spaces; n = len(wm.group(0)); total_spaces += n; return "{}"*n
        return _WHITESPACE_IN_MATH.sub(ws, seg)
    return _MATH_ENV_PATTERN.sub(replace_in_one_math_env, text), total_cmd, total_spaces

# ====== 删除空白（保留换行）======
REMOVE_WS_EXCEPT_NL = re.compile(r"[^\S\n]+")
CAT_FACE = "😺"; HEADING_ONE_SPACE_PH = "@@HS@@"
HEADING_AFTER_PATTERN = re.compile(r"^([ ]{0,3})(#{2,4})[ \t]+", re.MULTILINE)

def _remove_all_spaces_keep_newlines(text: str, treat_cat_as_space=True, preserve_heading_space=True) -> tuple[str,int]:
    removed = 0; t = text
    if preserve_heading_space:
        t = HEADING_AFTER_PATTERN.sub(lambda m: f"{m.group(1)}{m.group(2)}{HEADING_ONE_SPACE_PH}", t)
    for m in REMOVE_WS_EXCEPT_NL.finditer(t): removed += len(m.group(0))
    t = REMOVE_WS_EXCEPT_NL.sub("", t)
    if treat_cat_as_space: removed += t.count(CAT_FACE); t = t.replace(CAT_FACE, "")
    if preserve_heading_space: t = t.replace(HEADING_ONE_SPACE_PH, " ")
    return t, removed

# ====== 圆圈数字 / \textcircled 包裹 ======
CIRCLED_MAP = {chr(code): str(i+1) for i, code in enumerate(range(0x2460, 0x2474))}
CIRCLED_MAP[chr(0x24EA)] = "0"
CIRCLED_RGX = re.compile(r"[\u2460-\u2473\u24EA]")
BARE_TEXTCIRCLED_RGX = re.compile(r"\\textcircled\{(\d{1,2}|0)\}")

def replace_circled_numbers(text: str) -> tuple[str,int]:
    count = 0
    def to_math(m):  # 非数学片段：① → \(\textcircled{n}\)
        nonlocal count; n = CIRCLED_MAP.get(m.group(0)); count += 1; return rf"\(\textcircled{{{n}}}\)"
    def in_math(m):  # 数学片段：① → \textcircled{n}
        nonlocal count; n = CIRCLED_MAP.get(m.group(0)); count += 1; return rf"\textcircled{{{n}}}"
    def wrap_bare(m):  # 非数学片段：裸 \textcircled{n} → \(\textcircled{n}\)
        nonlocal count; inner = m.group(1); count += 1; return rf"\(\\textcircled{{{inner}}}\)"
    parts, last = [], 0
    for mm in _MATH_ENV_PATTERN.finditer(text):
        s,e = mm.span()
        nonmath = text[last:s]
        nonmath = BARE_TEXTCIRCLED_RGX.sub(wrap_bare, nonmath)
        nonmath = CIRCLED_RGX.sub(to_math, nonmath); parts.append(nonmath)
        mathseg = CIRCLED_RGX.sub(in_math, mm.group(0)); parts.append(mathseg)
        last = e
    tail = text[last:]; tail = BARE_TEXTCIRCLED_RGX.sub(wrap_bare, tail); tail = CIRCLED_RGX.sub(to_math, tail); parts.append(tail)
    return "".join(parts), count

# ========================= 单条查找替换/批量规则 =========================
def apply_find_replace(text: str, find_pat: str, repl: str, use_regex: bool, ignore_case: bool, whole_word: bool=False) -> tuple[str,int]:
    if not find_pat: return text, 0
    flags = re.IGNORECASE if ignore_case else 0
    if use_regex:
        pat = find_pat
        if whole_word: pat = r"\b(?:%s)\b" % pat
        rx = re.compile(pat, flags)
    else:
        pat = re.escape(find_pat)
        if whole_word: pat = r"\b%s\b" % pat
        rx = re.compile(pat, flags)
    cnt = 0
    def _r(m: re.Match): nonlocal cnt; cnt += 1; return repl
    return rx.sub(_r, text), cnt

RULES_STORE_PATH = os.path.join(os.path.expanduser("~"), ".convert_math_gui_text_rules.json")

def load_rules() -> list:
    try:
        if os.path.exists(RULES_STORE_PATH):
            with open(RULES_STORE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("rules"), list):
                    return data["rules"]
                if isinstance(data, list):
                    return data
    except: pass
    return []

def save_rules(rules: list):
    try:
        with open(RULES_STORE_PATH, "w", encoding="utf-8") as f:
            json.dump({"rules": rules}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        messagebox.showwarning("保存失败", f"无法写入规则库：\n{e}")

def apply_batch_rules(text: str, rules: list) -> tuple[str,int]:
    total = 0; out = text
    for r in rules:
        out, n = apply_find_replace(out, r.get("find",""), r.get("repl",""),
                                    bool(r.get("regex", False)),
                                    bool(r.get("ignore_case", False)),   # 默认 False
                                    bool(r.get("whole", False)))
        total += n
    return out, total

# ========================= 转换核心 =========================
def convert_content(text: str,
                    skip_fences=True, skip_inlines=True,
                    enable_merge_eq=True, enable_merge_generic=True,
                    replace_symbols=True, remove_all_spaces=False,
                    treat_cat_as_space=True, preserve_heading_space=True,
                    circled_to_textcircled=True,
                    # 单条（可选）
                    find_replace_enabled=False, find_pattern="", replace_text="",
                    find_use_regex=False, find_ignore_case=False, find_whole_word=False,  # 默认 False
                    # 批量（规则库）
                    batch_rules=None):
    text = text.replace("\r\n","\n").replace("\r","\n")
    tmp, fences, inlines = protect_segments(text, skip_fences, skip_inlines)
    stats = dict(fixed_half=0, merge_eq=0, merge_generic=0, block=0, inline=0,
                 latex_symbol_replaced=0, math_spaces_to_braces=0, headings_fixed=0,
                 spaces_removed=0, circled_replaced=0, find_replaced=0, batch_find_replaced=0)

    tmp, n_h = _fix_headings(tmp); stats['headings_fixed']=n_h
    tmp, n_half = FIX_HALF_CLOSED_INLINE_BLOCK.subn(r"$$\1$$", tmp); stats['fixed_half']+=n_half

    if enable_merge_eq:
        while True:
            t2, n = MERGE_EQ_INLINE_SINGLELINE_BLOCK.subn(r"$\1\2$", tmp); stats['merge_eq']+=n
            if n==0: break; tmp=t2
    if enable_merge_generic:
        while True:
            t2, n = MERGE_INLINE_PLUS_SINGLELINE_BLOCK_GENERIC.subn(r"$\1\2$", tmp); stats['merge_generic']+=n
            if n==0: break; tmp=t2

    tmp, n_block = BLOCK_DOLLAR_RGX.subn(lambda m:"\\["+m.group(1)+"\\]", tmp); stats['block']+=n_block
    tmp, n_inline = INLINE_DOLLAR_RGX.subn(r"\\(\1\\)", tmp); stats['inline']+=n_inline

    if replace_symbols:
        tmp, n_sym, n_sp = _process_math_env(tmp); stats['latex_symbol_replaced']=n_sym; stats['math_spaces_to_braces']=n_sp
    if circled_to_textcircled:
        tmp, n_c = replace_circled_numbers(tmp); stats['circled_replaced']=n_c

    if find_replace_enabled and find_pattern:
        tmp, n_fr = apply_find_replace(tmp, find_pattern, replace_text, find_use_regex, find_ignore_case, find_whole_word)
        stats['find_replaced']=n_fr

    if batch_rules:
        tmp, n_b = apply_batch_rules(tmp, batch_rules); stats['batch_find_replaced']=n_b

    if remove_all_spaces:
        tmp, n_rm = _remove_all_spaces_keep_newlines(tmp, treat_cat_as_space, preserve_heading_space); stats['spaces_removed']=n_rm

    tmp = restore_segments(tmp, fences, inlines)
    return tmp, stats

def normalize_double_newlines(s: str):
    s = s.replace("\r\n","\n").replace("\r","\n")
    s = s.replace("\n\n","@@NL@@").replace("\n","\n\n").replace("@@NL@@","\n\n")
    return s

# ========================= 规则弹窗（极简） =========================
class RuleDialog(tk.Toplevel):
    def __init__(self, master, rule=None):
        super().__init__(master)
        self.title("添加规则" if rule is None else "编辑规则")
        self.resizable(False, False)
        self.result = None

        # 默认：ignore_case=False
        r = {"find":"", "repl":"", "regex":False, "ignore_case":False, "whole":False}
        if rule: r.update(rule or {})

        self.var_find = tk.StringVar(value=r["find"])
        self.var_repl = tk.StringVar(value=r["repl"])
        self.var_regex = tk.BooleanVar(value=r["regex"])
        self.var_icase = tk.BooleanVar(value=r["ignore_case"])
        self.var_whole = tk.BooleanVar(value=r["whole"])

        frm = ttk.Frame(self); frm.pack(padx=12, pady=10, fill="both", expand=True)
        ttk.Label(frm, text="查找：").grid(row=0, column=0, sticky="e"); ttk.Entry(frm, textvariable=self.var_find, width=48).grid(row=0, column=1, sticky="ew")
        ttk.Label(frm, text="替换为：").grid(row=1, column=0, sticky="e"); ttk.Entry(frm, textvariable=self.var_repl, width=48).grid(row=1, column=1, sticky="ew", pady=(2,6))
        ttk.Checkbutton(frm, text="正则表达式", variable=self.var_regex).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(frm, text="忽略大小写", variable=self.var_icase).grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(frm, text="匹配整个单词", variable=self.var_whole).grid(row=4, column=1, sticky="w")

        btns = ttk.Frame(self); btns.pack(padx=12, pady=(0,10), fill="x")
        ttk.Button(btns, text="保存", command=self.on_save).pack(side="right")
        ttk.Button(btns, text="取消", command=self.on_cancel).pack(side="right", padx=6)

        self.grab_set(); self.protocol("WM_DELETE_WINDOW", self.on_cancel)

    def on_save(self):
        if not self.var_find.get():
            messagebox.showwarning("无效规则", "“查找”不能为空"); return
        self.result = {
            "find": self.var_find.get(),
            "repl": self.var_repl.get(),
            "regex": self.var_regex.get(),
            "ignore_case": self.var_icase.get(),
            "whole": self.var_whole.get(),
        }
        self.destroy()

    def on_cancel(self):
        self.result = None; self.destroy()

# ========================= 主应用 =========================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Math Delimiter Converter  ($…$/$$…$$ → \\(…\\)/\\[…\\])")
        self.geometry("1200x840")

        # 规则库
        self.rules: list[dict] = load_rules()

        # 全局选项
        self.var_skip_fence = tk.BooleanVar(value=True)
        self.var_skip_inline = tk.BooleanVar(value=True)
        self.var_double_nl = tk.BooleanVar(value=True)
        self.var_merge_eq = tk.BooleanVar(value=True)
        self.var_merge_generic = tk.BooleanVar(value=True)
        self.var_replace_symbols = tk.BooleanVar(value=True)
        self.var_circled_to_textcircled = tk.BooleanVar(value=True)
        self.var_remove_spaces = tk.BooleanVar(value=False)
        self.var_cat_as_space = tk.BooleanVar(value=True)
        self.var_preserve_heading_space = tk.BooleanVar(value=True)

        # 单条查找替换（默认忽略大小写=不勾选）
        self.var_find_enabled = tk.BooleanVar(value=False)
        self.var_find_regex = tk.BooleanVar(value=False)
        self.var_find_icase = tk.BooleanVar(value=False)   # 改为 False
        self.var_find_whole = tk.BooleanVar(value=False)
        self.var_find_pat = tk.StringVar(value="")
        self.var_find_repl = tk.StringVar(value="")

        # ===== 顶部选项 =====
        top = ttk.Panedwindow(self, orient="horizontal"); top.pack(fill="x", padx=12, pady=8)
        basic = ttk.Labelframe(top, text="基础选项"); adv = ttk.Labelframe(top, text="高级处理")
        top.add(basic, weight=1); top.add(adv, weight=1)

        row = 0
        ttk.Checkbutton(basic, text="跳过 fenced code（```...```）", variable=self.var_skip_fence).grid(row=row, column=0, sticky="w"); 
        ttk.Checkbutton(basic, text="跳过内联代码（`...`）", variable=self.var_skip_inline).grid(row=row, column=1, sticky="w"); row += 1
        ttk.Checkbutton(basic, text="单换行→双换行（段落空一行）", variable=self.var_double_nl).grid(row=row, column=0, sticky="w")
        ttk.Checkbutton(basic, text="启用 等号场景合并", variable=self.var_merge_eq).grid(row=row, column=1, sticky="w"); row += 1
        ttk.Checkbutton(basic, text="启用 兜底通用合并", variable=self.var_merge_generic).grid(row=row, column=0, sticky="w")
        ttk.Checkbutton(basic, text="数学环境：符号替换 + 空格→{}", variable=self.var_replace_symbols).grid(row=row, column=1, sticky="w"); row += 1
        ttk.Checkbutton(basic, text="①..⑳/⓪ → \\textcircled{n}", variable=self.var_circled_to_textcircled).grid(row=row, column=0, sticky="w")

        row = 0
        ttk.Checkbutton(adv, text="删除所有空白（保留换行）", variable=self.var_remove_spaces).grid(row=row, column=0, sticky="w")
        ttk.Checkbutton(adv, text="删除时把 😺 当作空格", variable=self.var_cat_as_space).grid(row=row, column=1, sticky="w"); row += 1
        ttk.Checkbutton(adv, text="删除空白时保留 ##/###/#### 后的一格空白", variable=self.var_preserve_heading_space).grid(row=row, column=0, columnspan=2, sticky="w")

        # 单条查找替换（可选）
        single = ttk.LabelFrame(self, text="查找并替换（单条，可选）"); single.pack(fill="x", padx=12, pady=(0,8))
        single.columnconfigure(1, weight=1)
        ttk.Checkbutton(single, text="启用", variable=self.var_find_enabled).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(single, text="正则", variable=self.var_find_regex).grid(row=0, column=1, sticky="w")
        ttk.Checkbutton(single, text="忽略大小写", variable=self.var_find_icase).grid(row=0, column=2, sticky="w")
        ttk.Checkbutton(single, text="整词", variable=self.var_find_whole).grid(row=0, column=3, sticky="w")
        ttk.Label(single, text="查找：").grid(row=1, column=0, sticky="e"); ttk.Entry(single, textvariable=self.var_find_pat).grid(row=1, column=1, columnspan=3, sticky="ew", padx=6)
        ttk.Label(single, text="替换为：").grid(row=2, column=0, sticky="e"); ttk.Entry(single, textvariable=self.var_find_repl).grid(row=2, column=1, columnspan=3, sticky="ew", padx=6)

        # ===== 规则库（极简卡片）=====
        card = ttk.LabelFrame(self, text="查找和替换（规则库）"); card.pack(fill="x", padx=12, pady=(0,8))
        toolbar = ttk.Frame(card); toolbar.pack(fill="x", padx=8, pady=6)
        ttk.Button(toolbar, text="添加规则", command=self.add_rule).pack(side="left")
        ttk.Button(toolbar, text="运行选中", command=self.run_selected_rules).pack(side="left", padx=6)
        ttk.Button(toolbar, text="全部运行", command=self.run_all_rules).pack(side="left")
        ttk.Button(toolbar, text="删除选中", command=self.delete_selected_rules).pack(side="left", padx=6)
        ttk.Button(toolbar, text="全选", command=self.select_all_rules).pack(side="left")
        ttk.Button(toolbar, text="取消全选", command=self.clear_selection).pack(side="left", padx=6)

        # 列表（多选）
        self.tree = ttk.Treeview(card, columns=("disp","flags"), show="headings", selectmode="extended", height=7)
        self.tree.heading("disp", text="规则（查找 -> 替换）")
        self.tree.heading("flags", text="选项")
        self.tree.column("disp", width=820, anchor="w"); self.tree.column("flags", width=180, anchor="w")
        self.tree.pack(fill="x", padx=8, pady=(0,8))
        self.tree.bind("<Double-1>", lambda e: self.edit_selected_rule())
        self.refresh_tree()

        # ===== 主按钮/状态/输入输出 =====
        btns = ttk.Frame(self); btns.pack(fill="x", padx=12, pady=6)
        ttk.Button(btns, text="转换（Ctrl+Enter）", command=self.on_convert).pack(side="left")
        ttk.Button(btns, text="清空输入", command=lambda: self.txt_in.delete("1.0","end")).pack(side="left", padx=8)
        ttk.Button(btns, text="复制输出", command=self.copy_output).pack(side="left")
        ttk.Button(btns, text="交换输入/输出", command=self.swap_io).pack(side="left", padx=8)
        self.lbl_stats = ttk.Label(self, text="就绪"); self.lbl_stats.pack(anchor="w", padx=12, pady=4)

        paned = ttk.Panedwindow(self, orient="horizontal"); paned.pack(fill="both", expand=True, padx=12, pady=8)
        frm_in = ttk.Labelframe(paned, text="输入（粘贴原文）")
        self.txt_in = tk.Text(frm_in, wrap="word", undo=True)
        sb_in = ttk.Scrollbar(frm_in, command=self.txt_in.yview); self.txt_in.configure(yscrollcommand=sb_in.set)
        self.txt_in.pack(side="left", fill="both", expand=True); sb_in.pack(side="right", fill="y")
        paned.add(frm_in, weight=1)

        frm_out = ttk.Labelframe(paned, text="输出（转换结果）")
        self.txt_out = tk.Text(frm_out, wrap="word", undo=True)
        sb_out = ttk.Scrollbar(frm_out, command=self.txt_out.yview); self.txt_out.configure(yscrollcommand=sb_out.set)
        self.txt_out.pack(side="left", fill="both", expand=True); sb_out.pack(side="right", fill="y")
        paned.add(frm_out, weight=1)

        self.bind("<Control-Return>", lambda e: self.on_convert())
        self.bind("<Control-Enter>",  lambda e: self.on_convert())

    # ---------- 规则库操作 ----------
    def flags_str(self, r: dict) -> str:
        tags = []
        if r.get("regex", False): tags.append("[re]")
        if r.get("ignore_case", False): tags.append("[ic]")  # 默认 False
        if r.get("whole", False): tags.append("[ww]")
        return " ".join(tags)

    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rules):
            disp = f"{r.get('find','')} -> {r.get('repl','')}"
            self.tree.insert("", "end", iid=str(i), values=(disp, self.flags_str(r)))

    def add_rule(self):
        dlg = RuleDialog(self); self.wait_window(dlg)
        if dlg.result:
            self.rules.append(dlg.result); save_rules(self.rules); self.refresh_tree()

    def edit_selected_rule(self):
        sel = self.tree.selection()
        if not sel: return
        idx = int(sel[0])
        dlg = RuleDialog(self, self.rules[idx]); self.wait_window(dlg)
        if dlg.result:
            self.rules[idx] = dlg.result; save_rules(self.rules); self.refresh_tree()

    def get_selected_indices(self):
        return [int(iid) for iid in self.tree.selection()]

    def select_all_rules(self):
        self.tree.selection_set(self.tree.get_children())

    def clear_selection(self):
        self.tree.selection_remove(self.tree.get_children())

    def delete_selected_rules(self):
        idxs = sorted(self.get_selected_indices(), reverse=True)
        if not idxs: return
        if not messagebox.askyesno("确认", f"删除选中的 {len(idxs)} 条规则？"): return
        for i in idxs: del self.rules[i]
        save_rules(self.rules); self.refresh_tree()

    def run_selected_rules(self):
        idxs = self.get_selected_indices()
        if not idxs:
            messagebox.showinfo("提示","请先选择规则。"); return
        src = self.txt_in.get("1.0","end-1c")
        ordered = [self.rules[i] for i in idxs]  # 按界面顺序
        out, n = apply_batch_rules(src, ordered)
        self.txt_out.delete("1.0","end"); self.txt_out.insert("1.0", out)
        self.lbl_stats.config(text=f"已运行选中规则：替换 {n}")

    def run_all_rules(self):
        if not self.rules:
            messagebox.showinfo("提示","暂无规则。"); return
        src = self.txt_in.get("1.0","end-1c")
        out, n = apply_batch_rules(src, self.rules)
        self.txt_out.delete("1.0","end"); self.txt_out.insert("1.0", out)
        self.lbl_stats.config(text=f"全部运行完成：替换 {n}")

    # ---------- 转换 ----------
    def on_convert(self):
        try:
            src = self.txt_in.get("1.0","end-1c")
            if not src.strip():
                messagebox.showinfo("提示","请输入要转换的文本。"); return
            new_text, stats = convert_content(
                src,
                skip_fences=self.var_skip_fence.get(),
                skip_inlines=self.var_skip_inline.get(),
                enable_merge_eq=self.var_merge_eq.get(),
                enable_merge_generic=self.var_merge_generic.get(),
                replace_symbols=self.var_replace_symbols.get(),
                remove_all_spaces=self.var_remove_spaces.get(),
                treat_cat_as_space=self.var_cat_as_space.get(),
                preserve_heading_space=self.var_preserve_heading_space.get(),
                circled_to_textcircled=self.var_circled_to_textcircled.get(),
                # 单条（可选）
                find_replace_enabled=self.var_find_enabled.get(),
                find_pattern=self.var_find_pat.get(),
                replace_text=self.var_find_repl.get(),
                find_use_regex=self.var_find_regex.get(),
                find_ignore_case=self.var_find_icase.get(),   # 默认 False
                find_whole_word=self.var_find_whole.get(),
                # 批量：规则库（按顺序）
                batch_rules=self.rules
            )
            if self.var_double_nl.get(): new_text = normalize_double_newlines(new_text)
            self.txt_out.delete("1.0","end"); self.txt_out.insert("1.0", new_text)
            self.lbl_stats.config(text=(f"完成：标题修复 {stats['headings_fixed']}；半闭合 {stats['fixed_half']}；"
                                        f"等号合并 {stats['merge_eq']}；通用合并 {stats['merge_generic']}；"
                                        f"块级→\\[\\] {stats['block']}；行内→\\(\\) {stats['inline']}；"
                                        f"符号替换 {stats['latex_symbol_replaced']}；空格→{{}} {stats['math_spaces_to_braces']}；"
                                        f"①..⑳ {stats['circled_replaced']}；单条替换 {stats['find_replaced']}；"
                                        f"批量替换 {stats['batch_find_replaced']}；删除空白 {stats['spaces_removed']}"))
        except Exception:
            err = traceback.format_exc()
            try: messagebox.showerror("发生错误", err)
            finally: print(err)

    # ---------- 杂项 ----------
    def copy_output(self):
        t = self.txt_out.get("1.0","end-1c")
        if not t: messagebox.showinfo("提示","输出为空"); return
        self.clipboard_clear(); self.clipboard_append(t); self.update()
        messagebox.showinfo("已复制","输出内容已复制到剪贴板。")

    def swap_io(self):
        a = self.txt_in.get("1.0","end-1c"); b = self.txt_out.get("1.0","end-1c")
        self.txt_in.delete("1.0","end"); self.txt_out.delete("1.0","end")
        self.txt_in.insert("1.0", b); self.txt_out.insert("1.0", a)

if __name__ == "__main__":
    try:
        App().mainloop()
    except Exception:
        err = traceback.format_exc()
        try: messagebox.showerror("启动失败", err)
        finally: print(err)
