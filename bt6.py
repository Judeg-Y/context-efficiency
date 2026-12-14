#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测六：竞彩队名 <-> football-data 映射覆盖率 + 机构离散度是否预测命中"""
import sys, csv, glob, math, datetime, difflib, unicodedata
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

WEEKDAY = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}
FD_BOOKS = [("B365", "Bet365"), ("BFD", "Betfair"), ("BMGM", "BMGM"), ("BV", "BetVictor"),
            ("BW", "William Hill"), ("CL", "Coral"), ("LB", "Ladbrokes"), ("PS", "Pinnacle")]


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    for j in ("fc", "cf", "sc", "ac", "as", "sv", "1.", "1899", "05", "29", "utd", "united"):
        s = s.replace(j, " ")
    return " ".join(s.replace("-", " ").replace(".", " ").split())


def biz_key(m):
    pre = m["matchNumStr"][:2]
    if pre not in WEEKDAY:
        return None
    d = datetime.date.fromisoformat(m["matchDate"])
    for _ in range(3):
        if d.weekday() == WEEKDAY[pre]:
            break
        d -= datetime.timedelta(days=1)
    return f"{pre}|{d.isoformat()}"


# ---------- 1. 载入 football-data ----------
fd = []
for p in glob.glob("/tmp/f_*.csv"):
    try:
        rd = csv.DictReader(open(p, encoding="utf-8-sig"))
    except Exception:
        continue
    lg = p.split("/")[-1][2:-4]
    for r in rd:
        if not r.get("HomeTeam") or not r.get("FTR"):
            continue
        try:
            d = datetime.datetime.strptime(r["Date"], "%d/%m/%Y").date()
        except Exception:
            continue
        fd.append({"lg": lg, "date": d, "home": r["HomeTeam"], "away": r["AwayTeam"],
                   "hn": norm(r["HomeTeam"]), "an": norm(r["AwayTeam"]),
                   "ftr": r["FTR"], "row": r})
print(f"football-data: {len(fd)} 场，{len(set(x['lg'] for x in fd))} 个联赛")

# ---------- 2. 载入竞彩历史 ----------
res = []
cur = datetime.date(2026, 6, 1)
end = datetime.date(2026, 12, 12)
while cur <= end:
    stop = min(cur + datetime.timedelta(days=29), end)
    res += jc.fetch_results(cur.isoformat(), stop.isoformat())
    cur = stop + datetime.timedelta(days=1)

jc_rows = []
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
    jc_rows.append({"bd": k, "num": m["matchNumStr"], "date": datetime.date.fromisoformat(m["matchDate"]),
                    "league": m["leagueNameAbbr"], "home": m["homeTeam"], "away": m["awayTeam"],
                    "p": q[i] / s, "o": o[i], "side": "HDA"[i],
                    "hit": 1 if m["winFlag"] == "HDA"[i] else 0})
print(f"竞彩历史: {len(jc_rows)} 场")


# ---------- 3. 队名映射 ----------
def sim(cn, en_norm):
    best = 0.0
    for a in jc.ALIAS.get(cn, []):
        a = norm(a)
        if a == en_norm:
            best = max(best, 1.0)
        elif a in en_norm or en_norm in a:
            best = max(best, 0.85)
        else:
            best = max(best, 0.6 * difflib.SequenceMatcher(None, a, en_norm).ratio())
    if not jc.ALIAS.get(cn):
        best = 0.3 * difflib.SequenceMatcher(None, cn, en_norm).ratio()
    return best


by_date = defaultdict(list)
for x in fd:
    by_date[x["date"]].append(x)

matched, miss = [], []
for r in jc_rows:
    best, bs = None, 0.0
    for dd in (r["date"], r["date"] - datetime.timedelta(days=1), r["date"] + datetime.timedelta(days=1)):
        for x in by_date.get(dd, []):
            s = sim(r["home"], x["hn"]) + sim(r["away"], x["an"])
            if s > bs:
                best, bs = x, s
    if best and bs >= 1.5:
        matched.append((r, best, bs))
    else:
        miss.append((r, bs))

print(f"\n映射成功 {len(matched)}/{len(jc_rows)} = {len(matched)/len(jc_rows)*100:.1f}%")
lgm = defaultdict(lambda: [0, 0])
for r in jc_rows:
    lgm[r["league"]][1] += 1
