# -*- coding: utf-8 -*-
"""幕僚府 · 案头：跨模块总览、接旨分诊与复命格式化。

会议、日程、交办、待跟进各有一套台账，真正压死秘书的是"分别都记了、
临到早上还得挨个翻"。案头只做编排，不新建事实来源：

- desk_brief  把今天要面对的事汇成一页，模块缺席就如实进 data_gaps；
- desk_intake 把一句交办拆成接旨单：类型/对象/期限/体例/待补/风险；
- desk_report 把结果收成固定四段复命，正文不带人设腔。
"""
import re
from datetime import date, datetime, timedelta

from scripts import config, store

_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
           "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_int(text):
    text = str(text or "").strip()
    if text.isdigit():
        return int(text)
    if text in _CN_NUM:
        return _CN_NUM[text]
    if text.startswith("十") and len(text) <= 3:
        return 10 + _CN_NUM.get(text[1:], 0)
    return None


def _items(value):
    """把 str / list / None 收敛成列表，保留对象行不丢字段。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _row_text(item, *keys):
    if isinstance(item, dict):
        for key in keys:
            text = str(item.get(key) or "").strip()
            if text:
                return text
        return ""
    return str(item or "").strip()


def _source_text(item):
    if isinstance(item, dict):
        base = _row_text(item, "source", "text")
        detail = _row_text(item, "detail")
        if base and detail and detail != base:
            return "%s（%s）" % (base, detail)
        return base or detail
    return str(item or "").strip()


# ------------------------------------------------------------------ 期限与篇幅

_ABS_DATE = re.compile(r"(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*日?")
_MD_DATE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_REL_DAY = re.compile(r"(大后天|后天|明天|今天)")
_WEEK_DAY = re.compile(r"(本|这|下)?\s*(?:周|星期)([一二三四五六日天])")
_DAYS_WITHIN = re.compile(r"(\d+|[一二三四五六七八九十两]{1,3})\s*[天日]内")
_COLON_CLOCK = re.compile(r"(\d{1,2})[:：](\d{2})")
_CLOCK = re.compile(r"(上午|下午|晚上|中午)?\s*(\d{1,2}|[一二三四五六七八九十]{1,2})\s*[点时](半|\d{1,2}分)?")
_WEEKDAY_INDEX = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}


def _parse_deadline(raw, today):
    """从一句话里认截止时间；认不出就返回 confidence=none，不猜。"""
    text = str(raw or "").strip()
    out = {"raw": None, "date": None, "time": None, "confidence": "none"}
    if not text:
        return out
    day = None
    m = _ABS_DATE.search(text)
    if m:
        try:
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            day = None
        if day:
            out["raw"] = m.group(0)
    if day is None:
        m = _MD_DATE.search(text)
        if m:
            month, dom = int(m.group(1)), int(m.group(2))
            try:
                day = date(today.year, month, dom)
                if day < today - timedelta(days=30):  # 说"1月5日"多半指明年
                    day = date(today.year + 1, month, dom)
            except ValueError:
                day = None
            if day:
                out["raw"] = m.group(0)
    if day is None:
        m = _WEEK_DAY.search(text)
        if m:
            rel, wd = m.group(1), m.group(2)
            monday = today - timedelta(days=today.weekday())
            offset = _WEEKDAY_INDEX[wd]
            if rel == "下":
                day = monday + timedelta(days=7 + offset)
            elif rel in ("本", "这"):
                day = monday + timedelta(days=offset)
            else:
                day = monday + timedelta(days=offset)
                if day < today:
                    day += timedelta(days=7)
            out["raw"] = m.group(0).strip()
    if day is None:
        m = _REL_DAY.search(text)
        if m:
            day = today + timedelta(days={"今天": 0, "明天": 1, "后天": 2, "大后天": 3}[m.group(1)])
            out["raw"] = m.group(1)
    if day is None:
        m = _DAYS_WITHIN.search(text)
        if m:
            num = _cn_int(m.group(1))
            if num:
                day = today + timedelta(days=num)
                out["raw"] = m.group(0)
    if day is None and ("月底" in text or "月末" in text):
        nxt = date(today.year + (1 if today.month == 12 else 0),
                   (today.month % 12) + 1, 1)
        day = nxt - timedelta(days=1)
        out["raw"] = "月底"
    m = _COLON_CLOCK.search(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        if 0 <= hour < 24 and 0 <= minute < 60:
            out["time"] = "%02d:%02d" % (hour, minute)
    if out["time"] is None:
        m = _CLOCK.search(text)
        if m:
            hour = _cn_int(m.group(2))
            if hour is not None and 0 <= hour <= 24:
                period = m.group(1)
                if period in ("下午", "晚上") and hour < 12:
                    hour += 12
                if period == "中午" and hour < 11:
                    hour += 12
                tail = m.group(3) or ""
                minute = 30 if tail == "半" else (int(tail.rstrip("分")) if tail.rstrip("分").isdigit() else 0)
                if hour < 24 and minute < 60:
                    out["time"] = "%02d:%02d" % (hour, minute)
    if day is not None:
        out["date"] = day.isoformat()
        out["confidence"] = "high" if _ABS_DATE.search(text) else "medium"
    return out


_LEN_RE = re.compile(r"(\d+|[一二三四五六七八九十两]{1,3})\s*(字|页|分钟|min)", re.I)


def _parse_length(raw):
    text = str(raw or "").strip()
    if not text:
        return None
    if "半小时" in text:
        return {"raw": "半小时", "value": 30, "unit": "分钟"}
    m = _LEN_RE.search(text)
    if not m:
        return None
    value = _cn_int(m.group(1))
    if not value:
        return None
    unit = m.group(2).lower()
    return {"raw": m.group(0), "value": value, "unit": unit}


# ------------------------------------------------------------------ 文稿分诊

_DOC_TYPES = [
    ("会议纪要", ("纪要", "会议记录", "会议摘要")),
    ("党建文稿", ("党建", "党课", "三会一课", "组织生活", "主题教育", "党委会")),
    ("讲话稿", ("讲话稿", "发言稿", "致辞", "主持词", "讲话")),
    ("PPT", ("ppt", "演示文稿", "幻灯片", "路演材料")),
    ("请示", ("请示", "报批", "审批")),
    ("通知", ("通知", "公告", "通告", "通报", "告知书")),
    ("函", ("复函", "函件", "致函", "回函", "商请函")),
    ("分析报告", ("分析报告", "调研报告", "研判报告", "研究报告", "专项报告")),
    ("报告", ("报告", "汇报材料", "总结", "情况说明")),
    ("邮件", ("邮件", "回信", "回邮", "发信")),
    ("制度办法", ("制度", "办法", "细则", "管理规定", "实施方案")),
]

_TYPE_META = {
    "会议纪要": ("meeting-minutes.md", ["meeting_extract", "meeting_draft_minutes", "meeting_export"],
               "按会议实况，决议与行动项不可省"),
    "党建文稿": ("party-building.md", ["deck_compose", "deck_proofread"], "按议程与讲话时长定"),
    "讲话稿": ("official-writing.md", ["deck_compose", "deck_speaking_time", "deck_proofread"], "8–10分钟"),
    "PPT": ("ppt-craft.md", ["deck_outline", "deck_pptx", "deck_speaking_time"], "10–15页"),
    "请示": ("official-writing.md", ["deck_compose", "deck_proofread"], "一页为宜"),
    "通知": ("official-writing.md", ["deck_compose", "deck_proofread"], "300–500字"),
    "函": ("official-writing.md", ["deck_compose", "deck_proofread"], "300字以内"),
    "分析报告": ("analysis-reports.md", ["deck_compose", "deck_chart", "deck_proofread"], "2000字以上+图表"),
    "报告": ("analysis-reports.md", ["deck_compose", "deck_proofread"], "1500–3000字"),
    "邮件": ("email-etiquette.md", ["mail_send"], "200字以内"),
    "制度办法": ("official-writing.md", ["deck_compose", "deck_proofread"], "按条款完整，不压篇幅"),
    "其他": ("checklist-universal.md", ["deck_compose", "deck_proofread"], "先定用途再定篇幅"),
}

_AUDIENCE_WORDS = ("集团领导", "公司领导", "上级单位", "上级", "领导", "董事会",
                   "监管机构", "客户", "甲方", "供应商", "媒体", "股东",
                   "全体员工", "全员", "各部门", "部门", "同事", "下属", "团队", "集团")

_OCCASION_WORDS = ("评审会", "汇报会", "专题会", "座谈会", "培训", "检查", "调研",
                   "年会", "庆典", "接待", "面试", "开标", "答辩", "会议")

_FACT_HINTS = {
    "通知": [("事由", "这次通知要办什么事、为什么办？", ("事由", "关于", "为了", "召开", "举办", "开展", "因")),
             ("时间", "什么时间？给到日，最好到点。", ("时间", "上午", "下午", "点", "明天", "今天", "周", "月", "日")),
             ("地点", "地点在哪？线上还是线下？", ("地点", "会议室", "线上", "腾讯会议", "zoom", "现场")),
             ("对象", "发给谁、谁必须到？", ("对象", "参会", "出席", "人员", "全员", "各部门", "同事", "代表")),
             ("要求", "需要对方准备、回复或携带什么？", ("要求", "请", "须", "需", "准备", "回复", "反馈", "携带", "落实"))],
    "请示": [("事项", "请示什么？", ("请示", "申请", "报批", "审批")),
             ("理由", "为什么现在必须办？依据是什么？", ("因", "由于", "依据", "根据", "必要")),
             ("方案", "拟怎么办？有没有备选？", ("拟", "方案", "建议", "办法")),
             ("预算", "涉及多少金额与资源？", ("预算", "金额", "万元", "费用", "元")),
             ("时限", "希望何时批复？", ("前", "批复", "月", "日"))],
    "报告": [("背景", "为什么现在报？", ("背景", "原因", "根据", "按照", "近期", "目前")),
             ("数据", "关键数据有哪些、出处是哪？", ("数据", "指标", "同比", "环比", "完成", "金额", "人数", "%")),
             ("结论", "要对方知道或同意什么？", ("结论", "判断", "认为", "同意", "拟")),
             ("建议", "下一步怎么办？", ("建议", "下一步", "拟", "方案"))],
    "会议纪要": [("基本信息", "时间、地点、主持人与参会人是谁？", ("时间", "地点", "主持", "参会", "出席")),
                 ("议题", "讨论了哪几项？", ("议题", "讨论", "研究", "听取")),
                 ("决议", "定了什么？", ("决议", "决定", "同意", "原则通过")),
                 ("行动项", "谁、做什么、何时完成？", ("行动项", "负责", "牵头", "完成时限", "落实"))],
    "讲话稿": [("场合", "什么会、什么环节？", ("会议", "大会", "座谈", "培训", "仪式", "论坛", "年会")),
               ("听众", "谁在场、想听什么？", ("听众", "同志", "员工", "干部", "代表", "大家")),
               ("时长", "讲几分钟？", ("分钟", "时长", "讲话", "发言")),
               ("主题", "核心观点一句话是什么？", ("主题", "围绕", "关于", "重点讲"))],
    "PPT": [("场景", "向谁汇报、用于什么决策？", ("汇报", "评审", "路演", "培训", "决策", "会议")),
            ("结论", "希望对方记住哪三点？", ("结论", "重点", "三点", "核心", "建议")),
            ("页数", "多少页或讲多久？", ("页", "分钟")),
            ("素材", "已有哪些数据和图表？", ("数据", "素材", "图表", "已有"))],
    "邮件": [("收件人", "主送谁、抄送谁？", ("收件人", "发给", "致", "抄送", "给")),
             ("目的", "要对方做什么？", ("请", "希望", "需要", "申请", "确认")),
             ("时限", "何时回复？", ("前", "回复", "截止", "月", "日", "周")),
             ("附件", "需要带什么附件？", ("附件", "随附", "附上"))],
    "党建文稿": [("主题", "哪次学习或活动？", ("主题", "学习", "教育", "活动", "党课")),
                 ("依据", "上级文件与本单位安排是什么？", ("文件", "精神", "通知", "部署", "要求")),
                 ("议程", "分几个环节、谁主持谁发言？", ("议程", "环节", "主持", "发言")),
                 ("参加人", "哪些党员/干部参加？", ("参加", "党员", "干部", "全体"))],
    "分析报告": [("问题", "要回答什么决策问题？", ("问题", "决策", "研判", "分析")),
                 ("数据", "哪些数据、口径与时间范围？", ("数据", "口径", "同比", "环比", "范围", "%")),
                 ("结论", "先行结论是什么？", ("结论", "判断", "认为", "建议")),
                 ("读者", "谁看、看到什么颗粒度？", ("读者", "领导", "董事会", "部门", "汇报"))],
    "制度办法": [("适用范围", "管谁、管什么？", ("适用", "全体", "部门", "人员")),
                 ("依据", "上位制度与法规是什么？", ("依据", "根据", "上级", "法规", "文件")),
                 ("关键条款", "审批、责任、罚则怎么定？", ("审批", "责任", "罚则", "流程", "权限")),
                 ("生效", "何时执行、谁解释？", ("生效", "施行", "执行", "解释"))],
    "函": [("对象", "致谁的函？", ("致", "给", "贵", "对方")),
           ("事由", "为何发函？", ("关于", "事由", "因")),
           ("诉求", "希望对方做什么？", ("请", "希望", "商请", "协助", "确认")),
           ("时限", "何时回复？", ("前", "回复", "月", "日"))],
    "其他": [("用途", "这份材料给谁、做什么决策？", ("给", "用于", "汇报", "决策", "发布")),
             ("期限", "何时要？", ("前", "月", "日", "周", "明天")),
             ("体例", "有无模板、字数或格式要求？", ("模板", "字数", "页", "分钟", "格式"))],
}

_GLOBAL_RISKS = [
    "工具只出骨架、检查项与提示，事实、数据和最终签发由您确认",
    "定稿前过一遍 references/checklist-universal.md，别把“像公文”当“能发文”",
]

_TYPE_RISKS = {
    "通知": ["对外发布前走本单位 OA 与领导签批；时间、地点、参会人三处最易出错"],
    "请示": ["请示只报一个事项；涉及资金与编制的，先与财务/人事核对口径"],
    "报告": ["结论先行的前提是数据说清楚出处；没有来源的数字宁可不写"],
    "会议纪要": ["纪要不是速记：只写形成的决议与行动项，未定的事写“待研究”"],
    "讲话稿": ["引用上级讲话与数据必须核对原文，不凭印象转述"],
    "PPT": ["对外材料先脱敏；客户名、项目名、金额需确认可否披露"],
    "邮件": ["收件人、抄送、密送逐个人工核对；敏感内容先小范围审阅"],
    "党建文稿": ["党建口径以本单位党委最新文件为准，不自行发明提法"],
    "分析报告": ["区分事实、推断与建议；推断必须标明假设"],
    "制度办法": ["涉权利义务的条款需法务/合规复核，不能只求文顺"],
    "函": ["函件往来留痕；承诺性表述须先取得授权"],
}


def _infer_type(text):
    low = str(text or "").lower()
    for label, words in _DOC_TYPES:
        if any(w in low for w in words):
            return label
    return "其他"


def _infer_audience(text):
    m = re.search(r"给([\u4e00-\u9fa5A-Za-z]{2,10}?)(?:发|写|做|报|呈|准备)", text or "")
    if m:
        return m.group(1)
    for word in _AUDIENCE_WORDS:
        if word in (text or ""):
            return word
    return None


def _infer_occasion(text):
    for word in _OCCASION_WORDS:
        if word in (text or ""):
            return word
    return None


def _missing_facts(text, label):
    hints = _FACT_HINTS.get(label) or _FACT_HINTS["其他"]
    out = []
    for field, question, words in hints:
        if not any(w in (text or "") for w in words):
            out.append({"field": field, "question": question})
    return out


class SecretaryDesk(object):
    """案头。依赖全部可注入，便于测试与替换数据源。"""

    def __init__(self, meetings=None, scheduler=None, work=None, journal=None):
        self._meetings = meetings
        self._scheduler = scheduler
        self._work = work
        self._journal = journal

    def _module(self, name):
        if getattr(self, name) is not None:
            return getattr(self, name)
        if name == "_meetings":
            from scripts.meeting_manager import MeetingManager
            self._meetings = MeetingManager()
        elif name == "_scheduler":
            from scripts.task_scheduler import TaskScheduler
            self._scheduler = TaskScheduler()
        elif name == "_work":
            from scripts.work_analyzer import WorkAnalyzer
            self._work = WorkAnalyzer()
        elif name == "_journal":
            from scripts.work_journal import WorkJournal
            self._journal = WorkJournal()
        return getattr(self, name)

    @staticmethod
    def _call(module_name, fn, gaps, **kwargs):
        try:
            result = fn(**kwargs)
        except Exception as exc:  # 一个模块坏了不能拖垮整张案头
            gaps.append({"module": module_name, "reason": config.redact(exc)})
            return None
        if not isinstance(result, dict) or result.get("ok") is False:
            reason = result.get("reason") if isinstance(result, dict) else "返回格式异常"
            gaps.append({"module": module_name, "reason": str(reason or "未说明原因")})
            return None
        return result

    def desk_brief(self, now=None, limit=8):
        """今日案头：会议、到点日程、交办逾期、待跟进事项一页汇总。"""
        try:
            limit = max(1, int(float(limit)))
        except (TypeError, ValueError):
            limit = 8
        now_dt = None
        if now not in (None, ""):
            try:
                from scripts.task_scheduler import TaskScheduler
                now_dt = TaskScheduler._to_dt(now)
            except Exception:
                now_dt = None
        now_dt = now_dt or store.now()
        target = now_dt.date()
        gaps = []
        meetings_today = []
        schedule_due, schedule_overdue = [], []
        work_overdue, work_open_count, work_no_due = [], 0, 0
        journal_due, journal_overdue, journal_open_count = [], [], 0

        meeting_mod = self._module("_meetings")
        listed = self._call("meeting", meeting_mod.list_meetings,
                            gaps, scope="all", limit=1000)
        if listed:
            for m in listed.get("meetings") or []:
                start = str(m.get("start_at") or "")
                if store.parse_date(start) != target or m.get("status") == "cancelled":
                    continue
                item = {"id": m.get("id"), "topic": m.get("topic"), "start_at": start,
                        "room": m.get("room"), "organizer": m.get("organizer"),
                        "has_minutes": bool(m.get("has_minutes")),
                        "action_summary": m.get("action_summary")}
                meetings_today.append(item)
        meetings_today.sort(key=lambda x: x.get("start_at") or "")

        sched_mod = self._module("_scheduler")
        due = self._call("schedule", sched_mod.due_tasks, gaps,
                         now=now_dt.isoformat(timespec="seconds"))
        if due:
            for t in due.get("tasks") or []:
                row = {"task_id": t.get("task_id"), "name": t.get("name"),
                       "priority": t.get("priority"), "due_at": t.get("due_at"),
                       "overdue_minutes": t.get("overdue_minutes")}
                (schedule_overdue if (t.get("overdue_minutes") or 0) > 0
                 else schedule_due).append(row)

        work_mod = self._module("_work")
        tracking = self._call("work", work_mod.track, gaps, status="open", limit=500)
        if tracking:
            work_open_count = int(tracking.get("count") or 0)
            work_no_due = int(tracking.get("no_due") or 0)
            for t in tracking.get("tasks") or []:
                if t.get("overdue"):
                    work_overdue.append({"id": t.get("id"), "task": t.get("task"),
                                         "assignee": t.get("assignee"), "due": t.get("due"),
                                         "days_overdue": t.get("days_overdue"),
                                         "progress": t.get("progress")})

        journal_mod = self._module("_journal")
        open_items = self._call("journal", journal_mod.open_items, gaps, status="open")
        if open_items:
            journal_open_count = int(open_items.get("count") or 0)
            for it in open_items.get("items") or []:
                due_date = store.parse_date(it.get("due"))
                row = {"item_id": it.get("item_id"), "text": it.get("text"),
                       "owner": it.get("owner"), "due": it.get("due")}
                if due_date and due_date < target:
                    journal_overdue.append(row)
                elif due_date == target:
                    journal_due.append(row)

        actions = []
        for t in schedule_overdue:
            actions.append({"score": 300 + int(t["overdue_minutes"]), "kind": "日程逾期",
                            "text": "%s（已逾期 %d 分钟）" % (t["name"], t["overdue_minutes"]),
                            "ref": t.get("task_id")})
        for t in work_overdue:
            actions.append({"score": 280 + int(t.get("days_overdue") or 0) * 5, "kind": "交办逾期",
                            "text": "%s（%s，逾期 %s 天）" % (t.get("task"), t.get("assignee") or "未指派",
                                                         t.get("days_overdue") or 0),
                            "ref": t.get("id")})
        for it in journal_overdue:
            actions.append({"score": 260, "kind": "承诺逾期",
                            "text": "%s（%s）" % (it.get("text"), it.get("due") or "无期限"),
                            "ref": it.get("item_id")})
        for t in schedule_due:
            actions.append({"score": 200, "kind": "日程到点",
                            "text": "%s（%s）" % (t["name"], t.get("due_at")),
                            "ref": t.get("task_id")})
        for it in journal_due:
            actions.append({"score": 180, "kind": "今日待跟进",
                            "text": it.get("text"), "ref": it.get("item_id")})
        for m in meetings_today:
            if not m.get("has_minutes") and m.get("start_at", "")[:10] == target.isoformat():
                actions.append({"score": 160, "kind": "会议待办",
                                "text": "%s（%s，缺纪要）" % (m.get("topic"), m.get("start_at")),
                                "ref": m.get("id")})
            else:
                actions.append({"score": 150, "kind": "今日会议",
                                "text": "%s（%s）" % (m.get("topic"), m.get("start_at")),
                                "ref": m.get("id")})
        actions.sort(key=lambda x: -x["score"])
        top_actions = [dict(rank=i, **a) for i, a in enumerate(actions[:limit], 1)]

        counts = {"meetings_today": len(meetings_today),
                  "schedule_due": len(schedule_due),
                  "schedule_overdue": len(schedule_overdue),
                  "work_overdue": len(work_overdue),
                  "journal_due": len(journal_due),
                  "journal_overdue": len(journal_overdue)}
        urgent = counts["schedule_overdue"] + counts["work_overdue"] + counts["journal_overdue"]
        headline = "今日 %d 场会、%d 件事到点" % (counts["meetings_today"],
                                              counts["schedule_due"] + counts["journal_due"])
        if urgent:
            headline += "；%d 件已逾期" % urgent
        return {"ok": True, "date": target.isoformat(),
                "generated_at": now_dt.isoformat(timespec="seconds"),
                "headline": headline,
                "sections": {
                    "meetings_today": meetings_today,
                    "schedule": {"due": schedule_due[:limit], "overdue": schedule_overdue[:limit],
                                 "due_count": counts["schedule_due"],
                                 "overdue_count": counts["schedule_overdue"]},
                    "work": {"overdue": work_overdue[:limit], "open_count": work_open_count,
                             "no_due_count": work_no_due},
                    "journal": {"due_today": journal_due[:limit],
                                "overdue": journal_overdue[:limit],
                                "open_count": journal_open_count},
                },
                "top_actions": top_actions,
                "counts": counts,
                "data_gaps": gaps,
                "caveat": "只汇总本机已登记的数据；外部日历、口头交办与未录入的微信消息不在内。"}

    def desk_intake(self, text, audience=None, deadline=None, length=None, occasion=None):
        """接旨分诊：把一句交办拆成可执行的接旨单，缺什么先问清。"""
        body = str(text or "").strip()
        if not body:
            return {"ok": False, "reason": "缺少交办内容", "need": ["text"],
                    "manual_steps": ["把领导原话或任务要点贴进来，如：明天下午三点前给集团发个会议通知"]}
        today = store.now().date()
        label = _infer_type(body)
        ref, tools, default_length = _TYPE_META.get(label, _TYPE_META["其他"])
        audience = str(audience).strip() if audience not in (None, "") else _infer_audience(body)
        occasion = str(occasion).strip() if occasion not in (None, "") else _infer_occasion(body)
        dl = _parse_deadline(deadline if deadline not in (None, "") else body, today)
        ln = _parse_length(length if length not in (None, "") else body)
        missing = _missing_facts(body, label)
        questions = [m["question"] for m in missing]
        if dl["date"] is None:
            questions.insert(0, "什么时候要？给到日，最好到点。")
        questions = questions[:3]
        risks = list(_GLOBAL_RISKS) + list(_TYPE_RISKS.get(label, []))
        if any(w in body for w in ("处分", "问责", "人事", "辞退", "调岗", "薪酬", "举报")):
            risks.append("人事与纪律处理属高风险事项：只做文稿格式与程序提示，"
                         "须按本单位人事/纪检程序办理，不替您定性")
        if any(w in body for w in ("对外", "发布", "媒体", "公告", "客户")):
            risks.append("对外发布先脱敏并确认口径，必要时过法务/宣传部门")
        brief = "%s%s" % ("为%s" % audience if audience else "起草", label)
        details = []
        if occasion:
            details.append("场合：%s" % occasion)
        details.append("期限：%s" % (("%s %s" % (dl["raw"] or dl["date"], dl["time"] or "")).strip()
                                    if dl["date"] or dl["raw"] else "未定"))
        details.append("篇幅：%s" % (ln["raw"] if ln else "建议 %s" % default_length))
        return {"ok": True, "type": label, "brief": brief + "；" + "；".join(details),
                "audience": audience, "occasion": occasion,
                "deadline": dl,
                "length": ln or {"raw": None, "value": None, "unit": None,
                                 "suggestion": default_length},
                "suggested_tools": list(tools),
                "reference": "references/%s" % ref,
                "missing": [m["field"] for m in missing],
                "questions": questions,
                "risks": risks,
                "next_step": "先补齐 questions，再按 suggested_tools 出骨架；长文不盲写",
                "caveat": "类型与风险按关键词规则识别，可能误判；拿不准时先向用户复述确认。"}

    def desk_report(self, completed, sources=None, decisions=None, risks=None, title=None):
        """复命四段：已办 / 怎么来的 / 待您拍板 / 我瞅见的风险。"""
        done = []
        for item in _items(completed):
            text = _row_text(item, "item", "text", "what")
            if isinstance(item, dict):
                path = _row_text(item, "path", "file")
                note = _row_text(item, "note", "detail")
                if not text and not path:
                    continue
                line = text or "见文件"
                if path:
                    line += "（%s）" % path
                if note:
                    line += "——%s" % note
                done.append(line)
            elif text:
                done.append(text)
        if not done:
            return {"ok": False, "reason": "没有可呈报的已办事项", "need": ["completed"],
                    "manual_steps": ['示例：completed=["通知正文已成稿", {"item": "报价表", "path": "D:/out/报价表.xlsx"}]']}
        omitted_done = max(0, len(done) - 20)
        done = done[:20]
        warnings = []
        src = [_source_text(s) for s in _items(sources)]
        src = [s for s in src if s]
        if not src:
            warnings.append("sources 为空：复命里没法说明数据从哪来，建议补上来源与工具")
        todo = [_row_text(d, "decision", "text", "item") for d in _items(decisions)]
        todo = [d for d in todo if d]
        extra = todo[3:]
        todo = todo[:3]
        risk_list = [_row_text(r, "risk", "text", "item") for r in _items(risks)]
        risk_list = [r for r in risk_list if r]
        if omitted_done:
            warnings.append("已办事项超过 20 条，只列前 20 条")
        lines = []
        if title and str(title).strip():
            lines += ["# %s" % str(title).strip(), ""]
        lines.append("【已办】")
        lines += ["- %s" % x for x in done]
        if omitted_done:
            lines.append("- 另有 %d 项已办未列出，可分批呈报" % omitted_done)
        lines.append("")
        lines.append("【怎么来的】")
        lines += ["- %s" % x for x in src] or ["- 未注明来源"]
        lines.append("")
        lines.append("【待您拍板】")
        if todo:
            lines += ["%d. %s" % (i, x) for i, x in enumerate(todo, 1)]
            if extra:
                lines.append("（另有 %d 条未列入，建议分批拍板）" % len(extra))
        else:
            lines.append("暂无")
        lines.append("")
        lines.append("【我瞅见的风险】")
        lines += ["- %s" % x for x in risk_list] or ["- 暂无"]
        return {"ok": True, "text": "\n".join(lines), "sections": {
            "completed": done, "sources": src, "decisions": todo,
            "risks": risk_list or ["暂无"]},
            "extra_decisions": extra, "omitted_completed": omitted_done,
            "warnings": warnings,
            "note": "四段复命只组织已给内容，不补写事实；风险写“暂无”不等于没有风险。"}


# 本模块无 I/O 写盘、无网络、无日志：案头只编排既有台账，失败走 data_gaps。
# 关键行为靠 tests/test_secretary_desk.py 覆盖：模块缺席不拖垮、期限不猜、复命不补写。
# LOGGING_AND_COMMENTS_DECISIONS: 不加运行日志——工具返回即审计面（data_gaps/warnings）；
# 注释只保留“为什么”（如 quantize 类陷阱、期末最后一天），删除解释“做什么”的注释。
