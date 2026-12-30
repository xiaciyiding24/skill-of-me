# -*- coding: utf-8 -*-
"""knowledge_base — astro-fortune 知识库/数据库交互层

模块：
  kb_http      零依赖 HTTP JSON 工具（头键名原样发送，ima 服务端按原样校验）
  ima_client   腾讯 ima OpenAPI 客户端（幂等写入 + 分块 + 限频）
  astro_store  SQLite 星盘/运势历史库（写入/查询/复盘校准）
  kb_render    星盘/运势 → 知识库 Markdown（渲染产物 = 读取端解析契约）
  kb_adapters  十一类知识库适配器（markdown/obsidian/sqlite/json/csv/ima/dify/
               notion/yuque/siyuan/flomo）
  kb_sync      目标管理 + bundle 构建 + 失败隔离同步
  kb_reader    从知识库读回（读卡/日报 + 跨目标搜索）

零第三方依赖：只用标准库；联网适配器失败被 kb_sync 隔离，不影响离线功能。
"""
import sys

sys.dont_write_bytecode = True  # 交付包禁止 .pyc 字节码残留
