# -*- coding: utf-8 -*-
"""从 ima 知识库/笔记学习新增投教知识，并挂接到课程体系。

分层原则：本地五阶 50 课是**权威教材**；从 ima 摄取的内容一律是「拓展资料」，
渲染时带来源标注，不与教材混淆。本模块对 ima **只读**，不修改用户任何已有
笔记/知识库；回写（含把新知识清单存回知识库）统一走 kbsync.py。

稳定性说明（实测口径）：订阅型知识库的 search_knowledge 命中不稳定（同一查询
时有时无）、get_knowledge_list 可能返回空 → discover 跨全部知识库聚合查询，
单个库/单次失败只告警不中断，候选可反复跑增量累积。

子命令：
  discover [--query 货币基金] [--all-kbs | --kb 名称或ID] [--notes] [--limit N]
  ingest   [--id ID | --all] [--limit N]
  list     [--status candidate|ingested|binary|archived|fetch_failed] [--all]
  show     --id ID
  link     --id ID --lesson l2_05|-   （'-' 清空人工关联）
  review   --id ID
  archive  --id ID    归档不再学
  quiz     --id ID     生成自测卡（术语挖空，先测后看答案）

条目记录（state.kb_knowledge[item_id]）：
  id=kb:{media_id}|note:{note_id}  source=ima_kb|ima_note  title  kb_id/kb_name
  media_type  note_id  query  discovered  status(candidate/ingested/binary/
  fetch_failed/archived)  ingested  terms[]  lessons[](课程key)  manual_lessons[]
  digest_md  excerpt  chars  reviews[日期]
"""
import argparse
import datetime
import os
import re
import sys

sys.dont_write_bytecode = True  # CLI 直跑也不产生 __pycache__（交付禁二进制）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import caishang_common as C  # noqa: E402
C.ensure_utf8_stdout()
from course_data___init__ import load_lessons  # noqa: E402
from course_data_glossary import TERMS  # noqa: E402

DEFAULT_QUERY = '投教'
FOLDER_MEDIA_TYPE = 99        # 知识库条目里的“文件夹”
MAX_TEXT_BYTES = 2_000_000    # 拉取原文上限
TOP_LINKS = 5                 # 每条资料最多自动关联课程数
LINK_MIN_SCORE = 2            # 自动关联最低分


# ---------------------------------------------------------------- 工具
def item_id(source, raw):
    return ('note:' + str(raw)) if source == 'ima_note' else ('kb:' + str(raw))


def today():
    return datetime.date.today().isoformat()


def strip_html(text):
    """粗粒度网页正文提取：去 script/style/标签、折叠空白（够摘要用）。"""
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', text)
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    text = re.sub(r'&nbsp;', ' ', text)
    return re.sub(r'\s{2,}', '\n', text).strip()


# ---------------------------------------------------------------- 分析
def analyze_text(text):
    """术语/课程匹配 + 摘要。返回 {'terms','lessons','digest_md','excerpt'}。

    课程得分：标题命中 +2、每个主题命中 +1、术语所属课程 +1/术语；
    得分 ≥ LINK_MIN_SCORE 才建立关联（防止泛泛命中挂错课）。
    """
    lessons = load_lessons()
    term_hits = [t for t, _d, _k in TERMS if t and t in text]
    term2lessons = {}
    for t, _d, keys in TERMS:
        for k in keys:
            term2lessons.setdefault(k, set()).add(t)

    scored = {}
    for L in lessons:
        s = 0
        short = L.get('file_title') or L['title']  # 短名匹配（title 是「X——Y」复合形式）
        if short in text:
            s += 2
        s += sum(1 for th in L['themes'] if th and th in text)
        s += sum(1 for t in term2lessons.get(L['key'], ()) if t in text)
        if s >= LINK_MIN_SCORE:
            scored[L['key']] = s
    linked = [k for k, _s in sorted(scored.items(), key=lambda x: (-x[1], x[0]))][:TOP_LINKS]

    paras = [p.strip() for p in re.split(r'\n+', text) if len(p.strip()) >= 20]
    if term_hits:
        def pscore(p):
            return sum(1 for t in set(term_hits) if t in p)
        best = sorted((p for p in paras if pscore(p) > 0),
                      key=lambda p: (-pscore(p), -len(p)))[:3]
        digest = '\n'.join(f'> {p[:160]}' for p in best)
    else:
        digest = f'> {text[:160]}' if text else ''
    return {'terms': term_hits, 'lessons': linked, 'digest_md': digest,
            'excerpt': text[:200]}


