# -*- coding: utf-8 -*-
"""交付守卫：包内零二进制/零缓存残留、字节码防护全覆盖、版本一致。

上传平台禁止二进制文件；本守卫从源头断言：
1. 无 __pycache__ / .pyc / .pyo / .pytest_cache
2. 无二进制产物（.db/.docx/.zip/图片等）
3. 全部入口脚本含 sys.dont_write_bytecode（CLI 直跑盲区防护）
4. _meta.json 与 README 版本一致（防漂移）
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BINARY_EXTS = {'.pyc', '.pyo', '.png', '.jpg', '.jpeg', '.gif', '.bmp',
               '.db', '.sqlite', '.sqlite3', '.docx', '.xlsx', '.pptx',
               '.pdf', '.zip', '.rar', '.7z', '.exe', '.mp3', '.mp4'}


def _walk_files():
    for p in ROOT.rglob('*'):
        if p.is_file():
            yield p


def test_no_pycache_dirs():
    dirs = [p for p in ROOT.rglob('__pycache__') if p.is_dir()]
    assert dirs == [], f'发现 __pycache__ 残留：{dirs}'


def test_no_bytecode_files():
    hits = [p for p in _walk_files() if p.suffix in ('.pyc', '.pyo')]
    assert hits == [], f'发现字节码文件：{hits}'


def test_no_pytest_cache():
    assert not (ROOT / '.pytest_cache').exists()


def test_no_binary_artifacts():
    hits = [p for p in _walk_files() if p.suffix.lower() in BINARY_EXTS]
    assert hits == [], f'发现二进制产物（上传会被拒）：{hits}'


def test_no_tmp_leftovers():
    hits = [p for p in _walk_files() if p.name.endswith('.tmp')]
    assert hits == [], f'发现原子写入残留 .tmp：{hits}'


def test_all_entry_scripts_guard_bytecode():
    """全部入口/库脚本必须各自声明 dont_write_bytecode（CLI 直跑不经过 conftest）。"""
    scripts = sorted((ROOT / 'scripts').glob('*.py'))
    assert len(scripts) == 23
    missing = [p.name for p in scripts
               if 'dont_write_bytecode' not in p.read_text(encoding='utf-8')]
    assert missing == [], f'以下脚本缺 sys.dont_write_bytecode：{missing}'


def test_version_consistency():
    meta = json.loads((ROOT / '_meta.json').read_text(encoding='utf-8'))
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    m = re.search(r'当前版本：v(\d+\.\d+\.\d+)', readme)
    assert m, 'README 缺少"当前版本：vX.Y.Z"行'
    assert meta['version'] == m.group(1), \
        f'_meta.json({meta["version"]}) 与 README({m.group(1)}) 版本漂移'
