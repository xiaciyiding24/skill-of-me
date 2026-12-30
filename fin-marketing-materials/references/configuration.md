# 配置、依赖与扩展开发参考（v1.5.0）

> 按需加载：修改来源 YAML、配置凭证/代理/SSL、排查 `user_sources.yaml` 覆盖行为，或编写自定义收集器时阅读。

## 一、依赖体系

### 核心依赖（`requirements.txt`，必须）
| 包 | 最低版本 | 用途 |
| --- | --- | --- |
| `requests` | 2.28 | HTTP 会话、Cookie 预热、流式下载、重试与超时 |
| `PyYAML` | 6.0 | `sources.yaml` / `user_sources.yaml` / `settings.yaml` 解析 |
| `matplotlib` | 3.6 | 中文图表 PNG 生成（自动适配微软雅黑/黑体/苹方/Noto Sans CJK） |
| `python-docx` | 0.8.11 | Word 报告生成，同时用于本地导入 `.docx` 文件的正文文本提取 |
| `Pillow` | 9.0 | 图表/图像基础支持 |

安装命令：`pip install -r requirements.txt`

### 可选依赖（`requirements-optional.txt`）
- `playwright>=1.40`：仅 `collector: browser` 需要。Windows/macOS 优先启动本机 Edge/Chrome（`channel="msedge"` → `"chrome"` → 自带 chromium），一般**不需要** `playwright install chromium`；系统无浏览器时执行 `playwright install chromium` 或 `--option browser_channel=...` 指定通道。
- `openpyxl>=3.1`：仅导入 `.xlsx` 清单需要；CSV/TSV/JSON/JSONL/TXT 使用标准库即可读取。
- `pypdf` / `beautifulsoup4`：预留的可选解析扩展；核心 `extract.py` 与 `downloader.py` 不依赖它们。

运行环境要求：**Python ≥ 3.10**（在 Python 3.13 上完整测试通过），Windows/macOS/Linux 跨平台（Windows 文件名非法字符与保留名已处理）。

## 二、配置文件与优先级

### 1. 全局参数优先级
**命令行显式参数 > `--settings xxx.yaml` 中的键 > 程序内置默认值**。

`settings.yaml` 支持键（完整带注释模板见 `config/settings.example.yaml`）：
`min_interval`、`timeout`、`retries`、`verify_ssl`、`proxy`、`respect_robots`、`download`、`download_kinds`、`max_file_mb`、`max_files_per_item`、`max_images_per_item`。

注意：
- `Pipeline.run(..., download=None)` 在未注入 downloader 时默认**不下载**（保护离线调用与旧集成）；CLI `collect`/`all` 默认**下载**（`--no-download` 关闭）。
- CLI `collect`/`all` 默认 `respect_robots=True`（`--no-robots` 关闭）；程序化 `HttpClient()` 默认 `respect_robots=False`。
- 程序化 `Pipeline.run(save_meta=False)` 会同时跳过下载（避免未落元数据时产生孤儿文件）。

### 2. 机构来源与用户名单（`config/sources.yaml` 与 `user_sources.yaml`）
- 内置 `config/sources.yaml`：95 家机构（20 fund + 15 wmc + 15 bank + 10 insurance + 10 edu_platform + 5 broker_am + 10 media + 6 regulator + 4 platform），内置文件建议不要手工改。
- 用户名单查找顺序：
  1. `--user-config` 显式指定；
  2. `--config` 指定时，优先找该配置文件同目录下的 `user_sources.yaml`（存在才用）；
  3. 默认 `config/user_sources.yaml`（首次 `sources add` 时自动创建，原子写入）。

用户名单 YAML 结构：
```yaml
disable: ["机构名A"]        # 停用内置或用户机构（disable 优先于同名覆盖）
institutions:
  - name: "机构名B"         # 与内置同名则整条目替换内置机构；新名字则追加新机构
    type: fund
    channels: [...]
```
> **重要边界（同名整条目覆盖）**：在 `user_sources.yaml` 中用与内置机构相同的名字新增渠道时，`institutions` 里该机构的 `channels` 会**整体替换**内置机构的所有渠道，不是只追加一条。若只想保留内置官网渠道再加公众号，请把内置的 `official_site` 渠道一并写进该机构的 `channels` 列表。

### 3. 机构类型与渠道枚举值
- `InstitutionType`（机构 `type`）：
  `fund`（公募基金）、`wmc`（理财子）、`bank`（银行）、`insurance`（保险公司）、`broker_am`（券商资管）、`media`（财经媒体）、`regulator`（监管/协会）、`platform`（平台渠道）、`edu_platform`（第三方投教平台）、`other`（其他/手工导入，v1.5 新增）。
