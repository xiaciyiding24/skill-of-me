# 内容合规审计师（content-integrity-auditor）v2.1.2

> 一站式检查文本/图像/视频/音频/专利设计图/源代码的原创性、AI 生成概率、
> 字体与元素版权、隐私泄露、虚假信息、深度伪造、跨境合规及专利新颖性。

## 快速开始

```bash
# 1. 进入交互菜单
python scripts/menu_router.py --interactive

# 2. 直接指定检查类型
python scripts/menu_router.py --type t --input "你的文本..." --format markdown
python scripts/menu_router.py --type i --input path/to/image.png --format html
python scripts/menu_router.py --type a --input audio.mp3              # NEW v2.0
python scripts/menu_router.py --type s --input ./project/             # NEW v2.0
python scripts/menu_router.py --type x --input content.txt            # NEW v2.0

# 3. 批量模式
python scripts/menu_router.py --batch file_list.txt

# 4. 报告对比
python scripts/menu_router.py --compare report_a.json report_b.json

# 5. 烟雾测试
python tests/test_smoke.py
```

## v2.0 新功能 🆕

### 新增检查场景
- 🔒 **隐私信息检测**：身份证/手机号/银行卡/邮箱/地址/IP/车牌/护照/信用代码
- 🔍 **虚假信息检测**：7 维度特征（模糊来源/情绪操控/伪科学/阴谋论）
- 🎭 **深度伪造检测**：图像元数据+签名+视频帧间一致性+音频语音合成
- 🎵 **独立音频审计**：BGM 版权 + 语音合成 + 广告合规 + 声纹冒用
- 📜 **源代码许可证合规**：SPDX 兼容矩阵 + GPL 传染性 + 依赖扫描
- 🌍 **跨境合规**：GDPR/CCPA/PIPL/数据安全法/平台规则
- 📊 **SEO 垃圾内容**：关键词堆砌 + 信息密度 + 重复段落

### 架构改进
- **双模式运行**：Agent 自执行模式 + Python 加速模式
- **风险五档**：🟢绿 🟡黄 🟠橙 🔴红 ⚫黑
- **HTML 安全修复**：XSS 防护（HTML 转义所有用户内容）
- **批量对比**：多版本报告差异对比
- **报告摘要**：500 字以内快速概览

## 10 大检查能力

| # | 类型 | 入口 | 关键能力 |
|----|------|------|----------|
| 1 | 文本 | `--type t` | 原创性 + AI 7维概率 + 引用 + 商标 + 隐私 + 虚假 + SEO |
| 2 | 图像 | `--type i` | AI 标记 + 感知哈希 + OCR + 字体 + 元素 + 深度伪造 |
| 3 | 视频 | `--type v` | 抽帧 + 场景检测 + ASR + BGM + 字幕字体 + 深度伪造 |
| 4 | 音频 🆕 | `--type a` | BGM 版权 + 语音合成 + 广告合规 + 声纹冒用 |
| 5 | 专利 | `--type p` | 特征提取 + IPC 建议 + 多库检索 + 创新性评估 + 同族查询 |
| 6 | 源代码 🆕 | `--type s` | 许可证冲突 + GPL 传染性 + 依赖扫描 |
| 7 | 综合 | `--type c` | 按文件类型自动分发 |
| 8 | 跨境合规 🆕 | `--type x` | GDPR/CCPA/PIPL/数据出境/出口管制/平台规则 |
| 9 | 历史 | 交互菜单选 `9` | 历史报告列表与对比（无独立 CLI 类型） |
| 0 | 配置 | 交互菜单选 `0` | 阈值/数据库/模板修改（无独立 CLI 类型） |

## 四种报告格式

- **Markdown**：默认，便于阅读与后续编辑
- **DOCX**：提交法务/导师 (需 python-docx)
- **PDF**：存档不可改 (需 reportlab)
- **HTML**：交互式，含可折叠证据 + 可视化

## Agent 自执行模式

当 Python 环境不可用时，agent 可直接加载 `SKILL.md` 自行推理执行所有检查。
详细指令见 `SKILL.md` 第 1-7 节。

## 九大预置数据库 (v2.0 扩展)

| 文件 | 内容 | 条目数 |
|------|------|--------|
| `data/fonts_db.json` | 字体版权方字典 | 25 字体方 |
| `data/image_sources_db.json` | 图像/设计素材库授权 | 16 图库 |
| `data/patent_databases.json` | 专利检索入口 | 10 专利局 |
| `data/trademark_db.json` | 精选商标词 | 108 商标 |
| `data/music_sources_db.json` | 音频/音乐版权库 | 11 音乐来源 |
| `data/cc_licenses.json` | CC + 开源协议 | 7 CC + 5 OSS |
| `data/privacy_patterns.json` 🆕 | 隐私信息正则库 | 12 类模式 |
| `data/license_compatibility.json` 🆕 | 许可证兼容矩阵 | 20+ 许可证 |
| `data/platform_rules.json` 🆕 | 平台规则数据库 | 7 平台 |

