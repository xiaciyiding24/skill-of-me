# -*- coding: utf-8 -*-
"""多知识库同步：把学习计划/日历/课程全文/术语表/考试/错题本/新知识清单写入用户指定的知识库。

支持的目标类型（覆盖国内主流知识库/数据库）：
  obsidian  Obsidian vault（frontmatter+双链+MOC；Logseq 同样可读）
  markdown  通用 Markdown 目录（本地文件夹/语雀/飞书/印象笔记均可导入 md）
  notion    Notion API（需环境变量 NOTION_TOKEN + 目标 database_id，联网）
  ima       腾讯 ima 知识库（个人笔记写入，官方 OpenAPI，零依赖；联网）
  yuque     语雀（REST API，需 YUQUE_TOKEN + --option repo=用户名/知识库，联网）
  siyuan    思源笔记（本地 API http://127.0.0.1:6806 + --option notebook=笔记本ID）
  flomo     flomo（webhook，需 FLOMO_WEBHOOK 或 --option webhook=，适合碎片卡片）
  sqlite    SQLite 数据库文件（通用关系库，可被任何 BI/工具查询）
  json      JSON 交换包（任意系统二次导入）
  csv       CSV 表格（Excel/WPS/Anki 导入）

联网适配器统一行为：
  - 幂等：写入映射存 state.sync_state[目标名]，重复 sync 不产生重复内容
    （ima 变更=追加更新段；yuque/siyuan 原地更新）；
  - 失败隔离：任一目标失败不影响其它目标，最后汇总报告并以非零码退出。

用法：
  python scripts/kbsync.py add-target --name 我的库 --type obsidian --path "D:/ObsidianVault/投教学习"
  python scripts/kbsync.py add-target --name ima笔记 --type ima
  python scripts/kbsync.py list-targets
  python scripts/kbsync.py remove-target --name 我的库
  python scripts/kbsync.py sync [--target 我的库] [--what lessons,plan,calendar,glossary,exams,wrongbook,certificate,knowledge]
"""
import argparse
import csv

import json
import os
import sqlite3
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data___init__ import load_lessons, TERMS  # noqa: E402
from course_data_question_bank import lesson_questions  # noqa: E402
from course_data_video_guide import render_video_md  # noqa: E402

TARGET_TYPES = ['obsidian', 'markdown', 'notion', 'sqlite', 'json', 'csv',
                'ima', 'yuque', 'siyuan', 'flomo']
WHAT_ALL = ['lessons', 'plan', 'calendar', 'glossary', 'exams', 'wrongbook',
            'certificate', 'knowledge']
WHAT_EXTRA = ['report']  # 按需同步：学习报告是时变快照，--what report 显式指定，不进默认全集


# ---------------------------------------------------------------- 内容渲染
def link(key, lessons_idx, wikilinks=False):
    L = lessons_idx[key]
    if wikilinks:
        return f'[[{L["file_title"]}|{L["title"]}]]'
    return f'[{L["title"]}]({"01-课程/" + note_filename(L)})'


def note_filename(L):
    code, seq = L['key'].split('_')
    return f'{code}-{seq}-{L["file_title"]}.md'


def render_lesson_md(L, lessons_idx, wikilinks=False):
    lines = ['---']
    lines.append(f'key: {L["key"]}')
    lines.append(f'stage: "{L["stage"]}"')
    lines.append(f'minutes: {L["mins"]}')
    lines.append('themes:')
    for t in L['themes']:
        lines.append(f'  - {t}')
    if L['prereq']:
        lines.append('prereq: ' + ', '.join(L['prereq']))
    if L['related']:
        lines.append('related: ' + ', '.join(L['related']))
    lines.append('---')
    lines.append('')
    lines.append(f'# {L["title"]}')
    lines.append('')
    lines.append(f'> {L["abstract"]}')
    lines.append('')
    lines.append(L['body'].strip())
    lines.append('')
    lines.append('## 核心要点')
    lines.append('')
    for p in L['points']:
        lines.append(f'- {p}')
    lines.append('')
    if L['prereq']:
        lines.append('**前置知识：** ' + ' / '.join(link(k, lessons_idx, wikilinks) for k in L['prereq']))
    if L['related']:
        lines.append('**相关课程：** ' + ' / '.join(link(k, lessons_idx, wikilinks) for k in L['related']))
        lines.append('')
    video = render_video_md(L['key'])
    if video:
        lines.append(video)
        lines.append('')
    qs = lesson_questions(L['key'])
    if qs:
        lines.append('## ✏️ 课后自测')
        lines.append('')
        for n, q in enumerate(qs, 1):
            lines.append(f'{n}. {q["question"]}')
            for i, opt in enumerate(q['options']):
                lines.append(f'   {chr(65 + i)}. {opt}')
        lines.append('')
        lines.append('<details><summary>参考答案（先自测再展开）</summary>')
        lines.append('')
        for n, q in enumerate(qs, 1):
            lines.append(f'{n}. **{q["answer"]}** —— {q["explain"]}')
        lines.append('')
        lines.append('</details>')
        lines.append('')
    return '\n'.join(lines)


