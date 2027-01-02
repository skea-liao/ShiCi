# 交接说明（HANDOFF）

## 新会话开场指令（整段复制给新会话即可）

```text
继续 ShiCi 项目开发。代码在公开 GitHub 仓库 https://github.com/skea-liao/ShiCi ，第一步先执行 git clone 到当前工作目录并 cd 进去（不需要任何授权，也不要去坚果云/网盘/资料库找代码或凭据——本项目与那些无关）。然后按顺序读 RULES.md、HANDOFF.md（含末尾「云端部署」章节）、docs/API.md，按 HANDOFF 的「新会话恢复步骤」搭环境。当前版本 v0.113.1，主分支 main，测试 440 例通过、9 例需真实全量诗词库跳过，自带临时数据夹具，跑测试不需要重建诗词库。云端已部署到腾讯云轻量服务器 101.34.205.36（详见 HANDOFF 末尾云端部署章节）；域名 laoliao.net.cn 已注册并解析，ICP 备案审核中，域名入口暂为 503 提示页，临时入口 http://101.34.205.36:8100/app/。读完简要汇报项目现状，然后等我派活。
```

> ⚠️ **代码只在这一个 GitHub 仓库**。本项目里「工作区」特指该仓库的本地副本，**不是**坚果云/网盘/资料库里的「工作区」文件夹，也**不需要** rclone 同步或去资料库找凭据。若当前目录没有代码，先 `git clone`，不要去别处找。
>
> ⚠️ **「对齐」不是去资料库/历史对话检索的关键词**，而是本项目的内部口令：指读 `HANDOFF.md` + `VERSION` + `git log` + 线上 `/health` 拉齐状态并清理临时物。若新会话收到「对齐」却不知道含义，直接把上面的「新会话开场指令」整段贴给它，或按该指令先 clone 仓库并读 HANDOFF。

## 效率口令（对话变长时，说一个词即可）

| 你说 | 我立刻做 | 目的 |
|---|---|---|
| **对齐** | 读 `HANDOFF.md` + `VERSION` + `git log` + 线上 `/health` 拉齐状态；清理临时脚本/验证截图/测试残留；核对并按需刷新 `HANDOFF.md` | 之后当「新会话」用，不再翻旧对话 |
| **收口** | 把刚讨论的结论固化进 `HANDOFF.md` 并提交 | 讨论完马上沉淀，不悬着 |
| **清理** | 清掉临时 uvicorn 进程、临时脚本、验证截图、测试账号 | 保持 `/workspace` 与端口干净 |
| **交接包** | 输出一份自包含 brief（项目结构/约定/进度/坑位），供粘贴到全新会话 | 终极减负手段；默认仍遵守「不新开会话」偏好，除非明确要求 |

> **沟通偏好（2026-12-24 用户要求，长期有效）**：回复里**不要输出「闸门快照」等自检清单**，只给干净的结果说明，避免干扰阅读。

> **发布约定（2026-12-22 用户授权，长期有效）**：**只要代码有更改，改完就发布上线，无需再逐轮询问授权**。标准闭环：改代码 → 跑测试 → 同步版本文档 → 提交推送 → 重启服务 → 验证 health/changelog/资源版本。仅「纯讨论、未改代码」的轮次才不发布。此约定取代此前「发布必须当轮明确授权」的旧规则。

> **组诗分享约定（2027-01-02）**：组诗合集（《归园田居五首》这类）分享卡片只展示**引用句所在的那一首**，用服务端 `/poems` 返回的 `stanzas` 精确分首，题名后补「·其一」；单首仍超长时标注「这一首共 N 句」。不再把多首混成一长串。

> **「我的」页布局约定（2027-01-02 用户明确要求，长期有效）**：**不再出现「账号 / 收藏」之类的双 tab；「我的」页一屏里「我参与的」下面是一行收起的「收藏」入口**。点进收藏（`#/me/stars`）后才出现作者 / 诗句 / 评论三个点击与列表；收藏页顶部只留「‹ 我的」，不重复写「收藏」标题。

## 当前阶段

**当前版本：`0.113.1`**（2027-01-02，线上已同步；测试 437 passed / 9 skipped / 1 deselected；临时入口 `http://101.34.205.36:8100/app/`）。

### v0.104 最近进展（2026-12-30）

- **v0.104.19 意见反馈与管理后台**：`server/admin.py` + `feedback` / `user_activity` 表；`POST /api/v1/feedback`、`POST /api/v1/me/ping`、`POST /api/v1/admin/login`、`GET /api/v1/admin/overview|users|feedback`、`POST /api/v1/admin/feedback/{id}/status`。管理口令走 `SHICI_ADMIN_PASSWORD` 环境变量（见云端部署节），HMAC 管理令牌 `X-Admin-Token` 存 `sessionStorage`，12 小时有效；入口在「我的 → 设置 → 意见反馈 / 管理后台」。
- **v0.104.20–v0.104.23「我的」页改版**：主页面收敛为一屏（头像行、我的诗路、我参与的、消息、设置、检查更新、回收站、夜间模式、退出登录），每行独立白卡、朱砂线性图标；新增 `#/me/settings` 设置二级页（字号、简体繁体、操作指引、隐私、意见反馈、管理后台、诗词库）与 `#/me/path` 我的诗路二级页（直接复用 `renderMyPath`，布局未动），旧 `#/journal` 兼容到 `#/me/path`；「关于」改「检查更新」、「新手指引」改「操作指引」。v0.104.22 补消息铃铛图标消除 `undefined`、收紧一屏间距、顶栏/二级返回条/页面/底栏统一 `--paper-tex` 纸色纹理；v0.104.23 修 `.me-btn-row` 的 `background:transparent` 覆盖 `.me-item` 卡片底色导致消息与夜间模式行透明的问题，新增层叠回归测试。token 失效触发 `clearSession()` 时 `renderMe()` 自动回落未登录态。
- **线上数据清理（2026-12-30）**：按白名单删除 45 个测试用户及 1 测试帖 / 2 节点 / 16 `theme_tree` / 6 subscription / 1 notification，保留 3 个真实用户（鲁镇老廖、陀二、文）及 31 帖 / 54 回复 / 20 划线 / 3 订阅 / 3 通知。备份 `/opt/shici/data/backups/cleanup-test-users-20261230-185912.json`。
- **2027-01-01 删除「我的 · 我的诗路」模块（v0.108.0）**：经两轮自我批判与数据核实，确认「我的诗路」45 条与「我参与的」（29 条我发的帖 + 16 条我的回复）是**同一批节点**，且剥掉了 `reply_to`／原帖／别人接的话等对话上下文；85 首「遇见的诗」里 79 首只出现一次，多为识别关联噪声；4 个用途（自我量化、兴趣图谱、回访动机、私人手记）逐一不成立，且 12 条历史 `verse_links` 为空、多条误配。老廖定夺「直接删掉」。删除：#/me 入口行、`/me/path` 与旧 `/journal` 路由、`renderMyPath`／`pathHero`／`pathRecentCard`／`pathClueChip`／`renderMePath`、回响主页逻辑（`ecLoad`／`ecHandleClick`／`ecRenderMain|Echo|Links|Taste|Newbie`）、专属样式与过时契约测试；**保留**数据库、`server/echo.py` 与 `/me/overview` 等后端接口（不丢数据）、对应原树下的待续入口 `ecRenderTreePend`、全局统一识别与「我参与的」。线上实测：我的页无「我的诗路」、旧 `#/me/path` 走页面不存在、`#/discover/mine` 29 条正常、树下待续入口仍在、无横向溢出与 JS 报错。方案与批判留档于 `docs/MY_PATH_REDESIGN.md`。
- **2027-01-02 树下「接一句」多诗识别不再拦提交（v0.108.1）**：老廖从《念奴娇·赤壁怀古》树详情页点「接一句」，填入一段提及 5 首诗的话后弹层翻脸要求「先选挂到哪首诗，或选『都不挂』」、按钮变成「先选挂哪首」。根因：v0.102.3 为新建树引入的多诗候选逻辑未区分「已有树承接」与「新建树」，识别到多首就清空 `st.explicit` 并填 `anchorChoices`、提交时拦截。新增 `fixedAnchorTree = Boolean(tree && tree.id) && mode === 'reply' && !editNode`，在识别、候选渲染、按钮文案、提交拦截、主诗兜底五处排除固定承接树；正文识别到的诗句仍照常标红并随 `verse_links` 落库，`anchor_verse_id` 继续沿用父节点／树根。线上实测原路径：按钮保持「接到树上」、承接《念奴娇》显示保留、8 句 5 首标红正常、无黑条无候选；广场新帖（free）多选逻辑不变（仍出 5 个候选）。新增 `tests/test_web.py::test_web_reply_keeps_fixed_anchor_when_detect_finds_many_poems`。
- **2027-01-02 只留一套详情（v0.109.0 / v0.109.1）**：老廖反馈同一棵树《念奴娇》出现两个界面——图1 从讨论广场 `#/post/{id}` 进，是简版遗留 `drawPost`（主帖卡 + 楼层回复 + 底部固定回帖栏，缺分享、`···`、`#关键词`、待续话题）；图2 从 `#/tree/{id}` 进，是完整 `drawTree`（根诗卡 + 待续话题 + `commentCard` 分享/编辑删除回复/关键词）。根因是 v0.104.0 引入帖子详情时另写了一套渲染，而 `renderTree` 又把公开纯文字帖分流到 `drawPost`。整合：① `#/post/{id}` 改为 `renderTree` 兼容别名，彻底删除 `drawPost`/`renderPost`/`postFloors`/`postReplyHtml`、`post-open` 底栏隐藏、`post-reply-bar` 等第二套实现与样式；② `renderTree` 不再分流，公开纯文字帖的主帖用 `mainPostNode()` 提取、以 `commentCard(mainNode, {menu: nodeMenu(...)})` 作根卡（与回复共享 `nodeMenu`），无回复时不重复「空枝」提示；③ 返回条按来源显示「‹ 讨论广场」（`/post/`）或「← 返回」（`/tree/`），底栏 tab 常驻。线上实测两条路由 DOM 完全一致：3 条评论卡、3 个分享键、3 个 `···`（登录态）、11 个关键词 chip、待续话题卡、无 JS 报错；纯文字帖同样走根卡＋关键词。契约测试 `test_single_full_detail_for_post_and_tree` 防回归。
- **2027-01-02 讨论页三栏：待续 / 最近 / 我的（v0.110.0 / v0.110.1）**：老廖指出「待续话题 / 全部帖子 / 我发的帖 / 我的回复」四个按钮分散在两个页面且内容交叉，要求放一起并区分清楚。数据核实：6 个待续话题所在树全部在「全部帖子」32 棵里，「我发的帖」30 条中 29 条也在其中，「我的回复」20 条中 16 条落在自己树上——本质是「看谁的内容 × 看什么形态」混成 4 个切面，且「我的回复」把话从对话里剥出来，与删「我的诗路」同一毛病。改为按「怎么顺着对话往下接」切三栏：① **待续**（默认）：原待续话题就地接一句、古人回响默认展开、点诗句「用这句接上」回填；② **最近**：全站公开树的全部可见节点按时间混排，起头与接话不再拆列表，每条带「起头/接话 +《所在诗》/「所在对话」」，诗句标红；③ **我的**：按对话（树）去重，一场只列一次，合并我发起与我接话，显示我最后一句 +「我发起 / 接过 N 次 / 仅自己可见」，原「我发的帖 30 + 我的回复 20 = 50 条」去重成 33 场对话。新增只读接口 `GET /api/v1/discover/stream`、`GET /api/v1/me/conversations`（旧 `/discover/feed`、`/me/discussions` 与数据保留）；`#/discover/mine` 收为「我的」栏兼容别名，删除 `drawDiscussionsMine`/`plazaReplyItem` 与旧排序/跳转；从三栏卡片进详情统一显示「‹ 讨论」返回条。线上实测：待续 6 / 最近 56 / 我的 33，诗句标红 29 / 15 处，进详情分享、`···`、关键词齐备，返回停在原页签，无 JS 报错。原型 `讨论页重构原型-对话三栏.html` 留档，新增 `tests/test_discussion_tabs.py` 并更新历史契约。
- **2027-01-02 星标收藏与「我的 - 收藏」tab（v0.111.0）**：老廖要求给喜欢的作者、诗句、评论加星标，并在「我的」页单独设「收藏」tab。新增 `star` 表（`user_id/kind/target_id` 唯一，kind ∈ author|verse|comment）与 `server/stars.py`，接口 `GET /api/v1/stars/ids`、`GET /api/v1/stars`、`POST /api/v1/stars`（幂等）、`DELETE /api/v1/stars/{kind}/{target_id}`，只读聚合带摘要（作者朝代与诗数、诗句题名与首句、评论正文与所在诗深链），旧数据不动。前端全局 `starState` + `starMark()`：评论卡（树页主帖与接力节点）、全诗弹层（诗题旁星 = 诗句，作者行旁星 = 作者）、作者索引页标题行右侧三处入口，点击即时切换并同步全页星标态；「我的」页加 `账号 / 收藏` 两 tab，收藏按作者/诗句/评论分组平铺，点条目直达作者页 / 全诗弹层 / 带 focus 的树页评论，右侧星标可直接取消。新增 `tests/test_stars.py` 并更新 `test_comment_share_card.py`。线上实测三类加星、收藏页 3 分组展示、诗句条目弹全诗、取消星标、切回账号 tab 绑定全部正常，无 JS 报错；测试星标已清理。
- **2027-01-02 组诗分享只显示引用句所在的那一首（v0.112.6 / v0.112.7）**：老廖反馈分享评论区引用《归园田居五首》时，五首 64 句混成一长串且不分首。根因：库里该合篇文章是 64 句整条，`selectPoemLines(poem.paragraphs)` 直接整篇排版；服务端 `/poems/{id}` 其实已返回 `stanzas`（`group_stanzas` 按同作者分首版精确切成其一 20 句…其五 10 句）。修复：`share-card.js` 新增 `selectSeriesPoem(poem, linkPhrases)`，有 `stanzas`（≥2 首）时按引用句去标点匹配定位所在那一首，只用该首段落排版并在题名后补「·其一」；`normalizePoem` 同步规范 `stanzas` 繁简；单首仍超长时后略文案改「这一首共 N 句」。线上实测：引用「误落尘网中／久在樊笼里」出《归园田居五首·其一》20 句、引用「井灶有遗处／人生似幻化」出《·其四》14 句，均只显示单首、引用句标红、0 JS 报错；全量 437 passed / 9 skipped。
- **2027-01-02 收藏收起为一行入口、点进去看三点击（v0.112.5）**：老廖最终明确「收藏肯定是收起来的，我的页面上面是我参与的，下面是收藏，收藏点进去才出现作者诗句评论」。我的页恢复简洁一屏：「我参与的」下一行「收藏」（星形图标 + ›）；新增 `#/me/stars` 收藏页 `renderMeStars()`，顶部只有「‹ 我的」返回条（不重复写「收藏」标题），页内卡片顶部直接是作者 / 诗句 / 评论三个点击（带数量）与列表；`bindMeAccount` 不再绑定三点击，`toggleStar()` 仅在收藏页刷新。线上登录态实测：我的页 7 行含「收藏」、无三点击展开；点收藏进 `#/me/stars`，三点击 1/1/1，默认陶渊明、切诗句《归园田居五首》、切评论对应评论、返回 `#/me`，0 JS 报错；全量 437 passed / 9 skipped。
- **2027-01-02 收藏区块归位到「我参与的」下面（v0.112.4）**：老廖纠正 v0.112.3 层次错了——「作者诗句评论是在收藏里面，收藏是在我参与的下面」。恢复「收藏」这一层：我的页一屏在「我参与的」下面放 `.me-star-box` 收藏卡（星形图标 +「收藏」一行），卡内顶部为作者 / 诗句 / 评论三个点击（带数量）与当前项列表，仍不设二级页；`.star-switch`/`.star-list` 收进卡内，`.star-item` 继续沿用。线上登录态实测：收藏卡紧跟我参与的，卡内标题「收藏」，三点击 1/1/1，默认陶渊明、切诗句《归园田居五首》、切评论对应评论，0 JS 报错；全量 437 passed / 9 skipped。
- **2027-01-02 收藏三点击直接铺在「我的」页（v0.112.2 / v0.112.3）**：老廖看了 v0.112.1 的「收藏」入口行 + 二级页后认为排版难看，要求「把作者诗句评论放在顶上做三个点击，收藏两个字放那儿干嘛」。删掉收藏入口行、`#/me/stars` 二级页、`renderMeStars`、`ME_ICONS.star` 与 `.star-group` 分组标题；在「我参与的」下面直接放 `作者 / 诗句 / 评论` 三个可点击切换（带数量，朱砂下划线选中态），`renderStarList()` 按 `starKind` 只渲染当前一块，`bindMeAccount()` 首屏即调用 `renderStarList()` 填数量与默认列表，取消星标即时刷新。线上登录态实测：我的页一屏「我参与的 → 作者1/诗句1/评论1 → 消息 → 设置 → 检查更新 → 回收站 → 夜间模式 → 退出登录」，默认展开作者「陶渊明」，点诗句出《归园田居五首》、点评论出对应评论卡，无「收藏」字样、0 JS 报错；全量 437 passed / 9 skipped。
- **2027-01-02 「我的」页收藏改一屏入口（v0.112.1）**：老廖要求「以后不要再出现账号收藏这样的双 tab，我的页要加什么都直接加在一屏；把收藏放在我参与的下面，收藏里面分作者、诗句、评论三个模块」。删除 `meTab`、`.me-tabs`/`.me-tab*` 与 `renderMe()` 内的 tab 切换逻辑，收藏改为一屏内的列表行（星形图标 `ME_ICONS.star`）紧跟「我参与的」；新增 `#/me/stars` 二级页 `renderMeStars()`（返回条「‹ 我的」），`renderStarList()` 固定渲染作者/诗句/评论三块（各带数量，空模块只出标题不啰嗦）；`toggleStar()` 在收藏页即时刷新。更新 `tests/test_stars.py` 契约与 CSS，全量 437 passed / 9 skipped；线上登录态实测：我的页 7 行顺序「我参与的 / 收藏 / 消息 / 设置 / 检查更新 / 回收站 / 夜间模式」，无双 tab；收藏页三模块「作者 1 / 诗句 1 / 评论 1」，返回正常、0 JS 报错。
- **2027-01-02 首页显示已舍弃旧版页面（v0.112.0）**：老廖反馈手机首页变成「查诗词 · 写评论 / 全库检索 93 万首诗词 + 全部/名篇/唐诗… + 写想法/读人物」的旧版「逛诗词」首页，下方大片空白。根因不是代码回退错——线上 `app.js`/`styles.css`/`index.html` 与本地 `d252c04`（v0.111.0 星标版）字节一致，`renderHome()` 输出的是「查诗词 / 写想法 / 读人物」三块卡片；而是**版本号撞号叠加静态资源一年 immutable 缓存**：01-01 回退到 `v0.108.0` 快照后重新升版，01-02 星标版又升到 `0.111.0`，与已舍弃的「逛诗词」版 `0.111.0` 同号；`static_cache_policy` 对 `?v=<当前 VERSION>` 的 js/css 下发 `cache-control: public, max-age=31536000, immutable`，手机浏览器/PWA 直接命中旧版 `app.js?v=0.111.0` 与 `styles.css?v=0.111.0`，而入口 `index.html` 是 `no-cache` 拿到新版顶栏，于是出现「新顶栏 + 旧首页 + 错位样式」的混搭。修复：升版 `0.112.0` 同步全部资源戳（VERSION / index.html / app.js / share-card.js / 契约测试 / changelog / API 文档 / HANDOFF），`scripts/ship.sh` 一键发布，全量 437 passed / 9 skipped；线上核验 `?v=0.112.0` 为新 etag + immutable 缓存、旧 `?v=0.111.0` 已回落 `no-cache`，health 0.112.0 正常。**教训：回退后重新升版不得复用已发过的版本号，否则 immutable 缓存会让老用户停留在被舍弃的页面。**
- **2027-01-02 评论展示保留编辑格式（v0.110.6）**：老廖指出「大江东去，浪淘尽…」这条评论编辑时有提行分段，展示时全挤在一起。核查：数据库 `content` 完整保留 3 个 `\n`，后端仅 `.strip()` 两端，`renderLinkedText` 也原样输出，唯一缺的是统一评论正文 `.cmt-text` 没有 `white-space:pre-wrap`（`.detect-preview`、讨论页 `.stream-body`/`.mine-text` 已有）。给 `.cmt-text` 补 `white-space:pre-wrap`，全站走 `commentCard` 的评论展示（树页、划线评论、共读、摘要卡）一并保留提行与分段，诗句标红不受影响。线上实测该节点：`white-space:pre-wrap`、3 个换行完整、4 行分段与编辑态一致，新增契约 `test_comment_text_preserves_line_breaks`。
- **2027-01-02 手动关联弹层改中上定位（v0.110.5）**：老廖两次真机反馈键盘仍挡住输入框，并提出「弹窗一开始就放在中部或中上，而非底部」。按此落地：`openSheet` 增加 `placement` 选项，`openManualLink`（手动关联诗句 / 改挂诗句）传 `placement: 'mid-sheet'`；CSS `.sheet-overlay.mid-sheet{align-items:flex-start}` + `.sheet{margin-top:clamp(76px,15vh,150px);border-radius:18px;max-width:420px;max-height:min(calc(var(--vvh,100vh) - 100px),62vh)}`；该弹层从 `kb-lift` 底部抬升与触屏兜底中豁免，输入框始终在中上，不依赖输入法事件。线上实测：无键盘时弹层顶 127 / 输入框 185–229；展开 8 条搜索结果后弹层底 650 可滚动；模拟 400px 键盘时位置完全不变，输入框稳在可见区 444 内；无 JS 报错。底部写作弹层仍保留 v0.110.4 的键盘抬升适配。
- **2027-01-02 键盘遮挡弹层输入框二次修复（v0.110.3 / v0.110.4）**：老廖真机反馈 v0.110.2 仍被挡。根因：安卓输入法的 `visualViewport` 事件时机与数值不一致（有的只平移页面、有的延迟数百毫秒），单纯用 `innerHeight - vv.height` 算键盘高度不可靠；此外第一版用 `getBoundingClientRect()+已抬升量` 做几何校正时，弹层过渡动画的中间态会污染测量、把弹层顶过头。终版：① CSS 改为 `.sheet-overlay.on.kb-lift{bottom:var(--kb,0px);transition:none}` 整层底部抬升，内容区 `max-height:calc(var(--vvh,100vh) - 16px)` 随可见视口收缩；② `applySheetKeyboard()` 同时取可见视口底部 `vv.offsetTop + vv.height` 与输入框 `offsetTop` 累加所得的真实位置（不受过渡动画影响），取两者最大值；③ `focusin` 后以 rAF 连续 45 帧 + 多时间点持续校正，覆盖安卓输入法弹起动画；④ 触屏浏览器若完全不把键盘反映到 `visualViewport`，900ms 后给 `min(36vh,340px)` 保守兜底。线上模拟 400px 键盘实测：`--kb=400px`，输入框 top 373 / bottom 417 完整落在可见区 444 内，100/300/700ms 三次读数完全稳定，无 JS 报错。契约 `test_sheet_keyboard_lift` 已同步更新。
- **2027-01-02 软键盘遮挡底部弹层输入框（v0.110.2）**：老廖反馈「手动关联诗句」弹层在安卓软键盘弹出后，输入框被键盘完全挡住。根因：`.sheet-overlay` 用 `position:fixed;inset:0;align-items:flex-end`，安卓键盘弹出只缩小 visualViewport，fixed 元素仍按布局视口贴底。通用修复：新增 `initSheetKeyboard()` / `applySheetKeyboard()`，监听 `visualViewport` 的 `resize`、`scroll`，以及 `window.resize`、`focusin`/`focusout` 延迟同步；用 `window.innerHeight - vv.height - vv.offsetTop` 实测键盘高度写入 `--kb`，仅对含 `input/textarea/[contenteditable]` 的弹层加 `.kb-lift`，CSS 以 `transform:translateY(calc(-1 * var(--kb,0px)))` 把弹层顶到键盘上方、`max-height:max(160px,calc(92vh - var(--kb,0px) - 10px))` 同步收紧内容区；居中版本提醒弹层不受影响。线上模拟 424px 键盘实测：弹层底边 420px、搜索输入框 top 349 / bottom 393 完整可见，收起键盘后恢复 0px，无 JS 报错。契约 `test_sheet_keyboard_lift` 防回归。
- **2027-01-01 诗句弹层按钮挤压修复（v0.107.3）**：老廖实测截图反馈点诗句弹出的「用这句接上」弹层按钮被压成竖排长条、旁边「关闭」占大半屏。根因是全局 `.btn{width:100%;letter-spacing:2px}` 与双按钮 flex 布局冲突。改为 `.tp-sheet .sheet-acts .btn{flex:1 1 0;width:0;min-width:0;white-space:nowrap;letter-spacing:0;margin-top:0}`，并去掉弹层底部多余的「关闭」（右上角 × 与点遮罩均可关闭，弹层只留单一操作按钮，符合「接上是唯一回答入口」）。实测 390px 屏按钮 330×43 单行、回填「「愿得一心人，白头不相离。」」后停笔识别正常标红并出 chip；`tests/test_topics.py::test_topic_verse_sheet_single_button` 防回归。
- **2027-01-01 待续话题去框化（v0.107.0 / v0.107.1 / v0.107.2）**：老廖实测反馈「待续话题被框住过后，实际的可用空间少了」，随后又要求「朱砂竖长条不要」。定位为**框中框**三层横向内边距叠加：`.home-page` 12px → `.hb.plaza-box` 12px → `.tp-card` 12px＋1px 边框，话题标题可用宽度仅约 254px，被迫大量换行；且「全部帖子」页签本来就用 `.pitem` 扁平分隔线样式，待续话题做成独立卡片反而偏离广场原有设计语言。改为：`.plaza-box` 横向内边距统一 11px **4px**（两个页签一致，切换不再左右跳动），`.tp-card` 去掉背景/边框/阴影，改为 `border-top` 细分隔线平铺；v0.107.2 移除展开项的 3px 朱砂竖条（`.tp-card.tp-open` 只保留 `padding-left:10px`），展开态仅由箭头转向与展开内容区分。实测 360px 屏：标题可用宽度 254px → **299px**（+45px），6 条话题中 4 条回到单行；全部帖子条目宽 316px → 324px。契约测试 `test_discussions_plaza_layout_v01050` 同步更新。
- **2027-01-01 T1＋全局写作识别收尾**：T1（v0.106.0）把待续话题归位讨论广场双 tab（详见 `docs/TOPICS_IN_DISCUSSIONS.md`）；全局写作识别（v0.106.0–0.106.2）统一 9 处正文输入（详见 `docs/UNIFIED_DETECTION_AUDIT.md` 终稿）。线上实测通过：`#/work/wrk_01MARWZB3NDPYKFJ2R0QMVEGR1`（908 段长文）进入就地编辑，在段落停笔插入「人生得意须尽欢」，识别框按当前段落同步，命中李白《鼓吹曲辞 将进酒》并给出线索 chips（#李白 #苏轼 #失意 #情 #山）。注意：线上 `token_secret` 与本地不同，线上实测需先 `ssh shici 'cat /opt/shici/data/token_secret'` 再用 `SHICI_TOKEN_SECRET` 签发 token；SPA 下 `localStorage` 注入 token 后必须 `reload()` 才生效。
- **2027-01-01「回响」S1 手工验证**：不动代码，离线完成三件事并产出静态原型 `/workspace/我的回响原型.html`——①把老廖 47 条非空回复逐句对上库内 `verse_id`：25 条回复含引诗、去重后 **53 条引用边**（明细存 `docs/s1_links.json`）；②7 个待续问题全部从库内查实并人工确认答案（劳动人民诗、边塞诗人、赠父诗年份、玉壶冰典、夫妻相处、同心情古人、压境如何抵挡）；③兴趣地图按 29 棵树统计常驻诗人（苏轼 6、李白 3、王维/王昌龄/李清照/李商隐/唐寅/毛泽东各 2）与 8 个主题及原话摘录。原型另含新用户视图：写一句→1 句古人＋1 条真人旧话，无匹配走诚实空态。2027-01-01 老廖反馈「待续话题最打动我」，据此收敛出第二版 `/workspace/我的回响原型-待续主轴.html`：待续提为主轴（置顶、默认展开一条、「回到原树」入口、补一句落库），旧句回响／联想边／兴趣地图退为压缩辅线；新用户第一跳改为直接接一个待续问题，回答与老廖的问题并列并联动展示。S1 只做验证，未改仓库代码、未升版本。**S2 已按收敛方向交付（v0.105.0）**：新增 `my_pending`（7 条人工核对待续＋答案 verse_id）与 `my_link`（53 条引用边）两张轻量表并纳入用户数据备份，`server/echo.py` 提供 `GET /api/v1/me/pending|echo|links|taste` 与 `GET /api/v1/echo/pending|first`（匿名可用、限速），「补一句」复用 `POST /api/v1/trees/{id}/nodes` 真实落到问题节点下；前端仅在「我的诗路」底部追加待续主轴与三块压缩辅线、对应原树下挂轻量入口、新用户第一跳「先接一句」；`SHICI_ECHO=0` 一键关闭。归属按真实 `node.author_id` 标注（「一样的心情」实为陀二所问；「上苍压境」属私密树仅树主可接）。v0.105.2–0.105.4 修老廖实测的三处界面/点击问题：辅线误用 `.sub` 撞上全局 `.sub{display:flex}` 导致标题竖排与 2193px 横向溢出；待续展开/补一句混用数字索引与字符串 `dataset` 导致点击静默失效（统一为稳定字符串 `id`）；带 `data-verse-id` 的诗句按钮被全局 `button` 拦截挡住全诗弹层（改为放行）。
- **2026-12-31 运维与方向**：磁盘写满引发线上 500，根因是每日整库备份每份 5.0 GB；现改为 `scripts/backup_user_data.py` 只备份用户账号与数据（413.7 KB/份，保留 7 份，恢复前自动留回滚点），清理旧大备份后磁盘 16G/40G；系统日志上限锁在 `/etc/systemd/journald.conf.d/90-shici-limit.conf`（200M）。`docs/EXPLORE_PLAN.md` 已重写为 v2「先让自己逛起来」：唯一真实用户即开发者本人（鲁镇老廖，15 天 32 帖 55 回复），作废 v1 的策展流／147,350 条打标方案，改为「旧句回响／待续问题／联想边／兴趣地图」四个机制，另补 3.5 新用户零历史冷启动（第一跳先写一句→1 句古人＋1 条真人旧话），先由本人两周行为验收；仅文档，未改代码与版本。

### 近期进展（v0.88.0 – v0.102.0）

- **v0.101.9** 人物志「按活法看人物」扩充：活法标签由 8 个扩到 19 个（新增漫游 / 苦吟 / 忠烈 / 闺阁 / 禅意 / 狂放 / 怀古 / 市井 / 大器晚成 / 早逝 / 忧民），策展人物由 41 位扩到 140 位（逐位核对库内作者与代表句，覆盖战国至近现代、各朝代与女性诗人）；存诗数改为一次批量扫描计算（与 `/authors/{author}` 首句去重口径一致，线上核对抽样全吻合），避免人数增加拖慢首次加载；前端「换一组」累计已看名单，一轮看完才重开，标签横滑加渐隐提示并自动将选中标签滚入视野。更新 `tests/test_people_guide.py` 与 `docs/API.md`。

- **v0.101.8** 人物志群像页重启缓存修复：`people_guide` 的库指纹原用 `db mtime + size`，服务重启时 SQLite 把 WAL 落回主库会刷新 mtime，导致每次发版后第一次打开人物志都要重算 41 位作者存诗数（约 7 秒）。改为「文件大小 + poem 行数」作为稳定指纹，重启不再失效，导入新数据仍会自动重算。

- **v0.101.7** 人物志群像页（第一版设计稿落地）：原人物志 tab 顶部「诗词共建」大模块 + 一行一人名册重做为「看见一千种活法」群像探索页。新增 `server/people_guide.py` 与 `GET /api/v1/people/guide`（4 组「同一处境，不同回答」：被贬之后 / 边塞风沙 / 乱世之中 / 退隐山野；按活法筛 41 位策展人物，附作者页同口径存诗数、人物板同口径评论数、长文 / 年谱 / 小说资料标；深读人物入口；全库作者数）和 `GET /api/v1/people/random`（随机遇见陌生诗人）。存诗数按库指纹缓存到 `<db>.people_guide.json`，避免每次请求重算。前端 `renderPeople` 改为：页头「人物志 · 看见一千种活法」+ 轻量「＋ 写一篇」→ 处境横滑卡（圆点跟随）→ 按活法筛选 / 换一组 / 遇见陌生诗人 → 深读人物（长文主卡 + 年谱 / 小说小卡）→ 读者笔下的人物（共建作品 + 文末轻引导）。新手引导第三页聚光目标改为 `.pg-person-card`；更新 `tests/test_web.py` / `test_onboarding.py` / `test_profiles.py` / `test_profile_works.py` 旧契约，新增 `tests/test_people_guide.py`；`docs/API.md` 同步。

- **v0.101.6** 首页「查诗词」热搜：原固定「试试」词改为动态热搜——新增 `server/search_hot.py` 与 `search_hot` 表（按北京时间按天累计归一化检索词、不记身份），`GET /api/v1/search/hot` 取最近 7 天按时间衰减（每天 ×0.72）排行，数据不足用默认 5 词补齐；`/verses/search` 仅在首屏且有结果时计入（`track=false` 排除内部联动，翻页 / 长句 / 单字不记）；首页标签改为「热搜」，先用默认词渲染再异步拉取替换，点击走容器委托。新增 `tests/test_search_hot.py`，更新首页契约测试与 API 文档。

- **v0.101.5** 搜索页相关共建作品降噪：搜任意关键词（如「酒」「雪」）时《苏轼100首经典诗词》等长文总被顶出——根因是 `profile_works.search_works` 用 `LIKE '%q%'` 扫 2 万字正文，单字必然命中，且前端把作品区拼在诗句结果之上。修复：① 单字查询不再匹配正文，只查标题 / 简介 / 人物；两字及以上才查正文；② 作品排序按 标题 → 人物 → 简介 → 正文 相关性分层，再按时间；③ 前端作品区移到诗句结果之后（空结果提示改「下面的共建作品」）。`docs/API.md` 同步；`tests/test_profile_works.py` 新增单字不命中正文、标题优先于正文、前端顺序契约测试；全量测试 367 passed。

- **v0.101.4** 毛泽东诗词补齐与名篇排序：线上库原有 89 条记录（作者页按首句前缀去重后 85 首；且 `_FAMOUS_BY_AUTHOR` 无毛泽东条目，作者页与搜索排序退化为规整度，贺新郎·读史、看山等冷门靠前）。① 新增 `scripts/mao_poems_data.py`（49 首补录：权威 78 首口径缺的读报诗 3 首、改鲁迅诗；早年诗作、联句、题词、布告、韵语等可靠辑佚；对《诉衷情》等标注流传稿）与幂等补录脚本 `scripts/import_mao_poems.py`（按全诗指纹 + 首句前缀与库内比对跳过已有；增量写 `poem`/`verse` 并同步 `poem_fts`、`verse_pick`；线上补录后作者页由 85 首增至 134 首）。② `scripts/poetry_search.py` 的 `_FAMOUS_BY_AUTHOR` 增加毛泽东 32 条名篇首句种子（沁园春·雪、沁园春·长沙、七律·长征、忆秦娥·娄山关、清平乐·六盘山、浪淘沙·北戴河、水调歌头·游泳、蝶恋花·答李淑一、卜算子·咏梅、人民解放军占领南京等），作者页与搜「毛泽东」名篇稳定在前。③ `server/people_board.py` 删除 `BOARD_EXTRA_FAME = {"毛泽东": 10}` 特例，知名度统一按名篇种子表条数 + 教材必背篇数（毛 = 32，排在李苏杜之后）。新增 `tests/test_mao_poems.py`、更新 `tests/test_people_board.py` 与 `docs/API.md`；全量测试 366 passed。