- `Channel`（渠道 `channel`）：
  原有 `official_site / wechat / weibo / douyin / bilibili / xueqiu / tt_fund / ant_fortune / tx_licai / news_app / rss / search / other`；
  v1.5 新增 `xiaohongshu`（小红书）、`kuaishou`（快手）、`zhihu`（知乎）、`toutiao`（今日头条）、`video_account`（视频号）。
- `collector` 合法值：11 个内置收集器（`web rss search wechat weibo bilibili douyin xueqiu api browser import`）+ 所有已通过 `register_collector` 注册的自定义收集器。`spider` 等未注册名称会被校验拒绝。

### 4. ChannelSource（渠道条目）完整字段
```yaml
- channel: weibo              # 必填，合法渠道枚举
  collector: weibo            # 默认 web
  enabled: true               # 默认 true；false 时 sources list 仍展示机构但跳过该渠道采集
  start_urls: ["..."]         # 单个 URL/文本或字符串列表（web/rss 需非空）
  include_keywords: ["投教"]   # 非空时，候选标题/摘要须命中其一
  exclude_keywords: ["广告"]   # 可选：命中任一排除词的候选被过滤（v1.5 新增）
  note: "说明备注"
  headers:                    # 可选：自定义请求头/Cookie；值支持 ${ENV_VAR} 环境变量占位展开
    Cookie: "${WEIBO_COOKIE}"
    Referer: "https://weibo.com/"
  options:                    # 可选：收集器专属参数（也可以把未知顶层键直接写渠道上，自动归入 options）
    max_items: 30
    max_pages: 1
```
健壮性细节：
- `start_urls` / `include_keywords` / `exclude_keywords` 若误写成单个字符串（未加 `[...]`），加载时会自动包装成单元素列表。
- 渠道 YAML 里出现的未知字段（如 `max_links: 20`）不会导致 `ChannelSource(**c)` 抛 `TypeError`，而是自动并入 `options` 字典。
- `headers` 中值为空字符串或 `None` 的键会被忽略（不会把空 Cookie 发给服务器）。

## 三、凭证与环境变量清单

| 环境变量 | 用途 | 默认行为 |
| --- | --- | --- |
| `WEIBO_COOKIE` / `XUEQIU_COOKIE` / `DOUYIN_COOKIE` / `BILIBILI_COOKIE` / `WECHAT_COOKIE` / `XHS_COOKIE` | 对应平台自有 Cookie（在 `headers` 里以 `${VAR}` 引用） | 未设置则保持占位符原样（用户可据此发现变量名写错/未 export） |
| `IMA_OPENAPI_CLIENTID` + `IMA_OPENAPI_APIKEY` | `kb` 同步 ima 笔记/知识库 | 未配置时该目标报错但不影响其它知识库目标 |
| `DIFY_API_KEY` | `kb` 同步 Dify（需 option `dataset_id`） | 同上 |
| `NOTION_TOKEN` / `YUQUE_TOKEN` / `SIYUAN_TOKEN`（可选）/ `FLOMO_WEBHOOK` | 对应知识库适配器 | 同上 |
| `HTTP_PROXY` / `HTTPS_PROXY`（requests 原生支持）或 `FINMARK_PROXY` / `--proxy` | 网络代理 | `--proxy` 显式参数优先级最高 |

安全约定：代码不会在任何日志、报告、CSV、SQLite 或 `state.json` 中打印 Cookie 值（HTTP 错误消息只含状态码与接口业务提示）；`doctor` 对环境变量只输出 `true/false`（是否已设置）。

## 四、下载与归档存储结构

```
<out>/
├── index.db                     # SQLite（开启 WAL，timeout=30s，含指纹主键与多维索引）
├── state.json                   # 断点与运行统计（原子写入；每完成一个来源即保存，Ctrl+C 时 finally 再保存）
├── kb_state.json                # 知识库目标与幂等映射（kb 子命令产生）
├── materials/
│   └── <机构类型>/<机构>/<YYYY-MM>/
│       ├── <标题>-<fp8>.json     # 元数据卡（完整 to_dict，含 local_files、extra.assets、content_text）
│       └── files/<fp8>/         # 本条素材下载/导入的所有资产文件
│           ├── page.html        # 原始 HTML（若下载 kinds 含 html）
│           ├── body.txt         # 正文纯文本（若 kinds 含 text）
│           ├── cover.jpg        # 封面/首图
│           ├── image_2.jpg ...  # 正文图片（文件名由类型序号或原名净化生成，同素材内不重名）
│           └── main.pdf ...     # PDF 附件等
├── charts/*.png
├── analysis.json                # 分析结果（all 流程还含 run_stats）
├── 金融营销素材分析报告.docx
├── 金融营销素材交付包.zip        # 原子生成；包含 materials/（含 files/ 资产）、CSV、报告、analysis.json、README
└── 金融营销素材交付包_bundle/    # 打包暂存目录（CSV/README 副本）
```

