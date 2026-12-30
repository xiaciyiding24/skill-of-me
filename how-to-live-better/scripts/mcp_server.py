"""《高性价比人生指南》知识库 MCP Server。

stdio 行分隔 JSON-RPC 2.0，纯 stdlib，零依赖。
协议帧只走 stdout；日志与异常只走 stderr，绝不在导入期改道 stdout。

工具：
  search_items   关键词检索条目，返回按相关度+性价比+证据排序的结果
  get_item       按 "节.条"（如 "8.17"）取一整条
  list_chapters  列出 34 个章节及条目数
  filter_items   按 证据等级/口径/性价比/成本 维度筛选
  stats          全书统计
  get_methodology 返回证据分级、性价比档、四口径、受益人四档等方法论
  search_docs    对 docs/ 长文做分节检索（流程、清单、单一主题深读优先走这里）
  get_doc        按名字取一整篇长文，可按关键词只取相关节
  list_docs      列出全部长文及其分节概况
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_search as kb

SERVER = {"name": kb.NAME, "version": kb.VERSION}

METHODOLOGY = """《高性价比人生指南》方法论（回答时照此算账，不凭感觉）

四样要换回的东西（口径，互不折算，不跨口径比大小）：
- 寿命（口径=死亡率）：活得更久，少死于本可避免的事
- 时间与精力（口径=时间）：不花在没有回报的事上
- 金钱（口径=金钱）：少花冤枉钱，花在收益确定处
- 人身自由（口径=自由）：不因不知道一条红线而进拘留所/看守所

证据分级：
- A：有具体数字，出处是荟萃分析/大型队列/随机分组试验(RCT)，或引到法条/官方文件原文
- B：有研究支持但无确切数字，或只有小样本/单项研究
- C：作者经验或公认做法，无直接研究文献
A 级只说明"有数字、可核"，不说明一定是因果；随机分组 vs 只记录不分组看收益栏写法。
政策类金额/时限/名单会过期，答复带上正文写的截至日期并提醒自查官方渠道。

性价比档（由收益量级+三项成本合成，只在同一口径内可比，与证据等级无关）：
- 成本分 = 钱(0/少/多=0/1/2) + 时间(少/中/多=0/1/2) + 毅力(否/些/是=0/1/2)
- 收益=大: 成本分0→极高, ≤2→高, 否则一般；收益=中: 成本分0→高, 否则一般；收益=小→一般
- 全书条数与三档分布由 get_methodology 实时给出，答复引用时照当期统计，不凭记忆写数。
  "一般"不等于不该做，只是花销要自己掂量。

受益人四档（按好处回到自己身上的可能性从高到低）：
① 你自己；② 配偶和直系亲属；③ 朋友、同事和其他亲属（互惠）；④ 陌生人（最低但非零）。
写到第④档（救陌生人、替人担保、帮人转账）要把风险面和好处一起写：被讹、被卷进案子、被报复。

