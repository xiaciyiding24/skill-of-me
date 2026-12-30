# 平台输入来源、鉴权差异与下载能力参考（v1.5.0）

> 按需加载：当需要配置某个具体平台渠道、排查某个平台报错、选择 Cookie 或替代采集路径时阅读本文件。
> 也可直接运行 `python scripts/run_collection.py platforms` 查看内置矩阵。

## 一、统一原则（合规边界）

1. 只采集**公开可读页面、公开 API 或用户自己提供 Cookie 的本人已登录内容**，不绕过验证码、滑块或登录墙。
2. 遇到反爬/登录墙时，收集器返回结构化错误（`SourceError.kind`）并继续处理其它来源，绝不伪造素材或正文。
3. 下载与采集同源同域限速（默认 2 秒/域，跨域并行互不阻塞），单文件默认上限 50MB，默认不下载完整版权视频流。
4. 文件著作权归原发布机构，仅供内部研究与竞品分析。

## 二、平台能力速查表

| 平台 | collector | 典型 channel 值 | 输入来源形态 | 鉴权/风控情况 | 默认可下载资产 | 关键 options |
| --- | --- | --- | --- | --- | --- | --- |
| 官网/通用网页 | `web` | `official_site` / `tt_fund` / `ant_fortune` / `tx_licai` | 列表页/首页 URL（本地 HTML 路径亦可） | 公开可读；部分站点有 WAF | HTML、正文 txt、正文图、PDF/Office 附件 | `max_links`, `fetch_detail`（CLI 控制） |
| RSS / Atom | `rss` | `rss` | feed.xml 地址 | 公开可读 | 缩略图/封面、enclosure 附件、正文文本 | `max_items` |
| 搜索发现 | `search` | `search` | 按机构名拼 query（无需 start_urls） | bing/baidu/sogou/so360 易触发验证码 | 元数据 URL，详情由下载器补抓 | `engine`, `query_template`, `site`, `max_results` |
| 微信公众号 | `wechat` | `wechat` | `mp.weixin.qq.com/s/...` 或 `/s?__biz=...` 链接、带链接的分享文案 | 公开文章直链多可读；频繁访问触发“环境异常”验证页 | 原始 HTML、正文 txt、封面与正文图（自动带 mmbiz Referer） | `max_items`, `headers.Cookie` |
| 微博 | `weibo` | `weibo` | `weibo.com/<uid>/<bid>`、`m.weibo.cn/status/<bid>`、用户主页 `weibo.com/u/<uid>` | 单条移动接口部分可匿名；时间线常需登录 Cookie | 正文 txt、原图 `large.url`、公开视频地址（可选） | `max_items`, `max_pages`, `container_id`, `user_ids` |
| 哔哩哔哩 | `bilibili` | `bilibili` | `bilibili.com/video/BV...`（含 av 号）、`b23.tv` 短链、`space.bilibili.com/<mid>` | 视频详情/封面公开；UP主空间走 WBI 签名，-412 需 Cookie | 封面海报图、简介 txt、元数据（完整视频流默认不下载） | `max_items`, `download_video`（默认 false） |
| 抖音 | `douyin` | `douyin` | `v.douyin.com` 短链、`douyin.com/video/<id>`、抖音分享口令 | 登录墙/滑块常见，**不绕过** | 公开可解析时的封面、文案 txt、视频地址（可选） | `max_items`, `headers.Cookie` |
| 雪球 | `xueqiu` | `xueqiu` | `xueqiu.com/<uid>/<sid>` 动态链接、`xueqiu.com/u/<uid>` 用户链接 | 自动访问首页预热 `xq_a_token`；400/401/403 或业务鉴权码自动重试 1 次 | 正文 txt、配图 | `max_items`, `max_pages`, `user_ids`, `status_ids` |
| JS 重渲染平台（小红书/视频号/快手/知乎等） | `browser` | `xiaohongshu` / `video_account` / `kuaishou` / `zhihu` / `other` | 页面 URL（列表页或单条详情页） | 取决于平台登录策略，可用自有 Cookie | 链接列表（links 模式）或页面图片/视频地址与正文（detail 模式） | `mode`(`links`/`detail`), `wait_ms`, `timeout_ms`, `headless`, `link_selector`, `browser_channel` |
| 通用 JSON API | `api` | `official_site` / `news_app` / `other` | JSON 接口 URL | 支持自定义 headers / Cookie / POST body | 封面图、可选详情页回抓（默认关闭详情回抓） | 见第四节 `api` 配置 |
| 多源导入 / 本地整理 | `import` | `other` 或自动识别 | URL、分享文案、本地图片/PDF/docx/html、CSV/JSON/XLSX 清单 | 本地文件无需网络；链接继承目标平台要求 | 本地文件复制归档、清单中图片/附件下载、链接平台路由富化 | `enrich`（默认 true）, `max_items`, `file` |

