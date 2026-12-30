#!/usr/bin/env python3
"""
UI 层 - 进度条、表格、交互组件

提供终端友好的输出工具：进度条、对齐表格（中英文混排对齐）、
确认/选择交互。所有函数均无外部依赖，兼容 Windows/Linux/Mac 终端。
"""
import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc/__pycache__（交付防护）

import unicodedata


# ── 显示宽度（中英文混排对齐）──
def display_width(s) -> int:
    """计算字符串的显示宽度（中文占2，英文占1）"""
    s = str(s)
    w = 0
    for c in s:
        w += 2 if unicodedata.east_asian_width(c) in ('W', 'F') else 1
    return w


def pad(s, width: int) -> str:
    """按显示宽度左对齐填充空格"""
    s = str(s)
    return s + ' ' * max(0, width - display_width(s))


def truncate(s, max_width: int) -> str:
    """按显示宽度截断（超出加…）"""
    s = str(s)
    if display_width(s) <= max_width:
        return s
    result = ''
    cur = 0
    for c in s:
        cw = 2 if unicodedata.east_asian_width(c) in ('W', 'F') else 1
        if cur + cw > max_width - 1:
            return result + '…'
        result += c
        cur += cw
    return result


# ── 提示消息 ──
def success(msg):  print(f"✅ {msg}")
def error(msg):    print(f"❌ {msg}")
def warn(msg):     print(f"⚠️  {msg}")
def info(msg):     print(f"ℹ️  {msg}")
def step(msg):     print(f"👉 {msg}")


# ── 进度条 ──
def progress_bar(current, total, label="", width=30):
    """显示进度条：████████░░░░ 65.0% [12/30] label"""
    if total <= 0:
        return
    pct = min(current / total, 1.0)
    filled = int(width * pct)
    bar = '█' * filled + '░' * (width - filled)
    line = f"\r  {bar} {pct:6.1%} [{current}/{total}] {truncate(label, 30)}"
    sys.stdout.write(line)
    sys.stdout.flush()
    if current >= total:
        print()  # 完成后换行


def section(title):
    """打印分节标题"""
    print()
    print("━" * 70)
    print(f"  {title}")
    print("━" * 70)


# ── 表格 ──
def table(headers, rows, min_width=6):
    """对齐表格（自动计算列宽，中英文混排对齐）"""
    if not rows:
        print("  （无数据）")
        return
    headers = [str(h) for h in headers]
    # 计算每列宽度
    col_count = len(headers)
    widths = [display_width(h) for h in headers]
    for r in rows:
        for i in range(col_count):
            cell = str(r[i]) if i < len(r) else ""
            widths[i] = max(widths[i], display_width(cell))
    widths = [max(w, min_width) for w in widths]
    # 限制单列最大宽度
    widths = [min(w, 50) for w in widths]

    def row_line(cells):
        parts = [pad(truncate(c, widths[i]), widths[i]) for i, c in enumerate(cells)]
        return "  " + "  ".join(parts)

    sep_len = sum(widths) + 2 * (col_count - 1)
    print(row_line(headers))
    print("  " + "─" * sep_len)
    for r in rows:
        print(row_line([str(r[i]) if i < len(r) else "" for i in range(col_count)]))


# ── 交互组件 ──
def confirm(prompt, default=True):
    """y/n 确认，返回 bool"""
    hint = "[Y/n]" if default else "[y/N]"
    try:
        ans = input(f"{prompt} {hint}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return default
    if not ans:
        return default
    return ans in ("y", "yes", "是", "ok")


def choose(prompt, options, allow_cancel=True):
    """编号选择，返回选中索引（0-based）；取消返回 -1"""
    print(f"\n{prompt}")
    for i, opt in enumerate(options, 1):
        print(f"  {i}. {opt}")
    cancel_hint = "，0=取消" if allow_cancel else ""
    try:
        ans = input(f"选择 (1-{len(options)}{cancel_hint}): ").strip()
    except (EOFError, KeyboardInterrupt):
        return -1
    if allow_cancel and (not ans or ans == "0"):
        return -1
    try:
        idx = int(ans) - 1
        if 0 <= idx < len(options):
            return idx
    except ValueError:
        pass
    warn("无效选择")
    return -1


def input_with_default(prompt, default=""):
    """带默认值的输入"""
    hint = f" [{default}]" if default else ""
    try:
        ans = input(f"{prompt}{hint}: ").strip()
    except (EOFError, KeyboardInterrupt):
        return default
    return ans if ans else default


def parse_chapter_range(spec, total):
    """解析章节范围 '1-10' / '5' / '1-3,7,9-12'，返回章节号列表（去重保序）"""
    if not spec:
        return list(range(1, total + 1))
    result = []
    for part in spec.split(','):
        part = part.strip()
        if '-' in part:
            try:
                a, b = part.split('-', 1)
                start, end = int(a), int(b)
                result.extend(range(start, end + 1))
            except ValueError:
                continue
        else:
            try:
                result.append(int(part))
            except ValueError:
                continue
    # 修复：重叠范围（如 '1-3,2-4'）会导致重复导出/重复爬取，去重保序并限合法区间
    seen = set()
    uniq = []
    for n in result:
        if 1 <= n <= total and n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq
