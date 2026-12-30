# -*- coding: utf-8 -*-
"""大纲层：把素材库里的证据组织成可渲染、可人工修改的结构化大纲。

三条硬规则：
1. **抽取式，不是生成式。** 每一条要点都能指回某篇入库材料的某个句子，带 id/出处/日期/URL。
   生成器不许自己"补写"事实——补出来的东西没有出处，也就不该出现在课件里。
2. **找不到就写"找不到"。** gaps 里如实列出缺证据的小节，渲染时保留提示，不用套话填坑。
3. **大纲是中间产物。** 落到 data/records/outline/*.json，人工改完再交给渲染器。
"""
import re
from pathlib import Path

from core import figures, knowledge as K, relevance, store
from core.models import citation
from core.util import norm_ws, now_cn, slug, truncate

from sources.videos import VideoCollector, playlist_for_ppt

_SENT_SPLIT = re.compile(r"(?<=[。！？；])|(?<=\n)")
_QUOTE_SPAN = re.compile(r"[“「『][^”」』]{8,120}[”」』]")
_ATTRIBUTED = re.compile(r"(指出|强调|阐明|要求|提出|认为|表示)")
_STOP = set("的了和在与及等或对于关于通过进行我们你们他们这个那个一个以及而且但是如果因为所以"
            "可以需要必须坚持加强推动推进全面深入扎实有效不断进一步贯彻")

# 访谈稿里"记者：请您谈谈…"会被当成要点抽出来——那是提问，不是学习要点。
_INTERVIEW = re.compile(r"^(记者|问|答|主持人|编者按|阅读提示|核心阅读|内容提要|摘要)[：:　 ]")
_ASK = re.compile(r"(请您|谈谈|如何看待|请结合|您认为|你怎么看)")
_OPEN_Q = "“「『"
_CLOSE_Q = "”」』"
_PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+")


def _trim_quotes(s):
    """切句会在句首留下落单的 ”——不清掉就会渲染成「”某人某话…」这种残句。

    判空要用 `s and s[0]`，不能写 `s[:1] in _CLOSE_Q`：空串是任何字符串的子串，
    切片判空会永远为真，循环出不来。切句器在连续换行处正好会切出空片段。
    """
    s = s.strip().strip("　 ")
    while s and s[0] in (_CLOSE_Q + "'\"）)"):
        s = s[1:].strip()
    while s and s[-1] in _OPEN_Q:
        s = s[:-1].strip()
    return s


def _extract_quoted(s):
    """取一对配对引号里的内容，取最长的那对。

    两个坑都要避开：非贪婪正则会停在嵌套引号上（“…围绕“加强纪律建设”发表…”截出半句）；
    而"第一个开引号到最后一个闭引号"又会把同一句里两个不相干的引号连成一片，
    中间夹个 ”“ 就穿帮。用引号深度配对，取最长的完整一对。
    """
    depth, start, best = 0, -1, ""
    for i, ch in enumerate(s):
        if ch in _OPEN_Q:
            if depth == 0:
                start = i
            depth += 1
        elif ch in _CLOSE_Q and depth:
            depth -= 1
            if depth == 0 and i - start - 1 > len(best):
                best = s[start + 1:i]
    return best if len(best) >= 10 else ""


def _shingles(s, n=8):
    core = _PUNCT.sub("", s)
    return {core[i:i + n] for i in range(max(1, len(core) - n + 1))}


def _near_dup(a, b):
    """同一句话在不同媒体的表述常只差几个字，必须当作重复。"""
    sa, sb = _shingles(a), _shingles(b)
    if not sa or not sb:
        return False
    inter = len(sa & sb)
    return inter / min(len(sa), len(sb)) >= 0.7


def _keywords(text, extra="", cap=40):
    """从主题/提示里抠出检索词：先按标点空白切，再补 2-4 字的连续片段。

    必须限量。整句提示语展开成 n-gram 能轻松上千个，而 `_score` 是对每个候选句
    遍历全部检索词的——实测一段 80 字提示就把关键词撑到 600+，一篇文章的打分
    要跑几十万段子串查找，组一篇长稿能卡到几分钟。长词优先、总量截断。
    """
    raw = f"{text or ''} {extra or ''}"
    words = [w for w in re.split(r"[\s、，,。；：/·\-—|，。]+", raw) if len(w) >= 2]
    words.sort(key=len, reverse=True)
    out = list(words)
    for w in words:
        for n in (4, 3, 2):
            for i in range(len(w) - n + 1):
                g = w[i:i + n]
                if not all(ch in _STOP for ch in g) and not g.isdigit():
                    out.append(g)
    return list(dict.fromkeys(out))[:cap]


