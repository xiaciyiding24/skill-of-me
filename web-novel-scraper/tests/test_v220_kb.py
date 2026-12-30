#!/usr/bin/env python3
"""
v2.2.0 知识库同步测试套件（全离线，零外部依赖）

测试覆盖：
- KnowledgeNote 数据结构
- LocalKnowledgeAdapter 基础 CRUD
- KnowledgeSyncManager 适配器初始化与同步
- 知识库命令集成（mock 版本）
- 配置项验证
"""
import sys
sys.dont_write_bytecode = True

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# 确保 scripts/ 在路径中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


@pytest.fixture(autouse=True)
def _clean_env():
    """清理环境变量，避免污染"""
    old_env = os.environ.copy()
    yield
    os.environ.clear()
    os.environ.update(old_env)


@pytest.fixture(autouse=True)
def _isolate_kb_dir(tmp_path, monkeypatch):
    """v2.3.0：本地知识库默认目录重定向到临时目录。

    修复前 KnowledgeSyncManager(adapters=["local"]) 会用包内 knowledge_base/，
    跑一次测试就往交付目录里写一堆《测试小说》笔记，历史文件越积越多。
    """
    import knowledge_sync
    monkeypatch.setattr(knowledge_sync, "BASE_DIR", tmp_path)


@pytest.fixture
def tmp_kb_dir(tmp_path):
    """临时知识库目录"""
    return tmp_path / "knowledge_base"


@pytest.fixture
def sample_novel_info():
    """示例小说信息"""
    return {
        "id": 1,
        "title": "测试小说",
        "author": "测试作者",
        "platform": "笔趣阁",
        "status": "连载中",
        "total_chapters": 100,
        "total_words": 500000,
        "description": "这是一本测试用的小说",
        "updated_at": "2026-09-07 10:00:00",
    }


@pytest.fixture
def sample_chapters():
    """示例章节列表"""
    return [
        {"chapter_num": 1, "title": "第一章 开始", "word_count": 3000, "is_downloaded": 1},
        {"chapter_num": 2, "title": "第二章 发展", "word_count": 2500, "is_downloaded": 1},
        {"chapter_num": 3, "title": "第三章 高潮", "word_count": 4000, "is_downloaded": 1},
    ]


# ── KnowledgeNote 测试 ──
class TestKnowledgeNote:
    """测试 KnowledgeNote 数据结构"""

    def test_basic_creation(self):
        from knowledge_sync import KnowledgeNote
        note = KnowledgeNote(title="测试标题", content="测试内容")
        assert note.title == "测试标题"
        assert note.content == "测试内容"
        assert note.source == "web-novel-scraper"
        assert note.tags == []
        assert note.metadata == {}
        assert note.created_at != ""  # 自动生成

    def test_custom_values(self):
        from knowledge_sync import KnowledgeNote
        note = KnowledgeNote(
            title="自定义",
            content="内容",
            source="test",
            tags=["tag1", "tag2"],
            metadata={"key": "value"},
            created_at="2026-01-01"
        )
        assert note.source == "test"
        assert note.tags == ["tag1", "tag2"]
        assert note.metadata == {"key": "value"}
        assert note.created_at == "2026-01-01"


# ── LocalKnowledgeAdapter 测试 ──
class TestLocalKnowledgeAdapter:
    """测试本地知识库适配器"""

    def test_available(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))
        assert adapter.available() is True

    def test_push_and_search(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))
        note = KnowledgeNote(title="测试小说收藏", content="这是测试内容")

        result = adapter.push(note)
        assert "file" in result
        assert "key" in result

        # 搜索
        results = adapter.search("测试小说")
        assert len(results) > 0
        assert "测试小说收藏" in results[0].get("title", "")

    def test_push_idempotent(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))
        note = KnowledgeNote(title="幂等测试", content="相同内容")

        # 推送两次
        result1 = adapter.push(note)
        result2 = adapter.push(note)

        # 应该覆盖而非重复
        assert result1["key"] == result2["key"]
        all_notes = adapter.list_all()
        assert len(all_notes) == 1

    def test_list_all(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))

        adapter.push(KnowledgeNote(title="笔记1", content="内容1"))
        adapter.push(KnowledgeNote(title="笔记2", content="内容2"))
        adapter.push(KnowledgeNote(title="笔记3", content="内容3"))

        all_notes = adapter.list_all()
        assert len(all_notes) == 3

    def test_search_no_match(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))
        adapter.push(KnowledgeNote(title="已知笔记", content="内容"))

        results = adapter.search("不存在的关键词")
        assert len(results) == 0

    def test_index_file_created(self, tmp_kb_dir):
        from knowledge_sync import LocalKnowledgeAdapter, KnowledgeNote
        adapter = LocalKnowledgeAdapter(base_dir=str(tmp_kb_dir))
        adapter.push(KnowledgeNote(title="测试", content="内容"))

        index_path = tmp_kb_dir / "_index.json"
        assert index_path.exists()

        index_data = json.loads(index_path.read_text(encoding="utf-8"))
        assert "notes" in index_data
        assert len(index_data["notes"]) == 1