## 三、推荐替代工作流（强风控平台）

当目标平台（如视频号、小红书、抖音、公众号批量历史文章）在纯 HTTP 下频繁返回登录墙/验证码时，按以下降级路径组合使用，**不要反复重试硬撞**：

1. **本机登录态 Cookie 注入（用户自有账号）**
   - 浏览器正常登录后复制请求 Cookie，存入环境变量（不落盘明文）：
     - Windows PowerShell（当前会话）：`$env:WEIBO_COOKIE = "SUB=...; ..."`；持久化当前用户：`setx WEIBO_COOKIE "..."`（新开终端生效）。
     - macOS/Linux（bash/zsh）：`export WEIBO_COOKIE='SUB=...; ...'`。
   - 在渠道配置引用：`headers: {Cookie: "${WEIBO_COOKIE}"}`。工具支持 `${ENV}` 展开，不会把环境变量值打印到报告或错误日志。
2. **Playwright 浏览器渲染（`collector: browser`）**
   - 适合 JS 重度渲染且允许公开访问的页面。优先使用系统 Edge/Chrome，并将 `headers.Cookie` 注入浏览器上下文（仅限目标域名）。
   - 若遇滑块/扫码登录页：程序只如实记录超时/解析失败，应由人工在普通浏览器完成浏览后导出链接或页面 HTML 再导入。
3. **WorkBuddy / browser-use 插件或人工浏览 + `import` 导入（推荐人机协同）**
   - 让具备浏览器操控能力的插件正常打开页面、人工确认可见内容后收集链接列表（txt）或整理成 CSV（`title,url,publish_date,institution,image`）。
   - 运行 `collect --url-file result.csv` 进入统一去重、下载、分类、报告与知识库链路。
   - 海报/长图/视频截图类物料可直接把本地截图路径填进 CSV 的 `image` 或 `file` 列（或在 `file` 列给 PDF 路径），`--url-file` 导入时会原样复制归档；docx/txt 还会自动提取正文文本写入 `body.txt` 摘要。

## 四、重点收集器参数细节

### 1. `wechat`（微信公众号）
- 解析 `id="activity-name"` 标题、`js_content` 正文、`var ct`（Unix 秒时间戳，按 UTC+8 换算日期）、`var nickname`/`#js_name` 公众号名、`msg_cdn_url` 封面。
- 为避免重复请求微信，HTML 在收集器阶段已读取并保存在临时内存（落盘 `page.html`），下载器只下载图片与写 `body.txt`，**不会二次 GET 文章页**。
- 图片请求自动带 `Referer: https://mp.weixin.qq.com/` 绕过图片防盗链（合法静态资源防盗链而非登录墙）。
- 若开启视频/音频下载，微信文章内嵌腾讯视频播放器多为 iframe，无法直接作为 mp4 直链提取；建议下载封面与正文图后人工复核。

### 2. `weibo`（微博）
- `m.weibo.cn/statuses/show?id=<bid>` 获取单条；`weibo.com/<uid>/<bid>` 与 `m.weibo.cn/status/<bid>` 都会提取 `bid`。
- 长微博（`isLongText=true`）自动尝试 `statuses/extend` 展开全文，失败回退摘要文本。
- 时间线接口：`getIndex?containerid=107603<uid>`，当返回非 JSON 或 `ok=0` 时给出 `blocked`/`auth_required` 提示并附加 Cookie 指引。

