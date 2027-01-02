# 诗词互联 · HTTP 接口设计（v1）

> 状态：契约草案，后端实现依据本文件；产品规则见 [PRD.md](./PRD.md)，协作规则见 [RULES.md](../RULES.md)。
> 目标：把 PRD 中的「树 / 节点 / 可见性 / 主题与日榜」固化成可实现、可测试的 HTTP 契约。
> 实现栈假设：Python 3 + FastAPI + SQLite（以现有 `data/poetry.db` 为诗库）。若更换栈，本契约不变。

## 0. 设计结论（先看这里）

| 议题 | 结论 |
| --- | --- |
| 风格 | REST + JSON，统一前缀 `/api/v1`，UTF-8 |
| 认证 | `Authorization: Bearer <token>`；MVP 提供开发态登录，后续替换为 OAuth，接口不变 |
| ID | 诗库沿用导入时自建 ID；`user`/`tree`/`node` 用 ULID（可按时间排序） |
| 时间 | RFC 3339 UTC，如 `2026-12-13T09:30:00Z` |
| 树结构 | 数据只存原始 `parent_id`；公共视图的「隐藏后上浮」由服务端实时计算，不落库 |
| 删除 / 隐藏 | 均为状态位，**不改 `parent_id`**；可见性差异全部在展示层体现，结构可回溯 |
| 分页 | 游标（`cursor`）分页，`limit` 默认 20、上限 100 |
| 空树 | 树页始终可达，但不进主题、日榜、推荐（`stats.in_rank=false`） |
| 错误 | 统一 `{"error": {code, message, details}}`，HTTP 状态码语义化 |

## 1. 通用约定

### 1.1 请求

- `Content-Type: application/json; charset=utf-8`
- 认证：`Authorization: Bearer <token>`；匿名请求视为「未登录访客」，只能读公开内容
- 幂等：写接口支持可选 `Idempotency-Key` 请求头；节点创建额外支持请求体 `client_token`，重复提交返回同一节点

### 1.2 响应

成功时直接返回资源对象或列表对象，不额外包 `data`：

```json
{ "items": [], "next_cursor": null }
```

失败时：

```json
{
  "error": {
    "code": "FORBIDDEN",
    "message": "树主不能删除他人节点",
    "details": { "node_id": "nod_01J..." }
  }
}
```

### 1.3 错误码

| code | HTTP | 含义 |
| --- | --- | --- |
| `VALIDATION_ERROR` | 400 | 参数缺失或格式错误 |
| `UNAUTHORIZED` | 401 | 未登录或 token 失效 |
| `FORBIDDEN` | 403 | 已登录但无权限（非树主折叠、删他人节点等） |
| `NOT_FOUND` | 404 | 资源不存在 |
| `CONFLICT` | 409 | 状态冲突（节点已删除、重复操作） |
| `RATE_LIMITED` | 429 | 触发频控 |
| `INTERNAL` | 500 | 服务端异常 |

### 1.4 分页

请求：`?limit=20&cursor=<opaque>`；响应：`{"items": [...], "next_cursor": "<opaque>|null"}`。
游标对客户端不透明，内部为 `base64(<排序键>|<id>)`；`/me/trees` 按 `active` 排序时排序键为 `updated_at`。

## 2. 领域对象

### 2.1 Verse（诗句）

```json
{
  "verse_id": "v_7c1f...",
  "poem_id": "p_3a9e...",
  "dynasty": "唐",
  "author": "李白",
  "title": "静夜思",
  "line_no": 0,
  "content": "床前明月光，疑是地上霜。",
  "content_simple": "床前明月光，疑是地上霜。",
  "match": "exact",
  "fame": 0.93,
  "poem": { "poem_id": "p_3a9e...", "paragraphs": ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"] }
}
```

- `content` 保留原文（繁体），`content_simple` 为简体检索文本；`fame` 为知名度。
- `match` 仅检索结果返回：`exact` / `prefix` / `contains` / `variant`（一字异文）/ `poem`（诗名精确命中）/ `title`（诗名）/ `author`（作者）/ `dynasty`（朝代）/ `fulltext`（整诗正文命中，含跨句组合）。检索词先做简繁转换与去标点，因此「兴，百姓苦」与「兴百姓苦」等价。
- `poem` 仅在 `include=poem` 时返回，避免检索结果过重。

### 2.2 User

```json
{ "id": "usr_01J...", "nickname": "阿岚" }
```

### 2.3 Tree（树）

```json
{
  "id": "tre_01J...",
  "owner": { "id": "usr_01J...", "nickname": "阿岚" },
  "visibility": "public",
  "root": {
    "poem_id": "p_3a9e...",
    "verse_id": "v_7c1f...",
    "dynasty": "唐",
    "author": "李白",
    "title": "静夜思",
    "content": "床前明月光，疑是地上霜。",
    "paragraphs": ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"]
  },
  "stats": {
    "public_nodes": 3,
    "participants": 2,
    "last_active_at": "2026-12-13T09:30:00Z",
    "in_rank": true
  },
  "permissions": {
    "can_set_visibility": false,
    "can_reply": true
  },
  "created_at": "2026-12-12T20:00:00Z",
  "updated_at": "2026-12-13T09:30:00Z"
}
```

- `root` 为诗根，只读、不可改、不可删；树的身份就是「从哪首诗开始」。
- `stats.public_nodes`：公共视图中可见的回复节点数（不含诗根）。
- `stats.participants`：公共可见回复的独立作者数（含树主），同 `daily_rank.participants` 口径。
- `stats.in_rank`：是否存在至少一条公共回复；`false` 即空树，不进主题/日榜/推荐。

### 2.4 Node（节点）

公共视图：

```json
{
  "id": "nod_01J...",
  "parent_id": "nod_01H...",
  "depth": 2,
  "author": { "id": "usr_01J...", "nickname": "B" },
  "type": "note",
  "content": "我也在看月亮",
  "anchor": {
    "verse_id": "v_7c1f...",
    "poem_id": "p_3a9e...",
    "author": "李白",
    "title": "静夜思",
    "content": "床前明月光，疑是地上霜。"
  },
  "via_hidden": true,
  "permissions": { "can_delete": false, "can_edit": false, "can_hide": false },
  "created_at": "2026-12-13T09:30:00Z"
}
```

- `parent_id` 是**展示父节点**：若原父节点被隐藏/删除，则指向最近的可见祖先；直接挂诗根时为 `null`。
- `depth` 从诗根下第一层记为 1，用于前端缩进。
- `via_hidden=true` 表示「上浮」，前端标注「接自一条已隐藏的笔记」；不暴露被隐藏节点的作者与内容。
- `type`：`note`（笔记）/ `reference`（引诗）。
- `anchor`：本节点挂载的诗句，默认继承父节点（见 4.2），可手动更换为另一首。

树主视角额外包含：

```json
{
  "status": "hidden_by_owner",
  "folded": true,
  "has_lifted_descendants": true
}
```

`folded=true` 表示该节点在公共视图中被折叠；`has_lifted_descendants` 提示其后代已上浮。作者本人视角同样可见 `status`。

### 2.5 Theme / RankEntry

```json
{
  "theme_id": "thm_01J...",
  "name": "月下怀人",
  "date": "2026-12-12",
  "imagery_tags": ["月", "思乡"],
  "status": "published"
}
```

```json
{
  "rank": 1,
  "theme": { "id": "thm_01J...", "name": "月下怀人" },
  "replies": 12,
  "participants": 5,
  "score": 9.2
}
```

`score = replies × 0.6 + participants × 0.4`，由离线任务结算后写入，接口只读。

## 3. 可见性与权限

### 3.1 谁能看到节点

设 `viewer` 为当前用户，`tree.owner` 为树主，`node.author` 为节点作者：

| 节点状态 | 访客（未登录）/ 非树主 | 树主 | 作者本人 |
| --- | --- | --- | --- |
| `visible`，作者是树主，树 `public` | 可见 | 可见 | 可见 |
| `visible`，作者是树主，树 `private` | 不可见 | 可见 | 可见 |
| `visible`，作者非树主 | 可见 | 可见 | 可见 |
| `hidden_by_owner`（仅树主可折叠他人节点） | 不可见 | 可见，标 `folded` | 可见，标 `folded`（自己的内容不被他人看到） |
| `deleted` | 不可见 | 不可见 | 不可见 |

补充规则：

1. **私密只藏树主自己的节点**，其他作者的节点保持公开，树页仍可达。
2. **树主不能删除他人节点**，只能折叠；**作者只能删除自己的节点**。
3. 删除是终态；折叠可撤销。
4. 私密树是否接受新的外部接力，PRD 未明确，本契约暂定「不再接受新接力」（`permissions.can_reply=false`），见 §8 待定项。

### 3.2 可见祖先链（上浮算法）

服务端在每次读取树时实时计算，**不写库**：

1. 从诗根开始，取所有未删除节点。
2. 按 3.1 过滤出 `viewer` 可见的节点集合 `V`。
3. 对 `n ∈ V`，沿原始 `parent_id` 向上找最近的可见祖先，作为 `display_parent`；找不到则挂诗根（`parent_id=null`）。若原始父链中存在被过滤的节点，标记 `via_hidden=true`。
4. 同一展示父节点下的子节点按 `created_at` 升序排列（上浮节点与原兄弟按时间混排，保持时间线直觉）。
5. 深度优先展开输出扁平数组，附带 `depth`。

示例（PRD §5.3）：

```text
数据：根(诗) → A笔记(hidden_by_owner) → B回复(visible)
公共视图：根(诗) → B回复(depth=1, via_hidden=true)
树主视图：根(诗) → A笔记(depth=1, folded=true, has_lifted_descendants=true)
                    → B回复(depth=1, via_hidden=true)   // A 被折叠，B 上浮
```

### 3.3 权限矩阵

| 操作 | 访客 | 登录用户 | 节点作者 | 树主 |
| --- | --- | --- | --- | --- |
| 浏览公开树 / 公开节点 | ✅ | ✅ | ✅ | ✅ |
| 浏览自己私密树的树主节点 | — | ❌ | — | ✅ |
| 接力（创建节点） | ❌ | ✅（公开树） | ✅ | ✅ |
| 编辑接力（正文/诗句关联） | ❌ | ❌ | ✅（自己的，v0.22.0） | ❌ |
| 删除节点 | ❌ | ❌ | ✅（自己的） | ❌ |
| 折叠 / 展开他人节点 | ❌ | ❌ | ❌ | ✅ |
| 切换树公开 / 私密 | ❌ | ❌ | — | ✅ |

## 4. 接口清单

| # | 方法 | 路径 | 说明 |
| --- | --- | --- | --- |
| 1 | POST | `/api/v1/auth/login` | 开发态登录（MVP，兼容保留） |
| 1a | POST | `/api/v1/auth/register` | 手机号+密码注册（持久账号） |
| 1b | POST | `/api/v1/auth/login/password` | 手机号+密码登录 |
| 1c | POST | `/api/v1/auth/bind` | 已登录账号绑定手机号+密码 |
| 1d | GET | `/api/v1/me/account` | 当前账号绑定状态 |
| 1e | GET | `/api/v1/changelog` | 内置版本记录与最新版本 |
| 1f | GET | `/api/v1/changelog/latest` | 仅最新一版（启动检查更新用，约 600B） |
| 2 | GET | `/api/v1/me` | 当前用户 |
| 3 | GET / POST | `/api/v1/verses/search` | 诗句 / 诗名 / 作者 / 朝代 / 整诗全文检索（跨句、标点不敏感） |
| 3a | GET | `/api/v1/search/hot` | 首页「查诗词」热搜：近 7 天真实检索词按时间衰减排序，数据不足用默认词补齐（匿名可用，v0.101.6） |
| 3b | POST | `/api/v1/verses/detect` | 文字内诗句识别：一段话里逐句溯源全诗（带位置） |
| 3f | POST | `/api/v1/clues/extract` | 内容线索提取：正文里提到的朝代/作者/意象自动成索引（匿名可用） |
| 3g | GET | `/api/v1/clues/{kind}/{value}` | 意象/情感索引：顺着写下的线索取相关名篇（kind=imagery/emotion） |
| 3c | POST | `/api/v1/verses/associate` | 意念匹配：一段想法（未含诗句）联想到相关诗（带 reason） |
| 3d | GET | `/api/v1/discover` | 诗库首页流：订阅推荐 + 冷启动精选 |
| 3h | GET | `/api/v1/discover/feed` | 发现页聚合：讨论广场帖子流 + 最新评论 + 今日一树 + 动人一评 + 其余公共树 + 按意象（跨区块去重，匿名可用，自动结算当天主题；v0.103.0 新增 `latest`；v0.104.0 新增 `posts` 讨论广场帖子流） |
| 3e | GET / POST / DELETE | `/api/v1/subscriptions` | 诗人 / 意象 / 诗单订阅（需登录，v0.62.0 扩展 `collection`） |
| 3i | GET | `/api/v1/collections` | 诗单目录与打卡进度（需登录，v0.62.0） |
| 3j | GET | `/api/v1/collections/{collection_id}` | 诗单详情与点亮状态（匿名可用，v0.62.0） |
| 3k | GET | `/api/v1/profiles` | 已上架人物串诗长文摘要（匿名可用，v0.67.0） |
| 3l | GET | `/api/v1/profiles/{author}` | 某位名人的生平串诗长文，文中引诗绑定 verse_id、人名可点、引诗卡带 poem_id 与共读计数（匿名可用，v0.67.0） |
| 3m | GET | `/api/v1/readings` | 共读：按 poem_id 聚合所有公共树上对同一首诗的读者解读（匿名可用，v0.69.0） |
| 4 | GET | `/api/v1/verses/{verse_id}` | 单句详情（含全诗） |
| 5 | GET | `/api/v1/poems/{poem_id}` | 单首详情（含全部句） |
| 5a | GET | `/api/v1/poems/{poem_id}/verses` | 整诗逐句 verse_id + 原文（供弹层选句挂诗） |
| 5a1 | GET | `/api/v1/poems/{poem_id}/comments?offset&limit` | 某首诗的公开评论（与卡片「N 条评论」同口径：挂靠根诗/锚定句/正文引用都算，去重，匿名可用） |
| 5a | GET | `/api/v1/authors/{author}?offset&limit` | 作者索引：全部诗词（按全网公认名篇榜单排序，其余按规整度兜底、分页、带总数） |
| 5a2 | GET | `/api/v1/authors/{author}/comments?offset&limit` | 关于某位作者诗词的全部公开评论（按内容归属：提到/引用其诗也算；直接给评论正文、评论者、提到的诗篇与挂靠树，匿名可用） |
| 5a3 | GET | `/api/v1/people/board` | 首页「读人物」人物板：池 = 28 位固定名家（含毛泽东）+ 教材/选本诗人 + 订阅过的 + 公开评论提到过的诗人，仅诗库有作者页者；返回总评论数与知名度并按综合分排序（匿名可用，v0.101.0；v0.101.2 扩池） |
| 5a4 | GET | `/api/v1/people/guide` | 人物志群像页：同一处境不同回答（4 组 × 4 人）、按活法看人物（19 个活法标签 / 140 位策展人物 + 实时存诗数/评论数/资料标）、深读人物入口、全库作者数（匿名可用，v0.101.7；v0.101.9 扩池） |
| 5a5 | GET | `/api/v1/people/random` | 随机遇见一位不在策展名单里的诗人，返回 `{author, dynasty}`（匿名可用，v0.101.7） |
| 5a6 | GET | `/api/v1/timeline/tang` | 唐诗三百年：51 位诗人按出生先后的时间线（初唐 15 / 盛唐 16 / 中唐 15 / 晚唐 5，四段含导语；代表作定位到库内诗篇 `verse_id`/`poem_id`；匿名可用，v0.113.0） |
| 5a7 | GET | `/api/v1/friend-topics` | 诗友圈话题列表：编辑策展五题摘要、对撞句、参演诗人、实时票数（匿名可用，v0.114.0） |
| 5a8 | GET | `/api/v1/friend-topics/{topic_id}` | 单个话题：诗人第一人称发言、引文、批注、三派表态与读者附写（匿名可用，v0.114.0） |
| 5a9 | GET | `/api/v1/friend-topics/{topic_id}/notes` | 话题下的读者回答（匿名可用，v0.114.0） |
| 5a10 | POST | `/api/v1/friend-topics/{topic_id}/votes` | 三派表态，一题一票可改选（需登录，v0.114.0） |
| 5a11 | POST | `/api/v1/friend-topics/{topic_id}/notes` | 读者附写一条回答，青绿单列不混进诗人串（需登录，v0.114.0） |
| 5b | GET | `/api/v1/dynasties/{dynasty}` | 朝代索引：代表诗人（编辑名单按文学史定序，无名单朝代回退按作品数并剔除非人名署名）+ 名篇精选 + 总数；`poets_order` 标 `curated`/`count` |
| 6 | POST | `/api/v1/trees/suggestions` | 新起点：按文本推荐 3 条候选诗 |
| 7 | POST | `/api/v1/trees` | 建树（挂诗；v0.104.0 支持 `root_verse_id:''` + `public` 建公开纯文字帖） |
| 7a | POST | `/api/v1/trees/free` | v0.102.0：获取/复用当前用户的个人自由想法树（不挂诗，私密） |
| 8 | GET | `/api/v1/trees/{tree_id}` | 树页（含可见祖先链） |
| 9 | PATCH | `/api/v1/trees/{tree_id}` | 公开 / 私密切换 |
| 10 | GET | `/api/v1/me/trees` | 手账：我的所有树 |
| 10a | GET | `/api/v1/public/trees` | 发现：全部公共树（按最近活跃降序，匿名可用） |
| 10b | GET | `/api/v1/me/overview` | 我的诗路：我写了多少句 / 关联多少首 + 对应完整列表 / 意象版图 |
| 10c | GET | `/api/v1/me/discussions` | v0.104.0：讨论广场「我参与的」——我发的帖（含仅自己可见的想法）与我在公开帖下的回复（需登录） |
| 11 | POST | `/api/v1/trees/{tree_id}/nodes` | 接力：写笔记 / 引诗 |
| 11a | POST | `/api/v1/trees/{tree_id}/branches` | v0.50.0：选句分枝，既以该句新起一棵树，又挂回原树 |
| 11b | PATCH | `/api/v1/nodes/{node_id}` | 作者编辑自己的接力（正文 + 诗句关联） |
| 12 | DELETE | `/api/v1/nodes/{node_id}` | 作者删除自己的节点 |
| 13 | POST | `/api/v1/nodes/{node_id}/hide` | 树主折叠他人节点 |
| 14 | POST | `/api/v1/nodes/{node_id}/unhide` | 树主展开 |
| 14b | GET | `/api/v1/notifications` | 消息列表（含未读数，需登录） |
| 14c | GET | `/api/v1/notifications/unread-count` | 未读消息数（需登录） |
| 14d | POST | `/api/v1/notifications/read` | 标记消息已读（需登录） |
| 15 | GET | `/api/v1/themes` | 某日主题列表 |
| 16 | GET | `/api/v1/themes/{theme_id}` | 主题详情（含参与树） |
| 17 | GET | `/api/v1/rank/daily` | 日榜 |
| 18 | GET | `/api/v1/health` | 健康检查与数据统计 |

## 5. 接口详情

### 5.1 认证与用户

#### POST `/api/v1/auth/login`

MVP 开发态登录，仅当服务以 `DEV_AUTH=1` 启动时开放；后续替换为 OAuth 回调，响应结构不变。

请求：

```json
{ "nickname": "阿岚" }
```

响应 `200`：

```json
{
  "token": "s1.usr_01J...2f9a0c...",
  "user": { "id": "usr_01J...", "nickname": "阿岚" }
}
```

> **令牌格式（v0.76.0 起）**：`s1.<user_id>.<sig>`，`sig = HMAC-SHA256(secret, "s1.<user_id>")` 前 32 位十六进制。
> 密钥取环境变量 `SHICI_TOKEN_SECRET`，否则读 `<数据库目录>/token_secret`（首次自动生成、0600）。
> 旧 `dev_<user_id>` 形式仅在 `DEV_AUTH=1` 时仍被接受（本地开发/测试）；生产部署**不设 `DEV_AUTH`**，
> 此时 `dev_` 形式与本节 `/auth/login` 一并失效。伪造/篡改签名的令牌在需鉴权处一律 `401 UNAUTHORIZED`。

