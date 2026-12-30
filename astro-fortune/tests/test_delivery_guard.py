# -*- coding: utf-8 -*-
"""交付守门：无二进制/缓存、版本一致、元信息完整。"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build_expert_package as bep  # noqa: E402
BINARY_EXT = {'.pyc', '.pyo', '.exe', '.dll', '.so', '.pyd', '.zip', '.png',
              '.jpg', '.jpeg', '.gif', '.pdf', '.docx', '.pptx', '.xlsx',
              '.onnx', '.db', '.sqlite', '.whl', '.egg'}
# _legacy：v1.0 布局遗留的根清单/头像副本，不参与构建，也不参与交付体检
SKIP_DIRS = {'.git', 'node_modules', 'outputs', '_legacy', '.pytest_cache'}


def _walk():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        yield dirpath, filenames


class TestCleanTree:
    def test_no_pycache(self):
        bad = []
        for dirpath, filenames in _walk():
            if '__pycache__' in dirpath:
                bad.append(dirpath)
            for f in filenames:
                if f.endswith(('.pyc', '.pyo')):
                    bad.append(os.path.join(dirpath, f))
        assert not bad, f'存在缓存文件: {bad[:5]}'

    def test_no_pytest_cache(self):
        assert not os.path.exists(os.path.join(ROOT, '.pytest_cache'))

    def test_no_binary(self):
        bad = []
        for dirpath, filenames in _walk():
            for f in filenames:
                if os.path.splitext(f)[1].lower() in BINARY_EXT:
                    bad.append(os.path.join(dirpath, f))
        assert not bad, f'存在二进制文件: {bad[:5]}'

    def test_two_level_depth_only(self):
        """技能上传只认两级目录（根/一级子目录/文件），三层嵌套会被退回。

        刻意不走 _walk()：守门测试的 skip 名单只能挡运行缓存，
        任何被跳过的目录照样会被平台扫描到，等于给自己挖坑。
        """
        deep = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames
                           if d not in ('.pytest_cache', '__pycache__', '.git')]
            for f in filenames:
                rel = os.path.relpath(os.path.join(dirpath, f), ROOT)
                if rel.count(os.sep) >= 2:
                    deep.append(rel)
        assert not deep, f'目录层级超限（根/二级目录/文件）: {deep[:5]}'

    def test_legacy_is_not_shipped(self):
        """遗目录只许躺旧副本，不能被 scripts/ 或构建脚本引用。"""
        legacy = os.path.join(ROOT, '_legacy')
        if not os.path.isdir(legacy):
            return
        refs = []
        for base in (os.path.join(ROOT, 'scripts'),
                     os.path.join(ROOT, 'build_expert_package.py')):
            paths = ([base] if os.path.isfile(base)
                     else [os.path.join(base, f) for f in os.listdir(base)
                           if f.endswith('.py')])
            for p in paths:
                with open(p, encoding='utf-8') as fh:
                    if '_legacy' in fh.read():
                        refs.append(p)
        assert not refs, f'构建/运行代码引用了 _legacy: {refs}'


class TestDontWriteBytecode:
    def test_every_module(self):
        scripts = os.path.join(ROOT, 'scripts')
        missing = []
        for dirpath, dirnames, filenames in os.walk(scripts):
            dirnames[:] = [d for d in dirnames if d != '__pycache__']
            for f in filenames:
                if f.endswith('.py'):
                    p = os.path.join(dirpath, f)
                    with open(p, encoding='utf-8') as fh:
                        if 'dont_write_bytecode' not in fh.read():
                            missing.append(p)
        assert not missing, f'缺 sys.dont_write_bytecode: {missing}'


class TestVersion:
    def test_meta_matches_package(self):
        with open(os.path.join(ROOT, '_meta.json'), encoding='utf-8') as f:
            meta = json.load(f)
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import astro___init__ as astro
        assert meta['version'] == astro.__version__ == '1.2.1'

    def test_meta_files_exist(self):
        with open(os.path.join(ROOT, '_meta.json'), encoding='utf-8') as f:
            meta = json.load(f)
        for key in ('entry', 'mcp', 'tests'):
            assert os.path.exists(os.path.join(ROOT, meta[key])), key
        # 交付清单里的入口必须与工具自检报出的版本同源
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import astro_mcp_server as mcp
        assert mcp.SERVER_VERSION == meta['version']

    def test_skill_md(self):
        p = os.path.join(ROOT, 'SKILL.md')
        assert os.path.exists(p), 'SKILL.md 缺失'
        with open(p, encoding='utf-8') as f:
            text = f.read()
        assert 'name: astro-fortune' in text
        assert '1.2.1' in text


class TestSkillPackage:
    """技能包契约：frontmatter、资源引用、暂存目录与 zip 结构。"""

    @staticmethod
    def _text():
        with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
            return f.read()

    def test_frontmatter_contract(self):
        data, frontmatter = bep.parse_frontmatter(self._text())
        for key in bep.SKILL_REQUIRED_FIELDS:
            assert data.get(key), f'缺少 frontmatter 字段 {key}'
        assert data['name'] == 'astro-fortune'
        assert data['version'] == bep.skill_version()
        for key in ('examples_zh', 'examples_en'):
            assert len(data.get(key) or []) == 3, key
        assert '\t' not in frontmatter
        assert len(frontmatter.encode('utf-8')) <= bep.SKILL_FRONTMATTER_MAX

    def test_referenced_paths_are_shipped(self):
        # 技能包不含 tests/expert；SKILL.md 引用这些路径会被平台判为缺失资源
        assert not bep.skill_reference_missing(ROOT)
        # 回归锚点：标准库模块名单这种斜杠写法必须能被检出
        token = 'math' + '/sqlite3/http' + '.client'
        assert token in bep.extract_path_tokens(token)

    def test_staged_skill_is_clean(self):
        with tempfile.TemporaryDirectory(prefix='astro-skill-stage-') as staging:
            bep.stage_skill(staging)
            assert bep.validate_skill_staging(staging)
            for forbidden in ('tests', 'expert', '.codebuddy-plugin',
                              'avatars', '__pycache__'):
                assert not os.path.exists(os.path.join(staging, forbidden)), forbidden

    def test_skill_zip_structure(self):
        with tempfile.TemporaryDirectory(prefix='astro-skill-zip-') as tmp:
            staging = os.path.join(tmp, 'stage')
            os.makedirs(staging)
            bep.stage_skill(staging)
            zip_path = os.path.join(tmp, 'astro-fortune-skill.zip')
            bep._write_zip(staging, 'astro-fortune', zip_path)
            assert bep.verify_skill_zip(zip_path, 'astro-fortune')