- **v0.101.3** 首页「读人物」回到首页重置第一组：移除 `localStorage` 的当前屏 / 已看集合记忆（`shici.people.roll`），每次进入首页重新拉取 `/api/v1/people/board`（接口已按综合分排序，且评论签名变化自动失效缓存），首屏固定展示当前综合排名前 9，评论变化会直接反映到第一组；「换一批」只在当次停留首页期间记已看名单（随机抽没看过的人，一轮看完重开），离开再回来重新从第一组开始。更新前端契约测试断言。

- **v0.101.2** 首页「读人物」扩池与「换一批」改造：人物池由固定 27 人改为动态多来源叠加（仅保留诗库确有作者页、排除无名氏 / 诗经等非个人署名）：① 28 位固定名家（新增毛泽东，知名度按 10 篇计）；② 小学 / 中学 / 高中必背 + 唐诗三百首 / 宋词三百首 / 元曲三百首 + 作者专题里的诗人；③ 所有用户订阅过的诗人（`subscription.kind='poet'`）；④ 公开评论正文里明确提到的诗人（私密树 / 隐藏评论 / 私密划线不参与）。线上共 253 人（含评论提到 / 订阅补充进来的人）。知名度 = 公开名篇表条数 + 教材必背入选篇数。前端「换一批」改为从没看过的池里随机抽 9 人，一轮看完再重开；当前一屏与已看集合存 `localStorage`（`shici.people.roll`），离开首页再回来不重置；首屏按综合排序。缓存签名补入评论正文长度、订阅表变化。`docs/API.md` 同步更新；新增人物池来源 / 订阅与提及测试，全量测试 363 passed。

- **v0.101.1** 词牌 / 同题检索名篇补召回：搜「如梦令」时 446 首同题诗占满诗名索引 `limit*3` 的召回窗口，李清照两首《如梦令》按入库顺序落在窗口外而未出现在前 20 条。新增 `_famous_title_index()` / `_famous_title_rows()`（基于 `_seed_poem_rows()` 按库指纹缓存），在 `VerseIndex.search()` 步骤 3 之后按名篇种子反查标题补召回原篇，与诗名精确命中同分（960），再由 `_rank` 的名篇顺位顶到前排。线上验证「如梦令」前两条即李清照《昨夜雨疏风骤》《常记溪亭日暮》；对「水调歌头」「念奴娇」等词牌同样生效。新增 `tests/test_famous_title_search.py`（索引 + HTTP 接口两层验证）。

- **v0.101.0** 首页改版（查诗词 / 写想法 / 读人物）与「接着读」：
  - 首页三块卡片：① 查诗词（`#home-q` 直达 `#/library?q=`，热词：明月/相思/苏轼/如梦令/长江）；② 写想法（停笔 420ms 调 `POST /verses/associate` 显示自动匹配诗句，「写下来」经 `openWriteSheet({ mode:'free', presetText, presetVerse })` 预填文本并把匹配诗句作主诗；游客意图存 `shici.pendingWrite` 登录后续写）；③ 读人物（`GET /api/v1/people/board`，固定 27 人池按知名度+评论数综合排序，卡片只有人名/朝代/评论数，9 人一屏，「换一批」轮换、「接着读」回上次位置，点卡进 `#/author/姓名`）。首页隐藏顶栏搜索（`body.on-home .search-zone{display:none}`），底栏中间入口改名「首页」，人物志 tab 不变。
  - 「我的」页拆成「我的诗路 / 设置」两个 tab（`?tab=settings`），原「我写过的 / 我遇到的诗 / 我的意象」迁入我的诗路（`renderMyPath(..., $('#me-path-body'))`），旧 `#/journal` 兼容跳转。首页顶部人物志轮播**前端暂不显示**，`mountPeopleFeatureCarousel` / `.pfeat*` 样式与 `/api/v1/people/featured` 后端全部保留。
  - 阅读进度：四类资料页（人物长文 / 共建作品 / 年谱 / 小说）把「段落 key + 段内偏移 + 小节摘要」写入 `shici.read.<kind>.<id>`，全局上次阅读指针写 `shici.lastread`；仅用户真实操作后的滚动才落盘，路由切换解绑清理；「接着读」带 `?resume=1` 渲染后即时回位并清掉地址参数（小说 `jumpToProgress(saved).then(clearResumeParam)`）。
  - 后端新增 `server/attribution.py`（从 `main._comment_attribution` 抽出的共享归属函数）与 `server/people_board.py`（人物板 + 评论表签名缓存自动失效）；`tests/test_people_board.py`、`tests/test_home_redesign.py` 新增，`tests/test_web.py` / `test_onboarding.py` / `test_people_featured.py` 契约同步更新。

- **数据修复（2026-12-29）《如梦令》评论树归位与合并重复记录清理**：用户评论分享图上出现李清照两首《如梦令》（常记溪亭日暮 / 昨夜雨疏风骤）拼成「一首词」——根因是全量库导入时部分同题作品被合并成一条 `kind=shi` 的重复 poem（`6e0b569b9d925e19`），且该条挂有 1 棵评论树。已将树 `tre_01MARBGWV82Z5Y1VCJZZ3N0YEF` 与节点 `nod_01MARBGWYQT0VWC9J7BBZVB7F6` 迁移到独立的《如梦令·昨夜雨疏风骤》（`9b1beda083396941`，根句「知否」→ verse `bde16a54b7119c90`，`poem_key` 重算为 `李清照|昨夜雨疏风骤浓睡不消残酒试问`），修正评论 verse_links（兴尽晚回舟/误入藕花深处 → 第一首《如梦令》`d84c586374f4cd52`；绿肥红瘦 → 第二首《如梦令》），并删除该合并 poem 的 11 句 verse、poem 行与 `poem_fts` 索引、同步刷新 `poetry.db.counts.json`。线上备份在 `/root/shici-dreamlike-backup.json`。全库扫描同类「同作者同题且被一条 poem 包含」的疑似合并重复记录 1639 条，其中挂有树/评论的仅此 1 条，其余暂未动。

- **v0.88.0–v0.89.9 首页检索聚焦与名篇优先**：首页收敛为「查诗词 · 写评论」，顶栏「93 万首诗词，随便查」，标准字号基准 116%；一键发版脚本 `scripts/ship.sh` 上线；搜索按名篇优先、繁简归一与作者别名归并（「对酒当歌」归曹操、「苏东坡/蘇東坡」归苏轼），订阅意象改名篇大池、搜索支持加载更多。
- **v0.90.0–v0.95.5 我的页与评论隐私**：夜间模式上线、评论隐私可设仅自己可见、每首诗两个小状态；先看全诗再写评论、评论默认只露两条；订阅组合轮转混排修复；全站诗句卡统一展示后续两三句；订阅诗单补全。
- **v0.96.0–v0.99.3 人物志与诗词共建**：人物志上传作品（Word/MD/TXT/网页/公众号文章原样导入）· 划线评论 · 编辑回复，作品进人物资料与搜索；异文与短句诗句均可点开；作品回收站上线（误删可恢复），正文页直接编辑与基础排版优化，返回直达人物志列表、共建作品一眼可辨、人物志资料统一划线评论。
- **v0.100.0–v0.100.6 入口与评论弹层收敛**：「写一句」改左侧贴边常驻后因占空间移除，人物志进正中「人物志」tab、还原页面左右留白；划线评论弹层隐藏划线原文/标题提示、突出主评论并加宽输入框，新写评论弹层更干净。
- **v0.100.7–v0.100.16 全站评论规格统一**：评论正文去加粗、诗句链接与输入识别全站同规格（`.cmt` / `commentCard()` / `renderLinkedText()` / `detectBoxHtml()`）；弹层内「···」菜单不被裁切；评论页只显示评论（去掉标红诗句下的下一句预览），修复「动人评价」摘要卡结构；共建作品链接显示创建人与评论数。
- **v0.100.17–v0.100.18 人物志评论进诗评与作者页**：公开长文/共建作品/年谱/小说评论及回复汇入诗评与作者页，排除私密与回收站，回复独立计入；支持点来源直达原处并自动打开定位、评论内点诗句直达诗评评论区；修复诗评跳回人物志叠出两层评论弹层。核心文件 `server/profile_notes.py`、`server/poem_stats.py`、`server/readings.py`、`server/main.py`。
- **v0.100.19–v0.100.25 评论分享图片**：新增 `web/share-card.js`，Canvas 2x 宣纸风长图（含诗句全文，过长按行数/字数后略），顶部「一句一世界」，底部「以诗达意，以文会友」「93万首诗词，随便查」与「诗」印章；诗句标红整句加粗、简繁统一、避头标点、全卡统一对齐网格；入口全站统一在 `commentCard()`，最终收敛为评论头部紧挨「···」的轻巧朱砂小图标（不抢正文）。
- **v0.100.26 共建作品正文页评论一览与操作收敛**：「编辑正文」「删除」从居中两个大按钮收进右上角轻巧「···」菜单；新增「本文全部评论」入口与 `GET /api/v1/works/{id}/notes/all`，按正文顺序列出每处划线句、评论与回复，点划线句或评论即关闭弹层、平滑滚动到正文对应划线处并短暂高亮（`.pf-annot-focus`）。核心文件 `web/app.js`（`renderWork` / `focusNoteAnchor`）、`server/profile_notes.py`、`server/main.py`；新增 `tests/test_work_all_notes.py`。
- **v0.100.27–v0.100.29 全站全文评论总览**：「本文全部评论」不再单写一套弹层，改由 `openAnnotationSheet({ all: true })` 复用统一评论内核，直接支持回复、编辑、删除与停笔识别；划线句占满整行，「定位正文 ›」内联句末，消除右侧大片空白列；修复内联编辑框「保存 / 取消」未接入统一动作分发（v0.100.28）；入口收敛为 meta 行显眼的朱砂「N 条评论 ›」胶囊，长文、年谱、小说同步接入，聚合接口扩至 `GET /profiles/{author}/notes/all`、`GET /materials/{key}/notes/all`，跳转定位覆盖四类正文（小说先补齐未展开章节），list_note_groups 按长文/作品/素材段落顺序排（v0.100.29）。
- **v0.100.30–v0.100.31 首页人物志四类自动轮播**：首页人物志卡片在默认苏轼首帧后，异步拉取 `GET /api/v1/people/featured` 自动精选片段轮播——后端 `server/people_featured.py` 从长文、年谱、小说、公开未删共建作品按画面意象/对话/句读张力/长度打分挑段，清理 `[[人名]]` 等内联标记并截取 ~96 字，按 长文→年谱→小说→共建 严格穿插，按日期确定性换批（同日稳定、跨天换批）。前端 `mountPeopleFeatureCarousel` 每 2 分钟（`PFEAT_AUTO_MS = 2 * 60 * 1000`）自动切换（视口外/页面隐藏/悬停时跳过，手动切换后重新计满 2 分钟），支持右上类型徽标 + 圆点点击与卡片左右滑动（统一 Pointer Events 触摸/鼠标拖动，`touch-action:pan-y` 保留纵向滚动，滑动后拦截误触链接），正文与「既读诗，也读人」按钮均带 `?b=<block_key>`（小说附 `&ch=`）直达对应段落并高亮（`focusBlockDeepLink`，小说须等 `initNovelPaging` 后调 `novelFillTo` 补齐章节）。新增 `tests/test_people_featured.py`。
- **v0.100.32 人物志轮播节奏与手势优化**：轮播间隔由 6 秒改为 2 分钟（`PFEAT_AUTO_MS = 2 * 60 * 1000`）；新增统一 Pointer Events 手势，触摸与桌面鼠标均可左右拖动切换（横向位移 ≥36px 且明显大于纵向才翻页，纵向滚动自动放弃），圆点点击与手动滑动后重新计满 2 分钟，滑动后 600ms 内拦截误触链接；`tests/test_people_featured.py` 同步契约。
- **v0.100.33 新手开屏指引与登录续写闭环**：面向「首次进入且未登录」访客，首屏稳定后自动弹出 4 页实景聚光指引——壹 搜诗（顶部搜索栏）→ 贰 看评论（底部「评论」tab + 首页句卡，切到 `#/discover`）→ 叁 人物志（底部正中「人物志」tab + 人物志行按钮，切到 `#/people`）→ 肆 写评论（首页「写一句评论」入口）；SVG `<mask>` 挖孔 + 朱砂描边圈聚焦真实控件，配宣纸讲解卡（印章、引诗、图标、标题、说明与极简 mock）。卡片支持左右滑、圆点、下一步/上一步与键盘方向键，跳过 / Esc / 系统返回键关闭并回到入口页、恢复滚动位置；打开仅 `pushState` 一条历史、翻页用 `replaceState`，返回键一步退出。指引打开期间暂停首页人物志轮播，关闭后恢复；关闭/完成后写 `localStorage` `shici.onboarding.v1.done`（已登录不自动弹、不重复打扰）。「我的」页（登录与未登录）提供「新手指引 · 再看一次」入口 `[data-onboarding-replay]`。未登录点写评论 / 写一句时记下写作意图（`sessionStorage` `shici.pendingWrite`）并跳 `#/me?from=write`，登录成功后 `finishLoginAndResume()` 自动回原页打开写作/批注弹层继续写；第 4 页主按钮未登录走同一闭环，已登录直接打开写作弹层。小屏（高度 <720px）第 3 页自动聚焦 `.ftree-seed` 并切紧凑排版（<670px 隐藏引诗），适配暗色模式与 `prefers-reduced-motion`；新增 `tests/test_onboarding.py`。
- **v0.100.34 新手指引常驻「我的」**：登录用户同样可随时看新手指引——「我的」页（已登录与未登录）在字号设置下方独立常驻「新手指引」入口（首屏可见、位置一致，文案按是否看过显示「看看怎么用 / 再看一次」）；已登录用户点击进入 4 页指引，第 4 页主按钮为「去写第一句」可直接打开写作弹层，点「先随便看看」关闭回到「我的」；已登录用户仍不自动弹出指引。`tests/test_onboarding.py` 同步契约。
- **v0.100.35 分享图整句标红与站点二维码**：分享图诗句全文中，评论只挂半句（如「国破山河在」）时高亮扩展到所在完整句/整联标红（`expandRangesToSentence`，已含句末标点不向左带出上一句），评论正文仍只标用户实际写下的引用；落款区改为左侧两行品牌文案 + 印章、右侧站点二维码（25×25 内嵌矩阵，白底深墨逐格绘制，下方「扫码进站」，扫码得到 `http://101.34.205.36:8100/app/`），分享图整体加高 48px。二维码不引前端库：矩阵由 `scripts/gen_share_qr.py` 生成并作为 `SHARE_QR` 常量内嵌，换正式域名时重跑脚本替换常量即可。`tests/test_comment_share_card.py` 增补契约。
- **v0.100.36 分享图「扫码进站」文字加黑**：二维码下方说明由 `C.ink3` 9.5px 常规改为 `C.ink2` 10px 加粗（`700 10px ${SANS}`），扫码提示更清晰；`tests/test_comment_share_card.py` 补充样式契约。
- **v0.100.37 热门评论诗句字号收敛**：评论页「热门评论」句卡诗句 `.ftree-seed` 由 18px 调为 15px（字距 1px → .6px），与卡内评论正文（12px）及区块标题（16px）更协调；`tests/test_web.py` 补充字号契约。
- **v0.100.38 人物志划线写评论支持增减整句**：手机端长按正文（长文 / 年谱 / 小说 / 共建作品共用 `bindTextSelection`）初选一句后，浮条新增「＋ 前句 / − 前句」「＋ 后句 / − 后句」按钮，可自由增减相邻整句、圈定同一段内连续多句再写评论，按钮随是否已并入切换文案；高亮改为固定定位浮层按行合并矩形重绘（不再往正文插 span，反复增减不破坏已有批注/诗句链接渲染），并放宽单次划选上限到 `MAX_SEL_CHARS = 500` 与后端 quote 上限对齐。修复触摸抬起的模拟 mouseup / click 误清长按选区的问题（按 `touchAt` 忽略触摸后的 mouseup，长按抑制 click 延续到点击浮条按钮为止）；桌面端鼠标拖选仍只显示「写评论」。`tests/test_profile_notes.py` 新增 `test_mobile_selection_can_extend_and_shrink_sentences`（v0.100.40 起交互已改为两端竖条逐字拖选，见下）。
- **v0.100.39 人物志划线改为两端竖条拖柄**：移除「＋/− 前句后句」浮条按钮；手机端长按初选后，选区首行左侧与末行右侧各出现一根竖条拖柄（`.pf-sel-handles` / `.pf-sel-handle`），拖动时按句调整选区起止，支持跨句连选、端点不交叉，拖动中禁止页面滚动，点空白处收起，选区上方保留「✎ 写评论」。`tests/test_profile_notes.py` 契约同步改写。
- **v0.100.40 人物志划线拖柄改为逐字选择**：按句吸附容易选不中，改为逐字调整起止边界——拖动时把指针位置映射到最近字符（`buildCharRects` / `nearestCharIdx`），竖条移到哪个字就选到哪个字，最短可缩到单字（至少 1 个非空白字符），单次仍限 500 字；两根竖条靠近时按按下位置自动判断拖哪一端（`pickDragSide`）。契约测试改为 `test_mobile_selection_drag_adjusts_by_character`。
- **v0.100.41 小说续读精确回位与评论后就地刷新**：① 提交 / 编辑 / 删除评论后不再 `renderNovel()` 整页重绘，改由 `refreshNotes()` 拉取 `/materials/{key}` 并对 `#novel-body` 整棵先 `unannotateMaterialBlocks()` 再重铺批注、更新「N 条评论 ›」计数，已展开章节与滚动位置保持不动（块键按含卷首题记的全部 `<p>` 顺序编号，只扫 `#novel-article` 会整体错位）；② 阅读进度 `shici.novel.xinqiji` 由只记章号改为记 `{ch, block, off, chOff, at}`，`readPosition()` 二分找阅读线（140px）所在段落及块内偏移，`jumpToProgress()` 精确落回上次停下的位置而非章首；③ 修复刷新后「继续读」入口消失：进小说页手动接管 `history.scrollRestoration` 并瞬时归顶，等 350ms 或有真实交互（`wheel` / `touchstart` / `pointerdown` / `keydown`）才 `arm()` 记录滚动，定位期间 `restoring` 锁写入，滚动节流 160ms 落盘 + `pagehide` / `visibilitychange` 兜底，只有回到封面顶（`scrollY <= 4`）才清进度。新增 `test_web_novel_progress_and_inplace_refresh_v010041`，全套 **348 passed / 10 skipped**。
- **v0.100.42 划线写评论支持跨段与按住直滑**：解决人物志/小说划线「跨不了段」与「容易掉选区」两个问题。① 手机端长按触发后不再要求抬手，按住直接滑动即可从原句逐字扩选/收缩，可跨段落连续选择（固定句首或句末，另一端跟随手指）；松手后两端竖条仍可逐字微调。选区模型由单段字符区间升级为 `{blocks, si/so, ei/eo}` 起止块与段内偏移，高亮逐块按行铺矩形，不把段间标题/诗卡涂上，浮条跟随选区首行。② 防掉：竖条加宽到 36px 并上下各多 12px 命中区（`.pf-sel-handle`），点在拖柄容差内直接开始拖动而不清选区；拖动/拖选中 `pointerdown`、`touchstart` 不再清空选区；`touchmove` 改为非 passive 在选择态阻止页面滚动；拖动开始缓存块矩形、块内字符矩形按块懒缓存，滚动/缩放后重建；document 级 `pointermove/pointerup/pointercancel` 兜底指针捕获丢失。③ 后端跨段锚点：`profile_note` 幂等加列 `end_block_key`（空串=同段，历史数据零迁移），`anchor_key` 仅在跨段时把结束段纳入哈希；`_resolve_span` 校验起止段顺序与偏移、quote 等于各段选中文本以 `\n` 连接（空片段不占行）；`POST /notes` 新增可选 `end_block_key`，锚点汇总/详情/`notes/all` 分组与回复继承均回传；前端 `expandAnchorSegments` 把跨段锚点按块顺序拆成每段片段（上标只在起始段），长文/作品/素材三处渲染接入；桌面端 `onSelect` 去掉同段限制，原生划选同样可跨段。新增 `test_cross_block_material_notes`、`test_cross_block_anchor_contract`，全套 **350 passed / 10 skipped**。
- **v0.100.34** 新手指引常驻「我的」：登录用户也可随时看
- **v0.100.35** 分享图整句标红与站点二维码
- **v0.100.36** 分享图「扫码进站」文字加黑
- **v0.100.37** 热门评论诗句字号收敛
- **v0.100.38** 人物志划线写评论支持增减整句
- **v0.100.39** 人物志划线改为两端竖条拖柄
- **v0.100.40** 人物志划线拖柄改为逐字选择
- **v0.100.41** 小说续读精确回位与评论后就地刷新
- **v0.100.42** 划线写评论支持跨段与按住直滑
- **v0.100.43 评论卡深链直达原文划线处**：从诗评 / 作者页点人物志划线评论卡（`?anchor=&note=` 深链）进入长文、年谱、小说或共建作品时，不再停在页首只弹评论层，而是直接定位并高亮原文划线句（长文 / 作品 / 年谱即时 `instant` 定位，小说按需分 4 章一批补齐到锚点所在章节，如第 4 章读 6 章、第 7 章读 10 章，不一次展开全部 40 章），看清上下文后可点划线处继续看评论。四类资料页统一改走 `focusNoteAnchor(deep.anchorKey, "", { instant: true, hold: 3600 })`；「本文全部评论」里的定位仍保持平滑滚动。`focusNoteAnchor` 新增 `options` 参数与布尔返回值，小说分页新增全局 `novelEnsureAnchor` 按需补章。新增 `test_web_comment_deeplink_focus_anchor_v010043`，全套 **351 passed / 10 skipped**。
- **v0.101.3** 首页读人物回到首页重置第一组
- **v0.101.10** 人物志点击跳转与活法标签页
- **v0.101.11** 活法标签恢复原筛选功能
- **v0.101.12** 首页字号与提示语收敛
- **v0.101.13** 写想法提示与热搜词样式微调
- **v0.101.14** 首页热搜可排两排、页面填满一屏
- **v0.101.15** 首页热搜两排与填满一屏（窄屏适配）
- **v0.101.16** 人物志页头精简与处境标题字号协调
- **v0.101.17** 桌面网页版布局重做：左侧竖排导航、首页铺满不遮挡
- **v0.101.18** 修正苏轼《念奴娇·赤壁怀古》的断句与标点：新增 `scripts/poem_text_fixes.py`（修订清单）与 `scripts/fix_poem_texts.py`（幂等修订脚本：按 poem_id + 作者 + 首段前缀定位，改 `poem.paragraphs`、更新同 line_no 的 `verse` / `verse_pick` 行并保留原 `verse id`（用户树与评论引用 `e6b2f9cd47ace624` 不断链）、重建该诗 `poem_fts` 行、清理 `<db>.authors.json` 等派生缓存）。线上已执行：将库内该条（`28fa67553bcd1a93`，宋词来源）订正为通行教材本断句——「大江东去，浪淘尽，千古风流人物。/ 故垒西边，人道是，三国周郎赤壁。/ … / 羽扇纶巾，谈笑间，樯橹灰飞烟灭。/ 故国神游，多情应笑我，早生华发。/ 人生如梦，一尊还酹江月。」；原始行备份在 `/opt/shici/data/backups/poem_28fa67553bcd1a93_pre-v0.101.18.json`。新增 `tests/test_poem_text_fixes.py`。
- **v0.102.0** 写想法自动匹配按来源分流、无命中允许不挂诗：① 根因——首页写想法只调 `/verses/associate`，`detect_imagery` 词典很窄且含单字「月/酒/春」等误触发词，未命中时 `associate_text` 固定回退 `DEFAULT_POETS[:3]` 首锚点「举杯邀明月」，导致任何内容（甚至李商隐《锦瑟》名句）都挂到李白《月下独酌四首 一》；写作弹层预填文本不触发识别、提交时预匹配压过正文识别、空主诗又再次调 `associate` 兜底。② 后端 `server/discover.py`：`associate_text` 四路分流 `detect`（≥5 字且名篇整句）→ `snippet`（3–6 字名篇短片段）→ `imagery`（词典标签 + 锚点/泛匹配）→ `recommend`（按文本 sha1 稳定轮换名篇候选，只展示不自动挂）；每项带 `match`/`reason_kind`/`reason`/`paragraphs`；词典去单字（保留「酒」供线索提取复用）、补失业/失意/下雪/孤独/豁达/豪迈等；删除李白固定兜底。③ 不挂诗模型：`node.anchor_verse_id` 允许空串（未传才继承），新增 `node.anchor_source`；新增 `POST /api/v1/trees/free`（每用户复用一棵 `root_verse_id=''`、`visibility='private'` 的个人想法树，不可公开）。④ 前端：首页匹配条显示「识别到诗句/短句匹配/意象·X/推荐」与「点选/已选/换」，推荐仅点选才挂诗；写作弹层预填识别、提交前 700ms 兜底识别、无主诗写入自由树并显示「不挂诗，只写下想法」；自由树页面「我的想法 · 不挂诗 · 仅自己可见」；我的诗路最近想法前缀「想法 ·」。⑤ 修复 `bindCommentMenu` 在复用 `viewEl` 上重复 addEventListener 导致跨树点击弹出多张旧弹层（改为存 `__cmtOnAct` 单监听）。⑥ 新增幂等订正脚本 `scripts/fix_misattached_nodes.py`（把陀二节点 `nod_01MB2GEQHA550JRAJCD1AQE1NA`「此情可待成追忆，只是当时已惘然」迁到《锦瑟》树 `b9cde31e62f33d21`、挂锚点 `7c5c710c4b62bc0a`、补 `verse_links`、原树 `updated_at` 回退、写备份）与 `tests/test_match_v0102.py`；同步 API 文档与契约测试。
- **v0.102.1** 写想法匹配条整句完整展示
- **v0.102.2** 不挂诗时写作按钮改为「写下想法」
- **v0.102.3** 识别到多首诗时让用户选择挂哪首，锚点提示标明诗名
- **v0.102.4** 整句识别取消名篇限制：人生不满百等非名篇引诗也能识别
- **v0.103.0** 评论页新增最新评论；首页写想法入口直达我写的想法和评论
- **v0.103.1** 删掉评论页顶部邀请卡片
- **v0.104.0** 讨论广场
- **v0.104.1** 底栏统一
- **v0.104.2** 讨论页视觉收敛
- **v0.104.3** 帖子详情整诗
- **v0.104.4** 详情诗卡统一
- **v0.104.5** 详情页腾出首屏
- **v0.104.6** 内容为主、诗句为辅
- **v0.104.7** 挂诗整句补全
- **v0.104.8** 诗句突出、次要收敛
- **v0.104.9** 详情页诗卡回顶
- **v0.104.10** 广场细节修正
- **v0.104.11** 讨论广场主页面排版重做
- **v0.104.12** 讨论广场主页面排版微调
- **v0.104.13** 帖子详情正文字号微调
- **v0.104.14** 我参与的与广场格式统一
- **v0.104.15** 底部手势条遮挡修复
- **v0.104.16** 桌面首页布局适配
- **v0.104.17** 首页读人物改为四行
- **v0.104.18** 首页刚好一屏
- **v0.104.19** 意见反馈与管理后台（活跃统计、口令保护、普通用户不可读）
- **v0.104.20** 我的页面改版（一屏主页面 + 设置 / 我的诗路二级页）
- **v0.104.21** 我的页面改版（未登录态设置页隐藏隐私入口）
- **v0.104.22** 我的页面改版（补消息铃铛图标、一屏压紧、纸色纹理统一、token 失效回落）
- **v0.104.23** 我的页面改版（修 button 行透明底，消息 / 夜间模式与其他行白卡一致）
- **v0.105.0** 回响 S2：待续的话题
- **v0.105.1** 回响：诗句显示完整
- **v0.105.2** 回响：修复辅线布局与点击
- **v0.105.3** 回响：修复待续点击失效
- **v0.105.4** 回响：修复诗句点击
- **v0.106.0** 讨论广场：待续话题归位
- **v0.106.1** 写作识别全局统一
- **v0.106.2** 作品编辑：按当前段落识别
- **v0.107.0** 待续话题去框化，恢复可用宽度
- **v0.107.1** 广场容器统一收窄
- **v0.107.2** 去掉待续话题展开态朱砂竖条
- **v0.107.3** 修诗句弹层按钮挤压
- **v0.108.0** 删除「我的诗路」模块
- **v0.108.1** 修树下接一句被多诗识别拦住
- **v0.109.0** 只留一套详情
- **v0.109.1** 只留一套详情 · 细节收尾
- **v0.110.0** 讨论页三栏：待续 / 最近 / 我的
- **v0.110.1** 讨论页三栏：待续 / 最近 / 我的
- **v0.110.2** 修复手动关联诗句输入框被键盘遮挡
- **v0.110.3** 修复手动关联诗句输入框被键盘遮挡
- **v0.110.4** 修复手动关联诗句输入框被键盘遮挡
- **v0.110.5** 修复手动关联诗句输入框被键盘遮挡
- **v0.110.6** 评论展示保留编辑格式
- **v0.111.0** 星标收藏与我的-收藏 tab
- **v0.112.0** 修复首页显示旧版页面
- **v0.112.1** 我的页一屏：收藏放在我参与的下面
- **v0.112.2** 我的页收藏直接做成作者/诗句/评论三个点击
- **v0.112.3** 修复我的页收藏首屏未加载
- **v0.112.4** 收藏回到我参与的下面，作者/诗句/评论三点击在收藏里
- **v0.112.5** 收藏收起为我的页一行，点进去看作者/诗句/评论
- **v0.112.6** 组诗分享只显示引用句所在的那一首
- **v0.112.7** 组诗分享只显示引用句所在的那一首
- **v0.113.0** 读人物新增「唐诗三百年」诗人时间线
- **v0.113.1** 唐诗三百年群组标签加分隔
### 历史阶段（v0.7.1 – v0.87.0）

页面原型与视觉重做 → 诗词库扩至 93.2 万首 / 992.7 万句与 FTS5 全文检索 → 一段话逐句关联全诗 → 朝代/作者/意象索引与内容线索 → 苏轼长文共建批注与年谱/小说收录 → 人物志前置与诗库两栏目重构 → 一首诗 = 一棵树（v0.87.0，详见下）。逐版记录见 `server/changelog_data.py` 与下方版本小节。

### v0.87.0（一首诗 = 一棵树 · 身份归一、同诗合并与高亮跟随，后端+前端+测试）

- **背景**：用户发现《和子由渑池怀旧》因选「人生到处知何似…」与「老僧已死成新塔…」两句而长出两棵树，讨论被隔开（线上当时 22 棵树 / 21 首诗，仅此 1 首重复）。根因是 `tree` 表以 `root_verse_id` 为身份、无诗级约束。
- **诗的归一身份**：`server/db.py` 新增 `poem_identity(conn, verse_id)` = 规范作者（复用 `AUTHOR_ALIAS_GROUPS`）+ `fold_key(诗文开头 14 字)`，与作者页/诗单/意象页口径一致，覆盖繁简双版本、整句版/半句版、带小序版；`tree.poem_key` 落列，公开树建 `UNIQUE` 部分索引 `idx_tree_public_poem_key`（私密树不参与）。
- **服务端**：`POST /api/v1/trees` 对已有公开树返回 200 复用（并发下唯一索引兜底回查）；`POST /api/v1/trees/{tree_id}/branches` 不再另起新树与挂接节点，改为在当前树内以所选句为锚点写一条接力，保留 `tree + node` 返回结构与 `client_token` 幂等；`init_schema` 启动幂等执行 `_migrate_tree_poem_identity`：先摘唯一索引→回填 `poem_key`→同诗公开树按最早创建者合并（节点 `tree_id`、`linked_tree_id`、`source_tree_id`、通知 `tree_id`、`theme_tree` 一并迁移，合并前清 `client_token` 冲突）→重建唯一索引。
- **前端**：`web/app.js` 树卡默认高亮最近一条接力锚点句（`drawTree`），点任意接力 `highlightRootPoemLine()` 切到该句；写作弹层与起树入口文案去「新树」（「已接到树上」「以此句入树」），保留 `/branches` 路由兼容。
- **测试与文档**：新增 `tests/test_one_poem_one_tree.py` 与 `test_web_one_poem_one_tree_v0870`，按新语义改写 `test_branches.py`、`test_readings.py`、`test_feed.py`、`test_discover.py`；`tests/conftest.py` 增 40 首低热度夹具诗、`helpers.create_tree` 自动按诗池分配，保持首棵仍是《静夜思》；.VERSION / 资源戳 / changelog_data / docs/API.md / HANDOFF 同步 0.87.0；全套 **265 passed / 9 skipped**。

### v0.86.0（小说目录排版修正 · 常驻目录跳转与阅读进度，前端+测试）

- **目录排版**：`web/novel_xinqiji/index.html` 媒体查询中原 `.toc ul` / `.cover h1` / `p` 等缺 `.novel-doc` 前缀，特异性低于桌面规则导致手机端仍双栏（章节名被挤断行）；全部补齐 `.novel-doc` 作用域、断点改 680px，手机单栏一行一章、行高 1.5、分隔细线、加大点按区；目录整体收紧，`.novel-doc` 加 `-webkit-text-size-adjust:100%` 防 WebView 字体放大。原文 40 章、2881 段一字未动。
- **目录跳转**：`renderNovel()` 增 `#novel-resume` 进度条与常驻「☰ 目录」浮钮；`initNovelPaging(myEpoch, slug)` 统一 `jumpToChapter()`：按 6 章一批并行补齐缺失章节再 `scrollIntoView` 直接定位（线上网关每请求固定往返，串行跳末章过慢），定位期间锁住进度写入避免途经章节覆盖目标章，顶部目录与浮层目录共用；`openNovelTocSheet()` 从原目录复制四卷 40 章，高亮当前章并自动滚到抽屉中部；滚动节流记当前章号到 `localStorage`（`shici.novel.xinqiji`），再次进入顶部给「上次读到第 N 章 · 继续读」一键直达，不自动跳过封面与目录。路由切换时 `novelCleanup` 移除滚动监听。
- **版本与测试**：VERSION / 资源戳 / changelog_data / docs/API.md / HANDOFF 同步 0.86.0；新增 `test_web_novel_toc_layout_and_jump_v0860`；全套 260 passed / 9 skipped。

### v0.85.0（辛弃疾长篇小说原样收录 · 按章分批加载，前端+测试）

- 内容：资料库《刀与词 · 稼轩自叙》（四卷 40 章、2881 段、约 19.9 万字，辛弃疾第一人称长篇小说）原样排版收录到 `web/novel_xinqiji/`：封面、题记、卷目、40 章目录与正文完整保留，剥离资料库阅读器控件。原 CSS 所有选择器限定 `.novel-doc`、变量改 `--nv-*`，不污染全站；目录锚点 `#chN` 改为 `data-goto`，不与 SPA `#/...` 路由冲突。
- 性能：`index.html` 仅 43KB（封面+目录+前 2 章，gzip 后约 18KB），`ch1.html`…`ch40.html` 各 16–24KB；`renderNovel()` 首屏只取 index，`initNovelPaging()` 滚动到底自动续读下一章、目录点选补齐到目标章再滚动定位；路由切换时断开 `IntersectionObserver`。全站其他页面零影响，不改数据库、API、检索索引。
- 接入：`NOVEL_SLUGS = { '辛弃疾': 'xinqiji' }` 与 `NOVEL_META`；人物志列表辛弃疾行多「小说」按钮，人物主页多小说卡，`personMaterialLinks()` 与作者页/年谱页互跳体系自动带上小说。
- 版本与测试：VERSION / 资源戳 / changelog_data / docs/API.md 同步 0.85.0；新增 `test_web_xinqiji_novel_v0850`（校验 40 章资源、2881 段、作用域 CSS、分页与互跳），全套 259 passed / 9 skipped。

