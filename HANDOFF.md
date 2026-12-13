# 交接说明（HANDOFF）

> 新会话请先读 `RULES.md`，再读本文件，最后读 `docs/PRD.md`。

## 当前阶段

写路径闭环完成（里程碑 v0.4.0）。当前版本：`0.4.0`。

## 仓库

- https://github.com/skea-liao/ShiCi （private，主分支 `main`）
- 本地工作目录：`/workspace`
- GitHub 授权：已执行 `gh auth setup-git`，git 推送自动复用 `gh` 凭证（存于 `~/.config/gh/hosts.yml`），无需每次授权；若运行环境重置导致 `gh auth status` 未登录，重新执行一次 `gh auth login --web` 即可。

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


## 关键路径

- `docs/API.md`：HTTP 接口唯一契约，后端实现以此为准
- `data/poetry.db`：本地数据库，已 gitignore，需要重建
- `~/.cache/shici/chinese-poetry`：数据源缓存（稀疏克隆）

## 新会话恢复步骤

```bash
cd /workspace
git status && git remote -v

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

- 已实现：health、诗句检索、开发态登录、建树、树页、接力、删除、折叠/展开、可见性切换；尚缺 `GET /verses/{id}`、`GET /poems/{id}`、`POST /trees/suggestions`、`GET /me/trees`、主题、日榜。
- `Idempotency-Key` 目前只用于节点创建；其他写接口未做通用幂等。
- `view=public` 为严格公共视角：隐藏节点与私密树中树主的节点对所有人（含作者）都不展示；作者自视口径见 `docs/API.md` §3.1，待后续补 `view=author` 或等价方案。
- `health.settled_date` 固定为 `null`，等日榜结算实现后填充。

- 异文匹配目前只支持**一字之差**；两字以上差异需要编辑距离或 n-gram。
- 知名度 `fame` 对超短标题（如「松」「兰」）有虚高，可做分位归一化或长度惩罚。
- `docs/API.md` §8 有 5 项待定（私密树接力、participants 口径、折叠通知、频控、真实认证）。

## 下一步（按顺序）

1. 只读补齐：`GET /verses/{id}`、`GET /poems/{id}`、`POST /trees/suggestions`、`GET /me/trees`，以及游标分页。
2. 页面原型与手机端交互（树页公共/树主视图、接力、手账）。
3. 主题聚类与日榜离线结算脚本（`theme` / `theme_tree` / `daily_rank` 建表）。


## 关键决策（详见 PRD）

- 一人多棵树，手账是聚合视图；默认公开，可转私密。
- 根 = 诗，公开、不可变、不可删；隐藏只影响展示，后代上浮回诗根。
- 必须挂诗：新树推荐 3 条候选，回复默认继承父节点锚点。
- 树主可折叠他人节点但不可删除；作者可删除自己的节点。
- 日榜热度 = 回复数 × 0.6 + 独立作者数 × 0.4；空树不进榜。
