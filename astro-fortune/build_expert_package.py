# -*- coding: utf-8 -*-
"""build_expert_package.py — WorkBuddy 技能包/专家包构建脚本（astro-fortune）

技能包（--skill，按 open.workbuddy.cn/docs/skill）：
  1. 暂存 SKILL.md + scripts/ + examples/
  2. 校验 frontmatter 必填字段/示例条数/字节上限、SKILL.md 引用资源、两级目录、零二进制
  3. 产出 <本目录父级>/astro-fortune-skill-<版本>.zip，zip 内单一顶层目录 astro-fortune/

专家包（默认，按 open.workbuddy.cn/docs/expert）：
  1. 组装结构到临时目录：.codebuddy-plugin/plugin.json + agents/ + avatars/ + skills/ + README.md
  2. 复制 skill（SKILL.md + scripts/ + examples/）到 skills/astro-fortune/
  3. 纯标准库程序化生成 512×512 星空插画头像（≤500KB，仓库内不留二进制）
  4. 规范自检（字段完整性/字数/标签数/提示词数/头像尺寸体积/版本一致性）
  5. 打包 zip：内含以专家 name 命名的单一顶层目录（对齐官方模板 design-experts.zip，
     平台按 <name>/.codebuddy-plugin/plugin.json 解析；缺此顶层目录会报“缺少 plugin.json”）
  6. 产出 ~/Desktop/astro-fortune-expert-<版本>.zip，并重新打开校验顶层清单路径

用法：python build_expert_package.py [--skill] [--expert]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.abspath(__file__))
EXPERT_SRC = os.path.join(ROOT, 'expert')


# ---------------------------------------------------------------- PNG 头像
def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack('>I', len(data)) + tag + data
            + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))


def write_png(path: str, w: int, h: int, buf: bytearray) -> None:
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]
    png = (b'\x89PNG\r\n\x1a\n'
           + _png_chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
           + _png_chunk(b'IDAT', zlib.compress(bytes(raw), 9))
           + _png_chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)


def generate_avatar(path: str, size: int = 512) -> None:
    """星空插画头像：夜空渐变 + 星点 + 中央新月 + 黄道轮（纯标准库光栅化）。"""
    W = H = size
    cx = cy = size / 2.0
    buf = bytearray(W * H * 3)

    def blend(x: int, y: int, rgb, a: float) -> None:
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            for k in range(3):
                buf[i + k] = int(buf[i + k] * (1 - a) + rgb[k] * a)

    top, bottom = (20, 24, 52), (60, 47, 99)
    gold, ivory = (232, 200, 116), (250, 240, 210)
    ring_r1, ring_r2 = size * 0.410, size * 0.332      # 黄道外/内环
    moon_r, moon_dx, moon_dy = size * 0.148, size * 0.058, -size * 0.043
    max_d = math.hypot(cx, cy)

    # 背景渐变 + 中央柔光 + 双环
    for y in range(H):
        t = y / (H - 1)
        base = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        row = y * W * 3
        for x in range(W):
            d = math.hypot(x - cx, y - cy)
            glow = math.exp(-(d / (size * 0.46)) ** 2) * 0.18
            i = row + x * 3
            for k in range(3):
                buf[i + k] = int(base[k] + (gold[k] - base[k]) * glow)
            if abs(d - ring_r1) < 1.6:
                blend(x, y, gold, 0.85)
            elif abs(d - ring_r2) < 1.0:
                blend(x, y, gold, 0.45)

    # 黄道刻度（12 主刻度）+ 12 副点
    for k in range(12):
        ang = math.pi / 6 * k - math.pi / 2
        for r in range(int(ring_r2) + 12, int(ring_r1) - 12):
            x, y = cx + r * math.cos(ang), cy + r * math.sin(ang)
            blend(round(x), round(y), gold, 0.75)
            blend(round(x) + 1, round(y), gold, 0.45)
        ang2 = math.pi / 6 * (k + 0.5) - math.pi / 2
        dx, dy = cx + (ring_r1 + ring_r2) / 2 * math.cos(ang2), \
            cy + (ring_r1 + ring_r2) / 2 * math.sin(ang2)
        for ox in range(-2, 3):
            for oy in range(-2, 3):
                if ox * ox + oy * oy <= 4:
                    blend(int(dx) + ox, int(dy) + oy, gold, 0.9)

    # 新月（主圆减偏移圆）+ 月缘辉光
    mx, my = cx, cy + size * 0.004
    sx, sy = mx + moon_dx, my + moon_dy
    r2 = moon_r * 0.93
    for y in range(int(my - moon_r * 1.5), int(my + moon_r * 1.5) + 1):
        for x in range(int(mx - moon_r * 1.5), int(mx + moon_r * 1.5) + 1):
            d1 = math.hypot(x - mx, y - my)
            if d1 <= moon_r and math.hypot(x - sx, y - sy) > r2:
                shade = 1.0 - 0.18 * max(0.0, (x - mx + moon_r) / (2 * moon_r))
                blend(x, y, tuple(int(c * shade) for c in ivory), 0.98)
            elif moon_r < d1 <= moon_r * 1.35:
                blend(x, y, ivory, 0.35 * math.exp(-(d1 - moon_r) / 7.0))

    # 星点（固定种子确定性）+ 六芒闪星
    rng = random.Random(20260903)

    def free_of_moon(x: float, y: float) -> bool:
        return math.hypot(x - mx, y - my) > moon_r * 1.7

    for _ in range(110):
        x, y = rng.uniform(8, W - 8), rng.uniform(8, H - 8)
        if not free_of_moon(x, y):
            continue
        bright = rng.uniform(0.35, 1.0)
        r = 1.0 + bright * 1.6
        col = tuple(int(235 + 20 * bright) for _ in range(3))
        for ox in range(-3, 4):
            for oy in range(-3, 4):
                dd = math.hypot(ox, oy)
                if dd <= r:
                    blend(int(x) + ox, int(y) + oy, col, min(1.0, bright * (1 - dd / (r + 0.5))))
        if bright > 0.9:
            for s in (-1, 1):
                for step in range(1, 7):
                    a = bright * (1 - step / 7) * 0.7
                    blend(int(x) + s * step, int(y), col, a)
                    blend(int(x), int(y) + s * step, col, a)

    write_png(path, W, H, buf)


# ---------------------------------------------------------------- 组装
SKILL_COPY_ITEMS = ['SKILL.md', 'scripts', 'examples']
PLUGIN_FIELDS_REQUIRED = ['name', 'expertType', 'version', 'description', 'author',
                          'agents', 'agentName', 'skills', 'displayName',
                          'profession', 'displayDescription', 'avatar', 'categoryId',
                          'defaultInitPrompt', 'plugin', 'tags', 'quickPrompts']

# 技能包只带运行所需内容：开发测试、专家清单、构建脚本一律不进包。
SKILL_ID = 'astro-fortune'
SKILL_STAGE_FILES = ['SKILL.md']
SKILL_STAGE_DIRS = ['scripts', 'examples']
SKILL_REQUIRED_FIELDS = ['name', 'display_name', 'display_name_en', 'description',
                         'description_zh', 'description_en', 'version', 'author']
SKILL_FRONTMATTER_MAX = 6144
BINARY_EXT = {'.pyc', '.pyo', '.exe', '.dll', '.so', '.pyd', '.zip', '.png',
              '.jpg', '.jpeg', '.gif', '.pdf', '.docx', '.pptx', '.xlsx',
              '.onnx', '.db', '.sqlite', '.whl', '.egg'}
# 平台会把 SKILL.md 里“目录/文件.扩展名”形态的文本当成包内资源；这里用同一口径预检。
PATH_TOKEN_RE = re.compile(
    r'(?<![\w./~:-])([A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.-]+)+)')


def skill_version() -> str:
    with open(os.path.join(ROOT, 'scripts', 'astro___init__.py'), encoding='utf-8') as f:
        m = re.search(r"__version__\s*=\s*'([^']+)'", f.read())
    assert m, '无法读取 scripts/astro___init__.py 的 __version__'
    return m.group(1)


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def parse_frontmatter(text: str) -> tuple:
    """解析 SKILL.md 的 YAML frontmatter，返回 (字段字典, frontmatter 原文)。

    只覆盖本包用到的标量、块列表写法；不引入 PyYAML，保持零依赖。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        raise AssertionError('SKILL.md 缺少 frontmatter')
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        raise AssertionError('SKILL.md frontmatter 未闭合')
    data, key = {}, None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith('#'):
            continue
        if raw[:1] in (' ', '\t') and key:
            item = raw.strip()
            if item.startswith('- '):
                if not isinstance(data.get(key), list):
                    data[key] = []
                data[key].append(_unquote(item[2:].strip()))
            continue
        m = re.match(r'^([A-Za-z0-9_-]+):\s*(.*)$', raw)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        data[key] = _unquote(value) if value else []
    return data, '\n'.join(lines[:end + 1]) + '\n'


