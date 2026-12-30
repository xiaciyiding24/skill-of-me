# -*- coding: utf-8 -*-
"""风格引擎 andrew_style 测试：每个 content_type 返回非空，未知类型友好兜底。"""
import andrew_style


CONTENT_TYPES_WITH_ARGS = [
    ("intro", {"topic": "神经网络"}),
    ("explain", {"complex": "CNN", "simple": "滑动窗口检测特征"}),
    ("explain", {"complex": "梯度下降", "simple": "沿下坡走", "analogy": "蒙眼下山"}),
    ("encourage", {"topic": "反向传播"}),
    ("humor", {}),
    ("closing", {"topic": "机器学习", "summary": "实践是最好的老师"}),
    ("catchphrase", {"topic": "AI"}),
    ("advice", {}),
    ("aside", {}),
]


def test_andrew_say_each_type_non_empty():
    for ctype, kwargs in CONTENT_TYPES_WITH_ARGS:
        out = andrew_style.andrew_say(ctype, **kwargs)
        assert isinstance(out, str) and out.strip(), f"空话术：{ctype}"


def test_andrew_say_unknown_type_friendly():
    out = andrew_style.andrew_say("__not_a_type__")
    assert isinstance(out, str) and out.strip()
    assert "intro" in out  # 兜底会列出可用类型


def test_andrew_say_bad_input_never_raises():
    for bad in [None, "", 123, "  "]:
        out = andrew_style.andrew_say(bad)
        assert isinstance(out, str) and out.strip()


def test_quick_helpers():
    assert andrew_style.quick_intro("Transformer").strip()
    assert andrew_style.quick_explain("RNN", "带记忆的循环").strip()
    assert andrew_style.quick_encourage("LSTM").strip()
    assert andrew_style.quick_closing("CNN", "卷积提特征").strip()