#### POST `/api/v1/auth/register`

手机号 + 密码注册持久账号。手机号 11 位、以 1 开头；密码 6–64 位；昵称 1–32 字。手机号唯一。

请求：

```json
{ "phone": "13800000000", "password": "secret123", "nickname": "阿岚" }
```

响应 `200`： `{ "token": "s1.<user_id>.<sig>", "user": { "id": "usr_...", "nickname": "阿岚", "phone": "13800000000" } }`
- `400 VALIDATION_ERROR`：手机号/密码/昵称格式错误
- `409 CONFLICT`：手机号已注册

密码用 PBKDF2-HMAC-SHA256 加盐哈希存储（10 万轮），不落明文。

#### POST `/api/v1/auth/login/password`

手机号 + 密码登录。`user.id` 与注册时一致，令牌相同，用户数据跨登录延续。

请求： `{ "phone": "13800000000", "password": "secret123" }`

响应 `200`：同注册响应结构。`401 UNAUTHORIZED`：手机号或密码错误 / 未注册。

#### POST `/api/v1/auth/bind`

给当前（含开发态）账号绑定手机号+密码，`user_id` 不变，已建的树/手账保留。需登录。

请求： `{ "phone": "13900000000", "password": "secret123" }`

响应 `200`： `{ "token": "s1.<user_id>.<sig>", "user": { "id": "usr_...", "nickname": "...", "phone": "..." } }`
- `409 CONFLICT`：手机号已绑定到其它账号

#### GET `/api/v1/me/account`

需登录。`200` 返回 `{ "id", "nickname", "phone", "bound": bool, "created_at" }`，`bound` 表示是否已绑定手机号。

#### GET `/api/v1/changelog`

内置版本记录，无需登录（匿名可读）。`200` 返回：

```json
{
  "current_version": "0.33.1",
  "latest_version": "0.33.1",
  "releases": [ { "version": "0.33.1", "date": "2026-12-20", "title": "...", "changes": ["..."] } ]
}
```

数据源为 `server/changelog_data.py`，发版时追加一条并同步 `VERSION`。检查更新：客户端用本地记录的已读版本对比 `latest_version`。该接口与 `/health` 均返回 `Cache-Control: no-store`，避免移动端浏览器缓存导致版本记录停留在旧版。

#### GET `/api/v1/changelog/latest`

同理免登录、`Cache-Control: no-store`，只返回最新一版，供启动时检查更新（完整 `/changelog` 约 56KB，启动无需全量拉）：

```json
{ "current_version": "0.75.0", "latest_version": "0.75.0", "date": "2026-12-25", "title": "...", "changes": ["前 3 条"] }
```

#### 静态资源缓存策略（v0.75.0）

`/app/` 下带 `?v=<当前 VERSION>` 的 js/css 返回 `Cache-Control: public, max-age=31536000, immutable`（发版改版本号即换 URL）；入口 HTML、manifest、sw.js、图标及无版本号/旧版本号资源返回 `no-cache, must-revalidate`（ETag 协商 304）。全站响应经 gzip 压缩（≥1KB 的文本/JSON）。

#### GET `/api/v1/me`

`200` 返回 `User`；未登录 `401 UNAUTHORIZED`。

### 5.2 诗库

#### GET `/api/v1/verses/search`

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `q` | string | 必填 | 诗句、片段、诗名、作者或朝代（自动简繁转换、忽略标点；支持跨句组合） |
| `limit` | int | 10 | 上限 50 |
| `fuzzy` | bool | true | 是否开启一字异文近似 |
| `include` | string | — | 传 `poem` 时每条结果附带全诗 |
| `track` | bool | true | 是否计入首页热搜；内部联动查询传 `false`（翻页 `offset>0`、无结果、长句、单字本就不计） |

响应 `200`：

```json
{
  "items": [
    {
      "verse_id": "v_7c1f...",
      "poem_id": "p_3a9e...",
      "dynasty": "唐",
      "author": "李白",
      "title": "静夜思",
      "line_no": 0,
      "content": "床前明月光，疑是地上霜。",
      "content_simple": "床前明月光，疑是地上霜。",
      "match": "exact",
      "fame": 0.93,
      "comment_count": 2,
      "my_comment": false
    }
  ],
  "next_cursor": null,
  "author": null,
  "works": {
    "total": 1,
    "items": [
      {
        "id": "wrk_...",
        "profile_author": "苏轼",
        "kind": "essay",
        "kind_label": "随笔",
        "title": "在黄州，苏轼如何把日子过成诗",
        "summary": "……",
        "excerpt": "……",
        "char_count": 47,
        "note_count": 0
      }
    ]
  }
}
```

`works`：诗词共建作品检索（标题 / 简介 / 人物 / 正文模糊匹配，相关性按 标题 → 人物 → 简介 → 正文 排序；单字查询不扫正文，避免两万字长文命中任意常用字）；只返回公开作品，登录用户额外能搜到自己的私密作品；最多 6 篇。前端在诗句结果下方同屏展示，与诗作卡片互相引用。

**诗作卡片状态**：`/verses/search`、`/authors/{author}`、`/dynasties/{dynasty}`（`featured`）、`/discover`、`/collections/{id}`、`/clues/{kind}/{value}`、`/me/overview`（`poems` 与 `starters`）返回的每首诗都带两个字段：

- `comment_count`：公共可见评论（公共树节点 + 人物志公开长文/作品/年谱小说划线评论）里涉及这首诗的条数（挂靠树根诗、锚定句、正文关联引用都算；同评论者同正文的副本去重；私密树、私密作品与回收站作品评论不计入）。
- `my_comment`：当前登录用户写过的评论是否涉及这首诗（含自己私密树里的评论与自己私密作品里的评论）；匿名访客恒为 `false`。

`author`：当 `q` 恰好是某位作者名（繁简/字号别名归一）时返回规范作者名（如「苏轼」），否则 `null`；前端据此把「直接搜作者」切到与人物志「诗作」完全一致的作者页（全部诗作 + 关于其诗词的评论）。

排序沿用现有检索实现：匹配层级（精确句 > 前缀 > 诗名/作者/朝代/全诗 > 包含 > 异文）→ `fame` → 句长。整诗全文检索基于 FTS5 trigram 索引（随 `data/poetry.db` 本地存储，可用 `scripts/poem_fts.py` 重建），缺失时自动降级到单句检索。

#### POST `/api/v1/verses/search`

与 GET 等价，参数改放 JSON body；响应结构完全一致。用于中文查询避开部分预览代理对 URL 查询串的错误解码。

```json
{ "q": "明月", "limit": 20, "fuzzy": true, "include": "poem", "track": true }
```

`q` 必填（1–100 字）；`limit` 上限 50；`include=poem` 时附带全诗；`track=false` 不计入首页热搜（默认 `true`）。GET 接口语义与调用方式保持不变。

#### GET `/api/v1/search/hot`

首页「查诗词」热搜（匿名可用，v0.101.6）。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `limit` | int | 5 | 返回词数，上限 10 |

响应 `200`（`Cache-Control: no-store`）：

```json
{ "items": [{ "word": "明月", "hits": 12 }, { "word": "苏轼", "hits": 8 }], "window_days": 7 }
```

- 统计口径：只记 `/verses/search` 首屏（`offset=0`）、`track=true` 且有结果的检索词；归一化（繁转简 + 去标点空白）后按北京时间按天累计次数，只记 2–8 字关键词（长句 / 单字不记），不记用户身份与 IP。
- 排序：最近 7 天按天衰减求和（当天权重 1，每早一天 ×0.72）降序；不足 `limit` 时用默认词 `明月 / 相思 / 苏轼 / 如梦令 / 长江` 补齐，补齐项 `hits=0`。
- 首页每次进入都会重新拉取；前端先用默认词立即渲染，再替换为接口结果。

#### POST `/api/v1/works/import`

上传作品前的格式识别与自动整理（需登录，不落库）：

```json
{ "source": "file", "filename": "黄州记.docx", "data": "<base64>" }
{ "source": "url", "url": "https://example.com/article" }
```

- 支持 Word（`.docx`）、Markdown（`.md`）、TXT（`.txt`）、公开网页链接与公众号文章；旧版 `.doc` 请另存为 `.docx`。
- 返回 `{title, text, paragraphs, styles, blocks, char_count, format, format_label, truncated, warning}`，`text` 为整理后的「一段一行」纯文本，可直接填入编辑框继续修改；`blocks` 为 `[{text, style}]`，`styles` 与 `paragraphs` 一一对应，供编辑器保存时保留排版。
- 自动整理：剥离 Markdown 标记、合并段内硬换行、去除空段与脚本/导航；超过 50,000 字自动截断并置 `truncated: true`。
- 网页链接仅允许 `http/https`，逐跳校验并拒绝内网 / 本机地址（防 SSRF），限制 15 秒超时、最多 3 次跳转、6MB 响应；文件上限 8MB。
- 普通网页优先提取 `article` / `main` / 常见正文容器，取不到再退回整页；公众号文章（`mp.weixin.qq.com` 或带 `js_content` / `rich_media_content` 的页面）只取正文容器与文章标题，读不到正文时提示复制正文上传。
- 公众号文章会按内联样式识别排版层级：`hero`（封面标题）、`subtitle`、`tagline`、`label`、`toc`（卷目）、`chapter-label/title/meta`（章节）、`callout`（卷首语）、`poem-index/title/meta`（诗题信息）、`verse`（诗句）、`note`（注解）、`section-title`、`end`；文末「点个在看」等引导语会裁剪。

#### 作品段落样式与诗句链接

- `POST /api/v1/profiles/{author}/works` 与 `PATCH /api/v1/works/{work_id}` 可额外传 `styles: string[]`，与 `content` 按行对齐（数量不一致返回 400）；不传时每段为普通样式 `p`。编辑未传 `styles` 会退回普通段落。
- `GET /api/v1/works/{work_id}` 返回的每个 `paragraphs[i]` 含 `{block_key, text, style, verse_links}`；`style` 取值同导入样式，`verse_links` 为 `[{start, end, verse_id, poem_id, author, title, content, text}]`，目前对 `verse` 段落自动识别，前端据此把诗句做成可点开全诗的链接。

#### 作品类型与人物

`GET /api/v1/works` / `POST /api/v1/profiles/{author}/works` / `PATCH /api/v1/works/{work_id}` 的 `kind` 取 `article`（文章）、`novel`（小说）、`comment`（评论）、`essay`（随笔）、`other`（其他）。`PATCH` 可传 `profile_author` 改挂人物，作品评论随人物迁移并重算锚点。

#### 作品回收站（软删除）

- `DELETE /api/v1/works/{work_id}` 改为把作品移入作者自己的回收站（写入 `deleted_at`），作品与划线评论先保留；普通列表、搜索、详情、评论接口都看不到回收站里的作品（作者本人访问详情返回 404 并提示到回收站恢复）。
- `GET /api/v1/works/recycle`（需登录）返回自己的回收站：`{total, items}`，条目含 `deleted_at`、`note_count` 等作品字段，按删除时间倒序。
- `POST /api/v1/works/{work_id}/restore`（需登录，仅作者）恢复作品，评论与诗句链接原样回来，返回作品详情。
- `DELETE /api/v1/works/{work_id}/permanent`（需登录，仅作者）彻底删除回收站里的作品并清理其划线评论；作品不在回收站时返回 400。

#### 人物志资料的统一划线评论

长文、年谱、小说、共建作品共用 `profile_note` 与同一套划选评论规格：划选任意一句写评论、作者可编辑/删除自己的评论、其他用户可回复且回复可再回复；每个域的锚点相互隔离。评论域由 `profile_id + work_id` 决定：

| 资料 | `work_id` | `block_key` |
| --- | --- | --- |
| 策展长文 | `''` | `intro:0` / `s{si}:b{bi}` / `outro:0` |
| 共建作品 | `<作品ID>` | `p0`、`p1`… |
| 年谱 / 小说等静态素材 | `mat:<material_key>` | `b0`、`b1`…（按 `<p>` 顺序） |

静态素材接口（`material_key` 取 `chronicle:sushi`、`novel:xinqiji`）：
- `GET /api/v1/materials/{material_key}` 返回 `{key, title, kind, profile_author, blocks: [{block_key, text}], anchors, total}`，供前端给静态段落赋稳定 `data-pf-block` 并就地渲染批注虚线与上标数字。
- `GET /api/v1/people/featured` 首页人物志轮播精选（匿名可读）：自动从长文、年谱、小说、公开未删共建作品挑选吸引力段落，按 长文→年谱→小说→共建 四类穿插返回 `{date, total, items: [{id, kind, kind_label, author, heading, sub, text, excerpt, block_key, chapter, slug, work_id, href}]}`；`href` 自带 `?b=<block_key>`（小说附 `&ch=`），前端可直达对应段落定位高亮；前端每 2 分钟自动轮播一次，支持圆点点击与卡片左右滑动（触摸/鼠标拖动，手动切换后重新计时 2 分钟）。首页改版后前端暂不展示轮播，接口与组件保留备用。
- `GET /api/v1/people/board` 首页「读人物」人物板（匿名可读）：人物池按来源叠加（仅保留诗库确有作品、且排除无名氏 / 诗经等非个人署名的人）：① 28 位固定名家（含毛泽东）；② 教材与通行选本诗人（小学 / 中学 / 高中必背 + 唐诗三百首 / 宋词三百首 / 元曲三百首与作者专题）；③ 所有用户订阅过的诗人（`subscription.kind='poet'`）；④ 公开评论正文里明确提到的诗人（与评论归属同一套作者词表，私密树 / 隐藏评论 / 私密划线不参与）。返回 `{total, items: [{author, dynasty, comment_count, fame}]}`。`fame`（知名度）= 公开名篇种子表条数 + 教材必背入选篇数（毛泽东诗词已收入名篇种子表，不再单独加分）；`comment_count` 与 `/authors/{author}/comments` 同口径（公开树节点 + 公开人物志划线评论，按正文提到的作者 / 引用诗句作者 / 锚点诗作者归属，同人同正文去重；私密树、隐藏节点、私密作品/回收站不计）。排序综合分 `0.5*(fame/max_fame) + 0.5*(comment_count/max_comments)` 降序，同分依次按评论数、知名度、固定人序。结果按「库路径 + 签名」缓存，评论 / 正文 / 订阅 / 作品可见性变化自动失效。
- `GET /api/v1/materials/{material_key}/notes` 锚点汇总；`GET /api/v1/materials/{material_key}/notes/{anchor_key}` 某句下全部评论与回复（匿名可读）；`GET /api/v1/materials/{material_key}/notes/all` 全文划线评论分组汇总（`{total, groups: [{anchor_key, block_key, start, end, end_block_key, quote, count, items}]}`，按正文段落顺序，含回复，匿名可读）。长文与共建作品同口径：`GET /api/v1/profiles/{author}/notes/all`、`GET /api/v1/works/{work_id}/notes/all`。三类 `/notes/all` 均由前端统一评论弹层复用，支持在总览中直接回复、编辑、删除并跳回对应划线处。
- `POST /api/v1/materials/{material_key}/notes`（需登录）写入评论，锚点按 `block_key + start/end + quote` 校验；支持跨段落划选：可选字段 `end_block_key` 为空串表示同段（历史行为不变），非空时 `block_key`/`start` 是起始段与起点偏移、`end_block_key`/`end` 是结束段与终点偏移（结束段须在正文块顺序上位于起始段之后），`quote` 为起段后缀到末段前缀按正文块顺序以换行 `\n` 连接（空片段不占行）；跨段时 `anchor_key` 将结束段信息纳入哈希。锚点汇总、详情与 `/notes/all` 分组均回传 `end_block_key`（同段为空串），历史同段数据零迁移。`PATCH` / `DELETE /api/v1/materials/{material_key}/notes/{note_id}` 仅作者可编辑或删除自己的评论（删除后他人回复保留并上浮）；`POST /api/v1/materials/{material_key}/notes/{note_id}/replies` 可任意层级回复并继承原锚点（含 `end_block_key`）。
- 三类评论域（长文 / 共建作品 / 静态素材）的 `POST`、`PATCH`、回复请求体均接受可选 `verse_links`（与站外节点同一套字段白名单、位置合法与 `verse_id` 存在性校验；不传时仍自动 `detect`，传 `[]` 表示取消全部关联）；每条评论与回复都返回 `verse_links` 与 `clues`（朝代/作者/意象线索 chip），供前端与站外评论共用同一套 `.cmt` 渲染与停笔识别组件。
- 公开的人物志评论（含回复）凡 `verse_links` 命中某首诗，即同步进入该诗的诗评 `/poems/{poem_id}/comments`、诗卡 `comment_count` / `my_comment`、作者页评论与共读池；评论弹层里的诗句链接点开全诗时直达「关于这首诗的评论」。私密作品与回收站作品评论不进入任何公开聚合，只计入作者本人 `my_comment`。

- `GET /api/v1/people/guide` 人物志群像页（匿名可读）：返回 `{scenes, chips, people, deep, author_total}`。`scenes` 为 4 组「同一处境，不同回答」（被贬之后 / 边塞风沙 / 乱世之中 / 退隐山野），每组 4 人，含 `author / dynasty / quote / mood`；`chips` 为 19 个活法筛选项（全部 / 被贬 / 边塞 / 乱世 / 隐居 / 布衣 / 少年成名 / 亡国 / 漫游 / 苦吟 / 忠烈 / 闺阁 / 禅意 / 狂放 / 怀古 / 市井 / 大器晚成 / 早逝 / 忧民）；`people` 为 140 位策展人物，含 `author / dynasty / life / quote / oneline / poem_count / comment_count / materials`，其中 `poem_count` 与 `/authors/{author}` 同口径（一次批量扫描、首句去重后的 total，按库指纹落盘 `<db>.people_guide.json`），`comment_count` 复用人物板扫描与缓存，`materials` 为已收录资料标（长文 / 年谱 / 小说）；`deep` 为深读人物（苏轼长文主卡 + 年谱 / 小说小卡，含跳转 slug）；`author_total` 为全库作者数。

- `GET /api/v1/timeline/tang` 唐诗三百年（匿名可读）：返回 `{title, subtitle, total, periods}`，`periods` 四段 `{id, name, motto, intro, poets}`（`early/high/mid/late` 对应初唐/盛唐/中唐/晚唐），每段 `poets` 按 `born` 升序，字段 `name / style / born / life / origin / group / note / works`；`works` 为 `{title, verse_id, poem_id}`，由服务端按「简体作者 + 简体诗题」定位库内诗篇与首句 verse，定位不到时 `verse_id`/`poem_id` 为空串（前端只展示篇名不开链接）。编辑数据存于 `server/tang_timeline.py`，按库文件指纹进程内缓存。

#### GET `/api/v1/verses/{verse_id}`

`200` 返回 `Verse`（含 `poem`）；不存在 `404`。`kind` 为体裁大类（`shi`/`ci`/`wen`），`genre` 为古文体裁标签（赋/记/说/序/论/表/铭，诗词为空，见 0.34.0）。

#### GET `/api/v1/poems/{poem_id}`

```json
{
  "poem_id": "p_3a9e...",
  "dynasty": "唐",
  "kind": "shi",
  "author": "李白",
  "title": "静夜思",
  "paragraphs": ["床前明月光，疑是地上霜。", "举头望明月，低头思故乡。"],
  "verses": [ { "verse_id": "v_7c1f...", "line_no": 0, "content": "床前明月光，疑是地上霜。" } ]
}
```

#### GET `/api/v1/poems/{poem_id}/comments`

某首诗的公开评论，匿名可用。`offset`（默认 0）、`limit`（默认 20，1–100）。口径与诗卡上的 `comment_count` 完全一致：评论挂靠树的根诗、锚定的诗句、正文关联引用到这首诗都算；同一评论者相同正文（简繁/标点归一）的复制副本只保留一条；按时间倒序。

