"""人物志「群像探索页」：处境对照、按活法看人物、深读与诗人漫游。

编辑数据（处境 / 活法 / 一句话人生）与实时数据（存诗数、评论数、已收录资料）分开：
- 编辑数据固定在本文件，按可靠史实与通行诗句整理，不靠模型临场生成；
  每位人物的代表句均已核对在库内可检索；
- 存诗数取作者页同口径（`VerseIndex.author_poems` 首句去重后的 total），
  按「库文件大小 + poem 行数」落盘 `<db>.people_guide.json`，重导入自动失效；
- 评论数复用首页人物板同一套扫描与缓存（`people_board.board_people`），
  公开评论新增 / 隐藏后自动变化；
- 全库作者数取作者归一映射的规范名数量，给页尾「走进近 N 位诗人」用。

只读接口，匿名可用；不写库、不记录任何用户身份。
"""

from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import threading
from collections import defaultdict
from pathlib import Path

from scripts.poetry_search import VerseIndex
from server import people_board
from server.materials import MATERIALS
from server.profiles_data import PROFILES

# 活法筛选项（人物卡按这些标签归类，可多选；横滑展示）。
GUIDE_CHIPS: list[str] = [
    "全部", "被贬", "边塞", "乱世", "隐居", "布衣", "少年成名", "亡国",
    "漫游", "苦吟", "忠烈", "闺阁", "禅意", "狂放", "怀古", "市井",
    "大器晚成", "早逝", "忧民",
]

# 第一屏「同一处境，不同回答」：同一处境下四个人、四句诗、四种气质。
GUIDE_SCENES: list[dict] = [
    {
        "id": "demoted",
        "title": "被贬之后",
        "subtitle": "同样跌到谷底，四种回答",
        "items": [
            {"author": "苏轼", "quote": "一蓑烟雨任平生", "mood": "旷达"},
            {"author": "柳宗元", "quote": "独钓寒江雪", "mood": "孤寒"},
            {"author": "刘禹锡", "quote": "沉舟侧畔千帆过", "mood": "倔强"},
            {"author": "韩愈", "quote": "云横秦岭家何在", "mood": "沉重"},
        ],
    },
    {
        "id": "frontier",
        "title": "边塞风沙",
        "subtitle": "同一个远方，四种目光",
        "items": [
            {"author": "岑参", "quote": "忽如一夜春风来", "mood": "奇峭"},
            {"author": "高适", "quote": "莫愁前路无知己", "mood": "豪迈"},
            {"author": "王昌龄", "quote": "不破楼兰终不还", "mood": "壮烈"},
            {"author": "范仲淹", "quote": "将军白发征夫泪", "mood": "苍凉"},
        ],
    },
    {
        "id": "chaos",
        "title": "乱世之中",
        "subtitle": "时代崩塌时，人怎样自处",
        "items": [
            {"author": "杜甫", "quote": "安得广厦千万间", "mood": "沉郁"},
            {"author": "李清照", "quote": "物是人非事事休", "mood": "凄婉"},
            {"author": "李煜", "quote": "故国不堪回首月明中", "mood": "哀艳"},
            {"author": "文天祥", "quote": "留取丹心照汗青", "mood": "刚烈"},
        ],
    },
    {
        "id": "retreat",
        "title": "退隐山野",
        "subtitle": "离开之后，日子怎么过",
        "items": [
            {"author": "陶渊明", "quote": "采菊东篱下", "mood": "悠然"},
            {"author": "王维", "quote": "行到水穷处", "mood": "清静"},
            {"author": "孟浩然", "quote": "开轩面场圃", "mood": "疏淡"},
            {"author": "林逋", "quote": "疏影横斜水清浅", "mood": "孤高"},
        ],
    },
]

