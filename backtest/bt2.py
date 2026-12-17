#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测二：1975 场官方胜平负 —— 校准度 / 8串1 实际模拟（按业务日分组）"""
import sys, json, math, datetime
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
        hg, ag = [int(x) for x in m["sectionsNo999"].split(":")]
        o = [float(m["h"]), float(m["d"]), float(m["a"])]
    except Exception:
        continue
    if m["winFlag"] not in ("H", "D", "A"):
        continue
    q = [1 / x for x in o]
    s = sum(q)
    rows.append({"num": m["matchNumStr"], "date": m["matchDate"], "bd": m["matchDate"],
                 "league": m["leagueNameAbbr"], "score": m["sectionsNo999"],
                 "odds": o, "q": q, "sum": s, "res": m["winFlag"],
                 "teams": f'{m["homeTeam"]}v{m["awayTeam"]}'})
N = len(rows)
print(f"有效样本 {N} 场（2026-06-01 ~ 2026-12-12）")

# 业务日：编号前缀 周X + 日期
def biz_day(r):
    return r["num"][:2] + "|" + r["date"][:10]

print("\n" + "=" * 84)
print("一、校准度：全样本隐含概率 vs 实际频率")
print("=" * 84)
print(f"{'选项':<6}{'隐含均值':>10}{'实际频率':>10}{'偏差':>9}{'偏差/SE':>9}{'单腿EV':>9}")
for i, k in enumerate(["H", "D", "A"]):
    imp = sum(r["q"][i] / r["sum"] for r in rows) / N
    act = sum(1 for r in rows if r["res"] == k) / N
    se = math.sqrt(act * (1 - act) / N)
    ev = sum(r["q"][i] * r["odds"][i] for r in rows) / N - 1
    print(f"{['主胜','平局','客胜'][i]:<6}{imp*100:>9.2f}%{act*100:>9.2f}%"
          f"{(act-imp)*100:>8.2f}%{(act-imp)/se:>9.2f}{ev*100:>8.2f}%")

print("\n" + "=" * 84)
print("二、热门分层（隐含概率最高的选项）")
print("=" * 84)
print(f"{'热门隐含':<10}{'腿数':>7}{'实际命中':>10}{'隐含期望':>10}{'偏差':>9}{'z值':>7}{'均赔':>7}{'单腿EV':>9}")
for lo, hi, lab in [(.70, 1.01, "≥70%"), (.60, .70, "60-70%"), (.50, .60, "50-60%"),
                    (.40, .50, "40-50%"), (.0, .40, "<40%")]:
    v = []
    for r in rows:
        i = max(range(3), key=lambda k: r["q"][k])
        p = r["q"][i] / r["sum"]
        if lo <= p < hi:
            v.append((p, r["odds"][i], 1 if r["res"] == "HDA"[i] else 0))
    if not v:
        continue
    n = len(v)
    hit = sum(x[2] for x in v) / n
    exp = sum(x[0] for x in v) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(x[1] for x in v) / n
    ev = sum(x[0] * x[1] for x in v) / n - 1
    print(f"{lab:<10}{n:>7}{hit*100:>9.1f}%{exp*100:>9.1f}%{(hit-exp)*100:>8.1f}%"
          f"{(hit-exp)/se:>7.2f}{o:>7.2f}{ev*100:>8.1f}%")

# ============ 8串1 模拟 ============
def sim(pick_fn, label, min_matches=12):
    groups = defaultdict(list)
    for r in rows:
        groups[biz_day(r)].append(r)
    tickets = []
    for g, ms in groups.items():
        if len(ms) < min_matches:
            continue
        legs = pick_fn(ms)
        if len(legs) < 8:
            continue
        legs = legs[:8]
        odds = 1.0
        hit = 1.0
        allhit = True
        for r, i in legs:
            odds *= r["odds"][i]
            hit *= r["q"][i] / r["sum"]
            if r["res"] != "HDA"[i]:
                allhit = False
        tickets.append({"g": g, "n": len(ms), "odds": odds, "p": hit, "allhit": allhit,
                        "nhit": sum(1 for r, i in legs if r["res"] == "HDA"[i])})
    if not tickets:
        print(f"{label}: 无有效分组")
        return
    t = sorted(tickets, key=lambda x: x["odds"])
    ods = [x["odds"] for x in t]
    wins = sum(1 for x in t if x["allhit"])
    print(f"\n{label}  （{len(t)} 期，每期取 8 条腿）")
    print(f"  合计赔率：最低 {ods[0]:.0f}  P25 {ods[len(ods)//4]:.0f}  "
          f"中位 {ods[len(ods)//2]:.0f}  P75 {ods[3*len(ods)//4]:.0f}  最高 {ods[-1]:.0f}")
    print(f"  理论全中概率：均值 {sum(x['p'] for x in t)/len(t)*100:.4f}%  "
          f"（约 1/{len(t)/sum(x['p'] for x in t):.0f}）")
    print(f"  实际全中期数：{wins}/{len(t)}")
    print(f"  平均命中腿数：{sum(x['nhit'] for x in t)/len(t):.2f}/8")
    print(f"  平均 EV：{sum(x['p']*x['odds']-1 for x in t)/len(t)*100:+.1f}%")
    return t

def pick_shortest(ms):
    """每场选赔率最低的选项，再按赔率升序取 8 场（= 只挑最热）"""
    legs = []
    for r in ms:
        i = min(range(3), key=lambda k: r["odds"][k])
        legs.append((r, i))
    legs.sort(key=lambda x: x[0]["odds"][x[1]])
    return legs

def pick_shortest_league_cap(ms, cap=2):
    """同联赛最多 cap 条"""
    legs = []
    for r in ms:
        i = min(range(3), key=lambda k: r["odds"][k])
        legs.append((r, i))
    legs.sort(key=lambda x: x[0]["odds"][x[1]])
    out, cnt = [], defaultdict(int)
    for r, i in legs:
        if cnt[r["league"]] >= cap:
            continue
        cnt[r["league"]] += 1
        out.append((r, i))
    return out

def pick_mid(ms):
    """每场选赔率最低的选项，取赔率在 1.6-2.6 之间的（中等热门）"""
    legs = []
    for r in ms:
        i = min(range(3), key=lambda k: r["odds"][k])
        if 1.6 <= r["odds"][i] <= 2.6:
            legs.append((r, i))
    legs.sort(key=lambda x: x[0]["odds"][x[1]])
    return legs

print("\n" + "=" * 84)
print("三、8串1 模拟（按业务日分组，每期至少 12 场可选）")
print("=" * 84)
sim(pick_shortest, "策略1：每场押最热选项，取赔率最低的 8 场")
sim(pick_shortest_league_cap, "策略2：同上，但同联赛最多 2 条")
sim(pick_mid, "策略3：只押赔率 1.6-2.6 的中等热门")

jc.write_json(jc.DATA / "bt_8chuan.json", {"n_matches": N, "rows": len(rows)})
