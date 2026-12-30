# -*- coding: utf-8 -*-
"""build_expert_package.py — WorkBuddy 专家包构建脚本（caishang-tutor）

按 open.workbuddy.cn/docs/expert 规范组装专家包：
  1. 组装结构到临时目录：.codebuddy-plugin/plugin.json + agents/ + avatars/
     + skills/caishang-tutor/（SKILL.md + scripts/ + references/ + templates/
     + tests/ + conftest.py/pytest.ini/requirements.txt/runtests.py + README/_meta）
  2. 纯标准库程序化生成 512×512 投教主题头像（金币+上扬行情+护盾，≤500KB，
     仓库内不留二进制）
  3. 规范自检：字段完整性/字数/标签数/提示词数/头像规格/版本链一致/
     课程完整性（50 课/100 题/45 词条）/迁移完整性（skill 全部内容在包内）
  4. 打包 zip：内含以专家 name 命名的单一顶层目录（平台按
     <name>/.codebuddy-plugin/plugin.json 解析；缺此顶层目录会报"缺少 plugin.json"）
  5. 产出 D:\\claude 开发\\专家包\\caishang-tutor-expert-<版本>.zip，
     并重新打开 zip 校验顶层结构/关键文件/垃圾文件/目录深度

用法：python build_expert_package.py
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
try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

ROOT = os.path.dirname(os.path.abspath(__file__))
EXPERT_SRC = os.path.join(ROOT, 'expert')
PLUGIN_NAME = 'caishang-tutor'
OUT_DIR = r'D:\claude 开发\专家包'

SKILL_COPY_ITEMS = ['SKILL.md', 'scripts', 'references', 'templates', 'tests',
                    'conftest.py', 'pytest.ini', 'requirements.txt', 'runtests.py',
                    'README.md', '_meta.json']
PLUGIN_FIELDS_REQUIRED = ['name', 'expertType', 'version', 'description', 'author',
                          'agents', 'agentName', 'skills', 'displayName',
                          'profession', 'displayDescription', 'avatar', 'categoryId',
                          'defaultInitPrompt', 'plugin', 'tags', 'quickPrompts']
IGNORE_PATTERNS = shutil.ignore_patterns(
    '__pycache__', '*.pyc', '.pytest_cache', 'outputs', 'workspace', '*.tmp')
EXPECTED_LESSONS_PER_STAGE = {'L1': 10, 'L2': 12, 'L3': 10, 'L4': 10, 'L5': 8}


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
    """投教主题插画头像：深青绿渐变底 + 上扬行情折线 + 护盾轮廓 + 中央金币 ¥。"""
    W = H = size
    s = float(size)
    cx, cy = size / 2.0, size / 2.0
    buf = bytearray(W * H * 3)

    def blend(x: float, y: float, rgb, a: float) -> None:
        xi, yi = int(x), int(y)
        if 0 <= xi < W and 0 <= yi < H:
            i = (yi * W + xi) * 3
            for k in range(3):
                buf[i + k] = int(buf[i + k] * (1 - a) + rgb[k] * a)

    def blend_disc(xc: float, yc: float, r: float, rgb, a: float) -> None:
        for yy in range(int(yc - r) - 1, int(yc + r) + 2):
            for xx in range(int(xc - r) - 1, int(xc + r) + 2):
                d = math.hypot(xx - xc, yy - yc)
                if d <= r:
                    blend(xx, yy, rgb, a)

    def draw_line(x0, y0, x1, y1, rgb, a, width: float = 2.0) -> None:
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * 2))
        for i in range(steps + 1):
            t = i / steps
            xc, yc = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            r = width / 2.0
            for oy in range(-int(r) - 1, int(r) + 2):
                for ox in range(-int(r) - 1, int(r) + 2):
                    if ox * ox + oy * oy <= r * r:
                        blend(xc + ox, yc + oy, rgb, a)

    top, bottom = (14, 38, 46), (22, 72, 60)
    gold, deep_gold, ink = (222, 176, 78), (196, 148, 58), (88, 56, 18)
    ivory = (248, 240, 216)

    # 背景渐变 + 中央柔光
    for y in range(H):
        t = y / (H - 1)
        base = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        row = y * W * 3
        for x in range(W):
            d = math.hypot(x - cx, y - cy)
            glow = math.exp(-(d / (s * 0.48)) ** 2) * 0.16
            i = row + x * 3
            for k in range(3):
                buf[i + k] = int(base[k] + (gold[k] - base[k]) * glow)

    # 上扬行情折线（穿到金币后面，营造"行情托起金币"）
    poly = [(0.10 * s, 0.74 * s), (0.30 * s, 0.58 * s), (0.44 * s, 0.64 * s),
            (0.62 * s, 0.44 * s), (0.88 * s, 0.26 * s)]
    for p0, p1 in zip(poly, poly[1:]):
        draw_line(p0[0], p0[1], p1[0], p1[1], deep_gold, 0.4, 2.0)
    for px, py in poly:
        blend_disc(px, py, 2.6, deep_gold, 0.55)

    # 护盾轮廓（平顶、直边、收尖），包住金币
    sx0, sx1 = cx - 0.34 * s, cx + 0.34 * s
    sy_top, sy_mid, sy_tip = cy - 0.30 * s, cy + 0.04 * s, cy + 0.42 * s
    draw_line(sx0, sy_top, sx1, sy_top, gold, 0.8, 2.4)          # 顶边
    draw_line(sx0, sy_top, sx0, sy_mid, gold, 0.8, 2.4)          # 左边
    draw_line(sx1, sy_top, sx1, sy_mid, gold, 0.8, 2.4)          # 右边
    draw_line(sx0, sy_mid, cx, sy_tip, gold, 0.8, 2.4)           # 左下收尖
    draw_line(sx1, sy_mid, cx, sy_tip, gold, 0.8, 2.4)           # 右下收尖

    # 中央金币：实心圆 + 双环 + 边缘高光
    mx, my, mr = cx, cy + 0.02 * s, 0.24 * s
    for yy in range(int(my - mr) - 2, int(my + mr) + 3):
        for xx in range(int(mx - mr) - 2, int(mx + mr) + 3):
            d = math.hypot(xx - mx, yy - my)
            if d <= mr:
                shade = 1.0 - 0.22 * max(0.0, (xx - mx + mr) / (2 * mr))
                blend(xx, yy, tuple(int(c * shade) for c in gold), 0.97)
            elif d <= mr + 1.6:
                blend(xx, yy, deep_gold, 0.85)
    for ring_r, ring_a, ring_w in ((mr * 0.96, 0.55, 1.2), (mr * 0.86, 0.85, 1.6)):
        for ang in range(0, 3600):
            a = math.pi / 180 * (ang / 10.0)
            blend(mx + ring_r * math.cos(a), my + ring_r * math.sin(a),
                  deep_gold, ring_a * ring_w / 2.0)

    # ¥ 符号（V + 竖笔 + 双横杠）
    lw = 0.016 * s
    draw_line(mx - 0.088 * s, my - 0.108 * s, mx, my - 0.008 * s, ink, 0.95, lw)
    draw_line(mx + 0.088 * s, my - 0.108 * s, mx, my - 0.008 * s, ink, 0.95, lw)
    draw_line(mx, my - 0.008 * s, mx, my + 0.104 * s, ink, 0.95, lw)
    draw_line(mx - 0.062 * s, my + 0.020 * s, mx + 0.062 * s, my + 0.020 * s,
              ink, 0.95, lw * 0.85)
    draw_line(mx - 0.062 * s, my + 0.070 * s, mx + 0.062 * s, my + 0.070 * s,
              ink, 0.95, lw * 0.85)

    # 星光点缀（固定种子确定性，避开金币与护盾）
    rng = random.Random(20260908)

    def free_zone(x: float, y: float) -> bool:
        return (math.hypot(x - mx, y - my) > mr * 1.55
                and not (sx0 - 8 < x < sx1 + 8 and sy_top - 8 < y < sy_tip + 8))

    for _ in range(14):
        x, y = rng.uniform(10, W - 10), rng.uniform(10, H - 10)
        if not free_zone(x, y):
            continue
        bright = rng.uniform(0.35, 0.95)
        col = tuple(int(225 + 25 * bright) for _ in range(3))
        for ox in range(-2, 3):
            for oy in range(-2, 3):
                dd = math.hypot(ox, oy)
                if dd <= 2:
                    blend(x + ox, y + oy, col, bright * (1 - dd / 2.6))
        if bright > 0.8:
            for step in range(1, 5):
                a = bright * (1 - step / 5) * 0.6
                blend(x + step, y, col, a)
                blend(x - step, y, col, a)
                blend(x, y + step, col, a)
                blend(x, y - step, col, a)

    write_png(path, W, H, buf)


# ---------------------------------------------------------------- 版本/组装
def skill_version() -> str:
    with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
        m = re.search(r'version:\s*"([^"]+)"', f.read())
    assert m, '无法读取 SKILL.md frontmatter 的 version'
    return m.group(1)


def assemble(staging: str) -> dict:
    """复制源文件 + skill 全量 + 生成头像 → 返回 plugin.json 内容。"""
    for rel in (os.path.join('.codebuddy-plugin', 'plugin.json'),
                os.path.join('agents', PLUGIN_NAME + '.md'), 'README.md'):
        dst = os.path.join(staging, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(EXPERT_SRC, rel), dst)
    skill_dst = os.path.join(staging, 'skills', PLUGIN_NAME)
    os.makedirs(skill_dst, exist_ok=True)
    for item in SKILL_COPY_ITEMS:
        src = os.path.join(ROOT, item)
        dst = os.path.join(skill_dst, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=IGNORE_PATTERNS)
        else:
            shutil.copy2(src, dst)
    # v3.0.1: 恢复 PNG 头像（platform 要求 avatar 字段为带扩展名的文件名）
    avatar_dir = os.path.join(staging, 'avatars')
    os.makedirs(avatar_dir, exist_ok=True)
    generate_avatar(os.path.join(avatar_dir, 'expert.png'))

    with open(os.path.join(staging, '.codebuddy-plugin', 'plugin.json'),
              encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- 自检
def _course_facts(skill_dir: str) -> dict:
    """import 课程数据包，返回课程/题库/术语完整性事实。"""
    scripts_dir = os.path.join(skill_dir, 'scripts')
    sys.path.insert(0, scripts_dir)
    try:
        from course_data___init__ import load_lessons, STAGES, STAGE_CODE  # noqa: E402
        from course_data_question_bank import QUESTIONS  # noqa: E402
        from course_data_glossary import TERMS  # noqa: E402
    finally:
        sys.path.remove(scripts_dir)
    lessons = load_lessons()
    per_stage = {code: sum(1 for L in lessons
                           if L['key'].startswith(code.lower() + '_'))
                 for code, _, _ in STAGES}
    return {'total': len(lessons), 'per_stage': per_stage,
            'stage_codes': set(STAGE_CODE), 'questions': len(QUESTIONS),
            'terms': len(TERMS)}


def validate(staging: str, plugin: dict) -> list:
    """规范自检，返回 [检查项, 通过] 列表；失败即 AssertionError。"""
    checks = []

    def check(name: str, cond: bool, detail: str = '') -> None:
        assert cond, f'自检失败：{name} {detail}'
        checks.append((name, detail or 'OK'))

    with open(os.path.join(ROOT, '_meta.json'), encoding='utf-8') as f:
        meta = json.load(f)
    with open(os.path.join(ROOT, 'README.md'), encoding='utf-8') as f:
        readme = f.read()
    with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
        skill_md = f.read()
    skill_ver = skill_version()
    readme_m = re.search(r'当前版本：v(\d+\.\d+\.\d+)', readme)

    check('name 小写字母+连字符',
          re.fullmatch(r'[a-z0-9-]+', plugin['name']) is not None, plugin['name'])
    check('expertType=agent', plugin['expertType'] == 'agent')
    check('plugin=name', plugin['plugin'] == plugin['name'])
    check('版本链一致（plugin/meta/SKILL/README）',
          plugin['version'] == meta['version'] == skill_ver
          and readme_m and readme_m.group(1) == plugin['version'],
          f"plugin={plugin['version']} meta={meta['version']} "
          f"skill={skill_ver} readme={readme_m.group(1) if readme_m else '?'}")
    for k in PLUGIN_FIELDS_REQUIRED:
        check(f'字段齐全 {k}', k in plugin and plugin[k] not in (None, '', [], {}))
    check('agents 字符串路径数组',
          isinstance(plugin['agents'], list)
          and all(isinstance(a, str) for a in plugin['agents'])
          and len(plugin['agents']) > 0)
    check('agents/<agentName>.md 存在',
          os.path.isfile(os.path.join(staging, 'agents', plugin['agentName'] + '.md')))
    for p in plugin['skills']:
        rel = p.removeprefix('./')
        check(f'skills 路径存在 {p}',
              os.path.isfile(os.path.join(staging, rel, 'SKILL.md'))
              and os.path.isdir(os.path.join(staging, rel, 'scripts')))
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

    # 头像：v3.0.1 恢复 PNG（platform 要求 avatar 字段为带扩展名的文件路径）
    avatar_path = os.path.join(staging, plugin['avatar'])
    check('头像文件存在', os.path.isfile(avatar_path), plugin['avatar'])
    size_bytes = os.path.getsize(avatar_path)
    check('头像 ≤500KB', size_bytes <= 500 * 1024, f'{size_bytes // 1024}KB')
    with open(avatar_path, 'rb') as f:
        head = f.read(24)
    w, h = struct.unpack('>II', head[16:24])
    check('头像 512×512 PNG', (w, h) == (512, 512) and head[:8] == b'\x89PNG\r\n\x1a\n',
          f'{w}x{h}')

    # agent 提示词 frontmatter 要点
    with open(os.path.join(staging, 'agents', plugin['agentName'] + '.md'),
              encoding='utf-8') as f:
        agent_md = f.read()
    check('agent frontmatter name', f'name: {PLUGIN_NAME}' in agent_md)
    check('agent 预载技能 caishang-tutor', f'- {PLUGIN_NAME}' in agent_md)
    check('agent 免责边界', '免责声明' in agent_md and '不构成' in agent_md)

    # 课程完整性（五阶 50 课 / 100 题 / 45 词条）
    facts = _course_facts(os.path.join(staging, 'skills', PLUGIN_NAME))
    check('课程 50 课', facts['total'] == 50, str(facts['total']))
    for code, want in EXPECTED_LESSONS_PER_STAGE.items():
        check(f'{code} 课程 {want} 课', facts['per_stage'].get(code) == want,
              str(facts['per_stage'].get(code)))
    check('题库 100 题', facts['questions'] == 100, str(facts['questions']))
    check('术语表 45 词条', facts['terms'] == 45, str(facts['terms']))

    # 迁移完整性（skill 全部内容在包内）
    skill_dir = os.path.join(staging, 'skills', PLUGIN_NAME)
    scripts = sorted(os.listdir(os.path.join(skill_dir, 'scripts')))
    n_scripts = len([n for n in scripts if n.endswith('.py')])
    check('scripts 23 个 .py 全部迁移', n_scripts == 23, str(n_scripts))
    refs = sorted(os.listdir(os.path.join(skill_dir, 'references')))
    n_refs = len([n for n in refs if n.endswith('.md')])
    need_refs = {'kb-guide.md', 'supervision-cron.md', 'risk-level-suitability.md',
                 'disclosure-reading.md', 'anti-fraud-checklist.md',
                 'investor-protection.md'}
    check('references 6 篇 md 全部迁移（含 4 篇投保专题，v3.0.0 替换 index-fund-guide）',
          n_refs == 6 and need_refs.issubset(set(refs)), f'{n_refs} 篇')
    tests_dir = os.path.join(skill_dir, 'tests')
    n_tests = len([n for n in os.listdir(tests_dir) if n.endswith('.py')])
    check('tests 11 个 .py 全部迁移', n_tests == 11, str(n_tests))
    check('templates 迁移', os.path.isfile(
        os.path.join(skill_dir, 'templates', 'coach-scripts.md')))
    for fn in ('conftest.py', 'pytest.ini', 'requirements.txt', 'runtests.py',
               'README.md', '_meta.json', 'SKILL.md'):
        check(f'skill 根文件 {fn}', os.path.isfile(os.path.join(skill_dir, fn)))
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
        key_rels = [
            f'agents/{PLUGIN_NAME}.md',
            'avatars/expert.png',
            f'skills/{PLUGIN_NAME}/SKILL.md',
            f'skills/{PLUGIN_NAME}/scripts/assess.py',
            f'skills/{PLUGIN_NAME}/scripts/course_data_content_l5.py',
            f'skills/{PLUGIN_NAME}/references/risk-level-suitability.md',
            f'skills/{PLUGIN_NAME}/references/disclosure-reading.md',
            f'skills/{PLUGIN_NAME}/references/investor-protection.md',
            f'skills/{PLUGIN_NAME}/tests/test_v210.py',
            f'skills/{PLUGIN_NAME}/_meta.json',
        ]
        for rel in key_rels:
            assert f'{pkg_folder}/{rel}' in names, f'zip 缺少 {pkg_folder}/{rel}'
        checks.append(('zip 关键文件齐备', 'agents/avatars/skills 全量'))
        # 平台允许 avatars/expert.png（专家头像），但禁止其他位置的二进制文件
        junk = [n for n in names
                if '.DS_Store' in n or '__MACOSX' in n or n.endswith('.pyc')
                or (n.endswith('.png') and not n.endswith('avatars/expert.png'))
                or (n.endswith('.jpg') or n.endswith('.jpeg') or n.endswith('.gif')
                    or n.endswith('.ico') or n.endswith('.svg') or n.endswith('.webp'))
                or n.endswith('.db') or n.endswith('.sqlite3')]
        assert not junk, f'zip 含垃圾/二进制文件：{junk}'
        checks.append(('zip 仅 avatars/expert.png PNG 允许，其他二进制禁用', 'OK'))
        roots = {n.split('/')[0] for n in names}
        assert roots == {pkg_folder}, f'zip 顶层应仅含 {pkg_folder}/，实际：{roots}'
        checks.append(('zip 仅单一顶层目录', pkg_folder))
        max_depth = max(n.count('/') for n in names) + 1
        assert max_depth <= 6, f'zip 内目录层级过深（{max_depth} 段），防平台层级超限'
        checks.append(('zip 目录深度安全', f'最深 {max_depth} 段'))
    return checks


def main() -> int:
    ap = argparse.ArgumentParser(description='构建 WorkBuddy 专家包（caishang-tutor）')
    args = ap.parse_args()

    version = skill_version()
    staging = os.path.join(tempfile.gettempdir(), f'{PLUGIN_NAME}-expert-{version}')
    if os.path.exists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)

    plugin = assemble(staging)
    checks = validate(staging, plugin)

    # 平台按 <name>/.codebuddy-plugin/plugin.json 解析：zip 内必须有以专家 name
    # 命名的单一顶层目录（对齐官方模板 design-experts.zip），否则报"缺少 plugin.json"。
    pkg_folder = plugin['name']

    os.makedirs(OUT_DIR, exist_ok=True)
    zip_path = os.path.join(OUT_DIR, f'{PLUGIN_NAME}-expert-{version}.zip')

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

    checks += verify_zip(zip_path, pkg_folder)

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
