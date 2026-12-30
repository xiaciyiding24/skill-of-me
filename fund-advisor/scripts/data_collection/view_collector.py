# -*- coding: utf-8 -*-
"""
基金经理定期报告观点采集脚本（报告期自适应）
从东方财富/天天基金获取最新定期报告中的基金经理观点：
  1. api.fund.eastmoney.com/f10/JJGG      → 最新定期报告列表（新→旧）
  2. np-cnotice-stock.eastmoney.com       → 报告 PDF 附件地址
  3. pdf.dfcfw.com                        → PDF 正文（含腾讯 EdgeOne 反爬挑战，本地求解）
  4. PyPDF2 提取 §4 管理人报告的「运作分析 / 展望」段落

目标报告期默认取最近一个已结束季度（三季末 09-30 → 10 月披露季），也可 --quarter 指定。
每条记录的 quarter/report_period 由公告标题逐条解析，未披露新季时自然回落上一期，
不会把 Q2 的观点标成 Q3。

用法:
  python view_collector.py                    # 采集全部有效经理（按规模优先）
  python view_collector.py --quarter 2026Q3   # 指定目标报告期
  python view_collector.py --limit 800        # 只采前 800 只基金
  python view_collector.py --workers 4        # 并发线程数（默认 4）
"""
import argparse
import io
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

# requests / PyPDF2 只在真正联网采集时才用：延迟导入，
# 让断点续采基线读取、本地保存等离线路径不装任何 pip 包也能跑（tests 同样受益）。

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))
DATA_DIR = os.path.join(BASE_DIR, 'data')
sys.path.insert(0, os.path.join(BASE_DIR, 'scripts'))

from fund_advisor_paths import load_json_data, write_json_data  # noqa: E402

try:
    from data_collection import report_period as _rp
except ImportError:
    sys.path.insert(0, SCRIPT_DIR)
    import report_period as _rp

# 目标报告期：默认最近一个已结束季度；记录级真实报告期以公告标题为准。
TARGET_QUARTER = _rp.latest_completed_quarter()
REPORT_TYPES_LABEL = _rp.report_type_labels(TARGET_QUARTER)
MIN_REPORT_DATE = _rp.min_publish_date(TARGET_QUARTER)

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# 公告标题中需要排除的非正文类公告
_EXCLUDE_TITLE = ('摘要', '提示性', '英文', '取消', '更正', '补充', '公告的', '提示')
_INCLUDE_TITLE = ('年度报告', '季度报告', '中期报告', '半年报')


def _rec_better(new, cur):
    """同（基金,季度）两条记录的择优：有内容者胜；同有内容取报告日期更新的"""
    new_has = bool(new.get('views') or new.get('outlook'))
    cur_has = bool(cur.get('views') or cur.get('outlook'))
    if new_has != cur_has:
        return new_has
    return str(new.get('report_date', '')) > str(cur.get('report_date', ''))


