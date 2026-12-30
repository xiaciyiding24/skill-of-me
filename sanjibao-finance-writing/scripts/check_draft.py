#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三报风格写作：离线、可解释的初稿检查器（v2）。

用法：
  py scripts/check_draft.py 稿.md --outlet cs --type d
  py scripts/check_draft.py 稿.md --outlet fund --length 700-1000 --json
  py scripts/check_draft.py 稿.md --outlet cn --type b --strict

定位：只提示机器能数出来的表层信号，不是事实核查器、法律意见或三报官方审稿标准。
      ERROR 应改后再交；WARN 需编辑判断；INFO 只是观察/提醒；所有判断都要人复核。
      退出码：0 无 ERROR（且未触发 --strict）；1 有 ERROR 或严格模式有 WARN；2 输入/参数错误。
v2 变更：--type 不再默认 C；未指定媒体/题型如实标注；Markdown 小标题完整识别；
      红线词的引述/否定语境降级 WARN 并提示核对；标题也查红线；数字比对支持全角/千分位并按边界匹配；
      新增 --length、诱导性用语提示、全角数字提示；检查集中计数，JSON 与文本一致。
v2.0.1 修复：无法按 UTF-8（含 BOM）或 GB18030 解码的文件按读取失败退出码 2 处理（原为未捕获异常退出 1）；
      W_LEAD_FACT 改为核对导语前两句（与提示文案及审稿清单一致，原只核对首句）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

VERSION = "2.0.1"

OUTLET = {
    "cs": {"name": "中国证券报", "title_len": 19.8, "cjk": 1590, "para": 105.5, "exclaim": 0, "question": 2, "number": 22, "subhead": 91, "n": 114},
    "cn": {"name": "上海证券报", "title_len": 26.9, "cjk": 1254, "para": 96.5, "exclaim": 2, "question": 5, "number": 28, "subhead": 44, "n": 74},
    "fund": {"name": "中国基金报", "title_len": 26.1, "cjk": 1112, "para": 80.9, "exclaim": 48, "question": 19, "number": 59, "subhead": 91, "n": 117},
}
TYPE = {
    "a": "A 市场快讯·异动", "b": "B 政策·宏观解读", "c": "C 公司·产业",
    "d": "D 一线实探·深度调研", "e": "E 人物·机构专访", "f": "F 数据榜·服务",
    "g": "G 观察评论·手记", "h": "H 投教·风险提示",
}

# 收益/本金承诺类。命中后默认 ERROR；若在引号内或是明确否定/禁止语境，降为 WARN 让人核对出处。
RED = [
    "稳赚不赔", "稳赚", "保证收益", "保本保收益", "保本保息", "保收益", "保本", "零风险", "无风险套利",
    "绝无风险", "毫无风险", "必涨", "必赚", "躺赚", "旱涝保收", "只涨不跌", "只赚不赔",
    "包赚不赔", "包赚", "保证本金", "本金无忧", "承诺保本", "承诺收益", "承诺回报", "锁定收益",
]
CLICK = [
    "刚刚", "突发", "炸裂", "惊爆", "重磅", "王炸", "全网刷屏", "刷屏了", "大爆发",
    "暴涨", "暴跌", "飙涨", "狂飙", "猛涨", "腰斩", "历史性", "罕见", "彻底", "真相",
    "震惊", "吓人", "太猛", "杀疯", "爆了", "翻倍", "爆卖", "卖爆",
]
VAGUE = [
    "据了解", "据悉", "据知情人士", "知情人士", "业内人士", "有关人士", "相关人士",
    "权威人士", "分析人士", "专家认为", "专家表示", "网传", "据说", "据传",
    "内部人士", "据透露", "消息人士", "有消息称", "据报道", "据媒体报道", "有媒体称",
    "市场人士", "有观点认为", "有分析认为",
]
ABSOLUTE = [
    "史上最", "最强", "最高", "最低", "最大", "唯一", "首个", "首只", "首例",
    "全部", "所有人", "必然", "一定会", "绝对", "100%", "百分之百", "前所未有",
]
CLICHE = [
    "众所周知", "毋庸置疑", "不可否认", "毫无疑问", "在当今", "随着时代", "随着经济",
    "综上所述", "由此可见", "值得一提的是", "不得不说", "赋能", "闭环", "组合拳", "压舱石",
    "新引擎", "新篇章", "新征程", "强心剂", "风向标", "值得注意的是", "保驾护航", "里程碑",
]
FIELD = ["记者实探", "实地探访", "记者走访", "记者调查", "实地调查", "现场探访", "实地走访", "现场走访",
         "记者在现场", "记者看到", "记者注意到", "记者了解到"]
