# -*- coding: utf-8 -*-
"""报告期工具：季度标签 ↔ 报告期截止日 ↔ 披露状态 ↔ 页面/公告标题解析。

公募定报披露节奏（法规口径）：
  一季报 报告期 03-31 → 4 月底前；半年报 06-30 → 8 月底前；
  三季报 09-30 → 10 月底前；年报 12-31 → 次年 3 月底前。

采集时"目标报告期"取最近已结束的季度；真实报告期以页面/公告标题逐条解析为准，
不在整批上盖统一时间戳（避免披露进度不一时把 Q2 记录标成 Q3）。
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Dict, Optional

QUARTER_END_MD = {1: '03-31', 2: '06-30', 3: '09-30', 4: '12-31'}
# 披露截止（月, 日）；Q4 即年报，截止落在次年 3 月底
DISCLOSE_DEADLINE = {1: (4, 30), 2: (8, 31), 3: (10, 31), 4: (3, 31)}

_CN_NUM = {'一': 1, '二': 2, '三': 3, '四': 4, '1': 1, '2': 2, '3': 3, '4': 4}
_DATE_RE = re.compile(r'(20\d{2})-(\d{2})-(\d{2})')


def _today(today: Optional[date] = None) -> date:
    return today or datetime.now().date()


def quarter_label(year: int, quarter: int) -> str:
    """(2026, 3) -> '2026Q3'"""
    return f'{int(year)}Q{int(quarter)}'


def asof_of(quarter: str) -> str:
    """'2026Q3' -> '2026-09-30'；非法标签返回 ''"""
    m = re.match(r'^(20\d{2})Q([1-4])$', str(quarter).strip().upper())
    if not m:
        return ''
    return f'{m.group(1)}-{QUARTER_END_MD[int(m.group(2))]}'


def label_of_date(day: str) -> str:
    """报告期截止日 -> 季度标签：'2026-09-30' -> '2026Q3'（按月份归季）"""
    m = _DATE_RE.search(str(day) or '')
    if not m:
        return ''
    year, mon = int(m.group(1)), int(m.group(2))
    return quarter_label(year, (mon - 1) // 3 + 1)


def parse_title_quarter(title: str) -> str:
    """从公告/页面标题解析报告期标签。

    覆盖 '易方达…2026年第3季度报告'、'…2026年第三季度股票投资明细'、
    '…2026年中期报告'（=Q2）、'…2025年年度报告'（=Q4）。
    """
    text = str(title or '')
    m = re.search(r'(20\d{2})\s*年', text)
    if not m:
        return ''
    year = int(m.group(1))
    tail = text[m.end():m.end() + 12]
    if '中期' in tail or '半年' in tail:
        return quarter_label(year, 2)
    if '年度' in tail or '年报' in tail:
        return quarter_label(year, 4)
    qm = re.search(r'第?\s*([一二三四1234])\s*(?:度|季度|季)', tail)
    if qm:
        return quarter_label(year, _CN_NUM[qm.group(1)])
    return ''


def parse_page_period(html: str) -> Dict[str, str]:
    """从天天基金持仓页 HTML 解析真实报告期，返回 {quarter, asof, title}。

    页面形如：…2026年3季度股票投资明细…截止至：2026-09-30…
    解析不到时 quarter/asof 为空串（调用方据此降级，不猜）。
    """
    text = str(html or '')
    title = ''
    m = re.search(r'(\d{4}年[^<>\']{0,12}?[季度]{1,2}[^<>\']{0,10}?明细)', text)
    if m:
        title = m.group(1)
    quarter = parse_title_quarter(title)
    dm = re.search(r'截止至[:：]?\s*<font[^>]*>?\s*(\d{4}-\d{2}-\d{2})', text)
    if not dm:
        dm = re.search(r'截止至[:：]?\s*(\d{4}-\d{2}-\d{2})', text)
    asof = dm.group(1) if dm else ''
    if not quarter and asof:
        quarter = label_of_date(asof)
    return {'quarter': quarter, 'asof': asof, 'title': title}


def latest_completed_quarter(today: Optional[date] = None) -> str:
    """最近一个已经结束的季度（即"应披露的最新的报告期"）"""
    d = _today(today)
    q = (d.month - 1) // 3 + 1
    year = d.year
    if q == 1:
        return quarter_label(year - 1, 4)
    return quarter_label(year, q - 1)


def next_quarter(quarter: str) -> str:
    """给定报告期标签的下一个季度（'2026Q4' → '2027Q1'）；标签非法返回空串。

    用于"下一期披露窗口"这类前瞻文案，避免把未来季度写死在源码里过期。
    """
    m = re.match(r'^(20\d{2})Q([1-4])$', str(quarter or ''))
    if not m:
        return ''
    year, q = int(m.group(1)), int(m.group(2))
    return quarter_label(year + 1, 1) if q == 4 else quarter_label(year, q + 1)


def disclosure_status(quarter: str, today: Optional[date] = None) -> str:
    """full=披露截止日已过；in_progress=仍在披露窗口内；unknown=标签非法"""
    label = str(quarter or '')
    m = re.match(r'^(20\d{2})Q([1-4])$', label)
    if not m:
        return 'unknown'
    year, q = int(m.group(1)), int(m.group(2))
    mon, day = DISCLOSE_DEADLINE[q]
    deadline = date(year + (1 if q == 4 else 0), mon, day)
    return 'full' if _today(today) >= deadline else 'in_progress'


def report_type_labels(quarter: str) -> list:
    """按目标报告期生成公告标题标签（新→旧共三期，兼容尚未披露的上一季）。

    东财标题实测口径：'2026年第3季度报告' / '2026年中期报告' / '2025年年度报告'。
    """
    m = re.match(r'^(20\d{2})Q([1-4])$', str(quarter or ''))
    if not m:
        return []
    labels = []
    year, q = int(m.group(1)), int(m.group(2))
    for _ in range(3):
        if q == 2:
            labels.append(f'{year}年中期报告')
        elif q == 4:
            labels.append(f'{year}年年度报告')
        else:
            labels.append(f'{year}年第{q}季度报告')
        q -= 1
        if q == 0:
            year, q = year - 1, 4
    return labels


def min_publish_date(quarter: str) -> str:
    """公告发布日下限：目标报告期起始日（早于此的报告不可能属于该期）。"""
    m = re.match(r'^(20\d{2})Q([1-4])$', str(quarter or ''))
    if not m:
        return ''
    year, q = int(m.group(1)), int(m.group(2))
    start_month = (q - 1) * 3 + 1
    return f'{year}-{start_month:02d}-01'


def summarize_periods(records: list, quarter_key: str = 'quarter') -> Dict[str, Any]:
    """按报告期汇总条数与占比，供元数据诚实标注混合披露状态。"""
    mix: Dict[str, int] = {}
    for r in records or []:
        key = str((r or {}).get(quarter_key, '') or '未知')
        mix[key] = mix.get(key, 0) + 1
    total = sum(mix.values())
    dominant = max(mix, key=mix.get) if mix else ''
    return {
        'total': total,
        'mix': dict(sorted(mix.items(), key=lambda kv: -kv[1])),
        'dominant': dominant,
        'dominant_ratio': round(mix.get(dominant, 0) / total * 100, 1) if total else 0.0,
    }


# LOGGING_AND_COMMENTS_DECISIONS:
# - 不写日志：纯函数库，调用方（采集脚本）自带进度打印；模块内 print 会污染 stdio 通道。
# - 保留的注释均为"为什么"：披露节奏法规口径、Q2=半年报标签、解析不到时返回空串而非猜测、
#   Q4 年报截止落在次年 3 月。
