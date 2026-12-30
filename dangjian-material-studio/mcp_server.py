# -*- coding: utf-8 -*-
"""stdio MCP Server：把 cli.py 的每个命令暴露成一个 tool。

协议：newline-delimited JSON-RPC 2.0（一行一个帧）。
两条铁律，都是踩过的坑：
1. stdout 只走协议帧。库里的进度 print 全部在执行期改到 stderr，否则一有输出
   就把 JSON 流打断，客户端表现为"随机丢工具结果"。
2. 编码改道只放在 main() 运行时，不放在导入期——导入期动 sys.stdout 会让
   任何 `import mcp_server` 的调用方（测试、CLI）把自己的 stdout 弄丢。
"""
import json
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli  # noqa: E402

SERVER_NAME = "dangjian-material-studio"
VERSION = "1.0.0"
PROTOCOL = "2024-11-05"

_S = {"type": "string"}
_I = {"type": "integer"}
_B = {"type": "boolean"}
_A = {"type": "array", "items": {"type": "string"}}
_AI = {"type": "array", "items": {"type": "integer"}}


def _t(desc, **schema):
    """带说明的参数声明。

    给了 enum 却没给 type 时按字面量补一个：少了 type，客户端的校验器等于没声明，
    _normalize 也看不见这个参数该不该做类型转换。
    """
    s = dict(schema)
    if "type" not in s and "enum" in s:
        s["type"] = "string" if all(isinstance(v, str) for v in s["enum"]) else "integer"
    s["description"] = desc
    return s


# 参数表与 cli.COMMANDS 一一对应；这里只写模型真的会用到的口子。
PARAMS = {
    "status": {},
    "sites": {"verify": _B, "limit": _I},
    "collect": {"topic": _S, "url": _S, "site_id": _S, "site_ids": _A, "per_site": _I,
                "limit_per_channel": _I, "max_articles": _I, "page": _I,
                "download_images": _B, "save": _B},
    "search": {"query": _S, "limit": _I, "category": _S, "source_id": _S,
               "need_fulltext": _B, "snippets": _B, "web": _B, "site_ids": _A,
               "per_site": _I, "page": _I},
    "items": {"source_id": _S, "category": _S, "kind": _S, "min_chars": _I,
              "has_image": _B, "since": _S, "limit": _I},
    "get": {"id": _S, "url": _S, "fulltext": _B, "all": _B},
    "videos": {"topic": _S, "limit": _I, "column_ids": _A, "verify": _B, "md": _B,
               "title": _S, "note": _S},
    "kb": {"action": _t("status|search|ingest|moc", enum=["status", "search", "ingest", "moc"]),
           "query": _S, "limit": _I, "backends": _A, "tag": _S},
    "rag": {"action": _t("status|build|search|ask", enum=["status", "build", "search", "ask"]),
            "query": _S, "limit": _I, "no_vectors": _B, "no_llm": _B},
    "knowledge": {"kind": _t(
        "timeline|timeline_search|congress|regulation|spirit|organisation|periods|"
        "campaigns|month_plan|anniversary|video_rules|nodes|san_hui_yi_ke|check_verify",
        enum=["timeline", "timeline_search", "congress", "regulation", "spirit",
              "organisation", "periods", "campaigns", "month_plan", "anniversary",
              "video_rules", "nodes", "san_hui_yi_ke", "check_verify"]),
        "query": _S, "start": _S, "end": _S, "limit": _I, "period": _S, "no": _I,
        "name": _S, "cat": _S, "key": _S, "year": _I, "month": _I, "event_year": _I,
        "base_year": _I, "node_kind": _S, "only": _S},
    "outline": {"topic": _S, "audience": _S, "duration_min": _I, "item_ids": _A,
                "max_items": _I, "bullets_per_section": _I, "with_videos": _B,
                "video_limit": _I, "verify_videos": _B, "blueprint": _S,
                "extra_sections": _A, "local_quota": _I, "save": _B, "md": _B,
                "use_pack": _B},
    "outline-load": {"outline_id": _S, "all": _B},
    "outlines": {"limit": _I},
    "plan": {"outline_id": _S, "topic": _S, "audience": _S, "duration_min": _I,
             "max_items": _I, "bullets_per_slide": _I, "images_per_slide": _I,
             "with_videos": _B, "add_gaps_slide": _B, "use_pack": _B},
    "render": {"outline_id": _S, "topic": _S, "audience": _S, "duration_min": _I,
               "max_items": _I, "formats": _A, "name": _S, "prefer": _S,
               "bullets_per_slide": _I, "images_per_slide": _I, "with_videos": _B},
    "note": {"topic": _S, "learner": _S, "org": _S, "date": _S, "item_ids": _A,
             "max_items": _I, "text": _S, "meeting": _S, "keywords": _S,
             "fmt": _S, "name": _S, "no_render": _B},
    "minutes": {"meeting_id": _S, "meeting_code": _S, "subject": _S, "date": _S,
                "start": _S, "end": _S, "duration_min": _I, "host": _S,
                "attendees": _A, "location": _S, "notes": _S, "recorder": _S,
                "transcript": _S, "transcript_file": _S, "days": _I, "list": _B,
                "participants": _B, "item_ids": _A, "max_items": _I, "keywords": _S,
                "fmt": _S, "name": _S, "no_render": _B},
    "meetings": {"days": _I, "page": _I},
    "calendar": {"year": _I, "months": _AI, "org": _S, "theme": _S, "plans": _A,
                 "with_materials": _B, "max_materials": _I, "limit": _I,
                 "fmt": _S, "name": _S, "no_render": _B},
    "essay": {"topic": _S, "kind": _t(
        "党课讲稿|宣讲提纲|评论员文章|学习体会|工作通讯|主题党日方案",
        enum=["党课讲稿", "宣讲提纲", "评论员文章", "学习体会", "工作通讯", "主题党日方案"]),
        "audience": _S, "length": _I, "item_ids": _A, "max_items": _I, "title": _S,
        "author": _S, "org": _S, "date": _S, "notes": _S, "text": _B, "fmt": _S,
        "name": _S, "no_render": _B},
    "terms": {"text": _S, "file": _S, "fix": _B, "report": _B, "warn": _B,
              "names": _A, "titles": _B, "title": _S},
    "bibliography": {"ids": _A, "outline_id": _S},
    "export": {"fmt": _t("json|jsonl|csv", enum=["json", "jsonl", "csv"]),
               "category": _S, "source_id": _S},
    "maintain": {"action": _t("rebuild-index|repair-dates|repair-bodies|repair-images|reset-cache|kb-refresh",
                              enum=["rebuild-index", "repair-dates", "repair-bodies",
                                    "repair-images", "reset-cache", "kb-refresh"]),
                 "dry_run": _t("repair-images 用：只报告有多少配图指向不存在的文件，不联网重下",
                               enum=[0, 1], type="integer")},
}

