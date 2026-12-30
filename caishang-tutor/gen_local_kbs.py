# -*- coding: utf-8 -*-
"""Generate two local knowledge bases from caishang-tutor course data.

All Chinese strings live in gen_config.py. Rerun: py -3.14 gen_local_kbs.py
Outputs two Obsidian-compatible Markdown KBs under the user Obsidian vault.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))
sys.dont_write_bytecode = True

import gen_config as C
import course_data___init__ as cd
import course_data_glossary as gl
import kbsync as ks

VAULT = r"D:\ObsidianVault"
KB_CS = os.path.join(VAULT, C.KB_CS)
KB_PRO = os.path.join(VAULT, C.KB_PRO)
LESSONS = cd.load_lessons()
IDX = cd.lesson_index()
STAGES = [s for s in cd.STAGES if s[0] != "L5"]
PRO_TERM_NAMES = set(C.PRO_TERM_NAMES)


def write(path, text):
    path = os.path.realpath(path)
    roots = [os.path.realpath(r) + os.sep for r in (KB_CS, KB_PRO)]
    if not any(path.startswith(r) for r in roots):
        raise ValueError('path escapes KB roots: ' + path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.rstrip() + "\n")


def write_lessons(kb_root, dirmap, stage_codes):
    n = 0
    for L in LESSONS:
        code = L["key"].split("_")[0].upper()
        if code not in stage_codes:
            continue
        md = ks.render_lesson_md(L, IDX, wikilinks=True)
        write(os.path.join(kb_root, dirmap[code], ks.note_filename(L)), md)
        n += 1
    return n


def safe_term(term):
    return term.replace("/", "与")


def write_terms(kb_root, term_dir, terms):
    for term, definition, keys in terms:
        refs = " / ".join("[[%s]]" % IDX[k]["file_title"] for k in keys if k in IDX)
        head = ["---", "type: 术语", "aliases: [%s]" % term, "---", "",
                "# " + C.TERM_PREFIX + term, "", definition, ""]
        if refs:
            head += ["**相关课程：** " + refs, ""]
        write(os.path.join(kb_root, term_dir, C.TERM_PREFIX + safe_term(term) + ".md"), "\n".join(head))


def write_theme(kb_root, title, keys):
    lines = ["---", "type: 主题笔记", "---", "", "# " + title, ""]
    lines += ["**本篇串联课程：** " + " / ".join("[[%s]]" % IDX[k]["file_title"] for k in keys), ""]
    for k in keys:
        L = IDX[k]
        lines += ["## [[%s|%s]]" % (L["file_title"], L["title"]), "",
                  "> " + L["abstract"], "", "**核心要点**", ""]
        for p in L["points"]:
            lines.append("- " + p)
        lines.append("")
    write(os.path.join(kb_root, C.THEME_DIR, title + ".md"), "\n".join(lines))


def write_topics(kb_root):
    n = 0
    for rel, folder, title in C.TOPICS:
        src = os.path.join(HERE, rel)
        src = os.path.join(HERE, rel)
        text = open(src, encoding="utf-8").read()
        text = open(src, encoding="utf-8").read()
        fm = ["---", "type: 投保专题", "source: caishang-tutor/" + rel, "---", ""]
        write(os.path.join(kb_root, folder, title + ".md"), "\n".join(fm) + "\n" + text)
        n += 1
    return n


def write_nav(kb_root):
    lines = ["---", "type: 工具页", "---", "", "# 官方信息源导航", "", C.NAV_LEAD, ""]
    lines += ["| 渠道 | 用途 |", "|------|------|"]
    for name, purpose in C.NAV_ROWS:
        lines.append("| %s | %s |" % (name, purpose))
    lines += ["", C.NAV_TAIL, "", "相关课程：[[风险测评与适当性]] / [[常见骗局图谱]] / [[维权渠道]]", ""]
    write(os.path.join(kb_root, C.NAV_NOTE + ".md"), "\n".join(lines))


def pro_terms():
    out = []
    for term, definition, keys in gl.TERMS:
        l5 = any(k.startswith("l5_") for k in keys)
        named = term in PRO_TERM_NAMES
        if l5 or named:
            out.append((term, definition, keys))
    return out


def moc_cs():
    lines = ["---", "type: MOC", "---", "", "# " + C.MOC_TITLE_CS, "", C.INTRO_CS, ""]
    lines += [C.H_LEARN, ""]
    for code, name, desc in STAGES:
        lines.append("- **%s** -- %s" % (name, desc))
    lines += ["", C.H_DIRS, ""]
    for code, name, _ in STAGES:
        les = [L for L in LESSONS if L["key"].startswith(code.lower() + "_")]
        mins = sum(L["mins"] for L in les)
        lines.append(C.FMT_STAGE_HDR.format(d=C.CS_DIRS[code], n=len(les), m=mins))
        for L in les:
            lines.append(C.FMT_LESSON.format(t=L["file_title"], ti=L["title"], m=L["mins"]))
        lines.append("")
    lines += [C.H_THEMES, ""]
    for title, keys in C.THEMES_CS:
        lines.append(C.FMT_THEME.format(t=title, n=len(keys)))
    lines += ["", C.H_TERMS, ""]
    lines.append("- [[%s]]（45 词条一页速查）" % C.GLOSSARY_MASTER)
    lines.append("- 单词条笔记在 %s/ 分区（例：[[%s复利]]）" % (C.TERM_DIR_CS, C.TERM_PREFIX))
    lines += ["", C.H_HOWTO, ""]
    for i, b in enumerate(C.HOWTO_CS, 1):
        lines.append("%d. %s" % (i, b))
    lines += ["", C.EXTEND_CS, ""]
    write(os.path.join(KB_CS, C.MOC_CS), "\n".join(lines))



def moc_pro():
    lines = ["---", "type: MOC", "aliases: [投资者保护知识库]", "---", "",
             "# " + C.MOC_TITLE_PRO, "", C.INTRO_PRO, ""]
    les = [L for L in LESSONS if L["key"].startswith("l5_")]
    mins = sum(L["mins"] for L in les)
    lines += [C.H_LINES, ""]
    lines.append(C.FMT_STAGE_HDR.format(d=C.PRO_DIRS["L5"], n=len(les), m=mins))
    for L in les:
        lines.append(C.FMT_LESSON.format(t=L["file_title"], ti=L["title"], m=L["mins"]))
    lines.append("")
    lines += [C.H_SUIT, "", C.L_SUIT, C.L_DISC, ""]
    lines += [C.H_RIGHTS, "", C.L_RIGHTS, ""]
    lines += [C.H_TOOLS, "", C.L_NAV, C.L_CHECK, ""]
    lines += [C.H_TERMS, ""]
    lines.append("- [[%s]]（45 词条总表；投保相关单词条见 %s/ 分区，例：[[%sR1—R5]]）"
                 % (C.GLOSSARY_MASTER, C.TERM_DIR_PRO, C.TERM_PREFIX))
    lines += ["", C.H_HOWTO, ""]
    for i, b in enumerate(C.HOWTO_PRO, 1):
        L_i = "%d. %s" % (i, b)
        lines.append(L_i)
    lines += ["", C.EXTEND_PRO, ""]
    write(os.path.join(KB_PRO, C.MOC_PRO), "\n".join(lines))



def main():
    n_cs = write_lessons(KB_CS, C.CS_DIRS, {"L1", "L2", "L3", "L4"})
    n_pro = write_lessons(KB_PRO, C.PRO_DIRS, {"L5"})
    write_terms(KB_CS, C.TERM_DIR_CS, gl.TERMS)
    write_terms(KB_PRO, C.TERM_DIR_PRO, pro_terms())
    write(os.path.join(KB_CS, C.TERM_DIR_CS, C.GLOSSARY_MASTER + ".md"), ks.render_glossary_md())
    write(os.path.join(KB_PRO, C.TERM_DIR_PRO, C.GLOSSARY_MASTER + ".md"), ks.render_glossary_md())
    for title, keys in C.THEMES_CS:
        write_theme(KB_CS, title, keys)
    n_topics = write_topics(KB_PRO)
    write_nav(KB_PRO)
    moc_cs()
    moc_pro()
    write(os.path.join(KB_CS, "README.md"), "\n".join(C.README_CS_LINES))
    write(os.path.join(KB_PRO, "README.md"), "\n".join(C.README_PRO_LINES))
    print("cs lessons:", n_cs, "| pro lessons:", n_pro,
          "| pro terms:", len(pro_terms()), "| topics:", n_topics)
    return 0


if __name__ == "__main__":
    sys.exit(main())
