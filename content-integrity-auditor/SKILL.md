---
name: content-integrity-auditor
display_name: 内容合规审计师
display_name_en: Content Integrity Auditor
description_zh: "内容合规审计师：一站式检查文本/图像/视频/音频/专利设计图/源代码的原创性、AI 生成概率、字体与元素版权、隐私泄露、虚假信息、深度伪造与跨境合规，覆盖中国方正字体/CNKI/国知局与国际 USPTO/EPO/WIPO/KIPO。"
description_en: "One-stop content compliance auditor for text, images, video, audio, patent designs and source code: originality, AI-generation probability, font and element copyright, privacy leaks, misinformation, deepfakes and cross-border compliance — covering China (FangZheng fonts, CNKI, CNIPA) and international offices (USPTO/EPO/WIPO/KIPO)."
description: >
  内容合规审计师：一站式检查文本/图像/视频/音频/专利设计图/源代码的原创性、
  AI 生成概率、字体与元素版权、隐私泄露、虚假信息、深度伪造、搜索引擎优化（SEO）垃圾内容、
  源代码许可证、音频合规、跨境合规及专利新颖性。覆盖中国（含方正字体/CNKI/国知局）、
  国际（USPTO/EPO/WIPO/JPO/KIPO）、港澳台主流版权方与专利局。
  触发词：查重, 原创性, AI 检测, 字体版权, 元素版权, 图片版权,
  视频版权, 音乐版权, 字幕字体, 专利查新, 专利新颖性, 侵权检测,
  内容合规, 内容审计, 原创检查, 隐私泄露, 虚假信息,
  深度伪造, 音频合规, 源代码许可, 开源合规, 跨境合规, SEO垃圾内容。
  也适用于发布前核验内容合规性，或检查内容是否侵犯他人权利。
  v2.1.2: 测试优化完善 — 修复旧版 jieba(0.34) 无 lcut 导致 11 个测试集体崩溃（能力探测退化 cut）；
  全部 11 个脚本补齐 sys.dont_write_bytecode 防护（CLI 直跑盲点）；新增 11 例回归测试（jieba 兼容 5 + 字节码守卫 1 + 交付守卫 4 + 工具 1），
  版本同步测试改为动态解析 SKILL.md 防漂移。全模块测试通过 (93/93)。
  v2.1.1: 二进制/隐藏文件 hot-fix — 清理残留 .pyc + __pycache__ + .pytest_cache，新增 cli_clean_pyc.py 一键工具，全文档统一"skill 包内严禁文件"原则 (上传门禁修复)。
  v2.1.0: 新增广告法违禁词/绝对化表述检测 + 图片版权字段结构化提取。全模块测试通过 (82/82)。
version: 2.1.2
author: meng24
license: MIT
metadata:
  hermes:
    tags: [Copyright, AI-Detection, Originality, Patent, Font, Image, Video, Music, Audio,
           Privacy, Deepfake, License-Compliance, Cross-Border, SEO-Spam]
    related_skills:
      - web-data-collector
      - document-skills:docx
      - document-skills:pdf
      - video-analyzer
      - generative-ui
    category: compliance-audit
    requires_toolsets: [web, python]
---

# 内容合规审计师（content-integrity-auditor）v2.1.2

> **一句话定位**：把"原创性 / AI 痕迹 / 字体 / 元素 / 图像 / 音乐 / 视频 / 专利 /
> 隐私 / 虚假信息 / 深度伪造 / SEO / 广告法合规 / 源代码 / 音频 / 跨境合规"集中到一条流水线，
> 给出可执行的合规报告。**93 项测试全面通过**。

---

## 🆕 v2.1.2 测试优化完善日志（2026-08-27）

本轮为**测试优化完善**：基线跑测发现 11 个测试在特定环境下集体崩溃，主动审查又发现交付防护盲点与版本漂移，全部修复并补齐守卫测试。

### 主要修复与优化

| # | 类型 | 变更 |
|---|------|------|
| 1 | 🐛 修复 | `words()` 直调 `jieba.lcut`（jieba≥0.39 才有），旧版 jieba（如 0.34）下抛 `AttributeError` 导致 11 个测试集体失败 → 改为能力探测：有 `lcut` 用 `lcut`，否则退化 `list(jieba.cut(...))`；`import jieba` 成功后再校验 `hasattr`，无可用 API 时 `HAS_JIEBA=False` 走正则退化路径 |
| 2 | 🛡️ 加固 | 全部 11 个 `scripts/*.py` 补齐 `sys.dont_write_bytecode = True`（此前仅 3 个脚本有，`python scripts/text_checker.py` 等 CLI 直跑不经过 conftest，`__pycache__` 必然复发） |
| 3 | 🛡️ 加固 | `tests/conftest.py` 新增启动清理：收集前先 `rmtree` 历史遗留的 `__pycache__`/`.pytest_cache`，双端夹击（启动清 + 会话结束清） |
| 4 | 📝 同步 | `report_builder.VERSION` 从 2.0.5 升到 2.1.2，与 SKILL.md 对齐（此前漂移三个版本无人发现） |
| 5 | ✅ 测试 | 版本同步断言从写死 `"2.0.5"` 改为动态解析 SKILL.md frontmatter，升版不再需要改测试 |

### 新增测试（`tests/test_v212.py`，11 例）

| 分组 | 用例 | 拦截的回归 |
|------|------|-----------|
| jieba 兼容 | `test_words_with_old_jieba_no_lcut` | 旧版 jieba 无 lcut 时 `words()` 抛 AttributeError（本次基线 11 失败的根因） |
| jieba 兼容 | `test_words_with_new_jieba_lcut` / `test_words_without_jieba_fallback` | 新版 lcut 路径与无 jieba 正则退化路径各自可用 |
| jieba 兼容 | `test_words_pure_symbols_no_junk_tokens` | v2.1.0 的纯符号过滤在三条路径上行为一致 |
| jieba 兼容 | `test_originality_and_run_survive_old_jieba` | 旧版 jieba 下 `_self_test()` 端到端不崩 |
| 字节码守卫 | `test_all_scripts_have_bytecode_guard` | 任何新脚本忘加 `dont_write_bytecode` 立即失败 |
| 交付守卫 | `test_no_pyc_or_pycache_in_package` / `test_no_pytest_cache_in_package` / `test_no_hidden_files_in_package` / `test_no_binary_artifacts_in_package` | 历史遗留 `.pyc`/`__pycache__`/`.pytest_cache`/隐藏文件/二进制产物入包（平台拒收项）；会话内被强制生成的字节码由时间戳过滤 + 会话结束清理兜底 |
| 工具 | `test_cli_clean_pyc_dry_run_keeps_files` | `cli_clean_pyc.py --dry-run` 只打印不误删 |

### 运行测试

```
python -m pytest tests/ -q    # 93 passed
```

---

## 🆕 v2.1.1 hot-fix 日志（2026-08-11）

**仅修复"上传门禁"，无功能变更。** 本日反复打包时平台同时拒收以下残留：

```
不支持的文件类型: image_checker.cpython-311.pyc （禁止上传二进制文件）
不支持的文件类型: text_checker.cpython-311.pyc   （禁止上传二进制文件）
不支持的文件类型: conftest.cpython-311-pytest-9.1.1.pyc （禁止上传二进制文件）
```

