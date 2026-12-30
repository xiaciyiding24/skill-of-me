"""test_bootstrap.py — 验证 fund_advisor_bootstrap 自检与安装"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Bootstrap 模块在 fund_advisor/ 子包中
from fund_advisor_bootstrap import (
    run_check, _check_python, _check_data
)


def test_python_check_passes():
    ok, msg = _check_python()
    assert ok, f"Python check failed: {msg}"
    assert "Python" in msg


def test_data_check_returns_list():
    """_check_data 返回清单（v10: 四元组含阻塞标记）"""
    results = _check_data()
    assert isinstance(results, list)
    for row in results:
        fname, ok, note = row[0], row[1], row[2]
        blocking = row[3] if len(row) > 3 else True
        assert isinstance(fname, str)
        assert isinstance(ok, bool)
        assert isinstance(note, str)
        assert isinstance(blocking, bool)


def test_data_check_marks_placeholder_as_uninitialized(monkeypatch, tmp_path):
    """v9.0: 占位骨架标 TOO SMALL、真实数据标 OK（合成目录，不依赖仓库占位态）。"""
    import fund_advisor.fund_advisor_bootstrap as bootstrap
    # 小文件（占位骨架，远小于阈值 KB）
    for fname in ("fund_products.json", "fund_managers_distilled.json",
                  "holdings_database.json"):
        (tmp_path / fname).write_text('{"_f":[],"c":[],"m":{}}', encoding="utf-8")
    # style_profiles 阈值 1KB → 合成 2KB 应 OK
    (tmp_path / "style_profiles.json").write_text('x' * 2048, encoding="utf-8")
    monkeypatch.setattr(bootstrap, "DATA_DIR", tmp_path)

    results = bootstrap._check_data()
    flags = {r[0]: r[1] for r in results}
    for big in ("fund_products.json", "fund_managers_distilled.json",
                "holdings_database.json"):
        assert flags.get(big) is False, f"{big} 小文件应 TOO SMALL"
    assert flags.get("style_profiles.json") is True, "2KB 文件应 OK"


def test_run_check_returns_bool():
    ok = run_check(verbose=False)
    assert isinstance(ok, bool)


def test_new_module_registry_paths_are_importable():
    """自检清单 NEW_MODULES 里每个模块名都必须真能导入。

    v12.2 之前有三条写成 analysis.manager_*（实际住在 client_manager/），
    自检常年显示 SKIP，而依赖它们的 6 个 MCP 工具（经理对话/人设/跟仓）
    把 ModuleNotFoundError 拼进返回值，测试只断言 isinstance(str) 就一直没红。
    """
    import importlib

    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from fund_advisor_bootstrap import NEW_MODULES
    broken = []
    for mod_name, _note in NEW_MODULES:
        try:
            importlib.import_module(mod_name)
        except Exception as exc:
            broken.append((mod_name, type(exc).__name__, str(exc)[:60]))
    assert not broken, f"自检清单里导入失败的模块: {broken}"


