#!/usr/bin/env bash
# 会话恢复入口：每个新会话第一件事执行  bash restore.sh
#
# 背景（已查明）：每次新会话启动，平台都会把 /workspace 重新 git clone 成
# origin/main（并新建会话分支 trae/agent-XXXX）。容器文件系统是新建的，
# 本地磁盘（含 /data/user）不保证跨会话保留，唯一可靠持久化是 GitHub。
#
# 现在完整项目就在 main，所以 clone 下来即可直接开始用。本脚本负责：
#   1) 设好提交身份（~/.gitconfig 每次重置后没有 user.name/email）
#   2) 切到 main 并与 origin/main 同步（本地未提交改动先提交，不丢）
#   3) git 不可用时从本地镜像 /data/user/work/jc8 兜底恢复
#   4) 启动后台自动保存守护 autosave.sh（改动自动 commit+push+本地镜像）
set -u
cd "$(dirname "$0")"
WS=$(pwd)
MIRROR=/data/user/work/jc8

if [ -d .git ]; then
  git config user.name  "Judeg-Y" >/dev/null 2>&1
  git config user.email "Judeg-Y@users.noreply.github.com" >/dev/null 2>&1

  # 本地未提交改动先保存，避免切分支/同步时丢失
  if [ -n "$(git status --porcelain)" ]; then
    git add -A
    git commit -q -m "restore: 会话启动保存未提交改动 $(date '+%F %T')" || true
  fi

  if git fetch -q origin 2>/dev/null; then
    git checkout -q main 2>/dev/null || git checkout -q -B main origin/main
    if ! git merge -q --ff-only origin/main 2>/dev/null; then
      git rebase -q origin/main 2>/dev/null || git rebase --abort 2>/dev/null || true
    fi
    git push -q origin HEAD:refs/heads/main HEAD:refs/heads/jc8 2>/dev/null || true
  else
    echo "[restore] git 远端不可用，尝试本地镜像兜底"
    if [ -f "$MIRROR/jc.py" ] && [ ! -f "$WS/jc.py" ]; then
      cp -a "$MIRROR"/. "$WS"/ 2>/dev/null || true
    fi
  fi
else
  echo "[restore] 不是 git 仓库，从本地镜像恢复"
  if [ -f "$MIRROR/jc.py" ]; then
    cp -a "$MIRROR"/. "$WS"/ 2>/dev/null || true
  fi
fi

# 写入本地镜像（平台 fs-server 允许路径之一，作额外兜底）
mkdir -p /data/user/work 2>/dev/null || true
if [ -d /data/user/work ]; then
  mkdir -p "$MIRROR" 2>/dev/null || true
  rsync -a --delete --exclude .git "$WS/" "$MIRROR/" 2>/dev/null || true
fi

# 启动后台自动保存（用 pid 文件避免重复启动）
if [ -f /tmp/autosave.pid ] && kill -0 "$(cat /tmp/autosave.pid)" 2>/dev/null; then
  :
else
  setsid nohup bash "$WS/autosave.sh" >>/var/log/autosave.log 2>&1 &
  sleep 0.3
fi

echo "已就绪：main @ $(git -C "$WS" rev-parse --short HEAD 2>/dev/null || echo '?')"
echo "  $(ls "$WS/ledger/predictions" 2>/dev/null | wc -l | tr -d ' ') 份冻结预测 / $(ls "$WS/ledger/settlements" 2>/dev/null | wc -l | tr -d ' ') 份结算 / $(ls "$WS/model" 2>/dev/null | wc -l | tr -d ' ') 个模型文件"
echo "  自动保存守护：$(cat /tmp/autosave.pid 2>/dev/null || echo '未启动')"
