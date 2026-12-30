# -*- coding: utf-8 -*-
"""astro — 星座运势预测核心包（astro-fortune skill）

模块：
  cities       中国城市经纬度库（出生地 → 坐标，含夏令时表）
  ephemeris    星历引擎（太阳/月亮/行星黄经、逆行、恒星时、上升/中天，纯标准库）
  chart        本命盘：星座判定、Placidus 宫位、相位、元素/模式量化分布
  knowledge    权威解读知识库（12星座/10行星/12宫位/相位/行运释义，原创建模于经典著作体系）
  scoring      量化评分模型（行星权重×相位性质×容许度→0-100 六域评分+置信度）
  forecast     行运推演：日/周/月/半年/全年 运势与关键行运事件
  remedy       开运指南：守护石/水晶/颜色/数字/方位/金属（本命+行运双层推导）
  report       报告渲染：Markdown / JSON / Obsidian frontmatter / 今日速递 / 精简速览
  synastry     情侣合盘：双人交叉相位 × 四维关系评分（亲密/沟通/稳定/激情）+ 元素化学
  knowledge_base  11类知识库适配器（ima/dify/Obsidian/语雀/思源/flomo/notion 等）+ SQLite 历史库

运行时零第三方依赖。所有输出为占星文化参考，含免责声明，不构成现实决策依据。
"""
import sys

sys.dont_write_bytecode = True  # 交付包禁止 .pyc 字节码残留

__version__ = '1.2.1'
__all__ = ['cities', 'ephemeris', 'chart', 'knowledge', 'scoring',
           'forecast', 'remedy', 'report', 'synastry']