def short_keys(text, extra="", cap=30):
    """给"按名字挑知识包条目"用的短词：整串 + 3 字 + 2 字滑窗。

    _keywords 是长词优先并截断的，前几位全是整句长短语，拿去在法规名、节点名里找
    子串基本找不到——实测一个七字主题词一个关键概念都挑不出来，而法规名里恰好有
    连续的两字短词。名字匹配要的是短词，不是长词。
    """
    parts = [p for p in re.split(r"[\s、，,。；：/·\-—|]+", f"{text or ''} {extra or ''}")
             if len(p) >= 2]
    out = list(parts)
    for p in parts:
        for n in (3, 2):
            out += [p[i:i + n] for i in range(len(p) - n + 1)]
    return [k for k in dict.fromkeys(out)
            if not k.isdigit() and not all(ch in _STOP for ch in k)][:cap]


def sentences(text, lo=18, hi=150):
    """切句并过滤：太短的是标题碎片，太长的是整段，都不适合当要点。"""
    out = []
    for s in _SENT_SPLIT.split(norm_ws(text)):
        s = _trim_quotes(s)
        if not (lo <= len(s) <= hi):
            continue
        if s.endswith(("？", "?")) or _INTERVIEW.match(s) or _ASK.search(s):
            continue
        if s.startswith(("责任编辑", "来源：", "原标题", "本文来源", "扫码", "点击")):
            continue
        out.append(s)
    return out


def _score(sentence, kws):
    hit = sum(1 for k in kws if k in sentence)
    if not hit:
        return 0
    # 命中数为主，句长适中加分：80 字上下的句子信息密度最好
    return hit * 10 - abs(len(sentence) - 80) / 20


def pick_bullets(item, kws, n=2, avoid=()):
    """从一篇文章里抽出最贴合关键词的句子，原样保留、不改写。
    avoid 是全文已用过的句子——不同小节抽到同一句是最常见的重复来源。"""
    body = "\n".join(item.get("paragraphs") or []) or item.get("content") or ""
    scored = [(_score(s, kws), s) for s in sentences(body)]
    scored = [x for x in scored if x[0] > 0 and not any(_near_dup(x[1], a) for a in avoid)]
    scored.sort(key=lambda x: -x[0])
    out, seen = [], list(avoid)
    for _, s in scored:
        if any(_near_dup(s, x) for x in seen):
            continue
        seen.append(s)
        out.append(s)
        if len(out) >= n:
            break
    return out


def pick_quote(item, kws, avoid=()):
    """抽一句带引号原文或带"指出/强调"的句子。出处写文章本身，不猜是谁说的。"""
    body = "\n".join(item.get("paragraphs") or []) or item.get("content") or ""
    best = ""
    for s in sentences(body, lo=20, hi=160):
        if any(_near_dup(s, a) for a in avoid):
            continue
        if _QUOTE_SPAN.search(s) or (_ATTRIBUTED.search(s) and _score(s, kws) > 0):
            if len(s) > len(best):
                best = s
    if not best:
        return None
    text = _extract_quoted(best) or best
    return {"text": truncate(_trim_quotes(text), 140, ""), "cite": citation(item)}


# ------------------------------------------------------------------ 蓝图
BLUEPRINTS = {
    "history": {
        "match": ("党史", "历程", "纪念", "周年", "长征", "抗战", "建党", "建国", "改革开放", "历史"),
        "sections": [
            ("历史背景", "背景 时期 形势 年代 阶段", "timeline"),
            ("重大事件与节点", "会议 召开 起义 长征 抗战 成立 宣布", "timeline"),
            ("精神内涵", "精神 信念 宗旨 作风 传统", "quote"),
            ("现实启示", "实践 启示 要求 传承 赓续", None),
        ],
    },
    "discipline": {
        "match": ("党纪", "纪律", "廉政", "反腐", "作风", "规矩", "监督", "从严治"),
        "sections": [
            ("为什么要抓", "重要意义 必要性 治本之策 全面从严", None),
            ("学什么", "条例 纪律 政治纪律 组织纪律 廉洁纪律 群众纪律", None),
            ("怎么学", "学习教育 原原本本 警示教育 以案促学", "flow"),
            ("落到行动上", "检视 整改 自查 遵规守纪 日常", None),
        ],
    },
    "policy": {
        "match": ("政策", "规划", "条例", "意见", "通知", "办法", "决定", "纲要", "十五五", "文件"),
        "sections": [
            ("出台背景", "背景 出台 印发 部署 形势", None),
            ("主要内容", "规定 明确 提出 要求 措施", None),
            ("重点条款解读", "重点 关键 明确 不得 应当", None),
            ("落实举措", "落实 贯彻 执行 责任 分工 保障", "flow"),
        ],
    },
    "theory": {
        "match": ("思想", "理论", "精神", "党课", "学习", "阐释", "论述", "新质生产力"),
        "sections": [
            ("时代背景", "背景 时代 形势 面临 挑战", None),
            ("核心要义", "内涵 要义 本质 特征 深刻把握", "quote"),
            ("理论贡献", "创新 发展 丰富 深化 贡献", None),
            ("实践要求", "实践 路径 落实 推动 举措", None),
        ],
    },
    "general": {
        "match": (),
        "sections": [
            ("背景与意义", "背景 意义 重要性 要求", None),
            ("主要内容", "内容 措施 举措 明确 提出", None),
            ("重点把握", "重点 关键 核心 深刻把握", "quote"),
            ("落实要求", "落实 贯彻 加强 推动", None),
        ],
    },
}


