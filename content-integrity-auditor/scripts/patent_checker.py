"""专利检查：新颖性 + 创新性 + 最接近现有技术 + 同族专利。

支持从文字描述和设计图提取特征，并构建多数据库检索策略。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import hashlib
import json
import re
from pathlib import Path


def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def sha16_file(path: str) -> str:
    """分块计算文件 sha256（1MB/块），避免整读大文件导致 OOM。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


# ===== 数据库加载 =====

def load_patent_db(cfg: dict) -> dict:
    """加载预置专利数据库入口。"""
    p = Path(cfg.get("patent_databases", "data/patent_databases.json"))
    if not p.exists():
        return {"databases": []}
    with p.open(encoding="utf-8") as f:
        return json.load(f)


# ===== 特征提取（增强版） =====

def extract_features(description: str, design_image_path: str = "") -> dict:
    """从文字描述中提取技术特征。"""
    # 技术领域关键词映射
    tech_keywords = {
        "AI_ML": ["深度学习", "神经网络", "机器学习", "人工智能", "CNN", "RNN", "Transformer",
                   "deep learning", "neural network", "machine learning", "AI", "LLM"],
        "computer_vision": ["图像识别", "目标检测", "图像分割", "OCR", "人脸识别",
                             "image recognition", "object detection", "computer vision"],
        "NLP": ["自然语言处理", "文本分析", "语义理解", "机器翻译",
                 "NLP", "natural language", "text processing"],
        "blockchain": ["区块链", "分布式账本", "智能合约", "共识算法",
                        "blockchain", "distributed ledger", "smart contract"],
        "iot": ["物联网", "传感器", "边缘计算", "IoT", "sensor", "edge computing"],
        "biotech": ["基因", "细胞", "蛋白质", "抗体", "药物", "疫苗",
                     "gene", "cell", "protein", "antibody", "drug", "vaccine"],
        "new_energy": ["电池", "太阳能", "风能", "锂电池", "钠离子", "储能",
                        "battery", "solar", "wind", "lithium", "energy storage"],
        "semiconductor": ["芯片", "晶圆", "光刻", "集成电路", "半导体",
                           "chip", "wafer", "semiconductor", "integrated circuit"],
        "new_materials": ["纳米", "石墨烯", "超导", "合金", "复合材料",
                           "nano", "graphene", "superconductor", "alloy", "composite"],
    }

    desc_lower = description.lower()
    matched_fields = []
    keywords = []

    for field, kws in tech_keywords.items():
        for kw in kws:
            if kw.lower() in desc_lower:
                matched_fields.append(field)
                keywords.append(kw)
                break

    # 提取数字/参数
    params = re.findall(r"(\d+(?:\.\d+)?\s*(?:%|mm|cm|μm|nm|℃|kV|mA|MHz|GHz|dB|V|W|A|Ω|F|H))", description)

    return {
        "tech_fields": list(set(matched_fields)),
        "keywords": list(set(keywords))[:20],
        "parameters_found": params[:10],
        "image_path": design_image_path if design_image_path else "未提供",
        "description_length": len(description),
    }


# ===== IPC 分类号建议 =====

def suggest_ipc_class(features: dict) -> list[dict]:
    """根据技术特征建议 IPC 分类号。"""
    ipc_map = {
        "AI_ML": [
            {"class": "G06N", "title": "基于特定计算模型的计算机系统"},
            {"class": "G06N 3/04", "title": "体系结构，例如互连拓扑"},
            {"class": "G06N 3/08", "title": "学习方法"},
        ],
        "computer_vision": [
            {"class": "G06V", "title": "图像或视频识别或理解"},
            {"class": "G06V 10/00", "title": "图像或视频识别或理解的布置"},
        ],
        "NLP": [
            {"class": "G06F 40/00", "title": "处理自然语言数据"},
            {"class": "G06F 40/30", "title": "语义分析"},
        ],
        "blockchain": [
            {"class": "G06Q 20/00", "title": "支付方案、体系结构或协议"},
            {"class": "H04L 9/00", "title": "安全通信装置"},
        ],
        "iot": [
            {"class": "H04L 67/12", "title": "专门适用于支持物联网[IoT]应用的网络布置或协议"},
            {"class": "G16Y", "title": "专门适用于物联网的信息通信技术"},
        ],
        "biotech": [
            {"class": "C12N", "title": "微生物或酶；其组合物"},
            {"class": "C07K", "title": "肽"},
        ],
        "new_energy": [
            {"class": "H01M", "title": "用于直接转变化学能为电能的方法或装置"},
            {"class": "H01M 10/00", "title": "二次电池；其制造"},
        ],
        "semiconductor": [
            {"class": "H01L", "title": "半导体器件"},
            {"class": "H01L 21/00", "title": "专门适用于制造或处理半导体或固体器件的方法或设备"},
        ],
    }

    suggestions = []
    for field in features.get("tech_fields", []):
        if field in ipc_map:
            suggestions.extend(ipc_map[field])

    return suggestions