评论来源包含两类：① 公共树下可见节点；② 人物志公开划线评论（策展长文、公开共建作品、年谱/小说素材），以及其下的公开回复。私密作品与回收站里作品的评论不计入公开列表与公开计数（本人私密作品评论只影响自己的 `my_comment`）。网页端全诗弹层用它直接铺开评论文字。

每条带 `source`：

- `source: "tree"`：`node_id`、`tree_id`、`author`、`content`、`verse_links`、`clues`、`root`（挂靠根诗）；前端点卡片进树并定位节点。
- `source: "profile"`：`note_id`、`parent_id`、`profile_id`、`profile_author`、`source_kind`（`profile` 长文 / `work` 共建作品 / `material` 年谱小说素材）、`source_title`（作品或素材标题）、`material_key`、`work_id`、`anchor_key`、`author`、`content`、`verse_links`、`clues`、`root` 为空；前端据此注明「人物志 · 《作品》」并点回原资料对应锚点评论弹层。

```json
{
  "poem_id": "p_3a9e...",
  "total": 3,
  "items": [
    { "source": "tree", "node_id": "nod_...", "tree_id": "tre_...", "author": "拾句人",
      "content": "横看成岭侧成峰，换个角度真不一样。", "verse_links": [],
      "created_at": "2026-12-25T19:19:59.388190Z",
      "root": { "verse_id": "v_...", "title": "题西林壁", "author": "苏轼",
                "content": "横看成岭侧成峰，远近高低各不同。", "paragraphs": ["……"] } },
    { "source": "profile", "note_id": "pnt_...", "parent_id": "", "profile_id": "sushi",
      "profile_author": "苏轼", "source_kind": "work", "source_title": "苏轼100首经典诗词",
      "material_key": "", "work_id": "wrk_...", "anchor_key": "ann_...",
      "author": "鲁镇老廖", "content": "……人生到处知何似，应似飞鸿踏雪泥……",
      "verse_links": [{ "verse_id": "v_...", "poem_id": "p_...", "author": "苏轼",
                        "title": "和子由渑池怀旧", "content": "人生到处知何似，应似飞鸿踏雪泥。" }],
      "clues": [{ "kind": "imagery", "value": "雪", "label": "雪" }],
      "created_at": "2026-12-27T07:13:00.000000Z",
      "root": { "verse_id": "", "title": "", "author": "", "content": "", "paragraphs": [] } }
  ]
}
```

#### GET `/api/v1/authors/{author}`

作者索引，匿名可用。`offset`（默认 0）、`limit`（默认 30，1–200）。名篇优先排序（见变更记录 0.30.0）；每首诗按规范化首句去重（同源的整句版/半句版只留一条，见 0.31.1）。item 含 `verse_id`/`title`/`first_line` 与 `paragraphs`（开头若干行，供前端合句成完整语义句，见 0.31.0）。作者名按繁简 + 字号别名归一（见 0.34.2）：查询任一写法返回同一人全部作品，`author` 为简体规范名，`aliases` 为被合并的别名（仅当查询名非规范名时出现）。

```json
{
  "author": "苏轼",
  "total": 3945,
  "items": [
    { "verse_id": "v_...", "poem_id": "p_...", "dynasty": "宋", "author": "苏轼",
      "title": "定风波", "first_line": "莫听穿林打叶声。", "first_line_simple": "莫听穿林打叶声" }
  ]
}
```

#### GET `/api/v1/authors/{author}/comments`

关于这位作者诗词的全部公开评论，匿名可用。`offset`（默认 0）、`limit`（默认 10，1–50）。按评论时间倒序；来源包含公共树（`visibility='public'`）下状态可见的节点，以及人物志公开划线评论（长文 / 公开共建作品 / 年谱小说素材；私密作品与回收站排除）；私密树与隐藏评论不计入；作者名按繁简 + 字号别名归一（与 `/authors/{author}` 同一口径）。

**去重**：同一段评论被复制到多棵树（例如同一内容同时存在于《桂枝香》与《月下独酌》两棵树），或在树评论与人物志评论中留下同一评论者相同正文时，按「评论者 + 归一化正文（简繁/标点/空白）」只保留一条，避免作者页出现两条一模一样的评论；原文不受影响。

**按内容归属作者**：评论不一定只归挂靠树根诗的作者。正文明确提到的作者名、正文真正引用的诗句作者（同一作者 ≥2 句或合计 ≥5 字）、锚点落在别的诗上时的锚点诗作者，都算该评论的归属作者；只有完全没有其他作者信号时才回落到挂靠树根诗的作者（人物志评论回落到该资料所属人物）。因此挂在苏轼《题西林壁》下、实际大谈曹操/杜甫的评论，会出现在曹操/杜甫的评论里，不再算进苏轼。响应每条附 `source`（`tree` / `profile`）与 `poems`（这条评论在该作者名下谈到的诗篇名，最多 3 首；没有则树评论前端回落到 `root.title`）。`source: "profile"` 时另附 `note_id`、`parent_id`、`profile_id`、`profile_author`、`source_kind`、`source_title`、`material_key`、`work_id`、`anchor_key`，前端可点回原资料并打开对应划线评论弹层。

```json
{
  "author": "曹操",
  "total": 3,
  "items": [
    { "node_id": "nod_...", "tree_id": "tre_...", "author": "评诗客",
      "content": "……评论文字……", "verse_links": [], "created_at": "2026-12-25T18:32:19.000000Z",
      "poems": ["观沧海", "短歌行"],
      "root": { "verse_id": "v_...", "title": "题西林壁", "author": "苏轼",
                "content": "不识庐山真面目，", "paragraphs": ["……"] } }
  ]
}
```

#### GET `/api/v1/dynasties/{dynasty}`

朝代索引，匿名可用。朝代名按库内原值（唐、宋、明末清初等 27 种）。

```json
{
  "dynasty": "唐",
  "total": 106802,
  "poet_count": 5456,
  "poets": [ { "author": "李白", "count": 2314 } ],
  "poets_order": "curated",
  "featured": [ { "verse_id": "v_...", "poem_id": "p_...", "title": "春望",
                  "first_line": "国破山河在，", "author": "杜甫", "dynasty": "唐" } ]
}
```

代表诗人：`poets` 按 `server/dynasty_poets.py` 的编辑名单定序（如唐：李白 / 杜甫 / 白居易 / 王维 / 李商隐 / 杜牧…，只列该朝代确实收录者，`count` 为该朝代作品数），`poets_order` 为 `curated`；不在名单内的朝代回退「按作品数取前 20」，`poets_order` 为 `count`，并剔除「不详」「无名氏」「两汉乐府」这类非人名署名。

#### POST `/api/v1/clues/extract`

内容线索提取，匿名可用。从接力正文里识别朝代 / 作者 / 意象，作为「自生长」索引点。body：`{ "text": "...", "limit": 4 }`。作者只认白名单 + 高频词表（避免冷门名误命中），朝代单字需语境校验，近义意象归一去重，最长匹配不重叠；朝代/作者最多 2 个、意象最多 2 个。

```json
{ "items": [
  { "kind": "author", "value": "苏轼", "label": "苏轼" },
  { "kind": "imagery", "value": "月", "label": "月" }
] }
```

#### GET `/api/v1/clues/{kind}/{value}`

意象 / 情感索引，匿名可用。`kind` 为 `imagery` 或 `emotion`（其它值返回 400），`limit` 默认 24（1–48）。经典锚点优先、不足再补意象联想；每个 item 附 `paragraphs`（供前端按合句规则展示）。供前端 `#/imagery/{value}` 页使用。

```json
{ "kind": "imagery", "value": "月", "total": 24, "items": [
  { "verse_id": "v_...", "poem_id": "p_...", "author": "苏轼", "title": "水调歌头",
    "content": "明月几时有", "paragraphs": ["明月几时有，", "..."] }
] }
```

> 节点序列化（`GET /api/v1/trees/{id}`、接力响应）里每个 note 节点附带 `clues` 字段（同上 items），前端树卡据此直接渲染线索 chip。

### 5.3 建树

#### POST `/api/v1/trees/suggestions`

新起点：用户输入一段文字，系统从诗库召回候选（默认 3 条），**未选定不能建树**。

请求：

```json
{ "text": "今晚月亮很亮，想起家里", "limit": 3 }
```

响应 `200`：

```json
{
  "terms": ["月", "故乡"],
  "items": [
    { "verse_id": "v_7c1f...", "author": "李白", "title": "静夜思", "content": "床前明月光，疑是地上霜。", "match": "contains", "fame": 0.93 }
  ]
}
```

召回兜底：关键词命中为空时，返回同作者或高 `fame` 的热门句（`match` 标为 `fallback`，便于前端提示）。

#### POST `/api/v1/verses/detect`

v0.21.0 新增。输入一段自由文字，识别其中**直接引用**的诗句，逐句溯源到全诗，返回带原文位置的注释。可含多位诗人的名句，各自独立关联；诗句嵌在口语里（「他说天生我材必有用」）也能识别。`limit` 默认 30（v0.34.1 起，上限 50）：此前默认 12 且满额即停，长段落里靠后的名句会被截断不识别。

请求：

```json
{ "text": "他说天生我材必有用，又念对酒当歌，竹杖芒鞋轻胜马。", "limit": 12 }
```

响应 `200`（`start`/`end` 为片段在原文中的字符下标，半开区间）：

```json
{
  "items": [
    { "start": 2, "end": 9, "text": "天生我材必有用", "verse_id": "v_...", "poem_id": "p_...", "dynasty": "唐", "author": "李白", "title": "将进酒", "content": "天生我材必有用，" }
  ]
}
```

识别规则：按标点切段 → 段内滑窗整句精确匹配（4–14 字，含异文别名映射）→ 剥离开头的口语/虚词（又/念/说等）→ 同一句有多首诗时按内置名家优先级选著名的一首 → 太短片段（<4 字）与纯口语不识别。同一首诗里的两句（如「对酒当歌」「人生几何」）分别作为独立注释返回。

关联结果随节点提交时放在 `verse_links` 字段（见下），服务端做字段白名单、位置合法与 `verse_id` 存在性校验；前端据此把正文里的诗句就地着色，点击弹全诗、长按改挂。

#### POST `/api/v1/verses/associate`

v0.23.0 新增。**意念匹配**：输入一段想法（可以完全不含诗句），联想到意境相通的诗并说明缘由。词典规则驱动（意象词典 + 经典锚点），无模型、无外部算力，全库近千万句下仍在毫秒级完成。与 `detect` 的区别：`detect` 找文字里**直接引用**的诗句，`associate` 找与意思**相通**的诗。

请求：

```json
{ "text": "今晚月色真好，有点想家", "limit": 6 }
```

响应 `200`：

```json
{
  "imagery": ["月", "思乡"],
  "items": [
    { "verse_id": "v_...", "poem_id": "p_...", "author": "李白", "title": "静夜思", "content": "举头望山月，", "reason": "月", "reason_kind": "imagery", "match": "imagery" }
  ]
}
```

v0.102.0 起按来源分四路，`match` 与 `reason_kind` 同值，前端据此展示来源并决定是否自动挂诗：

| `match` | 触发条件 | `reason` | 是否自动挂诗 |
| --- | --- | --- | --- |
| `detect` | 文本含 ≥5 字的诗句（`detect` 精确命中，不要求出自名篇表） | `识别到诗句` | 是（默认选中；识别到多首诗时由用户点选） |
| `snippet` | 整段文本为 3–6 字短片段，且在名篇中匹配到 | `短句匹配` | 是（默认选中） |
| `imagery` | 命中意象词典标签，再取经典锚点 + 泛匹配补全 | 命中的意象（如 `月`、`失意`） | 是（默认选中） |
| `recommend` | 以上均未命中：按文本摘要稳定轮换经典名篇池 | `推荐` | 否，仅展示候选供点选，不点则不挂诗 |

- 每项还带 `paragraphs`（该诗全文分段），供前端展示与归属判断。
- 按 `poem_id` 每诗一条、按正文前 14 字去重；`items` 最多 `limit` 条（默认 3）。
- 无命中时不再固定回退李白《月下独酌》，`imagery` 命中但无诗句时同样落到 `recommend`。

#### GET `/api/v1/discover`

v0.23.0 新增。诗库首页流：按订阅推荐 + 冷启动精选。匿名可用（用默认名家与经典意象兜底，避免空页）。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `limit` | int | 6 | 1–12 |

响应 `200`：`items` 为诗笺数组（每项含 `verse_id`/`content`/`author`/`title`/`dynasty`/`reason`/`poem`，`subscribed` 标记是否来自真实订阅），`sources` 为来源标签（如 `订阅·苏轼`、`意象·思乡`，无订阅时为 `为你精选`）。按 `poem_id` 与开头去重，保证题材多样。

#### GET `/api/v1/discover/feed`

发现页聚合（匿名可用；当天未结算主题时自动触发 `settle_daily()`）。响应 `200` 同时包含旧版区块与 v0.104.0 的讨论广场数据：

- `posts`（v0.104.0）：讨论广场帖子流（最多 100 条，按 `last_active_at` 倒序）。每棵公开树聚合为一帖：挂诗帖 `kind='poem'`（`root` 为诗信息，`title` 为空、`body` 即主帖正文）；纯文字帖 `kind='text'`（`root.verse_id=''`，`title`/`body` 按主帖首行或首句拆分）。公共字段：`tree_id`、`visibility`、`owner{id,nickname}`、`main{node_id,author{id,nickname},content,created_at}`（树主首条可见节点为主帖）、`reply_count`（除主帖外的可见节点数）、`last_reply{node_id,author,content,created_at}|null`、`created_at`、`last_active_at`。
- 兼容字段：`featured` / `latest`（最新 3 条公开评论）/ `highlights` / `trees` / `themes`。

#### GET / POST / DELETE `/api/v1/subscriptions`

v0.23.0 新增，v0.62.0 扩展 `collection`。诗人 / 意象 / 诗单订阅，需登录（`401`）。`kind` 为 `poet`、`imagery` 或 `collection`，`value` 长 1–40。POST 幂等（重复不产生重复项），DELETE 按 `kind`+`value` 删除。

```json
// POST / DELETE 请求（诗单订阅：订阅即开启对应打卡挑战）
{ "kind": "collection", "value": "tang300" }
{ "kind": "collection", "value": "author:曹操" }
{ "kind": "poet", "value": "苏轼" }
// 三种方法均响应 { "items": [ ... ] }
```

`collection` 的 `value` 为诗单 id（见 `/api/v1/collections`）。订阅诗单后 `/api/v1/discover` 从该诗单名篇轮转喂句，`sources` 含 `订阅·<诗单名>`。

#### GET `/api/v1/collections`

v0.62.0 新增。诗单目录与打卡进度（需登录，`401`），**订阅与挑战共用同一套诗单**。一次返回 `subscribed`（已订阅诗单进度）与 `catalog`（可选挑战，按已遇进度降序）。每份诗单含 `id`/`name`/`group`/`desc`/`total`/`done`/`remaining`/`subscribed`/`sample`（前 3 首）。

进度口径：诗单成员按 `fold_key("".join(paragraphs))[:14]` 繁简归一指纹与「我遇到的诗」（写评论时 `anchor_verse_id` + `verse_links` 牵涉的 poem）求交，写评论即自动点亮，不额外打卡。成员解析走 `(author, normalized_simple LIKE '锚点%')` 索引（作者名简繁双写法），按库 mtime 缓存在 `<db>.collections.json`，只读不改库。

预置诗单：`tang300`/`song300`/`yuan300`（经典选本）、`primary`/`middle`/`high`（教材篇目）、`author:<名>`（作者专题，动态取名篇至多 60 首）。

#### GET `/api/v1/collections/{collection_id}`

v0.62.0 新增。一份诗单的全部诗词，附 `done`（是否遇见过）点亮状态，匿名可用；不存在返回 `404`。响应含 `id`/`name`/`group`/`desc`/`total`/`done`/`remaining`/`items`（每项含 `verse_id`/`poem_id`/`dynasty`/`author`/`title`/`content`/`paragraphs`/`done`）。

#### GET `/api/v1/profiles` / `/api/v1/profiles/{author}`

v0.67.0 新增，v0.70.0 重写。静态精修的「人物串诗长文」（`server/profiles_data.py`）：以「处境与矛盾 → 真实反应 → 诗句作证」为骨，按年岁分段，在叙事中引出经典名句（含《狱中寄子由》《寒食雨》《纵笔》等课本外篇目）。匿名可用；首位上架苏轼（`#/profile/苏轼`）。

- `GET /api/v1/profiles` 返回 `{"items": [{id, author, dynasty, title, subtitle}]}`，供人物志列表 `#/people` 与人物主页 `#/people/<author>` 展示；v0.70.0 起对所有读者可见（不依赖订阅），订阅者仅在人物行显示「已订阅」小标。v0.81.0 起人物志列表按固定人序一行一人展示，长文按钮（有 `/profiles` 记录才出，`#/profile/<author>`）、年谱按钮（有年谱映射才出，`#/chronicle/<slug>`）、诗作按钮（常驻，`#/author/<author>`）直达资料，不再整行跳转；灵感页顶部展示框直接摘苏轼长文原文，不由本接口提供。v0.100.2 起共建作品页顶部「返回人物志」与底部出口不再经过人物主页 `#/people/<author>`，直接回人物志列表 `#/people`（`#/people/<author>` 路由仅保留兼容旧链接）。
- `GET /api/v1/profiles/{author}` 接受作者名或 `id`，返回 `{id, author, dynasty, title, subtitle, intro, sections, outro, linkable_people, reading_counts}`；`sections[].blocks` 为有序块，`t="p"` 为正文段落（`v` 文本，其中 `[[人名]]` 标记可点人物），`t="q"` 为一首词/一篇的引诗块（`poem_id` 所属诗、`source` 出处、`note` 硬信息——年月/地点/处境/史实，异文须注明、`lines[]` 为该首各句，每句含 `text`/`verse_id`/`focus`），一首一块、出处不重复；`reading_counts` 为 `{poem_id: {total, participants}}`，即各首词的共读条数与参与人数。前端把引诗行渲染为可点诗句（引用块而非卡片），复用全局「看全文」委托打开全诗弹层并高亮 `focus`；`linkable_people` 为正文提及且在诗库确有作者页的人名，渲染为可点链接跳作者索引；篇末提供「看作者全部诗作」与「进入诗单 · 接着打卡」两个出口（不再重复罗列引句）；作者页顶部也挂该人物志入口。v0.71.0 起校验同时核对整句 `text` 去标点后须能在同一首诗的 verse 原文中连续找到，拦住 `focus` 之外混入的异文。
- 引用完整性由 `server/profiles.validate_profiles(conn)` 确定性校验（verse_id 存在、作者一致、focus 与库内原文逐字相同、`[[人名]]` 有作者页、note 非空），并由 `QUOTE_VARIANT_NOTES` 单独拦「把异文当唯一正文」的引用（引到异文句须在 note 写明「异文」，如《卜算子》末句“枫落吴江冷” vs 通行本“寂寞沙洲冷”）；文档明确其边界：只保证「与库一致」，不保证「库的内文即通行定本」。`tests/test_profiles.py` 覆盖；新增人物按同一体例追加即可自动上架。

#### GET `/api/v1/readings`

v0.69.0 新增，共读视图（匿名可用）。参数 `poem_id`（必填）、`limit`（默认 100，1–200）。返回 `{poem_id, total, participants, items[]}`；每条 item 为 `{node_id, tree_id, author: {id, nickname}, content, verse_links, clues, type, anchor: {verse_id, content, title}, created_at}`。

