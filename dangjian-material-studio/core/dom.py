# -*- coding: utf-8 -*-
"""零依赖 HTML 解析（基于 stdlib html.parser）。

只实现本项目需要的最小 DOM 能力：节点树、`#id .cls tag` 复合与后代选择器、
正文文本、链接与图片抽取。刻意不使用 bs4/lxml —— 探针实测 lxml 会把 gov.cn
的 2.6 万字长文静默截断，而 html.parser 不会。
"""
import html as _html
import re
from html.parser import HTMLParser

from .util import parse_date, today_cn

VOID_TAGS = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed", "param", "track", "wbr"}
SKIP_TAGS = {"script", "style", "noscript", "template", "iframe", "svg", "head"}
BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol",
              "blockquote", "section", "article", "br", "td", "th", "pre", "figure", "figcaption", "dd", "dt"}
# 这些标签遇到同类起始标签时自动闭合（HTML 允许省略 </p> </li> </td> </tr>）
IMPLIED_CLOSE = {
    "p": {"p", "div", "ul", "ol", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "br", "section"},
    "li": {"li", "ul", "ol", "p", "div", "table"},
    "td": {"td", "th", "tr"},
    "th": {"td", "th", "tr"},
    "tr": {"tr", "td", "th", "tbody", "table"},
    "dd": {"dd", "dt"},
    "dt": {"dd", "dt"},
    "option": {"option", "select"},
}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text_parts", "base", "raw")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.parent = parent
        self.text_parts = []
        self.base = ""
        self.raw = ""

    # ---- 属性访问 ----
    @property
    def id(self):
        return self.attrs.get("id", "")

    @property
    def classes(self):
        return set((self.attrs.get("class") or "").split())

    def get(self, name, default=""):
        return self.attrs.get(name, default)

    # ---- 遍历 ----
    def iter_all(self):
        stack = list(self.children)
        while stack:
            node = stack.pop(0)
            yield node
            stack = list(node.children) + stack

    def find_all_by(self, pred):
        return [n for n in self.iter_all() if pred(n)]

    # ---- 文本 ----
    def text(self, with_breaks=True):
        """按块级边界换行地收集文本。"""
        out = []
        self._collect_text(out, with_breaks)
        joined = "".join(out)
        joined = _html.unescape(joined)
        joined = joined.replace("\u3000", " ").replace("\xa0", " ")
        joined = re.sub(r"[ \t]+", " ", joined)
        joined = re.sub(r" ?\n ?", "\n", joined)
        joined = re.sub(r"\n{3,}", "\n\n", joined)
        return joined.strip()

    def _collect_text(self, out, breaks):
        if self.tag == "br":
            out.append("\n")
            return
        if self.tag in SKIP_TAGS:
            return
        if breaks and self.tag in BLOCK_TAGS:
            out.append("\n")
        for part in self.text_parts:
            out.append(part)
        for child in self.children:
            child._collect_text(out, breaks)
        if breaks and self.tag in BLOCK_TAGS:
            out.append("\n")

    def paragraphs(self):
        """正文段落列表（去空行，长度>=2 才算）。"""
        raw = self.text(with_breaks=True)
        parts = [p.strip() for p in raw.split("\n")]
        return [p for p in parts if len(p) >= 2 and p not in ("　",)]

    def __repr__(self):
        return f"<Node {self.tag} id={self.id!r} cls={sorted(self.classes)} kids={len(self.children)}>"


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.root = Node("#document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = (tag or "").lower()
        clean = {}
        for k, v in attrs:
            if k:
                clean[k.lower()] = v if v is not None else ""
        self._maybe_implied_close(tag)
        node = Node(tag, clean, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in VOID_TAGS and len(self.stack) > 1:
            self.stack.pop()

    def _maybe_implied_close(self, tag):
        while len(self.stack) > 1:
            open_tag = self.stack[-1].tag
            allowed = IMPLIED_CLOSE.get(open_tag)
            if allowed and tag in allowed:
                self.stack.pop()
            else:
                break

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return
        # 孤立闭合标签：忽略（站方 HTML 常见）

    def handle_data(self, data):
        if data:
            self.stack[-1].text_parts.append(data)

    def handle_entityref(self, name):
        self.stack[-1].text_parts.append(f"&{name};")

    def handle_charref(self, name):
        self.stack[-1].text_parts.append(f"&#{name};")

    def handle_comment(self, data):
        pass


_SELECTOR_TOKEN = re.compile(r"([#.])?([\w\u4e00-\u9fff\-\*]+)")


def _compile_simple(token):
    """把 '#id.cls1.cls2' 或 'tag#id.cls' 编译成谓词。"""
    tag, sel_id, classes = None, None, []
    pos = 0
    while pos < len(token):
        m = _SELECTOR_TOKEN.match(token, pos)
        if not m:
            break
        marker, name = m.group(1), m.group(2)
        if marker is None:
            tag = name.lower()
        elif marker == "#":
            sel_id = name
        else:
            classes.append(name)
        pos = m.end()
        if pos < len(token) and token[pos] == ".":
            pass

    def pred(node):
        if tag and tag != "*" and node.tag != tag:
            return False
        if sel_id and node.id != sel_id:
            return False
        if classes and not set(classes) <= node.classes:
            return False
        return True

    return pred


def _compile_selector(selector):
    """支持逗号 OR 和空格后代组合：'.Article_61 .content, #zoom'。"""
    groups = []
    for alt in str(selector).split(","):
        alt = alt.strip()
        if not alt:
            continue
        parts = [_compile_simple(tok) for tok in alt.split()\
                 if tok]
        if parts:
            groups.append(parts)
    return groups


def _ancestors(node):
    chain, cur = [], node.parent
    while cur is not None:
        chain.append(cur)
        cur = cur.parent
    return chain


def select(root, selector, limit=50):
    """返回匹配节点列表。后代选择器从叶向根回溯祖先链。"""
    groups = _compile_selector(selector)
    if not groups:
        return []
    hits = []
    for node in root.iter_all():
        for parts in groups:
            if not parts[-1](node):
                continue
            if len(parts) == 1:
                hits.append(node)
                break
            anc = [node] + _ancestors(node)
            ok, cursor = True, 0
            for want in reversed(parts[:-1]):
                found = False
                while cursor < len(anc):
                    if want(anc[cursor]):
                        cursor += 1
                        found = True
                        break
                    cursor += 1
                if not found:
                    ok = False
                    break
            if ok:
                hits.append(node)
                break
        if len(hits) >= limit:
            break
    return hits


def select_one(root, selector):
    got = select(root, selector, limit=1)
    return got[0] if got else None


def select_first(root, selectors):
    """按顺序试多个选择器，返回第一个命中的节点。"""
    if isinstance(selectors, str):
        selectors = [selectors]
    for sel in selectors or []:
        node = select_one(root, sel)
        if node is not None:
            return node
    return None


_ABS_URL = re.compile(r"^([a-z]+:)?//", re.I)


def abs_url(base, href):
    """把相对链接拼成绝对链接；过滤 javascript:/mailto:/# 锚点。"""
    href = (href or "").strip()
    if not href or href.startswith(("#", "javascript:", "mailto:", "data:")):
        return ""
    if _ABS_URL.match(href):
        return ("https:" + href) if href.startswith("//") else href
    if href.startswith("/"):
        m = re.match(r"^([a-z]+://[^/]+)", base or "", re.I)
        return (m.group(1) + href) if m else ""
    m = re.match(r"^([a-z]+://[^?#]*/)", base or "", re.I)
    return (m.group(1) + href.lstrip("./")) if m else ""


def _base_of(node):
    """向上找到挂了 base 的根节点。"""
    cur = node
    while cur is not None:
        b = getattr(cur, "base", "")
        if b:
            return b
        cur = cur.parent
    return ""


def iter_links(node):
    """(绝对url, 文本) 列表。"""
    if node is None:
        return []
    base = _base_of(node)
    out = []
    for a in node.iter_all():
        if a.tag != "a":
            continue
        href = abs_url(base, a.get("href"))
        if not href:
            continue
        text = " ".join(a.text(with_breaks=False).split())
        out.append((href, text))
    return out


def iter_images(node):
    if node is None:
        return []
    out = []
    base = _base_of(node)
    for img in node.iter_all():
        if img.tag != "img":
            continue
        src = img.get("src") or img.get("data-src") or img.get("data-original") or ""
        url = abs_url(base, src)
        if not url or url.startswith("data:"):
            continue
        alt = img.get("alt") or img.get("title") or ""
        out.append({"url": url, "alt": alt.strip()})
    return out


def parse(html_text, base_url=""):
    """解析 HTML，返回根节点（挂 base_url 与 raw 供链接抽取/兜底解析用）。"""
    html_text = html_text or ""
    root = _TreeBuilder()
    try:
        root.feed(html_text)
        root.close()
    except Exception:
        pass  # 站方 HTML 不规范时尽力而为，保留已解析部分
    tree = root.root
    tree.base = base_url or ""
    tree.raw = html_text[:400000]
    return tree


NAV_JUNK = re.compile(
    r"^(全部导航|导航|首页|正文|分享|打印|下载|评论|返回顶部|责任编辑|原标题|扫码浏览|更多|"
    r"相关阅读|相关推荐|延伸阅读|您此时的心情|视觉焦点|焦点图片|热点推荐|猜您喜欢|"
    r"索\s*引\s*号|主题分类|发文机关|成文日期|发文字号|标\s*题|字号|来源|发布时间|"
    r"扫一扫.*|关注.*|登录|注册|English|EN|简|繁)[：:]?$")
# 栏目通用词内置；各站站名属于领域数据，放在 config/sites.json 的
# title_strip_names 里随数据包下发，这里运行时合并，缺配置时只剥通用词。
_STRIP_FALLBACK = ("要闻", "头条", "时政", "理论", "党史", "党建", "专题", "原创", "评论",
                   "视频", "滚动", "图片", "图文", "独家", "深度", "观察", "访谈",
                   "党史频道", "理论频道")
_STRIP_CACHE = {}


def _site_suffix_rx():
    if "rx" not in _STRIP_CACHE:
        from core.util import load_config
        try:
            cfg = load_config()
        except FileNotFoundError:
            cfg = {}
        names = list(_STRIP_FALLBACK) + [str(x) for x in (cfg.get("title_strip_names") or [])]
        body = "|".join(re.escape(n) for n in names)
        _STRIP_CACHE["rx"] = re.compile(
            r"[_\-|｜—–]+\s*(" + body + r")[^\s_\-|｜—–]*$")
    return _STRIP_CACHE["rx"]


_HL_TAG = re.compile(r"</?(?:em|b|strong|font|span|mark)\b[^>]*>", re.I)


def clean_title(txt):
    """去掉站名/栏目名尾巴。有的站实测是"…————要闻——<站名>"，一段不够，要循环剥
    到稳定为止。

    同时清掉检索接口的高亮标签：带 <em> 的标题比干净标题更长，一旦当成 known_title
    传下去，还会反过来盖掉页面上的正确标题。
    """
    txt = _HL_TAG.sub("", str(txt or ""))
    txt = _html.unescape(txt)
    txt = " ".join(txt.split())
    txt = re.sub(r"^原标题[：:]\s*", "", txt)
    rx = _site_suffix_rx()
    while True:
        new = rx.sub("", txt).strip()
        if not new or new == txt:
            return txt
        txt = new


def reset_strip_cache():
    """测试用：清掉 title-strip 正则缓存，让下一次 clean_title 重新读 config。"""
    _STRIP_CACHE.clear()


def _title_ok(txt):
    return bool(txt) and len(txt) >= 4 and not NAV_JUNK.match(txt)


def extract_title(tree, fallback="", selectors=None):
    """提取文章标题。

    不能"第一个 h1 就算"：光明网一篇实测里第一个 h1 是"全部导航"、第二个才是标题；
    gov.cn 政策文件页根本没有 h1，标题在 <title> 和元数据表的"标 题："里。
    所以策略是——候选全部收上来，滤掉导航/字段名噪声，取最长的一个。
    """
    cands = []
    for sel in list(selectors or []) + ["h1", ".text_title", "#article_title", ".article-title",
                                        "#NewsArticleTitle", ".pages_title", "h2.doc"]:
        for node in select(tree, sel, limit=4):
            txt = clean_title(node.text(with_breaks=False))
            if _title_ok(txt):
                cands.append(txt)
    m = re.search(r"<title[^>]*>(.*?)</title>", getattr(tree, "raw", "") or "", re.S | re.I)
    if m:
        txt = clean_title(_html.unescape(m.group(1)))
        if _title_ok(txt):
            cands.append(txt)
    if not cands:
        # gov.cn 政策页：标题以"标 题：xxx"的形式躺在元数据表里
        m2 = re.search(r"标\s*题[：:]\s*([^\n<]{6,120})", getattr(tree, "raw", "") or "")
        if m2:
            txt = clean_title(_html.unescape(m2.group(1)))
            if _title_ok(txt):
                cands.append(txt)
    if not cands:
        return fallback
    return max(cands, key=len)


_DATE_META = re.compile(
    r"(?:发布时间|发布时间:|发布日期|日期|时间|pubDate|publishTime|PublishedTime)\D{0,6}"
    r"((?:19|20)\d{2}[-/年]\d{1,2}[-/月]\d{1,2})", re.I)


_DATE_ANY = re.compile(r"(?:19|20)\d{2}\D{0,2}(?:1[0-2]|0?[1-9])\D{0,2}(?:3[01]|[12]\d|0?[1-9])")
_URL_DATE = re.compile(r"/(20\d{2})[-/]?(\d{2})[-/]?(\d{2})/|/t(20\d{2})(\d{2})(\d{2})_|"
                       r"/(20\d{2})(\d{2})/content_\d+|_(20\d{2})(\d{2})(\d{2})\.")


def date_from_url(url):
    """党媒文章页的日期几乎都写在路径里，比页面文本可靠。"""
    m = _URL_DATE.search(url or "")
    if not m:
        return ""
    g = [x for x in m.groups() if x]
    return parse_date("-".join(g[:3])) or ""


def _plausible(d, today):
    """发布日期不能在未来，也不能早于 1990——党媒网站没有更早的存档页。"""
    if not d:
        return False
    return "1990-01-01" <= d <= today


def extract_date(tree, raw_html="", url="", today=None):
    """按可信度从高到低找发布日期，统一归一成 YYYY-MM-DD。

    绝不能拿整页文本跑一遍日期正则：党史文章正文里满是"1927年4月5日"这类
    历史日期，扫全文取到的第一个往往就是它——实测把一篇讲党史学科发展的
    近年文章标成了 1927-04-05，日期一错，按时间排序的材料全乱。
    """
    today = today or today_cn()
    for meta in tree.find_all_by(lambda n: n.tag == "meta"):
        prop = (meta.get("property") or meta.get("name") or "").lower()
        if prop in ("article:published_time", "pubdate", "publishdate", "weibo: article:create_at",
                    "publishdate", "og:release_date"):
            got = parse_date(meta.get("content", ""))
            if _plausible(got, today):
                return got
    got = date_from_url(url)
    if _plausible(got, today):
        return got
    # 日期栏一定在正文前面，只看头部
    head_text = tree.text()[:3000]
    head_html = (raw_html or "")[:20000]
    for hay in (head_text, head_html):
        m = _DATE_META.search(hay)
        if m:
            got = parse_date(m.group(1))
            if _plausible(got, today):
                return got
    for m in _DATE_ANY.finditer(head_text):
        got = parse_date(m.group(0))
        if _plausible(got, today):
            return got
    return ""


def links_matching(tree, pattern):
    """按正则过滤页面里的文章链接，返回 [{url,title}]，去重。"""
    rx = re.compile(pattern) if isinstance(pattern, str) else pattern
    seen, out = set(), []
    for href, text in iter_links(tree):
        if href in seen or not rx.search(href) or len(text) < 2:
            continue
        seen.add(href)
        out.append({"url": href, "title": text})
    return out
