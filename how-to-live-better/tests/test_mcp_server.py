"""MCP server 子进程端到端测试。

只测进程内 handle 会漏掉协议帧发不出去的致命 bug，所以这里起真实子进程，
走 stdin/stdout 行分隔 JSON-RPC，并断言 stderr 无污染。

运行：python tests/test_mcp_server.py
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "scripts", "mcp_server.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kb_search as kb          # noqa: E402
import mcp_server as mcp        # noqa: E402


class Server:
    def __enter__(self):
        self.p = subprocess.Popen(
            [sys.executable, SERVER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self._id = 0
        return self

    def __exit__(self, *a):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        self.p.terminate()
        self.p.wait(timeout=5)

    def call(self, method, params=None):
        self._id += 1
        req = {"jsonrpc": "2.0", "id": self._id, "method": method,
               "params": params or {}}
        self.p.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        assert line, "server 无响应（method=%s）" % method
        return json.loads(line)

    def tool(self, name, args=None):
        r = self.call("tools/call", {"name": name, "arguments": args or {}})
        assert "result" in r, "tools/call 出错：%s" % r
        return json.loads(r["result"]["content"][0]["text"])


def test_initialize():
    with Server() as s:
        r = s.call("initialize")
        assert r["result"]["serverInfo"]["name"] == "how-to-live-better-guide"
        assert "protocolVersion" in r["result"]


def test_tools_list():
    with Server() as s:
        r = s.call("tools/list")
        names = [t["name"] for t in r["result"]["tools"]]
        assert names == ["search_items", "get_item", "list_chapters",
                         "filter_items", "stats", "get_methodology",
                         "search_docs", "get_doc", "list_docs"]


def test_get_item():
    with Server() as s:
        d = s.tool("get_item", {"ref": "2.1"})
        assert d["item"]["title"].startswith("戒烟")
        assert d["item"]["evidence"] == "A"


def test_get_item_missing():
    with Server() as s:
        d = s.tool("get_item", {"ref": "99.9"})
        assert d["item"] is None and d["error"]


def test_search():
    with Server() as s:
        d = s.tool("search_items", {"query": "头盔", "limit": 3})
        assert d["count"] >= 1
        assert d["items"][0]["ref"] == "1.2"


def test_filter_and_stats():
    with Server() as s:
        d = s.tool("filter_items", {"ratio": "极高", "limit": 200})
        assert d["count"] == 114
        st = s.tool("stats")
        assert st["total"] == 675


def test_methodology():
    with Server() as s:
        d = s.tool("get_methodology")
        assert "证据分级" in d["methodology"] and "性价比" in d["methodology"]


def test_unknown_method():
    with Server() as s:
        r = s.call("no/such")
        assert r["error"]["code"] == -32601


def test_unknown_tool():
    with Server() as s:
        r = s.call("tools/call", {"name": "nope", "arguments": {}})
        assert r["error"]["code"] == -32000


def test_empty_query_is_not_silent():
    """空 query 不能默默返回 0 条，要说 ok:false + need。"""
    with Server() as s:
        d = s.tool("search_items", {"query": "   "})
        assert d["ok"] is False and d["count"] == 0
        assert d["problem"] and d["need"]


def test_unknown_filter_value_is_not_silent():
    """口径写错要回 ok:false + invalid + valid，不许给出误导性的 0 条。"""
    with Server() as s:
        d = s.tool("filter_items", {"ratio": "极高", "lens": "面子"})
        assert d["ok"] is False and d["count"] == 0 and "items" in d
        bad = {b["field"] for b in d["invalid"]}
        assert bad == {"lens"}, "只该拦下 lens，实际 %s" % bad
        assert "金钱" in d["invalid"][0]["valid"]


def test_lens_alias_is_accepted():
    """正文里说"人身自由/寿命/时间精力/钱"，标签写"自由/死亡率/时间/金钱"，别名要能查通。"""
    with Server() as s:
        d = s.tool("filter_items", {"lens": "人身自由", "limit": 200})
        assert d["ok"] is True and d["filters"]["lens"] == "自由"
        assert d["count"] > 0
        assert {x["lens"] for x in d["items"]} == {"自由"}
        for alias, target in (("寿命", "死亡率"), ("时间精力", "时间"), ("钱", "金钱")):
            e = s.tool("filter_items", {"lens": alias, "limit": 5})
            assert e["ok"] is True and e["filters"]["lens"] == target, alias
            assert all(x["lens"] == target for x in e["items"]), alias


def test_bad_chapter_is_not_silent():
    with Server() as s:
        d = s.tool("filter_items", {"chapter": 99})
        assert d["ok"] is False
        assert d["invalid"][0]["field"] == "chapter"


def test_valid_but_empty_combo_says_so():
    with Server() as s:
        d = s.tool("filter_items", {"ratio": "极高", "money": "多", "will": "是"})
        assert d["ok"] is True and d["count"] == 0 and "note" in d


def test_methodology_carries_live_counts():
    st = kb.stats(kb.load_items())
    with Server() as s:
        d = s.tool("get_methodology")
    assert "本期知识库实际统计" in d["methodology"]
    assert "- 共 %d 条，分 %d 节" % (st["total"], st["chapters"]) in d["methodology"]
    r = st["ratio"]
    assert "极高 %d / 高 %d / 一般 %d" % (r["极高"], r["高"], r["一般"]) in d["methodology"]


def test_cli_version_and_tools():
    """python mcp_server.py version / tools 要能打印真实数字后退出，不能进 stdin 死等。"""
    r = subprocess.run([sys.executable, SERVER, "version"], capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and r.stderr == "", r.stderr[:200]
    info = json.loads(r.stdout.strip())
    assert info["name"] == "how-to-live-better-guide"
    assert info["version"] == kb.VERSION
    assert info["tools"] == len(mcp.TOOLS)
    assert info["items"] == kb.stats(kb.load_items())["total"]
    r2 = subprocess.run([sys.executable, SERVER, "tools"], capture_output=True,
                        text=True, encoding="utf-8", timeout=60)
    assert json.loads(r2.stdout.strip()) == [t["name"] for t in mcp.TOOLS]


# ---------------- 长文工具 ----------------

def test_list_docs_tool():
    with Server() as s:
        d = s.tool("list_docs")
        assert d["ok"] and len(d["docs"]) == 9
        assert all(x["sections"] > 0 and x["chars"] > 500 for x in d["docs"])


def test_search_docs_tool():
    with Server() as s:
        d = s.tool("search_docs", {"query": "离婚 冷静期", "limit": 2})
        assert d["ok"] and d["count"] >= 1
        top = d["sections"][0]
        assert top["doc_key"] == "结婚划不划算"
        assert top["body"] and "_score" in top


def test_search_docs_empty_query_is_not_silent():
    with Server() as s:
        d = s.tool("search_docs", {"query": "   "})
        assert d["ok"] is False and d["count"] == 0
        assert d["problem"] and d["need"]


def test_get_doc_tool():
    with Server() as s:
        d = s.tool("get_doc", {"key": "结婚", "section": "退出成本"})
        assert d["ok"] and d["doc"]["key"] == "结婚划不划算"
        assert d["doc"]["matched"] == len(d["doc"]["sections"]) >= 1
        miss = s.tool("get_doc", {"key": "不存在"})
        assert miss["ok"] is False and miss["error"] and len(miss["valid"]) == 9
        amb = s.tool("get_doc", {"key": "办"})
        assert amb["ok"] is False and amb["ambiguous"] and len(amb["matches"]) >= 2


def test_stderr_clean():
    with Server() as s:
        s.call("initialize")
        s.tool("stats")
        s.p.stdin.close()
        s.p.wait(timeout=10)
        err = s.p.stderr.read()
        assert err == "", "stderr 有污染：%s" % err[:300]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print("共 %d 项 MCP 端到端测试全部通过" % len(fns))
