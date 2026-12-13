#!/usr/bin/env bash
# 启用跨会话复用的 GitHub 凭证。
#
# 凭证保存在 $TRAE_USER_DATA_DIR/.config/shici/gh（仓库外，权限 700），
# 因此换会话、重开工作副本后只需运行本脚本，无需重新授权。
# 首次使用（凭证不存在）时按提示执行一次 gh auth login 即可。
set -euo pipefail

DATA_DIR="${TRAE_USER_DATA_DIR:-/data/user}"
CRED_DIR="$DATA_DIR/.config/shici/gh"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$REPO_ROOT"

if [ ! -f "$CRED_DIR/hosts.yml" ]; then
    mkdir -p "$CRED_DIR"
    chmod 700 "$CRED_DIR"
    echo "未找到持久化凭证，请执行一次授权："
    echo "  GH_CONFIG_DIR=$CRED_DIR gh auth login --hostname github.com --git-protocol https --web"
    exit 1
fi

chmod 700 "$CRED_DIR"
chmod 600 "$CRED_DIR/hosts.yml" 2>/dev/null || true

if ! GH_CONFIG_DIR="$CRED_DIR" gh auth status >/dev/null 2>&1; then
    echo "持久化凭证已失效，请重新授权一次："
    echo "  GH_CONFIG_DIR=$CRED_DIR gh auth login --hostname github.com --git-protocol https --web"
    exit 1
fi

# 只写入当前仓库的本地配置，不依赖会随容器重置的 ~/.gitconfig。
git config --local credential.helper \
    "!GH_CONFIG_DIR=$CRED_DIR gh auth git-credential"

echo "已启用持久化 GitHub 凭证：$CRED_DIR"