### 主要修复

| # | 类型 | 变更 |
|---|------|------|
| 1 | 🧹 清理 | 物理删除 `scripts/__pycache__/`（含 image_checker/text_checker 两个 `.pyc`）、`tests/__pycache__/`（含 conftest 的 `.pyc`）、顶层隐藏目录 `.pytest_cache/` |
| 2 | 🆕 工具 | 新增 `scripts/cli_clean_pyc.py`（`--dry-run` 仅打印；支持 `--root` 指定路径），递归清理 `.pyc` / `__pycache__` / `.pytest_cache`，自带 `sys.dont_write_bytecode` |
| 3 | 🛡️ 防再写 | `db_manager.py` 顶部补 `sys.dont_write_bytecode = True`（`menu_router.py` / `tests/conftest.py` 原本就有，进程级开关，子模块继承） |
| 4 | 🪝 自动清 | 新增 `pytest.ini` 配置 `-p no:cacheprovider`；`tests/conftest.py` 同时设环境变量 `PYTHONDONTWRITEBYTECODE=1` + 加 `pytest_sessionfinish` hook，跑完测试瞬间自动 `rmtree` `.pytest_cache` 和 `__pycache__` |
| 5 | ⚠️ 治本失败兜底 | pytest 内部用 `importlib._bootstrap_external._write_pycs_to_dir` 强制写字节码，绕过了 `sys.dont_write_bytecode` 和 `-p no:cacheprovider`；治本不可能，必须治标（事后清） |

### Skill 包内严禁文件清单（通用原则，跨 skill 适用）

下列文件/目录**严禁**出现在 skill 包内，否则会被平台上传闸刀拦截：

| 类型 | 原因 |
|------|------|
| `*.pyc` / `__pycache__/` | Python 自动生成的字节码缓存，平台视为二进制 |
| `.pytest_cache/` | pytest 生成的隐藏目录（**任何以 `.` 开头的隐藏文件/目录都禁**） |
| `*.docx` / `*.doc` / `*.pdf` | 输出文档默认应落临时目录，按需产出 |
| `*.pptx` / `*.xlsx` | 同上 |
| `*.png` / `*.jpg` / 图表 PNG | 同上 |
| `*.db` / `*.sqlite` / `*.sqlite3` | 默认 DB 路径应指向 `tempdir` / 环境变量 |
| `.gitignore` | 隐藏文件被拒（如已生成应转入 SKILL.md 说明） |

### 一键清理

> **自动化策略**：跑 `python -m pytest tests/ -q` 后 `tests/conftest.py` 的
> `pytest_sessionfinish` hook 会自动 `rmtree` `.pytest_cache` 和 `__pycache__`，
> 保证测试结束瞬间包内无残留。下面的 `cli_clean_pyc.py` 是兜底脚本（手动/打包前用）。

```bash
python scripts/cli_clean_pyc.py                 # 实际删除（手动兜底）
python scripts/cli_clean_pyc.py --dry-run       # 仅打印命中项
python scripts/cli_clean_pyc.py --root ../..    # 指定 skill 根目录
```

### 运行测试

```
python -m pytest tests/ -q    # 82 passed
```

---

## 🆕 v2.1.0 优化日志（2026-08-11）

内容与版权审核能力增强:

| # | 类型 | 变更 |
|---|------|------|
| 1 | 🆕 内容 | **广告法合规检测**(`advertising_law_check`)：广告法第九条/第十七条违禁词与绝对化表述(最/第一/顶级/唯一/百分百/根治/包治百病/祖传秘方/零风险等)，含报道/转述/有依据比较等豁免上下文判定。数据 `data/ad_law_words.json` |
| 2 | 🆕 版权 | **图片版权字段结构化提取**：`check_metadata` 新增 `copyright_info`，结构化抽取 EXIF/PNG tEXt 的 Artist/Copyright/OwnerName/Credit/Software 等字段，给出 `copyright_verdict`(complete/missing) |
| 3 | 🐛 修复 | `words()` 纯符号文本在 jieba 下被切成大量单字符 token，导致原创性/AI/SEO 误判 → 过滤无意义 token，jieba/无 jieba 两条路径一致 |
| 4 | 🐛 修复 | `run()` 空 cfg 时商标库路径为空串导致打开目录报错 → 默认使用 skill 自带数据目录；`trademark_scan` 增加 is_file 守卫 |

### 运行测试
```
python -m pytest tests/ -q    # 82 passed
```

---

## 🆕 v2.0.5 优化日志（2026-07-29）

本轮为代码质量与可维护性优化，无功能变更。**72 项测试全部通过**。

### 主要优化

| # | 类型 | 变更 |
|---|------|------|
| 1 | 缓存清理 | 删除 `scripts/` 和 `tests/` 下的 `__pycache__/` 目录及所有 `.pyc` 文件（平台禁止上传二进制文件） |
| 2 | 测试规范化 | `test_smoke.py` 11 个测试函数从返回 dict 改为使用 `assert` 断言，消除 `PytestReturnNotNoneWarning` |
| 3 | 未使用导入 | 移除 `text_checker.py` 中未使用的 `Iterable` 导入；移除 `image_checker.py` 中未使用的 `re` 导入 |
| 4 | 版本号统一 | 所有文件版本号统一为 `2.0.5`（`report_builder.VERSION`、`SKILL.md`、`README.md`） |
| 5 | 跳过 pytest_cache | `pytest.ini` 配置 `-p no:cacheprovider`；`conftest.py` + `menu_router.py` 设置 `sys.dont_write_bytecode = True` |

### 测试变更

- `test_smoke.py` 从 11 个函数返回 dict 模式改为标准 pytest 断言模式（保持 11 个测试）
- `test_docx_pdf_v203.py` 和 `test_regression_v204.py` 无变更

### 运行测试

仍为 72 个测试，一次全跑：

```bash
cd content-integrity-auditor
python -B -m pytest tests/ -v
```

---

## 🆕 v2.0.4 修复日志（2026-07-29）

本轮共修复 20+ 个问题，覆盖综合检查、跨境合规、文本评级、隐私检测与图像/音频/视频健壮性。
**46 项测试全部通过**（11 烟雾 + 8 隐私 + 9 音频 + 9 回归 + 9 文档导出）。

### 主要修复

| # | 模块 | 问题 | 修复 |
|---|------|------|------|
| 1 | 综合检查 | `checks` 结构不一致导致综合检查崩溃 | 统一各检查项返回结构，异常项单独跳过 |
| 2 | 跨境合规 | `cross_border` 报告结构字段缺失/错位 | 修复报告结构与字段映射 |
| 3 | `text_checker` | `overall_risk` 未纳入原创性与 AI 概率结果，文本评级漏项 | 原创性/AI 概率参与总评级汇总 |
| 4 | 隐私检测 | validator 为死数据（未真正执行），脱敏模板未生效 | 落地 Luhn（银行卡）、身份证校验和、日期范围校验；脱敏模板实际应用于报告 |
| 5 | 图像检查 | SVG 解析、OCR 缺失时崩溃 | SVG/OCR 不可用或异常时优雅降级 |
| 6 | 哈希计算 | 大文件一次性读入内存 | 改为分块哈希 |
| 7 | 广告合规 | 广告词正则误匹配词边界外文本 | 收紧广告词边界 |
| 8 | 专利检索 | 专利局名称别名不识别 | 补充专利局别名映射 |
| 9 | 版本号 | 各文件版本号不一致（2.0.1/2.0.2/2.0.3 混用） | 统一为 2.0.4 |
| 10 | 报告交付 | DOCX/PDF 作为附件发送时被平台拦截（禁止二进制文件） | 代码层强制：`build()` 生成 DOCX/PDF 时必同时写同名 Markdown 副本，命令行输出交付提示；文档新增"交付策略"：默认只交付 Markdown，二进制仅存本地 `reports/` 并告知路径，勿以附件发送 |

