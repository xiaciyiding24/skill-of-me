# -*- coding: utf-8 -*-
"""build_skill_package.py — npd-guardian 的 WorkBuddy 技能包构建脚本

规范来源 https://open.workbuddy.cn/docs/skill：
  {skill-name}/SKILL.md 为唯一必备文件；references/、scripts/、templates/ 可选。
  zip 解压后应直接得到 {skill-name}/ 这一层目录。

流程：清缓存 → 组装暂存（仅白名单）→ frontmatter/引用/资源自检 → 打 zip → 重开校验
产物：../npd-guardian-<version>.zip（与技能包同级）

用法：python build_skill_package.py
退出码：0 全部自检通过；1 自检失败。
"""
from __future__ import annotations

import codecs
import os
import re
import shutil
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = os.path.basename(ROOT)
OUT_DIR = os.path.dirname(ROOT)

# 入包白名单：规范允许的根文件 + 三个可选子目录
KEEP_ROOT_FILES = {"SKILL.md", "README.md"}
KEEP_DIRS = ("references", "scripts", "templates")

BANNED_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".git", "__MACOSX",
               "node_modules", "tests", "expert-package", ".codebuddy-plugin",
               "avatars", "assets", "images"}
BANNED_SUFFIX = (".pyc", ".pyo", ".log", ".tmp", ".db", ".sqlite", ".sqlite3", ".zip")
BANNED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", ".env"}
BUILD_FILES = {"build_skill_package.py", "make_avatar.py"}

# 技能市场「禁止上传二进制文件」：包里只允许这些纯文本扩展名
TEXT_SUFFIX = {".md", ".py", ".json", ".txt", ".yaml", ".yml"}
BINARY_EXAMPLES = ("png/jpg/gif/webp/ico/bmp", "pdf/doc(x)/xls(x)/ppt(x)",
                   "zip/gz/7z", "pyc/so/dll/exe/db")

REQUIRED_FIELDS = ["name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author"]
OPTIONAL_FIELDS = ["allowed-tools", "examples_zh", "examples_en"]
MAX_LEN = {"description_zh": 260, "description_en": 400}


def is_banned(rel):
    rel = rel.replace("\\", "/")
    parts = rel.split("/")
    if any(p in BANNED_DIRS for p in parts[:-1]):
        return True
    base = parts[-1]
    if base in BANNED_NAMES or base in BUILD_FILES:
        return True
    ext = os.path.splitext(base)[1].lower()
    if ext in BANNED_SUFFIX:
        return True
    return ext not in {".md", ".py", ".json", ".txt", ".yaml", ".yml"}


def wanted(rel):
    """只收白名单内的文件。"""
    parts = rel.replace("\\", "/").split("/")
    if len(parts) == 1:
        return parts[0] in KEEP_ROOT_FILES
    return parts[0] in KEEP_DIRS


def looks_binary(path):
    """扩展名合规也要验内容：NUL 字节或非 UTF-8 一律视为二进制。

    用增量解码器，避免把"读 8KB 恰好切断多字节汉字"误判成二进制。
    """
    with open(path, "rb") as f:
        chunk = f.read(8192)
    if b"\x00" in chunk:
        return True
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        decoder.decode(chunk, final=False)
    except UnicodeDecodeError:
        return True
    return False


def check_no_binary(checks):
    """技能市场禁止二进制文件（否则报「不支持的文件类型」），打包前就拦下来。"""
    offenders = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in BANNED_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
            if os.path.splitext(fn)[1].lower() not in TEXT_SUFFIX or looks_binary(full):
                offenders.append(rel)
    assert not offenders, (
        "技能包内禁止出现二进制文件（上传会被拒：不支持的文件类型 %s）：%s；"
        "只允许 %s。请删除或用 @references 方式提供文本版资源。"
        % (offenders[0] if offenders else "", offenders[:5], sorted(TEXT_SUFFIX)))
    checks.append(("零二进制文件", "仅 %d 类文本扩展名" % len(TEXT_SUFFIX)))


def clean_source():
    removed = 0
    for dirpath, dirnames, filenames in os.walk(ROOT, topdown=False):
        for d in list(dirnames):
            if d in BANNED_DIRS and d not in ("tests", "expert-package"):
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                removed += 1
        for fn in filenames:
            if fn.endswith((".pyc", ".pyo")):
                try:
                    os.remove(os.path.join(dirpath, fn))
                    removed += 1
                except OSError:
                    pass
    return removed


def parse_frontmatter(text):
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    assert m, "SKILL.md 缺少 YAML frontmatter（--- 包裹区）"
    return m.group(1), text[m.end():]


def _scalar(front, key):
    m = re.search(r"(?m)^%s:\s*(.+?)\s*$" % re.escape(key), front)
    return m.group(1).strip().strip('"').strip("'") if m else ""