def detect_blueprint(topic, evidence=None):
    text = topic or ""
    if evidence:
        text += " " + " ".join((e.get("title") or "") for e in evidence[:6])
    for name, bp in BLUEPRINTS.items():
        if any(w in text for w in bp["match"]):
            return name
    return "general"


def _gate(topic, rows, drop=True):
    """按主题相关度过滤证据；drop=False 时只标注不删（人工指定的素材走这条路）。"""
    kept = []
    for it in rows:
        ok, got, frag = relevance.ok(topic, it)
        it.setdefault("extra", {})["topic_match"] = {
            "topic": topic, "longest": got, "fragment": frag, "accepted": ok}
        if ok or not drop:
            kept.append(it)
    return kept


def select_evidence(topic, item_ids=None, max_items=8, per_section_kw=(), local_quota=2,
                    use_pack=True):
    """选证据。给了 item_ids 就只在这些里面挑（人工指定优先），否则走素材库检索。

    自动检索的结果要过一道主题相关度闸门：库里存的素材可能来自别的主题，
    BM25 会把"就业优先规划"当成主题词的近似命中端上来（实测发生过）。
    采集时拦过一次，取材时还得再拦一次——素材是给材料当依据的，不相干就是错的。
    人工指定的 item_ids 不筛掉（使用者明确要它，就得给），只在 extra 里记下相关度。

    库里一篇都没有时退到内置知识包（use_pack）：新装的机器素材库是空的，
    这时课件如果全是"没有找到原文"，这个技能就等于是坏的。知识包条目本身是
    整理过的事实，能当依据，但引注里没有原文链接，所以调用方必须被告知这一点。
    """
    rows, picked_by_user = [], bool(item_ids)
    if item_ids:
        for iid in item_ids:
            it = store.get_item(iid)
            if it:
                rows.append(it)
    if not rows:
        hits = store.search(topic, limit=max(max_items * 3, 20), need_fulltext=True)
        rows = [store.get_item(iid) for iid, _s, _r in hits]
        rows = [r for r in rows if r]
        rows = _gate(topic, rows)
    if per_section_kw:
        extra = store.search(" ".join(per_section_kw), limit=6, need_fulltext=True)
        have = {r["id"] for r in rows}
        more = [store.get_item(iid) for iid, _s, _r in extra if iid not in have]
        rows += _gate(topic, [r for r in more if r])
    if picked_by_user:
        rows = _gate(topic, rows, drop=False)
    ranked = _rank_evidence(rows, max_items, local_quota)
    if not ranked and use_pack:
        ranked = pack_evidence(topic, max_items)
    return ranked


PACK_LABEL = {
    "timeline": "内置知识包·党史大事录",
    "spirits": "内置知识包·精神谱系",
    "congresses": "内置知识包·次党代会",
    "regulations": "内置知识包·党内法规",
    "campaigns": "内置知识包·党内集中教育",
    "procedure": "内置知识包·组织生活规程",
    "terms": "内置知识包·规范表述",
}


def _pack_row(kind, key, title, content, published="", summary="", url=""):
    """把一条知识包条目伪装成素材库里的样子。

    下游（取材、打分、引注、出图）只认素材那一套字段，所以这里必须把字段配齐；
    kind="pack" 是唯一的识别位，正文一律原样照搬知识包，不改写、不补句子。
    """
    content = norm_ws(str(content or ""))
    return {"id": f"pack:{kind}:{key}", "kind": "pack", "title": str(title or "").strip(),
            "origin": PACK_LABEL.get(kind, "内置知识包"), "source_name": PACK_LABEL.get(kind, "内置知识包"),
            "published": published or "", "url": url, "summary": summary,
            "content": content, "paragraphs": [content] if content else [],
            "content_chars": len(content), "images": [], "images_local": [],
            "from_pack": True}


