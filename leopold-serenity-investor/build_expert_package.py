# -*- coding: utf-8 -*-
"""build_expert_package.py — WorkBuddy 专家包构建脚本（leopold-serenity-investor）

按 open.workbuddy.cn/docs/expert 规范组装专家包：
  1. 组装结构到临时目录：.codebuddy-plugin/plugin.json + agents/
     + skills/leopold-serenity-investor/（SKILL.md + scripts/ + references/
     + tests/ + DATA_REFRESH_CHECKLIST.md + README.md + pytest.ini）
  2. 规范自检：字段完整性/字数/标签数/提示词数/版本链一致/
     references 完整性/scripts 完整性
  3. 打包 zip：内含以专家 name 命名的单一顶层目录（平台按
     <name>/.codebuddy-plugin/plugin.json 解析）
  4. 产出 D:\\claude 开发\\专家包\\leopold-serenity-investor-expert-<版本>.zip，
     并重新打开 zip 校验顶层结构/关键文件/垃圾文件/目录深度
  5. 交付验收：把 zip 解压到包外临时目录，在副本里真跑一遍 pytest
     （源目录平铺、副本下沉为 skills/<name>/，两种布局都要能自证）

注意：平台已禁止上传二进制文件（如 PNG 头像），avatar 字段使用 emoji 标识。

用法：py -3.14 build_expert_package.py
（第 5 步会派生子进程跑 pytest，本机默认 python 可能被拒绝 spawn，务必用 py -3.14）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

ROOT = os.path.dirname(os.path.abspath(__file__))
PLUGIN_NAME = 'leopold-serenity-investor'
OUT_DIR = r'D:\claude 开发\专家包'

SKILL_COPY_ITEMS = ['SKILL.md', 'scripts', 'references', 'tests',
                    'DATA_REFRESH_CHECKLIST.md', 'README.md', 'pytest.ini']
PLUGIN_FIELDS_REQUIRED = ['name', 'expertType', 'version', 'description', 'author',
                          'agents', 'agentName', 'displayName',
                          'profession', 'displayDescription', 'avatar', 'categoryId',
                          'defaultInitPrompt', 'plugin', 'tags', 'quickPrompts']
IGNORE_PATTERNS = shutil.ignore_patterns(
    '__pycache__', '*.pyc', '.pytest_cache', 'outputs', 'workspace', '*.tmp',
    '.gitignore', '.git', 'avatars', '.mimosa')

# 平台禁止上传的二进制/缓存后缀（zip 打包与源目录清理共用）
_BANNED_SUFFIXES = {'.pyc', '.pyo', '.pyd', '.so', '.dll', '.png', '.jpg',
                    '.jpeg', '.gif', '.ico', '.svg', '.db', '.sqlite3'}
_BANNED_DIRS = {'__pycache__', '.pytest_cache', '.git', '.DS_Store', '__MACOSX', '.mimosa'}


# ---------------------------------------------------------------- 清理
def clean_source_tree() -> None:
    """递归删除源目录中的 __pycache__ / .pytest_cache / .mimosa / .pyc 等。

    .mimosa 是 ZCode Mimosa 安全钩子按被编辑文件目录写入的会话状态（JSON+.source），
    每个 ZCode 会话都会再生，且会撑爆 zip 目录深度检查——上传/打包前必须清场。"""
    for dirpath, dirnames, filenames in os.walk(ROOT):
        for d in list(dirnames):
            if d in _BANNED_DIRS:
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
        for fn in filenames:
            if fn.endswith('.pyc') or fn.endswith('.pyo'):
                os.remove(os.path.join(dirpath, fn))


# ---------------------------------------------------------------- 版本/组装
def skill_version() -> str:
    with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
        m = re.search(r'version:\s*([\d.]+)', f.read())
    assert m, '无法读取 SKILL.md frontmatter 的 version'
    return m.group(1)


def assemble(staging: str) -> dict:
    """复制源文件 + skill 全量 → 返回 plugin.json 内容。"""
    # 复制 .codebuddy-plugin/plugin.json 和 agents/
    for rel in (os.path.join('.codebuddy-plugin', 'plugin.json'),
                os.path.join('agents', PLUGIN_NAME + '.md')):
        dst = os.path.join(staging, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, rel), dst)

    # 复制 skill 文件到 skills/<name>/
    skill_dst = os.path.join(staging, 'skills', PLUGIN_NAME)
    os.makedirs(skill_dst, exist_ok=True)
    for item in SKILL_COPY_ITEMS:
        src = os.path.join(ROOT, item)
        dst = os.path.join(skill_dst, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=IGNORE_PATTERNS)
        elif os.path.isfile(src):
            shutil.copy2(src, dst)

    # 注意：平台已禁止二进制文件，不再生成 avatars/expert.png
    # avatar 字段使用 emoji 标识（如 📈）

    with open(os.path.join(staging, '.codebuddy-plugin', 'plugin.json'),
              encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- 自检
def validate(staging: str, plugin: dict) -> list:
    """规范自检，返回 [检查项, 通过] 列表；失败即 AssertionError。"""
    checks = []

    def check(name: str, cond: bool, detail: str = '') -> None:
        assert cond, f'自检失败：{name} {detail}'
        checks.append((name, detail or 'OK'))

    skill_ver = skill_version()

    check('name 小写字母+连字符',
          re.fullmatch(r'[a-z0-9-]+', plugin['name']) is not None, plugin['name'])
    check('expertType=agent', plugin['expertType'] == 'agent')
    check('plugin=name', plugin['plugin'] == plugin['name'])
    check('版本链一致（plugin/SKILL）',
          plugin['version'] == skill_ver,
          f"plugin={plugin['version']} skill={skill_ver}")
    for k in PLUGIN_FIELDS_REQUIRED:
        check(f'字段齐全 {k}', k in plugin and plugin[k] not in (None, '', [], {}))
    check('agents 字符串路径数组',
          isinstance(plugin['agents'], list)
          and all(isinstance(a, str) for a in plugin['agents'])
          and len(plugin['agents']) > 0)
    check('agents/<agentName>.md 存在',
          os.path.isfile(os.path.join(staging, 'agents', plugin['agentName'] + '.md')))
    check('categoryId 行业分类', re.fullmatch(r'\d{2}-[A-Za-z]+', plugin['categoryId'])
          is not None, plugin['categoryId'])
    tags = plugin['tags']
    check('tags 恰好 3 个', isinstance(tags, list) and len(tags) == 3, str(tags))
    check('每条 tags 含 en/zh',
          all(isinstance(t, dict) and t.get('en') and t.get('zh') for t in tags))
    qp = plugin['quickPrompts']
    check('quickPrompts 恰好 3 条', isinstance(qp, list) and len(qp) == 3)
    check('每条 quickPrompts 含 en/zh',
          all(isinstance(q, dict) and q.get('en') and q.get('zh') for q in qp))
    check('defaultInitPrompt=quickPrompts[0]', plugin['defaultInitPrompt'] == qp[0])
    zh = plugin['displayDescription']['zh']
    check('displayDescription.zh 40-50 字', 40 <= len(zh) <= 50, f'{len(zh)} 字')
    for k in ('displayName', 'profession', 'displayDescription'):
        check(f'{k} 含 en/zh',
              isinstance(plugin[k], dict) and plugin[k].get('en') and plugin[k].get('zh'))
    check('author 含 name/email',
          isinstance(plugin['author'], dict) and plugin['author'].get('name')
          and plugin['author'].get('email'))

    # 头像：emoji 标识（平台已禁止二进制文件）
    avatar = plugin['avatar']
    check('avatar 为 emoji 标识', isinstance(avatar, str) and len(avatar) <= 4,
          f'avatar={avatar}')

    # agent 提示词 frontmatter 要点
    with open(os.path.join(staging, 'agents', plugin['agentName'] + '.md'),
              encoding='utf-8') as f:
        agent_md = f.read()
    check('agent frontmatter name', f'name: {PLUGIN_NAME}' in agent_md)
    check('agent 免责声明', '免责' in agent_md or '投资建议' in agent_md)
    check('agent 核心约束', '约束' in agent_md or 'constraint' in agent_md.lower())

    # references 完整性
    skill_dir = os.path.join(staging, 'skills', PLUGIN_NAME)
    refs_dir = os.path.join(skill_dir, 'references')
    expected_refs = [
        'leopold-holdings-dossier.md', 'serenity-holdings-dossier.md',
        'tech-sector-alert-center.md', 'cn-market-mapping.md',
        'leopold-mind-SKILL.md', 'serenity-SKILL.md',
        'serenity-alpha-model.md', 'chokepoint-screening.md',
        'investment-brain-about.md',
    ]
    for ref in expected_refs:
        check(f'references/{ref}', os.path.isfile(os.path.join(refs_dir, ref)))

    # scripts 完整性
    scripts_dir = os.path.join(skill_dir, 'scripts')
    check('scripts/voice_interface.py',
          os.path.isfile(os.path.join(scripts_dir, 'voice_interface.py')))

    # tests 完整性（缺一即副本失去发布闸；_layout.py 负责平铺/下沉两种布局的路径解析）
    tests_dir = os.path.join(skill_dir, 'tests')
    for tf in ('_layout.py', 'test_expert_structure.py', 'test_voice_interface.py',
               'test_version_consistency.py'):
        check(f'tests/{tf}', os.path.isfile(os.path.join(tests_dir, tf)))

    # 根文件
    for fn in ('SKILL.md', 'DATA_REFRESH_CHECKLIST.md', 'README.md', 'pytest.ini'):
        check(f'skill 根文件 {fn}', os.path.isfile(os.path.join(skill_dir, fn)))

    return checks


def verify_zip(zip_path: str, pkg_folder: str) -> list:
    """重新打开产出的 zip，校验平台解析所需的顶层结构。"""
    checks = []
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        manifest = f'{pkg_folder}/.codebuddy-plugin/plugin.json'
        assert manifest in names, (
            f'zip 缺少顶层清单 {manifest}；现有根项：'
            f'{sorted({n.split("/")[0] for n in names})}')
        checks.append((f'zip 顶层目录 {pkg_folder}/', 'OK'))
        checks.append((f'zip 清单 {manifest}', 'OK'))
        key_rels = [
            f'agents/{PLUGIN_NAME}.md',
            f'skills/{PLUGIN_NAME}/SKILL.md',
            f'skills/{PLUGIN_NAME}/scripts/voice_interface.py',
            f'skills/{PLUGIN_NAME}/references/leopold-holdings-dossier.md',
            f'skills/{PLUGIN_NAME}/references/serenity-holdings-dossier.md',
            f'skills/{PLUGIN_NAME}/tests/_layout.py',
            f'skills/{PLUGIN_NAME}/tests/test_expert_structure.py',
            f'skills/{PLUGIN_NAME}/tests/test_version_consistency.py',
        ]
        for rel in key_rels:
            assert f'{pkg_folder}/{rel}' in names, f'zip 缺少 {pkg_folder}/{rel}'
        checks.append(('zip 关键文件齐备', 'agents/skills 全量（无二进制）'))
        junk = [n for n in names
                if '.DS_Store' in n or '__MACOSX' in n or n.endswith('.pyc')
                or '__pycache__' in n or '.pytest_cache' in n or '.mimosa' in n
                or n.endswith('.png') or n.endswith('.jpg') or n.endswith('.jpeg')
                or n.endswith('.gif') or n.endswith('.ico') or n.endswith('.svg')]
        assert not junk, f'zip 含垃圾/二进制文件：{junk}'
        checks.append(('zip 无 .DS_Store/__MACOSX__/.pyc/__pycache__/.mimosa/二进制图片', 'OK'))
        roots = {n.split('/')[0] for n in names}
        assert roots == {pkg_folder}, f'zip 顶层应仅含 {pkg_folder}/，实际：{roots}'
        checks.append(('zip 仅单一顶层目录', pkg_folder))
        max_depth = max(n.count('/') for n in names) + 1
        assert max_depth <= 6, f'zip 内目录层级过深（{max_depth} 段），防平台层级超限'
        checks.append(('zip 目录深度安全', f'最深 {max_depth} 段'))
    return checks


def verify_extracted_copy(zip_path: str, pkg_folder: str) -> list:
    """交付验收：把 zip 解压到**包外**临时目录，在副本里真跑一遍 pytest。

    源目录是平铺的，副本是下沉的（agents/ 与 .codebuddy-plugin/ 留在包根，
    技能文件进 skills/<name>/）。这种布局差只在从包外模拟时才暴露——
    v1.17.0 首次解压实测就有 36 项因路径解析失败，说明「源目录测试全绿」不等于「用户拿到的包能自证」。
    """
    work = os.path.join(tempfile.gettempdir(), f'{PLUGIN_NAME}-delivery-check')
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(work)
    skill_dir = os.path.join(work, pkg_folder, 'skills', PLUGIN_NAME)
    assert os.path.isdir(skill_dir), f'解压后找不到技能根：{skill_dir}'

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    cmd = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests']
    try:
        proc = subprocess.run(cmd, cwd=skill_dir, env=env, capture_output=True,
                              text=True, encoding='utf-8', errors='replace', timeout=600)
    except OSError as exc:
        raise AssertionError(
            f'无法在解压副本中派生 pytest（{exc}）。'
            f'本机默认 python 可能不能 spawn 子进程，请改用：py -3.14 build_expert_package.py')

    tail = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    summary = tail[-1] if tail else '(无输出)'
    assert proc.returncode == 0, (
        f'解压副本内测试未通过（rc={proc.returncode}）：{summary}\n'
        f'{proc.stdout[-2500:]}\n{proc.stderr[-1500:]}')

    leftovers = [os.path.join(dp, d) for dp, dns, _ in os.walk(work)
                 for d in dns if d in ('__pycache__', '.pytest_cache')]
    shutil.rmtree(work, ignore_errors=True)
    return [('解压副本真跑 pytest', summary),
            ('副本无缓存残留（PYTHONDONTWRITEBYTECODE + no:cacheprovider）',
             'OK' if not leftovers else f'注意：{leftovers}'),
            ('副本验收后临时目录已清理', 'OK')]


def main() -> int:
    ap = argparse.ArgumentParser(description='构建 WorkBuddy 专家包（leopold-serenity-investor）')
    args = ap.parse_args()

    # 构建前清理源目录中的缓存/二进制文件
    clean_source_tree()

    version = skill_version()
    staging = os.path.join(tempfile.gettempdir(), f'{PLUGIN_NAME}-expert-{version}')
    if os.path.exists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)

    plugin = assemble(staging)

    # 组装后二次清理暂存目录（防 IGNORE_PATTERNS 漏网）
    for dirpath, dirnames, filenames in os.walk(staging):
        for d in list(dirnames):
            if d in _BANNED_DIRS:
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
        for fn in filenames:
            if fn.endswith(('.pyc', '.pyo')) or fn in _BANNED_DIRS:
                os.remove(os.path.join(dirpath, fn))

    checks = validate(staging, plugin)

    pkg_folder = plugin['name']

    os.makedirs(OUT_DIR, exist_ok=True)
    zip_path = os.path.join(OUT_DIR, f'{PLUGIN_NAME}-expert-{version}.zip')

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(staging):
            dirnames[:] = [d for d in dirnames if d not in _BANNED_DIRS]
            for fn in filenames:
                if fn in _BANNED_DIRS or fn.endswith(('.pyc', '.pyo')):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, staging).replace(os.sep, '/')
                zf.write(full, f'{pkg_folder}/{rel}')

    checks += verify_zip(zip_path, pkg_folder)
    checks += verify_extracted_copy(zip_path, pkg_folder)

    print(f'✅ 专家包构建完成：{zip_path}（{os.path.getsize(zip_path) // 1024}KB）')
    print(f'   zip 内顶层目录：{pkg_folder}/'
          f'（清单 {pkg_folder}/.codebuddy-plugin/plugin.json）')
    print(f'   暂存目录（保留以便检查包结构，可手动清理）：{staging}')
    print(f'   共 {len(checks)} 项规范自检全部通过：')
    for name, detail in checks:
        print(f'   - {name}：{detail}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