硬规则：
- 每个数字、每条法条都要能指回某一条正文；指不回去就说书里没写，不凭记忆补数字/DOI/条款号。
- 数字照抄条目原文，HR/RR/OR 旁边就地翻成"低约 X%"，原值不删。
- 标"争议"的条目把反方证据也说一句；标"TODO 待核实"的别当结论用。
- 正在发生的急症先说打 120/119 和现场第一个动作（第 13 节）；自杀念头先给 12356（第 1、29 节）。
- 通用口径不替代医生/律师/会计；不给个性化投资建议。"""

TOOLS = [
    {
        "name": "search_items",
        "description": "按关键词检索《高性价比人生指南》条目，返回按相关度、性价比档、证据等级排序的结果（含成本/说人话/收益/证据/来源/备注）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词，空格分隔多个词"},
                "limit": {"type": "integer", "description": "最多返回几条", "default": 10},
                "full": {"type": "boolean", "description": "true 返回整条，false 只返回标题+说人话", "default": False},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_item",
        "description": "按 节.条 取一整条，如 ref='8.17' 取第 8 节第 17 条。",
        "inputSchema": {
            "type": "object",
            "properties": {"ref": {"type": "string", "description": "形如 '8.17'"}},
            "required": ["ref"],
        },
    },
    {
        "name": "list_chapters",
        "description": "列出 34 个章节的节号、标题、条目数、对应文件。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "filter_items",
        "description": "按维度筛选条目：证据等级、口径、性价比档、三项成本、章节。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "evidence": {"type": "string", "enum": ["A", "B", "C"]},
                "lens": {"type": "string", "description": "口径：死亡率/金钱/时间/自由"},
                "ratio": {"type": "string", "enum": ["极高", "高", "一般"]},
                "money": {"type": "string", "description": "钱：0/少/多"},
                "time": {"type": "string", "description": "时间：少/中/多"},
                "will": {"type": "string", "description": "毅力：否/些/是"},
                "chapter": {"type": "integer", "description": "节号 1-34"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "stats",
        "description": "全书统计：总条目数、章节数、证据等级分布、性价比档分布、口径分布。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_methodology",
        "description": "返回证据分级、性价比档算法、四口径、受益人四档、回答硬规则等方法论说明。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_docs",
        "description": "对 docs/ 长文做分节检索（返回命中的整节正文）。流程、清单、办事顺序、单一主题深读（结婚划不划算、被裁之后、应急装备、夜班）优先查长文，条目库只有浓缩结论。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词，空格分隔多个词"},
                "limit": {"type": "integer", "description": "最多返回几节", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_doc",
        "description": "按名字取一整篇长文（含分节结构）。名字可模糊（如 '结婚'）；撞见多篇会回 ambiguous + matches。给 section 时只返回标题/正文含该词的节，省 token。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "长文文件名或其中一段，如 '生物钟和夜班' 或 '结婚'"},
                "section": {"type": "string", "description": "可选：只返回标题/正文含该关键词的节"},
            },
            "required": ["key"],
        },
    },
    {
        "name": "list_docs",
        "description": "列出 docs/ 全部长文：文件名、标题、节数、字数。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

_ITEMS = None
_DOCS = None


def _items():
    global _ITEMS
    if _ITEMS is None:
        _ITEMS = kb.load_items()
    return _ITEMS


def _docs():
    global _DOCS
    if _DOCS is None:
        _DOCS = kb.load_docs()
    return _DOCS


def _public(it, full=True):
    d = {k: it[k] for k in ("ref", "chapter", "chapter_title", "item", "title",
                            "evidence", "ratio", "file")}
    d["lens"] = it["label"].get("口径")
    d["cost_label"] = it["label"]
    if full:
        d.update({"cost": it["cost"], "plain": it["plain"], "benefit": it["benefit"],
                  "source": it["source"], "note": it["note"]})
    else:
        d["plain"] = it["plain"]
    return d


def _call(name, args):
    items = _items()
    if name == "search_items":
        query = str(args.get("query") or "").strip()
        if not query:
            return {"ok": False, "count": 0, "items": [],
                    "problem": "query 是空的，没法检索",
                    "need": "给具体事项或关键词（空格分隔多个词），如「替朋友担保签字」「租房押金不退」「头盔」"}
        res = kb.search(query, items, limit=int(args.get("limit", 10)))
        full = bool(args.get("full", False))
        out = {"ok": True, "query": query, "count": len(res),
               "items": [_public(x, full) for x in res]}
        if not res:
            out["note"] = ("本地 %d 条正文里确实没有与这个词相关的条目。换词最多再试两次；"
                           "流程、清单类问题可改用 search_docs 查长文；"
                           "仍然没有就直接说书里没写这条，不要凭记忆补数字或补结论。" % len(items))
        return out
    if name == "get_item":
        ref = str(args.get("ref") or "").strip()
        it = kb.get_item(ref, items)
        if it:
            return {"ok": True, "item": _public(it, True), "error": None}
        return {"ok": False, "item": None, "error": "没有这条：%s" % ref,
                "need": "格式是 节.条（节 1-%d，如 8.17）。先用 list_chapters 看节名，"
                        "或 search_items 按关键词定位真实条目号" % max(x["chapter"] for x in items)}
    if name == "list_chapters":
        return {"ok": True, "chapters": kb.list_chapters(items)}
    if name == "filter_items":
        norm, bad = kb.check_filters(
            items,
            evidence=args.get("evidence"), lens=args.get("lens"),
            ratio=args.get("ratio"), money=args.get("money"),
            time=args.get("time"), will=args.get("will"),
            chapter=args.get("chapter"))
        if bad:
            return {"ok": False, "count": 0, "items": [],
                    "problem": "筛选参数没认出来，未执行筛选（免得给你一片误导性的 0 条）",
                    "invalid": bad,
                    "need": "口径用标签原值：死亡率/金钱/时间/自由；钱=0/少/多，时间=少/中/多，"
                            "毅力=否/些/是；节号取 list_chapters 的真实节号"}
        res = kb.filter_items(items, limit=int(args.get("limit", 50)), **norm)
        out = {"ok": True, "filters": norm, "count": len(res),
               "items": [_public(x, False) for x in res]}
        if not res:
            out["note"] = "这几个条件叠加后没有条目命中；放宽一档再看，不要据此断言书里不支持。"
        return out
    if name == "stats":
        return dict(kb.stats(items), ok=True)
    if name == "get_methodology":
        st = kb.stats(items)
        return {"ok": True, "methodology": METHODOLOGY + _live_stats_line(st)}
    if name == "list_docs":
        return {"ok": True, "docs": [
            {"key": d["key"], "title": d["title"], "file": d["file"],
             "sections": len(d["sections"]), "chars": d["chars"]}
            for d in _docs()]}
    if name == "search_docs":
        query = str(args.get("query") or "").strip()
        if not query:
            return {"ok": False, "count": 0, "sections": [],
                    "problem": "query 是空的，没法检索长文",
                    "need": "给具体事项或关键词（空格分隔多个词），如「离婚 冷静期」「应急 装备」「夜班」"}
        res = kb.search_docs(query, _docs(), limit=int(args.get("limit", 5)))
        out = {"ok": True, "query": query, "count": len(res),
               "sections": [dict(x, _score=round(x.pop("_score"), 2)) for x in res]}
        if not res:
            out["note"] = ("%d 篇长文里没有与这个词相关的节。换词最多再试两次；"
                           "确实没有就说长文里没写，别凭记忆补。条目库可再试 search_items。"
                           % len(_docs()))
        return out
    if name == "get_doc":
        key = str(args.get("key") or "").strip()
        d = kb.get_doc(key, section=args.get("section"), docs=_docs())
        if d is None:
            return {"ok": False, "doc": None, "error": "找不到长文：%s" % key,
                    "need": "名字给文件名或其一段均可（如 '生物钟和夜班' 或 '结婚'）；"
                            "先用 list_docs 看全部文件名",
                    "valid": [x["key"] for x in _docs()]}
        if d.get("ambiguous"):
            return {"ok": False, "doc": None, "ambiguous": True,
                    "error": "名字撞上多篇：%s" % "、".join(
                        m["key"] for m in d["matches"]),
                    "matches": d["matches"], "need": "给更完整的名字或直接用 key"}
        return {"ok": True, "doc": d, "error": None}
    raise ValueError("unknown tool: %s" % name)


def _live_stats_line(st):
    r = st["ratio"]
    return ("\n\n本期知识库实际统计（脚本实时解析，不是写死的）：\n"
            "- 共 %d 条，分 %d 节\n"
            "- 性价比档：极高 %d / 高 %d / 一般 %d\n"
            "- 证据等级：A %d / B %d / C %d\n"
            % (st["total"], st["chapters"], r.get("极高", 0), r.get("高", 0),
               r.get("一般", 0), st["evidence"].get("A", 0),
               st["evidence"].get("B", 0), st["evidence"].get("C", 0)))


def _result(req_id, result):
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id, code, message):
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_result(req_id, payload):
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    return _result(req_id, {"content": [{"type": "text", "text": text}]})


def handle(req):
    if not isinstance(req, dict):
        return _error(None, -32600, "invalid request")
    method = req.get("method")
    req_id = req.get("id")
    if method == "initialize":
        return _result(req_id, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": SERVER,
        })
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return _result(req_id, {})
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            payload = _call(name, args)
        except Exception as e:  # noqa: BLE001
            return _error(req_id, -32000, "%s: %s" % (type(e).__name__, e))
        return _tool_result(req_id, payload)
    return _error(req_id, -32601, "method not found: %s" % method)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in ("version", "--version", "-v"):
        st = kb.stats(_items())
        print(json.dumps({"name": SERVER["name"], "version": SERVER["version"],
                          "protocol": "2024-11-05", "tools": len(TOOLS),
                          "items": st["total"], "chapters": st["chapters"]},
                         ensure_ascii=False))
        return 0
    if argv and argv[0] in ("tools", "--tools"):
        print(json.dumps([t["name"] for t in TOOLS], ensure_ascii=False))
        return 0
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            out.write(json.dumps(_error(None, -32700, "parse error"),
                                 ensure_ascii=False) + "\n")
            out.flush()
            continue
        resp = handle(req)
        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()


if __name__ == "__main__":
    sys.exit(main())
