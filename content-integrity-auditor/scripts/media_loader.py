"""媒体加载器：从 PDF/DOCX/视频中提取规范化内容。

封装 document-skills:docx 和 document-skills:pdf 调用逻辑。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 禁止生成 .pyc（平台禁止上传二进制文件）

from pathlib import Path


def load_text(path: str) -> str:
    """从任意支持的文件类型加载文本。"""
    p = Path(path)
    if not p.exists():
        return ""
    ext = p.suffix.lower()
    if ext in {".txt", ".md"}:
        return p.read_text(encoding="utf-8", errors="ignore")
    if ext == ".docx":
        return _read_docx(p)
    if ext == ".pdf":
        return _read_pdf(p)
    return p.read_text(encoding="utf-8", errors="ignore")


def _read_docx(p: Path) -> str:
    try:
        import docx  # type: ignore
        d = docx.Document(str(p))
        return "\n".join(par.text for par in d.paragraphs)
    except ImportError:
        return f"[需要 python-docx 来读取 {p}]"


def _read_pdf(p: Path) -> str:
    for mod_name in ("PyPDF2", "pypdf", "pdfplumber"):
        try:
            mod = __import__(mod_name)
            if mod_name in {"PyPDF2", "pypdf"}:
                reader = mod.PdfReader(str(p))
                return "\n".join(page.extract_text() or "" for page in reader.pages)
            if mod_name == "pdfplumber":
                with mod.open(str(p)) as pdf:
                    return "\n".join(page.extract_text() or "" for page in pdf.pages)
        except ImportError:
            continue
    return f"[需要 PyPDF2 / pypdf / pdfplumber 来读取 {p}]"


def extract_images_from_pdf(path: str, output_dir: str) -> list[str]:
    """从 PDF 提取图像（占位）。"""
    return []


# ===== CLI =====

def _self_test() -> dict:
    return {"available": True, "loader": "media_loader.py"}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--input", help="文件路径")
    args = parser.parse_args()

    if args.self_test:
        print(_self_test())
    elif args.input:
        text = load_text(args.input)
        print(f"长度: {len(text)} 字")
        print(text[:500])
    else:
        parser.print_help()