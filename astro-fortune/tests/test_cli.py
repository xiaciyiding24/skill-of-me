# -*- coding: utf-8 -*-
"""astro_cli：命令行端到端。"""
import datetime
import types
import pytest
import astro_cli
import astro_ephemeris as ep


def ns(**kw):
    base = dict(birth='1990-05-20', time='14:30', city='北京', lat=None,
                lon=None, name='测试', no_time=False, gender='')
    base.update(kw)
    return types.SimpleNamespace(**base)


class TestParseBirth:
    @pytest.mark.parametrize('text', ['1990-05-20', '1990年5月20日',
                                      '1990/5/20', '1990.5.20'])
    def test_formats(self, text):
        assert astro_cli.parse_birth(text) == '1990-05-20'

    def test_bad(self):
        with pytest.raises(SystemExit):
            astro_cli.parse_birth('abc')
        with pytest.raises(SystemExit):
            astro_cli.parse_birth('1899-01-01')
        with pytest.raises(SystemExit):   # 非法历日也走人话报错，不抛裸 ValueError
            astro_cli.parse_birth('1990-13-01')


class TestParseDate:
    @pytest.mark.parametrize('text', ['2026-09-02', '2026/9/2', '2026.9.2',
                                      '2026年9月2日'])
    def test_formats(self, text):
        assert astro_cli.parse_date(text) == datetime.date(2026, 9, 2)

    def test_empty_is_today(self):
        assert astro_cli.parse_date('') == datetime.date.today()

    @pytest.mark.parametrize('text', ['abc', '2026-02-30', '2026-13-01'])
    def test_bad(self, text):
        with pytest.raises(SystemExit):
            astro_cli.parse_date(text)


class TestSafeFilename:
    @pytest.mark.parametrize('raw', ['../../evil', 'a/b\\c', 'x:y*z', '\x00ab'])
    def test_neutralises_traversal(self, raw):
        name = astro_cli.safe_filename(raw)
        assert not any(c in name for c in '\\/:*\x00')
        assert name.strip('.') == name

    def test_fallback(self):
        assert astro_cli.safe_filename('') == '用户'
        assert astro_cli.safe_filename('///') == '用户'

    def test_keeps_normal_name(self):
        assert astro_cli.safe_filename('张三') == '张三'


class TestProfileTimezone:
    def test_tz_offset_exposed_for_forecast(self):
        p = astro_cli.build_profile(ns())
        assert p['_tz_offset'] == 9.0        # 1990-05-20 14:30 处于夏令时

    def test_dst_is_judged_at_birth_hour(self):
        """切换日凌晨仍按 +8：只看日期会把 01:00 也算进夏令时。"""
        early = astro_cli.build_profile(ns(birth='1990-04-15', time='01:00'))
        late = astro_cli.build_profile(ns(birth='1990-04-15', time='03:00'))
        assert (early['_tz_offset'], late['_tz_offset']) == (8.0, 9.0)
        assert early['birth_note'] == '公历'


class TestParseTime:
    @pytest.mark.parametrize('text,expect', [('14:30', '14:30'),
                                             ('14点30', '14:30'),
                                             ('1430', '14:30'),
                                             ('14点', '14:00')])
    def test_formats(self, text, expect):
        assert astro_cli.parse_time(text) == expect

    def test_bad(self):
        with pytest.raises(SystemExit):
            astro_cli.parse_time('25:00')
        with pytest.raises(SystemExit):
            astro_cli.parse_time('abc')