### 运行测试

```bash
cd content-integrity-auditor
python -B tests/test_smoke.py                         # 11 个烟雾测试
python -B -m pytest tests/test_privacy.py -v          # 8 个隐私测试
python -B -m pytest tests/test_audio.py -v            # 9 个音频测试
python -B -m pytest tests/test_regression_v202.py -v  # 9 个回归测试
python -B -m pytest tests/test_docx_pdf_v203.py -v    # 9 个 DOCX/PDF 测试
python -B -m pytest tests/ -v                         # 一次性跑全部 72 个
```

---

## v2.0.3 修复日志（2026-07-29）

### 🐛 DOCX 中文显示方框
**症状**：用 Word 打开生成的 `.docx` 报告，中文段落显示为方框/问号。
**根因**：python-docx 默认未设 `eastAsia` 字体，依赖 Word 主题字体；若用户 Word 没装主题字体就显示方框。
**修复**：
1. 显式设置全局 `docDefaults/rPrDefault` 的 `eastAsia=SimSun`
2. 每个 `run` 都调用 `_set_run_cjk_font()` 设置 `ascii/eastAsia/hAnsi/cs=SimSun`
3. 标题用 `SimHei` 黑体，正文用 `SimSun` 宋体

### 🐛 PDF 中文显示 'n' 或方框
**症状**：用 `pdfplumber` 提取生成的 PDF 文本，中文全变成 `n`（如 `nnnn`），用户看到的是方框。
**根因**：reportlab 默认字体 Helvetica/Times 不支持 CJK，未注册 CID 中文字体。
**修复**：注册 `STSong-Light` CID 字体（reportlab 自带，无需外部 ttf），创建 4 个自定义 ParagraphStyle（Title/Heading2/Heading3/BodyText），全部用 `STSong-Light`。如果注册失败则降级到默认样式并打印告警。

### 🐛 None 值显示为 "None"
**症状**：报告字段为 `None` 时，DOCX/PDF 中显示字面字符串 `None`。
**修复**：新增 `_str_or_empty()` 工具函数，None 一律转空串。

### 🐛 异常检查项阻塞整篇报告
**症状**：`report["checks"]` 中某项是字符串而非 dict 时，`isinstance(check, dict)` 检查能跳过但 `for k, v in check.items()` 后续步骤仍可能崩溃。
**修复**：每个检查项用 `try/except` 包裹，单独失败仅跳过该项，整篇报告继续生成。

### 🐛 HTML/XML 特殊字符可能破坏结构
**症状**：报告字段含 `<script>`、`<`、`>`、`&`、`"`、`'` 时，DOCX/PDF 可能显示异常或结构破坏。
**修复**：
- DOCX：python-docx 内部已转义，确保不传原始 HTML 字符串
- PDF：用 `_safe()` 工具函数对所有字段做 HTML 转义（包括风险标签）

### ✅ 测试覆盖
新增 `tests/test_docx_pdf_v203.py`，9 个测试用例全部通过：
- DOCX 默认字体 eastAsia=SimSun 设置
- DOCX 中文字符保留正确
- PDF 注册 STSong-Light CID 字体
- PDF 中文文本可正确提取（修复前是 'n'）
- None 值兜底为空串（不泄露 "None"）
- DOCX/PDF 正确转义 HTML 特殊字符
- 异常检查项不阻塞整篇报告
- checks 为 list 时优雅处理

---

## v2.0.2 更新日志（2026-07-28）

### 问题修复（基于 v2.0.1 用户的回归发现）

| # | 模块 | 问题 | 修复 |
|---|------|------|------|
| 1 | `text_checker.run` | `overall_risk` 升级逻辑使用 `count >= 2 or "x" in list` 导致单 `or` 短路——任何 orange 项都会跳过数量判断直接升级 | 改为明确的"≥2 个 orange"或"1 orange + ≥2 yellow"才升级到 orange |
| 2 | `audio_checker.run` | 语音识别不可用时 `ad_compliance_check(asr_text if asr_text else input_path)` 退化成拿文件名冒充内容，导致永远返回 ok（假阴性） | 改为 语音识别不可用时显式 `available=False`，注明原因 |
| 3 | `text_checker.detect_language` | 函数返回 `char_counts` 而文档字符串描述的是 `details`，文档与实现不符 | 同时返回 `details` 键（保持向后兼容） |
| 4 | `audio_checker.bgm_match` | 空字符串路径 `Path("")` 在 Windows 上解析为 `Path(".")`，调用 `.open()` 抛 `PermissionError: [Errno 13]` | 在打开文件前显式拒绝空/纯空白字符串 |

### 新增测试覆盖

`tests/test_regression_v202.py` 提供 9 个回归测试，每次升级前自动跑：

- `test_overall_risk_single_orange_with_yellows` — 修复 #1
- `test_audio_run_ad_compliance_graceful_when_asr_unavailable` — 修复 #2
- `test_detect_language_returns_details_key` — 修复 #3
- `test_detect_language_empty_string` / `test_detect_language_pure_english` / `test_detect_language_mixed` — 边界条件
- `test_overall_risk_clean_text_stays_green` — 修复 #1 反向证明（干净文本不会被误升）
- `test_text_run_handles_empty_input` / `test_audio_run_handles_zero_byte_file` — 健壮性

### 运行测试

```bash
cd content-integrity-auditor
python -B tests/test_smoke.py                    # 11 个烟雾测试
python -B -m pytest tests/test_privacy.py -v     # 8 个隐私测试
python -B -m pytest tests/test_audio.py -v       # 9 个音频测试
python -B -m pytest tests/test_regression_v202.py -v  # 9 个 v2.0.2 回归
python -B -m pytest tests/test_docx_pdf_v203.py -v    # 9 个 v2.0.3 docx/pdf
python -B -m pytest tests/ -v                    # 一次性跑全部
```

---

## ⚡ 执行模式（重要：先读这里）

本技能 设计为**双模式运行**，加载后按当前环境自动选择：

| 模式 | 条件 | 行为 |
|------|------|------|
| **智能体自执行模式**（默认） | 无 Python 环境或脚本目录不可达 | 你（智能体）按本文档中的方法论指令**自行推理执行**所有检查 |
| **Python 加速模式** | `scripts/` 目录存在且 Python 可用 | 对结构化任务（文字识别（OCR）/哈希/元数据提取）调用 Python 脚本加速，语义分析仍由智能体完成 |
| **混合模式**（推荐） | Python 可用但不完全 | Python 做数据提取，智能体做语义判断和报告撰写 |

