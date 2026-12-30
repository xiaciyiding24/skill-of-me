# 故障排查与平台差异处理手册（v1.5.0）

> 按需加载：当采集/下载/报告/打包/知识库同步出现异常或结果为空时，按“现象 → 判断依据 → 解决步骤”排查。
> 第一步永远建议先跑：`python scripts/run_collection.py doctor --network`（检查依赖、浏览器、配置与连通性）。

## 一、结果为空或“成功 0 条”

### 现象：命令退出码为 0，但 `new=0`、`sources_failed` 很高
- **判断依据**：看终端输出的 `errors` 数组（`kind` 与 `message`）或 `<out>/state.json` 中 `per_source.*.last_error`。
  - `timeout` / `connection`：网络不通或需要代理。设置 `--proxy http://127.0.0.1:端口` 或 `HTTPS_PROXY` 环境变量；用 `--min-interval 3` 降低频率。
  - `http_4xx`（404）：目标机构官网改版或栏目 URL 失效。用 `sources list` 确认机构，再用 `sources add --name ... --type ... --url 新栏目URL` 覆盖更新。
  - `http_4xx`（429）：触发限流。程序已按 `Retry-After` 退避重试；若仍频繁 429，把 `--min-interval` 调到 5~10 秒、`--workers 2`。
  - `blocked`：WAF/反爬拦截或 robots 禁止。不要无限重试：
    - 确认是否 robots 规则拒绝（错误文本含 `robots.txt`）；尊重站点规则，换官方公开栏目或 RSS；
    - 若是平台反爬页（公众号环境异常、微博非 JSON），配置用户自有 Cookie 或改用 `import` 人工导入链接；
    - 若是官网 JS 空壳页面（抓到了 0 个链接但 `sources_ok` 正常）：改用 `collector: browser` 渲染页面再扫描链接。

### 现象：跑了 `--url` 却只得到链接没有图片/正文
- 检查是否加了 `--no-download` 或 `--no-detail-fetch`，或 `--download-kinds` 里漏了 `image`/`text`/`html`。
- 检查 `m.download_status` 是否为 `partial` 或 `failed`，并打开该素材对应的元数据卡 JSON（`materials/.../<标题>-<fp8>.json`），查看 `extra.assets` 中每一项的 `status` 和 `error` 原因。

## 二、平台特有问题

| 平台 | 典型现象 | 原因 | 解决办法 |
| --- | --- | --- | --- |
| 微信公众号 | `kind=blocked`，提示“环境异常”或“公众号页面未解析出正文” | 同一 IP 短时间抓取多篇文章触发微信风控；或链接是已删稿/图片消息单页 | 停止 10~30 分钟，降低 `--workers 1 --min-interval 5`；确认链接在普通浏览器可匿名打开；可先用 `--url-file` 只导几篇验证；图片单页可人工保存图片后用本地路径导入 |
| 微博 | `微博返回非 JSON` / 时间线 0 条 | 移动接口要求登录 Cookie 或触发风控 | 在环境变量设置 `WEIBO_COOKIE`，YAML `headers.Cookie: "${WEIBO_COOKIE}"`；或减少时间线页数 `max_pages: 1` |
| B站 | 空间接口 `code=-412` 或 `-403` | B站 WBI 风控/需要浏览器 Cookie | 降低采集频率，间隔几分钟再试；在 `headers.Cookie` 配 `${BILIBILI_COOKIE}`；单视频 `view` 接口通常不受影响，可改列 BV 链接 |
| B站 | 下载封面成功但视频没下载 | 默认策略不包含 `video`，且收集器 `download_video` 默认 false | 确有需要时同时设置 `options.download_video: true` 与 `--download-kinds html text image video`，并检查 `--max-file-mb` |
| 抖音 | `auth_required` / “抖音页面未返回公开作品数据” | 抖音网页端强制登录或弹滑块验证（产品设计不绕过） | 1) 配置 `${DOUYIN_COOKIE}` 重试；2) 装 Playwright 后改 `collector: browser`（配合自有 Cookie，`mode: detail`）；3) 用 WorkBuddy 浏览器插件/人工浏览拿到标题与封面，把链接与本地截图写入 CSV（`title,url,image`）后用 `--url-file` 导入 |
| 雪球 | `error_code=10022` 或“雪球返回非 JSON” | `xq_a_token` 失效或未获取成功 | 工具已自动重新访问首页预热并重试 1 次；仍失败则配置 `${XUEQIU_COOKIE}`（从已登录雪球的浏览器复制 Cookie） |
| 小红书/视频号/快手 | 默认找不到 collector 或返回空链接 | 这些平台强依赖 JS 渲染与登录态 | 用 `collector: browser`（详见 `platforms.md`）或人工导出链接后 `import`；`enabled: false` 的渠道不会自动运行 |

