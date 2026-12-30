# -*- coding: utf-8 -*-
"""caishang-tutor 公共模块：路径、状态读写、课程查询、日期工具。

状态文件 workspace/state.json 是唯一事实源（用户画像/计划/日历/进度/考试/错题/同步目标）。
所有脚本共享本模块，保证字段一致。
"""
import json
import os
import sys
from datetime import date, datetime, timedelta

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(SCRIPTS_DIR)
DEFAULT_WORKSPACE = os.path.join(SKILL_ROOT, 'workspace')

sys.path.insert(0, SCRIPTS_DIR)
from course_data___init__ import load_lessons, lesson_index, STAGES, STAGE_CODE  # noqa: E402

STATE_VERSION = 1
REVIEW_OFFSETS = [1, 2, 4, 7, 15]  # 艾宾浩斯复习间隔（天）
EXAM_PASS = 60.0   # 及格线（百分制）
EXAM_GOOD = 80.0   # 优秀线

LEVEL_LABELS = {
    1: 'L1 投资者权益启蒙', 2: 'L2 工具与披露认知', 3: 'L3 权益与维权实践',
    4: 'L4 家庭财务与养老进阶', 5: 'L5 防非与权益保护',
}


def ensure_utf8_stdout():
    """Windows 控制台中文输出兜底（幂等，可被多模块反复调用）。"""
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8')
    except Exception:  # noqa: BLE001 - stdout 不可重配时静默降级
        pass


def workspace_dir(user_path=None):
    ws = user_path or DEFAULT_WORKSPACE
    os.makedirs(ws, exist_ok=True)
    return ws


def state_path(ws):
    return os.path.join(ws, 'state.json')


def new_state():
    return {
        'version': STATE_VERSION,
        'profile': None,
        'plan': None,
        'calendar': None,
        'progress': {
            'completed': {},          # key -> {date, minutes}
            'reviews_done': {},       # "key@offset" -> date
            'exams': [],              # [{stage, score, passed, date, wrong[], attempt}]
            'streak': {'current': 0, 'best': 0, 'last_date': None},
        },
        'mistakes': [],               # [{qid, lesson, stage, wrong, correct, date, resolved, attempts}]
        'exam_active': None,          # 进行中的试卷 {stage, qids, generated}
        'kb_targets': [],
        'last_sync': None,
        'kb_knowledge': {},           # ima 等知识库摄取的新知识 {item_id: rec}（kb_learn.py 维护）
        'sync_state': {},             # 网络适配器幂等写入映射 {target_name: {...}}（ima/yuque/...）
    }


def load_state(ws=None):
    ws = workspace_dir(ws)
    path = state_path(ws)
    if not os.path.exists(path):
        return new_state()
    try:
        with open(path, encoding='utf-8') as f:
            st = json.load(f)
    except (json.JSONDecodeError, ValueError) as e:
        raise SystemExit(f'state.json 解析失败（{e}）。请修复或删除 {path} 后重新开始。')
    if not isinstance(st, dict):
        raise SystemExit(f'state.json 结构异常（应为 JSON 对象）。请检查 {path}。')
    base = new_state()
    for k, v in base.items():
        st.setdefault(k, v)
    return st


def save_state(st, ws=None):
    ws = workspace_dir(ws)
    p = state_path(ws)
    tmp = p + '.tmp'  # 原子写入：中断不留半截 state
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def today_str():
    return date.today().isoformat()


def parse_date(s):
    if isinstance(s, date):
        return s
    if isinstance(s, datetime):
        return s.date()
    return datetime.strptime(s, '%Y-%m-%d').date()


def fmt_date(d):
    return d.isoformat() if isinstance(d, date) else str(d)


def add_days(s, n):
    return fmt_date(parse_date(s) + timedelta(days=n))


def diff_days(a, b):
    return (parse_date(a) - parse_date(b)).days


def get_lesson(key):
    idx = lesson_index()
    if key not in idx:
        raise KeyError(f'未知课程 key: {key}')
    return idx[key]


def stages_from(start_level):
    """起始级到 L5 的 stage 代码列表。"""
    return [code for code, _, _ in STAGES if code >= f'L{int(start_level)}']


def planned_lesson_keys(start_level):
    """计划内课程（按五阶顺序）。"""
    want = set(stages_from(start_level))
    return [L['key'] for L in load_lessons() if L['key'].split('_')[0].upper() in want]


def completed_count(st):
    return len(st['progress']['completed'])


def planned_total(st):
    if not st.get('plan'):
        return 0
    return len(st['plan'].get('lessons', []))


def unit_exam_passed(st, stage):
    """某单元是否已有一次及格记录。"""
    return any(e['stage'] == stage and e['passed'] for e in st['progress']['exams'])


def all_units_passed(st):
    if not st.get('plan'):
        return False
    units = st['plan'].get('units') or []
    return bool(units) and all(unit_exam_passed(st, u['stage']) for u in units)


def update_streak(st, day_str=None):
    """打卡后更新连续学习天数。"""
    day = day_str or today_str()
    s = st['progress']['streak']
    if s.get('last_date') == day:
        return s
    if s.get('last_date') and diff_days(day, s['last_date']) == 1:
        s['current'] = s.get('current', 0) + 1
    else:
        s['current'] = 1
    s['best'] = max(s.get('best', 0), s['current'])
    s['last_date'] = day
    return s


def effective_streak(st, day_str=None):
    """截至 day 的有效连续天数：打卡后中断超过 1 天即视为归零（展示口径）。

    存储的 streak.current 只在下一次打卡时才重置，直接展示会在中断期虚报。
    """
    s = st['progress']['streak']
    day = day_str or today_str()
    last = s.get('last_date')
    if not last or s.get('current', 0) <= 0:
        return 0
    gap = diff_days(day, last)
    if gap in (0, 1):
        return s.get('current', 0)
    return 0


def due_reviews(st, day_str=None, lessons_completed_override=None):
    """截至 day 应做未做的复习：[(key, offset, due_date)]。"""
    day = day_str or today_str()
    completed = lessons_completed_override if lessons_completed_override is not None else st['progress']['completed']
    out = []
    for key, rec in completed.items():
        for off in REVIEW_OFFSETS:
            mark = f'{key}@{off}'
            if mark in st['progress']['reviews_done']:
                continue
            due = add_days(rec['date'], off)
            if parse_date(due) <= parse_date(day):
                out.append((key, off, due))
    out.sort(key=lambda x: (x[2], x[0]))
    return out


def calendar_day(st, day_str):
    for d in (st.get('calendar') or {}).get('days', []):
        if d['date'] == day_str:
            return d
    return None


def write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'  # 原子写入：中断不留半截文件
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text if text.endswith('\n') else text + '\n')
    os.replace(tmp, path)
    return path
