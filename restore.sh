#!/usr/bin/env bash
# 恢复 jc.py / backtest / records，并补齐本地新增的队名别名
# 用法：bash restore.sh
set -e
cd "$(dirname "$0")"

for b in wggMg0 Mehqml oDMFAr; do
  git fetch -q origin "refs/heads/trae/agent-$b:refs/remotes/origin/trae/agent-$b" 2>/dev/null || true
done

git checkout origin/trae/agent-wggMg0 -- jc.py backtest 2>/dev/null || true
git checkout origin/trae/agent-Mehqml -- records 2>/dev/null || true

python3 - <<'PY'
import ast, pathlib
p = pathlib.Path("jc.py")
if not p.exists():
    raise SystemExit("jc.py 恢复失败")
s = p.read_text(encoding="utf-8")

# 本地新增别名（未提交到任何分支，需每次补回）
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

ast.parse(s)
p.write_text(s, encoding="utf-8")
print("jc.py 就绪（语法校验通过）")
PY

ls -1 jc.py records/ 2>/dev/null