# 按活法看人物：前 8 位保持第一版设计稿的首屏，其余进换组池。
# life 第一项是卡片主标签，其余参与筛选；oneline 只写史实或公认评价，不编造细节。
GUIDE_PEOPLE: list[dict] = [
    {"author": "苏轼", "dynasty": "宋", "life": ["被贬", "狂放", "禅意", "怀古"], "quote": "一蓑烟雨任平生",
     "oneline": "乌台诗案后贬黄州，把荒坡种成了东坡"},
    {"author": "辛弃疾", "dynasty": "宋", "life": ["被贬", "乱世", "忠烈", "狂放", "怀古"], "quote": "醉里挑灯看剑",
     "oneline": "年轻时率五十骑闯金营，一生想着北伐"},
    {"author": "陶渊明", "dynasty": "东晋", "life": ["隐居", "布衣"], "quote": "采菊东篱下",
     "oneline": "不为五斗米折腰，归园田居"},
    {"author": "岑参", "dynasty": "唐", "life": ["边塞", "漫游"], "quote": "忽如一夜春风来",
     "oneline": "两度出塞，写尽边地奇寒"},
    {"author": "李清照", "dynasty": "宋", "life": ["乱世", "闺阁", "亡国"], "quote": "物是人非事事休",
     "oneline": "南渡后国破家亡，词风由清丽转沉痛"},
    {"author": "王勃", "dynasty": "唐", "life": ["少年成名", "早逝"], "quote": "海内存知己",
     "oneline": "二十几岁写下《滕王阁序》，英年早逝"},
    {"author": "孟浩然", "dynasty": "唐", "life": ["布衣", "隐居", "漫游"], "quote": "开轩面场圃",
     "oneline": "终身未仕，一生漫游山水"},
    {"author": "李煜", "dynasty": "五代", "life": ["亡国"], "quote": "故国不堪回首月明中",
     "oneline": "亡国之君，把故国之痛写进词"},
    {"author": "李白", "dynasty": "唐", "life": ["布衣", "少年成名", "漫游", "狂放"], "quote": "举杯邀明月",
     "oneline": "一生漫游，把月亮写成了故乡"},
    {"author": "杜甫", "dynasty": "唐", "life": ["乱世", "漫游", "忧民"], "quote": "安得广厦千万间",
     "oneline": "在安史之乱中流离，把苦难写成了诗史"},
    {"author": "白居易", "dynasty": "唐", "life": ["被贬", "忧民"], "quote": "同是天涯沦落人",
     "oneline": "贬为江州司马，写出《琵琶行》"},
    {"author": "柳宗元", "dynasty": "唐", "life": ["被贬", "禅意"], "quote": "独钓寒江雪",
     "oneline": "永贞革新失败，贬谪永州十年"},
    {"author": "刘禹锡", "dynasty": "唐", "life": ["被贬", "怀古", "狂放"], "quote": "沉舟侧畔千帆过",
     "oneline": "二十三年贬谪，越贬越硬气"},
    {"author": "韩愈", "dynasty": "唐", "life": ["被贬", "怀古"], "quote": "云横秦岭家何在",
     "oneline": "谏迎佛骨，一封奏章贬到潮州"},
    {"author": "高适", "dynasty": "唐", "life": ["边塞", "大器晚成"], "quote": "莫愁前路无知己",
     "oneline": "前半生潦倒，安史之乱中才得重用"},
    {"author": "王昌龄", "dynasty": "唐", "life": ["边塞", "被贬"], "quote": "不破楼兰终不还",
     "oneline": "七绝圣手，一生辗转边塞与贬所"},
    {"author": "范仲淹", "dynasty": "宋", "life": ["边塞", "被贬", "忧民"], "quote": "将军白发征夫泪",
     "oneline": "庆历新政失败，贬官路上仍念天下"},
    {"author": "文天祥", "dynasty": "宋", "life": ["亡国", "乱世", "忠烈", "少年成名"], "quote": "留取丹心照汗青",
     "oneline": "宋亡后抗元被俘，从容就义"},
    {"author": "岳飞", "dynasty": "宋", "life": ["乱世", "忠烈"], "quote": "三十功名尘与土",
     "oneline": "一生北伐，以莫须有罪名被害"},
    {"author": "陆游", "dynasty": "宋", "life": ["乱世", "忠烈", "怀古"], "quote": "王师北定中原日",
     "oneline": "一生念念北伐，临终仍嘱「无忘告乃翁」"},
    {"author": "王维", "dynasty": "唐", "life": ["隐居", "禅意"], "quote": "行到水穷处",
     "oneline": "半官半隐，在辋川写山水"},
    {"author": "林逋", "dynasty": "宋", "life": ["隐居", "布衣", "禅意"], "quote": "疏影横斜水清浅",
     "oneline": "隐居西湖孤山，梅妻鹤子"},
    {"author": "谢灵运", "dynasty": "南朝", "life": ["被贬", "隐居", "少年成名"], "quote": "池塘生春草",
     "oneline": "山水诗鼻祖，恃才傲物"},
    {"author": "曹操", "dynasty": "东汉", "life": ["乱世", "怀古"], "quote": "对酒当歌，人生几何",
     "oneline": "乱世中逐鹿天下，横槊赋诗"},
    {"author": "曹植", "dynasty": "三国", "life": ["少年成名", "被贬"], "quote": "捐躯赴国难",
     "oneline": "少年才高，一生受猜忌"},
    {"author": "欧阳修", "dynasty": "宋", "life": ["被贬", "怀古"], "quote": "醉翁之意不在酒",
     "oneline": "庆历新政被贬，醉翁亭上自号醉翁"},
    {"author": "王安石", "dynasty": "宋", "life": ["隐居", "怀古"], "quote": "春风又绿江南岸",
     "oneline": "两度罢相，退居江宁半山园"},
    {"author": "柳永", "dynasty": "宋", "life": ["布衣", "市井"], "quote": "忍把浮名",
     "oneline": "半生落第，把市井写进词"},
    {"author": "纳兰性德", "dynasty": "清", "life": ["少年成名", "早逝"], "quote": "人生若只如初见",
     "oneline": "相门公子，三十一岁早逝"},
    {"author": "孟郊", "dynasty": "唐", "life": ["布衣", "苦吟", "大器晚成"], "quote": "慈母手中线",
     "oneline": "一生穷困，四十六岁才中进士"},
    {"author": "贾岛", "dynasty": "唐", "life": ["布衣", "苦吟", "禅意"], "quote": "十年磨一剑",
     "oneline": "半僧半俗，苦吟一生"},
    {"author": "李贺", "dynasty": "唐", "life": ["少年成名", "苦吟", "早逝"], "quote": "黑云压城城欲摧",
     "oneline": "诗鬼之才，二十七岁早逝"},
    {"author": "骆宾王", "dynasty": "唐", "life": ["少年成名", "忠烈"], "quote": "昔时人已没",
     "oneline": "七岁咏鹅，晚年参与讨武"},
    {"author": "陈子昂", "dynasty": "唐", "life": ["少年成名", "怀古"], "quote": "前不见古人",
     "oneline": "登幽州台吊古，开盛唐气象"},
    {"author": "温庭筠", "dynasty": "唐", "life": ["布衣", "市井", "苦吟"], "quote": "鸡声茅店月",
     "oneline": "花间词鼻祖，才思敏捷"},
    {"author": "秦观", "dynasty": "宋", "life": ["被贬", "市井"], "quote": "两情若是久长时",
     "oneline": "苏轼门下，一生屡遭贬谪"},
    {"author": "姜夔", "dynasty": "宋", "life": ["布衣", "漫游", "市井"], "quote": "淮南皓月冷千山",
     "oneline": "终身布衣，靠友人接济漫游"},
    {"author": "晏殊", "dynasty": "宋", "life": ["少年成名"], "quote": "无可奈何花落去",
     "oneline": "十四岁以神童入仕，官至宰相"},
    {"author": "屈原", "dynasty": "战国", "life": ["乱世", "忠烈"], "quote": "路漫漫其修远兮",
     "oneline": "忠而被谤，行吟泽畔"},
    {"author": "杜牧", "dynasty": "唐", "life": ["少年成名", "怀古", "狂放"], "quote": "停车坐爱枫林晚",
     "oneline": "二十出头写《阿房宫赋》"},
    {"author": "刘长卿", "dynasty": "唐", "life": ["被贬", "苦吟"], "quote": "柴门闻犬吠",
     "oneline": "自许「五言长城」，两度遭贬"},
    {"author": "王之涣", "dynasty": "唐", "life": ["边塞", "少年成名"], "quote": "白日依山尽",
     "oneline": "存诗仅七首，《登鹳雀楼》《凉州词》皆为绝唱"},
    {"author": "崔颢", "dynasty": "唐", "life": ["漫游", "怀古"], "quote": "昔人已乘黄鹤去",
     "oneline": "一首《黄鹤楼》，令李白搁笔"},
    {"author": "常建", "dynasty": "唐", "life": ["隐居", "禅意"], "quote": "清晨入古寺",
     "oneline": "《题破山寺后禅院》写尽山中静气"},
    {"author": "韦应物", "dynasty": "唐", "life": ["隐居", "禅意"], "quote": "独怜幽草涧边生",
     "oneline": "由武士折节读书，晚年澹泊山水"},
    {"author": "卢纶", "dynasty": "唐", "life": ["边塞"], "quote": "月黑雁飞高",
     "oneline": "《塞下曲》组诗写尽军中豪气"},
    {"author": "李益", "dynasty": "唐", "life": ["边塞", "漫游"], "quote": "不知何处吹芦管",
     "oneline": "一生辗转边塞，写尽征人乡思"},
    {"author": "王翰", "dynasty": "唐", "life": ["边塞", "狂放"], "quote": "醉卧沙场君莫笑",
     "oneline": "《凉州词》把生死写得又豪又凉"},
    {"author": "张继", "dynasty": "唐", "life": ["漫游", "怀古"], "quote": "月落乌啼霜满天",
     "oneline": "《枫桥夜泊》让姑苏城外有了千年钟声"},
    {"author": "元稹", "dynasty": "唐", "life": ["被贬", "忧民"], "quote": "曾经沧海难为水",
     "oneline": "与白居易唱和，悼亡诗写得刻骨"},
    {"author": "薛涛", "dynasty": "唐", "life": ["闺阁", "市井"], "quote": "峨嵋山下水如油",
     "oneline": "唐代女诗人，制笺自赏，与元稹唱和"},
    {"author": "鱼玄机", "dynasty": "唐", "life": ["闺阁", "苦吟"], "quote": "易求无价宝",
     "oneline": "晚唐女诗人，才情热烈，身世飘零"},
    {"author": "上官婉儿", "dynasty": "唐", "life": ["闺阁", "少年成名"], "quote": "叶下洞庭初",
     "oneline": "十四岁入宫掌诏敕，被称巾帼宰相"},
    {"author": "寒山", "dynasty": "唐", "life": ["隐居", "禅意", "布衣"], "quote": "人问寒山道",
     "oneline": "隐居天台山，诗多白话禅机"},
    {"author": "拾得", "dynasty": "唐", "life": ["禅意", "隐居"], "quote": "我诗也是诗",
     "oneline": "寒山诗友，传为天台国清寺僧"},
    {"author": "皎然", "dynasty": "唐", "life": ["禅意", "隐居"], "quote": "一片雨",
     "oneline": "唐代诗僧，论诗品茶，开山水清谈"},
    {"author": "贯休", "dynasty": "唐", "life": ["禅意", "布衣"], "quote": "满堂花醉三千客",
     "oneline": "诗僧兼画师，笔下的罗汉奇崛不群"},
    {"author": "罗隐", "dynasty": "唐", "life": ["布衣", "怀古", "大器晚成"], "quote": "时来天地皆同力",
     "oneline": "十上不第，晚年归隐，诗多讥讽"},
    {"author": "杜荀鹤", "dynasty": "唐", "life": ["布衣", "苦吟", "忧民", "大器晚成"], "quote": "时人不识凌云木",
     "oneline": "出身寒微，四十六岁才中进士，诗写乱世生民"},
    {"author": "韦庄", "dynasty": "唐", "life": ["乱世", "亡国"], "quote": "人人尽说江南好",
     "oneline": "历经黄巢之乱，后仕前蜀，词开新境"},
    {"author": "贺知章", "dynasty": "唐", "life": ["狂放", "少年成名"], "quote": "少小离家老大回",
     "oneline": "自号四明狂客，饮中八仙之一"},
    {"author": "王湾", "dynasty": "唐", "life": ["漫游"], "quote": "海日生残夜",
     "oneline": "《次北固山下》被张说题于政事堂"},
    {"author": "韩翃", "dynasty": "唐", "life": ["少年成名"], "quote": "春城无处不飞花",
     "oneline": "大历十才子之一，因《寒食》受赏识"},
    {"author": "杨炯", "dynasty": "唐", "life": ["少年成名", "边塞"], "quote": "宁为百夫长",
     "oneline": "初唐四杰之一，十二岁举神童"},
    {"author": "卢照邻", "dynasty": "唐", "life": ["少年成名", "狂放"], "quote": "得成比目何辞死",
     "oneline": "初唐四杰之一，《长安古意》铺陈京华"},
    {"author": "宋之问", "dynasty": "唐", "life": ["被贬"], "quote": "近乡情更怯",
     "oneline": "诗律精工，一生趋附权贵，屡遭贬谪"},
    {"author": "沈佺期", "dynasty": "唐", "life": ["被贬"], "quote": "可怜闺里月",
     "oneline": "与宋之问并称沈宋，律诗定型者，曾流放岭南"},
    {"author": "聂夷中", "dynasty": "唐", "life": ["布衣", "忧民"], "quote": "二月卖新丝",
     "oneline": "出身贫寒，诗多写农夫疾苦"},
    {"author": "郑谷", "dynasty": "唐", "life": ["苦吟", "怀古"], "quote": "扬子江头杨柳春",
     "oneline": "晚唐诗人，以咏鹧鸪得名"},
    {"author": "王建", "dynasty": "唐", "life": ["忧民"], "quote": "今夜月明人尽望",
     "oneline": "宫词百首之外，也写田家与征妇"},
    {"author": "张籍", "dynasty": "唐", "life": ["忧民", "布衣"], "quote": "洛阳城里见秋风",
     "oneline": "乐府诗质朴素直，与白居易齐名"},
    {"author": "李绅", "dynasty": "唐", "life": ["忧民"], "quote": "锄禾日当午",
     "oneline": "新乐府倡导者，《悯农》传诵千年"},
    {"author": "马戴", "dynasty": "唐", "life": ["边塞", "苦吟"], "quote": "落叶他乡树",
     "oneline": "晚唐诗人，边塞与羁旅诗俱凝练"},
    {"author": "司空图", "dynasty": "唐", "life": ["隐居", "禅意"], "quote": "落花无言",
     "oneline": "晚年隐居中条山，著《二十四诗品》"},
    {"author": "张祜", "dynasty": "唐", "life": ["布衣", "怀古"], "quote": "故国三千里",
     "oneline": "一生不第，以宫词与题咏名世"},
    {"author": "李颀", "dynasty": "唐", "life": ["边塞", "狂放"], "quote": "青山朝别暮还见",
     "oneline": "盛唐诗人，边塞与送别诗俱佳"},
    {"author": "崔护", "dynasty": "唐", "life": ["少年成名"], "quote": "人面桃花相映红",
     "oneline": "一首《题都城南庄》，留下人面桃花的典故"},
    {"author": "高骈", "dynasty": "唐", "life": ["边塞"], "quote": "恨乏平戎策",
     "oneline": "晚唐名将，诗有边塞豪气"},
    {"author": "李频", "dynasty": "唐", "life": ["苦吟"], "quote": "日月不并照",
     "oneline": "晚唐诗人，诗风清苦，多写羁旅"},
    {"author": "皮日休", "dynasty": "唐", "life": ["布衣", "忧民"], "quote": "家资是何物",
     "oneline": "晚唐诗人，诗多讽谕民生"},
    {"author": "陆龟蒙", "dynasty": "唐", "life": ["隐居", "布衣"], "quote": "采江之鱼兮",
     "oneline": "与皮日休并称皮陆，隐居松江"},
    {"author": "方干", "dynasty": "唐", "life": ["布衣", "苦吟"], "quote": "画角吹残月",
     "oneline": "一生不第，诗风清润，门人甚众"},
    {"author": "梅尧臣", "dynasty": "宋", "life": ["布衣", "苦吟", "忧民", "大器晚成"], "quote": "好峰随处改",
     "oneline": "北宋诗文革新先驱，诗风平淡"},
    {"author": "苏舜钦", "dynasty": "宋", "life": ["被贬"], "quote": "潇洒太湖岸",
     "oneline": "因进奏院案被贬，筑沧浪亭于苏州"},
    {"author": "黄庭坚", "dynasty": "宋", "life": ["被贬", "苦吟", "禅意"], "quote": "桃李春风一杯酒",
     "oneline": "江西诗派宗主，屡贬黔州戎州"},
    {"author": "陈师道", "dynasty": "宋", "life": ["布衣", "苦吟"], "quote": "书当快意读易尽",
     "oneline": "一生清贫，闭门苦吟，江西诗派名家"},
    {"author": "陈与义", "dynasty": "宋", "life": ["乱世", "被贬"], "quote": "卧看满天云不动",
     "oneline": "靖康之乱后南渡，诗风转为沉郁"},
    {"author": "张孝祥", "dynasty": "宋", "life": ["被贬", "狂放", "怀古"], "quote": "洞庭青草",
     "oneline": "二十三点中状元，词风豪迈"},
    {"author": "张元干", "dynasty": "宋", "life": ["乱世", "忠烈"], "quote": "梦绕神州路",
     "oneline": "力主抗金，因送胡铨词获罪"},
    {"author": "叶梦得", "dynasty": "宋", "life": ["被贬", "怀古"], "quote": "云峰横起",
     "oneline": "历仕两宋，晚年居石林，著《石林诗话》"},
    {"author": "朱淑真", "dynasty": "宋", "life": ["闺阁", "布衣"], "quote": "恼烟撩露",
     "oneline": "宋代女词人，诗词多写幽怨"},
    {"author": "唐婉", "dynasty": "宋", "life": ["闺阁", "早逝"], "quote": "世情薄",
     "oneline": "与陆游《钗头凤》唱和，一阕成绝响"},
    {"author": "严蕊", "dynasty": "宋", "life": ["闺阁", "市井"], "quote": "不是爱风尘",
     "oneline": "南宋营妓，词写身世，不屈于权势"},
    {"author": "晏几道", "dynasty": "宋", "life": ["市井", "布衣"], "quote": "梦后楼台高锁",
     "oneline": "晏殊之子，一生落拓，词写旧情"},
    {"author": "周邦彦", "dynasty": "宋", "life": ["市井", "怀古"], "quote": "柳阴直",
     "oneline": "精于音律，慢词集大成"},
    {"author": "贺铸", "dynasty": "宋", "life": ["狂放", "市井", "怀古"], "quote": "凌波不过横塘路",
     "oneline": "人称贺鬼头，词兼豪放与婉约"},
    {"author": "李之仪", "dynasty": "宋", "life": ["被贬", "市井"], "quote": "我住长江头",
     "oneline": "因党争贬太平州，词风清丽"},
    {"author": "刘过", "dynasty": "宋", "life": ["布衣", "漫游", "狂放"], "quote": "老去相如倦",
     "oneline": "一生布衣，浪迹江湖，词多豪气"},
    {"author": "戴复古", "dynasty": "宋", "life": ["布衣", "漫游"], "quote": "袖剑飞吟",
     "oneline": "终身布衣，漫游江南，诗宗杜甫"},
    {"author": "刘克庄", "dynasty": "宋", "life": ["被贬", "怀古", "忧民"], "quote": "湛湛长空黑",
     "oneline": "南宋江湖诗派宗主，词风豪放"},
    {"author": "吴文英", "dynasty": "宋", "life": ["市井", "布衣"], "quote": "何处合成愁",
     "oneline": "词风绵密，被称词中李商隐"},
    {"author": "张炎", "dynasty": "宋", "life": ["亡国", "布衣", "漫游"], "quote": "折芦花赠远",
     "oneline": "宋亡后漂泊江湖，词多故国之思"},
    {"author": "蒋捷", "dynasty": "宋", "life": ["亡国", "隐居"], "quote": "少年听雨歌楼上",
     "oneline": "宋亡不仕，一阕《虞美人》写尽一生"},
    {"author": "郑思肖", "dynasty": "宋", "life": ["亡国", "忠烈", "隐居"], "quote": "花开不并百花丛",
     "oneline": "宋亡后隐居不仕，画兰无根"},
    {"author": "谢枋得", "dynasty": "宋", "life": ["亡国", "忠烈"], "quote": "十五年来",
     "oneline": "宋亡后绝食殉节，诗文悲愤"},
    {"author": "汪元量", "dynasty": "宋", "life": ["亡国", "乱世"], "quote": "馆娃艳骨",
     "oneline": "南宋宫廷琴师，随帝北迁，诗记亡国"},
    {"author": "阮籍", "dynasty": "魏晋", "life": ["狂放", "隐居", "乱世"], "quote": "夜中不能寐",
     "oneline": "竹林七贤之首，咏怀诗多隐晦"},
    {"author": "嵇康", "dynasty": "魏晋", "life": ["狂放", "隐居", "早逝"], "quote": "凌扶摇兮憩瀛洲",
     "oneline": "竹林七贤之一，临刑从容弹《广陵散》"},
    {"author": "鲍照", "dynasty": "南朝", "life": ["布衣", "少年成名"], "quote": "泻水置平地",
     "oneline": "出身寒门，《拟行路难》写尽不平"},
    {"author": "庾信", "dynasty": "南朝", "life": ["乱世", "亡国", "怀古"], "quote": "玉匣聊开镜",
     "oneline": "身历梁亡，后期诗赋苍凉沉郁"},
    {"author": "左思", "dynasty": "西晋", "life": ["布衣", "怀古"], "quote": "秋风何冽冽",
     "oneline": "出身寒微，《咏史》抒胸中块垒"},
    {"author": "王粲", "dynasty": "东汉", "life": ["乱世"], "quote": "天降丧乱",
     "oneline": "建安七子之冠冕，亲历战乱写《七哀》"},
    {"author": "蔡琰", "dynasty": "东汉", "life": ["闺阁", "乱世"], "quote": "我生之初尚无为",
     "oneline": "战乱中被掳匈奴，作《悲愤诗》"},
    {"author": "曹丕", "dynasty": "三国", "life": ["少年成名", "怀古"], "quote": "丧乱悠悠过纪",
     "oneline": "建安文坛领袖，《燕歌行》开七言先声"},
    {"author": "宋玉", "dynasty": "战国", "life": ["布衣", "怀古"], "quote": "悲哉秋之为气也",
     "oneline": "《九辩》开千古悲秋之祖"},
    {"author": "贾谊", "dynasty": "西汉", "life": ["少年成名", "被贬"], "quote": "惜余年老而日衰兮",
     "oneline": "年少受召，因谗贬长沙，作《吊屈原赋》"},
    {"author": "班固", "dynasty": "东汉", "life": ["怀古"], "quote": "三王德弥薄",
     "oneline": "著《汉书》，开咏史一体"},
    {"author": "元好问", "dynasty": "金", "life": ["乱世", "亡国", "怀古"], "quote": "问世间",
     "oneline": "金末元初诗人，经历国破，诗多苍凉"},
    {"author": "马致远", "dynasty": "元", "life": ["布衣", "隐居", "市井"], "quote": "枯藤老树昏鸦",
     "oneline": "《天净沙·秋思》被称秋思之祖"},
    {"author": "张可久", "dynasty": "元", "life": ["布衣", "漫游", "隐居"], "quote": "红尘不到山家",
     "oneline": "一生沉沦下僚，专力散曲"},
    {"author": "萨都剌", "dynasty": "元", "life": ["边塞", "漫游"], "quote": "去岁干戈险",
     "oneline": "元代诗人，诗风豪放，多写塞北风物"},
    {"author": "赵孟頫", "dynasty": "元", "life": ["隐居", "怀古"], "quote": "池塘处处生春草",
     "oneline": "书画冠绝一代，诗亦清旷"},
    {"author": "倪瓒", "dynasty": "元", "life": ["隐居", "布衣"], "quote": "富豪休恃",
     "oneline": "元四家之一，弃家泛舟，画境极简"},
    {"author": "高启", "dynasty": "明", "life": ["少年成名", "早逝", "隐居"], "quote": "长溪如白虹",
     "oneline": "明初诗坛大家，三十九岁罹难"},
    {"author": "唐寅", "dynasty": "明", "life": ["少年成名", "狂放", "布衣"], "quote": "桃花坞里桃花庵",
     "oneline": "江南才子，半生落魄，诗画任性"},
    {"author": "文徵明", "dynasty": "明", "life": ["大器晚成", "隐居"], "quote": "木落见清真",
     "oneline": "屡试不第，晚年书名满天下"},
    {"author": "郑燮", "dynasty": "清", "life": ["被贬", "狂放", "布衣", "忧民"], "quote": "咬定青山不放松",
     "oneline": "罢官后卖画扬州，题竹言志"},
    {"author": "龚自珍", "dynasty": "清", "life": ["狂放", "怀古"], "quote": "九州生气恃风雷",
     "oneline": "辞官南归，诗开晚清新声"},
    {"author": "黄景仁", "dynasty": "清", "life": ["布衣", "苦吟", "早逝"], "quote": "仙佛茫茫两未成",
     "oneline": "一生穷困，三十五岁客死，诗多哀感"},
    {"author": "袁枚", "dynasty": "清", "life": ["隐居", "狂放"], "quote": "白日不到处",
     "oneline": "辞官筑随园，倡导性灵说"},
    {"author": "秋瑾", "dynasty": "清", "life": ["闺阁", "忠烈", "早逝"], "quote": "不惜千金买宝刀",
     "oneline": "鉴湖女侠，以诗明志，从容就义"},
    {"author": "吴伟业", "dynasty": "明末清初", "life": ["亡国", "乱世"], "quote": "鼎湖当日弃人间",
     "oneline": "明末清初诗坛宗主，诗多故国之痛"},
    {"author": "王夫之", "dynasty": "明末清初", "life": ["亡国", "隐居"], "quote": "轻舠直上潇湘五",
     "oneline": "明亡后隐居衡山，著述等身"},
    {"author": "屈大均", "dynasty": "明末清初", "life": ["亡国", "忠烈", "漫游"], "quote": "七星岩好",
     "oneline": "明遗民，诗多忠愤与山水"},
    {"author": "毛泽东", "dynasty": "近现代", "life": ["乱世", "怀古", "狂放", "少年成名"], "quote": "北国风光",
     "oneline": "《沁园春·雪》气象雄阔，诗词多见山河与史笔"},
    {"author": "鲁迅", "dynasty": "近现代", "life": ["忧民"], "quote": "运交华盖欲何求",
     "oneline": "旧体诗冷峻，于无声处听惊雷"},
    {"author": "陈毅", "dynasty": "近现代", "life": ["忠烈", "狂放"], "quote": "大雪压青松",
     "oneline": "《青松》写尽硬骨头"},
    {"author": "郁达夫", "dynasty": "近现代", "life": ["乱世", "狂放"], "quote": "忧患馀生矣",
     "oneline": "旧体诗坦率沉郁，终殒于异域"},
    {"author": "李大钊", "dynasty": "近现代", "life": ["忠烈", "早逝"], "quote": "斯人气尚雄",
     "oneline": "旧体诗不多，字字见风骨"},
    {"author": "谭嗣同", "dynasty": "清末", "life": ["忠烈", "少年成名", "早逝"], "quote": "望门投止",
     "oneline": "戊戌变法遇害，诗有侠气"},
]