### 3. `bilibili`（B站）
- 内置 WBI mixin key 与 `w_rid` 签名算法（参数过滤 `!'()*`，加 `wts` 后 MD5），用于 `x/space/wbi/arc/search` UP主视频列表；密钥缓存 1 小时。
- 单视频用 `x/web-interface/view?bvid=` 公开接口获取标题、简介、发布时间、封面 `pic`、cid。
- 完整视频涉及登录清晰度限制与著作权：默认只下载**封面 + 简介 txt**。若确认需要低清预览流，需同时设置 `options.download_video: true` 和 CLI `--download-kinds video`（`fnval=1` 请求 mp4 封装，体积仍受 `--max-file-mb` 限制）。

### 4. `douyin`（抖音）
- 从任意分享口令中用正则提取 `https?://` URL，去除中文标点尾部污染；短链跟随重定向提取 `aweme_id`。
- 解析 `<script id="RENDER_DATA">`（URL 编码 JSON）递归定位 `awemeId/desc/createTime/video` 对象，同时回退通用 og:title/meta 解析。
- 出现登录页、滑块参数 `captcha_verify`/`verify.zijieapi` 或无公开作品对象时返回 `auth_required` 或 `blocked`，不伪造素材。

### 5. `xueqiu`（雪球）
- `fetch` 开始先 GET `https://xueqiu.com/` 预热 Cookie（`xq_a_token`）。
- 若业务接口返回 HTTP 400/401/403 或 JSON `error_code`（如 10022 token 失效），自动重新预热并重试 1 次。
- 用户时间线 URL `xueqiu.com/<uid>` 与 `xueqiu.com/u/<uid>` 均可识别；纯数字 ID 也可通过 `options.user_ids` 指定（注意雪球用户 ID 不是股票代码，勿填 `SH600000` 这类代码到 user_ids）。

### 6. `api`（通用 JSON API）
- 支持 `method: GET/POST`、`params`（GET query 或 POST form）、`json_body`（POST JSON）。
- 字段映射支持**候选键**（逗号分隔，如 `title_key: title,name`）与**嵌套路径**（点分，如 `url_key: detail.url`、`list_path: data.result.list`）。
- `url_template` 支持 `{任意字段}` 占位（如 `url_template: "https://www.example.com/a/{articleId}.html"`，占位支持嵌套路径）。
- 日期自动识别 Unix 秒/毫秒、ISO8601、`YYYY-MM-DD`、`YYYY年M月D日`、RFC2822。

### 7. `import`（多源导入与清单规范）
- 自动路由域名：`mp.weixin.qq.com`→wechat、`bilibili.com`/`b23.tv`→bilibili、`douyin.com`→douyin、`weibo.com`/`weibo.cn`→weibo、`xueqiu.com`→xueqiu；其余 URL 作为通用网页进入统一详情抓取与下载。
- 若某链接平台富化失败（如抖音登录墙），且条目来自带显式 `title` 的清单或纯链接：会保留一条导入记录（标题取清单标题或“域名 素材（待提取标题）”），并把富化原因写入 `extra.import_enrich_error`、错误计入 `stats.errors`，让后续下载器尽力回抓或让用户补本地文件。
- **`.txt` / `.md` 输入消歧**：直接作为路径传入（`start_urls` 或 `--url`）时，若文件内容包含 `http(s)` 链接则按“每行/每段链接清单”解析，否则视为本地文本素材本身复制归档并提取正文；显式通过 `--url-file` 或 `options.file` 传入时一律按清单文件读取。
- **`sources add --header` 写法**：同时支持 `--header "Cookie=xxx"` 与 HTTP 习惯的 `--header "Cookie: xxx"`（值中可写 `${ENV}` 占位引用环境变量）。
- 清单支持中文列名，识别别名如下（大小写不敏感）：

