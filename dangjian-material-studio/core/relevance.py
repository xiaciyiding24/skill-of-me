# -*- coding: utf-8 -*-
"""主题相关度判定：一条材料到底讲没讲这个主题。

为什么需要这一步：部分检索接口（gov.cn 尤其明显）对长主题词做的是
分词 OR 匹配，实测返回过《烟花爆竹全链条安全监管》《全民健身计划》——字面上都含
"安全"或"教育"，跟主题毫无关系。这类条目一旦进了素材库，后面生成课件、写文章时
就会被当成依据引用，比抓不到更糟。所以采集时要拦，取材时也要再拦一道。
"""
from .util import norm_ws

_TEXT_CAP = 6000


def longest_common(query, text):
    """返回 (最长公共子串长度, 那段文字)。query 短，用滚动一维数组。"""
    q = norm_ws(query).lower()
    t = norm_ws(text).lower()
    if not q or not t:
        return 0, ""
    if q in t:
        return len(q), q
    prev = [0] * (len(t) + 1)
    best, best_end = 0, 0
    for i in range(1, len(q) + 1):
        cur = [0] * (len(t) + 1)
        qc = q[i - 1]
        for j in range(1, len(t) + 1):
            if qc == t[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best, best_end = cur[j], j
        prev = cur
    return best, t[best_end - best:best_end] if best else ""


def item_text(item):
    return " ".join([str(item.get("title") or ""), str(item.get("summary") or ""),
                     str(item.get("content") or "")[:_TEXT_CAP]])


def match(query, item):
    """(命中长度, 命中片段)。"""
    return longest_common(query, item_text(item))


def ok(query, item, need=None):
    """长词要求命中更长的一段，短词要求整词命中。need=None 时按词长自适应。"""
    q = norm_ws(query)
    if not q:
        return True, 0, ""
    need = max(2, min(4, len(q))) if need is None else int(need)
    got, frag = match(query, item)
    return got >= need, got, frag