_PACK_GENERIC = {"学习", "教育", "精神", "党的", "全面", "建设", "工作", "主义", "贯彻", "要求"}
# 知识包里有些 note 是写给使用人的提醒（"引用时必须写明年份"），不是可以讲的内容。
_PACK_ADVICE = re.compile(r"(必须写|须回查|不可简称|注意|核实|勿)")


def pack_evidence(topic, limit=8):
    """按主题从内置知识包里挑依据条目（素材库为空时的兜底）。

    匹配用短词而不是 _keywords 的长词——知识包条目名就几个字，长词短语在里面
    找不到子串。顺序有意义：大事录的 detail 是整段散文，能直接当要点；
    精神谱系和规范表述是短语，法规 note 常常不足 18 字，抽不出句子只能当出处。

    每一类知识包单独收口：主题能整词命中条目名（如"长征精神"命中长征精神）时，
    这一类就只列它自己——否则"精神"两个字会把 30 条精神全部拖进课件，
    井冈山的表述被当成"长征精神"一节的内容讲，那是张冠李戴。
    """
    kws = [k for k in short_keys(topic) if k not in _PACK_GENERIC]
    if not kws:
        return []
    groups = {}

    def hit_len(hay):
        return max((len(k) for k in kws if k in hay), default=0)

    def add(kind, row, hit):
        if not row["content"] or not hit or _PACK_ADVICE.search(row["content"]):
            return
        g = groups.setdefault(kind, [])
        if not any(r["id"] == row["id"] for r, _h in g):
            g.append((row, hit))

    # 大事录的候选先由知识包自己的二元组打分给出，这里再卡"至少重合两个二元组"：
    # 只剩一个重合的（"分子"撞进"知识分子"）看着像命中，放进课件就是不相干的内容。
    # 主题本来就短（两三个字）时无从凑到两个重合，按 1 收。
    plain = re.sub(r"[^\w\u4e00-\u9fff]", "", str(topic or ""))
    need = 1 if len(plain) <= 3 else 2
    grams = K._bigrams(plain)
    for e in K.timeline_search(topic, limit=max(limit * 3, 8)):
        blob = f"{e.get('title', '')}{e.get('detail', '')}{e.get('period', '')}"
        if sum(1 for g in grams if g in blob) < need:
            continue
        add("timeline", _pack_row("timeline", slug(f"{e.get('date') or e.get('year')}-{e.get('title')}", 40),
                                  e.get("title"), e.get("detail"),
                                  e.get("date") or e.get("year"), e.get("period", "")),
            hit_len(blob))
    for s in K.spirits():
        h = f"{s.get('name', '')}{s.get('formulation', '')}"
        add("spirits", _pack_row("spirits", s.get("name"), s.get("name"), s.get("formulation"),
                                 summary=s.get("period", "")), hit_len(h))
    for c in K.congresses():
        outs = [str(x) for x in (c.get("outputs") or []) if x]
        add("congresses", _pack_row("congresses", c.get("no"), c.get("name"), "；".join(outs),
                                    c.get("start"),
                                    f"{c.get('place', '')}｜应到代表 {c.get('delegates', '')} 人"),
            hit_len(f"{c.get('name', '')}{c.get('abbr', '')}"))
    for r in K.regulations():
        add("regulations", _pack_row("regulations", r.get("name"), r.get("name"), r.get("note"),
                                    r.get("date"), r.get("cat", "")),
            hit_len(f"{r.get('name', '')}{r.get('abbr', '')}"))
    for cp in K.study_campaigns():
        add("campaigns", _pack_row("campaigns", cp.get("name"), cp.get("name"), cp.get("note"),
                                   cp.get("start"), "党内集中教育"), hit_len(cp.get("name", "")))
    for t in K.load("terms").get("canonical", []):
        add("terms", _pack_row("terms", t.get("term"), t.get("term"), t.get("text"),
                               summary=t.get("note", "")), hit_len(t.get("term", "")))
    # 组织生活那一包是"怎么做"的知识，做发展党员/三会一课/主题党日的课件时它是主力
    for st in K.developing_stages():
        add("procedure", _pack_row("procedure", st.get("no"), st.get("name"),
                                   "；".join(str(x) for x in (st.get("steps") or []) if x)),
            hit_len(str(st.get("name", "")) + str(st.get("steps", ""))))
    for m in list(K.san_hui_yi_ke()) + list(K.organisational_life()):
        body = m.get("nature") or m.get("note") or m.get("form") or ""
        add("procedure", _pack_row("procedure", m.get("key"), m.get("name"), body,
                                   summary=m.get("frequency", "")),
            hit_len(f"{m.get('name', '')}{m.get('alias', '')}{body}"))

    rows = []
    for kind in ("timeline", "spirits", "congresses", "regulations", "campaigns",
                 "procedure", "terms"):
        g = groups.get(kind) or []
        if not g:
            continue
        best = max(h for _r, h in g)
        # best<3 说明这一类全靠两字短词撞上，彼此一样弱，列全比挑半截更诚实
        rows += [r for r, h in g if h == best] if best >= 3 else [r for r, _h in g]
    return rows[:limit]