## 三、下载与打包问题

### 图片下载了但打不开 / 元数据提示 `blocked: 下载地址返回了 HTML 页面`
- 目标图床（非白名单 Referer 的私有 CDN）校验了 Referer 或返回了防盗链占位页。本工具对微信 `qpic.cn`、B站 `hdslb.com`、微博 `sinaimg.cn`、雪球 `imeda.com` 已自动设置平台 Referer。其它私有图床可在对应渠道 `headers` 中补正确的 `Referer`（注意 `headers_for` 会传给详情页请求，图片下载优先使用下载器的平台 Referer）。

### 报错 `too_large` 或磁盘占用过大
- 程序按流式块读取并先校验 `Content-Length`，超过 `--max-file-mb` 立即中断并关闭连接，**不会写入半截文件**。
- 缩小下载范围：`--download-kinds image document text`（不下载 html 或视频）或 `--max-images-per-item 3 --max-files-per-item 4`。
- 磁盘已被历史大包占满：手动删除不再需要的 `<out>/materials/**/files/` 旧目录后，运行 `python scripts/run_collection.py package --out <out>` 重新打包（注意：只删 `files` 不会清除数据库 `local_files` 记录，重新下载缺失文件用 `download` 子命令即可重新落盘）。

### `download` 子命令补下后文件数没有增加
- 同 URL 且文件仍在磁盘的记录会被**幂等跳过**（断点续传特性）。若本地文件被人为删了但数据库还记着 `local_files`，工具检测到文件不存在会重新下载。
- 若之前状态是 `partial/failed`，加 `--retry-failed` 明确重试；`--limit` 默认只处理 100 条，量大时调大 `--limit 1000`。
- `download` 命令默认只挑 `local_files` 为空的素材（加 `--retry-failed` 才包含部分失败的素材），确认你的筛选条件。

### zip 很大、想只打包元数据和报告
- `package --no-materials` 只打包 `素材明细.csv`、README、分析报告与 `analysis.json`（不打包 `materials/` 目录）。
- `make_zip` 使用 `.tmp` 临时文件写完后原子替换，若生成过程中强制终止，可能留下一个 `.zip.tmp` 文件，下次打包会自动覆盖清理，手工删除即可。

## 四、环境、编码与跨平台问题

1. **Windows 终端中文输出乱码（`UnicodeEncodeError: 'gbk' codec...`）**
   - 新版 CLI 已用 `json.dumps(..., ensure_ascii=False)` 输出中文。旧版 Windows PowerShell 代码页非 UTF-8 时，执行 `chcp 65001` 或设置 `$env:PYTHONIOENCODING="utf-8"` 后再运行。
2. **网页正文中文乱码**
   - 已按 `Content-Type charset` → HTML `<meta charset>` → 非 ISO-8859-1 的 `apparent_encoding` → `utf-8` → `gb18030` 顺序解码（很多银行老页面是 GBK 但未正确声明 header charset，现已自动回退 GB18030）。
3. **CSV 用 Excel 打开中文正常吗？**
   - 已使用 `utf-8-sig`（带 BOM）写入，Excel 双击可直接识别。同时做了公式注入防护（以 `= + - @` 开头的文本单元格前置 `'`），避免标题里含公式字符时触发 Excel 风险。
4. **SSL 证书错误（`kind=ssl`）**
   - 常见于企业内网代理（如公司安全软件做 HTTPS 中间人解密）或个别老旧金融站点证书链缺失。优先把内网根证书配给系统/Python，或临时用 `--no-verify-ssl` 验证是不是证书问题（仅排查用，公网长期采集不建议关闭）。
5. **同名机构覆盖后官网渠道“消失”**
   - 这是文档明确的“同名整条目覆盖”规则（见 `configuration.md`）。`sources add` 会生成只含单个渠道的 `institutions` 条目，会整体替换内置机构渠道——如果还想保留内置官网渠道，请改用 `user_sources.yaml` 手工把两条渠道都写进 `channels`（内置那条 + 新渠道），或在 `--config` 里维护完整名单。

## 五、退出码约定（CLI）

| 退出码 | 含义 |
| --- | --- |
| `0` | 命令正常完成（注意：`collect`/`all` 即使个别来源失败也返回 0，因为做了来源级失败隔离；须看 `stats.sources_failed` / `errors` 判断质量） |
| `1` | 业务失败（如 `sources add` 校验不通过、`kb push` 全部目标失败、`doctor` 核心检查未通过或 `--strict` 下可选依赖缺失、通用存储/IO 错误） |
| `2` | 参数、配置或输入文件错误（如缺少 `--name`、未知机构类型、配置文件不存在/YAML 语法错误、用户名单覆盖校验失败、权限不足） |
| `130` | 用户主动 `Ctrl+C` 中断（已完成数据与 `state.json` 均已落盘） |