### v0.84.0（长文 · 年谱 · 诗作三者互跳，前端+测试）

- 新增 `personMaterialLinks(author, profs, exclude)`：按 `/profiles` 与 `CHRONICLE_SLUGS` 生成「长文 / 年谱 / 诗作」链接，排除当前所在页，其他人物日后补资料自动长出入口。
- 作者页 `#/author/<人物>` 顶部窄条改为 `<div>`：左侧「人物志 · 某人 ›」回 `#/people`，右侧按已收录资料给「长文 ›」「年谱 ›」按钮；年谱页 `#/chronicle/<slug>` 按 slug 反查作者，底部补「读某长文」与「看某全部诗作」；长文页原有年谱卡与全部诗作按钮保留，三页均回 `#/people`，形成闭环。
- `.author-links` 样式与版本戳同步 0.84.0；新增 `test_web_material_cross_links_v0840`，全套 258 passed / 9 skipped。

### v0.83.0（年谱页顶部精简 · 只留大标题，前端+测试）

- `renderChronicle()` 的 `.chronicle-head` 删去「人物志 · 年谱」小标与「1036—1101 · 七卷逐年细目 · 原载「若夫水与月」」副标题，只留 `<h2>苏轼一生年谱长卷</h2>`；CSS 同步删 `.pf-kicker` / `p` 规则并收紧留白。`chronicle_sushi.html` 长卷原文一字未动。
- VERSION / 资源戳 / changelog_data / docs/API.md 同步 0.83.0，契约测试钉住顶部标题结构，全套 257 passed / 9 skipped。

### v0.82.0（人物志展示框整块可点 · 作者页入口破版修复，前端+测试）

- **灵感页展示框可点**：`peopleFeatureCard()` 把「人物志」标签 + 苏轼长文节选包进 `.pfeat-hit` 原生 `<a href="#/profile/苏轼">`，点卡片任意中间直达全篇；底部「读苏轼全篇 ›」与「全部人物志 ›」仍在链接外，两出口互不干扰。
- **作者页破版修复**：v0.81.0 把 `author-profile-entry` 从 `<article>` 改成 `<a>`，而 `.pf-entry` 没设 `display:block`，`<a>` 保持 inline 导致内边距与左边框渲染成残缺白块、正文右移。现给 `.pf-entry` 补 `display:block`，并把作者页入口收敛为一行窄条（`display:flex`，只留「人物志 · 标题」与「读这篇长文 →」），不再重复堆「苏轼」大标题与副标题。
- **版本与测试**：VERSION / index.html / app.js 资源戳 / 年谱资源戳 / changelog_data / docs/API.md 同步 0.82.0；新增 `test_web_people_feature_tap_and_author_entry_v0820`，全套 257 passed / 9 skipped。

### v0.81.0（人物志前置灵感页 · 一行一人直达资料，前端+测试）

- **灵感页常驻展示框**：`renderHome()` 共同顶部挂 `peopleFeatureCard()`，登录态「我的诗路」与未登录新用户「发现」都先看到人物志。展示文字 `PEOPLE_FEATURE_EXCERPT` 直接摘 `server/profiles_data.py` 苏轼长文「黄州」段原文（测试断言其为原文子串，不另写文案）；「读苏轼全篇 ›」→ `#/profile/苏轼`，「全部人物志 ›」→ `#/people`。样式 `.pfeat-*` 独立作用域，无新色系。
- **写引导移除、数字保留**：删 `.write-prompt`「此刻，你想说什么？」及 `[data-write-prompt]` 委托，改为展示框；`pathHero(written, poemsCount)`「N 句心事 · N 首诗词」成就条、我写过的 / 我遇到的诗 / 我的意象全部原样保留。底栏与正中凸起「写一句」完全不动，`openWriteSheet({ mode: 'free' })` 仍由底栏触发。
- **人物志列表紧凑化**：`renderPeople()` 不再有标题/副标题/整卡跳转，按 `PEOPLE_ROSTER`（苏轼、李白、杜甫、陶渊明、辛弃疾、白居易、王维、李清照、陆游、屈原、李商隐、杜牧）一行一人，左姓名朝代 + 已订阅小标 + 朱砂代表句，右按钮直达：`/profiles` 有记录才出「长文」（`#/profile/<author>`）、`CHRONICLE_SLUGS` 有映射才出「年谱」（`#/chronicle/<slug>`）、「诗作」（`#/author/<author>`）常驻；`/profiles` 新增人物不在 roster 时排在最前。整行不可点，按钮是原生 `<a href>`。
- **路径与导航收敛**：诗库页撤 `libSegbar()`，只做「订阅 · 打卡」；底栏高亮 `/people`、`/profile/`、`/chronicle/` 归「灵感」；长文页、年谱页返回统一 `#/people`；作者索引页 `author-profile-entry` 直达 `#/profile/<author>`；`#/people/<author>` 人物主页保留兼容旧链接。
- **样式与版本**：新增 `.pfeat-*`、`.prow-*`、`.prow-btn*`，删 `.write-prompt`、`.people-card`；VERSION / index.html / app.js 顶部 import / 年谱资源戳 / changelog_data / docs/API.md 同步 0.81.0；新增 `test_web_inspire_people_feature_v0810`、`test_web_people_compact_rows_v0810`，更新其余契约断言，全套 256 passed / 9 skipped。

### v0.80.0（诗库两栏目重构 · 订阅与打卡合一，人物志独立成页，前端+测试）

- **栏目结构**：底栏「诗库」进入 `#/library`，顶栏两栏目「订阅 · 打卡」与「人物志」（`libSegbar()`，全局委托切换路由）。
  - 「订阅 · 打卡」：订阅标签 chips + 订阅精选诗句 + 打卡挑战诗单进度同屏呈现，取消原「我的订阅 / 打卡挑战」二级切换；改动订阅后两处同时刷新，未登录时挑战区给登录卡。
  - 「人物志」：独立栏目页 `#/people`，列出已上架人物卡（面向所有读者，不依赖订阅，订阅者加「已订阅」小标）。
- **人物主页 `#/people/<author>`**（`renderPerson()`）：按人聚合资料卡，素材按需出现——有 `/profiles` 长文才给「长文」卡（`#/profile/<author>`）、有 `CHRONICLE_SLUGS` 年谱才给「年谱」卡（`#/chronicle/<slug>`）、「全部诗作」（`#/author/<author>`，带作品总数）始终有，另有诗单打卡卡；`PEOPLE_EXTRA_MATERIALS` 为自定义专题扩展位。后续加陶渊明/李白/杜甫/辛弃疾等，只需补 `/profiles`、年谱映射或扩展位，每人资料可不同，无需改布局。
- **入口与返回收敛**：长文页顶栏改「人物志 · 长文」，返回按钮 `data-back-to="#/people/<author>"`；年谱页顶栏改「人物志 · 年谱」，返回与底部按钮回 `#/people/苏轼`；作者索引页原「人物志长文入口卡」改为「进入人物志」指向 `#/people/<author>`，移除内联年谱小链；底栏与既有 `#/profile/`、`#/chronicle/`、`#/author/` 链接仍兼容。
- **样式与版本**：`.merge-block`、`.people-card`、`.pm-*` 全部收在独立作用域，字号接入 `--font-scale`；VERSION / index.html / app.js 顶部 import / 年谱资源戳 / changelog_data / docs/API.md 同步 0.80.0；新增 `tests/test_web.py::test_web_library_two_columns_and_people_v0800`，更新 `test_profiles.py` 与 v0.79.0 断言。

### v0.79.0（苏轼一生年谱长卷 · 原样排版独立收录，前端+测试）

- **来源**：公众号「若夫水与月」《苏轼一生年谱长卷增补版（1036—1101）》（2026-12-15，https://mp.weixin.qq.com/s/JrHj6M44U8bVW1oxGduJNQ）。
- **落点**：`web/chronicle_sushi.html`（82KB，原 `#js_content` 全部内联样式保留）+ `web/chronicle_sushi_cover.jpg`（封面海报本地化）。新增独立路由 `#/chronicle/sushi`；入口两处：苏轼人物志长文页底部 `.pf-read` 的年谱入口卡、作者索引页 `author-profile-entry` 内的小链接。底部导航、搜索与现有长文批注/诗句链接一律不动。
- **不冲突设计**：年谱页 `renderChronicle()` 不挂 `bindProfileSelection`，样式全收在 `.chronicle-*` 内；简繁切换不会改写年谱原文；返回沿用全局 `[data-back]` → `goBack()`。
- **删改边界**：仅剔除原文「点击本文下方蓝色字体『阅读原文』…PDF」与末尾「关于本号 / 在看 / 关注」公众号运营段落；年谱正文、七卷、逐年细目、六处 `#FAF6F0` 底色高亮、征引书目一字未改，文末标注「原载：若夫水与月」。
- **测试**：`tests/test_web.py::test_web_sushi_chronicle_embedded_v0790` 校验静态资源、封面、路由、入口、样式作用域与正文完整性；全量通过。

### v0.78.1（打卡挑战不再转圈 · 诗单缓存按定义签名失效，后端+测试）

- **问题**：进「打卡挑战」一直转「整理你的打卡进度…」。线上日志显示 `GET /api/v1/collections` 耗时 7s，冷启动复现 5.57s。根因是 `load_collections()` 用 `poetry.db` 的 mtime 作缓存失效依据，而用户发树/写评论等业务写入都会更新 mtime，导致每次写入后首次进挑战都要重跑 6 个预置诗单共 247 个锚点解析。
- **改法**（`server/collections.py`、`server/main.py`）：
  - 缓存键改为诗单定义签名 `sig`（sha256 of `collections_data.json` + `FEATURED_AUTHORS`），不再看 db mtime；日后重建诗词库时删 `<db>.collections.json` 即可强制刷新。
  - `_author_variants()` 缓存 OpenCC 实例（构造约 40ms/次），冷启动解析 5.57s → 2.22s，缓存命中 0.03~0.04s。
  - `lifespan` 启动后台线程预热预置诗单缓存，服务重启后首次进入也不会转圈。
- **核对**：新旧缓存逐条比对 6 份诗单成员完全一致（tang300 85 / song300 37 / yuan300 7 / primary 25 / middle 22 / high 19）；新增 `tests/test_collections.py::test_collection_cache_survives_db_mtime_change`；全量 253 passed / 9 skipped，版本资源 `?v=0.78.1` 同步。

### v0.78.0（检索页去掉意念相合 · 搜索只出检索结果，前端+测试）

- **问题**：搜「杜甫」时底部「意念相合 · 由你的想法联想到」固定出现「举杯邀明月」「明月几时有」。根因是搜索页每次都并行把搜索词当「一段想法」发 `/verses/associate`；`detect_imagery("杜甫")` 命中 0 个意象，落到 `associate_text()` 兜底分支，按 `DEFAULT_POETS[:3]`（李白、苏轼、杜甫）取 `_author_verse()` 第一锚点，恰好固定是这两句月亮诗。任何未命中意象词典的搜索词都会出现同样两句。
- **改法**（`web/app.js`）：`searchLayout()` 删「意念相合」标题与 `#assoc-body`，`doSearch()` 删 `assocPromise` 与联想结果渲染、空态文案改「换个关键词再试试。」；写作弹层 `openWriteSheet` 的联想挂诗与后端 `/verses/associate` 接口保持不变。
- **测试**：`tests/test_web.py` 更新静态契约断言（搜索页无「意念相合」/`assoc-body`、`doSearch` 不发 `/verses/associate`），版本资源 `?v=0.78.0` 同步。

### v0.77.1（检索结果去重复 · 同一首诗只留一条，后端+测试）

- **问题**：搜「杜甫」时同一句连着出现两次（如「国破山河在，城春草木深。」出现两遍，标题《春望》/《春望》）。根因是库内同一作品并存 UUID 整句版与短 id 半句版两条不同 `poem_id` 记录，作者页已由 `_dedupe_first_rows` 合并，而 `search()` 此前只按 `verse_id` 去重。
- **改法**（`scripts/poetry_search.py`）：排序后、截断 `limit` 前按「同作者（规范别名归一）+ 所属作品首句 `fold_key` 互为前缀」折叠，保留 `_rank` 最靠前（最完整、最干净）的一条；非首句命中通过 `_first_verse()` 解析作品首句，按 `poem_id` 缓存避免重复查询。
- **线上实测**：搜「杜甫」limit=20/50 均为 20/50 条不同作品、0 重复；李白/苏轼/「明月」等同样去重，耗时 0.2–0.8s；不同作者同名诗、借用名篇首句的集句不误合。
- **测试**：新增 `tests/test_index.py::test_search_dedupes_whole_and_half_line_versions`，全量 252 passed / 9 skipped，版本资源 `?v=0.77.1` 同步。

### v0.77.0（作者页名篇优先 · 改用全网公认代表作榜单，后端+测试）

- **问题**：用户反馈杜甫作者页开头是《村雨》《放船》《历历》《宿昔》等没听过的冷门诗。根因是库内 `fame` 全 0，旧 `_is_famous()` 拿 46 条简体手写种子配 `normalize()`（只去标点、**不转繁简**），而库里唐诗首句存繁体，导致白名单几乎全军覆没，全部落到「标题短、句式齐整」的规整度启发式。
- **改法**（`scripts/poetry_search.py`）：以全网公开公认名录（小学必背 70 首、初高中必背篇目、唐诗三百首/宋词三百首、古诗文网与各大家公开代表作）为依据，建 `_FAMOUS_BY_AUTHOR`（89 位作者、432 条有序首句，按作者内知名度先后排列；首句写法已对照线上库刻本异文核对，避免繁简/异体字漏配与同名冷门诗误中）。
  - `_famous_rank(first, author)`：`fold_key` 繁转简后按种子长度降序试前缀，并校验作者别名组，避免集句/和诗借用「国破山河在」「床前明月光」被误提权。
  - `_fame_key` 第一键由 0/1 改为知名度顺位（未入榜 = 10000）；作者页/朝代精选按顺位排，检索 `_rank` 仍保持「名篇档 > 匹配精度 > 顺位 > 规整度」。
  - `_dedupe_first_rows` 分桶由首句前 4 字改为前 2 字，修掉「江南好」短半句/完整句繁简双版本重复。
  - 扁平 `_FAMOUS_FIRSTLINES` 由榜单派生，检索补召回与朝代精选共用，不另维护第二份种子。
- **线上实测**（真实 93 万首库）：杜甫前 8 首《春望》《望岳》《登高》《春夜喜雨》《茅屋为秋风所破歌》《绝句》《闻官军收河南河北》《蜀相》；李白《静夜思》《将进酒》《望庐山瀑布》…；苏轼《水调歌头》《念奴娇》《定风波》…；唐宋朝代精选也回到公认名篇。作者页首次 0.25–0.65s（进程缓存后毫秒级），朝代精选 0.3–0.45s。
- **测试**：新增 `tests/test_index.py` 2 例（繁简归一+作者校验、榜单覆盖与组内顺序），本地 251 passed / 9 skipped（1 例需真实诗词库），版本资源 `?v=0.77.0` 同步。

### v0.76.1（手机端长文长按写想法 · 绕开浏览器原生选词菜单，前端+测试）

- **问题**：苏轼长文页手机端长按正文时，浏览器原生弹出「全选/复制/问问AI/分享」菜单并产生蓝色选区，盖住自建的「✎ 写想法」浮钮，写字被打断。
- **修法**（`web/app.js` `bindProfileSelection` + `web/styles.css`）：手机端 `@media (hover: none) and (pointer: coarse)` 对 `.pf-p[data-pf-block]` 关 `user-select` 与 `-webkit-touch-callout`，长按 480ms 由自建手势接管；用 `caretRangeFromPoint` 定位触点字符、按语义句（。！？；，超长退逗号分句 ≤80 字）切出完整句，临时包 `.pf-hold-hl` 高亮并浮出「✎ 写想法」，取消时原样展开 span 不留 DOM 痕迹；拦 `contextmenu`、滚动 >10px 取消长按、抑制长按后的误触 click；点浮钮时的 `touchstart`/`mouseup` 不再清掉 draft。**锚点格式不变**（`block_key + start/end + quote`），后端与既有批注零改动。
- **桌面端**鼠标划选 2–80 字浮钮逻辑原样保留。
- **验证**：移动端模拟浏览器实测长按 → 浮钮 → 引句弹层全链路通过（引句准确、原生选区为空、contextmenu 被拦、滑动取消长按、控制台 0 错误）；桌面划选回归通过；版本资源 `?v=0.76.1` 同步。

### v0.76.0（上云前置 · 登录令牌改 HMAC 签名，后端+测试）

**为什么要改**：`dev_<user_id>` 等于「知道 id 就能冒充」，只因现在有分享码网关兜着才没出事；一旦上云暴露公网，任何人都能伪造任意用户。这是上云第一优先级。

- `server/auth.py` 重写：令牌 `s1.<user_id>.<sig>`，`sig = HMAC-SHA256(secret, "s1.<user_id>")[:32]`，`hmac.compare_digest` 校验；`parse_token()` 校验失败返回 None → `resolve_token()` 抛 401。
- 密钥解析：`SHICI_TOKEN_SECRET` env → `SHICI_TOKEN_SECRET_FILE` env → `<SHICI_DB 同目录>/token_secret`（O_EXCL 首启生成 32 字节 hex，0600，**必须随 data/ 一起备份，不进 git**）。进程内按路径缓存。
- `_extract_token()`：Authorization / query / cookie 三来源，命中任一为本应用格式即用（网关覆盖 Authorization 头时仍可回退）；`dev_` 前缀**仅 `DEV_AUTH=1` 时**接受，生产关闭后与任意网关头一样按匿名处理。
- `server/main.py`：`_token_for()` 改调 `make_token()`，`/auth/login` 也走 `_token_for`。前端零改动（原样回传 token）。
- **上云部署要求：不要设 `DEV_AUTH=1`**。前端只用手机号注册/密码登录，不依赖开发态 `/auth/login`（已核对：`web/app.js` 仅调 `/auth/register`、`/auth/login/password`、`/auth/bind`）。
- 测试：`tests/test_token_sign.py` 5 例；全套 **259 例**通过。
- 现托管兼容：线上仍 `DEV_AUTH=1`，老用户手里的 `dev_` 令牌继续有效不掉线。

### v0.75.0（弱网首屏提速 · 压缩 + 强缓存 + 首屏并行，后端+前端+测试）

v0.74.0 后本地接口已到毫秒级，但线上仍普遍 0.1–0.5s。逐段排查（DNS/连接/TLS/TTFB、HTTP/1.1 与 HTTP/2、静态与接口分别计时）确认：

- **网关/隧道固定往返约 240ms/请求**：本地 `/health` 2ms，经网关 `/api/v1/health` 最低 241ms、首次建连约 400ms；可复用连接后仍每请求 240–390ms，与响应体无关。这部分无法在应用侧消除，只能减少请求次数与字节数。
- **首屏真正的浪费**：`app.js` 166KB + `styles.css` 63KB + `t2s.js` 54KB 等约 287KB **未压缩**且被 `no-store` 强制每次重下；启动还拉完整 `/changelog` 56KB；模块依赖 `app.js → t2s.js` 串行两波；搜索页等检索返回后才发联想请求。

本版改动：

- **全站 gzip**（`GZipMiddleware`，≥1KB，level 5）：app.js 166→49KB、styles 63→14KB、t2s 54→20KB、`/changelog` 56→23KB、`/discover/feed` 30→11KB。
- **静态缓存分层**（`static_cache_policy`）：URL 带 `?v=<当前 VERSION>` 的 js/css → `public, max-age=31536000, immutable`；入口 HTML、manifest、sw.js、图标、无版本/旧版本号 → `no-cache, must-revalidate`（保留 v0.37.2 的防旧版保证，etag 可 304）。本地实测二次打开到服务的只有 `/app/`（304）与业务接口。
- **入口并行**：`index.html` 加 `modulepreload` 预取 t2s/variants/pwa，`app.js` 的 import 路径带 `?v=`（与预加载同 URL、也命中强缓存）。**发版时需同步更新 `web/index.html` 与 `web/app.js` 顶部 3 个 import 的版本号**，测试 `test_module_preload_and_versioned_imports` 会校验。
- **启动检查更新轻量化**：新增 `GET /api/v1/changelog/latest`（只回最新一版、前 3 条变更，592B，no-store），`promptNewVersionOnLaunch` 改用它；完整 `/changelog` 仅版本记录页与「检查更新」卡片使用。
- **搜索少等一次往返**：`doSearch` 中 `/verses/search` 与 `/verses/associate` 同时发出，结果到达顺序不变但总耗时从两次往返降到一次。
- **顺带修复旧 bug**：`renderLibrary` 初态原直接置 `mode='search'`，`doSearch` 因此跳过 `searchLayout()`，带查询词从首页/直链/刷新进诗库时找不到 `#lib-body` 静默返回、页面停在上一个视图；改为初态 `feed/mine`，统一由 `doSearch` 切 search 并铺布局（已浏览器验证首页搜索→结果→清空回订阅流正常）。
- **目录类 GET 会话记忆**：`api()` 对 `/authors|/dynasties|/imagery|/clues` 与 `/profiles` 列表做 2 分钟内存缓存（≤40 条），返回作者/朝代等页面 0 往返；长文详情（含批注）、个人数据、版本记录、健康检查不缓存。
- **测试**：新增 6 例（强缓存分层、gzip 压缩、modulepreload+版本化 import、`/changelog/latest`、启动/搜索延迟守卫、直链搜索渲染），全套 **254 例**通过；真实浏览器实测本地首屏 0 控制台错误、二次加载静态资源不再请求服务、作者页回访无请求。

### v0.74.0（搜索性能专项整改 · 全链路去全表扫描，后端+数据+测试）

用户反馈搜索非常慢，要求全盘检查、彻底解决。实测生产库（4.9G，93.2 万首 / 992 万句）逐条 SQL 计时定位 4 个全表扫描热点并重写：

- **诗名/作者**：原 `title_simple LIKE '%q%' OR author_simple LIKE '%q%'` 扫 93 万行 poem（0.2s/次）。新增 `idx_poem_title_simple` / `idx_poem_author_simple` / `idx_poem_dynasty`；精确+前缀走索引（1.5ms），≥3 字子串交给 FTS5 trigram，朝代用缓存小集合 + 索引；精确作者名补名篇走覆盖索引。
- **短查询 FTS**：q<3 字时原在 93 万行 FTS 虚表 `dynasty LIKE '%q%'` 全表扫（0.25s/次），现直接跳过 FTS，朝代由 `_dynasty_names()` 小集合命中（`_dynasty_poem_rows`）。
- **异文近似**：原逐位通配 `LIKE '%xx_x%'` 扫 992 万行（1.1s/轮）。改 `_add_variant_fts`：把 q 切重叠三元组 `MATCH ... OR ... ORDER BY rank` 召回候选诗，再在诗内找等长且仅差一字的句子（25–80ms）；无 FTS 的小库仍走旧回退。
- **suggest / top_verses**：原全表扫 verse 再按 fame 排序（1.5s / 1.1s，fame 全 0 结果随机）。新增 `scripts/build_search_aux.py` 构建「名家推荐句池」`verse_pick`（名家诗前两行 147 256 行 + fame 索引 + normalized_simple 索引），suggest 20ms、top_verses 毫秒级；意象联想 `associate` 也优先走句池（边塞等冷门意象 400ms → 44ms）。
- **作者页 / 朝代页**：作者映射改从 poem 表取作者（0.68s → 0.05s）+ 落盘缓存 `data/poetry.db.authors.json`（冷启动 30ms）+ 行级 64MB 页缓存与 256MB mmap；作者页结果进程内缓存（首次 ~250ms，重复 5ms）。朝代页不再取 30 万行首句排序，改「教材名句种子前缀（走 normalized_simple 索引）→ 不足补 poem 表 600 行」，宋 4.8s → 200ms 内（重复 5ms）。
- **测试**：`test_fts_uses_match_for_speed` 升级为全套性能不变量（FTS 无 LIKE、诗名作者无前导通配、异文走 MATCH、suggest/top 走 `_pick_table`），新增 `test_variant_search_via_trigram`、`test_suggest_and_top_use_pick_pool`，全套 248 例通过。
- **实测**（本地 uvicorn + 生产库 HTTP）：`/verses/search` 6–72ms（原 300–1450ms），`/trees/suggestions` 37ms（原 1540ms），`/dynasties/宋` 196ms（原 4.8s），`/authors/苏轼` 首次 ~250ms/再次 5ms（原 0.85s），`/clues/imagery/边塞` 44ms（原 400ms）。`data/poetry.db` 已执行 `build_search_aux.py`（ poems 932029 / verses 9928214）。

### v0.73.1（稳定性与效率审计 · 批注边界修复 + 测试提速，后端+前端+测试）

用户要求深度检查稳定性/健壮性/冗余/阻塞/bug，并提高开发效率。逐层审计后修掉 4 处确认 bug、合并 3 处重复实现、消掉 2 个效率瓶颈。

- **确认 bug**：① `_resolve_anchor` 去标点兜底原返回整段 `(0, len, display)`，改为把去标点下标映射回原文真实区间（引号/标点差异也锚在原句）；② `DELETE /profiles/{author}/notes/{note_id}` 原只校验登录不校验 URL 作者，现在先取该人物长文并把 `profile_id` 传进 `delete_note`，换作者路径 404；③ 批注片段内含人名时点击先跳作者页又冒泡开批注面板（`viewEl.onclick` 缺 return）；④ 已有上标的段落再划选时 `pre.toString()` 把上标数字算进偏移，改为 cloneContents 后剔除 `.pf-annot-n` 再计长度与 quote。
- **冗余合并**：trees/readings/profile_notes 三处 `verse_links` 解析合并为 `db.parse_verse_links`；profiles 与 profile_notes 两份去标点正则合并为 `strip_punct`；`load_profile` 与 `block_map` 两处 `block_key` 拼接合并为 `block_key_for`；删 `profiles.py` 未用 import 与 `discover.py` 未用 `sqlite3`。
- **性能/效率**：`init_schema` 的整个建表脚本包进一个事务（逐条 DDL 各自 fsync 0.24s → 0.02s），全套测试 78s → 43s；`load_profile` 的 `reading_counts` 由每张引诗卡各扫一次 `node/profile_note` 改为 `readings.reading_counts()` 一次批量统计；`validate_profiles` 的诗全文按 poem_id 缓存；`poetry_search._AUTHOR_MAP_CACHE` 键改为 `(db_path, mtime_ns, size)` 且超过 8 个清理，库重建后别名映射不再陈旧。
- **健壮性**：`poem_readings` 的 total/participants 在 `limit` 截断前统计（此前 limit 会拉低计数）；`profile_note` 增 `anchor_key` 列+索引（`init_schema` 迁移回填），详情按索引直查、未回填旧行兜底扫描并回填；`profile_note_readings` 接收已查好的 `vids` 不再重复查 verse；未预期 500 经 `logging.exception` 记路径与堆栈。
- **测试**：新增 `test_punct_tolerant_anchor_maps_to_real_range`、`test_note_persists_anchor_key_and_scoped_delete`、`test_readings_limit_keeps_true_totals`、`test_reading_counts_batched_matches_readings` 与前端契约断言，全套 246 例通过；真实库已执行幂等迁移；浏览器实测上标后划选偏移正确、批注内人名点击不再弹批注面板、控制台 0 错误。

### v0.73.0（苏轼长文共建批注 · 选中任意一句写下想法，后端+前端+数据+测试）

用户提出「用户想共建，不断加入自己的评论和想法」，先出界面形态与分层架构图确认，再按「划选批注层」落地，多轮按反馈收敛视觉（去底色/粗线/常驻按钮、段中就地标记、极小上标）。

- **分层**：策展正文 `profiles_data.py` 锁定只读、`validate_profiles` 逐句校验不受影响；读者想法只追加进新表 `profile_note`，绝不覆盖正文。
- **锚点**：`block_key`（intro:i / s{si}:b{bi} / outro:i）+ 段内显示偏移 + 选中原文 quote；`_resolve_anchor` 以 quote 重新定位兜底，正文微调锚不丢，伪造原文直接拒。
- **后端**（`server/profile_notes.py` + `server/main.py` 4 接口）：`GET /profiles/{author}/notes` 锚点汇总、`GET .../notes/{anchor_key}` 某句想法、`POST .../notes` 追加（需登录、detect 挂诗）、`DELETE .../notes/{note_id}` 作者自删；`load_profile` 附 `note_anchors`、`sections` 段落附 `block_key`。
- **共读打通**：`poem_readings` 汇入批注中 detect 命中的想法（标 `source='profile'`），前端共读弹层显示「来自长文的一句」而非「看整棵树」。
- **前端**（`web/app.js`、`web/styles.css`）：`renderAnnotatedProse` 按锚点切段，被批注句就地加 `1px dotted rgba(168,80,58,.38)` 极淡虚线 + 9px 极小上标数字；`bindProfileSelection` 全局单例监听划选，浮出「✎ 写想法」按钮（滚动时按选区重定位不被惯性滚掉）；`openProfileNoteSheet` 引原句、看/写/删想法，删空即关闭。
- **测试**：新增 `tests/test_profile_notes.py` 6 例，覆盖段落映射、quote 重定位、追加/识别挂链/汇总/权限/删除、共读池汇入、前端契约。全套 242 例通过；移动端浏览器实测划选→写→就地标记→点开→删除全流程，控制台 0 错误；VERSION/changelog/API 文档/HANDOFF/资源戳同步 0.73.0。

### v0.72.6（苏轼长文关键年份补岁数 · 读得出年龄的推进，数据+测试）

用户要求「在年份背后适当加上苏轼的岁数，不用全部地方加，让读者更易感知他的年龄」。

- **口径**：虚岁 = 年份 − 1035（景祐三年生、建中靖国元年卒「年六十六」），与原文已有的「时年四十」（1075）、「年六十六」（1101）完全自洽。
- **数据**（`server/profiles_data.py`）：只在四个转折处补刻度——嘉祐二年（1057）「二十二岁」（原「二十出头」）、元丰二年（1079）「四十四岁」乌台诗案、元丰八年（1085）「五十岁」还朝、绍圣元年（1094）「五十九岁」贬惠州；连同原有两处形成 22 / 40 / 44 / 50 / 59 / 66 的年龄锚点，不铺满全文。
- **测试**：`test_profiles.py` 新增 `test_age_marks_match_year`，正则扫「（年份），XX岁的[[苏轼]]」核对虚岁公式，并钉住「五十岁」「时年四十」「年六十六」锚点。全套 236 例通过；VERSION/changelog/API 文档/HANDOFF 同步 0.72.6。

### v0.72.5（苏轼长文补《刑赏忠厚之至论》 · 嘉祐二年策论可点开读全文，数据+测试）

用户指出「论刑赏忠厚的策论太出名了，链接加上吧，文章加上」。

- **语料/数据**：`scripts/classics_data.py` 新增《刑赏忠厚之至论》（宋·苏轼，体裁「论」），`scripts/import_classics.py` 幂等导入真实库得 107 句、`poem_id=wen_daf62755ede1b75c`，精选古文 16→17 篇；「赏疑从与」「罪疑惟轻，功疑惟重」等名句可被 detect 命中并溯源全文、弹层显示体裁「论」。
- **长文**（`server/profiles_data.py`）：嘉祐二年一节「一篇论刑赏忠厚的策论」改为 `[[v:wen_1c1381e518c981b6|《刑赏忠厚之至论》]]`，点开即读策论全文；`validate_profiles` 原已覆盖内联链接溯源，校验通过。
- **测试**：`test_classics.py` 目标篇目加入该策论、新增 `test_detect_celun_famous_lines`；`test_profiles.py` 钉住该内联链接与 verse 溯源。全套 235 例通过；VERSION/changelog/API 文档/HANDOFF 同步 0.72.5。

### v0.72.4（引诗卡收敛 · 一首只给连贯的一段，后端+数据）

用户指出一张卡里一首诗被拆成几段、中间跳句留白（《定风波》11 句摘 4 句、《狱中寄子由》混入其二），「不止两段，难怪读的怪」；明确不要全文，只要最经典的一句或连贯的一两句。

- **数据**（`server/profiles_data.py`）：9 张卡全部收敛为 `lines` 恰 1 条——各留最经典的一句或相连的一两句；《狱中寄子由》改《狱中寄子由·其一》只留「与君世世为兄弟，更结来生未了因」；《定风波》留「竹杖芒鞋轻胜马。谁怕。一蓑烟雨任平生。」（库内原文连排，不再改标点）。
- **校验**（`server/profiles.py`）：引诗块须 `lines` 恰 1 条，配合原有「text 去标点须在全诗连续找到」，从结构上杜绝跳句拆段；新增 `test_quote_card_is_one_contiguous_passage`。
- 全套 234 例测试通过；`/changelog` 新增 0.72.4 条目。

### v0.72.3（苏轼长文配色折中 · 标题与诗词卡回朱砂，前端）

用户反馈 v0.72.2「又太素」。折中：`web/styles.css` 把主标题 `.pf-title`、章节标题 `.pf-h` 恢复朱砂（章节标题带 3px 朱砂左竖线），引诗卡 `.pf-quote` 改淡朱砂底 `rgba(168,80,58,.045)` + 3px 朱砂左竖线 + 细边框，出处 `.pf-src` 回朱砂；正文 `.pf-person`/`.pf-vlink` 仍墨色同色、无虚线，`.pf-page .poem-look::after` 仍关闭。链接功能与校验不变。<br>

### v0.72.2（长文降噪补完 · 去掉诗句下方虚线，前端）

`.pf-page .poem-look::after{display:none}` 关掉全局虚线角标，引用块诗句、出处与正文内联链接下方不再有虚线；站内其他页面提示不变。<br>

### v0.72.1（苏轼长文视觉降噪 · 链接回归正文墨色，前端+内容）

用户反馈「不像文章，阅读起来好花」：v0.72.0 为满足「凡提及皆带链接」，把 59 处人名、24 处诗句做成朱砂虚线，加朱砂章标题与引文竖线，整页红虚线密布、正文被切碎。

- **视觉降噪**（`web/styles.css`）：`.pf-person`/`.pf-vlink` 改 `color:inherit`、去虚线无下划线，`:active` 才显朱砂；人名保留 `nowrap`，长诗句链接允许自然换行；`.pf-src` 改淡灰无下划线；`.pf-h` 去朱砂与竖线改深墨小标题；`.pf-quote` 左竖线改淡灰 `--line`；页头分隔改实线。链接功能与 `validate_profiles` 校验零改动。
- **内容**（`server/profiles_data.py`）：删开头「以下按年月记他经历的事，以及当时写下的句子」的编按句。
- 全套 233 例测试通过；`/changelog` 新增 0.72.1 条目。

### v0.72.0（苏轼长文三改 · 凡提及皆带链接、补叙事、去注释与评价，后端+前端+数据）

用户指出：程颢、张载没链接，苏辙只第一次有；卡片注释与上下文重复；从二十出头直接跳到年近四十太跳跃；「十年生死两茫茫」没有链接或卡片；大标题与章节标题带太多评价。

- **凡提及皆带链接**：`PROFILE_PEOPLE` 列出文中涉及且库内有作者页的 15 位人名，正文每次出现都写 `[[人名]]`；新增 `[[v:verse_id|显示文本]]` 内联标记，诗名/诗句点开全诗并高亮；卡片出处 `.pf-src` 也可点。`validate_profiles` 新增链接完整性校验：剥掉标记后的裸文本不得残留 `PROFILE_PEOPLE` 人名或《篇名》/「诗句」，内联 verse_id 与诗句须可溯源。
- **去注释**：全部引诗块删 `note`；前端不再渲染 `.pf-note`；`QUOTE_VARIANT_NOTES` 改为「引到异文句直接报错」，不再靠 note 豁免。
- **补叙事**：7 章按年月推进，补凤翔三年、王弗与苏洵病逝、扶丧守制、还朝、杭州通判、密州捕蝗等二十年经历；补《江城子·乙卯正月二十日夜记梦》「十年生死两茫茫」引诗块。
- **去评价**：主标题改「苏轼」，副标题「从眉山到儋州 · 1037—1101」，七章标题改中性纪年地名式；结构测试加断言防止评价性标题回流。
- 全套 233 例测试通过；`/changelog` 新增 0.72.0 条目。

