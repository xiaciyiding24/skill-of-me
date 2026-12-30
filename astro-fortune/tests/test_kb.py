# -*- coding: utf-8 -*-
"""knowledge_base：渲染/解析/同步/读回。"""
import json
import pytest
import astro_kb_astro_store as astro_store
import astro_kb_ima_client as ima_client
import astro_kb_kb_adapters as kb_adapters
import astro_kb_kb_reader as kb_reader
import astro_kb_kb_render as kb_render
import astro_kb_kb_sync as kb_sync
PROFILE = {'name': '测试', 'birth': '1990-05-20', 'birth_time': '14:30',
           'city': '北京', 'lat': 39.9042, 'lon': 116.4074, 'gender': '',
           'birth_note': '公历'}
PK = '测试|1990-05-20|北京'


class TestRenderParse:
    def test_chart_card(self, demo_chart):
        md = kb_render.render_chart_card(PROFILE, demo_chart, PK)
        meta, body = kb_reader.parse_frontmatter(md)
        assert meta['type'] == 'astro_chart'
        assert meta['sun_sign'] == '金牛座'
        assert meta['moon_sign'] == '双鱼座'
        assert '天秤座' in md

    def test_forecast_card_roundtrip(self, demo_forecasts):
        fc = demo_forecasts['day']
        md = kb_render.render_forecast_card(PROFILE, fc, PK)
        meta, body = kb_reader.parse_frontmatter(md)
        assert meta['type'] == 'astro_forecast'
        assert meta['period'] == 'day'
        assert int(meta['overall']) == fc['scores']['overall']
        scores = kb_reader.parse_scores_table(md)
        assert set(scores) == {'事业', '财富', '爱情', '健康', '学业', '人际'}
        assert scores['事业'] == fc['scores']['domains']['事业']['score']

    def test_digest(self, demo_forecasts):
        md = kb_render.render_daily_digest(PROFILE, demo_forecasts, '2026-09-02')
        meta, _ = kb_reader.parse_frontmatter(md)
        assert meta['type'] == 'astro_digest'

    def test_moc_links(self):
        moc = kb_render.render_moc('测试', PK, ['2026-09-01', '2026-09-02'],
                                   sun_sign='金牛座')
        assert '[[' in moc and ']]' in moc
        assert '2026-09-02' in moc


class TestFrontmatter:
    def test_lists_and_quotes(self):
        md = '---\na: 1\nd: "x:y"\ntags:\n  - 甲\n  - 乙\n---\n正文'
        meta, body = kb_reader.parse_frontmatter(md)
        assert str(meta['a']) == '1'
        assert meta['d'] == 'x:y'
        assert meta['tags'] == ['甲', '乙']
        assert '正文' in body


class TestBundle:
    def test_full(self, demo_chart, demo_forecasts):
        b = kb_sync.build_bundle(PROFILE, demo_chart, demo_forecasts,
                                 start_date='2026-09-02')
        keys = [c['key'] for c in b['checks']]
        assert f'chart:{PK}' in keys
        for p in ('day', 'week', 'month', 'half_year', 'year'):
            assert f'forecast:{PK}:{p}:2026-09-02' in keys
        assert len(b['checks']) == 6
        assert b['digest']
        assert b['moc']
        assert b['payload']['forecasts']
        assert b['meta']['profile_key'] == PK

    def test_what_subset(self, demo_chart, demo_forecasts):
        b = kb_sync.build_bundle(PROFILE, demo_chart, demo_forecasts,
                                 what=['checks'], start_date='2026-09-02')
        assert b['checks']
        assert not b.get('digest')
        assert not b.get('moc')

    def test_empty_guard(self):
        assert kb_sync.build_bundle(PROFILE, None, {}) == {}


class TestTargets:
    def test_validations(self, tmp_path):
        assert not kb_sync.add_target('', 'markdown', str(tmp_path))['success']
        assert not kb_sync.add_target('x', 'bogus', str(tmp_path))['success']
        assert not kb_sync.add_target('x', 'markdown')['success']
        ok = kb_sync.add_target('x', 'markdown', str(tmp_path))
        assert ok['success']
        assert not kb_sync.add_target('x', 'markdown', str(tmp_path))['success']

    def test_remove(self, tmp_path):
        kb_sync.add_target('y', 'json', str(tmp_path))
        r = kb_sync.remove_target('y')
        assert r['success']
        names = [t['name'] for t in kb_sync.list_targets()]
        assert 'y' not in names


class TestRunSync:
    def test_failure_isolation(self, tmp_path, demo_chart, demo_forecasts,
                               monkeypatch):
        monkeypatch.delenv('DIFY_API_KEY', raising=False)
        bundle = kb_sync.build_bundle(PROFILE, demo_chart, demo_forecasts,
                                      start_date='2026-09-02')
        targets = [
            {'name': 'good', 'type': 'markdown',
             'path': str(tmp_path / 'md'), 'options': {}},
            {'name': 'bad', 'type': 'dify', 'path': '', 'options': {}},
        ]
        ok, failed, details = kb_sync.run_sync(targets, bundle, {})
        assert ok == ['good']
        assert failed == ['bad']
        assert (tmp_path / 'md').exists()


