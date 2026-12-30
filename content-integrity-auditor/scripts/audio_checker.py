"""音频检查：BGM 版权 + 语音合成检测 + 广告合规 + 声纹冒用。

可作为模块被 menu_router 调用，也可在命令行直接运行：
  python audio_checker.py --self-test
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


# ===== 音频元数据检查 =====

def audio_metadata_check(path: str) -> dict:
    """检查音频文件元数据中的版权信息。"""
    p = Path(path)
    if not p.exists():
        return {"available": False, "reason": f"文件不存在: {path}"}

    ext = p.suffix.lower()

    # 尝试使用 mutagen 读取元数据
    try:
        from mutagen import File  # type: ignore
        audio = File(str(p))
        if audio is None:
            return {"available": False, "reason": f"不支持的文件格式或无法读取元数据: {ext}"}

        metadata = {}
        for k, v in audio.items():
            key = k.lower()
            val = str(v[0]) if isinstance(v, list) and len(v) > 0 else str(v)
            metadata[key] = val

        # 提取关键版权信息
        copyright_fields = {}
        for key in ["©", "copyright", "organization", "artist", "album", "title",
                     "tcom", "tpub", "tsrc", "tlen", "tflt", "tmcl"]:
            if key in metadata:
                copyright_fields[key] = metadata[key]

        copyright_markers = [
            "all rights reserved", "copyright", "©", "licensed to",
            "publisher", "label", "record label",
        ]

        risk_signals = []
        for key, value in copyright_fields.items():
            for marker in copyright_markers:
                if marker.lower() in str(value).lower():
                    risk_signals.append({
                        "key": key,
                        "value": str(value)[:120],
                        "matched": marker,
                    })

        return {
            "available": True,
            "format": ext,
            "has_metadata": len(metadata) > 0,
            "copyright_fields": copyright_fields,
            "risk_signals": risk_signals,
            # 无风险信号即为干净文件，不应强制 review 拖低整体评级
            "verdict": "risk" if risk_signals else "ok",
            "note": "元数据中的版权标记表明此音频可能受版权保护。商业使用前必须确认授权。",
        }
    except ImportError:
        pass

    # 无 mutagen 时检查文件基本信息
    raw = p.read_bytes()[:100_000]
    raw_lower = raw.decode("latin1", errors="ignore").lower()

    copyright_markers = ["copyright", "©", "all rights reserved",
                          "licensed to", "sound recording", "phonogram"]
    hits = [m for m in copyright_markers if m in raw_lower]

    return {
        "available": True,
        "format": ext,
        "has_metadata": False,
        "note": "mutagen 未安装，仅做原始字节扫描。建议 pip install mutagen 获取完整元数据。",
        "raw_byte_copyright_hits": hits,
        "verdict": "risk" if hits else "unknown",
    }


# ===== BGM 匹配 =====

def bgm_match(path: str, music_db_path: str) -> dict:
    """与 music_sources_db 进行粗略匹配。"""
    if not music_db_path or not str(music_db_path).strip():
        # v2.0.2 修复：空字符串在 Windows 上变成 Path('.')，会触发 PermissionError
        return {"available": False, "reason": "未提供音乐库路径（music_sources_db 配置为空）"}

    p = Path(music_db_path)
    if not p.exists() or not p.is_file():
        return {"available": False, "reason": f"未找到音乐库 {music_db_path}"}

    with p.open(encoding="utf-8") as f:
        db = json.load(f)

    # 先尝试元数据中的信息
    meta = audio_metadata_check(path)

    # 提取可搜索的关键词
    search_terms = []
    if meta.get("available") and meta.get("copyright_fields"):
        for v in meta["copyright_fields"].values():
            search_terms.append(str(v).lower())

    sources = db.get("sources", [])
    matches = []
    for source in sources:
        source_text = " ".join([
            source.get("name", ""),
            source.get("vendor", ""),
            source.get("vendor_en", ""),
        ]).lower()
        for term in search_terms:
            if term and term in source_text:
                matches.append(source)
                break

    return {
        "available": True,
        "matches": matches,
        "total_sources_checked": len(sources),
        "verdict": (
            "ok" if not matches
            else "review" if all(s.get("commercial_use") in (True, "with_subscription") for s in matches)
            else "risk"
        ),
        "note": "基于元数据关键词匹配，精确匹配需音频指纹 API（如 ACRCloud）。",
    }


# ===== 语音合成检测 =====

def voice_synthesis_detect(path: str) -> dict:
    """语音合成/深度伪造语音检测（启发式版本）。"""
    indicators = []

    # 检查元数据中的 TTS/AI 标记
    tts_signatures = [
        "tts", "text-to-speech", "text to speech",
        "azure speech", "google cloud text-to-speech", "amazon polly",
        "elevenlabs", "murf", "wellsaid", "resemble",
        "coqui", "espeak", "festival", "vocaloid",
        "voicemod", "voicify", "descript", "play.ht",
        "synthesized voice", "synthetic voice", "ai voice",
    ]

    try:
        p = Path(path)
        raw = p.read_bytes()[:200_000]
        raw_lower = raw.decode("latin1", errors="ignore").lower()
        for sig in tts_signatures:
            if sig.lower() in raw_lower:
                indicators.append({
                    "type": "tts_signature",
                    "matched": sig,
                    "severity": "medium",
                })
    except Exception:
        pass

    # 元数据检查
    meta = audio_metadata_check(path)
    if meta.get("available"):
        all_text = json.dumps(meta.get("copyright_fields", {}), ensure_ascii=False).lower()
        for sig in tts_signatures:
            if sig.lower() in all_text:
                indicators.append({
                    "type": "metadata_tts",
                    "matched": sig,
                    "severity": "medium",
                })

    # AI 语音特征说明（需要实际音频信号处理）
    known_ai_features = [
        "频谱图异常的平滑度（无呼吸停顿的自然变化）",
        "情感转折生硬（无自然渐变）",
        "发音间无呼吸声",
        "基频（F0）过度平稳",
        "共振峰轨迹异常",
    ]

    if not indicators:
        return {
            "available": True,
            "indicators": [],
            "verdict": "ok",
            "ai_voice_analysis_features": known_ai_features,
            "note": "未发现 TTS/AI 标记。⚠️ 但无法进行音频信号级分析（需 Whisper/频谱分析工具）。建议人工听辨复核。",
        }

    return {
        "available": True,
        "indicators": indicators,
        "verdict": "risk" if len(indicators) >= 2 else "review",
        "ai_voice_analysis_features": known_ai_features,
        "note": "发现 TTS/AI 语音标记。如未在内容中声明 AI 配音，建议标注。",
    }


# ===== 广告合规 =====

def ad_compliance_check(description_or_text: str) -> dict:
    """检查音频广告合规。"""
    issues = []

    # 中国《广告法》绝对化用语
    absolute_terms = [
        "国家级", "最高级", "最佳", "最好", "第一",
        "唯一", "独家", "最优", "极致", "顶级",
        "绝对", "万能", "完美", "终极",
    ]
    for term in absolute_terms:
        if term in description_or_text:
            issues.append({
                "type": "absolute_claim",
                "term": term,
                "severity": "high",
                "law": "中国《广告法》第九条",
                "description": f"含绝对化用语 '{term}'",
            })

    # 虚假宣传标记
    false_claim_markers = [
        "治愈率100%", "根治", "永不复发", "包治百病",
        "立即见效", "一瓶见效", "永不反弹",
        "没有任何副作用", "绝对安全",
    ]
    for marker in false_claim_markers:
        if marker in description_or_text:
            issues.append({
                "type": "false_advertising",
                "marker": marker,
                "severity": "critical",
                "description": f"疑似虚假宣传: '{marker}'",
            })

    # 缺少广告标识（\b 词边界避免 download/read/leader 等词误命中 "ad"）
    has_ad_label = bool(re.search(r"(?:广告|\bads?\b|推广|赞助|商业合作)", description_or_text, re.IGNORECASE))
    is_ad_content = bool(re.search(r"(?:购买|下单|点击|链接|优惠|折扣|限量|限时)", description_or_text))
    if is_ad_content and not has_ad_label:
        issues.append({
            "type": "missing_ad_label",
            "severity": "medium",
            "description": "内容疑似广告但缺少'广告'标识。根据《互联网广告管理办法》需标注。",
        })

    if not issues:
        return {"available": True, "issues": [], "verdict": "ok"}

    has_critical = any(i["severity"] == "critical" for i in issues)
    return {
        "available": True,
        "issues": issues,
        "issue_count": len(issues),
        "verdict": "critical" if has_critical else "risk" if len(issues) >= 3 else "review",
        "note": "基于文本关键词检测。音频响度合规需通过响度表测量（ITU-R BS.1770）。",
    }


# ===== 主流程 =====

def run(input_path: str, cfg: dict) -> dict:
    """音频检查主流程。"""
    p = Path(input_path)
    if not p.exists():
        return {
            "type": "audio",
            "overall_risk": "yellow",
            "summary": f"未找到文件: {input_path}",
        }

    content_hash = sha16_file(input_path)
    size_mb = p.stat().st_size / (1024 * 1024)

    metadata = audio_metadata_check(input_path)
    bgm = bgm_match(input_path, cfg.get("music_sources_db", ""))
    tts = voice_synthesis_detect(input_path)

    # ASR 文本用于广告合规检查（如有）
    asr_text = _transcribe_audio(input_path)
    if asr_text:
        ad = ad_compliance_check(asr_text)
    else:
        # 无 ASR 时跳过广告合规检查（不能拿文件名冒充内容），明确标记原因
        ad = {
            "available": False,
            "reason": "ASR 不可用（需安装 whisper），跳过广告文本合规检查",
            "issue_count": 0,
            "verdict": "ok",
            "note": "仅依赖元数据和文件名分析，不检测语音内容中的绝对化用语/虚假宣传。",
        }

    checks = {
        "audio_metadata": metadata,
        "bgm_matching": bgm,
        "voice_synthesis": tts,
        "ad_compliance": ad,
    }

    # 风险评级
    risk_levels = []
    for check in checks.values():
        v = check.get("verdict", "")
        if v == "critical":
            risk_levels.append("black")
        elif v == "risk":
            risk_levels.append("red")
        elif v == "review":
            risk_levels.append("yellow")

    overall = "green"
    if "black" in risk_levels:
        overall = "black"
    elif "red" in risk_levels:
        overall = "red"
    elif len(risk_levels) >= 2:
        overall = "orange"
    elif "yellow" in risk_levels:
        overall = "yellow"

    return {
        "type": "audio",
        "report_id": content_hash[:8],
        "content_hash": content_hash,
        "input_summary": p.name,
        "size_mb": round(size_mb, 2),
        "checks": checks,
        "overall_risk": overall,
        "summary": _summarize(overall, checks, p.name, size_mb, asr_text),
    }


def _transcribe_audio(path: str) -> str:
    """尝试转录音频为文字。"""
    try:
        import whisper  # type: ignore
        model = whisper.load_model("base")
        result = model.transcribe(path)
        return result.get("text", "")
    except ImportError:
        return ""
    except Exception:
        return ""


def _summarize(overall: str, checks: dict, fname: str, size_mb: float, asr_text: str) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "black": "⚫"}
    parts = [f"音频 {fname} ({size_mb:.1f}MB)"]

    meta = checks.get("audio_metadata", {})
    if meta.get("risk_signals"):
        parts.append(f"版权标记 {len(meta['risk_signals'])} 个")

    bgm = checks.get("bgm_matching", {})
    if bgm.get("matches"):
        parts.append(f"匹配音乐库 {len(bgm['matches'])} 项")

    tts = checks.get("voice_synthesis", {})
    if tts.get("indicators"):
        parts.append(f"TTS 标记 {len(tts['indicators'])} 个")

    ad = checks.get("ad_compliance", {})
    if ad.get("issue_count", 0) > 0:
        parts.append(f"广告问题 {ad['issue_count']} 处")

    if asr_text:
        parts.append(f"ASR {len(asr_text)} 字")

    return f"{risk_emoji.get(overall, '⚪')} [{overall.upper()}] {'；'.join(parts[1:]) if len(parts) > 1 else '未发现明显风险'}"


# ===== CLI =====

def _self_test() -> dict:
    return {
        "available": True,
        "type": "audio_checker",
        "note": "请用 --input <path> 指定音频文件进行实际检查",
        "supported_formats": [".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma"],
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", help="音频文件路径")
    args = ap.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.input:
        cfg = {
            "music_sources_db": str(Path(__file__).resolve().parent.parent / "data" / "music_sources_db.json"),
        }
        print(json.dumps(run(args.input, cfg), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
