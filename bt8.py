#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测八：离散度是否预测命中（纯 football-data，2596 场，不需要竞彩映射）"""
import sys, csv, glob, math, datetime
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

FD_BOOKS = [("B365", "Bet365"), ("BFD", "Betfair"), ("BMGM", "BMGM"), ("BV", "BetVictor"),
            ("BW", "William Hill"), ("CL", "Coral"), ("LB", "Ladbrokes"), ("PS", "Pinnacle")]

rows = []
for p in glob.glob("/tmp/f_*.csv"):
    try:
        rd = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    except Exception:
        continue
    lg = p.split("/")[-1][2:-4]
    for r in rd:
        if r.get("FTR") not in ("H", "D", "A"):
            continue
        vals = []
        for pre, name in FD_BOOKS:
            try:
                o = [float(r[f"{pre}H"]), float(r[f"{pre}D"]), float(r[f"{pre}A"])]
            except (KeyError, TypeError, ValueError):
                continue
            if any(x <= 1.0 for x in o):
                continue
            vals.append((jc.devig_4way(o), jc.BOOK_WEIGHTS.get(name, jc.BOOK_DEFAULT)))
        if len(vals) < 4:
            continue
        w = sum(v[1] for v in vals)
        cons = [sum(v[0][i] * v[1] for v in vals) / w for i in range(3)]
        sd = [math.sqrt(sum(v[1] * (v[0][i] - cons[i]) ** 2 for v in vals) / w) for i in range(3)]
        i = max(range(3), key=lambda k: cons[k])
        try:
            dt = datetime.datetime.strptime(r["Date"], "%d/%m/%Y").date()
        except Exception:
            continue
        rows.append({"lg": lg, "date": dt, "home": r["HomeTeam"], "away": r["AwayTeam"],
                     "p": cons[i], "sd": sd[i], "side": "HDA"[i],
                     "hit": 1 if r["FTR"] == "HDA"[i] else 0, "nb": len(vals),
                     "xg": (r.get("HxG"), r.get("AxG"))})
print(f"有效 {len(rows)} 场（8 家机构去水加权共识），{len(set(x['lg'] for x in rows))} 个联赛")
print(f"机构数分布: {sorted(set(x['nb'] for x in rows))}")


def rep(v, lab):
    if len(v) < 20:
        return
    n = len(v)
    hit = sum(x["hit"] for x in v) / n
    exp = sum(x["p"] for x in v) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(1 / (x["p"] * 1.132) for x in v) / n
    print(f"{lab:<28}{n:>6}{exp*100:>8.1f}%{hit*100:>8.1f}%{(hit-exp)*100:>7.1f}%"
          f"{(hit-exp)/se:>7.2f}{(hit*o-1)*100:>8.1f}%")


print("\n" + "=" * 100)
print("一、整体校准（8 家机构共识）")
print("=" * 100)
print(f"{'分层':<28}{'腿数':>6}{'共识':>9}{'实际':>9}{'偏差':>8}{'z':>7}{'EV(竞彩抽水)':>12}")
rep(rows, "全部")
for lo, hi, lab in [(0.80, 1.01, "共识≥80%"), (0.70, 0.80, "70-80%"), (0.60, 0.70, "60-70%"),
                    (0.50, 0.60, "50-60%"), (0.0, 0.50, "<50%")]:
    rep([x for x in rows if lo <= x["p"] < hi], lab)

print("\n" + "=" * 100)
print("二、离散度是否预测命中（不控制概率）")
print("=" * 100)
sds = sorted(x["sd"] for x in rows)
q = [sds[len(sds) * k // 4] for k in (1, 2, 3)]
print(f"离散度分位: P25 {q[0]:.4f}  中位 {q[1]:.4f}  P75 {q[2]:.4f}")
rep([x for x in rows if x["sd"] <= q[0]], f"最低25% (≤{q[0]:.4f})")
rep([x for x in rows if q[0] < x["sd"] <= q[1]], "25-50%")
rep([x for x in rows if q[1] < x["sd"] <= q[2]], "50-75%")
rep([x for x in rows if x["sd"] > q[2]], f"最高25% (>{q[2]:.4f})")

print("\n" + "=" * 100)
print("三、控制共识概率后看离散度（关键检验）")
print("=" * 100)
for lo, hi, lab in [(0.80, 1.01, "共识≥80%"), (0.70, 0.80, "共识70-80%"),
                    (0.60, 0.70, "共识60-70%"), (0.50, 0.60, "共识50-60%")]:
    sub = [x for x in rows if lo <= x["p"] < hi]
    if len(sub) < 60:
        continue
    m = sorted(x["sd"] for x in sub)[len(sub) // 2]
    rep([x for x in sub if x["sd"] <= m], f"{lab} 低离散")
    rep([x for x in sub if x["sd"] > m], f"{lab} 高离散")
    print()

print("=" * 100)
print("四、离散度对「共识可靠性」的影响：按离散度看实际-共识偏差")
print("=" * 100)
sds = sorted(x["sd"] for x in rows)
q = [sds[len(sds) * k // 5] for k in range(1, 5)]
edges = [0] + q + [1]
for a, b in zip(edges[:-1], edges[1:]):
    v = [x for x in rows if a < x["sd"] <= b]
    if len(v) < 40:
        continue
    n = len(v)
    hit = sum(x["hit"] for x in v) / n
    exp = sum(x["p"] for x in v) / n
    print(f"  离散度 {a:.4f}~{b:.4f}: {n:>5} 场  共识 {exp*100:.1f}%  实际 {hit*100:.1f}%  "
          f"偏差 {(hit-exp)*100:+.1f}%")

print("\n" + "=" * 100)
print("五、主胜 vs 客胜（高置信腿）")
print("=" * 100)
for side, lab in (("H", "主胜"), ("A", "客胜")):
    sub = [x for x in rows if x["p"] >= 0.70 and x["side"] == side]
    rep(sub, f"共识≥70% 且{lab}")
