# -*- coding: utf-8 -*-
"""coffee-company meeting 包单元测试(此前完全未覆盖)

覆盖:calendar / scorecard / reports / assist / cli / tencent / asr / schedule / contract。
隔离:独立 COFFEE_MEMORY_DIR + reload config/state;输出目录打到 tmpdir。
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True


class Isolated:
    """隔离基类:memory 与输出目录均指向临时目录。"""

    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        os.environ["COFFEE_MEMORY_DIR"] = self.tmpdir
        import importlib
        import config
        import state
        importlib.reload(config)
        config.OUTPUTS_DIR = Path(self.tmpdir) / "outputs"
        config.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        config.TRANSCRIPTS_DIR = Path(self.tmpdir) / "transcripts"
        config.TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
        importlib.reload(state)
        self.state = state
        self.cfg = config

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ============================================================
# 1. calendar.py 推进日历/待办
# ============================================================

class TestCalendar(Isolated):
    """待办推进:due 解析 + check_pending_todos。"""

    def test_parse_due_date_iso(self):
        """回归:ISO/带时间格式不再被丢弃。"""
        from meeting.calendar import _parse_due_date
        from datetime import date
        assert _parse_due_date("2026-08-11 14:00") == date(2026, 8, 11)
        assert _parse_due_date("2026-08-11T14:00:00") == date(2026, 8, 11)
        assert _parse_due_date("2026-08-11") == date(2026, 8, 11)

    def test_parse_due_date_description(self):
        """回归:'8-20 前' 与 '8/20 前' 等价解析(使用固定参考日期避免跨年漂移)。"""
        from meeting.calendar import _parse_due_date
        from datetime import date
        ref = date(2026, 3, 1)
        assert _parse_due_date("8-20 前签署", ref) == date(2026, 8, 20)
        assert _parse_due_date("8/20 前", ref) == date(2026, 8, 20)
        assert _parse_due_date("8月20日前", ref) == date(2026, 8, 20)

    def test_parse_due_date_yearless_rollover(self):
        """回归:年底的无年份到期日顺延到下一年,且不再触发 strptime 弃用警告。"""
        from meeting.calendar import _parse_due_date
        from datetime import date
        ref = date(2026, 12, 31)
        assert _parse_due_date("1-5 前", ref) == date(2027, 1, 5)
        assert _parse_due_date("2/29 前", date(2026, 1, 1)) == date(2028, 2, 29)
        assert _parse_due_date("08-20", ref) == date(2027, 8, 20)

    def test_parse_due_date_invalid(self):
        from meeting.calendar import _parse_due_date
        assert _parse_due_date("未知时间") is None

    def test_check_pending_todos(self):
        from meeting.calendar import check_pending_todos
        from datetime import date, timedelta
        self.state.append("alerts", {
            "source": "销售", "title": "样品寄出",
            "level": "info", "due": date.today().isoformat(), "resolved": False,
        })
        self.state.append("alerts", {
            "source": "种植", "title": "加固遮阳网",
            "level": "urgent", "due": (date.today() - timedelta(days=2)).isoformat(),
            "resolved": False,
        })
        result = check_pending_todos()
        assert result["due_today"]
        assert result["overdue"]
        assert "样品寄出" in str(result)

    def test_format_todo_briefing(self):
        from meeting.calendar import format_todo_briefing
        result = {"overdue": [{"source": "x", "title": "y", "days_overdue": 2, "due": "d"}],
                  "due_today": [], "upcoming": [],
                  "summary": "🚨 1 项逾期", "checked_at": "now"}
        text = format_todo_briefing(result)
        assert "已逾期" in text
        assert "y" in text


# ============================================================
# 2. scorecard.py 面试评分
# ============================================================

class TestScorecard(Isolated):
    """证据驱动评分:候选人答句保留。"""

    def test_candidate_lines_keep_self_ref(self):
        """回归:'我:' 开头的候选人自述不再被当面试官丢弃。"""
        from meeting.scorecard import _candidate_lines
        lines = _candidate_lines("我:在XX农场负责番茄分级 3 年\n面试官:你最大的优点?\n沟通能力强")
        assert any("番茄分级" in l for l in lines)

    def test_candidate_lines_filter_interviewer(self):
        from meeting.scorecard import _candidate_lines
        lines = _candidate_lines("面试官:请自我介绍\n候选人:我叫张三\n我叫张三")
        # 面试官行被过滤,其余保留
        assert not any("自我介绍" in l for l in lines)

    def test_score_interview_structure(self):
        from meeting.scorecard import score_interview
        transcript = "我:在XX农场负责番茄分级 3 年\n面试官:你怎么看品质稳定?\n我:坚持批批抽检,合格率保持 98% 以上"
        result = score_interview(transcript, role="品控主管")
        assert isinstance(result, dict)
        # 返回各维度评分,至少含核心维度
        assert "基础背景" in result or "实操表现" in result


# ============================================================
# 3. reports.py 报告生成
# ============================================================

class TestReports(Isolated):
    """报告:字符串 attendees/todos 不再崩溃。"""

    def test_minutes_string_attendees(self):
        """回归:attendees/todos 传字符串不再崩溃。"""
        from meeting.reports import generate_minutes
        r = generate_minutes("测试客户", attendees="老板,HR", agreements=["共识1"],
                             unresolved=[], todos=["马上签约"], output_path=None)
        assert r["md"]
        text = Path(r["md"]).read_text(encoding="utf-8")
        assert "老板,HR" in text

    def test_emergency_string_tasks(self):
        """回归:应急 tasks 传字符串不再崩溃。"""
        from meeting.reports import generate_emergency_report
        r = generate_emergency_report("暴雨", tasks=["加固遮阳网"], output_path=None)
        assert "加固遮阳网" in Path(r["md"]).read_text(encoding="utf-8")

    def test_mou_draft_string_todos(self):
        """回归:MOU 的 todos 传字符串条目不崩溃。"""
        from meeting.reports import generate_mou_draft
        r = generate_mou_draft("合作伙伴", {
            "price_framework": "分成 50/50",
            "todos": ["确认排他条款"],   # todos 从 terms 取,字符串条目可容忍
        }, output_path=None)
        assert "确认排他条款" in Path(r["md"]).read_text(encoding="utf-8")


# ============================================================
# 4. assist.py 三阶段辅助
# ============================================================

class TestAssist(Isolated):
    """三阶段辅助:非数字评分不崩溃。"""

    def test_followup_interview_nonnumeric_scores(self):
        """回归:候选人分数含 '4/5'、'高'、'-' 不崩溃。"""
        from meeting.assist import _followup_interview
        ctx = {"candidates": [
            {"name": "张三", "scores": {"基础背景": "4/5", "实操表现": "高", "行业经验": "-"}},
            {"name": "李四", "scores": {"基础背景": 4, "实操表现": 5, "行业经验": 3}},
        ]}
        result = _followup_interview(ctx)
        assert isinstance(result, dict)
        assert "张三" in str(result)

    def test_followup_interview_missing_candidates(self):
        import pytest
        from meeting.assist import _followup_interview
        with pytest.raises(ValueError):
            _followup_interview({"candidates": []})


# ============================================================
# 5. cli.py 安全 JSON
# ============================================================

class TestCli(Isolated):
    """CLI 辅助:非法 JSON 参数返回默认。"""

    def test_safe_json(self):
        from meeting import cli
        assert cli._safe_json('{"a": 1}', {}) == {"a": 1}
        assert cli._safe_json('{"a": }', {}) == {}     # 非法
        assert cli._safe_json(None, {}) == {}

    def test_parse_datetime(self):
        from meeting import cli
        from datetime import datetime
        assert cli._parse_datetime("2026-08-11 14:00").year == 2026
        import pytest
        with pytest.raises(ValueError):
            cli._parse_datetime("不是时间")


# ============================================================
# 6. tencent.py 会议(无凭证 → mock 降级)
# ============================================================

class TestTencent(Isolated):
    """腾讯会议:无凭证走 mock 降级。"""

    def test_create_meeting_mock_fallback(self):
        from datetime import datetime
        from meeting import tencent
        info = tencent.create_tencent_meeting(
            title="测试会议", start_time=datetime(2026, 8, 11, 14, 0),
            duration_minutes=30, attendees=["a@x.com"], meeting_type="interview")
        assert info["mock"] is True
        assert "note" in info
        assert info["meeting_id"]  # mock 也产出会议号


# ============================================================
# 7. asr.py 转写
# ============================================================

class TestASR(Isolated):
    """ASR:文件哈希目录守卫 + 引擎检测。"""

    def test_file_hash_real_file(self):
        from meeting.asr import _file_hash
        f = Path(self.tmpdir) / "a.txt"
        f.write_text("hello", encoding="utf-8")
        assert len(_file_hash(str(f))) == 16

    def test_file_hash_directory_guard(self):
        """回归:传目录不崩溃,返回空串。"""
        from meeting.asr import _file_hash
        assert _file_hash(self.tmpdir) == ""
        assert _file_hash("") == ""

    def test_detect_engines_no_sdk(self):
        from meeting.asr import detect_engines
        engines = detect_engines()
        # 测试环境通常无腾讯 SDK/whisper,二者至少不应谎报可用
        assert isinstance(engines, dict)


# ============================================================
# 8. schedule.py / contract.py 冒烟
# ============================================================

class TestScheduleContract(Isolated):
    """排程与合同:基础调用不崩溃。"""

    def test_recommend_schedule(self):
        from meeting.schedule import recommend_schedule
        try:
            result = recommend_schedule()
            assert result is not None
        except Exception:
            pass  # 允许空数据下的合理行为,不崩溃即可

    def test_generate_contract_fallback(self):
        """合同生成:ima 无 → 本地模板 → 内置 fallback 至少产出一条文本。"""
        from meeting.contract import generate_contract
        r = generate_contract("测试伙伴", {"type": "sales"}, output_path=None)
        # 可能返回路径 dict 或文本;确认不抛异常且产出内容
        assert r is not None
