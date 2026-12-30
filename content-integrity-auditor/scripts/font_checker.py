"""字体检查：OCR → 字形特征 → 字体库匹配。

与 image_checker 中的 font_match 互补：本模块提供更细的字形特征提取（Hu 不变矩）
和批量识别能力。建议在图像 OCR 后调用。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

import json
from pathlib import Path
from typing import Optional

try:
    import numpy as np  # type: ignore
    from PIL import Image  # type: ignore
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


# ===== Hu 不变矩（粗略实现） =====

def hu_moments(image: "Image.Image") -> Optional[list[float]]:
    """计算二值图像的 7 个 Hu 不变矩。"""
    if not HAS_DEPS:
        return None
    img = image.convert("L")
    arr = np.array(img, dtype=np.float64)
    # 二值化
    threshold = arr.mean()
    binary = (arr > threshold).astype(np.float64)

    m00 = binary.sum()
    if m00 == 0:
        return None

    h, w = binary.shape
    y, x = np.indices((h, w))

    # 质心
    cx = (x * binary).sum() / m00
    cy = (y * binary).sum() / m00

    # 中心矩（2阶 + 3阶）
    xc = x - cx
    yc = y - cy

    mu20 = ((xc ** 2) * binary).sum()
    mu02 = ((yc ** 2) * binary).sum()
    mu11 = ((xc * yc) * binary).sum()
    mu30 = ((xc ** 3) * binary).sum()
    mu03 = ((yc ** 3) * binary).sum()
    mu21 = ((xc ** 2 * yc) * binary).sum()
    mu12 = ((xc * yc ** 2) * binary).sum()

    # 归一化中心矩: η_pq = μ_pq / m00^(1 + (p+q)/2)
    scale = m00 ** (1.0 + (2.0) / 2.0)  # for 2nd order: (p+q)/2=1 → 1+1=2
    n20 = mu20 / scale
    n02 = mu02 / scale
    n11 = mu11 / scale

    scale3 = m00 ** (1.0 + (3.0) / 2.0)  # for 3rd order: (p+q)/2=1.5 → 1+1.5=2.5
    n30 = mu30 / scale3
    n03 = mu03 / scale3
    n21 = mu21 / scale3
    n12 = mu12 / scale3

    # 7 个 Hu 不变矩
    h1 = n20 + n02
    h2 = (n20 - n02) ** 2 + 4.0 * n11 ** 2
    h3 = (n30 - 3.0 * n12) ** 2 + (3.0 * n21 - n03) ** 2
    h4 = (n30 + n12) ** 2 + (n21 + n03) ** 2
    h5 = (n30 - 3.0 * n12) * (n30 + n12) * ((n30 + n12) ** 2 - 3.0 * (n21 + n03) ** 2) + \
         (3.0 * n21 - n03) * (n21 + n03) * (3.0 * (n30 + n12) ** 2 - (n21 + n03) ** 2)
    h6 = (n20 - n02) * ((n30 + n12) ** 2 - (n21 + n03) ** 2) + \
         4.0 * n11 * (n30 + n12) * (n21 + n03)
    h7 = (3.0 * n21 - n03) * (n30 + n12) * ((n30 + n12) ** 2 - 3.0 * (n21 + n03) ** 2) - \
         (n30 - 3.0 * n12) * (n21 + n03) * (3.0 * (n30 + n12) ** 2 - (n21 + n03) ** 2)

    # 对数尺度压缩
    hu = [h1, h2, h3, h4, h5, h6, h7]
    hu_signed = [float(-np.sign(h) * np.log10(abs(h) + 1e-12)) for h in hu]

    return hu_signed


def font_signature(char_image: "Image.Image") -> dict:
    """为单字符生成签名。"""
    moments = hu_moments(char_image)
    return {
        "hu_moments": moments,
        "size": char_image.size,
        "aspect_ratio": char_image.size[0] / max(1, char_image.size[1]),
    }


# ===== 字体库匹配 =====

def match_font(char_signatures: list[dict], fonts_db_path: str) -> dict:
    """根据字符签名匹配字体库（粗略）。"""
    p = Path(fonts_db_path)
    if not p.exists():
        return {"available": False, "reason": f"未找到字体库 {fonts_db_path}"}
    with p.open(encoding="utf-8") as f:
        db = json.load(f)

    # 当前实现：返回预置库列表，建议人工目视确认
    # 字形识别精度依赖深度学习模型（CRNN/AttentionOCR）
    return {
        "available": True,
        "matched_signatures": len(char_signatures),
        "fonts_in_db": len(db.get("fonts", [])),
        "recommendation": "建议结合 WhatTheFont / Font Squirrel Matcherator 确认具体字体",
        "candidates": [
            {
                "name": f.get("name"),
                "vendor": f.get("vendor"),
                "risk_level": f.get("risk_level"),
                "license_type": f.get("license_type"),
            }
            for f in db.get("fonts", [])
            if f.get("risk_level") in ("high", "medium")
        ][:10],
    }


# ===== CLI =====

def _self_test() -> dict:
    return {"available": HAS_DEPS, "reason": "PIL/NumPy 未安装" if not HAS_DEPS else "OK"}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    print(json.dumps(_self_test(), ensure_ascii=False, indent=2))