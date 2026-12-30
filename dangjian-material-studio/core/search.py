# -*- coding: utf-8 -*-
"""中文友好的轻量检索：二元切分 + BM25。

为什么不用简单 substring：党建素材里"党建""工作""建设""发展""主义"这类词几乎
每篇都有，直接按词频排会让所有结果并列。这里对高频词做 idf 降权（实测同一个坑：
常见 bigram 必须降权，否则检索结果全是噪声），并且只给 title/summary 加权。
"""
import math
import re

_ASCII = re.compile(r"[a-zA-Z0-9]+")
_CJK = re.compile(r"[一-鿿]+")
STOP = {"的", "了", "和", "与", "及", "在", "是", "对", "为", "中", "上", "下", "并",
        "或", "等", "年", "月", "日", "也", "都", "而", "于", "其", "这", "那", "要",
        "可", "所", "着", "把", "被", "从", "到", "进行", "通过", "有关", "一个"}
# 党建文本里的"万能词"，出现频率极高，检索价值低 → 额外降权
DF_STOPWORDS = {"党建", "建工", "工作", "作要", "建设", "设要", "发展", "重要", "强调", "指出"}


def tokenize(text, bigram=True):
    text = str(text or "").lower()
    tokens = []
    for m in _ASCII.finditer(text):
        tokens.append(m.group(0))
    for run in _CJK.findall(text):
        if len(run) == 1:
            tokens.append(run)
            continue
        if bigram:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
        else:
            tokens.append(run)
    return [t for t in tokens if t not in STOP and len(t) >= 1]


class BM25:
    """极简 BM25：语料是 {doc_id: text}，构造一次可多次查询。"""

    K1, B = 1.5, 0.75

    def __init__(self, docs=None):
        self.doc_len = {}
        self.tf = {}
        self.df = {}
        self.avg = 0.0
        self.n = 0
        for did, text in (docs or {}).items():
            self.add(did, text)

    def add(self, doc_id, text):
        toks = tokenize(text)
        if doc_id in self.tf:
            self._remove(doc_id)
        freq = {}
        for t in toks:
            freq[t] = freq.get(t, 0) + 1
        self.tf[doc_id] = freq
        self.doc_len[doc_id] = len(toks) or 1
        for t in freq:
            self.df[t] = self.df.get(t, 0) + 1
        self.n = len(self.tf)
        self.avg = (sum(self.doc_len.values()) / self.n) if self.n else 1.0

    def _remove(self, doc_id):
        for t in self.tf.get(doc_id, {}):
            self.df[t] = max(0, self.df.get(t, 0) - 1)
            if not self.df[t]:
                self.df.pop(t, None)
        self.doc_len.pop(doc_id, None)
        self.tf.pop(doc_id, None)
        self.n = len(self.tf)
        self.avg = (sum(self.doc_len.values()) / self.n) if self.n else 1.0

    def idf(self, term):
        df = self.df.get(term, 0)
        if not df:
            return 0.0
        base = math.log(1 + (self.n - df + 0.5) / (df + 0.5))
        return base * 0.35 if term in DF_STOPWORDS else base

    def score(self, query):
        toks = tokenize(query)
        if not toks or not self.n:
            return {}
        out = {}
        for doc_id, freq in self.tf.items():
            s = 0.0
            dl = self.doc_len[doc_id]
            for t in toks:
                f = freq.get(t, 0)
                if not f:
                    continue
                s += self.idf(t) * (f * (self.K1 + 1)) / (f + self.K1 * (1 - self.B + self.B * dl / self.avg))
            if s > 0:
                out[doc_id] = s
        return out

    def search(self, query, limit=20, weights=None):
        """weights: {doc_id: 乘数}，用来给标题命中/近期素材加权。"""
        scores = self.score(query)
        weights = weights or {}
        ranked = sorted(scores.items(), key=lambda kv: kv[1] * weights.get(kv[0], 1.0), reverse=True)
        return ranked[:limit]


def highlight_free(text):
    return re.sub(r"</?em>", "", str(text or ""))