**自执行模式规则**：
- 不要尝试运行不存在的脚本
- 按下方各节中的"智能体自执行步骤"逐项检查
- 每项检查基于文本分析、逻辑推理和联网搜索（如果可用）
- 输出格式遵循下方的报告模板

---

## 何时使用

调用本技能（输入 `/content-integrity-auditor` 或描述"帮我查重"/"检测一下侵权"/"检查隐私"/"合规审计"等），适用于：

### 原有场景
- 发布前**新闻、公众号、科研论文、综述**的原创性 + AI 痕迹 + 引用规范性核查
- PPT/海报/短视频/封面/适配素材里的**字体、标识、IP 形象**溯源
- **产品/包装/界面设计图**的元素版权核查（视觉中国/站酷/Unsplash/品牌素材）
- **发明/实用新型/外观设计**的新颖性与创新性评估
- **视频字幕字体**与 **背景音乐版权**专项检查
- 多内容混合（图文 + 视频 + 设计图）的**综合合规审计**
- 出具可直接提交法务/编辑/导师的 **Markdown / DOCX / PDF / HTML** 报告

### v2.0 新增场景
- **隐私信息泄露检测**：身份证号、手机号、银行卡号、邮箱、地址、IP 等
- **虚假/错误信息识别**：谣言模式、伪科学、阴谋论、情绪操控内容
- **深度伪造检测**：AI 换脸、语音合成、深度伪造视频指标
- **独立音频合规审计**：背景音乐版权、语音合成、广告响度、声纹冒用
- **源代码/软件许可证合规**：GPL 传染性、许可证冲突、依赖扫描
- **跨境/平台合规**：GDPR/CCPA/中国数据安全法/平台特定规则
- **SEO 垃圾内容检测**：关键词堆砌、隐藏文字、低质量自动生成

不适用：
- 法律意见书（仅做事实核查，不替代律师）
- 软件源代码查重（建议专用工具如 Moss/JPlag）
- 训练数据清洗 / 模型评估
- 实时直播内容审核（本技能 为离线批处理模式）

---

## 核心原则

1. **可执行 > 完美**：能 5 分钟给到一份"够用"报告，比等 30 分钟一份"权威"报告更有价值
2. **本地推理 + Web 补充**：智能体先按本文档方法论推理，需要外部验证时使用联网搜索
3. **概率而非判决**：AI 检测、新颖性评分均为启发式估计，必须在报告中标注"启发式 / 非定论"
4. **每条结论给证据**：附原文片段、URL、文件名、对比分析；无证据不下结论
5. **风险五档扩展**：🟢绿 / 🟡黄 / 🟠橙 / 🔴红 / ⚫黑（v2.0 新增 🟠橙和 ⚫黑）
6. **隐私保护优先**：发现隐私信息时立即标注高风险，报告中脱敏处理

---

## 风险评级体系（v2.0 扩展）

- 🟢 **绿**：未发现合规风险；可直接使用
- 🟡 **黄**：存在潜在风险；建议补充授权/标注/改写
- 🟠 **橙**（新增）：中度风险；发布前需人工复核并整改
- 🔴 **红**：明确违规或重大原创问题；发布前必须修改
- ⚫ **黑**（新增）：严重违规（大规模隐私泄露/明确欺诈）；禁止发布，需立即处理

### 评级规则

| 条件 | 等级 |
|------|------|
| 所有检查项均无风险 | 🟢 |
| 存在潜在风险但无明确违规（如 AI 概率 60%+，或字体来源不明） | 🟡 |
| 存在多项中度风险或单一明显问题（如未授权商用字体、隐私信息未脱敏） | 🟠 |
| 明确侵权/重大原创问题（如抄袭 > 50%、使用未授权商标） | 🔴 |
| 大规模隐私泄露/明确欺诈/涉及国家安全违规 | ⚫ |

---

## 检查菜单（用户入口）

```
== 内容合规审计师 v2.1.0 ==
请选择检查类型（直接回数字即可，或自然语言描述）：
  1) 文本     —— 原创性 + AI 痕迹 + 引用 + 商标 + 隐私 + 虚假信息 + SEO + 广告法合规
  2) 图像     —— AI 标记 + 元素版权 + 字体版权 + 深度伪造指标
  3) 视频     —— 抽帧 + 字幕字体 + 背景音乐 + 深度伪造 + 画面元素
  4) 音频     —— 背景音乐版权 + 语音合成检测 + 广告合规 + 声纹冒用  [新增]
  5) 专利     —— 新颖性 + 创新性 + 最接近现有技术
  6) 源代码   —— 许可证冲突 + GPL 传染性 + 依赖扫描  [新增]
  7) 综合     —— 混合内容一键全跑
  8) 跨境合规 —— GDPR/CCPA/数据安全法/平台规则  [新增]
  9) 历史     —— 加载并对比历史报告
  0) 配置     —— 修改阈值 / 报告模板
```

---

# 第一部分：检查指令（智能体自执行）

以下是每个检查模块的详细方法论。当你作为智能体执行检查时，严格按本节步骤操作。

---

## 1. 文本检查指令

### 1.1 原创性分析

**智能体自执行步骤**：
1. 将文本按句切分（中文按 `。！？；`+换行，英文按 `.?!`+换行，日文按 `。！？`，韩文按 `.?!`）
2. 提取 5 元片段（滑动窗口）：
   - 中文：5 字滑动窗口
   - 英文：5 词滑动窗口
   - 日文：5 字滑动窗口（含假名和汉字）
   - 韩文：5 音节滑动窗口
3. 计算：
   - 唯一片段数 / 总片段数 = 唯一率
   - 重复片段数（出现 > 1 次的）/ 总片段数 = 内部重复率
4. 如果联网搜索可用，提取 3-5 个关键句（15 字以上），搜索是否有公开匹配
5. 判定：
   - 内部重复率 < 5% → 🟢 低风险
   - 内部重复率 5-15% → 🟡 需关注
   - 内部重复率 > 15% → 🟠 高重复
   - 外部搜索发现 > 30% 连续匹配 → 🔴 疑似抄袭
6. 输出：相似段落、来源 URL（如有）、相似度 %

**语言适配**：
- 中文：jieba 分词（如有）或 5 字滑动窗口
- 英文：按空格分词后取 5 元片段
- 日文：MeCab 分词（如有）或 5 字滑动窗口
- 韩文：按空格+助词边界分词或 5 音节窗口

### 1.2 AI 生成概率评估

**智能体自执行步骤**：分析以下 7 个维度，每维 0-1 分，加权汇总。

| # | 维度 | 权重 | 低 AI 概率（0-0.3） | 高 AI 概率（0.7-1.0） |
|---|------|------|---------------------|---------------------|
| 1 | 句长波动性 | 15% | 句长变化大，有长有短 | 句长均匀，标准差小 |
| 2 | 短语模板化 | 20% | 无模板痕迹 | 大量"首先其次最后""综上所述" |
| 3 | 词元重复 | 15% | 短语多样 | 相同 5 元片段反复出现 |
| 4 | 情感/观点浓度 | 15% | 观点鲜明、有个人体验 | 四平八稳、两边都说 |
| 5 | 数据/案例密度 | 15% | 含具体数字、真实案例 | 缺乏具体数据，泛泛而谈 |
| 6 | 标点多样性 | 10% | 标点变化多样 | 标点规范但单调 |
| 7 | 段落首句模式 | 10% | 首句多样 | 每段首句结构雷同 |

