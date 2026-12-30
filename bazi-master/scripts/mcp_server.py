# -*- coding: utf-8 -*-
"""bazi-master 的 stdio MCP 服务（纯标准库，行分隔 JSON-RPC 2.0）。

协议：MCP stdio 传输，每行一条 JSON-RPC 消息；日志一律写 stderr，stdout 只用于
协议帧。导入期不得向 stdout 写入任何内容。

用法：
  python mcp_server.py          # 由 MCP 客户端启动
  python mcp_server.py --help   # 查看工具清单（人读模式，不参与协议）
  python mcp_server.py --selfcheck

暴露工具：
  paipan / fuzzy_paipan / dayun / liunian / forecast / key_years /
  zodiac_compat / residence / fengshui / explain_term / references / selfcheck
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sys

sys.dont_write_bytecode = True

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
if os.path.join(ROOT, "bazi") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "bazi"))

import pillar as P          # noqa: E402
import analysis as A        # noqa: E402
import dayun as D           # noqa: E402
import fortune as F         # noqa: E402
import fengshui as FS       # noqa: E402
import lifestyle as L       # noqa: E402
import plain as PL          # noqa: E402
import fuzzy as FZ          # noqa: E402
import report as R          # noqa: E402
import selfcheck as SC      # noqa: E402

SERVER_NAME = "bazi-master"
SERVER_VERSION = SC.__version__
PROTOCOL_VERSION = "2024-11-05"
REF_DIR = os.path.join(ROOT, "references")


def log(message):
    print("[%s] %s" % (SERVER_NAME, message), file=sys.stderr, flush=True)


def _text(payload):
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- 命盘构建

_BIRTH_PROPS = {
    "birth": {"type": "string",
              "description": "出生信息，支持口语：'1990-08-15 07:30'、"
                             "'1990年8月15日早上7点半'、'农历1995年闰八月二十亥时'"},
    "gender": {"type": "string", "enum": ["male", "female"],
               "description": "性别（大运顺逆与命卦必需）"},
    "city": {"type": "string", "description": "出生城市，默认北京"},
    "name": {"type": "string", "description": "称呼（可选）"},
    "calendar": {"type": "string", "enum": ["solar", "lunar"],
                 "description": "历法；不传则按出生信息中的标记自动判断"},
    "zishi": {"type": "string", "enum": ["midnight", "night"],
              "description": "子时派别：midnight=子初换日（默认）/ night=夜子时"},
    "true_solar": {"type": "boolean",
                   "description": "是否做真太阳时校正（默认 true）"},
}


def _schema(extra=None, required=("birth", "gender"), drop=()):
    props = {k: v for k, v in _BIRTH_PROPS.items() if k not in drop}
    if extra:
        props.update(extra)
    return {"type": "object", "properties": props, "required": list(required)}


def _parse_birth(args):
    text = str(args.get("birth") or "").strip()
    if not text:
        raise ValueError("缺少 birth：请给出出生日期（可带时辰），"
                         "如 '1990-08-15 07:30' 或 '农历1990年六月廿五辰时'")
    parsed = P.parse_birth_text(text)
    missing = parsed["missing"]
    if missing and missing != ["hour"]:
        raise ValueError("生辰解析不全，缺：%s。请给出完整年月日"
                         "（如 1990-08-15 / 农历1990年六月廿五）" % "、".join(missing))
    calendar = args.get("calendar") or parsed["calendar"]
    if calendar not in ("solar", "lunar"):
        calendar = "lunar" if parsed["leap"] else "solar"
    return parsed, calendar


def _chart_ann(args, allow_hour_missing=False):
    parsed, calendar = _parse_birth(args)
    if parsed["missing"] == ["hour"] and not allow_hour_missing:
        raise ValueError("缺少出生时辰：可补时辰（如 '辰时'、'07:30'），"
                         "或改用 fuzzy_paipan 工具做候选盘推演")
    gender = args.get("gender")
    if gender not in ("male", "female"):
        raise ValueError("gender 必须是 male 或 female")
    zishi = args.get("zishi") or "midnight"
    if zishi not in ("midnight", "night"):
        raise ValueError("zishi 必须是 midnight 或 night")
    ch = P.build_chart(str(args.get("name") or "来宾"), gender,
                       parsed["year"], parsed["month"], parsed["day"],
                       parsed["hour"], parsed["minute"], calendar=calendar,
                       leap=parsed["leap"],
                       city_name=str(args.get("city") or "北京"),
                       use_true_solar=bool(args.get("true_solar", True)),
                       zishi=zishi)
    return ch, A.analyze(ch)


# ---------------------------------------------------------------- 工具实现

def _tool_paipan(args):
    ch, ann = _chart_ann(args)
    return _text({
        "chart": R.chart_dict(ch, ann),
        "analysis": {"strength": ann["strength"], "pattern": ann["pattern"],
                     "yongshen": ann["yongshen"]},
    })


def _tool_fuzzy(args):
    parsed, calendar = _parse_birth(args)
    gender = args.get("gender")
    if gender not in ("male", "female"):
        raise ValueError("gender 必须是 male 或 female")
    hour = None if parsed["missing"] == ["hour"] else parsed["hour"]
    days = args.get("days")
    if isinstance(days, str):
        days = [int(x) for x in days.replace("，", ",").split(",") if x.strip()]
    fz = FZ.fuzzy_report(str(args.get("name") or "来宾"), gender,
                         parsed["year"], parsed["month"], parsed["day"],
                         calendar=calendar, leap=parsed["leap"],
                         city_name=str(args.get("city") or "北京"),
                         period_text=args.get("period"), days=days,
                         hour=hour, minute=parsed["minute"],
                         events_text=args.get("events"),
                         zishi=str(args.get("zishi") or "midnight"))
    return _text(R._json_fuzzy(fz))


def _tool_dayun(args):
    ch, ann = _chart_ann(args)
    qy, runs = D.calc_dayun(ch)
    return _text({"qiyun": R._json_qiyun(qy), "runs": runs})


def _tool_liunian(args):
    ch, ann = _chart_ann(args)
    runs = D.calc_dayun(ch)[1]
    year = args.get("year")
    year = int(year) if year else _dt.datetime.now().year
    e = F.current_year_detail(ch, ann, runs, year)
    return _text({**R._json_year_entry(e),
                  "months": [{**R._json_year_entry(m), "month": m["month"],
                              "start": m["start"]} for m in e["months"]]})


def _tool_forecast(args):
    ch, ann = _chart_ann(args)
    which = str(args.get("which") or "10y")
    if which == "life":
        life = F.life_report(ch, ann)
        return _text({
            "qiyun": R._json_qiyun(life["qiyun"]),
            "stages": life["stages"],
            "nodes": life["nodes"],
            "highs": [{"year": y, "total": e["total"], "label": e["label"],
                       "theme": e["theme"]} for y, e in life["highs"]],
            "lows": [{"year": y, "total": e["total"], "label": e["label"],
                      "theme": e["theme"]} for y, e in life["lows"]],
            "key_years": {k: F.key_years(ch, ann, k)
                          for k in ("marriage", "children", "move")},
        })
    if which in ("3y", "10y", "20y"):
        return _text({"which": which,
                      "entries": [R._json_year_entry(e)
                                  for e in F.range_report(ch, ann, which)]})
    raise ValueError("which 只能是 3y / 10y / 20y / life")


def _tool_key_years(args):
    ch, ann = _chart_ann(args)
    kind = str(args.get("kind") or "marriage")
    if kind not in ("marriage", "children", "move"):
        raise ValueError("kind 只能是 marriage / children / move")
    span = int(args.get("span") or 30)
    return _text({"kind": kind, "base_year": _dt.datetime.now().year,
                  "years": F.key_years(ch, ann, kind, span=span)})


def _tool_zodiac(args):
    ch, ann = _chart_ann(args)
    zu = L.zodiac_for_user(ch)
    payload = {"self": zu["self"], "spouse_note": zu["spouse_note"],
               "top": zu["top"], "good": zu["good"], "worst": zu["worst"],
               "table": zu["table"]}
    raw = str(args.get("zodiacs") or "").strip()
    if raw:
        zs, unknown = [], []
        for z in raw.replace("，", ",").replace("和", ",").replace("属", "").split(","):
            z = z.strip()
            if not z:
                continue
            if z in L.ZODIAC:
                zs.append(z)
            else:
                unknown.append(z)
        if unknown:
            raise ValueError("未知属相：%s（可用：%s）"
                             % ("、".join(unknown), "、".join(L.ZODIAC)))
        if zs:
            yz = ch.pillars[0].zhi
            payload["check"] = {
                "items": [L.pair_full(yz, L.ZODIAC_TO_ZHI[z]) for z in zs],
                "group": L.group_compat([L.ZODIAC_TO_ZHI[z] for z in zs],
                                        with_user_zhi=yz),
            }
    return _text(payload)


def _tool_residence(args):
    ch, ann = _chart_ann(args)
    base = args.get("residence_city") or args.get("city") or "北京"
    target = args.get("target_city")
    return _text(L.residence_report(ch, ann, base_city=str(base),
                                    target_city=str(target)
                                    if target else None))


def _tool_fengshui(args):
    ch, ann = _chart_ann(args)
    sitting = str(args.get("sitting") or "").strip()
    if not sitting:
        raise ValueError("缺少 sitting：房屋坐向，如 '坐北朝南' 或 '坐子山午向'")
    city = args.get("residence_city") or args.get("city") or "北京"
    return _text(FS.house_report(ch, sitting, str(city)))


def _tool_explain_term(args):
    term = str(args.get("term") or "").strip()
    if not term:
        raise ValueError("缺少 term；可查术语：%s" % "、".join(sorted(PL.TERM_PLAIN)))
    hit = PL.explain_term(term)
    if hit is None:
        return "未收录术语『%s』。可查术语：%s" % (
            term, "、".join(sorted(PL.TERM_PLAIN)))
    return "%s（大白话）：%s" % (term, hit)


def _tool_references(args):
    if not os.path.isdir(REF_DIR):
        return "参考目录不存在：%s" % REF_DIR
    files = sorted(f for f in os.listdir(REF_DIR) if f.endswith(".md"))
    query = str(args.get("query") or "").strip()
    name = str(args.get("name") or "").strip()
    if query:
        hits = []
        for f in files:
            with open(os.path.join(REF_DIR, f), encoding="utf-8") as fh:
                for i, line in enumerate(fh, 1):
                    if query in line:
                        hits.append("【%s:%d】%s" % (f, i, line.strip()[:160]))
                        if len(hits) >= 30:
                            break
            if len(hits) >= 30:
                break
        if not hits:
            return "未命中『%s』；可用文档：%s" % (query, "、".join(files))
        return "检索『%s』命中 %d 条：\n%s" % (query, len(hits), "\n".join(hits))
    if not name:
        rows = ["参考文档："]
        for f in files:
            with open(os.path.join(REF_DIR, f), encoding="utf-8") as fh:
                rows.append("- %s（%d 行）" % (f, sum(1 for _ in fh)))
        return "\n".join(rows)
    stem = os.path.basename(name)
    if stem != name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("文档名非法：%s" % name)
    if not stem.endswith(".md"):
        stem += ".md"
    path = os.path.join(REF_DIR, stem)
    if not os.path.isfile(path):
        raise ValueError("找不到参考文档：%s（可用：%s）" % (name, "、".join(files)))
    start = max(1, int(args.get("start") or 1))
    lines = max(1, min(400, int(args.get("lines") or 200)))
    with open(path, encoding="utf-8") as fh:
        all_lines = fh.read().splitlines()
    chunk = all_lines[start - 1:start - 1 + lines]
    header = "## %s（第 %d-%d 行，共 %d 行）" % (
        stem, start, start + len(chunk) - 1, len(all_lines))
    return "\n".join([header, ""] + chunk)


def _tool_selfcheck(_args):
    return _text(SC.run_selfcheck())


# ---------------------------------------------------------------- 工具注册

TOOLS = [
    {
        "name": "paipan",
        "description": "四柱排盘与文化研究分析：真太阳时校正、四柱干支/十神/藏干/纳音/"
                       "长生、神煞、刑冲合害，以及旺衰评分→格局→用神喜忌的完整推理链。",
        "inputSchema": _schema(),
    },
    {
        "name": "fuzzy_paipan",
        "description": "模糊推演：时辰或日期不全时枚举候选盘，给出跨盘稳定结论、"
                       "高概率结论与分歧项；可用历年大事反推校时候选置信度。",
        "inputSchema": _schema(extra={
            "period": {"type": "string",
                       "description": "模糊时段：凌晨/清晨/早上/上午/中午/午后/下午/"
                                      "傍晚/晚上/夜里/半夜/深夜"},
            "days": {"type": "string",
                     "description": "候选日（日期记不清时）：'15,16' 或 '15-17'"},
            "events": {"type": "string",
                       "description": "大事反推校时：'2018年结婚,2020生子,2022破财'"},
        }),
    },
    {
        "name": "dayun",
        "description": "起运时间与大运表：顺逆排法、起运数折算（3天折1年），"
                       "每步大运的干支/年龄/年份/十神。",
        "inputSchema": _schema(),
    },
    {
        "name": "liunian",
        "description": "流年细推：指定年（默认今年）的年度总评与财运/事业/婚姻/"
                       "子女/健康分域评分、规则命中明细，附 12 流月走势。",
        "inputSchema": _schema(extra={
            "year": {"type": "integer", "description": "目标年份，默认今年"},
        }),
    },
    {
        "name": "forecast",
        "description": "阶段推演：3y/10y/20y 逐年评分表，或 life 一生总览"
                       "（每步大运主题、关键节点、高光/低谷清单、应期汇总）。",
        "inputSchema": _schema(extra={
            "which": {"type": "string", "enum": ["3y", "10y", "20y", "life"],
                      "description": "推演档位，默认 10y"},
        }),
    },
    {
        "name": "key_years",
        "description": "应期清单：婚恋/添丁/迁动三类，按分域得分与干支标志筛选，"
                       "输出年份、岁数、理由与置信度（高/中/低）。",
        "inputSchema": _schema(extra={
            "kind": {"type": "string", "enum": ["marriage", "children", "move"],
                     "description": "应期类型，默认 marriage"},
            "span": {"type": "integer", "description": "考察年数，默认 30"},
        }),
    },
    {
        "name": "zodiac_compat",
        "description": "生肖关系分析：本人生肖的十二属相两两关系全表（六合/三合/相冲/"
                       "刑/害/相破等评分），可指定属相查验并做多人组合合盘。",
        "inputSchema": _schema(extra={
            "zodiacs": {"type": "string",
                        "description": "指定属相（可多个）：'羊,鼠,虎' 或 '属马和属狗'"},
        }),
    },
    {
        "name": "residence",
        "description": "居住方位推算：用神/喜忌方位、命卦个人宜用方位，"
                       "以及目标城市相对出生地的实测方位角判定（含推荐城市表）。",
        "inputSchema": _schema(extra={
            "residence_city": {"type": "string", "description": "现居城市（默认同出生地）"},
            "target_city": {"type": "string", "description": "想定居/发展的目标城市"},
        }),
    },
    {
        "name": "fengshui",
        "description": "传统环境文化研究：命卦（东四/西四）、八宅大游年吉凶位布局参考、"
                       "九运玄空飞星盘（下卦+替卦）、流年飞星叠加与磁偏角提示。",
        "inputSchema": _schema(extra={
            "sitting": {"type": "string",
                        "description": "房屋坐向，如 '坐北朝南'、'坐子山午向'"},
            "residence_city": {"type": "string", "description": "现居城市（磁偏角参考用）"},
        }, required=("birth", "gender", "sitting")),
    },
    {
        "name": "explain_term",
        "description": "术语大白话解释：日主/用神/大运/红鸾等约30条术语，"
                       "一句人话+一个比喻。",
        "inputSchema": {
            "type": "object",
            "properties": {"term": {"type": "string", "description": "术语，如 用神"}},
            "required": ["term"],
        },
    },
    {
        "name": "references",
        "description": "参考文档：列出/检索/按行读取 design.md（全部推演规则的依据蓝图，"
                       "含历法、排盘、格局、用神、推演、风水的确定性规则）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "全文检索词"},
                "name": {"type": "string", "description": "文档名，如 design.md"},
                "start": {"type": "integer", "minimum": 1, "default": 1},
                "lines": {"type": "integer", "minimum": 1, "maximum": 400,
                          "default": 200},
            },
        },
    },
    {
        "name": "selfcheck",
        "description": "数据与引擎自检：历法表覆盖（1900-2100）、城市表、调候表、"
                       "排盘锚点与版本一致性。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


HANDLERS = {
    "paipan": _tool_paipan,
    "fuzzy_paipan": _tool_fuzzy,
    "dayun": _tool_dayun,
    "liunian": _tool_liunian,
    "forecast": _tool_forecast,
    "key_years": _tool_key_years,
    "zodiac_compat": _tool_zodiac,
    "residence": _tool_residence,
    "fengshui": _tool_fengshui,
    "explain_term": _tool_explain_term,
    "references": _tool_references,
    "selfcheck": _tool_selfcheck,
}


def call_tool(name, args):
    handler = HANDLERS.get(name)
    if handler is None:
        raise ValueError("未知工具：%s" % name)
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValueError("arguments 必须是对象")
    return handler(args)


# ---------------------------------------------------------------- JSON-RPC

def _ok(msg_id, result):
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _err(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle_message(message):
    """处理一条 JSON-RPC 消息；通知返回 None。"""
    if not isinstance(message, dict):
        return _err(None, -32600, "无效请求")
    method = message.get("method")
    msg_id = message.get("id")
    if "id" not in message:
        return None
    if method == "initialize":
        return _ok(msg_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": "四柱文化研究：排盘、旺衰格局用神分析、大运流年推演、"
                            "生肖关系、居住方位与八宅玄空文化研究。全部输出为传统"
                            "文化参考，不构成命运判定，也不构成医疗、投资、法律等"
                            "现实决策依据。",
        })
    if method == "ping":
        return _ok(msg_id, {})
    if method == "tools/list":
        return _ok(msg_id, {"tools": TOOLS})
    if method == "tools/call":
        params = message.get("params") or {}
        try:
            text = call_tool(params.get("name"), params.get("arguments"))
        except Exception as exc:  # 工具级错误按协议回 isError，不中断服务
            return _ok(msg_id, {
                "content": [{"type": "text", "text": "错误：%s" % exc}],
                "isError": True,
            })
        return _ok(msg_id, {"content": [{"type": "text", "text": text}],
                            "isError": False})
    if method == "resources/list":
        return _ok(msg_id, {"resources": []})
    if method == "prompts/list":
        return _ok(msg_id, {"prompts": []})
    return _err(msg_id, -32601, "方法不支持：%s" % method)


def write_message(message):
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve(stdin=None):
    stdin = stdin or sys.stdin
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            write_message(_err(None, -32700, "JSON 解析失败：%s" % exc))
            continue
        try:
            response = handle_message(message)
        except Exception as exc:
            log("未捕获异常：%s" % exc)
            response = _err(message.get("id") if isinstance(message, dict) else None,
                            -32603, "内部错误：%s" % exc)
        if response is not None:
            write_message(response)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("-h", "--help") for a in argv):
        print("bazi-master MCP 服务 v%s（stdio，行分隔 JSON-RPC 2.0）" % SERVER_VERSION)
        print("工具：%s" % "、".join(t["name"] for t in TOOLS))
        print("启动：python mcp_server.py；日志写 stderr，stdout 仅协议帧。")
        return 0
    if any(a in ("--selfcheck",) for a in argv):
        result = SC.run_selfcheck()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    log("启动 v%s（protocol %s）" % (SERVER_VERSION, PROTOCOL_VERSION))
    try:
        serve()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())