class ViewCollector:
    """基金经理定期报告观点采集器（报告期自适应，默认最近已结束季度）"""

    def __init__(self, workers=4, delay=0.2, quarter=None):
        self.workers = workers
        self.delay = delay
        self.quarter = str(quarter or TARGET_QUARTER)
        self.min_report_date = _rp.min_publish_date(self.quarter)
        self._local = threading.local()
        self._err_lock = threading.Lock()
        # 解析异常按类型计数：这里曾经只有 `except Exception: pass`，
        # 把 _extract_section 的 NameError 藏成了一整轮"采集成功 0 条"。
        self.parse_errors: dict = {}

    # ---------------- 基础 HTTP ----------------

    @property
    def session(self):
        """每线程独立 Session（线程安全）；requests 缺失时给出可操作的报错"""
        if not hasattr(self._local, 'session'):
            try:
                import requests
            except ImportError as exc:
                raise ModuleNotFoundError(
                    "联网采集需要 requests：pip install requests PyPDF2"
                    "（离线分析与本文件的读取/保存路径不需要）") from exc
            s = requests.Session()
            s.headers.update({
                'User-Agent': UA,
                'Accept': '*/*',
                'Referer': 'https://fundf10.eastmoney.com/',
            })
            self._local.session = s
        return self._local.session

    def load_managers(self):
        """加载经理数据（优先蒸馏库，列式压缩格式经 load_json_data 透明解码）"""
        try:
            data = load_json_data('fund_managers_distilled.json')
            managers = data.get('items') or data.get('managers') or []
            if managers:
                return {'managers': managers}
        except Exception as e:
            print(f"读取蒸馏经理库失败: {e}")
        legacy = os.path.join(DATA_DIR, 'fund_managers.json')
        with open(legacy, 'r', encoding='utf-8') as f:
            return json.load(f)

    # ---------------- 1. 报告列表 ----------------

    def get_recent_reports(self, fund_code, limit=2):
        """获取最新定期报告列表（原始 JJGG 接口，新→旧排序）"""
        reports = []
        try:
            resp = self.session.get(
                'http://api.fund.eastmoney.com/f10/JJGG',
                params={
                    'fundcode': fund_code,
                    'pageIndex': 1,
                    'pageSize': 20,
                    'type': 3,
                    '_': int(time.time() * 1000),
                },
                timeout=15,
            )
            data = (resp.json() or {}).get('Data') or []
            for row in data:
                title = str(row.get('TITLE', ''))
                date = str(row.get('PUBLISHDATEDesc') or row.get('PUBLISHDATE', ''))[:10]
                report_id = str(row.get('ID', ''))
                if not report_id:
                    continue
                if self.min_report_date and date < self.min_report_date:
                    continue
                if not any(kw in title for kw in _INCLUDE_TITLE):
                    continue
                if any(kw in title for kw in _EXCLUDE_TITLE):
                    continue
                reports.append({
                    'title': title,
                    'date': date,
                    'report_id': report_id,
                    'fund_code': fund_code,
                })
                if len(reports) >= limit:
                    break
        except Exception:
            pass
        return reports

    # ---------------- 2. PDF 获取（含反爬挑战求解） ----------------

    def _get_attach_url(self, report_id, retries=2):
        """从公告内容接口拿 PDF 附件地址。
        v10.4：优先基金专用域（实测 stock 域对基金公告会持续拒连/限流，
        旧实现单域名单次失败即静默丢弃，成功率从 74% 崩到 10%）；
        网络异常时指数退避并重建会话，当前域重试耗尽后切换备用域。"""
        hosts = ('https://np-cnotice-fund.eastmoney.com',
                 'https://np-cnotice-stock.eastmoney.com')
        for host in hosts:
            for attempt in range(retries):
                try:
                    resp = self.session.get(
                        f'{host}/api/content/ann',
                        params={'art_code': report_id, 'client_source': 'web', 'page_index': 1},
                        timeout=15,
                    )
                    attach = ((resp.json() or {}).get('data') or {}).get('attach_list') or []
                    for a in attach:
                        url = a.get('attach_url', '')
                        if url.lower().endswith('.pdf') or '.pdf' in url.lower():
                            return url
                    return None  # 接口正常返回但无 PDF 附件 → 重试无意义，直接放弃
                except Exception:
                    # 服务端可能掐断 keep-alive 连接（限流）：丢弃旧会话，下次访问重建新连接
                    try:
                        if hasattr(self._local, 'session'):
                            self._local.session.close()
                            del self._local.session
                    except Exception:
                        pass
                    if attempt < retries - 1:
                        time.sleep(1.5 * (2 ** attempt))  # 1.5s / 3s 退避
            # 当前域重试耗尽仍异常 → 切换备用域
        return None

    def _fetch_pdf(self, url):
        """下载 PDF；遇到腾讯 EdgeOne 反爬挑战时在本地求解 cookie 后重试"""
        resp = self.session.get(url, timeout=40)
        if resp.content[:4] == b'%PDF':
            return resp.content
        text = resp.text or ''
        if 'EO_Bot_Ssid' not in text:
            return None
        # 挑战脚本：cookie EO_Bot_Ssid=<常量>；__tst_status=<三个常量之和>#
        ssid = re.search(r'case"3":t=a\[_0x649a\("0x7"\)\]\(t,(\d+)\)', text)
        nums = re.findall(r'(?:WTKkN|bOYDu|wyeCN):(\d+)', text)
        if not ssid or len(nums) < 3:
            return None
        total = sum(int(v) for v in nums)
        domain = re.sub(r'^https?://([^/]+)/.*$', r'\1', url)
        self.session.cookies.set('__tst_status', f'{total}#', domain=domain, path='/')
        self.session.cookies.set('EO_Bot_Ssid', ssid.group(1), domain=domain, path='/')
        resp2 = self.session.get(url, timeout=40)
        if resp2.content[:4] == b'%PDF':
            return resp2.content
        return None

    # ---------------- 3. 正文解析 ----------------

    @classmethod
    def _extract_section(cls, text, start_patterns, stop_patterns, max_len=1200):
        """从 PDF 全文中抽取指定章节段落

        目录页也写着章节标题（「4.4 管理人对…简要展望 ………… 13」），只取第一处命中
        会把点线当成正文入库。改成逐个候选走，返回第一段有实质汉字的内容。
        """
        for pat in start_patterns:
            for m in re.finditer(pat, text):
                start = m.end()
                end = len(text)
                for sp in stop_patterns:
                    sm = re.search(sp, text[start:start + 6000])
                    if sm:
                        end = min(end, start + sm.start())
                        break
                section = text[start:end]
                section = re.sub(r'\s+', ' ', section).strip()
                # 点线 + 页码＝这处命中在目录页上，整段作废换下一个候选。
                # 以前是"剪掉点线再看还有没有字"——目录把后面几节的标题都列着，
                # 剪完仍剩六七十个汉字，照样过闸门，91 条 2026Q2 观点就是这么入库的。
                if cls._TOC_LEADER.search(section):
                    continue
                section = cls._scrub_page_furniture(section)
                # 去掉残留的章节编号/标题（如 "4.4.1 报告期内基金投资策略和运作分析"）
                section = re.sub(r'^\d+(\.\d+)*\s*[^，。；：:]{0,40}(分析|说明|展望|表现)[的说明]*[：:]*\s*', '', section)
                if cls._has_substance(section):
                    return section[:max_len]
        return ''

    # 目录点线：「简要展望 ……… 13」——点线后面跟着页码，正文不会这么写
    _TOC_LEADER = re.compile(r'[.…·]{3,}\s*\d{1,4}')

    _CJK = re.compile(r'[㐀-䶿一-鿿]')

    @classmethod
    def _has_substance(cls, section: str) -> bool:
        """正文闸门：数汉字而不是数字符。

        原先 ``len(section) >= 50`` 会同时放过目录点线（60 个「.」也算够长）
        和误杀真段落（截断到 45 字就整段丢弃）。汉字数 ≥20 大约是一句话，
        点线、页码、纯数字表格都过不了。
        """
        return len(cls._CJK.findall(section)) >= 20

    # PDF 页码："第 9 页 共 12 页"，被 max_len 截断时只剩"第 9 页共1"
    _PAGE_MARK = r'第\s*\d+\s*页(?:\s*[,，]?\s*共\s*\d+\s*(?:页)?)?'
    # 页码前的报告抬头："…证券投资基金 2026年第 3季度报告"
    _REPORT_TITLE = r'\d{4}\s*年\s*(?:第\s*\d+\s*季度|半年度|年度)\s*报告'
    _FUND_NAME_HINT = re.compile(r'(基金|ETF|证券|货币|债券|指数)', re.I)

    @classmethod
    def _drop_report_header(cls, head: str) -> str:
        """页码紧跟在报告抬头后面时，抬头同属页眉；只回退到最后一个空白分隔段，避免吃掉正文。"""
        m = re.search(cls._REPORT_TITLE + r'\s*$', head)
        if not m:
            return head
        prefix = head[:m.start()]
        tail = prefix.split()[-1] if prefix.split() else ''
        if tail and len(tail) <= 50 and cls._FUND_NAME_HINT.search(tail):
            return prefix[: len(prefix) - len(tail)].rstrip()
        return prefix.rstrip()

    @classmethod
    def _scrub_page_furniture(cls, section: str) -> str:
        """剥掉 PDF 页眉页脚：正文里常混进"基金名 2026年第3季度报告 第 7 页 共 12 页"。

        页码标记出现在开头且前面没有完整句子时，连同其前面的页眉一起剪掉；
        正文中间的页码（跨页拼接）只删标记，并顺手剪掉紧贴标记的报告抬头。
        """
        m = re.search(cls._PAGE_MARK, section)
        if m and m.start() < 60 and not re.search(r'[。；]', section[:m.start()]):
            section = section[m.end():].lstrip()
        parts = []
        pos = 0
        for m in re.finditer(cls._PAGE_MARK, section):
            head = cls._drop_report_header(section[pos:m.start()])
            parts.append(head)
            if head:
                parts.append(' ')
            pos = m.end()
        parts.append(section[pos:])
        return re.sub(r'\s+', ' ', ''.join(parts)).strip()

    def parse_report_text(self, text):
        """从季报 PDF 全文中提取 运作分析 / 业绩说明 / 后市展望

        标题写法在各家基金公司之间不统一：「报告期内基金的投资策略和运作分析」与
        「报告期内基金投资策略和运作分析」（无「的」）都在用，漏一种就等于整季采不到观点。
        """
        # 章节编号必须落在行首：`\n?\s*5\s*…` 会把正文里的 "增长率为-8.45%" 当成第 5 章，
        # 段落被拦腰截断后不足 50 字，整段观点就丢了。
        stop_pats = [r'\n\s*4\.[5-9]\s', r'\n\s*§?\s*5\s*[ \u3000]?[^.\d]', r'重大\s*事项']
        analysis = self._extract_section(
            text,
            [r'报告期内基金(?:的)?投资策略和运作分析[的说明]*[：:]*',
             r'报告期内基金(?:的)?投资策略和业绩表现说明[：:]*'],
            stop_pats, max_len=1000)
        outlook = self._extract_section(
            text,
            [r'管理人对宏观经济[、，]?证券市场及行业走势的?简要展望[：:]*',
             r'(?:后市|市场|季度)\s*展望[：:]*'],
            stop_pats, max_len=800)
        performance = self._extract_section(
            text,
            [r'报告期内基金(?:的)?业绩表现[：:]*'],
            stop_pats, max_len=400)
        return {'analysis': analysis, 'outlook': outlook, 'performance': performance}

    def fetch_report_content(self, report_id, report_title=''):
        """获取单份报告的观点内容"""
        content = {'title': report_title, 'analysis': '', 'outlook': '', 'performance': ''}
        try:
            pdf_url = self._get_attach_url(report_id)
            if not pdf_url:
                return content
            pdf_bytes = self._fetch_pdf(pdf_url)
            if not pdf_bytes:
                return content
            try:
                from PyPDF2 import PdfReader
            except ImportError as exc:
                raise ModuleNotFoundError(
                    "解析定报 PDF 需要 PyPDF2：pip install PyPDF2"
                    "（离线分析与本文件的读取/保存路径不需要）") from exc
            reader = PdfReader(io.BytesIO(pdf_bytes))
            text = ''
            for p in reader.pages[:12]:  # 管理人报告在前几页，无需全文
                text += (p.extract_text() or '') + '\n'
            parsed = self.parse_report_text(text)
            content.update(parsed)
        except Exception as exc:
            self._note_error(exc)
        return content

    def _note_error(self, exc: BaseException) -> None:
        """记一次解析异常（不改采集流程，只让它数得出来）"""
        with self._err_lock:
            key = type(exc).__name__
            self.parse_errors[key] = self.parse_errors.get(key, 0) + 1

    # ---------------- 4. 批量采集 ----------------

    def _collect_one(self, manager):
        """采集单个经理最新报告观点"""
        fund_code = str(manager.get('current_fund_code', ''))
        if not fund_code or len(fund_code) != 6 or not fund_code.isdigit():
            return None
        time.sleep(self.delay)
        reports = self.get_recent_reports(fund_code, limit=2)
        for report in reports:
            content = self.fetch_report_content(report['report_id'], report['title'])
            if content.get('analysis') or content.get('outlook'):
                rec_q = _rp.parse_title_quarter(report.get('title', '')) or self.quarter
                return {
                    'manager_id': manager.get('manager_id'),
                    'manager_name': manager.get('name', ''),
                    'company': manager.get('company_name', ''),
                    'fund_code': fund_code,
                    'fund_name': manager.get('current_fund_name', ''),
                    'report_date': report.get('date', ''),
                    'report_title': report.get('title', ''),
                    'views': content.get('analysis', ''),
                    'outlook': content.get('outlook', ''),
                    'performance': content.get('performance', ''),
                    'quarter': rec_q,
                    'report_period': _rp.asof_of(rec_q),
                }
        return None

    def collect_views_for_managers(self, managers, sample_size=None, sort_by_scale=True,
                                   resume=True):
        """批量采集经理观点（并发）。

        v10.4 限流韧性增强：
          - 断点续采：跳过当季已入库的基金代码，中断后重跑自动接续；
          - 自适应冷却：连续失败 8 次视为触发限流，先增量落盘再暂停 30s；
          - 增量落盘：每 50 条进度保存一次，中断不丢已采数据。
        """
        # 过滤出有效基金代码的经理，按管理规模降序（规模大的优先）
        valid = []
        for m in managers:
            fc = str(m.get('current_fund_code', ''))
            if len(fc) == 6 and fc.isdigit():
                try:
                    scale = float(str(m.get('total_scale', '0')).replace('亿', '').replace('元', '') or 0)
                except (ValueError, TypeError):
                    scale = 0.0
                valid.append((scale, m))
        if sort_by_scale:
            valid.sort(key=lambda x: -x[0])
        targets = [m for _, m in valid]
        if sample_size:
            targets = targets[:sample_size]

        # v10.4 断点续采：当季已采集成功的基金代码直接跳过（旧季度记录保留不重采）
        existing = []
        done_codes = set()
        if resume:
            existing = self._load_existing_views()
            done_codes = {v.get('fund_code', '') for v in existing
                          if v.get('quarter') == self.quarter
                          and (v.get('views') or v.get('outlook'))}
            if done_codes:
                before = len(targets)
                targets = [m for m in targets
                           if str(m.get('current_fund_code', '')) not in done_codes]
                print(f"  断点续采：当季已入库 {len(done_codes)} 只基金，"
                      f"跳过 {before - len(targets)} 只，本次待采 {len(targets)} 只")
                # --limit 的语义是「本轮看前 N 只基金」（已入库的就跳过），不再按
                # 存量记录数二次截断：存量一旦超过 limit，补采会被静默清零。

        total = len(targets)
        print(f"开始采集 {total} 位经理的观点（并发 {self.workers}）...")
        views_data = []
        done = 0
        fail = 0
        consecutive_fail = 0
        fail_lock = threading.Lock()
        start = time.time()

        def _flush():
            """增量落盘（存量 + 新采），中断可续"""
            try:
                self.save_views_data(existing + views_data, quiet=True)
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = {pool.submit(self._collect_one, m): m for m in targets}
            for fut in as_completed(futures):
                ok = False
                try:
                    rec = fut.result()
                    if rec:
                        views_data.append(rec)
                        ok = True
                    else:
                        fail += 1
                except Exception:
                    fail += 1
                with fail_lock:
                    if ok:
                        consecutive_fail = 0
                    else:
                        consecutive_fail += 1
                        if consecutive_fail >= 8:
                            # 大概率触发限流：先保住已采数据，冷却后重试（后续退避会接管）
                            print(f"  [限流冷却] 连续 {consecutive_fail} 次未获内容，"
                                  f"增量落盘后暂停 30s...")
                            _flush()
                            time.sleep(30)
                            consecutive_fail = 0
                done += 1
                if done % 50 == 0 or done == total:
                    elapsed = time.time() - start
                    rate = done / elapsed if elapsed > 0 else 0
                    eta = (total - done) / rate / 60 if rate > 0 else 0
                    print(f"进度: {done}/{total} 成功={len(views_data)} 无内容={fail} "
                          f"解析异常={sum(self.parse_errors.values()) or 0} "
                          f"速率={rate:.1f}/s ETA={eta:.0f}min")
                    _flush()

        # v10.5 修复：返回「存量 + 新采」合并结果。此前只返回本轮新采记录，
        # main() 末尾 save_views_data(views_data) 会把断点续采加载的存量覆写丢失。
        merged = (existing + views_data) if resume else views_data
        # 同一（基金, 季度）只保留一条：优先有内容的记录，其次报告日期更新的
        # （旧库可能残留空内容/残缺标题记录，重采后须被替换而非双份共存）
        dedup = {}
        for rec in merged:
            key = (str(rec.get('fund_code', '')), str(rec.get('quarter', '')))
            cur = dedup.get(key)
            if cur is None or _rec_better(rec, cur):
                dedup[key] = rec
        merged = list(dedup.values())
        return len(merged), merged

    # ---------------- 5. 保存 ----------------

    @staticmethod
    def _load_existing_views():
        """v10.4: 读取已有观点库（断点续采基线；缺失/损坏返回空）

        走 load_json_data：分发态是同名 .json 里的文本信封，裸 open 会把 base64 壳
        当成整个库，表现成"库里一条观点都没有"，于是整季重采。
        """
        try:
            data = load_json_data(os.path.join(DATA_DIR, 'manager_views.json'),
                                  use_cache=False)
            return [v for v in (data.get('views') or []) if isinstance(v, dict)]
        except Exception:
            return []

    def save_views_data(self, views_data, quiet=False):
        """保存观点数据（替换旧占位数据，真实定报观点；多期共存按报告期统计）

        先写临时文件再 os.replace：这是一次跑几小时的采集，中途 Ctrl+C 不能把库留成半个 JSON。
        库里原本是文本信封的话继续写信封（观点正文 3.4 MB，明文进包会顶破 10 MB 上传上限）。
        """
        views_file = os.path.join(DATA_DIR, 'manager_views.json')
        stats = _rp.summarize_periods(views_data)
        payload = {
            'views': views_data,
            'meta': {
                'total_views': len(views_data),
                'last_update': datetime.now().strftime('%Y-%m-%d'),
                'source': '天天基金网/东方财富 定期报告PDF',
                'report_types': _rp.report_type_labels(self.quarter),
                'quarter': stats['dominant'] or self.quarter,
                'target_quarter': self.quarter,
                'disclosure_status': _rp.disclosure_status(self.quarter),
                'quarter_mix': stats['mix'],
            }
        }
        written = write_json_data(views_file, payload)
        if not quiet:
            print(f"观点数据已保存: {written} ({len(views_data)} 条)")


