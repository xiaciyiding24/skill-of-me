# -*- coding: utf-8 -*-
"""离线 RAG：本地知识库问答，全流程无网络。

本模块把「问答」拆成四个可独立验证的模块，每个模块的职责边界只做一件事：

    M1 文档解析  parse_segments  →  素材/知识条目切成带出处的文本段
    M2 知识库构建 build_index     →  段落编码成向量，落盘成索引
    M3 语义检索  retrieve        →  问题 → Top-K 相关段落（带出处）
    M4 问答生成  answer          →  段落 + 问题 → 带引注的成文

**为什么要有 M2/M3 这一层**：本 skill 原有的检索是 BM25 词法匹配
（core/search.py），它精确但不懂同义——问"支部三会一课怎么开"命中不了
"组织生活制度"。加上向量召回以后，两路结果合并，既保精确又保语义。

**最重要的约束**（对应 SKILL.md 的铁律）：
- M3 召回不到就**如实说找不到**，绝不拿模型的知识补——这是"不编造"的底线。
- M4 生成的每条要点必须能回指到某个段落编号；回指不了的段落一律丢掉。
- 引用格式沿用 core/models.citation()：标题｜出处｜日期｜URL 四要素。

**零依赖**：向量检索在没有向量服务时自动回落到 BM25（core/search.py 已有），
本模块只用标准库 + 可选的本地嵌入模型，不引第三方包。
"""
import json
import math
import re

from . import knowledge as K
from . import offline_llm
from .models import citation, is_thin
from .search import BM25
from .util import (DATA_DIR, ensure_dirs, norm_ws, now_cn, read_json, write_json)

# 索引落盘位置。放 data/ 下，与素材库同生命周期；clean.py 会把它当运行产物清掉。
KB_DIR = DATA_DIR / "rag"
INDEX_PATH = KB_DIR / "index.json"
CHUNKS_PATH = KB_DIR / "chunks.jsonl"
VECTORS_PATH = KB_DIR / "vectors.json"

# 段落长度与重叠（按字符计，中文语境下比按 token 更可预期）。
CHUNK_SIZE = 600
CHUNK_OVERLAP = 80
# 召回规模：先各路取 20，融合后取 5。
TOP_K_RETRIEVE = 20
TOP_K_FINAL = 5
# 融合权重：向量与词法各占一半，缺哪路就由另一路顶上。
W_VECTOR = 0.5
W_LEXICAL = 0.5
# 低于这个分数的段落不进上下文——宁可少给，不可给错。
MIN_SCORE = 0.05

_CITE_RE = re.compile(r"\[(\d+)\]")


# ------------------------------------------------------------------ M1 文档解析
def parse_segments():
    """M1 文档解析：把可检索的内容切成带出处的段落。

    数据来源有两处，都是本 skill 本来就在维护的：
    1. 素材库 data/library/items/*.json —— 抓来的原文，有出处三要素；
    2. 内置知识包 knowledge/*.json —— 时间线、党代会、法规等条目。

    不做的事：不联网抓取（那是 collect 的事）、不做 OCR、不改写一个字。
    产出：[{id, text, title, source, date, url, origin, kind}]
    """
    segments = []
    # 1) 素材库
    for item_id, item in _iter_library_items():
        content = item.get("content") or ""
        if not content or is_thin(item):
            # 太薄或整页导航的条目不作证据——它们进课件会变成"网站首页"。
            continue
        title = item.get("title") or item_id
        cite = citation(item)
        for pos, chunk in enumerate(_split_text(content)):
            segments.append({
                "id": f"lib:{item_id}:{pos}",
                "text": chunk,
                "title": title,
                "source": item.get("origin") or item.get("source_name") or "",
                "date": item.get("published") or "",
                "url": item.get("url") or "",
                "cite": cite,
                "origin": "library",
            })
    # 2) 内置知识包
    for kind, row in _iter_pack_rows():
        text = norm_ws(row.get("content") or row.get("summary") or "")
        if len(text) < 20:
            continue
        segments.append({
            "id": f"pack:{kind}:{row.get('id', '')}",
            "text": text,
            "title": row.get("title") or row.get("name") or kind,
            "source": f"内置知识包·{kind}",
            "date": row.get("date") or row.get("published") or "",
            "url": row.get("url") or "",
            "cite": f"{row.get('title') or row.get('name') or kind}｜内置知识包·{kind}"
                    f"｜{row.get('date') or '日期未标注'}｜(无链接，需回查原文)",
            "origin": "pack",
        })
    return segments


def _iter_library_items():
    lib = DATA_DIR / "library" / "items"
    if not lib.is_dir():
        return
    for p in sorted(lib.glob("*.json")):
        item = read_json(p)
        if item:
            yield item.get("id") or p.stem, item


