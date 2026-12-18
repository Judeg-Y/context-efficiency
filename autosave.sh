#!/usr/bin/env bash
# 后台自动保存守护：
#   - 每 15 秒检查 /workspace 是否有未提交改动；文件稳定后自动 commit + push 到 main/jc8
#   - 工作区被平台重置成空骨架时，自动从本地镜像 /data/user/work/jc8 恢复
#   - 持续把工作区镜像到 /data/user/work/jc8（不依赖 git 的本地副本）
set -u
WS=/workspace
MIRROR=/data/user/work/jc8
LOG=/var/log/autosave.log
echo $$ > /tmp/autosave.pid

while true; do
  sleep 15
  [ -d "$WS/.git" ] || continue
  # 正在执行 git 操作时跳过，避免 index.lock 冲突
  [ -e "$WS/.git/index.lock" ] && continue

  git -C "$WS" config user.name  "Judeg-Y" >/dev/null 2>&1
  git -C "$WS" config user.email "Judeg-Y@users.noreply.github.com" >/dev/null 2>&1

  # 工作区被重置/清空时，从本地镜像兜底恢复
  if [ ! -f "$WS/jc.py" ] && [ -f "$MIRROR/jc.py" ]; then
    echo "$(date '+%F %T') 检测到工作区缺文件，从本地镜像恢复" >> "$LOG"
    cp -a "$MIRROR"/. "$WS"/ 2>/dev/null || true
  fi

  # 有改动时：等 2 秒确认文件稳定（避免保存写入中的半成品）再提交
  if [ -n "$(git -C "$WS" status --porcelain 2>/dev/null)" ]; then
    S1=$(git -C "$WS" status --porcelain 2>/dev/null | md5sum)
    sleep 2
    S2=$(git -C "$WS" status --porcelain 2>/dev/null | md5sum)
    if [ "$S1" = "$S2" ]; then
      git -C "$WS" add -A 2>/dev/null
      if ! git -C "$WS" diff --cached --quiet 2>/dev/null; then
        git -C "$WS" commit -q -m "autosave: $(date '+%F %T')" 2>/dev/null
        if ! git -C "$WS" push -q origin HEAD:refs/heads/main HEAD:refs/heads/jc8 2>/dev/null; then
          git -C "$WS" fetch -q origin 2>/dev/null
          git -C "$WS" rebase -q origin/main >/dev/null 2>&1 || git -C "$WS" rebase --abort >/dev/null 2>&1
          git -C "$WS" push -q origin HEAD:refs/heads/main HEAD:refs/heads/jc8 2>/dev/null \
            || echo "$(date '+%F %T') push 失败" >> "$LOG"
        fi
      fi
    fi
  fi

  # 本地镜像（/data/user/work 是 fs-server 允许路径；容器重建可能清空，仅作兜底）
  mkdir -p "$MIRROR" 2>/dev/null || true
  rsync -a --delete --exclude .git "$WS/" "$MIRROR/" 2>/dev/null || true
done