| 标准字段 | 支持列名 | 说明 |
| --- | --- | --- |
| title | `title` / `标题` / `名称` / `name` / `headline` | 非空时视为显式标题，不被详情页标题覆盖 |
| url | `url` / `link` / `链接` / `网址` / `href` | 可为 http(s) URL，也可直接填本地文件路径 |
| publish_date | `publish_date` / `date` / `日期` / `发布时间` / `pubDate` | 自动归一为 `YYYY-MM-DD` |
| summary | `summary` / `摘要` / `简介` / `desc` | 覆盖/补充摘要 |
| local_file | `local_file` / `file` / `filepath` / `本地文件` / `文件路径` / `海报路径` | 本地文件路径（图片/PDF/docx/txt/mp4 等），直接复制归档 |
| image | `image` / `cover` / `海报` / `封面` / `图片` | 本地图片路径（复制）或 http(s) 图片 URL（下载） |
| institution | `institution` / `机构` / `机构名称` | 覆盖该条素材归属机构 |
| institution_type | `institution_type` / `机构类型` | 必须为合法枚举值（fund/wmc/bank/.../other） |
| channel | `channel` / `渠道` | 必须为合法渠道枚举值 |

## 五、统一错误分类口径（SourceError.kind / FetchError.kind）

| kind | 触发条件 | 默认是否重试 | 处理建议 |
| --- | --- | --- | --- |
| `timeout` | 请求超时、读取超时 | 是（最多 retries 次） | 增大 `--timeout` 或降低 `--workers` |
| `connection` | DNS 失败、连接拒绝、TLS 握手非证书类失败 | 是 | 检查网络/代理（`--proxy` 或 `HTTPS_PROXY`） |
| `ssl` | 证书过期/自签/链不完整（SSLError） | 否 | 确认域名无误后排查证书；内网临时测试可 `--no-verify-ssl` |
| `http_4xx` | 404/429 等非 401/403/418/461 的 4xx（429 带 Retry-After 重试） | 404 否；429 是 | 404 说明链接失效或需登录跳转，从名单剔除或修正 |
| `http_5xx` | 500/502/503 等服务端错误 | 是 | 稍后重试 |
| `blocked` | HTTP 401/403/418/461、robots 禁止、反爬验证页、防盗链返回 HTML、雪球/微博鉴权拦截 | HTTP 403 会退避重试；页面风控不重试 | 停止对该站高频请求；配置 Cookie、换用 `browser` 或人工导入 |
| `auth_required` | 抖音/微博/雪球明确返回需要登录的业务码或登录页特征 | 否 | 在环境变量配置有效 Cookie，或改用人工/浏览器导入 |
| `too_large` | Content-Length 或流式读取超过 `max_file_mb` | 否 | 增大 `--max-file-mb` 或放弃该大文件（不影响元数据入库） |
| `redirect` | 重定向链过长（超过 requests 默认 30 次） | 否 | 检查短链是否陷入循环跳转 |
| `parse` | XML/JSON 解析失败、正文提取为空、链接不含作品 ID | 否 | 检查 `list_path` 映射或目标页结构是否改版 |
| `platform_error` | B站 API 非 0 业务码（非风控类）、微博 `ok=0` 非登录类 | 否 | 结合 message 中 API code 判断（如稿件已删除） |
| `dependency` | 缺少 Playwright / openpyxl 等可选依赖 | 否 | 按提示 `pip install playwright openpyxl`（或看 `requirements-optional.txt`） |
| `config` | 未提供 start_urls、机构类型/渠道值非法、未识别到 URL 或本地文件 | 否 | 按错误文本修正配置或命令参数 |
| `file_not_found` | 导入的本地文件路径不存在 | 否 | 核对本地路径与转义（Windows 推荐正斜杠 `D:/...`） |
| `no_collector` | YAML 中写了未注册的 `collector`（绕过 YAML 校验直接构造 Pipeline 时） | 否 | 检查收集器名拼写或先用 `register_collector` 注册 |
| `exception` | 收集器未预期的运行时异常 | 否（来源隔离） | 查看 `state.json` 中 message；不会拖垮其他来源 |
