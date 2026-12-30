# -*- coding: utf-8 -*-
"""大纲与课件规划：抽取式生成 + 图文并茂 + 视频链接。

三条底线锁在这里：
1. 每条要点都必须能在原文里找到原句（不许模型自己编）；
2. 出处四要素（标题｜出处｜日期｜URL）不齐的证据不能进大纲；
3. 图文并茂是硬要求——只统计**真正落到本地、能渲染**的图。
"""
from pathlib import Path

from generators import deck, outline as O
from support import article, attach_local_image, three_rows, write_png
from core import models, store


def _outline(tmp_path, with_image=True):
    rows = three_rows()
    if with_image:
        rows[0] = attach_local_image(rows[0], write_png(tmp_path / "p1.jpg"))
    store.save_items(rows)
    store.rebuild_index()
    return O.build_outline("高质量开展党纪学习教育", item_ids=[r["id"] for r in rows])


def test_every_bullet_is_a_real_sentence_from_the_source(tmp_path):
    o = _outline(tmp_path)
    bodies = {i["id"]: i["content"] for i in (store.get_item(x) for x in o["evidence_ids"])}
    bullets = [b for s in o["sections"] for b in s["bullets"]]
    assert bullets
    for b in bullets:
        assert b["text"] in bodies[b["id"]], f"要点不是原文原句：{b['text'][:30]}"


def test_bullets_carry_full_citation(tmp_path):
    for s in _outline(tmp_path)["sections"]:
        for b in s["bullets"]:
            assert b["source"] and b["url"] and b["published"]


def test_references_are_numbered_four_segment_lines(tmp_path):
    refs = _outline(tmp_path)["references"]
    assert refs and refs[0].startswith("1. ")
    for r in refs:
        assert len(r.split("｜")) == 4, f"脚注缺要素：{r}"


def test_auto_selected_evidence_is_never_a_bare_clue(tmp_path):
    """自动检索挑证据：正文不足、只能当线索的条目不许入选。"""
    thin = article(title="线索", url="https://www.12371.cn/2024/x.shtml", content="只有两句。")
    store.save_items([thin] + three_rows())
    store.rebuild_index()
    o = O.build_outline("高质量开展党纪学习教育")
    assert o["evidence_ids"] and thin["id"] not in o["evidence_ids"]
    for x in o["evidence_ids"]:
        assert not models.is_thin(store.get_item(x))
    assert O.coverage(o)["evidence_without_date"] == []


def test_explicitly_picked_clue_is_honored_but_still_traceable(tmp_path):
    """用户点名指定的素材不静默丢弃（_gate 只标注不删），但要点仍须是原文原句。"""
    thin = article(title="线索", url="https://www.12371.cn/2024/x.shtml",
                   content="只有两句。\n开展党纪学习教育要原原本本学。" * 3)
    store.save_item(thin, quiet=True)
    o = O.build_outline("党纪学习教育", item_ids=[thin["id"]])
    body = store.get_item(thin["id"])["content"]
    for s in o["sections"]:
        for b in s["bullets"]:
            assert b["text"] in body


def test_coverage_reports_empty_sections_honestly(tmp_path):
    o = _outline(tmp_path)
    cov = O.coverage(o)
    assert set(cov) >= {"empty_sections", "evidence_without_date", "ok"}
    assert isinstance(cov["empty_sections"], list)
    assert isinstance(cov["evidence_without_date"], list)
    assert isinstance(cov["ok"], bool)
    assert cov["total_evidence"] >= 1


def test_missing_topic_becomes_a_gap_not_a_made_up_slide(tmp_path):
    o = _outline(tmp_path)
    assert o["gaps"], "没有依据的章节要标成待补，而不是编内容填满"
    assert all("素材库" in g or "补采" in g or "人工" in g for g in o["gaps"])


def test_outline_roundtrips_through_saved_record(tmp_path):
    o = _outline(tmp_path)
    rid = O.save(o)[0] if isinstance(O.save(o), tuple) else O.save(o)
    back = O.load(rid)
    assert back["topic"] == o["topic"] and len(back["sections"]) == len(o["sections"])


def test_word_budget_estimates_slides_and_minutes(tmp_path):
    b = O.word_budget(_outline(tmp_path))
    assert b["chars"] > 0 and b["est_slides"] > 0 and b["est_minutes"] > 0
    assert isinstance(b["fits"], bool)


# ---------------------------------------------------------------- 课件规划


def test_deck_covers_opening_sections_videos_and_refs(tmp_path):
    slides = deck.plan(_outline(tmp_path))
    kinds = {s["kind"] for s in slides}
    assert {"title", "toc", "section", "bullets", "video", "refs", "closing"} <= kinds
    assert slides[0]["kind"] == "title" and slides[-1]["kind"] == "closing"