# ===== 检索策略构建 =====

def build_search_strategy(features: dict, patent_db: dict) -> dict:
    """为各专利局构建检索 URL。"""
    keywords = features.get("keywords", [])
    query = " ".join(keywords[:5]) if keywords else ""

    endpoints = []
    for db in patent_db.get("databases", []):
        url = db.get("search_url", "")
        # 使用数据库配置的 search_url 模板构建 URL
        encoded_query = query.replace(" ", "+")
        if "{query}" in url:
            full_url = url.replace("{query}", encoded_query)
        elif "google.com" in url:
            full_url = f"https://patents.google.com/?q={encoded_query}"
        elif "cnipa" in url:
            full_url = f"{url}?q={encoded_query}"
        elif "espacenet" in url:
            full_url = f"https://worldwide.espacenet.com/patent/search?q={encoded_query}"
        elif "wipo" in url:
            full_url = f"https://patentscope.wipo.int/search/en/search.jsf?query={encoded_query}"
        else:
            full_url = f"{url}?query={encoded_query}"

        endpoints.append({
            "name": db.get("name_en", db.get("name", "")),
            "region": db.get("region", ""),
            "types": db.get("types", []),
            "search_url": full_url,
        })

    return {
        "search_query": query,
        "endpoints": endpoints,
        "ipc_suggestions": suggest_ipc_class(features),
        "strategy_notes": [
            "建议先用 Google Patents 做宽泛检索了解现有技术水平",
            "再在目标申请国专利局做精确检索（CNIPA/USPTO/EPO）",
            "检索时注意同义词和上位概念扩展",
            "注意同族专利和优先权关系",
        ],
    }


# ===== 创新性评分 =====

def inventiveness_score(features: dict) -> dict:
    """多维度创新性评估框架。"""
    dimensions = [
        {
            "name": "技术贡献度",
            "weight": 0.40,
            "description": "是否解决了行业内的长期技术难题？方案是否有实质性技术进步？",
            "scoring_guide": [
                "90-100: 突破性创新，开创了全新技术路线",
                "70-89: 显著进步，解决了行业公认的技术难题",
                "50-69: 有进步，在现有方案基础上有改进",
                "30-49: 小幅改进，仅对现有技术的参数/结构做常规调整",
                "0-29: 无实质贡献，简单的技术叠加或常规设计变更",
            ],
            "score": None,
        },
        {
            "name": "非显而易见性",
            "weight": 0.30,
            "description": "本领域的普通技术人员在面对该技术问题时，是否容易想到该技术方案？",
            "scoring_guide": [
                "90-100: 完全出乎意料，与常规思路相反",
                "70-89: 较难想到，需要跨领域知识的结合",
                "50-69: 可以发现，但需要一定的创造性思维",
                "30-49: 较容易想到，是该领域的自然演进",
                "0-29: 显而易见的常规改进",
            ],
            "score": None,
        },
        {
            "name": "实用性",
            "weight": 0.20,
            "description": "技术方案是否可以实际制造或使用？是否有具体的实施方式？",
            "scoring_guide": [
                "90-100: 有详细的实施例和实验数据支持",
                "70-89: 有具体的实施方式描述",
                "50-69: 有不完整的实施描述",
                "0-49: 缺乏具体实施方式或停留在理论层面",
            ],
            "score": None,
        },
        {
            "name": "商业价值",
            "weight": 0.10,
            "description": "技术的市场前景如何？是否有明确的商业应用场景？",
            "scoring_guide": [
                "90-100: 颠覆性商业潜力，市场空间巨大",
                "70-89: 明确商业应用场景，市场需求确定",
                "50-69: 有一定商业前景",
                "0-49: 商业前景不明朗",
            ],
            "score": None,
        },
    ]

    # 尝试从描述中自动评估基础分
    kw_count = len(features.get("keywords", []))
    param_count = len(features.get("parameters_found", []))

    # 粗略启发式：关键词多、参数具体 → 可能有一定的技术深度
    auto_practicality = min(80, 30 + kw_count * 2 + param_count * 5)

    return {
        "available": True,
        "dimensions": dimensions,
        "auto_practicality_hint": min(80, auto_practicality),
        "auto_note": "自动化评分仅供参考；实际创新性需专利代理人或技术专家人工评估。",
        "recommendation": "建议使用 Patentics / 合享智慧 / 润桐 等专业专利分析平台进行系统化评估。",
    }


# ===== 同族专利查询 =====

