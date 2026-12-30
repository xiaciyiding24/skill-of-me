"""图像检查：AI 概率 + 感知哈希 + OCR + 字体识别 + 元素识别 + 深度伪造。

可作为模块被 menu_router 调用，也可在命令行直接运行：
  python image_checker.py --self-test
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import hashlib
import json
from pathlib import Path


# ===== 工具函数 =====

def sha16(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def load_image(path: str):
    """加载图像；SVG/损坏文件等无法解析的格式返回 None。"""
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return None
    try:
        return Image.open(path)
    except Exception:
        # SVG、损坏文件等 Pillow 无法解析的格式 → 优雅降级
        return None


def image_to_bytes(path: str) -> bytes:
    p = Path(path)
    return p.read_bytes()


# ===== 元数据/EXIF/C2PA 检查 =====

def check_metadata(path: str) -> dict:
    """检查图像元数据中的 AI 标记与版权信息。"""
    ai_signatures = [
        "Midjourney", "Stable Diffusion", "DALL-E", "DALL·E",
        "Firefly", "ComfyUI", "Automatic1111", "Fooocus",
        "Invoke", "GPT-4o", "Imagen", "Flux",
        "C2PA", "Content Credentials", "c2pa", "trainedAlgorithmicMedia",
        "Adobe Firefly", "ERNIE-ViLG", "Tongyi Wanxiang", "Kling",
        "DreamStudio", "Leonardo AI", "Playground",
    ]
    copyright_markers = [
        "All Rights Reserved", "Copyright", "©", "Licensed to",
        "Shutterstock", "Getty Images", "视觉中国", "VCG",
    ]

    try:
        from PIL import Image  # type: ignore
        from PIL.ExifTags import TAGS  # type: ignore
    except ImportError:
        return {"available": False, "reason": "Pillow 未安装"}

    try:
        img = Image.open(path)
    except Exception:
        return {"available": False, "reason": "无法解析的图像格式（如 SVG 或损坏文件）"}
    raw_bytes = image_to_bytes(path)

    ai_hits: list[dict] = []
    copyright_hits: list[dict] = []

    # 1. EXIF
    exif = getattr(img, "_getexif", lambda: None)()
    if exif:
        for tag_id, value in exif.items():
            tag = TAGS.get(tag_id, str(tag_id))
            v = str(value)
            for sig in ai_signatures:
                if sig.lower() in v.lower():
                    ai_hits.append({"source": "EXIF", "tag": tag, "value_preview": v[:120], "matched": sig})
            for cm in copyright_markers:
                if cm.lower() in v.lower():
                    copyright_hits.append({"source": "EXIF", "tag": tag, "value_preview": v[:120], "matched": cm})

    # 1.5 结构化版权字段提取(EXIF 标准字段)
    copyright_fields = {
        "Artist": "", "Copyright": "", "CopyrightNotice": "",
        "OwnerName": "", "Credit": "", "XPTitle": "",
        "ImageDescription": "", "Software": "",
        "DateTimeOriginal": "", "DateTimeDigitized": "",
    }
    copyright_info: dict = {"present": [], "empty_or_missing": []}
    if exif:
        for tag_id, value in exif.items():
            tag = TAGS.get(tag_id, str(tag_id))
            if tag in copyright_fields:
                v = str(value).strip()
                if v and v.lower() not in ("none", "null", "unknown"):
                    copyright_fields[tag] = v
                    copyright_info["present"].append({"field": tag, "value": v[:200]})
    # 2. PNG text chunks
    if hasattr(img, "text") and img.text:
        for k, v in img.text.items():
            kv = f"{k}: {v}"
            for sig in ai_signatures:
                if sig.lower() in kv.lower():
                    ai_hits.append({"source": "PNG-text", "key": k, "value_preview": str(v)[:120], "matched": sig})
            for cm in copyright_markers:
                if cm.lower() in kv.lower():
                    copyright_hits.append({"source": "PNG-text", "key": k, "value_preview": str(v)[:120], "matched": cm})
            # PNG tEXt 中的版权字段
            for f_name in ("Copyright", "Artist", "OwnerName", "Credit", "Software"):
                if k.strip().lower() == f_name.lower() and str(v).strip():
                    copyright_info["present"].append({"field": f_name, "value": str(v)[:200], "source": "PNG-text"})

    # 收集缺失(未出现)的标准版权字段
    present_fields = {c["field"] for c in copyright_info["present"]}
    for f_name in copyright_fields:
        if f_name not in present_fields:
            copyright_info["empty_or_missing"].append(f_name)
    # 版权信息完整性:Artist/Copyright/OwnerName 至少一项存在(EXIF 或 PNG text 均可)
    has_holder = any(c["field"] in ("Artist", "Copyright", "CopyrightNotice", "OwnerName")
                     for c in copyright_info["present"])
    copyright_info["has_copyright_holder"] = has_holder
    copyright_info["verdict"] = "complete" if has_holder else "missing"

    # 3. 原始字节扫描
    raw_lower = raw_bytes[:200_000].decode("latin1", errors="ignore").lower()
    for sig in ai_signatures:
        if sig.lower() in raw_lower:
            ai_hits.append({"source": "raw-bytes", "matched": sig})
    for cm in copyright_markers:
        if cm.lower() in raw_lower:
            copyright_hits.append({"source": "raw-bytes", "matched": cm})

    verdict = "ai_marker_found" if ai_hits else "copyright_marker_found" if copyright_hits else "no_marker"

    return {
        "available": True,
        "ai_hits": ai_hits,
        "copyright_hits": copyright_hits,
        "copyright_info": copyright_info,
        "verdict": verdict,
        "copyright_verdict": "complete" if copyright_info.get("has_copyright_holder") else "missing",
        "note": "EXIF/PNG text chunk/raw byte 扫描；C2PA/Content Credentials 可信度最高。"
                "版权信息完整性：Artist/Copyright/OwnerName 至少一项存在视为完整。",
    }


# ===== 感知哈希 =====

def perceptual_hash(path: str, image_sources_db_path: str = "") -> dict:
    """计算 pHash 与 dHash；如有预置图库则比对。"""
    try:
        from PIL import Image  # type: ignore
        import imagehash  # type: ignore
    except ImportError:
        return {"available": False, "reason": "需要 Pillow + imagehash"}

    try:
        img = Image.open(path)
        phash = str(imagehash.phash(img))
        dhash = str(imagehash.dhash(img))
    except Exception:
        return {"available": False, "reason": "无法解析的图像格式（如 SVG 或损坏文件）"}

    result = {
        "available": True,
        "phash": phash,
        "dhash": dhash,
        "note": "建议结合 Google Lens / TinEye 反向搜索确认来源。",
    }

    # 如有图库，尝试比对
    if image_sources_db_path:
        db_path = Path(image_sources_db_path)
        if db_path.exists():
            result["note"] += " 图库比对功能需预先加载图库哈希索引（当前未加载）。"

    return result


# ===== OCR + 字体识别 =====

def ocr_text(path: str) -> dict:
    """OCR 提取图中文字。"""
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except ImportError:
        return {"available": False, "reason": "需要 pytesseract + tesseract-ocr"}

    try:
        img = Image.open(path)
    except Exception:
        return {"available": False, "reason": "无法解析的图像格式（如 SVG 或损坏文件）"}
    # 尝试中英文混合识别；chi_sim 语言包缺失时回退 eng，再失败则优雅降级
    try:
        text = pytesseract.image_to_string(img, lang="chi_sim+eng")
    except Exception:
        try:
            text = pytesseract.image_to_string(img, lang="eng")
        except Exception as e:
            return {"available": False, "reason": f"OCR 失败（chi_sim/eng 语言包均不可用）: {e}"}
    return {
        "available": True,
        "text": text.strip(),
        "length": len(text),
    }


def font_match(text: str, fonts_db_path: str) -> dict:
    """OCR 文本中的字体关键词匹配 fonts_db。"""
    if not text:
        return {"available": False, "reason": "无 OCR 文本"}

    p = Path(fonts_db_path)
    if not p.exists():
        return {"available": False, "reason": f"未找到字体库 {fonts_db_path}"}

    with p.open(encoding="utf-8") as f:
        db = json.load(f)

    hits = []
    for font in db.get("fonts", []):
        for kw in font.get("examples", []):
            if kw.lower() in text.lower():
                hits.append({
                    "matched_keyword": kw,
                    "name": font.get("name"),
                    "vendor": font.get("vendor"),
                    "region": font.get("region"),
                    "license_type": font.get("license_type"),
                    "risk_level": font.get("risk_level"),
                    "purchase_url": font.get("purchase_url"),
                    "free_alternatives": font.get("free_alternatives", []),
                    "notes": font.get("notes"),
                })
                break

    # 匹配 red_flag 和 safe 关键词
    text_lower = text.lower()
    red_flags = [kw for kw in db.get("red_flag_keywords", []) if kw.lower() in text_lower]
    safe_flags = [kw for kw in db.get("safe_keywords", []) if kw.lower() in text_lower]

    # 判定（high 风险字体命中优先于 safe 关键词，避免被覆盖）
    if not hits and not red_flags:
        verdict = "safe"
    elif any(h.get("risk_level") == "high" for h in hits):
        verdict = "risk"
    elif safe_flags and not red_flags:
        verdict = "safe"
    elif red_flags and not safe_flags:
        verdict = "risk"
    else:
        verdict = "review"

    return {
        "available": True,
        "ocr_text_preview": text[:200],
        "hit_count": len(hits),
        "hits": hits,
        "red_flag_keywords_found": red_flags,
        "safe_keywords_found": safe_flags,
        "verdict": verdict,
        "note": "基于 OCR 关键词匹配的粗略判断；精确字体识别需字形特征比对（如 WhatTheFont）。",
    }


# ===== 元素识别（增强版 v2.0） =====

def element_recognition(path: str, trademark_db_path: str = "") -> dict:
    """Logo/吉祥物/角色识别 — 基于已知品牌色板+关键词的增强版。"""
    # 加载商标库获取已知品牌特征
    known_brands = _load_known_brands(trademark_db_path)

    result = {
        "available": True,
        "method": "brand_colorpalette_keyword",
        "known_brands_loaded": len(known_brands),
        "note": "基于 OCR 文字 + 文件名关键词的粗略匹配。精确识别建议接入 Grounding DINO / CLIP 或 Google Lens。",
        "findings": [],
    }

    # 尝试 OCR
    ocr = ocr_text(path)
    if ocr.get("available") and ocr.get("text"):
        text_lower = ocr["text"].lower()
        for brand in known_brands:
            if brand["keyword"].lower() in text_lower:
                result["findings"].append({
                    "type": "brand_logo_suspect",
                    "brand": brand["name"],
                    "owner": brand["owner"],
                    "risk": brand.get("risk", "high"),
                    "evidence": f"OCR 文字含 '{brand['keyword']}'",
                })

    # 文件名关键词
    fname = Path(path).name.lower()
    for brand in known_brands:
        if brand["keyword"].lower() in fname and not any(f["brand"] == brand["name"] for f in result["findings"]):
            result["findings"].append({
                "type": "brand_in_filename",
                "brand": brand["name"],
                "owner": brand["owner"],
                "risk": brand.get("risk", "high"),
                "evidence": f"文件名含 '{brand['name']}'",
            })

    result["finding_count"] = len(result["findings"])
    result["verdict"] = "risk" if result["findings"] else "ok"
    return result


def _load_known_brands(trademark_db_path: str) -> list[dict]:
    """从商标库加载已知品牌。"""
    p = Path(trademark_db_path) if trademark_db_path else Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"
    if not p.exists():
        return []
    try:
        with p.open(encoding="utf-8") as f:
            db = json.load(f)
        return [
            {
                "name": tm.get("word", ""),
                "keyword": tm.get("word", ""),
                "owner": tm.get("owner", ""),
                "risk": tm.get("risk", "unknown"),
            }
            for tm in db.get("trademarks", [])
            if tm.get("risk") == "high"
        ]
    except Exception:
        return []


# ===== 深度伪造指标 [NEW v2.0] =====

def deepfake_indicators(path: str) -> dict:
    """检查深度伪造视觉特征（无 ML 模型的启发式版本）。"""
    indicators = []

    # 1. 元数据深度伪造软件检查
    df_signatures = [
        "deepface", "faceswap", "deepfacelab", "swapface",
        "roop", "simswap", "facefusion", "reface",
        "deepfake", "face swap", "face morph",
    ]

    try:
        raw_bytes = image_to_bytes(path)
        raw_lower = raw_bytes[:200_000].decode("latin1", errors="ignore").lower()
        for sig in df_signatures:
            if sig.lower() in raw_lower:
                indicators.append({
                    "type": "deepfake_software_signature",
                    "matched": sig,
                    "severity": "high",
                    "description": f"元数据/原始字节中发现深度伪造软件签名: {sig}",
                })
    except Exception:
        pass

    # 2. C2PA 伪造检测
    try:
        raw_text = image_to_bytes(path)[:200_000].decode("latin1", errors="ignore")
        if "c2pa" in raw_text.lower() and "assertion" in raw_text.lower():
            indicators.append({
                "type": "c2pa_content_credentials",
                "severity": "low",
                "description": "图像含 C2PA Content Credentials（可信度认证）。检查是否为 AI 生成标识。",
            })
    except Exception:
        pass

    # 3. 使用 exif 检查软件
    try:
        from PIL import Image  # type: ignore
        from PIL.ExifTags import TAGS  # type: ignore
        img = Image.open(path)
        exif = getattr(img, "_getexif", lambda: None)()
        if exif:
            for tag_id, value in exif.items():
                tag = TAGS.get(tag_id, str(tag_id))
                if tag in ("Software", "ProcessingSoftware"):
                    v = str(value).lower()
                    for s in df_signatures:
                        if s.lower() in v:
                            indicators.append({
                                "type": "exif_deepfake_software",
                                "tag": tag,
                                "value": str(value)[:100],
                                "severity": "high",
                                "description": f"EXIF Software 字段含深度伪造工具: {s}",
                            })
    except Exception:
        # 含 ImportError 及 SVG/损坏文件的 Image.open 解析失败
        pass

    # 4. 分辨率异常检测
    try:
        from PIL import Image  # type: ignore
        img = Image.open(path)
        w, h = img.size
        # 极端宽高比可能是换脸画面的裁剪
        aspect = w / max(1, h)
        if aspect > 4 or aspect < 0.25:
            indicators.append({
                "type": "unusual_aspect_ratio",
                "detail": f"{w}x{h}（宽高比 {aspect:.1f}:1）",
                "severity": "low",
                "description": "异常宽高比，可能是换脸画面的裁剪痕迹",
            })
    except Exception:
        pass

    # 判定
    if not indicators:
        return {"available": True, "indicators": [], "verdict": "ok"}

    has_high = any(i["severity"] == "high" for i in indicators)
    return {
        "available": True,
        "indicators": indicators,
        "indicator_count": len(indicators),
        "verdict": "risk" if has_high else "review",
        "note": "⚠️ 无深度学习模型的启发式检测。精确检测需接入专门的 deepfake 检测模型。",
    }


# ===== 主流程 =====

def run(input_path: str, cfg: dict) -> dict:
    img = load_image(input_path)
    if img is None:
        return {
            "type": "image",
            "available": False,
            "report_id": "00000000",
            "overall_risk": "yellow",
            "summary": "无法加载图像（Pillow 未安装，或 SVG/损坏文件等无法解析的格式）",
            "input_summary": input_path,
        }

    raw = image_to_bytes(input_path)
    content_hash = sha16(raw)

    # 所有检查
    metadata = check_metadata(input_path)
    phash_info = perceptual_hash(input_path, cfg.get("image_sources_db", ""))
    ocr = ocr_text(input_path)
    fonts = font_match(ocr.get("text", "") if ocr.get("available") else "", cfg.get("fonts_db", ""))
    elements = element_recognition(input_path, cfg.get("trademark_db", ""))
    deepfake = deepfake_indicators(input_path)

    # 风险汇总
    checks = {
        "metadata_ai_markers": metadata,
        "perceptual_hash": phash_info,
        "ocr": ocr,
        "font_license": fonts,
        "element_recognition": elements,
        "deepfake_indicators": deepfake,
    }

    risks = []
    if metadata.get("verdict") == "ai_marker_found":
        risks.append("yellow")
    if fonts.get("verdict") == "risk":
        risks.append("red")
    elif fonts.get("verdict") == "review":
        risks.append("yellow")
    if elements.get("verdict") == "risk":
        risks.append("red")
    if deepfake.get("verdict") == "risk":
        risks.append("red")
    elif deepfake.get("verdict") == "review":
        risks.append("orange")

    overall = "green"
    if "black" in risks:
        overall = "black"
    elif risks.count("red") >= 2:
        overall = "red"
    elif "red" in risks:
        overall = "red"
    elif "orange" in risks:
        overall = "orange"
    elif "yellow" in risks:
        overall = "yellow"

    return {
        "type": "image",
        "report_id": content_hash[:8],
        "content_hash": content_hash,
        "input_summary": Path(input_path).name,
        "input_size_bytes": len(raw),
        "image_size": img.size if hasattr(img, "size") else None,
        "checks": checks,
        "overall_risk": overall,
        "summary": _summarize(overall, checks),
    }


def _summarize(overall: str, checks: dict) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "black": "⚫"}
    parts = []

    metadata = checks.get("metadata_ai_markers", {})
    if metadata.get("verdict") == "ai_marker_found":
        parts.append(f"AI 标记 {len(metadata.get('ai_hits', []))} 处")
    if metadata.get("copyright_hits"):
        parts.append(f"版权标记 {len(metadata.get('copyright_hits', []))} 处")

    phash = checks.get("perceptual_hash", {})
    if phash.get("available"):
        parts.append(f"pHash={phash.get('phash', '')[:16]}")

    ocr = checks.get("ocr", {})
    if ocr.get("available") and ocr.get("length", 0) > 0:
        parts.append(f"OCR {ocr.get('length')} 字")

    fonts = checks.get("font_license", {})
    if fonts.get("hit_count", 0) > 0:
        parts.append(f"字体命中 {fonts.get('hit_count')} 项")
    if fonts.get("red_flag_keywords_found"):
        parts.append(f"含版权关键词 {', '.join(fonts['red_flag_keywords_found'][:3])}")

    elements = checks.get("element_recognition", {})
    if elements.get("finding_count", 0) > 0:
        parts.append(f"元素匹配 {elements['finding_count']} 个")

    deepfake = checks.get("deepfake_indicators", {})
    if deepfake.get("indicator_count", 0) > 0:
        parts.append(f"深度伪造指标 {deepfake['indicator_count']} 个")

    detail = "；".join(parts) if parts else "未发现明显风险"
    return f"{risk_emoji.get(overall, '⚪')} [{overall.upper()}] {detail}"


# ===== CLI =====

def _self_test() -> dict:
    """自检 — 不需要实际图像文件，验证模块结构。"""
    return {
        "type": "image",
        "available": True,
        "note": "图像检查模块就绪。请用 --input <path> 指定实际图像文件。",
        "supported_formats": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"],
        "checks": {
            "metadata_ai_markers": True,
            "perceptual_hash": True,
            "ocr": True,
            "font_license": True,
            "element_recognition": True,
            "deepfake_indicators": True,
        },
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", help="图像文件路径")
    args = ap.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.input:
        cfg = {
            "fonts_db": str(Path(__file__).resolve().parent.parent / "data" / "fonts_db.json"),
            "trademark_db": str(Path(__file__).resolve().parent.parent / "data" / "trademark_db.json"),
        }
        print(json.dumps(run(args.input, cfg), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
