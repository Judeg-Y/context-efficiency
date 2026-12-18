#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方向④：投注结构层回测
- 抽水对比：竞彩 vs football-data 各机构（开盘/收盘/交易所/亚盘/大小球）
- 串关长度 k=1..8 的理论 EV 与历史实现 ROI（竞彩 2015 场；fd test）
- 策略过滤（热门/冷门/概率段/赔率漂移/机构分歧/跨市场）是否有正 EV
- 低抽水市场镜像：同一批预测换到交易所赔率，EV 差多少
"""
import sys, pathlib, math, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from common import (load_fd, devig3_vec, devig2_vec, metrics, save, split_idx, ROOT, OUT)


def load_jc():
    rows = []
    for line in (ROOT / "audit" / "std_dataset.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows


def overround3(h, d, a):
    return (1 / h + 1 / d + 1 / a) - 1


def bet_stats(o, p, y_idx, sel):
    """sel: bool mask; o(赔率), p(概率), y_idx 实际结果索引"""
    if sel.sum() == 0:
        return None
    picked = (p[sel].argmax(axis=1)) if p.ndim == 2 else None
    if p.ndim == 2:
        pp = p[sel].max(axis=1)
        oo = np.take_along_axis(o[sel], picked[:, None], axis=1)[:, 0]
        hit = (picked == y_idx[sel]).astype(float)
    else:
        oo, hit = o[sel], (p[sel] == y_idx[sel]).astype(float)
        pp = None
    ret = oo * hit - 1
    mean = ret.mean()
    sd = ret.std(ddof=1)
    t = mean / (sd / math.sqrt(len(ret))) if sd > 0 else None
    return {"n": int(sel.sum()), "hit": round(float(hit.mean()), 4),
            "implied": round(float(pp.mean()), 4) if pp is not None else None,
            "roi": round(float(mean), 4),
            "t": round(float(t), 2) if t is not None else None}


def main():
    res = {}
    # ---------------- A. 竞彩 ----------------
    jc = load_jc()
    n = len(jc)
    o_jc = np.array([[r["odds"]["H"], r["odds"]["D"], r["odds"]["A"]] for r in jc], dtype=float)
    p_jc = np.array([[r["p_official"]["H"], r["p_official"]["D"], r["p_official"]["A"]] for r in jc], dtype=float)
    ymap = {"H": 0, "D": 1, "A": 2}
    y_jc = np.array([ymap[r["label_plain"]] for r in jc])
    ov = (1 / o_jc).sum(axis=1) - 1
    res["jingcai"] = {
        "n": n,
        "mean_overround": round(float(ov.mean()), 4),
        "per_leg_implied_return": round(float((p_jc * o_jc).sum(axis=1).mean()), 4),
        "single_top1": bet_stats(o_jc, p_jc, y_jc, np.ones(n, bool)),
    }
    # 概率段
    buckets = [(0.3, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.9)]
    top_p = p_jc.max(axis=1)
    seg = []
    for lo, hi in buckets:
        s = (top_p > lo) & (top_p <= hi)
        st = bet_stats(o_jc, p_jc, y_jc, s)
        if st:
            st["range"] = f"{int(lo*100)}-{int(hi*100)}%"
            seg.append(st)
    res["jingcai"]["by_prob_bucket"] = seg

    # 按 bday 组 8 串 1 / k 串 1（每日取概率最高 k 场）
    by_day = {}
    for i, r in enumerate(jc):
        by_day.setdefault(r["bday"], []).append(i)
    par = []
    for k in range(1, 9):
        odds_prod, wins, evs, hits_sum = [], [], [], []
        for bday, ids in by_day.items():
            if len(ids) < k:
                continue
            ids = sorted(ids, key=lambda i: -p_jc[i].max())[:k]
            prod = 1.0
            win = 1
            ev = 1.0
            for i in ids:
                pick = int(p_jc[i].argmax())
                prod *= o_jc[i, pick]
                ev *= p_jc[i, pick] * o_jc[i, pick]
                if y_jc[i] != pick:
                    win = 0
            odds_prod.append(prod)
            wins.append(win)
            evs.append(ev - 1)
            hits_sum.append(k - sum(1 for i in ids if y_jc[i] != p_jc[i].argmax()))
        if not wins:
            continue
        odds_prod = np.array(odds_prod); wins = np.array(wins)
        ret = wins * odds_prod - 1
        par.append({"legs": k, "n_periods": len(wins),
                    "all_hit_rate": round(float(wins.mean()), 4),
                    "median_odds": round(float(np.median(odds_prod)), 1),
                    "mean_odds": round(float(odds_prod.mean()), 1),
                    "theoretical_ev": round(float(np.mean(evs)), 4),
                    "realized_roi": round(float(ret.mean()), 4)})
    res["jingcai"]["parlay_by_legs"] = par

    # ---------------- B. football-data 收盘 ----------------
    d = load_fd()
    y = d["y"].to_numpy()
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    o_close = d[["AvgCH", "AvgCD", "AvgCA"]].to_numpy(dtype=float)
    p_open = devig3_vec(d["AvgH"], d["AvgD"], d["AvgA"])
    n_fd = len(d)
    idx_tr, idx_va, idx_te = split_idx(n_fd)
    te = np.zeros(n_fd, bool); te[idx_te] = True

    ov_close = (1 / o_close).sum(axis=1) - 1
    ov_open = (1 / d[["AvgH", "AvgD", "AvgA"]].to_numpy(dtype=float)).sum(axis=1) - 1

    # 市场抽水对比
    vig = {
        "竞彩": round(float(ov.mean()), 4),
        "fd_开盘Avg": round(float(ov_open.mean()), 4),
        "fd_收盘Avg": round(float(ov_close.mean()), 4),
        "fd_收盘B365": round(float(overround3(d["B365CH"], d["B365CD"], d["B365CA"]).mean()), 4),
        "fd_收盘BFE交易所": round(float(overround3(d["BFECH"], d["BFECD"], d["BFECA"]).mean()), 4),
        "fd_收盘Max": round(float(overround3(d["MaxCH"], d["MaxCD"], d["MaxCA"]).mean()), 4),
    }
    # 大小球/亚盘 2 路抽水
    try:
        vig["fd_收盘OU2.5"] = round(float((1 / d["AvgC>2.5"] + 1 / d["AvgC<2.5"]).mean() - 1), 4)
        vig["fd_收盘AH"] = round(float((1 / d["AvgCAHH"] + 1 / d["AvgCAHA"]).mean() - 1), 4)
    except Exception:
        pass
    res["vig_comparison"] = vig

    # 收盘 test 上：热门单注
    res["fd_close_test"] = {
        "top1": bet_stats(o_close, p_close, y, te),
    }
    seg = []
    tp = p_close.max(axis=1)
    for lo, hi in buckets:
        s = te & (tp > lo) & (tp <= hi)
        st = bet_stats(o_close, p_close, y, s)
        if st:
            st["range"] = f"{int(lo*100)}-{int(hi*100)}%"
            seg.append(st)
    res["fd_close_test"]["by_prob_bucket"] = seg

    # 冷门（赔率最高）
    dog = o_close.argmax(axis=1)
    o_dog = o_close[np.arange(n_fd), dog]
    hit_dog = (dog == y).astype(float)
    ret_dog = o_dog * hit_dog - 1
    res["fd_close_test"]["underdog"] = {
        "n": int(te.sum()), "hit": round(float(hit_dog[te].mean()), 4),
        "roi": round(float(ret_dog[te].mean()), 4),
        "t": round(float(ret_dog[te].mean() / (ret_dog[te].std(ddof=1) / math.sqrt(te.sum()))), 2),
    }

    # 过滤策略（收盘 test）：漂移、机构分歧、跨市场
    drift = p_close - p_open
    fav = p_close.argmax(axis=1)
    drift_fav = drift[np.arange(n_fd), fav]
    # 分歧
    book_probs = []
    for b in ["B365", "BFD", "BV", "BW", "PP", "SKB", "BFE"]:
        cols = [f"{b}CH", f"{b}CD", f"{b}CA"]
        if all(c in d.columns for c in cols):
            book_probs.append(devig3_vec(d[cols[0]], d[cols[1]], d[cols[2]]))
    B = np.stack(book_probs, axis=0)
    disp = np.nanmean(np.nanstd(B, axis=0), axis=1)
    q_disp = np.nanpercentile(disp[idx_te], 50)
    # 跨市场：亚盘隐含主胜 vs 1x2 主胜
    p_ah = devig2_vec(d["AvgCAHH"], d["AvgCAHA"])
    cross_home = p_ah[:, 0] - p_close[:, 0]

    strategies = {
        "always_top1": np.ones(n_fd, bool),
        "fav_drift_up_gt2pp": te & (drift_fav > 0.02),
        "fav_drift_down_gt2pp": te & (drift_fav < -0.02),
        "fav_low_disp": te & (disp <= q_disp),
        "fav_high_disp": te & (disp > q_disp),
        "home_when_ah_gt_1x2_3pp": te & (cross_home > 0.03),
        "away_when_ah_gt_1x2_3pp": te & (cross_home < -0.03),
    }
    strat_res = {}
    for name, s in strategies.items():
        if name == "always_top1":
            s = te
        st = bet_stats(o_close, p_close, y, s)
        if st:
            strat_res[name] = st
    res["fd_close_test"]["strategies"] = strat_res

    # k 串 1 在 fd test 上（按日期取 top-k）
    test_dates = sorted(d.loc[idx_te, "dt"].unique())
    par_fd = []
    for k in range(1, 9):
        prods, wins, evs = [], [], []
        for dt in test_dates:
            ids = np.where((d["dt"].to_numpy() == dt) & te)[0]
            if len(ids) < k:
                continue
            ids = ids[np.argsort(-p_close[ids].max(axis=1))[:k]]
            prod = 1.0; win = 1; ev = 1.0
            for i in ids:
                pick = int(p_close[i].argmax())
                prod *= o_close[i, pick]
                ev *= p_close[i, pick] * o_close[i, pick]
                if y[i] != pick:
                    win = 0
            prods.append(prod); wins.append(win); evs.append(ev - 1)
        if not wins:
            continue
        prods = np.array(prods); wins = np.array(wins)
        ret = wins * prods - 1
        par_fd.append({"legs": k, "n_periods": len(wins),
                       "all_hit_rate": round(float(wins.mean()), 4),
                       "mean_odds": round(float(prods.mean()), 1),
                       "theoretical_ev": round(float(np.mean(evs)), 4),
                       "realized_roi": round(float(ret.mean()), 4)})
    res["fd_close_test"]["parlay_by_legs"] = par_fd

    # 低抽水镜像：同一批 top1 pick 在不同赔率下的 EV（理论）
    mirror = {}
    for label, o_alt in [("Avg收盘(7.6%)", o_close),
                         ("BFE交易所(0.8%)", d[["BFECH", "BFECD", "BFECA"]].to_numpy(dtype=float)),
                         ("B365收盘(7.2%)", d[["B365CH", "B365CD", "B365CA"]].to_numpy(dtype=float))]:
        oo = o_alt[np.arange(n_fd), fav]
        ev = p_close[np.arange(n_fd), fav] * oo - 1
        mirror[label] = {"mean_single_ev": round(float(ev[idx_te].mean()), 4),
                         "implied_8leg_ev": round(float((1 + ev[idx_te].mean()) ** 8 - 1), 4)}
    res["low_vig_mirror"] = mirror

    save("r4_betting_structure.json", res)


if __name__ == "__main__":
    main()
