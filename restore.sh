#!/usr/bin/env bash
# 容器每次会话会把 /workspace 重置成这个骨架（main）。
# 新会话第一件事：bash restore.sh
# 它会把工作切换到正式分支 jc8（完整项目：jc.py / model / ledger / audit / backtest / records）。
set -e
cd "$(dirname "$0")"
git fetch -q origin refs/heads/jc8:refs/remotes/origin/jc8
git checkout -q -B jc8 origin/jc8
echo "已恢复到 jc8 @ $(git rev-parse --short jc8)"
