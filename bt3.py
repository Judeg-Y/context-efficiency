#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测三：验证「≥70% 超级热门实际命中 83.3% vs 隐含 75.1%」是否真实可用"""
import sys, math, datetime
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

res = []
cur = datetime.date(2026, 6, 1)
end = datetime.date(2026, 12, 12)
while cur <= end:
    stop = min(cur + datetime.timedelta(days=29), end)
    res += jc.fetch_results(cur.isoformat(), stop.isoformat())
    cur = stop + datetime.timedelta(days=1)

rows = []
for m in res:
    try:
        o = [float(m["h"]), float(m["d"]), float(m["a"])]
    except Exception:
        continue
    if m["winFlag"] not in ("H", "D", "A"):
        continue
    q = [1 / x for x in o]
    s = sum(q)
    i = max(range(3), key=lambda k: q[k])
    p = q[i] / s
    rows.append({"date": m["matchDate"], "league": m["leagueNameAbbr"], "num": m["matchNumStr"],
                 "p": p, "o": o[i], "hit": 1 if m["res" if "res" in m else "winFlag"] == "HDA"[i] else 0,
                 "side": "HDA"[i], "sum": s})

fav = [r for r in rows if r["p"] >= 0.70]
print(f"≥70% 热门：{len(fav)} 条腿")

def report(v, label):
    if not v:
        return
    n = len(v)
    hit = sum(x["hit"] for x in v) / n
    exp = sum(x["p"] for x in v) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(x["o"] for x in v) / n
    ev_imp = exp * o - 1
    ev_act = hit * o - 1
    print(f"{label:<26}{n:>6}{exp*100:>9.1f}%{hit*100:>9.1f}%{(hit-exp)*100:>8.1f}%"
          f"{(hit-exp)/se:>7.2f}{o:>7.2f}{ev_imp*100:>9.1f}%{ev_act*100:>9.1f}%")

print(f"\n{'分层':<26}{'腿数':>6}{'隐含':>10}{'实际':>10}{'偏差':>9}{'z':>7}{'均赔':>7}{'EV隐含':>10}{'EV实际':>10}")
print("-" * 96)
report(fav, "全部 ≥70%")

print("\n--- 按时间前后半段拆（检验是否只在一段时间成立）---")
fav.sort(key=lambda x: x["date"])
mid = len(fav) // 2
report(fav[:mid], f"前半段 ({fav[0]['date']} 起)")
report(fav[mid:], f"后半段 ({fav[mid]['date']} 起)")

print("\n--- 按主客拆 ---")
report([r for r in fav if r["side"] == "H"], "≥70% 且为主胜")
report([r for r in fav if r["side"] == "A"], "≥70% 且为客胜")

print("\n--- 按赔率再细分 ---")
report([r for r in fav if r["o"] < 1.15], "赔率 <1.15")
report([r for r in fav if 1.15 <= r["o"] < 1.25], "赔率 1.15-1.25")
report([r for r in fav if r["o"] >= 1.25], "赔率 ≥1.25")

print("\n--- 按联赛拆（腿数≥15）---")
by = defaultdict(list)
for r in fav:
    by[r["league"]].append(r)
for lg, v in sorted(by.items(), key=lambda x: -len(x[1])):
    if len(v) >= 15:
        report(v, f"{lg}")

print("\n--- 反向检验：<40% 冷门是否也被低估/高估 ---")
low = [r for r in rows if r["p"] < 0.40]
report(low, "全部 <40%")

print("\n" + "=" * 96)
print("结论用：全样本边际等比例下的 8串1 EV")
m = sum(r["sum"] for r in rows) / len(rows)
print(f"平均抽水 {m:.4f}  8串1 理论 EV = {(1/m**8-1)*100:+.1f}%")
print(f"「全中概率 ≈ {1/m**8:.4f} ÷ 合计赔率」")
for odds in [22, 50, 174, 419, 1000, 4110, 10000]:
    print(f"  赔率 {odds:>6} 倍 -> 全中概率 {1/m**8/odds*100:>8.4f}%  (1/{odds/(1/m**8):>7.0f})")
