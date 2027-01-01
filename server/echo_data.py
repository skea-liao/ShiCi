"""S1 手工核对的种子数据：7 个待续问题 + 53 条引用边。

全部来自真实用户落库内容；答案诗句按 verse_id 回查主库，不生成诗句原文。
导入时按 question_node_id / source_node_id 关联真实 node 与 tree，不硬编码用户 ID。
"""

PENDING_SEEDS = [
    {
        "question_node_id": "nod_01MA4M3J7CRY7AAE4TXHZBM1ET",
        "short": "还有其他写劳动人民的诗吗？",
        "note": "你那天已经自己想起了《蚕妇》和「朱门酒肉臭」，这三句接着往下排。",
        "answer_verse_ids": ["bb0e928d8955869f", "ccf9527b02a73328", "9f4d1af620faaa93"],
    },
    {
        "question_node_id": "nod_01MA2AP6RTP5WZ026SKY9SYFFX",
        "short": "边塞诗人有哪些呢？",
        "note": "常见边塞诗人：岑参、高适、王昌龄、王之涣、王翰、卢纶；你已挂过岑参与王昌龄。",
        "answer_verse_ids": ["c5ded56b86234e80", "c27b2d58e939d91a", "824a08407776904e", "c53a6c6069febe4c"],
    },
    {
        "question_node_id": "nod_01MABC2KP8V5R9GSSYBWSF3BRX",
        "short": "「埋骨何须桑梓地，人生无处不青山」是什么时候写的？",
        "note": "1910 年秋，17 岁离开韶山赴湘乡东山高等小学堂读书前，改写日本西乡隆盛诗赠父。这条是史实，不是库内诗句。",
        "answer_verse_ids": [],
    },
    {
        "question_node_id": "nod_01MABPCWP8PTZ8NJJ2YKHH9F3M",
        "short": "「一片冰心在玉壶」的典故出在哪里？",
        "note": "更早可追到陆机「心若怀冰」；王昌龄把「清如玉壶冰」化成「冰心在玉壶」，说的还是清白自守。",
        "answer_verse_ids": ["e077e60299a7c0b8"],
    },
    {
        "question_node_id": "nod_01MAGKZSDA4YPRBQM746T31ESN",
        "short": "夫妻之间，该如何相处，相伴一生？",
        "note": "从「贫贱」到「生死」，这三句各答了一段。",
        "answer_verse_ids": ["a6d18712e095d54b", "70732717d0baa863", "922005c96fee4952"],
    },
    {
        "question_node_id": "nod_01MB2G6FWMAZPBGQ7H53JWCWVA",
        "short": "历史上还有哪些古人和我现在一样的心情呢？",
        "note": "你那天写「大地蒙尘，心情顿感失落迷惘」。",
        "answer_verse_ids": ["72563fee7b02716a", "4426ba2d48b5e969"],
    },
    {
        "question_node_id": "nod_01MB2KTTM9WSJY6GVBXJEFGP2B",
        "short": "上苍压境，该如何抵挡？",
        "note": "三种抵挡：一蓑烟雨、千磨万击、长风破浪。",
        "answer_verse_ids": ["54eec4a024abb11e", "c225b6a76ae77e02", "2ab0ee1816a84363"],
    },
]

