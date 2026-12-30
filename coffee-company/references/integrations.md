# 🔌 真实集成配置指南(integrations)

> 本 skill 接通 4 项核心真实外部集成 + 1 项可选天气源,均采用 **detect-adapt** 模式:
> 有 key/依赖 → 真实调用;缺失 → 自动降级到 mock/草稿,并在输出中标注"⚠️ 使用 mock"。
> 老板 Agent 首次启动时检测集成状态,告知用户"哪些已接通、哪些在用 mock"。
> 不接通的两项:微信发送(只出稿件)、新爬虫(复用 `bing_search.py`)。

## 1. 腾讯会议 REST API

**用途**:`meeting/tencent.py` 建腾讯会议、查询录制、下载录制。

**所需环境变量**:
| 变量 | 说明 | 获取方式 |
|---|---|---|
| `TENCENT_MEETING_APP_ID` | 应用 ID | 腾讯会议开放平台 → 创建企业自建应用 |
| `TENCENT_MEETING_SECRET` | 应用 Secret | 同上,应用详情页 |
| `TENCENT_MEETING_USER_ID` | 调用方用户 ID(企业内 userid) | 企业管理后台 → 通讯录 |

**签名机制**(已修复):
```python
# 旧版(错误):bare SHA256
# signature = hashlib.sha256(msg.encode()).hexdigest().upper()

# 新版(正确):HMAC-SHA256
signature = hmac.new(SECRET.encode(), msg.encode(), hashlib.sha256).hexdigest().upper()
```

**降级行为**:
- 三变量任一缺失 / `requests` 未装 / 调用异常 → 返回 mock 会议
- mock 会议号格式:`MOCK-<ts>`,join_url 为 `https://meeting.tencent.com/mock/<ts>`
- `note` 字段标注"未配置腾讯会议 API,使用 mock"

**测试命令**:
```bash
# 无 key 时返回 mock 会议 + PPT
python -m meeting.cli create --type interview --title "测试" --start "2026-07-20 10:00" --attendees "a,b"
```

## 2. ASR 语音转写

**用途**:`meeting/asr.py` 把腾讯会议录制(音视频文件)转成文本,供 `analyze` 用。

**三级 detect-adapt**:
| 级别 | 检测条件 | 引擎 | 备注 |
|---|---|---|---|
| 1 | `TENCENT_ASR_SECRET_ID` + `TENCENT_ASR_SECRET_KEY` 齐全 | 腾讯云 ASR(录音文件识别) | 需联网,计费 |
| 2 | `import whisper` 成功(`pip install openai-whisper`) | openai-whisper 本地 | 无网络,首次下载模型 |
| 3 | 上述都无 | 返回 None | CLI 提示"请手动上传转写文本到 `config.TRANSCRIPTS_DIR`" |

**缓存**:`asr_cache.json`(key=文件 SHA256,value=转写文本),避免重复转写同一录音。

**输出**:转写文本落 `config.TRANSCRIPTS_DIR/<meeting_id>.txt`。

**测试命令**:
```bash
# 检测可用引擎
python -c "from meeting.asr import detect_engines; print(detect_engines())"

# 真实转写(给一个音视频文件)
python -m meeting.cli analyze --type interview --meeting-id TEST --recording <音视频路径>
```

**Whisper 安装提示**:
```bash
pip install openai-whisper
# 首次运行自动下载 base 模型(~140MB);也可指定 small/medium/large
```

## 3. 腾讯 ima 知识库(合同模板 + 领域知识)

**用途**:
- `meeting/contract.py`:从 ima 读取客户 B2B 合同模板(销售/采购)
- `scripts/ima_kb.py`:从 ima 搜索领域知识(HR 面试题库/SOP、种植技术/病虫害防治、农产品分级标准/质量安全流程)供对应 Agent 学习更新

**所需环境变量**:
| 变量 | 说明 | 获取方式 |
|---|---|---|
| `IMA_TOKEN` | ima 知识库访问令牌 | ima 控制台 → 知识库 → API 凭证 |
| `IMA_KB_ID`(可选) | 指定知识库 ID | 同上,默认用配置中的 KB |

**三级降级**:
1. `IMA_TOKEN` 存在 → 调 ima API 读模板(支持销售/采购两类)
2. 无 token → 读 `contract_templates/sales_template.md` 或 `procurement_template.md`(本 skill 自带)
3. 文件也缺失 → 用内置 fallback 模板(写在 `contract.py` 里)

**`load_contract_template()` 返回 `(template, source)`**,source ∈ {"ima", "local", "builtin"},便于追溯模板来源。

**如何把 ima 模板导出到本地**:
1. 在 ima 知识库中找到合同模板文档
2. 复制全文到 `contract_templates/sales_template.md`(或 procurement)
3. 用 `{partner}` `{price_cny}` `{quantity}` 等 placeholder 替换具体值
4. 详见 `contract_templates/README.md`

**测试命令**:
```bash
# 不配 IMA_TOKEN 时走 local 模板
python -m meeting.cli contract --partner "测试客户" --terms '{"quantity":"1000","price_cny":"6"}'
```

## 4. 邮件 SMTP

**用途**:`notify.py` 把合同/会议内容/营销稿件通过邮件发给客户,邮件日志写 `email_log.json`。