# 深读人物：长文主卡 + 年谱 / 小说两张小卡（与第一版设计稿一致）。
GUIDE_DEEP_PROFILE: dict = {
    "author": "苏轼",
    "title": "苏轼：从眉山到儋州",
    "subtitle": "1037—1101 · 从少年登科到儋州北归",
    "excerpt": "黄州团练副使是有职无事的闲官。苏轼把每月的钱分成三十份挂在屋梁上，每天用画叉挑一份下来用。",
}
GUIDE_DEEP_MATERIALS: list[dict] = [
    {
        "kind": "chronicle",
        "label": "年谱",
        "author": "苏轼",
        "slug": "sushi",
        "title": "苏轼一生年谱长卷",
        "sub": "七卷逐年细目",
    },
    {
        "kind": "novel",
        "label": "小说",
        "author": "辛弃疾",
        "slug": "xinqiji",
        "title": "刀与词 · 稼轩自叙",
        "sub": "四卷四十章 · 19.9 万字",
    },
]


def _materials_for(author: str) -> list[str]:
    out: list[str] = []
    if any(p.get("author") == author for p in PROFILES):
        out.append("长文")
    kinds = {
        meta.get("kind")
        for meta in MATERIALS.values()
        if meta.get("profile_author") == author
    }
    if "chronicle" in kinds:
        out.append("年谱")
    if "novel" in kinds:
        out.append("小说")
    return out


