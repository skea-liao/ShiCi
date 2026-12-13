#!/usr/bin/env bash
# 监听工作区改动，静默 DEBOUNCE 秒后自动 commit + push 到 GitHub。
# 用法: DEBOUNCE=30 nohup bash scripts/git-autosync.sh >/tmp/git-autosync.out 2>&1 &
set -u

REPO_DIR="${REPO_DIR:-/workspace}"
DEBOUNCE="${DEBOUNCE:-30}"
EXCLUDE='(\.git/|node_modules/|\.venv/|venv/|__pycache__/|\.uploads/|dist/|build/|data/)'
LOG="${LOG:-/tmp/git-autosync.log}"

log() { printf '[%s] %s\n' "$(date '+%F %T')" "$*" | tee -a "$LOG"; }

sync_once() {
  cd "$REPO_DIR" || return 0

  git add -A
  if ! git diff --cached --quiet; then
    git commit -q -m "auto-sync: $(date '+%F %T')" && log "committed local changes"
  fi

  # 无论本次是否有新提交，只要领先远程就尝试推送（失败则下次重试）
  if git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
    ahead=$(git rev-list --count '@{u}..HEAD')
  else
    ahead=1
  fi
  if [ "${ahead:-0}" -gt 0 ]; then
    if git push -q origin HEAD 2>>"$LOG"; then
      log "pushed to origin"
    else
      log "push failed, will retry on next change"
    fi
  fi
}

log "watching $REPO_DIR (debounce ${DEBOUNCE}s)"
dirty=0
while true; do
  # 有事件则标记 dirty 并继续；静默 DEBOUNCE 秒（超时退出码非 0）则触发同步
  if inotifywait -qq -r -t "$DEBOUNCE" \
      -e modify,create,delete,move,attrib \
      --exclude "$EXCLUDE" "$REPO_DIR" >/dev/null 2>&1; then
    dirty=1
  else
    if [ "$dirty" -eq 1 ]; then
      dirty=0
      sync_once
    fi
  fi
done