def main():
    parser = argparse.ArgumentParser(description='基金经理定期报告观点采集（报告期自适应）')
    parser.add_argument('--limit', type=int, default=None, help='采集基金数上限（默认全部有效经理）')
    parser.add_argument('--workers', type=int, default=4, help='并发线程数')
    parser.add_argument('--delay', type=float, default=0.2, help='每请求间隔秒数')
    parser.add_argument('--quarter', default=None,
                        help=f'目标报告期（如 2026Q3），默认最近已结束季度 {TARGET_QUARTER}')
    args = parser.parse_args()

    collector = ViewCollector(workers=args.workers, delay=args.delay, quarter=args.quarter)

    print("=" * 60)
    print(f"基金经理观点采集（目标报告期 {collector.quarter} · "
          f"{'/'.join(_rp.report_type_labels(collector.quarter))}）")
    print("=" * 60)

    data = collector.load_managers()
    managers = data.get('managers', [])
    print(f"共 {len(managers)} 个基金经理")

    updated_count, views_data = collector.collect_views_for_managers(
        managers, sample_size=args.limit)

    collector.save_views_data(views_data)

    stats = _rp.summarize_periods(views_data)
    print("\n采集完成!")
    print(f"观点记录: {len(views_data)}（最新报告期 {stats['dominant']} "
          f"占 {stats['dominant_ratio']}%）")
    print(f"报告期分布: {stats['mix']}")
    if collector.parse_errors:
        detail = ', '.join(f"{k}×{v}" for k, v in
                           sorted(collector.parse_errors.items(), key=lambda x: -x[1])[:5])
        print(f"[WARN] 解析异常 {sum(collector.parse_errors.values())} 次: {detail}"
              f"——非网络类异常（NameError/TypeError 等）说明解析代码坏了，先修再重采")


if __name__ == "__main__":
    main()
