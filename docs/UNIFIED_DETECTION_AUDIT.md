# 全局写作识别：但凡正文，同一种模式

> 2027-01-01 全量盘点并落地（v0.106.0 / v0.106.1 / v0.106.2）。
> 老廖定的边界：**意见反馈、昵称这类非正文输入单独处理，其他全部统一。**

## 一、统一模式是什么

全站唯一实现：`web/app.js` 的 **`detectBoxHtml()` + `bindDetectBox()`**：

1. **停笔识别诗句**：`/api/v1/verses/detect`，把正文引用的诗句逐句标红预览；
2. **线索识别**：`/api/v1/clues/extract`，识别**朝代 / 作者 / 意象 / 情感**关键词，以淡朱砂 chip 预览（作者走白名单＋高频门槛，避免误命中）；
3. **按诗合并 chip**：同一首多句合成 `李白《将进酒》`，可取消关联、长按改挂、手动关联；
4. **提交落库**：正文类写入统一带 `verse_links`，阅读态由 `renderLinkedText` / `plainAnnotatedHtml` 渲染成可点开的朱砂诗句；
5. **兜底识别**：写完立刻提交时现场补一次识别，避免防抖漏挂。

## 二、全应用正文输入盘点（9 处，全部已统一）

| # | 入口 | 位置 | 状态 |
|---|---|---|---|
| 1 | 写想法／回帖／评论／编辑接力 | `openWriteSheet` (`data-note`) | 已统一，支持 `presetLinks` 承接首页预识别 |
| 2 | 人物笔记／笔记回复／编辑 | `data-pn-note` / `data-pn-edit-text` | 已统一 |
| 3 | 作品段落／划线／年谱／材料评论 | 复用 `openWriteSheet` | 已统一 |
| 4 | 首页「写想法」框 | `#home-write-input` | **v0.106.0 补齐**：保留 `/verses/associate` 单条快捷匹配，框下挂统一识别区，提交带入弹层 |
| 5 | 讨论广场话题「接一句」 | `data-tp-input` | **v0.106.0 新建即统一**：点标红诗句「用这句接上」回填输入框也走同一识别，提交带 `verse_links` |
| 6 | 回响「补一句」 | `data-ec-reply` | **v0.106.0 补齐**：提交带 `verse_links` |
| 7 | 回响新用户「自己写一句」 | `#ec-ask-text` | **v0.106.0 补齐** |
| 8 | 人物长文（文章／小说／评论） | `data-we-content` | **v0.106.1 补齐**：写时挂统一识别区，文件/网页导入后自动触发识别；后端 `detect_verse_links` 扩展到所有正文段落 |
| 9 | 共建作品就地编辑段落 | `.we-block` (`contenteditable`) | **v0.106.1/2 补齐**：按当前编辑段落同步到识别区，避免整篇长文拖慢识别 |

**独立保留（非正文创作，不挂识别）**：意见反馈 `#fb-content`、昵称、标题、一句话简介、联系方式、搜索框、管理口令。

## 三、回归约束

`tests/test_web.py::test_every_body_textarea_shares_unified_detection` 静态扫描 `web/app.js` 中所有 `<textarea` 与 `contenteditable="true"`，除反馈框与隐藏同步代理外，断言每个正文输入配套 `detectBoxHtml()`，防止以后再长出裸框。

`tests/test_topics.py` 与 `tests/test_profile_works.py::test_work_detects_verses_in_plain_paragraphs` 分别验证话题接一句与长文普通段落的 `verse_links` 落库。
