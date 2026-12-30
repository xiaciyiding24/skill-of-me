# -*- coding: utf-8 -*-
"""knowledge_base.astro_store：SQLite 落库/校准。"""
import pytest
import astro_kb_astro_store as A


@pytest.fixture()
def db(tmp_path):
    return str(tmp_path / 'astro.db')


class TestProfileKey:
    def test_format(self):
        assert A.profile_key('测试', '1990-05-20', '北京') == '测试|1990-05-20|北京'

    def test_defaults(self):
        assert A.profile_key(None, '1990-05-20', '北京') == '用户|1990-05-20|北京'
        assert A.profile_key('甲', '1990-05-20') == '甲|1990-05-20|'


class TestChartRoundtrip:
    def test_save_load(self, db, demo_chart):
        profile = {'name': '测试', 'birth': '1990-05-20', 'city': '北京'}
        key = A.save_chart(profile, demo_chart, db)
        assert key == '测试|1990-05-20|北京'
        got = A.load_chart(key, db)
        assert got is not None
        assert got['chart']['planets']['Sun']['sign'] == '金牛座'
        created = got['created']
        A.save_chart(profile, demo_chart, db)
        got2 = A.load_chart(key, db)
        assert got2['created'] == created

    def test_load_missing(self, db):
        assert A.load_chart('不存在|x|y', db) is None

    def test_list_charts(self, db, demo_chart):
        A.save_chart({'name': '甲', 'birth': '1990-01-01', 'city': '北京'},
                     demo_chart, db)
        A.save_chart({'name': '乙', 'birth': '1991-02-02', 'city': '上海'},
                     demo_chart, db)
        rows = A.list_charts(db)
        assert len(rows) == 2


class TestForecasts:
    def test_save_and_read(self, db, demo_forecasts):
        key = '测试|1990-05-20|北京'
        for p, fc in demo_forecasts.items():
            A.save_forecast(key, p, '2026-09-02', fc, db)
        rows = A.forecasts_on(key, '2026-09-02', db)
        assert len(rows) == 5
        day = [r for r in rows if r['period'] == 'day'][0]
        assert day['overall'] == demo_forecasts['day']['scores']['overall']
        assert isinstance(day['domains'], dict)
        assert isinstance(day['domains']['事业'], int)  # 落库后域分拍平为 label→score
        assert isinstance(day['key_events'], list)
        assert len(day['key_events']) == 5

    def test_history_ascending(self, db, demo_forecasts):
        key = '测试|1990-05-20|北京'
        A.save_forecast(key, 'day', '2026-09-02', demo_forecasts['day'], db)
        A.save_forecast(key, 'day', '2026-09-01', demo_forecasts['day'], db)
        h = A.history(key, 'day', 30, db)
        assert [r['start_date'] for r in h] == ['2026-09-01', '2026-09-02']


class TestRatingCalibration:
    def test_rating_range(self, db):
        key = '测试|1990-05-20|北京'
        with pytest.raises(ValueError):
            A.save_rating(key, '2026-09-02', 0, db_path=db)
        with pytest.raises(ValueError):
            A.save_rating(key, '2026-09-02', 6, db_path=db)
        A.save_rating(key, '2026-09-02', 4, db_path=db)

    def test_calibration(self, db, demo_forecasts):
        key = '测试|1990-05-20|北京'
        A.save_forecast(key, 'day', '2026-09-02', demo_forecasts['day'], db)
        A.save_forecast(key, 'day', '2026-09-02', demo_forecasts['day'], db)
        A.save_rating(key, '2026-09-02', 4, db_path=db)
        cal = A.calibration(key, 30, db)
        assert cal['pairs'] == 1
        predicted = demo_forecasts['day']['scores']['overall']
        assert cal['mae'] == float(abs(predicted - 80))
        assert cal['bias'] == float(80 - predicted)
        r = cal['rows'][0]
        assert r['date'] == '2026-09-02'
        assert r['predicted'] == predicted
        assert r['actual'] == 80

    def test_calibration_empty(self, db):
        cal = A.calibration('不存在|x|y', 30, db)
        assert cal == {'pairs': 0, 'mae': None, 'bias': None, 'rows': []}


class TestProfileKeyNormalisation:
    def test_city_variants_converge(self):
        assert (A.profile_key('测试', '1990-05-20', '北京市')
                == A.profile_key('测试', '1990-05-20', '北京'))

    def test_unknown_city_kept_as_is(self):
        assert A.profile_key('甲', '1990-05-20', '不存在的城市甲') == \
            '甲|1990-05-20|不存在的城市甲'


class TestChartSummaryOnly:
    def test_save_without_full_chart(self, db):
        """sqlite 知识库目标只带星盘摘要，也得能落 charts 行。"""
        row = {'name': '测试', 'birth': '1990-05-20', 'city': '北京',
               'lat': 39.9042, 'lon': 116.4074,
               'sun_sign': '金牛座', 'moon_sign': '双鱼座', 'asc_sign': '天秤座'}
        assert A.save_chart(row, db_path=db) == '测试|1990-05-20|北京'
        got = A.load_chart('测试|1990-05-20|北京', db)
        assert got['sun_sign'] == '金牛座'
        assert got['chart'] == {}
        assert A.list_charts(db)[0]['asc_sign'] == '天秤座'


class TestMigration:
    def test_old_table_gains_missing_columns(self, tmp_path):
        """旧库少了列必须自动补上，否则读写直接抛 no such column。"""
        import sqlite3
        db = str(tmp_path / 'old.db')
        conn = sqlite3.connect(db)
        conn.execute('CREATE TABLE charts (profile_key TEXT PRIMARY KEY,'
                     ' name TEXT, birth TEXT)')
        conn.execute("INSERT INTO charts VALUES ('甲|1990-01-01|北京', '甲',"
                     " '1990-01-01')")
        conn.commit()
        conn.close()
        got = A.load_chart('甲|1990-01-01|北京', db)
        assert got['city'] is None and got['chart'] == {}
        A.save_chart({'name': '甲', 'birth': '1990-01-01', 'city': '北京',
                      'sun_sign': '金牛座'}, db_path=db)
        assert A.load_chart('甲|1990-01-01|北京', db)['sun_sign'] == '金牛座'