def extract_path_tokens(text: str) -> list:
    """抽出 SKILL.md 中可能被平台当成包内路径的 token。

    只认“带斜杠且最后一段像文件名（含扩展名）”或“以 scripts/examples 开头”的写法；
    URL、盘符、~ 开头、纯中文斜杠列举都不会被误判。
    """
    tokens = set()
    for m in PATH_TOKEN_RE.finditer(text):
        token = m.group(1).rstrip('.,;:)`')
        if token.startswith(('http://', 'https://', 'www.')):
            continue
        if re.match(r'^[A-Za-z]:/', token):
            continue
        parts = token.split('/')
        if '..' in parts:
            tokens.add(token)
            continue
        if '.' not in parts[-1] and parts[0] not in SKILL_STAGE_DIRS:
            continue
        tokens.add(token)
    return sorted(tokens)


def skill_reference_missing(root: str) -> list:
    """按技能包白名单校验 SKILL.md 引用：开发文件、专家文件不算包内资源。"""
    with open(os.path.join(root, 'SKILL.md'), encoding='utf-8') as f:
        text = f.read()
    missing = []
    for token in extract_path_tokens(text):
        parts = token.split('/')
        if '..' in parts:
            missing.append(token)
        elif parts[0] not in SKILL_STAGE_DIRS and token not in SKILL_STAGE_FILES:
            missing.append(token)
        elif not os.path.exists(os.path.join(root, *parts)):
            missing.append(token)
    return missing