- 按 `poem_id` 聚合所有公共树（`visibility='public'`）中 `status='visible'` 的节点，关联判定为「节点 anchor 属于该诗 / 节点所属树根属于该诗 / 节点 `verse_links` 含该诗任一 verse_id」，按时间升序。不同用户、不同树对同一首词的解读由此聚到一起。
- 实现见 `server/readings.py`；人物志公开划线评论（长文 / 公开共建作品 / 年谱小说素材）提到该诗时也汇入共读池，私密作品与回收站作品评论排除。前端引诗卡「共读」入口打开共读弹层，锚点诗句可点开全诗、可进整棵树，「我也写一句」复用 `openWriteSheet({ mode: 'verse', verse })` 以该词为根建公开树并汇入共读。`tests/test_readings.py` 覆盖跨树跨用户聚合、可见性过滤与前端契约。

#### POST `/api/v1/trees/free`

v0.102.0 新增。获取或复用当前用户的个人「自由想法树」（不挂诗），需登录。每个用户只有一棵：`root_verse_id=''`、`visibility='private'`，只承载 `anchor_verse_id=''` 的想法，不出现在公开树列表/排行，也不能切换为公开（`PATCH` 返回 `400`）。请求体为空 `{}`。

响应 `200`：`Tree`（`root.verse_id` 为空串、`nodes` 为空数组；树内节点另走 `POST /trees/{tree_id}/nodes`，提交 `anchor_verse_id: ""`）。

#### POST `/api/v1/trees`

请求：

```json
{ "root_verse_id": "v_7c1f...", "visibility": "public" }
```

- `root_verse_id` 挂诗时必填且必须存在，否则 `400 VALIDATION_ERROR`。
- v0.104.0：`root_verse_id` 为空串且 `visibility='public'` 时，新建一棵公开空根树作为纯文字帖（每帖独立一棵，不复用自由想法树）；空根且 `visibility` 非 `public` 返回 `400 VALIDATION_ERROR`（仅自己可见的想法走 `POST /trees/free`）。
- 同一用户可对同一首诗建多棵树（树主不同即为不同树）。
- `visibility` 默认 `public`。

响应 `201`：`Tree`（`nodes` 为空数组）。

#### GET `/api/v1/trees/{tree_id}`

| 参数 | 说明 |
| --- | --- |
| `view` | `public`（默认）/ `owner`（仅树主，否则 `403`） |

响应 `200`：`Tree` + `nodes` 扁平数组（已按 3.2 计算）。

```json
{
  "id": "tre_01J...",
  "owner": { "id": "usr_01J...", "nickname": "阿岚" },
  "visibility": "public",
  "root": { "...": "..." },
  "stats": { "public_nodes": 3, "participants": 2, "last_active_at": "2026-12-13T09:30:00Z", "in_rank": true },
  "permissions": { "can_set_visibility": false, "can_reply": true },
  "nodes": [
    { "id": "nod_01H...", "parent_id": null, "depth": 1, "via_hidden": false, "...": "..." }
  ],
  "created_at": "2026-12-12T20:00:00Z",
  "updated_at": "2026-12-13T09:30:00Z"
}
```

#### PATCH `/api/v1/trees/{tree_id}`

树主专用。

```json
{ "visibility": "private" }
```

`200` 返回更新后的 `Tree`；非树主 `403`。切换不改变任何节点 `status`，仅影响展示（见 3.1）。v0.102.0：自由想法树（`root_verse_id=''`）不能设为 `public`，返回 `400 VALIDATION_ERROR`。

#### GET `/api/v1/me/discussions`

v0.104.0 新增，需登录（`401`）。讨论广场「我参与的」聚合：

- `posts`：我发的帖（`owner_id=我` 的树，最多 50 条，含公开帖与仅自己可见的自由想法树，字段同 `/discover/feed` 的 `posts`；自由树按最近一条节点为主帖、`reply_count=0`）。
- `replies`：我在公开树下的可见回复（最多 100 条，按时间倒序，排除我是主帖的节点与私密树）。每条：`node_id`、`tree_id`、`content`、`created_at`、`reply_to`（父节点作者昵称，可为空）、`post{tree_id,kind,root,title,body,author}`。

#### GET `/api/v1/me/trees`

手账：当前用户所有树，按最近活跃倒序。

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `sort` | `active` | `active` / `created` |
| `visibility` | — | 可选筛选 `public` / `private` |
| `limit` / `cursor` | 20 | 分页 |

```json
{ "items": [ { "id": "tre_01J...", "root": { "...": "..." }, "visibility": "public", "stats": { "...": "..." } } ], "next_cursor": null }
```

#### GET `/api/v1/me/overview`

「我的诗路」灵感主屏：一次聚合两个核心数与三块内容，只读当前用户自己的数据，不改原始库。需登录。

v0.57.0 起「接力」与「起树」合并为「我写了多少句」（`stats.written`），`stats.poems` 与 `poems` 全量去重列表严格一致，不再出现首页显示 55、点进去只有 12 的错位。

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `recent_limit` | 6 | 我写过的节点条数（1–500） |
| `poems_limit` | 12 | 关联的诗词条数（1–500） |
| `imagery_limit` | 12 | 意象版图标签数（1–40） |

```json
{
  "stats": { "written": 10, "poems": 21, "nodes": 11, "trees": 6 },
  "recent": [
    { "node_id": "nod_...", "tree_id": "tre_...", "content": "我写的评论正文", "created_at": "...", "tree_title": "静夜思", "tree_author": "李白", "tree_verse_id": "v_..." }
  ],
  "poems": [
    { "verse_id": "v_...", "poem_id": "p_...", "dynasty": "唐", "author": "李白", "title": "静夜思", "content": "床前明月光，", "first_line": "床前明月光，", "paragraphs": ["..."], "last_at": "..." }
  ],
  "imagery": [ { "kind": "imagery", "value": "月", "count": 3 }, { "kind": "author", "value": "李白", "count": 2 } ]
}
```

- `stats.written`：我写了多少句（分枝双节点按正文+时刻去重后的独立评论数，等于全量 `recent` 长度）；`stats.poems`：关联了多少首（按诗文开头繁简归一去重后的总数，等于全量 `poems` 长度，不受 `poems_limit` 截断影响）。
- `stats.nodes` / `stats.trees`：兼容字段，有效节点数与起树数，前端已不再分列展示。
- `recent` 按时间倒序，带所属树根诗名，供「点此续写」；`poems` 按最近互动倒序、带段落供一行化卡片。
- `imagery` 只从「我写的评论正文」用线索提取聚合（朝代/作者/意象），计数降序。

### 5.3b 消息提醒

别人在你的树上接力、或回复了你的某条接续时生成通知，用于顶栏铃铛与首页提醒。均需登录。

#### GET `/api/v1/notifications`

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `limit` | 30 | 列表条数（1–100） |

```json
{
  "items": [
    {
      "id": "ntf_...",
      "kind": "node_reply",
      "actor": { "id": "usr_...", "nickname": "访客" },
      "tree_id": "tre_...", "node_id": "nod_...", "view": "public",
      "content": "访客的回复正文", "root_title": "静夜思", "root_line": "床前明月光，",
      "is_read": false, "created_at": "..."
    }
  ],
  "unread_count": 1
}
```

- `kind`：`tree_reply`（别人在你的树上接力，收件人为树主，`view=owner`）/ `node_reply`（别人回复你的节点，收件人为该节点作者，`view=public`）。树主本人即被回复者时只生成 `node_reply`；自己回自己不生成。
- 同一收件人 + 同一节点只保留一条通知（`UNIQUE(recipient_id,node_id)`）。
- `view` 供前端跳转时选用对应视图，`focus=node_id` 定位高亮；点开后应调用标记已读。

#### GET `/api/v1/notifications/unread-count`

返回 `{ "count": <未读数> }`。

#### POST `/api/v1/notifications/read`

请求二选一：`{ "ids": ["ntf_..."] }` 标记指定通知，或 `{ "all": true }` 全部已读。返回 `{ "ok": true, "unread_count": <剩余未读数> }`。只能标记自己的通知。

### 5.4 接力

#### POST `/api/v1/trees/{tree_id}/nodes`

请求：