# ---------------------------------------------------------------- 发现
def discover(st, client, query=DEFAULT_QUERY, kb=None, all_kbs=True,
             notes=False, per_source=10):
    """搜索 ima 候选资料入 state（幂等去重），返回本次新增条目列表。"""
    known = st.setdefault('kb_knowledge', {})
    added = []

    kbs = []
    if all_kbs or kb:
        try:
            all_list = client.search_knowledge_base('')
        except Exception as e:  # noqa: BLE001 - 列表失败时仍可搜笔记
            print(f'⚠️ 知识库列表获取失败：{e}')
            all_list = []
        for it in all_list:
            if kb and kb not in (it.get('kb_name') or '') and kb != it.get('kb_id'):
                continue
            kbs.append(it)
    for it in kbs:
        kb_id, name = it.get('kb_id'), it.get('kb_name') or ''
        try:
            items = client.search_knowledge(kb_id, query, limit=per_source)
        except Exception as e:  # noqa: BLE001 - 单库失败不中断
            print(f'⚠️ 「{name}」搜索失败：{e}')
            continue
        for m in items:
            if m.get('media_type') == FOLDER_MEDIA_TYPE:
                continue
            iid = item_id('ima_kb', m.get('media_id'))
            if iid in known:
                continue
            # 平台权限（实测 220030）：订阅知识库的文件禁止经 OpenAPI 拉取原文，
            # 只能发现标题；个人笔记/个人知识库不受限。
            known[iid] = {'id': iid, 'source': 'ima_kb', 'title': m.get('title') or '(未命名)',
                          'kb_id': kb_id, 'kb_name': name, 'media_type': m.get('media_type'),
                          'restricted': '订阅' in (it.get('base_type') or ''),
                          'query': query, 'discovered': today(), 'status': 'candidate'}
            added.append(known[iid])

    if notes:
        try:
            found = client.search_note(query, by_content=True, limit=per_source)
        except Exception as e:  # noqa: BLE001
            print(f'⚠️ 笔记搜索失败：{e}')
            found = []
        for n in found:
            iid = item_id('ima_note', n.get('note_id'))
            if iid in known or not n.get('note_id'):
                continue
            known[iid] = {'id': iid, 'source': 'ima_note', 'title': n.get('title') or '(未命名)',
                          'note_id': str(n.get('note_id')), 'query': query,
                          'discovered': today(), 'status': 'candidate'}
            added.append(known[iid])
    return added


# ---------------------------------------------------------------- 摄取
def _media_text(client, rec):
    """知识库条目 → (text, kind)。kind: note/url/binary/failed。"""
    info = client.get_media_info(rec.get('media_id') or rec['id'].split(':', 1)[1])
    note_id = ((info.get('notebook_ext_info') or {}).get('notebook_id')
               or (None if info.get('media_type') != 11 else rec['id'].split(':', 1)[1]))
    if note_id:
        return client.get_doc_content(note_id), 'note'
    url_info = info.get('url_info') or {}
    url, headers = url_info.get('url'), url_info.get('headers')
    if not url:
        return '', 'binary'
    import http_util  # noqa: WPS433 局部导入避免无用依赖告警
    hdrs = {h.get('name', ''): h.get('value', '') for h in headers} if isinstance(headers, list) \
        else (headers or {})
    try:
        status, text = http_util.get_text(url, headers=hdrs, max_bytes=MAX_TEXT_BYTES)
    except OSError:
        return '', 'failed'
    if status != 200:
        return '', 'failed'
    ctype = (url_info.get('content_type') or info.get('content_type') or '')
    if 'html' in ctype or text[:200].lstrip().startswith('<'):
        text = strip_html(text)
    if not text.strip():
        return '', 'binary'
    return text, 'url'