class TestSyncOneStop:
    def test_markdown_json_sqlite(self, tmp_path, demo_chart, demo_forecasts):
        targets = [
            {'name': 'md', 'type': 'markdown',
             'path': str(tmp_path / 'md'), 'options': {}},
            {'name': 'js', 'type': 'json',
             'path': str(tmp_path / 'js'), 'options': {}},
            {'name': 'db', 'type': 'sqlite',
             'path': str(tmp_path / 'kb.db'), 'options': {}},
        ]
        res = kb_sync.sync(PROFILE, demo_chart, demo_forecasts,
                           start_date='2026-09-02', targets_override=targets)
        assert res['success'] is True
        assert set(res['ok']) == {'md', 'js', 'db'}
        root = tmp_path / 'md'
        assert (root / '星盘档案').is_dir()
        fc_dir = root / '运势卡'
        assert fc_dir.is_dir()
        assert len(list(fc_dir.glob('*.md'))) == 5
        assert (root / '日报').is_dir()
        assert list(root.rglob('*MOC*.md'))
        bundle_file = tmp_path / 'js' / 'astro_bundle.json'
        assert bundle_file.exists()
        data = json.loads(bundle_file.read_text(encoding='utf-8'))
        assert len(data['checks']) == 6
        rows = astro_store.forecasts_on(PK, '2026-09-02',
                                        str(tmp_path / 'kb.db'))
        assert len(rows) == 5


class TestReader:
    def test_read_markdown(self, tmp_path, demo_chart, demo_forecasts):
        t = {'name': 'md', 'type': 'markdown',
             'path': str(tmp_path / 'md'), 'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts,
                     start_date='2026-09-02', targets_override=[t])
        r = kb_reader.read_target(t, '金牛座')
        assert r['success'] is True
        assert r['hits']
        h = r['hits'][0]
        assert 'title' in h and 'type' in h

    def test_read_json(self, tmp_path, demo_chart, demo_forecasts):
        t = {'name': 'js', 'type': 'json', 'path': str(tmp_path / 'js'),
             'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts,
                     start_date='2026-09-02', targets_override=[t])
        r = kb_reader.read_target(t)
        assert r['success'] is True
        assert len(r['hits']) == 6

    def test_read_json_missing(self, tmp_path):
        t = {'name': 'js', 'type': 'json', 'path': str(tmp_path / 'nope'),
             'options': {}}
        assert kb_reader.read_target(t)['success'] is False

    def test_read_sqlite(self, tmp_path, demo_chart, demo_forecasts):
        db = str(tmp_path / 'r.db')
        astro_store.save_chart(PROFILE, demo_chart, db)
        t = {'name': 'db', 'type': 'sqlite', 'path': db, 'options': {}}
        r = kb_reader.read_target(t)
        assert r['success'] is True
        assert r['hits']

    def test_unsupported(self):
        r = kb_reader.read_target({'name': 'n', 'type': 'notion', 'path': '',
                                   'options': {}})
        assert r['success'] is False
        r2 = kb_reader.read_target({'name': 'c', 'type': 'csv',
                                    'path': 'x.csv', 'options': {}})
        assert r2['success'] is False

    def test_search_all_isolation(self, tmp_path, demo_chart, demo_forecasts):
        good = {'name': 'md', 'type': 'markdown',
                'path': str(tmp_path / 'md'), 'options': {}}
        bad = {'name': 'bad', 'type': 'csv', 'path': 'x.csv', 'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts,
                     start_date='2026-09-02', targets_override=[good])
        res = kb_reader.search_all('金牛座', [good, bad])
        text = json.dumps(res, ensure_ascii=False)
        assert 'md' in text and 'bad' in text


class TestImaClient:
    def test_error_attrs(self):
        e = ima_client.ImaError(100009, '超出长度', kind='throttle')
        assert e.code == 100009
        assert '超出长度' in str(e)
        assert e.kind == 'throttle'

    def test_pace_env(self, monkeypatch):
        monkeypatch.setattr(ima_client, 'resolve_credentials',
                            lambda *a, **k: ('cid', 'key'))
        monkeypatch.delenv('ASTRO_IMA_PACE', raising=False)
        monkeypatch.delenv('LICAI_IMA_PACE', raising=False)
        assert ima_client.ImaClient().pace == 0.35
        monkeypatch.setenv('ASTRO_IMA_PACE', '1.5')
        assert ima_client.ImaClient().pace == 1.5
        monkeypatch.delenv('ASTRO_IMA_PACE')
        monkeypatch.setenv('LICAI_IMA_PACE', '2.0')   # 旧前缀兼容
        assert ima_client.ImaClient().pace == 2.0


