#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定向分析用户选的 8 场：抓数 -> 去水 -> 情报合并 -> 模型 -> 票面评估"""
import sys, json, math, datetime
sys.path.insert(0, "/workspace")
import jc
from pathlib import Path

NUMS = ["周日009", "周日010", "周日011", "周日015", "周日016", "周日018", "周日019", "周日020"]
BD = "2026-12-13"
# 用户的选择：编号 -> (玩法, 选项)。hhad=让球胜平负，had=胜平负
PICKS = {
    "周日009": ("had", "A"),
    "周日010": ("had", "D"),
    "周日011": ("had", "H"),
    "周日015": ("hhad", "A"),   # 让球(+1) 主负
    "周日016": ("had", "H"),
    "周日018": ("had", "H"),
    "周日019": ("had", "A"),
    "周日020": ("had", "D"),
}

jc.log(f"[{jc.now_str()}] 抓票池…")
pool = jc.fetch_pool()
rows = [r for r in pool if r["num"] in NUMS]
jc.log(f"  命中 {len(rows)}/{len(NUMS)} 场")

jc.log("抓官方赛果历史（近 90 天）…")
end = datetime.date.fromisoformat(BD)
hist = jc.fetch_results((end - datetime.timedelta(days=90)).isoformat(),
                        (end - datetime.timedelta(days=1)).isoformat())
jc.write_json(jc.DATA / "history.json", hist)
jc.log(f"  赛果 {len(hist)} 场")

fixtures = []
for d in sorted(set(r["date"] for r in rows)):
    fixtures += jc.apifb("/fixtures", {"date": d, "timezone": "Asia/Shanghai"}).get("response", [])
jc.log(f"  fixtures {len(fixtures)}")

matched, miss = jc.fixture_candidates(rows, fixtures)
jc.log(f"  匹配 {len(matched)}/{len(rows)}")
for r, s in miss:
    jc.log(f"    未匹配 {r['num']} {r['home']} vs {r['away']} (score={s})")

inj = []
inj_dates = set()
for _, f, _ in matched:
    dt = datetime.datetime.fromisoformat(f["fixture"]["date"])
    inj_dates.add(dt.astimezone(datetime.timezone.utc).date().isoformat())
for d in sorted(inj_dates):
    inj += jc.apifb("/injuries", {"date": d}).get("response", [])
jc.log(f"  伤停 {len(inj)}")

out = []
for row, f, s in matched:
    fid = f["fixture"]["id"]
    oj = jc.apifb("/odds", {"fixture": fid})
    books = {}
    for item in oj.get("response", []):
        for bk in item.get("bookmakers", []):
            for bet in bk.get("bets", []):
                if bet.get("id") == 1 or bet.get("name") in ("Match Winner", "1x2"):
                    d = {}
                    for v in bet.get("values", []):
                        val = v.get("value")
                        if val in ("Home", "1"):
                            d["H"] = float(v["odd"])
                        elif val in ("Draw", "X"):
                            d["D"] = float(v["odd"])
                        elif val in ("Away", "2"):
                            d["A"] = float(v["odd"])
                    if len(d) == 3:
                        books[bk["name"]] = d
    cons, per, sd = jc.market_consensus(books)
    inj_h = [x for x in inj if x["fixture"]["id"] == fid and x["team"]["id"] == f["teams"]["home"]["id"]]
    inj_a = [x for x in inj if x["fixture"]["id"] == fid and x["team"]["id"] == f["teams"]["away"]["id"]]
    out.append({
        "num": row["num"], "league": row["league"], "home": row["home"], "away": row["away"],
        "date": row["date"], "time": row["time"], "businessDate": row["businessDate"],
        "official": row["odds"], "hhad": row["hhad"],
        "fixture_id": fid, "api_league": f["league"]["name"], "api_country": f["league"].get("country"),
        "api_home": f["teams"]["home"]["name"], "api_away": f["teams"]["away"]["name"],
        "venue": (f["fixture"].get("venue") or {}).get("name"),
        "referee": (f["fixture"].get("referee") or None),
        "books": books, "per_book": per, "market": cons, "market_sd": sd,
        "injuries_home": [{"player": x["player"]["name"], "type": x["player"]["type"],
                           "reason": x["player"]["reason"]} for x in inj_h],
        "injuries_away": [{"player": x["player"]["name"], "type": x["player"]["type"],
                           "reason": x["player"]["reason"]} for x in inj_a],
    })
    jc.log(f"    {row['num']} {row['home']} vs {row['away']} | 公司 {len(books)} | "
           f"市场 {None if not cons else [round(x,3) for x in cons]}")

jc.write_json(jc.DATA / f"matches_{BD}.json", out)

# 情报模板
tpl = []
for m in out:
    tpl.append({
        "num": m["num"], "league": m["league"], "home": m["home"], "away": m["away"],
        "kickoff": f"{m['date']} {m['time']}", "official_odds": m["official"],
        "market_prob": None if not m["market"] else {k: round(v, 4) for k, v in zip(jc.OUTCOME_KEYS, m["market"])},
        "injuries_home": m["injuries_home"], "injuries_away": m["injuries_away"],
        "logit_adj": {"H": 0.0, "D": 0.0, "A": 0.0},
        "direction": "", "confidence": "", "basis": "", "risk": "", "verify": "",
        "conflict": "", "sources": [],
    })
jc.write_json(jc.DATA / f"intel_{BD}.json", tpl)
jc.log(f"情报模板 {len(tpl)} 场已写入")

q, _ = jc._quota()
jc.log(f"api-football 今日已用 {q['count']}/95")
