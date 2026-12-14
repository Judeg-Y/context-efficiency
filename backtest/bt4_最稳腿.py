#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测四（修正版）：按正确的业务日分组，每期最稳的 1~3 条腿到底多稳"""
import sys, math, datetime, statistics
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

WEEKDAY = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}


def biz_key(m):
    """业务日：编号前缀决定周期，跨午夜的场次回退到前一天"""
    pre = m["matchNumStr"][:2]
    if pre not in WEEKDAY:
        return None
    d = datetime.date.fromisoformat(m["matchDate"])
    for _ in range(3):
        if d.weekday() == WEEKDAY[pre]:
            break
        d -= datetime.timedelta(days=1)
    return f"{pre}|{d.isoformat()}"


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
    k = biz_key(m)
    if not k:
        continue
    q = [1 / x for x in o]
    s = sum(q)
    i = max(range(3), key=lambda x: q[x])
    rows.append({"bd": k, "num": m["matchNumStr"], "league": m["leagueNameAbbr"],
                 "teams": f'{m["homeTeam"]}v{m["awayTeam"]}', "p": q[i] / s, "o": o[i],
                 "side": "HDA"[i], "hit": 1 if m["winFlag"] == "HDA"[i] else 0})

g = defaultdict(list)
for r in rows:
    g[r["bd"]].append(r)
periods = {k: sorted(v, key=lambda x: -x["p"]) for k, v in g.items() if len(v) >= 12}
sizes = sorted(len(v) for v in periods.values())
print(f"有效业务期 {len(periods)} 期，共 {sum(len(v) for v in periods.values())} 场")
print(f"每期场次：最少 {sizes[0]}  中位 {sizes[len(sizes)//2]}  最多 {sizes[-1]}")

print("\n" + "=" * 90)
print("一、每期最稳的 N 条腿：实际命中率")
print("=" * 90)
print(f"{'取法':<10}{'期数':>6}{'隐含均值':>10}{'实际命中':>10}{'偏差':>9}{'z':>7}{'均赔':>7}{'单腿EV':>9}")
for n in (1, 2, 3, 4, 5):
    legs = [p[n - 1] for p in periods.values() if len(p) >= n]
    k = len(legs)
    hit = sum(x["hit"] for x in legs) / k
    exp = sum(x["p"] for x in legs) / k
    se = math.sqrt(exp * (1 - exp) / k)
    o = sum(x["o"] for x in legs) / k
    print(f"{'第'+str(n)+'稳':<10}{k:>6}{exp*100:>9.1f}%{hit*100:>9.1f}%"
          f"{(hit-exp)*100:>8.1f}%{(hit-exp)/se:>7.2f}{o:>7.2f}{(hit*o-1)*100:>8.1f}%")

print("\n" + "=" * 90)
print("二、最稳那条腿的隐含概率分布（这是命中上限）")
print("=" * 90)
top1 = [p[0] for p in periods.values()]
ps = sorted(x["p"] for x in top1)
print(f"每期最稳腿隐含：最低 {ps[0]*100:.1f}%  P25 {ps[len(ps)//4]*100:.1f}%  "
      f"中位 {ps[len(ps)//2]*100:.1f}%  P75 {ps[3*len(ps)//4]*100:.1f}%  最高 {ps[-1]*100:.1f}%")
for th in (0.80, 0.75, 0.70):
    print(f"  隐含 ≥{th*100:.0f}% 的期数：{sum(1 for x in top1 if x['p']>=th)}/{len(top1)}")

print("\n" + "=" * 90)
print("三、把最稳的 N 条腿串成 N串1：实际全中率")
print("=" * 90)
print(f"{'串法':<8}{'期数':>6}{'理论全中':>11}{'实际全中':>10}{'全中期数':>11}{'赔率中位':>10}{'EV实际':>10}")
for n in (2, 3, 4, 5, 6, 8):
    tk = []
    for p in periods.values():
        if len(p) < n:
            continue
        legs = p[:n]
        tk.append({"p": math.prod(x["p"] for x in legs), "odds": math.prod(x["o"] for x in legs),
                   "all": all(x["hit"] for x in legs), "nhit": sum(x["hit"] for x in legs)})
    k = len(tk)
    tp = sum(x["p"] for x in tk) / k
    w = sum(1 for x in tk if x["all"])
    med = statistics.median(x["odds"] for x in tk)
    ev = sum(x["p"] * x["odds"] - 1 for x in tk) / k
    print(f"{str(n)+'串1':<8}{k:>6}{tp*100:>10.2f}%{w/k*100:>9.1f}%{w:>7}/{k:<4}{med:>10.1f}{ev*100:>9.1f}%")

print("\n" + "=" * 90)
print("四、高置信腿的可得性：每期有几条 ≥75% / ≥70% 的腿")
print("=" * 90)
for th in (0.80, 0.75, 0.70):
    per = [sum(1 for x in v if x["p"] >= th) for v in periods.values()]
    have = sum(1 for x in per if x >= 1)
    have2 = sum(1 for x in per if x >= 2)
    print(f"  ≥{th*100:.0f}%：每期均值 {sum(per)/len(per):.1f} 条  最多 {max(per)} 条  "
          f"至少1条的期数 {have}/{len(per)}  至少2条 {have2}/{len(per)}")

print("\n" + "=" * 90)
print("五、主胜 vs 客胜（高置信腿内部）")
print("=" * 90)
print(f"{'分层':<18}{'腿数':>6}{'隐含':>9}{'实际':>9}{'偏差':>8}{'z':>7}{'EV实际':>9}")
for th in (0.75, 0.70, 0.65):
    v = [r for r in rows if r["p"] >= th]
    for lab, sel in ((f"≥{th*100:.0f}% 主胜", [x for x in v if x["side"] == "H"]),
                     (f"≥{th*100:.0f}% 客胜", [x for x in v if x["side"] == "A"])):
        if len(sel) < 10:
            continue
        n = len(sel)
        hit = sum(x["hit"] for x in sel) / n
        exp = sum(x["p"] for x in sel) / n
        se = math.sqrt(exp * (1 - exp) / n)
        o = sum(x["o"] for x in sel) / n
        print(f"{lab:<18}{n:>6}{exp*100:>8.1f}%{hit*100:>8.1f}%{(hit-exp)*100:>7.1f}%"
              f"{(hit-exp)/se:>7.2f}{(hit*o-1)*100:>8.1f}%")