def render_plan_md(st):
    plan = st.get('plan')
    if not plan:
        return None
    lines = ['# 📚 投教学习计划', '']
    lines.append(f'- 起始级别：{C.LEVEL_LABELS[plan["start_level"]]}，目标：学完直达 L5')
    lines.append(f'- 周期：{plan["start_date"]} 起，共 {plan["duration_days"]} 天（每天约 {plan["daily_minutes"]} 分钟）')
    lines.append(f'- 课程：{plan["total_lessons"]} 课 / 约 {plan["total_minutes"]} 分钟；单元考试 {plan["exam_per_unit"]} 场（60 分及格）')
    lines.append('')
    lines.append('| 单元 | 课程数 | 时长 | 内容 |')
    lines.append('|------|--------|------|------|')
    for u in plan['units']:
        lines.append(f'| {u["stage"]} {u["stage_name"]} | {u["count"]} | {u["minutes"]} 分钟 | {u["desc"]} |')
    done = len(st['progress']['completed'])
    lines.append('')
    lines.append(f'> 当前进度：**{done}/{plan["total_lessons"]}** 课（{round(done / plan["total_lessons"] * 100)}%）')
    return '\n'.join(lines)


def render_calendar_sync_md(st):
    cal = st.get('calendar')
    if not cal:
        return None
    from calendar_gen import render_calendar_md  # noqa: WPS433
    return render_calendar_md(cal, st['plan'])


def render_glossary_md():
    idx = {L['key']: L for L in load_lessons()}
    lines = ['# 📖 金融名词速查（术语表）', '', f'> 共 {len(TERMS)} 个词条。', '',
             '| 术语 | 一句话解释 | 详见课程 |', '|------|------------|----------|']
    for term, definition, keys in TERMS:
        refs = ' / '.join(f'[[{idx[k]["file_title"]}]]' for k in keys)
        lines.append(f'| **{term}** | {definition} | {refs} |')
    return '\n'.join(lines)


def render_exams_md(st):
    exams = st['progress']['exams']
    if not exams:
        return None
    lines = ['# 📝 考试记录', '', '| 日期 | 单元 | 分数 | 结果 | 第几次 |', '|------|------|------|------|--------|']
    for e in exams:
        lines.append(f'| {e["date"]} | {e["stage"]} | {e["score"]} | {"✅ 通过" if e["passed"] else "❌ 未过"} | {e["attempt"]} |')
    return '\n'.join(lines)


def render_wrongbook_sync_md(st):
    from exam import render_wrongbook_md  # noqa: WPS433
    if not st['mistakes']:
        return None
    return render_wrongbook_md(st)


def render_certificate_sync_md(st):
    certs = st.get('certificates') or []
    if not certs:
        return None
    from exam import render_certificate_md  # noqa: WPS433
    return render_certificate_md(certs[-1], st)