def _iter_pack_rows():
    """内置知识包条目。各 kind 的字段名不一样，统一成 title/content/date。"""
    for kind in ("timeline", "congresses", "regulations", "spirits",
                 "organisation", "calendar"):
        data = K.load(kind)
        if not data:
            continue
        rows = data if isinstance(data, list) else (data.get("items") or data.get("rows") or [])
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = row.get("title") or row.get("name") or row.get("event") or ""
            content = row.get("content") or row.get("text") or row.get("summary") or ""
            if not content and title:
                content = " ".join(str(row.get(k, "")) for k in
                                   ("year", "date", "title", "summary", "content")).strip()
            yield kind, dict(row, title=title, content=content)


def _split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """按段落切，段落太长再按窗口切。太短的块并进上一块。"""
    text = norm_ws(text)
    if not text:
        return []
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, buf = [], ""
    for p in paras:
        if len(p) > size:
            if buf:
                chunks.append(buf)
                buf = ""
            step = max(size - overlap, 1)
            for i in range(0, len(p), step):
                piece = p[i:i + size]
                if len(piece) >= 40 or not chunks:
                    chunks.append(piece)
                if i + size >= len(p):
                    break
            continue
        if len(buf) + len(p) + 1 <= size:
            buf = (buf + "\n" + p) if buf else p
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)
    return [c for c in chunks if len(c.strip()) >= 20]


# ------------------------------------------------------------------ M2 知识库构建
def build_index(force=False, use_vectors=True):
    """M2 知识库构建：段落 → 向量 → 落盘索引。

    返回 {segments, vectors, with_vectors}。
    向量不可用时不报错，向量列表为空，检索自动回落到纯词法——
    这台机器没起本地模型不代表检索就不能用。
    """
    ensure_dirs()
    segments = parse_segments()
    vectors = []
    if use_vectors:
        vectors = _embed_segments(segments)
    index = {
        "built_at": now_cn(),
        "chunk_count": len(segments),
        "with_vectors": bool(vectors),
        "embed_model": offline_llm.embed_model_name() if vectors else "",
        "embed_dim": len(vectors[0]) if vectors else 0,
        "segments": segments,
    }
    write_json(INDEX_PATH, index)
    _write_chunks(segments)
    # 向量单独落盘：段子上千条时 index.json 会很大，向量更是——
    # 拆开存，检索时按需读，不用为一个问题把整包向量都拉进内存。
    write_json(VECTORS_PATH, vectors)
    return index


def _embed_segments(segments):
    """批量向量化。失败返回空列表——不因为向量服务不在就让建库失败。"""
    if not segments:
        return []
    try:
        texts = [f"{s['title']}\n{s['text']}" for s in segments]
        vecs = offline_llm.embeddings(texts)
    except offline_llm.LLMError:
        return []
    return [_normalize(v) for v in vecs]


def _write_chunks(segments):
    KB_DIR.mkdir(parents=True, exist_ok=True)
    with open(CHUNKS_PATH, "w", encoding="utf-8") as f:
        for s in segments:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")


def _normalize(vec):
    """L2 归一化，之后内积即余弦相似度。"""
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 0:
        return list(vec)
    return [x / norm for x in vec]


def load_index():
    """读索引。没建过返回 None。"""
    return read_json(INDEX_PATH)


def index_status():
    """索引就绪情况。"""
    idx = load_index()
    if not idx:
        return {"ok": False, "state": "missing", "reason": "还没建索引，跑一次 rag --action build",
                "path": str(INDEX_PATH)}
    return {
        "ok": True,
        "state": "ready",
        "built_at": idx.get("built_at"),
        "chunk_count": idx.get("chunk_count"),
        "with_vectors": idx.get("with_vectors"),
        "embed_model": idx.get("embed_model") or "",
        "embed_dim": idx.get("embed_dim"),
        "path": str(INDEX_PATH),
        "chunks_path": str(CHUNKS_PATH),
    }


