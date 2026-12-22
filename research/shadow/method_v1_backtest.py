"""固定方法 v1 回测：市场去水 + 12 项指标（历史可得10项；权重训练期冻结）。

性质：影子/研究回测；不改变正式预测。
训练：2024-08-01~2025-12-31（6552 场）；测试：2026-01-01~2026-12-20（4072 场）。
历史缺失 11 天气 / 12 伤停/首发/战意/突发，固定 5 分；AI 判断层无法在历史全量还原，
本轮不伪造，另由未来前瞻影子记录验证。

输出：
- records/backtest_v1_2026/all.csv / hits.csv / misses.csv
- records/backtest_v1_2026/summary.json
"""
import collections
import csv
import json
import math
import pathlib
import sys
from datetime import date

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reverse_to_forward as rtf

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "records/backtest_v1_2026"


def load_rows_full():
    raw = json.loads((ROOT / "jc_cache/hist_long.json").read_text(encoding="utf-8"))
    rows = []
    for r in raw:
        try:
            hg, ag = map(int, r["sectionsNo999"].split(":"))
            lab = "H" if hg > ag else ("A" if hg < ag else "D")
            o = {"H": float(r["h"]), "D": float(r["d"]), "A": float(r["a"])}
            if min(o.values()) <= 0:
                continue
            inv = {k: 1 / v for k, v in o.items()}
            s = sum(inv.values())
            p = {k: inv[k] / s for k in "HDA"}
            gl = 0.0
            try:
                gl = float(r.get("goalLine", 0) or 0)
            except Exception:
                gl = 0.0
            rows.append({
                "date": r["matchDate"], "hid": r["homeTeamId"], "aid": r["awayTeamId"],
                "home": r.get("allHomeTeam") or r["homeTeam"], "away": r.get("allAwayTeam") or r["awayTeam"],
                "league": r.get("leagueId") or 0, "leagueName": r.get("leagueNameAbbr") or r.get("leagueName") or "",
                "matchNumStr": r.get("matchNumStr") or r.get("matchNum") or "",
                "matchId": r.get("matchId"), "score": r["sectionsNo999"], "lab": lab,
                "y": {"H": 0, "D": 1, "A": 2}[lab],
                "pH": p["H"], "pD": p["D"], "pA": p["A"],
                "oH": o["H"], "oD": o["D"], "oA": o["A"], "goalLine": gl,
            })
        except Exception:
            continue
    rows.sort(key=lambda x: (x["date"], str(x["matchNumStr"])))
    return rows


def main():
    rows = rtf.build_dials(load_rows_full())
    tr = [r for r in rows if r["date"] < "2026-01-01"]
    te = [r for r in rows if r["date"] >= "2026-01-01"]
    Xtr = np.array([r["feats"] for r in tr]); lp_tr = rtf.logp(tr); ytr = np.array([r["y"] for r in tr])
    params = rtf.fit(Xtr, lp_tr, ytr)
    Xte = np.array([r["feats"] for r in te]); lp_te = rtf.logp(te); yte = np.array([r["y"] for r in te])
    p_model = rtf.softmax(rtf.scores(params, Xte, lp_te))
    p_mkt = rtf.softmax(lp_te)
    OUT.mkdir(parents=True, exist_ok=True)

    recs = []
    for i, r in enumerate(te):
        p = p_model[i]; pm = p_mkt[i]
        pick = int(np.argmax(p)); pick_m = int(np.argmax(pm))
        cn = ["主胜", "平", "客胜"]
        hit = (pick == r["y"]); hit_m = (pick_m == r["y"])
        recs.append({
            "date": r["date"], "matchNumStr": r["matchNumStr"], "league": r["leagueName"],
            "home": r["home"], "away": r["away"],
            "odds_H": r["oH"], "odds_D": r["oD"], "odds_A": r["oA"],
            "mkt_H": round(r["pH"], 4), "mkt_D": round(r["pD"], 4), "mkt_A": round(r["pA"], 4),
            "mod_H": round(float(p[0]), 4), "mod_D": round(float(p[1]), 4), "mod_A": round(float(p[2]), 4),
            "pick": cn[pick], "pick_mkt": cn[pick_m],
            "score": r["score"], "actual": cn[r["y"]],
            "hit": int(hit), "hit_mkt": int(hit_m),
            "diff_from_mkt": int(pick != pick_m),
            "confidence": round(float(p[pick]), 4),
        })
    cols = list(recs[0].keys())
    for name, data in [("all.csv", recs), ("hits.csv", [x for x in recs if x["hit"]]),
                       ("misses.csv", [x for x in recs if not x["hit"]])]:
        with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(data)

    # summary
    n = len(recs); hits = sum(x["hit"] for x in recs); mhits = sum(x["hit_mkt"] for x in recs)
    diffs = [x for x in recs if x["diff_from_mkt"]]
    diff_hits = sum(x["hit"] for x in diffs); diff_mhits = sum(x["hit_mkt"] for x in diffs)
    by_month = collections.defaultdict(lambda: [0, 0, 0])
    for x in recs:
        b = by_month[x["date"][:7]]; b[0] += 1; b[1] += x["hit"]; b[2] += x["hit_mkt"]
    summary = {
        "method": "v1 = 市场去水锚点 + 12项指标(10项历史可得，2项中性5分)，权重训练2024-08~2025-12冻结",
        "n_test": n, "hit": hits, "miss": n - hits,
        "hit_rate": round(hits / n * 100, 2), "market_hit": mhits, "market_hit_rate": round(mhits / n * 100, 2),
        "diff_matches": len(diffs), "diff_hit": diff_hits, "diff_market_hit": diff_mhits,
        "by_month": {k: {"n": v[0], "hit": v[1], "hit_rate": round(v[1] / v[0] * 100, 2),
                         "market_hit": v[2], "market_hit_rate": round(v[2] / v[0] * 100, 2)}
                     for k, v in sorted(by_month.items())},
        "params": {"alpha": float(params[0]), "bH": float(params[1]), "bD": float(params[2])},
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))

    # recent 5 days list
    recent = [x for x in recs if x["date"] >= "2026-12-16"]
    print("\nRECENT 12-16~12-20 n=", len(recent), "hits", sum(x["hit"] for x in recent))
    for x in recent:
        print(f"{x['date']} {x['matchNumStr']} {x['league']} {x['home']} vs {x['away']} | 模型:{x['pick']} 市场:{x['pick_mkt']} 实际:{x['actual']}({x['score']}) {'✓' if x['hit'] else '✗'}")
    # diffs list
    print("\nDIFF from market n=", len(diffs), "model hits", diff_hits, "market hits", diff_mhits)
    for x in diffs[:50]:
        print(f"{x['date']} {x['home']} vs {x['away']} | 模型:{x['pick']} 市场:{x['pick_mkt']} 实际:{x['actual']} {'✓' if x['hit'] else '✗'}")


if __name__ == "__main__":
    main()
