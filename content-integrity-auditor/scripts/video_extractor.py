"""视频检查：抽帧 + ASR + BGM + 字幕字体 + 深度伪造。

支持 cv2 / ffmpeg / 纯分析三种模式。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import hashlib
import json
import subprocess
import tempfile
from fractions import Fraction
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


# ===== 帧提取 =====

def extract_frames(video_path: str, fps: int = 1) -> list[str]:
    """抽帧：优先 cv2，其次 ffmpeg，最后降级。"""
    # Tier 1: OpenCV
    try:
        import cv2  # type: ignore
        cap = cv2.VideoCapture(video_path)
        if cap.isOpened():
            video_fps = cap.get(cv2.CAP_PROP_FPS) or 30
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            frame_interval = max(1, int(video_fps / fps))

            # 帧输出到系统临时目录（避免污染用户视频所在目录）；
            # 由调用方在使用完毕后负责清理
            out_dir = Path(tempfile.mkdtemp(prefix="cia_frames_"))
            saved = []
            i = 0
            idx = 0
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                if i % frame_interval == 0:
                    frame_path = out_dir / f"frame_{idx:05d}.jpg"
                    ok = cv2.imwrite(str(frame_path), frame)
                    if not ok:
                        # cv2.imwrite 对中文/unicode 路径静默失败（返回 False），
                        # 改用 imencode 编码后写字节，对 unicode 路径有效
                        success, buf = cv2.imencode(".jpg", frame)
                        if success:
                            frame_path.write_bytes(buf.tobytes())
                            ok = True
                    if ok:
                        saved.append(str(frame_path))
                        idx += 1
                i += 1
            cap.release()
            return saved
    except ImportError:
        pass

    # Tier 2: ffmpeg
    try:
        # 帧输出到系统临时目录，由调用方负责清理
        out_dir = Path(tempfile.mkdtemp(prefix="cia_frames_"))
        output_pattern = str(out_dir / "frame_%05d.jpg")
        result = subprocess.run(
            ["ffmpeg", "-i", video_path, "-vf", f"fps={fps}", "-q:v", "2",
             output_pattern, "-y"],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode == 0:
            return sorted(str(p) for p in out_dir.glob("frame_*.jpg"))
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return []


# ===== 场景检测 =====

def scene_detection(video_path: str) -> dict:
    """场景切换帧检测（直方图差异法）。"""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return {"available": False, "reason": "无法打开视频"}

        scenes = []
        prev_hist = None
        threshold = 0.5  # 直方图相关系数阈值
        frame_idx = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break
            # 计算 HSV 直方图
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])
            cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)

            if prev_hist is not None:
                corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
                if corr < threshold:
                    scenes.append({
                        "frame_index": frame_idx,
                        "timestamp_sec": round(frame_idx / (cap.get(cv2.CAP_PROP_FPS) or 30), 2),
                        "similarity": round(corr, 4),
                    })
            prev_hist = hist
            frame_idx += 1

        cap.release()
        return {
            "available": True,
            "scene_count": len(scenes),
            "scenes": scenes[:50],  # 最多返回50个
            "note": "场景切换帧检出。对这些帧进行重点图像检查（字体/AI/元素）。",
        }
    except ImportError:
        return {"available": False, "reason": "需要 opencv-python + numpy"}
    except Exception as e:
        return {"available": False, "reason": str(e)}


# ===== 视频元数据 =====

def video_metadata(video_path: str) -> dict:
    """提取视频元数据（不需解码）。"""
    p = Path(video_path)
    info = {
        "filename": p.name,
        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
        "format": p.suffix.lower(),
    }

    # 尝试 ffprobe
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format",
             "-show_streams", video_path],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            fmt = data.get("format", {})
            info.update({
                "duration_sec": round(float(fmt.get("duration", 0)), 1),
                "bitrate_kbps": round(int(fmt.get("bit_rate", 0)) / 1000, 1),
                "format_name": fmt.get("format_name", ""),
                "creation_time": fmt.get("tags", {}).get("creation_time", ""),
                "encoder": fmt.get("tags", {}).get("encoder", ""),
            })
            for stream in data.get("streams", []):
                if stream.get("codec_type") == "video":
                    info["video_codec"] = stream.get("codec_name", "")
                    info["resolution"] = f"{stream.get('width', '?')}x{stream.get('height', '?')}"
                    r_frame_rate = stream.get("r_frame_rate", "0/1")
                    try:
                        info["video_fps"] = float(Fraction(r_frame_rate))
                    except (ValueError, ZeroDivisionError):
                        info["video_fps"] = 0.0
                elif stream.get("codec_type") == "audio":
                    info["audio_codec"] = stream.get("codec_name", "")
                    info["audio_channels"] = stream.get("channels", 0)
                    info["audio_language"] = stream.get("tags", {}).get("language", "")
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError, Exception):
        pass

    return info


# ===== ASR =====

def transcribe_audio(video_path: str) -> str:
    """ASR 转写。"""
    try:
        import whisper  # type: ignore
        model = whisper.load_model("base")
        result = model.transcribe(video_path)
        return result.get("text", "")
    except ImportError:
        # 尝试提取音频后用其他方式
        return ""
    except Exception:
        return ""


# ===== 深度伪造视频检测 =====

def deepfake_frame_check(video_path: str) -> dict:
    """视频深度伪造指标检测。"""
    meta = video_metadata(video_path)
    indicators = []

    # 1. 编码器检查
    encoder = meta.get("encoder", "").lower()
    df_encoders = ["deepfacelab", "faceswap", "swapface", "facefusion"]
    for df in df_encoders:
        if df in encoder:
            indicators.append({
                "type": "deepfake_encoder",
                "matched": df,
                "severity": "high",
            })

    # 2. 创建时间异常
    creation = meta.get("creation_time", "")
    if creation:
        # 检查创建时间是否合理
        pass

    # 3. 元数据 AI 标记
    df_signatures = [
        "deepfake", "face swap", "face morph", "generated by",
        "synthetic", "manipulated", "ai generated",
    ]
    try:
        p = Path(video_path)
        raw = p.read_bytes()[:500_000]
        raw_lower = raw.decode("latin1", errors="ignore").lower()
        for sig in df_signatures:
            if sig.lower() in raw_lower:
                indicators.append({
                    "type": "deepfake_metadata",
                    "matched": sig,
                    "severity": "medium",
                })
    except Exception:
        pass

    if not indicators:
        return {
            "available": True,
            "indicators": [],
            "note": "未发现明显深度伪造标记。精确检测需逐帧面部分析（需 ML 模型）。",
            "verdict": "ok",
        }

    return {
        "available": True,
        "indicators": indicators,
        "verdict": "risk" if any(i["severity"] == "high" for i in indicators) else "review",
        "note": "发现深度伪造标记，建议人工复核。",
    }


# ===== 主流程 =====

def run(input_path: str, cfg: dict) -> dict:
    """视频检查主流程。"""
    p = Path(input_path)
    if not p.exists():
        return {
            "type": "video",
            "overall_risk": "yellow",
            "summary": f"未找到文件: {input_path}",
        }

    content_hash = sha16_file(input_path)

    # 元数据
    meta = video_metadata(input_path)

    # 抽帧
    frames = extract_frames(input_path, fps=1)

    # ASR
    asr_text = transcribe_audio(input_path)

    # BGM 检查
    bgm_check = {
        "available": False,
        "reason": "未集成音频指纹 API；建议接入 ACRCloud / 内部 BGM 库",
    }

    # 字幕字体（抽帧后 OCR 交给 font_checker）
    subtitle_font_check = {
        "available": False,
        "reason": "需先抽帧 + OCR；对字幕区域裁剪后调用 image_checker.font_match",
        "recommendation": "使用 scripts/image_checker.py 对帧图像进行 OCR 和字体检测",
    }

    # 深度伪造
    deepfake = deepfake_frame_check(input_path)

    # 风险评定
    risk_items = []
    if deepfake.get("verdict") == "risk":
        risk_items.append("red")
    elif deepfake.get("verdict") == "review":
        risk_items.append("orange")
    if asr_text and _check_misinfo_in_transcript(asr_text):
        risk_items.append("yellow")

    overall = "green"
    if "red" in risk_items:
        overall = "red"
    elif "orange" in risk_items:
        overall = "orange"
    elif not frames and not asr_text:
        overall = "yellow"

    return {
        "type": "video",
        "report_id": content_hash[:8],
        "content_hash": content_hash,
        "input_summary": p.name,
        "metadata": meta,
        "checks": {
            "frame_extraction": {
                "available": bool(frames),
                "frame_count": len(frames),
                "output_dir": str(Path(frames[0]).parent) if frames else None,
                "note": "帧输出在系统临时目录，报告生成后由调用方清理；建议配合 image_checker 对每帧检测 AI/字体/元素/深度伪造",
            },
            "asr": {
                "available": bool(asr_text),
                "text_preview": asr_text[:500] if asr_text else "",
                "length": len(asr_text),
                "note": "可用 ASR 结果复用 text_checker 进行隐私/虚假信息检测",
            },
            "bgm_copyright": bgm_check,
            "subtitle_font": subtitle_font_check,
            "deepfake_video": deepfake,
        },
        "overall_risk": overall,
        "summary": _summarize(overall, meta, len(frames), asr_text, deepfake),
    }


def _check_misinfo_in_transcript(text: str) -> bool:
    """快速检查转录文本中是否有虚假信息特征。"""
    high_risk = ["诈骗", "秘方", "根治", "包治百病", "伪科学",
                  "fraud", "miracle", "pseudoscience", "hoax"]
    text_lower = text.lower()
    return any(kw in text_lower for kw in high_risk)


def _summarize(overall: str, meta: dict, frame_count: int, asr_text: str, deepfake: dict) -> str:
    risk_emoji = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "black": "⚫"}
    parts = []
    parts.append(f"视频 {meta.get('filename', '')} ({meta.get('size_mb', 0)}MB)")
    if meta.get("duration_sec"):
        parts.append(f"时长 {meta.get('duration_sec')}s")
    if meta.get("resolution"):
        parts.append(f"{meta.get('resolution')}")
    if frame_count:
        parts.append(f"抽帧 {frame_count} 帧")
    if asr_text:
        parts.append(f"ASR {len(asr_text)} 字")
    if deepfake.get("indicators"):
        parts.append(f"深度伪造标记 {len(deepfake['indicators'])} 个")

    return f"{risk_emoji.get(overall, '⚪')} [{overall.upper()}] {'；'.join(parts[1:]) if len(parts) > 1 else ''}"


# ===== CLI =====

def _self_test() -> dict:
    return {"available": False, "reason": "无示例视频；请用 --input <path> 指定 mp4"}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input", help="视频文件路径")
    args = ap.parse_args()

    if args.self_test:
        print(json.dumps(_self_test(), ensure_ascii=False, indent=2))
    elif args.input:
        cfg = {}
        print(json.dumps(run(args.input, cfg), ensure_ascii=False, indent=2))
    else:
        ap.print_help()