USAGE = {
    "status": "开工第一步：素材库/站点/PPT-DOCX-PDF 引擎/本地知识库是否就绪。",
    "sites": "列出已登记党媒站点；verify=true 逐个连通性检查（会联网，慢）。",
    "collect": "抓资料入库。给 topic 按主题检索；给 url 抓单篇；都不给就抓各站栏目。",
    "search": "检索本地素材库（BM25+中文二元切分）。web=true 同时搜站点。",
    "items": "按来源/类别/日期/字数条件列库存条目。",
    "get": "取一条素材的正文，用于写材料时逐句核对。",
    "videos": "取党史/党政科普视频链接，md=true 直接出课件用的清单。",
    "kb": "本地知识库（Obsidian/Dify/ima 导入包）：status|search|ingest|moc。",
    "rag": "离线问答：本地知识库建索引并回答，调用本地模型（Ollama 等），全流程不出本机。"
           "action=build 建索引，action=ask 提问并给带出处的答案，action=search 只检索原文。",
    "knowledge": "查内置党史党政知识包（时间线/党代会/法规/精神谱系/组织生活/日历节点）。",
    "outline": "生成带证据的图文大纲并落盘，可人工改后再渲染。库里没有对口素材时会退到内置知识包"
               "（from_pack>0，引注无链接，需回查），用 use_pack=false 可关掉。",
    "outline-load": "读回一份大纲（默认不返回证据明细）。",
    "outlines": "列出已保存的大纲 id。",
    "plan": "大纲→页面规划，返回图文并茂统计（with_image/with_figure 必须都>0）。",
    "render": "出成品：formats 里给 pptx/docx/pdf/html/md，返回各自路径。",
    "note": "生成学习笔记（体会部分不代写，只给材料和提示）。",
    "minutes": "会议纪要：腾讯会议 meeting_id/code，或手工 subject+transcript。",
    "meetings": "列出腾讯会议（需 TENCENT_MEETING_* 环境变量）。",
    "calendar": "生成党建日历（内置节点+周年+组织生活），fmt=both 连 ICS 一起出。",
    "essay": "写党建文章/讲稿（逐段带原文摘记和编号引注）。",
    "terms": "规范表述与提法检查；fix=true 给出改好的文本。",
    "bibliography": "出处清单（标题｜出处｜日期｜URL 四要素，缺项留空不编造）。",
    "export": "整库导出 json|csv|md。",
    "maintain": "维护：重建索引/修日期/清导航正文/重下丢失配图/清缓存。",
}