class TestBuildProfile:
    def test_city_lookup(self):
        p = astro_cli.build_profile(ns())
        assert p['city'] == '北京'
        assert abs(p['lat'] - 39.9042) < 1e-6
        assert p['birth_time'] == '14:30'
        assert p['_time_known'] is True
        assert p['birth_note'] == '公历（夏令时已还原）'  # 1990-05-20 在1990年夏令时窗口内

    def test_latlon_override(self):
        p = astro_cli.build_profile(ns(city='', lat=30.0, lon=120.0))
        assert p['city'] == '30.00N,120.00E'

    def test_no_time(self):
        p = astro_cli.build_profile(ns(no_time=True))
        assert p['_time_known'] is False
        assert p['birth_time'] == ''
        expect = ep.julian_day(1990, 5, 20, 12.0 - 9.0)  # 1990夏令时 UTC+9
        assert abs(p['_jd_ut'] - expect) < 1e-9

    def test_dst_1987(self):
        p = astro_cli.build_profile(ns(birth='1987-07-01', time='12:00'))
        assert p['birth_note'] == '公历（夏令时已还原）'
        expect = ep.julian_day(1987, 7, 1, 12.0 - 9.0)
        assert abs(p['_jd_ut'] - expect) < 1e-9

    def test_unknown_city(self):
        with pytest.raises(SystemExit):
            astro_cli.build_profile(ns(city='不存在的城市甲'))