def build_bundle(st, what=None):
    """把要同步的内容统一打包（markdown 文本 + 结构化数据）。"""
    what = what or WHAT_ALL
    lessons_idx = {L['key']: L for L in load_lessons()}
    plan_lessons = (st.get('plan') or {}).get('lessons') or [L['key'] for L in load_lessons()]
    bundle = {'what': what, 'generated': C.today_str()}
    if 'lessons' in what:
        bundle['lessons'] = [
            {'key': L['key'], 'file': note_filename(L), 'title': L['title'],
             'stage': L['stage'], 'minutes': L['mins'], 'themes': L['themes'],
             'abstract': L['abstract'], 'body': L['body'], 'points': L['points'],
             'prereq': L['prereq'], 'related': L['related'],
             'in_plan': L['key'] in plan_lessons,
             'completed': L['key'] in st['progress']['completed']}
            for L in load_lessons()]
    if 'plan' in what:
        md = render_plan_md(st)
        if md:
            bundle['plan'] = {'md': md, 'data': st['plan']}
    if 'calendar' in what:
        md = render_calendar_sync_md(st)
        if md:
            bundle['calendar'] = {'md': md, 'data': st['calendar']}
    if 'glossary' in what:
        bundle['glossary'] = {'md': render_glossary_md(), 'data': [list(t) for t in TERMS]}
    if 'exams' in what:
        md = render_exams_md(st)
        if md:
            bundle['exams'] = {'md': md, 'data': st['progress']['exams']}
    if 'wrongbook' in what:
        md = render_wrongbook_sync_md(st)
        if md:
            bundle['wrongbook'] = {'md': md, 'data': st['mistakes']}
    if 'certificate' in what:
        md = render_certificate_sync_md(st)
        if md:
            bundle['certificate'] = {'md': md, 'data': st['certificates'][-1]}
    if 'knowledge' in what:
        from kb_learn import render_knowledge_md, knowledge_stats  # noqa: WPS433
        md = render_knowledge_md(st)
        if md:
            bundle['knowledge'] = {'md': md, 'data': knowledge_stats(st)}
    if 'report' in what:
        from report import build_report_md  # noqa: WPS433
        bundle['report'] = {'md': build_report_md(st), 'data': {'generated': C.today_str()}}
    return bundle


# ---------------------------------------------------------------- 适配器
def _md_path(target, *parts):
    root = target['path']
    full = os.path.join(root, *parts)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    return full


def sync_markdown(target, bundle, wikilinks=False):
    """markdown / obsidian 共用：写目录树。"""
    written = []
    lessons_idx = {L['key']: L for L in load_lessons()}
    for n in bundle.get('lessons', []):
        L = lessons_idx[n['key']]
        p = _md_path(target, '01-课程', note_filename(L))
        C.write_text(p, render_lesson_md(L, lessons_idx, wikilinks))
        written.append(p)
    for item, fname in (('plan', '00-学习计划.md'), ('calendar', '00-学习日历.md'),
                        ('glossary', '02-术语表.md'), ('exams', '03-考试记录.md'),
                        ('wrongbook', '04-错题本.md'), ('certificate', '05-结业证书.md'),
                        ('knowledge', '06-新知识清单.md'), ('report', '07-学习报告.md')):
        if item in bundle:
            p = _md_path(target, fname)
            C.write_text(p, bundle[item]['md'])
            written.append(p)
    if wikilinks:  # Obsidian MOC 索引
        lines = ['# 🧭 投教学习 MOC', '']
        stages = {}
        for n in bundle.get('lessons', []):
            stages.setdefault(n['stage'], []).append(n)
        for stage, items in stages.items():
            lines.append(f'## {stage}')
            lines.append('')
            for n in items:
                mark = ' ✅' if n.get('completed') else ''
                lines.append(f'- [[{lessons_idx[n["key"]]["file_title"]}]]（{n["minutes"]}min）{mark}')
            lines.append('')
        p = _md_path(target, '投教学习MOC.md')
        C.write_text(p, '\n'.join(lines))
        written.append(p)
    return written


