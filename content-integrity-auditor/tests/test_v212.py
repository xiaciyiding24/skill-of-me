# -*- coding: utf-8 -*-
"""v2.1.2 回归测试：jieba 版本兼容 + 交付二进制防护守卫。

背景：
1. 基线 11 个测试集体崩溃：环境内 jieba 0.34 无 `lcut`（0.39 才引入），
   `text_checker.words()` 直接调 `jieba.lcut` 抛 AttributeError。
   修复：能力探测（hasattr lcut → 否则退化 list(cut)），并补回归测试。
2. 交付门禁：平台禁止 .pyc/__pycache__/.pytest_cache/隐藏文件/二进制产物，
   v2.1.1 仅靠 conftest 事后清理，无守卫测试 → 带病发布无法在测试阶段拦截。
   本文件补齐守卫断言（参考 wuzhai-finance / coffee-company 模式）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parent.parent


# ============================================================
# 1. jieba 版本兼容（修复 11 个基线失败的根因）
# ============================================================

class _FakeJiebaOld:
    """模拟旧版 jieba（<=0.38）：只有 cut 生成器，没有 lcut。"""

    @staticmethod
    def cut(text):
        # 逐字切分足以验证调用路径；_meaningful 过滤会剔除标点
        yield from list(text)


class _FakeJiebaNew:
    """模拟新版 jieba（>=0.39）：lcut 直接返回列表。"""

    @staticmethod
    def lcut(text):
        return list(text)

    @staticmethod
    def cut(text):
        yield from list(text)


def test_words_with_old_jieba_no_lcut(monkeypatch):
    """v2.1.2 修复：旧版 jieba 无 lcut 时 words() 退化到 cut，不抛 AttributeError。"""
    import text_checker

    monkeypatch.setattr(text_checker, "jieba", _FakeJiebaOld)
    monkeypatch.setattr(text_checker, "HAS_JIEBA", True)

    tokens = text_checker.words("人工智能改变了世界 AI 2026")
    assert len(tokens) > 0, "旧版 jieba 路径应正常分词"
    # 标点/空白应被 _meaningful 过滤
    assert all(t.strip() for t in tokens)


def test_words_with_new_jieba_lcut(monkeypatch):
    """回归对照：新版 jieba 有 lcut 时优先走 lcut。"""
    import text_checker

    monkeypatch.setattr(text_checker, "jieba", _FakeJiebaNew)
    monkeypatch.setattr(text_checker, "HAS_JIEBA", True)

    tokens = text_checker.words("合规审计内容检查")
    assert len(tokens) > 0


def test_words_without_jieba_fallback(monkeypatch):
    """无 jieba 环境：退化正则分词路径，中文按连续汉字块、英文按单词。"""
    import text_checker

    monkeypatch.setattr(text_checker, "jieba", None)
    monkeypatch.setattr(text_checker, "HAS_JIEBA", False)

    tokens = text_checker.words("人工智能改变了世界 AI 2026")
    assert "人工智能改变了世界" in tokens
    assert "AI" in tokens and "2026" in tokens


def test_words_pure_symbols_no_junk_tokens(monkeypatch):
    """v2.1.0 行为保持：纯符号文本不产生内容词（两条路径一致）。"""
    import text_checker

    for fake, flag in ((_FakeJiebaOld, True), (_FakeJiebaNew, True), (None, False)):
        monkeypatch.setattr(text_checker, "jieba", fake)
        monkeypatch.setattr(text_checker, "HAS_JIEBA", flag)
        assert text_checker.words("!@#$%^&*()（）、。，") == [], (
            f"纯符号应无内容词: jieba={flag}"
        )


def test_originality_and_run_survive_old_jieba(monkeypatch):
    """端到端：旧版 jieba 下 originality_score / run 不崩（基线 11 失败的复现路径）。"""
    import text_checker

    monkeypatch.setattr(text_checker, "jieba", _FakeJiebaOld)
    monkeypatch.setattr(text_checker, "HAS_JIEBA", True)

    r = text_checker._self_test()
    assert r["type"] == "text"
    assert r["overall_risk"] in ("green", "yellow", "orange", "red", "black")
    assert len(r["checks"]) == 8


# ============================================================
# 2. 字节码防护覆盖：所有 scripts/*.py 必须设 dont_write_bytecode
# ============================================================

def test_all_scripts_have_bytecode_guard():
    """v2.1.2 加固：CLI 直跑脚本（如 python scripts/text_checker.py）不经过
    tests/conftest.py，各脚本自身必须在导入期设置 sys.dont_write_bytecode，
    否则 __pycache__ 必然复发（v2.1.1 仅 3 个脚本有防护，实测残留）。"""
    scripts = sorted((SKILL_ROOT / "scripts").glob("*.py"))
    assert len(scripts) >= 11, f"scripts 数量异常: {len(scripts)}"

    missing = []
    for s in scripts:
        src = s.read_text(encoding="utf-8", errors="ignore")
        if "dont_write_bytecode" not in src:
            missing.append(s.name)
    assert not missing, f"以下脚本缺 sys.dont_write_bytecode 防护: {missing}"


# ============================================================
# 3. 交付守卫：包内严禁平台拒收的文件
#
# 注：pytest 内部会用 importlib._bootstrap_external._write_pycs_to_dir 强制
# 为 conftest/测试模块写字节码，绕过 sys.dont_write_bytecode（SKILL.md
# v2.1.1 已记录：治本不可能，只能事后清）。因此守卫断言过滤掉"本次会话内"
# 刚被强制生成的 .pyc —— 它们由 conftest.pytest_sessionfinish 在会话结束
# 瞬间物理删除；真正拦截的是"历史遗留 + 清理机制失效"两种回归。
# ============================================================

# 平台上传门禁拦截的二进制/产物扩展名（与 SKILL.md "严禁文件清单" 对齐）
_BANNED_EXTENSIONS = {
    ".pyc", ".pyo", ".pyd", ".so", ".dll",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
    ".db", ".sqlite", ".sqlite3",
    ".docx", ".doc", ".pdf", ".pptx", ".xlsx", ".xls",
    ".zip", ".rar", ".7z", ".mp3", ".mp4", ".wav",
}


def _session_start() -> float:
    """本次 pytest 会话开始时间（由 conftest 写入环境变量，避免 import 路径歧义）。"""
    import os
    try:
        return float(os.environ.get("CIA_SESSION_START", "0"))
    except ValueError:
        return 0.0


def _is_session_artifact(p: Path) -> bool:
    """是否本次会话内被强制生成的字节码（会话结束时自动清理，不视为残留）。"""
    try:
        return p.stat().st_mtime >= _session_start() - 1.0
    except OSError:
        return False


def test_no_pyc_or_pycache_in_package():
    """守卫：包内无历史遗留 .pyc 文件、无非会话期的 __pycache__ 目录。

    注：conftest 启动时已清理历史缓存，会话结束时再清一次；
    本断言拦截"清理逻辑失效/被绕过"的回归。
    """
    pyc_files = [p for p in SKILL_ROOT.rglob("*.pyc") if not _is_session_artifact(p)]
    pyc_dirs = [
        p for p in SKILL_ROOT.rglob("__pycache__")
        if p.is_dir() and any(
            f.is_file() and not _is_session_artifact(f) for f in p.iterdir()
        )
    ]
    assert not pyc_files, f"包内残留 .pyc: {[str(p) for p in pyc_files]}"
    assert not pyc_dirs, f"包内残留 __pycache__: {[str(p) for p in pyc_dirs]}"


def test_no_pytest_cache_in_package():
    """守卫：包内无 .pytest_cache（隐藏目录被平台拒收）。"""
    caches = [p for p in SKILL_ROOT.rglob(".pytest_cache") if p.is_dir()]
    assert not caches, f"包内残留 .pytest_cache: {[str(p) for p in caches]}"


def test_no_hidden_files_in_package():
    """守卫：包内无以 . 开头的隐藏文件/目录（平台对隐藏项硬拦截）。"""
    hidden = [
        p for p in SKILL_ROOT.rglob("*")
        if any(part.startswith(".") and part not in (".", "..")
               for part in p.relative_to(SKILL_ROOT).parts)
    ]
    assert not hidden, f"包内存在隐藏文件/目录: {[str(p) for p in hidden]}"


def test_no_binary_artifacts_in_package():
    """守卫：包内无二进制产物（文档/图像/压缩包/数据库等一律不入包）。
    会话期内被强制生成的 .pyc 除外（由会话结束清理机制兜底）。"""
    offenders = [
        p for p in SKILL_ROOT.rglob("*")
        if p.is_file() and p.suffix.lower() in _BANNED_EXTENSIONS
        and not (p.suffix.lower() == ".pyc" and _is_session_artifact(p))
    ]
    assert not offenders, f"包内存在被平台拒收的二进制: {[str(p) for p in offenders]}"


# ============================================================
# 4. cli_clean_pyc 兜底工具：--dry-run 不误删
# ============================================================

def test_cli_clean_pyc_dry_run_keeps_files(tmp_path):
    """cli_clean_pyc.py --dry-run 只打印不删除。"""
    import subprocess

    # 在临时目录伪造缓存残留
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "fake.cpython-311.pyc").write_bytes(b"\x00")
    (tmp_path / ".pytest_cache").mkdir()
    (tmp_path / "keep.py").write_text("x = 1", encoding="utf-8")

    script = SKILL_ROOT / "scripts" / "cli_clean_pyc.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--dry-run", "--root", str(tmp_path)],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, f"dry-run 异常: {proc.stderr}"
    # dry-run 不应删除任何文件
    assert (tmp_path / "__pycache__" / "fake.cpython-311.pyc").exists()
    assert (tmp_path / ".pytest_cache").exists()
    assert (tmp_path / "keep.py").exists()


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
