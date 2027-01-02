"""统一校勘表：只按 poem_id 定向校定，不误伤他诗。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import text_variants as tv


def test_exact_poem_rules():
    assert tv.correct("寂莫身后事。", "a5764ddcd4e3812c") == "寂寞身后事。"
    assert tv.correct("猷有竟时。", "298a1d11d282fae0") == "犹有竟时。"
    assert tv.correct("回首向来潇洒处。", "c61e5b1345f6faca") == "回首向来萧瑟处。"
    assert tv.correct("江枫渔父对愁眠。", "213fdb13d8bc9c08") == "江枫渔火对愁眠。"
    assert tv.correct("举头望山月，", "7e106037688fb52d") == "举头望明月，"
    assert tv.correct("两岸猿声啼不尽，", "03d733307c18fdee") == "两岸猿声啼不住，"
    assert tv.correct("兩岸猨聲啼不盡，", "9525f99d-39cb-4d04-8650-263493d223e0") == "兩岸猿聲啼不住，"


def test_no_global_replace():
    """同字他诗不受影响；无 poem_id 不校。"""
    assert tv.correct("寂莫身后事。", "some-other-poem") == "寂莫身后事。"
    assert tv.correct("寂莫身后事。", None) == "寂莫身后事。"
    assert tv.correct("寂寞身后事。", "a5764ddcd4e3812c") == "寂寞身后事。"


def test_lines_and_stanzas():
    lines = ["无边落木萧萧下，", "不尽长江衮衮来。"]
    assert tv.correct_lines(lines, "e1496c8ad0ef46b5") == [
        "无边落木萧萧下，", "不尽长江滚滚来。"
    ]
    stanzas = [{"label": "其一", "paragraphs": lines}]
    out = tv.correct_stanzas(stanzas, "e1496c8ad0ef46b5")
    assert out[0]["paragraphs"][1] == "不尽长江滚滚来。"
    assert stanzas[0]["paragraphs"][1] == "不尽长江衮衮来。"  # 不改原对象


def test_two_rules_same_poem():
    assert tv.correct("生当为人杰，", "a9bfb81a1fb7c2b5") == "生当作人杰，"
    assert tv.correct("死亦作鬼雄。", "a9bfb81a1fb7c2b5") == "死亦为鬼雄。"
    assert tv.correct("千锤万击出深山，", "5759d9effa3eff17") == "千锤万凿出深山，"
    assert tv.correct("粉身碎骨全不顾，", "5759d9effa3eff17") == "粉身碎骨浑不怕，"