def ingest(st, client, ids):
    """摄取指定条目：拉正文→分析→写回 state。返回 [(rec, kind, ok_msg)]。"""
    known = st.setdefault('kb_knowledge', {})
    results = []
    for iid in ids:
        rec = known.get(iid)
        if not rec:
            results.append((None, '', f'未知条目 {iid}'))
            continue
        try:
            if rec['source'] == 'ima_note':
                text, kind = client.get_doc_content(rec['note_id']), 'note'
            else:
                text, kind = _media_text(client, rec)
        except Exception as e:  # noqa: BLE001 - 单条失败不中断
            no_access = (getattr(e, 'code', None) == 220030
                         or '220030' in str(getattr(e, 'code', '')))
            if no_access:
                rec['status'] = 'no_access'
                results.append((rec, '', '订阅知识库内容平台限制拉取（220030）：请在 ima 客户端内学习，'
                                '或转存为个人笔记后再摄取'))
            else:
                rec['status'] = 'fetch_failed'
                results.append((rec, '', f'拉取失败：{e}'))
            continue
        if kind in ('binary', 'failed') or not text.strip():
            rec['status'] = 'binary' if kind == 'binary' else 'fetch_failed'
            results.append((rec, kind, '无法提取正文（请在 ima 客户端查看原文）'
                            if kind == 'binary' else '原文拉取失败，稍后重试'))
            continue
        ana = analyze_text(text)
        rec.update({'status': 'ingested', 'ingested': today(), 'terms': ana['terms'],
                    'lessons': ana['lessons'], 'digest_md': ana['digest_md'],
                    'excerpt': ana['excerpt'], 'chars': len(text)})
        results.append((rec, kind, f'{len(ana["terms"])} 术语，关联 {len(ana["lessons"])} 课'))
    return results


# ---------------------------------------------------------------- 渲染/统计
def item_line(rec):
    src = f'知识库「{rec["kb_name"]}」' if rec['source'] == 'ima_kb' else '个人笔记'
    extra = f'，{rec["chars"]} 字' if rec.get('chars') else ''
    rev = f'，已复习 {len(rec["reviews"])} 次' if rec.get('reviews') else ''
    return f'- 《{rec["title"]}》（{src}，摄取 {rec.get("ingested", "—")}{extra}{rev}）'


def render_knowledge_md(st):
    """新知识清单（kbsync 的 knowledge 内容项）。无条目返回 None。"""
    known = st.get('kb_knowledge') or {}
    items = [r for r in known.values() if r.get('status') in ('ingested', 'binary')]
    if not items:
        return None
    idx = {L['key']: L for L in load_lessons()}
    ingested = [r for r in items if r['status'] == 'ingested']
    reviewed = sum(1 for r in items if r.get('reviews'))
    lines = ['# 📥 ima 新知识清单（拓展资料）', '',
             f'> 共 **{len(items)}** 条（可读正文 {len(ingested)}，已复习 {reviewed}）。'
             '本地五阶 50 课为权威教材，以下均为 ima 知识库/笔记摄取的拓展资料。', '']

    by_lesson = {}
    unlinked = []
    for r in sorted(items, key=lambda x: x.get('ingested') or ''):
        keys = effective_lessons(r)
        if keys:
            for k in keys:
                by_lesson.setdefault(k, []).append(r)
        else:
            unlinked.append(r)
    if by_lesson:
        lines.append('## 按课程关联')
        lines.append('')
        for k in sorted(by_lesson):
            title = idx[k]['title'] if k in idx else k
            lines.append(f'### {k} {title}')
            lines.append('')
            for r in by_lesson[k]:
                lines.append(item_line(r))
                if r.get('digest_md'):
                    lines.append('')
                    lines.append(r['digest_md'])
                if r.get('terms'):
                    lines.append('')
                    lines.append('  命中术语：' + '、'.join(r['terms'][:8]))
                lines.append('')
    if unlinked:
        lines.append('## 尚未关联课程')
        lines.append('')
        for r in unlinked:
            lines.append(item_line(r))
            if r.get('digest_md'):
                lines.append('')
                lines.append(r['digest_md'])
            lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def render_quiz_md(rec, max_q=5):
    """自测卡：从摘要/摘录句子里把命中术语挖空。无题返回 None。"""
    text = '\n'.join([(rec.get('excerpt') or ''),
                      (rec.get('digest_md') or '').replace('> ', '')])
    sents = [s.strip() for s in re.split(r'[。！？；\n]+', text) if len(s.strip()) >= 10]
    seen, qs = set(), []
    for t in (rec.get('terms') or []):
        for s in sents:
            if t in s and s not in seen:
                seen.add(s)
                qs.append((s.replace(t, '____', 1), t))
                break
        if len(qs) >= max_q:
            break
    if not qs:
        return None
    lines = [f'# ✍️ 自测卡：《{rec["title"]}》', '',
             f'> 挖空处填金融名词（共 {len(qs)} 题），先自测再看答案。', '']
    for i, (q, _a) in enumerate(qs, 1):
        lines.append(f'{i}. {q}')
    lines += ['', '<details><summary>参考答案（先自测再展开）</summary>', '']
    for i, (_q, a) in enumerate(qs, 1):
        lines.append(f'{i}. **{a}**')
    lines += ['', '</details>']
    return '\n'.join(lines) + '\n'