## 安装依赖

```bash
# 必需
pip install pillow numpy requests

# 可选（增强功能）
pip install jieba imagehash pytesseract      # 中文分词、感知哈希、OCR
pip install python-docx PyPDF2 pdfplumber       # 文档读取与生成
pip install opencv-python openai-whisper        # 视频/音频
pip install reportlab mutagen                    # PDF 生成、音频元数据
```

## 目录结构

```
content-integrity-auditor/
├── SKILL.md                  # 主入口（完整 agent 指令 + 方法论）
├── README.md                 # 本文件
├── agents/openai.yaml        # UI 元数据
├── scripts/                  # 10 个 Python 脚本
│   ├── menu_router.py        # 入口路由（v2.0 新增 4 种路由）
│   ├── text_checker.py       # 文本检查（8 项子检查）
│   ├── image_checker.py      # 图像检查（7 项子检查）
│   ├── font_checker.py       # 字体字形分析（Hu 不变矩）
│   ├── video_extractor.py    # 视频检查（抽帧/场景检测/ASR/深度伪造）
│   ├── audio_checker.py      # 音频检查 [NEW v2.0]
│   ├── patent_checker.py     # 专利检查（IPC建议/多库检索/同族查询）
│   ├── media_loader.py       # 文档加载器
│   ├── db_manager.py         # 本地数据库管理
│   └── report_builder.py     # 报告生成 + 批量对比 + HTML安全
├── data/                     # 9 个 JSON 数据库
├── references/               # 8 个方法论文档
├── assets/                   # 报告模板
├── examples/                 # 演示场景
└── tests/                    # 测试文件
    ├── test_smoke.py         # 烟雾测试（11 个测试）
    ├── test_privacy.py       # 隐私检测专项测试 [NEW]
    ├── test_audio.py         # 音频模块测试 [NEW]
    ├── test_regression_v202.py   # v2.0.2 回归测试（9 个）
    ├── test_regression_v204.py   # v2.0.4 回归测试（26 个）[NEW]
    └── test_docx_pdf_v203.py     # DOCX/PDF 中文渲染测试（9 个）
```

## 配置阈值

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
  reports_dir: reports/      # 报告输出目录
```

## 局限性声明

本 skill 的所有 AI 检测、新颖性评分为**启发式估计**，非定论。本地数据库为**精选常用数据**，
不保证覆盖全部权利人。**不替代律师出具的法律意见**。隐私检测基于模式匹配，存在漏报/误报。
深度伪造检测无深度学习模型辅助，精确度有限。

## v2.0.2 更新日志 (2026-07-28)

### 修复 v2.0.1 回归 bug

- **`text_checker.run` 风险升级逻辑短路**：原 `or "orange" in risk_levels` 让 `count >= 2` 检查失效
- **`audio_checker.run` ad_compliance 回退到文件名**：ASR 不可用时拿文件名冒充内容，导致永远 ok
- **`text_checker.detect_language` 返回键不符文档**：原只返回 `char_counts`，docstring 描述的是 `details`
- **`audio_checker.bgm_match` 空路径崩溃**：`Path("")` 在 Windows 上变成 `Path(".")` 触发 PermissionError

### 测试覆盖

| 文件 | 测试数 | 内容 |
|------|--------|------|
| `tests/test_smoke.py`         | 11 | 模块基本可用性 + 自检 |
| `tests/test_privacy.py`       | 8 | 隐私检测正则覆盖 |
| `tests/test_audio.py`         | 9 | 音频模块存在 + 错误处理 |
| `tests/test_regression_v202.py`   | 9 | v2.0.2 回归测试 |
| `tests/test_regression_v204.py`   | 26 | v2.0.4 回归测试（checks 结构/跨境/总评/隐私校验/脱敏/引用/图像/广告/哈希/别名/版本同步/副本） |
| `tests/test_docx_pdf_v203.py`     | 9 | DOCX/PDF 中文渲染与转义 |
| `tests/test_adlaw_copyright.py`   | 10 | 广告法合规 + 图片版权字段提取 |
| `tests/test_v212.py`              | 11 | jieba 版本兼容 + 字节码/交付守卫 [NEW] |
| **合计** | **93** | ✅ 全部通过 |

## 许可

MIT © 2026 meng24
