#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方向⑤：情报层回测/评估
- 盘点已录入情报（12-16 / 12-17 retroactive；12-18 首批赛前前瞻）
- 补录样本：方向与赛果一致性（仅描述，存在回忆偏差，不可作为前瞻验证）
- 前瞻样本：给出样本量/检验方案；等 12-18 结算后自动可评
- 代理回测：用 fd_cache 的“休息天数(赛程密度)”作为情报类因子，检验市场是否已定价
"""
import sys, pathlib, json, collections
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from common import load_fd, devig3_vec, brier_multi, z_calib, save, ROOT, split_idx, OUT

LEDGER = ROOT / "ledger"


def load_intel(bday):
    p = LEDGER / "intel" / f"{bday}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("flags", [])


def main():
    res = {}
    days = ["2026-12-16", "2026-12-17", "2026-12-18"]
    summary = {}
    for bd in days:
        fl = load_intel(bd)
        summary[bd] = {
            "flags": len(fl),
            "matches": len({f["num"] for f in fl}),
            "retroactive": sum(1 for f in fl if f.get("retroactive")),
            "by_category": dict(collections.Counter(f["category"] for f in fl)),
            "by_direction": dict(collections.Counter(f.get("direction", "") for f in fl)),
            "by_confidence": dict(collections.Counter(f.get("confidence", "") for f in fl)),
            "by_priced_in": dict(collections.Counter(f.get("priced_in", "") for f in fl)),
        }
    res["inventory"] = summary

    # 已结算业务日的补录情报：方向 vs 赛果（仅描述）
    settle_rows = {}
    for bd in ("2026-12-16", "2026-12-17"):
        sp = LEDGER / "settlements" / f"{bd}.json"
        if not sp.exists():
            continue
        s = json.loads(sp.read_text(encoding="utf-8"))
        for r in s["rows"]:
            settle_rows[(bd, r["num"])] = r

    dir_eval = []
    for bd in ("2026-12-16", "2026-12-17"):
        fl = load_intel(bd)
        by_match = collections.defaultdict(list)
        for f in fl:
            by_match[f["num"]].append(f)
        for num, flags in by_match.items():
            row = settle_rows.get((bd, num))
            if not row:
                continue
            p = row["p_market"]
            fav = "H" if p[0] >= max(p[1], p[2]) else ("D" if p[1] >= p[2] else "A")
            fav_hit = (row["label"] == fav)
            for f in flags:
                d = f.get("direction")
                if d not in ("for_favorite", "against_favorite"):
                    continue
                aligned = (d == "for_favorite" and fav_hit) or (d == "against_favorite" and not fav_hit)
                dir_eval.append({
                    "bday": bd, "num": num, "direction": d, "affects": f.get("affects"),
                    "confidence": f.get("confidence"), "priced_in": f.get("priced_in"),
                    "fav_hit": bool(fav_hit), "aligned": bool(aligned),
                    "retroactive": bool(f.get("retroactive")),
                })
    n_eval = len(dir_eval)
    aligned_n = sum(1 for x in dir_eval if x["aligned"])
    res["retroactive_direction_check"] = {
        "n_flags": n_eval,
        "aligned": aligned_n,
        "aligned_rate": round(aligned_n / n_eval, 3) if n_eval else None,
        "by_direction": {k: {
            "n": sum(1 for x in dir_eval if x["direction"] == k),
            "aligned": sum(1 for x in dir_eval if x["direction"] == k and x["aligned"]),
        } for k in ("for_favorite", "against_favorite")},
        "by_priced_in": {k: {
            "n": sum(1 for x in dir_eval if x["priced_in"] == k),
            "aligned": sum(1 for x in dir_eval if x["priced_in"] == k and x["aligned"]),
        } for k in ("likely", "unlikely", "unknown")},
        "caveat": "全部为赛后补录(retroactive)，存在回忆偏差，只验证流程，不作前瞻证据",
    }

    # 12-18 前瞻样本盘点（待结算后评估）
    fl18 = load_intel("2026-12-18")
    by_match18 = collections.defaultdict(lambda: {"n": 0, "for_fav": 0, "against_fav": 0,
                                                  "unknown": 0, "likely": 0, "confirmed": 0})
    for f in fl18:
        x = by_match18[f["num"]]
        x["n"] += 1
        if f.get("direction") == "for_favorite":
            x["for_fav"] += 1
        elif f.get("direction") == "against_favorite":
            x["against_fav"] += 1
        if f.get("priced_in") == "unknown":
            x["unknown"] += 1
        if f.get("priced_in") == "likely":
            x["likely"] += 1
        if f.get("confidence") == "confirmed":
            x["confirmed"] += 1
    res["prospective_2026_12_18"] = {
        "n_flags": len(fl18), "n_matches": len({f["num"] for f in fl18}),
        "by_match": {k: dict(v) for k, v in sorted(by_match18.items())},
        "status": "待 12-18 结算后，与 12-16/17 补录样本分开统计；至少积累 50+ 场前瞻标记再做检验",
    }

    # 代理回测：赛程密度（休息天数）—— 用 fd_cache 全样本（市场收盘 p）
    d = load_fd()
    y = d["y"].to_numpy()
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    n = len(d)
    # 计算两队休息天数（与 r2 相同逻辑）
    last = {}
    rest_h, rest_a = np.full(n, np.nan), np.full(n, np.nan)
    dtv = d["dt"].to_numpy()
    for i in range(n):
        h, a = d.at[i, "HomeTeam"], d.at[i, "AwayTeam"]
        if h in last:
            rest_h[i] = (dtv[i] - last[h]) / np.timedelta64(1, "D")
        if a in last:
            rest_a[i] = (dtv[i] - last[a]) / np.timedelta64(1, "D")
        last[h] = dtv[i]; last[a] = dtv[i]
    fav = p_close.argmax(axis=1)
    fav_is_home = fav == 0
    fav_rest = np.where(fav_is_home, rest_h, np.where(fav == 2, rest_a, np.nan))
    fav_hit = (fav == y).astype(float)
    valid = np.isfinite(fav_rest) & np.isfinite(p_close.max(axis=1))
    # 分组：热门休息 ≤3 天（密集）/ 4-6 / ≥7
    rows = []
    for name, m in [("≤3天", valid & (fav_rest <= 3)),
                    ("4-6天", valid & (fav_rest > 3) & (fav_rest <= 6)),
                    ("≥7天", valid & (fav_rest >= 7))]:
        if m.sum() == 0:
            continue
        act = fav_hit[m].mean()
        imp = p_close.max(axis=1)[m].mean()
        rows.append({"fav_rest": name, "n": int(m.sum()),
                     "actual_fav_hit": round(float(act), 4),
                     "implied_close": round(float(imp), 4),
                     "gap_pp": round(float((act - imp) * 100), 2),
                     "z": z_calib(act, imp, int(m.sum()))})
    res["proxy_schedule_fd_full"] = rows

    # 12-18 前瞻（按当前 p_close 无法算，标记待结算）
    save("r5_intel.json", res)


if __name__ == "__main__":
    main()