LINK_SEEDS = [
    {
        "source_node_id": "nod_01MA460Q0BNJ8A3417QZWFZT5S",
        "verse_id": "92c9139e1c253bff",
        "quote": "到中流击水",
    },
    {
        "source_node_id": "nod_01MA4KBB9R78AETK2A4AGXEGQR",
        "verse_id": "bdfb070098240fb8",
        "quote": "汗滴禾下土",
    },
    {
        "source_node_id": "nod_01MA4KBB9R78AETK2A4AGXEGQR",
        "verse_id": "c0a78f457582db1b",
        "quote": "不是养蚕人",
    },
    {
        "source_node_id": "nod_01MA4KBB9R78AETK2A4AGXEGQR",
        "verse_id": "8d290088ab6d9374",
        "quote": "朱门酒肉臭",
    },
    {
        "source_node_id": "nod_01MA4KEFJMESV00R22TTPQ50PV",
        "verse_id": "bdfb070098240fb8",
        "quote": "汗滴禾下土",
    },
    {
        "source_node_id": "nod_01MA4KEFJMESV00R22TTPQ50PV",
        "verse_id": "570c2fc437697b5c",
        "quote": "谁知盘中餐",
    },
    {
        "source_node_id": "nod_01MA4KEFJMESV00R22TTPQ50PV",
        "verse_id": "c0a78f457582db1b",
        "quote": "不是养蚕人",
    },
    {
        "source_node_id": "nod_01MA4KEFJMESV00R22TTPQ50PV",
        "verse_id": "8d290088ab6d9374",
        "quote": "朱门酒肉臭",
    },
    {
        "source_node_id": "nod_01MA5WZD4JZRF5YQN3C3P74SDS",
        "verse_id": "2285c4aab2d6a500",
        "quote": "风景旧曾谙",
    },
    {
        "source_node_id": "nod_01MA5XBA5FEFSQ6RT34BECRRA3",
        "verse_id": "f357d96965418a10",
        "quote": "但桂影徘徊",
    },
    {
        "source_node_id": "nod_01MA5XBA5FEFSQ6RT34BECRRA3",
        "verse_id": "39d95a812899e5d8",
        "quote": "举杯邀明月",
    },
    {
        "source_node_id": "nod_01MA5XBA5FEFSQ6RT34BECRRA3",
        "verse_id": "d33afab5e5f545d7",
        "quote": "莫使金樽空对月",
    },
    {
        "source_node_id": "nod_01MA5XBA5FEFSQ6RT34BECRRA3",
        "verse_id": "0728f603c10499d9",
        "quote": "恨别鸟惊心",
    },
    {
        "source_node_id": "nod_01MA5YETKE5CTQMJN99TT9777C",
        "verse_id": "3543ad3bc5ba4c63",
        "quote": "江上往来人",
    },
    {
        "source_node_id": "nod_01MA5YETKE5CTQMJN99TT9777C",
        "verse_id": "c0a78f457582db1b",
        "quote": "不是养蚕人",
    },
    {
        "source_node_id": "nod_01MA5YWXT3T4ESMVJM3BDHJ2M7",
        "verse_id": "c8e427049b536f1e",
        "quote": "何妨吟啸且徐行",
    },
    {
        "source_node_id": "nod_01MA8N4MQ4EDM13XNPFHRB5RSW",
        "verse_id": "d33afab5e5f545d7",
        "quote": "朝如青丝暮成雪",
    },
    {
        "source_node_id": "nod_01MA8N4MQ4EDM13XNPFHRB5RSW",
        "verse_id": "7c203a0a93c3be2b",
        "quote": "留取丹心照汗青",
    },
    {
        "source_node_id": "nod_01MA8N4MQ4EDM13XNPFHRB5RSW",
        "verse_id": "86409a45f7c12838",
        "quote": "晨兴理荒秽",
    },
    {
        "source_node_id": "nod_01MA8N4MQ4EDM13XNPFHRB5RSW",
        "verse_id": "0728f603c10499d9",
        "quote": "城春草木深",
    },
    {
        "source_node_id": "nod_01MAAZW51FSAGSHHQ21T7B3NXK",
        "verse_id": "965285215020d288",
        "quote": "秦时明月汉时关",
    },
    {
        "source_node_id": "nod_01MAAZW51FSAGSHHQ21T7B3NXK",
        "verse_id": "3235bdb5f85c50ee",
        "quote": "欲语泪先流",
    },
    {
        "source_node_id": "nod_01MABC2KP8V5R9GSSYBWSF3BRX",
        "verse_id": "83ae31f324071e93",
        "quote": "人生无处不青山",
    },
    {
        "source_node_id": "nod_01MABPCWP8PTZ8NJJ2YKHH9F3M",
        "verse_id": "b73f690fabbb7e05",
        "quote": "洛阳亲友如相问",
    },
    {
        "source_node_id": "nod_01MAGD8BQ448VWR95K52WH5TQ8",
        "verse_id": "9037970e63d4b235",
        "quote": "桃花坞里桃花庵",
    },
    {
        "source_node_id": "nod_01MAGD8BQ448VWR95K52WH5TQ8",
        "verse_id": "238c10ba4afd99a0",
        "quote": "劝君更尽一杯酒",
    },
    {
        "source_node_id": "nod_01MAGD8BQ448VWR95K52WH5TQ8",
        "verse_id": "15a8b3da64700afe",
        "quote": "与君歌一曲",
    },
    {
        "source_node_id": "nod_01MAGD8BQ448VWR95K52WH5TQ8",
        "verse_id": "d33afab5e5f545d7",
        "quote": "主人何为言少钱",
    },
    {
        "source_node_id": "nod_01MAGD8BQCP3KP2ZZV93E6V73F",
        "verse_id": "9037970e63d4b235",
        "quote": "桃花坞里桃花庵",
    },
    {
        "source_node_id": "nod_01MAGD8BQCP3KP2ZZV93E6V73F",
        "verse_id": "238c10ba4afd99a0",
        "quote": "劝君更尽一杯酒",
    },
    {
        "source_node_id": "nod_01MAGD8BQCP3KP2ZZV93E6V73F",
        "verse_id": "15a8b3da64700afe",
        "quote": "与君歌一曲",
    },
    {
        "source_node_id": "nod_01MAGD8BQCP3KP2ZZV93E6V73F",
        "verse_id": "d33afab5e5f545d7",
        "quote": "主人何为言少钱",
    },
    {
        "source_node_id": "nod_01MAHG6CA1C1K1F03DGK3DVRJ3",
        "verse_id": "87e29300bbd3e7c8",
        "quote": "老夫聊发少年狂",
    },
    {
        "source_node_id": "nod_01MAJNFW590X1SVPTKEHYRHPFQ",
        "verse_id": "94c5c5a1f8a5593e",
        "quote": "一览众山小",
    },
    {
        "source_node_id": "nod_01MAJNFW590X1SVPTKEHYRHPFQ",
        "verse_id": "4387940b152f0004",
        "quote": "遥知兄弟登高处",
    },
    {
        "source_node_id": "nod_01MAJNFW590X1SVPTKEHYRHPFQ",
        "verse_id": "d73f1177ad0fc59e",
        "quote": "欲穷千里目",
    },
    {
        "source_node_id": "nod_01MANWZAS0KVG6M4JCXNAZ2ATS",
        "verse_id": "3ba59aeecab2f518",
        "quote": "气蒸云梦泽",
    },
    {
        "source_node_id": "nod_01MAP7SARFVWE4J3GE92X85SAM",
        "verse_id": "a2a3d81ce8e0a2b3",
        "quote": "往日崎岖还记否",
    },
    {
        "source_node_id": "nod_01MAP7SARFVWE4J3GE92X85SAM",
        "verse_id": "213e58001f4a6683",
        "quote": "难于上青天",
    },
    {
        "source_node_id": "nod_01MAP7SARFVWE4J3GE92X85SAM",
        "verse_id": "d432d1821994320c",
        "quote": "易于履平地",
    },
    {
        "source_node_id": "nod_01MAP87A5A0XTXB6QJJ2EB4809",
        "verse_id": "d6995ca23ac22ed0",
        "quote": "衣带渐宽终不悔",
    },
    {
        "source_node_id": "nod_01MAP87A5A0XTXB6QJJ2EB4809",
        "verse_id": "49283c885ff15f36",
        "quote": "望尽天涯路",
    },
    {
        "source_node_id": "nod_01MAP87A5A0XTXB6QJJ2EB4809",
        "verse_id": "0730a0ec4ee21208",
        "quote": "山长水阔知何处",
    },
    {
        "source_node_id": "nod_01MAP87A5A0XTXB6QJJ2EB4809",
        "verse_id": "0dbe6833717c370b",
        "quote": "众里寻他千百度",
    },
    {
        "source_node_id": "nod_01MARBGWYQT0VWC9J7BBZVB7F6",
        "verse_id": "f7bbd67177995ab8",
        "quote": "兴尽晚回舟",
    },
    {
        "source_node_id": "nod_01MAWWH60EPH9AS5RG2GX48J4T",
        "verse_id": "6603d177bc8fd5b7",
        "quote": "若将富贵比贫贱",
    },
    {
        "source_node_id": "nod_01MAWX1C5AE306PQT967K2TJMS",
        "verse_id": "7f200c3040dadf63",
        "quote": "不使人间造孽钱",
    },
    {
        "source_node_id": "nod_01MAWX1C5AE306PQT967K2TJMS",
        "verse_id": "2a8e3f5496bc2f0f",
        "quote": "怎一个愁字了得",
    },
    {
        "source_node_id": "nod_01MB0WBWPFKG99TFZWHXV2HRRH",
        "verse_id": "7a8861879d6e9643",
        "quote": "明月松间照",
    },
    {
        "source_node_id": "nod_01MB262N38Y1SE85JVFB9AHMN6",
        "verse_id": "c3228e30f6946505",
        "quote": "天若有情天亦老",
    },
    {
        "source_node_id": "nod_01MB269AA8C5PRTXS0B3CD968W",
        "verse_id": "5b1a53eee986bbaa",
        "quote": "学不成名誓不还",
    },
    {
        "source_node_id": "nod_01MB269AA8C5PRTXS0B3CD968W",
        "verse_id": "7f200c3040dadf63",
        "quote": "不使人间造孽钱",
    },
    {
        "source_node_id": "nod_01MB31ZVHTS83NXFHQD028T4SF",
        "verse_id": "7009621d9e2fa169",
        "quote": "庄生晓梦迷蝴蝶",
    },
]