# 诱导性/带节奏用语：只作 WARN 提示，不是违规认定。
INDUCE = ["建议买入", "建议加仓", "建议购买", "推荐买入", "赶紧买", "赶快买", "闭眼买", "无脑买",
          "跟着买就行", "跟着买", "抄底", "满仓", "必买", "最后的机会", "最后机会", "错过不再",
          "错过就没有了", "赶紧上车", "抓紧上车", "快上车"]

NEG_BEFORE = re.compile(r"(?:不得|不能|不可|禁止|严禁|不应|不要|不应该|不是|并非|不等于|并不代表|不代表|杜绝|防止|避免|拒绝|否认|驳斥|澄清|误区|误以为|误认为|抵制|警惕)[^。！？!?\n；;]{0,18}$")
CLAUSE_SPLIT = re.compile(r"[。！？!?\n；;]")
QUOTE_PAIRS = (("“", "”"), ("「", "」"), ("『", "』"), ('"', '"'))


def compact(s):
    return re.sub(r'\s+', '', s)


def nonoverlap_hits(s, words):
    """同一位置优先报最长词，避免“保本保收益”又拆报“保本”。"""
    cand = []
    for w in words:
        for m in re.finditer(re.escape(w), s):
            cand.append((m.start(), m.end(), w))
    out, last_end = [], -1
    for start, end, w in sorted(cand, key=lambda x: (x[0], -(x[1] - x[0]))):
        if start >= last_end:
            out.append((start, end, w))
            last_end = end
    return out


def context_snippet(text, start, end, width=16):
    snip = text[max(0, start - width):min(len(text), end + width)].replace('\n', ' ')
    return '…' + snip + '…'


def in_quote(text, start, end):
    """粗略判断命中是否落在成对引号内。引号不配对时不判为引述，仍按 ERROR 提醒。"""
    for op, cl in QUOTE_PAIRS:
        if op == cl:
            if text.count(op, 0, start) % 2 == 1 and text.find(cl, end) != -1:
                return True
        else:
            last_open = text.rfind(op, 0, start)
            last_close = text.rfind(cl, 0, start)
            if last_open > last_close and text.find(cl, end) != -1:
                return True
    return False


def context_kind(text, start, end):
    """返回 'quote' / 'negation' / None。只认同句（不跨句号、问叹号、分号、换行）的否定。"""
    if in_quote(text, start, end):
        return 'quote'
    before = text[max(0, start - 32):start]
    clause = CLAUSE_SPLIT.split(before)[-1]
    if NEG_BEFORE.search(clause):
        return 'negation'
    return None


def _clean_inline(line):
    line = re.sub(r'!\[[^\]]*\]\([^\)]*\)', '', line)       # 图片删除
    line = re.sub(r'\[([^\]]+)\]\([^\)]*\)', r'\1', line)    # 链接留文字
    line = re.sub(r'https?://\S+', '', line)
    line = re.sub(r'<[^>]+>', '', line)
    line = line.replace('**', '').replace('__', '').replace(chr(96), '')
    return line


def _looks_like_subhead(line, was_bullet=False):
    """保守判断非 Markdown 的独立小标题：短、无句末标点、非图表注/表项。"""
    if was_bullet:
        return False
    if not (3 <= len(line) <= 34):
        return False
    if re.search(r'[。！？；，、：:；!?，]$', line):
        return False
    if re.match(r'^(图|表|数据来源|资料来源|注[:：]|制图|本报记者|记者|编辑[:：]|题图|摄影|漫画|制表|单位[:：]|数据[:：]|来源[:：]|（数据|\(数据)', line):
        return False
    if re.match(r'^[0-9%+\-—.,，、 ]+$', line):
        return False
    return len(re.findall(r'[\u3400-\u9fff]', line)) >= 2


