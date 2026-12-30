#!/usr/bin/env python
"""fin-marketing-materials 一键入口：多平台采集→统一下载→Word报告→zip交付包。

常用示例：
  python scripts/run_collection.py doctor                         # 环境/依赖/浏览器自检
  python scripts/run_collection.py platforms                      # 查看平台能力与鉴权差异矩阵
  python scripts/run_collection.py all --out output --limit-sources 5   # 小范围全流程
  python scripts/run_collection.py collect --types fund wmc --out output
  python scripts/run_collection.py collect --url "https://mp.weixin.qq.com/s/xxx" --out output
  python scripts/run_collection.py collect --url-file links.csv --no-download --out output
  python scripts/run_collection.py download --out output --limit 100    # 为存量库补下文件
  python scripts/run_collection.py report --out output
  python scripts/run_collection.py package --out output
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # CLI 直跑也不落 pyc
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finmark.cli import main

if __name__ == "__main__":
    sys.exit(main())
