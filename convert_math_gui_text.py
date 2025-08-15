# convert_math_gui_text.py
# -*- coding: utf-8 -*-
r"""
Markdown/LaTeX 数学分隔符转换器：
- $...$  → \( ... \)
- $$...$$ → \[ ... \]

功能与修复（摘要）：
1) 半闭合修复：$$...$ → $$...$$（防止 =\[ / ]\underline 等撕裂）
2) 等号场景预合并（稳健）：$...= $$X$$ → $...=X$
3) 兜底通用合并：$... $$X$$ → $...X$
4) 保护 ```fenced code``` 与 `inline code`
5) 选项：跳过fence/inline、单换行→双换行（默认启用）
6) 数学环境：\times/\div/… → 原符号；空格/Tab → {}
7) 标题修复：移除 ##/###/#### 内部空格；标记后恰好一个空格；去掉标题行尾多余空白
8) 删除空白（可选）：删除除换行外的一切空白字符（空格/Tab/NBSP/全角空格等）
   - 可选：删除时把 😺 当作空格；可选：保留标题##/###/####后的一格空白
9) circled 序号：①..⑳/⓪ → \textcircled{n}（可选）
10) 查找并替换（可选）：支持正则/纯文本、可选区分大小写
"""
import re
import sys
import os
import traceback
import tkinter as tk
from tkinter import ttk, messagebox

# =========================
# 保护片段
# =========================
INLINE_CODE_RGX = re.compile(r"`[^`\n]*?`")             # 单行 `...`
FENCED_CODE_BLOCK_RGX = re.compile(r"```[\s\S]*?```")   # 多行 ```...```

PH_FENCE = "@@FENCE{}@@"
PH_INLINE = "@@CODE{}@@"

def protect_segments(text: str, protect_fence=True, protect_inline=True):
    """把 fenced code 与内联代码替换成占位，避免被正则误改"""
    fences, inlines = [], []
    if protect_fence:
        def _rf(m):
            fences.append(m.group(0))
            return PH_FENCE.format(len(fences)-1)
        text = FENCED_CODE_BLOCK_RGX.sub(_rf, text)
    if protect_inline:
        def _ri(m):
            inlines.append(m.group(0))
            return PH_INLINE.format(len(inlines)-1)
        text = INLINE_CODE_RGX.sub(_ri, text)
    return text, fences, inlines

def restore_segments(text: str, fences, inlines):
    text = re.sub(r"@@CODE(\d+)@@", lambda m: inlines[int(m.group(1))], text)
    text = re.sub(r"@@FENCE(\d+)@@", lambda m: fences[int(m.group(1))], text)
    return text

# =========================
# 关键正则（合并/修复）
# =========================
MERGE_EQ_INLINE_SINGLELINE_BLOCK = re.compile(
    r"\$"               # 单个 $ 起
    r"([^$\n]*?=)"      # 捕获到等号为止（不跨行、且不含 $）
    r"[ \t]*\n?[ \t]*"  # 等号与 $$ 之间允许空格/至多一个换行
    r"\$\$"             # $$ 起
    r"([^\n]*?)"        # 单行内容
    r"\$\$"             # $$ 止
)

MERGE_INLINE_PLUS_SINGLELINE_BLOCK_GENERIC = re.compile(
    r"(?<!\\)(?<!\$)\$"
    r"([^$\n]*?)"
    r"[ \t]*\n?[ \t]*"
    r"\$\$"
    r"([^\n]*?)"
    r"\$\$(?!\$)"
)

# 半闭合修复（修正）：避免把 $$...$$ 误判为 $$...$
FIX_HALF_CLOSED_INLINE_BLOCK = re.compile(r"(?<!\\)\$\$([^$\n]*?)\$(?!\$)")

# 块级 $$...$$（单/多行），避免与 $$$ 黏连
BLOCK_DOLLAR_RGX = re.compile(r"(?<!\\)\$\$([\s\S]*?)\$\$(?!\$)")

# 行内 $...$（不跨行），避免与 $$ 黏连，避免转义 \$ 被误判
INLINE_DOLLAR_RGX = re.compile(r"(?<!\\)(?<!\$)\$([^$\n]+?)\$(?!\$)")