for r, x, s in matched:
    lgm[r["league"]][0] += 1
print("\n各联赛覆盖率（竞彩联赛 -> 命中率）:")
for lg, (a, b) in sorted(lgm.items(), key=lambda kv: -kv[1][1]):
    if b >= 15:
        print(f"  {lg:<8}{a:>4}/{b:<4} = {a/b*100:>5.1f}%")

# ---------- 4. 离散度 ----------
def disp(row, side):
    """8 家机构去水后，该选项概率的加权标准差"""
    vals = []
    for pre, name in FD_BOOKS:
        try:
            o = [float(row[f"{pre}H"]), float(row[f"{pre}D"]), float(row[f"{pre}A"])]
        except (KeyError, TypeError, ValueError):
            continue
        if any(x <= 1.0 for x in o):
            continue
        pr = jc.devig_4way(o)
        vals.append((pr["HDA".index(side)], jc.BOOK_WEIGHTS.get(name, jc.BOOK_DEFAULT)))
    if len(vals) < 4:
        return None, len(vals)
    w = sum(v[1] for v in vals)
    m = sum(v[0] * v[1] for v in vals) / w
    sd = math.sqrt(sum(v[1] * (v[0] - m) ** 2 for v in vals) / w)
    return sd, len(vals)


rows = []
for r, x, s in matched:
    sd, nb = disp(x["row"], r["side"])
    if sd is None:
        continue
    rows.append({**r, "sd": sd, "nb": nb, "fd_lg": x["lg"]})
print(f"\n可算离散度的腿：{len(rows)} 条")


def rep(v, lab):
    if len(v) < 15:
        return
    n = len(v)
    hit = sum(x["hit"] for x in v) / n
    exp = sum(x["p"] for x in v) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(x["o"] for x in v) / n
    print(f"{lab:<24}{n:>6}{exp*100:>8.1f}%{hit*100:>8.1f}%{(hit-exp)*100:>7.1f}%"
          f"{(hit-exp)/se:>7.2f}{o:>6.2f}{(hit*o-1)*100:>8.1f}%")


print("\n" + "=" * 100)
print("离散度是否预测命中（按当期隐含概率最高的选项）")
print("=" * 100)
print(f"{'分层':<24}{'腿数':>6}{'隐含':>9}{'实际':>9}{'偏差':>8}{'z':>7}{'均赔':>6}{'EV实际':>9}")
sds = sorted(x["sd"] for x in rows)
q1, q2, q3 = sds[len(sds) // 4], sds[len(sds) // 2], sds[3 * len(sds) // 4]
print(f"离散度分位：P25 {q1:.4f}  中位 {q2:.4f}  P75 {q3:.4f}")
rep([x for x in rows if x["sd"] <= q1], f"离散度最低25% (≤{q1:.4f})")
rep([x for x in rows if q1 < x["sd"] <= q2], f"25-50% ({q1:.4f}-{q2:.4f})")
rep([x for x in rows if q2 < x["sd"] <= q3], f"50-75% ({q2:.4f}-{q3:.4f})")
rep([x for x in rows if x["sd"] > q3], f"最高25% (>{q3:.4f})")

print("\n--- 控制隐含概率后看离散度（避免混杂）---")
for lo, hi, lab in [(0.75, 1.01, "隐含≥75%"), (0.65, 0.75, "隐含65-75%"),
                    (0.55, 0.65, "隐含55-65%"), (0.0, 0.55, "隐含<55%")]:
    sub = [x for x in rows if lo <= x["p"] < hi]
    if len(sub) < 30:
        continue
    m = sorted(x["sd"] for x in sub)[len(sub) // 2]
    rep([x for x in sub if x["sd"] <= m], f"{lab} 低离散")
    rep([x for x in sub if x["sd"] > m], f"{lab} 高离散")

print("\n" + "=" * 100)
print("高置信腿（隐含≥70%）内：离散度高低对比")
print("=" * 100)
hi = [x for x in rows if x["p"] >= 0.70]
m = sorted(x["sd"] for x in hi)[len(hi) // 2] if hi else 0
rep([x for x in hi if x["sd"] <= m], f"≥70% 且低离散 (≤{m:.4f})")
rep([x for x in hi if x["sd"] > m], f"≥70% 且高离散 (>{m:.4f})")