### v0.71.1（苏轼长文自查修订 · 注去重复、两处时序回正，内容）

v0.71.0 上线后按「改完再深度检查」复核，再修一轮：

- **注去重复**（`server/profiles_data.py`）：删去与正文重复的引诗注引文（《水调歌头》小序、《定风波》小序、《纵笔》章惇语等），注 579→469 字；注只留年月/地点/史实。
- **时序回正**：去掉「苏辙收到诗后才上《为兄轼下狱上书》」的先后暗示；苏辙《水调歌头·徐州中秋》改为徐州中秋同聚时作（八月十六离开徐州）；正文补「惠州帮人修桥、写《食荔支二首》」；「雨具已先被人带走」「开荒种地」等措辞回正。
- 复核：6 章、10 块、20 句、正文 2628 字、注 469 字（单条 ≤82 字）；`validate_profiles` 0 问题；全套 232 例测试通过。

### v0.71.0（苏轼长文二次整改 · 归正事实、还给文章、拆掉命题，后端+前端+数据）

用户要求按上一轮批判的六条方案整改，并要求改后自查。本轮把「表面整改」推进到结构层。

- **事实归正**（`server/profiles_data.py`、`data/poetry.db`）：神宗崩年改回元丰八年（1085），补全元丰八年五月知登州五日召回、元祐元年三月中书舍人/九月翰林；「改贬汝州」改「量移汝州」；兄弟未见年数按熙宁四年（1071）陈州一别核为「五年多」；删《卜算子》注「借得生硬、一般不作正文」等主观断语。《狱中寄子由》改用通行本「与君世世为兄弟，更结来生未了因」「魂飞汤火命如鸡」并注异文；库内三处苏轼狱中诗的 6 个 verse 行、poem.paragraphs、poem_fts 同步归正（备份于 artifact 目录）。
- **还给文章**：引诗块 16→10、引句 31→20；正文 1361→2628 字，注 1252→469 字，单条注 ≤90 字、只写硬信息。删「顺着读」31 句二次罗列。
- **拆掉命题**：标题改「他怕过，也嘴硬过」，副标题改「读苏轼 · 从眉山到儋州」；删开头/结尾的主题宣告；补入出狱复用前韵二首（「却对酒杯疑是梦，试拈诗笔已如神」「此灾何必深追咎，窃禄从来岂有因」）、苏辙上《为兄轼下狱上书》纳官赎罪、元祐免役法之争、儋州「食无肉，病无药……」等材料。
- **校验再升级**（`server/profiles.py`）：`validate_profiles` 在 focus 比对之外，新增整句 `text` 去标点后须在同一首诗全部 verse 原文中连续找到，拦住 focus 之外偷换的异文；新增测试 `test_quote_text_must_match_poem`、结构约束测试 `test_profile_shape_is_article_not_card_wall`（块数 ≤10、正文 ≥2000 字、注短于正文、单注 ≤90 字）。
- **入口补全**（`web/app.js`、`web/styles.css`）：苏轼作者页顶部挂人物志入口卡；长文页头作者名下的双出口为「看苏轼全部诗作」+「进入苏轼诗单 · 接着打卡」。
- 全套 232 例测试通过；`/changelog` 新增 0.71.0 条目。

### v0.70.1（清掉库里重复的异文版《卜算子》，数据修复）

承接 v0.70.0 整改第一步「先清脓」：库里原同时存着苏轼《卜算子》两条——通行本（分句、末句「寂寞沙洲冷」）与合句异文版（末句「枫落吴江冷」，poem `ef1396564faf800a`）。校验与文章已改对，但脏条目还在库里，搜索仍会把它当正文列出来。

- **数据**：移除异文版整条（poem 1 条 + verse 4 条 + `poem_fts` 索引 1 条），无节点/树引用；苏轼《卜算子》只留通行本 `eb25ffc73c91c258`。
- **校验映射保留**：`QUOTE_VARIANT_NOTES` 仍记着「枫落吴江冷」句（id `5e1cff649b5bdc39`）——万一从外部诗源重建诗库、异文句回流，`validate_profiles` 会立刻拦截并要求 note 注明「异文」。
- **测试**：`test_variant_quote_requires_note` 改用临时探针库构造该异文句，不再依赖 5GB 真实库；断言不变（未注明即报问题，注明即通过）。
- 全套 230 例测试通过；`/changelog` 新增 0.70.1 条目。

### v0.70.0（苏轼长文推倒重写 · 先有狼狈，才有旷达，后端+前端）

用户要求按「先清脏数据/校验 → 推翻重写正文 → 重排呈现 → 翻入口」的方向整改（前一轮对旧版长文作了犀利批判）。

- **内容推翻重写**（`server/profiles_data.py`）：改「名句清单倒推生平」为「处境与矛盾 → 真实反应 → 诗句作证」；6 章（眉山少年 / 密州 / 乌台诗案 / 黄州 / 惠州儋州 / 金山寺）、正文+注约 2650 字、16 张引诗卡 31 句；补入课本外篇目《狱中寄子由》二首、《寒食雨》《纵笔》《六月二十日夜渡海》等，先写他怕与穷、再写旷达；每张卡 note 改为硬信息（年月/地点/处境/史实），删掉「豪气干云」式空话；纠正史实（梅尧臣是阅卷官非同年、题西林壁作于元丰七年过庐山、自题金山画像题于镇江金山寺、和子由诗为「重过渑池」、水调歌头为熙宁九年等）。
- **校验升级**（`server/profiles.py`）：`validate_profiles(conn, profiles=None)` 新增 `QUOTE_VARIANT_NOTES`（已知异文句清单）与 note 非空校验——引到异文句（如「枫落吴江冷」）而 note 未写明「异文」即报错；文档写明边界：只保证「与库一致」，不保证「库即定本」。文章改用通行定本「寂寞沙洲冷」，并在 note 里注明异文。
- **呈现改造**（`web/app.js`、`web/styles.css`）：引诗从卡片改回引用块（左竖线、无阴影圆角），共读从大按钮收成 meta 行小角标（出处 + 共读计数）；保留点句看全诗、共读弹层、篇末顺着读与诗单入口。
- **入口改造**：`#profile-entry` 从「我的订阅」分段中独立出来，两个分段都可见，改为「人物志」入口且不再按订阅过滤；订阅者仅在卡上加「已订阅」小标。
- 全套 230 例测试通过（新增 `test_variant_quote_requires_note`；更新 `test_profiles` 人名集合与前端契约断言）。

### v0.69.0（人物长文开启共读 · 一首词聚起大家的解读，后端+前端）

用户确认「全部按你的建议来」：以「每首词接出共读」为主、正文保持策展。

- **后端**（`server/readings.py`、`server/main.py`、`server/profiles.py`）：新增只读 `GET /api/v1/readings?poem_id=`，按 `poem_id` 聚合所有公共树（`visibility='public'`）中 `status='visible'` 的节点，关联判定为「anchor 属于该诗 / 树根属于该诗 / verse_links 含该诗 verse_id」，返回 `{poem_id,total,participants,items[]}`（含 author、content、anchor、tree_id、created_at）；`load_profile` 给每张引诗卡补 `poem_id`、响应补 `reading_counts`（各诗共读条数/人数）。
- **前端**（`web/app.js`、`web/styles.css`）：`renderProfile()` 每张引诗卡底部加「共读 · N 人 M 条 / 写下第一句」按钮；新增 `openReadingsSheet()` 共读弹层，列出跨树跨用户解读，锚点诗句可点开全诗、可「看整棵树」，`openWriteSheet({ mode:'verse', verse })` 复用因诗写内核写完后汇入共读。全文 27 句收为 17 张卡，对应 17 个互不重复 poem_id。
- 全套 229 例测试通过（新增 `test_readings.py` 5 例）。

### v0.68.0（苏轼长文深度打磨 · 一首一卡、人名可点，后端+前端）

用户反馈：「这里两句，其实是一首词，没必要重复。整体可以再打磨。里边提到的一些链接其实是可以点出去的，比如说欧阳修、王安石。」并抛出「用户共建 / 共读」的新想法（待讨论，本轮未实现）。

- **数据结构升级**（`server/profiles_data.py`、`server/profiles.py`）：引诗块由「一句一卡 `{text, verse_id, focus, source, note}`」改为「一首一卡 `{source, note, lines:[{text, verse_id, focus}]}`」，同一首词多句共享出处与点题；正文用 `[[人名]]` 标记可点人物。新增 `profile_lines()`/`profile_people()`/`linkable_people(conn)`；接口 `/api/v1/profiles/{author}` 附带 `linkable_people`（正文提及且诗库确有作者页的人名）；`validate_profiles()` 同时校验引句溯源与人名作者页。
- **内容打磨**：合并同首词（江城子·密州出猎、水调歌头、卜算子、念奴娇、定风波、记承天寺夜游、题西林壁、饮湖上初晴后雨、自题金山画像等）、修正「此心安处是吾乡」典故人物（柔奴/王巩而非朝云）与《浣溪沙》时序、补入「问汝平生功业，黄州惠州儋州」；7 位历史人物可点跳作者页。
- **前端**（`web/app.js`、`web/styles.css`）：`renderProfile()` 适配 `lines[]` 与 `renderProse()`（`[[人名]]` → `.pf-person` 点击跳 `#/author/<名>`），`.pf-lines` 多句布局。全套 224 例过。

### v0.67.0（人物串诗长文 · 读苏轼，把一生过成一首诗，后端+前端）

用户新想法：喜欢苏轼，希望用一篇文章把生平与经典诗句串起来，既讲清这个人又穿插名句，订阅苏轼后在诗库页就能看到，先以苏轼为例打磨，后续扩展到李白/杜甫/辛弃疾等。经讨论确认体例：以生平为骨、名句为肉，文中名句可点开全诗、跟订阅强绑定、篇末「顺着读」进诗单打卡；静态精修文稿随版本发布，不走 AI 实时生成。

- **数据**（`server/profiles_data.py`、`server/profiles.py`）：`PROFILES` 列表，每篇含 `intro`/`sections[].blocks`（`t="p"` 正文、`t="q"` 引诗带 `verse_id`/`focus`/`source`/`note`）/`outro`；首位苏轼 5 段生平、27 句引诗，全部绑定诗库真实 `verse_id`。`validate_profiles(conn)` 确定性校验 verse_id 存在、作者一致、focus 与库内原文逐字相同。
- **接口**：`GET /api/v1/profiles` 摘要、`GET /api/v1/profiles/{author}` 全文（匿名可用，接受作者名或 id，未上架 404）。
- **前端**（`web/app.js`、`web/styles.css`）：路由 `#/profile/<author>` → `renderProfile()`；订阅该诗人时 `loadFeed()` 并行 `loadProfileEntry()` 在订阅流顶部置顶长文卡；引诗块带 `data-verse-id`/`data-focus` 复用全局「看全文」委托，篇末「顺着读」+「进入作者诗单」按钮。新增 `.pf-*` 样式，全站字号缩放生效。
- **测试**：新增 `tests/test_profiles.py` 5 例，全套 224 例过；扩展只需按体例往 `PROFILES` 追加一篇。

### v0.66.1（诗库订阅收敛 · 一处订阅两处生效，前端）

用户反馈：「诗库页，我总觉得有一点差强人意」。实际走查三个分段与弹层，发现四处别扭：订阅弹层摆了两组重叠诗人（「想学完的诗人」12 位 `collection:author:*` 与「订阅诗人」8 位 `poet:*`，而后端 `challenge_overview` 早已把 `poet:<名>` 映射为 `author:<名>`，两组效果等价）；顶部订阅标签因此可能同时出现「苏轼」「苏轼诗词」；订阅流没有归属上下文；未订阅诗单却显示「还差 X 首」与「＋ 加入」并存。

- **前端**（`web/app.js`）：订阅弹层合并为一组「诗人 · 订阅即打卡」（12 位统一 `poet`），选中态兼容旧 `collection:author:*`，切换时清理等价旧订阅；顶部 chip 过滤与 `poet` 同源的 `collection:author:*`；订阅流按 `data.sources` 补一行来源归属；打卡挑战未订阅卡去掉「还差 X 首」、已订阅标记改「已订阅」。
- 全套 219 例测试通过（新增 test_web 1 例）。

### v0.66.0（短句诗并排排版 · 不再一句一行，前端）

用户反馈：「这首诗的排版不对呀，之前不是修过吗？这种的话可以把几句放在一排。你再全部检查一下呢」——曹操《陌上桑》数据源每句自带句号（`["驾虹霓。","乘赤云。",...]`），v0.26.0 的 `groupIntoLines()` 只按终止标点合并逗号分句，遇到这种「一句一段且自带句号」的诗仍是一句一行、19 句拉成长列。

- **前端**（`web/app.js`、`web/styles.css`）：新增 `groupIntoRows()` 在完整语义句边界并排（每排 ≤3 句、净字数 ≤17，长句独占一排），`renderRows()` 把每排渲染为 `.l`、每句 `.s`；弹层 `poemSheetLines`、树卡 `renderTree`、组诗分首 `stanzaLines` 三处统一改走并排渲染；高亮/点选粒度仍是单个语义句（`.s.hi`、`.s + .s` 间距），一排多句只标红命中句；常规整句诗（《静夜思》《春望》《水调歌头》《沁园春·雪》）与索引卡一行预览节奏不变。
- 全套 218 例测试通过（新增 test_web 1 例）。

### v0.65.2（作者页不再无限转圈 · 请求硬超时保险，前端）

用户反馈：「我从第 1 页 #曹操 点进去，第 2 页就这样（载入作者诗词…一直转圈）」。后端 `/authors/曹操` 实测 0.38s、浏览器复现正常，根因是部分移动 WebView 在「响应头已到、body 挂起」时 `AbortController.abort()` 无法中断 `response.json()`，v0.63.1 加的计时器虽触发但内部仍永久 await。

- **前端**（`web/app.js`）：`api()` 用 `withHardTimeout`（`Promise.race`）给 fetch + 响应体读取整段加独立硬超时，到点必放弃并触发重试/超时提示，不再依赖 abort 能否生效；默认超时 12s→8s；只读请求仍自动重试一次，写操作不重试。
- 全套 217 例测试通过（更新 test_web 1 例契约）。

### v0.65.1（关键词提取不设上限 · 有多少提多少，后端）

用户要求：「这个关键词提取，不要加 limit，有多少提取多少」。

- `server/clues.py` 的 `extract_clues()` 去掉 `limit` 参数与 `front[:6]`、`picked_image[:2]`、`[:limit]` 三处截断，命中即收；`extract_clues_from_path()` 同步去 `limit`；`ClueExtractBody` 去掉 `limit` 字段。同值去重、重叠位置去重与排序（朝代/作者按出现先后、意象按具体度）保留。
- 全套 217 例测试通过（更新 test_clues 1 例）。

### v0.65.0（评论线索不漏诗人 · 按出现顺序识别，后端）

用户反馈：「评论里，杜甫，王维都没识别出来」（评论提到杜甫、王维、王之涣、刘禹锡，却只显示 #王之涣 #刘禹锡 #山）。根因：`server/clues.py` 的 `extract_clues()` 排序把「词长降序」用于所有命中，三字名排在二字名前，再加上朝代/作者名额只有 `[:2]`，先提到的杜甫、王维被挤掉。

- 排序改为：类别优先（朝代/作者在前），朝代/作者按出现先后、意象仍按词长降序；名额放宽到朝代/作者最多 6、意象最多 2，默认 `limit` 4→8；`/clues/extract` 的 `limit` 默认 8、上限 12。
- 全套 217 例测试通过（新增 test_clues 1 例、更新 1 例）。

### v0.64.0（搜索不再转圈 · 名篇优先排名，前端+后端索引）

- 前端 `api()`：超时覆盖 fetch 与响应体读取全过程，只读请求（GET 与 `/verses/search`、`/verses/associate`）自动重试一次，修复网关只送到响应头、body 挂起时搜索永久停在「检索中…/正在联想…」。
- 后端 `scripts/poetry_search.py` 的 `search()`：库内 fame 全 0 使旧排序 `-fame` 失效，改按 `_fame_key` 名篇优先 + 规整度降权；新增 3b 分支，精确作者名走 `idx_verse_author` 索引取首句按名篇优先补入候选（搜「杜甫」呈现《春望》《春夜喜雨》而非《闷》《麂》《猿》），2b 名篇种子补召回让意象词「明月」顶出《望月怀远》《水调歌头》《静夜思》，极短 exact 叠句（≤3 字，如「明月。」）降权不霸榜。
- 全套 216 例测试通过（新增 test_index 3 例、更新 test_web 1 例）。

### v0.63.1（载入不再无限转圈 · 请求超时与重试，前端）

用户反馈：「我点苏轼，转圈圈」（截图停在「载入作者诗词…」）。线上 `/authors/苏轼` 接口实测 0.5s 正常，根因是前端 `api()` 的 `fetch` 没有任何超时控制，网关抖动或服务重启窗口让单个请求永久挂起时，页面就一直转圈、既不报错也不重试。

- **前端**（`web/app.js`）：`api()` 用 `AbortController` 加 12s 超时，GET 请求超时/网络失败自动重试一次（重试重算 `__t` 时间戳），仍失败抛「载入超时，请点重试」，由页面既有的「重试」按钮兜底，不再卡死；`renderAuthorIndex` 等所有加载态统一受益。
- **测试**：新增 `test_web.py::test_web_api_has_timeout_and_get_retry_v0630`；全套 **213 例**过；改完即发布。

### v0.63.0（订阅诗人只推他的名篇 · 订阅流修复，后端）

用户反馈：「我订阅的苏轼，可是只有他一首呀」（截图里另有「举杯邀明月」「海上生明月」「秦时明月汉时关」「二十四桥明月夜」等别人的明月诗）。根因：`_author_verse()` 每个锚点 `LIMIT 3` 且凑满 3 条即返回，「明月几时有」+「但愿人长久」命中的全是《水调歌头》同一首的不同刻本异文，`absorb()` 按 `poem_id` 去重后苏轼只剩 1 首；随后「月」意象兜底把剩余位置全塞满别人的明月句。

- **后端**（`server/discover.py`）：`_author_verse()` 改为每个锚点只取最完整一句、按 `poem_id` + `fold_key` 诗文指纹跨刻本去重，遍历全部锚点，让不同锚点各贡献一首不同名篇；`recommendations()` 诗人订阅改为每位订阅诗人轮转取至 `limit`，锚点不足时用 `author:<名>` 作者专题名篇补足（仍是订阅对象），多诗人轮转不互相挤掉；通用意象兜底只在「无任何订阅」时启用，不再喧宾夺主。`associate_text` 复用 `_author_verse` 保持兼容。
- **测试**：新增 `test_discover.py::test_discover_poet_subscription_stays_on_poet`；全套 **212 例**过；改完即发布。

### v0.62.0（诗库订阅与打卡挑战 · 全站卡片统一，后端+前端）

用户诉求：① 所有诗句卡片统一用「公共树」那种格式（朱砂大字整句 + 虚线 + 诗名·作者｜条数 + 评论预览）；② 诗库页以订阅为主，用户按喜好订阅想看的诗词；③ 新增打卡挑战（唐诗三百首/宋词三百首/元曲三百首、小学/中学/高中必背，以及「学完苏轼/曹操」这类作者专题），完成多少还剩多少，靠写评论自然覆盖；④ 订阅与挑战综合为一套。

- **后端**（新增 `server/collections.py` + `server/collections_data.json`）：诗单 = 具名诗词集合，订阅与挑战共用。247 条验证过的名篇首句锚点（唐诗 85、宋词 37、元曲 7、小学 25、中学 22、高中 19），按 `(author, normalized_simple LIKE '锚点%')` 走复合索引、作者名简繁双写法，落空不回退无关诗；作者诗单按 `_fame_key` 取规整名篇至多 60 首。成员按 `fold_key("".join(paragraphs))[:14]` 指纹与「我遇到的诗」求交，写评论即自动点亮。结果按库 mtime 缓存在 `<db>.collections.json`，只读不改库。新接口 `GET /api/v1/collections`（已订阅+可选挑战进度）、`GET /api/v1/collections/{id}`（全部诗词+点亮状态）；`/subscriptions` 扩展 `kind=collection`；`/discover` 支持诗单订阅轮转喂句。
- **前端**（`web/app.js` + `web/styles.css`）：新增统一 `poemCard()`，把 `verseCard`/`poemEncounterCard`/`idxPoemCard`/`libraryCard` 全部收敛到公共树卡版式（`.node .seed` 补虚线分隔，去掉检索术语标签）；诗库页 `feedLayout` 改「我的订阅 / 打卡挑战」两分段，修好断链的 `#sub-chips`/`[data-open-subs]` 订阅入口，`openSubscriptionSheet` 加经典选本/教材/作者专题分组，`openCollectionSheet` 诗单详情弹层（进度条 + 全部诗词点亮状态 + 一键订阅），新增 `.chal`/`.col-*` 样式与 `[hidden]{display:none!important}`。
- **测试/文档**：新增 `test_collections.py` 4 例、更新 `test_web.py`/`test_index.py` 4 例；VERSION/index.html/changelog_data/docs/API.md/HANDOFF 同步 `0.62.0`，全套 **211 例**过；改完即发布。

### v0.61.0（新用户灵感页 · 先借一句诗起笔，后端+前端）

用户反馈：「刚刚注册的新用户，点进来灵感这个页面，看着是空的，就有点怪」。原空状态是「我写过的 0 句 / 写下第一句，这里就能接着写」+「我遇到的诗 0 首 / 写下感想，遇见的诗会留在这里」两个空壳，首屏空洞。方案：

- **后端**（`server/clues.py`）：新增 `_starter_verses(conn, limit=4)` 按固定名篇锚点（李白「举杯邀明月」、苏轼「明月几时有」、杜甫「好雨知时节」、白居易「野火烧不尽」）经 `author + normalized_simple LIKE` 精确命中（走索引、毫秒级，落空退同作者首句、按 poem_id 去重），附 `paragraphs`；`my_overview` 仅在 `written=0 且 poems=0` 时附 `starters`，不改原始库、不影响老用户响应。
- **前端**（`web/app.js`）：`isNew = !written && !poemsCount && !!starters.length`，新用户隐藏「0 句 / 0 首」空壳与成就条，改渲染「先借一句诗起笔」手账卡（`poemEncounterCard`，`libraryResults = starters`，点诗句看全诗、点卡「用这句写」）；`poemEncounterCard` 对无 `last_at` 不显示「—」时间。写过第一句后自动回到常规布局。
- **测试/文档**：更新 `test_overview.py` 2 例、`test_web.py` 1 例；VERSION / index.html / changelog_data / docs/API.md / HANDOFF 同步 `0.61.0`，全套 **206 例**过；改完即发布。

### v0.60.0（发现页跨区块去重 · 每条评论只出现一次，后端+前端）

用户反馈：「这个页面，有人踏江而来，出现了两次」。实测真实库同一条「有人踏江而来，自有万语千言不可说……」出现三次：`featured`（今日一树）的 `last_note`、`highlights`（动人一评）第 3 条、`trees`（公共树）第 1 条预览；且 `featured` 本身就是 `trees[0]`。方案：

- **后端**（`server/feed.py`）：新增 `_comment_key()`（去标点 + `fold_key` 繁简归一）；`_select_highlights(conn, limit, exclude_keys)` 跳过 `exclude_keys` 与内部重复指纹（过滤后再计作者配额）；`discover_feed` 的 `trees` 排除 `featured.tree_id`、并把所有展示树预览的评论指纹传给 `_select_highlights`；`_public_trees` 末尾对分枝相连双树共享的相同预览评论按展示优先级去重（改选本树另一条有分量评论、无则只显诗句卡、不删树），保证同一棵树/同一条评论整页只出现一次，不改原始库。
- **前端**（`web/app.js`）：`#feed-hl-title`/`#feed-trees-title` 按数据显隐；有 `featured` 而其余 `trees` 为空时不显示空态提示。
- **测试/文档**：更新 `test_feed.py` 3 例断言并补 `featured_note` 不重复断言；`docs/API.md` 增 `0.60.0` 条；VERSION / index.html / changelog_data / HANDOFF 同步 `0.60.0`，全套 **206 例**过；改完即发布。

### v0.59.0（成就条瘦身 · 一句心事一句诗，纯前端）

用户圈出首页成就区反馈「太过冗余，核心就这两句话：24句心事，53首诗词。就呈现这两句就可以了，然后空间大幅压缩，注意美观度」。原 `.mp-hero` 有昵称标题「鲁镇老廖 · 我的诗路」+ 两张大数字卡（我写了 / 关联诗词）+ 长回馈语，高约 180px。方案：`pathHero(written, poems)` 压缩为一行「N 句心事 · N 首诗词」——两个可点按钮 `<b>` 朱砂大字 + `<span>` 小字，中间 `.mp-sep` 细竖线；去掉 `.mp-hero-name`/`.mp-stats`/`.mp-feedback` 及卡片内边框与箭头，`styles.css` 重写 `.mp-hero`（柔渐变底、11px 圆角、padding 11px 6px）与 `.mp-stat`（flex baseline 居中、无边框背景）。点左/右仍展开对应内容流，`data-stat` 不变。测试同步，全套 205 例过；改完即发布。

### v0.58.0（我遇到的诗 · 手账卡版式，纯前端）

用户反馈：「我遇到的诗，用原来我的手账的那种格式更好看」。v0.57.0 删掉了手账独立页后，「我遇到的诗」用的是诗库极简 `verseCard`（墨色一行 + 作者《诗名》），视觉不如原手账卡。方案：新增全局 `poemEncounterCard()` 复用原 `journalCard` 的 `.node` 版式——朱砂大字诗句（`.seed`，点看全诗）+ 时间·诗名·作者（`.cnt`）+ 后续 1~2 句淡色预览（`.prev`），卡片其余处点「用这句写」；灵感页 `#mp-poems` 与诗库 `mine` 两处统一替换，`verseCard` 仍供检索/订阅精选/联想使用。`styles.css` 加 `.node.encounter` 与 `.mp-poems .node` 样式，测试同步，全套 205 例过；改完即发布。

### v0.57.0（灵感页合一 · 数字与列表对齐，后端+前端）

用户反馈：①「接力和起树对我来说没有本质区别，应该合并只有一个」；②「诗词显示 55 首，可是点进去只有 12 首」；③「整个这个页面应该是我写了多少句、然后关联了多少首」；④「我的诗路和我的手账有点奇怪，本质上一个展示我的具体评论、一个展示诗句，灵感这个大页面怎么调整整合」。根因：`stats.poems` 用 `len(poem_map)`（未做诗文开头繁简归一去重，55），而 `poems` 列表先按 `fold_key(开头)[:14]` 去重再按 `poems_limit=12` 截断（12）；`stats.nodes`/`trees` 分列且首页有 `path`/`journal` 两个割裂分段。方案：

- **后端统一口径**（`server/clues.py` `my_overview`）：`stats.written` = 分枝双节点去重后的独立评论数（= 全量 `recent` 长度，24）；`stats.poems` = 全量去重诗词数（= 全量 `poems` 长度，53）；`nodes`/`trees` 保留兼容。`server/main.py` 放宽 `recent_limit`/`poems_limit` 上限到 500，前端一次取全量。
- **前端合一**（`web/app.js`）：`renderHome` 删 segbar，登录一屏、未登录进发现；`renderMyPath` 请求 `/me/overview?recent_limit=500&poems_limit=500`，`pathHero` 只留两个数字「我写了」「关联诗词」，点数字或「看全部」就地展开定位；一屏并列「我写过的」（具体评论，点回树续写）与「我遇到的诗」（诗句，看全诗 / 用这句写），`verseCard` 提为全局与诗库共用；删 `renderJournal`/`journalCard` 死代码，旧 `#/journal` 兼容重定向到灵感页；「我的」页入口改「我写过的」。
- **样式/文档/测试**：`web/styles.css` 加 `.mp-expand`、`.mp-poems .verse-card`；VERSION / index.html / changelog_data / docs/API.md 同步 0.57.0；新增 `test_overview_stats_match_full_lists`，更新 `test_overview.py` 与 `test_web.py` 相关断言，全套 **205 例全过**；改完即发布。

### v0.56.0（诗句整句展示 · 不留半句，后端+前端）

用户反馈：「我遇到的诗」列表中很多半句（「国破山河在，」「桃花坞里桃花庵，」「劝君更尽一杯酒，」等），要求全局排查。根因：`verse.content` 按逗号切分为短句，项目早有 `completeVerse(seed, paragraphs)` 能把半句补成完整语义句，但部分卡片漏用、部分接口未带 `paragraphs`。方案：

- **后端补段落**：`server/discover.py` 的 `associate_text()` 按 `poem_id` 缓存附 `paragraphs`；`server/themes.py` 的 `theme_detail()` 给 `root` 附 `paragraphs`；`server/trees.py` 的 `_tree_link_obj()` 附 `paragraphs`。
- **前端统一展示**：新增 `fullLine(item)`（兼容 `item.paragraphs` / `item.poem.paragraphs`），`verseCard`（我遇到的诗/订阅精选/联想区）、`openManualLink` 命中、`renderSuggest`、`openStartTreeSheet` 统一调用；`themeTreeCard`、`renderAnchor` 用 `completeVerse` 展示；发现/首页/树页卡片的 `data-focus` 与无诗名标题兜底统一为完整句。`anchor.content` 仍保留原短句供正文标红兜底匹配（如「万语千言」），展示层另走补全局。
- **测试**：新增 `test_web_full_line_everywhere_v0560`、`test_associate_and_theme_carry_paragraphs_v0560`，全套 **204 例全过**；改完即发布。

### v0.55.0（首页重复评论去重，后端）

用户反馈：首页「接着自己写」里「让我想起唐伯虎唐寅，桃花坞里桃花庵……」出现两条完全一样的评论（一条挂《桂枝香》、一条挂《月下独酌四首》）。根因：v0.50.0 分枝写作一次提交会用同一时间戳在新树首节点与原树挂接节点各存一份相同正文，`/me/overview` 的 `recent` 逐节点列出未去重。方案：`server/clues.py` 的 `my_overview()` 在 recent 构造时按「`fold_key(正文)` + `created_at`」合并这一对双胞胎，优先保留无 `linked_tree_id` 的新树主节点，使「续写」落到评论真正所在的树；只改展示层，不动原始库，不同时刻写的相同文字不误合并。新增 `test_overview_recent_dedups_branch_pair`（扩 `insert_node` 夹具支持 `linked_tree_id`），全套 **202 例全过**；改完即发布。

### v0.54.0（联想兜底 · 写想法不再被堵，后端+前端）

用户反馈：写一句弹层里写「夫妻本是同林鸟，大难临头各自飞。夫妻之间，该如何相处，相伴一生？」，弹出「还没找到可以依托的诗句，再写几句或手动挑一句」，直接把路堵死。根因：v0.38「必须挂诗」靠 detect→联想→自动匹配三级兜底，但该白话既没识别出诗句、也没命中意象词典，`/verses/associate` 返回空，提交时 `primary` 为空被硬拦。方案：

- **联想永不落空**（`server/discover.py`）：`IMAGERY_LEXICON` 补「夫妻/相伴/相守/患难/一生/相处」→ 情感意象「情」，`IMAGERY_ANCHORS` 加「情」经典锚点（在天愿作比翼鸟、两情若是久长时等）；`associate_text()` 末尾加兜底——意象/泛匹配皆空时退回 `DEFAULT_POETS[:3]` 名篇首句（`reason_kind='classic'`），再退 `index.top_verses()`，任何想法至少联想到 1 句可作线索的诗。
- **提交现场兜底**（`web/app.js`）：`[data-submit]` 无树模式若 `primary` 仍空（防抖联想未返回等竞态），现场 `POST /verses/associate` 取首句作线索并 `autoMatched=true`；去掉「还没找到可以依托的诗句」堵路文案，改温和提示。
- **测试**：改 `test_associate_no_hit_is_empty` 为兜底非空断言、新增情感意象用例、新增 `test_web_write_never_blocked_v0540`；全套 **201 例全过**；改完即发布。

### v0.53.0（常用名人别称 · 转换识别，后端）

用户反馈：常用名人的别称识别不了（如库内「唐寅」识别不了「唐伯虎」、「苏轼」识别不了「苏东坡」）。方案：

- **单一数据源**：`scripts/poetry_search.py` 的 `AUTHOR_ALIAS_GROUPS` 从 1 组扩充到 72 组常用名人（规范名打头，收字号/本名/别称，简繁双写登记），派生 `AUTHOR_ALIAS_MAP`（含 `_conv_t` 简转繁），并核对不与库内其他独立作者署名冲突（剔除库内另有宋人「李义山」，不并入李商隐）。
- **作者页归一**：`_author_map()` 别名组登记补齐繁简两写，`/authors/{别名}` 经 `author_variants()` 归一到规范名并展开其全部作品，繁体如「蘇東坡」同样生效；诗人榜按规范名合并计数。
- **正文线索归一**：`server/clues.py` 导入 `AUTHOR_ALIAS_MAP`，`build_context()` 并入三字及以上别称、`extract_clues()` 命中后归一为规范名（`#唐寅`/`#苏轼`），两字泛字号（山谷/白石等）不进正文匹配以免误报。
- **测试**：新增 `tests/test_author_aliases.py` 5 例，全套 **199 例全过**；代码改完即发布。

### v0.52.0（顶栏去冗余 · 挂自归位，纯前端）

用户反馈：树页右上角视图切换眼睛图标无用、且「挂自《…》」应放到那个位置。方案：`drawTree` 移除 `viewLink`（顶栏不再渲染眼睛图标，清掉 `.mini`/`.view-toggle` 死样式），`.tree-actions` 改为放 `tree.source` 朱砂胶囊「↗ 挂自《…》」（限宽单行省略，不挤正文）；树主视图能力仍在（通知/首页跳转 `?view=owner` 不受影响）。更新 `test_web.py` 断言，全套 194 例全过，改完即发布。

### v0.51.0（来源可见 · 挂接直接显示评论，后端+前端）

用户截图反馈三处：① 图1 右上角「公共视图」几个字不显示；② 「挂自《某某诗》」位置不显眼要挪；③ 图2 最后一排「另起一树」链接是从「举杯邀明月，对影成三人」引出的、应挂在那个位置，且显示奇怪、应直接显示这一条对应的评论。方案：

- **视图切换去文字**：`drawTree` 的 `viewLink` 改为只渲染 `ME_ICONS.visibility` 极简图标（带 title/aria-label），不再出现「公共视图／树主视图」字样，树主管理能力保留；新增 `.view-toggle` 样式。
- **来源醒目**：`.tree-source` 从 `.tree-head` 下方右对齐浅灰小字，移进 `.root-card` 顶部居中、改朱砂淡底胶囊 `↗ 挂自《…》`，点击仍回原树。
- **挂接直接显示评论**：`/branches` 的原树挂接节点改为写入用户评论正文与 `verse_links`、`type='note'`（原为空 content 的 `reference`），`init_schema` 幂等回填历史挂接节点（从新树首节点复制正文）；`leafCard` 照常渲染正文 + 末尾简洁「↗ 已另起一树 · 诗名」小入口，删 `.cb-line` 死样式。这样分枝评论就挂在触发它的那条评论（含「举杯邀明月，对影成三人」）下、直接显示所写正文，点小入口进新树。
- **测试**：新增 `test_web.py` 1 例、更新 `test_branches.py` 断言，全套 **194 例全过**；代码改完即发布。

### v0.50.0（整句点选 · 选句分枝双树相连，后端+前端）

用户截图反馈两处：① 全诗弹层点选只选到「国破山河在，」这类半句；② 选句写评论应「既新起一棵树、也挂到原来的树上」，新树要显示且能从老树链接过去。方案：