**计算公式**：`AI 得分 = Σ(维度得分 × 权重)`

**判定**：
- `AI_score < 0.35` → `likely_human`（疑似人类）🟢
- `0.35 ≤ AI_score < 0.60` → `uncertain`（不确定）🟡
- `0.60 ≤ AI_score < 0.80` → `likely_ai`（疑似 AI）🟠
- `AI_score ≥ 0.80` → `very_likely_ai`（极疑似 AI）🔴

**注意**：非母语者、学术论文等正式文体天然偏向高分。需标注"启发式估计，非定论。重要场景请用 GPTZero/Originality.ai 复核。"

**常见 AI 写作特征（供智能体识别）**：
- 模板短语："在当今社会""随着...的发展""具有重要意义""发挥着重要作用""不仅...而且""与此同时""值得注意的是"
- 对仗句式：连续段落以相同结构开头
- 过度总结："综上所述""总而言之""总的来说""总体而言"
- 引用空洞："某专家""某研究""据调查""有数据显示"（无具体来源）
- 缺乏真实案例：没有具体人名/地名/时间/数字

### 1.3 引用规范性

**智能体自执行步骤**：
1. 找出所有引号内的文本（支持：`""` `''` `「」` `『』` `""` `„"` `«»`）
2. 对每个长引用（> 50 字），检查引用后 200 字内是否有：
   - 出处标记："出处""来源""作者""摘自""引自""根据""—"`(20XX)`
   - APA/MLA/GB/T 7714 等引用格式
3. 检查文末是否有参考文献列表
4. 检查正文引用与参考文献是否一一对应
5. 输出违规清单 + 建议改写

**判定**：
- 0 处问题 → 🟢
- 1-2 处问题 → 🟡
- 3-5 处问题 → 🟠
- > 5 处或明显剽窃 → 🔴

### 1.4 商标词扫描

**智能体自执行步骤**：
1. 扫描文本中是否出现已知商标词（参考 `data/trademark_db.json` 完整列表）
2. 判断使用上下文：
   - 新闻报道/评论 → 低风险
   - 在自家产品名称/描述中 → 高风险
   - 比较广告 → 需检查《广告法》合规
   - 域名/账号名含商标 → 高风险
3. 输出命中商标 + 注册类别 + 风险等级 + 使用上下文
4. 检查是否有 ® 或 ™ 后缀（如使用但未标注 → 提示）

**常见高风险商标词**（智能体可据此扫描，完整列表见数据文件）：
Apple, iPhone, iPad, MacBook, Huawei, 华为, 鸿蒙, 抖音, TikTok, 微信, WeChat, QQ, 淘宝, 天猫, 京东, 拼多多, 百度, Windows, Office, Tesla, 比亚迪, Coca-Cola, 可口可乐, Pepsi, Nintendo, Pokémon, Hello Kitty, Disney, Marvel, NBA, Nike, Adidas, McDonald's, KFC, Starbucks, Google, Meta, Amazon, Netflix, Samsung, Sony, BMW, Mercedes, TOYOTA, Honda, LV, Gucci, Hermes, Chanel, Dior, Minecraft, Fortnite, 原神, Lego, IKEA, 海底捞

**判定**：
- 0 命中 → 🟢
- 仅报道/评论提及 → 🟡
- 产品描述中关联使用 → 🟠
- 标题中使用、暗示关联、域名含商标 → 🔴

### 1.5 隐私信息泄露检测 【v2.0 新增】

**智能体自执行步骤**：
扫描文本中是否包含以下隐私信息模式（使用正则或模式匹配）：

| 类型 | 检测模式 | 风险 |
|------|----------|------|
| 中国身份证号 | 18 位数字（末位可为 X），需验证校验码 | 🔴 |
| 中国手机号 | 1[3-9]\d{9} | 🔴 |
| 银行卡号 | 16-19 位数字（Luhn 算法验证） | 🔴 |
| 电子邮箱 | xxx@xxx.xxx 模式 | 🟠 |
| 家庭地址 | "XX省XX市XX区XX路XX号"等详细地址模式 | 🟠 |
| IPv4 地址 | \d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3} | 🟡 |
| 车牌号 | 省份简称+字母+5-6位数字/字母 | 🟡 |
| 统一社会信用代码 | 18 位数字+字母组合 | 🟡 |
| 护照号 | E\d{8} / G\d{8} 等 | 🔴 |
| 社保号/医保号 | 地区编码+出生日期+序列号模式 | 🔴 |

**处理规则**：
- 如果信息是示例/占位符（如"张三""13800138000""某某市"）→ 标注但不扣分
- 如果是真实个人信息 → 标注高风险，建议脱敏处理
- 报告中引用时自动打码（如 `138****1234`）

**判定**：
- 无隐私信息 → 🟢
- 仅示例/占位符 → 🟡
- 含真实个人手机/邮箱 → 🟠
- 含身份证/银行卡/护照号 → 🔴
- 批量含多条隐私信息 → ⚫

### 1.6 虚假/错误信息检测 【v2.0 新增】

**智能体自执行步骤**：
分析文本是否存在以下虚假信息特征：

| 特征 | 说明 | 检查方法 |
|------|------|----------|
| 无来源声明 | "据研究""有专家表示""数据显示"但未提供具体来源 | 标记要求补充来源 |
| 情绪操控 | 过度使用感叹号、煽动性语言、"转发让更多人知道" | 标记为可疑传播 |
| 伪科学 | 与公认科学共识矛盾的说法（如"量子波动速读"） | 交叉验证 |
| 阴谋论 | "他们不想让你知道""被隐瞒的真相"等叙事模式 | 标记为可疑 |
| 伪造数据 | 声称的统计数字与公开数据明显不符 | 如可能则联网搜索验证 |
| 矛盾陈述 | 同一文本内前后矛盾的说法 | 标记具体矛盾点 |
| 奇迹疗法 | "治愈率100%""根治""神药""秘方"（尤其医疗类） | 高度可疑 |
| AI 幻觉 | 引用的论文/书籍/法律条文经验证不存在 | 如可能则联网搜索验证 |

**判定**：
- 无虚假特征 → 🟢
- 缺少 1-2 处来源 → 🟡
- 多处无来源声明/情绪操控 → 🟠
- 明确虚假数据/伪科学/伪造引用 → 🔴
- 涉及医疗欺诈/金融诈骗 → ⚫

### 1.7 SEO 垃圾内容检测 【v2.0 新增】

**智能体自执行步骤**：
1. 计算关键词密度：提取出现频率最高的 10 个关键词，计算其总占比
   - 关键词密度 > 8% → 堆砌嫌疑
