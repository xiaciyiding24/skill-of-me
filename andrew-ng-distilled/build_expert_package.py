# -*- coding: utf-8 -*-
"""build_expert_package.py — WorkBuddy 专家包构建脚本（andrew-ng-distilled）

按 open.workbuddy.cn/docs/expert 规范组装专家包：
  1. 组装结构到临时目录：.codebuddy-plugin/plugin.json + agents/ + avatars/ + skills/ + README.md
  2. 复制 skill（SKILL.md + knowledge.py + andrew_style.py + agent_patterns_detail.py + __init__.py）
     到 skills/andrew-ng-distilled/
  3. 纯标准库程序化生成 512×512 教学主题头像（≤500KB，仓库内不留二进制）
  4. 规范自检（字段完整性/字数/标签数/提示词数/头像尺寸体积/版本一致性）
  5. 打包 zip：内含以专家 name 命名的单一顶层目录（对齐官方模板 design-experts.zip，
     平台按 <name>/.codebuddy-plugin/plugin.json 解析；缺此顶层目录会报"缺少 plugin.json"）
  6. 产出 D:\\claude 开发\\专家包\\andrew-ng-distilled-expert-<版本>.zip，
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
PLUGIN_NAME = 'andrew-ng-distilled'
OUT_DIR = r'D:\claude 开发\专家包'

SKILL_COPY_ITEMS = ['SKILL.md', 'knowledge.py', 'andrew_style.py',
                    'agent_patterns_detail.py', 'mcp_server.py', '__init__.py']
PLUGIN_FIELDS_REQUIRED = ['name', 'expertType', 'version', 'description', 'author',
                          'agents', 'agentName', 'skills', 'displayName',
                          'profession', 'displayDescription', 'avatar', 'categoryId',
                          'defaultInitPrompt', 'plugin', 'tags', 'quickPrompts']
IGNORE_PATTERNS = shutil.ignore_patterns(
    '__pycache__', '*.pyc', '.pytest_cache', 'outputs', 'workspace', '*.tmp')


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
    """教学主题插画头像：深蓝渐变底 + 神经网络节点连线 + 中央书本 + 智慧光芒。"""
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

    # 配色：深蓝渐变 + 金色神经网络 + 象牙白书本
    top, bottom = (12, 24, 48), (28, 52, 88)
    gold, deep_gold = (232, 200, 116), (196, 168, 88)
    ivory = (248, 244, 228)
    node_blue = (100, 160, 255)

    # 背景渐变 + 中央柔光
    for y in range(H):
        t = y / (H - 1)
        base = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
        row = y * W * 3
        for x in range(W):
            d = math.hypot(x - cx, y - cy)
            glow = math.exp(-(d / (s * 0.45)) ** 2) * 0.15
            i = row + x * 3
            for k in range(3):
                buf[i + k] = int(base[k] + (gold[k] - base[k]) * glow)

    # 神经网络节点连线（装饰性背景图案）
    rng = random.Random(20260908)
    nodes = []
    for _ in range(18):
        nx = rng.uniform(0.08 * s, 0.92 * s)
        ny = rng.uniform(0.08 * s, 0.92 * s)
        # 避开中央区域
        if math.hypot(nx - cx, ny - cy) < 0.28 * s:
            continue
        nodes.append((nx, ny))

    # 绘制节点间连线
    for i, (x1, y1) in enumerate(nodes):
        for j, (x2, y2) in enumerate(nodes):
            if i < j and math.hypot(x2 - x1, y2 - y1) < 0.25 * s:
                draw_line(x1, y1, x2, y2, node_blue, 0.15, 1.0)

    # 绘制节点
    for nx, ny in nodes:
        blend_disc(nx, ny, 3.5, node_blue, 0.6)
        blend_disc(nx, ny, 1.8, ivory, 0.8)

    # 中央书本（打开的书）
    book_w, book_h = 0.32 * s, 0.22 * s
    book_cx, book_cy = cx, cy + 0.02 * s

    # 左页
    for yy in range(int(book_cy - book_h / 2), int(book_cy + book_h / 2)):
        for xx in range(int(book_cx - book_w / 2), int(book_cx)):
            d_edge = min(xx - (book_cx - book_w / 2), book_cx - xx)
            shade = 0.85 + 0.15 * (d_edge / (book_w / 2))
            blend(xx, yy, tuple(int(c * shade) for c in ivory), 0.92)

    # 右页
    for yy in range(int(book_cy - book_h / 2), int(book_cy + book_h / 2)):
        for xx in range(int(book_cx), int(book_cx + book_w / 2)):
            d_edge = min(xx - book_cx, (book_cx + book_w / 2) - xx)
            shade = 0.85 + 0.15 * (d_edge / (book_w / 2))
            blend(xx, yy, tuple(int(c * shade) for c in ivory), 0.92)

    # 书脊
    draw_line(book_cx, book_cy - book_h / 2, book_cx, book_cy + book_h / 2,
              deep_gold, 0.9, 2.5)

    # 书页装饰线（左页）
    for i in range(4):
        ly = book_cy - book_h * 0.28 + i * book_h * 0.16
        draw_line(book_cx - book_w * 0.38, ly, book_cx - book_w * 0.08, ly,
                  deep_gold, 0.5, 1.2)

    # 书页装饰线（右页）
    for i in range(4):
        ly = book_cy - book_h * 0.28 + i * book_h * 0.16
        draw_line(book_cx + book_w * 0.08, ly, book_cx + book_w * 0.38, ly,
                  deep_gold, 0.5, 1.2)

    # 智慧光芒（从书本中心向外辐射）
    for angle_deg in range(0, 360, 15):
        a = math.pi / 180 * angle_deg
        r1, r2 = book_w * 0.55, book_w * 0.85
        x1 = book_cx + r1 * math.cos(a)
        y1 = book_cy + r1 * math.sin(a)
        x2 = book_cx + r2 * math.cos(a)
        y2 = book_cy + r2 * math.sin(a)
        draw_line(x1, y1, x2, y2, gold, 0.35, 1.5)

    # 顶部光环
    halo_r = book_w * 0.72
    for ang in range(0, 3600):
        a = math.pi / 180 * (ang / 10.0)
        hx = book_cx + halo_r * math.cos(a)
        hy = book_cy - book_h * 0.15 + halo_r * 0.3 * math.sin(a)
        blend(hx, hy, gold, 0.25)

    # 星光点缀
    def free_zone(x: float, y: float) -> bool:
        return (math.hypot(x - book_cx, y - book_cy) > book_w * 0.9
                and abs(y - book_cy) > book_h * 0.6)

    for _ in range(20):
        x, y = rng.uniform(10, W - 10), rng.uniform(10, H - 10)
        if not free_zone(x, y):
            continue
        bright = rng.uniform(0.3, 0.9)
        col = tuple(int(220 + 30 * bright) for _ in range(3))
        for ox in range(-2, 3):
            for oy in range(-2, 3):
                dd = math.hypot(ox, oy)
                if dd <= 2:
                    blend(x + ox, y + oy, col, bright * (1 - dd / 2.6))
        if bright > 0.75:
            for step in range(1, 4):
                a = bright * (1 - step / 4) * 0.5
                blend(x + step, y, col, a)
                blend(x - step, y, col, a)
                blend(x, y + step, col, a)
                blend(x, y - step, col, a)

    write_png(path, W, H, buf)


# ---------------------------------------------------------------- 版本/组装
def skill_version() -> str:
    with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
        m = re.search(r'version:\s*([\d.]+)', f.read())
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
    avatar_dir = os.path.join(staging, 'avatars')
    os.makedirs(avatar_dir, exist_ok=True)
    generate_avatar(os.path.join(avatar_dir, 'expert.png'))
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
    check('版本一致（plugin/SKILL）',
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
    for p in plugin['skills']:
        rel = p.removeprefix('./')
        check(f'skills 路径存在 {p}',
              os.path.isfile(os.path.join(staging, rel, 'SKILL.md')))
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
    check('agent frontmatter name', f'name: {PLUGIN_NAME}' in agent_md)
    check('agent 预载技能 andrew-ng-distilled', f'- {PLUGIN_NAME}' in agent_md)

    # 迁移完整性（skill 全部内容在包内）
    skill_dir = os.path.join(staging, 'skills', PLUGIN_NAME)
    for fn in SKILL_COPY_ITEMS:
        check(f'skill 文件 {fn}', os.path.isfile(os.path.join(skill_dir, fn)))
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
            f'skills/{PLUGIN_NAME}/knowledge.py',
            f'skills/{PLUGIN_NAME}/andrew_style.py',
            f'skills/{PLUGIN_NAME}/agent_patterns_detail.py',
            f'skills/{PLUGIN_NAME}/mcp_server.py',
            f'skills/{PLUGIN_NAME}/__init__.py',
        ]
        for rel in key_rels:
            assert f'{pkg_folder}/{rel}' in names, f'zip 缺少 {pkg_folder}/{rel}'
        checks.append(('zip 关键文件齐备', 'agents/avatars/skills 全量'))
        junk = [n for n in names
                if '.DS_Store' in n or '__MACOSX' in n or n.endswith('.pyc')]
        assert not junk, f'zip 含垃圾文件：{junk}'
        checks.append(('zip 无 .DS_Store/__MACOSX/.pyc', 'OK'))
        roots = {n.split('/')[0] for n in names}
        assert roots == {pkg_folder}, f'zip 顶层应仅含 {pkg_folder}/，实际：{roots}'
        checks.append(('zip 仅单一顶层目录', pkg_folder))
        max_depth = max(n.count('/') for n in names) + 1
        assert max_depth <= 6, f'zip 内目录层级过深（{max_depth} 段），防平台层级超限'
        checks.append(('zip 目录深度安全', f'最深 {max_depth} 段'))
    return checks


def clean_bytecode_caches() -> list:
    """删除源技能目录中的上传黑名单杂物：__pycache__/.pytest_cache/.mimosa/.pyc/.DS_Store。

    平台上传原始文件夹会拒收：① 跑 pytest / import 再生的 __pycache__/*.pyc 与
    .pytest_cache（'禁止上传二进制文件'）；② ZCode Mimosa 安全钩子按被编辑文件
    所在目录写入的 .mimosa/ 会话状态（JSON + .source 源码快照）。注意每个 ZCode
    会话编辑该目录都会再生 .mimosa——上传文件夹前重跑本脚本一次即可。
    zip 打包端本就排除这些文件（见 main 中的 skip_names/.pyc 过滤），
    这里保证的是"源文件夹本身随时可整目录上传"。"""
    junk_dirs = {'__pycache__', '.pytest_cache', '.mimosa'}
    removed = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in {'.git', 'node_modules'}]
        for dn in list(dirnames):
            if dn in junk_dirs:
                target = os.path.join(dirpath, dn)
                shutil.rmtree(target, ignore_errors=True)
                dirnames.remove(dn)
                removed.append(os.path.relpath(target, ROOT))
        for fn in filenames:
            if fn.endswith('.pyc') or fn == '.DS_Store':
                target = os.path.join(dirpath, fn)
                try:
                    os.remove(target)
                    removed.append(os.path.relpath(target, ROOT))
                except OSError:
                    pass
    return removed


def main() -> int:
    ap = argparse.ArgumentParser(description='构建 WorkBuddy 专家包（andrew-ng-distilled）')
    args = ap.parse_args()

    removed = clean_bytecode_caches()
    if removed:
        print(f'🧹 已清理源目录上传黑名单杂物 {len(removed)} 项（__pycache__/.pytest_cache/.mimosa/.pyc/.DS_Store）')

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