def supplements_for_lessons(st, lesson_keys, per_lesson=2):
    """每日简报用：返回 [(lesson_key, rec)]，按课程匹配的已摄取条目。"""
    out = []
    for k in lesson_keys:
        matched = [r for r in (st.get('kb_knowledge') or {}).values()
                   if r.get('status') == 'ingested' and k in effective_lessons(r)]
        matched.sort(key=lambda r: (-(len(r.get('reviews') or [])), r.get('ingested') or ''))
        for r in matched[:per_lesson]:
            out.append((k, r))
    return out


def knowledge_stats(st):
    known = st.get('kb_knowledge') or {}
    return {
        'total': len(known),
        'candidates': sum(1 for r in known.values() if r.get('status') == 'candidate'),
        'ingested': sum(1 for r in known.values() if r.get('status') == 'ingested'),
        'binary': sum(1 for r in known.values() if r.get('status') == 'binary'),
        'no_access': sum(1 for r in known.values() if r.get('status') == 'no_access'),
        'reviewed': sum(1 for r in known.values() if r.get('reviews')),
    }


# ---------------------------------------------------------------- CLI
def _client():
    import ima_client  # noqa: WPS433
    return ima_client.ImaClient()


def _require_ids(st, args):
    known = st.setdefault('kb_knowledge', {})
    if args.id:
        return [args.id], known
    skip_restricted = not getattr(args, 'include_restricted', False)
    pool = [r for r in known.values()
            if r.get('status') == 'candidate'
            and not (skip_restricted and r.get('restricted'))]
    pool.sort(key=lambda r: (bool(r.get('restricted')), r.get('discovered') or ''))
    return [r['id'] for r in pool][:args.limit], known


