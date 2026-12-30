# -*- coding: utf-8 -*-
"""数据与引擎自检（供 CLI --selfcheck 与 MCP selfcheck 工具复用）。

校验内容：
  1. 历法数据完整性：201 年农历表（1900-2100）、201 年 × 24 节气表
  2. 城市表（≥350 城市）与调候表（10 日主 × 12 月 = 120 条）
  3. 排盘锚点：1949-10-01=甲子日；示例命盘四柱
  4. 版本一致性：bazi/__init__.py 的 __version__ 与 SKILL.md frontmatter
"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path

try:
    from . import __version__
    from .lunar_table import LUNAR_YEARS
    from .solar_terms import TERMS, TERM_NAMES
    from . import calendar_cn as C
    from . import cities as CT
    from . import analysis as A
    from . import pillar as P
except ImportError:  # 直接以脚本方式运行（sys.path 已指向 bazi/）
    import re as _re
    _init_text = (Path(__file__).resolve().parent / "__init__.py").read_text(
        encoding="utf-8")
    _m = _re.search(r'__version__\s*=\s*"([^"]+)"', _init_text)
    __version__ = _m.group(1) if _m else "0.0.0"
    from lunar_table import LUNAR_YEARS  # type: ignore
    from solar_terms import TERMS, TERM_NAMES  # type: ignore
    import calendar_cn as C  # type: ignore
    import cities as CT  # type: ignore
    import analysis as A  # type: ignore
    import pillar as P  # type: ignore

REF_DIR = Path(__file__).resolve().parent.parent / "references"


def _skill_version():
    """从 SKILL.md frontmatter 读版本（存在时）。"""
    skill = Path(__file__).resolve().parent.parent / "SKILL.md"
    if not skill.is_file():
        return None
    for line in skill.read_text(encoding="utf-8").splitlines()[:20]:
        line = line.strip()
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip().strip('"')
    return None


def run_selfcheck():
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1) 农历表
    years = sorted(LUNAR_YEARS)
    ok = years and years[0] == 1900 and years[-1] == 2100 and len(years) == 201
    add("农历表覆盖", ok, f"{len(years)} 年（{years[0]}-{years[-1]}）" if ok
        else f"异常：{len(years)} 年")

    # 2) 节气表
    ok = (sorted(TERMS) == years and len(TERM_NAMES) == 24
          and all(len(v) == 192 for v in TERMS.values()))
    add("节气表覆盖", ok,
        f"{len(TERMS)} 年 × 24 节气（分钟级）" if ok else "长度或年份异常")

    # 3) 城市表
    n_city = len(CT.CITIES)
    add("城市坐标表", n_city >= 350, f"{n_city} 个城市")

    # 4) 调候表
    n_th = sum(len(v) for v in A.TIAO_HOU.values())
    add("调候用神表", n_th == 120, f"{n_th} 条（10 日主 × 12 月）")

    # 5) 排盘锚点
    anchor = C.gz_name(C.day_gz_index(_dt.date(1949, 10, 1)))
    add("排盘锚点", anchor == "甲子", f"1949-10-01 = {anchor}日")

    # 6) 示例命盘
    try:
        ch = P.build_chart("自检", "male", 1990, 8, 15, 7, 30, city_name="济南")
        gz = ch.gz_names
        ok = gz == ["庚午", "甲申", "壬子", "甲辰"]
        add("示例命盘排盘", ok, "、".join(gz))
    except Exception as exc:
        add("示例命盘排盘", False, f"异常：{exc}")

    # 7) 参考文档
    refs = sorted(REF_DIR.glob("*.md")) if REF_DIR.is_dir() else []
    add("参考文档", len(refs) >= 1, f"{len(refs)} 篇")

    # 8) 版本一致性
    skill_ver = _skill_version()
    ok = skill_ver is None or skill_ver == __version__
    add("版本一致性", ok,
        f"_init={__version__} / SKILL={skill_ver or '未找到'}")

    # 9) 跨文件一致性（版本链全量/文档路径/工具/参数/数据规模/交付卫生）
    try:
        try:
            from . import consistency as CS
        except ImportError:
            import consistency as CS  # type: ignore
        rep = CS.check(Path(__file__).resolve().parent.parent)
        failed = [c["name"] for c in rep["checks"] if not c["ok"]]
        add("跨文件一致性", rep["ok"],
            f"{rep['passed']}/{len(rep['checks'])} 项通过" if not failed
            else f"失败项：{failed}")
    except Exception as exc:
        add("跨文件一致性", False, f"异常：{exc}")

    return {
        "ok": all(c["ok"] for c in checks),
        "version": __version__,
        "checks": checks,
    }


if __name__ == "__main__":
    import json
    import sys
    sys.dont_write_bytecode = True
    result = run_selfcheck()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 1)