def extract(text, title_arg=None):
    """拆出标题与正文。

    标题来源：显式 --title，或第一处非空行的 Markdown 一级标题（# ），或（纯文本时）第一行。
    若传了 --title，开头的 Markdown 一级标题视为旧题，不进入正文。二级及以下标题绝不充当标题。
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split('\n')
    idx = next((i for i, x in enumerate(lines) if x.strip()), None)
    if idx is None:
        return (title_arg or "").strip(), ""
    first = lines[idx].strip()
    h1 = re.match(r'^#\s+(.*?)(?:\s+#+)?\s*$', first)
    if title_arg is not None:
        title = title_arg.strip()
        # 一级标题总是文件题（显式 --title 时旧题不进正文）；纯文本首行与 --title 相同也不进正文
        body_start = idx + 1 if (h1 or first == title) else idx
    elif h1:
        title = h1.group(1).strip()
        body_start = idx + 1
    elif re.match(r'^#{2,6}\s+', first):
        title = ""
        body_start = idx
    else:
        title = first
        body_start = idx + 1
    body = '\n'.join(lines[body_start:])
    return title, body


def clean_md(body):
    """去掉 Markdown 标记，返回 (可计数的正文段落, 全部小标题信号)。

    所有 Markdown 标题与保守探测到的非 Markdown 小标题都不进入正文统计；
    列表项、表格行、引用行按正文处理（表格单元格用逗号连接）。
    """
    subs = []
    paras = []
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split('\n')
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r'[-*_]{3,}', line):
            continue
        m = re.match(r'^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$', line)
        if m:
            t = compact(_clean_inline(m.group(2)))
            if t:
                subs.append(t)
            continue
        line = re.sub(r'^(?:>\s?)+', '', line)
        was_bullet = False
        mb = re.match(r'^(?:[-*+]|\d{1,2}[.)、])\s+(.*)$', line)
        if mb:
            line = mb.group(1).strip()
            was_bullet = True
        # Markdown 表格分隔行
        was_table = False
        if line.startswith('|') and re.fullmatch(r'[|:\-\s]+', line) and '-' in line:
            continue
        if '|' in line and (line.startswith('|') or line.count('|') >= 2):
            cells = [c.strip() for c in line.strip('|').split('|')]
            line = '，'.join(c for c in cells if c)
            was_table = True
        line = compact(_clean_inline(line))
        if not line:
            continue
        # 列表项/表格行不是小标题（短单元格拼接后很像无标点的小标题）
        if _looks_like_subhead(line, was_bullet or was_table):
            subs.append(line)
            continue
        paras.append(line)
    return paras, subs


def median(v):
    if not v:
        return 0.0
    x = sorted(v)
    n = len(x)
    m = n // 2
    return x[m] if n % 2 else (x[m - 1] + x[m]) / 2


def chinese_len(s):
    return len(re.findall(r'[\u3400-\u9fff]', s))


def normalize_numbers(s):
    """全角数字/百分号/小数点/千分位 → 可比对的写法（只用于数字核对）。"""
    s = unicodedata.normalize('NFKC', s)
    # 只去掉作为千分位的逗号，避免把并列的“3，5”拼成 35
    s = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))', '', s)
    return s


def _num_pattern(num):
    if re.fullmatch(r'\d+', num):
        # 3 不能匹配 30 / 3.5，但可匹配 3%、3倍
        return r'(?<![\d.])' + re.escape(num) + r'(?!\.?\d)'
    return r'(?<![\d.])' + re.escape(num) + r'(?!\d)'


def _parse_length(s):
    m = re.fullmatch(r'\s*(\d+)\s*(?:[-–—~至]\s*(\d+)\s*)?', s)
    if not m:
        raise argparse.ArgumentTypeError('应为“下限-上限”或单个数字，如 900-1300')
    lo = int(m.group(1))
    hi = int(m.group(2) or lo)
    if lo > hi:
        raise argparse.ArgumentTypeError('下限不能大于上限')
    if lo <= 0:
        raise argparse.ArgumentTypeError('字数须为正整数')
    return (lo, hi)


def check(title, body, outlet=None, typ=None, length=None):
    o = OUTLET.get(outlet) if outlet else None
    issues = []

    def add(level, code, msg):
        issues.append({'level': level, 'code': code, 'message': msg})

    if o is None:
        add('INFO', 'I_NOOUTLET', '未指定 --outlet，只显示通用检查；请按目标媒体（cs/cn/fund）重跑。')
    if typ is None:
        add('INFO', 'I_NOTYPE', '未指定 --type，跳过题型相关检查；请按 A–H 类型重跑。')
    if not title:
        add('ERROR', 'E_NOTITLE', '缺少标题：请用第一行「# 标题」或 --title 提供。')
    if len(body.strip()) < 50:
        add('ERROR', 'E_EMPTY', '正文过短/为空：没有可检查的内容。')

    paras, markdown_subs = clean_md(body)
    plain = '\n'.join(paras)
    cjk = chinese_len(plain)

    # 句：去空白后按可见字符计；口径与 evidence 样本一致（不把换行另当分句）
    chunks = [compact(x) for x in re.split(r'[。！？!?]+', plain)]
    sents = [x for x in chunks if len(x) >= 8]
    lens = [len(x) for x in sents]
    medsent = median(lens)
    long60 = [x for x in sents if len(x) > 60]
    digits = re.findall(r'[0-9]', plain)
    digit_rate = (100.0 * len(digits) / cjk) if cjk else 0.0
    pcount = len([p for p in paras if chinese_len(p) >= 8])
    avgpara = (cjk / pcount) if pcount else 0.0
    sub_count = len(markdown_subs)
    lead = next((p for p in paras if chinese_len(p) >= 15), '')

    # 硬提醒：占位符、重复标点（标题也扫）
    scan = title + '\n' + plain
    for pat, code, msg, flags in [
        (r'\[待[^\]]*\]|【待[^】]*】|待补充|待核实|TODO|TBD|XXX|占位', 'E_PLACEHOLDER', '残留占位/待核内容，不能当终稿交付。', re.I),
        (r'([，。；：！？])\1+|[，。；：]{2,}', 'W_PUNCT', '有重复或连用标点，检查是否输入错误。', 0),
        (r'[，。；：][？！]|[？！][，。；：]', 'W_PUNCT', '疑问/感叹标点与逗号句号混用，检查语气。', 0),
    ]:
        m = re.search(pat, scan, flags)
        if m:
            add('ERROR' if code.startswith('E_') else 'WARN', code, msg + ' 例：“' + m.group(0)[:30] + '”')

    # 红线词：标题 + 正文。长词优先；引号内/否定语境降级为 WARN，但仍必须人工核对出处与用意。
    for where, text, err_code, warn_code in (
        ('正文', plain, 'E_INVEST_PROMISE', 'W_INVEST_PROMISE_CTX'),
        ('标题', title, 'E_TITLE_PROMISE', 'W_TITLE_PROMISE_CTX'),
    ):
        for start, end, w in nonoverlap_hits(text, RED):
            kind = context_kind(text, start, end)
            snip = context_snippet(text, start, end)
            if kind is None:
                if where == '标题':
                    add('ERROR', err_code, f'标题含红线词“{w}”：承诺/暗示收益或本金安全，标题没有解释空间，必须改掉。上下文：{snip}')
                else:
                    add('ERROR', err_code, f'红线词“{w}”（正文）：若在承诺/暗示收益必须删改。若确为监管引文或反面案例，请加引号并写明谁在说、出处在哪。上下文：{snip}')
            else:
                label = '引号内' if kind == 'quote' else '否定/禁止语境'
                add('WARN', warn_code, f'“{w}”出现在{where}的{label}：若为引述监管规定、机构原话或反面案例，须写明说话人/出处并保留原意；否则仍须删改。上下文：{snip}')

    # 模糊信源
    for _, _, w in nonoverlap_hits(plain, VAGUE):
        add('WARN', 'W_SOURCE', f'模糊信源“{w}”：补单位+姓名/职务、日期、可核对材料；补不了删去或改写成记者自采事实。')

    # 诱导性用语（非违规认定，只提示）
    for start, end, w in nonoverlap_hits(plain, INDUCE):
        before = CLAUSE_SPLIT.split(plain[max(0, start - 20):start])[-1]
        if NEG_BEFORE.search(before):
            continue
        add('WARN', 'W_INDUCE', f'出现诱导性用语“{w}”：核对是否在替读者下买卖/仓位指令或催单；投教/数据稿应改成条件句并提示风险。上下文：{context_snippet(plain, start, end)}')

    # 标题绝对化/最高级
    for _, _, w in nonoverlap_hits(title, ABSOLUTE):
        add('WARN', 'W_TITLE_ABSOLUTE', f'标题含最高级/绝对化“{w}”：要求和正文逐条核对范围、时点与比较对象。')

    # 标题中的数据需在正文出现（全角/半角、千分位、百分号归一后按数字边界比对）
    norm_title = normalize_numbers(title)
    norm_body = normalize_numbers(plain)
    seen = set()
    for num in re.findall(r'\d+(?:\.\d+)?%?', norm_title):
        if num in seen:
            continue
        seen.add(num)
        if not re.search(_num_pattern(num), norm_body):
            add('ERROR', 'E_TITLE_NUM', f'标题数字“{num}”正文中未见同样写法：核对数字、单位是否一致；若为换算后的表述须在正文可复算。')

    # 标题风格观察
    if title:
        if len(title) > 34:
            add('WARN', 'W_TITLE_LONG', f'标题 {len(title)} 字，偏长：核对是否塞了多个主题。')
        if outlet == 'cs' and re.search(r'[!！]', title):
            add('WARN', 'W_OUTLET', '中国证券报样本 114 题中未见叹号；确认此叹号承担事实而非情绪。')
        if outlet == 'cn' and len(re.findall(r'[?？]', title)) >= 2:
            add('WARN', 'W_OUTLET', '标题连续提问多于一个，考虑收束到一个问题。')
        for _, _, w in nonoverlap_hits(title, CLICK):
            if outlet == 'fund':
                add('INFO', 'I_CLICK', f'标题用了“{w}”：中国基金报样本中此类词较常见；要确认正文事实足以承接，不要单为语气保留。')
            elif outlet in ('cs', 'cn'):
                add('WARN', 'W_TITLE_CLICK', f'标题用了“{w}”：目标媒体样本很少用情绪词；改成可核验的动作/数字/对象。')
            else:
                add('INFO', 'I_CLICK', f'标题用了“{w}”：未指定媒体，仅提示确认正文事实足以承接，不要单为语气保留。')
        if re.search(r'[！!]{2,}|[？?]{2,}', title):
            add('WARN', 'W_TITLE_PUNCT', '标题叠用多个问/叹号：核对是否必要。')
        if re.search(r'[\uff10-\uff19]', title):
            add('WARN', 'W_FULLWIDTH_DIGIT', '标题含全角数字：建议统一为半角，便于检索与核对。')
    if re.search(r'[\uff10-\uff19]', plain):
        add('WARN', 'W_FULLWIDTH_DIGIT', '正文含全角数字：建议统一为半角，便于检索与核对。')

    # 导语（前两句非空句段，与审稿清单“前两句有可核验事实”口径一致）
    if lead:
        lead_sents = [s for s in re.split(r'[。！？!?]', lead) if s.strip()][:2]
        lead_head = ''.join(lead_sents)
        if len(lead) > 350:
            add('WARN', 'W_LEAD_LONG', f'首段 {len(lead)} 字，偏长：把最硬的事实/问题放前 2 句。')
        if not re.search(r'\d|[“”《》]|20\d\d|[一二三四五六七八九十]+(?:月|日|年)|亿元|万亿元|%|％', lead_head):
            add('WARN', 'W_LEAD_FACT', '导语前两句不见数字、引号、文件/时间锚点：确认有没有“可核验的硬事实”。')

    # 段句节奏（样本参考，不是法条）
    if cjk:
        if medsent > 60:
            add('WARN', 'W_SENT_MED', f'句中位 {medsent:.1f} 字（该报样本中位约 47）：常见到信息挤在同一句，检查主干。')
        if lens and max(lens) > 120:
            add('WARN', 'W_SENT_MAX', f'最长句 {max(lens)} 字：拆成动作/事实链，别让主谓淹没。')
        if pcount and avgpara > 175:
            add('WARN', 'W_PARA_DENSE', f'段均约 {avgpara:.0f} 字，高于三报样本的常见中位（81–106）：考虑拆段，先检查是否一段里放了两个以上功能。')
        if cjk > 900 and sub_count == 0:
            add('WARN', 'W_SUBHEAD', '900 字以上未见小标题/分节信号：若需要扫读，可加 2–4 个能回答问题的标题。')
        if long60:
            add('INFO', 'I_LONG60', f'>60 字句 {len(long60)}/{len(sents)}（{100 * len(long60) / max(1, len(sents)):.1f}%）。三报样本也偏长句，但请确认每句是靠并列事实推进，而非从句套从句。')
        if digit_rate > 15:
            add('WARN', 'W_DIGIT_HIGH', f'数字率 {digit_rate:.1f}/百汉字：核对数字是否服务主线，勿成数字堆。')
        if typ in ('a', 'b', 'c', 'd', 'f') and digit_rate < 1.0:
            add('WARN', 'W_DIGIT_LOW', f'数字率仅 {digit_rate:.1f}/百汉字：类型 {TYPE[typ]} 通常需要至少一个可核验数字；没有也不硬凑。')

    # 类型特定：不能验证事实，只给必查
    if typ == 'd':
        add('INFO', 'I_TYPE_D', 'D 类型：跑本文件前先确认——是否真有到访/现场记录（时间、地点、对象）；有没有高于公开转述层的一手材料/回应；若没有，改型，不称“实探”。')
    if typ == 'e':
        add('INFO', 'I_TYPE_E', 'E 类型：核对受访者姓名、职务、机构全称、发言日期与授权；直接引语要听回录音。')
    if typ == 'g':
        add('INFO', 'I_TYPE_G', 'G 类型：观点稿须在开头/结尾明确判断边界和反例；不要用评论口气写尚未证实的事实。')
    if typ in ('f', 'h'):
        add('INFO', 'I_TYPE_FH', 'F/H 类型：做表格/攻略时核对数据日期与口径；提示风险，不给具体买卖指令与收益承诺。')

    # 现场词
    for w in dict.fromkeys(FIELD):
        if w in plain:
            add('WARN', 'W_FIELD', f'出现“{w}”：确认有真实到场/记录；没有就改为“根据公开材料/采访整理”。')
    # 引语存在性
    if typ in ('d', 'e', 'g') and not any(q in plain for q in '“”「」『』'):
        add('WARN', 'W_NOQUOTE', '未见中文引号：D/E/G 通常有直接引语或明确转述来源；若都用间接引语，至少交代“谁、何时、在哪说”。')
    # 空转词
    for w in dict.fromkeys(CLICHE):
        if w in plain:
            add('INFO', 'I_CLICHE', f'空转/方案词“{w}”：能换成一个事实/数字或删就换；不要为文采保留。')
    # 口径提醒
    if ('%' in plain or '％' in plain) and '百分点' in plain:
        add('INFO', 'I_PCT', '同时出现 % 与百分点：核对比较是否为同一口径，不能互换。')

    # 硬性长度提示
    if cjk and cjk < 180 and typ not in ('a',):
        add('WARN', 'W_LEN_SHORT', f'正文仅 {cjk} 汉字，快讯之外可能材料/论证不足；确认不是把标题扩写了。')

    # 目标字数（以正文汉字计，不含标题、小标题与 Markdown 标记）
    if length and cjk:
        lo, hi = length
        if cjk < lo:
            add('WARN', 'W_LEN_TARGET', f'正文 {cjk} 汉字，低于目标 {lo}–{hi} 汉字（差 {lo - cjk}）：补事实、口径或可核对材料，不凑字。')
        elif cjk > hi:
            add('WARN', 'W_LEN_TARGET', f'正文 {cjk} 汉字，高于目标 {lo}–{hi} 汉字（超 {cjk - hi}）：按任务单删枝蔓，不删必要口径。')

    title_num = len(re.findall(r'\d', norm_title))
    stats = {
        'outlet_code': outlet, 'type_code': typ,
        'outlet': o['name'] if o else '未指定',
        'type': TYPE[typ] if typ in TYPE else '未指定',
        'title': title, 'title_length': len(title),
        'cjk_chars': cjk, 'paragraphs': pcount, 'avg_paragraph_chars': round(avgpara, 1),
        'sentences': len(sents), 'median_sentence_chars': round(medsent, 1), 'max_sentence_chars': max(lens) if lens else 0,
        'long_gt60': len(long60), 'digit_chars': len(digits), 'digit_rate_per_100_cjk': round(digit_rate, 1),
        'subhead_count': sub_count, 'title_exclamations': len(re.findall(r'[!！]', title)),
        'title_questions': len(re.findall(r'[?？]', title)), 'title_numbers': title_num,
        'target_length': ({'min': length[0], 'max': length[1], 'scope': 'cjk'} if length else None),
        'sample_reference': ({'title_len': o['title_len'], 'cjk_median': o['cjk'], 'avg_para_median': o['para'], 'n': o['n']} if o else None),
    }
    errs = sum(1 for x in issues if x['level'] == 'ERROR')
    warns = sum(1 for x in issues if x['level'] == 'WARN')
    infos = sum(1 for x in issues if x['level'] == 'INFO')
    return stats, issues, errs, warns, infos


def main():
    ap = argparse.ArgumentParser(description='三报风格写作离线检查器（不联网、不核查事实）')
    ap.add_argument('draft', help='Markdown/TXT 稿件路径')
    ap.add_argument('--outlet', choices=['cs', 'cn', 'fund'], default=None,
                    help='cs=中国证券报, cn=上海证券报, fund=中国基金报；不填则不做三报档位判断')
    ap.add_argument('--type', dest='typ', choices=list(TYPE), default=None,
                    help='A–H 类型；不填则跳过题型相关检查')
    ap.add_argument('--title', default=None, help='显式指定标题；正文开头的一级标题不再计入正文')
    ap.add_argument('--length', type=_parse_length, default=None, metavar='A-B',
                    help='目标正文汉字数范围，如 900-1300（只算正文汉字，不含标题/小标题/Markdown 标记）')
    ap.add_argument('--json', action='store_true', help='输出 JSON（含 stats/issues/errors/warnings/infos）')
    ap.add_argument('--strict', action='store_true', help='有任何 WARN 也返回 1')
    ap.add_argument('--version', action='version', version='check_draft.py ' + VERSION)
    args = ap.parse_args()
    p = Path(args.draft)
    try:
        data = p.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        try:
            data = p.read_text(encoding='gb18030')
        except UnicodeDecodeError as exc:
            print(f'无法解码稿件（仅支持 UTF-8 或 GB18030）：{exc}', file=sys.stderr)
            sys.exit(2)
    except OSError as exc:
        print(f'无法读取稿件：{exc}', file=sys.stderr)
        sys.exit(2)
    title, body = extract(data, args.title)
    stats, issues, errs, warns, infos = check(title, body, args.outlet, args.typ, args.length)
    if args.json:
        print(json.dumps({'checker_version': VERSION, 'stats': stats, 'issues': issues,
                          'errors': errs, 'warnings': warns, 'infos': infos}, ensure_ascii=False, indent=2))
    else:
        print(f"【检查】{stats['outlet']} · {stats['type']} · {p.name}")
        print(f"题：{title if title else '（无）'}")
        print(f"正文汉字 {stats['cjk_chars']}；段 {stats['paragraphs']}；句 {stats['sentences']}；句中位 {stats['median_sentence_chars']}；段均 {stats['avg_paragraph_chars']}；数字率 {stats['digit_rate_per_100_cjk']}/百汉字；小标题信号 {stats['subhead_count']}")
        if args.length is not None:
            print(f"目标字数：{args.length[0]}–{args.length[1]} 汉字（只算正文汉字；当前 {stats['cjk_chars']}）")
        if args.outlet is not None:
            print(f"样本参考（非标准）：题均 {OUTLET[args.outlet]['title_len']} 字；正文中位 {OUTLET[args.outlet]['cjk']} 字；段均中位 {OUTLET[args.outlet]['para']} 字。不是字数达标表。")
        print(f"结果：ERROR {errs} / WARN {warns} / INFO {infos}")
        for lvl in ('ERROR', 'WARN', 'INFO'):
            for it in issues:
                if it['level'] == lvl:
                    print(f'{lvl} [{it["code"]}] {it["message"]}')
        print('提醒：本工具不能证明真伪；红线/来源/现场/引语/收益等须按 templates/审稿清单.md 人工过。')
    sys.exit(1 if errs or (args.strict and warns) else 0)


if __name__ == '__main__':
    main()
