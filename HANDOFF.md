# 交接说明（HANDOFF）

> 新会话请先读 `RULES.md`，再读本文件，最后读 `docs/PRD.md`。

## 当前阶段

写路径闭环与只读补齐完成（里程碑 v0.5.0）。当前版本：`0.5.0`。

## 仓库

- https://github.com/skea-liao/ShiCi （private，主分支 `main`）
- 本地工作目录：`/workspace`
- GitHub 授权：凭证持久化在 `$TRAE_USER_DATA_DIR/.config/shici/gh`（仓库外，权限 700），跨会话复用。新会话或重置工作副本后执行 `bash scripts/setup_git_auth.sh` 即可恢复推送，无需重新授权；若凭证被撤销，脚本会提示执行一次 `gh auth login --web`。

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


## 关键路径

- `docs/API.md`：HTTP 接口唯一契约，后端实现以此为准
- `data/poetry.db`：本地数据库，已 gitignore，需要重建
- `~/.cache/shici/chinese-poetry`：数据源缓存（稀疏克隆）

## 新会话恢复步骤

```bash
cd /workspace
git status && git remote -v
bash scripts/setup_git_auth.sh   # 复用持久化凭证，无需重新授权

pip install -r requirements.txt

python3 scripts/import_poetry.py \
  --source ~/.cache/shici/chinese-poetry \
  --out data/poetry.db --sets tang,ci

pytest -q

DEV_AUTH=1 python3 -m uvicorn server.main:app --port 8000
curl http://127.0.0.1:8000/api/v1/health
```

如果 `~/.cache/shici/chinese-poetry` 不存在，导入脚本会自动稀疏克隆，需网络。

## 已知问题 / 待改进

- 已实现：health、诗句检索、单句/单首详情、开发态登录、建树、推荐、树页、接力、删除、折叠/展开、可见性切换、手账分页；尚缺主题、日榜、页面原型。
- 推荐关键词提取目前是中文片段 + 二字组合匹配，未做分词/语义模型；无命中时按 `fame` 兜底。
- `Idempotency-Key` 目前只用于节点创建；其他写接口未做通用幂等。
- `view=public` 为严格公共视角：隐藏节点与私密树中树主的节点对所有人（含作者）都不展示；作者自视口径见 `docs/API.md` §3.1，待后续补 `view=author` 或等价方案。
- `health.settled_date` 固定为 `null`，等日榜结算实现后填充。

- 异文匹配目前只支持**一字之差**；两字以上差异需要编辑距离或 n-gram。
- 知名度 `fame` 对超短标题（如「松」「兰」）有虚高，可做分位归一化或长度惩罚。
- `docs/API.md` §8 有 5 项待定（私密树接力、participants 口径、折叠通知、频控、真实认证）。

## 下一步（按顺序）

1. 页面原型与手机端交互（树页公共/树主视图、接力、手账）。
2. 主题聚类与日榜离线结算脚本（`theme` / `theme_tree` / `daily_rank` 建表）。


## 关键决策（详见 PRD）

- 一人多棵树，手账是聚合视图；默认公开，可转私密。
- 根 = 诗，公开、不可变、不可删；隐藏只影响展示，后代上浮回诗根。
- 必须挂诗：新树推荐 3 条候选，回复默认继承父节点锚点。
- 树主可折叠他人节点但不可删除；作者可删除自己的节点。
- 日榜热度 = 回复数 × 0.6 + 独立作者数 × 0.4；空树不进榜。