def test_bullet_slides_footer_names_the_source(tmp_path):
    for s in deck.plan(_outline(tmp_path)):
        if s["kind"] == "bullets":
            assert "出处" in s["footer"] and "｜" in s["footer"]


def test_video_slide_links_are_playable_urls_not_bare_titles(tmp_path):
    o = _outline(tmp_path)
    card = [s for s in deck.plan(o) if s["kind"] == "video"][0]["cards"][0]
    assert card["url"].startswith("http") and card["title"] and card["column"]
    assert o["videos"]["videos"], "科普视频链接必须真的挂在大纲上，不能只在文字里提一句"


def test_image_count_only_counts_files_that_exist(tmp_path):
    slides = deck.plan(_outline(tmp_path, with_image=False))
    assert deck.stats(slides)["with_image"] == 0, "没有落地文件却报'有图'就是自欺"
    slides = deck.plan(_outline(tmp_path, with_image=True))
    st = deck.stats(slides)
    assert st["with_source_image"] + st["with_image"] >= 1


def test_figure_slides_are_planned_even_without_photos(tmp_path):
    """一张配图都没有时，必须用图表/图示补上'图文并茂'，而不是交一份纯文字课件。"""
    slides = deck.plan(_outline(tmp_path, with_image=False))
    st = deck.stats(slides)
    assert st["by_kind"].get("figure", 0) >= 1
    assert st["figures_available"] is True


# ------------------------------------------------------------ 素材库为空时的知识包兜底


def test_empty_library_falls_back_to_the_knowledge_pack():
    """新装的机器库里没有素材：必须拿内置知识包顶上，而不是交一份全空的课件。"""
    o = O.build_outline("长征精神", with_videos=False)
    assert o["stats"]["pack_items"] >= 1
    assert o["evidence_ids"] and all(i.startswith("pack:") for i in o["evidence_ids"])
    assert o["references"], "用了知识包也要有参考资料，不能只说'依据知识包'"
    assert any("内置知识包" in g for g in o["gaps"]), "兜底必须声明：来源是知识包，需要回查补采"


def test_pack_bullets_are_verbatim_pack_text_with_no_invented_url():
    """兜底同样守抽取式：要点必须是知识包里的原话，链接一律留空而不是编一个。"""
    rows = {r["id"]: r for r in O.pack_evidence("长征精神")}
    o = O.build_outline("长征精神", with_videos=False)
    bullets = [b for s in o["sections"] for b in s["bullets"]]
    assert bullets
    for b in bullets:
        assert b["text"] in rows[b["id"]]["content"], f"要点不是知识包原话：{b['text'][:30]}"
    for r in rows.values():
        assert r["url"] == "" and r["origin"].startswith("内置知识包") and r["kind"] == "pack"


def test_pack_fallback_prefers_the_entry_named_by_the_topic():
    """主题整条命中条目名时只列那一条——'精神'两个字不许把 30 条精神全拖进课件。"""
    titles = {r["title"] for r in O.pack_evidence("长征精神")}
    assert "长征精神" in titles
    assert not ({"井冈山精神", "苏区精神"} & titles)


def test_writer_cautions_never_become_lecture_content():
    """知识包里有些 note 是给写材料的人的提醒（"引用时必须写明年份"），不是要讲的内容。"""
    for topic in ("党纪学习教育", "廉洁自律", "党的二十大"):
        for r in O.pack_evidence(topic):
            assert not O._PACK_ADVICE.search(r["content"]), f"{topic}: {r['content'][:30]}"


def test_use_pack_off_keeps_the_gap_visible():
    """关掉兜底就回到"如实说没有料"：正文空着，缺口写清楚，不拿知识包凑数。"""
    o = O.build_outline("长征精神", use_pack=False, with_videos=False)
    assert o["stats"]["pack_items"] == 0
    assert not [b for s in o["sections"] for b in s["bullets"]]
    assert o["gaps"] and all("素材库" in g for g in o["gaps"])


def test_image_deleted_after_collection_is_not_promised_in_the_deck(tmp_path):
    """配图文件被清掉（或换了机器）后，条目里那条路径就是空气：不许再当"有图"用。

    这个状态最早只在出 pptx 时暴露成 missing_images——课件已经做完了才发现缺图，
    所以取材这一层必须自己验盘上的文件。
    """
    rows = three_rows()
    png = write_png(tmp_path / "p1.jpg")
    rows[0] = attach_local_image(rows[0], png)
    store.save_items(rows)
    store.rebuild_index()
    o = O.build_outline("高质量开展党纪学习教育", item_ids=[r["id"] for r in rows])
    assert deck.stats(deck.plan(o))["with_source_image"] >= 1
    Path(png).unlink()
    # 图是取材之后没的：重新取材时必须挑不出这张图，而不是等渲染器报缺图
    again = deck.stats(deck.plan(O.build_outline(
        "高质量开展党纪学习教育", item_ids=[r["id"] for r in rows])))
    assert again["with_source_image"] == 0