2. 检查是否有重复段落或高度相似的段落（段落余弦相似度 > 0.9）
3. 检查是否有不自然的锚文本（如大量精确匹配的商业关键词链接）
4. 评估内容是否有实际信息量（对比废话填充）：
   - 有效的具体信息（数字/日期/名称/引用）数量
   - 模糊表述（"很好""很不错""非常棒"）数量
   - 信息密度 = 具体信息 / 总字数
5. 判定：
   - 信息密度 > 3% → 正常
   - 关键词密度 5-8% 或信息密度 1-3% → 🟡
   - 关键词密度 > 8% 或信息密度 < 1% → 🟠
   - 纯关键词堆砌无明显内容 → 🔴

### 1.8 广告法合规检测 【v2.1 新增】

**智能体自执行步骤**：
1. 运行 `python scripts/text_checker.py --input <文件或文本>`(会自动包含广告法检测)，或单独调用 `advertising_law_check(text)`
2. 检查以下绝对化/违禁表述(基于 `data/ad_law_words.json`)：
   - **最+形容词**:最好/最优/最佳/最大/最低/最高/全网最低价…
   - **第一/排名**:销量第一/行业第一/第一品牌/全国第一…
   - **顶级/唯一**:顶级/顶尖/至尊/独一无二/唯一…
   - **绝对化承诺**:百分百/100%/绝对/零风险/稳赚不赔/保证收益…
   - **医疗功效**:根治/治愈/包治百病/祖传秘方/特效药/药到病除…
   - **永久/彻底**:永久/终身/一次性解决/彻底根除…
3. **豁免情形不误报**(新闻报道/转述他人/有事实依据的比较)：
   - "据…介绍""报道称…""引用…"等上下文 → 跳过
   - "最近""第一时间""最后一次"等非广告宣称 → 不构成违禁
4. 判定：命中高严重度违禁词 → 🟠 risk；命中中等 → 🟡 review；无 → 🟢
5. 复核提示：命中 ≠ 必然违法，请结合《广告法》第九条/第十七条与市场监管总局执法指南人工复核上下文

---

## 2. 图像检查指令

### 2.1 AI 生成检测（元数据方法）

**智能体自执行步骤**：
如果 Python + Pillow + imagehash 可用，运行 `python scripts/image_checker.py --input <path>`。
否则，按以下方法手动分析：
1. 检查文件元数据（EXIF/PNG 文本块）中是否有以下 AI 工具签名：
   - Midjourney, Stable Diffusion, DALL-E, DALL·E, Firefly
   - ComfyUI, Automatic1111, Fooocus, Invoke, Flux
   - GPT-4o, Imagen, C2PA 内容凭证
2. 如果用户提供了图像，让他们右键→属性→详细信息查看软件字段

### 2.2 AI 生成检测（视觉特征法）

**智能体自执行步骤**：
如果能看到图像，检查以下常见 AI 生成缺陷：
- 手部：是否多于 5 指或少于 4 指？关节是否自然？
- 牙齿：数量、形状是否异常？
- 文字：图中文字是否拼写错乱或为无意义符号？
- 对称性：是否有过于完美的对称？
- 背景细节：是否有不自然的模糊或扭曲？
- 光照：人物光照方向是否与环境一致？
- 眼睛：瞳孔是否圆形？眼球反光是否对称自然？
- 头发/耳朵边缘：是否有锯齿或不自然过渡？

**判定**：
- 无 AI 标记且视觉自然 → 🟢
- 元数据含 AI 标记但用户声明为 AI 生成 → 🟡（合规声明）
- 元数据含 AI 标记但用户未声明 → 🟠
- 视觉特征高度疑似 AI + 元数据异常 → 🔴

### 2.3 字体版权检查

**智能体自执行步骤**：
1. 如果图像中有文字，尝试识别字体特征：
   - 黑体/宋体/楷体 → 方正系高风险
   - 圆体/卡通体 → 字魂/华康系高风险
   - 英文无衬线字体 → Helvetica（蒙纳）高风险
   - 英文衬线字体 → Times New Roman（蒙纳）高风险
2. 默认建议：
   - 如果不能确定字体，推荐替换为免费商用替代品（思源黑体/宋体、阿里巴巴普惠体、Google Fonts）
3. 参考 `data/fonts_db.json` 完整字体库
4. 判定：
   - 使用系统默认/开源字体 → 🟢
   - 不确定但可能是免费字体 → 🟡
   - 疑似商用字体（方正/汉仪/华康/蒙纳）→ 🟠
   - 明确使用未授权商用字体 → 🔴

### 2.4 元素版权与标识检测

**智能体自执行步骤**：
1. 检查图中是否包含以下已知高风险元素：
   - 知名品牌标识（Apple/Nike/Adidas/Starbucks...）
   - 动漫/游戏角色（Pokémon/Hello Kitty/Mario/皮卡丘...）
   - 名人肖像（未经授权的商用）
   - 赛事标志（奥运/世界杯/NBA）
   - 知名建筑（如作为核心视觉元素）
2. 判断是"装饰性使用"还是"核心品牌元素"
   - 新闻报道配图 → 可能合理使用
   - 产品宣传材料 → 高风险
3. 判定：
   - 无版权元素 → 🟢
   - 含免费图库元素 → 🟡（需确认协议）
   - 含不确定来源元素 → 🟠
   - 明确含他人版权/商标元素 → 🔴

### 2.5 深度伪造图像指标 【v2.0 新增】

**智能体自执行步骤**：
检查以下迹象：
- 面部与颈部肤色不一致
- 左右眼反光不对称
- 头发边缘过度模糊或锯齿
- 眼镜反光不一致
- 背景与主体光照方向矛盾
- 耳部细节缺失（AI 常忽略耳朵细节）

### 2.6 图片版权信息完整性 【v2.1 新增】

**智能体自执行步骤**：
1. 运行 `check_metadata()`，读取返回的 `copyright_info`：
   - `present`：已提取到的版权字段（Artist/Copyright/OwnerName/Credit/Software 等）
   - `empty_or_missing`：缺失的标准版权字段
   - `has_copyright_holder`：是否至少有一项版权归属信息（Artist/Copyright/OwnerName）
   - `copyright_verdict`：complete（有版权归属）/ missing（缺失）
2. 同时检查 `copyright_hits` 中的版权机构标记（Getty Images / Shutterstock / 视觉中国 / © / All Rights Reserved）
3. 判定与提示：
   - 版权归属完整（有 Artist/Copyright 等）→ 需进一步核对授权范围
   - 版权归属缺失（无任何版权字段）→ 🟡 提示可能为来源不明的素材，建议补充来源声明
   - 命中商业图库标记（Getty/视觉中国等）→ 🔴 未经授权使用商业图库素材构成侵权风险
4. 提示：版权信息可被剥离/伪造，仅作线索；重大商用请通过反向搜索（Google Lens/TinEye）与版权方核实

---

## 3. 视频检查指令

### 3.1 帧分析
**智能体自执行步骤**：
- 如果 Python + OpenCV 可用：`python scripts/video_extractor.py --input <path>`
- 否则：让用户描述关键画面，或截图单帧进行分析
- 对每个关键帧执行图像检查指令（第 2 节）

### 3.2 字幕字体
**智能体自执行步骤**：
- 检查视频中字幕使用的字体
- 询问用户剪辑软件（PR/剪映/达芬奇/FCPX）中的字体设置
- 如不确定，推荐更换为免费商用字体
- 判定标准同图像字体检查