class TestCardContent:
    def test_forecast_card_localises_natal_and_lists_moves(self, demo_forecasts):
        """卡片里本命行星要写中文；换座事件（sign_ingress）也必须进卡。"""
        import astro_ephemeris as ep
        fc = demo_forecasts['year']
        md = kb_render.render_forecast_card(PROFILE, fc, PK)
        assert '本命Sun' not in md and '本命Moon' not in md
        assert any(f"本命{cn}" in md for cn in ep.PLANET_CN.values())
        assert '过宫与换座' in md
        for e in fc['sign_ingress']:
            assert f"{e['planet_cn']}由{e['from_sign']}进入{e['to_sign']}" in md
        for e in fc['ingress']:
            assert (f"{e['planet_cn']}由 {e['from_house']}宫进入 "
                    f"{e['to_house']}宫") in md

    def test_chart_card_uses_shared_planet_names(self, demo_chart):
        md = kb_render.render_chart_card(PROFILE, demo_chart, PK)
        assert '| 天王星 |' in md and '| Uranus |' not in md


class TestFilenameScoping:
    def test_wikilinks_resolve_to_real_files(self, tmp_path, demo_chart,
                                             demo_forecasts):
        import re
        t = {'name': 'md', 'type': 'obsidian', 'path': str(tmp_path),
             'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts, start_date='2026-09-02',
                     targets_override=[t])
        names = {p.stem for p in tmp_path.rglob('*.md')}
        moc = next(iter(tmp_path.rglob('*MOC*.md'))).read_text(encoding='utf-8')
        links = re.findall(r'\[\[([^\]]+)\]\]', moc)
        assert links, 'MOC 里应有双链'
        for link in links:
            assert link in names, f'死链：{link}'

    def test_two_profiles_do_not_overwrite(self, tmp_path, demo_chart,
                                           demo_forecasts):
        t = {'name': 'md', 'type': 'markdown', 'path': str(tmp_path),
             'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts, start_date='2026-09-02',
                     targets_override=[t])
        kb_sync.sync({**PROFILE, 'name': '另一个人'}, demo_chart, demo_forecasts,
                     start_date='2026-09-02', targets_override=[t])
        assert len(list((tmp_path / '日报').glob('*.md'))) == 2

    def test_hostile_title_stays_in_target(self, tmp_path, demo_chart,
                                           demo_forecasts):
        bundle = kb_sync.build_bundle({**PROFILE, 'name': '../escape'},
                                      demo_chart, demo_forecasts,
                                      start_date='2026-09-02')
        kb_adapters.sync_markdown({'name': 'md', 'path': str(tmp_path)}, bundle)
        assert not list(tmp_path.parent.glob('escape*'))
        assert any(p.stem.startswith('星盘档案') for p in tmp_path.rglob('*.md'))


class TestSqliteTarget:
    def test_chart_row_lands(self, tmp_path, demo_chart, demo_forecasts):
        db = str(tmp_path / 'kb.db')
        t = {'name': 'db', 'type': 'sqlite', 'path': db, 'options': {}}
        kb_sync.sync(PROFILE, demo_chart, demo_forecasts, start_date='2026-09-02',
                     targets_override=[t])
        rows = astro_store.list_charts(db)
        assert [r['profile_key'] for r in rows] == [PK]
        assert rows[0]['sun_sign'] == '金牛座'
        hits = kb_reader.read_target(t)
        assert hits['success'] and hits['hits']


class TestSecretMasking:
    def test_mask_options(self):
        m = kb_sync.mask_options({'webhook': 'https://flomo/iwh/ABCDEF123456',
                                  'notebook': 'nb-1', 'token': 'short'})
        assert 'ABCDEF123456' not in m['webhook']
        assert m['notebook'] == 'nb-1'
        assert m['token'] == '（已脱敏）'

    def test_list_targets_masks(self):
        kb_sync.add_target('f', 'flomo', '',
                           {'webhook': 'https://flomo/iwh/ABCDEF123456'})
        assert 'ABCDEF123456' not in json.dumps(kb_sync.list_targets(),
                                                ensure_ascii=False)


class TestReadIma:
    def test_falls_back_to_search_note(self, monkeypatch):
        """ImaClient 没有 search()，退化搜索必须打到 search_note 上。"""
        seen = {}

        class FakeClient:
            def search_note(self, query, **kw):
                seen['q'] = query
                return [{'title': '星盘档案 测试', 'note_id': 7}]

        monkeypatch.setattr(ima_client, 'ImaClient', FakeClient)
        r = kb_reader._read_ima({'name': 'ima', 'type': 'ima', 'path': '',
                                 'options': {}}, '星盘')
        assert r['success'] is True
        assert r['hits'][0]['note_id'] == 7
        assert seen['q'] == '星盘'
