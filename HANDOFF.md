# 交接说明（HANDOFF）

> 新会话请先读 `RULES.md`，再读本文件，最后读 `docs/PRD.md`。

## 当前阶段

接口契约完成，准备实现最小可运行后端。当前版本：`0.2.0`。

## 仓库

- https://github.com/skea-liao/ShiCi （private，主分支 `main`）
- 本地工作目录：`/workspace`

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
5. 依赖：`requirements.txt`
6. 接口设计：`docs/API.md`
   - REST `/api/v1`，18 个端点：检索、建树推荐、建树、树页、接力、删除/折叠、手账、主题、日榜、健康检查
   - 可见祖先链由服务端实时计算，删除/折叠只改状态、不改 `parent_id`
   - 私密树暂定不接受新的外部接力（`can_reply=false`）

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

python3 scripts/poetry_search.py "床前明月光" --limit 3
```

如果 `~/.cache/shici/chinese-poetry` 不存在，导入脚本会自动稀疏克隆，需网络。

## 已知问题 / 待改进

- 异文匹配目前只支持**一字之差**；两字以上差异需要编辑距离或 n-gram。
- 知名度 `fame` 对超短标题（如「松」「兰」）有虚高，可做分位归一化或长度惩罚。
- 尚未实现：API 服务、前端、鉴权；接口契约见 `docs/API.md`。
- `docs/API.md` §8 有 5 项待定（私密树接力、participants 口径、折叠通知、频控、真实认证）。

## 下一步（按顺序）

1. 最小可运行后端（SQLite 起步）：按 `docs/API.md` 落表结构 + 实现 `/health`、`/verses/search`、`/trees`、`/trees/{id}`。
2. 可见祖先链与权限规则实现（`docs/API.md` §3），补单元测试。
3. 页面原型与手机端交互。
4. 主题聚类与日榜离线结算脚本。

## 关键决策（详见 PRD）

- 一人多棵树，手账是聚合视图；默认公开，可转私密。
- 根 = 诗，公开、不可变、不可删；隐藏只影响展示，后代上浮回诗根。
- 必须挂诗：新树推荐 3 条候选，回复默认继承父节点锚点。
- 树主可折叠他人节点但不可删除；作者可删除自己的节点。
- 日榜热度 = 回复数 × 0.6 + 独立作者数 × 0.4；空树不进榜。
