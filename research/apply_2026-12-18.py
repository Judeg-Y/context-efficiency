#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把第一轮回测的可用结论应用到 2026-12-18 的 8 场：
- 锚：锐利市场共识（api-football 多公司去水），而不是竞彩官方去水
- 选腿：逐场最大化 EV 因子 = p_sharp * 竞彩官方赔率（即找竞彩相对锐利市场"给高了"的选项）
- 对比：原冻结方案（最高概率腿） vs 研究应用方案（最高 EV 因子腿）
数据：jc_data/matches_2026-12-18.json（官方赔率 + 新刷的锐利赔率）、ledger/intel/2026-12-18.json
"""
import json, sys, pathlib, math
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import jc

ROOT = pathlib.Path(__file__).resolve().parent.parent
NUM = {"H": "主胜", "D": "平", "A": "客胜"}


def devig3(d):
    q = [1 / d["H"], 1 / d["D"], 1 / d["A"]]
    s = sum(q)
    return [x / s for x in q]


def main():
    # 1) 用最新票池刷新官方赔率（若 12-18 场次仍在票池）
    mp = ROOT / "jc_data" / "matches_2026-12-18.json"
    ms = json.loads(mp.read_text(encoding="utf-8"))
    try:
        pool = jc.fetch_pool()
        pool_map = {r["num"]: r for r in pool if r["businessDate"] == "2026-12-18"}
        for m in ms:
            r = pool_map.get(m["num"])
            if r:
                m["official"] = r["odds"]
                m["hhad"] = r.get("hhad")
    except Exception as e:
        print("refresh pool failed:", e)

    intel = json.loads((ROOT / "ledger" / "intel" / "2026-12-18.json").read_text(encoding="utf-8"))["flags"]
    by = {}
    for f in intel:
        by.setdefault(f["num"], []).append(f)

    rows = []
    for m in ms:
        o = m["official"]
        od = devig3(o)
        p = m["market"]
        ev_f = [p[i] * o[k] for i, k in enumerate(("H", "D", "A"))]
        fav = max(range(3), key=lambda i: p[i])
        best = max(range(3), key=lambda i: ev_f[i])
        # Pinnacle 单独共识（稳健性）
        pin = (m.get("per_book") or {}).get("Pinnacle")
        pin_pick, pin_ev = None, None
        if pin:
            pin_ev = [pin[i] * o[k] for i, k in enumerate(("H", "D", "A"))]
            pin_pick = max(range(3), key=lambda i: pin_ev[i])
        keys = ("H", "D", "A")
        rows.append({
            "num": m["num"], "league": m["league"], "home": m["home"], "away": m["away"],
            "time": m["time"], "official": o,
            "devig_official": [round(x, 4) for x in od],
            "p_sharp": [round(x, 4) for x in p],
            "premium_pp": [round((p[i] - od[i]) * 100, 1) for i in range(3)],
            "ev_factor": {keys[i]: round(ev_f[i], 4) for i in range(3)},
            "fav": keys[fav], "fav_p": round(p[fav], 4), "fav_odd": o[keys[fav]],
            "best_ev": keys[best], "best_ev_p": round(p[best], 4), "best_ev_odd": o[keys[best]],
            "best_ev_factor": round(ev_f[best], 4),
            "pinnacle_pick": keys[pin_pick] if pin_pick else None,
            "intel": [{"direction": f.get("direction"), "confidence": f.get("confidence"),
                       "priced_in": f.get("priced_in"), "category": f.get("category"),
                       "claim": f["claim"]} for f in by.get(m["num"], [])],
        })

    def parlay(label, pick_fn):
        keys = ("H", "D", "A")
        odds_prod = 1.0; p_prod = 1.0; ev_prod = 1.0; legs = []
        for r in rows:
            side = pick_fn(r)
            o = r["official"][side]; p = r["p_sharp"][keys.index(side)]
            odds_prod *= o; p_prod *= p; ev_prod *= p * o
            legs.append({"num": r["num"], "pick": side, "pick_cn": NUM[side], "odd": o,
                         "p": round(p, 4), "ev_factor": round(p * o, 4)})
        return {"name": label, "legs": legs, "odds": round(odds_prod, 2),
                "hit_prob": round(p_prod, 6), "hit_prob_pct": round(p_prod * 100, 3),
                "ev": round(ev_prod - 1, 4), "ev_pct": round((ev_prod - 1) * 100, 1)}

    options = [
        parlay("A 原冻结（最高概率腿，市场共识）", lambda r: r["fav"]),
        parlay("B 研究应用（锐利市场×竞彩赔率 最高EV因子腿）", lambda r: r["best_ev"]),
        parlay("C 研究应用·Pinnacle单独", lambda r: r["pinnacle_pick"] or r["best_ev"]),
    ]
    out = {"date": "2026-12-18", "rows": rows, "options": options}
    outp = ROOT / "research" / "out" / "apply_2026-12-18.json"
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("场次 对阵 | 官方赔率 | 官方去水 | 锐利市场 | 溢价(pp) | 最可能腿 | 最高EV腿 | EV因子")
    for r in rows:
        print(f"{r['num']} {r['home']} vs {r['away']} | {r['official']['H']}/{r['official']['D']}/{r['official']['A']} | "
              f"{r['devig_official']} | {r['p_sharp']} | {r['premium_pp']} | "
              f"{NUM[r['fav']]} {r['fav_p']*100:.1f}% @{r['fav_odd']} | "
              f"{NUM[r['best_ev']]} {r['best_ev_p']*100:.1f}% @{r['best_ev_odd']} | {r['best_ev_factor']}")
    for op in options:
        print("\n", op["name"], "| 赔率", op["odds"], "| 命中率", op["hit_prob_pct"], "% | EV", op["ev_pct"], "%")
        print("  ", " ".join(f"{l['num']}{l['pick_cn']}({l['odd']})" for l in op["legs"]))


if __name__ == "__main__":
    main()
