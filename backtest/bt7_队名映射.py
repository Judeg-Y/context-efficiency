#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测七：用「日期+比分」反向确认学出队名映射，再用映射做离散度回测"""
import sys, csv, glob, math, datetime, unicodedata
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict, Counter

WEEKDAY = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}
FD_BOOKS = [("B365", "Bet365"), ("BFD", "Betfair"), ("BMGM", "BMGM"), ("BV", "BetVictor"),
            ("BW", "William Hill"), ("CL", "Coral"), ("LB", "Ladbrokes"), ("PS", "Pinnacle")]


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    for j in ("fc", "cf", "sc", "ac", "as", "sv", "1.", "1899", "05", "29"):
        s = s.replace(j, " ")
    return " ".join(s.replace("-", " ").replace(".", " ").replace("'", "").split())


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


# ---------- football-data ----------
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
            hg, ag = int(r["FTHG"]), int(r["FTAG"])
        except Exception:
            continue
        fd.append({"lg": lg, "date": d, "home": r["HomeTeam"], "away": r["AwayTeam"],
                   "hg": hg, "ag": ag, "row": r})
print(f"football-data: {len(fd)} 场，{len(set(x['lg'] for x in fd))} 联赛")

# ---------- 竞彩 ----------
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
        hg, ag = [int(x) for x in m["sectionsNo999"].split(":")]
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
                    "hg": hg, "ag": ag, "p": q[i] / s, "o": o[i], "side": "HDA"[i],
                    "hit": 1 if m["winFlag"] == "HDA"[i] else 0})
print(f"竞彩: {len(jc_rows)} 场")

# ---------- 第一步：日期+比分 精确确认 ----------
fd_by = defaultdict(list)
for x in fd:
    fd_by[x["date"]].append(x)

pairs = []
for r in jc_rows:
    cands = []
    for dd in (r["date"], r["date"] - datetime.timedelta(days=1)):
        for x in fd_by.get(dd, []):
            if x["hg"] == r["hg"] and x["ag"] == r["ag"]:
                cands.append(x)
    if len(cands) == 1:
        pairs.append((r, cands[0]))
print(f"\n日期+比分唯一确认: {len(pairs)} 对")

# ---------- 第二步：学队名映射 ----------
votes = defaultdict(Counter)
for r, x in pairs:
    votes[r["home"]][x["home"]] += 1
    votes[r["away"]][x["away"]] += 1

name_map, ambig = {}, []
for cn, c in votes.items():
    top, n = c.most_common(1)[0]
    tot = sum(c.values())
    if n / tot >= 0.8 and n >= 2:
        name_map[cn] = top
    else:
        ambig.append((cn, dict(c)))
print(f"学出队名映射 {len(name_map)} 个，歧义 {len(ambig)} 个")
if ambig:
    print("  歧义样例:", ambig[:6])

# ---------- 第三步：用映射 + 日期匹配 ----------
matched = []
for r in jc_rows:
    h, a = name_map.get(r["home"]), name_map.get(r["away"])
    if not h or not a:
        continue
    for dd in (r["date"], r["date"] - datetime.timedelta(days=1)):
        for x in fd_by.get(dd, []):
            if x["home"] == h and x["away"] == a:
                matched.append((r, x))
                break
        else:
            continue
        break
print(f"用映射匹配成功: {len(matched)}/{len(jc_rows)} = {len(matched)/len(jc_rows)*100:.1f}%")

lgm = defaultdict(lambda: [0, 0])
for r in jc_rows:
    lgm[r["league"]][1] += 1
for r, x in matched:
    lgm[r["league"]][0] += 1
print("\n覆盖率（腿数≥15 的联赛）:")
for lg, (a, b) in sorted(lgm.items(), key=lambda kv: -kv[1][1]):
    if b >= 15:
        print(f"  {lg:<8}{a:>4}/{b:<4} = {a/b*100:>5.1f}%")

# ---------- 第四步：离散度 ----------
def disp(row, side):
    vals = []
    for pre, name in FD_BOOKS:
        try:
            o = [float(row[f"{pre}H"]), float(row[f"{pre}D"]), float(row[f"{pre}A"])]
        except (KeyError, TypeError, ValueError):
            continue
        if any(x <= 1.0 for x in o):
            continue
        vals.append((jc.devig_4way(o)["HDA".index(side)], jc.BOOK_WEIGHTS.get(name, jc.BOOK_DEFAULT)))
    if len(vals) < 4:
        return None
    w = sum(v[1] for v in vals)
    m = sum(v[0] * v[1] for v in vals) / w
    return math.sqrt(sum(v[1] * (v[0] - m) ** 2 for v in vals) / w)


rows = []
for r, x in matched:
    d = disp(x["row"], r["side"])
    if d is not None:
        rows.append({**r, "sd": d, "fd_lg": x["lg"]})
print(f"\n可算离散度的腿：{len(rows)} 条")


def rep(v, lab):
    if len(v) < 15:
        return
    n = len(v)
    hit = sum(x["hit"] for x in v) / n
    exp = sum(x["p"] for x in v) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(x["o"] for x in v) / n
    print(f"{lab:<26}{n:>6}{exp*100:>8.1f}%{hit*100:>8.1f}%{(hit-exp)*100:>7.1f}%"
          f"{(hit-exp)/se:>7.2f}{o:>6.2f}{(hit*o-1)*100:>8.1f}%")


print("\n" + "=" * 102)
print("离散度是否预测命中")
print("=" * 102)
print(f"{'分层':<26}{'腿数':>6}{'隐含':>9}{'实际':>9}{'偏差':>8}{'z':>7}{'均赔':>6}{'EV实际':>9}")
sds = sorted(x["sd"] for x in rows)
q = [sds[len(sds) * k // 4] for k in (1, 2, 3)]
print(f"离散度分位: P25 {q[0]:.4f}  中位 {q[1]:.4f}  P75 {q[2]:.4f}")
rep([x for x in rows if x["sd"] <= q[0]], f"最低25% (≤{q[0]:.4f})")
rep([x for x in rows if q[0] < x["sd"] <= q[1]], f"25-50%")
rep([x for x in rows if q[1] < x["sd"] <= q[2]], f"50-75%")
rep([x for x in rows if x["sd"] > q[2]], f"最高25% (>{q[2]:.4f})")

print("\n--- 控制隐含概率后 ---")
for lo, hi, lab in [(0.75, 1.01, "隐含≥75%"), (0.65, 0.75, "隐含65-75%"),
                    (0.55, 0.65, "隐含55-65%"), (0.0, 0.55, "隐含<55%")]:
    sub = [x for x in rows if lo <= x["p"] < hi]
    if len(sub) < 30:
        continue
    m = sorted(x["sd"] for x in sub)[len(sub) // 2]
    rep([x for x in sub if x["sd"] <= m], f"{lab} 低离散")
    rep([x for x in sub if x["sd"] > m], f"{lab} 高离散")

hi = [x for x in rows if x["p"] >= 0.70]
if len(hi) >= 30:
    m = sorted(x["sd"] for x in hi)[len(hi) // 2]
    print(f"\n--- 高置信腿(≥70%) 内 ---")
    rep([x for x in hi if x["sd"] <= m], f"≥70% 低离散 (≤{m:.4f})")
    rep([x for x in hi if x["sd"] > m], f"≥70% 高离散 (>{m:.4f})")

jc.write_json(jc.DATA / "name_map.json", name_map)