def stage_skill(staging: str) -> None:
    """把技能运行所需内容复制到暂存目录（不复制 tests/expert/构建脚本）。"""
    for fn in SKILL_STAGE_FILES:
        src = os.path.join(ROOT, fn)
        assert os.path.isfile(src), f'技能包缺少 {fn}'
        shutil.copy2(src, os.path.join(staging, fn))
    for d in SKILL_STAGE_DIRS:
        src = os.path.join(ROOT, d)
        assert os.path.isdir(src), f'技能包缺少目录 {d}'
        shutil.copytree(src, os.path.join(staging, d),
                        ignore=shutil.ignore_patterns(
                            '__pycache__', '*.pyc', 'outputs', '*.db', '*.sqlite'))


def validate_skill_staging(staging: str) -> list:
    """技能包自检：frontmatter 契约、资源引用、层级、零二进制、体积。"""
    checks = []

    def check(name: str, cond: bool, detail: str = '') -> None:
        assert cond, f'技能包自检失败：{name} {detail}'
        checks.append((name, detail or 'OK'))

    skill_md = os.path.join(staging, 'SKILL.md')
    check('SKILL.md 存在', os.path.isfile(skill_md))
    with open(skill_md, encoding='utf-8') as f:
        text = f.read()
    data, frontmatter = parse_frontmatter(text)
    fm_bytes = len(frontmatter.encode('utf-8'))
    check('frontmatter ≤6144 bytes', fm_bytes <= SKILL_FRONTMATTER_MAX, f'{fm_bytes} bytes')
    check('frontmatter 无制表符', '\t' not in frontmatter)
    for key in SKILL_REQUIRED_FIELDS:
        check(f'必填字段 {key}', bool(data.get(key)), str(data.get(key))[:40])
    check('name=astro-fortune', data.get('name') == SKILL_ID, str(data.get('name')))
    check('version 与代码一致', data.get('version') == skill_version(),
          f"{data.get('version')} vs {skill_version()}")
    for key in ('examples_zh', 'examples_en'):
        items = data.get(key)
        check(f'{key} 恰好 3 条',
              isinstance(items, list) and len(items) == 3,
              f'{len(items) if isinstance(items, list) else items}')
        check(f'{key} 每条非空',
              all(isinstance(x, str) and x.strip() for x in (items or [])))
    desc = str(data.get('description', ''))
    check('description 是用途+触发词',
          all(w in desc for w in ('星座', '运势', '星盘', '合盘')), desc[:40])
    check('description ≤300 字', len(desc) <= 300, f'{len(desc)} 字')
    check('description_zh ≤300 字', len(str(data.get('description_zh', ''))) <= 300)
    check('description_en ≤600 字符', len(str(data.get('description_en', ''))) <= 600)

    missing = skill_reference_missing(staging)
    check('SKILL.md 引用资源均在包内', not missing, str(missing))

    deep = []
    for dirpath, dirnames, filenames in os.walk(staging):
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), staging)
            if rel.count(os.sep) >= 2:
                deep.append(rel)
    check('目录层级 ≤2（根/一级目录/文件）', not deep, str(deep[:5]))

    bad = []
    for dirpath, _, filenames in os.walk(staging):
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() in BINARY_EXT:
                bad.append(os.path.relpath(os.path.join(dirpath, fn), staging))
    check('零二进制/缓存文件', not bad, str(bad[:5]))

    forbidden = [d for d in ('.codebuddy-plugin', 'avatars', 'tests', 'expert',
                             '_legacy', '__pycache__', 'outputs')
                 if os.path.exists(os.path.join(staging, d))]
    check('不含开发/专家目录', not forbidden, str(forbidden))
    count = sum(len(files) for _, _, files in os.walk(staging))
    check('文件数 <200', count < 200, f'{count} 个')
    total = sum(os.path.getsize(os.path.join(dp, fn))
                for dp, _, files in os.walk(staging) for fn in files)
    check('包体积 <3MB', total < 3 * 1024 * 1024, f'{total // 1024}KB')
    check('CLI 入口存在', os.path.isfile(os.path.join(staging, 'scripts', 'astro_cli.py')))
    check('MCP 入口存在',
          os.path.isfile(os.path.join(staging, 'scripts', 'astro_mcp_server.py')))
    return checks