def _tool_name(command):
    return command.replace("-", "_")


def _command(tool):
    for command in PARAMS:
        if _tool_name(command) == tool:
            return command
    return None


REQUIRED = {
    "search": ["query"],
    "outline": ["topic"],
    "essay": ["topic"],
    "note": ["topic"],
    "terms": [],
    # action 在 cmd_kb 里有默认值 status，代码不强制；schema 标成 required 只会让
    # 客户端按"必填"去追问，白来回一轮。真正没默认的是 knowledge 的 kind。
    "kb": [],
    # 同 kb：action 有默认值 status，不标必填，免得客户端白追问一轮。
    "rag": [],
    "knowledge": ["kind"],
    "maintain": ["action"],
    "outline-load": ["outline_id"],
    "outlines": [],
    "collect": [],
    "plan": [],
    "render": [],
}

# 输出控制参数：CLI 用 --out，MCP 侧也必须承认这个键，
# 否则截断提示里让调用方"用 --out 拿全量"，工具却回一句"参数不属于"。
# 写进文件的一律是完整结果——这正是 out 存在的理由，所以不再提供 raw 开关。
_CONTROL = {"out": {"type": "string",
                    "description": "把完整结果写到服务器本机的这个路径，返回值只留写入摘要（路径+字节数）；"
                                   "结果很大、不想塞进上下文时用它"}}


def tool_specs():
    out = []
    for command, props in PARAMS.items():
        schema = {"type": "object", "properties": {**(props or {}), **_CONTROL},
                  "additionalProperties": False}
        required = [k for k in REQUIRED.get(command, []) if k in props]
        missing = [k for k in REQUIRED.get(command, []) if k not in props]
        if missing:
            # REQUIRED 写了 PARAMS 里没有的键 = 这里写错了名字。静默丢掉就等于没声明，
            # 宁可让它炸在启动时，也别让客户端拿着一个没有 required 的 schema 乱猜。
            raise KeyError(f"{command} 的 required 键 {missing} 不在 PARAMS 里")
        if required:
            schema["required"] = required
        out.append({"name": _tool_name(command), "description": USAGE[command],
                    "inputSchema": schema})
    return out


def _normalize(command, args):
    """按声明的类型做一次归一，并挡掉 enum 外的取值。

    模型经常把整数写成 "12"、布尔写成 "yes"、数组写成 "a,b"。
    不归一的话 store.search(limit="12") 会在切片上炸，报出来的错完全指不到真因。
    """
    allowed = PARAMS[command]
    bad = []
    for k, v in list(args.items()):
        decl = allowed.get(k) or {}
        t = decl.get("type")
        if t == "integer" and isinstance(v, str):
            s = v.strip()
            if re.fullmatch(r"-?\d+", s):
                args[k] = int(s)
            else:
                bad.append(f"{k}={v!r} 不是整数")
        elif t == "boolean" and isinstance(v, str):
            args[k] = v.strip().lower() in ("1", "true", "yes", "y", "是")
        elif t == "array" and isinstance(v, str):
            # 中文顿号也要切开：模型写 "pptx、docx" 和 "pptx,docx" 的频率差不多
            parts = [p.strip() for p in re.split(r"[,，;；、]", v) if p.strip()]
            args[k] = [int(p) if re.fullmatch(r"-?\d+", p) else p for p in parts] \
                if decl.get("items", {}).get("type") == "integer" else parts
        elif t == "string" and isinstance(v, (int, float, bool)):
            args[k] = str(v)
        enum = decl.get("enum")
        if enum and not bad and args[k] not in enum:
            bad.append(f"{k}={args[k]!r} 只支持 {'|'.join(map(str, enum))}")
    return bad


