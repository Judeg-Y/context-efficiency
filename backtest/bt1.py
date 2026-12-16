#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测一：917 场官方让球盘 —— 抽水结构 / 边际是否等比例 / 热门命中率"""
import sys, json, math
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

import datetime
res = []
cur = datetime.date(2026, 6, 1)
end = datetime.date(2026, 12, 12)
while cur <= end:
    stop = min(cur + datetime.timedelta(days=29), end)
    res += jc.fetch_results(cur.isoformat(), stop.isoformat())
    cur = stop + datetime.timedelta(days=1)
print(f"抓取 {len(res)} 场原始记录")
rows = []
for m in res:
    try:
        hg, ag = [int(x) for x in m["sectionsNo999"].split(":")]
    except Exception:
        continue
    if not m.get("goalLine") or not m.get("h"):
        continue
    try:
        line = int(float(m["goalLine"]))
        o = [float(m["h"]), float(m["d"]), float(m["a"])]
    except Exception:
        continue
    # 关键：h/d/a 是胜平负赔率，winFlag 是胜平负结果，goalLine 只是让球盘元数据
    q = [1 / x for x in o]
    s = sum(q)
    rows.append({"num": m["matchNumStr"], "date": m["matchDate"], "league": m["leagueNameAbbr"],
                 "score": m["sectionsNo999"], "line": line, "odds": o, "q": q, "sum": s,
                 "hcp": m["winFlag"], "plain": m["winFlag"],
                 "teams": f'{m["homeTeam"]}v{m["awayTeam"]}'})

print(f"有效样本 {len(rows)} 场")
ov = [r["sum"] for r in rows]
ov.sort()
print(f"抽水：均值 {sum(ov)/len(ov):.4f}  中位 {ov[len(ov)//2]:.4f}  "
      f"P5 {ov[int(len(ov)*0.05)]:.4f}  P95 {ov[int(len(ov)*0.95)]:.4f}")

print("\n" + "=" * 78)
print("一、边际是否等比例？（实际频率 vs 隐含概率）")
print("=" * 78)
print(f"{'选项':<6}{'场数':>7}{'隐含均值':>10}{'实际频率':>10}{'偏差':>9}{'偏差/SE':>9}")
for i, k in enumerate(["H", "D", "A"]):
    sel = [r for r in rows if r["hcp"] == k]
    n = len(sel)
    imp = sum(r["q"][i] / r["sum"] for r in sel) / n
    act = n / len(rows)
    se = math.sqrt(act * (1 - act) / len(rows))
    print(f"{['主胜','平局','客胜'][i]:<6}{n:>7}{imp*100:>9.2f}%{act*100:>9.2f}%"
          f"{(act-imp)*100:>8.2f}%{(act-imp)/se:>9.2f}")

print("\n" + "=" * 78)
print("二、按热门程度分层的命中率（热门 = 隐含概率最高的选项）")
print("=" * 78)
buckets = defaultdict(list)
for r in rows:
    i = max(range(3), key=lambda k: r["q"][k])
    p = r["q"][i] / r["sum"]
    b = "≥70%" if p >= .70 else ("60-70%" if p >= .60 else ("50-60%" if p >= .50 else
        ("40-50%" if p >= .40 else "<40%")))
    buckets[b].append((p, r["odds"][i], 1 if r["hcp"] == "HDA"[i] else 0))

print(f"{'热门隐含':<10}{'腿数':>7}{'实际命中':>10}{'隐含期望':>10}{'偏差':>9}{'平均赔率':>10}{'单腿EV':>9}")
for b in ["≥70%", "60-70%", "50-60%", "40-50%", "<40%"]:
    v = buckets.get(b, [])
    if not v:
        continue
    hit = sum(x[2] for x in v) / len(v)
    exp = sum(x[0] for x in v) / len(v)
    o = sum(x[1] for x in v) / len(v)
    ev = sum(x[0] * x[1] for x in v) / len(v) - 1
    print(f"{b:<10}{len(v):>7}{hit*100:>9.1f}%{exp*100:>9.1f}%{(hit-exp)*100:>8.1f}%"
          f"{o:>10.2f}{ev*100:>8.1f}%")

print("\n" + "=" * 78)
print("三、理论 EV：边际等比例时的 8串1")
print("=" * 78)
m_avg = sum(ov) / len(ov)
print(f"平均抽水 {m_avg:.4f}  ->  单腿公平回报 {1/m_avg:.4f}")
print(f"8 串连乘 {1/m_avg**8:.4f}  ->  8串1 EV = {(1/m_avg**8-1)*100:+.1f}%")
print("（含义：只要边际等比例，选哪 8 条腿 EV 都一样，赔率高低只改变方差）")

jc.write_json(jc.DATA / "bt_hcp.json", {"n": len(rows), "overround_mean": m_avg,
                                        "overround_median": ov[len(ov) // 2]})
