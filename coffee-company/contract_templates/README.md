# 合同模板目录

本目录存放农产品购销/农资采购合同模板,供 `meeting/contract.py` 读取。

## 文件清单

| 文件 | 用途 | 占位符 |
|------|------|--------|
| `sales_template.md` | 农产品销售合同(我方=卖方) | `{seller}` `{buyer}` `{sku}` `{batch}` `{quantity}` `{unit}` `{price_cny}` `{price_usd}` `{total_cny}` `{delivery_date}` `{delivery_place}` `{shipping}` `{payment}` `{sign_date}` |
| `procurement_template.md` | 农资/物资采购合同(我方=买方) | 同上 + `{quality_standard}` |

## 模板加载优先级

`contract.py` 的 `load_contract_template()` 按以下顺序加载:

1. **腾讯 ima 知识库**(优先):配置 `IMA_TOKEN` + `IMA_KB_ID` 后,从 ima 知识库读取最新模板
2. **本地模板**(次选):读取本目录的 `sales_template.md` / `procurement_template.md`
3. **内置 fallback**(兜底):`contract.py` 内置的简化模板

## 如何从 ima 知识库导出模板放这里

如果暂未配置 ima API 凭证,但想用 ima 知识库里维护的模板:

1. 在腾讯 ima 中打开知识库,找到「销售合同模板」「采购合同模板」文档
2. 复制全文,保存为本目录下对应的 `.md` 文件
3. 模板内保留 `{占位符}` 格式(花括号包裹的字段名),`contract.py` 会自动填充

## 占位符说明

合同生成时,以下占位符会被实际值替换:

| 占位符 | 含义 | 默认值 |
|--------|------|--------|
| `{seller}` | 卖方名称 | company_state 公司名(销售)/ 传入 partner(采购) |
| `{buyer}` | 买方名称 | 传入 partner(销售)/ company_state 公司名(采购) |
| `{sku}` | 产品名称 | 当季农产品 |
| `{batch}` | 批次号 | 待定 |
| `{quantity}` | 数量 | 1000 |
| `{unit}` | 计量单位 | kg |
| `{price_cny}` | 单价(¥) | 6 |
| `{price_usd}` | 参考价(USD) | 0.85 |
| `{total_cny}` | 总价(¥) | 6000 |
| `{delivery_date}` | 交货时间 | 待定 |
| `{delivery_place}` | 交货地点 | 待定 |
| `{shipping}` | 运输方式 | 产地交货 |
| `{payment}` | 付款条款 | 预付 30%,发货前 70% |
| `{quality_standard}` | 质量标准(仅采购) | 按双方确认的样品执行,附农残检测报告 |
| `{sign_date}` | 签约日期 | 当天日期 |

## 修改模板

直接编辑本目录的 `.md` 文件即可。修改后下次生成合同立即生效,无需重启。

> 注意:模板内的 `{占位符}` 必须保留花括号,且字段名与上表一致。未知占位符会被原样保留(不会报错)。