def _rank_evidence(rows, max_items=8, local_quota=2):
    """取材排序：本地素材优先，其余按"日期新 → 正文长 → 有配图"。

    本地优先是因为本地知识库里的东西通常是使用者自己支部的材料——
    对做这份课件的人来说，它比一篇更权威的通稿更相关。但只给配额
    （local_quota），否则库里塞满笔记时课件会变成个人笔记合集。
    """
    def key(it):
        return (1 if _is_local(it) else 0, str(it.get("published") or ""),
                int(it.get("content_chars") or 0),
                len(it.get("images_local") or it.get("images") or []))

    ranked = sorted(rows, key=key, reverse=True)
    locals_ = [r for r in ranked if _is_local(r)]
    webs = [r for r in ranked if not _is_local(r)]
    keep_local = locals_[:max(0, int(local_quota))]
    kept = list(keep_local) + webs[:max(0, max_items - len(keep_local))]
    # 稳定顺序：本地在前，其余保持排名序，读起来才知道哪部分是自己的材料
    return kept


def _is_local(item):
    return (item.get("kind") == "local" or item.get("source_id") == "local"
            or str(item.get("url") or "").startswith("local://"))


def _ev_row(item, snippet=""):
    return {"id": item.get("id"), "title": item.get("title"),
            "source": item.get("origin") or item.get("source_name"),
            "published": item.get("published"), "url": item.get("url"),
            "chars": item.get("content_chars"), "snippet": snippet}


def _section_score(item, kws):
    hay = f"{item.get('title','')} {item.get('summary','')} {(item.get('content') or '')[:2500]}"
    s = sum(1 for k in kws if k in hay)
    s += 3 if any(k in (item.get("title") or "") for k in kws) else 0
    return s


def _section_items(evidence, kws, n=3, force=()):
    """按关键词给证据打分，选出这一小节最相关的几篇。force 里的素材必须进，
    而且排在最前——它排在末尾的话，要点是从前往后取的，等于白排。"""
    scored = [(_section_score(it, kws), it) for it in evidence]
    scored = [(s, it) for s, it in scored if s]
    scored.sort(key=lambda x: -x[0])
    picked = [it for _s, it in scored[:n]]
    forced = [it for it in evidence if it.get("id") in set(force)]
    picked = forced + [it for it in picked if it not in forced]
    return picked or (forced + evidence[:n])


def _place_local(evidence, kws_by_section, per_section=3):
    """给本地知识库的素材在正文里留出落点。

    不这么做的话它永远进不了课件：本地文档通常几百字，党媒通稿三四千字，
    按关键词命中数硬拼，篇幅就决定了胜负。而"结合我自己的支部材料做课件"
    正是这个技能存在的理由。每篇本地素材只安排进它最贴合的那一节，
    避免同一条出处在四个小节里重复出现。
    """
    locals_ = [it for it in evidence if _is_local(it)]
    if not locals_ or not kws_by_section:
        return {}
    out = {}
    taken = set()
    for it in locals_:
        best, best_rel = None, None
        for idx, kws in enumerate(kws_by_section):
            if idx in taken:
                continue
            mine = _section_score(it, kws)
            if not mine:
                continue
            others = max([_section_score(o, kws) for o in evidence if o is not it] or [0])
            rel = mine - others
            if best is None or rel > best_rel:
                best, best_rel = idx, rel
        if best is None:
            continue
        taken.add(best)
        out.setdefault(best, []).append(it["id"])
    return out