class TestMain:
    def test_version(self, capsys):
        with pytest.raises(SystemExit) as e:
            astro_cli.main(['--version'])
        assert e.value.code == 0
        assert 'astro-fortune 1.2.1' in capsys.readouterr().out

    def test_list_cities(self, capsys):
        assert astro_cli.main(['--list-cities']) == 0
        out = capsys.readouterr().out
        assert '北京' in out and '共 ' in out and '个城市' in out

    def test_analyze_day_only(self, capsys):
        rc = astro_cli.main(['analyze', '--name', '测试', '--birth', '1990-05-20', '--time', '14:30', '--city', '北京',
                           '--periods', 'day', '--date', '2026-09-02'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '太阳星座：金牛座' in out
        assert '不构成医疗、法律、投资或任何现实决策依据' in out
        assert '已落库' in out
        import astro_kb_astro_store as astro_store
        rows = astro_store.forecasts_on('测试|1990-05-20|北京', '2026-09-02')
        assert len(rows) == 1
        assert rows[0]['period'] == 'day'

    def test_analyze_bad_period(self):
        with pytest.raises(SystemExit):
            astro_cli.main(['analyze', '--birth', '1990-05-20', '--city',
                            '北京', '--periods', 'bogus'])

    def test_rate_then_calibrate(self, capsys):
        astro_cli.main(['analyze', '--name', '复盘', '--birth', '1990-05-20',
                        '--time', '14:30', '--city', '北京', '--periods',
                        'day', '--date', '2026-09-02'])
        capsys.readouterr()
        rc = astro_cli.main(['rate', '--name', '复盘', '--birth',
                             '1990-05-20', '--city', '北京', '--date',
                             '2026-09-02', '--score', '4'])
        assert rc == 0
        assert '已记录' in capsys.readouterr().out
        rc = astro_cli.main(['calibrate', '--name', '复盘', '--birth', '1990-05-20', '--city', '北京'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '校准样本 1 对' in out

    def test_history(self, capsys):
        astro_cli.main(['analyze', '--name', '趋势', '--birth', '1990-05-20', '--time', '14:30',
                      '--city', '北京', '--periods', 'day', '--date', '2026-09-02'])
        capsys.readouterr()
        rc = astro_cli.main(['history', '--name', '趋势', '--birth',
                             '1990-05-20', '--city', '北京'])
        assert rc == 0
        assert '2026-09-02' in capsys.readouterr().out

    def test_kb_add_list_remove(self, tmp_path, capsys):
        rc = astro_cli.main(['kb', 'add-target', '--name', 't1', '--type',
                             'markdown', '--path', str(tmp_path),
                             '--birth', '1990-05-20'])
        assert rc == 0
        capsys.readouterr()
        rc = astro_cli.main(['kb', 'list-targets', '--birth', '1990-05-20'])
        assert rc == 0
        out = capsys.readouterr().out
        assert 't1' in out and 'markdown' in out
        rc = astro_cli.main(['kb', 'remove-target', '--name', 't1',
                             '--birth', '1990-05-20'])
        assert rc == 0
        assert '已移除' in capsys.readouterr().out


class TestArgErrors:
    def test_kb_target_admin_needs_no_birth(self, tmp_path, capsys):
        """文档里的 `kb add-target` 用法不带生日也得能跑。"""
        assert astro_cli.main(['kb', 'add-target', '--name', 'v', '--type',
                               'obsidian', '--path', str(tmp_path)]) == 0
        assert astro_cli.main(['kb', 'list-targets']) == 0
        assert 'v' in capsys.readouterr().out

    def test_kb_sync_needs_birth(self):
        with pytest.raises(SystemExit):
            astro_cli.main(['kb', 'sync', '--city', '北京'])

    def test_option_without_equals(self, tmp_path):
        with pytest.raises(SystemExit):
            astro_cli.main(['kb', 'add-target', '--name', 'v', '--type',
                            'markdown', '--path', str(tmp_path),
                            '--option', 'tokenonly'])

    def test_secret_option_masked_on_echo(self, capsys):
        import astro_kb_kb_sync as kb_sync
        rc = astro_cli.main(['kb', 'add-target', '--name', 'fl', '--type', 'flomo',
                             '--option', 'webhook=https://flomo/iwh/SECRET123'])
        assert rc == 0
        assert 'SECRET123' not in capsys.readouterr().out
        raw = kb_sync.load_state()['targets'][0]['options']['webhook']
        assert raw.endswith('SECRET123')      # 状态文件存原值，同步时要用

    def test_bad_date_friendly_exit(self):
        with pytest.raises(SystemExit):
            astro_cli.main(['analyze', '--birth', '1990-05-20', '--city', '北京',
                            '--date', '2026-02-30'])

    def test_rate_score_range(self):
        with pytest.raises(SystemExit):
            astro_cli.main(['rate', '--name', 'x', '--birth', '1990-05-20',
                            '--city', '北京', '--date', '2026-09-02', '--score', '7'])

    def test_city_alias_shares_profile(self, capsys):
        """'北京市' 与 '北京' 得落到同一档案，否则 history 查不到 analyze 的落库。"""
        astro_cli.main(['analyze', '--name', '同城', '--birth', '1990-05-20',
                        '--time', '14:30', '--city', '北京', '--periods', 'day',
                        '--date', '2026-09-02'])
        capsys.readouterr()
        rc = astro_cli.main(['history', '--name', '同城', '--birth', '1990-05-20',
                             '--city', '北京市'])
        assert rc == 0
        assert '2026-09-02' in capsys.readouterr().out

    def test_save_name_cannot_escape_outputs(self, tmp_path, monkeypatch, capsys):
        out = tmp_path / 'out'
        monkeypatch.setattr(astro_cli, 'OUTPUTS', str(out))
        astro_cli.main(['analyze', '--name', '../../evil', '--birth', '1990-05-20',
                        '--city', '北京', '--periods', 'day', '--date',
                        '2026-09-02', '--save', '--json'])
        capsys.readouterr()
        files = sorted(p.name for p in out.iterdir())
        assert len(files) == 2
        assert not any('..' in n or '/' in n for n in files)
        assert list(tmp_path.glob('*evil*')) == []

    def test_json_hides_internal_profile_keys(self, tmp_path, monkeypatch):
        import glob
        import json
        monkeypatch.setattr(astro_cli, 'OUTPUTS', str(tmp_path))
        astro_cli.main(['analyze', '--name', '甲', '--birth', '1990-05-20',
                        '--time', '14:30', '--city', '北京', '--periods', 'day',
                        '--date', '2026-09-02', '--json'])
        path = glob.glob(str(tmp_path / '*.json'))[0]
        data = json.loads(open(path, encoding='utf-8').read())
        assert not [k for k in data['profile'] if k.startswith('_')]
        assert data['profile']['birth'] == '1990-05-20'


class TestDailyConcise:
    def test_daily(self, capsys):
        rc = astro_cli.main(['daily', '--name', '测试', '--birth', '1990-05-20',
                             '--time', '14:30', '--city', '北京',
                             '--date', '2026-09-02'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '今日运势速递' in out
        assert '综合' in out and '置信度' in out
        assert '今日三句话' in out
        assert '开运贴士' in out
        assert '不构成医疗、法律、投资或任何现实决策依据' in out

    def test_daily_no_file_output(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr(astro_cli, 'OUTPUTS', str(tmp_path / 'out'))
        astro_cli.main(['daily', '--birth', '1990-05-20', '--city', '北京',
                        '--date', '2026-09-02'])
        assert not (tmp_path / 'out').exists()

    def test_analyze_concise(self, capsys):
        rc = astro_cli.main(['analyze', '--name', '测试', '--birth', '1990-05-20',
                             '--time', '14:30', '--city', '北京', '--periods', 'day',
                             '--date', '2026-09-02', '--concise'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '星运速览' in out
        assert '本命星盘总览' not in out
        assert '不构成医疗、法律、投资或任何现实决策依据' in out

    def test_analyze_full_default(self, capsys):
        astro_cli.main(['analyze', '--birth', '1990-05-20', '--time', '14:30',
                        '--city', '北京', '--periods', 'day',
                        '--date', '2026-09-02'])
        out = capsys.readouterr().out
        assert '本命星盘总览' in out


class TestSynastryCli:
    ARGS = ['synastry', '--name-a', '张三', '--birth-a', '1990-05-20',
            '--time-a', '14:30', '--city-a', '北京',
            '--name-b', '李四', '--birth-b', '1992-11-03',
            '--time-b', '09:15', '--city-b', '上海']

    def test_synastry_stdout(self, capsys):
        rc = astro_cli.main(self.ARGS)
        assert rc == 0
        out = capsys.readouterr().out
        assert '张三 × 李四 情侣合盘' in out
        assert '合盘总评' in out and '元素化学' in out and '相处建议' in out
        assert '不构成医疗、法律、投资或任何现实决策依据' in out

    def test_synastry_save_and_json(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(astro_cli, 'OUTPUTS', str(tmp_path))
        rc = astro_cli.main(self.ARGS + ['--save', '--json'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '合盘报告已保存' in out and 'JSON 已保存' in out
        import glob
        mds = glob.glob(str(tmp_path / '*.md'))
        js = glob.glob(str(tmp_path / '*.json'))
        assert len(mds) == 1 and len(js) == 1
        with open(js[0], encoding='utf-8') as f:
            import json
            data = json.load(f)
        assert data['profile_a']['name'] == '张三'
        assert 0 <= data['overall'] <= 100

    def test_synastry_untimed_side(self, capsys):
        rc = astro_cli.main(['synastry', '--birth-a', '1990-05-20', '--no-time-a',
                             '--city-a', '北京', '--birth-b', '1992-11-03',
                             '--city-b', '上海'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '时辰未知' in out or '置信度已按 0.8 折减' in out

    def test_synastry_missing_birth_b(self):
        with pytest.raises(SystemExit):
            astro_cli.main(['synastry', '--birth-a', '1990-05-20',
                            '--city-a', '北京'])

    def test_synastry_bad_birth_b(self):
        with pytest.raises(SystemExit):
            astro_cli.main(self.ARGS[:3] + ['--birth-b', 'bad-date'])

    def test_synastry_latlon(self, capsys):
        rc = astro_cli.main(['synastry', '--birth-a', '1990-05-20', '--time-a',
                             '14:30', '--lat-a', '39.9', '--lon-a', '116.4',
                             '--birth-b', '1992-11-03', '--time-b', '09:15',
                             '--lat-b', '31.2', '--lon-b', '121.4'])
        assert rc == 0
        assert '情侣合盘' in capsys.readouterr().out