```json
{
  "parent_id": "nod_01H...",
  "type": "note",
  "content": "他说天生我材必有用，我也在看月亮",
  "anchor_verse_id": null,
  "verse_links": [
    { "start": 2, "end": 9, "text": "天生我材必有用", "verse_id": "v_...", "poem_id": "p_...", "author": "李白", "title": "将进酒", "content": "天生我材必有用，" }
  ],
  "client_token": "c_8f1a"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `parent_id` | 否 | 为空表示直接挂在诗根下 |
| `type` | 是 | `note` / `reference` |
| `content` | note 必填 | 1–2000 字；`reference` 可为空 |
| `anchor_verse_id` | 否 | 缺省继承父节点锚点，父为空则继承树根诗句；v0.102.0 起显式传 `""` 表示不挂诗（仅自由想法树可承接），传 `null` 才继承 |
| `anchor_source` | 否 | v0.102.0：主诗来源（`detect`/`snippet`/`imagery`/`recommend`/`manual`），最长 20 字，用于审计与界面标签；缺省 `""` |
| `verse_links` | 否 | v0.21.0：文字内诗句关联注释数组，来自 `detect`；缺省 `[]`，旧节点兼容 |
| `client_token` | 否 | 客户端生成的幂等键，同一树内唯一 |

`verse_links` 每项字段：`start`/`end`（原文字符下标，半开区间）、`text`、`verse_id`、`poem_id`、`dynasty`、`author`、`title`、`content`。服务端校验 `0 <= start < end <= len(content)` 且 `verse_id` 存在，非法项静默过滤；树页节点回读时原样返回该数组（`node.verse_links`）。

校验：

- `parent_id` 必须属于该树，否则 `400`。
- `type=reference` 且最终无锚点 → `400`。
- 私密树：非树主 `403`（见 §8 待定）。
- 节点所在树为空树时创建第一条公开回复，`stats.in_rank` 随之为 `true`。

响应 `201`：

```json
{
  "node": { "id": "nod_01K...", "parent_id": "nod_01H...", "depth": 2, "type": "note", "content": "我也在看月亮", "anchor": { "...": "..." }, "via_hidden": false, "created_at": "2026-12-13T09:30:00Z" },
  "tree": { "id": "tre_01J...", "stats": { "public_nodes": 4, "participants": 2, "in_rank": true }, "updated_at": "2026-12-13T09:30:00Z" }
}
```

#### POST `/api/v1/trees/{tree_id}/branches`

v0.50.0 新增。全诗弹层选句写评论时，一次事务创建两棵树之间的连接：以选中句 `root_verse_id` 新起一棵公开树（`tree.source_tree_id` 指向原树）、在新树写入用户的评论作为首节点、并在原树 `parent_id` 下新增一个 `linked_tree_id` 指向新树的挂接节点。两棵树都能独立显示，通过 `tree.source` 与 `node.linked_tree` 双向可点到达；原树树主/被回复者按 `create_node` 同样规则收到通知。

v0.51.0 起，原树挂接节点本身即这条评论：写入 `content` 与 `verse_links`、`type='note'`，在原树上直接显示评论正文并在末尾附进新树入口；启动迁移会把旧版空 `reference` 挂接节点按新树首节点回填正文。

请求：

```json
{
  "parent_id": "nod_01H...",
  "root_verse_id": "v_...",
  "type": "note",
  "content": "举头望明月，低头思故乡。我也在异乡看月亮",
  "verse_links": [],
  "client_token": "c_8f1a"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `root_verse_id` | 是 | 新树根诗句，须存在于 `verse` 表 |
| `parent_id` | 否 | 原树中挂接点的父节点，须属于该树；为空则挂在原树诗根下 |
| `type` | 否 | `note` / `reference`，默认 `note` |
| `content` | note 必填 | 1–2000 字，写入新树首节点；`reference` 可为空 |
| `anchor_verse_id` | 否 | 新树首节点锚点，缺省取 `root_verse_id` |
| `verse_links` | 否 | 正文内诗句关联注释，同 `create_node` |
| `client_token` | 否 | 幂等键，同一原树内唯一；重复提交返回 `200` 与首次结果 |

响应 `201`：`{ "tree": { ...新树详情（含 source）... }, "node": { ...原树挂接节点（含 linked_tree）... } }`。校验同 `create_node`（私密树非树主 `403`、`parent_id` 跨树 `400`、`root_verse_id` 不存在 `400`）。

#### PATCH `/api/v1/nodes/{node_id}`

v0.22.0 新增。作者编辑自己的接力。**只能改正文与文字内诗句关联**；节点类型、挂载锚点、父节点保持不变。请求：

```json
{
  "content": "改写后天生我材必有用",
  "verse_links": [
    { "start": 4, "end": 11, "text": "天生我材必有用", "verse_id": "v_...", "poem_id": "p_...", "author": "李白", "title": "将进酒", "content": "天生我材必有用，" }
  ]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `content` | 是 | `note` 需 1–2000 字，`reference` 可为空但不能超 2000 字 |
| `verse_links` | 否 | 文字内诗句关联注释；按新正文重新校验位置与 `verse_id`，非法项静默过滤，缺省 `[]`（即清空旧关联） |

校验：

- 仅作者本人可编辑：非作者 `403`，匿名 `401`。
- 节点不存在 `404`；已删除 `409 CONFLICT`。
- `verse_links` 每项须满足 `0 <= start < end <= len(content)` 且 `verse_id` 存在。

响应 `200` 与创建节点一致：`{ "node": { ... }, "tree": { "id": "...", "stats": { ... }, "updated_at": "..." } }`，`permissions.can_edit=true`。前端在接力「···」菜单中提供「编辑」，复用接力弹层回填正文与关联，提交后刷新树页。

#### DELETE `/api/v1/nodes/{node_id}`

作者删除自己的节点（终态），子节点不级联删除，展示时上浮到其父节点。

- 非作者：树主 `403`（只能折叠），其他 `403`。
- 已删除：`409 CONFLICT`。
- 响应 `204`，客户端重新拉取树。

#### POST `/api/v1/nodes/{node_id}/hide` · `/unhide`

树主折叠/展开**他人**节点；对树主自己的节点返回 `400`（请用删除）。

- 成功 `200`：`{ "id": "nod_01H...", "status": "hidden_by_owner", "folded": true, "has_lifted_descendants": true }`
- 非树主 `403`；节点不存在 `404`。

### 5.5 主题与日榜

#### GET `/api/v1/themes`

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `date` | 最近结算日 | `YYYY-MM-DD` |
| `limit` / `cursor` | 20 | 分页 |

只返回 `status=published` 的主题，按当日 `score` 倒序，空树不参与。

结算口径（v0.6.0）：以结算时公开可见回复快照计算；同一日期重复执行会整体覆盖，保留首次 `settled_at`，结果幂等。尚未结算时 `date` / `settled_at` 为 `null`，`items` 为空。

```json
{
  "date": "2026-12-12",
  "settled_at": "2026-12-13T00:10:00Z",
  "items": [
    { "theme_id": "thm_01J...", "name": "月下怀人", "imagery_tags": ["月", "思乡"], "replies": 12, "participants": 5, "score": 9.2 }
  ],
  "next_cursor": null
}
```

#### GET `/api/v1/themes/{theme_id}`

```json
{
  "theme_id": "thm_01J...",
  "name": "月下怀人",
  "date": "2026-12-12",
  "imagery_tags": ["月", "思乡"],
  "status": "published",
  "trees": [
    { "tree_id": "tre_01J...", "root": { "author": "李白", "title": "静夜思", "content": "床前明月光" }, "public_nodes": 3, "last_active_at": "2026-12-13T09:30:00Z", "weight": 0.62 }
  ]
}
```

#### GET `/api/v1/rank/daily`

同上分页参数；`date` 缺省取最近一次结算。

```json
{
  "date": "2026-12-12",
  "settled_at": "2026-12-13T00:10:00Z",
  "items": [
    { "rank": 1, "theme": { "id": "thm_01J...", "name": "月下怀人" }, "replies": 12, "participants": 5, "score": 9.2 }
  ]
}
```

### 5.6 系统

#### GET `/api/v1/health`

```json
{
  "status": "ok",
  "version": "0.2.0",
  "db": { "poems": 78656, "verses": 424416 },
  "settled_date": "2026-12-12"
}
```

### 5.7 意见反馈与管理后台（v0.104.19）

#### POST `/api/v1/feedback`

提交意见反馈（匿名可提交；带登录 token 时自动关联用户）。请求体 `{ content, contact?, page? }`：`content` 1–1000 字、`contact` ≤60 字、`page` ≤120 字（当前页面 hash）。成功 `200 { ok:true, id, created_at }`；空内容/超长 `400 VALIDATION_ERROR`；同一 IP 5 分钟内最多 6 条，超出 `429 RATE_LIMITED`。数据写入 `feedback` 表（`id, user_id, nickname, phone, contact, content, page, status='new'|'read', created_at, handled_at`）。

#### POST `/api/v1/me/ping`

已登录用户打开应用时上报活跃（需登录，匿名 `401`），按北京时间日期在 `user_activity(day, user_id, last_at)` 去重，并刷新 `user.last_seen_at`（`user` 表新增列，自动迁移）。返回 `{ ok:true }`。登录/注册成功时也会自动记录一次。

#### POST `/api/v1/admin/login`

管理口令登录。口令来自服务器环境变量 `SHICI_ADMIN_PASSWORD`（不进仓库；未配置时 `403 FORBIDDEN`「管理后台未开启」）。请求体 `{ password }`。成功返回 `{ token, expires_at }`：12 小时有效的管理令牌 `a1.<exp>.<HMAC 签名>`，放在后续管理请求的 `X-Admin-Token` 头；口令错误 `401 UNAUTHORIZED`，同一 IP 10 分钟内失败 5 次后 `429 RATE_LIMITED`（锁 5 分钟）。

#### GET `/api/v1/admin/overview`

需 `X-Admin-Token`（缺失/无效 `401`）。返回统计（北京时间口径）：

```json
{
  "today": "2026-12-30",
  "server_time": "2026-12-30T09:20:00.000000Z",
  "users":  { "total": 120, "today": 3, "week": 15 },
  "active": { "today": 18, "week": 64 },
  "content": { "posts": 88, "posts_today": 4, "replies": 420, "replies_today": 12, "notes": 130, "notes_today": 3 },
  "feedback": { "total": 9, "new": 2 }
}
```

#### GET `/api/v1/admin/users`

需 `X-Admin-Token`。参数 `q`（昵称/手机号模糊搜索）、`limit`（1–100，默认 30）、`offset`。返回 `{ items,total,offset,limit }`，每条含 `id, nickname, phone, created_at, last_seen_at, posts, replies, notes, subs`，按「最后活跃/注册时间」倒序。

#### GET `/api/v1/admin/feedback`

需 `X-Admin-Token`。参数 `limit`/`offset`。返回 `{ items, total, unread, offset, limit }`，最新在前；每条含 `id, user_id, nickname, phone, contact, content, page, status, created_at, handled_at`。

#### POST `/api/v1/admin/feedback/{feedback_id}/status`

需 `X-Admin-Token`。请求体 `{ read: true|false }`，将反馈标记为已读/未读并写 `handled_at`。成功 `{ ok:true, id, status }`；不存在 `404 NOT_FOUND`。

### 5.8 诗友圈（v0.114.0）

话题、诗人发言、引文与批注全部是编辑策展的静态数据（`server/friend_topics_data.json`，5 题 / 42 条诗人发言 / 45 条批注），引文已按统一校勘表校定为通行本；服务端**不生成诗人动态、不扮演诗人实时回复**。读者只做两件事：三派表态、附一条自己的回答。

#### GET `/api/v1/friend-topics`

匿名可用。返回 `{ title, subtitle, topics: [{ id, kicker, title, lead, clash, info, votes, my_vote, poet_count, who, note_count, reader_count }] }`。`votes` 为 `[[option, label, count], ...]`，`count = 策展基数 + 库内真实票数`；登录时 `my_vote` 为自己的选择，匿名 `""`。

#### GET `/api/v1/friend-topics/{topic_id}`

匿名可用。在列表字段基础上返回 `poets`（每项 `who / life / side / say / poem([[text, isHighlight]]...) / src / notes([[by, relation, text], ...])`）、`reader_notes`、`reader_total`。`topic_id` 不存在 `404 NOT_FOUND`。

#### GET `/api/v1/friend-topics/{topic_id}/notes`

匿名可用，返回 `{ items: [{ id, user_id, nickname, body, created_at }] }`，按提交时间正序取最近 50 条。

#### POST `/api/v1/friend-topics/{topic_id}/votes`

需登录（匿名 `401 UNAUTHORIZED`）。请求体 `{ option }`，`option` 必须是该题 `votes` 中的键值，否则 `400 VALIDATION_ERROR`。写入 `friend_topic_vote(topic_id, user_id)` 唯一键，重复提交可改选、不重复加票；返回完整话题 payload（含更新后的 `votes` 与 `my_vote`）。

#### POST `/api/v1/friend-topics/{topic_id}/notes`

需登录。请求体 `{ body }`，去空白后 1–300 字，否则 `400 VALIDATION_ERROR`；写入 `friend_topic_note`，返回 `{ id, topic_id, user_id, nickname, body, created_at }`（`201`）。前端以青绿「读者」单列展示，不混进诗人发言；正文输入与全站共用停笔识别区。

## 6. 页面 → 接口映射

| 页面 / 流程 | 主要接口 |
| --- | --- |
| 首页 · 今日主题榜 | `GET /rank/daily`、`GET /themes` |
| 人物志 · 诗友圈 / 人物主页话题入口 | `GET /friend-topics`、`GET /friend-topics/{id}`、`POST /friend-topics/{id}/votes\|notes` |
| 主题页 | `GET /themes/{id}` |
| 树页（公共 / 树主） | `GET /trees/{id}?view=public\|owner` |
| 接力：写笔记 | `POST /trees/{id}/nodes`（type=note） |
| 接力：引诗 | `POST /verses/search`（或等价 GET）→ `POST /trees/{id}/nodes`（type=reference） |
| 诗词库 / 溯源 | `POST /verses/search`（或等价 GET） |
| 新起点 | `POST /trees/suggestions` → `POST /trees` |
| 手账 | `GET /me/trees`、`PATCH /trees/{id}` |
| 删除 / 折叠 | `DELETE /nodes/{id}`、`POST /nodes/{id}/hide\|unhide` |
| 新手开屏指引 / 写评论登录续写 | 纯前端流程（不新增接口）：首次未登录弹出 4 页聚光指引，完成标记存 `localStorage`；未登录点写作入口记 `sessionStorage` 意图并跳 `#/me?from=write`，登录成功后自动回原页打开写作/批注弹层 |

## 7. 与现有数据层的衔接

现有 `data/poetry.db` 只有 `poem` / `verse` 两张表，接口 3–5 直接可读；其余对象需要新增表：

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `user` | `id`, `nickname`, `created_at` | MVP 单表即可 |
| `tree` | `id`, `owner_id`, `root_verse_id`, `visibility`, `created_at`, `updated_at` | `root_verse_id` 不设外键，避免诗库重建冲突 |
| `node` | `id`, `tree_id`, `parent_id`, `author_id`, `anchor_verse_id`, `anchor_source`, `type`, `content`, `verse_links`, `status`, `created_at` | 不存 `depth`/`display_parent`，展示时算；`verse_links` 为 JSON 文本，缺省 `[]`；`anchor_verse_id` 为空串表示不挂诗，`anchor_source` 记录主诗来源（v0.102.0） |
| `theme` | `id`, `name`, `imagery_tags`, `date`, `status` | 离线生成 |
| `theme_tree` | `theme_id`, `tree_id`, `weight` | 多对多 |
| `daily_rank` | `date`, `theme_id`, `replies`, `participants`, `score`, `rank` | 每日快照 |

索引建议：`node(tree_id, created_at)`、`node(parent_id)`、`tree(owner_id, updated_at)`、`daily_rank(date, rank)`。
`stats` 实时聚合即可满足 MVP；出现性能问题再加物化计数。

> `theme` / `theme_tree` / `daily_rank` 由 `server/db.py` 在启动时自动创建，兼容既有数据库；`daily_rank.settled_at` 记录该日首次结算时间。离线结算入口为 `scripts/settle_daily.py`，按日期整体覆盖，重复执行结果一致。

## 8. 待定项

1. 私密树是否接受新的外部接力（本契约暂定拒绝，`can_reply=false`）。
2. `participants` 是否含树主本人；当前口径含。
3. 折叠他人节点时是否通知作者（PRD 列为可选）。
4. 频控与内容审核（V2）：建议节点创建 10 次/分钟、检索 30 次/分钟。
5. 真实认证方案（OAuth / 手机号），以及匿名访客是否允许只读浏览主题榜（当前允许）。

## 9. 变更记录

- `0.114.0`：诗友圈上线：新增 GET /friend-topics、GET /friend-topics/{id}、GET /friend-topics/{id}/notes 与登录态 POST votes/notes，配套 friend_topic_vote / friend_topic_note 表
- `0.113.5`：全文检索补召回接入校勘表
- `0.113.4`：统一校勘 43 首名篇并落地诗友圈五题原型
- `0.113.3`：唐代表诗人名单收口：去掉归在唐的南唐李煜；资源戳 0.113.3
- `0.113.2`：朝代页代表诗人改为编辑名单按文学史定序（server/dynasty_poets.py），回退剔除不详/无名氏；资源戳 0.113.2
- `0.113.1`：唐诗三百年群体标签补分隔点；资源戳 0.113.1
- `0.113.0`：读人物新增唐诗三百年诗人时间线（51 位诗人、四段分期、代表作直达全诗）；资源戳 0.113.0
- `0.112.7`：组诗合集分享按 stanzas 精确取单首，资源戳 0.112.7
- `0.112.6`：组诗合集分享卡片按句号切首，仅显示引用句所在那一首；资源戳 0.112.6
- `0.112.5`：收藏收为我的页一行入口，点入 #/me/stars 后顶部三点击切换；资源戳 0.112.5
- `0.112.4`：我的页恢复收藏区块（位于我参与的下面），作者/诗句/评论三点击置于收藏内部；资源戳 0.112.4
- `0.112.3`：修复我的页收藏三点击首屏初始加载；资源戳 0.112.3
- `0.112.2`：我的页一屏内直接以作者/诗句/评论三点击切换收藏内容，不再有收藏入口与二级页；资源戳 0.112.2
- `0.112.1`：我的页去掉账号/收藏双 tab，收藏为一屏入口行（#/me/stars），内分作者/诗句/评论三模块；资源戳 0.112.1
- `0.112.0`：修复旧版静态资源缓存撞号，前端资源戳升级到 0.112.0
- `0.111.0`：三类星标：评论卡、全诗弹层（诗句+作者）、作者索引页；我的页独立收藏 tab
- `0.110.6`：编辑时是什么格式，最终展示就是什么格式
- `0.110.5`：按老廖建议把手动关联弹窗一开始放在中上，彻底避开软键盘
- `0.110.4`：消除键盘适配的过渡震荡，确保输入框始终稳定落在可见区内
- `0.110.3`：针对安卓输入法事件延迟与视口不变化的情况，彻底解决弹层输入框被键盘挡住
- `0.110.2`：修复手动关联诗句等弹层在安卓软键盘弹出时输入框被挡住的问题
- `0.110.1`：讨论页三栏收尾
- `0.110.0`：四个入口按对话视角收成三栏：待续/最近/我的，我的按对话去重，去除跳转与数据重复
- `0.109.1`：统一详情下纯文字帖空回复不再重复空枝提示
- `0.109.0`：/post/{id} 与 /tree/{id} 共用同一套详情渲染：根诗卡 + 待续话题 + commentCard（分享/编辑删除回复/关键词），删除第二套简版详情
- `0.108.1`：根因：v0.102.3 多诗候选逻辑未区分『已有树承接』与『新建树』，固定承接树应沿用父节点/树根 anchor
- `0.108.0`：经数据核实：诗路 45 条与「我参与的」29 帖+16 回复是同一批节点，且剥掉了对话上下文；按用户决定整体删除该模块
- `0.107.3`：tp-sheet .sheet-acts .btn 防挤压，弹层仅留单一操作按钮
- `0.107.2`：移除 .tp-card.tp-open 的 border-left 与 .plaza-topics .tp-card.tp-open 竖条规则
- `0.107.1`：plaza-box padding 统一 11px 4px 5px
- `0.107.0`：讨论广场待续话题列表去掉逐条卡片边框与阴影，改为平铺分隔线；plaza-box 横向内边距 12px→4px
- `0.106.2`：作品就地编辑按当前段落识别
- `0.106.1`：长文与作品写作识别统一
- `0.106.0`：新增 GET /api/v1/discover/topics；话题接一句带 verse_links 落库；反馈与昵称等非正文输入保持独立
- `0.105.4`：回响诗句点击弹层
- `0.105.3`：回响待续点击失效
- `0.105.2`：回响辅线布局与点击
- `0.105.1`：修复 /api/v1/me/pending 等回响接口的诗句完整性
- `0.105.0`：新增 /api/v1/me/pending|echo|links|taste 与 /api/v1/echo/pending|first；my_pending / my_link 纳入备份
- `0.104.23`：修复 button 行透明底导致消息与夜间模式底色不一
- `0.104.22`：我的页修消息图标乱码、压进一屏并统一底色
- `0.104.21`：未登录态设置页隐藏隐私入口
- `0.104.20`：我的页收敛为一屏并新增设置二级页
- `0.104.19`：新增 POST /feedback、POST /me/ping、POST /admin/login、GET /admin/overview|users|feedback、POST /admin/feedback/{id}/status；新增 feedback / user_activity 表与 user.last_seen_at 列；管理口令来自环境变量 SHICI_ADMIN_PASSWORD
- `0.104.18`：仅首页样式微调：压缩留白使 12 人四行与全部人物志完整落在一屏内
- `0.104.17`：首页读人物展示数量由 9 调整为 12（3 列 4 行）
- `0.104.16`：仅桌面端首页样式调整：窄栏居中 + 人物志网格高度修复
- `0.104.15`：仅前端样式调整：底栏与回帖栏底部安全区兜底
- `0.104.14`：仅前端排版调整：我参与的页面与讨论广场统一区块白卡与扁平条目，详情页不变
- `0.104.13`：仅前端样式微调：帖子详情正文 .pf-text 字号与行高
- `0.104.12`：仅前端样式微调：讨论广场挂诗引用行去掉虚线提示
- `0.104.11`：仅前端排版调整：讨论广场主页面沿用区块白卡与扁平条目；帖子详情接口与页面不变
- `0.104.10`：纯前端模板与样式改动，API 与字段不变
- `0.104.9`：纯前端模板与样式改动，API 与字段不变
- `0.104.8`：纯前端样式改动，API 与字段不变
- `0.104.7`：纯前端模板微调，API 与字段不变
- `0.104.6`：纯前端模板与样式改动，API 与字段不变
- `0.104.5`：纯前端模板与样式改动，API 与字段不变
- `0.104.4`：纯前端模板与样式改动，API 与字段不变
- `0.104.3`：Tree.root 新增 content 字段（根锚点诗句原文，空根为 ''）；讨论帖详情改为渲染 root.paragraphs 整首诗；纯前端与字段增量，兼容旧客户端
- `0.104.2`：纯前端样式改动，接口与字段不变
- `0.104.1`：纯前端样式改动，接口与字段不变
- `0.104.0`：/discover/feed 响应新增 posts 讨论广场帖子流（挂诗帖与纯文字帖统一聚合）；POST /trees 支持 root_verse_id 为空串且 public，每帖独立空根公开树；新增 GET /api/v1/me/discussions 我参与的；前端新增路由 /discover/mine 与 /post/{tree_id}，底栏「评论」改「讨论」
- `0.103.1`：纯前端清理，接口与字段不变
- `0.103.0`：/discover/feed 响应新增 latest 数组（最新 3 条公开评论，字段同 highlights）；评论页新增最新评论区块；首页写想法新增 #/me 入口链接
- `0.102.4`：POST /verses/associate 的 detect 通道取消名篇限制（仅要求≥5 字精确命中）；snippet 通道名篇筛选不变
- `0.102.3`：纯前端交互改动，接口与字段不变
- `0.102.2`：纯前端文案改动，接口与字段不变
- `0.102.1`：纯前端样式改动，接口与字段不变
- `0.102.0`：POST /verses/associate 返回项新增 match/reason_kind，匹配分流 detect/snippet/imagery/recommend；新增 POST /trees/free 个人自由想法树；node 允许 anchor_verse_id 空串并新增 anchor_source；自由树不可设为 public
- `0.101.18`：新增 scripts/fix_poem_texts.py 与 scripts/poem_text_fixes.py；线上入库需执行一次修订脚本
- `0.101.17`：桌面端布局重做：导航移到左侧竖排侧栏（新增 .app-main 包裹层），修复桌面首页被 sticky 导航遮挡、底部留白的问题；接口不变
- `0.101.16`：人物志群像页去掉页头「人物志」标题；处境卡标题字号 18→15（接口不变）
- `0.101.15`：首页热搜 batch 10→8（窄屏稳定两排）；接口兜底词仍为 10 个
- `0.101.14`：GET /api/v1/search/hot 兜底词扩到 10 个；首页热搜 batch 5→10 并可换行两排；首页按视口填满不留白
- `0.101.13`：写想法恢复标题旁提示；首页热搜词字号与内边距收小（接口不变）
- `0.101.12`：首页字号整体收小一档；写想法与读人物去掉多余提示文案（接口不变）
- `0.101.11`：撤回 GET /api/v1/people/life/{tag}；活法标签恢复人物志群像页原地筛选
- `0.101.10`：新增 GET /api/v1/people/life/{tag}（按活法列全部人物；全部返回整份名册）
- `0.101.9`：无接口变更；GET /api/v1/people/guide 的 chips 扩至 19 项、people 扩至 140 位，存诗数磁盘缓存按库指纹自动重算
- `0.101.8`：无接口变更；GET /api/v1/people/guide 的存诗数磁盘缓存改用稳定库指纹，重启不失效
- `0.101.7`：新增 GET /api/v1/people/guide（处境对照、41 位策展人物含实时存诗数/评论数/资料标、深读入口、全库作者数）与 GET /api/v1/people/random（随机陌生诗人）；人物志旧列表接口无变更
- `0.101.6`：新增 GET /api/v1/search/hot（返回 items[{word,hits}] 与 window_days）；GET/POST /api/v1/verses/search 新增可选 track 参数（默认 true，内部联动传 false）；新表 search_hot 按天累计检索词
- `0.101.5`：搜索接口 works 字段口径调整：单字不扫正文、按相关性排序；前端作品区置于诗句结果之后
- `0.101.4`：无接口变更；作者页与搜索排序修复，人物板知名度口径统一；线上库补录毛泽东诗词 49 首
- `0.101.3`：GET /api/v1/people/board 接口不变：前端首页人物板不再读写 localStorage 的当前屏/已看集合，每次进首页按最新综合排序重置首屏前 9。
- `0.101.2`：GET /api/v1/people/board 人物池按来源动态扩展（教材/选本/订阅/公开评论提及），fame 口径扩展为名篇数 + 教材入选篇数，缓存签名加入正文长度与订阅变化；前端换一批随机+记忆。
- `0.101.1`：GET/POST /api/v1/verses/search 返回结构不变：词牌/同题检索新增名篇标题补召回，按名篇顺位优先展示（如搜「如梦令」前两条为李清照两首）。
- `0.101.0`：新增 GET /api/v1/people/board 首页人物板（27 人池、知名度+评论数综合排序、评论口径与作者页一致、缓存按评论签名失效）；首页改版与「接着读」为前端交互调整。
- `0.100.43`：评论卡深链改为直达原文划线处：四类资料页均调 focusNoteAnchor(instant)，小说新增 novelEnsureAnchor 按需补章，不再自动弹评论层拦截原文
- `0.100.42`：批注接口新增可选跨段字段：POST /notes 可传 end_block_key（空串=同段，历史行为不变），锚点汇总/详情/notes/all 回传 end_block_key；前端手机端长按按住直接滑动跨段选字，竖条 Miss 容差防掉选区，跨段批注按段渲染；新增跨段契约与接口测试
- `0.100.41`：前端：小说阅读进度改为段落+偏移精确续读，评论完成后原地刷新批注不重载页面，修复刷新丢继续读入口；无 HTTP 接口变更
- `0.100.40`：前端：手机端划选拖柄从按句吸附改为逐字调整（字符起止下标），可缩至单字；无 HTTP 接口变更
- `0.100.39`：前端：人物志划线选句改为选区两端竖条拖柄（pointer 拖动 + 最近字符映射到句），移除前后句增减按钮；无 HTTP 接口变更
- `0.100.38`：前端：人物志划选浮条支持按句增减（＋/−前句、＋/−后句），浮动高亮改定位浮层，划选上限 500 字；无 HTTP 接口变更
- `0.100.37`：前端样式：.ftree-seed 字号 18px → 15px、字距 1px → .6px；无 HTTP 接口变更
- `0.100.36`：前端分享图：二维码下方「扫码进站」文字颜色加深并加粗（C.ink2 / 700 10px）；无 HTTP 接口变更
- `0.100.35`：前端分享图：半句引用扩展完整句标红 + 右下角站点二维码（内嵌矩阵，扫码进站）；无 HTTP 接口变更
- `0.100.34`：前端：新手指引入口常驻「我的」页（登录/未登录一致位置），已登录可随时重看；无 HTTP 接口变更
- `0.100.33`：前端新增新手开屏指引（4 页实景聚光、历史管理与轮播暂停）与未登录写评论登录后续写闭环（sessionStorage 意图，登录后回原页打开写作弹层）；无 HTTP 接口变更
- `0.100.32`：人物志轮播间隔调整为 2 分钟（PFEAT_AUTO_MS = 120000），支持触摸与鼠标指针左右滑动切换，手动切换后重置 2 分钟计时
- `0.100.31`：小说段落深链定位顺序修正
- `0.100.30`：新增 GET /api/v1/people/featured 人物志精选轮播接口与段落深链
- `0.100.30` / `0.100.31`：新增 GET /people/featured 首页人物志四类精选轮播与正文 `?b=` 段落深链定位
- `0.100.29`：四类正文统一全文评论总览入口与聚合接口
- `0.100.29`：长文/年谱/小说全文评论总览 `/notes/all`；正文入口统一收敛为显眼的「N 条评论 ›」
- `0.100.28`：统一评论内核编辑保存动作分发
- `0.100.27`：全文评论弹层复用统一评论内核并压缩划线框空白
- `0.100.26`：新增 GET /works/{id}/notes/all 全文划线评论分组汇总
- `0.100.25`：评论分享按钮改为轻量图标
- `0.100.24`：评论分享按钮视觉与位置优化
- `0.100.23`：前端评论分享卡片：标点着色、换行索引与繁简统一
- `0.100.22`：调整前端评论分享卡片绘制坐标
- `0.100.21`：调整前端评论分享卡片样式与落款文案
- `0.100.20`：调整前端评论分享卡片排版与文案
- `0.100.19`：新增前端评论分享图片模块 web/share-card.js（Canvas 导出，不改变后端接口）
- `0.100.18`：poem 评论点击跳转前统一关闭全部 sheet-overlay
- `0.100.17`：诗歌评论/作者评论合并 profile_note 公开评论；新增 source/source_kind/note_id/anchor_key 字段与深链
- `0.100.16`：共建作品链接补充创建人与评论数元信息
- `0.100.15`：评论页精简显示并修复摘要卡嵌套 a 标签导致的布局错乱
- `0.100.14`：弹层内评论菜单完整显示不被裁切
- `0.100.13`：全站评论与回复按树页图1规格统一：共用 commentCard / bindCommentMenu / bindDetectBox，后端支持 verse_links 与 clues
- `0.100.12`：评论正文去加粗并统一诗词链接规格
- `0.100.11`：评论弹层去标题提示、突出主评论并加宽输入框
- `0.100.10`：划线评论弹层隐藏划线原文并加宽输入框
- `0.100.9`：移除侧边写一句按钮并还原页面左右留白
- `0.100.8`：页面左右留白避让左侧常驻按钮并修桌面端样式
- `0.100.7`：前端导航改版：写一句由正中 tab 移至左侧常驻按钮，正中 tab 改为人物志入口
- `0.100.6`：前端导航改版：写一句由正中 tab 移至左侧常驻按钮，正中 tab 改为人物志入口
- `0.100.5`：空评论列表展示由「还没有人评论」统一承接
- `0.100.4`：新增 /api/v1/materials/{key} 与素材评论接口，复用 profile_note 锚点域；四类资料共用同一套划选与评论弹层
- `0.100.3`：人物志列表与人物资料页的共建作品入口统一加共建标签
- `0.100.2`：兼容旧链接 #/people/<author>；作品页统一返回 #/people
- `0.100.1`：正文编辑保留划线评论锚点，支持 Enter 拆段、段首退格合并、纯文本粘贴与 Ctrl/Cmd+S 保存
- `0.100.0`：新增 GET /works/recycle、POST /works/{id}/restore、DELETE /works/{id}/permanent；DELETE /works/{id} 改为软删除
- `0.99.3`：诗句回退增加分句级精确匹配
- `0.99.2`：诗句别名表补充整句异文映射
- `0.99.1`：诗句识别新增整行/整句精确匹配回退
- `0.99.0`：导入接口新增 styles/blocks 字段；作品接口支持段落样式与诗句链接
- `0.98.0`：get 作品导入：仅放宽抓取资源限制与正文抽取策略，接口与数据格式不变
- `0.97.1`：前端界面调整，无接口与数据变更
- `0.97.0`：新增 POST /api/v1/works/import（Word/Markdown/TXT/网页链接识别整理，网页抓取防 SSRF）；/verses/search 响应新增 works 字段；作品 kind 增加 essay，PATCH /works/{id} 支持 profile_author 改挂人物
- `0.96.0`：人物志「诗词共建」：新增 profile_work 表与 9 个作品/作品评论接口（GET /works、POST /profiles/{author}/works、GET/PATCH/DELETE /works/{work_id}、GET/POST /works/{work_id}/notes、PATCH/DELETE /works/{work_id}/notes/{note_id}、POST 回复）；长文批注补 PATCH 与回复接口；profile_note 自动迁移 work_id/parent_id/updated_at；前端新增 #/work/{id} 阅读页、上传编辑表单、评论区编辑/回复。
- `0.95.5`：collections_data 扩容；collections resolver 支持作者别名与同前缀精确优先。
- `0.95.4`：仅前端展示调整，接口不变
- `0.95.3`：GET /api/v1/discover 返回结构不变，仅调整混合排序策略
- `0.95.2`：POST /api/v1/subscriptions 行为不变（kind=poet）
- `0.95.1`：前端全诗弹层评论首屏请求 limit 由 5 改为 2，展开全部逻辑不变
- `0.95.0`：新增 GET /api/v1/poems/{poem_id}/comments：按诗篇聚合公共树可见评论（挂靠根诗/锚定句/正文关联都算，按评论者+正文去重，分页，匿名可用），口径与 comment_count 一致；全诗弹层并行拉取逐句映射与该诗评论并直接展示；poemCard 去掉 write/vc-write 与 data-start-verse，整卡 data-verse-id，评论数徽章 data-open-comments 直达评论区；openPoemSheet 增 showComments 与评论区（poemCommentCard、展开全部）；诗单与共读入口改为先弹全诗；全站仅保留全诗弹层一处因诗写作入口 mode:'verse'
- `0.94.0`：新增 server/poem_stats.py：compute_poem_stats / attach_poem_stats，扫描可见评论按涉及诗篇去重计数并计算当前用户是否涉及；authors、verses/search、discover、dynasties、collections/{id}、clues/{kind}/{value}、me/overview 的每个诗作项新增 comment_count 与 my_comment 字段；前端 poemCard 在选择器 .pc-stats 内渲染「已遇」小章与「N 条评论」
- `0.93.2`：GET /api/v1/authors/{author}/comments 聚合时按「评论者 + fold_key(正文)」去重，保留一条
- `0.93.1`：GET /api/v1/authors/{author}/comments 改为按内容归属：正文提到的作者、引用诗句的作者（同作者 ≥2 句或 ≥5 字）、锚点落在别诗时的锚点诗作者都计入，无其他信号才回落根诗作者；响应新增 poems（当前作者名下谈到的诗篇，最多 3 首）；新增 extract_author_mentions 辅助函数
- `0.93.0`：GET /api/v1/authors/{author}/comments 新增：按作者汇总公共树全部可见评论（评论正文/评论者/所属根诗/树，分页，匿名可用）；/verses/search 响应新增 author 字段：查询词恰为作者名时返回规范名，前端据此切到作者页
- `0.92.5`：仅冷启动候选数量预留，接口不变
- `0.92.4`：仅推荐去重逻辑，接口与返回结构不变
- `0.92.3`：仅推荐取句补全，接口与返回结构不变
- `0.92.2`：仅推荐取句与文案调整，接口与返回结构不变
- `0.92.1`：仅样式微调，无逻辑变化
- `0.92.0`：GET /api/v1/me/trees 每项新增 note 字段；PATCH /api/v1/trees/{id} 接口不变
- `0.91.0`：仅前端主题样式与本地偏好（localStorage shici.theme），接口与数据结构不变
- `0.90.0`：仅检索内部种子取句方式调整，接口与返回结构不变
- `0.89.9`：仅检索内部种子定位采样范围调整，接口与返回结构不变
- `0.89.8`：POST/GET /api/v1/verses/search 新增可选 offset 参数（默认 0，上限 200），不改变既有返回结构
- `0.89.7`：仅检索内部种子映射修复，API 返回结构不变
- `0.89.6`：仅检索排序限流调整，API 返回结构不变
- `0.89.5`：仅检索排序与查询方式调整，API 返回结构不变
- `0.89.4`：GET /api/v1/verses/search 返回结构不变；名篇全文补召回按库指纹+查询词缓存
- `0.89.3`：GET /api/v1/discover 返回结构不变；意象池缓存文件随库指纹失效
- `0.89.2`：GET /api/v1/discover 返回结构不变，仅推荐顺序交错
- `0.89.1`：GET /api/v1/discover 新增可选 offset 参数（默认 0），不改变既有返回结构
- `0.89.0`：仅前端样式与展示框按钮链接调整，API 不变
- `0.88.9`：仅前端文案、底栏布局与样式调整，API 与检索索引不变
- `0.88.8`：修复顶栏控件迁移后的首页脚本报错（接口不变）——syncHeader 不再操作已移除的顶栏节点，改为同步状态。
- `0.88.7`：首页结构与文案调整（接口不变）——标题改为圆点分隔，右上角控件收进「我的」页，展示框与首页计数区重排。
- `0.88.6`：首页视觉重心收尾（接口不变）——作用域淡化灵感页计数小字，朱砂集中于全库检索入口。
- `0.88.5`：首页视觉重心调整（接口不变）——突出「查诗词」全库检索核心功能，标题、人物志徽标与按钮、右上角角标、成就条全面淡化。
- `0.88.4`：前端顶栏检索文案微调（接口不变）——占位文案收短，保留 93 万首全库检索引导与实心查诗词按钮。
- `0.88.3`：前端顶栏检索入口强化（接口不变）——明确标示 93 万首全库检索能力，文字、排版与朱砂配色全面加强，新增「查诗词」主按钮。
- `0.88.2`：前端字号基准调整（接口不变）——以旧版 116% 为新标准字号（视觉系数 1.16），标准档显示 100%，档位以 ±10% 重设并自动迁移老用户偏好。
- `0.88.1`：文档补充（接口不变）——RULES.md 补记 scripts/ship.sh 一键发版入口与 1 分钟上线约定。
- `0.88.0`：开发提效与发布流程优化（接口与字段不变）——测试夹具改为会话级模板库，全量测试提速约 4 倍；新增一键发版脚本，SSH 连接复用与 rsync 增量同步，小改动全流程压缩至 1 分钟内。
- `0.87.0`：树的概念重构为「一首诗 = 一棵树」（接口路径兼容，行为变更）——`tree` 新增 `poem_key`（规范作者 + 诗文开头 `fold_key` 指纹，与作者页/诗单/意象页去重同口径），公开树按 `poem_key` 建唯一索引；`POST /api/v1/trees` 对已有公开树改为返回 200 复用而非新建；`POST /api/v1/trees/{tree_id}/branches` 不再另起新树，改为在当前树内以选中句为锚点接力（保留 `tree`+`node` 返回结构）；启动时幂等合并存量同诗多树（节点/通知/主题关联一并迁移），私密树仍可各自独立；前端树卡默认高亮最近接力锚点句、点接力切换高亮，写作文案同步去「新树」。数据库新增列与索引，接口契约路径与字段兼容。
- `0.86.0`：前端阅读体验修复（接口与字段不变）——修复手机端小说目录双栏挤压断行（`#novel-doc` 媒体查询作用域修正，手机单栏、紧凑行高、禁 WebView 字体放大）；新增阅读中常驻「☰ 目录」浮钮与按卷分组的目录抽屉，跳章并行分批补齐章节并平滑定位，记录上次阅读章号并在顶部提供「继续读」入口；不碰数据库/API/检索。
- `0.85.0`：前端内容收录（接口与字段不变）——人物志新增辛弃疾长篇小说 `#/novel/xinqiji`（《刀与词 · 稼轩自叙》，四卷四十章约 19.9 万字，静态片段按章分批加载，首屏仅封面+目录+前两章，滚动续读、目录点选补齐定位）；新增 `NOVEL_SLUGS` / `NOVEL_META`，小说自动进入人物志列表、人物主页与 `personMaterialLinks()` 互跳体系；`.novel-doc` 作用域样式不污染全站，不碰数据库/API/检索。
- `0.84.0`：前端互跳闭环（接口与字段不变）——作者页窄条补年谱链接、年谱页底部补长文链接，与长文页原有入口构成长文/年谱/诗作三者互跳；统一按 `/profiles` 与 `CHRONICLE_SLUGS` 生成，其他人物自动适配。
- `0.83.0`：前端精简（接口与字段不变）——年谱页顶部删去小标与副标题，只留「苏轼一生年谱长卷」大标题；长卷原文不动。
- `0.82.0`：前端修复（接口与字段不变）——灵感页人物志展示框上半部整块可点直达苏轼全篇；修复作者页人物志长文入口因 `<a>` 内联造成的破版，收敛为一行窄条。
- `0.81.0`：前端重构（接口与字段不变）——灵感页顶部常驻人物志展示框（摘苏轼长文「黄州」段原文，登录/未登录均可见），「读苏轼全篇」与「全部人物志」分别直达长文和人物列表；删灵感页写引导，保留「N 句心事 · N 首诗词」成就条；人物志列表改为一行一人 + 代表句 + 直达按钮（长文/年谱/诗作按实际收录出现），诗库撤去二级分段栏只做订阅 · 打卡。
- `0.80.0`：前端重构（接口与字段不变）——诗库分「订阅 · 打卡」「人物志」两栏目，前者合并订阅精选与打卡挑战同屏展示；新增 `#/people` 人物志栏目页与 `#/people/<author>` 人物主页，按人聚合长文、年谱、全部诗作与诗单打卡，长文/年谱/作者索引的返回与入口统一收敛到人物主页。
- `0.79.0`：前端新增 `#/chronicle/sushi`（苏轼一生年谱长卷，原样排版静态片段 + 本地封面），入口在苏轼人物志长文页与作者索引页；接口与字段不变。
- `0.78.1`：`GET /api/v1/collections`（接口与字段不变）——诗单成员缓存由 `poetry.db` mtime 改为诗单定义签名失效，业务写入不再触发 247 个锚点重解析；复用 OpenCC 实例并在启动时后台预热缓存，消除「打卡挑战」反复转圈；诗单成员结果不变。
- `0.78.0`：前端调整（接口与字段不变）——检索页移除「意念相合 · 由你的想法联想到」及并发的 `POST /verses/associate` 请求，搜索只展示检索结果；写作弹层的想法联想与该接口保持不变。此前搜「杜甫」时意象词典未命中，联想兜底固定返回「举杯邀明月」「明月几时有」两句月亮诗。
- `0.77.1`：`GET /api/v1/verses/search`（接口与字段不变）——检索结果按「同作者 + 所属作品首句互为前缀（繁转简归一）」合并同一首诗的整句版/半句版/繁简双版本，只保留排名最靠前的一条；修复搜作者名时同一句以不同 `poem_id` 连着出现两次，不同作者的同名诗与集句借用不误合。
- `0.77.0`：作者页/朝代精选/搜作者名排序（接口与字段不变）——以全网公认名篇为依据，按小学必背 70 首、初高中必背篇目、唐诗三百首/宋词三百首与各大家公开代表作整理 89 位作者 432 条有序首句榜单（`_FAMOUS_BY_AUTHOR`），繁转简归一后按知名度顺位提权并校验作者，修复旧版 `normalize()` 不转繁简导致唐诗名篇全数漏配、冷门短题诗霸榜的问题；未入榜作品仍按规整度兜底；首句去重分桶由 4 字改 2 字，消除短半句/完整句重复。<br>
- `0.76.1`：手机端长文长按批注（接口与字段不变）——手机端正文段落禁用原生选词与 `-webkit-touch-callout`、拦 `contextmenu`，长按 480ms 按语义句锚定临时高亮并浮出「✎ 写想法」，避免系统「全选/复制/问问AI/分享」菜单盖住浮钮；锚点仍为 `block_key + start/end + quote`，与后端及既有批注完全兼容；桌面端鼠标划选不变。<br>
- `0.76.0`：上云前置——登录令牌由 `dev_<user_id>` 改为 `s1.<user_id>.<sig>`（HMAC-SHA256，密钥 `SHICI_TOKEN_SECRET` 或 `<数据库目录>/token_secret`，0600）；`dev_` 仅 `DEV_AUTH=1` 时兼容，生产关闭。响应结构不变，前端零改动。<br>
- `0.75.0`：弱网首屏提速（接口契约不变，新增 1 个轻量只读接口）——新增 `GET /api/v1/changelog/latest`（仅最新一版，592B，启动检查更新用）；全站 gzip（`GZipMiddleware`，≥1KB）；带当前版本号的 js/css 一年 `immutable` 强缓存，无版本号与入口 HTML 仍 `no-cache` 协商校验；`index.html` 增 `modulepreload` 且 `app.js` 依赖 import 带 `?v=`；前端检索与联想并发、目录类 GET 会话内记忆 2 分钟；修复带查询词直进诗库不渲染结果页（初始 mode 预置 search 跳过布局）的旧 bug。<br>
- `0.74.0`：搜索性能专项整改（接口与字段不变）——poem 新增 `title_simple`/`author_simple`/`dynasty` 索引，诗名作者精确/前缀走索引、子串交 FTS trigram；短查询不再在 FTS 虚表上 LIKE 全表扫；异文近似改 trigram 分块召回（去掉通配 LIKE 扫 992 万行）；`/trees/suggestions` 与 `top_verses` 改走推荐句池 `verse_pick`；`/authors`、`/dynasties` 排序结果与作者映射缓存；新增 `scripts/build_search_aux.py`（幂等重建句池/索引/作者映射缓存）。<br>
- `0.73.1`：批注稳定性与效率（接口与字段不变）——`_resolve_anchor` 去标点兜底映射回原文真实区间、不再退化为整段；`DELETE /profiles/{author}/notes/{note_id}` 校验批注所属长文与 URL 一致；`profile_note` 增 `anchor_key` 列与索引（详情按索引直查）；`GET /readings` 的 total/participants 改为截断前统计；`load_profile` 的 `reading_counts` 改为一次批量统计，不再对每张引诗卡各调一次。<br>
- `0.73.0`：苏轼长文共建批注（新增 4 个接口 + `profile_note` 表，策展正文只读不变）——`GET /profiles/{author}/notes` 锚点汇总、`GET /profiles/{author}/notes/{anchor_key}` 某句想法列表、`POST /profiles/{author}/notes` 追加想法（需登录，走 detect 挂诗）、`DELETE /profiles/{author}/notes/{note_id}` 作者自删；`/profiles/{author}` 增 `note_anchors` 字段；共读池按诗汇入批注中识别到的想法。<br>
- `0.72.6`：苏轼长文关键年份补虚岁刻度（接口与字段不变）——22/44/50/59 岁标在人生转折处，与原有「时年四十」「年六十六」同口径，新增测试钉住年份与岁数对应。<br>
- `0.72.5`：苏轼长文补《刑赏忠厚之至论》链接与全文（接口与字段不变）——精选古文增至 17 篇（体裁「论」），嘉祐二年一节内联篇名链接指向该策论全文，「赏疑从与」「罪疑惟轻」等名句可被 detect 识别并溯源。<br>
- `0.72.4`：引诗卡收敛为「一首只给连贯的一段」（接口与字段不变）——`validate_profiles` 新增 lines 恰 1 条、文本须在全诗连续可寻的约束，杜绝跳句拆段。<br>
- `0.72.3`：配色折中（接口不变）——主标题、章节标题、引诗卡与出处恢复朱砂，引诗卡加淡朱砂底与细边框；正文内联链接仍与正文同色无虚线。<br>
- `0.72.2`：长文页关闭全局 poem-look 虚线角标（接口不变），引用块与内联链接下方不再有虚线。<br>
- `0.72.1`：视觉降噪（接口与字段不变）——正文内联链接与卡片出处去朱砂虚线、回归正文同色，章节标题去朱砂竖线，引文竖线改淡灰；链接功能与校验不变。<br>
- `0.72.0`：接口字段不变——正文引诗卡去掉 note；正文新增 `[[v:verse_id|显示文本]]` 内联诗句/诗名链接（点开全诗），`[[人名]]` 每次出现都带链接，卡片出处可点；`validate_profiles` 新增链接完整性校验（PROFILE_PEOPLE 每次出现须加 `[[ ]]`、裸文本不得残留未链接的《篇名》/「诗句」、内联 verse_id 与诗句须可溯源）。苏轼长文标题改中性、补二十年叙事与《江城子·乙卯正月二十日夜记梦》引诗块。全套 233 例测试通过。<br>
- `0.71.1`：自查修订（接口不变）——引诗注删与正文重复的引文（《水调歌头》《定风波》《纵笔》），注进一步压到 469 字；去掉「苏辙收到诗后才上书」的时序暗示，订正苏辙《水调歌头·徐州中秋》作于徐州中秋同聚时；全文 6 章、10 块、20 句、正文 2628 字。全套 232 例测试通过。<br>
- `0.71.0`：苏轼长文二次整改（接口字段不变）——事实归正（神宗崩年、狱中诗通行本及库内三处同步归正、量移汝州、未见年数）、拆卡片墙（16 块→10 块、正文 1361→2628 字、注 1252→469 字）、拆命题（标题/副标题/结尾不再剧透）、补出狱诗与苏辙上书等材料；`validate_profiles` 新增整句 `text` 溯源校验；作者页挂人物志入口、长文尾删「顺着读」二次罗列改双出口。全套 232 例测试通过。<br>
- `0.70.1`：数据修复（接口与响应不变）——移除库内重复的异文版苏轼《卜算子》（poem `ef1396564faf800a`、4 条 verse 及 `poem_fts` 索引），只留通行本「寂寞沙洲冷」；`QUOTE_VARIANT_NOTES` 映射保留，防外部诗源重建后异文回流。全套 230 例测试通过。<br>
- `0.70.0`：苏轼长文推倒重写（接口契约不变，内容/校验/呈现/入口四层整改）——改「名句清单倒推生平」为「处境与矛盾→真实反应→诗句作证」，补课本外篇目与硬信息注释、订正史实；`validate_profiles(conn, profiles=None)` 新增 `QUOTE_VARIANT_NOTES` 拦「异文当唯一正文」；引诗改回引用块、共读收成 meta 小角标；「人物志」入口独立于订阅对所有读者可见。全套 230 例测试通过。<br>
- `0.69.0`：人物长文开启共读（新增 `GET /api/v1/readings`；`/api/v1/profiles/{author}` 引诗卡补 `poem_id`、响应补 `reading_counts`）——按 `poem_id` 聚合不同用户在不同公共树上对同一首词的解读，正文保持策展，读者可看共读、点锚点看全诗、进整棵树、「我也写一句」复用因诗写内核汇入共读。全套 229 例测试通过（新增 `test_readings.py` 5 例）。
- `0.68.0`：苏轼长文深度打磨——引诗块由「一句一卡」改为「一首一卡」（`lines[]` 承载同首多句、共享 `source`/`note`），`/api/v1/profiles/{author}` 新增 `linkable_people` 字段；正文 `[[人名]]` 渲染为可点作者页链接，修正典故与时序、补入收束名句。全套 224 例测试通过。
- `0.67.0`：人物串诗长文（新增 `GET /api/v1/profiles`、`GET /api/v1/profiles/{author}`）——以静态精修文稿把名人生平与经典名句串成一篇文章，文中每句绑定 `verse_id` 可点开全诗并高亮，篇末「顺着读」+ 作者诗单打卡；订阅该诗人后在「我的订阅」顶部置顶入口。首位上架苏轼，全套 224 例测试通过（新增 `test_profiles.py` 5 例）。
- `0.66.1`：诗库订阅收敛（接口契约不变）——订阅弹层合并两组重叠诗人（后端已将 `poet:<名>` 映射为打卡诗单 `author:<名>`），统一为 `poet` 单一来源并清理等价旧诗单订阅；顶部订阅标签去重、订阅流顶部显示来源归属、打卡挑战未订阅诗单不再显示「还差 X 首」。全套 219 例测试通过（新增 test_web 1 例）。
- `0.66.0`：短句诗并排排版（接口契约不变）——`web/app.js` 新增 `groupIntoRows()`/`renderRows()`，在 `groupIntoLines()` 得到的完整语义句边界上按每排 ≤3 句、净字数 ≤17 并排，修复曹操《陌上桑》等每句自带句号的短句诗一句一行拉成长列；弹层/树卡/组诗分首统一渲染，高亮点选粒度仍为单个语义句（`.s.hi`）；常规整句诗与索引卡一行预览不变。全套 218 例测试通过（新增 test_web 1 例）。
- `0.65.2`：前端请求硬超时保险（接口契约不变）——`web/app.js` 的 `api()` 用 `Promise.race` 给 fetch 与响应体读取整段加独立于 `AbortController` 的硬超时，修复部分移动 WebView 在响应头已到、body 挂起时 abort 无法中断 `response.json()` 导致点作者名（如 #曹操）一直「载入作者诗词…」转圈；默认超时 12s→8s。全套 217 例测试通过（更新 test_web 1 例）。
- `0.65.1`：关键词提取不设上限（接口契约变更：`POST /api/v1/clues/extract` 移除 `limit` 请求字段）——`server/clues.py` 的 `extract_clues()` 去掉 `limit` 参数与全部数量截断（原朝代/作者最多 6、意象最多 2、合计上限 8），命中即收、有多少提取多少；同值去重、重叠位置去重与排序不变。全套 217 例测试通过（更新 test_clues 1 例）。
- `0.65.0`：评论线索不漏诗人（接口契约不变，`POST /api/v1/clues/extract` 的 `limit` 默认 4→8、上限 6→12）——`server/clues.py` 的 `extract_clues()` 排序改为朝代/作者按出现先后、意象按词长降序，名额从朝代/作者 `[:2]` 放宽到 `[:6]`，修复一条评论提到杜甫、王维、王之涣、刘禹锡时只显示后两位三字名、漏掉先提到的二字名的问题。全套 217 例测试通过（新增 test_clues 1 例、更新 1 例）。
- `0.64.0`：搜索健壮性与排名（接口契约不变）——`web/app.js` 的 `api()` 超时覆盖 fetch 与响应体读取全过程，只读请求（GET 与 `/verses/search`、`/verses/associate`）自动重试一次，修复网关只送响应头、body 挂起时搜索永久停在「检索中…/正在联想…」；`scripts/poetry_search.py` 的 `search()` 排序接入 `_fame_key` 名篇优先 + 规整度降权（库内 fame 全 0 使 `-fame` 失效），精确作者名走 `idx_verse_author` 索引按名篇优先补入候选，名篇首句种子补召回让意象词顶出名句，极短 exact 叠句（≤3 字）降权不霸榜。全套 216 例测试通过（新增 test_index 3 例）。
- `0.63.1`：前端请求健壮性（接口契约不变）——`web/app.js` 的 `api()` 用 `AbortController` 给所有 `fetch` 加 12s 超时，GET 请求超时或网络波动自动重试一次，仍失败抛「载入超时，请点重试」由页面重试按钮兜底；修复点作者名进作者页偶发卡在「载入作者诗词…」无限转圈（网关抖动/服务重启窗口导致单请求永久挂起）。全套 213 例测试通过（新增 `test_web.py` 1 例）。
- `0.63.0`：订阅流修复（后端，接口契约不变）——修复「订阅苏轼只出现一首、其余被「月」意象兜底塞满别人诗」：`GET /api/v1/discover` 的 `_author_verse()` 每个锚点只取最完整一句、按 `poem_id` + `fold_key` 诗文指纹跨刻本去重，遍历全部锚点让不同锚点各贡献一首名篇；诗人订阅轮转取至 `limit`，锚点不足时用 `author:<名>` 作者专题名篇补足、多诗人轮转不互相挤掉；通用意象兜底只在无任何订阅时启用。全套 212 例测试通过（新增 `test_discover.py` 1 例）。
- `0.62.0`：诗库订阅与打卡挑战 + 全站卡片统一（后端+前端）——新增 `server/collections.py` 与 `server/collections_data.json`（247 条验证过的名篇锚点，按作者+首句前缀走索引、作者名简繁双写法、缓存到 `<db>.collections.json`），新接口 `GET /api/v1/collections`、`GET /api/v1/collections/{id}`，`/subscriptions` 扩展 `kind=collection`，`/discover` 支持诗单订阅流；前端全站诗句卡统一为 `poemCard()`（公共树卡版式：朱砂大字整句 + 虚线 + 诗名·作者 + 后续句预览，`verseCard`/`poemEncounterCard`/`idxPoemCard`/`libraryCard` 全收敛），诗库页改「我的订阅 / 打卡挑战」两分段并修好断链的订阅入口，订阅弹层加选本/教材/作者专题，新增诗单详情弹层；写评论牵涉到诗单里的诗即自动点亮进度。全套 211 例测试通过（新增 `test_collections.py` 4 例、`test_discover.py` 1 例，更新 `test_web.py`/`test_index.py` 4 例；补修订阅流兜底句无 normalized_simple 导致的同诗开头重复）。
- `0.61.0`：新用户灵感页起步（后端+前端）——`GET /api/v1/me/overview` 对「还没写过任何内容」的新用户附 `starters`（4 句教材级名篇，含 `verse_id/paragraphs`，按 author + normalized_simple 锚点精确命中，只读、毫秒级）；前端在 `written=0 且 poems=0` 且 `starters` 非空时，隐藏「0 句 / 0 首」空壳，改渲染「先借一句诗起笔」手账卡（复用 `poemEncounterCard`，点诗句看全诗、点卡片用这句写），写过之后自动回到常规布局。全套 206 例测试通过（更新 `test_overview.py` 2 例、`test_web.py` 1 例）。
- `0.60.0`：发现页跨区块去重（后端+前端）——同一条评论不再在「今日一树」预览、「动人一评」与「公共树」预览里重复出现：`/api/v1/discover/feed` 的 `trees` 排除已作为 `featured` 展示的那棵树，`_select_highlights` 新增 `exclude_keys`（所有展示树预览的评论按去标点+繁简归一指纹 `_comment_key` 去重，且精选内部也按指纹去重）；`_public_trees` 对分枝相连双树共享的相同预览按优先级去重（改选本树另一条有分量评论，无则只显诗句卡、不删树）；每棵树、每条评论整页只出现一次，前端空区块隐藏标题与误导性空态。全套 206 例测试通过（更新 `test_feed.py` 3 例、新增 1 例）。
- `0.49.0`：全诗选句 · 接到当前树（后端+前端）——新增 `GET /api/v1/poems/{poem_id}/verses` 按句序返回逐句 `verse_id`/原文；全诗弹层按归一文本给每分句绑定 verse_id、可点选任意一句（`.clause.pickable`/`.picked`），选句作主诗；从树页点开的弹层带 `activeTree` 与被点节点，底部「用这句写」改走 `openWriteSheet({mode:'reply', tree, parent, anchorVerse})` 直接接到原树（另起新树仅在没有树上下文时发生），让不同诗句的讨论汇入同一条接力。全套 191 例测试通过（新增 `test_discover.py` 1 例、`test_web.py` 1 例，更新 web 1 例）。
- `0.48.1`：发现页同诗去重（后端）——`/api/v1/discover/feed` 的 `trees`/`featured` 按根诗补全后繁简归一指纹（`fold_key(_completed_verse)`）合并同诗多树，保留预览最有分量的一棵（不改原始库），修复「洛阳亲友如相问，一片冰心在玉壶。」两张重复卡片；「动人一评」仍按作者多样性精选，同诗不同人的好评都保留。全套 189 例测试通过（新增 `test_feed.py` 1 例）。
- `0.48.0`：发现页焕新 · 今日一树与动人一评（后端+前端）——新增 `GET /api/v1/discover/feed` 一次聚合今日一树（活跃度最高的公共树 + 有分量一评预览）、动人一评（精选公开接力：30–260 字、有句读、挂诗、标红加权、同作者至多 2 条）、全部公共树（按活跃排序，预览优先取有分量一评）、按意象（带代表诗）；匿名可用。`settle_daily()` 在应用启动与 `/discover/feed` 当天未结算时自动触发，修活「今日热门脉络」停在旧快照的问题。前端发现页改为四区块公共广场、文案极简、去掉示例兜底，样式新增 `.ftree`/`.hl`。全套 188 例测试通过（新增 `test_feed.py` 4 例、更新 web 2 例）。
- `0.47.0`：发现页诗句补全 · 不再半句（后端+前端）——`/public/trees` 的 `root` 增返 `paragraphs`（整诗段落），前端 `loadPublicTrees` 复用手账页 `completeVerse(root.content, root.paragraphs)` 把「秦时明月汉时关，」「北国风光，」这类逗号结尾的半句补成完整语义句（「秦时明月汉时关，万里长征人未还。」），并带 `data-verse-id` 仍可点开全诗高亮原句。全套 184 例测试通过（新增后端 1 例、web 1 例）。
- `0.46.0`：新版本提醒弹窗居中 + 单关闭按钮（纯前端，接口零改动）——`promptNewVersionOnLaunch` 由底部抽屉改居中对话框（`openSheet` 返回 overlay 加 `.ver-overlay` 类，CSS `align-items:center` + 缩放入场），去掉「稍后/去看看」双按钮，仅留单个「知道了」（`data-close`），`onClose` 写 `shici.seenVersion` 使同版本只提醒一次。全套 183 例测试通过（新增 web 1 例）。
- `0.45.0`：发现页显示全部公共树（后端+前端）——修复发现页只显示 2 棵树：原 `loadPublicTrees` 绕道 `/rank/daily` 前 3 个主题的 `/themes/{id}` 并截断 `trees.slice(0,6)`，未进主题榜单的公共树全部不可见；新增 `GET /api/v1/public/trees?limit` 直接查 `visibility='public'` 的全部树、按 `public_stats.last_active_at` 降序（匿名可用、排除私密树），返回 `tree_id/owner/root/public_nodes/participants/last_active_at/created_at`；前端发现页直连该接口渲染全部公共树，与主题榜单解耦，卡片显示树主与参与人数。全套 182 例测试通过（新增后端 1 例、web 1 例）。
- `0.44.0`：主诗句标红 · 新版本进应用提醒（纯前端，接口零改动）——修复接力回复里主诗对应诗句不标红：写入时不再把 primary 从 `verse_links` 过滤掉（`const links = st.links`），正文提到的诗句（含主诗）都可点开看全诗；历史数据兜底 `anchorLinkInText()`：老回复虽只存 `anchor_verse_id`、`verse_links` 为空，只要正文出现该句（`foldedChars` 去标点+繁简归一后定位）就补一个可点 `.vlink`，例如「自有万语千言不可说」里的「万语千言」指向沈瀛《行香子》。新增 `promptNewVersionOnLaunch()`：进入应用时若 `latest_version !== shici.seenVersion` 弹对话框显示版本号+更新要点，「去看看」跳 `/changelog` 并标记已读、「稍后」保留未读下次再提醒，首次安装（无 seenVersion）不打扰，离线静默跳过。与「我的」页检查更新卡片共用已读标记。全套 180 例测试通过（新增 web 1 例）。
- `0.43.2`：接力回复彻底去挂诗框（纯前端，接口零改动）——按用户规则，树页所有接力回复节点一律不显示挂诗引用块（`.cmt-quote`）：回复本就挂在某棵树的诗语境里，正文提到的诗句已朱砂标红可点开看全诗，无需再单列一个框；不论主诗是否天然挂树、诗句是否已在正文出现、是否自动匹配挂诗都不显示，树根诗卡不受影响。`leafCard` 彻底移除 `anchor`/`showAnchor`/`quoteBlock` 渲染，CSS 清掉 `.cmt-quote`/`.q-head`/`.q-line` 死样式。全套 179 例测试通过。
- `0.43.1`：接力回复去重 · 隐藏重复引用块（纯前端，接口零改动）——此前树页接力回复正文下方会对「主诗与父节点不同」的节点额外渲染一个 `.cmt-quote` 引用框（诗名·作者 + 一句诗），与正文里已朱砂标红、点开即全诗的关联诗句重复，显得多出一截。改为：正文已标红关联诗句（有 `verse_links`）时不再显示主诗引用块；纯引用节点（`type=reference`）、或正文无标红诗句仅靠自动匹配挂诗的回复仍保留引用块，避免丢失挂诗线索。清理 `leafCard` 不再使用的 `parentId` 参数。全套 179 例测试通过（新增 web 1 例）。
- `0.43.0`：首页回复浮层 · 新消息更醒目（纯前端，接口零改动）——首页拉通知时改取「第一个未读」（不再只看第一条，最新那条可能已读），有新回复则从底部弹入小浮层：头像 + 「新回复」徽标 + 谁接力/回复了你 + 内容摘要 + 「去查看」，点主体标记已读并跳 `#/tree/{id}?view=..&focus={node}` 高亮那条回复，右上角 × 可关、9 秒自动收起。按通知 id 记入 `sessionStorage['shici.notif.shown']`（留最近 50 条），同一条只弹一次，刷新/再进首页不重复打扰。通知列表与浮层共用 `openNotifTarget` 跳转逻辑；静态提醒条与铃铛红点保留作常驻入口。全套 178 例测试通过（新增 web 1 例）。
- `0.42.0`：加强用户联系 · 通知系统 + 可见性单按钮——新增 `notification` 表（收件人/触发人/树/节点/视图/类型/内容/已读/时间，`UNIQUE(recipient_id,node_id)` 去重）；`create_node` 成功后给树主记 `tree_reply`（owner 视图定位）、给被回复节点作者记 `node_reply`（public 视图定位），树主本人即被回复者时只留 `node_reply`，自己回自己不生成，幂等分支不重复记。新增 3 个需登录接口：`GET /notifications`（列表 + `unread_count`，条目含触发人昵称/内容/根诗名）、`GET /notifications/unread-count`（`{"count"}`）、`POST /notifications/read`（`{"ids":[...]}` 或 `{"all":true}`，返回剩余未读）。前端顶栏铃铛 + 未读红点、首页提醒条、点消息跳 `#/tree/{id}?view=..&focus={node}` 定位高亮并标记已读；可见性弹层双按钮改单按钮切换。默认可见性仍为 public。全套 177 例测试通过（新增通知 6 例 + web 1 例）。
- `0.41.0`：页面关系收敛（纯前端，数据层零改动）——5 个入口归为 3 个功能域：首页收敛为「我」域（写引导 + 可点数字 + 接着自己写 + 我的意象，删重复的牵涉诗词列表，公共接力移到发现）；顶部三个数字可点（接力→手账最近活跃、起树→手账最新创建、诗词→诗库「我遇到的诗」），手账支持 URL `sort` 参数初始化；诗库新增 `?scope=mine` 视图（读 `/me/overview` 的 poems，顶栏一搜切回检索、清空回 mine），「用这句写」提为卡片主动作；发现页明确承载「接着别人评」（公共接力树升为主展示、加接着评入口，主题脉络降为辅助）。底栏 5 tab 与顶栏搜索不变，全套 170 例测试通过。
- `0.40.0`：health 冷启动提速 · 计数落盘缓存——此前 health 的诗/句总数只有进程内 `lru_cache`，进程重启（隔夜冷启动）后首次请求仍要 `SELECT COUNT(*)` 扫 992 万行 verse，实测耗时 51s 甚至超时。本版在 `lru_cache` 之上加磁盘缓存：计数结果写库同目录 `<db>.counts.json`（原子写，含库大小/诗数/句数），冷启动只读小 JSON（毫秒级），以库文件大小做指纹，重新导入数据后自动失效重算；进程内缓存保留使稳态零磁盘 IO，无写权限时静默降级回 COUNT。缓存按 db 路径派生、测试临时库天然隔离。API 响应结构无变化，全套 169 例测试通过（新增冷启动命中/库变化失效 2 例）。
- `0.39.0`：修复写下时报服务端异常 · 写作弹层精简——根因是 93 万首大库上检索/识别等读查询长时间持有共享锁，SQLite 默认 rollback journal（delete）模式下建树/写节点 `conn.commit()` 拿不到排他锁抛 `database is locked`，被全局异常处理器转成 500「服务端异常」（本地日志多次复现于 `POST /trees`）。修复：`connect()` 设 `timeout=30` + `PRAGMA busy_timeout=30000` 加长等锁，`init_schema()` 启动时 `PRAGMA journal_mode=WAL` 一次生效使读写互不阻塞（持久设置，不改任何诗句数据，切换后 checkpoint 保证主库完整）。前端写作弹层移除「搜诗句（选填）」手动搜索框及对应 `poemEl`/`hitsEl`/`searchVerses` 逻辑，挂诗仍由停笔识别 / 联想推荐 / 自动匹配 / 手动关联完成。API 端点无新增无变更；全套 167 例过，端到端与 5 读 5 写并发压测 0 错误。
- `0.38.0`：以写为核心重构「以诗达意，以文会友」（纯前端，数据层零改动）——底栏加正中凸起「写一句」主入口、发现独立成 tab、顶栏搜索不变；统一写作内核 `openWriteSheet` 汇聚四种入口（从零写 / 接着自己 / 接着别人 / 因一句诗写）；首页聚焦「接着自己写 + 接着别人评」两块主展示；挂诗机制：停笔识别，识别不到时复用 `POST /verses/associate` 给 1–2 首联想候选供选、不选则自动匹配一首作线索（透明可改挂），主诗作 `anchor_verse_id` 完整呈现、其余诗句作 `verse_links` 简略关联；「看全文」主按钮由「以此句起树」改为「用这句写」；起树降为写完自动完成的内置动作。API 端点无新增无变更，全部复用既有能力。
- `0.37.2`：修复组诗分段不更新 · 静态资源破缓存——部分手机/内置浏览器启发式缓存了旧版 `app.js`（无版本号、响应只有 etag/last-modified），导致多次发布后《回乡偶书二首》等组诗仍看不到其一/其二小标。本版对 `/app/` 静态资源统一加 `Cache-Control: no-cache` 强制重新校验（配合 etag 返回 304），并在 `index.html` 的 app.js/styles.css 引用加版本号参数破缓存；新增缓存头与版本号测试，API 响应不受影响。
- `0.37.1`：搜索看全文也能分首 · 修复回乡偶书仍连排——此前只有 `GET /verses/{id}` 的 `poem` 带 `stanzas`，`/verses/search`（`include=poem`）漏带，导致从搜索结果/诗句识别点「看全文」弹层时《回乡偶书二首》仍 8 句连排。本版搜索接口组装 poem 时同样调用 `group_stanzas` 返回 `stanzas`，与单句详情一致；新增端到端测试覆盖搜索路径的组诗分首，性能与排序不变。
- `0.37.0`：组诗分首展示 · 二首不再连排——标题以「N首」结尾的合排组诗（如《回乡偶书二首》8 句连排），读取层用同作者「其一/其二…」分首版按顺序拼接、与合排版逐句完全一致时，返回 `stanzas`（每首 `label` + `paragraphs`），弹层/树卡据此在首与首之间空一行并加淡色小标。长短不等（10+6、25+24）按真实边界精确切，覆盖约 95.4%；切不出来/只有一个分首版/普通诗一律不切，绝不切坏。`GET /verses/{id}` 的 `poem` 对象与树详情 `root` 新增可选 `stanzas` 字段（非组诗为 `null`），原 `paragraphs` 不变，手账/索引/发现等消费者不受影响。后端 + 前端 + 9 例测试。
- `0.36.0`：检索与加载提速 · 查询走索引——搜索此前 1.7~1.8s（首次 5.7s）、health 0.5s，根因是查询没走索引而非库大。FTS5 全文检索从 `column LIKE '%q%'` 改 `MATCH` 走 trigram 索引（1.1s→毫秒级，短查询保留 LIKE 回退），诗名查询去 `REPLACE()` 全表扫，模糊变体有 FTS 时只跑 1 轮，health 诗/句数按 db 缓存（版本/结算日仍实时）。搜索 1.4s→0.19s、health 0.1s→0.006s，结果逐条对照不变，不改库。后端 + 测试。
- `0.35.0`：桌面宽屏适配 · 舒适单栏——`@media(min-width:820px)` 进入桌面档：内容区 480→860px、导航从底部 fixed 移到顶部 sticky（flex order 重排）、弹层由底部抽屉改为屏幕居中卡片；字号叠加 `--viewport-scale`（手机 1、桌面 1.18）与用户 `--font-scale` 档位相乘，手机端样式不变。纯前端样式 + 测试。
- `0.34.2`：作者别名归一 · 同一人不再被拆成多页——作者索引 `GET /authors/{author}` 与朝代页诗人榜按繁简 + 字号别名归一（陶渊明↔陶潜、王维/王維 等），点任一写法合并同一人全部作品；响应 `author` 为简体规范名、`aliases` 为被合并的别名（仅当查询名与规范名不同时出现）。只读查询层，不改库。后端 + 测试。
- `0.34.1`：识别不再漏句 · 接力弹层放宽写作区——`POST /verses/detect` 默认 `limit` 从 12 提到 30、上限放宽到 50；此前补录散文后前 12 句被散文挤满即停，靠后的「国破山河在」等名句被截断不自动关联，现长段落引用全部识别。前端接力弹层写作 textarea 加高、识别预览限高可滚动、识别 chip 按诗去重合并。后端 + 前端 + 测试。
- `0.34.0`：收录经典古文 · 散文名句可识别——原诗库只收诗(shi)/词(ci)、散文名句无从识别；精选 16 篇教材/古文观止名篇以独立 `kind='wen'` 入库（不碰一行原始库），按分句粒度切句使「寄蜉蝣于天地，渺沧海之一粟」「先天下之忧而忧，后天下之乐而乐」可被 `detect` 命中并溯源全文。`Verse` 新增 `kind`/`genre`（体裁：赋/记/说/序/论/表/铭）字段，弹层据此显示淡色体裁标记。后端导入 + 展示 + 测试。
- `0.33.1`：索引去重修正 · 繁简归一——同一首诗的繁体刻本版与简体整理版 poem_id 不同，前端 `disp()` 转简后显示成同一行造成重复卡片；新增 `fold_key` 繁简归一指纹，作者页/朝代页/意象页/我的诗路/发现联想全部按诗文开头去重，去重后从候选补足保证精选数量不缩水，纯展示层不改原始库。
- `0.33.0`：我的诗路 · 成就首页——登录后第一屏改为「我的诗路」：成就条显示真实数字（接力/起树/诗词），三块内容形成飞轮（我最近写的点此回树续写、我牵涉的诗词看全文、我的意象版图点进索引继续发散）；新增 `GET /me/overview` 一次聚合成就数/最近写的/牵涉诗词/意象，只读用户自己的数据、不改原始库。后端聚合 + 前端 + 测试。
- `0.32.2`：索引卡断句修正——诗句预览改按完整语义句（。！？收尾）累加净字数，加下一整句会超行就停在前一句边界，避免停在「花前人自乐，」这类逗号半句；同时满足不超过一行、接近一行、保持原节奏三条原则。纯前端 + 测试。
- `0.32.1`：索引卡一行化 · 意象卡带作者——作者页/朝代/意象页诗句预览统一收敛到接近一行（按完整分句累加 + CSS 单行兜底），意象/情感索引卡署名带作者。纯前端 + 测试。
- `0.32.0`：内容线索 · 自生长索引——接力正文里提到的朝代/作者/意象自动成为可点线索（`#` 前缀淡朱砂标签），意象维度宽泛归一；新增 `POST /api/v1/clues/extract`（线索预览）与 `GET /api/v1/clues/{kind}/{value}`（意象/情感索引页），输入实时预览线索。后端提取 + 前端 + 测试。
- `0.31.2`：索引卡展示 2~3 句——作者页与朝代精选的诗句卡片此前只显示合句后的第一句，显得太短；新增前端 `leadLines()` 取前 2~3 个语义句（短句取满 3 句、长句取 2 句，净字数预算 32 避免过长），`clauseSpans()` 分句仍整体换行。`data-focus` 保持原始首句保证弹层高亮。纯前端 + 测试。
- `0.31.1`：索引去重修正——作者页与朝代精选此前按 `poem_id` 去重，同一首诗的整句版/半句版/带小序版是不同 poem_id，导致重复出现（如两条念奴娇、两条水调歌头）；改为按规范化首句去重（互为前缀视为同一首），保留首句最完整、标题最简洁的一条。苏轼 3945→3319 首，去重后列表不再重复。后端去重 + 测试。
- `0.31.0`：索引卡合句排版——作者页与朝代精选的诗句卡片改用树卡同款显示规则：`/authors/{author}`、`/dynasties/{dynasty}` 每首诗额外返回 `paragraphs`（开头若干行），前端 `groupIntoLines()` 按终止标点合并成完整语义句、`clauseSpans()` 分句整体换行，不再显示「国破山河在，」这类半句；`data-focus` 仍用原始首句保证弹层高亮定位。不改原始库，纯展示层 + 测试。
- `0.30.0`：朝代/作者索引——树卡与全诗弹层的朝代、作者署名改为可点：点作者看其全部诗词（总数 + `offset/limit` 分页滚动加载），点朝代看诗人榜（按作品数）+ 名篇精选。新增 `GET /api/v1/authors/{author}`、`GET /api/v1/dynasties/{dynasty}`（匿名可用）。排序名篇优先：库内 `fame` 全为 0，改用「常见名篇首句种子提权 + 剔除辑佚残句/校记噪文的规整度启发式」，保证前排是可读名篇而非残篇；不改原始库。后端索引 + 前端索引页 + 测试。
- `0.29.0`：树卡展示词前小序——树卡详情此前只有标题/署名/正文，带小序的词（如刘辰翁《桂枝香 寄扬州马观复》）看不到小序；本版在署名与正文之间插入小序块（与弹层同款 `.poem-sheet-prologue` 样式），取自树根 verse 详情已返回的 `prologue` 字段，无小序的诗不受影响。纯前端渲染 + 测试。
- `0.28.0`：词前小序恢复展示——上一版把 title 里的小序当杂质删掉，本版改为拆分保留：标题只留正题，小序作为独立 `prologue` 字段在诗笺弹层署名与正文之间展示（小字浅底）。数据源把同一首词的「带小序版/无小序版」存成两条（如苏轼《定风波》），新增小序索引按「作者+首句指纹」给任何版本补齐，点开无小序版也能看到「三月七日沙湖道中遇雨……」。后端清洗 + 索引 + 测试。
- `0.27.0`：标题识别修正——数据源把「正题 + 词前小序/校勘注记」拼进 `title`（如《桂枝香》原题存成「桂枝香 寄扬州马观复。时新旧侯交恶，甚思去年中秋泛月，感恨难言」）；新增 `clean_title()` 在读取层剥去括号校记与句号小序，只留正题，不改原始库，诗卡/弹层/发现/搜索全站一致生效。后端清洗 + 测试。
- `0.24.8`：全诗正文字号再放大——接力里点开的全诗弹层正文基准由 15px 调到 16px，仍随全局字号档位同比例缩放。纯前端样式。
- `0.24.9`：同类字号统一 · 修复弹层诗句偏小——修复弹层诗句被分段栏 `.seg`（11.5px）误覆盖、实际只渲染 11.5px 的问题，改为 `font-size:inherit` 跟随正文字号；诗正文统一 14px、诗名标题统一 18px、署名/来源行统一 11px，均接入缩放系数。纯前端样式。
- `0.25.0`：诗卡排版统一 · 诗名去书名号——接力弹层的行距与排版全面向树卡看齐（题头居中朱砂诗名、署名居中、正文虚线分隔去独立底色卡片、行距 1.8）；诗名标题统一不加《》，树卡《石壕吏》改为「石壕吏」。纯前端样式与渲染。
- `0.26.0`：正文分段归一化 · 合句排版——新增 `groupIntoLines()`，把数据源两种分段粒度（整句一段/分句一段）统一按终止标点合句（分号不断），每排容纳 2~3 分句，解决「一句一行拉成长列」；规则「不漏一两个字单独成行」：极短句并入相邻、极短分句并入前一分句；树卡/弹层/发现页三处正文统一调用，高亮改整句标红。纯前端渲染。
- `0.25.4`：根治 `.seg` 类名污染——诗句分句由共用的 `.seg` 改为专属类名 `.clause`，与首页分段栏按钮彻底解耦；去掉 `font-size/color:inherit` 补丁，颜色字号纯靠父级继承，杜绝全局 `.seg` 样式再次渗漏。纯前端样式与渲染。
- `0.25.3`：修复弹层高亮句显示为黑字——弹层诗句被拆成 `.seg` 分句渲染，全局 `.seg{color:var(--ink-2)}` 把高亮的朱砂色盖成灰黑；给 `.poem-sheet-lines .l .seg` 补 `color:inherit` 跟随父级（v0.25.4 已改用专属类名根治）。纯前端样式。
- `0.25.2`：弹层高亮与树卡完全一致——弹层当前诗的高亮句改为与树卡高亮句逐字一致（纯朱砂加粗，无淡红底/竖线/额外内边距），两处渲染样式完全相同；其余排版保持统一。纯前端样式。
- `0.25.1`：弹层标红保留——排版统一后弹层标红句一度恢复淡红底 + 朱砂竖线 + 朱砂加粗（后经确认，v0.25.2 已改为与树卡完全一致）；其余排版不变。纯前端样式。
- `0.24.7`：我的页新增字号调整——「我的」页加字号行（减号/加号六档：85%~125%，默认 100%），所有 `font-size` 接入 `--font-scale` 统一缩放系数，全站文字同比例增减、间距布局不变，偏好存 `shici.fontStep` 本地持久化。纯前端。
- `0.24.6`：补全对仗上半句 · 全诗字号放大——`completeVerse()` 向前也拼接，「亡」这类半句补成完整对仗「兴，百姓苦，亡，百姓苦。」；树页诗卡与全诗弹层字号略微放大。纯前端样式与渲染。
- `0.24.5`：手账页精简 · 半句补全
- `0.24.4`：发布网关鉴权兼容修复——网关注入的平台 Authorization 头不再误判为无效 token，匿名端点降级为访客可用，需登录端点仍严格 401。后端修复。
- `0.24.3`：诗库卡片极简 · 一屏看更多——诗笺卡片只留诗句 + 作者《诗名》，删订阅栏/标题/推荐理由/操作提示；字号与间距收紧，交互保留。纯前端样式。
- `0.24.2`：版本记录修复 · 我的页更精简——修复线上进程未重载导致版本记录停留在旧版的问题（重新发布使 `changelog_data` 模块重载）；「我的」页登录/未登录态统一去掉重复的「版本记录」入口，只保留「检查更新」，点击仍进入版本记录页。接口与数据不变。
- `0.24.1`：诗笺改清爽读本 · 长句智能换行（纯前端样式）——全诗弹层改无衬线小字、左对齐、去描金角花与闲章；长句按中文标点切成语义分句、每句 inline-block，窄屏一排放不下时整句挪到下一行而不拆散词组；当前句朱砂竖线 + 淡底高亮。接口与数据不变。
- `0.24.0`：诗笺焕新 · 排版更雅致（纯前端样式）——全诗弹层重做为一页雅致诗笺：标题居中宋体大字、题款细线、宣纸质感、描金四角与页末闲章；诗句居中排版、行距舒展，当前句朱砂色衬底高亮并去掉生硬括号。接口与数据不变。
- `0.23.0`：以诗会友 · 订阅与意念匹配（新增能力，向后兼容）——新增 `POST /api/v1/verses/associate`（白话想法的意念匹配，词典 + 经典锚点，带 `reason`）、`GET /api/v1/discover`（订阅推荐 + 冷启动精选）、`GET/POST/DELETE /api/v1/subscriptions`（诗人/意象订阅，需登录）；新增 `subscription` 表（自动迁移）。前端诗库页改为入口大厅：订阅 chips + 今日为你而选诗笺 + 意念相合；诗笺大字排版，一键看全文/以此起树/大家在聊；意念匹配复用顶栏单一搜索输入，不新增输入框。全量检索为长句想法关闭异文模糊以避免卡顿。
- `0.22.0`：接力可编辑 + 输入入口收敛 + 页面紧凑（新增 `PATCH /api/v1/nodes/{node_id}`，仅作者可改正文与 `verse_links`，类型/锚点/父节点不变；节点 `permissions` 新增 `can_edit`）。前端接力「···」菜单加「编辑」，复用接力弹层回填正文与诗句关联；全站只保留顶栏全局搜索一处输入入口（移除手账「起一棵新树」、诗库想法输入框与空态热词），并减小各处间距与字号。接口向后兼容，旧节点 `can_edit` 缺省按作者判断。
- `0.21.0`：一段话里逐句关联全诗（新增能力，向后兼容）——新增 `POST /api/v1/verses/detect`（按标点切段 + 滑窗整句精确匹配 + 异文别名 + 内置名家优先级选诗，返回带 `start`/`end` 位置的诗句注释）；`POST /trees/{id}/nodes` 与树页节点新增可选 `verse_links`（字段白名单、位置合法、verse_id 存在性校验），旧节点缺省为 `[]`。前端写文字停笔即识别、命中朱砂虚线标出可点看全诗、长按改挂或手动关联。
- `0.20.1`：修正跨句命中的标红句——无单句完整命中时选取与关键词最相关的诗句作展示载体，搜「兴，百姓苦」不再错标首句「峰峦如聚」而改标「百姓苦」句（接口契约不变）。
- `0.20.0`：整诗全文与多字段检索（接口契约不变，`match` 取值新增 `title`/`author`/`dynasty`/`fulltext`）——新增整诗 FTS5 trigram 索引，跨句组合（如「兴百姓苦」）与带标点写法（「兴，百姓苦」）均可命中，输入关键词自动按诗名/作者/朝代/全诗分类检索。
- `0.19.1`：树根标题去冗余（纯前端静态改动，接口契约不变）——标题区只保留《诗名》，删去重复的大字引用句；「查看全诗」入口移到诗名标题上，点击仍可打开全诗并高亮当前句。
- `0.19.0`：诗词库全量扩充 + 检索提速，接口契约不变——诗词库由 10.7 万首扩至 93.2 万首 / 近 1000 万句，补齐全朝代（含《山坡羊·潼关怀古》等此前搜不到的名篇）；检索层开启大小写敏感索引、强结果短路、名句异文别名，常见查询从数秒降到约 0.4 秒；已建树与账号数据不受影响。
- `0.18.0`：全站去冗余提示——手账卡片去公开/私密切换与「进入树页」提示（整卡可点），公开/私密集中到「我的 → 树的公开/私密」管理，顶栏昵称改账号图标，清理各页说明副标题与引导箭头，起树弹层默认公开；接口契约不变。
- `0.17.0`：接力弹层精简——去掉顶部长说明、字段标签与「再想想」按钮，标题统一为「接一句」、右上角 × 关闭，挂载说明精简为一行，输入与检索能力不变，接口契约不变。
- `0.16.0`：接力信息减负——去掉「笔记/引诗」类型标签与「看全文」文字，回复/折叠/删除收进「···」浮层，引用块整块仍可点开全诗，接口契约不变。
- `0.15.0`：顶栏只保留「诗词互联」标题、去掉副标语；接力评论排版收紧（减小嵌套缩进/头像/行距，昵称标签时间同排），接口契约不变。
- `0.14.0`：树根卡片显示诗名（书名号标题），引用句仍高亮标红；接力节点改为微信视频号评论式扁平列表（头像 + 昵称 + 时间 + 正文 + 图标操作，子回复缩进），接口契约不变。
- `0.13.0`：「我的」页改微信式简洁列表（顶部头像行 + 分组条目），并修复版本记录停在旧版的问题——前端 GET 加时间戳 + `cache: 'no-store'`，`/health` 与 `/changelog` 返回 `Cache-Control: no-store`；接口契约不变。
- `0.12.0`：诗句看全文，接口契约不变——所有展示诗句的位置（引诗节点、树根、诗库卡片、主题/首页树卡片、手账）可点击查看全诗弹层，高亮当前引用句、简繁适配、可「以此句起树」；复用 `GET /verses/{verse_id}` 返回的全诗段落，无新接口。
- `0.11.2`：完善安装引导与 PWA 完整性，接口契约不变——识别微信/QQ 等内置浏览器并改为「在浏览器中打开」分步引导；新增并注册 `web/sw.js`（网络透传、不缓存）。
- `0.11.1`：安装提示可关闭，接口契约不变——「添加到桌面」卡片新增关闭按钮，点击后用 `localStorage`(`shici.installDismissed`) 永久记住；安装成功后自动隐藏卡片。
- `0.11.0`：添加到桌面（PWA），接口契约不变——新增 `web/manifest.webmanifest`（`display: standalone`）、`web/pwa.js` 安装引导、自绘印章式「诗」字图标（多尺寸含 maskable）；Android/Chrome 一键安装，iOS 引导「分享 → 添加到主屏幕」；`index.html` 补 iOS 全屏元信息。
- `0.10.1`：诗词用字规范化，接口契约不变——新增 `web/variants.js`，在展示层（简繁转换之前）按异体字与通行本异文规范化文本（如「邨→村」「帬→裙」「附书致→附书至」），不改数据库文本与检索。
- `0.2.0`：首版接口契约，覆盖检索、建树、接力、手账、主题、日榜。
- `0.5.0`：只读补齐——`GET /verses/{id}`、`GET /poems/{id}`、`POST /trees/suggestions`、`GET /me/trees`（游标分页）。
- `0.6.0`：主题与日榜——新增 `theme` / `theme_tree` / `daily_rank` 表（启动自动建表）、离线结算脚本 `scripts/settle_daily.py`、`GET /themes`、`GET /themes/{id}`、`GET /rank/daily`；`health.settled_date` 返回最近结算日。
- `0.10.0`：诗词库扩容与安全备份，接口契约不变——新增统一导入引擎（CSV/JSON 自定义源 + 内置 Werneror 源，内容指纹去重）、安全备份脚本，诗词库先扩至 10.7 万首（含毛泽东等近现代名篇），v0.19.0 再全量扩至 93.2 万首。数据源与导入见 `docs/POETRY_SOURCES.md`。
- `0.9.0`：纯前端信息架构调整，接口契约不变——灵感页融合手账（分段切换）、诗库页合一起节点（检索/想法推荐共用结果卡）、底栏精简为三项并移除 FAB。