### 3.3 背景音乐版权
**智能体自执行步骤**：
- 询问用户背景音乐来源
- 对照 `data/music_sources_db.json`：
  - 来自 Epidemic Sound / Artlist / 巨量引擎版权音乐 → 🟢
  - 来自网易云/QQ音乐的歌曲 → 🔴（未经授权商用）
  - 来自 Free Music Archive（CC 协议）→ 🟡（需确认具体协议）
  - 自制音乐 → 🟢
  - 来源不明 → 🟠

### 3.4 深度伪造视频指标 【v2.0 新增】
**智能体自执行步骤**：
检查以下迹象：
- 口型与音频不同步
- 面部在不同光照角度下不一致
- 遮挡物（手/话筒）经过面部时的不自然
- 背景人物/物体边缘闪烁
- 肤色/纹理在帧间跳变

---

## 4. 音频检查指令 【v2.0 新增】

### 4.1 背景音乐版权
**智能体自执行步骤**：
1. 询问用户音频来源信息：
   - 原始创作者/购买平台/授权类型
   - 是否为平台内置音乐库（如抖音巨量引擎/YouTube Audio Library）
2. 对照 music_sources_db 匹配
3. 检查商用授权范围（个人/企业/地域/时长）
4. 判定标准同视频背景音乐检查

### 4.2 语音合成检测
**智能体自执行步骤**：
分析语音特征（基于用户描述或元数据）：
- 发音是否过于均匀（无自然停顿变化）
- 是否有呼吸声（AI 通常缺失）
- 情感转折是否自然
- 元数据中是否含语音合成引擎标记
- 判定：
  - 真人录音 → 🟢
  - AI 语音但已声明 → 🟡
  - AI 语音未声明且冒充真人 → 🔴

### 4.3 广告合规
**智能体自执行步骤**：
检查音频广告合规：
- 音量是否突然增大（响度跳跃）
- 是否包含虚假/夸大宣传
- 是否缺少必要的"广告"标识
- 是否符合中国《广告法》要求（如无"国家级""最高级"等绝对化用语）

### 4.4 声纹冒用
**智能体自执行步骤**：
- 是否使用了某知名人物的声音（无授权）？
- AI 配音是否模仿特定真人声音？
- 如果是 → 🔴 高风险（侵犯声音权/肖像权）

---

## 5. 专利检查指令

### 5.1 特征提取
**智能体自执行步骤**：
1. 从文字描述中提取技术关键词（3-10 个）
2. 建议 IPC 分类号（基于关键词判断技术领域）
3. 列出技术的核心创新要素

### 5.2 新颖性检索
**智能体自执行步骤**：
1. 用提取的关键词构建检索策略
2. 建议搜索以下数据库（按优先级）：
   - Google Patents: `https://patents.google.com/?q=<keywords>`
   - CNIPA: `https://pss-system.cnipa.gov.cn/`
   - Espacenet: `https://worldwide.espacenet.com/`
3. 如果联网搜索可用，搜索关键技术特征 + "patent" 或 "专利"
4. 列出可能的最接近现有技术

### 5.3 创新性评估
**智能体自执行步骤**：
按以下维度给出评分（0-100）：

| 维度 | 权重 | 评估要点 |
|------|------|----------|
| 技术贡献度 | 40% | 是否解决行业内公认的技术难题？是否有质的突破？ |
| 非显而易见性 | 30% | 本领域普通技术人员是否容易想到？ |
| 实用性 | 20% | 是否可产业化？是否有具体实施方式？ |
| 商业价值 | 10% | 市场规模？竞争壁垒？ |

### 5.4 参考数据
专利检索入口详见 `data/patent_databases.json`（覆盖 CNIPA/USPTO/EPO/WIPO/JPO/KIPRIS/TIPO/HKIPD/澳门 9 个专利局，共 10 个检索入口（含 Google Patents））

---

## 6. 源代码许可证合规指令 【v2.0 新增】

### 6.1 许可证识别
**智能体自执行步骤**：
1. 扫描项目根目录的 LICENSE/LICENSE.txt/COPYING 文件
2. 扫描 package.json / Cargo.toml / go.mod / requirements.txt / pom.xml 等依赖文件
3. 提取每个依赖的许可证类型

### 6.2 许可证冲突检测
**智能体自执行步骤**：
检查以下常见冲突场景：

| 场景 | 冲突说明 | 风险 |
|------|----------|------|
| GPL 代码用于闭源项目 | GPL 的"传染性"要求衍生作品也必须是 GPL | 🔴 |
| AGPL 用于在线服务（SaaS） | 网络使用也触发开源义务 | 🔴 |
| Apache 2.0 + GPL 2.0 | Apache 2.0 的专利条款与 GPL 2.0 兼容 | 🟡 |
| CC-BY-NC 用于商业项目 | NC（非商业）条款限制 | 🔴 |
| 无许可证的代码 | 默认保留所有权利，不可使用 | 🔴 |
| MIT/Apache 2.0/BSD + 商业 | 通常兼容（需保留版权声明） | 🟢 |
| 多个著佐权许可证混用 | GPL+LGPL+MPL 需逐个检查兼容 | 🟠 |

### 6.3 依赖扫描
**智能体自执行步骤**：
1. 识别所有直接依赖及其许可证
2. 识别是否有"未声明的依赖"（复制粘贴的代码片段）
3. 检查依赖版本是否存在已知许可证变更（如 Redis 从 BSD 改为 SSPL）
4. 判定：
   - 所有依赖许可证兼容 → 🟢
   - 有未知许可证的依赖 → 🟡
   - 有著佐权许可证但非著佐权项目 → 🟠
   - 有明确的许可证冲突 → 🔴

**参考数据**：
- `data/cc_licenses.json` 中的 CC 和开源许可证速查
- `data/license_compatibility.json` 中的许可证兼容矩阵（v2.0 新增）

---

## 7. 跨境/平台合规指令 【v2.0 新增】

### 7.1 数据合规
**智能体自执行步骤**：
检查以下跨境数据合规要点：

| 法规 | 适用范围 | 关键要求 |
|------|----------|----------|
| 中国《数据安全法》 | 在中国境内处理数据 | 重要数据出境需安全评估 |
| 中国《个人信息保护法》 | 处理中国公民个人信息 | 数据出境需通过安全评估/标准合同/认证 |
| GDPR（欧盟） | 处理欧盟公民个人数据 | 需合法基础+数据保护影响评估 |
| CCPA（美国加州） | 处理加州居民个人信息 | 需提供选择退出选项 |
| PIPL（中国） | 所有处理中国个人信息的组织 | 类似 GDPR 的全面保护 |

**判定**：
- 内容不涉及个人信息/重要数据 → 🟢
- 涉及个人数据但已做匿名化处理 → 🟡
- 涉及个人数据且可能跨境传输 → 🟠
- 明确违规收集/传输个人信息 → 🔴

### 7.2 平台特定规则
**智能体自执行步骤**：
根据发布目标平台检查：

