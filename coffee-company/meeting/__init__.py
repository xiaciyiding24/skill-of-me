#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""coffee-company meeting 包:会议协同工具箱(老板/HR/销售 共用)。

子模块:
  _common    共享辅助(路径/memory/告警/知识库)
  tencent    腾讯会议 REST API(HMAC-SHA256 签名 + 录制管理)
  ppt        PPT 生成(python-pptx + Markdown 回退)
  reports    报告生成(面试/纪要/巡检/审片/应急)
  contract   合同生成(ima API + 本地模板 + 内置 fallback)
  calendar   推进日历 + 待办提醒检查
  schedule   智能排程
  analyze    会议分析流水线(10 个 analyzer)
  asr        语音转写(Whisper 本地,腾讯云待接入,detect-adapt)
  assist     会前预案/会中提示卡/会后跟进
  scorecard  面试评分卡
  cli        统一 CLI 入口(11 子命令)

CLI 用法:
  python -m meeting.cli create --type interview --title ... --start "YYYY-MM-DD HH:MM"
  python -m meeting.cli analyze --type interview --meeting-id ... --recording <音视频路径>
  python -m meeting.cli schedule --type negotiation --participants a,b
"""
import sys
sys.dont_write_bytecode = True  # v3.0:禁止 .pyc,避免二进制文件被平台拒

from . import _common, tencent, ppt, reports, contract, calendar, schedule, analyze, assist, scorecard

# asr 可选(可能缺依赖)
try:
    from . import asr
except Exception:
    asr = None  # type: ignore

__all__ = ["_common", "tencent", "ppt", "reports", "contract",
           "calendar", "schedule", "analyze", "assist", "scorecard", "asr"]