# ── KnowledgeSyncManager 测试 ──
class TestKnowledgeSyncManager:
    """测试同步管理器"""

    def test_init_default_adapters(self, tmp_kb_dir):
        """默认初始化应包含 local 适配器"""
        from knowledge_sync import KnowledgeSyncManager
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "config.json"):
            manager = KnowledgeSyncManager()
            adapters = manager.list_adapters()
            assert "local" in adapters
            assert adapters["local"] is True

    def test_sync_novel_to_local(self, tmp_kb_dir, sample_novel_info, sample_chapters):
        """同步小说到本地知识库"""
        from knowledge_sync import KnowledgeSyncManager
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "config.json"):
            manager = KnowledgeSyncManager(adapters=["local"])
            results = manager.sync_novel(sample_novel_info, sample_chapters, target="local")

            assert "local" in results
            assert results["local"]["success"] is True

            # 验证搜索
            search_results = manager.search("测试小说", target="local")
            assert "local" in search_results
            assert len(search_results["local"]) > 0

    def test_sync_chapter(self, tmp_kb_dir, sample_novel_info):
        """同步单个章节"""
        from knowledge_sync import KnowledgeSyncManager
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "config.json"):
            manager = KnowledgeSyncManager(adapters=["local"])
            chapter = {
                "chapter_num": 1,
                "title": "第一章 开始",
                "content": "这是第一章的内容...",
                "word_count": 3000,
            }
            results = manager.sync_chapter("测试小说", chapter, target="local")

            assert "local" in results
            assert results["local"]["success"] is True

    def test_sync_novel_no_chapters(self, tmp_kb_dir, sample_novel_info):
        """同步小说（不含章节）"""
        from knowledge_sync import KnowledgeSyncManager
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "config.json"):
            manager = KnowledgeSyncManager(adapters=["local"])
            results = manager.sync_novel(sample_novel_info, target="local")

            assert results["local"]["success"] is True

    def test_search_empty(self, tmp_kb_dir):
        """空知识库搜索"""
        from knowledge_sync import KnowledgeSyncManager
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "config.json"):
            manager = KnowledgeSyncManager(adapters=["local"])
            results = manager.search("不存在", target="local")
            assert results.get("local", []) == []

    def test_build_novel_content(self, sample_novel_info, sample_chapters):
        """测试内容构建"""
        from knowledge_sync import KnowledgeSyncManager
        manager = KnowledgeSyncManager(adapters=["local"])
        content = manager._build_novel_content(sample_novel_info, sample_chapters)

        assert "测试小说" in content
        assert "测试作者" in content
        assert "基本信息" in content
        assert "章节列表" in content
        assert "第一章" in content


# ── 配置加载测试 ──
class TestConfig:
    """测试配置加载"""

    def test_load_empty_config(self, tmp_kb_dir):
        """无配置文件时返回空字典"""
        from knowledge_sync import load_kb_config
        with patch("knowledge_sync.KB_CONFIG_PATH", tmp_kb_dir / "nonexist.json"):
            config = load_kb_config()
            assert config == {}

    def test_load_valid_config(self, tmp_kb_dir):
        """加载有效配置"""
        from knowledge_sync import load_kb_config
        config_path = tmp_kb_dir / "config.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps({
            "ima": {"client_id": "test_id", "api_key": "test_key"},
            "dify": {"api_key": "dify_key"},
        }), encoding="utf-8")

        with patch("knowledge_sync.KB_CONFIG_PATH", config_path):
            config = load_kb_config()
            assert config["ima"]["client_id"] == "test_id"
            assert config["dify"]["api_key"] == "dify_key"

    def test_save_config(self, tmp_kb_dir):
        """保存配置"""
        from knowledge_sync import save_kb_config
        config_path = tmp_kb_dir / "config.json"

        with patch("knowledge_sync.KB_CONFIG_PATH", config_path):
            save_kb_config({"test": "value"})
            assert config_path.exists()
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            assert saved["test"] == "value"