- **文件名防碰撞**：元数据卡文件名附加 `m.fingerprint[:8]`（URL 指纹前 8 位），同月同机构同名标题不会互相覆盖；`safe_filename` 处理 Windows 保留名（CON/AUX/COM1 等）、控制字符和首尾空格/点号。
- **`Material.local_path` 与 `local_files` 的区别**：`local_path` 保持指向元数据卡 `.json`（兼容 v1.4 CSV/测试）；所有真实下载文件路径列表放在 `m.local_files`，结构化清单放在 `m.extra["assets"]`（每项 `{url, local_path, kind, bytes, mime, status, error}`）。`local_files` 也会导出在 CSV 倒数第二列（列名 `local_files`，`|` 分隔），原 12 列位置保持不变。
- **`download_status` 口径**：
  - `""`（空）：未执行下载（如 `--no-download` 或程序化默认）；
  - `ok`：无失败项（或未触发需下载的资源）；
  - `partial`：部分文件成功、部分失败；
  - `failed`：尝试过下载但全部失败（例如纯页面被 403 拦截）；
  - `skipped`：`DownloadPolicy(enabled=False)` 调用时标记。
  注意：**资产下载失败不会把素材本身 `status` 改为 `error`**——素材元数据有效即保留参与报告/CSV/知识库统计，只有下载清单记录失败项，方便用 `download` 子命令精准补下。
- **幂等补下**：`AssetDownloader` 遇到同 URL 且目标文件仍在磁盘上的成功记录会直接复用；状态汇总按每个 URL 的**最后一次**尝试结果计算（重试成功不会残留 partial）。

## 五、自定义收集器扩展指南

无需修改核心代码即可扩展平台采集器。利用 `finmark.collectors_base` 中的 `register_collector`：

```python
# my_collectors.py（可在调用 main() 前 import 执行注册）
from finmark.collectors_base import BaseCollector, CollectResult, SourceError, register_collector

@register_collector("my_custom")
class MyCollector(BaseCollector):
    # name 必须与注册键一致，保证 self.make_material 的 collector 字段正确
    name = "my_custom"

    def __init__(self, http=None):
        super().__init__(http)

    def fetch(self, institution, channel_source) -> CollectResult:
        # 用 self.http_get(url, channel_source) 自动合并 headers 且兼容测试替身
        # 返回 CollectResult(materials=[...], errors=[SourceError(...)])，单个源不要向外抛裸异常
        res = CollectResult()
        m = self.make_material(institution, channel_source, "标题", "https://example.com/1")
        m.extra["cover"] = "https://example.com/cover.jpg"  # 下载器会自动下载封面到 files/<fp8>/
        res.materials.append(m)
        return res
```

运行机制：
1. `register_collector("my_custom", MyCollector)` 把类/工厂函数写入全局 `COLLECTOR_REGISTRY`；
2. `SourceRegistry.validate()` 校验合法收集器时合并 `BUILTIN_COLLECTOR_NAMES` 与 `COLLECTOR_REGISTRY` 键，因此 `"my_custom"` 能直接写进 `sources.yaml` 而通过校验；
3. `build_collectors(http)` 在返回内置收集器字典后，把 `COLLECTOR_REGISTRY` 中的条目实例化并合并进返回字典（支持 `target(http=http, **kwargs)`、`target(http)` 或 `target()` 三种构造签名）；
4. 若在 `scripts/run_collection.py` CLI 子进程中使用外部自定义收集器，请先创建一个小的包装入口脚本，在其中 `import my_collectors` 完成注册后再调用 `finmark.cli.main()`（纯配置文件引用未注册的收集器名会被拒绝，这是预期保护）。

## 六、兼容契约（修改本 skill 代码时不得破坏）

仓库测试固化了以下公开契约（详见 `tests/test_v130.py`、`test_v120.py`、`test_storage.py`）：
1. 模块平铺命名：`finmark.collectors_base`、`collectors_web`、`collectors_rss`、`collectors_search`、`collectors___init__` 与 `kb_*` 路径必须继续可导入，不要搬入子包破坏导入路径。
2. `Channel` 中不要加入 `tiktok`（`test_sources.py` 用 `channel: tiktok` 测试非法渠道拒绝）；内置 `sources.yaml` 的机构总数与九类计数（95 = 20/15/15/10/10/5/10/6/4）被硬断言，扩充机构请通过 `user_sources.yaml` 或示例文件。
3. `Storage.save_meta` 返回并设置 `m.local_path` 为元数据卡相对路径；`Pipeline.run(save_meta=False)` 时 `local_path == ""`。
4. 仓库根目录内**不得残留**隐藏文件（含 `.gitignore` / `.DS_Store`）、`__pycache__`、`.pytest_cache` 及会话开始前生成的二进制文件（`.png/.jpg/.zip/.db/.docx` 等）——测试产物一律写到 `tmp_path` 或 skill 目录之外。入口脚本必须保留 `sys.dont_write_bytecode = True`。