_STATS_CACHE: dict[tuple, tuple[dict[str, int], int]] = {}
_STATS_LOCK = threading.Lock()


def _db_fingerprint(db_path: str) -> list[int]:
    """库指纹：文件大小 + poem 行数。

    不用 mtime：服务重启时 SQLite 会把 WAL 落回主库、刷新 mtime，若不避开，
    每次重启后第一次打开群像页都要重算全部策展作者的存诗数。
    导入新数据会改变 poem 行数或库大小，缓存随之失效。
    """
    try:
        size = os.stat(db_path).st_size
    except OSError:
        size = 0
    poems = 0
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT COUNT(*) FROM poem").fetchone()
            poems = int(row[0]) if row else 0
        finally:
            conn.close()
    except sqlite3.Error:
        pass
    return [size, poems]


def _stats_cache_path(db_path: str) -> Path:
    return Path(str(db_path) + ".people_guide.json")


def _read_stats_cache(db_path: str, fp: list[int], authors: list[str]) -> tuple[dict[str, int], int] | None:
    try:
        raw = json.loads(_stats_cache_path(db_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if raw.get("size") != fp[0] or raw.get("poems") != fp[1]:
        return None
    counts = raw.get("counts") or {}
    total = int(raw.get("author_total") or 0)
    if total <= 0 or any(a not in counts for a in authors):
        return None
    return {a: int(counts[a]) for a in authors}, total


def _batch_poem_counts(index: VerseIndex, authors: list[str]) -> dict[str, int]:
    """一次扫描算出全部策展作者的存诗数，与 `author_poems` 的 total 同口径。

    author_poems 的口径是：按繁简/别名归一后取每人每首诗的开头若干行，
    再以首句互为前缀去重。这里把多人的别名合并到同一轮 SQL，按同一去重规则计数。
    """
    canon_of: dict[str, str] = {}
    raw_to_canon: dict[str, str] = {}
    for author in authors:
        canon, variants = index.author_variants(author)
        canon_of[author] = canon
        for raw in variants:
            raw_to_canon[raw] = canon
    if not raw_to_canon:
        return {a: 0 for a in authors}

    all_variants = list(raw_to_canon)
    first_by_author: dict[str, list] = defaultdict(list)
    batch_size = 40
    for start in range(0, len(all_variants), batch_size):
        batch = all_variants[start:start + batch_size]
        ph = ",".join("?" for _ in batch)
        rows = index.conn.execute(
            f"SELECT poem_id, author, title, content, content_simple "
            f"FROM verse WHERE author IN ({ph}) ORDER BY poem_id, line_no",
            batch,
        ).fetchall()
        lead: dict[tuple[str, str], list] = {}
        for r in rows:
            canon = raw_to_canon.get(r["author"])
            if canon is None:
                continue
            key = (canon, r["poem_id"])
            bucket = lead.setdefault(key, [])
            if len(bucket) < 8:
                bucket.append(r)
        for (canon, _pid), bucket in lead.items():
            first_by_author[canon].append(bucket[0])

    return {
        author: len(index._dedupe_first_rows(first_by_author.get(canon_of[author], [])))
        for author in authors
    }


def _guide_stats(db_path: str, authors: list[str]) -> tuple[dict[str, int], int]:
    """作者页同口径存诗数 + 全库作者数；内存 + `<db>.people_guide.json` 双缓存。"""
    fp = _db_fingerprint(db_path)
    key = (db_path, fp[0], fp[1])
    with _STATS_LOCK:
        cached = _STATS_CACHE.get(key)
    if cached is not None:
        return cached
    disk = _read_stats_cache(db_path, fp, authors)
    if disk is not None:
        with _STATS_LOCK:
            if len(_STATS_CACHE) >= 8:
                _STATS_CACHE.clear()
            _STATS_CACHE[key] = disk
        return disk

    index = VerseIndex(db_path)
    try:
        counts = _batch_poem_counts(index, authors)
        author_total = len({v[0] for v in index._author_map().values()})
    finally:
        index.close()
    payload = {
        "size": fp[0],
        "poems": fp[1],
        "author_total": author_total,
        "counts": counts,
    }
    try:
        _stats_cache_path(db_path).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass
    result = (counts, author_total)
    with _STATS_LOCK:
        if len(_STATS_CACHE) >= 8:
            _STATS_CACHE.clear()
        _STATS_CACHE[key] = result
    return result


def _comment_counts(conn: sqlite3.Connection, db_path: str) -> dict[str, int]:
    """与首页人物板同口径的评论数；不在板内的人物评论数必为 0（有评论就会被提及入池）。"""
    board = people_board.board_people(conn, db_path)
    return {it["author"]: int(it.get("comment_count") or 0) for it in board.get("items", [])}


def _people_with_stats(conn: sqlite3.Connection, db_path: str) -> tuple[list[dict], int]:
    """策展人物 + 与作者页同口径的存诗数、评论数、资料标；返回 (people, 全库作者数)。"""
    authors = [p["author"] for p in GUIDE_PEOPLE]
    counts, author_total = _guide_stats(db_path, authors)
    comments = _comment_counts(conn, db_path)
    people: list[dict] = []
    for p in GUIDE_PEOPLE:
        name = p["author"]
        people.append({
            "author": name,
            "dynasty": p["dynasty"],
            "life": list(p["life"]),
            "quote": p["quote"],
            "oneline": p["oneline"],
            "poem_count": int(counts.get(name, 0)),
            "comment_count": int(comments.get(name, 0)),
            "materials": _materials_for(name),
        })
    return people, author_total


def guide_payload(conn: sqlite3.Connection, db_path: str) -> dict:
    people, author_total = _people_with_stats(conn, db_path)
    by_author = {p["author"]: p for p in GUIDE_PEOPLE}

    scenes: list[dict] = []
    for scene in GUIDE_SCENES:
        items = []
        for it in scene["items"]:
            peer = by_author.get(it["author"], {})
            items.append({
                "author": it["author"],
                "dynasty": peer.get("dynasty", ""),
                "quote": it["quote"],
                "mood": it["mood"],
            })
        scenes.append({
            "id": scene["id"],
            "title": scene["title"],
            "subtitle": scene["subtitle"],
            "items": items,
        })

    return {
        "scenes": scenes,
        "chips": list(GUIDE_CHIPS),
        "people": people,
        "deep": {
            "profile": dict(GUIDE_DEEP_PROFILE),
            "materials": [dict(m) for m in GUIDE_DEEP_MATERIALS],
        },
        "author_total": int(author_total),
    }


def life_payload(conn: sqlite3.Connection, db_path: str, tag: str) -> dict | None:
    """按活法标签列出该标签下的全部策展人物（「全部」返回整份名册）。

    未知标签返回 None，由接口层转 404；返回结构与 /people/guide 的 people 一致，
    前端复用同一张人物卡，点人 / 点诗句 / 点标签的交互与群像页保持统一。
    """
    name = str(tag or "").strip()
    if name not in GUIDE_CHIPS:
        return None
    people, _ = _people_with_stats(conn, db_path)
    if name != GUIDE_CHIPS[0]:
        people = [p for p in people if name in (p.get("life") or [])]
    return {
        "tag": name,
        "total": len(people),
        "chips": list(GUIDE_CHIPS),
        "people": people,
    }


_NAME_RE = re.compile(r"^[\u4e00-\u9fff·]{2,6}$")


def random_author(db_path: str) -> dict:
    """随机遇见一位不在策展名单里的诗人（只取有作品的规范名）。"""
    index = VerseIndex(db_path)
    try:
        amap = index._author_map()
        names: set[str] = set()
        # idx_poem_author 覆盖索引去重，5GB 库约 0.1s；避免用到含别名幽灵的 author_map 键
        for (raw,) in index.conn.execute("SELECT DISTINCT author FROM poem"):
            entry = amap.get(raw)
            canon = entry[0] if entry else raw
            if canon:
                names.add(str(canon))
        curated = {p["author"] for p in GUIDE_PEOPLE}
        pool = sorted(n for n in names if n not in curated and _NAME_RE.match(n))
        if not pool:
            pool = sorted(n for n in names if _NAME_RE.match(n))
        if not pool:
            return {"author": "", "dynasty": ""}
        name = random.choice(pool)
        dynasty = ""
        for sql, arg in (
            ("SELECT dynasty FROM poem WHERE author_simple = ? GROUP BY dynasty "
             "ORDER BY COUNT(*) DESC LIMIT 1", name),
            ("SELECT dynasty FROM poem WHERE author = ? GROUP BY dynasty "
             "ORDER BY COUNT(*) DESC LIMIT 1", name),
        ):
            row = index.conn.execute(sql, (arg,)).fetchone()
            if row and row[0]:
                dynasty = str(row[0])
                break
        return {"author": name, "dynasty": dynasty}
    finally:
        index.close()