- **整句点选**：`poemSheetLines` 新增 `picks` 收集器，按 `groupIntoLines` 的完整语义句（到 `。！？`）绑定 `verse_id`，同句内所有分句共享 `data-pick-group`/`data-pick-verse`/`data-pick-content`，点任一分句整句一起高亮、整句作主诗；默认 `picked` 也取聚焦所在完整语义句；优先整句命中 `byNorm`、再退回首分句，兼容真实库分句粒度与测试夹具整句粒度。
- **分枝双树**：`tree` 加 `source_tree_id`、`node` 加 `linked_tree_id`（SCHEMA + init_schema 兼容 ALTER）；新增 `POST /api/v1/trees/{tree_id}/branches` 一次事务建新树（root=选中句、public、source_tree_id=原树）+ 新树首节点（用户评论）+ 原树挂接节点（`linked_tree_id`=新树、挂在被点父节点下），幂等键 `client_token`，触发同 `create_node` 的通知；`serialize_tree` 增 `source`、`build_nodes` 增 `linked_tree` 双向摘要（带缓存）。
- **前端**：全局 poem-look 委托限定 `#/tree/` 路由才带 `activeTree`（避免首页误带残留）；弹层「用这句写」在树页走 `openWriteSheet({mode:'branch', tree, parent, anchorVerse})`，提交调 `/branches` 并直接打开新树；`leafCard` 渲染 `.cmt-branch` 分支入口卡、`drawTree` 顶部渲染 `.tree-source` 来源链接。
- **测试**：新增 `tests/test_branches.py` 2 例、更新 `tests/test_web.py` 1 例，全套 **193 例全过**；代码改完即发布（见顶部约定）。

### v0.49.0（全诗选句 · 接到当前树，后端+前端）

用户希望在全诗弹层里自己选一句写评论，且新评论与原来接力处连上，让不同诗句的讨论汇入同一棵树而非分裂成两棵。后端新增 `GET /api/v1/poems/{poem_id}/verses` 按句序返回逐句 `verse_id`/原文；前端 `openPoemSheet` 按归一文本给每个分句绑定 verse_id、可点选任意一句（`.clause.pickable`/`.picked`），选句作主诗；全局 poem-look 委托带 `activeTree` 与被点节点 `parent`，底部「用这句写」在树页上下文走 `openWriteSheet({mode:'reply', tree, parent, anchorVerse})` 直接接到当前树（无树上下文才 `mode:'verse'` 起新树）。`stanzaLines` 加可选 `renderClause` 回调复用分组逻辑。新增 `test_discover.py` 1 例、`test_web.py` 1 例，全套 191 例过，已发布 0.49.0。

### v0.48.1（发现页同诗去重，后端）

用户反馈发现页出现两张「洛阳亲友如相问，一片冰心在玉壶。」——根因是诗库对同一首诗有繁简/异文重复收录（`v_test` 场景同理），两位用户各起一棵树，补全后显示成同一句。`server/feed.py` 新增 `_completed_verse()` / `_root_key()`（与前端 `completeVerse` 一致 + `fold_key` 繁简归一），`_public_trees` 按同诗指纹合并，只保留最有分量的一棵（预览质量优先，其次活跃度/接力数/时间），不改原始库；`featured` 随之去重，「动人一评」保持按作者多样性精选（同诗不同人的好评都保留）。新增 `test_feed.py` 1 例，全套 189 例过，已发布 0.48.1。

### v0.48.0（发现页焕新 · 今日一树与动人一评，后端+前端）

按用户「发现页要更抓眼球、展示经典评论、今日热门脉络肯定要改、文案别太啰嗦」的方向重构，先出四区块方案获认可后动工：

- **后端**：新增 `server/feed.py` 与 `GET /api/v1/discover/feed`（匿名可用），一次聚合：
  - `featured` 今日一树：活跃度 `public_nodes*0.6 + participants*0.4` 最高的公共树，附根诗句（含 paragraphs）+ 有分量一评预览（优先 30 字以上、含句读，避免恰好露出应付短句）；
  - `highlights` 动人一评：精选公开接力——30–260 字、有句读、挂 `anchor_verse_id`，按「标红诗句数 + 篇幅 + 被接力数」打分，同一作者至多 2 条，返回正文 + `verse_links` + 所属树根，前端点开直达并 focus 高亮；
  - `trees` 全部公共树（按活跃降序，带预览）；
  - `themes` 按意象（最近结算日，每主题带一首代表诗 + 关联树数）。
- **修活结算**：`settle_daily()` 此前只定义无调用点，榜单停在 12-18 快照；现于 `lifespan` 启动、以及 `/discover/feed` 当天未结算时自动触发（幂等），跨天不用重启也能刷新。
- **前端**：`renderDiscover` 改拉 `/discover/feed` 渲染四区块（今日一树 / 动人一评 / 公共树 / 按意象），文案极简——删 `page-sub`、删示例 `DEMO_HOME`/`demoThemeRows`、区块标题只留四字；样式新增 `.ftree`/`.hl`，遵循全局字号缩放。
- **验证**：新增 `tests/test_feed.py` 4 例 + 更新 web 2 例，全套 **188 例全过**。
- **发布状态**：代码更改即发布（见顶部约定），重启上线后核验 `/health`、`/changelog`、静态资源与新接口均 0.48.0。

### v0.47.0（发现页诗句补全 · 不再半句，后端+前端）

用户截图反馈发现页诗句显示半句：「秦时明月汉时关，」「少小离家老大回，」「人生得意须尽欢，」「二十四桥，」「二十四桥明月夜，」「北国风光，」等逗号结尾的残句。根因 `verse.content` 按逗号切分，而发现页 `loadPublicTrees` 直接拿它显示；手账页早已有 `completeVerse(seed, paragraphs)` 按整诗段落补到完整语义句。

- **后端**：`/api/v1/public/trees` 的 `root` 增返 `paragraphs`（`fetch_verse` 已 JOIN poem 带出，零额外查询）。
- **前端**：`loadPublicTrees` 复用 `completeVerse(root.content || root.title || '', root.paragraphs)` 渲染 `shown`，并加 `data-verse-id` / `data-focus` 保留点开全诗高亮原句。实测 13 棵公共树全部补全正确（如「秦时明月汉时关，」→「秦时明月汉时关，万里长征人未还。」、「北国风光，」→「北国风光，千里冰封，万里雪飘。」）。
- **验证**：新增后端 1 例、web 1 例，全套 **184 例全过**。
- **发布状态**：代码更改即发布（见顶部约定），重启上线后核验 `/health`、`/changelog`、静态资源均 0.47.0。

### v0.46.0（新版本提醒弹窗居中 + 单关闭按钮，纯前端）

用户看截图反馈：新版本弹窗不要底部抽屉式占满下半屏，改为屏幕居中、只要一个关闭按钮，主要目的就是提醒一下用户。

- **居中**：`promptNewVersionOnLaunch` 在 `openSheet` 返回的 overlay 上加 `.ver-overlay`，CSS `.sheet-overlay.ver-overlay{align-items:center}` + 限宽 380px / 圆角 16px / scale(.92) 入场，桌面与手机端都居中。
- **单按钮**：去掉「稍后 / 去看看」，只留 `<button class="btn" data-close>知道了</button>`；`openSheet` 的 `onClose` 写 `shici.seenVersion = latest`，关闭即视为已读，同一版本只提醒一次、不再每次进应用重复弹。
- **验证**：新增 web 1 例并更新 v0.44.0 旧断言，全套 **183 例全过**。
- **发布状态**：代码更改即发布（见顶部约定），重启上线后核验 `/health`、`/changelog`、静态资源均 0.46.0。

### v0.45.0（发现页显示全部公共树，后端+前端）

用户反馈「我写的树全是公共树，为什么发现模块却只有两个，应该全部显示才对」。根因：`loadPublicTrees` 不是列公共树，而是拿 `/rank/daily` 前 3 个主题去查 `/themes/{id}`，再 `trees.slice(0, 6)`；当时日榜只有 2 个主题，因此只显示 2 棵，而库里实际有 13 棵公共树（用户自己 11 棵），新种/未进主题索引的树一律看不到。

- **后端**：新增 `GET /api/v1/public/trees?limit=100`（匿名可用），直接查 `visibility='public'`，按 `public_stats().last_active_at` 降序，返回 `tree_id/owner/root(verse_id,author,title,content)/public_nodes/participants/last_active_at/created_at` 及 `total`；私密树不返回。
- **前端**：`renderDiscover` 独立调用 `loadPublicTrees(myEpoch)` 直连该接口渲染全部公共树，不再依赖榜单与截断，卡片显示树主与参与人数；「今日热门脉络」榜单仍独立展示，未结算/失败时用示例榜单兜底，不影响公共树。清理 `renderDemoPublicTrees`、`DEMO_HOME.trees` 死代码。
- **验证**：新增后端 1 例（全部 public、按活跃排序、排除私密）、web 1 例，更新 v0.41 旧断言，全套 **182 例全过**。
- **发布状态**：代码更改即发布（见顶部约定），重启上线后核验 `/health`、`/changelog`、静态资源与新接口均 0.45.0。

### v0.44.0（主诗句标红 · 新版本进应用提醒，纯前端）

用户反馈两点：①「他的回复万语千言本来有引用诗，怎么不标红」——根因写入时 `verse_links = st.links.filter(x => x.verse_id !== primary.verse_id)` 把主诗过滤掉，那条只存 `anchor_verse_id`、links 空，正文无 link 可标红；去框后挂诗信息无处体现，必须标红。②「有新更新，进入应用时弹对话框提醒」。

- **主诗标红**：写入改 `const links = st.links`（主诗也留进 verse_links，新数据正常标红）；历史数据兜底 `anchorLinkInText(content, anchor)`——`foldedChars()` 去标点+繁简归一，在正文定位 anchor.content 并补一条 `{start,end,verse_id,content}` link，`renderLinkedText(content, links, anchor)` 合并渲染，已有 link 覆盖则不重复。`leafCard` 恢复 `const anchor = node.anchor` 仅用于标红，不渲染引用框。
- **新版本弹窗**：`promptNewVersionOnLaunch()` 启动时拉 `/changelog`，`latest !== shici.seenVersion` 且 seen 非空才弹（首次安装不打扰）；对话框显示 v 号 + 前 3 条更新要点，「去看看」标记已读并跳 `/changelog`、「稍后」不改已读下次再提醒；离线静默跳过，`updatePrompted` 防重复。与「我的」页检查更新卡片共用 seenVersion。
- **验证**：新增 web 专项 1 例，更新 v0.38/v0.43.2 旧断言，全套 **180 例全过**；纯前端、接口零改动。
- **发布状态**：代码更改即发布（见顶部约定），重启上线后核验 `/health`、`/changelog`、静态资源均 0.44.0。

### v0.43.2（接力回复彻底去挂诗框 · 纯前端）

用户明确规则：①第一个框（石壕吏·杜甫）是天然挂在诗上的、因为是在回复中，不用显示；②第二个（万语千言）用户接力正文里已有这几个字，为何又单独挂；③结论「在接力中的，无论如何都不应出现这种挂诗框」。v0.43.1 只在正文有标红诗句时隐藏、纯引用/自动匹配仍保留，未达要求。

- **规则固化**：树页所有接力回复节点一律不渲染 `.cmt-quote` 挂诗框。回复本就挂在某棵树的诗语境里，正文提到的诗句已由 `verse_links` 朱砂标红可点开看全诗，无需再单列。树根诗卡（`poem-title`）不受影响。
- **改动**：`leafCard` 删除 `anchor`/`isRef`/`hasLinkedVerse`/`showAnchor`/`quoteBlock` 及渲染位；CSS 删 `.cmt-quote`/`:active`/`::after`/`.q-head`/`.q-line` 死样式。
- **验证**：新增 web 专项 1 例（并更新早期 cmt-quote 断言为 not in），全套 **179 例全过**；纯前端、接口零改动。
- **发布状态**：2026-12-22 20:42 已发布上线，`/health`、`/changelog`、静态资源均 0.43.2，接力挂诗框已从线上移除。本轮同时确立「代码更改即发布、无需逐轮授权」的长期约定（见顶部发布约定）。

### v0.43.1（接力回复去重 · 纯前端）

用户反馈截图：中间的接力回复正文下方「多了两个框文字」（诗名·作者 + 一句诗的 `.cmt-quote` 引用块）。根因：`leafCard` 的 `showAnchor = anchor.content && (isRef || anchor.verse_id !== parentAnchorId)`，凡主诗与父节点不同的节点都额外显示引用块，而这些诗句在正文里已由 `verse_links` 朱砂标红、点开即全诗，属重复展示。

- **修复**：`showAnchor = anchor.content && (isRef || !hasLinkedVerse)`——正文已标红关联诗句时不再显示主诗引用块；纯引用节点、或正文无标红仅靠自动匹配挂诗的回复仍保留引用块，避免丢失挂诗线索。
- **清理**：移除 `leafCard` 不再使用的 `parentId` 参数与调用处传参。
- **验证**：新增 web 专项 1 例，全套 **179 例全过**；纯前端，接口与数据层零改动。
- **发布状态**：2026-12-22 20:35 获明确「发布」授权后已重启服务；线上 `/health`、`/changelog`、静态资源版本均为 0.43.1，去重修复已在分享链接生效。

### v0.43.0（首页新回复浮层 · 纯前端）

用户反馈：首页消息提醒不够醒目，别人回复时要更显眼。拍板：保留静态提醒条与铃铛，另加一个从底部弹入的小浮层，点一下直达那条回复。

- **触发**：首页拉 `/notifications?limit=10`，取第一个未读（不再只看第一条——最新那条可能已读），调 `maybePopNotification`。仅登录态弹。
- **浮层**：底部居中 fixed 卡（z-index 70，在底栏之上、弹层之下），头像 + 「新回复」朱砂徽标 + 「谁接力/回复了你」+ 内容摘要 + 「去查看」；点主体走 `openNotifTarget` 标记已读并跳 `#/tree/{id}?view=..&focus={node}` 高亮，右上角 × 可关，9 秒自动收起。
- **防打扰**：按通知 id 记入 `sessionStorage['shici.notif.shown']`（留最近 50 条），同一条只弹一次，刷新/再进首页不重复；隐私模式下 setItem 失败静默降级。
- **共用跳转**：`openNotifTarget` 从通知列表抽出，列表与浮层共用，避免两处逻辑分叉。
- **验证**：新增 web 专项 1 例，全套 **178 例全过**；纯前端，接口与数据层零改动。
- 版本号同步：VERSION / index.html `?v=0.43.0` / changelog_data / HANDOFF / docs/API.md。
- **发布状态**：2026-12-22 19:02 获明确「发布」授权后已重启服务；线上 `/health`、`/changelog`、静态资源版本均为 0.43.0，浮层已在分享链接生效。

### v0.42.0（加强用户联系 · 通知系统 + 可见性单按钮，后端+前端）

用户反馈三点：①自己/别人写的树默认全公开；②「树的公开/私密」弹层每行是两个按钮，显示不对，应改成一个可手动切换的按钮；③别人回复自己时进入要有提醒、点击跳到对应位置，加强用户联系。拍板方案：默认保持公开、树主+被回复者都提醒、顶栏铃铛+红点。

- **通知表**（`server/db.py`）：新增 `notification`（recipient/actor/tree/node/view/kind/content/is_read/created_at），`UNIQUE(recipient_id,node_id)` 去重，`init_schema` 幂等建表不改老数据。
- **生成逻辑**（`server/main.py` `notify_for_node`）：`create_node` 成功后给树主记 `tree_reply`（进 owner 视图可定位）、给被回复节点作者记 `node_reply`（public 视图）；树主本人即被回复者时只留 `node_reply` 不重复；自己回自己/给自己接力不生成；幂等分支提前返回不重复记。
- **接口**：`GET /notifications`（列表+未读数，带触发人昵称/内容/根诗名）、`GET /notifications/unread-count`、`POST /notifications/read`（`ids` 或 `all`）；均需登录。
- **前端**（`web/app.js`/`index.html`/`styles.css`）：顶栏铃铛+未读红点（每次路由刷新、未登录隐藏）；`openNotificationSheet` 列两类文案「在你的树上接力/回复了你的接续」，点条目 `POST read` 标记已读并跳 `#/tree/{id}?view=..&focus={node}`，`focusNodeFromUrl` 滚动定位 + 短暂高亮；首页写引导下加提醒条；可见性弹层由双 chip 改 `vis-switch` 单按钮（乐观切换+失败回滚，绿点=公开灰点=私密）。新样式字号全接入 --font-scale。
- **验证**：新增 `tests/test_notifications.py` 6 例（接力通知/直接回复/自己不通知/树主去重/已读与计数/需登录）+ web 专项 1 例；全套 **177 例全过**；无头浏览器造双账号端到端验证铃铛/红点/首页条/列表/跳转定位/未读清零/可见性切换全部正常，0 JS 报错。
- 版本号同步：VERSION / index.html `?v=0.42.0` / changelog_data / HANDOFF / docs/API.md。

### v0.41.0（页面关系收敛 · 5 入口归 3 功能域，纯前端）

用户反馈：前两页（接着自己写 / 我的手账）布局好可作固定模块，诗库/发现差强人意，「我的诗路」只有顶部数字与意象标签可看、中间很差。要求先梳理 5 页相互关系与跳转，每页功能主体清晰。经两轮可视化讨论，用户拍板「彻底收敛 + 数字落到对应列表」。

- **核心原则**：从按「数据视图」切页改为按「用户意图」切页——5 个入口（接着自己写/我的手账/诗库/发现/我的诗路）归为 3 个功能域，每页一个动词：我＝续写、诗库＝因诗而写、发现＝接着别人评，中间「写一句」圆钮＝从零写。写完都沉淀回「我」，飞轮闭合。
- **首页「我」域**（`renderMyPath`）：删「接着别人评」块与牵涉诗词列表（原 `loadHomePublic` 死代码一并删除）；保留写引导 + 接着自己写 + 意象标签；数字条（`pathHero`）三个数字改 `<button data-stat>`，点击接力→手账最近活跃、起树→手账最新创建（`?tab=journal&sort=created`，手账读 URL sort 初始化）、诗词→诗库 `?scope=mine`。
- **诗库**（`renderLibrary(q, myEpoch, scope)`）：新增 `scope=mine` → `mineLayout` + `loadMine`（读 `/me/overview` 的 poems），首屏展示「我遇到的诗」，顶栏一搜即切回检索、清空回 mine；`verseCard` 的 meta 行加 `.vc-write`「用这句写 ›」把主动作提上来。
- **发现**（`renderDiscoverPage` / `renderDiscover`）：副标题改为「接着别人评」，公共接力树升为主展示并加「接着评 ›」提示，主题脉络降为辅助；公共树链接 `#/tree/{id}` 默认 public 视图可直接评。
- 底栏 5 tab 与顶栏搜索不动；数据层零改动。新增 `test_web_page_architecture_v041`，更新 `test_web_my_path_home`（去 `loadHomePublic` 断言）与 write-first 断言（`.mp-public`→`.mp-stat`），删无用 `.mp-public` CSS，全套 **170 例全过**；无头浏览器实测数字跳转、mine 视图、发现页、诗库搜索均正常、0 JS 报错。
- 版本号同步：VERSION / index.html `?v=0.41.0` / changelog_data / HANDOFF / docs/API.md。

### v0.40.0（health 冷启动提速 · 计数落盘缓存，后端）

用户问「以后还会出现隔夜休眠卡死吗」，并同意按建议优化 health 冷启动慢的问题。

- **根因**：v0.36.0 起 health 的诗/句总数只用进程内 `lru_cache`，进程重启后第一次请求仍要 `SELECT COUNT(*)` 扫 992 万行 verse；隔夜托管实例冷启动实测 health 51s 甚至超时（用户看到「服务端异常」/转圈）。本地残留卡死进程是休眠恢复问题，与代码无关，重启即恢复。
- **修复**（`server/main.py`）：在 `lru_cache` 之上加磁盘缓存层——计数结果写库同目录 `<db>.counts.json`（原子写，含 `size/poems/verses`），冷启动只读小 JSON（毫秒级）不再查库；以库文件大小做指纹，重新导入数据导致大小变化时自动失效重算。进程内 `lru_cache` 保留，稳态零磁盘 IO；无写权限时静默降级回 COUNT，功能不受影响。缓存按 db 路径派生，测试临时库天然隔离；`data/` 已 gitignore，缓存不进仓库。
- **验证**：哨兵值端到端证明冷启动读缓存而非查库（改缓存为 999999/888888 后重启，health 原样返回）；恢复后 health 0.015s 返回真实值；新增 2 例缓存测试（`test_health_counts_disk_cache_survives_restart` / `_invalidated_on_size_change`），全套 **169 例全过**。
- 版本号同步：VERSION / index.html `?v=0.40.0` / changelog_data / docs/API.md。

### v0.39.0（修复服务端异常 · 写作弹层精简，后端 WAL + 前端）

用户反馈：写作弹层点「写下」偶发黑色 toast「服务端异常」；「搜诗句（选填）」输入框占空间且奇怪，要求取消。

- **根因**：93 万首 / 近千万句大库上，检索/识别等读查询长时间持有共享锁；SQLite 默认 rollback journal（delete）模式下建树/写节点 `conn.commit()` 拿不到排他锁即抛 `sqlite3.OperationalError: database is locked`，被全局异常处理器转成 500「服务端异常」。本地日志多次复现于 `POST /trees` 的 commit。
- **后端修复**（`server/db.py`）：`connect()` 设 `timeout=30` + `PRAGMA busy_timeout=30000` 加长等锁；`init_schema()` 启动时 `PRAGMA journal_mode=WAL` 一次生效，读写互不阻塞（WAL 是持久设置，不改任何诗句数据）；切换后自动 checkpoint 保证主库完整。当前库已切 WAL 并验证。
- **前端精简**（`web/app.js`）：写作弹层删除 `<input data-poem>`「搜诗句（选填）」及其 `.hits` 结果容器；同步清理 `poemEl`/`hitsEl`/`searchVerses`/输入监听/`hitsEl.onclick`，`anchorNoteEl.onclick` 去掉 `poemEl.value` 引用，避免 null 报错。挂诗机制不受影响：停笔识别 → 联想推荐 1–2 首 → 不选自动匹配 → 长按/「+ 手动关联」仍走独立 `openManualLink`。
- **验证**：167 例全过；端到端复现搜索→识别→建树→写节点均 200/201（线索自动提取、主诗挂载正常）；5 读 5 写并发压测（真实 VerseIndex 检索 + connect 写）0 错误；无头浏览器确认弹层无「搜诗句（选填）」、`data-poem` 元素 0、无 JS 报错。
- 版本号同步：VERSION / index.html `?v=0.39.0` / changelog_data / docs/API.md。

### v0.38.0（以写为核心重构 · 以诗达意，以文会友，纯前端）

定位从「以诗为本」翻转为「以意为本」：**写是第一动作，诗是写后自动长出的连接**。与用户逐轮讨论定稿，数据层零改动，全部复用既有 detect / associate / verse_links 能力。

- **底栏 5 tab**：正中凸起朱砂圆钮「写一句」（笔形 SVG，无预填从零写），新增「发现」tab；顶栏搜索保持不动。手机端底栏居中凸起，桌面宽屏置顶态圆钮缩为常规尺寸仍在正中。
- **统一写作内核 `openWriteSheet`**：四种入口共用同一套写作流程，区别只在预填上下文——
  - `free` 从零写（底栏写一句 / 首页引导条）；
  - `reply` 接着自己 / 接着别人（带 tree+parent）；
  - `verse` 因一句诗写（点诗句卡片 / 看全文「用这句写」，以该诗为树根）。
  - 旧 `openReplySheet` 保留为 `mode:'reply'` 兼容入口。
- **首页聚焦主展示**：登录首页去掉「发现」分段（已独立成 tab），只留「我的诗路 / 我的手账」；「我的诗路」顶部加「此刻，你想说什么？」写引导，下方两块主展示——②接着自己写（recent 可续写）+ ③接着别人评（公共接力树，点进公开视图评论）；成就条/牵涉诗词/意象版图降为副产品。
- **挂诗机制（必须挂诗）**：停笔 detect 识别正文诗句；识别不到且未预填主诗时调 `/verses/associate` 给 1–2 首联想候选供选；不选直接保存则自动取第一首作线索（toast 明说「为你匹配」、可手动改挂）。主诗作 `anchor_verse_id`（树根、完整呈现），正文识别到的其余诗句作 `verse_links`（简略高亮）——一条表达挂多首、主次分明。
- **看全文弹层**：主按钮「以此句起树」→「用这句写」，直接进 `verse` 模式写作；起树降为写完自动完成（无树模式先 POST /trees 再建节点），`openStartTreeSheet` 作为诗库可选后置入口保留。
- 前端 `index.html`/`styles.css`/`app.js` + 新测试 `test_web_write_first_refactor`；全套 **167 例全过**；浏览器实测：写一句开框→输入感想→联想 2 首→不选保存→自动匹配《三五七言》建树并跳转、看全文按钮为「用这句写」、发现独立页正常。

### v0.37.2（修复组诗分段不更新 · 静态资源破缓存，后端中间件 + 前端 + 测试）

- **问题**：v0.37.0/v0.37.1 后用户手机上看《回乡偶书二首》仍 8 句连排、无其一/其二小标。浏览器实测证明当前代码+数据完全正确（弹层 DOM 有 stanza-label×2、stanza-gap×1）——根因是**用户手机缓存了旧版 app.js**：`<script src="./app.js">` 无版本号、响应只有 etag/last-modified、无 Cache-Control，移动端/内置浏览器在新鲜期内直接用缓存不再校验，所以反复发布用户都拿不到新 JS。这是 v0.24.2 同类缓存坑。
- **修复**：`server/main.py` 加 `@app.middleware("http")`，对 `/app/` 静态资源统一加 `Cache-Control: no-cache, no-store, must-revalidate` + Pragma/Expires（配合 etag 命中 304，不浪费流量；API 响应不受影响）；`web/index.html` 的 app.js/styles.css 引用加 `?v=0.37.2` 版本号破缓存双保险。
- **验证**：新增 `test_static_assets_disable_browser_cache` 与 `test_assets_have_version_query`；全套 166 例通过。
- 同步 VERSION / changelog_data.py / docs/API.md / index.html 版本号到 0.37.2。
- **维护提示**：以后每次改前端静态资源，若嫌 no-cache 仍被某些激进缓存缠住，把 index.html 里 app.js/styles.css 的 `?v=` 版本号同步抬高即可强制破缓存。

### v0.37.1（搜索看全文也能分首 · 修复回乡偶书仍连排，后端 + 测试）

- **问题**：v0.37.0 只给 `GET /verses/{id}` 的 poem 加了 `stanzas`，`/verses/search`（`include=poem`）组装 poem 时漏带。用户从搜索结果或诗句识别点「看全文」走的是搜索路径，弹层拿不到 stanzas，回退成 8 句连排——《回乡偶书二首》看起来「没有自动分段」。树卡走 verseId 路径正常，所以只有搜索/识别入口受影响。
- **修复**：`server/main.py` 的 `_search_verses` 在 `include=poem` 分支同样调用 `group_stanzas(index.conn, title, author, paragraphs)`，把 `stanzas` 放进 poem 对象，与单句详情完全一致。搜索结果 title/author 用 `result` 里的（含「二首」），paragraphs 用 `poem` 的。作者列有索引、非组诗正则短路即返回，性能无损。
- **验证**：新增端到端测试 `test_search_result_exposes_stanzas`（插组诗数据→搜索→断言 stanzas 两首各 4 句）；全套 164 例通过。
- 同步 VERSION / changelog_data.py / docs/API.md 到 0.37.1。

### v0.37.0（组诗分首展示 · 二首不再连排，后端 + 前端 + 测试）
- 需求：用户反馈《回乡偶书二首》这类合排组诗 8 句连在一起看不出是两首，首与首之间要空一行。
- 全库体检：标题以「N首」结尾（N≥2）合排组诗 31722 首。标题写的「首数」不可信（如「大行皇帝挽词八首」实际合排 2 首、「上裴大夫二首」真实 4+12）；「按首数均分」在可核对的 30245 首里 2061 首（6.8%）切坏，加保护仍漏 39 首，靠句号定位无效（几乎每句都带句号）。
- 唯一可靠信号：库里 95.4% 组诗自带「其一/其二…」分首版，按序拼接与合排版逐句完全一致 → 用真实句数当边界，长短不等也 100% 精确。改此法后：30245 首全覆盖、切坏 0。
- 实现：`server/db.py` 新增 `group_stanzas(conn, title, author, paragraphs)`——标题匹配 `N首$`、查同作者同前缀含「其」的分首版、按其X排序、拼接逐句一致才返回 `[{label,paragraphs}]`，否则 None（切不出/单个分首版/普通诗一律不切），绝不切坏。`fetch_verse`/`fetch_poem` 增 `stanzas` 字段；`get_verse` 的 `poem` 对象与 `serialize_tree` 的 `root` 透传，`paragraphs` 原样保留不动（手账/索引/发现/线索等消费者零影响）。
- 前端：`stanzaLines(stanzas, focusLine)` 逐首走 groupIntoLines 保持合句节奏、首间插 `.stanza-gap` + 淡色 `.stanza-label`，弹层 openPoemSheet 与树卡 drawTree 两处接入（优先 stanzas、回退原 paragraphs），高亮仍按 sameLine 整诗范围判断；CSS 新增两样式，字号走 `--font-scale * --viewport-scale`，不引新色。
- 验证：真实库《回乡偶书二首》4+4、《栽松二首》10+6、《水龙吟…二首》25+24、《昔游四首》16/16/13/16 均按真实边界精确切，《石壕吏》不切；普通诗 fetch_verse 0.021ms、组诗热态 0.039ms 无退化。`pytest` 163 例全过（新增 test_stanzas.py 9 例 + 改 test_read.py 1 处断言），`node --check` 通过。VERSION/changelog/API/HANDOFF 同步 0.37.0。

### v0.36.0（检索与加载提速 · 查询走索引，后端 + 测试）
- 诊断：用户反馈加载/搜索变慢。线上实测 search 1.7~1.8s（冷 5.7s）、health 0.5s。库 4.9G/93.2 万诗/992.8 万句，但同库正确查询毫秒级——根因是查询没走索引，不是库大。
- 四处修复（不改库）：① `_fts_rows` 从 `column LIKE '%q%'` 改 FTS5 `MATCH` 短语查询走 trigram 索引（1.1s→0.000s），<3 字保留 LIKE 回退（单字朝代「唐」靠 dynasty 字段）；② 诗名查询去 `REPLACE(title_simple)` 全表扫；③ 模糊变体有 FTS 只跑 1 轮 + limit 收紧（冷 57s→受限）；④ health 诗/句数 `_db_counts` 按 db `lru_cache`，版本/结算日仍实时。
- 关键：步骤3诗名检索**保留 LIKE 不用 FTS**——FTS trigram 子串边界与 SQL LIKE 在空格/异体字上不等价，改用 FTS 会破坏「前赤壁赋」原文排名与跨句 carrier 选句（实测对照发现后回退）。
- 实测：search 1.4s→0.19s、health 0.1s→0.006s；12 组查询改写前后逐条对照一致。`pytest` 154 例全过（新增 `test_fts_search.py` 2 例：MATCH 源码断言 + health 缓存）。VERSION/changelog/API/HANDOFF 同步 0.36.0。

### v0.35.0（桌面宽屏适配 · 舒适单栏，纯前端样式 + 测试）
- 820px 以上桌面档：内容 480→860px 加宽、导航从底部 fixed 移到顶部 sticky（flex order 1/2/3 重排）、弹层从底部抽屉改屏幕居中卡片（align-items:center、640px 圆角）。
- 字号叠加 `--viewport-scale`（手机 1、桌面 1.18），与用户 `--font-scale` 档位相乘不覆盖；全部 137 处 font-size 已是 `calc(Npx * var(--font-scale) * var(--viewport-scale))`。手机端样式完全不变。
- 浏览器实测 1440/1024/390 三档：桌面 app 860px、导航 y=92 置顶、字号 21.24px、无横向溢出，弹层中心=屏幕中心；手机仍底部导航 + 底部抽屉。
- `pytest` 152 例全过（新增 `test_web_desktop_layout` 1 例，改 2 处精确字号断言）。VERSION/changelog/API/HANDOFF 同步 0.35.0。

### v0.34.2（作者别名归一 · 同一人不再被拆成多页，后端 + 测试）

- 需求：用户发现作者页「陶渊明 共 1 首」只有补录的《桃花源记》，而其诗词全在「陶潜」名下（151 首）。
- 根因：作者页 `author_poems` 按 `author = ?` 精确匹配；库里同一人存在繁简双署名（王维 397/王維 403、刘禹锡 871/劉禹錫 886）与字号别名（陶渊明/陶潜），被拆成多页。
- 实现：`VerseIndex._author_map()` 从库 `SELECT DISTINCT author` 按 t2s 归一 + `AUTHOR_ALIAS_GROUPS`（陶渊明↔陶潜）聚合，建「任意写法→(规范名, 库内等价写法列表)」映射，按 db_path 缓存；`author_variants()` 供查询展开；`author_poems()` 用 `author IN (...)` 查全部写法并返回简体规范名 + aliases；`dynasty_overview()` 诗人榜/名篇精选按规范作者合并计数。只读查询层，不改一行 author。
- 验证：真实库点陶渊明/陶潜均 152 首、王维 415、刘禹锡 884、李商隐 639；魏晋榜陶渊明 152 首仅 1 行、唐榜王维仅 1 行。`pytest` 151 例全过（新增 `test_index.py` 3 例：字号别名合并 + 繁简合并 + t2s 规范名）。VERSION/changelog/API/HANDOFF 同步 0.34.2。

### v0.34.1（识别不再漏句 · 接力弹层放宽写作区，后端 + 前端 + 测试）

- 需求：用户反馈两问题——① v0.34.0 补录散文后，接力正文里原本能识别的「国破山河在」不再自动关联；② 编辑弹层输入框被挤窄。
- 根因：`/verses/detect` 默认 `limit=12` 且命中满额立即 `return`，新补录的 4 句散文（寄蜉蝣/渺沧海/先天下/后天下）占了前排名额，靠后的整组杜甫《春望》被截断（实测 limit=12 仅 12 句、limit=30 得 23 句全中）。
- 修复：`scripts/poetry_search.py` detect 默认 12→30；`server/main.py` DetectBody 默认 12→30、上限 30→50。长段落引用全部识别，「国破山河在」恢复自动关联。
- 布局：接力弹层写作 `.field textarea` min-height 88→132px；`.detect-preview` 限高 112px（可滚动，不再重复全文撑爆弹层）；识别 chip 按 `poem_id` 去重合并（杜甫《春望》8 句→1 个，显示 ×8），chip 可点看全诗、× 删整组；全局 poem-look 捕获委托排除 button 点击避免误弹。
- 验证：浏览器实测弹层总高 899→738px、无横向溢出、textarea 86→130px、chip 23→12；`pytest` 148 例全过（新增 `test_detect.py` 2 例：默认不截断 + 上限放宽）。VERSION/changelog/API/HANDOFF 同步 0.34.1。

### v0.34.0（收录经典古文 · 散文名句可识别，后端导入 + 展示 + 测试）