def _write_zip(staging: str, pkg_folder: str, zip_path: str) -> None:
    skip_names = {'__pycache__', '.DS_Store', '__MACOSX'}
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(staging):
            dirnames[:] = [d for d in dirnames if d not in skip_names]
            for fn in filenames:
                if fn in skip_names or fn.endswith('.pyc'):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, staging).replace(os.sep, '/')
                zf.write(full, f'{pkg_folder}/{rel}')


def verify_skill_zip(zip_path: str, pkg_folder: str) -> list:
    """重新打开技能包 zip，校验顶层结构、资源引用与零二进制。"""
    checks = []
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        roots = {n.split('/')[0] for n in names}
        assert roots == {pkg_folder}, f'zip 顶层应仅含 {pkg_folder}/，实际：{roots}'
        checks.append((f'zip 顶层目录 {pkg_folder}/', 'OK'))
        for rel in ('SKILL.md', 'scripts/astro_cli.py', 'scripts/astro_mcp_server.py'):
            assert f'{pkg_folder}/{rel}' in names, f'zip 缺少 {pkg_folder}/{rel}'
        checks.append(('zip 关键文件齐备', 'SKILL.md/scripts'))
        assert any(n.startswith(f'{pkg_folder}/examples/') for n in names), 'zip 缺少示例'
        junk = [n for n in names
                if '.DS_Store' in n or '__MACOSX' in n or '__pycache__' in n
                or n.endswith('.pyc')]
        assert not junk, f'zip 含垃圾文件：{junk[:5]}'
        bad = [n for n in names if os.path.splitext(n)[1].lower() in BINARY_EXT]
        assert not bad, f'zip 含二进制文件：{bad[:5]}'
        checks.append(('zip 无缓存/二进制', 'OK'))
        text = zf.read(f'{pkg_folder}/SKILL.md').decode('utf-8')
        missing = [t for t in extract_path_tokens(text)
                   if f'{pkg_folder}/{t}' not in names]
        assert not missing, f'zip 中缺少 SKILL.md 引用：{missing}'
        checks.append(('zip 内引用资源齐备', 'OK'))
        assert len(names) < 200, f'zip 文件数超限：{len(names)}'
        checks.append(('zip 文件数 <200', f'{len(names)} 个'))
    assert os.path.getsize(zip_path) < 3 * 1024 * 1024
    checks.append(('zip 体积 <3MB', f'{os.path.getsize(zip_path) // 1024}KB'))
    return checks