# =========================
# 标题修复（允许行首最多 3 个缩进空格）
# 需求：# 与 # 之间不能有空格；仅处理 ##/###/####；标记后恰好一个空格；去掉行尾空白
HEADING_FIX_PATTERN = re.compile(r'^([ ]{0,3})([# \t]{2,})(.*)$', re.MULTILINE)

def _fix_headings(text: str) -> tuple[str, int]:
    """修复 ##/###/####：移除标记内部空格，标记后恰好一个空格；去掉标题行尾空白。"""
    count = 0
    def repl(m: re.Match) -> str:
        nonlocal count
        indent, marker_raw, rest = m.group(1), m.group(2), m.group(3)
        marker = re.sub(r"[ \t]", "", marker_raw)   # 删掉 # 之间的空白
        num_hash = marker.count("#")
        if num_hash < 2 or num_hash > 4:
            return (indent + marker_raw + rest).rstrip()

        rest_clean = rest.lstrip().rstrip()
        if rest_clean:
            out = f"{indent}{'#'*num_hash} {rest_clean}"
        else:
            out = f"{indent}{'#'*num_hash}"
        if out != m.group(0).rstrip():
            count += 1
        return out
    new_text = HEADING_FIX_PATTERN.sub(repl, text)
    return new_text, count

# =========================
# 数学环境处理：符号替换 + 空格→{}
# =========================
LATEX_TO_SYMBOL = {
    r"\div": "÷",
    r"\times": "×",
    r"\ast": "*",
    r"\leqslant": "≤",
    r"\geqslant": "≥",
    r"\neq": "≠",
    r"\leq": "≤",
    r"\geq": "≥",
    r"\pm": "±",
}
_LATEX_CMD_PATTERN = re.compile(r"\\(div|times|ast|leqslant|geqslant|neq|leq|geq|pm)\b")
_MATH_ENV_PATTERN = re.compile(r"(\\\([^)]*?\\\))|(\\\[[\s\S]*?\\\])", re.DOTALL)
_WHITESPACE_IN_MATH = re.compile(r"[ \t]+")

def _process_math_env(text: str) -> tuple[str, int, int]:
    """
    处理数学环境：
      1) 将指定的 LaTeX 命令替换成原符号
      2) 将空格/Tab 替换为 {}（连续空白 -> 对应数量的 {}）
    返回: (new_text, replaced_cmd_count, spaces_to_braces_count)
    """
    total_cmd = 0
    total_spaces = 0

    def replace_in_one_math_env(m: re.Match) -> str:
        nonlocal total_cmd, total_spaces
        seg = m.group(0)

        # 1) 符号替换
        def cmd_repl(mc: re.Match) -> str:
            cmd = "\\" + mc.group(1)
            repl = LATEX_TO_SYMBOL.get(cmd)
            return repl if repl is not None else mc.group(0)
        seg, n_cmd = _LATEX_CMD_PATTERN.subn(cmd_repl, seg)
        total_cmd += n_cmd

        # 2) 空格/Tab → {}
        def ws_repl(wm: re.Match) -> str:
            nonlocal total_spaces
            n = len(wm.group(0))
            total_spaces += n
            return "{}" * n
        seg = _WHITESPACE_IN_MATH.sub(ws_repl, seg)

        return seg

    new_text = _MATH_ENV_PATTERN.sub(replace_in_one_math_env, text)
    return new_text, total_cmd, total_spaces

# =========================
# 删除空白 / 特殊占位
# =========================
REMOVE_WS_EXCEPT_NL = re.compile(r"[^\S\n]+")
CAT_FACE = "😺"
HEADING_ONE_SPACE_PH = "@@HS@@"
HEADING_AFTER_PATTERN = re.compile(r"^([ ]{0,3})(#{2,4})[ \t]+", re.MULTILINE)

