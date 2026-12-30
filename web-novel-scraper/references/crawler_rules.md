# 爬虫解析规则参考

> 各平台目录页/正文页的 HTML 解析规则，供 `crawlers.py` 开发与调试参考。

## 笔趣阁聚合站（主力）

### URL 结构

```
详情页/目录页:  https://www.xbiqugu.la/{分类id}/{书id}/
章节正文页:    https://www.xbiqugu.la/{分类id}/{书id}/{章节id}.html
站内搜索(已下线): https://www.xbiqugu.la/modules/article/waps.php?searchkey={query}
```

### 目录页解析

- **目录selector**: `#list dd a`（每个 `<dd>` 含一个章节链接）
- **书名**: `#info h1`
- **作者**: `#info p`（文本形如"作    者：辰东"，注意"作"和"者"间可能有空格）
- **简介**: `#intro`

```python
# 目录页结构示例
<div id="list">
  <dl>
    <dt>正文</dt>
    <dd><a href="/134/134375/1.html">第1章 永夜</a></dd>
    <dd><a href="/134/134375/2.html">第2章 火泉</a></dd>
    ...
  </dl>
</div>
```

### 正文页解析

- **正文selector**: `#content`
- **段落分隔**: `<br>` 标签转换为换行

```python
# 正文页结构示例
<div id="content">
  第一段文字...<br><br>
  第二段文字...<br><br>
  ...
</div>
```

### 正文清洗

笔趣阁正文常含水印/广告，需清洗（见 `crawlers.py` 的 `WATERMARK_PATTERNS`）：

```python
WATERMARK_PATTERNS = [
    r'笔趣阁[^\n]*',
    r'www\.[a-z0-9]+\.(la|com|co|net|cc|org|info)[^\n]*',
    r'本章未完[，,].*?继续阅读[^\n]*',
    r'手机用户请浏览.*?阅读[^\n]*',
    r'一秒记住.*?[^\n]*',
    r'【1秒记住.*?】',
    r'\(本章未完[^)]*\)',
    r'百度搜索.*?最佳体验',
    r'最新网址.*?[^\n]*',
]
```

### gzip 注意

**关键**：笔趣阁服务器默认返回 gzip 压缩响应，而 `urllib` 不会自动解压。`crawlers.py` 的 `BaseContentCrawler.fetch` 已处理（检查 `Content-Encoding` 头并解压）。若新增镜像后拿到乱码，检查是否遗漏 gzip 解压。

## 起点中文网

### URL 结构

```
PC详情页:   https://www.qidian.com/book/{bid}/
移动端详情: https://m.qidian.com/book/{bid}/
移动端搜索: https://m.qidian.com/search?kw={query}
目录页:     https://www.qidian.com/book/{bid}/catalog  (JS渲染)
```

### 元信息解析

PC详情页 HTML 含 JSON 数据，可提取：
- 书名: `<h1>` 或 `"bookName":"xxx"`
- 作者: `<a class="writer">` 或 `"authorName":"xxx"`
- 简介: `<div class="book-intro">`

### 目录与正文

起点目录页与正文页均为 **JS 动态渲染**，requests 拿不到内容：
- 目录：需 Playwright 或调用起点 API
- 正文：免费章节部分可爬，VIP章节需登录态

**建议**：起点仅用于搜索发现，正文爬取用笔趣阁源。

## 纵横中文网

### URL 结构

```
详情页: https://www.zongheng.com/book/{bid}.html
目录页: 同详情页或 /show/chapter/{bid}
正文页: https://www.zongheng.com/chapter/{bid}/{cid}.html
```

### 解析规则

- 目录selector: `.chapter-list a` / `.bookChapter a` / `#chapterList a`
- 正文selector: `.content` / `#chaptercontent` / `.read-content`

## 通用解析（GenericCrawler）

对未特别适配的站点，`GenericCrawler` 用通用规则解析：

### 目录页

收集所有 `<a href>` 链接，筛选条件：
- href 含 `chapter`、`/数字`、`.html`
- 链接文本长度 2-60（像章节名）

### 正文页

依次尝试常见 selector：
```python
["#content", ".content", "#BookText", "#htmlContent",
 ".chapter-content", ".read-content", "#chaptercontent",
 "article", ".novel-content", "#bookContent"]
```
取第一个文本长度 >200 的节点。

## Playwright 爬虫

启用方式：
```bash
pip install playwright && playwright install chromium
config set enable_browser true
```

`PlaywrightCrawler` 用 headless Chrome 渲染页面，可拿到 JS 动态内容。适用于：
- 起点正文（免费章节）
- 番茄小说
- 任何 JS 渲染的网文页

```python
# 使用示例
from crawlers import PlaywrightCrawler
crawler = PlaywrightCrawler()
html, err = crawler.fetch("https://www.qidian.com/book/xxx/catalog")
# 拿到的是 JS 渲染后的完整 HTML，再用 bs4 解析
```

注意：Playwright 较重（~200MB），且速度慢于 requests。仅在 requests 拿不到内容时启用。

## 调试技巧

### 1. 验证镜像可用性
```bash
python scripts/novel_scraper.py mirrors test
```

### 2. 单步调试某书页
```python
import sys; sys.path.insert(0, "scripts")
from crawlers import BiqugeCrawler
c = BiqugeCrawler()
text, err = c.fetch("http://www.xbiqugu.la/134/134375/")
print(err or f"len={len(text)}")
# 解析目录
from crawlers import make_soup
soup = make_soup(text)
links = soup.select("#list dd a")
print(f"章节数: {len(links)}")
```

### 3. 检查正文清洗效果
```python
from crawlers import BiqugeCrawler, ChapterMeta
c = BiqugeCrawler()
cm = ChapterMeta(num=1, title="测试", url="http://www.xbiqugu.la/134/134375/1.html")
content = c.fetch_chapter(cm)
print(content[:500])  # 检查是否有水印残留
```

### 4. 编码问题

若返回乱码：
1. 检查 `Content-Encoding` 是否 gzip（需解压）
2. 检查 `Content-Type` 的 charset
3. 笔趣阁多为 utf-8，部分老站为 gbk

`BaseContentCrawler._decode` 已自动探测编码：先看 meta charset，再尝试 utf-8/gbk/gb2312/gb18030。