def assemble(staging: str) -> dict:
    """复制源文件 + skill + 生成头像 → 返回 plugin.json 内容。"""
    # 源文件在 expert/ 内是拍平的（技能上传只允许两级目录），组装时还原成规范布局
    sources = {'plugin.json': os.path.join('.codebuddy-plugin', 'plugin.json'),
               'astro-fortune.md': os.path.join('agents', 'astro-fortune.md'),
               'README.md': 'README.md'}
    for src_name, rel in sources.items():
        dst = os.path.join(staging, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(EXPERT_SRC, src_name), dst)
    skill_dst = os.path.join(staging, 'skills', 'astro-fortune')
    os.makedirs(skill_dst, exist_ok=True)
    for item in SKILL_COPY_ITEMS:
        src = os.path.join(ROOT, item)
        dst = os.path.join(skill_dst, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(
                '__pycache__', '*.pyc', 'outputs'))
        else:
            shutil.copy2(src, dst)
    avatar_dir = os.path.join(staging, 'avatars')
    os.makedirs(avatar_dir, exist_ok=True)
    avatar_path = os.path.join(avatar_dir, 'expert.png')
    generate_avatar(avatar_path)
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

    meta_path = os.path.join(ROOT, '_meta.json')
    with open(meta_path, encoding='utf-8') as f:
        meta = json.load(f)
    check('name 小写字母+连字符', re.fullmatch(r'[a-z0-9-]+', plugin['name']) is not None,
          plugin['name'])
    check('expertType=agent', plugin['expertType'] == 'agent')
    check('version 与 skill 一致', plugin['version'] == meta['version'] == skill_version(),
          f"plugin={plugin['version']} meta={meta['version']}")
    check('plugin=name', plugin['plugin'] == plugin['name'])
    for k in PLUGIN_FIELDS_REQUIRED:
        check(f'字段齐全 {k}', k in plugin and plugin[k] not in (None, '', [], {}))
    check('agents 非空列表', isinstance(plugin['agents'], list) and len(plugin['agents']) > 0)
    check('agents/<agentName>.md 存在',
          os.path.isfile(os.path.join(staging, 'agents', plugin['agentName'] + '.md')))
    for p in plugin['skills']:
        rel = p.removeprefix('./')
        check(f'skills 路径存在 {p}',
              os.path.isfile(os.path.join(staging, rel, 'SKILL.md'))
              and os.path.isdir(os.path.join(staging, rel, 'scripts')))
    tags = plugin['tags']
    check('tags 恰好 3 个', isinstance(tags, list) and len(tags) == 3, str(tags))
    check('每条 tags 含 en/zh',
          all(isinstance(t, dict) and t.get('en') and t.get('zh') for t in tags))
    qp = plugin['quickPrompts']
    check('quickPrompts 恰好 3 条', isinstance(qp, list) and len(qp) == 3)
    check('每条 quickPrompts 含 en/zh',
          all(isinstance(q, dict) and q.get('en') and q.get('zh') for q in qp))
    check('defaultInitPrompt=quickPrompts[0]',
          plugin['defaultInitPrompt'] == qp[0])
    zh = plugin['displayDescription']['zh']
    check('displayDescription.zh 40-50 字', 40 <= len(zh) <= 50, f'{len(zh)} 字')
    for k in ('displayName', 'profession', 'displayDescription'):
        check(f'{k} 含 en/zh',
              isinstance(plugin[k], dict) and plugin[k].get('en') and plugin[k].get('zh'))
    check('author 含 name/email',
          isinstance(plugin['author'], dict) and plugin['author'].get('name')
          and plugin['author'].get('email'))

    # 头像：512×512（IHDR）且 ≤500KB
    avatar = os.path.join(staging, plugin['avatar'])
    check('头像存在', os.path.isfile(avatar), plugin['avatar'])
    size_bytes = os.path.getsize(avatar)
    check('头像 ≤500KB', size_bytes <= 500 * 1024, f'{size_bytes // 1024}KB')
    with open(avatar, 'rb') as f:
        head = f.read(24)
    w, h = struct.unpack('>II', head[16:24])
    check('头像 512×512 PNG', (w, h) == (512, 512) and head[:8] == b'\x89PNG\r\n\x1a\n',
          f'{w}x{h}')

    # agent 提示词 frontmatter 要点
    with open(os.path.join(staging, 'agents', plugin['agentName'] + '.md'),
              encoding='utf-8') as f:
        agent_md = f.read()
    check('agent frontmatter name', 'name: astro-fortune' in agent_md)
    check('agent 预载技能 astro-fortune', '- astro-fortune' in agent_md)
    check('agent 免责边界', '免责声明' in agent_md and '不构成' in agent_md)
    return checks


