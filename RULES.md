# 项目协作规则（ShiCi / 诗词互联）

> 本文件是云端开发的运行规则。每个新会话开始，先读 `RULES.md` 和 `HANDOFF.md`。

## 0. 唯一事实源

- GitHub 仓库 `skea-liao/ShiCi` 是**唯一事实源**。
- 聊天记录不是项目档案。任何结论、决策、接口约定，必须落到仓库文件。
- 本地 `/workspace` 只是工作副本，可能随会话重置；以仓库和标签为准。

## 1. 每次变动都要推送

- 任何有意义的改动（代码、脚本、文档、配置）完成后立即提交并推送：

```bash
git add -A
git commit -m "<type>: <说明>"
git push origin main
```

- 不允许把未推送的改动留到会话结束。
- 小改动发版统一走 `bash scripts/ship.sh "<type>: 说明>"`（自动同步 VERSION / 资源戳 / 更新日志 / API.md / HANDOFF、跑全量测试、提交推送、增量同步云端、重启并核验），从改代码到上线控制在 1 分钟内；自动同步脚本只作兜底，提交信息必须写清楚，不能只依赖 `auto-sync`。
- 提交信息前缀：`feat` / `fix` / `docs` / `chore` / `refactor` / `data` / `test`。
- 推送失败必须当场解决并重试，不能静默跳过。

## 2. 版本与回溯

- 仓库根目录 `VERSION` 记录当前版本，语义化版本 `MAJOR.MINOR.PATCH`。
- 每完成一个里程碑：更新 `VERSION` → 提交 → 打注解标签 → 推送标签：

```bash
git tag -a v0.1.0 -m "数据层完成"
git push origin v0.1.0
```

- 版本规则：破坏性改动升 `MAJOR`；新增能力升 `MINOR`；修复升 `PATCH`。
- 回溯方式：`git log --oneline`、`git tag`、`git show v0.1.0`。

## 3. 会话边界（何时开新会话）

出现以下任一情况，开新会话：

- 助手提示上下文占用过高，或开始重复提问、遗忘已定规则；
- 完成一个里程碑并已打标签；
- 切换到不相关的新任务；
- 连续多次试错没有进展。

**每个里程碑结束时，助手必须主动提醒：可以开新会话了，先更新 `HANDOFF.md`。**

**提醒开新会话时，必须直接给出一条可复制粘贴的「新会话开场指令」**，不得只说「可以开新会话了」。指令须包含：

- 要读的文件与顺序（`RULES.md` → `HANDOFF.md` → `docs/PRD.md` → 相关契约/脚本）；
- 当前版本与数据状态（是否需要重建 `data/poetry.db`）；
- 本次任务与边界（做什么、不做什么）；
- 验收标准（可执行的验证命令或预期结果）；
- 收尾要求（更新文档、提交推送、升版本、打标签）。

## 4. 会话交接流程

结束前（助手执行）：

1. 更新 `HANDOFF.md`：当前状态、下一步、已知问题、重建命令。
2. 如到里程碑，更新 `VERSION` 并提交。
3. 全部推送，确认 `git status` 干净。
4. 打标签并推送标签。

开始时（助手执行）：

1. 读 `RULES.md`、`HANDOFF.md`、`docs/PRD.md`。
2. 检查 `git remote -v`、当前分支、最近提交。
3. 检查 `data/poetry.db` 是否存在；不存在则按 `HANDOFF.md` 重建。
4. 用一句话复述当前目标和下一步，再开始动手。

## 5. 数据规则

- `data/`、`*.db` 不进仓库。
- 诗词数据源缓存在 `~/.cache/shici/chinese-poetry`，仓库只保留导入脚本。
- 重建数据库：

```bash
pip install -r requirements.txt
python3 scripts/import_poetry.py \
  --source ~/.cache/shici/chinese-poetry \
  --out data/poetry.db --sets tang,ci
```

- 新会话若没有缓存，导入脚本会自动做稀疏克隆，需要网络。

## 6. 安全

- 不把 token、密码、私钥写入仓库或提交信息。
- GitHub 认证用 `gh auth login` 或平台授权，不使用明文 PAT。
- 为避免每次会话重复授权，`gh` 凭证持久化在
  `$TRAE_USER_DATA_DIR/.config/shici/gh`（仓库外，权限 700）。
  新会话或重置工作副本后执行 `scripts/setup_git_auth.sh` 恢复推送，
  不需要重新授权；凭证被撤销时脚本会提示重新执行一次 `gh auth login`。
- `.env*`、`*.pem` 已在 `.gitignore` 中排除。

## 7. 完成定义（DoD）

一项工作算完成，必须同时满足：

- 代码/文档已落地；
- 已提交并推送；
- 相关文档（`docs/PRD.md`、`HANDOFF.md`）同步更新；
- 有可复现的验证命令或结果。

## 8. 对话回复约定

- 回复用户时**不显示**「闸门快照」或 D1–D12 逐项审计清单，直接给结论、改动与验证结果。