def build_outline(topic, audience="", duration_min=0, item_ids=None, max_items=8,
                  bullets_per_section=4, with_videos=True, video_limit=6,
                  verify_videos=False, blueprint=None, extra_sections=None,
                  local_quota=2, use_pack=True, video_source=None):
    """产出一份带证据的结构化大纲。返回 dict，可直接落盘后人工修改。"""
    if not str(topic or "").strip():
        raise ValueError("必须给 topic——没有主题就无法检索证据")
    evidence = select_evidence(topic, item_ids=item_ids, max_items=max_items,
                               local_quota=local_quota, use_pack=use_pack)
    pack_by_id = {r["id"]: r for r in evidence if r.get("from_pack")}
    bp_name = blueprint or detect_blueprint(topic, evidence)
    bp = BLUEPRINTS.get(bp_name) or BLUEPRINTS["general"]

    sections, gaps, used_ids = [], [], []
    used_sentences, used_images, used_quotes = [], [], []
    fallback_no = 0
    planned = []
    for title, hint, fig_kind in list(bp["sections"]) + list(extra_sections or []):
        if isinstance(title, dict):
            title, hint, fig_kind = title.get("title", ""), title.get("hint", ""), title.get("figure")
        planned.append((title, hint, fig_kind, _keywords(topic, hint)))
    force_by_section = _place_local(evidence, [p[3] for p in planned])
    for idx, (title, hint, fig_kind, kws) in enumerate(planned):
        picked = _section_items(evidence, kws, n=3, force=force_by_section.get(idx, ()))
        bullets, quotes = [], []
        for it in picked:
            if it.get("id") and it["id"] not in used_ids:
                used_ids.append(it["id"])
            if len(bullets) >= bullets_per_section:
                continue
            for s in pick_bullets(it, kws, n=2, avoid=used_sentences):
                used_sentences.append(s)
                bullets.append({"text": s, **_ev_row(it)})
            q = pick_quote(it, kws, avoid=used_quotes)
            if q:
                used_quotes.append(q["text"])
                quotes.append(q)
        bullets = bullets[:bullets_per_section]
        img = None
        for it in picked:
            # 同一张图不能在小节之间反复出现，否则整份课件看起来只有一张图。
            # 必须验文件真的在盘上：图被清理或换机器后，库里的 images_local 会变成
            # 指向空气的路径，渲染器到出 pptx 时才报缺图（实测发生过）。
            for hero in (it.get("images_local") or []):
                if hero.get("local") and hero["local"] not in used_images \
                        and Path(hero["local"]).is_file():
                    img = {"local": hero["local"], "alt": hero.get("alt") or it.get("title"),
                           "from": it.get("id"), "from_title": it.get("title"),
                           "url": hero.get("url")}
                    used_images.append(hero["local"])
                    break
            if img:
                break
        sec = {
            "no": len(sections) + 1, "title": title, "kind": "content",
            "hint": hint, "bullets": bullets, "quotes": quotes[:1],
            "evidence": [_ev_row(it) for it in picked],
            "image": img, "figure": None, "videos": [],
        }
        if fig_kind:
            sec["figure"] = _figure_spec(fig_kind, topic, kws, evidence)
        if sec["figure"] is None and sec["image"] is None and bullets:
            # 图文并茂是硬要求。蓝本没声明图型（或声明的图型凑不出可核验的数据）时，
            # 退一步画"本节引用素材的构成"——数字是从库里数出来的，不是编的。
            sec["figure"] = _fallback_figure(topic, sec["evidence"], evidence, fallback_no)
            if sec["figure"]:
                fallback_no += 1
        if not bullets:
            gaps.append(f"「{title}」在素材库里没有找到能直接引用的原文，需要补采或人工撰写")
        sections.append(sec)

    used_pack = [i for i in used_ids if i in pack_by_id]
    if used_pack:
        # 兜底不是常态，必须说清楚：知识包给的是整理过的事实条目，没有原文链接。
        # 不写这一条，使用者会以为课件里的引注都是能点开的党媒原文。
        gaps.append(
            f"素材库里没有「{topic}」的原文，正文依据的是内置知识包的 {len(used_pack)} 条条目"
            f"（{('、'.join(sorted({pack_by_id[i]['origin'] for i in used_pack})))}）。"
            "知识包条目没有原文链接，正式授课前请跑 collect 补采党媒原文，或按这些条目自行回查后再定稿。")

    outline = {
        "topic": topic, "audience": audience, "duration_min": int(duration_min or 0),
        "blueprint": bp_name, "created_at": now_cn(),
        "mode": "extractive",
        "evidence_from_pack": used_pack,
        "sections": sections,
        "evidence_ids": used_ids,
        "references": store.bibliography([pack_by_id.get(i, i) for i in used_ids]),
        "image_errors": _image_errors(evidence),
        "gaps": gaps,
        "stats": {
            "evidence_items": len(evidence), "sections": len(sections),
            "bullets": sum(len(s["bullets"]) for s in sections),
            "with_image": sum(1 for s in sections if s["image"]),
            "figures": sum(1 for s in sections if s["figure"]),
            "figures_available": figures.figures_available(),
            "pack_items": len(used_pack),
        },
    }
    if with_videos:
        outline["videos"] = _attach_videos(outline, topic, video_limit, verify_videos,
                                           video_source=video_source)
    return outline


