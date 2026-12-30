# 网文平台爬取参考

> ⚠️ **状态总览（2025-07 实测）**：笔趣阁聚合站为正文爬取主力（requests直爬，反爬低）；起点可搜索元信息；番茄需CDP；其余平台搜索接口均已下线。

## 平台状态一览

| 平台 | 域名 | 搜索 | 爬正文 | 元信息 | 反爬 |
|------|------|------|--------|--------|------|
| **笔趣阁(聚合站)** | www.xbiqugu.la | ⚠️ 接口下线 | ✅ 可爬 | ✅ | ⭐ |
| 起点中文网 | m.qidian.com | ✅ 可直搜 | ⚠️ 需Playwright | ✅ | ⭐⭐⭐ |
| 番茄小说 | fanqienovel.com | ⚠️ 需CDP | ⚠️ 需CDP | ⚠️ | ⭐⭐⭐⭐ |
| 纵横中文网 | www.zongheng.com | ❌ 404 | ⚠️ 部分 | ⚠️ | ⭐⭐ |
| 晋江文学城 | www.jjwxc.net | ❌ 改版 | ⚠️ | ⚠️ | ⭐⭐ |
| 飞卢小说 | b.faloo.com | ❌ 404 | ❌ | ❌ | ⭐⭐⭐ |
| SF轻小说 | book.sfacg.com | ❌ 域名失效 | ❌ | ❌ | ⭐⭐ |
| 刺猬猫 | www.ciweimao.com | ❌ 404 | ❌ | ❌ | ⭐⭐⭐ |
| QQ阅读 | book.qq.com | ❌ 404 | ❌ | ❌ | ⭐⭐ |

## 搜索接口信息

| 平台 | 搜索URL | 状态 | 备注 |
|------|---------|------|------|
| 起点中文网 | `https://m.qidian.com/search?kw={query}` | ✅ 可用 | 移动端，requests直搜 |
| 笔趣阁 | `https://www.xbiqugu.la/modules/article/waps.php?searchkey={query}` | ❌ 404 | 接口已下线，改用URL添加 |
| 番茄小说 | `https://fanqienovel.com/search?keyword={query}` | ⚠️ 需CDP | JS渲染 |
| 纵横中文网 | `https://so.zongheng.com/search?keyword={query}` | ❌ 404 | 已下线 |
| 晋江文学城 | `https://www.jjwxc.net/search.php?kw={query}&t=1` | ❌ 改版 | 结构变更 |
| 飞卢/SF/刺猬猫/QQ阅读 | 各自搜索URL | ❌ 404 | 均已下线 |

**笔趣阁搜索替代方案**：站内搜索接口下线后，可通过以下方式找书：
1. 浏览器打开 `https://www.xbiqugu.la/`，从首页/排行榜/分类找书URL
2. 用起点搜索找到书名，再去笔趣阁找同名书
3. 直接提供笔趣阁书URL用 `add-novel`

## 笔趣阁镜像列表

笔趣阁聚合站有多个镜像，域名经常变动。本工具预置以下镜像（见 `crawlers.py` 的 `BIQUGE_MIRRORS`）：

| 索引 | 名称 | 域名 | 实测状态(2025-07) |
|------|------|------|------------------|
| 0 | xbiqugu.la | https://www.xbiqugu.la | ✅ 可用（原xbiquge.la重定向到此） |
| 1 | xbiquge.la | https://www.xbiquge.la | ⚠️ 重定向到xbiqugu.la |
| 2 | biquwx.la | https://www.biquwx.la | ⚠️ 首页可访问，搜索404 |
| 3 | biquge.co | https://www.biquge.co | ❌ 超时 |

管理命令：
```bash
mirrors list     # 查看镜像列表
mirrors test     # 测试可用性
mirrors use N    # 切换镜像
```

镜像全部失效时，浏览器找到新笔趣阁域名，编辑 `crawlers.py` 的 `BIQUGE_MIRRORS` 添加。

## 反爬策略应对

| 反爬等级 | 策略 | 适用平台 |
|---------|------|---------|
| ⭐ | requests + 标准headers + gzip解压 | 笔趣阁 |
| ⭐⭐ | + cookie + 随机UA + 延时 | 纵横/晋江 |
| ⭐⭐⭐ | + 反爬检测 + 移动端降级 | 起点 |
| ⭐⭐⭐⭐ | CDP/Playwright 浏览器渲染 | 番茄 |

本工具默认纯 requests 轻量方案。Playwright 为可选依赖，启用方式：
```bash
pip install playwright && playwright install chromium
config set enable_browser true
```

## CDP / Playwright 说明

CDP (Chrome DevTools Protocol) / Playwright 通过真实 Chrome 浏览器访问网页，可：
1. 执行 JavaScript 渲染的动态内容（起点正文、番茄）
2. 模拟真实用户滚动、点击
3. 携带完整浏览器指纹

**何时需要**：
- 爬起点正文（JS渲染+VIP免费章节）
- 爬番茄小说
- 笔趣阁镜像全失效时的备选

**何时不需要**（默认）：
- 笔趣阁爬正文（requests即可）
- 起点搜索元信息（移动端可直搜）

## 章节内容解析规则

详见 [crawler_rules.md](./crawler_rules.md)。要点：

| 平台 | 目录selector | 正文selector |
|------|-------------|-------------|
| 笔趣阁 | `#list dd a` | `#content` |
| 起点 | JS渲染(需Playwright) | JS渲染+VIP |
| 纵横 | `.chapter-list a` | `.content` / `#chaptercontent` |
| 通用 | 含chapter/数字/.html的链接 | 依次尝试常见selector |