def patent_family_check(patent_number: str = "", keywords: str = "") -> dict:
    """同族专利查询入口。"""
    if patent_number:
        # 根据专利号的格式判断来源
        if re.match(r"CN\d+", patent_number, re.IGNORECASE):
            sources = ["CNIPA", "Google Patents"]
        elif re.match(r"US\d+", patent_number, re.IGNORECASE):
            sources = ["USPTO", "Google Patents"]
        elif re.match(r"EP\d+", patent_number, re.IGNORECASE):
            sources = ["Espacenet", "Google Patents"]
        elif re.match(r"WO\d+", patent_number, re.IGNORECASE):
            sources = ["PATENTSCOPE", "Google Patents"]
        else:
            sources = ["Google Patents"]
    else:
        sources = ["Google Patents", "Espacenet"]

    return {
        "available": True,
        "patent_number": patent_number or "未提供",
        "suggested_sources": sources,
        "search_urls": [
            f"https://patents.google.com/?q={patent_number or keywords}&type=PATENT",
            f"https://worldwide.espacenet.com/patent/search?q={patent_number or keywords}",
        ],
        "note": "同族专利分析需在专利局网站上查询。Google Patents 提供 'Legal status' 和 'Family' 视图。",
    }


# ===== 主流程 =====

def run(input_path: str, cfg: dict) -> dict:
    """专利检查主流程。"""
    p = Path(input_path)
    if not p.exists():
        description = input_path
        design_path = ""
    else:
        design_path = str(p)
        description = ""
        if p.suffix.lower() in {".txt", ".md", ".pdf", ".docx"}:
            description = _load_text(str(p))

    content_hash = sha16_file(str(p)) if p.exists() else sha16(description.encode())

    patent_db = load_patent_db(cfg)
    features = extract_features(description, design_path)
    search_strategy = build_search_strategy(features, patent_db)
    inventiveness = inventiveness_score(features)
    family = patent_family_check(keywords=" ".join(features.get("keywords", [])[:5]))

    # 专利新颖性为启发式评估，不做自动定级（与 SKILL.md "概率而非判决"一致）：
    # 无关键词 → yellow（信息不足，无法提取技术特征）；
    # 有关键词但尚未实际检索现有技术 → orange（提示必须人工检索后再评估）
    overall = "yellow" if not features.get("keywords") else "orange"

    return {
        "type": "patent",
        "report_id": content_hash[:8],
        "content_hash": content_hash,
        "input_summary": (description[:200] + "...") if len(description) > 200 else description or design_path,
        "checks": {
            "feature_extraction": features,
            "ipc_suggestions": suggest_ipc_class(features),
            "search_strategy": search_strategy,
            "inventiveness": inventiveness,
            "patent_family": family,
        },
        "overall_risk": overall,
        "summary": _summarize(overall, features, search_strategy),
    }


def _load_text(path: str) -> str:
    """加载专利文件文本。"""
    p = Path(path)
    if not p.exists():
        return ""
    ext = p.suffix.lower()
    if ext in {".txt", ".md"}:
        return p.read_text(encoding="utf-8", errors="ignore")
    if ext == ".pdf":
        try:
            from PyPDF2 import PdfReader  # type: ignore
            reader = PdfReader(str(p))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except ImportError:
            return f"[需要 PyPDF2 来读取 PDF: {p.name}]"
    if ext == ".docx":
        try:
            import docx  # type: ignore
            d = docx.Document(str(p))
            return "\n".join(par.text for par in d.paragraphs)
        except ImportError:
            return f"[需要 python-docx 来读取 DOCX: {p.name}]"
    return p.read_text(encoding="utf-8", errors="ignore")


def _summarize(overall: str, features: dict, search: dict) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴"}
    parts = []
    if features.get("tech_fields"):
        parts.append(f"技术领域: {', '.join(features['tech_fields'][:3])}")
    if features.get("keywords"):
        parts.append(f"关键词: {', '.join(features['keywords'][:5])}")
    if search.get("ipc_suggestions"):
        parts.append(f"IPC: {search['ipc_suggestions'][0]['class'] if search['ipc_suggestions'] else 'N/A'}")
    parts.append(f"检索入口: {len(search.get('endpoints', []))} 个数据库")

    return f"{risk_emoji.get(overall, '⚪')} [{overall.upper()}] 专利检查完成；{'；'.join(parts)}"


# ===== CLI =====

def _self_test() -> dict:
    sample = "一种基于深度学习的图像识别方法，包含以下步骤：1. 输入图像预处理（resize 224x224）；2. 使用 CNN 网络特征提取；3. Softmax 分类识别；4. 输出分类结果。该方法在 ImageNet 数据集上达到 95.3% 的准确率。"
    cfg = {
        "patent_databases": str(Path(__file__).resolve().parent.parent / "data" / "patent_databases.json"),
    }
    return run(sample, cfg)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", help="专利描述文字或文件")
    args = ap.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.input:
        cfg = {
            "patent_databases": str(Path(__file__).resolve().parent.parent / "data" / "patent_databases.json"),
        }
        print(json.dumps(run(args.input, cfg), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