def _fallback_figure(topic, rows, all_rows, no=0):
    """蓝本没给图型时，用素材自身的元数据出图。

    只画"这批素材出自哪个网站、哪一年、正文多少字"——都是库里的既成事实，
    不是对党史数字的推测。凑不出两行就返回 None，宁可没图也不要一根柱子的假图。
    """
    if not figures.figures_available():
        return None

    by_year = {}
    for r in all_rows:
        y = (r.get("published") or "")[:4]
        if y:
            by_year[y] = by_year.get(y, 0) + 1
    year_data = [[y, by_year[y]] for y in sorted(by_year)][:8]

    by_src = {}
    for r in all_rows:
        name = _short_src(r.get("source"))
        by_src[name] = by_src.get(name, 0) + 1
    src_data = sorted(by_src.items(), key=lambda kv: -kv[1])[:6]

    def year_chart():
        if len(year_data) < 2:
            return None
        return {"kind": "bar", "data": year_data, "unit": "条",
                "title": f"{truncate(topic, 16)}·素材年份分布"}

    def src_chart():
        if len(src_data) < 2:
            return None
        return {"kind": "bar", "data": [[k, v] for k, v in src_data],
                "unit": "篇", "title": "素材出处构成"}

    def chars_chart():
        data = [[_short_src(r.get("source"), 8), r.get("chars") or 0] for r in rows[:6]]
        data = [d for d in data if d[1]]
        if len(data) < 2:
            return None
        return {"kind": "bar", "data": data, "unit": "字", "title": "本节引用素材篇幅（字）"}

    order = (year_chart, src_chart, chars_chart) if no % 2 == 0 else (src_chart, year_chart, chars_chart)
    for make in order:
        got = make()
        if got:
            return got
    return None


def _short_src(src, n=10):
    s = str(src or "未知来源")
    for cut in ("www.", "https://", "http://", ".gov.cn", ".com.cn", ".cn", ".com"):
        s = s.replace(cut, "")
    return truncate(s or "未知来源", n)


def _figure_spec(kind, topic, kws, evidence):
    """配图 spec。数据一律来自知识文件或素材，不写死数字。"""
    if not figures.figures_available():
        return None
    try:
        if kind == "timeline":
            hits = K.timeline_search(topic, limit=8)
            data = [[(e.get("date") or "")[:4], truncate(e.get("event", ""), 30)]
                    for e in hits if (e.get("date") or "")[:4]]
            if len(data) < 2:
                # 退一步：用素材自身的发布日期做"报道时间线"
                data = sorted({[(it.get("published") or "")[:4], truncate(it.get("title", ""), 30)]
                               for it in evidence if it.get("published")})[:8]
            return {"kind": "timeline", "data": data, "title": f"{topic}·时间线"} if len(data) >= 2 else None
        if kind == "flow":
            stages = K.developing_stages()
            if stages and any(k in "".join(kws) for k in ("发展党员", "入党", "积极分子")):
                return {"kind": "flow",
                        "data": [[s.get("name", ""), truncate(s.get("note", ""), 18)] for s in stages],
                        "title": "发展党员工作流程"}
            return None
        if kind == "quote":
            return None  # 引文卡要有原文才能画，交给渲染器按 quotes 现做
    except Exception:
        return None
    return None


def _attach_videos(outline, topic, limit, verify, video_source=None):
    """视频链接实时抓。抓不到就如实记进 gaps，绝不编 URL。

    video_source 是给测试和"已经抓过一遍"的调用方留的注入口，传进来的对象只要
    有 collect(topic=, limit=, verify=) 就行；不给才真的起 VideoCollector。
    """
    try:
        vc = video_source or VideoCollector()
        res = vc.collect(topic=topic, limit=limit, verify=verify)
    except Exception as e:
        outline["gaps"].append(f"视频栏目抓取失败：{type(e).__name__}: {truncate(str(e), 60)}")
        return {"videos": [], "errors": [str(e)], "count": 0}
    vids = res.get("videos") or []
    if not vids:
        outline["gaps"].append(
            f"未取到与「{topic}」匹配的科普视频链接。不要手工补链接——编造的视频地址比没有视频更糟。")
    if vids:
        pages = playlist_for_ppt(vids, per_slide=3)
        target = next((s for s in outline["sections"] if not s["bullets"]), None)
        sec = {
            "no": len(outline["sections"]) + 1, "title": "延伸学习·视频",
            "kind": "video", "hint": "", "bullets": [], "quotes": [],
            "evidence": [], "image": None, "figure": None,
            "videos": vids, "video_pages": pages,
        }
        outline["sections"].append(sec)
        if target is not None:
            target["videos"] = vids[:3]
    return {"videos": vids, "count": len(vids), "errors": res.get("errors") or [],
            "columns_tried": res.get("columns_tried") or [], "verified": bool(verify),
            "at": res.get("at")}


