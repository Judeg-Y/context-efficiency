#!/usr/bin/env bash
# 容器每次会话会把 /workspace 重置成主仓骨架（main 分支）。
# 新会话第一件事：bash restore.sh
# 恢复完成后的工作分支是 jc8（唯一正式分支）。每次改完务必 commit + push 到 jc8，
# 否则下个会话就再也找不到了。
set -e
cd "$(dirname "$0")"
git fetch -q origin refs/heads/jc8:refs/remotes/origin/jc8
git checkout -q -B jc8 origin/jc8
echo "已恢复到 jc8 @ $(git rev-parse --short jc8)"
echo "  $(ls ledger/predictions 2>/dev/null | wc -l | tr -d ' ') 份冻结预测 / $(ls ledger/settlements 2>/dev/null | wc -l | tr -d ' ') 份结算 / $(ls model 2>/dev/null | wc -l | tr -d ' ') 个模型文件"