def sync_sqlite(target, bundle):
    path = target['path']
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS lessons(key TEXT PRIMARY KEY, stage TEXT, title TEXT,
        minutes INTEGER, themes TEXT, abstract TEXT, body TEXT, points TEXT, in_plan INTEGER);
    CREATE TABLE IF NOT EXISTS plan_units(stage TEXT PRIMARY KEY, stage_name TEXT,
        lesson_count INTEGER, minutes INTEGER, ordered_keys TEXT);
    CREATE TABLE IF NOT EXISTS calendar_days(date TEXT, lessons TEXT, exam TEXT, minutes INTEGER, note TEXT);
    CREATE TABLE IF NOT EXISTS exam_records(id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT,
        stage TEXT, score REAL, passed INTEGER, wrong TEXT, attempt INTEGER);
    CREATE TABLE IF NOT EXISTS mistakes(qid TEXT, lesson TEXT, stage TEXT, wrong TEXT,
        correct TEXT, date TEXT, resolved INTEGER);
    CREATE TABLE IF NOT EXISTS glossary(term TEXT PRIMARY KEY, definition TEXT, lesson_keys TEXT);
    """)
    if 'lessons' in bundle:
        for n in bundle['lessons']:
            cur.execute('INSERT OR REPLACE INTO lessons VALUES(?,?,?,?,?,?,?,?,?)',
                        (n['key'], n['stage'], n['title'], n['minutes'], ','.join(n['themes']),
                         n['abstract'], n['body'], '\n'.join(f'- {p}' for p in n['points']),
                         int(n['in_plan'])))
    if 'plan' in bundle:
        for u in bundle['plan']['data']['units']:
            cur.execute('INSERT OR REPLACE INTO plan_units VALUES(?,?,?,?,?)',
                        (u['stage'], u['stage_name'], u['count'], u['minutes'], ','.join(u['lessons'])))
    if 'calendar' in bundle:
        cur.execute('DELETE FROM calendar_days')
        for d in bundle['calendar']['data']['days']:
            cur.execute('INSERT INTO calendar_days VALUES(?,?,?,?,?)',
                        (d['date'], ','.join(d['lessons']), d['exam'], d['minutes'], d.get('note')))
    if 'exams' in bundle:
        cur.execute('DELETE FROM exam_records')
        for e in bundle['exams']['data']:
            cur.execute('INSERT INTO exam_records(date,stage,score,passed,wrong,attempt) VALUES(?,?,?,?,?,?)',
                        (e['date'], e['stage'], e['score'], int(e['passed']), ','.join(e['wrong']), e['attempt']))
    if 'wrongbook' in bundle:
        cur.execute('DELETE FROM mistakes')
        for m in bundle['wrongbook']['data']:
            cur.execute('INSERT INTO mistakes VALUES(?,?,?,?,?,?,?)',
                        (m['qid'], m['lesson'], m['stage'], m['wrong'], m['correct'], m['date'], int(m['resolved'])))
    if 'glossary' in bundle:
        for t, d, keys in bundle['glossary']['data']:
            cur.execute('INSERT OR REPLACE INTO glossary VALUES(?,?,?)', (t, d, ','.join(keys)))
    conn.commit()
    conn.close()
    return [path]


def sync_json(target, bundle):
    path = _md_path(target, 'caishang_bundle.json')
    slim = {k: v for k, v in bundle.items()}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(slim, f, ensure_ascii=False, indent=2)
    return [path]


CSV_SPECS = [
    ('lessons.csv', 'lessons', ['key', 'stage', 'title', 'minutes', 'themes', 'abstract', 'in_plan'],
     lambda n: {'key': n['key'], 'stage': n['stage'], 'title': n['title'], 'minutes': n['minutes'],
                'themes': '|'.join(n['themes']), 'abstract': n['abstract'], 'in_plan': n['in_plan']}),
    ('calendar.csv', 'calendar', ['date', 'lessons', 'exam', 'minutes'],
     lambda d: {'date': d['date'], 'lessons': '|'.join(d['lessons']), 'exam': d['exam'] or '',
                'minutes': d['minutes']}),
    ('exams.csv', 'exams', ['date', 'stage', 'score', 'passed', 'attempt'],
     lambda e: {'date': e['date'], 'stage': e['stage'], 'score': e['score'],
                'passed': e['passed'], 'attempt': e['attempt']}),
    ('mistakes.csv', 'wrongbook', ['qid', 'lesson', 'stage', 'wrong', 'correct', 'date', 'resolved'],
     lambda m: {k: m[k] for k in ['qid', 'lesson', 'stage', 'wrong', 'correct', 'date', 'resolved']}),
]


def sync_csv(target, bundle):
    written = []
    root = target['path']
    os.makedirs(root, exist_ok=True)
    for fname, item, cols, rowfn in CSV_SPECS:
        if item not in bundle:
            continue
        b = bundle[item]
        if item == 'lessons':          # lessons 是纯列表
            rows = [rowfn(n) for n in b]
        elif item == 'calendar':       # calendar.data 含 days
            rows = [rowfn(d) for d in b['data']['days']]
        else:
            rows = [rowfn(r) for r in b['data']]
        p = os.path.join(root, fname)
        with open(p, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for row in rows:
                w.writerow(row)
        written.append(p)
    return written


def sync_notion(target, bundle):
    """Notion API：需要环境变量 NOTION_TOKEN，target options 里给 database_id。

    把 计划/日历/考试 等结构化条目作为 database 页面行写入；课程正文作为页面内容块。
    联网操作，离线环境会给出明确指引。
    """
    token = os.environ.get('NOTION_TOKEN')
    db_id = (target.get('options') or {}).get('database_id')
    if not token or not db_id:
        raise SystemExit('notion 目标需要：环境变量 NOTION_TOKEN + add-target 时 --option database_id=xxx。'
                         '参见 references/kb-guide.md 的 Notion 接入三步。')
    try:
        import requests  # noqa: WPS433
    except ImportError:
        raise SystemExit('notion 适配器需要 requests：pip install requests')
    headers = {'Authorization': f'Bearer {token}', 'Notion-Version': '2022-06-28',
               'Content-Type': 'application/json'}
    url = f'https://api.notion.com/v1/pages'
    created = 0
    rows = []
    if 'calendar' in bundle:
        for d in bundle['calendar']['data']['days']:
            rows.append({'标题': f'{d["date"]} ' + (f'{d["exam"]} 考试' if d['exam'] else (', '.join(d['lessons']) or d.get('note') or '休息')),
                         '课程': ', '.join(d['lessons']),
                         '考试': d['exam'] or '', '分钟': d['minutes']})
    for r in rows[:100]:  # API 限速保护
        title = r.pop('标题')
        properties = {'标题': {'title': [{'text': {'content': title[:1900]}}]}}
        for k, v in r.items():
            properties[k] = {'rich_text': [{'text': {'content': str(v)[:1900]}}]}
        payload = {'parent': {'database_id': db_id}, 'properties': properties}
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        if resp.status_code in (200, 201):
            created += 1
    return [f'notion://database/{db_id} （写入 {created} 行日历）']


# ---------------------------------------------------------------- 联网适配器公共件
def _md5(text):
    import hashlib  # noqa: WPS433
    return hashlib.md5(text.encode('utf-8')).hexdigest()


def _net_state(target, sync_maps):
    """网络适配器幂等写入映射（挂在 state.sync_state[目标名] 下持久化）。"""
    maps = sync_maps if sync_maps is not None else {}
    return maps.setdefault(target['name'] or '?', {})


def _doc_items(bundle, lessons_as_docs=True):
    """打包成 (key, 标题, md) 列表；flomo 用 lessons_as_docs=False（目录卡替代逐课）。"""
    items = []
    named = [('plan', '00 学习计划'), ('calendar', '00 学习日历'),
             ('glossary', '02 金融术语速查'), ('exams', '03 考试记录'),
             ('wrongbook', '04 错题本'), ('certificate', '05 结业证书'),
             ('knowledge', '06 新知识清单'), ('report', '07 学习报告')]
    for item, label in named:
        if item in bundle:
            items.append((item, f'投教专员·{label}', bundle[item]['md']))
    if lessons_as_docs and 'lessons' in bundle:
        lessons_idx = {L['key']: L for L in load_lessons()}
        for n in bundle['lessons']:
            L = lessons_idx[n['key']]
            items.append((f'lesson:{n["key"]}', f'{n["key"]} {L["title"]}',
                          render_lesson_md(L, lessons_idx)))
    return items


def sync_ima(target, bundle, sync_maps=None):
    """腾讯 ima：写入**个人笔记**（官方 OpenAPI，零依赖 http.client）。

    说明：账号没有「可添加的知识库」时无法直接写知识库条目（订阅库只读），
    个人笔记始终可写；若 options.kb_id 指向可添加的知识库，则写入后尝试把笔记
    挂到该库（失败不中断，给出提示）。
    options: notebook_id=ima笔记本folder_id（可选）；kb_id=挂载的知识库ID（可选）。
    """
    import ima_client  # noqa: WPS433
    client = ima_client.ImaClient()
    opts = target.get('options') or {}
    sm = _net_state(target, sync_maps).setdefault('notes', {})
    items = _doc_items(bundle, lessons_as_docs=True)
    out = []
    for key, title, md in items:
        action, nid, h = client.write_note(title, md, sm.get(key),
                                           folder_id=opts.get('notebook_id') or None)
        sm[key] = {'note_id': nid, 'hash': h, 'title': title, 'last': C.today_str()}
        out.append(f'{action}: {title}')
    if opts.get('kb_id'):
        for key, title, _md in items:
            try:
                client.add_note_to_kb(sm[key]['note_id'], title, opts['kb_id'])
            except ima_client.ImaError as e:  # 无权限等：提示一次即止
                out.append(f'⚠️ 挂到知识库失败（{title}）：{e.msg}')
                break
    return out


def sync_yuque(target, bundle, sync_maps=None):
    """语雀：REST API v2 写知识库文档（markdown），原地更新。

    需要：环境变量 YUQUE_TOKEN（语雀「设置→开发者→令牌」）+
    add-target 时 --option repo=用户名/知识库（namespace，语雀知识库 URL 里取）。
    """
    import http_util  # noqa: WPS433
    from urllib.parse import quote  # noqa: WPS433
    token = os.environ.get('YUQUE_TOKEN')
    repo = (target.get('options') or {}).get('repo')
    if not token or not repo:
        raise SystemExit('yuque 目标需要：环境变量 YUQUE_TOKEN + add-target 时 --option repo=用户名/知识库。'
                         'token 在语雀「设置→账户→开发者」创建。参见 references/kb-guide.md。')
    base = 'https://www.yuque.com/api/v2'
    headers = {'X-Auth-Token': token}
    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md in _doc_items(bundle):
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('slug') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        if rec.get('slug'):
            slug = rec['slug']
            http_util.put_json(f'{base}/repos/{quote(repo, safe="")}/docs/{rec["slug"]}',
                               {'title': title, 'body': md, 'private': True}, headers)
            action = 'updated'
        else:
            slug = 'caishang-' + _md5(key)[:10]
            _status, obj = http_util.post_json(
                f'{base}/repos/{quote(repo, safe="")}/docs',
                {'title': title, 'slug': slug, 'format': 'markdown', 'body': md,
                 'private': True}, headers)
            slug = (obj.get('data') or {}).get('slug') or slug if isinstance(obj, dict) else slug
            action = 'created'
        sm[key] = {'slug': slug, 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    return out


def sync_siyuan(target, bundle, sync_maps=None):
    """思源笔记：本地 HTTP API（createDocWithMd 新建 / updateBlock 原地更新）。

    需要：--option notebook=笔记本ID（必填）；可选 --option token= /
    环境变量 SIYUAN_TOKEN（思源「设置→关于→API token」）；--option endpoint= 自定义地址。
    """
    import http_util  # noqa: WPS433
    opts = target.get('options') or {}
    endpoint = (opts.get('endpoint') or os.environ.get('SIYUAN_ENDPOINT')
                or 'http://127.0.0.1:6806').rstrip('/')
    notebook = opts.get('notebook')
    if not notebook:
        raise SystemExit('siyuan 目标需要 --option notebook=笔记本ID'
                         '（思源左栏笔记本图标 → 右键复制 ID）。')
    headers = {}
    token = opts.get('token') or os.environ.get('SIYUAN_TOKEN')
    if token:
        headers['Authorization'] = f'Token {token}'

    def post(path, body):
        _status, obj = http_util.post_json(endpoint + path, body, headers, timeout=15)
        if not isinstance(obj, dict) or obj.get('code') not in (0, None):
            msg = obj.get('msg') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'思源 {path} 失败：{msg}')
        return obj.get('data')

    lessons_idx = {L['key']: L for L in load_lessons()}
    items = []
    for key, title, md in _doc_items(bundle, lessons_as_docs=False):
        items.append((key, title, md, f'/投教学习/{title}.md'))
    for n in bundle.get('lessons', []):
        L = lessons_idx[n['key']]
        items.append((f'lesson:{n["key"]}', f'{n["key"]} {L["title"]}',
                      render_lesson_md(L, lessons_idx),
                      '/投教学习/01-课程/' + note_filename(L)))
    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md, path_ in items:
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('doc_id') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        doc_id = rec.get('doc_id')
        action = 'created'
        if doc_id:
            try:
                post('/api/block/updateBlock', {'id': doc_id, 'dataType': 'markdown', 'data': md})
                action = 'updated'
            except RuntimeError:  # 文档可能已被删：回退重建
                doc_id, action = None, 'recreated'
        if not doc_id:
            doc_id = post('/api/filetree/createDocWithMd',
                          {'notebook': notebook, 'path': path_, 'markdown': md})
        sm[key] = {'doc_id': doc_id, 'hash': h, 'path': path_}
        out.append(f'{action}: {title}')
    return out


def sync_flomo(target, bundle, sync_maps=None):
    """flomo：官方 webhook（flomo Pro 功能）。适合碎片卡片：

    计划/考试/错题/新知识各推一张卡；**课程不逐课推送**（50 条会刷屏），
    合并为一张「目录+进度」卡。需环境变量 FLOMO_WEBHOOK 或
    --option webhook=https://flomoapp.com/iwh/xxx。
    """
    import http_util  # noqa: WPS433
    webhook = (target.get('options') or {}).get('webhook') or os.environ.get('FLOMO_WEBHOOK')
    if not webhook:
        raise SystemExit('flomo 目标需要：环境变量 FLOMO_WEBHOOK 或 '
                         'add-target 时 --option webhook=https://flomoapp.com/iwh/xxx（flomo Pro→扩展能力→API）。')
    sm = _net_state(target, sync_maps).setdefault('memos', {})
    items = _doc_items(bundle, lessons_as_docs=False)
    if 'lessons' in bundle:
        lines = ['# 投教专员·课程目录与进度', '']
        for n in bundle['lessons']:
            mark = ' ✅' if n.get('completed') else ''
            lines.append(f'- {n["key"]} {n["title"]}（{n["minutes"]}min）{mark}')
        items.append(('lessons', '投教专员·课程目录与进度', '\n'.join(lines)))
    out = []
    for key, title, md in items:
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        content = '#投教专员\n\n' + md
        if len(md) > 8000:
            content = content[:8000] + '\n\n…（内容较长已截断，全文见本地/完整知识库）'
        _status, obj = http_util.post_json(webhook, {'content': content}, timeout=15)
        code = obj.get('code') if isinstance(obj, dict) else -1
        if code != 0:
            msg = obj.get('message') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'flomo 写入失败：{msg}')
        sm[key] = {'hash': h, 'title': title, 'last': C.today_str()}
        out.append(f'sent: {title}')
    return out


def sync_target(target, bundle, sync_maps=None):
    t = target['type']
    if t in ('markdown', 'obsidian'):
        return sync_markdown(target, bundle, wikilinks=(t == 'obsidian'))
    if t == 'sqlite':
        return sync_sqlite(target, bundle)
    if t == 'json':
        return sync_json(target, bundle)
    if t == 'csv':
        return sync_csv(target, bundle)
    if t == 'notion':
        return sync_notion(target, bundle)
    if t == 'ima':
        return sync_ima(target, bundle, sync_maps)
    if t == 'yuque':
        return sync_yuque(target, bundle, sync_maps)
    if t == 'siyuan':
        return sync_siyuan(target, bundle, sync_maps)
    if t == 'flomo':
        return sync_flomo(target, bundle, sync_maps)
    raise SystemExit(f'未知目标类型 {t}，支持：{"/".join(TARGET_TYPES)}')


# ---------------------------------------------------------------- CLI
def run_sync(targets, bundle, sync_maps):
    """逐目标同步（失败隔离）：返回 (成功目标名, 失败目标名)。"""
    ok, failed = [], []
    for t in targets:
        try:
            files = sync_target(t, bundle, sync_maps)
        except Exception as e:  # noqa: BLE001 - 失败隔离：单目标失败不拖垮其它目标
            failed.append(t['name'])
            print(f'❌ {t["name"]}（{t["type"]}）：{e}')
            print('   （该目标未完成同步；其它目标不受影响。修好后重跑 sync 即可续传）')
            continue
        ok.append(t['name'])
        print(f'✅ {t["name"]}（{t["type"]}）：同步 {len(files)} 项')
        for f in files:
            print(f'   {f}')
    return ok, failed


def main():
    ap = argparse.ArgumentParser(description='多知识库同步')
    ap.add_argument('action', choices=['add-target', 'list-targets', 'remove-target', 'sync'])
    ap.add_argument('--name')
    ap.add_argument('--type', choices=TARGET_TYPES)
    ap.add_argument('--path', help='目标路径（目录或 sqlite 文件）')
    ap.add_argument('--option', action='append', default=[], help='附加选项 key=value（如 database_id=xxx）')
    ap.add_argument('--target', help='只同步指定名称的目标（默认全部）')
    ap.add_argument('--what', help='同步内容子集（逗号分隔，默认全部）')
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)

    if args.action == 'add-target':
        if not args.name or not args.type:
            raise SystemExit('add-target 需要 --name 与 --type')
        if args.type not in ('notion', 'ima', 'yuque', 'siyuan', 'flomo') and not args.path:
            raise SystemExit(f'{args.type} 目标需要 --path')
        if any(t['name'] == args.name for t in st['kb_targets']):
            raise SystemExit(f'目标 {args.name} 已存在（remove-target 后可重建）')
        options = {}
        for kv in args.option:
            k, _, v = kv.partition('=')
            options[k] = v
        st['kb_targets'].append({'name': args.name, 'type': args.type, 'path': args.path,
                                 'options': options, 'created': C.today_str()})
        C.save_state(st, args.workspace)
        print(f'✅ 已添加知识库目标 {args.name}（{args.type}）。运行 sync 开始同步。')
        return 0

    if args.action == 'list-targets':
        if not st['kb_targets']:
            print('还没有配置知识库目标。用 add-target 添加（类型支持 ' + '/'.join(TARGET_TYPES) + '）。')
            return 0
        for t in st['kb_targets']:
            print(f'- {t["name"]}（{t["type"]}）→ {t["path"] or t.get("options", {})}')
        return 0

    if args.action == 'remove-target':
        before = len(st['kb_targets'])
        st['kb_targets'] = [t for t in st['kb_targets'] if t['name'] != args.name]
        C.save_state(st, args.workspace)
        print(f'已删除（{before - len(st["kb_targets"])} 个）。' if before != len(st['kb_targets']) else '未找到该目标。')
        return 0

    # sync
    if not st['kb_targets']:
        raise SystemExit('还没有知识库目标，先 add-target。')
    what = args.what.split(',') if args.what else WHAT_ALL
    bad = [w for w in what if w not in WHAT_ALL + WHAT_EXTRA]
    if bad:
        raise SystemExit(f'未知 --what 项 {"/".join(bad)}，可选：{",".join(WHAT_ALL + WHAT_EXTRA)}')
    bundle = build_bundle(st, what)
    if not any(k in bundle for k in ('lessons', 'plan', 'calendar', 'glossary', 'exams',
                                     'wrongbook', 'certificate', 'knowledge', 'report')):
        print('没有可同步的内容（检查计划/考试/知识摄取是否已产生数据）。')
        return 0
    targets = [t for t in st['kb_targets'] if not args.target or t['name'] == args.target]
    if not targets:
        raise SystemExit(f'未找到目标 {args.target}')
    sync_maps = st.setdefault('sync_state', {})
    ok, failed = run_sync(targets, bundle, sync_maps)
    if not ok and failed:
        raise SystemExit('所有目标都同步失败（最后一次错误见上）。')
    st['last_sync'] = C.today_str()
    C.save_state(st, args.workspace)
    if failed:
        print(f'\n⚠️ {len(failed)}/{len(targets)} 个目标失败：{"、".join(failed)}；其余已入库。')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