- 需求：用户接力正文里「寄蜉蝣于天地，渺沧海之一粟」「先天下之忧而忧，后天下之乐而乐」两句没被识别，问是否因为没收录散文。排查确认原库 poem 表只有 shi 91 万首 / ci 2.1 万首、verse 表 976 万 shi 句 / 15.8 万 ci 句，**完全没有赋/文/记/序等散文**——数据源 chinese-poetry + Werneror 全是诗词，《前赤壁赋》《岳阳楼记》原文未收录（只命中后人题咏诗）。用户选择「精选经典名篇」方案。
- 根因机制：`/verses/detect` 按标点切段 + 滑窗 4~14 字，用 `verse.normalized_simple` **整行精确匹配**；库里诗句粒度是单个分句。散文只要按同样粒度切成短分句逐行入库即可命中。
- 语料：`scripts/classics_data.py` 精选 16 篇（前/后赤壁赋、岳阳楼记、醉翁亭记、小石潭记、记承天寺夜游、桃花源记、阿房宫赋、陋室铭、爱莲说、马说、师说、出师表、滕王阁序、六国论、登泰山记），覆盖赋/记/说/铭/序/论/表；全文录入、`split_classic_verses()` 按标点切短句并二次切分保证每行 ≤13 字（落进 detect 滑窗），「岳阳楼记」引用末尾语气词「乎」并入下句以确保「后天下之乐而乐」独立成行命中。文件在仓库内（data/ 被 gitignore）。
- 后端：`scripts/import_classics.py` 复用 import_poetry 的 stable_id/normalize/OpenCC，poem_id/verse_id 加 `wen_` 前缀避免与诗词碰撞，体裁写 rhythmic 字段，INSERT OR IGNORE 幂等、不动一行已有数据；`fetch_verse` 返回 kind/genre，`GET /verses/{id}` 透传。读取层无 kind 白名单，散文自动走 detect/search/全文/索引全链路。
- 展示：弹层诗名旁加淡朱砂 `.genre-tag`（赋/记/说…）与诗词区分、不引新颜色；树卡/索引卡/发现复用现成合句逻辑，散文短句天然兼容。
- 验证：真实库实测两句及「落霞与孤鹜齐飞」「醉翁之意不在酒」均精确命中并溯源正确篇目、搜索命中、全文 98 句完整返回、重复导入全跳过；`pytest` 146 例全过（新增 `test_classics.py` 3 例：两句 detect 溯源、全文+体裁、标题搜索）。VERSION/changelog/API 文档/HANDOFF 同步 0.34.0。原始 93.2 万行库零改动。

### v0.33.1（索引去重修正 · 繁简归一，后端去重 + 测试）

- 需求：意象索引页（边塞）出现重复诗——「单车欲问边，属国过居延。王维·使至塞上」连出两条。根因：同一首诗在库里存繁体刻本版与简体整理版（poem_id 不同，如使至塞上有「大漠孤煙直」繁体版与「长河落日圆」简体版），前端 `disp()` 转简后各自渲染出同一行；而所有去重用的 `normalize()` 不转繁简，按 poem_id/verse_id 更挡不住。
- 后端：`scripts/poetry_search.py` 新增模块级 `fold_key()`（t2s 繁转简 + NFKC + 去标点，OpenCC 实例复用），替换 `_dedupe_first_rows()`（作者页）与 `dynasty_overview()`（朝代页）的 `normalize()`；`server/clues.py` 的 `clue_overview()`（意象/情感页）与 `my_overview()`（我的诗路 poems）改为按 `fold_key(诗文开头)[:14]` 去重并从候选补足到 limit；`server/discover.py` 的 `associate_text()`（发现联想）同样按 `fold_key(content)` 去重。全部只改展示层，不改原始库。
- 验证：真实库实测意象边塞/月/思乡、作者王维/苏轼/李白、朝代唐、发现联想、我的诗路 poems 全部重复组归零，边塞 16→15（去掉那条繁简重复）；`pytest` 143 例全过（新增 `fold_key` 繁简归一、`_dedupe_first_rows` 繁简双版本去重、意象页源码去重断言）。VERSION/changelog/API 文档/HANDOFF 同步 0.33.1。

### v0.33.0（我的诗路 · 成就首页，后端聚合 + 前端 + 测试）

- 需求：小游戏数据变多后，核心问题是「展示哪些内容」——用户对自己写的东西最敏感，需要一进来就看到自己的成就、从某点切入继续写，形成「写得更多→展示更多→更愿写」的正循环飞轮。讨论后定案：登录首屏=成就首页、「我最近写的」打头、意象只取接力正文、一次做全、成就条用真实数字，布局照示意图。
- 后端：`server/clues.py` 新增 `my_overview(conn, user_id, db_path, ...)`——只读用户自己的数据（含起树外的接力），一次聚合：`stats`（有效节点数排除 deleted / 起树数 / 牵涉诗词按 poem_id 去重数）、`recent`（最近写的节点带所属树根诗名，供回树续写）、`poems`（牵涉诗词带 paragraphs 供一行化卡片）、`imagery`（只从接力正文用 extract_clues 聚合计数）。新增 `GET /api/v1/me/overview?recent_limit&poems_limit&imagery_limit`（需登录）。不改原始库。
- 前端：新增 `renderMyPath()`——成就条 `pathHero()`（真实数字+回馈语）、`pathRecentCard()`（我最近写的，点 `data-open-tree` 回树续写）、`pathClueChip()`（意象版图 chip，复用 `data-clue-kind`/`data-idx-kind` 全局委托进索引页）、「我牵涉的诗词」复用 `idxPoemCard()`（点 `data-verse-id` 看全文）。分段栏登录态三段「我的诗路/发现/我的手账」、未登录只有发现；`route()` 的 `/` 识别 `?tab=path/discover/journal`。样式 `.mp-*` 一套朱砂色、字号全走 `--font-scale`，不引新色。
- 验证：`pytest` 140 例全过（新增 `test_overview.py` 4 例：空用户/需登录/聚合正确含 deleted 排除与去重/limit 生效；`test_web.py` 加成就首页冒烟断言）。VERSION/changelog/API 文档/HANDOFF 同步 0.33.0。

### v0.32.2（索引卡断句修正，纯前端 + 测试）

- 需求：用户指出 v0.32.1 只做到了「不超过一行、接近一行」，没做到第三条「保持原来的节奏」——截图里诗句停在「花前人自乐，」逗号半句，再加一整句会超行。应在完整句边界收尾，保留前两句。
- 前端：`leadLines()` 累加单位从逗号级 `clause` 改为 `groupIntoLines()` 的完整语义句（。！？收尾）；加下一整句净字数超限就 break 停在前一句。三条原则同时满足：不超行、接近一行、断在完整句不留逗号半句。CSS 单行兜底不变。
- 验证：`pytest` 135 例全过。新增行为测试 `test_lead_lines_breaks_at_complete_sentence` 直接抽出 app.js 的 netLen/groupIntoLines/leadLines 用 node 执行，固化「行歌春满路，坐歌春满园。」案例与「收尾必须是。！？」断言，防回归到半句。VERSION/changelog/HANDOFF 同步 0.32.2。

### v0.32.1（索引卡一行化 · 意象卡带作者，纯前端 + 测试）

- 需求：索引卡诗句第一版铺满两行太长、更早一版只显示半句（如「飞花成阵。」）太短，取折中——所有诗句预览都控制在接近一行、不超过一行，同时保持原来的合句/分句节奏；意象/情感索引卡除诗名外把作者一起显示。
- 前端：`leadLines()` 重写为按完整分句累加净字数到 LIMIT=16 就停（停在分句边界，不切断、不折行，短句补足到接近一行、长句压到一行）；`.idx-card .vc-line` 加 `white-space:nowrap;overflow:hidden;text-overflow:ellipsis` 单行兜底（弹层看全文、树卡引用不受影响）。`idxPoemCard(item, withAuthor=false)` 加可选作者参数，意象页传 true 显示「作者 · 诗名」；作者页/朝代页/加载更多仍只显示诗名（`map((it)=>idxPoemCard(it))` 包一层避免下标误传）。
- 验证：`pytest` 134 例全过（更新 test_index.py 一行化断言 + CSS 兜底断言、意象卡作者断言；test_clues.py 意象索引项带 author 断言）。VERSION/changelog/HANDOFF 同步 0.32.1。

### v0.32.0（内容线索 · 自生长索引，后端提取 + 前端 + 测试）

- 需求：用户在接力里写下的内容本身也是天然索引——提到朝代/作者/意象（月亮、伤感、边塞）时自动成为可点线索，顺着自己写的东西往深处发散，符合自生长；这些线索与诗词索引要有区分但颜色不能杂。
- 后端：新增 `server/clues.py`——受控词典提取朝代/作者/意象（作者只认白名单+高频 ≥50 首，避开 3 万冷门名误命中；单字朝代需后接朝/代/诗/词/风/韵；近义归一去重；最长匹配不重叠；朝代作者最多 2、意象最多 2）；词表按库路径缓存。节点序列化 `build_nodes` 给每个 note 附 `clues`。新增 `POST /clues/extract`（预览）、`GET /clues/{kind}/{value}`（意象索引取名篇，经典锚点优先+意象联想，附 paragraphs）。
- 前端：树卡正文下方渲染 `#` 前缀淡朱砂 chip（正文一个字不动）；接力输入框停笔 0.6s 与诗句识别同节奏预览线索（所见即所得）；点朝代/作者进现有索引页、意象进新 `#/imagery/{value}` 页（骨架复用朝代页 + idxPoemCard）。视觉统一 accent 色系，靠形态（底色标签）而非颜色区分，不引新色。
- 验证：`pytest` 133 例全过（新增 test_clues.py 11 例：提取/归一/误报抑制/数量上限/API/节点携带）。VERSION/changelog/docs/HANDOFF 同步 0.32.0。

### v0.31.2（索引卡展示 2~3 句，纯前端 + 测试）

- 需求：作者页诗句卡片只显示一句（如「飞花成阵。」）太短，希望显示 2~3 句作为一段正文。
- 前端：新增 `leadLines(paragraphs)`——在 `groupIntoLines` 基础上取前 2~3 个语义句，短句取满 3 句、长句取 2 句（累计净字数预算 32，超过即停）；`idxPoemCard` 改用 `leadLines` + `clauseSpans` 渲染。`data-focus` 仍用原始首句，弹层高亮不受影响。
- 验证：`pytest` 122 例全过（新增 leadLines 取 2~3 句断言）；实测瑶池燕/意难忘/行香子取 3 句、念奴娇/水调歌头取 2 句。VERSION/changelog/docs/HANDOFF 同步 0.31.2。

### v0.31.1（索引去重修正，后端去重 + 测试）

- 需求：作者页出现同一首诗重复（两条念奴娇、两条水调歌头、两条定风波），标题略有差异。
- 根因：去重按 `poem_id`，但同一首诗在库里存多条 poem_id 不同的记录（完整句版/半句版/带小序版），前端合句后显示完全一样。
- 后端：新增 `_dedupe_first_rows(rows)`——规范化首句按前 4 字分桶，互为前缀视为同一首，保留首句最长、标题最简洁的一条；`author_poems` 与 `dynasty_overview.featured` 均应用（featured 保序内联去重）。
- 验证：`pytest` 121 例全过（新增 `_dedupe_first_rows` 前缀去重单测）；真实库苏轼 3945→3319 首、前 15 条无重复，唐精选无重复。VERSION/changelog/docs/HANDOFF 同步 0.31.1。

### v0.31.0（索引卡合句排版，纯展示层 + 测试）

- 需求：从作者页进入后，诗句卡片显示规则应与树卡一致——此前卡片直接取 verse 表 `line_no=0` 单行，数据源分段粒度不一，会出现「国破山河在，」这类半句（春望同诗有完整句版与分句版两条记录）。
- 后端：`_poem_repr` 增加 `paragraphs` 字段；`author_poems` 按 `poem_id` 分组保留开头 8 行；`dynasty_overview` 的 featured 用 `IN` 批量查补齐开头 8 行。接口仍匿名可用、分页与去重不变。
- 前端：`idxPoemCard` 改用与树卡同款 `groupIntoLines(paragraphs)` 合并成完整语义句 + `clauseSpans(line)` 分句整体换行；`data-focus` 保留原始 `first_line_simple` 保证点开弹层高亮定位；样式 `.idx-card .vc-line .clause{display:inline-block;white-space:nowrap}`。
- 验证：`pytest` 120 例全过（新增 `tests/test_index.py` 1 例断言索引卡复用合句规则 + paragraphs 字段）；真实库杜甫春望由「国破山河在，」合为「国破山河在，城春草木深。」。VERSION/changelog/docs/HANDOFF 同步 0.31.0。

### v0.30.0（朝代/作者索引，后端索引 + 前端索引页 + 测试）

- 需求：朝代、作者是天然索引点，应可点筛选诗词；点作者看其全部诗词并显总数、按规则排序；点朝代诗词太多，看怎么展示。用户拍板：名篇优先启发式、全量滚动加载、朝代页「诗人榜 + 名篇精选」。
- 数据约束：库内 `fame` 字段全为 0（无法按名气排）；朝代 27 种碎值（唐 10.7 万首、宋 30.8 万首，不能平铺）；作者有 idx_verse_author 索引、朝代有 idx_verse_dynasty_kind。
- 实现：
  - `scripts/poetry_search.py` 新增 `author_poems(author, offset, limit)`（一次取该作者 verse、Python 取每诗首句去重、排序后分页、带 total）与 `dynasty_overview(dynasty)`（poem 表 GROUP BY author 出诗人榜按作品数 + 朝代首句行排序出名篇精选、每位作者最多 2 首防独占、带 total/poet_count）。
  - 排序 `_fame_key`：`_FAMOUS_FIRSTLINES` 经典名篇首句种子表命中提权（49/50 能命中），再按规整度（剔《句》类辑佚残句/空题、含□校记噪文降权，标题干净+完整句+五七言句式优先）。实测苏轼前排定风波/念奴娇/水调歌头、唐代精选望月怀远/春望/春晓/清明/静夜思。纯展示层，不改库。
  - `server/main.py` 新增匿名路由 `GET /api/v1/authors/{author}?offset&limit`、`GET /api/v1/dynasties/{dynasty}`。
  - 前端：`bylineChips()` 把树卡 `drawTree()` 与弹层 `openPoemSheet()` 的朝代/作者署名渲染为可点 chip；全局委托点击跳 `/author/{名}` / `/dynasty/{名}`，从弹层点击先关浮层；新增 `renderAuthorIndex()`（标题+总数+诗词列表+加载更多）、`renderDynastyIndex()`（诗人榜 chip 网格+名篇精选）、`idxPoemCard()`；route() 加两分支。`styles.css` 补 `.idx-chip/.idx-head-txt/.idx-poets/.idx-poet/.idx-card`。
- 验证：`pytest` 119 例全过（新增 `tests/test_index.py` 7 例：API 结构/分页/去重/名篇排序/前端断言）；真实库苏轼 total 3945、唐 total 106802/5456 诗人/精选 24 首。docs/API 补 5a/5b 接口与详情，VERSION/changelog/两处断言/HANDOFF 同步 0.30.0。

### v0.29.0（树卡展示词前小序，纯前端渲染 + 测试）

- 需求：用户截图指出树卡详情（刘辰翁《桂枝香 寄扬州马观复》）标题/署名下直接是正文，看不到小序，要求「树卡和弹词都应该把小序加上」。弹层在 v0.28.0 已覆盖，本版补树卡。
- 实现：树卡 `drawTree()` 从 `rootVerse.prologue`（`/verses/{id}` 详情接口，v0.28.0 已返回该字段）取小序，在署名 `.meta` 与正文 `.root-poem` 之间插入 `.poem-sheet-prologue` 块，与弹层完全同款；无小序时 `prologueHtml` 为空串不渲染。
- 验证：`pytest` 112 例全过（新增 `test_web_tree_card_shows_prologue`，断言小序块位置在署名与正文之间）；真实库 `a5db339d46b3a76e` 经 `/verses/{id}` 返回标题「桂枝香 寄扬州马观复」+ 小序「时新旧侯交恶，甚思去年中秋泛月，感恨难言」。VERSION/changelog/两处断言/docs/HANDOFF 同步 0.29.0。

### v0.28.0（词前小序恢复展示，后端清洗 + 索引 + 前端展示）

- 需求：用户指出上一版把小序删错了——「小序要保留，所有诗词也该带上小序」，以苏轼《定风波》「三月七日沙湖道中遇雨……」为例。
- 根因：数据源把小序拼进 `title`；且同一首词存两条——`744697e2`（title 带完整小序）与 `c61e5b1`（只有「定风波」，即截图命中版）。上版 `clean_title` 把小序连标题一起截掉，且带小序版标题被截成「定风波 三月七日沙湖道中遇雨」。
- 实现：
  - `scripts/poetry_search.py` 新增 `split_title(raw)->(正题,小序)`：空格后首段净字数≥7 视为小序整体，否则短题目并入正题、句号后才是小序；`clean_title` 改为取正题。修正带小序版标题误截。
  - 新增小序索引 `build_prologue_index(db_path)`：扫描 `title LIKE '% %' AND '%。%'` 约 3000 条，提取小序建 `{(作者,首句指纹):小序}` 内存缓存（0.17s）；`prologue_for()` 给任何版本补齐。
  - 读取出口补 `prologue`：`db.py` fetch_verse/fetch_poem（优先本条 title 自带、缺失查索引）、`main.py` get_verse 与 `_search_verses`；poem 表不改。
  - 前端 `web/app.js` 诗笺弹层 `openPoemSheet` 在署名与正文间插入 `.poem-sheet-prologue`（`web/styles.css` 小字 11px、灰色、浅底、左竖线）。
- 验证：`pytest` 111 例全过（新增 `test_split_title` 参数化 + `test_prologue_index_fills_duplicate_version`）；真实库两种定风波版本均返回标题「定风波」+ 完整小序。VERSION/changelog/两处断言/docs/HANDOFF 同步 0.28.0。

### v0.27.0（标题识别修正，后端清洗 + 测试）

- 需求：用户发现某词标题显示成「桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言」，识别有误；正确应为「桂枝香 寄扬州马观复」，后半是词前小序。
- 根因：数据源（chinese-poetry 校勘本）把正题 + 词前小序/版本校记直接拼进 `title` 字段；约 1 万条含句号或括号。全库 93.2 万首，不改原始库。
- 实现（`scripts/poetry_search.py` 定义 `clean_title()`）：反复剥去全/半角括号、`〖〗`、`[]` 内的校勘注记（兼容嵌套），截去中文句号引出的小序，strip 收尾；空结果回退原始标题。套用到全部 title 出口——`poetry_search.py` 的 search/suggestions/detect/by_authors/imagery/get_poem（`title`+`title_simple`）、`server/db.py` 的 fetch_verse/fetch_poem、`server/discover.py` 两处直读。前端数据全来自 API，无需改动。
- 验证：`pytest` 105 例全过（新增 `test_title_clean.py` 参数化测小序/校记/嵌套/正常标题/短标题，`test_read.py` 用脏 title 落临时库验证 verse/poem 读取出口清洗且库里原始数据不变）。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.27.0。

### v0.26.0（正文分段归一化 · 合句排版，纯前端）

- 需求：用户反馈沁园春/桂枝香这类词因数据源按分句分段，正文被拉成一长列、偏左难看；希望像石壕吏那样 2~3 句一排。新增规则：**不能漏一两个字在下一行**。
- 根因：poem.paragraphs 分段粒度不统一——有的整句一段（`暮投石壕村，有吏夜捉人。`），有的分句一段（`北国风光，`/`千里冰封，`/`万里雪飘。`）。一个段落一行，导致后者被拉长。
- 实现（`web/app.js`）：
  - 新增 `netLen()`（去标点净字数）与 `groupIntoLines(paragraphs)`：所有段落拼合后按终止标点 `。！？` 切成语义句（分号不断句），让每排容纳 2~3 分句；净字数≤2 的孤句并入相邻句（首句并入后句），叠字体（通篇皆短句）保留原样——落实「不漏一两个字单独成行」。
  - `clauseSpans()`：净字数≤1 的极短分句并入前一分句，避免窄屏换行时一两个字掉行。
  - 三处正文渲染统一调用 `groupIntoLines()` + `clauseSpans()`：树卡 `poemLines`、全诗弹层 `lines`、发现页 `libraryCard`；高亮用合并后整句 `sameLine` 判断 → 整句标红。
- 验证：`node --check` 通过；`pytest` 90 例全过（新增 `test_web_group_into_lines` 抽取源码函数在 node 真实执行，锁合句结果/分号不断/孤句并入）；浏览器实测沁园春·雪（分句段）与石壕吏（整句段）均 2~3 分句一排、整句标红、无孤字行。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.26.0。

### v0.25.4（根治 .seg 类名污染，纯前端）

- 需求：用户指出 `.seg` 类名污染已影响两次（字号 11.5px、颜色灰黑），要求根治并排查其他类似隐患。
- 排查结论：`.seg` 是唯一真隐患——它是首页分段栏按钮的裸类名（`font-size/color/padding/letter-spacing/flex` 等全局生效），而 `clauseSpans()` 给诗句分句也用了 `class="seg"`，两个不同语义共用类名导致全局样式渗漏。其余通用类名安全：`.l/.hi/.t/.a` 均带父级限定（`.poem .l` 等）且语义相同、无裸定义；`.on` 是各组件配对的 BEM 修饰符；`.hit/.cmt/.btn` 为单一语义组件。
- 实现：`web/app.js` 的 `clauseSpans()` 由 `class="seg"` 改为专属 `class="clause"`；`web/styles.css` 选择器 `.poem-sheet-lines .l .seg` 改为 `.l .clause`，去掉 `font-size:inherit;color:inherit` 补丁（专属类名天然继承父级），保留 `display:inline-block;white-space:nowrap` 的整体换行功能。分段栏 `.seg` 保持独立不动。
- 验证：`node --check` 通过；`pytest` 89 例全过（改为锁 `class="clause"`、无 `.poem-sheet-lines .l .seg`、无裸 `.clause` 规则）；浏览器实测弹层高亮真文字朱砂 rgb(168,80,58) 加粗 14px、普通句灰色 rgb(107,98,90) 14px、分段栏按钮仍 11.5px 独立正常、无 console 错误。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.25.4。

### v0.25.3（修复弹层高亮句显示为黑字，纯前端）

- 需求：用户指出截图里弹层那句高亮诗句看着还是黑色，怀疑有其他样式影响。
- 根因：弹层诗句经 `clauseSpans()` 拆成 `<span class="seg">`，真正显示文字的是 `.seg`；全局 `.seg{color:var(--ink-2)}`（分段栏按钮用的灰色 rgb(107,98,90)）盖掉了父级 `.l.hi` 的朱砂色。v0.25.2 只改了父级 `.l.hi` 与 `.seg` 的字号继承，漏了颜色继承。
- 实现：`styles.css` 的 `.poem-sheet-lines .l .seg` 由 `font-size:inherit` 改为 `font-size:inherit;color:inherit`，让分句跟随父级颜色（普通行仍灰、高亮行朱砂）。
- 验证：`node --check` 通过；`pytest` 89 例全过（seg 断言补锁 color:inherit）；浏览器实测弹层高亮真文字 `.l.hi .seg` color rgb(168,80,58)、加粗 600，与树卡高亮真文字逐项一致。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.25.3。

### v0.25.2（弹层高亮与树卡完全一致，纯前端）

- 需求：用户澄清——弹层里标红诗句的格式要和树卡标红诗句**完全一样**，两个地方完全一致；v0.25.1 恢复淡红底+竖线是对需求的误读。
- 实现：`styles.css` 把 `.poem-sheet-lines .l.hi` 改回与 `.root-poem .l.hi` 逐字一致的单行写法 `.l.hi{color:var(--accent);font-weight:600}`，去掉淡红底 `#f7ebe6`、朱砂竖线、padding/margin/border-radius。其余统一排版不动。
- 验证：`node --check` 通过；`pytest` 89 例全过（`test_web_poem_sheet_layout_matches_root_card` 高亮断言改为锁两处逐字一致）；浏览器实测树卡与弹层高亮 color rgb(168,80,58)、加粗 600、背景透明、竖线 0px、内边距 0px 逐项一致。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.25.2。

### v0.25.1（弹层标红保留，纯前端）

- 需求：v0.25.0 把弹层高亮句改成和树卡一样的纯朱砂加粗、去掉了淡红底+朱砂竖线；用户当时要求排版统一归统一，但弹层里那句原本标红的诗句要保持标红（**后经澄清，v0.25.2 已改为与树卡完全一致**）。
- 实现：`styles.css` 把 `.poem-sheet-lines .l.hi` 从 `color:var(--accent);font-weight:600` 恢复为朱砂加粗 + 淡红底 `#f7ebe6` + 左侧 2px 朱砂竖线 + padding/margin/border-radius。其余排版（居中朱砂诗名、无书名号、署名居中、虚线分隔、行距 1.8）不动。
- 验证：`node --check` 通过；`pytest` 89 例全过（`test_web_poem_sheet_layout_matches_root_card` 高亮断言反转为锁住标红底纹）；浏览器实测高亮句 color rgb(168,80,58)、底色 rgb(247,235,230)、2px 朱砂竖线、9px 左内边距均到位。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.25.1。

### v0.25.0（诗卡排版统一 · 诗名去书名号，纯前端）

- 需求：标题与正文字号已统一（18px/14px），用户要求把接力弹层的行距和排版格式统一到与树卡一致，且诗名标题统一不加《》。
- 实现（标杆为树卡 `.root-card`）：
  - 题头 `.ps-head` 居中；`.poem-sheet h3` 由黑色左对齐改为朱砂色居中、margin-bottom 8px、opacity .9（对齐 `.root-card .poem-title`）；`.poem-sheet-meta` 居中、行距 1.6。
  - 正文 `.poem-sheet-lines` 去独立底色卡片（原 `#fffdf9`+边框+圆角），改 `border-top:1px dashed var(--line)` 分隔（对齐 `.root-poem`）；`.l` 行距 1.95→1.8、颜色 `#4a433d`→`var(--ink-2)`。
  - 高亮 `.l.hi` 去淡红底 `#f7ebe6` 与朱砂竖线、改纯色加粗（与树卡一致）。v0.25.1 曾一度恢复标红底纹，v0.25.2 又改回与树卡完全一致。
  - 树卡标题渲染 `titleText` 去书名号：`《${disp(poemTitle)}》` → `disp(poemTitle)`；弹层标题本就是纯诗名，无需改。署名行「作者《诗名》」属引用格式，非标题，保留。
  - 保留：长句整体换行的 `.seg`、正文滚动 `max-height:54vh`、起树/关闭按钮。
- 验证：`node --check` 通过；`pytest` 89 例全过（新增 `test_web_poem_sheet_layout_matches_root_card` 锁排版对齐与去书名号）；浏览器实测两处标题均为「石壕吏」居中朱砂 18px、正文行距均 25.2px（14×1.8）、弹层正文无底色+虚线分隔。高亮底纹在 v0.25.1 恢复。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.25.0。

### v0.24.9（同类字号统一 · 修复弹层诗句偏小，纯前端）

- 需求：用户发现截图里全诗弹层正文看着比树页诗卡更小，尽管代码上弹层 16px > 诗卡 14px。要求排查原因，随后确认「诗正文统一 14px、诗名标题统一 18px」。
- 根因：`clauseSpans()` 把弹层每句拆成 `<span class="seg">`，而分段栏按钮的全局 `.seg` 定义了 `font-size:11.5px`，层叠覆盖了父级 `.l` 的 16px——眼睛实际看到的是 11.5px 分句。浏览器 getComputedStyle 实测确认：父级 16px、`.seg` 实际 11.5px。
- 实现：`styles.css` 给 `.poem-sheet-lines .l .seg` 加 `font-size:inherit` 跟随父级；诗正文类（`.root-poem .l`/`.poem-sheet-lines .l`/`.poem .l`/`.vc-line`）统一 `calc(14px * var(--font-scale))`；诗名标题类（`.poem-sheet h3`/`.root-card .poem-title`/`.poem .t`/`.sheet h3`/`.sheet-head b`）统一 18px；署名/来源行（`.poem .a`/`.vc-meta`/`.poem .from`）统一 11px。未动顶栏站名、主题大标题、分组小标题等功能层级字号。
- 验证：`node --check` 通过；`pytest` 88 例全过（`test_web_poem_font_sizes_bumped` 改为锁 14px/18px/inherit）；浏览器实测弹层 `.seg` 从 11.5px→14px、树页诗卡 14px、两处诗名均 18px，分句整体换行与高亮竖线正常。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.9。

### v0.24.8（全诗正文字号再放大，纯前端）

- 需求：用户截图接力里点开的全诗弹层，要求正文再大一点点。
- 实现：`styles.css` 的 `.poem-sheet-lines .l` 基准 `font-size` 由 `calc(15px * var(--font-scale))` 改为 `calc(16px * var(--font-scale))`，仍接入全局缩放系数。
- 验证：`node --check` 通过；`pytest` 88 例全过（`test_web_poem_font_sizes_bumped` 断言改为 16px）；浏览器实测弹层正文 16px、分句整体换行正常、高亮朱砂竖线正常。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.8。

### v0.24.7（我的页新增字号调整，纯前端）

- 需求：在「我的」页增加字号调整，可手动用加号/减号整体调整，注意同比例增减。
- 实现：`styles.css` 的 `:root` 增加 `--font-scale:1`，115 处 `font-size:Npx` 全部批量改为 `font-size:calc(Npx * var(--font-scale))`（含 `!important` 一处保留）；行高多为倍数自动随字号缩放，两处图标固定 px 行高不动。`app.js` 顶部加 `FONT_SCALES=[0.85,0.92,1,1.08,1.16,1.25]` 与 `FONT_LABELS`，`session.fontStep` 读 `shici.fontStep`（默认第 2 档=1），`applyFontScale()` 写根变量并刷新档位标签、`adjustFontScale()` 边界夹取 + 持久化 + toast；「我的」页登录/未登录态都插入 `fontScaleRow()`（图标 + 字号/全站同比例增减 + 减号/档位/加号），`bindFontScale()` 绑事件并即时应用。字号缩放只改字号、不动间距布局。
- 验证：`node --check` 通过；`pytest` 88 例全过（新增 `test_web_font_scale_control` 锁住所有 font-size 走缩放系数 + 控件存在，`test_web_poem_font_sizes_bumped` 改为 calc 形式断言）；浏览器实测档位 1→1.16 时 me-label 字号 14px→16.24px（同比例）、刷新持久化、减到底停 0.85、无 console 错误。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.7。

### v0.24.6（补全对仗上半句 · 全诗字号放大，纯前端）

- 需求：用户给两张截图——手账半句补全要从「亡，百姓苦」往前也补全，形成完整对仗「兴，百姓苦，亡，百姓苦。」；树页诗卡与全诗弹层的诗词全文部分字号稍微调大。
- 实现：`completeVerse()` 由「仅往后拼到终止标点」改为「往后拼到终止标点 + 往前把同属一个复句的上半句也拼上」——往前循环只要上一句未以终止标点收尾就整句接到开头，直到遇终止句或到头；seed「亡/兴/百姓苦」均补成「兴，百姓苦，亡，百姓苦。」。`styles.css`：`.root-poem .l` 12px→14px（行高 1.75→1.8）、`.poem-sheet-lines .l` 13.5px→15px（行高 1.9→1.95）。
- 验证：`node --check` 通过；`pytest` 87 例全过（新增 `test_web_complete_verse_backward` 在 node 里真实执行源码函数锁住对仗补全，`test_web_poem_font_sizes_bumped` 锁住两处字号）；浏览器实测 `.root-poem .l`=14px、`.poem-sheet-lines .l`=15px，弹层分句整体换行正常。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.6。

### v0.24.5（手账页精简 · 半句补全，纯前端）

- 需求：手账页红色太多（用户："只需要诗句是红色"）；删「全部/公开/私密」筛选、诗句前星号❋、「我的诗词手账」标题；诗句不要出现「北国风光，」这类半句带逗号，要补全到一句。
- 实现：`renderJournal` 删 `sec-title`、`[data-filter]` 组及 state.visibility 相关逻辑（排序 `data-sort` 保留）；`.node .seed::before` 星号删除；`.segbar`/`.seg.on`/`.chip-btn.on` 三处选中态由 accent 红改中性 `var(--line)`/`var(--ink)`，诗句 `.node .seed` 保留 accent 红。新增 `completeVerse(seed, paragraphs)`：当 seed 不以终止标点结尾时，用所属诗 `rootVerse.poem.paragraphs`（否则树根 `root.paragraphs`）从该句往后拼到 `。！？；`，`journalCard` 显示补全文本、`data-focus` 仍用原 seed 以便看全诗定位原句。
- 验证：`pytest` 85 例全过（新增 `test_web_journal_minimal_and_complete_verse`）；浏览器实测 4 句补全正确（`北国风光，千里冰封，万里雪飘。`/`暮投石壕村，有吏夜捉人。`/`百姓苦，亡，百姓苦。`/`二十四桥明月夜，弭兰桡。`），标题/筛选/星号消失，诗句红 `rgb(168,80,58)`、排序 chip 中性 `rgb(43,38,34)`、segbar 中性，无 console 错误。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.5。临时验证账号与树已删，库里只剩用户真实账号。

### v0.24.4（发布网关鉴权兼容修复，后端）

