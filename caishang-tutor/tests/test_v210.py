# -*- coding: utf-8 -*-
"""v3.0.0 投教强化专题回归：四篇 references 文档内容完整性 + SKILL.md 强化引用。

v3.0.0 调整：
- index-fund-guide.md 已删除（产品选择方法论）
- 新增 disclosure-reading.md（信息披露阅读指南）
- risk-level-suitability.md 从"匹配"改为"披露阅读"
- SKILL.md / _meta.json 版本同步守护更新到 3.1.0

守护点：
1. 四篇投保专题存在、内容充实且覆盖关键主题关键词
2. SKILL.md 新增「强化知识引用」章节且四篇全部挂接
3. SKILL.md / _meta.json 版本同步到 3.1.0
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 每篇专题：文件名 → 必须命中的关键主题词（覆盖需求清单的核心点）
# v3.0.0：替换 index-fund-guide → disclosure-reading，risk-level-suitability 主题词更新
TOPICS = {
    'risk-level-suitability.md': ['R1', 'R5', 'C1', 'C5', '适当性', '披露义务', '销售机构', '合规'],
    'disclosure-reading.md': ['基金合同', '招募说明书', '产品资料概要', '信息披露', '巨潮', '净值', '红旗信号'],
    'anti-fraud-checklist.md': ['非法集资', '保本', '庞氏', '96110', '自查清单', '四查'],
    'investor-protection.md': ['12386', '适当性管理办法', '信息披露', '调解', '诉讼'],
}

EXPECTED_VERSION = '3.1.0'


def _ref(name: str) -> str:
    path = ROOT / 'references' / name
    assert path.is_file(), f'缺少投教专题文档：references/{name}'
    text = path.read_text(encoding='utf-8')
    assert len(text.splitlines()) >= 40, f'references/{name} 内容过少（{len(text.splitlines())} 行）'
    return text


def test_references_topics_covered():
    for name, keywords in TOPICS.items():
        text = _ref(name)
        missing = [k for k in keywords if k not in text]
        assert missing == [], f'references/{name} 缺少关键主题词：{missing}'


def test_references_cross_linked():
    """四篇专题应互为姊妹篇并回链相关课程，形成完整知识链。"""
    for name in TOPICS:
        text = _ref(name)
        assert '相关课程' in text, f'references/{name} 缺少相关课程回链'
        assert '姊妹篇' in text, f'references/{name} 缺少姊妹篇互链'


def test_skill_md_references_all_topics():
    skill = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
    assert '强化知识引用' in skill, 'SKILL.md 缺少强化知识引用章节'
    for name in TOPICS:
        assert f'references/{name}' in skill, f'SKILL.md 未挂接 references/{name}'


def test_version_sync_210():
    skill = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
    m = re.search(r'version:\s*"(\d+\.\d+\.\d+)"', skill)
    assert m, 'SKILL.md frontmatter 缺少 version 字段'
    meta = json.loads((ROOT / '_meta.json').read_text(encoding='utf-8'))
    assert m.group(1) == EXPECTED_VERSION == meta['version'], \
        f'版本漂移：SKILL.md={m.group(1)} _meta.json={meta["version"]} 期望={EXPECTED_VERSION}'


def test_meta_changelog_has_210():
    meta = json.loads((ROOT / '_meta.json').read_text(encoding='utf-8'))
    assert EXPECTED_VERSION in meta.get('changelog', {}), \
        f'_meta.json changelog 缺少 {EXPECTED_VERSION} 条目'
    assert '投教' in meta['changelog'][EXPECTED_VERSION]


def test_readme_mentions_210():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert f'当前版本：v{EXPECTED_VERSION}' in readme, 'README 当前版本未更新'
    assert '投教强化专题' in readme, 'README 功能全景缺少投教强化专题'