# ------------------------------------------------------------------ M3 语义检索
def retrieve(query, limit=TOP_K_FINAL, index=None):
    """M3 语义检索：问题 → Top-K 段落（带出处）。

    两路召回后融合：
    - 词法路：BM25（core/search.py 的二元切分，对党建术语精确命中强）
    - 向量路：本地嵌入模型的余弦相似度（对同义表达强）
    融合用倒数排名（RRF），两路的分数量纲不同，直接相加是自欺欺人。

    找不到就返回空列表——M4 会据此说"查不到"，不会硬凑。
    """
    query = norm_ws(query)
    if not query:
        return []
    idx = index if index is not None else load_index()
    if not idx or not idx.get("segments"):
        return []
    segments = idx["segments"]

    # 词法路
    docs = {s["id"]: f"{s['title']} {s['title']} {s['text']}" for s in segments}
    bm = BM25(docs)
    lex_scores = bm.score(query)
    lex_rank = {did: r for r, (did, _s) in
                enumerate(sorted(lex_scores.items(), key=lambda kv: -kv[1])[:TOP_K_RETRIEVE])}

    # 向量路
    vec_rank, vec_scores = {}, {}
    if idx.get("with_vectors"):
        try:
            qv = _normalize(offline_llm.embeddings([query])[0])
        except (offline_llm.LLMError, IndexError):
            qv = None
        if qv is not None:
            vecs = idx.get("vectors") or _vectors_from_index(idx)
            if vecs:
                sims = []
                for i, v in enumerate(vecs):
                    if i >= len(segments):
                        break
                    sims.append((segments[i]["id"], sum(a * b for a, b in zip(qv, v))))
                sims.sort(key=lambda kv: -kv[1])
                vec_rank = {did: r for r, (did, _s) in enumerate(sims[:TOP_K_RETRIEVE])}
                vec_scores = dict(sims)

    # RRF 融合
    fused = {}
    for did, r in lex_rank.items():
        fused[did] = fused.get(did, 0.0) + W_LEXICAL / (60 + r + 1)
    for did, r in vec_rank.items():
        fused[did] = fused.get(did, 0.0) + W_VECTOR / (60 + r + 1)

    # 排序 + 阈值：向量路分数是余弦相似度，低于 MIN_SCORE 的直接丢。
    scored = []
    for did, f in fused.items():
        if did in vec_rank and vec_scores.get(did, 0.0) < MIN_SCORE and did not in lex_rank:
            continue
        scored.append((did, f))
    scored.sort(key=lambda kv: -kv[1])

    by_id = {s["id"]: s for s in segments}
    out = []
    for did, f in scored[:limit]:
        s = by_id.get(did)
        if not s:
            continue
        out.append(dict(s, score=round(f, 6),
                        vector_score=round(vec_scores.get(did, 0.0), 4),
                        lexical_score=round(lex_scores.get(did, 0.0), 4)))
    return out


def _vectors_from_index(idx):
    """向量存在独立文件里（build_index 时写入）；没有就退回空。"""
    vecs = read_json(VECTORS_PATH)
    if isinstance(vecs, list) and vecs:
        return vecs
    return []


# ------------------------------------------------------------------ M4 问答生成
SYSTEM_PROMPT = (
    "你是党建学习材料助手。你只能依据【参考资料】写作，禁止使用资料以外的知识。\n"
    "硬性要求：\n"
    "1. 每条要点后必须标 [编号]，编号对应【参考资料】里的段落序号；"
    "找不到能支撑的原句就不要写这条。\n"
    "2. 要点是原句摘录，不要改写、不要润色、不要用自己的话概括。\n"
    "3. 资料里没有的内容，写进「待补充」一节，不要编。\n"
    "4. 数字、日期、届次、文件号必须与原文一致，不得换算或推算。\n"
    "5. 不确定的地方直接说「原文未明确」。\n"
    "6. 语气按正式材料写，不用口语，不用表情。"
)


def answer(query, limit=TOP_K_FINAL, use_llm=True, with_citations=True):
    """M4 问答生成：段落 + 问题 → 带引注的成文。

    检索不到时**不调用模型**，直接返回 gaps——模型的知识不是证据。
    """
    query = norm_ws(query)
    hits = retrieve(query, limit=limit)
    if not hits:
        return {
            "ok": True,
            "answered": False,
            "question": query,
            "text": "",
            "gaps": [f"本地库里没有检索到能支撑「{query}」的原文，需要补采或人工撰写"],
            "evidence": [],
            "citations": [],
            "llm": "skipped",
        }

    if not use_llm:
        return _evidence_only_answer(query, hits, with_citations)

    # 拼上下文：每段带编号，模型只能按编号引用
    ctx_parts, cite_map = [], {}
    for i, h in enumerate(hits, 1):
        cite_map[i] = h
        ctx_parts.append(f"[{i}] {h['title']}\n{h['text']}")
    context = "\n\n".join(ctx_parts)
    user = f"【参考资料】\n{context}\n\n【问题】{query}\n\n" \
           f"请写一段可直接用于学习材料的回答，每条要点后标 [编号]，并在末尾列「出处」。"

    try:
        raw = offline_llm.chat([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ])
    except offline_llm.LLMError as e:
        # 模型不可用不是致命错误：退回到"只给证据"，材料照样能用。
        out = _evidence_only_answer(query, hits, with_citations)
        out["llm"] = "unavailable"
        out["llm_error"] = str(e)
        return out

    text, used = _extract_citations(raw, cite_map)
    if not used:
        # 模型没标任何编号，或标的编号都不存在——说明它没照资料写。
        # 这种情况下宁可不收它的产出，只给原文。
        out = _evidence_only_answer(query, hits, with_citations)
        out["llm"] = "rejected"
        out["llm_error"] = "模型输出没有可核对的引注编号，已改用原文直出"
        return out
    out = {
        "ok": True,
        "answered": True,
        "question": query,
        "text": text,
        "evidence": [_ev_row(h) for h in hits],
        "citations": [_cite_row(cite_map[i]) for i in sorted(used)],
        "gaps": [],
        "llm": "ok",
    }
    if with_citations:
        out["citation_text"] = "\n".join(_cite_row(cite_map[i]) for i in sorted(used))
    return out


