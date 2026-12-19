"""标题清洗：剥去混入 title 的词前小序与校勘注记。

数据源把「正题 + 小序/校记」拼进 title 字段，例如刘辰翁《桂枝香》
被存成「桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言」。
清洗只在读取/展示层进行，不改原始库。
"""

from __future__ import annotations

import pytest

from scripts.poetry_search import clean_title, prologue_for, split_title


@pytest.mark.parametrize(
    "raw, expected",
    [
        # 词牌/题目 + 词前小序（句号引出）
        (
            "桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言",
            "桂枝香 寄扬州马观复",
        ),
        ("赠雷殿直。", "赠雷殿直"),
        # 括号校勘注记
        ("別蘇徯（赴湖南幕）", "別蘇徯"),
        ("晚次（一作「歇」）湘源縣", "晚次湘源縣"),
        ("唵字贊（義靜三藏於西天取得此梵書「唵」字。）", "唵字贊"),
        ("幽居（斯五五五。下同）", "幽居"),
        ("北邙篇（[一]伯二六七三斯二○四九）", "北邙篇"),
        # 括号 + 小序混合、嵌套
        ("答韓丈[一]（「韓丈」，原卷作「韓大」。）（伯二五六七下同）", "答韓丈"),
        # 无需清洗的正常标题保持原样
        ("静夜思", "静夜思"),
        ("水调歌头", "水调歌头"),
        ("春望", "春望"),
    ],
)
def test_clean_title(raw, expected):
    assert clean_title(raw) == expected


@pytest.mark.parametrize("empty", ["", None])
def test_clean_title_empty(empty):
    assert clean_title(empty) == ""


def test_clean_title_short_real_title_not_dropped():
    """清洗不应把真实的两字标题当成噪声丢掉。"""
    assert clean_title("詠螢（斯五五五）") == "詠螢"
    assert clean_title("無題（伯三一九七）") == "無題"


@pytest.mark.parametrize(
    "raw, title, prologue",
    [
        (
            "定风波 三月七日沙湖道中遇雨。雨具先去，同行皆狼狈，余独不觉。已而遂晴，故作此",
            "定风波",
            "三月七日沙湖道中遇雨。雨具先去，同行皆狼狈，余独不觉。已而遂晴，故作此",
        ),
        (
            "桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言",
            "桂枝香 寄扬州马观复",
            "时新旧侯交恶，甚思去年中秋泛月，感恨难言",
        ),
        ("定风波", "定风波", ""),
        ("静夜思", "静夜思", ""),
        ("別蘇徯（赴湖南幕）", "別蘇徯", ""),
    ],
)
def test_split_title(raw, title, prologue):
    assert split_title(raw) == (title, prologue)


def test_prologue_index_fills_duplicate_version(db_file):
    """同一首词的无小序版本应从小序索引补齐（作者 + 首句指纹）。"""
    import json
    import sqlite3

    paras = ["莫听穿林打叶声。", "何妨吟啸且徐行。"]
    conn = sqlite3.connect(db_file)
    # 带小序版本（作为索引来源）
    conn.execute(
        "INSERT INTO poem (id,dynasty,kind,author,title,paragraphs) VALUES (?,?,?,?,?,?)",
        ("p_pro", "宋", "ci", "苏轼",
         "定风波 三月七日沙湖道中遇雨。雨具先去，同行皆狼狈，故作此",
         json.dumps(paras, ensure_ascii=False)),
    )
    conn.commit()
    conn.close()
    got = prologue_for(str(db_file), "苏轼", json.dumps(paras, ensure_ascii=False))
    assert got.startswith("三月七日沙湖道中遇雨")
