# -*- coding: utf-8 -*-
"""材料生成层：把采集到的原始材料变成 PPT / Word / PDF / 笔记 / 纪要 / 日历 / 文章。

所有生成器的输入必须是 core.store 里已入库的材料（带 url/source/published），
或调用方明确提供的原文。不允许生成器自己去"回忆"党史事实。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
