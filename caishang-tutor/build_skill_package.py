# -*- coding: utf-8 -*-
"""Build the WorkBuddy skill-market zip package for caishang-tutor.

Per open.workbuddy.cn/docs/skill the zip root must be the skill directory:
caishang-tutor/{SKILL.md, references/, scripts/, templates/, README.md}
(dev-only items: tests/, outputs/, workspace/, expert/, _meta.json, build
scripts, pytest config, conftest, requirements.txt are excluded).

Usage: py -3.14 build_skill_package.py
"""
import os
import re
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "caishang-tutor"
MEMBERS = ["SKILL.md", "README.md", "references", "scripts", "templates"]
EXCLUDE_PREFIXES = ("__pycache__", ".pyc")


def skill_version() -> str:
    with open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8") as f:
        m = re.search(r'version:\s*"([^"]+)"', f.read())
    assert m, "cannot read version from SKILL.md frontmatter"
    return m.group(1)


def main() -> int:
    ver = skill_version()
    staging = os.path.join(tempfile.gettempdir(), f"{NAME}-skill-{ver}")
    if os.path.exists(staging):
        shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)

    # stage members under caishang-tutor/ so the zip root is the skill dir
    for item in MEMBERS:
        src = os.path.join(ROOT, item)
        assert os.path.exists(src), f"missing member: {item}"
        dst = os.path.join(staging, NAME, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

    # drop dev artifacts from staged copy
    for base, dirs, files in os.walk(os.path.join(staging, NAME)):
        for d in list(dirs):
            if d.startswith(EXCLUDE_PREFIXES) or d == "__pycache__":
                dirs.remove(d)
        for fn in files:
            if fn.endswith(".pyc") or fn.startswith("._") or fn.startswith(".DS_Store"):
                os.remove(os.path.join(base, fn))

    out_dir = os.path.dirname(ROOT)  # sibling of the skill dir
    out_path = os.path.join(out_dir, f"{NAME}-v{ver}.zip")
    if os.path.exists(out_path):
        os.remove(out_path)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(staging):
            for fn in sorted(files):
                full = os.path.join(base, fn)
                arc = os.path.relpath(full, staging).replace("\\", "/")
                z.write(full, arc)
    shutil.rmtree(staging, ignore_errors=True)
    print("OK:", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
