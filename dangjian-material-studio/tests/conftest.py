# -*- coding: utf-8 -*-
"""测试隔离：所有落盘写到临时目录，任何真实凭证从环境里摘掉。

必须在 import core.* 之前设 DANGJIAN_DATA_DIR——store 在模块导入时就把
DATA_DIR 拼成了 LIB/ITEMS 路径，导入后再改环境变量不会生效。
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

DATA = Path(tempfile.mkdtemp(prefix="dangjian-test-"))
os.environ["DANGJIAN_DATA_DIR"] = str(DATA)

# 测试一律不联网、不带真凭证：Dify/腾讯会议/Obsidian 都按"未配置"来测降级路径
for _k in ("DIFY_BASE_URL", "DIFY_API_KEY", "DIFY_DATASET_IDS", "OBSIDIAN_VAULT",
           "IMA_EXPORT_DIR",
           "TENCENT_MEETING_SECRET_ID", "TENCENT_MEETING_SECRET_KEY",
           "TENCENT_MEETING_APP_ID", "TENCENT_MEETING_SDK_ID",
           "TENCENT_MEETING_USER_ID", "TENCENT_MEETING_BASE_URL",
           "DANGJIAN_NO_CLIP"):
    os.environ.pop(_k, None)
# DANGJIAN_TEST_PDF 不摘：PDF 用例靠它显式开启（skipif != "1"），摘了就永远跑不到。

import pytest  # noqa: E402

# 技能包只收两级目录（根/一级子目录/文件），所以样张平铺在 tests/ 里用前缀区分，
# 不要建 tests/fixtures/。
FIXTURES = Path(__file__).resolve().parent


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    shutil.rmtree(DATA, ignore_errors=True)


@pytest.fixture(scope="session", autouse=True)
def _offline():
    """全套测试零网络：谁碰真实 socket 就当场失败，而不是慢慢变红。

    SKILL.md 承诺"测试是离线、零网络的"，但只靠用例自觉是守不住的——
    outline 默认 with_videos=True，过去有 8 个用例是真的在打 12371 的栏目页，
    单机 2~7 秒、换台断网的机器就整体失败，站方一改结构测试就跟着崩。
    这里把口子焊死，同时把视频采集换成 support 里的本地样张。
    """
    import socket

    def _blocked(*_a, **_kw):
        raise AssertionError(
            "测试用例试图联网。抓取请打桩 fetcher/_raw_get，视频用 video_source 注入。")

    saved = (socket.socket.connect, socket.socket.connect_ex,
             socket.create_connection, socket.getaddrinfo)
    socket.socket.connect = _blocked
    socket.socket.connect_ex = _blocked
    socket.create_connection = _blocked
    socket.getaddrinfo = _blocked

    from generators import outline as O
    from support import OfflineVideoCollector
    real_collector = O.VideoCollector
    O.VideoCollector = OfflineVideoCollector
    try:
        yield
    finally:
        (socket.socket.connect, socket.socket.connect_ex,
         socket.create_connection, socket.getaddrinfo) = saved
        O.VideoCollector = real_collector


@pytest.fixture(autouse=True)
def clean_library():
    """每个用例前清空素材库与台账，避免用例之间互相看到对方的条目。

    台账（records）也算：cli_mcp 跑一次 essay 命令就会落一条稿件记录，
    不清掉，后跑的用例断言 list_records == [] 会被无辜用例的红灯冤枉。
    同时重置知识/配置缓存：knowledge.load 缺包时走 {} + missing()，
    缓存会让后续用例看到上一次测试的残留。"""
    from core import dom, knowledge, store, util
    from core import terms
    store.reset_cache()
    knowledge.reset_cache()
    terms.reset_cache()
    util._CONFIG_MISSING.clear()
    dom.reset_strip_cache()
    items = DATA / "library" / "items"
    if items.is_dir():
        for p in items.glob("*.json"):
            p.unlink()
    meta = DATA / "library" / "meta.json"
    if meta.is_file():
        meta.unlink()
    records = DATA / "records"
    if records.is_dir():
        for p in records.glob("*/*.json"):
            p.unlink()
    # 离线 RAG 的索引也是从素材库派生出来的，素材清空它就该跟着清空，
    # 否则上一个用例建好的索引会替下一个用例回答问题。
    rag = DATA / "rag"
    if rag.is_dir():
        shutil.rmtree(rag, ignore_errors=True)
    store.reset_cache()
    yield


@pytest.fixture
def seeded():
    from core import store
    from support import three_rows
    rows = three_rows()
    store.save_items(rows)
    store.rebuild_index()
    return rows


@pytest.fixture
def fixture_html():
    def read(name):
        return (FIXTURES / name).read_text(encoding="utf-8")
    return read