- 需求：重新发布 v0.24.3 后，浏览器实测诗库首页流 `/discover` 返回 401、卡片加载失败（"token 无效"）。本地无头 200、带平台式 Authorization 头 401，确认是发布网关注入了非 `dev_` 的 Authorization 头。
- 根因：`server/auth.py` 的 `_extract_token()` 对"有 Authorization 头但非 dev_ 且无 query/cookie 兜底"直接抛 401。网关注入的平台头命中此分支，导致匿名可用的 discover/get_tree 也 401。
- 修复：`_extract_token()` 改为降级返回 None（视为匿名）——匿名端点可用；需登录端点经 `require_user()` 仍抛 401；形状为 `dev_xxx` 但用户不存在的 token 仍在 `resolve_token()` 判 401。`tests/test_auth_proxy.py` 新增 `test_bad_header_degrades_to_anonymous_on_open_endpoints`（坏头下 discover 200、公开树读按 404 而非 401）。
- 验证：`pytest` 84 例全过；本地新进程坏头 discover 200 / 无头 200 / 坏头 me/trees 401。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.4。**注意：这是 server/*.py 改动，必须重新发布让进程重载。**

### v0.24.3（诗库卡片极简 · 一屏看更多，纯前端样式）

- 需求：用户截图反馈诗库页提示信息太多，要求大幅删去「今日为你而选」、订阅苏轼栏、「为你精选·月」「因为你订阅了苏轼」理由、「看全文/以此起树/大家在聊」操作提示；卡片只保留诗句一行与作者《诗名》，诗句再小一点、卡片更紧凑以放更多。
- 前端：`feedLayout()` 删掉 `.sub-bar`（订阅 chips + ＋订阅）、`.sec-title`（今日为你而选 + feed-source）、`.lib-hint`，只留 `#feed-body`；`loadFeed()` 删 `#feed-source` 引用；`verseCard()` 删 `reason` 三种理由与 `.vc-acts` 三操作，只留 `.vc-line`（诗句，data-verse-id 看全诗）+ `.vc-meta`（作者《诗名》），卡片 `data-start-verse` 点空白起树的交互保留。样式 `.verse-card` padding 14/16/11→10/14/9、圆角 12→10、margin-bottom 9→7；`.vc-line` 字号 17→15px、行高 1.8→1.6；`.vc-meta` margin 收紧。后端订阅/发现/联想接口与 `openSubscriptionSheet` 均保留（仅移除诗库页入口）。
- 验证：`pytest` 83 例全过；`node --check` 通过；浏览器实测提示信息清零、卡片只两句、一屏 6 张、15px、无 console 错误。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.3。

### v0.24.2（版本记录修复 · 我的页更精简）

- 需求：用户截图反馈「版本记录」页最新仍是 v0.23.0，而「检查更新」显示已最新 v0.24.1；并要求「我的」页去掉重复的「版本记录」按钮，只保留「检查更新」。
- 根因：线上 `sites` 发布实例是常驻 uvicorn 进程，`VERSION` 文件为运行时实时读取（`app_version()` 每次读文件→0.24.1），但 `server/changelog_data.py` 的 `RELEASES`/`latest_version()` 在进程启动时 import 一次即固化——发布实例 22:22 启动早于 22:50 的 changelog 改动，故列表停在 v0.23.0。修复：**必须重新发布重启进程**才能让模块重载；仅改静态文件（web/）因 `StaticFiles` 实时读盘可即时生效，但 Python 模块改动不行。这是后续发版注意点：凡改 server/*.py 都要重新 publish。
- 前端：`renderMe()` 未登录态把「版本记录」链接换成 `#update-card` 并补调 `checkForUpdate(myEpoch)`；登录态删掉 `row(ME_ICONS.version,'版本记录',...)` 一行；删除失去引用的 `ICON_VERSION` 常量。版本记录页 `#/changelog` 保留为落地页，点「检查更新」仍跳入。
- 验证：`pytest` 83 例全过；`node --check` 通过；重新发布后线上 `/changelog` 的 latest_version 与 releases 顶部应均为 0.24.2。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.2。

### v0.24.1（诗笺改清爽读本 · 长句智能换行，纯前端样式）

- 需求：用户反馈 v0.24.0 诗笺「字体太大、太丑」，要求先出 3 版方案看、不动代码；对比 A 清爽读本 / B 素雅诗笺 / C 文人小笺后选 A，并补充「长句一排放不下要自动放下一排」（如「高处不胜寒」不应被拆散）。
- 前端：`web/styles.css` 把 `.poem-sheet` 系列改为清爽读本——标题无衬线 18px 左对齐、作者小灰字、正文 13.5px 行高 1.9 左对齐、去掉描金角花与闲章，当前句朱砂竖线 + 淡底 `.l.hi`。`web/app.js` 新增 `clauseSpans()`：先 `disp()` 整行（避免拆开破坏短语级异文归一化），再按中文标点 `[，。！？；、]` 切分，每句包成 `<span class="seg">`（CSS `inline-block;white-space:nowrap`），窄屏一排放不下时整句挪到下一行而不拆散词组；`openPoemSheet()` 改用 `clauseSpans()` 渲染并移除闲章 span。
- 验证：`pytest` 83 例全过；`node --check` 通过；浏览器真实交互无 console 错误；320px 窄屏实测「我欲乘风归去，又恐琼楼玉宇，高处不胜寒。」在逗号处整体换行、「高处不胜寒」完整不拆分（行高 34→68px）。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.1。

### v0.24.0（诗笺焕新 · 排版更雅致，纯前端样式）

- 需求：用户截图反馈诗词显示太丑，要求对排版、字体、间距、颜色做大幅度优化，更精美。
- 前端：`openPoemSheet()` 的全诗弹层 HTML 加题头容器 `.ps-head` 与页末闲章 `.ps-seal`；`web/styles.css` 重写 `.poem-sheet` 系列样式——标题居中宋体大字（23px、字距 4px、宋/仿宋字体栈）、作者朝代金色 + 两侧渐隐细线题款、笺纸宣纸渐变 + 内描金边框 + 四角描金角花、诗句宋体居中（17px、行高 1.9、字距 1.5px、墨色），当前句朱砂色加粗 + 淡朱砂衬底（去掉原「「」」括号）、闲章末行右下钤印。接口与数据不变，向后兼容。
- 验证：`pytest` 83 例全过；`node --check` 通过；浏览器实测《石壕吏》全诗弹层，标题/题款/诗句/高亮/闲章/底栏均正常、无重叠错位。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.24.0。

### v0.23.0（以诗会友：订阅 + 意念匹配，诗库页改入口大厅）

- 需求：用户认为诗库页空、诗作展示弱；希望小应用能「自生长、引导型、以诗会友」——一个想法引申出很多想法；一个想法本身没有诗句，也能匹配到相通的诗（比字面/detect 更进一层的诗词匹配）；希望能订阅喜欢的诗人（苏轼）的经典名篇直接显示。方向经讨论后由 agent 拍板实现。
- 后端：`server/discover.py`（新）——意象词典 `IMAGERY_LEXICON`、`IMAGERY_ANCHORS`（意象→经典名句锚点）、`AUTHOR_ANCHORS`（名家→代表作锚点）；`VerseIndex` 新增 `by_authors()`（走 author 索引 + 标题干净启发式）与 `associate()`（仅意象标签、exact/prefix/contains 索引路径，不跑 FTS5 模糊，毫秒级——早期版本对白话每个二字词跑 search 叠加到 71s，已修）。接口：`POST /api/v1/verses/associate`（白话→联想诗，带 `reason`/`reason_kind`）、`GET /api/v1/discover`（订阅推荐 + 冷启动精选，匿名可用）、`GET/POST/DELETE /api/v1/subscriptions`（需登录，幂等）。`db.py` 新表 `subscription(user_id,kind,value,created_at)`（PK 三列 + 索引，init_schema 自动建）。全库 fame 恒 0，推荐靠经典锚点（已用真实库验证 李白/苏轼/杜甫/王维 等名篇精确命中），按 poem_id + `normalized_simple`[:5] 去重。
- 前端：`renderLibrary()` 重写——空查询为「入口大厅」（订阅 chips + ＋订阅 + 今日为你而选诗笺流 + 意念提示）；有查询为检索结果 + 意念相合区（把同一段输入当想法调 associate，不新增输入框）。诗笺 `verseCard()` 大字诗句 + 出处 + 看全文/以此起树/大家在聊三个动作；`openSubscriptionSheet()` 诗人/意象预设 chips + 自定义诗人输入，点选即增删订阅并刷新。样式 `.verse-card/.vc-*/.sub-*/.lib-hint`。长句/带标点输入判定为「想法」，`fuzzy:false` + 降 limit 避免长句检索卡顿（实测 4.7s→1.5s）。
- 验证：`pytest` 83 例全过（新增 `tests/test_discover.py` 7 例：匿名精选、订阅需登录、增删幂等、非法校验、发现用订阅、意念联想命中/空命中；`tests/test_web.py` 新增入口大厅静态断言）；`node --check` 通过。真实库：匿名精选 6 条全为名篇、意念匹配「今晚月色真好有点想家」→明月几时有/举杯邀明月/海上生明月等、均 <0.05s。浏览器实测大厅与意念联想流程无 console 错误。

### v0.22.0（接力可编辑 + 输入入口收敛 + 页面紧凑，后端 + 前端纯静态）

- 需求：用户反馈接力的内容需要能编辑；两张手机截图里共有 4 个输入入口（顶栏搜索、手账「起一棵新树」、诗库想法 textarea + 按钮、诗库空态热词）太多，只保留一个；整体页面偏散，要更紧凑、字体更小。
- 后端：新增 `NodePatchBody`（`content` + `verse_links`）与 `PATCH /api/v1/nodes/{node_id}`——仅作者本人可改正文与文字内诗句关联，类型/锚点/父节点保持不变；复用 `sanitize_verse_links()` 按新正文重新校验位置与 verse_id；成功返回 `{node, tree}`（同创建），并刷新 tree.updated_at。非作者 403、匿名 401、不存在 404、已删 409、note 空内容 400。`build_nodes()` 的 `permissions` 新增 `can_edit`（作者且未删除）。接口向后兼容，不动旧数据。
- 前端：`leafCard()` 的「···」菜单加「编辑」（`data-act="edit"`，仅 `perms.can_edit` 显示）；`bindTreeActions()` 处理 edit 调用 `openReplySheet({editNode})`。`openReplySheet()` 支持编辑态：标题「编辑接力」、回填正文与 `verse_links` 预览、锚点用节点自身、提交走 PATCH（不传 type/parent/anchor）。输入收敛：删手账「起一棵新树」入口、诗库想法 textarea/按钮/terms、诗库空态热词；删死代码 `renderNew()`/`renderSuggestions()`；只留顶栏全局搜索一处输入。样式：全局减小 padding/margin、卡片圆角与字号（顶栏、页边距、节点/诗卡、评论、表单、弹层、底栏等）。
- 验证：`pytest` 75 例全过（新增 `tests/test_nodes.py` 3 例：编辑正文+verse_links/锚点不变、越权与非法校验、非法关联过滤；`tests/test_web.py` 新增静态断言：编辑钩子 + 单一输入）；`node --check` 通过。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.22.0。

### v0.21.0（一段话里逐句关联全诗，后端 detect + 前端编辑/阅读）

- 需求：用户一段话里引用多位诗人的句子（李白「天生我材必有用」、曹操「对酒当歌，人生几何」、苏轼「竹杖芒鞋轻胜马」），不想再去第二个框单独搜索匹配；要求一句话里不同作者的诗句分别关联全诗、颜色标出、点开看全诗，并探讨编辑期如何关联。方案经确认：纯文本+识别预览条、统一朱砂色虚线、提供取消/改挂入口、手动关联入口放到长按诗句上。
- 后端：`VerseIndex.detect(text)`——按标点切段、段内滑窗整句精确匹配（4–14 字，含异文别名）、剥前导口语虚词（又/念/说…）、同句多诗按内置 `_AUTHOR_RANK` 名家优先级选著名的一首；因全库 fame 恒为 0（Werneror 源无排名），改名家表确定性排序。新接口 `POST /api/v1/verses/detect` 返回带 `start`/`end` 的诗句注释。`node` 表加 `verse_links TEXT NOT NULL DEFAULT '[]'`（`db.py` init_schema 有旧库 ALTER 迁移）；`NodeCreateBody.verse_links` 经 `sanitize_verse_links()` 白名单+位置+verse_id 存在性校验后入库；`build_nodes()` 经 `_verse_links()` 容错解析回读。
- 前端：`openReplySheet()` 的 textarea 停笔 500ms 调 detect，`renderDetect()` 把命中片段包成 `.vlink.poem-look`（朱砂虚线，点看全诗复用全局委托），下方 chip 条可点 × 取消、+ 手动关联；`openManualLink()` 搜诗改挂，长按 span 550ms 触发（捕获委托用 `data-held` 抑制后续弹层）；提交时带 `verse_links`。阅读态 `leafCard()` 用 `renderLinkedText()` 按 links 高亮正文，点击走既有全诗弹层。样式 `.vlink`/`.verse-detect`/`.detect-*`。
- 数据：`verse_links` 为可选字段、旧节点缺省 `[]`，向后兼容，不动已有树/账号。
- 验证：`pytest` 71 例全过（新增 `tests/test_detect.py` 4 例：多句识别/位置、短片段不误判、空文本校验、verse_links 存取与非法过滤；`tests/test_web.py` 新增静态断言）；`node --check` 通过。真实库 detect：「天生我材必有用→李白将进酒、对酒当歌→曹操短歌行、人生几何→曹操短歌行、竹杖芒鞋轻胜马→苏轼定风波、举头望明月→李白静夜思（异文）」全部正确。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.21.0。

### v0.20.1（修正跨句命中的标红句，纯后端检索）

- 需求：用户截图反馈搜「兴，百姓苦」时结果卡片标红的却是首句「峰峦如聚」，明显不相关。
- 根因：前端 `libraryCard`/`openPoemSheet` 用检索结果的 `content`（展示载体句）在全诗里定位标红；后端旧 `_poem_carrier()` 在「无单句完整包含 q」时回退到首句，导致跨句命中（「兴百姓苦」在「兴，」「百姓苦，」两句里都不连续）错标首句。
- 方案：`_poem_carrier()` 改为三级选句——①完整包含 q 的单句；②跨句片段：与 q 最长公共子串（`_lcs_len()`）最长的句子（平手取靠前句，≥2 字重合）；③兜底首句。真实库「兴，百姓苦」载体句由「峰峦如聚，」修正为「百姓苦，」。接口契约与前端均不变。
- 验证：`pytest` 66 例全过（新增 `tests/test_fts_search.py::test_cross_line_carrier_is_relevant_not_first_line` 回归断言）；`node --check` 通过。真实库接口与浏览器截图实测：搜「兴，百姓苦」标红句为「百姓苦，」「百姓苦。」，「峰峦如聚」不再标红。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.20.1。

### v0.20.0（整诗全文与多字段检索，后端 + 数据索引）

- 需求：用户反馈检索太严格——「兴百姓苦」「兴，百姓苦」都搜不到（库把「兴，」「百姓苦，」切成两句，单句无法命中跨句组合）；要求标点不敏感、可按诗名/作者/朝代等多种方式查，输入关键词自动触发。
- 方案：新增整诗全文 FTS5（trigram）索引——`scripts/poem_fts.py`（`rebuild()` 从 poem 表重建，标题/作者/朝代/全诗分列、繁转简、去标点、全诗连写）。`VerseIndex` 初始化检测 `poem_fts` 表，缺失时优雅降级到原单句检索。查询串先 normalize（去标点 + 繁转简），`_fts_rows()` 按字段检索（标题>作者>朝代>全诗），`_add_fulltext()` 取命中诗的最佳句作载体（优先含 q 的句，否则首句），match 标注 `title`/`author`/`dynasty`/`fulltext`。有 FTS 命中即短路，跳过昂贵的 contains/fuzzy 全表扫描。CLI 直运行时导入 `poem_fts` 用同目录兜底。
- 数据：生产库已构建索引，`data/poetry.db` 4.0G→4.9G（索引约 900MB），93.2 万首全索引。索引随 db 被 gitignore，换环境需跑 `.venv/bin/python scripts/poem_fts.py --db data/poetry.db`（约 3 分钟）；导入新诗后也须重建索引。
- 前端：`MATCH_LABEL` 新增中文标签（诗名/作者/朝代/全诗）。搜索框本就 320ms 防抖自动查询，无需改触发。
- 验证：`pytest` 65 例全过（新增 `tests/test_fts_search.py` 4 例：跨句/标点不敏感/多字段/API）；`node --check` 通过。真实库实测：「兴百姓苦」「兴，百姓苦」均命中张养浩《山坡羊·潼关怀古》（标注「全诗」，约 1.5s），「张养浩」「元」「潼关怀古」按字段命中。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.20.0。

### v0.19.1（树根标题去冗余，纯前端静态资源）

- 需求：树根卡片标题区只需显示诗名《石壕吏》，删去重复展示的大字引用句（该句已作为全诗首句在下方标红）。
- 改动：`web/app.js` 删除 `.qt` 大字引用句渲染；诗名标题加 `poem-look`/`data-verse-id`/`data-focus`/`title="查看全诗"`，承接查看全诗入口（功能不倒退）；`titleText` 在无独立诗名时以首句兜底。`web/styles.css` 删 `.root-card .qt` 死样式（`.poem-look` 自带手型指针）。`tests/test_web.py` 加回归断言：不再渲染 `class="qt poem-look"`、标题带 `poem-look`、样式无 `.root-card .qt`。
- 验证：`pytest` 61 例全过（当时）；`node --check` 通过。VERSION / changelog / 两处版本断言 / docs/API.md / HANDOFF 同步为 0.19.1。后端接口与数据库不变，纯静态改动重启后实时生效。

### v0.19.0（诗词库全量扩充 + 检索提速，数据 + 后端）

- 背景：用户反馈《山坡羊·潼关怀古》（元·张养浩）搜不出来，要求「大范围扩充，越全越好，小学/中学/高中/大学常见诗、日常名句、名家作品都要」。根因：原库只有唐(5.7万)+宋词(2.1万)+近现代(2.8万)=10.7 万首，完全没有元代等朝代。数据源其实早已缓存在 `~/.cache/shici/werneror-poetry`（全朝代约 85 万首），只是 v0.10.0 时按「手机端发布不现实」的判断只导了近现代。
- 落地·数据：`.venv/bin/python scripts/import_poems.py --builtin werneror --out data/poetry.db` 全量增量导入（34 个 CSV，`INSERT OR IGNORE` 按 verse_id 去重，不动已建树/账号）。库由 10.7 万首 / 74.7 万句 → **93.2 万首 / 992.7 万句**，按朝代：宋 30.8万、明 23.7万、唐 10.7万、清 9万、元 3.7万、近现代 2.8万、当代 2.8万等 27 个朝代标签。库文件约 4GB（服务端存 SQLite，手机走 HTTP 查询、不下载库，体积不影响手机端）。导入前备份在 `~/.codebuddy/artifact/.../backup/poetry.db.pre-expand`（362MB）。
- 落地·检索（`scripts/poetry_search.py`）：扩容后发现查询普遍 4-10 秒甚至超时。三处修复——① `__init__` 执行 `PRAGMA case_sensitive_like=ON`，让前缀查询命中 `idx_verse_normalized_simple`（默认 LIKE 大小写不敏感会退化全表扫描，实测 1s→<1ms）；② `search()` 强结果（exact/prefix/poem 任一命中）即短路返回，contains/fuzzy 仅在无强结果时兜底且 fuzzy 限 3 轮（避免逐字通配多轮全表扫描）；③ 诗名匹配按精度加权（完整标题/作者 960 > 前缀 930 > 包含 880），带空格标题用 `REPLACE` 匹配。效果：常见查询 0.4 秒、《山坡羊·潼关怀古》类目标诗排首位。
- 落地·异文：新增 `VERSE_ALIASES` 整句别名（如「举头望明月」→刻本「举头望山月」），`_prepare()` 整句相等时改写；`web/variants.js` 同步展示层别名。解决「举头望明月」因数据源用宋本「山月」而搜不到的问题。
- 验证：`pytest` 61 例全过（新增 `test_search_index_and_alias`）；检索烟测：山坡羊/潼关怀古/峰峦如聚/床前明月光/举头望明月/关关雎鸠/大江东去均命中且目标诗排前，耗时 0.4s；`node --check` 通过。VERSION / changelog / 三处版本断言 / docs/API.md / docs/POETRY_SOURCES.md 同步为 0.19.0。已建树/账号数据零影响。

### v0.18.0（全站去冗余提示，纯前端静态资源）

用户反馈手账卡片上的「公开/私密」「进入树页」等提示冗余、页面复杂。系统清理：

- 手账卡片 `journalCard` 去掉底部 `journal-foot`（公开/私密切换 + 进入树页）、去掉标题行昵称 `<em>`；整张 `.node` 卡片加 `data-open-tree` 可直接点进树。
- 公开/私密切换集中到「我的 → 树的公开/私密」：`renderMe` 新增入口行 + `openVisibilitySheet` 浮层列出自己的树逐棵切换（复用 `PATCH /trees/{id}`）。树页顶部 `visibilityBtn`、起树弹层「初始可见性」、renderNew 的可见性选择均移除，建树默认 public。
- 顶栏 `user-chip` 昵称文字改为账号 SVG 图标（`syncHeader` 不再写昵称，仅设 aria-label/title）。
- 发现/主题/诗库/版本记录页的装饰性副标题 `<em>`（按互动热度刷新/多人接力/每批改动/必须挂一句诗/找一句诗长一棵树等）、`demo-hint`、`THEME` kicker、关联度箭头、以此起树箭头全部清理；树根去掉「由 X 起」与「公开回复」措辞。
- CSS 删除 `.journal-foot/.vis-toggle(旧)/.open-link/.demo-hint`，新增 `.vis-row/.vis-name/.vis-toggle(新)`。
- 验证：`node --check` 通过；`pytest` 60 例全过（新增 `test_web_redundant_hints_removed`）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.18.0。纯静态改动为主。

### v0.17.0（接力弹层精简，纯前端静态资源）

- 背景：用户截图反馈接力弹层（接在诗根下）页面很复杂、要简洁——顶部长说明 + 字段标签 + 挂载说明串 + 两个按钮堆在一起。
- 落地：`openReplySheet` 的 `openSheet` 模板改为 `.sheet-head`（`<b>接一句</b>` + `.sheet-x[data-close]` × 关闭），删掉 `.hint` 长说明、两个 `<label>` 与「再想想」按钮；textarea placeholder 合并为「此刻想法，或接一句诗…」，诗句输入 placeholder 缩为「搜诗句（选填）」。`renderAnchor` 输出精简为「承接/已挂 「诗句」[取消]」一行淡字，去掉作者书名号与继承括号。删掉不再用的 `titleEl` 与 `data-clear-parent` 里改写标题那行。`data-note`/`data-poem`/`data-hits`/`data-submit`/`data-reset`/`data-clear-parent` 钩子与检索、提交、改挂流程全部不变。CSS 加 `.sheet .sheet-head` / `.field` / `.anchor-note` 微调。
- 验证：`node --check` 通过；Playwright 实测弹层标题「接一句」、长说明与标签消失、× 可关闭、想法与诗句输入及提交仍在、无 JS 报错；`pytest` 59 例全过（新增 `test_web_reply_sheet_is_minimal`）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.17.0。纯静态改动为主，线上未换链接。

### v0.16.0（接力信息减负，纯前端静态资源）

- 背景：用户截图反馈接力页提示性信息太多——「回复 / 删除 / 引诗 / 笔记 / 看全文」都是无效信息，按钮要尽量减少、以其他方式呈现、不影响主内容。
- 落地：`leafCard` 删掉 `cmt-kind` 类型标签（笔记/引诗）与 `.full-hint` 看全文文字；引用块只留诗名作者 + 高亮诗句，左侧加 2px 朱红细线、右上角用 `::after` 淡「↗」暗示可点，整块 `poem-look` 看全文委托不变。把「回复 / 折叠 / 展开 / 删除」从常驻 `.cmt-acts` 收进昵称行右侧 `.cmt-more`（`···`）触发的 `.cmt-menu` 浮层，默认 `display:none`，点开时给 `.cmt` 加 `.menu-open` 显示并提升 z-index；`bindTreeActions` 新增 `act === 'more'` 分支先关其他再 toggle 自己，其余 `data-act`/`data-id` 钩子与流程不变。删去 `.ai-reply/.ai-del/.cmt-kind/.cmt-acts/.via` 旧样式。
- 验证：`node --check` 通过；Playwright 实测类型标签与看全文文字消失、··· 浮层可展开、回复/删除入口仍在、无 JS 报错；`pytest` 58 例全过（`test_web_tree_poem_title_and_comment_style` 断言改为新结构）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.16.0。纯静态改动为主，线上未换链接。

### v0.15.0（顶栏只留标题 + 接力排版收紧，纯前端静态资源）

- 背景：用户截图反馈两点——①顶栏 `诗词互联 顺着一句诗，…` 副标语显示不全又占宽，标题位置只显示标题即可；②接力评论太宽、越嵌套越松，要紧凑一些。
- 落地·顶栏：`web/index.html` 删掉 `.brand` 内的 `<span>顺着一句诗，长出一片林</span>`；`styles.css` 删 `.brand span` 规则、`.brand` 简化为 `min-width:0`。SEO 的 `<meta description>` 保留不变。
- 落地·紧凑：`styles.css` 的 `.branch .branch` 缩进 `30/12px → 14/8px`；`.cmt` padding `13/12 → 9/8px`；头像 `34→28px`（子层 `28→24`）；`.cmt-head` `flex-wrap:nowrap` + 昵称/标签/时间 `white-space:nowrap`（同排不换行）；正文 `14px/1.7 → 13px/1.55`、上边距 `5→3px`；引诗块 padding `9/11→7/9px`、字号 `12→11px`；操作栏 gap `20→14px`、上边距 `10→6px`。类名与 `data-act`/`data-id` 钩子不变，功能无改动。
- 验证：`node --check` 通过；Playwright 截图实测顶栏只显示「诗词互联」、接力紧凑无错位、无 JS 报错；`pytest` 58 例全过（新增 `test_web_header_only_title_and_compact_comments`）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.15.0。纯静态改动为主，线上未换链接。

### v0.14.0（树根诗名 + 视频号评论式接力，纯前端静态资源）

- 背景：用户截图反馈两点——①树根卡片只有大字引用句与朝代作者，缺诗名，希望补上《诗名》；②接力节点是一堆带框卡片，太丑，要参照微信视频号评论格式。
- 落地·诗名：`drawTree` 取 `rootVerse.title || root.title`，与引用句不同时在 `.qt` 上方渲染 `<div class="poem-title">《诗名》</div>`；引用句仍在大字与全诗中高亮标红（`sameLine`），无接口改动。
- 落地·评论式接力：`leafCard` 由 `.leaf` 卡片改为 `.cmt` 微信视频号评论式——左侧圆形 `.cmt-avatar`（取昵称首字）、右侧 `.cmt-head`（昵称 + 引诗/笔记标签 + 时间）、`.cmt-text` 正文、`.cmt-quote` 引诗引用块（保留 `poem-look`/`data-verse-id` 看全文能力，诗名作者一行 + 高亮诗句一行）、`.cmt-acts` 图标操作栏（回复/折叠/展开/删除，CSS 绘制小图标避免 emoji）。子回复沿用 `.branch` 缩进 + 左侧竖线；去掉卡片边框/阴影/背景。`data-act`/`data-id` 钩子不变，`bindTreeActions` 无需改。
- 注意坑：`.branch` 里子层用 `.branch .branch` 缩进；最后一条分割线用 `.leaf-wrap:last-child > .cmt` 去掉（效果有限，无功能影响）。全局捕获委托对 `[data-verse-id]` 的看全文仍生效（见 v0.12.0）。
- 验证：`node --check` 通过；Playwright 实测树根诗名显示、接力扁平列表渲染、引诗看全文入口可点、无 JS 报错；`pytest` 57 例全过（新增 `test_web_tree_poem_title_and_comment_style`）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.14.0。纯静态改动，线上链接实时生效、未换链接。

### v0.13.0（我的页微信式简化 + 版本记录破缓存）

- 背景：用户反馈两点——①版本记录页文字一直停在 v0.10.1、看不到新版本说明；②「我的」页太复杂，要像微信「我的」那样简洁。
- 关键事实（避免重复排查）：线上 `/api/v1/changelog` 其实早已返回 11 条、最新 0.12.0（curl 实测），但用户手机看到旧的 7 条——是**移动端/内置浏览器启发式缓存 GET** 导致。`health` 恰好是新的所以显示 0.12.0，二者不一致正是缓存特征。
- 落地·破缓存：`web/app.js` 的 `api()` 对 GET 追加 `?__t=Date.now()` 且 `fetch` 带 `cache:'no-store'`；后端 `health` 与 `changelog` 注入 `Response` 写 `Cache-Control: no-store, max-age=0`。前端为主、后端双保险，纯静态改动线上实时生效。
- 落地·「我的」页：`renderMe` 改为微信式——顶部 `.me-profile` 头像行（点击看账号信息/绑定），下面 `.me-group` 分组 + `.me-item` 条目（手账/诗库/发现/版本记录/添加到桌面/检查更新/诗词库），右侧值 + `›` 箭头，去掉大段说明与堆叠按钮；`ME_ICONS` 提供线性 SVG；安装入口改为行内小按钮 + 关闭 ×，关闭后清理空 group；`checkForUpdate`/`fillHealth` 重写为填充 `.me-item`；新增 `openAccountSheet`。样式在 `styles.css` 的「我的（微信式简洁列表）」段。
- 验证：`node --check` 通过；Playwright 实测已登录/未登录两态渲染、头像行弹层、安装行关闭、无 JS 报错；`pytest` 56 例全过（新增 `test_web_me_wechat_style_and_no_cache` 及两处缓存头断言）。VERSION / changelog / 三处版本断言 / docs/API.md 同步为 0.13.0。纯静态 + 后端响应头改动，线上链接实时生效、未换链接。

### v0.12.0（诗句看全文，纯前端静态资源）

- 背景：用户反馈「接力引的诗要能看到全文，任何地方都应该能点开看全文」。此前引诗节点 `anchor` 只有 title/author/一句 content，树根虽显示全诗但引诗节点、诗库卡片、主题/首页卡片、手账都只显示一两句，没有看全文入口。
- 数据与接口（关键事实，避免重复排查）：后端 `GET /api/v1/verses/{verse_id}` 已返回全诗（`poem.paragraphs`，见 `fetch_verse`），无需新增接口。主题详情/首页树卡片的 `root` **不带 verse_id**（见 `server/themes.py`），故这些位置用诗句文本 `data-verse-q` 走 `POST /verses/search?include=poem` 兜底；引诗节点/树根/诗库卡片/手账有 verse_id，用 `data-verse-id` 精确取。
- 落地：`web/app.js` 新增 `openPoemSheet({verseId,q,focus})`——建层时先放固定 × 关闭按钮（由 `openSheet` 内置绑定），异步填入诗文；高亮当前引用句（`sameLine`）、简繁用 `disp()`、底部「以此句起树」复用 `openStartTreeSheet(verse)`；document **捕获阶段**全局委托 `[data-verse-id]/[data-verse-q]`，`preventDefault+stopPropagation` 拦截卡片原有的起树/进树页点击。注意坑：全文内容是异步注入的，底部「关闭」按钮需手动补绑 `onclick=close`，否则点不动（已修）。
- 接入点：树页引诗节点 `.qp`、树根 `.qt`、诗库卡片 `.t`/`.lines-group`、主题卡片 `.t`/`.l.hi`、首页公共树 `.seed`、手账 `.seed`，均加 `.poem-look` + `title="查看全诗"` + 「看全文 ↗」提示。样式在 `web/styles.css`（`.poem-look`/`.poem-sheet-lines`/`.full-hint`），高亮句用「」包裹。
- 验证：`node --check` 通过；Playwright 实测树页引诗节点弹出全诗（沁园春·雪 25 段）、高亮「北国风光，」、顶部×与底部关闭均可关、简繁两种模式正确、诗库卡片 19 个入口可点、无 JS 报错；`pytest` 55 例全过（新增 `test_web_poem_fulltext_entry`）。VERSION / changelog / 两处断言 / docs/API.md 同步为 0.12.0。纯静态改动，线上链接实时生效、未换链接。

### v0.11.2（完善安装引导与 PWA 完整性，纯前端静态资源）

- 背景：用户反馈在微信打开点「添加」只弹「请用浏览器菜单」一句无效提示；且用小米浏览器添加到桌面仍带浏览器 ≡ 悬浮球。用户提到「另一个项目能在微信直接加 PWA 图标」。
- 查证结论（写清事实，避免下次重复排查）：微信/QQ 内置浏览器（X5/WebView）不支持标准 PWA 安装，其「添加到桌面」只是网页快捷方式；MDN 明确指出 Android 上只有 Chrome(GMS)/Samsung Internet 会装成无浏览器标识的 WebAPK，小米/华为/OPPO/vivo/UC 等国产浏览器添加的是「带浏览器标识的快捷方式」——这是浏览器厂商行为，网页代码无法移除。「另一个项目图标干净」多半是配了 apple-touch-icon（本项目 v0.11.0 已配），并非微信真能装 PWA。
- 落地：`web/pwa.js` 新增 `inAppBrowser()`（识别 wechat/qq/weibo/douyin/other），`promptInstall()` 在内置浏览器返回 `'inapp'`；`web/app.js` 的 `installEntryCard()` 在内置浏览器下按钮改「方法」、副标题提示「请先点右上角···在浏览器打开」，新增 `showInAppGuide()` 弹分步引导；`bindInstallCard()` 处理 `'inapp'`。
- 新增 `web/sw.js` 并在 `initPWA()` 的 `load` 事件注册（scope `./`）：补齐 PWA 完整性信号，**fetch 全部网络透传不缓存**（应用带 sharecode 鉴权且数据实时，缓存会导致分享码失效/内容过期）。content-type 为 `text/javascript`，浏览器实测注册后 `controller` 生效。
- 验证：`node --check` 通过；Playwright 模拟微信 UA（按钮「方法」+ 引导弹层）、小米浏览器 UA（正常「添加」）、SW 注册均正常、无 JS 报错；`pytest` 54 例全过（PWA 资源测试加 `inAppBrowser`/sw.js 断言）。VERSION / changelog / 两处版本断言 / docs/API.md 同步为 0.11.2。纯静态改动，线上链接实时生效、未换链接。

### v0.11.1（安装提示可关闭，纯前端静态资源）

- 背景：用户反馈「已添加到桌面后，页面里仍显示『添加到桌面』提示卡片，且桌面图标打开后带浏览器 ≡ 悬浮菜单球」。图标本身已正确（自绘「诗」字印章已生效）。
- ≡ 悬浮球是**浏览器原生注入的悬浮菜单**（国产浏览器把网页「添加到桌面」做成快捷方式时常见），不在网页 DOM 内，网页代码无法移除；只有走标准 PWA「安装应用」且用支持完整 PWA 的浏览器才不出现。已如实告知用户。
- 可修部分已落地：`installEntryCard()` 增加右上角关闭按钮，`bindInstallCard()` 点击后写 `localStorage['shici.installDismissed']='1'` 并移除卡片，永久不再提示；安装成功（`native`/`installed`）也写该键并隐藏。`web/styles.css` 增 `.install-close` 样式（卡片 relative + 关闭按钮绝对定位）。
- 验证：`node --check` 通过；Playwright 实测关闭按钮点击后卡片消失、刷新后不再出现、无 JS 报错；`pytest` 54 例全过。VERSION / changelog / 两处版本断言 / docs/API.md 同步为 0.11.1。纯静态改动，线上链接实时生效、未换链接。

### v0.11.0（添加到桌面 / PWA，纯前端静态资源）

- 新增 `web/manifest.webmanifest`：`display: standalone`（去掉浏览器地址栏与标识）、`start_url` 带 sharecode 保证桌面启动鉴权、朱红主题色、3 个图标（192/512/maskable）。
- 新增 `web/pwa.js`：`initPWA()` 捕获 `beforeinstallprompt`（阻止原生迷你条）、监听 `appinstalled`；`promptInstall()` 分 Android 原生安装 / iOS 引导两条路径；`isInstalled()` 判断 standalone。
- `web/index.html` 补 PWA 元信息：`manifest`、`mobile-web-app-capable`、`apple-mobile-web-app-capable`、`apple-mobile-web-app-title`、两个 `apple-touch-icon`、真实 PNG favicon（替换原 data-URI SVG）；浏览器内 theme-color 保留纸色，桌面 App 状态栏由 manifest 朱红控制。
- 自绘图标在 `web/icons/`（192/512/maskable-512/apple-touch-180/favicon-64），朱红渐变 + 宋体「诗」+ 描金双框，SVG 源由 `cairosvg` + Noto Serif CJK 生成；maskable 版主体收进中心安全区。
- `web/app.js`：`installEntryCard()` 在「我的」页渲染安装卡片（已安装则不显示），`bindInstallCard()` 绑定点击，`showIOSInstallGuide()` 弹「分享 → 添加到主屏幕」引导；`web/styles.css` 增对应样式。
- **发布注意**：本次为纯静态改动，线上实例以 `StaticFiles` 实时读取本地 `web/` 目录，改完即刻在当前链接生效，**无需重新发布、链接不变**。`manifest.webmanifest` 的 `start_url` 写死当前 sharecode（`JV4CB4CAZP`），若将来换沙箱/分享码需同步更新此处。
- 验证：`node --check` 4 个 JS 全过；manifest 浏览器解析无错误（content-type `application/manifest+json`）；Playwright 渲染确认安装卡片出现、iOS 弹层正常、无 JS 报错；`pytest` 54 例全过（新增 PWA 静态资源冒烟测试）。VERSION / changelog / 两处版本断言 / docs/API.md 同步为 0.11.0。

### v0.10.1（诗词用字规范化，纯前端）

- 问题：数据源（chinese-poetry）保留刻本用字，简体模式下仍有异体字（「石壕邨」「无完帬」），且与通行本有个别异文差异（「一男附书致」vs 通行「附书至」）。异体字不在 OpenCC `t2s` 映射表内，简繁转换无法覆盖。
- 方案：新增 `web/variants.js` 作为展示层规范化唯一事实源，分两类——`VARIANT_CHARS` 按字替换异体字（邨→村、帬→裙），`VARIANT_PHRASES` 按整词替换异文（附書致→附書至、附书致→附书至，繁简两种写法都列，因规范化发生在简繁转换之前、数据源多为繁体原文）。`app.js` 的 `dispText()` 先 `normalizeText()` 再按偏好转简，简繁两种模式都生效。
- 边界：只改展示，不改数据库文本与检索；词组级替换避免单字误伤（验证「致词」未被改）。后续发现新的异体字/异文继续往 `variants.js` 两张表追加，切勿做全局单字替换。
- 验证：`node --check` 通过；转换链路用例 5 条全过（含「致词」不误伤）；`pytest` 53 例全过（新增 `/app/variants.js` 静态资源冒烟断言）；VERSION / changelog / 两处版本断言 / docs/API.md 同步为 0.10.1。

### v0.10.0（诗词库扩容 + 安全备份）

- 诗词库由 7.9 万首（唐+宋词底座）扩至 **10.7 万首 / 74.7 万句**：新增 Werneror/Poetry 的「近现代」源（28,419 首），含毛泽东 90+ 首（《沁园春·长沙》等），解决"原库繁体、无近现代、搜不到毛泽东"的问题。库文件约 362MB。
- 新增 `scripts/import_poems.py` 统一导入引擎：输入 CSV/JSON（题目/朝代/作者/内容）或 `--builtin werneror`，OpenCC 转简体、按中文句读切句；复用 `import_poetry` 的 `stable_id` 算法生成 verse_id，`INSERT OR IGNORE` 追加不覆盖——**双源并存不冲突、不重复，已建树的 anchor 引用不变**（实测原库前 100 个 verse_id 零缺失）。
- 新增 `scripts/backup_db.py`：SQLite 在线一致性快照，带时间戳、自动保留最近 N 份（默认 10）、integrity_check 校验。用法与 cron 示例见 `docs/POETRY_SOURCES.md`。
- 新增 `docs/POETRY_SOURCES.md`：数据源清单（Werneror / chinese-poetry / snowtraces）、统一导入格式、源选择建议（GitHub 现成数据集优先 > 手动录入 > 网站抓取最后手段）、去重与备份恢复说明。
- "自定义导入的源从哪来"的结论：来源不限、**格式统一**（4 列 CSV/JSON）是唯一门槛；优先 GitHub 现成数据集（稳定可复现、许可清晰），零散诗词手动录入，网站抓取仅作兜底。
- 数据策略：v0.10.0 时只导「近现代」补缺口（当时判断全量 3.6GB 手机端发布不现实）；**v0.19.0 已改为全量导入**——服务端存库、手机走 HTTP 查询，体积不影响手机端，现库 93.2 万首 / 992.7 万句（约 4GB）。
- 验证：`pytest` 53 例全过；检索回归（春眠不觉晓/床前明月光/独立寒秋/为女民兵题照）正常；备份完整性 ok、账号/树/节点数据一致。
- VERSION / changelog / 两处版本断言 / docs/API.md 同步为 0.10.0。

### v0.9.0（信息架构调整，纯前端）

- 底部导航由四项（灵感/溯源/FAB/手账）精简为三项：`灵感 / 诗库 / 我的`，移除中置 ➕ 按钮。树页接力仍由页内「＋ 在这个节点下接着写」与各节点「↳ 接力」提供，功能不丢。
- 灵感页（`#/`）新增「发现 / 我的手账」分段切换（状态 `homeSegment`，登录后默认 `journal`、未登录默认 `discover`）：`renderHome` → `renderHomeBody` → `renderDiscover`（原主题榜+公共树）/ `renderJournal`（手账渲染进 `#home-body`，新增「起一棵新树」入口）。
- 发现页在 `/rank/daily` 无数据或请求失败时用 `DEMO_HOME` 内置示例（主题榜 + 公共树）兜底，卡片统一指向 `#/library`，避免出现空白页；示例带 `.demo-hint` 标注「示例内容」。
- 诗库·起树页（`#/library`）合入原 `#/new`：新增「写下此刻的想法 → 据此推荐诗句」（`POST /trees/suggestions`），推荐结果与 `POST /verses/search` 检索结果共用 `showResults` + `libraryCard`，点卡片统一走 `openStartTreeSheet` 起树浮层。
- 兼容旧链接：`#/journal` → 灵感页手账分段；`#/new` → 诗库页；「我的」页入口改为 `#/?tab=journal`、`#/library`。
- 无后端/接口契约改动；`VERSION`、`server/changelog_data.py`、`docs/API.md`、两处版本断言同步为 0.9.0。
- 验证：JS `node --check` 通过；浏览器实机走查三段（灵感发现/手账、诗库）布局与底栏高亮正常；`pytest` 53 例全过。