def _remove_all_spaces_keep_newlines(text: str,
                                     treat_cat_as_space: bool = True,
                                     preserve_heading_space: bool = True) -> tuple[str, int]:
    """删除除换行外的所有空白；可选把 😺 也删掉；可选保留标题 ##/###/#### 后的一格空格。"""
    removed = 0
    t = text
    if preserve_heading_space:
        def _ph(m: re.Match) -> str:
            return f"{m.group(1)}{m.group(2)}{HEADING_ONE_SPACE_PH}"
        t = HEADING_AFTER_PATTERN.sub(_ph, t)

    for m in REMOVE_WS_EXCEPT_NL.finditer(t):
        removed += len(m.group(0))
    t = REMOVE_WS_EXCEPT_NL.sub("", t)

    if treat_cat_as_space:
        removed += t.count(CAT_FACE)
        t = t.replace(CAT_FACE, "")

    if preserve_heading_space:
        t = t.replace(HEADING_ONE_SPACE_PH, " ")
    return t, removed

# =========================
# circled 数字 → \textcircled{n}
# =========================
CIRCLED_MAP = {chr(code): str(i+1) for i, code in enumerate(range(0x2460, 0x2474))}  # ①=1 .. ⑳=20
CIRCLED_MAP[chr(0x24EA)] = "0"  # ⓪
CIRCLED_RGX = re.compile(r"[\u2460-\u2473\u24EA]")

def replace_circled_numbers(text: str) -> tuple[str, int]:
    count = 0
    def _repl(m: re.Match) -> str:
        nonlocal count
        ch = m.group(0)
        n = CIRCLED_MAP.get(ch)
        count += 1
        return rf"\textcircled{{{n}}}"
    return CIRCLED_RGX.sub(_repl, text), count

# =========================
# 查找并替换（正则/纯文本，可选区分大小写）
# =========================
def apply_find_replace(text: str, find_pat: str, repl: str,
                       use_regex: bool, case_sensitive: bool) -> tuple[str, int]:
    """返回 (new_text, replace_count)。为避免反斜杠转义问题，使用 lambda 常量替换。"""
    if not find_pat:
        return text, 0
    flags = 0 if case_sensitive else re.IGNORECASE
    if use_regex:
        rx = re.compile(find_pat, flags)
    else:
        rx = re.compile(re.escape(find_pat), flags)
    count = 0
    def _repl(m: re.Match) -> str:
        nonlocal count
        count += 1
        return repl
    return rx.sub(_repl, text), count

# =========================
# 转换核心
# =========================
def convert_content(text: str,
                    skip_fences: bool = True,
                    skip_inlines: bool = True,
                    enable_merge_eq: bool = True,
                    enable_merge_generic: bool = True,
                    replace_symbols: bool = True,
                    remove_all_spaces: bool = False,
                    treat_cat_as_space: bool = True,
                    preserve_heading_space: bool = True,
                    circled_to_textcircled: bool = True,
                    find_replace_enabled: bool = False,
                    find_pattern: str = "",
                    replace_text: str = "",
                    find_use_regex: bool = False,
                    find_case_sensitive: bool = True):
    """
    返回：new_text, stats(dict)
    stats:
      fixed_half, merge_eq, merge_generic, block, inline,
      latex_symbol_replaced, math_spaces_to_braces, headings_fixed,
      spaces_removed, circled_replaced, find_replaced
    """
    # 1) 归一化换行
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # 2) 保护片段
    tmp, fences, inlines = protect_segments(text, skip_fences, skip_inlines)

    stats = dict(
        fixed_half=0, merge_eq=0, merge_generic=0,
        block=0, inline=0,
        latex_symbol_replaced=0, math_spaces_to_braces=0,
        headings_fixed=0, spaces_removed=0,
        circled_replaced=0, find_replaced=0
    )

    # 2.5) 标题修复
    tmp, n_hfix = _fix_headings(tmp)
    stats['headings_fixed'] = n_hfix

    # 3a) 半闭合修复
    tmp, n_half = FIX_HALF_CLOSED_INLINE_BLOCK.subn(r"$$\1$$", tmp)
    stats['fixed_half'] += n_half

    # 3b) 等号场景预合并
    if enable_merge_eq:
        while True:
            tmp2, n_merge = MERGE_EQ_INLINE_SINGLELINE_BLOCK.subn(r"$\1\2$", tmp)
            stats['merge_eq'] += n_merge
            if n_merge == 0:
                break
            tmp = tmp2

    # 3c) 兜底通用合并
    if enable_merge_generic:
        while True:
            tmp2, n_merge2 = MERGE_INLINE_PLUS_SINGLELINE_BLOCK_GENERIC.subn(r"$\1\2$", tmp)
            stats['merge_generic'] += n_merge2
            if n_merge2 == 0:
                break
            tmp = tmp2

    # 4) 块级 $$...$$ → \[...\]
    def block_sub(m):
        inner = m.group(1)
        return "\\[" + inner + "\\]"
    tmp, n_block = BLOCK_DOLLAR_RGX.subn(block_sub, tmp)
    stats['block'] += n_block

    # 5) 行内 $...$ → \(...\)
    tmp, n_inline = INLINE_DOLLAR_RGX.subn(r"\\(\1\\)", tmp)
    stats['inline'] += n_inline

    # 5.5) 数学环境：符号替换 + 空格→ {}
    if replace_symbols:
        tmp, n_sym, n_spaces = _process_math_env(tmp)
        stats['latex_symbol_replaced'] = n_sym
        stats['math_spaces_to_braces'] = n_spaces

    # 5.6) circled 数字
    if circled_to_textcircled:
        tmp, n_circ = replace_circled_numbers(tmp)
        stats['circled_replaced'] = n_circ

    # 5.7) 查找并替换（在删除空白之前执行）
    if find_replace_enabled and find_pattern:
        tmp, n_fr = apply_find_replace(
            tmp, find_pattern, replace_text,
            use_regex=find_use_regex, case_sensitive=find_case_sensitive
        )
        stats['find_replaced'] = n_fr

    # 5.8) 删除所有空白（保留换行；可选保留标题后的空格；可选把😺当作空格）
    if remove_all_spaces:
        tmp, n_removed = _remove_all_spaces_keep_newlines(
            tmp,
            treat_cat_as_space=treat_cat_as_space,
            preserve_heading_space=preserve_heading_space
        )
        stats['spaces_removed'] = n_removed

    # 6) 还原保护
    tmp = restore_segments(tmp, fences, inlines)
    return tmp, stats

