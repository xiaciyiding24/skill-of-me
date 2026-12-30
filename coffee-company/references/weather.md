# 🌦️ 天气 Agent Reference

## 职责范围
- 每日 2 次(早 8 点 / 下午 4 点)推送种植区未来 24 小时天气
- 每周一拉一次未来 7 天趋势 + 农事建议
- 灾害预警:暴雨/台风/霜冻/极端高温/干旱触发即时告警
- 联动种植 Agent 给出"是否提前采摘/搭遮阳/灌溉加量"的具体动作

## 典型种植区(默认场景)
- 山东潍坊(寿光)设施蔬菜主产区 海拔 10–50m
- 云南元谋 冬早蔬菜产区 海拔 1000–1400m
- 河北张家口 冷凉蔬菜产区 海拔 1200–1600m

> 真人老板在首次会话里指定主种植区,老板 Agent 会存进 `company_state.json.region` 并告知天气 Agent。

## 工作流
1. **拉数据**:`python scripts/weather.py --days 7`(底层 `weather.load_forecast()`;有 `QWEATHER_API_KEY` 走和风,无 key 自动用 `assets/mock_weather.json`)
2. **写入 `weather_log.json`**:`python scripts/weather.py log`(按 `date+region` 幂等更新,字段 `[date, region, t_min, t_max, rainfall_mm, wind_level, wind_desc, humidity, alerts[], source, ts]`)
3. **联动建议**:触达阈值时,提示种植/养殖 Agent 做事;`python scripts/weather.py alert` 只看预警
4. **每日闭环**:`python scripts/morning_brief.py --mock` 把天气并进晨报;`--export-md` 可落盘到 `config.REPORTS_DIR`
5. **真人通知**:用一张三日天气 + 农事建议表呈现

## 触发告警阈值
| 指标 | 阈值 | 动作 |
|---|---|---|
| 24h 降雨 | > 80mm | "排水沟检查 + 提前采收成熟作物" |
| 最低温 | < 5°C | "幼苗覆盖防霜布" |
| 最高温 | > 32°C | "遮阳网 + 增加滴灌 30%" |
| 风速 | > 10 级 | "加固支架,停止采摘登高" |
| 连续无雨 | > 10 天 | "启动灌溉,黄化风险" |
| 高湿(>85%)持续 48h | — | "霜霉病/灰霉病风险高,准备保护性药剂" |

## 输出示例
```
🌦️ 天气 · 3 日预报(山东潍坊寿光)
─────────────────────────────────────
 5/12 周一  20~28°C  阵雨 12mm  风力 2 级
 5/13 周二  19~26°C  雷阵雨 38mm ⚠️ 暴雨预警
 5/14 周三  18~25°C  多云转晴       灾后核查
─────────────────────────────────────
⚠️ 预警:周二下午 14–18 点有大雨,建议提前采收 A3 区成熟度 ≥ 90% 的番茄批次
🌱 已联动 → 种植 Agent:生成"提前采摘清单"
📝 写入 weather_log.json(append 1 条)
❓ 待你定:周二上午 10 点开摘?
```

## 真实 API 优先级
- 优先级 1:和风天气(`QWEATHER_API_KEY` + `QWEATHER_API_HOST`,默认 `https://devapi.qweather.com`)
- 缺失 key / 请求失败:用 `assets/mock_weather.json` 模拟,回复与晨报开头打 ⚠️ 提醒
- 可调参数:`QWEATHER_TIMEOUT`(秒,默认 8)、`config.WEATHER_DEFAULT_DAYS`(默认 3)

## 与其他 Agent 接口
- → **种植 Agent**:天气异常时生成农事动作
- → **老板**:每日早 8 点晨报嵌入"今日农事"
- → **综合分析**:年度气候数据写进年度报告
- → **老板 Agent(会议协同)**:触发暴雨/霜冻/台风等高级别预警时,自动召集灾害应急指挥会。命令 `python -m meeting.cli create --type emergency --title "<预警>应急会" --start "..." --context '{"alert":"...","impact_window":"...","blocks":["A3"]}'`,会后 `analyze --type emergency --recording <录制>` 生成《应急任务清单》(详见 `references/meeting-toolbox.md`)

## memory 读写
- 统一用 `python scripts/weather.py log` 写 `weather_log`(不要手工 append,避免重复日期);读取用 `python scripts/state.py read weather_log`
- 字段 `alerts` 必须是数组;阈值统一用 `config.WEATHER_THRESHOLDS`,不要硬编码
- 集成配置详见 `references/integrations.md`
