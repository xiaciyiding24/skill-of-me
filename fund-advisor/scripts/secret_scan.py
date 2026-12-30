# -*- coding: utf-8 -*-
"""密钥形态扫描（secret_scan.py，v12.4 新增）

为什么要这个：SkillHub 云鼎实验室的动态引擎把包内一处真实 API Key 字面量判为
「凭据外泄特征」，评级从「安全」降到「可疑」。文档、CHANGELOG、测试里的示例值
混进真实 key 是最容易复发的路径，所以把它做成机器闸而不是口头约定。

判定口径：
  - 扫交付可见的文本（代码/文档/清单），不扫 ``data/``（用户运行期数据）与 ``.env``（用户凭证本就在那）
  - 命中密钥形态且不像占位示例才算问题：``sk-xxxx`` 后面跟 ``your-key-here`` 这种是模板，放行
  - 输出永远只给掩码片段，绝不回显完整值——否则这个扫描器自己就成了泄漏点

用法::

    python scripts/secret_scan.py            # 人读摘要
    python scripts/secret_scan.py --json     # 结构化
    python -m fund_advisor check             # 自检里带一道密钥扫描
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent

# 扫这些扩展名：会随包分发的文本；二进制与 data/ 由 _is_shipped_text 拦掉
TEXT_SUFFIXES = {".py", ".md", ".json", ".txt", ".toml", ".yaml", ".yml",
                 ".ini", ".example", ".cfg", ".sh", ".bat"}

# 目录级排除：data/ 是用户运行期数据，tests/ 里放的是打桩值（另由 test 断言其形态）
EXCLUDE_DIR_PARTS = {"data", "__pycache__", ".git", ".pytest_cache",
                     "node_modules", "reports", "uploads", "clients"}
# 文件级排除：.env 是用户自己填凭证的地方，本来就该有 key
EXCLUDE_FILES = {".env", "secret_scan.py"}

# 密钥形态：够长、够像真的
PATTERNS: List[tuple] = [
    ("openai/deepseek style key", re.compile(r"\bsk-[0-9A-Za-z]{16,}")),
    ("bearer token literal", re.compile(r"[Bb]earer\s+[0-9A-Za-z._\-]{20,}")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("JWT", re.compile(r"\beyJ[0-9A-Za-z_\-]{12,}\.[0-9A-Za-z_\-]{8,}")),
    ("32-hex secret assignment",
     re.compile(r"(?i)(secret|token|api[_-]?key|password)\s*[=:]\s*[\"']?"
                r"([0-9a-f]{32})[\"']?")),
]

# 占位/示例值特征：命中这些子串说明是模板而非真凭证
PLACEHOLDER_HINTS = (
    "your", "you-", "xxx", "example", "placeholder", "replace", "dummy",
    "sample", "template", "test-", "fake", "todo", "changeme", "abcdef",
    "0123456789", "<", "***", "input", "mykey", "yourkey", "sk-proj",
)


def _looks_placeholder(value: str) -> bool:
    low = value.lower()
    if any(h in low for h in PLACEHOLDER_HINTS):
        return True
    # 去掉 sk-/Bearer 之类前缀后，真密钥的字符多样性很高；
    # 只剩寥寥几种字符（aaaa…、0000…）的是手写示例，不该算泄漏
    body = re.sub(r"^(sk[-_]|bearer\s+|token\s+)", "", low).strip()
    return len(body) >= 8 and len(set(body)) <= 3


def mask(value: str) -> str:
    """保留首尾各 3 位用于定位，中间打码——避免扫描器自己把密钥打印出来。"""
    v = value.strip()
    if len(v) <= 8:
        return "*" * len(v)
    return f"{v[:3]}{'*' * min(12, len(v) - 6)}{v[-3:]}"


def _is_shipped_text(path: Path, base: Path) -> bool:
    if path.name in EXCLUDE_FILES:
        return False
    if path.suffix not in TEXT_SUFFIXES:
        return False
    try:
        rel_parts = path.relative_to(base).parts
    except ValueError:
        return False
    if any(part in EXCLUDE_DIR_PARTS for part in rel_parts):
        return False
    return True


def scan_file(path: Path, base: Path | None = None) -> List[Dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    root = Path(base) if base else ROOT
    try:
        shown = str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        shown = path.name
    findings: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label, pattern in PATTERNS:
            for m in pattern.finditer(line):
                value = m.group()
                if _looks_placeholder(value):
                    continue
                findings.append({
                    "file": shown,
                    "line": lineno,
                    "kind": label,
                    "matched": mask(value),
                })
    return findings


def scan(root: Path | None = None) -> Dict[str, Any]:
    """扫描包内交付文本，返回 {status, scanned_files, findings}。"""
    base = Path(root) if root else ROOT
    findings: List[Dict[str, Any]] = []
    scanned = 0
    for path in sorted(base.rglob("*")):
        if not path.is_file() or not _is_shipped_text(path, base):
            continue
        scanned += 1
        findings.extend(scan_file(path, base))
    return {
        "status": "clean" if not findings else "secret_found",
        "scanned_files": scanned,
        "finding_count": len(findings),
        "findings": findings,
        "note": ("命中即为真凭证泄漏：删除字面量、轮换该凭据，"
                 "并在 CHANGELOG 里只写 sk-**** 形态的记号。"),
    }


def main(argv: List[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    positional = [a for a in args if not a.startswith("--")]
    result = scan(Path(positional[0]) if positional else ROOT)
    if "--json" in args:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"密钥形态扫描: {result['status']} "
              f"(已扫 {result['scanned_files']} 个交付文本文件)")
        for f in result["findings"]:
            print(f"  [SECRET] {f['file']}:{f['line']} {f['kind']} → {f['matched']}")
        if result["findings"]:
            print("  → 请删除字面量并轮换凭据；示例值请写成 sk-your-key-here 形态")
    return 0 if result["status"] == "clean" else 1


if __name__ == "__main__":
    raise SystemExit(main())

# LOGGING_AND_COMMENTS_DECISIONS
# - 注释集中在「为什么」：为什么不扫 data/ 与 .env、为什么输出必须打码、
#   为什么示例值要放行。逐行语义由函数名承载，不再重复描述。
# - 无 logger：本模块是发布前一次性 CLI，print 到 stdout 即交付面；
#   接入 check 时由调用方决定是否记录，避免在导入期产生日志副作用。
