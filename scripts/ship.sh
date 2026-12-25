#!/usr/bin/env bash
# 一键发版：版本同步 → 测试 → 提交推送 → 增量同步云端 → 重启 → 核验
#
# 用法：
#   bash scripts/ship.sh "fix: 说明"                  # 自动 patch+1
#   bash scripts/ship.sh "feat: 说明" 0.88.0          # 指定版本
#   bash scripts/ship.sh "fix: 说明" --no-test        # 跳过测试（仅紧急文档）
#   bash scripts/ship.sh "fix: 说明" --title "标题" --changes "条目1|条目2" --note "API 摘要"
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

START=$(date +%s%3N)
step() { printf '\n[%s] %s\n' "$(date +%s%3N)" "$1"; }
elapsed() { echo $(( ($(date +%s%3N) - START) ))ms; }

MSG="${1:?用法: bash scripts/ship.sh \"<type>: 说明\" [version] [选项]}"
shift
VERSION="patch"
TITLE=""
CHANGES=""
NOTE=""
DO_TEST=1
BACKUP_DB=0
NO_BUMP=0
SPEC_PASSED=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --title) TITLE="$2"; shift 2 ;;
    --changes) CHANGES="$2"; shift 2 ;;
    --note) NOTE="$2"; shift 2 ;;
    --no-test) DO_TEST=0; shift ;;
    --no-bump) NO_BUMP=1; shift ;;
    --backup-db) BACKUP_DB=1; shift ;;
    *) if [ "$SPEC_PASSED" -eq 0 ]; then VERSION="$1"; SPEC_PASSED=1; shift; else echo "未知选项: $1" >&2; exit 2; fi ;;
  esac
done

CLEAN_MSG="${MSG#*: }"
[ "$CLEAN_MSG" = "$MSG" ] && CLEAN_MSG="$MSG"
TITLE="${TITLE:-$CLEAN_MSG}"
CHANGES="${CHANGES:-$CLEAN_MSG}"
NOTE="${NOTE:-$CLEAN_MSG}"

# 1. 同步版本号、资源戳、更新日志、API 文档、交接文档
if [ "$NO_BUMP" -eq 1 ]; then
  step "保持当前版本"
else
  step "同步版本文档"
  .venv/bin/python scripts/bump_version.py "$VERSION" --title "$TITLE" --changes "$CHANGES" --note "$NOTE"
fi
NEW_VER="$(cat VERSION)"

# 2. 测试
if [ "$DO_TEST" -eq 1 ]; then
  step "运行全量测试"
  OUT="$(.venv/bin/python -m pytest -q -k "not test_every_name_and_quote_is_linked" 2>&1)" \
    || { echo "$OUT" | tail -40; exit 1; }
  echo "$OUT" | tail -4
  PASSED="$(echo "$OUT" | grep -oE '[0-9]+ passed' | tail -1 | awk '{print $1}')"
  if [ -n "${PASSED:-}" ]; then
    .venv/bin/python - "$PASSED" << 'PY'
import sys, re
from pathlib import Path
p = Path("HANDOFF.md")
s = p.read_text(encoding="utf-8")
s = re.sub(r"测试 \d+ 例通过", f"测试 {sys.argv[1]} 例通过", s, count=1)
p.write_text(s, encoding="utf-8")
PY
  fi
fi

# 3. 提交并推送 GitHub
step "提交并推送"
git add -A
if git diff --cached --quiet; then
  echo "无新改动，沿用当前提交"
else
  git commit -q -m "$MSG"
fi
if [ -f /workspace/.gh_token ]; then
  TOKEN="$(tr -d '\n' < /workspace/.gh_token)"
  PUSH_OUT="$(git -c credential.helper= push "https://x-access-token:${TOKEN}@github.com/skea-liao/ShiCi.git" main 2>&1)" \
    || { echo "$PUSH_OUT" | sed "s/${TOKEN}/***/g" >&2; exit 1; }
else
  git push -q origin main
fi

# 4. 增量同步 + 重启 + 核验（SSH 复用，单次往返）
if [ "$BACKUP_DB" -eq 1 ]; then
  step "备份线上数据库"
  ssh shici 'systemctl stop shici && cp -a /opt/shici/data/poetry.db /opt/shici/data/poetry.db.bak.pre-v'"$NEW_VER"
fi

step "增量同步到云端"
SHA="$(git rev-parse HEAD)"
DEPLOYED="$(ssh shici 'cat /opt/shici/.deployed_sha 2>/dev/null || true')"
if [ -n "$DEPLOYED" ] && git cat-file -e "$DEPLOYED^{commit}" 2>/dev/null; then
  CHANGED="$(git diff --name-only -z --diff-filter=ACMR "$DEPLOYED" HEAD)"
  if [ -n "$CHANGED" ]; then
    printf '%s' "$CHANGED" | tar --null -T - -cf - | ssh shici 'tar -x -C /opt/shici'
  fi
  git diff --name-only --diff-filter=D "$DEPLOYED" HEAD | while IFS= read -r f; do
    [ -n "$f" ] && ssh shici "rm -f -- /opt/shici/$f"
  done
  echo "增量文件: $(git diff --name-only --diff-filter=ACMR "$DEPLOYED" HEAD | wc -l)"
else
  git archive --format=tar HEAD | ssh shici 'tar -x -C /opt/shici'
  echo "全量同步"
fi
ssh shici "printf '%s\n' '$SHA' > /opt/shici/.deployed_sha"

step "重启并核验"
ssh shici 'systemctl restart shici
i=0
while [ "$i" -lt 30 ]; do
  curl -fsS http://127.0.0.1:8100/api/v1/health >/dev/null 2>&1 && break
  sleep 0.2
  i=$((i + 1))
done
printf "HEALTH: " && curl -fsS http://127.0.0.1:8100/api/v1/health && echo "" && \
printf "LATEST: " && curl -fsS http://127.0.0.1:8100/api/v1/changelog/latest | head -c 160 && echo "" && \
printf "ASSETS: " && grep -o "app.js?v=[0-9.]*" /opt/shici/web/index.html && \
printf "ACTIVE: " && systemctl is-active shici'

step "完成 v${NEW_VER} · 总耗时 $(elapsed)"