def main():
    ap = argparse.ArgumentParser(description='从 ima 知识库学习新投教知识')
    ap.add_argument('action', choices=['discover', 'ingest', 'list', 'show',
                                       'link', 'review', 'archive', 'quiz'])
    ap.add_argument('--query', default=DEFAULT_QUERY)
    ap.add_argument('--kb', default=None, help='只搜指定知识库（名称或 ID）')
    ap.add_argument('--notes', action='store_true', help='同时搜个人笔记正文')
    ap.add_argument('--limit', type=int, default=10)
    ap.add_argument('--id', default=None)
    ap.add_argument('--all', action='store_true', help='ingest 全部候选（订阅库受限条目默认跳过）')
    ap.add_argument('--include-restricted', action='store_true',
                    help='包含订阅知识库条目（预期报 220030，仅用于明确尝试）')
    ap.add_argument('--lesson', default=None, help='link：课程 key，传 - 清空')
    ap.add_argument('--status', default=None)
    ap.add_argument('--workspace', default=None)
    args = ap.parse_args()

    st = C.load_state(args.workspace)
    known = st.setdefault('kb_knowledge', {})

    if args.action == 'discover':
        client = _client()
        added = discover(st, client, query=args.query, kb=args.kb,
                         all_kbs=not args.kb, notes=args.notes, per_source=args.limit)
        restricted = sum(1 for r in added if r.get('restricted'))
        print(f'🔍 「{args.query}」新增候选 {len(added)} 条（累计 {len(known)} 条）。用 ingest 摄取正文。')
        if restricted:
            print(f'⚠️ 其中 {restricted} 条来自订阅知识库：平台限制无法经 API 拉取正文'
                  '（220030），ingest 默认跳过；想学它们请转存为个人笔记。')
        for r in added[:20]:
            src = r.get('kb_name') or '个人笔记'
            flag = '⛔受限 ' if r.get('restricted') else ''
            print(f'- {r["id"]}  {flag}{r["title"]}（{src}）')
        if len(added) > 20:
            print(f'… 其余 {len(added) - 20} 条用 list 查看')

    elif args.action == 'ingest':
        ids, _ = _require_ids(st, args)
        if not ids:
            print('没有候选条目。先 discover。')
            return 0
        results = ingest(st, _client(), ids)
        for rec, kind, msg in results:
            if not rec:
                print(f'⚠️ {msg}')
                continue
            print(f'{"✅" if rec["status"] == "ingested" else "⚠️"} 《{rec["title"]}》：{msg}')
            if rec.get('lessons'):
                print(f'   关联课程：{"、".join(rec["lessons"])}')

    elif args.action == 'list':
        rows = [r for r in known.values() if not args.status or r.get('status') == args.status]
        stat = knowledge_stats(st)
        print(f'共 {stat["total"]} 条：候选 {stat["candidates"]} / 已摄取 {stat["ingested"]}'
              f' / 二进制 {stat["binary"]} / 受限 {stat["no_access"]} / 已复习 {stat["reviewed"]}')
        for r in sorted(rows, key=lambda x: x.get('discovered') or ''):
            links = '、'.join(effective_lessons(r))
            flag = '⛔' if r.get('restricted') else ''
            print(f'- [{r.get("status")}] {flag}{r["id"]} 《{r["title"]}》→ {links or "未关联"}')

    elif args.action == 'show':
        rec = known.get(args.id)
        if not rec:
            raise SystemExit(f'未知条目 {args.id}（用 list 查 ID）')
        print(json_dumps(rec))

    elif args.action == 'link':
        rec = known.get(args.id)
        if not rec:
            raise SystemExit(f'未知条目 {args.id}')
        if not args.lesson:
            raise SystemExit('link 需要 --lesson 课程key（传 - 清空人工关联）')
        if args.lesson == '-':
            rec['manual_lessons'] = []
            print('已清空人工关联。')
        else:
            C.get_lesson(args.lesson)  # 校验 key 合法
            ml = rec.setdefault('manual_lessons', [])
            if args.lesson not in ml:
                ml.append(args.lesson)
            print(f'已关联 {args.lesson}（人工关联优先于自动匹配）。')

    elif args.action == 'review':
        rec = known.get(args.id)
        if not rec:
            raise SystemExit(f'未知条目 {args.id}')
        rec.setdefault('reviews', []).append(today())
        print(f'《{rec["title"]}》已标记复习（第 {len(rec["reviews"])} 次）。')

    elif args.action == 'archive':
        rec = known.get(args.id)
        if not rec:
            raise SystemExit(f'未知条目 {args.id}')
        rec['status'] = 'archived'
        print(f'《{rec["title"]}》已归档。')

    elif args.action == 'quiz':
        rec = known.get(args.id)
        if not rec:
            raise SystemExit(f'未知条目 {args.id}（用 list 查 ID）')
        if rec.get('status') != 'ingested':
            raise SystemExit('该条目尚未摄取正文（ingest 后才有自测卡）。')
        md = render_quiz_md(rec)
        print(md or '该条目没有可出题的内容（缺少摘要/术语）。')

    C.save_state(st, args.workspace)
    return 0


def json_dumps(obj):
    import json  # noqa: WPS433
    return json.dumps(obj, ensure_ascii=False, indent=2)


def effective_lessons(rec):
    """人工关联优先，其次自动匹配。"""
    return (rec.get('manual_lessons') or []) or (rec.get('lessons') or [])


if __name__ == '__main__':
    sys.exit(main())
