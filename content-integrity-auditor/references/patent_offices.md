# 专利局与检索系统速查

> 完整数据见 `data/patent_databases.json`。

## 中国（CNIPA）

### 专利类型
- **发明专利**：审查实质，保护期 20 年
- **实用新型**：初审，保护期 10 年
- **外观设计**：初审，保护期 15 年（2021 修订后）

### 检索入口
- 中国专利电子申请网：https://pss-system.cnipa.gov.cn/
- Patentics（商业检索）：https://www.patentics.com/
- 合享智慧（商业检索）：https://www.inco-patent.com/
- 润桐数据（商业检索）：https://www.rainpat.com/

### 字段
- 申请号（年份 + 类型 + 序号）
- 公开号/公告号
- 申请人/专利权人
- 发明人
- IPC 分类号 / CPC 分类号
- 摘要/权利要求/说明书
- 法律状态（实质审查/授权/无效）

### 关键步骤
1. **技术分解**：把方案拆成 1-3 个技术特征
2. **关键词扩展**：中英文同义词、上位/下位词
3. **IPC 分类定位**：用分类号缩小范围
4. **申请人追踪**：查竞争对手专利布局
5. **同族专利**：查 WO/PCT 看海外布局

## 美国（USPTO）

### 专利类型
- Utility Patent（实用专利）：20 年
- Design Patent（外观专利）：15 年（2015 后）
- Plant Patent（植物专利）：20 年
- Provisional Application（临时申请）：12 个月优先权

### 检索入口
- USPTO 检索：https://www.uspto.gov/patents/search
- PAIR/PEDS（申请案状态）：https://patentcenter.uspto.gov/
- PubEAST/PubWEST（公开检索）
- Patent Full-Text Database（FTDB）

### API
- 开发者门户：https://developer.uspto.gov/
- 免费；Bulk Data：https://bulkdata.uspto.gov/

## 欧洲（EPO）

### 专利类型
- European Patent（EP）：申请 EPO 后可在成员国生效
- Unitary Patent（2023 生效）：统一专利法院

### 检索入口
- Espacenet：https://worldwide.espacenet.com/（覆盖 100+ 国）
- EPO Open Patent Services（OPS）API

## WIPO / PCT

### 国际申请
- PCT（Patent Cooperation Treaty）：单一申请 → 进入各国
- 进入国家阶段：30 个月（部分 31 个月）

### 检索入口
- PATENTSCOPE：https://patentscope.wipo.int/
- WIPO IP Portal

## 日本（JPO）

- 检索入口：https://www.j-platpat.inpit.go.jp/
- 含和文/英文检索
- 公开番号/登録番号

## 韩国（KIPRIS）

- 检索入口：https://www.kipris.or.kr/
- 含专利/实用新型/外观/商标
- KIPRIS Plus 提供高级检索
- 提供中英文检索

## 台湾（TIPO）

- 检索入口：https://www.tipo.gov.tw/
- 专利/商标/著作权检索
- 公开/公告数据 + 法律状态

## 香港（HKIPD）

- 设计专利 + 商标
- 发明专利通过 PCT/EP 注册

## 澳门

- 经济及科技发展局：https://www.dsedt.gov.mo/
- 主要商标与设计专利

## 检索策略

### 新颖性检索（Novelty Search）
1. 提取权利要求关键技术特征
2. 关键词 + 分类号 + 申请人组合
3. 重点关注优先权日之前的现有技术
4. 对比最接近的现有专利的差异

### 创新性检索（Inventiveness Search）
1. 找出最接近的现有技术
2. 评估"非显而易见性"
3. 通常需要技术领域普通技术人员视角

### 无效检索（Invalidity Search）
1. 全方位扩展关键词/分类号
2. 关注海外/早期/非专利文献
3. 通常需要专业检索机构

## 检索质量评估

| 维度 | 标准 |
|------|------|
| 全面性 | 是否覆盖主要专利局 |
| 准确性 | 检索结果与查询意图匹配度 |
| 深度 | 是否到达相关 IPC 邻域 |
| 时效 | 是否包含最新公开专利 |

## 重要原则

- 检索无止境：**没有"绝对新颖性"**，只有"商业可接受的新颖性"
- 早期公开有奖励（中国 2021 修订：发明专利自申请 3 年内授权可获补偿）
- 单一来源不足：至少查 3 个专利局 + 非专利文献

## 实用工具

- Google Patents：免费、覆盖广、机器翻译
- Lens.org：免费 + 全文检索
- The Lens：https://www.lens.org/
- Orbit Intelligence（商业）
- PatSnap（商业）

## 同族专利与优先权

- 同族专利：基于同一优先权在不同国家/地区获得的专利
- INPADOC 法律状态
- 优先权日 vs 申请日 vs 公开日 vs 授权日