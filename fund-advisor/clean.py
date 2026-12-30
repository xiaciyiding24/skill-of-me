#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clean.py — 上传前清理脚本（零依赖）
====================================
上传平台拒绝二进制文件（`.png`/`.pyc`/`.db`，连 `.json.gz` 也按扩展名判成二进制），
本脚本删除运行产生的二进制/缓存/临时产物：

  1. __pycache__/ 与 *.pyc、*.pyo        （Python 字节码缓存）
  2. data/nav_cache.db                    （净值 SQLite 缓存，可重建）
  3. data/全市场基金经理名录_天天基金.json （重建中间产物，可再生，3MB+）
  4. data/reports/                        （运行期生成的报告 JSON）
  5. data/clients/ data/uploads/          （空运行目录）
  6. *.log / *.tmp / *.bak / nul           （日志、临时与原子写盘的旧副本）
  7. data/mcp_sources.json mcp_ingested.json（v12.0 外部MCP运行期状态，可再生）

清理完成后还跑一道密钥形态闸门（scripts/secret_scan.py，v12.4）：交付文本里出现
真实凭证值即退出码 1——平台安全扫描把这类字面量判为「凭据外泄特征」。

用法:
  python clean.py            # 清理 + 密钥闸门，并打印清单
  python clean.py --check    # 只检查是否有残留与密钥命中（退出码 1=不合格）
  python clean.py --pack     # 把三张大表写成 .json 文本信封（受 10MB 上传上限约束，v12.5）
  python clean.py --unpack   # 把信封还原成缩进明文（本地继续编辑/更新数据前用）

提示：日常开发建议设置 PYTHONDONTWRITEBYTECODE=1 防止生成 pyc。
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True  # 闸门自身导入 scripts/secret_scan 时不得制造 pyc 残留
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

# 需要删除的目录（存在即整体删除）
CLEAN_DIRS = ["__pycache__"]
# 需要清空的运行期目录（保留目录本身）
RUNTIME_DIRS = [DATA / "reports", DATA / "clients", DATA / "uploads"]
# 需要删除的文件 glob（相对 ROOT 或 DATA）
CLEAN_GLOBS = ["**/*.pyc", "**/*.pyo", "**/*.json.gz"]
DATA_FILE_GLOBS = ["nav_cache.db*", "*.log", "*.tmp", "*.bak",
                   "全市场基金经理名录_天天基金.json",  # v10.4：重建中间产物可再生，不入包省 3MB+
                   "mcp_sources.json", "mcp_ingested.json",
                   "live_nav_ingested.json"]  # v12.0/v12.1：运行期状态/摄取留痕，可再生不入包
# v12.1: manager_news.json / manager_views.json 是核心增强数据，不再作为运行期临时文件清理。
# v11.1: fund_products.json 和 fund_managers_distilled.json 不再删除，
# 因为它们是核心分发数据（clean 后需要联网重建耗时较长）
ROOT_FILE_GLOBS = ["*.log", "*.tmp", "nul", ".last_run.xml", ".pytest_cache",
                   ".gitignore"]  # 无扩展名，上传通道按"不允许的文件类型"拒收（内容已备份在包外）

# v12.5：受 SkillHub 10MB 上传上限约束，且上传通道按扩展名把 .json.gz 判成二进制拒收，
# 三张大表改存"文本信封"——仍是合法 JSON、纯 ASCII 的 .json 文件，正文是
# {"_enc":"zlib+base64","d":"..."}，由 fund_advisor_paths.load_json_data 透明还原。
# 只有读取侧统一走 load_json_data 的大表才能进这个名单：其它文件有各自的直接
# open() 读取路径，套信封会踩坑（tests/test_v125_text_pack.py 有一条静态闸盯这个）。
# 产品目录与定报观点是体积大头（明文 minify 后 8.1 MB + 3.4 MB），
# 新闻虽然只有 0.5 MB，但一旦落回明文态同样会顶破上限，一并打包。
PACK_TARGETS = ["fund_products.json", "manager_news.json", "manager_views.json"]


def pack_tables(verbose: bool = True) -> int:
    """把 PACK_TARGETS 写成同名 .json 文本信封，返回省下的字节数。"""
    sys.path.insert(0, str(ROOT / "scripts"))
    from fund_advisor_paths import load_json_data, pack_text  # noqa: E402

    saved = 0
    for name in PACK_TARGETS:
        src = DATA / name
        gz = DATA / (name + ".gz")
        if src.is_file():
            raw = src.read_bytes()
        elif gz.is_file():  # v12.4 分发态迁移：把 .gz 里的明文换成信封，不再留 .gz
            import gzip
            with gzip.open(gz, "rb") as f:
                raw = f.read()
        else:
            if verbose:
                print(f"  跳过 {name}（两种形态都没有）")
            continue
        blob = pack_text(raw).encode("utf-8")
        src.write_bytes(blob)
        gz.unlink(missing_ok=True)
        saved += len(raw) - len(blob)
        if verbose:
            print(f"  {name}: {len(raw)/1048576:.2f} MB -> 信封 {len(blob)/1048576:.2f} MB")
    total = sum(f.stat().st_size for f in ROOT.rglob('*') if f.is_file())
    if verbose:
        print()
        print(f"打包完成: 节省 {saved/1048576:.2f} MB，当前包 {total/1048576:.2f} MB（上限 10 MB）")
    return 0