def _image_errors(evidence):
    out = []
    for it in evidence:
        for e in (it.get("image_errors") or []):
            out.append({"id": it.get("id"), "title": truncate(it.get("title", ""), 30), "error": e})
    return out


# ------------------------------------------------------------------ 序列化
def save(outline, rid=None):
    rid, path = store.save_record("outline", dict(outline, id=rid or "", title=outline.get("topic", "")))
    outline["id"], outline["path"] = rid, path
    return rid, path


def load(rid):
    return store.get_record("outline", rid)


def to_markdown(outline, with_evidence=True):
    """给人看的大纲预览。渲染前先看一眼，比渲染完再返工省事。"""
    L = [f"# {outline.get('topic','')}", ""]
    meta = []
    if outline.get("audience"):
        meta.append(f"对象：{outline['audience']}")
    if outline.get("duration_min"):
        meta.append(f"时长：{outline['duration_min']} 分钟")
    meta.append(f"蓝图：{outline.get('blueprint','')}｜证据 {len(outline.get('evidence_ids') or [])} 篇｜抽取式")
    L += ["> " + "　".join(meta), ""]
    for s in outline.get("sections") or []:
        L.append(f"## {s.get('no','')}. {s.get('title','')}")
        for b in s.get("bullets") or []:
            L.append(f"- {b['text']}")
            if with_evidence:
                L.append(f"  - 出处：{b.get('source','')}｜{b.get('published') or '无日期'}｜{b.get('url','')}")
        for q in s.get("quotes") or []:
            L.append(f"> “{q['text']}”")
            L.append(f"> —— {q['cite']}")
        if s.get("image"):
            L.append(f"![{s['image'].get('alt','')}]({s['image'].get('local','')})")
        if s.get("figure"):
            L.append(f"（配图：{s['figure'].get('kind')} {s['figure'].get('title','')}）")
        for v in s.get("videos") or []:
            L.append(f"- 视频：{v.get('title','')}　{v.get('url','')}")
        L.append("")
    if outline.get("gaps"):
        L += ["## ⚠ 待补", ""] + [f"- {g}" for g in outline["gaps"]] + [""]
    if outline.get("references"):
        L += ["## 参考资料", ""] + outline["references"] + [""]
    if outline.get("image_errors"):
        L += ["## 配图抓取失败", ""] + \
             [f"- {e['title']}: {e['error']}" for e in outline["image_errors"]] + [""]
    return "\n".join(L)


def outline_summary(outline):
    """一行状态，供 CLI/MCP 回报。"""
    st = outline.get("stats") or {}
    return (f"「{outline.get('topic','')}」{st.get('sections',0)} 节 / {st.get('bullets',0)} 条要点 / "
            f"{st.get('evidence_items',0)} 篇证据 / 配图 {st.get('with_image',0)} 节 / "
            f"视频 {len((outline.get('videos') or {}).get('videos') or [])} 条 / "
            f"待补 {len(outline.get('gaps') or [])} 项")


def word_budget(outline, per_slide=90):
    """按每页字数估页数，用来判断时长是否讲得完。"""
    total = sum(len(b["text"]) for s in outline.get("sections") or [] for b in s.get("bullets") or [])
    pages = max(1, -(-total // per_slide))
    return {"chars": total, "est_slides": pages + 2,
            "est_minutes": round((pages + 2) * 1.6, 1),
            "fits": not outline.get("duration_min") or (pages + 2) * 1.6 <= outline["duration_min"] * 1.2}


def coverage(outline):
    """证据覆盖度体检：哪些小节是空的、哪些引用缺日期。

    视频小节天生没有 bullets，只有链接卡片——把它算成"空小节"会让体检一直报假警，
    所以只把既没要点、也没视频/图表的小节判为空。
    """
    empty = [s["title"] for s in outline.get("sections") or []
             if not s.get("bullets") and not s.get("videos")]
    no_date = sorted({b.get("title") or "" for s in outline.get("sections") or []
                      for b in (s.get("bullets") or []) if not b.get("published")})
    return {"empty_sections": empty, "evidence_without_date": no_date,
            "total_evidence": len(outline.get("evidence_ids") or []),
            "ok": not empty and not no_date}
