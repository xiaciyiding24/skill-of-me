"""支持 ``python -m finmark ...`` 调用入口。"""
import sys

sys.dont_write_bytecode = True

from finmark.cli import main

if __name__ == "__main__":
    sys.exit(main())
