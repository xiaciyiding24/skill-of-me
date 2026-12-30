#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""meeting_automation.py · 兼容入口(薄包装)

旧版 1815 行单文件已拆分为 skill 根目录的 meeting/ 包(12 个模块)。
本文件保留为兼容入口,所有命令转发到 meeting.cli,旧调用方式不变:

  python meeting_automation.py create --type interview --title ... --start "..."
  python meeting_automation.py analyze --type interview --meeting-id ... --transcript ...
  python meeting_automation.py schedule --type negotiation --participants a,b

新增能力:
  python meeting_automation.py analyze --type ... --recording <音视频路径>  # 自动 ASR
  python meeting_automation.py todos --briefing                            # 待办推进检查

详见 references/meeting-toolbox.md。
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path

# 让 Python 找到 meeting 包(位于本文件上级目录)与 config/state(位于本目录)
_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from meeting import cli

if __name__ == "__main__":
    cli.main()