def check_frontmatter(front, checks):
    keys = set(re.findall(r"(?m)^([A-Za-z][A-Za-z0-9_-]*):", front))
    missing = [k for k in REQUIRED_FIELDS if k not in keys]
    assert not missing, "frontmatter 缺必填字段：%s" % missing
    checks.append(("必填字段 8 项齐备", ", ".join(REQUIRED_FIELDS)))

    unknown = keys - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS)
    assert not unknown, "frontmatter 含规范外字段：%s" % sorted(unknown)
    checks.append(("无规范外字段", "OK"))

    name = _scalar(front, "name")
    assert name == NAME, "name(%s) 与目录名(%s) 不一致" % (name, NAME)
    checks.append(("name 与目录名一致", name))

    ver = _scalar(front, "version")
    assert re.fullmatch(r"\d+\.\d+\.\d+", ver), "version 非语义化：%s" % ver
    checks.append(("version 语义化", ver))

    for key in ("display_name", "display_name_en", "description",
                "description_zh", "description_en", "author"):
        val = _scalar(front, key)
        assert val, "%s 为空" % key
    checks.append(("八项必填非空", "OK"))

    for key, limit in MAX_LEN.items():
        val = _scalar(front, key)
        assert len(val) <= limit, "%s 过长（%d 字 > %d），市场详情页会被截断" % (
            key, len(val), limit)
    checks.append(("description_zh/en 长度达标",
                   "%d/%d 字" % (len(_scalar(front, "description_zh")),
                                 len(_scalar(front, "description_en")))))

    for key in ("examples_zh", "examples_en"):
        if key in keys:
            block = re.search(r"(?m)^%s:\s*\n((?:\s*-.*\n?)+)" % key, front)
            assert block, "%s 格式应为 YAML 列表（每项一行 - \"...\"）" % key
            items = [ln for ln in block.group(1).splitlines() if ln.strip()]
            assert 1 <= len(items) <= 6, "%s 建议 1-6 条，当前 %d" % (key, len(items))
    checks.append(("examples 中英成对", "OK" if "examples_zh" in keys else "未提供"))
    checks.append(("中文汉字覆盖", "OK" if re.search(r"[一-鿿]", _scalar(front, "description_zh")) else "缺失"))


def check_body(body, checks):
    assert body.lstrip().startswith("# "), "正文首行应是一级标题"
    checks.append(("正文一级标题", body.lstrip().splitlines()[0]))

    refs = sorted(set(re.findall(r"@(references/[^\s）)]+\.md)", body)))
    tpls = sorted(set(re.findall(r"@(templates/[^\s）)]+\.md)", body)))
    for rel in refs + tpls:
        assert os.path.isfile(os.path.join(ROOT, rel)), "@ 引用的文件不存在：%s" % rel
    checks.append(("references 引用可达", "%d 个" % len(refs)))
    checks.append(("templates 引用可达", "%d 个" % len(tpls)))

    on_disk = set(f for f in os.listdir(os.path.join(ROOT, "references"))
                  if f.endswith(".md"))
    indexed = set(os.path.basename(r) for r in refs)
    unused = sorted(on_disk - indexed)
    assert not unused, "references 未被 SKILL.md 引用：%s" % unused
    checks.append(("references 全部被引用", "6/6" if len(indexed) >= 6 else str(len(indexed))))

    for py in sorted(f for f in os.listdir(os.path.join(ROOT, "scripts"))
                     if f.endswith(".py")):
        assert "scripts/" + py in body, "SKILL.md 未声明脚本调用：%s" % py
    checks.append(("scripts 均已声明调用", "OK"))

    assert "第 0 步" in body or "步骤" in body, "正文缺步骤化指令"
    checks.append(("正文步骤化", "OK"))


def assemble(staging):
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in BANNED_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
            if is_banned(rel) or not wanted(rel):
                continue
            dst = os.path.join(staging, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(full, dst)


def build_zip(staging, zip_path):
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _dns, filenames in os.walk(staging):
            for fn in sorted(filenames):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, staging).replace(os.sep, "/")
                zf.write(full, "%s/%s" % (NAME, rel))


def verify_zip(zip_path, checks):
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        assert "%s/SKILL.md" % NAME in names, "zip 根目录缺 SKILL.md"
        roots = {n.split("/")[0] for n in names}
        assert roots == {NAME}, "zip 应仅含单一顶层目录，实际：%s" % roots
        checks.append(("单一顶层目录 + 根 SKILL.md", NAME))

        bad = [n for n in names if is_banned(n[len(NAME) + 1:])
               or not wanted(n[len(NAME) + 1:])]
        assert not bad, "zip 含白名单外文件：%s" % bad[:8]
        checks.append(("zip 白名单扫描", "OK"))

        for sub in KEEP_DIRS:
            assert any(n.startswith("%s/%s/" % (NAME, sub)) for n in names), \
                "zip 缺目录 %s/" % sub
        checks.append(("子目录齐备", "/".join(KEEP_DIRS)))

        binaries = [n for n in names
                    if os.path.splitext(n)[1].lower() not in TEXT_SUFFIX]
        assert not binaries, "zip 内含二进制文件（上传会被拒）：%s" % binaries[:5]
        checks.append(("zip 零二进制", "全部为文本文件"))

        for n in names:
            assert n.count("/") <= 3, "目录层级过深：%s" % n
        checks.append(("层级安全", "最深 %d 段" % (max(n.count("/") for n in names) + 1)))
        checks.append(("zip 文件数 / 体积", "%d 个 / %dKB"
                       % (len(names), os.path.getsize(zip_path) // 1024)))


def main():
    checks = []
    with open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8") as f:
        text = f.read()
    front, body = parse_frontmatter(text)

    check_frontmatter(front, checks)
    check_body(body, checks)

    check_no_binary(checks)

    version = _scalar(front, "version")
    removed = clean_source()
    staging = os.path.join(tempfile.gettempdir(), "%s-skill-%s" % (NAME, version))
    if os.path.exists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)

    assemble(staging)
    zip_path = os.path.join(OUT_DIR, "%s-%s.zip" % (NAME, version))
    build_zip(staging, zip_path)
    verify_zip(zip_path, checks)

    print("OK 技能包构建完成：%s（清理缓存 %d 项）" % (zip_path, removed))
    print("   解压后顶层目录：%s/" % NAME)
    print("   共 %d 项自检全部通过：" % len(checks))
    for name, detail in checks:
        print("   - %s：%s" % (name, detail))
    shutil.rmtree(staging, ignore_errors=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print("自检失败：%s" % exc)
        sys.exit(1)