### v0.8.0（账号体系 + 版本记录）

- 账号：新增 `server/accounts.py`（手机号校验 + PBKDF2-HMAC-SHA256 加盐哈希，标准库无新依赖）。`user` 表迁移新增 `phone / password_hash / password_salt` 列 + 手机号唯一索引（`init_schema` 兼容旧库）。
- 接口：`POST /auth/register`（手机号+密码+昵称注册）、`POST /auth/login/password`（手机号+密码登录，同号返回同一 user_id，数据延续）、`POST /auth/bind`（已登录账号绑定手机号，user_id 不变、已建树/手账保留）、`GET /me/account`（是否绑定）、`GET /changelog`（版本记录）。令牌仍为 `dev_<user_id>`，与网关兼容逻辑一致。
- 保留旧 `POST /auth/login`（昵称开发态登录）向后兼容，测试仍用它建账号。
- 前端：登录卡片改为手机号+密码（登录/注册切换）；「我的」页未绑定时显示绑定入口，绑定浮层提交 `/auth/bind`；新增版本记录页 `#/changelog`；「我的」与版本记录页检查更新（对比 localStorage `shici.seenVersion` 与最新版本号，发现新版本提示刷新）。
- 版本记录数据源：`server/changelog_data.py` 的 `RELEASES` 列表（新→旧），发版时追加一条并同步 `VERSION`。`docs/CHANGELOG` 概念以此为准。
- 测试：新增 `tests/test_accounts.py`（7 例），共 52 例全过；版本断言更新为 0.8.0（v0.9.0 已更新为 0.9.0）。
- 说明：微信登录/短信验证码需外部凭证+备案域名，当前环境不具备，本次未做；按用户决定只做手机号+密码。

### v0.7.2（发布上线适配）

- 修复：发布/反代网关会覆盖 `Authorization` 头（替换为平台 token），导致手机端建树报「token 无效」。`server/auth.py` 现支持从 `Authorization` 头、query 参数 `token`、Cookie `shici_token` 三处读取 token；前端 `api()` 同步在 query 附上 `token`。测试 `tests/test_auth_proxy.py` 覆盖头被覆盖的场景。
- 新功能：前端简繁切换。顶部品牌区「简/繁」按钮，偏好存 `localStorage.shici.script`（默认简体）。`web/t2s.js` 是由 OpenCC `t2s` 生成的繁→简字符映射（3553 字，约 53KB），前端 `disp()` 在展示层按偏好转换，不改 API 契约、不动后端数据。用户写的笔记内容不转换（保持原样）。
- 发布：`sites` skill 发布为在线应用；注意发布脚本用 autostart 在 `--port` 上起服务，若该端口已被手动 uvicorn 占用，发布实例会 `address already in use` 而转发仍指向手动实例。发布前应停掉同端口的手动服务。

## 仓库

- https://github.com/skea-liao/ShiCi （**public**，公开可读，主分支 `main`；clone 无需授权）
- 本地工作目录：克隆到哪儿就在哪儿干活，用 `pwd` 确认，别假设是 `/workspace`
- 取代码：`git clone https://github.com/skea-liao/ShiCi.git`（公开仓库直接拉；若目录已存在且有 `.git`，改用 `git pull`）
- **推送授权**：凭证**不随仓库走**，也不在 `$TRAE_USER_DATA_DIR`（那是旧环境，当前没有）。当前环境用一个有写权限的 fine-grained PAT，存放在仓库外 `/workspace/.gh_token`（权限 600）。推送前在**同一个 shell** 内执行：
  ```bash
  export GITHUB_TOKEN="$(cat /workspace/.gh_token)"
  git remote set-url origin "https://oauth2:${GITHUB_TOKEN}@github.com/skea-liao/ShiCi.git"
  ```
  若 `/workspace/.gh_token` 不存在（换环境），需要用户重新提供 PAT 写入该文件（权限 600），不要复用只读的连接器 OAuth token（它 push 会 403）。
- 版本标签：`git tag` 历史打到 `v0.24.5`（之后各版未逐一打 tag，以 commit message + `VERSION` 为准）；当前 `v0.104.23`（以 `VERSION` 与 `git log --oneline -1` 为准）；发版流程见 `RULES.md`。

## 已完成

1. 产品需求与规则：`docs/PRD.md`
2. 数据导入：`scripts/import_poetry.py`
   - 唐诗 + 宋词：**78,656 首 / 424,416 句**
   - 简繁转换（OpenCC）、诗句级索引、知名度 `fame`
3. 诗句检索：`scripts/poetry_search.py`
   - 精确 / 前缀 / 包含 / 异文近似（一字之差）
   - 诗名/作者命中
   - 排序：匹配层级 → `fame` → 句长
4. 自动同步：`scripts/git-autosync.sh`
5. 依赖：`requirements.txt`（含 FastAPI / uvicorn / pytest / httpx）
6. 接口设计：`docs/API.md`（REST `/api/v1` 全量契约）
7. 后端 v0.3.0：`server/`
   - `server/main.py`：health、诗句检索、建树、树页、开发态登录、统一错误对象
   - `server/trees.py`：可见祖先链（上浮 / depth / via_hidden / folded）实时计算
   - `server/db.py`：`user` / `tree` / `node` 表结构（启动时自动建表）
   - `server/auth.py`：`Bearer dev_<user_id>`，`DEV_AUTH=1` 时开放登录
8. 写路径 v0.4.0
   - `POST /trees/{id}/nodes`：接力、锚点继承、`client_token` / `Idempotency-Key` 幂等
   - `DELETE /nodes/{id}`：作者删除，子节点展示时上浮，重复删除 409
   - `POST /nodes/{id}/hide|unhide`：树主折叠/展开他人节点
   - `PATCH /trees/{id}`：公开/私密切换（只影响树主自己的节点）
   - `node.client_token` 列与唯一索引自动迁移；SQLite 连接关闭线程归属检查以适配 FastAPI 线程池
   - 测试：`tests/`，20 个用例覆盖 health、检索、建树、depth、隐藏上浮、私密树、接力、删除、折叠、可见性切换
9. 只读补齐 v0.5.0
   - `GET /verses/{id}`：单句详情（含 `fame` 与全诗 `poem.paragraphs`）
   - `GET /poems/{id}`：单首详情（含按 `line_no` 排序的全部句）
   - `POST /trees/suggestions`：自由文本 → 关键词召回（默认 3 条）；无命中按 `fame` 兜底，`match=fallback`
   - `GET /me/trees`：手账聚合，`sort=active|created`、`visibility` 筛选、游标分页
   - `server/pagination.py`：游标为 `base64(<排序键>|<id>)`，`active` 排序键为 `updated_at`
   - 测试：31 个用例，补充详情、推荐、手账排序/筛选/分页与 400/401/404 失败路径
10. 主题与日榜 v0.6.0
   - `server/db.py`：新增 `theme` / `theme_tree` / `daily_rank`（启动自动建表，兼容已有库）
   - `server/themes.py`：词典意象聚类（10 类主题 + 杂感兜底）、空树过滤、热度 `replies×0.6 + participants×0.4`
   - `scripts/settle_daily.py`：离线结算 CLI，`--date` 缺省 UTC 当天；同日期整体覆盖，保留首次 `settled_at`，重复执行幂等
   - 只读接口：`GET /themes`、`GET /themes/{id}`、`GET /rank/daily`（均按 §1.4 游标分页）；`health.settled_date` 返回最近结算日
   - 测试：38 个用例，新增结算幂等、空树排除、主题/日榜契约、分页与 400/404
11. 页面原型与手机端交互 v0.7.0
   - `web/`：无构建静态站点（原生 HTML/CSS/JS + hash 路由），移动优先、纸感视觉、底部四栏导航
   - 首页·今日主题榜：日榜与主题标签合并展示，空态提示先执行 `scripts/settle_daily.py`
   - 主题页：主题名、意象标签、参与树列表（根诗、公开回复数、最近活跃、关联度）
   - 树页：诗根全文、统计、公共/树主视图切换；按 `depth` 缩进、`via_hidden` 上浮标注、折叠/展开/删除
   - 接力：笔记/引诗双模式，父节点选择、锚点继承与「换一句」检索，`client_token` 防重复提交
   - 手账：`active|created` 排序、公开/私密筛选、游标加载更多、可见性开关
   - 新起点：自由文本 → 3 条候选 → 建树；「我的」含开发态登录与服务状态
   - `server/main.py`：仅新增静态挂载 `/app` 与 `/` 重定向，未改任何 `/api/v1` 语义
   - 测试：41 个用例，新增静态入口/资源 200/404 冒烟，版本断言更新为 0.7.0
12. 页面视觉重做 v0.7.1
   - 按参考稿重做 `web/`：顶部品牌 + 常驻搜索、底部四栏 + 中置「起个节点」FAB、紧凑纸感卡片、内联 SVG 图标（避免 emoji 豆腐块）
   - 首页新增「正在生长的公共树」：聚合前三个主题的公开树，去重后按最近活跃排序
   - 主题页/树页统一为参考稿的卡片与层级；树页诗根居中、回复按父子关系真实嵌套、虚线枝干
   - 接力改为单编辑器：想法 + 可选诗句；只写想法=笔记，只选诗=引诗，两者都有=带锚点笔记
   - 新增诗词库/溯源页：顶部搜索驱动，结果按首展示、命中句高亮，可直接以该句起树
   - 手账卡片改为以诗根句为种子（按 `root.verse_id` 补取单句），不再是全诗首句
   - 新增 `POST /api/v1/verses/search`（JSON 入参，响应与 GET 一致）；GET 语义不变，用于规避预览代理对中文查询串的错误解码
   - 测试：42 个用例，新增 POST 检索断言，版本断言更新为 0.7.1
13. 近期产品演进 v0.88.0–v0.104.23：首页检索聚焦与名篇优先、人物志与诗词共建（导入/划线评论/回收站）、全站评论统一规格、人物志评论进诗评与作者页（含深链定位）、评论分享图片、四类正文全文评论总览与跳转定位；v0.101 首页「查诗词 / 写想法 / 读人物」与阅读进度，v0.102 写想法自动匹配分流与不挂诗自由树，v0.103–v0.104 讨论广场（帖子流 / 详情 / 我参与的）与「我的」页一屏改版、意见反馈与管理后台；全量测试 416 passed / 9 skipped / 1 deselected，详见「当前阶段」与 `server/changelog_data.py`。


## 关键路径

- `docs/API.md`：HTTP 接口唯一契约，后端实现以此为准
- `web/`：原生 ES module 静态站点（`index.html` / `styles.css` / `app.js` / `t2s.js` / `variants.js`），挂载在 `/app/`，无构建步骤
- `web/share-card.js`：评论分享图片（Canvas 2x 宣纸风长图，诗句全文过长后略；半句引用扩展整句标红；右下角站点二维码 `SHARE_QR`，由 `scripts/gen_share_qr.py` 生成）
- `server/main.py`：API 与静态站点入口（`/` → `/app/`）
- `server/profile_notes.py`、`server/poem_stats.py`、`server/readings.py`：人物志公开评论判定与诗评/共读聚合统计
- `server/themes.py`：主题词典、聚类与日榜结算逻辑
- `scripts/settle_daily.py`：主题/日榜离线结算入口
- `scripts/ship.sh`：一键发版（版本同步 → 测试 → 提交推送 → 增量同步云端 → 重启核验）
- `data/poetry.db`：本地数据库，已 gitignore；当前环境不存本地库，线上库在 `/opt/shici/data/poetry.db`
- `~/.cache/shici/chinese-poetry`：数据源缓存（稀疏克隆）

## 新会话恢复步骤

```bash
# 0. 取代码：clone 到你当前的工作目录（公开仓库，无需授权）
git clone https://github.com/skea-liao/ShiCi.git && cd ShiCi
# 若该目录已有 .git，改为：cd ShiCi && git pull
git log --oneline -1   # 最新版本 v0.104.23（我的页面改版）

# 1. 建虚拟环境 + 装依赖（系统 Python 有 externally-managed 保护，必须用 venv）
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. 跑测试：测试用自带临时数据夹具，无需 poetry.db
.venv/bin/python -m pytest -q -k "not test_every_name_and_quote_is_linked"
# 期望 416 passed / 9 skipped / 1 deselected（1 例需真实全量诗词库故跳过；自带临时数据夹具，无需 poetry.db）
```

**跑测试不需要数据库**。只有要起完整应用（诗词检索）时才构建数据：

```bash
mkdir -p data
.venv/bin/python scripts/import_poetry.py --out data/poetry.db --sets tang,ci   # 古典底座 7.9 万首
.venv/bin/python scripts/import_poems.py --builtin werneror --out data/poetry.db  # 全量全朝代（v0.19.0，约 4GB）；只需小库可加 --only 近现代
.venv/bin/python scripts/settle_daily.py --db data/poetry.db   # 主题/日榜离线结算，幂等
.venv/bin/python scripts/poem_fts.py --db data/poetry.db        # 整诗全文 FTS5 索引（v0.20.0，跨句/多字段检索必需，约 3 分钟）
.venv/bin/python scripts/build_search_aux.py --db data/poetry.db # 搜索辅助索引：poem 索引 + 推荐句池 verse_pick + 作者映射缓存（v0.74.0，约 3 秒，幂等）

DEV_AUTH=1 SHICI_DB="$PWD/data/poetry.db" .venv/bin/python -m uvicorn server.main:app --host 0.0.0.0 --port 8000
curl http://127.0.0.1:8000/api/v1/health
# 页面：http://127.0.0.1:8000/app/
```

数据来源：两个导入脚本在缓存缺失时会自动稀疏克隆（chinese-poetry → `~/.cache/shici/chinese-poetry`；Werneror → `~/.cache/shici/werneror-poetry`），需联网。古典底座 + Werneror 全量导入后约 93.2 万首 / 992.7 万句，库约 4GB（v0.19.0；只想快速搭小库可只导近现代，见 `docs/POETRY_SOURCES.md`）。数据源缓存和 `data/poetry.db` 都不随仓库走。**不要在换环境后直接重建空库——先尝试从线上旧实例迁移账号数据（见下节），或用备份恢复。** 自定义加诗、更多数据源、备份恢复详见 `docs/POETRY_SOURCES.md`；定期备份用户账号与数据用 `scripts/backup_user_data.py`（整库快照工具 `scripts/backup_db.py` 仅按需手工执行，不作每日任务）。

**线上应用**（已发布，手机可访问）：`https://a2f64ff3343264f1a.app.workbuddy.host/?sharecode=JV4CB4CAZP`（2026-12-18 v0.10.1 修复上线后重新发布，含用字规范化 + 账号/两棵树完整迁移；同日 v0.11.0 的 PWA 图标与安装引导为纯静态改动，已在该链接实时生效、未换链接）。用手机浏览器打开后，可通过菜单「添加到主屏幕 / 安装应用」装成全屏 App，桌面图标为自绘「诗」字印章。若用「添加到桌面」快捷方式打开仍带浏览器 ≡ 悬浮球（浏览器原生控件，网页无法移除），想完全无痕请用支持 PWA 的浏览器走「安装应用」；「添加到桌面」提示卡片现可点右上角 × 永久关闭（v0.11.1）。微信/QQ 内置浏览器打开时，卡片会改为「方法」并弹出「点右上角···在浏览器中打开」引导（v0.11.2）；已注册 `web/sw.js` 补齐 PWA 完整性（网络透传、不缓存）。任何显示诗句的地方（引诗节点/树根/诗库卡片/主题与首页树卡片/手账）现可点击弹出全诗，高亮当前句、简繁适配、可「以此句起树」（v0.12.0）。「我的」页已改为微信式简洁列表；版本记录/检查更新接口禁缓存 + GET 时间戳，解决移动端停留在旧 v0.10.1 的问题（v0.13.0）。树根卡片显示《诗名》、接力改为微信视频号评论式扁平列表（头像 + 昵称 + 正文 + 图标操作，引诗仍可看全文），v0.14.0；顶栏只留「诗词互联」标题、接力评论排版进一步收紧（缩进/头像/行距缩小、昵称标签时间同排），v0.15.0；接力去掉类型标签与看全文文字、回复/删除等操作收进「···」浮层，v0.16.0；接力弹层精简为「接一句」短标题 + 单输入框引导、去掉长说明与冗余按钮，v0.17.0；全站去冗余提示——手账卡片去公开/私密与「进入树页」提示（整卡可点）、公开私密集中到「我的」统一管理、顶栏昵称改账号图标、清理各页副标题与引导箭头，v0.18.0；诗词库扩至 93.2 万首全朝代、检索提速与异文别名，v0.19.0；树根标题区只留《诗名》、去掉重复大字引用句（查看全诗入口移到标题），v0.19.1；整诗全文 FTS5 检索——跨句组合（「兴百姓苦」）、带标点写法、诗名/作者/朝代/全诗多字段自动分类命中，v0.20.0；修正跨句命中标红句（「兴，百姓苦」不再错标首句而改标「百姓苦」句），v0.20.1；一段话里逐句关联全诗（写文字停笔识别多位诗人名句、朱砂虚线标出点看全诗、长按改挂/手动关联），v0.21.0；接力可在「···」编辑改写正文与诗句关联、全站输入收敛为顶栏一处搜索、页面间距字号收紧更紧凑，v0.22.0；诗库页改为入口大厅——可订阅诗人（如苏轼）与意象、「今日为你而选」直接展示经典名篇诗笺、写一段没有诗句的想法也能「意念相合」联想到相通的诗并说明缘由（复用顶栏单一搜索，不加输入框）、诗笺大字排版一键看全文/起树/看讨论，v0.23.0；诗笺弹层多轮视觉收敛（清爽读本→去书名号→高亮与树卡完全一致→根治 .seg 类名污染），v0.24.x；正文合句排版「不漏一两个字单独成行」、标题识别与小序保留/展示，v0.25~v0.29；朝代/作者成为可点天然索引（总数+名篇优先+滚动加载/诗人榜），v0.30.0；索引卡合句、按首句去重、展示 2~3 句，v0.31.x；接力正文里的朝代/作者/意象自动成为可点线索（# 淡朱砂标签）+ 意象索引页 + 输入实时预览，v0.32.0；索引卡诗句收敛到接近一行且意象/情感索引卡带作者，v0.32.1；断句改为按完整语义句收尾、不留逗号半句，v0.32.2。历史链接 `aab6ddba912d968cf.../2TWZZ23C4K` 是上一沙箱实例，仍在线但停留在 v0.10.0（异体字未修复），勿用；更早的 `a6feea180d4ebfbfa.../EVLY7U5KY2` 停留在 v0.8.0 时代，亦勿用。

发布走 `sites` skill 的 `publish.js`，用 `--start-cmd` 显式读 `$PORT`、绑定 `0.0.0.0`、`DEV_AUTH=1`、`SHICI_DB` 指向含数据的库；发布前务必停掉同端口的手动 uvicorn，否则发布实例端口冲突。

**关于链接会变**：分享域名不是固定的，而是 `a` + 沙箱 `AGENTOS_RUNTIME_ID` 的 md5 前 16 位（本地 `~/.workbuddy-sandbox-publish/state.json` 缓存）。同一个沙箱会话内重复发布链接不变；一旦换了沙箱/新会话环境（runtimeId 变），重新发布就会生成**新域名**。所以每次新会话要给用户最新链接时，以 `publish.js` 输出的 `shareLink` 为准，别沿用 HANDOFF 里的旧链接——HANDOFF 记的只是上次发布时的快照。

**数据不在仓库里，换环境会丢**：`data/poetry.db`（诗词库 + 所有账号/树/节点）不随仓库走；新会话 clone 后是全新空库。若线上旧实例的账号数据需要保留，迁移方法见下节。

### 线上账号数据迁移（2026-12-18 实操记录）

新会话重建库后，线上旧实例的账号数据不会自动过来。平台封死了制品下载（agentos artifact-releases 接口 403），无法直接拷 `poetry.db`；但旧实例的应用 API 仍在线，可走 API 导出再写回新库：

1. 用账号的手机号+密码登录旧实例：`POST /api/v1/auth/login/password`（query 带 `sharecode`），拿 token（形如 `dev_<user_id>`）。`DEV_AUTH=1` 下 token 只是 `dev_<user_id>`，无签名。
2. `GET /api/v1/me/trees?token=...&limit=100` 列出该账号所有树（关注 `next_cursor` 分页）。
3. 对每棵树 `GET /api/v1/trees/<id>?token=...&view=owner`，取回 `nodes` 全部节点（含 parent_id、anchor、content、status、created_at）。
4. 校验所有 `anchor_verse_id` / `root_verse_id` 在新库 `verse` 表存在（两边诗词库同源，id 一致）。
5. 写回新库：**保留原 user_id / tree_id / node_id / created_at**；账号密码用 `server.accounts.hash_password(明文)` 重新生成 salt+hash（API 拿不到原哈希，只能靠用户提供的明文重建，验证逻辑一致）。表结构：`user(id,nickname,created_at,phone,password_hash,password_salt)`、`tree(id,owner_id,root_verse_id,visibility,created_at,updated_at)`、`node(id,tree_id,parent_id,author_id,anchor_verse_id,type,content,status,client_token,created_at)`。按 depth 升序插入保证父节点先落库。
6. 本地起服务用账号密码登录 + `me/trees` + 树详情验证，再重新 `publish.js` 发布（含新库），最后用线上链接再验一遍。

历史迁移记录：账号「鲁镇老廖」（`usr_01MA1RDTQ6JDW7JAQ9PJP02DG6`，手机号 18682292462），1 棵公共树 `tre_01MA1RE9BSRCJ57J6MS0M1D5SB`（岑参《白雪歌送武判官归京》起头）。

2026-12-18 v0.10.1 上线时的第二次迁移：从上一实例导出同一账号，现有 **2 棵公共树、5 个节点**——新增 `tre_01MA3H2JNFD88TDWKKT9FSZHV2`（杜甫《石壕吏》起头，1 个节点；即用户反馈异体字问题的那棵），原白雪歌树 4 个节点（含锚点 `00f4e45f4492e317`《沁园春·雪》，需先补导 werneror 近现代源才存在）。迁移流程同上，密码明文由用户提供、经 `hash_password()` 重建，落库后线上登录/树详情验证通过。迁移用的临时脚本（内联）和导出 JSON 用完即删，不入库。注意：排查时在**旧实例**注册过一个探针账号 `13900001234`，与新库无关。

## 已知问题 / 待改进

- 已实现：health、诗句检索、单句/单首详情、开发态登录、建树、推荐、树页、接力、删除、折叠/展开、可见性切换、手账分页、主题与日榜，以及页面原型（首页主题榜与公共树、主题页、树页公共/树主视图、接力、手账、新起点、诗词库、我的）。
- `web/` 为原生 ES module 静态站点（无打包），前端结构/行为由 `tests/test_web.py` 等源码契约测试覆盖，无浏览器端单测；v0.7.1 起已用浏览器走查主要页面与流程，已发布接口语义未改动。
- v0.9.0 起底栏为三项（灵感/诗库/我的）、无 FAB；手账并入灵感页「我的手账」分段，起节点并入诗库页；发现页的榜单/公共树在未结算时显示 `DEMO_HOME` 示例（卡片指向诗库）。旧链接 `#/journal`、`#/new` 仍兼容。
- Trae 预览代理会把 URL 中的百分号编码中文还原成原始 UTF-8，导致 uvicorn 返回 400；前端诗库与锚点检索已改用 `POST /verses/search` JSON 入参，GET 接口仍可用于普通浏览器与既有客户端。
- 旧 `POST /auth/login`（昵称开发态登录）仍会每次新建用户，仅作兼容/测试用；真实用户走手机号+密码（`/auth/register`、`/auth/login/password`），数据可跨登录延续。曾用昵称登录的账号可在「我的」里绑定手机号保住数据。
- 微信登录、短信验证码未做：需要外部凭证与备案域名，当前环境不具备；如后续提供凭证再接。
- 首页主题榜依赖离线结算；空库时显示「今日尚无榜单」，需先建树并运行 `scripts/settle_daily.py`。
- 主题聚类目前只用内置词典（10 类 + 杂感兜底），未接模型；主题名为固定词典名，人工覆盖流程未做。
- 推荐关键词提取仍是中文片段 + 二字组合匹配，未做分词/语义模型；无命中时按 `fame` 兜底。
- `Idempotency-Key` 目前只用于节点创建；其他写接口未做通用幂等。
- 结算以**结算时的公开可见回复快照**计算（不按自然日新增量），空树不参与；每日定时任务尚未接入，需手动运行 `scripts/settle_daily.py`。
- `view=public` 为严格公共视角：隐藏节点与私密树中树主的节点对所有人（含作者）都不展示；作者自视口径见 `docs/API.md` §3.1，待后续补 `view=author` 或等价方案。
- 异文匹配目前只支持**一字之差**；两字以上差异需要编辑距离或 n-gram。
- 知名度 `fame` 对超短标题（如「松」「兰」）有虚高，可做分位归一化或长度惩罚。
- `docs/API.md` §8 有 5 项待定（私密树接力、participants 口径、折叠通知、频控、真实认证）。

## 下一步（按顺序）

**已全部取消，不再排期**（2026-12-21 用户决定）。原三条待办——① 日榜定时结算与历史榜单回溯；② 前端 `view=author` 视角与更细的移动端过渡；③ 真实认证 / 频控 / 内容审核——均不再做。今后「对齐」及任何阶段汇报**不得再列为待办或提起**。


## 关键决策（详见 PRD）

- 一人多棵树，手账是聚合视图；默认公开，可转私密。
- 根 = 诗，公开、不可变、不可删；隐藏只影响展示，后代上浮回诗根。
- 必须挂诗：新树推荐 3 条候选，回复默认继承父节点锚点。
- 树主可折叠他人节点但不可删除；作者可删除自己的节点。
- 日榜热度 = 回复数 × 0.6 + 独立作者数 × 0.4；空树不进榜。

---

## 云端部署（2026-12-25，腾讯云轻量应用服务器）

> 新会话「对齐」时先读本节。服务器可直接 `ssh -i ~/.ssh/id_ed25519_shici root@101.34.205.36` 查。

**服务器**：腾讯云轻量应用服务器 `lhins-9t6artia`（Ubuntu 24.04，上海五区，4C/4G/40G/3Mbps，到期 2027-12-20），公网 `101.34.205.36`，内网 10.0.0.11。同机跑进销存 Docker（`jxc-app` / `jxc-nginx` / `jxc-postgres`），**不要动**。根分区现约 13G/40G 已用（2026-12-25 已清掉 Docker 旧版 jinxiaocun-server 镜像 25 个 + 全部构建缓存，回收 10.68GB；基础镜像 nginx:1.27-alpine、postgres:18-bookworm、node:22-bookworm-slim 保留）。另一条纪律：宿主机解包用 `ssh ... 'tar -x -C /opt/shici'`，**绝不能把 tar 管道喂给 `bash -s`**（曾误生成 `/root/⚠️` 已删）。

**诗词服务**：
- 代码 `/opt/shici`（v0.104.23，增量同步上传；2026-12-30 核验 `/api/v1/health` 与本地 `VERSION` 一致）；venv `/opt/shici/.venv`；系统用户 `shici`（uid 996）。
- systemd：`shici.service`（enabled；`uvicorn server.main:app --host 0.0.0.0 --port 8100 --workers 1`；MemoryHigh=512M / MemoryMax=768M；ProtectSystem=strict，ReadWritePaths=/opt/shici/data）。重启：`systemctl restart shici`，日志 `journalctl -u shici`。
- **管理后台口令**：systemd drop-in `/etc/systemd/system/shici.service.d/admin.conf` 引入 `/etc/shici-admin.env`（0600，`SHICI_ADMIN_PASSWORD=...`，不进仓库）；未配置时后台拒绝登录。入口在「我的 → 设置 → 管理后台」，口令换取 12 小时 `X-Admin-Token`。改口令：改该文件后 `systemctl restart shici`。
- 库 `/opt/shici/data/poetry.db`（2026-12-30 线上 `/api/v1/health`：932078 首 / 9928617 句；同日清理 45 个测试用户，保留 3 个真实用户）；`token_secret` 自动生成于 data/（0600，随库备份）；**生产不设 `DEV_AUTH`**。
- 自动备份：`/etc/cron.d/shici-backup`，每日 03:00 `scripts/backup_user_data.py` → `/opt/shici/data/backups/user-data/`（仅导出 `user / tree / node / theme_tree / subscription / notification / feedback / user_activity / profile_note / profile_work` 与 `token_secret`，约 0.4 MB，保留 7 份，权限 0600）；静态诗词库不备份，按导入脚本重建。日志 `/opt/shici/data/backups/user-data/cron.log`。2026-12-31 因整库备份（每份 5.0 GB）写满 40G 系统盘引发线上 500，已停用 `backup_db.py` 每日整库备份并清理旧大备份，磁盘降至 16G/40G。恢复：`scripts/backup_user_data.py --restore <file>`（恢复前自动留存回滚点）。系统日志上限锁在 `/etc/systemd/journald.conf.d/90-shici-limit.conf`（`SystemMaxUse=200M`）。
- 临时入口：`http://101.34.205.36:8100/app/`（ufw 已 allow 8100；轻量防火墙已加 TCP 8100 规则）。实测 health 69ms / 搜索 174ms / 静态 30~140ms。

**域名 / 备案**：`laoliao.net.cn`（`www` 和 `@` A→101.34.205.36，DNSPod；2026-12-25 注册 1 年，33 元；实名已通过，注册人廖叶/个人；主域 + www 均已提交）。
- ICP 备案 2026-12-25 12:03 提交（订单号 30179817139935991，首次备案，服务名「老廖的诗词小屋」，服务内容：其他，备注「个人诗词学习与分享站点，展示本人原创的古诗词作品及赏析内容」——注意与实站 93 万首检索站略不符，初审电话建议如实答「个人古诗词学习/检索工具」）。状态：腾讯云初审中（1~2 工作日会致电 186****2462 / 173****0027，两次未接驳回）；之后工信部短信 24h 内核验 → 管局 1~20 工作日。
- **备案审核期间域名入口故意关停**：进销存 nginx 配置 `/opt/jinxiaocun/deploy/nginx/conf.d/laoliao.conf` 现为「备案审核中」503 提示页；原反代配置备份 `laoliao.conf.bak.prebeian`（`server_name www.laoliao.net.cn laoliao.net.cn;` → `proxy_pass http://172.18.0.1:8100;`，nginx 容器 ip 172.18.0.4，网关 172.18.0.1）。恢复命令：
  `cp /opt/jinxiaocun/deploy/nginx/conf.d/laoliao.conf.bak.prebeian .../laoliao.conf && docker exec jxc-nginx nginx -t && docker exec jxc-nginx nginx -s reload`
- 备案通过后待办：① 恢复域名反代；② 前端底部加 ICP 备案号并链接 `beian.miit.gov.cn`（改代码→测试→发布→同步服务器）；③ 配 HTTPS（轻量防火墙需加 TCP 443 入站，由云智能助手加；证书用腾讯云免费证书或 acme）；④ 关 8100 公网入口并删防火墙 8100 规则；⑤ 公安联网备案 `beian.mps.gov.cn` 凭数据码（已授权同步）。

**部署 / 同步约定**：日常发版一律用一键脚本 `bash scripts/ship.sh "<type>: 说明>" [version]`——自动同步 VERSION / 前端资源戳 / changelog / API.md / HANDOFF → 跑全量测试（约 30s）→ 提交推送 → 按服务器 `/opt/shici/.deployed_sha` 与本地 `HEAD` 的差异用 `tar` 增量同步到 `shici:/opt/shici/`（无记录时全量 `git archive`）→ 重启并核验 health/changelog/资源版本，小改动全流程 1 分钟内完成；`~/.ssh/config` 已配 `Host shici`（连接复用，首次 0.6s、复用 0.07s）。服务器侧 GitHub 443 不通，因此代码从沙箱推送；全量兜底命令仍为
`cd /workspace/ShiCi && git archive --format=tar HEAD | ssh shici 'tar -x -C /opt/shici'` 后 `ssh shici 'systemctl restart shici'`。代码覆盖**不动** `/opt/shici/data`。沙箱 SSH 私钥 `~/.ssh/id_ed25519_shici`（公钥注释 shici-deploy-sandbox，已写入服务器 root authorized_keys；若丢失可由云控制台云智能助手重新写入）。日常发版只以 `scripts/ship.sh` 同步到腾讯云轻量服务器为准，旧沙箱托管站点（`publish.js`）不再维护。
