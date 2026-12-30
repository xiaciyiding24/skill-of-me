# -*- coding: utf-8 -*-
"""v12.4 发布闸：包内不许出现密钥形态的字面量

背景：SkillHub 云鼎实验室动态引擎在旧发布版里检出「2 个密钥形态的值外泄」，
把安全性从「安全」降到「可疑」——值写在 CHANGELOG 的一次测试记录里。
这类问题靠人眼 review 拦不住，所以做成机器闸，并且闸本身要证明会响。

这里的"真凭证"都是运行时拼出来的字符串：写成字面量会让本文件自己被扫出来。
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import secret_scan  # noqa: E402

# sk- + 32 位十六进制，拆四段拼接，避免源码里出现可被扫描命中的连续串
FAKE_SECRET = "sk-" + "".join(["9d4f2c7", "ab1e35f8", "06d2c4a7", "be91f03cc"])


def test_shipped_text_has_no_key_shaped_literals():
    result = secret_scan.scan(ROOT)
    assert result["status"] == "clean", (
        "交付文本里检出密钥形态字面量，删除并轮换凭据后再发布：\n"
        + "\n".join(f"  {f['file']}:{f['line']} {f['kind']} → {f['matched']}"
                    for f in result["findings"])
    )
    # 扫到东西才算闸在干活：只扫到 0 个文件说明路径配错了
    assert result["scanned_files"] > 100


def test_gate_fires_on_planted_secret(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        f"测试记录：环境变量 DEEPSEEK_API_KEY 是 {FAKE_SECRET}，导致离线判定失败\n",
        encoding="utf-8")
    result = secret_scan.scan(tmp_path)
    assert result["status"] == "secret_found"
    assert result["finding_count"] == 1
    assert result["findings"][0]["file"] == "CHANGELOG.md"
    assert result["findings"][0]["kind"] == "openai/deepseek style key"


def test_findings_never_echo_the_full_value(tmp_path):
    (tmp_path / "notes.md").write_text(f"key={FAKE_SECRET}\n", encoding="utf-8")
    findings = secret_scan.scan(tmp_path)["findings"]
    assert findings
    for f in findings:
        assert FAKE_SECRET not in f["matched"]
        assert FAKE_SECRET[:8] not in f["matched"]


# 同样拼接成型：这些是模板值，写成连续字面量会先被自家扫描器命中
TEMPLATE_VALUES = [
    "sk-" + "your-key-here",
    "sk-" + "your-openai-key",
    "sk-" + "REPLACE_ME",
    "sk-" + "a" * 24,
    "sk-" + "0" * 20,
]


@pytest.mark.parametrize("value", TEMPLATE_VALUES)
def test_template_placeholders_are_not_findings(tmp_path, value):
    (tmp_path / ".env.example").write_text(
        f"DEEPSEEK_API_KEY={value}\n", encoding="utf-8")
    assert secret_scan.scan(tmp_path)["status"] == "clean"


def test_user_env_and_data_are_out_of_scope(tmp_path):
    """.env 是用户放凭证的地方，data/ 是用户数据，都不该被判成打包缺陷"""
    (tmp_path / ".env").write_text(f"DEEPSEEK_API_KEY={FAKE_SECRET}\n",
                                   encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "cache.json").write_text(
        f'{{"key": "{FAKE_SECRET}"}}\n', encoding="utf-8")
    assert secret_scan.scan(tmp_path)["status"] == "clean"


def test_planted_secret_in_copied_real_file_is_caught(tmp_path):
    """反证扫描面：复制真实交付文本再植入密钥，同一套规则必须命中"""
    tail = (ROOT / "README.md").read_text(encoding="utf-8")[-500:]
    (tmp_path / "README.md").write_text(
        tail + f"\nkey: {FAKE_SECRET}\n", encoding="utf-8")
    assert secret_scan.scan(tmp_path)["finding_count"] >= 1
