#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""腾讯 ima 知识库查询模块 · 供 HR/种植/验收 Agent 学习更新领域知识

detect-adapt 三级:
  1. IMA_TOKEN 齐全 -> 真实调 ima API 搜索知识库
  2. 无 token -> 读本地 kb/ 下的知识文件
  3. 本地也没有 -> 返回内置领域知识(builtin fallback)

Usage:
  python ima_kb.py search --domain hr --query "种植技术员面试题"
  python ima_kb.py list --domain planting       # 列出该领域知识条目
  python ima_kb.py update --domain qc           # 从 ima 拉取最新知识写到本地 kb/

Domain: hr / planting / qc
"""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

ROOT = Path(__file__).resolve().parent.parent
DATA_KB_DIR = ROOT / "kb"  # v3.1: 提升为顶级（与 scripts/config.py 的 KB_DIR 一致）

# ─── 内置领域知识(builtin fallback) ──────────────────────────────

_BUILTIN_KNOWLEDGE: dict[str, list[dict]] = {
    "hr": [
        {
            "id": "hr-001",
            "title": "种植技术员面试题(基础)",
            "category": "面试题库",
            "content": (
                "## 基础题(必问 5 题)\n"
                "1. 请说出水稻(或你熟悉的作物)从播种到收获的主要生育期。\n"
                "2. 作物叶片发黄可能有哪些原因?你会如何逐项排查?\n"
                "3. 基肥、追肥、叶面肥分别在什么时期使用?各起什么作用?\n"
                "4. 滴灌、喷灌、沟灌各适合什么地形和作物?如何防止堵塞?\n"
                "5. 连作障碍是怎么形成的?有哪些轮作或土壤改良办法?\n\n"
                "## 实操题\n"
                "6. 现场取一份土样,说明取样方法和需要检测的指标。\n"
                "7. 给你一株病叶,请判断可能病害并说出绿色防控方案。\n"
                "8. 已知地块面积和目标产量,请估算施肥量与灌溉用水量。"
            ),
        },
        {
            "id": "hr-002",
            "title": "养殖技术员面试题(基础)",
            "category": "面试题库",
            "content": (
                "## 基础题\n"
                "1. 生猪(或肉鸡)不同生长阶段的饲喂标准有何差异?\n"
                "2. 什么是料肉比、料蛋比?如何降低饲料浪费?\n"
                "3. 养殖场生物安全的主要环节有哪些?人员车辆怎么管控?\n"
                "4. 常见疫病(非洲猪瘟/禽流感/口蹄疫)的早期信号是什么?\n"
                "5. 粪污资源化利用有哪些路径?沼液还田要注意什么?\n\n"
                "## 实操题\n"
                "6. 记录一批畜禽的存栏、耗料、死淘,计算存活率和料肉比。\n"
                "7. 现场演示疫苗注射部位与消毒流程。\n"
                "8. 发现异常死亡,请说出上报、隔离、采样和无害化处理步骤。"
            ),
        },
        {
            "id": "hr-003",
            "title": "农业生产 SOP 学习卡",
            "category": "培训资料",
            "content": (
                "## 种植标准操作流程\n"
                "### 1. 选地与整地\n"
                "- 地块要求:排灌方便、土层深厚、无严重连作障碍\n"
                "- 整地:深翻 25-30cm,清除残茬,按地势起垄\n"
                "- 基肥:腐熟有机肥 2-3 吨/亩,配合复合肥\n\n"
                "### 2. 育苗与移栽\n"
                "- 选用适应当地气候的抗病品种,种子包衣或温汤浸种\n"
                "- 苗床控温控湿,苗龄适宜时带土移栽\n"
                "- 移栽密度按品种和地力确定,栽后浇定根水\n\n"
                "### 3. 水肥管理\n"
                "- 苗期控水蹲苗,旺长期保证水分,成熟期适度控水\n"
                "- 追肥分次进行,优先水肥一体化\n"
                "- 雨后及时排水,旱季按土壤墒情灌溉\n\n"
                "### 4. 植保与采收\n"
                "- 以农业防治、物理防治、生物防治优先\n"
                "- 化学防治严格按标签剂量和安全间隔期执行\n"
                "- 达到采收标准后及时采收、分级、预冷\n\n"
                "### 5. 记录与追溯\n"
                "- 逐地块记录投入品名称、用量、日期和操作人\n"
                "- 采收批次与地块、投入品记录关联,保证可追溯"
            ),
        },
    ],
    "planting": [
        {
            "id": "plant-001",
            "title": "主粮作物种植要点(水稻/小麦/玉米)",
            "category": "种植基础",
            "content": (
                "## 水稻\n"
                "- 育秧:日均温稳定通过 12°C 后播种,秧龄 25-30 天\n"
                "- 插秧:行株距 25×15cm 左右,每穴 3-4 苗\n"
                "- 水层:返青浅水、分蘖薄水、孕穗保水、成熟前断水\n"
                "- 追肥:分蘖肥、穗肥两次为主,看苗补施\n\n"
                "## 小麦\n"
                "- 播期:冬麦适期播种,避免过早旺长、过晚分蘖不足\n"
                "- 播量:按千粒重、发芽率、基本苗计算\n"
                "- 越冬:浇好冬水,弱苗补施返青肥\n"
                "- 收获:蜡熟末期至完熟初期,及时晾晒防霉\n\n"
                "## 玉米\n"
                "- 密度:按品种耐密性和地力确定,一般 4000-5000 株/亩\n"
                "- 施肥:重施基肥,大喇叭口期追氮\n"
                "- 病虫害:重点防玉米螟、草地贪夜蛾、大小斑病\n"
                "- 收获:籽粒乳线消失、黑层出现后机收"
            ),
        },
        {
            "id": "plant-002",
            "title": "设施蔬菜种植管理要点",
            "category": "种植基础",
            "content": (
                "## 大棚环境管理\n"
                "- 温度:白天 22-30°C,夜间 12-18°C,按作物调整\n"
                "- 湿度:相对湿度 60-80%,高湿时及时通风\n"
                "- 光照:冬春保持棚膜清洁,连阴天补光\n"
                "- 通风:先顶风后腰风,避免冷风直吹幼苗\n\n"
                "## 番茄\n"
                "- 定植:地温稳定 12°C 以上,单蔓整枝,及时吊蔓\n"
                "- 水肥:开花坐果后增加钾肥,避免忽干忽湿导致裂果\n"
                "- 授粉:熊蜂或震荡授粉,提高坐果率\n"
                "- 病虫害:重点防灰霉病、晚疫病、白粉虱\n\n"
                "## 黄瓜\n"
                "- 定植后控温促根,结瓜期水肥充足\n"
                "- 及时摘除畸形瓜和下部老叶,改善通风\n"
                "- 重点防霜霉病、枯萎病、蚜虫"
            ),
        },
        {
            "id": "plant-003",
            "title": "常见病虫害识别与绿色防控",
            "category": "植保",
            "content": (
                "## 主要病害\n"
                "### 稻瘟病\n"
                "- 症状:叶片梭形病斑,穗颈变褐枯死\n"
                "- 诱因:高温高湿、偏施氮肥、密度过大\n"
                "- 防治:选用抗病品种,分蘖期和破口期预防\n\n"
                "### 番茄晚疫病\n"
                "- 症状:叶片水渍状暗绿斑,潮湿时白霉,果实褐腐\n"
                "- 诱因:低温高湿、通风不良\n"
                "- 防治:控湿通风,发病初期及时用药,清除病株\n\n"
                "## 主要虫害\n"
                "### 蚜虫/白粉虱\n"
                "- 症状:叶片卷曲、煤污病,病毒病传播媒介\n"
                "- 防治:黄板诱杀、防虫网、天敌昆虫,轮换用药\n\n"
                "### 草地贪夜蛾\n"
                "- 症状:玉米心叶被啃食成窗孔,大量虫粪\n"
                "- 防治:性诱捕器监测,低龄幼虫期生物农药或定点用药\n\n"
                "## 绿色防控原则\n"
                "- 农业防治优先:抗病品种、合理轮作、清洁田园\n"
                "- 物理生物防治:黄蓝板、诱捕器、天敌、生物农药\n"
                "- 化学防治:达标用药、轮换用药、严格安全间隔期"
            ),
        },
    ],
    "qc": [
        {
            "id": "qc-001",
            "title": "农产品分级标准(果蔬)",
            "category": "分级标准",
            "content": (
                "## 通用分级维度\n"
                "| 维度 | 观察要点 |\n"
                "|---|---|\n"
                "| 外观 | 形状端正、色泽正常、无机械伤 |\n"
                "| 大小 | 单果重/横径符合等级区间 |\n"
                "| 成熟度 | 达到品种采收成熟度,不过生不过熟 |\n"
                "| 缺陷 | 病斑、虫孔、裂果、日灼、畸形比例 |\n"
                "| 整齐度 | 同批次大小、色泽一致 |\n"
                "| 洁净度 | 无泥土、杂质、残留枝叶 |\n\n"
                "## 等级划分(示例)\n"
                "- 一级:外观完好,缺陷率 ≤ 3%,大小均匀\n"
                "- 二级:轻微缺陷,缺陷率 ≤ 8%,不影响食用\n"
                "- 三级:明显缺陷但可食用,适合加工或就近销售\n"
                "- 等外:腐烂、霉变、农残超标,禁止上市\n\n"
                "> 具体等级以产品国家标准/行业标准或订单合同为准。"
            ),
        },
        {
            "id": "qc-002",
            "title": "农残检测与质量安全",
            "category": "质量安全",
            "content": (
                "## 抽样\n"
                "- 按批次随机多点取样,避免只取表面样品\n"
                "- 样品量满足检测机构要求,做好封样和交接记录\n"
                "- 样品冷藏保存,尽快送检\n\n"
                "## 检测\n"
                "- 常规项目:有机磷、拟除虫菊酯、新烟碱类等\n"
                "- 限量标准:参照 GB 2763《食品中农药最大残留限量》\n"
                "- 快检阳性只能作为筛查,需用定量方法复检确认\n\n"
                "## 合格判定与处置\n"
                "- 检测合格:开具承诺达标合格证,按批次销售\n"
                "- 检测不合格:隔离封存,排查用药记录,禁止上市\n"
                "- 复检仍不合格:按当地规定无害化处理并上报\n\n"
                "## 记录\n"
                "- 保存用药名称、剂量、日期、安全间隔期\n"
                "- 检测报告与销售批次一一对应,保证可追溯"
            ),
        },
        {
            "id": "qc-003",
            "title": "采收与采后处理流程",
            "category": "操作流程",
            "content": (
                "## 采收\n"
                "1. 确认达到品种采收成熟度,避开露水和高温时段\n"
                "2. 轻拿轻放,使用清洁周转筐,避免机械伤\n"
                "3. 田间初选,剔除病果、烂果、畸形果\n"
                "4. 采收后尽快运至采后处理区,缩短田间热\n\n"
                "## 预冷与分级\n"
                "5. 叶菜、浆果优先差压预冷或冷水预冷\n"
                "6. 按大小、色泽、缺陷进行分级\n"
                "7. 分级工具和台面每日清洗消毒\n\n"
                "## 包装与贮运\n"
                "8. 使用食品级包装材料,标注品名、产地、批次、日期\n"
                "9. 冷链品种全程保持适宜低温,避免断链\n"
                "10. 装车时留通风间隙,不与农资、化学品混装\n\n"
                "## 记录\n"
                "11. 记录采收地块、批次、数量、分级结果和去向"
            ),
        },
    ],
}

# ─── ima API 调用 ──────────────────────────────────────────────────

def _ima_token() -> str | None:
    return os.environ.get("IMA_TOKEN") or None


_LAST_IMA_ERROR = ""


def _ima_kb_id() -> str:
    return os.environ.get("IMA_KB_ID") or config.IMA_KB_ID or "agriculture-company-kb"


def _search_ima_api(query: str, domain: str) -> list[dict] | None:
    """调 ima 知识库搜索 API,失败返回 None(原因记录在 _LAST_IMA_ERROR)。"""
    global _LAST_IMA_ERROR
    _LAST_IMA_ERROR = ""
    token = _ima_token()
    if not token:
        return None
    try:
        import requests
    except ImportError:
        return None
    try:
        resp = requests.post(
            f"{config.IMA_API_BASE.rstrip('/')}/v1/kb/search",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={
                "kb_id": _ima_kb_id(),
                "query": query,
                "domain": domain,
                "top_k": 5,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data.get("results", data.get("data", []))
        _LAST_IMA_ERROR = f"HTTP {resp.status_code}"
        return None
    except Exception as exc:  # noqa: BLE001 - 网络/鉴权失败统一降级并记录原因
        _LAST_IMA_ERROR = str(exc)
        return None


def _load_local_kb(domain: str) -> list[dict]:
    """读 kb/<domain>/*.md 或 *.json,返回知识条目列表。"""
    domain_dir = DATA_KB_DIR / domain
    if not domain_dir.is_dir():
        return []
    items: list[dict] = []
    for fpath in sorted(domain_dir.iterdir()):
        if fpath.suffix in (".md", ".txt"):
            title = fpath.stem.replace("_", " ").replace("-", " ")
            content = fpath.read_text(encoding="utf-8")
            items.append({
                "id": f"local-{domain}-{fpath.stem}",
                "title": title,
                "category": "本地知识",
                "content": content,
                "source": str(fpath),
            })
        elif fpath.suffix == ".json":
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    for item in data:
                        item.setdefault("id", f"local-{domain}-{fpath.stem}-{len(items)}")
                        item.setdefault("source", str(fpath))
                        items.append(item)
                elif isinstance(data, dict):
                    data.setdefault("id", f"local-{domain}-{fpath.stem}")
                    data.setdefault("source", str(fpath))
                    items.append(data)
            except json.JSONDecodeError:
                continue
    return items


def search_knowledge(query: str, domain: str, top_k: int = 5) -> dict:
    """搜索领域知识。返回 {"source": "ima"|"local"|"builtin", "results": [...], "note": "..."}

    domain: hr / planting / qc
    """
    domain = domain.lower().strip()
    if domain not in _BUILTIN_KNOWLEDGE:
        return {"source": "unknown", "results": [], "note": f"未知领域:{domain},支持: hr / planting / qc"}

    # 1. 尝试 ima API
    ima_results = _search_ima_api(query, domain)
    ima_hint = f"(ima 调用失败:{_LAST_IMA_ERROR})" if _LAST_IMA_ERROR else ""
    if ima_results:
        return {
            "source": "ima",
            "results": ima_results[:top_k],
            "note": f"从 ima 知识库返回 {len(ima_results)} 条结果",
            "ts": datetime.now().isoformat(),
        }

    # 2. 尝试本地 kb/
    local = _load_local_kb(domain)
    if local:
        # 简单关键词匹配过滤
        qwords = set(query.lower().split())
        scored = []
        for item in local:
            text = (item.get("title", "") + " " + item.get("content", "")).lower()
            score = sum(1 for w in qwords if w in text)
            if score > 0 or not qwords:
                scored.append((score, item))
        scored.sort(key=lambda x: x[0], reverse=True)
        local_results = [item for _, item in scored[:top_k]]
        return {
            "source": "local",
            "results": local_results,
            "note": f"从本地 kb/{domain}/ 返回 {len(local_results)} 条结果"
                    f"(未配置 IMA_TOKEN{ima_hint})",
            "ts": datetime.now().isoformat(),
        }

    # 3. 内置 fallback
    builtin = _BUILTIN_KNOWLEDGE[domain]
    qwords = set(query.lower().split())
    scored = []
    for item in builtin:
        text = (item.get("title", "") + " " + item.get("content", "")).lower()
        score = sum(1 for w in qwords if w in text)
        scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    builtin_results = [item for _, item in scored[:top_k]]
    return {
        "source": "builtin",
        "results": builtin_results,
        "note": f"使用内置知识(未配置 IMA_TOKEN 且本地 kb/ 为空{ima_hint})。"
                "建议:1)设 IMA_TOKEN 接真实 ima;2)把领域文档放 kb/<domain>/",
        "ts": datetime.now().isoformat(),
    }


def list_domain_kb(domain: str) -> dict:
    """列出某领域所有可用知识的标题和 ID(不返回全文)。"""
    domain = domain.lower().strip()
    if domain not in _BUILTIN_KNOWLEDGE:
        return {"domain": domain, "entries": [], "error": f"未知领域:{domain}"}

    entries = []
    # ima: 不列出(需 search 才知道有什么)
    # local
    for item in _load_local_kb(domain):
        entries.append({"id": item.get("id", "?"), "title": item.get("title", "?"), "category": item.get("category", ""), "source": "local"})
    # builtin
    for item in _BUILTIN_KNOWLEDGE[domain]:
        entries.append({"id": item.get("id", "?"), "title": item.get("title", "?"), "category": item.get("category", ""), "source": "builtin"})

    return {"domain": domain, "entries": entries, "total": len(entries)}


def update_local_kb(domain: str) -> dict:
    """从 ima 拉取最新领域知识,写到 kb/<domain>/。需 IMA_TOKEN。"""
    domain = domain.lower().strip()
    token = _ima_token()
    if not token:
        return {"status": "skipped", "note": "未配置 IMA_TOKEN,无法从 ima 拉取。请把领域文档手动放 kb/<domain>/"}

    try:
        import requests
    except ImportError:
        return {"status": "error", "note": "缺少 requests 库,pip install requests"}

    try:
        resp = requests.post(
            "https://ima.qq.com/api/v1/kb/list",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"kb_id": _ima_kb_id(), "domain": domain},
            timeout=15,
        )
        if resp.status_code != 200:
            return {"status": "error", "note": f"ima API 返回 {resp.status_code}"}
        data = resp.json()
        docs = data.get("documents", data.get("data", []))
    except Exception as e:
        return {"status": "error", "note": f"ima API 调用失败:{e}"}

    domain_dir = DATA_KB_DIR / domain
    domain_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    for doc in docs:
        title = doc.get("title", f"doc-{saved}")
        content = doc.get("content", "")
        fname = title.replace("/", "-").replace("\\", "-").replace(":", "-")[:80] + ".md"
        fpath = domain_dir / fname
        fpath.write_text(content, encoding="utf-8")
        saved += 1

    return {"status": "ok", "saved": saved, "to": str(domain_dir), "note": f"从 ima 拉取 {saved} 篇文档到 {domain_dir}"}


# ─── CLI ───────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="腾讯 ima 知识库查询(HR/种植/验收)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="搜索领域知识")
    p_search.add_argument("--domain", "-d", required=True, choices=["hr", "planting", "qc"], help="领域")
    p_search.add_argument("--query", "-q", required=True, help="搜索关键词")
    p_search.add_argument("--top-k", type=int, default=5)
    p_search.set_defaults(func=lambda a: print(json.dumps(
        search_knowledge(a.query, a.domain, a.top_k), ensure_ascii=False, indent=2
    )))

    p_list = sub.add_parser("list", help="列出领域知识条目")
    p_list.add_argument("--domain", "-d", required=True, choices=["hr", "planting", "qc"])
    p_list.set_defaults(func=lambda a: print(json.dumps(
        list_domain_kb(a.domain), ensure_ascii=False, indent=2
    )))

    p_update = sub.add_parser("update", help="从 ima 拉取最新知识到本地 kb/")
    p_update.add_argument("--domain", "-d", required=True, choices=["hr", "planting", "qc"])
    p_update.set_defaults(func=lambda a: print(json.dumps(
        update_local_kb(a.domain), ensure_ascii=False, indent=2
    )))

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