def normalize_double_newlines(s: str):
    """把所有单换行统一成“双换行”（空一行）"""
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\n\n", "@@NL@@")
    s = s.replace("\n", "\n\n")
    s = s.replace("@@NL@@", "\n\n")
    return s

# =========================
# 全局异常日志
# =========================
def _log_excepthook(exc_type, exc, tb):
    try:
        with open(os.path.join(os.path.dirname(__file__), "error_log.txt"), "w", encoding="utf-8") as f:
            f.write("".join(traceback.format_exception(exc_type, exc, tb)))
    finally:
        try:
            messagebox.showerror("程序异常", "已写入 error_log.txt")
        except Exception:
            pass
sys.excepthook = _log_excepthook

# =========================
# GUI
# =========================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Math Delimiter Converter  ($…$/$$…$$ → \\(…\\)/\\[…\\])")
        self.geometry("1320x880")

        # ---- 选项：变量
        self.var_skip_fence = tk.BooleanVar(value=True)
        self.var_skip_inline = tk.BooleanVar(value=True)
        self.var_double_nl = tk.BooleanVar(value=True)   # 默认启用：单换行→双换行
        self.var_merge_eq = tk.BooleanVar(value=True)
        self.var_merge_generic = tk.BooleanVar(value=True)
        self.var_replace_symbols = tk.BooleanVar(value=True)
        self.var_circled_to_textcircled = tk.BooleanVar(value=True)  # ①..⑳ → \textcircled{}
        self.var_remove_spaces = tk.BooleanVar(value=False)          # 删除空白（保留换行）
        self.var_cat_as_space = tk.BooleanVar(value=True)            # 😺 当作空格删
        self.var_preserve_heading_space = tk.BooleanVar(value=True)  # 保留标题后的空格

        # Find/Replace 相关
        self.var_find_enabled = tk.BooleanVar(value=False)
        self.var_find_regex = tk.BooleanVar(value=False)
        self.var_find_case = tk.BooleanVar(value=True)
        self.var_find_pat = tk.StringVar(value="")
        self.var_find_repl = tk.StringVar(value="")

        # ---- 选项排版：左右两列分组
        root_pane = ttk.Panedwindow(self, orient="horizontal"); root_pane.pack(fill="x", padx=12, pady=8)

        basic = ttk.Labelframe(root_pane, text="基础选项")
        adv   = ttk.Labelframe(root_pane, text="高级处理")
        root_pane.add(basic, weight=1)
        root_pane.add(adv,   weight=1)

        # 基础选项（网格）
        row = 0
        ttk.Checkbutton(basic, text="跳过 fenced code（```...```）", variable=self.var_skip_fence).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(basic, text="跳过内联代码（`...`）", variable=self.var_skip_inline).grid(row=row, column=1, sticky="w", padx=6, pady=4); row += 1
        ttk.Checkbutton(basic, text="单换行→双换行（段落空一行）", variable=self.var_double_nl).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(basic, text="启用 等号场景合并", variable=self.var_merge_eq).grid(row=row, column=1, sticky="w", padx=6, pady=4); row += 1
        ttk.Checkbutton(basic, text="启用 兜底通用合并", variable=self.var_merge_generic).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(basic, text="数学环境：符号替换 + 空格→{}", variable=self.var_replace_symbols).grid(row=row, column=1, sticky="w", padx=6, pady=4); row += 1
        ttk.Checkbutton(basic, text="①..⑳/⓪ → \\textcircled{n}", variable=self.var_circled_to_textcircled).grid(row=row, column=0, sticky="w", padx=6, pady=4)

        # 高级处理（网格）
        row = 0
        ttk.Checkbutton(adv, text="删除所有空白（保留换行）", variable=self.var_remove_spaces).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(adv, text="删除时把 😺 当作空格", variable=self.var_cat_as_space).grid(row=row, column=1, sticky="w", padx=6, pady=4); row += 1
        ttk.Checkbutton(adv, text="删除空白时保留 ##/###/#### 后的一格空白", variable=self.var_preserve_heading_space).grid(row=row, column=0, columnspan=2, sticky="w", padx=6, pady=4); row += 1

        # 查找并替换区域
        fr = ttk.LabelFrame(adv, text="查找并替换")
        fr.grid(row=row, column=0, columnspan=2, sticky="nsew", padx=6, pady=6)
        fr.columnconfigure(1, weight=1)

        ttk.Checkbutton(fr, text="启用查找并替换", variable=self.var_find_enabled).grid(row=0, column=0, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(fr, text="正则", variable=self.var_find_regex).grid(row=0, column=1, sticky="w", padx=6, pady=4)
        ttk.Checkbutton(fr, text="区分大小写", variable=self.var_find_case).grid(row=0, column=2, sticky="w", padx=6, pady=4)

        ttk.Label(fr, text="查找：").grid(row=1, column=0, sticky="e", padx=6, pady=4)
        ttk.Entry(fr, textvariable=self.var_find_pat).grid(row=1, column=1, columnspan=2, sticky="ew", padx=6, pady=4)

        ttk.Label(fr, text="替换为：").grid(row=2, column=0, sticky="e", padx=6, pady=4)
        ttk.Entry(fr, textvariable=self.var_find_repl).grid(row=2, column=1, columnspan=2, sticky="ew", padx=6, pady=4)

        # ---- 按钮区
        btns = ttk.Frame(self); btns.pack(fill="x", padx=12, pady=4)
        ttk.Button(btns, text="转换（Ctrl+Enter）", command=self.on_convert).pack(side="left")
        ttk.Button(btns, text="清空输入", command=lambda: self.txt_in.delete("1.0", "end")).pack(side="left", padx=8)
        ttk.Button(btns, text="复制输出", command=self.copy_output).pack(side="left")
        ttk.Button(btns, text="交换输入/输出", command=self.swap_io).pack(side="left", padx=8)

        self.lbl_stats = ttk.Label(self, text="就绪")
        self.lbl_stats.pack(anchor="w", padx=12, pady=4)

        # ---- 输入/输出分栏
        paned = ttk.Panedwindow(self, orient="horizontal"); paned.pack(fill="both", expand=True, padx=12, pady=8)
        frm_in = ttk.Labelframe(paned, text="输入（粘贴原文）")
        self.txt_in = tk.Text(frm_in, wrap="word", undo=True)
        sb_in = ttk.Scrollbar(frm_in, command=self.txt_in.yview)
        self.txt_in.configure(yscrollcommand=sb_in.set)
        self.txt_in.pack(side="left", fill="both", expand=True)
        sb_in.pack(side="right", fill="y")
        paned.add(frm_in, weight=1)

        frm_out = ttk.Labelframe(paned, text="输出（转换结果）")
        self.txt_out = tk.Text(frm_out, wrap="word", undo=True)
        sb_out = ttk.Scrollbar(frm_out, command=self.txt_out.yview)
        self.txt_out.configure(yscrollcommand=sb_out.set)
        self.txt_out.pack(side="left", fill="both", expand=True)
        sb_out.pack(side="right", fill="y")
        paned.add(frm_out, weight=1)

        # 快捷键
        self.bind("<Control-Return>", lambda e: self.on_convert())
        self.bind("<Control-Enter>",  lambda e: self.on_convert())

        # 演示样例
        self.txt_in.insert("1.0",
            "##标题紧跟文字  \n"
            "##   # 多空格标题    \n"
            "### \t # 带Tab标题 😺\n\n"
            "示例①：\n"
            "设 L 为圆周 $ x^{2} + y^{2} = 9 $, 取逆时针方向, 则\n"
            "$\\int_{L}\\frac{-y}{4x^{2}+y^{2}}dx+\\frac{x}{4x^{2}+y^{2}}dy=$$\\underline{\\quad\\quad}$\n\n"
            "2. 已知区域 $ \\text{D}: x^{2}+y^{2} \\le r^{2}, r>0 $ 求极限 ⑳\n"
            "$\\lim_{r\\to 0}\\frac{\\iint_{D}(e^{x\\mid y}-1)\\,dx\\,dy}{r^{4}}=$$n"
            "\\underline{\\quad\\quad}$\n"
        )

    def on_convert(self):
        try:
            src = self.txt_in.get("1.0", "end-1c")
            if not src.strip():
                messagebox.showinfo("提示", "请输入要转换的文本。")
                return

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
                find_replace_enabled=self.var_find_enabled.get(),
                find_pattern=self.var_find_pat.get(),
                replace_text=self.var_find_repl.get(),
                find_use_regex=self.var_find_regex.get(),
                find_case_sensitive=self.var_find_case.get()
            )

            if self.var_double_nl.get():
                new_text = normalize_double_newlines(new_text)

            self.txt_out.delete("1.0", "end")
            self.txt_out.insert("1.0", new_text)
            self.lbl_stats.config(
                text=(f"完成：标题修复 {stats['headings_fixed']}；"
                      f"半闭合修复 {stats['fixed_half']}；"
                      f"等号合并 {stats['merge_eq']}；"
                      f"通用合并 {stats['merge_generic']}；"
                      f"块级→\\[\\] {stats['block']}；"
                      f"行内→\\(\\) {stats['inline']}；"
                      f"符号替换 {stats['latex_symbol_replaced']}；"
                      f"公式空格→{{}} {stats['math_spaces_to_braces']}；"
                      f"①..⑳→\\textcircled{{}} {stats['circled_replaced']}；"
                      f"查找替换 {stats['find_replaced']}；"
                      f"删除空白 {stats['spaces_removed']}")
            )
        except Exception:
            err = traceback.format_exc()
            try:
                messagebox.showerror("发生错误", err)
            finally:
                print(err)

    def copy_output(self):
        try:
            text = self.txt_out.get("1.0", "end-1c")
            if not text:
                messagebox.showinfo("提示", "输出为空")
                return
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            messagebox.showinfo("已复制", "输出内容已复制到剪贴板。")
        except Exception:
            err = traceback.format_exc()
            try:
                messagebox.showerror("发生错误", err)
            finally:
                print(err)

    def swap_io(self):
        try:
            a = self.txt_in.get("1.0", "end-1c")
            b = self.txt_out.get("1.0", "end-1c")
            self.txt_in.delete("1.0", "end")
            self.txt_out.delete("1.0", "end")
            self.txt_in.insert("1.0", b)
            self.txt_out.insert("1.0", a)
        except Exception:
            err = traceback.format_exc()
            try:
                messagebox.showerror("发生错误", err)
            finally:
                print(err)

if __name__ == "__main__":
    try:
        App().mainloop()
    except Exception:
        err = traceback.format_exc()
        try:
            messagebox.showerror("启动失败", err)
        finally:
            print(err)