# ── HTTP 工具测试（离线 mock）──
class TestHttpUtils:
    """测试 HTTP 工具函数"""

    def test_parse_json_response_none(self):
        from knowledge_sync import parse_json_response
        result = parse_json_response(None)
        assert result == {}

    def test_parse_json_response_valid(self):
        from knowledge_sync import parse_json_response
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"code": 0, "data": {"id": 1}}'
        result = parse_json_response(mock_resp)
        assert result["code"] == 0
        assert result["data"]["id"] == 1


# ── 同步日志测试 ──
class TestSyncLog:
    """测试同步日志"""

    def test_log_sync(self, tmp_kb_dir):
        from knowledge_sync import log_sync, KB_SYNC_LOG_PATH
        with patch("knowledge_sync.KB_SYNC_LOG_PATH", tmp_kb_dir / "log.json"):
            log_sync("test_action", "local", "测试标题", {"key": "value"})
            log_sync("test_action", "local", "测试标题2", {"key": "value2"})

            log_path = tmp_kb_dir / "log.json"
            assert log_path.exists()
            logs = json.loads(log_path.read_text(encoding="utf-8"))
            assert len(logs) == 2
            assert logs[0]["action"] == "test_action"
            assert logs[1]["title"] == "测试标题2"

    def test_log_rotation(self, tmp_kb_dir):
        """日志轮转（保留 200 条）"""
        from knowledge_sync import log_sync
        with patch("knowledge_sync.KB_SYNC_LOG_PATH", tmp_kb_dir / "log.json"):
            # 写入 210 条
            for i in range(210):
                log_sync("action", "local", f"标题{i}", {})

            log_path = tmp_kb_dir / "log.json"
            logs = json.loads(log_path.read_text(encoding="utf-8"))
            assert len(logs) == 200  # 截断到 200
            assert logs[0]["title"] == "标题10"  # 前 10 条被丢弃


# ── 交付守卫 ──
class TestDeliveryGuard:
    """交付守卫：版本同步、文件完整性"""

    def test_version_in_sync(self):
        """版本号一致性"""
        # 检查 knowledge_sync.py 中无硬编码版本（版本由 novel_scraper.py 管理）
        # 注意：用包根目录而非 knowledge_sync.BASE_DIR（后者在用例中被重定向到 tmp）
        sync_file = Path(__file__).resolve().parent.parent / "scripts" / "knowledge_sync.py"
        content = sync_file.read_text(encoding="utf-8")
        # 不应有硬编码的版本号
        assert "version: " not in content.lower()

    def test_no_bytecode_leak(self, tmp_path):
        """无字节码残留"""
        import subprocess
        script = Path(__file__).resolve().parent.parent / "scripts" / "knowledge_sync.py"
        result = subprocess.run(
            [sys.executable, str(script)],
            capture_output=True, text=True, timeout=10
        )
        # 不应生成 __pycache__
        pycache = script.parent / "__pycache__"
        assert not pycache.exists()


# ── 知识库配置项集成测试 ──
class TestKBConfigIntegration:
    """测试 config.py 中的知识库配置项"""

    def test_kb_config_defaults(self):
        """知识库配置默认值"""
        import config
        assert config.get("kb_adapter") == "local"
        assert config.get("kb_auto_sync") == "false"
        assert config.get("kb_novel_tags") == "网文,小说"

    def test_kb_config_set(self):
        """设置知识库配置"""
        import config
        config.set("kb_adapter", "ima")
        assert config.get("kb_adapter") == "ima"
        # 恢复默认
        config.set("kb_adapter", "local")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
