#!/usr/bin/env bash
# 容器每次会话会重置 /workspace。先跑这个恢复全部工作。
# 用法：bash restore.sh [分支名]
set -e
cd "$(dirname "$0")"
BR="${1:-Cx1Sf8}"
git fetch -q origin "refs/heads/trae/agent-$BR:refs/remotes/origin/trae/agent-$BR" 2>/dev/null || true
git checkout "origin/trae/agent-$BR" -- audit model ledger records jc.py backtest 2>/dev/null || true

python3 - <<'PY'
import ast, pathlib
p = pathlib.Path("jc.py")
if p.exists():
    s = p.read_text(encoding="utf-8")
    anchor = '    "埃因FC": ["fc eindhoven", "eindhoven"], "福伦丹": ["fc volendam", "volendam"],'
    if anchor not in s:
        s = s.replace('"埃因霍温": ["psv"],',
                      '"埃因霍温": ["psv"],\n    "埃因FC": ["fc eindhoven", "eindhoven"], '
                      '"福伦丹": ["fc volendam", "volendam"],')
    add = ('    "町田泽维": ["machida zelvia", "machida"], '
           '"马姆洛迪": ["mamelodi sundowns", "sundowns"],\n'
           '    "维迪斯": ["vitesse"],')
    if anchor in s and '"町田泽维"' not in s:
        s = s.replace(anchor, anchor + "\n" + add)
    ast.parse(s); p.write_text(s, encoding="utf-8")
    print("jc.py 就绪（别名已补，语法通过）")
PY
echo "恢复完成：$(ls audit/fd_cache 2>/dev/null | wc -l | tr -d ' ') 个赔率缓存 / $(ls model 2>/dev/null | wc -l | tr -d ' ') 个模型文件"