def _call(name, arguments):
    command = _command(name)
    if not command:
        return {"ok": False, "error": f"未知工具 {name!r}",
                "tools": sorted(_tool_name(c) for c in PARAMS)}
    args = dict(arguments or {})
    allowed = dict(PARAMS[command], **_CONTROL)
    stray = [k for k in args if k not in allowed]
    if stray:
        return {"ok": False, "error": f"参数 {stray} 不属于 {command}",
                "accepted": sorted(allowed), "hint": "参数名写错时宁可报错，也不要静默忽略"}
    bad = _normalize(command, args)
    if bad:
        return {"ok": False, "error": f"{command} 参数类型不对：" + "；".join(bad)}
    for k, v in list(args.items()):
        if v is None:
            args.pop(k)
    out_file = args.pop("out", None)
    if command == "render" and not args.get("formats"):
        args["formats"] = ["pptx", "docx", "pdf", "html"]
    result = cli.run(command, args)
    if out_file:
        summary = cli.emit(result, out_file=str(out_file))
        summary["ok"] = bool(result.get("ok"))
        summary["command"] = command
        if not result.get("ok"):
            # 全量已经进了文件，失败原因必须跟着摘要回来，
            # 否则客户端只看到一个 ok:false，还得再读一次文件才知道出了什么事
            summary["error"] = result.get("error") or "命令未说明失败原因"
        return summary
    return result


# ------------------------------------------------------------------ JSON-RPC

def _frame(payload):
    return json.dumps(payload, ensure_ascii=False, default=str)


def handle_request(req):
    """返回响应 dict；通知类返回 None。"""
    if isinstance(req, list):
        return [_handle_one(r) for r in req]
    return _handle_one(req)


def _handle_one(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "帧不是对象"}}
    method = req.get("method")
    rid = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": VERSION},
            "instructions": ("党建资料采集与材料制作。所有数字、引文、日期都出自已入库素材或"
                             "内置知识包，禁止凭记忆补；生成物里的 gaps/needs_confirmation "
                             "字段必须逐条人工核对后再对外。")}}
    if method and method.startswith("notifications/"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": tool_specs()}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            # 库里的进度 print 一律改到 stderr，stdout 只留协议帧
            with redirect_stdout(sys.stderr):
                result = _call(name, args)
        except Exception as e:  # noqa: BLE001 —— 服务端不能因为一次调用崩掉
            result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text",
                         "text": json.dumps(result, ensure_ascii=False, default=str)}],
            "isError": not (result or {}).get("ok", False)}}
    if method == "shutdown":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if rid is None:
        return None
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": f"不支持的方法 {method}"}}


def _write(stream, text):
    """协议帧一律按 UTF-8 字节写出：Windows 控制台默认 GBK，中文一进去就 UnicodeEncodeError。"""
    if hasattr(stream, "buffer"):
        stream.buffer.write(text.encode("utf-8"))
        stream.buffer.flush()
    else:
        stream.write(text)
        stream.flush()


def serve(stdin=None, stdout=None):
    """逐行读 stdin，一行一个 JSON-RPC 帧。测试可以传可迭代对象和 BytesIO。"""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for line in stdin:
        line = str(line).strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            _write(stdout, _frame({"jsonrpc": "2.0", "id": None,
                                   "error": {"code": -32700,
                                             "message": f"JSON 解析失败：{e}"}}) + "\n")
            continue
        resp = handle_request(req)
        if resp is None:
            continue
        _write(stdout, _frame(resp) + "\n")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", newline="\n")
        except Exception:
            pass
    if argv and argv[0] in ("--tools", "tools"):
        print(json.dumps(tool_specs(), ensure_ascii=False, indent=1))
        return 0
    if argv and argv[0] in ("-h", "--help"):
        print(f"{SERVER_NAME} MCP Server v{VERSION}（stdio，一行一个 JSON-RPC 帧）")
        print("用法：py mcp_server.py            # 由 MCP 客户端拉起\n"
              "     py mcp_server.py --tools   # 打印工具清单")
        return 0
    try:
        serve()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(list(sys.argv[1:])))