def verify_zip(zip_path: str, pkg_folder: str) -> list:
    """重新打开产出的 zip，校验平台解析所需的顶层结构（解析成败的关键）。"""
    checks = []
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        manifest = f'{pkg_folder}/.codebuddy-plugin/plugin.json'
        assert manifest in names, (
            f'zip 缺少顶层清单 {manifest}；现有根项：'
            f'{sorted({n.split("/")[0] for n in names})}')
        checks.append((f'zip 顶层目录 {pkg_folder}/', 'OK'))
        checks.append((f'zip 清单 {manifest}', 'OK'))
        for rel in ('agents/astro-fortune.md', 'avatars/expert.png',
                    'skills/astro-fortune/SKILL.md',
                    'skills/astro-fortune/scripts/astro_cli.py'):
            assert f'{pkg_folder}/{rel}' in names, f'zip 缺少 {pkg_folder}/{rel}'
        checks.append(('zip 关键文件齐备', 'agents/avatars/skills'))
        junk = [n for n in names
                if '.DS_Store' in n or '__MACOSX' in n or n.endswith('.pyc')]
        assert not junk, f'zip 含垃圾文件：{junk}'
        checks.append(('zip 无 .DS_Store/__MACOSX/.pyc', 'OK'))
        roots = {n.split('/')[0] for n in names}
        assert roots == {pkg_folder}, f'zip 顶层应仅含 {pkg_folder}/，实际：{roots}'
        checks.append(('zip 仅单一顶层目录', pkg_folder))
    return checks


def build_expert() -> int:
    version = skill_version()
    staging = os.path.join(tempfile.gettempdir(), f'astro-fortune-expert-{version}')
    if os.path.exists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)

    plugin = assemble(staging)
    checks = validate(staging, plugin)

    # 平台按 <name>/.codebuddy-plugin/plugin.json 解析：zip 内必须有以专家 name
    # 命名的单一顶层目录（对齐官方模板 design-experts.zip），否则报“缺少 plugin.json”。
    pkg_folder = plugin['name']

    desktop = os.path.join(os.path.expanduser('~'), 'Desktop')
    if not os.path.isdir(desktop):
        desktop = os.path.expanduser('~')
    zip_path = os.path.join(desktop, f'astro-fortune-expert-{version}.zip')

    _write_zip(staging, pkg_folder, zip_path)
    checks += verify_zip(zip_path, pkg_folder)

    print(f'✅ 专家包构建完成：{zip_path}（{os.path.getsize(zip_path) // 1024}KB）')
    print(f'   zip 内顶层目录：{pkg_folder}/'
          f'（清单 {pkg_folder}/.codebuddy-plugin/plugin.json）')
    print(f'   暂存目录（保留以便检查包结构，可手动清理）：{staging}')
    print(f'   共 {len(checks)} 项规范自检全部通过：')
    for name, detail in checks:
        print(f'   - {name}：{detail}')
    return 0


def build_skill() -> int:
    version = skill_version()
    with tempfile.TemporaryDirectory(prefix='astro-fortune-skill-') as staging:
        stage_skill(staging)
        checks = validate_skill_staging(staging)
        pkg_folder = SKILL_ID
        zip_path = os.path.join(os.path.dirname(ROOT),
                                f'{SKILL_ID}-skill-{version}.zip')
        _write_zip(staging, pkg_folder, zip_path)
        checks += verify_skill_zip(zip_path, pkg_folder)

    print(f'✅ 技能包构建完成：{zip_path}（{os.path.getsize(zip_path) // 1024}KB）')
    print(f'   zip 内顶层目录：{pkg_folder}/'
          f'（技能定义 {pkg_folder}/SKILL.md）')
    print(f'   共 {len(checks)} 项规范自检全部通过：')
    for name, detail in checks:
        print(f'   - {name}：{detail}')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description='构建 WorkBuddy 技能包或专家包（astro-fortune）')
    ap.add_argument('--skill', action='store_true',
                    help='构建技能包 zip（输出到本目录的父级）')
    ap.add_argument('--expert', action='store_true',
                    help='构建专家包 zip（默认；输出到桌面）')
    args = ap.parse_args()
    if args.skill and args.expert:
        build_skill()
        return build_expert()
    if args.skill:
        return build_skill()
    return build_expert()


if __name__ == '__main__':
    sys.exit(main())
