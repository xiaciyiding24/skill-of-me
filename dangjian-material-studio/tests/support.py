# -*- coding: utf-8 -*-
"""测试用的素材工厂：造"能进课件"和"不能进课件"两类条目，不用联网。"""
from pathlib import Path

from core.models import make_item
from core.util import now_cn

BODY_DISCIPLINE = (
    "党纪学习教育是加强党的纪律建设、推动全面从严治党向纵深发展的重要举措。"
    "要原原本本学，坚持个人自学与集中学习相结合，紧扣党的政治纪律、组织纪律、"
    "廉洁纪律、群众纪律、工作纪律、生活纪律进行研讨，不断强化纪律意识。\n\n"
    "各级党委要把开展党纪学习教育作为重要政治任务，精心组织实施，加强督促落实。\n"
    "抓好党纪学习教育，就是要引导党员干部学纪、知纪、明纪、守纪。\n"
    "把纪律规矩转化为政治自觉、思想自觉、行动自觉。\n")

BODY_HISTORY = (
    "新民主主义革命时期，党领导人民经过二十八年浴血奋战，实现了民族独立、人民解放。\n"
    "社会主义革命和建设时期，党领导人民确立社会主义基本制度，推进社会主义建设。\n"
    "改革开放和社会主义现代化建设新时期，党领导人民开创、坚持、捍卫、发展中国特色社会主义。\n"
    "中国特色社会主义进入新时代，党领导人民实现第一个百年奋斗目标。\n")

NAV_BODY = "\n".join(["共产党员网首页", "手机版", "欢迎使用手机浏览",
                      "组工软件下载", "用户中心", "我的投稿"] * 4)


def article(title="高质量开展党纪学习教育", url="", content=None, **kw):
    kw.setdefault("source_id", "qstheory")
    kw.setdefault("source_name", "求是网")
    kw.setdefault("category", "理论阐释")
    kw.setdefault("published", "2024-04-14")
    return make_item(url or "http://www.qstheory.cn/qshyjx/2024-04/14/c_1130109114.htm",
                     title, content=BODY_DISCIPLINE if content is None else content, **kw)


def write_png(path, w=40, h=40):
    """造一张真实存在的小 PNG：图文并茂的判定只看"文件在不在"，不看字符串。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
        Image.new("RGB", (w, h), (198, 37, 37)).save(path)
        return path
    except ImportError:
        import base64
        path.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
        return path


def attach_local_image(item, path):
    """给条目挂一张已下载到本地的配图（等价于抓取时 localize_images 成功）。"""
    item = dict(item)
    row = {"url": "http://www.qstheory.cn/p1.jpg", "alt": "会议现场",
           "local": str(path), "bytes": Path(path).stat().st_size, "index": 1}
    item["images"] = [dict(row)]
    item["images_local"] = [dict(row)]
    return item


def three_rows():
    """三条不同主题、都够进课件的素材：大纲/检索/图文并茂用例的公共底座。"""
    return [
        article(),
        article(title="加强纪律建设是全面从严治党的治本之策",
                url="https://www.12371.cn/2024-05-24/ARTI1716524040240838.shtml",
                source_id="onethreesevenone", source_name="共产党员网",
                published="2024-05-24",
                content="严明党的纪律，首要的就是严明政治纪律。\n"
                        "全党要把开展党纪学习教育同贯彻落实党中央重大决策部署结合起来，"
                    "同抓好各项整改任务贯通起来，做到两手抓、两促进。\n"
                        "党员干部要学纪、知纪、明纪、守纪，把纪律规矩转化为行动自觉。\n"
                        "党的纪律建设是党的建设的重要内容，要从细处从严从实抓起。\n"),
        article(title="中国共产党历史是一部不断推进理论创新的历史",
                url="http://www.dangjian.cn/ds/2026-03-01/detail_202603017838303.html",
                source_id="dangjian", source_name="党建网（中央党校主办）",
                category="党史资料", published="2026-03-01", content=BODY_HISTORY),
    ]


# ------------------------------------------------------------------ 视频样张

#: 形状与 sources.videos.VideoCollector._scrape 的产出逐字段对齐（栏目页实时抓 +
#: resolve_titles 补过标题之后的状态）。URL 是本地样张，不代表真实可访问的地址——
#: 真链接必须实时抓，这正是 videos 模块自己的用例要验证的事。
VIDEO_ROWS = [
    {"url": "https://www.12371.cn/2026-09-25/VIDE1790319624153700.shtml",
     "title": "系列节目《党课开讲啦》：把纪律规矩讲进党员心里",
     "column_id": "dkkjl_zhanbo", "column": "“党课开讲啦”党课展播",
     "site": "共产党员网", "kind": "party_lesson_video",
     "topic": ["党课", "党员教育"], "published": "2026-09-25", "cover": "",
     "reachable": True, "http_status": 200, "title_from": "栏目页"},
    {"url": "https://www.12371.cn/2026-04-02/VIDE1775100000000101.shtml",
     "title": "党纪学习教育专题党课：学纪知纪明纪守纪",
     "column_id": "dkkjl_zhanbo", "column": "“党课开讲啦”党课展播",
     "site": "共产党员网", "kind": "party_lesson_video",
     "topic": ["党课", "党纪学习教育"], "published": "2026-04-02", "cover": "",
     "reachable": True, "http_status": 200, "title_from": "详情页"},
    {"url": "https://www.12371.cn/2024-11-18/VIDE1731900000000909.shtml",
     "title": "《榜样9》专题节目",
     "column_id": "by9", "column": "《榜样9》专题节目",
     "site": "共产党员网", "kind": "role_model",
     "topic": ["榜样", "先进典型"], "published": "2024-11-18", "cover": "",
     "reachable": True, "http_status": 200, "title_from": "栏目页"},
]


class OfflineVideoCollector:
    """conftest 用它顶替 generators.outline.VideoCollector。

    只替视频采集这一环：大纲、页面规划、渲染仍全部走真实代码，
    所以"视频页该出现在课件哪一页、链接必须可点"这些契约照样被测到。
    """

    def __init__(self, rows=None, fail=False):
        self.rows = VIDEO_ROWS if rows is None else rows
        self.fail = fail
        self.calls = []

    def collect(self, topic=None, limit=12, column_ids=None, verify=False):
        self.calls.append({"topic": topic, "limit": limit,
                           "column_ids": column_ids, "verify": bool(verify)})
        if self.fail:
            raise RuntimeError("样张栏目页抓取失败（用例要求它失败）")
        rows = [dict(r) for r in self.rows][:limit]
        return {"topic": topic or "", "videos": rows, "count": len(rows),
                "columns_tried": sorted({r["column_id"] for r in rows}),
                "errors": [], "verified": bool(verify), "at": now_cn(),
                "rule": "测试样张，不来自真实站点"}

    def column_index(self):
        return [{"id": r["column_id"], "name": r["column"], "url": "",
                 "site_id": "onethreesevenone", "kind": r["kind"],
                 "topic": r["topic"], "verified_video_count": 1} for r in self.rows]
