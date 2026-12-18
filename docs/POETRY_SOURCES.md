# 诗词数据源清单与导入指南

ShiCi 的诗词库是本地 SQLite 文件 `data/poetry.db`（**不随仓库走**），由「底座库 + 增量导入」组成。本文说明有哪些源、怎么导入、怎么自己加诗。

## 一、统一导入格式

所有来源最终都整理成下面 4 个字段，用 `scripts/import_poems.py` 导入：

| 字段 | CSV 列名 | JSON key | 说明 |
|---|---|---|---|
| 题目 | `题目` | `title` | 必填其一（题目或内容） |
| 朝代 | `朝代` | `dynasty` | 可省略，缺省用 `--dynasty` 指定 |
| 作者 | `作者` | `author` | 可空 |
| 内容 | `内容` | `content` | 正文，整首写成一行即可，脚本按中文标点自动切句 |

CSV 示例（`my_poems.csv`）：

```csv
题目,朝代,作者,内容
沁园春·雪,近现代,毛泽东,"北国风光，千里冰封，万里雪飘。望长城内外，惟余莽莽。"
七律·长征,近现代,毛泽东,"红军不怕远征难，万水千山只等闲。五岭逶迤腾细浪，乌蒙磅礴走泥丸。"
```

导入命令：

```bash
.venv/bin/python scripts/import_poems.py --file my_poems.csv --out data/poetry.db
```

> 繁体内容无需手动转：脚本用 OpenCC `t2s` 自动生成简体检索字段。

## 二、内置源（脚本自动拉取，推荐）

### 1. Werneror/Poetry — 主力补充源

- 地址：https://github.com/Werneror/poetry
- 体量：853,385 首 / 29,377 作者，先秦 → 当代全朝代
- 简体原文，MIT 许可，按朝代 CSV（题目/朝代/作者/内容）
- **含近现代 28,419 首、当代 28,219 首，毛泽东 90+ 首**（《沁园春·长沙》等）
- 自动拉取到 `~/.cache/shici/werneror-poetry`，首次需联网
- **当前库已全量导入本源**（v0.19.0）：93.2 万首 / 近 1000 万句，覆盖先秦→当代，库文件约 4GB。追加新诗仍用同一命令，`INSERT OR IGNORE` 只会补入新句，不碰已有数据。

```bash
# 全量导入（含全部朝代）
.venv/bin/python scripts/import_poems.py --builtin werneror --out data/poetry.db

# 只导入近现代 + 当代（体量小、见效快）
.venv/bin/python scripts/import_poems.py --builtin werneror --only 近现代,当代 --out data/poetry.db
```

### 2. chinese-poetry — 古典底座（原始导入脚本）

- 地址：https://github.com/chinese-poetry/chinese-poetry
- 原名 `scripts/import_poetry.py`，导入唐 + 宋词，字段更全（词牌、段落、平仄、名句 rank）
- 原文繁体，导入时转简体；作为古典底座保留

```bash
.venv/bin/python scripts/import_poetry.py --out data/poetry.db --sets tang,ci
```

### 3. snowtraces/poetry-source — 备选补充源

- 地址：https://github.com/snowtraces/poetry-source
- 53 万条、跨朝代、MIT，另提供免费只读 API（`poetry-api.snowtraces.com`）
- 当前未接入自动导入；需要时可按第一节的 CSV 格式整理后导入。**API 可达性请自行验证**（撰写本文时未能连通）

## 三、怎么找"源"——给你的实操建议

你问"自定义导入去哪找源文件"，按优先级：

1. **GitHub 现成数据集（首选）**：稳定、结构化、可复现、许可清晰。搜 `诗词 dataset`、`古诗词 csv`、`poetry chinese github`，优先选 MIT/Apache、有明确字段说明的库。拿到 CSV/JSON 后按第一节格式整理即可。
2. **手动录入（零散诗词）**：想加某几位作者或某几首名篇，直接按 CSV 格式手写几行最省事，我也可以帮你做一个网页录入入口。
3. **网站抓取（最后手段）**：古诗文网等站点可用，但常有反爬、格式混乱、版权限制，且页面改版就失效。**不推荐作为常规手段**；偶尔补几首可以手动复制。

> 原则：**来源不限，格式统一**。只要能整理成那 4 列，任何来源都能导入。

## 四、去重与安全性（为什么不会冲突/重复）

- `verse_id = SHA1(朝代|作者|标题|句序|内容)`，由 `scripts/import_poetry.py` 的 `stable_id` 生成。同一句诗无论来自哪个源，id 都相同。
- 导入用 `INSERT OR IGNORE`：已存在的 id 自动跳过，只追加新句。
- **已建树的 anchor 引用的是 verse_id，因为 id 算法不变，老数据引用永不失效。**
- 导入前建议先备份：`python3 scripts/backup_db.py`。

## 五、备份与恢复

```bash
# 备份（在线一致性快照，含账号/树/节点）
.venv/bin/python scripts/backup_db.py --keep 10

# 从某份备份恢复（先停应用）
cp data/backups/poetry-YYYYMMDD-HHMMSS.db data/poetry.db
```

配合 cron 实现自动备份（每天 03:00，保留 30 份）：

```cron
0 3 * * * cd /path/to/ShiCi && .venv/bin/python scripts/backup_db.py --keep 30
```
