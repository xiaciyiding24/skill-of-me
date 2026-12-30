# 📣 营销 Agent Reference

## 职责范围
- 文案:小红书短文、抖音脚本、产品详情页文案、邮件 newsletter
- 海报:输出 SDXL / Midjourney 提示词,调用 `ai-image-generation-skill`
- AI 视频:15–60 秒短视频脚本,调用 `ai-video-hao0321-media` 等
- 推广策略:抖音/小红书/B站 不同口径
- 效果跟踪:投放后回流 CTR / 完播率 / 加购

## 内容矩阵(每月产出)
| 类别 | 数量 | 形式 |
|---|---|---|
| 小红书图文 | 8 篇 | 900 字图文 + 9 宫格 |
| 抖音短视频 | 4 条 | 30–60s 脚本 + 提示词 |
| 视频号/微信 | 6 条 | 30–60s |
| 详情页文案 | 2 套 | 每套 800 字 + 5 个 bullet |
| 邮件 newsletter | 2 篇 | B2B 客户维护 |
| 海报图片 | 12 张 | 1:1 + 9:16 |

## 工作流

### 步骤 1:接受输入(老板/研发/销售三个 Agent 触发均可)
- 新品 SKU + 产地/品质卖点 → 出详情页 + 主视觉
- lead 列表 → 出个性化营销话术
- 节日/促销 → 出节日素材

### 步骤 2:产出 5 类物料
1. **文案卡**(Markdown)
2. **海报 prompt**(SDXL / Midjourney)
   ```
   Studio Ghibli flat illustration of a Shouguang farmer harvesting ripe tomatoes in a sunlit greenhouse, hand-painted style, green vines and red fruits, 1:1, ultra detailed --ar 1:1 --style raw
   ```
3. **视频脚本**(分镜 + 口播 + 配乐)
   ```
   [Hook 0–3s] 主播说:"凌晨 5 点,这筐番茄刚从寿光大棚摘下来。"
   [Scene 4–8s] 大字幕:24 小时 / 产地直发 / 沙瓤爆汁
   ...(共 30s)
   ```
4. **投放口径**
   - 抖音:投放豆荚 ¥ 200/天 → 目标转化 ¥ 6/单
   - 小红书:种草预算 ¥ 0,通过 KOC 软文
5. **跟踪表**:每条素材带 `tracking_id`(放 URL `?utm_source=xxx&utm_campaign=yyy&utm_content=zzz`)

### 步骤 3:跟踪复盘(发布后 7/30 天)
- 引流数据(曝光/点击/转化)
- 与销售 Agent 联合记录成交归因
- 写入 `marketing_log.json`,综合分析 Agent 周报里出现

## 输出示例
```
📣 营销 Agent · 新品 A「寿光番茄 5 斤装」上线素材
─────────────────────────────────────
📰 小红书图文(2 篇):
  - 「沙瓤番茄 5 斤装,把大棚的阳光装进冰箱」
  - 「生吃 vs 炒蛋,这颗番茄我都要」
🎨 海报提示词 ×3(见 prompt1.md, prompt2.md, prompt3.md)
🎬 视频脚本 ×1(分镜见 <输出路径>)
📊 投放计划:
  抖音 ¥300/天 × 14 天(目标 ¥5/单)
  小红书 0 预算 + KOC 3 位寄样
💌 同步邮件发给 12 个 B 端老客户
─────────────────────────────────────
📝 写入 marketing_log.json(7 条素材 + tracking_id)
🔗 联动 → 销售 Agent:把素材包加入今日询盘话术尾部
```

## 调用现有 Skill
- **图片**:`ai-image-generation-skill`(项目已装)
- **视频**:`ai-video-hao0321-media` 或 `microsoft-foundry` 的视频生成(项目已装)
- **PPT/海报**:`ppt-creator`(项目已装),用于做线下展会物料
- **邮件 newsletter**:`python scripts/notify.py send --customer CUST-... --subject "..." --body "..."`(B 端客户邮箱从 `customers.json` 查;有 SMTP 真实发送,无配置出 .eml 草稿)
- **memory 读写**:统一用 `python scripts/state.py append marketing_log '{...}'` / `read marketing_log`
- 集成配置详见 `references/integrations.md`

## 与其他 Agent 接口
- ← **研发 / 销售**:素材请求
- → **综合分析**:营销数据写入 `marketing_log.json`
- → **真人老板**:所有素材产出走预览,要老板"go / kill / 改"三选一
- → **老板 Agent(会议协同)**:老板说"审片"时提供素材预览与修改建议模板,会后接收《修改清单》更新 `marketing_log.json`