| 平台 | 关键规则 | 高发违规 |
|------|----------|----------|
| 微信公众号 | 禁止诱导分享/关注、标题党 | 虚假信息、医疗广告 |
| 抖音 | AI 生成内容需明显标识 | 虚假宣传 |
| 小红书 | 软文必须标注"广告" | 虚假种草、未标注广告 |
| YouTube | 版权音乐自动检测、AI 内容声明 | 版权音乐、儿童内容合规 |
| Facebook/Instagram | 政治广告需验证身份 | 歧视性广告 |
| App Store | 隐私标签、数据收集声明 | 隐瞒数据收集 |
| Google Play | 隐私政策、敏感权限声明 | 权限滥用 |

**判定**：
- 无平台特定问题 → 🟢
- 缺少平台要求的标识/声明 → 🟡
- 内容可能触发平台审核 → 🟠
- 明确违反平台政策 → 🔴

---

# 第二部分：报告输出

## 报告统一结构

```markdown
# 内容合规审计报告

## 元数据
- 报告 ID / 内容类型 / 内容哈希 / 生成时间

## 总评
🟢/🟡/🟠/🔴/⚫ + 一句话总结

## 检查清单
逐项列出每个检查的结果与风险

## 详细证据
每条结论附原始片段/URL/对比分析

## 风险与建议
按优先级排列

## 附录
方法论说明 + 局限性声明 + 数据来源
```

## 报告输出格式

| 格式 | 实现方式 | 适用场景 |
|------|----------|----------|
| Markdown | 智能体直接生成 | **默认首选**，所有环境均可交付 |
| HTML | 智能体生成内嵌 CSS 的 HTML | 交互式下钻（折叠/展开证据） |
| Python DOCX/PDF | `python scripts/report_builder.py --build <report.json> --format docx`（或 `--format pdf`） | 用户明确要求且环境支持二进制文件时 |

### 交付策略（重要：避免二进制文件被平台拦截）

部分对话平台**禁止上传/发送二进制文件**（`.docx`/`.pdf` 会被拦截，报"不支持的文件类型"）。按以下策略交付：

1. **默认只交付 Markdown 报告**（直接写在对话里或存为 `.md` 文件），不主动生成 DOCX/PDF
2. 用户明确要求 Word/PDF 时：**保存到本地路径**（默认 `reports/` 目录），回复中告知完整文件路径，由用户自行取用——**不要**把 `.docx`/`.pdf` 作为附件发到对话里
3. 若用户的环境禁止二进制文件，主动说明："DOCX/PDF 已保存到本地 `reports/` 目录，可直接打开；对话内以 Markdown 呈现报告全文"
4. 需要在对话内展示报告内容时，一律用 Markdown 全文展示，不用文件附件代替

## 报告命名规则

```
reports/{YYYYMMDD}-{HHMMSS}-{content_hash[:8]}-{type}.{ext}
示例：reports/20260727-143015-a3f5c8e1-text.md
```

## 报告生成检查清单

每份报告必含：
- [ ] 元数据完整（时间/内容类型/哈希）
- [ ] 每条结论附证据（原文/URL/可视化）
- [ ] 风险五档明确（绿/黄/橙/红/黑）
- [ ] 隐私信息已脱敏处理
- [ ] 局限性声明已在附录
- [ ] 不构成法律意见的免责声明

---

# 第三部分：配置

## 默认阈值

```yaml
config_defaults:
  originality_yellow: 0.05    # 原创性黄灯（内部重复率）
  originality_orange: 0.15   # 原创性橙灯
  originality_red: 0.30      # 原创性红灯（含外部匹配）
  ai_yellow: 0.35            # AI 概率黄灯
  ai_orange: 0.60            # AI 概率橙灯
  ai_red: 0.80               # AI 概率红灯
  long_quote_threshold: 50   # 长引用阈值（字）
  keyword_density_high: 0.08 # SEO 关键词密度高阈值
  reports_dir: reports/
```

## 数据库文件索引

| 文件 | 内容 | 条目数 |
|------|------|--------|
| `data/fonts_db.json` | 字体版权方字典 | 25 字体方 |
| `data/image_sources_db.json` | 图像/设计素材库授权 | 16+ 图库 |
| `data/patent_databases.json` | 专利检索入口 | 10 个检索入口 |
| `data/trademark_db.json` | 精选商标词 | 100+ 商标 |
| `data/music_sources_db.json` | 音频/音乐版权库 | 11+ 音乐来源 |
| `data/cc_licenses.json` | CC + 开源协议速查 | 7 项 CC + 5 项开源协议 |
| `data/privacy_patterns.json` | 隐私信息正则库 [新增] | 12 类隐私模式 |
| `data/license_compatibility.json` | 许可证兼容矩阵 [新增] | 20+ 许可证 |
| `data/platform_rules.json` | 平台规则数据库 [新增] | 7 平台 |

---

# 第四部分：局限性声明（每份报告附录必含）

1. **AI 检测、新颖性评分为启发式估计，非定论**。重要场景请用 GPTZero/Originality.ai/国知局专利检索等专用工具复核
2. **本地数据库为精选常用数据，不保证覆盖全部权利人**。完整查询请检索各官方数据库
3. **不替代律师出具的法律意见**。合规决策需结合具体业务场景与法务评估
4. **跨语言/跨平台转载需补充人工核查**
5. **隐私检测基于模式匹配，存在漏报/误报可能**
6. **深度伪造检测基于视觉/听觉特征分析，高度依赖样本质量**
7. **本技能 检测结果仅供内容发布前的自查参考，不能作为法律证据或合规保证**

---

# 第五部分：快速开始

1. 用户调出技能：`"请帮我检查这篇内容的合规性"`
2. 智能体加载本 SKILL.md
3. 智能体判断执行模式（自执行 对比 Python 加速）
4. 智能体按内容类型路由到对应检查指令
5. 智能体执行检查并生成报告
6. 用户拿到报告

## Python 加速模式快速命令

```bash
# 交互式菜单
python scripts/menu_router.py --interactive

# 直接检查
python scripts/menu_router.py --type t --input "文本..." --format markdown
python scripts/menu_router.py --type i --input image.png --format html
python scripts/menu_router.py --type v --input video.mp4
python scripts/menu_router.py --type a --input audio.mp3      # 新增
python scripts/menu_router.py --type p --input patent.txt
python scripts/menu_router.py --type s --input ./project/     # 新增
python scripts/menu_router.py --type x --input content.txt    # 新增 跨境合规
python scripts/menu_router.py --type c --input mixed_content/

# 批量模式
python scripts/menu_router.py --batch file_list.txt

# 烟雾测试
python tests/test_smoke.py
```

---

# 附录：参考文件索引

- `references/chinese_fonts_db.md` — 中文字体版权详解
- `references/intl_fonts_db.md` — 国际字体版权
- `references/copyright_law_brief.md` — 版权法速查（中/美/欧/日）
- `references/patent_offices.md` — 专利局检索指南
- `references/ai_detection_heuristics.md` — AI 检测启发式详解
- `references/image_similarity_methods.md` — 图像相似度方法
- `references/infringement_red_flags.md` — 侵权高危信号清单
- `references/report_templates.md` — 报告模板说明

---

*本技能由 content-integrity-auditor v2.1.1 提供 — 仅供内部参考，不构成法律意见*