def _extract_citations(raw, cite_map):
    """抽出正文里用到的 [编号]，并把没编号的整段丢掉。

    只保留带合法编号的要点——这是"要点必须是原文摘录"这条铁律在
    生成层的兜底：模型编的、没有出处的句子一律不进正文。
    唯一例外是结构性的标题行（Markdown 标题或加粗小节名），
    它们是骨架不是内容，留着能让答案读起来像材料。
    """
    lines = []
    used = set()
    for line in (raw or "").splitlines():
        nums = [int(n) for n in _CITE_RE.findall(line)]
        valid = [n for n in nums if n in cite_map]
        if not valid:
            if _is_heading_line(line):
                lines.append(line)
            continue
        used.update(valid)
        lines.append(line)
    return "\n".join(lines).strip(), used


def _is_heading_line(line):
    """只认结构行：Markdown 标题或整行加粗的小节名。

    刻意不按"长度短"来判——模型编的句子往往也不长，
    用长度当放行条件等于给幻觉开门。
    """
    s = (line or "").strip()
    if not s:
        return False
    if s.startswith("#"):
        return True
    return s.startswith("**") and s.endswith("**")


def _evidence_only_answer(query, hits, with_citations=True):
    """不调用模型时的输出：直接给原文摘录 + 出处。

    这不是降级的失败态——"给原文"本身就是材料工作需要的形态，
    很多场合比模型改写过的段落更可靠。
    """
    parts, cites = [], []
    for i, h in enumerate(hits, 1):
        parts.append(f"[{i}] {h['title']}\n{h['text']}")
        cites.append(_cite_row(h))
    return {
        "ok": True,
        "answered": True,
        "question": query,
        "text": "\n\n".join(parts),
        "evidence": [_ev_row(h) for h in hits],
        "citations": cites,
        "gaps": [],
        "llm": "not_used",
    }


def _ev_row(h):
    return {"id": h["id"], "title": h["title"], "score": h.get("score"),
            "origin": h.get("origin"), "url": h.get("url"),
            "vector_score": h.get("vector_score"), "lexical_score": h.get("lexical_score")}


def _cite_row(h):
    """出处四要素：标题｜出处｜日期｜URL。缺项留空，不编。"""
    return h.get("cite") or citation({
        "title": h.get("title"), "origin": h.get("source"),
        "source_name": h.get("source"), "published": h.get("date"),
        "published_raw": h.get("date"), "url": h.get("url")})


# ------------------------------------------------------------------ 一体化入口
def build_and_search(query, limit=TOP_K_FINAL, use_vectors=True, use_llm=True):
    """建库 + 问答一条龙。给"第一次用"和批处理用。"""
    idx = build_index(use_vectors=use_vectors)
    res = answer(query, limit=limit, use_llm=use_llm)
    res["index"] = index_status()
    return res


def status():
    """离线链路总就绪情况。四个模块分开报，别混成一句"能用"。"""
    llm = offline_llm.status()
    idx = index_status()
    return {
        "ok": bool(idx.get("ok")) and bool(llm.get("ok")),
        "modules": {
            "M1_parse": {"ok": True, "state": "ready",
                         "note": "从素材库与内置知识包解析段落"},
            "M2_build": idx,
            "M3_retrieve": {"ok": bool(idx.get("ok")), "state": idx.get("state"),
                            "note": "BM25 词法召回 + 可选向量召回"},
            "M4_generate": {"ok": bool(llm.get("ok")), "state": llm.get("state"),
                            "note": "本地模型生成；不可用时回落到原文直出"},
        },
        "llm": llm,
        "index": idx,
        "offline": True,
        "note": "全流程只连 127.0.0.1，不出本机",
    }