**所需环境变量**:
| 变量 | 说明 | 示例 |
|---|---|---|
| `SMTP_HOST` | SMTP 服务器 | `smtp.exmail.qq.com` |
| `SMTP_PORT` | 端口 | `465`(SSL)或 `587`(STARTTLS) |
| `SMTP_USER` | 发件邮箱 | `boss@farm.example.com` |
| `SMTP_PASS` | 邮箱授权码 | (邮箱设置 → 客户端授权码) |
| `SMTP_FROM`(可选) | 显示发件人 | 默认同 SMTP_USER |
| `SMTP_USE_SSL`(可选) | 是否 SSL | `true`(默认)/`false`(用 STARTTLS) |

**降级行为**:
- `_has_smtp()` 检测 SMTP_HOST/USER/PASS 是否齐全
- 齐全 → SMTP 真实发送
- 缺失 → `_save_eml_draft()` 生成 `.eml` 草稿到 `outputs/email_draft_<ts>.eml`,提示"请用邮件客户端打开 .eml 文件检查后发送"
- 无论真实发送还是草稿,都写 `email_log.json`(to/subject/status/ts/message_id/path)

**客户邮箱来源**:`crm.py` 维护 `customers.json`,销售 Agent 在 lead 转化时写入客户邮箱,`notify.py send --to <email>` 直接用,或 `notify.py send --customer <客户名/ID>` 从 customers.json 查邮箱。

**测试命令**:
```bash
# 无 SMTP 配置时生成 .eml 草稿
python scripts/notify.py send --to test@example.com --subject "测试" --body "测试内容"

# 真实发送(需配齐 SMTP_*)
python scripts/notify.py send --to customer@x.com --subject "合同草稿" --body "见附件" --attach outputs/contract_draft_xxx.md

# 查发送日志
python scripts/notify.py log
```

## 5. 和风天气(可选)

**用途**:`scripts/weather.py` 拉未来 3–7 天预报,生成暴雨/霜冻/高温/大风/高湿预警并写入 `weather_log`。

**所需环境变量**:
| 变量 | 说明 | 获取方式 |
|---|---|---|
| `QWEATHER_API_KEY` | 和风天气 API Key | 和风天气控制台 → 项目管理 |
| `QWEATHER_API_HOST`(可选) | API 域名 | 默认 `https://devapi.qweather.com`(商业版用专属域名) |
| `QWEATHER_TIMEOUT`(可选) | 请求超时秒数 | 默认 `8` |

**降级行为**:
- 无 key / 请求失败 → 读 `assets/mock_weather.json`,输出标注"⚠️ 模拟数据"
- 晨报 `morning_brief.py` 支持 `--mock`(强制模拟)/ `--no-weather`(完全跳过)

**测试命令**:
```bash
python scripts/weather.py --mock --days 3
python scripts/weather.py log --mock      # 幂等写 weather_log
```

## 6. 微信发送(只出稿件,不接真实)

**用途**:`notify.py send_wechat_draft()` 永远只生成稿件,不调企业微信 API。

**理由**:用户在方案中明确"微信发送只出稿件人工发",不接真实集成。

**行为**:
- 生成 `outputs/wechat_draft_<ts>.md`(含收件人/内容/建议发送平台)
- 提示"请手动复制内容到企业微信发送"
- 不写 `email_log.json`(微信日志暂不记录)

**命令**:
```bash
python scripts/notify.py wechat --to "客户张总" --content "合同草稿已发您邮箱,请查收"
```

## 7. 老板 Agent 首次启动检测流程

老板 Agent 在第一次接到用户消息时,调用以下检测逻辑(实现可放在 `scripts/notify.py` 的 `detect` 子命令,或老板 reference 里手写):

| 集成 | 检测 | 接通 | 未接通 |
|---|---|---|---|
| 腾讯会议 | `TENCENT_MEETING_APP_ID` 等 3 变量 | ✅ 真实建会 | ⚠️ mock 会议 |
| ASR | `detect_engines()` 返回非空 | ✅ 自动转写 | ⚠️ 手动上传转写 |
| ima | `IMA_TOKEN` | ✅ ima 模板 | ⚠️ 本地模板 |
| SMTP | `SMTP_HOST/USER/PASS` | ✅ 真实发邮件 | ⚠️ .eml 草稿 |
| 微信 | (永远 mock) | - | ⚠️ 仅出稿件 |
| 天气 | `QWEATHER_API_KEY` | ✅ 真实预报 | ⚠️ 模拟天气 |

老板 Agent 在问候语中输出检测结果,例如:
```
🔌 集成状态:
  ✅ 腾讯会议:已接通(将真实建会)
  ⚠️ ASR:未配置(用 Whisper 本地?或手动上传转写?)
  ⚠️ ima:未配置(用本地合同模板)
  ⚠️ SMTP:未配置(邮件生成 .eml 草稿,需手动发)
  ⚠️ 微信:仅出稿件(按你的选择不接真实)
  ⚠️ 天气:未配置(用模拟天气,报告会标注)

要接通哪些?我可以告诉你怎么配。
```

## 8. 不做的事(明确边界)

- ❌ 不接微信真实发送(用户未选,只出稿件)
- ❌ 不造新爬虫(复用项目已有 `bing_search.py`)
- ❌ 不生成 `.docx` 二进制(平台限制,保留 `.md`)
- ❌ 不接公司银行 API(预留 v2.0)
- ❌ 不动 `sync.ps1`/`sync.sh` 逻辑(仅路径改环境变量)