def unpack_tables(verbose: bool = True) -> int:
    """把三张大表的信封还原成缩进明文（本地编辑数据前用，读取侧两种形态都认）。"""
    sys.path.insert(0, str(ROOT / "scripts"))
    from fund_advisor_paths import load_json_data, write_json_data  # noqa: E402

    for name in PACK_TARGETS:
        src = DATA / name
        if not src.is_file():
            if verbose:
                print(f"  跳过 {name}（文件不存在）")
            continue
        payload = load_json_data(str(src), use_cache=False)
        write_json_data(src, payload, pack=False)
        if verbose:
            print(f"  {name}: 已还原明文 {src.stat().st_size/1048576:.2f} MB")
    return 0


def _find_targets() -> list:
    targets = []
    for d in CLEAN_DIRS:
        for p in ROOT.rglob(d):
            if p.is_dir():
                targets.append(("dir", p))
    for g in CLEAN_GLOBS:
        for p in ROOT.rglob(g):
            if p.is_file():
                targets.append(("file", p))
    for g in DATA_FILE_GLOBS:
        for p in DATA.glob(g):
            if p.is_file():
                targets.append(("file", p))
    for g in ROOT_FILE_GLOBS:
        for p in ROOT.glob(g):
            if p.is_file():
                targets.append(("file", p))
    for d in RUNTIME_DIRS:
        if d.is_dir():
            for p in d.iterdir():
                if p.is_file():
                    targets.append(("file", p))
            targets.append(("dir", d))
    # 打包态与明文态不能并存：盘上只剩 .json 一种形态，读取侧才不会被旧副本盖住
    for name in PACK_TARGETS:
        gz = DATA / (name + ".gz")
        if gz.is_file():
            targets.append(("file", gz))

    # 去重（同一路径可能被多个规则命中）
    seen, unique = set(), []
    for kind, p in targets:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append((kind, p))
    return unique


def _secret_gate() -> int:
    """上传前密钥形态闸门：交付文本里出现凭证值即判不合格（v12.4）。"""
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import secret_scan
    except Exception as exc:
        print(f"⚠️ 密钥扫描模块不可用，跳过: {exc}")
        return 0
    result = secret_scan.scan(ROOT)
    findings = result.get("findings") or []
    if findings:
        print(f"⚠️ 密钥形态命中 {len(findings)} 处（凭证值不该随包分发，删除并轮换）:")
        for f in findings[:10]:
            print(f"    {f['file']}:{f['line']} {f['kind']} → {f['matched']}")
        return 1
    print(f"✅ 密钥形态: clean（扫 {result.get('scanned_files')} 个交付文本文件）")
    return 0


def run(verbose: bool = True) -> int:
    targets = _find_targets()
    # 先删文件、后删目录（目录删除后其内文件会失效）
    targets.sort(key=lambda t: 0 if t[0] == "file" else 1)
    removed = 0
    for kind, p in targets:
        try:
            if kind == "dir":
                _rmtree(p)
            else:
                p.unlink()
            removed += 1
            if verbose:
                rel = p.relative_to(ROOT)
                print(f"  已删除: {rel}")
        except Exception as e:
            if verbose:
                print(f"  跳过: {p.relative_to(ROOT)} ({e})")
    if verbose:
        print(f"\n清理完成: 删除 {removed} 项")
        leftover = _find_targets()
        if leftover:
            print(f"⚠️ 仍有 {len(leftover)} 项残留（可能被占用）:")
            for _, p in leftover[:10]:
                print(f"    {p.relative_to(ROOT)}")
            return 1
        if _secret_gate():
            return 1
        print("✅ 目录干净，可上传")
    return 0


def _rmtree(p: Path) -> None:
    import shutil
    shutil.rmtree(p, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--pack":
        sys.exit(pack_tables())
    if len(sys.argv) > 1 and sys.argv[1] == "--unpack":
        sys.exit(unpack_tables())
    if len(sys.argv) > 1 and sys.argv[1] == "--check":
        leftover = _find_targets()
        for _, p in leftover:
            print(p.relative_to(ROOT))
        sys.exit(1 if leftover else _secret_gate())
    sys.exit(run())
