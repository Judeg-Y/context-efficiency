#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
回测：竞彩「平」与「让球平」出现频率、赔率校准、投注回报
数据：
- audit/std_dataset.jsonl：竞彩 2015 场（官方胜平负赔率、goalLine、label_plain、label_handicap）
- audit/fd_cache：football-data 2770 场（独立样本，验证 平 / 热门赢1球 / 赢2球 频率）
- ledger/snapshots/*.json：竞彩让球盘（hhad）赔率样本（看让球平隐含概率）
"""
import sys, json, glob, pathlib, collections
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
from common import load_fd, devig3_vec, save, ROOT, OUT

CM = {"H": "主胜", "D": "平", "A": "客胜"}


def roi_stats(odds, hit):
    odds = np.asarray(odds, float); hit = np.asarray(hit, float)
    ret = odds * hit - 1
    return {"n": int(len(ret)), "hit": round(float(hit.mean()), 4),
            "roi": round(float(ret.mean()), 4),
            "t": round(float(ret.mean() / (ret.std(ddof=1) / np.sqrt(len(ret)) + 1e-12)), 2)}


def main():
    res = {}
    # ---------------- A. 竞彩 std_dataset ----------------
    rows = [json.loads(l) for l in (ROOT / "audit" / "std_dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    n = len(rows)
    plain = [r["label_plain"] for r in rows]
    hcap = [r["label_handicap"] for r in rows]
    lines = [str(r["goalLine"]) for r in rows]
    odds = [r["odds"] for r in rows]
    po = [r["p_official"] for r in rows]
    draw_hit = np.array([x == "D" for x in plain], float)
    hcap_hit = np.array([x == "D" for x in hcap], float)
    oddsD = np.array([o["D"] for o in odds], float)
    pD = np.array([p["D"] for p in po], float)
    p_fav = np.array([max(p.values()) for p in po], float)
    fav = [max(p, key=p.get) for p in po]

    res["jingcai"] = {
        "n": n,
        "plain_draw": {"n_draw": int(draw_hit.sum()), "rate": round(float(draw_hit.mean()), 4)},
        "hcap_draw": {"n_draw": int(hcap_hit.sum()), "rate": round(float(hcap_hit.mean()), 4)},
        "either_draw_or_hcap_draw": round(float(np.clip(draw_hit + hcap_hit, 0, 1).mean()), 4),
        "goalLine_dist": dict(collections.Counter(lines)),
    }
    # 按让球线
    by_line = {}
    for L in sorted(set(lines), key=lambda x: (-int(x) if x.lstrip("-").isdigit() else 0)):
        idx = [i for i in range(n) if lines[i] == L]
        by_line[L] = {"n": len(idx), "hcap_draw": round(float(hcap_hit[idx].mean()), 4),
                      "plain_draw": round(float(draw_hit[idx].mean()), 4)}
    res["jingcai"]["by_line"] = by_line

    # 按热门概率段：平、让球平、赔率/回报
    edges = [0, 0.40, 0.45, 0.50, 0.55, 0.60, 0.70, 1.01]
    segs = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        idx = np.where((p_fav > lo) & (p_fav <= hi))[0]
        if len(idx) == 0:
            continue
        segs.append({"fav_p": f"{int(lo*100)}-{int(hi*100)}%", "n": int(len(idx)),
                     "plain_draw_rate": round(float(draw_hit[idx].mean()), 4),
                     "hcap_draw_rate": round(float(hcap_hit[idx].mean()), 4),
                     "implied_draw": round(float(pD[idx].mean()), 4),
                     "draw_roi": round(float((oddsD[idx] * draw_hit[idx] - 1).mean()), 4)})
    res["jingcai"]["by_fav_prob"] = segs

    # 按平局隐含概率段：校准与买平 ROI
    edges_d = [0, 0.22, 0.25, 0.28, 0.31, 1.01]
    segd = []
    for lo, hi in zip(edges_d[:-1], edges_d[1:]):
        idx = np.where((pD > lo) & (pD <= hi))[0]
        if len(idx) == 0:
            continue
        segd.append({"implied_draw": f"{int(lo*100)}-{int(hi*100)}%", "n": int(len(idx)),
                     "actual_draw": round(float(draw_hit[idx].mean()), 4),
                     "avg_oddsD": round(float(oddsD[idx].mean()), 2),
                     "draw_roi": round(float((oddsD[idx] * draw_hit[idx] - 1).mean()), 4),
                     "t": round(float((oddsD[idx]*draw_hit[idx]-1).mean() /
                                      ((oddsD[idx]*draw_hit[idx]-1).std(ddof=1)/np.sqrt(len(idx)) + 1e-12)), 2)})
    res["jingcai"]["by_implied_draw"] = segd
    res["jingcai"]["draw_bet_all"] = roi_stats(oddsD, draw_hit)
    res["jingcai"]["hcap_draw_rate_by_fav"] = segs

    # ---------------- B. fd_cache 独立验证 ----------------
    d = load_fd()
    y = d["y"].to_numpy()
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    oD = d["AvgCD"].to_numpy(dtype=float)
    n2 = len(d)
    hg = d["FTHG"].to_numpy(dtype=float); ag = d["FTAG"].to_numpy(dtype=float)
    draw = (y == 1).astype(float)
    fav_idx = p_close.argmax(axis=1)
    margin_fav = np.where(fav_idx == 0, hg - ag, np.where(fav_idx == 2, ag - hg, 0.0))
    p_fav2 = p_close.max(axis=1)
    res["fd"] = {"n": n2, "draw_rate": round(float(draw.mean()), 4)}
    # 买平：整体与分段
    res["fd"]["draw_bet_all"] = roi_stats(oD, draw)
    segd2 = []
    for lo, hi in zip(edges_d[:-1], edges_d[1:]):
        m = (p_close[:, 1] > lo) & (p_close[:, 1] <= hi)
        if m.sum() == 0:
            continue
        segd2.append({"implied_draw": f"{int(lo*100)}-{int(hi*100)}%", "n": int(m.sum()),
                      "actual_draw": round(float(draw[m].mean()), 4),
                      "avg_oddsD": round(float(oD[m].mean()), 2),
                      "draw_roi": round(float((oD[m]*draw[m]-1).mean()), 4)})
    res["fd"]["draw_by_implied"] = segd2

    # 让球平 = 热门恰好赢 1 球 / 2 球，按热门概率段
    seg_h = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p_fav2 > lo) & (p_fav2 <= hi)
        if m.sum() == 0:
            continue
        hit1 = ((margin_fav == 1) & (fav_idx != 1)).astype(float)
        hit2 = ((margin_fav == 2) & (fav_idx != 1)).astype(float)
        seg_h.append({"fav_p": f"{int(lo*100)}-{int(hi*100)}%", "n": int(m.sum()),
                      "fav_win_by_1": round(float(hit1[m].mean()), 4),
                      "fav_win_by_2": round(float(hit2[m].mean()), 4),
                      "home_win_by_1": round(float(((hg == ag + 1)).astype(float)[m].mean()), 4),
                      "away_win_by_1": round(float(((ag == hg + 1)).astype(float)[m].mean()), 4)})
    res["fd"]["fav_margin_by_prob"] = seg_h
    fav_non_draw = fav_idx != 1
    res["fd"]["fav_win_by_1_all"] = round(float(((margin_fav == 1) & fav_non_draw).mean()), 4)
    res["fd"]["fav_win_by_2_all"] = round(float(((margin_fav == 2) & fav_non_draw).mean()), 4)
    res["fd"]["home_by_1_all"] = round(float((hg == ag + 1).mean()), 4)
    res["fd"]["away_by_1_all"] = round(float((ag == hg + 1).mean()), 4)

    # ---------------- C. 竞彩让球盘赔率（快照样本） ----------------
    snaps = []
    for f in sorted(glob.glob(str(ROOT / "ledger" / "snapshots" / "pool_*.json"))):
        try:
            s = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        for r in s.get("rows", []):
            hh = r.get("hhad") or {}
            if all(hh.get(k) for k in ("H", "D", "A")):
                q = [1.0 / hh[k] for k in ("H", "D", "A")]
                tot = sum(q)
                snaps.append({"line": str(hh.get("line")), "oddsD": float(hh["D"]),
                              "pD_devig": q[1] / tot,
                              "pD_raw": q[1]})
    if snaps:
        res["jingcai_hhad_snapshot"] = {
            "n_rows": len(snaps),
            "mean_oddsD": round(float(np.mean([x["oddsD"] for x in snaps])), 2),
            "median_oddsD": round(float(np.median([x["oddsD"] for x in snaps])), 2),
            "mean_pD_raw_implied": round(float(np.mean([x["pD_raw"] for x in snaps])), 4),
            "mean_pD_devig": round(float(np.mean([x["pD_devig"] for x in snaps])), 4),
            "by_line": {L: {"n": sum(1 for x in snaps if x["line"] == L),
                            "mean_oddsD": round(float(np.mean([x["oddsD"] for x in snaps if x["line"] == L])), 2),
                            "mean_pD_devig": round(float(np.mean([x["pD_devig"] for x in snaps if x["line"] == L])), 4)}
                        for L in sorted(set(x["line"] for x in snaps))},
        }

    save("r6_draw_hcap.json", res)
    print(json.dumps({k: v for k, v in res.items() if k != "jingcai_hhad_snapshot"}, ensure_ascii=False, indent=1)[:4000])
    if snaps:
        print("SNAPSHOT HHAD:", json.dumps(res["jingcai_hhad_snapshot"], ensure_ascii=False))


if __name__ == "__main__":
    main()
