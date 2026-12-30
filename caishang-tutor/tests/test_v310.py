# -*- coding: utf-8 -*-
"""WorkBuddy 技能包规范回归（v3.1.0）。

规范来源：open.workbuddy.cn/docs/skill
守护点：
1. frontmatter 必填字段齐全（name/version/display_name/display_name_en/
   description/description_zh/description_en/author）
2. examples_zh / examples_en 各至少 3 例（市场详情页【试试这样用】）
3. description 含触发词与合规边界
4. @references/ 规范引用 + 被引用文件真实存在
5. SKILL.md 中声明的 scripts 命令全部真实存在
6. SKILL.md 不含开发专用内容（tests/outputs/runtests）
7. 版本三处同步（SKILL.md / _meta.json / README）
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_VERSION = '3.1.0'

REQUIRED_FM = ['name', 'version', 'display_name', 'display_name_en',
               'description_zh', 'description_en', 'author']


def _skill() -> str:
    return (ROOT / 'SKILL.md').read_text(encoding='utf-8')


def _frontmatter() -> str:
    t = _skill()
    assert t.startswith('---\n'), 'SKILL.md 必须以 --- 开头（YAML frontmatter）'
    end = t.index('\n---', 4)
    return t[4:end]


def test_frontmatter_required_fields():
    fm = _frontmatter()
    for key in REQUIRED_FM:
        m = re.search(rf'^{key}:\s*(.+)$', fm, re.M)
        assert m and m.group(1).strip(), f'frontmatter 缺少必填字段 {key}'


def test_frontmatter_description_block():
    fm = _frontmatter()
    assert re.search(r'^description: >', fm, re.M), 'description 应为块标量'
    body = _skill()
    seg = body[body.index('description: >'):body.index('description_zh:')]
    assert '触发词' in seg, 'description 应写明触发词（规范要求）'
    assert '不构成投资建议' in seg, 'description 应写明合规边界'
    assert len(seg) > 300, 'description 内容过少'


def test_examples_lists():
    fm = _frontmatter()
    for key, nxt in [('examples_zh', 'examples_en'), ('examples_en', 'auto_trigger')]:
        seg = fm[fm.index(key + ':'):fm.index(nxt + ':')]
        n = len(re.findall(r'^\s+-\s+"', seg, re.M))
        assert n >= 3, f'{key} 应至少 3 例，实际 {n}'


def test_auto_trigger_kept():
    fm = _frontmatter()
    assert 'keywords:' in fm and 'patterns:' in fm, 'auto_trigger 路由触发应保留'


def test_references_citation_format():
    t = _skill()
    for name in ['risk-level-suitability.md', 'disclosure-reading.md',
                 'anti-fraud-checklist.md', 'investor-protection.md',
                 'kb-guide.md']:
        assert f'@references/{name}' in t, f'SKILL.md 未用 @references/ 引用 {name}'
        assert (ROOT / 'references' / name).is_file(), f'references/{name} 不存在'


def test_templates_referenced_exists():
    t = _skill()
    assert 'templates/coach-scripts.md' in t
    assert (ROOT / 'templates' / 'coach-scripts.md').is_file()


def test_scripts_commands_exist():
    t = _skill()
    scripts = set(re.findall(r'python scripts/([A-Za-z0-9_]+\.py)', t))
    assert len(scripts) >= 10, f'SKILL.md 声明的脚本过少：{scripts}'
    for s in scripts:
        assert (ROOT / 'scripts' / s).is_file(), f'SKILL.md 声明的脚本不存在：scripts/{s}'


def test_no_dev_only_content_in_skill():
    t = _skill()
    for bad in ['runtests', 'tests/', 'outputs/', 'pytest']:
        assert bad not in t, f'SKILL.md 不应包含开发专用内容：{bad}'


def test_version_sync():
    t = _skill()
    m = re.search(r'version:\s*"(\d+\.\d+\.\d+)"', t)
    assert m, 'SKILL.md 缺少 version'
    meta = json.loads((ROOT / '_meta.json').read_text(encoding='utf-8'))
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert m.group(1) == EXPECTED_VERSION == meta['version'], \
        f'版本漂移：SKILL.md={m.group(1)} _meta.json={meta["version"]}'
    assert f'当前版本：v{EXPECTED_VERSION}' in readme, 'README 当前版本未同步'


def test_spec_body_skeleton():
    t = _skill()
    assert '当用户' in t, '正文骨架应含「当用户需要做 XX 时」'
    assert '按以下步骤执行' in t or '流程' in t, '正文应有步骤/流程结构'
