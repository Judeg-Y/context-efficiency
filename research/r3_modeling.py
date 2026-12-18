#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方向③：建模/融合方法回测
- 多分类逻辑回归（市场 / 市场+结构 / 市场+基本面 / 市场+结构+基本面）
- 梯度提升树（HistGradientBoosting）
- 校准检验（可靠性分桶、校准斜率）
- 时间顺序 60/20/20 + 扩展窗口
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from common import (load_fd, devig3_vec, devig2_vec, clr, brier_multi, logloss_multi,
                    metrics, paired_boot, save, split_idx, OUT, N_TRAIN, N_VAL)

FEATS = ["xg_for_diff", "xg_against_diff", "shots_for_diff", "sot_for_diff",
         "pts_diff", "rest_diff", "elo_diff", "xg_net_diff"]


def load_matrix():
    d = load_fd()
    fdf = pd.read_csv(OUT / "fund_df.csv")
    n = len(d)
    y = d["y"].to_numpy()
    p_open = devig3_vec(d["AvgH"], d["AvgD"], d["AvgA"])
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    drift = clr(p_close) - clr(p_open)
    p_ou = devig2_vec(d["AvgC>2.5"], d["AvgC<2.5"])
    p_ah = devig2_vec(d["AvgCAHH"], d["AvgCAHA"])
    eps = 1e-9
    logit_over = np.log(np.clip(p_ou[:, 0], eps, 1 - eps) / np.clip(p_ou[:, 1], eps, 1 - eps))
    logit_ah = np.log(np.clip(p_ah[:, 0], eps, 1 - eps) / np.clip(p_ah[:, 1], eps, 1 - eps))
    ah_line = pd.to_numeric(d["AHCh"], errors="coerce").to_numpy(dtype=float)
    book_probs = []
    for b in ["B365", "BFD", "BV", "BW", "PP", "SKB", "BFE"]:
        cols = [f"{b}CH", f"{b}CD", f"{b}CA"]
        if all(c in d.columns for c in cols):
            book_probs.append(devig3_vec(d[cols[0]], d[cols[1]], d[cols[2]]))
    for cols in [("MaxCH", "MaxCD", "MaxCA")]:
        if all(c in d.columns for c in cols):
            book_probs.append(devig3_vec(d[cols[0]], d[cols[1]], d[cols[2]]))
    B = np.stack(book_probs, axis=0)
    disp = np.nanmean(np.nanstd(B, axis=0), axis=1)
    rng_ = np.nanmean(np.nanmax(B, axis=0) - np.nanmin(B, axis=0), axis=1)

    Xm = np.log(np.clip(p_close, 1e-9, 1))
    Xs = np.column_stack([Xm, drift, logit_over, logit_ah, ah_line, disp, rng_])
    Xf = fdf[FEATS].to_numpy(dtype=float)
    avail = fdf["avail"].to_numpy(dtype=bool)
    return d, y, p_close, Xm, Xs, Xf, avail


def fit_lr_pick(X, y, tr, va, Cs=(0.003, 0.01, 0.03, 0.1, 0.3, 1.0)):
    mu = np.nanmean(X[tr], axis=0)
    sd = np.nanstd(X[tr], axis=0) + 1e-9
    Xs = np.where(np.isfinite((X - mu) / sd), (X - mu) / sd, 0.0)
    best = None
    for C in Cs:
        clf = LogisticRegression(C=C, max_iter=3000)
        clf.fit(Xs[tr], y[tr])
        bv = brier_multi(clf.predict_proba(Xs[va]), y[va]).mean()
        if best is None or bv < best[0]:
            best = (bv, C, clf, Xs)
    return best[1], best[2], best[3]


def rel_table(P, y, label):
    # 按最高概率分桶：预测均值 vs 实际命中
    q = P.max(axis=1)
    hit = (P.argmax(axis=1) == y).astype(float)
    edges = [(0.30, 0.40), (0.40, 0.50), (0.50, 0.60), (0.60, 0.70), (0.70, 0.85)]
    rows = []
    for lo, hi in edges:
        m = (q > lo) & (q <= hi)
        if m.sum() == 0:
            continue
        rows.append({"range": f"{int(lo*100)}-{int(hi*100)}%", "n": int(m.sum()),
                     "pred": round(float(q[m].mean()), 4),
                     "actual": round(float(hit[m].mean()), 4)})
    return rows


def main():
    d, y, p_close, Xm, Xs, Xf, avail = load_matrix()
    n = len(y)
    idx_tr, idx_va, idx_te = split_idx(n)
    tr = np.zeros(n, bool); tr[idx_tr] = True
    va = np.zeros(n, bool); va[idx_va] = True
    te = np.zeros(n, bool); te[idx_te] = True
    te_i = idx_te

    base_test = metrics(p_close, y, te_i)
    res = {"baseline_close_test": base_test}
    print("baseline", base_test)

    def run_lr(name, X, use_avail=False):
        t, v = tr.copy(), va.copy()
        if use_avail:
            t &= avail; v &= avail
        C, clf, Xsc = fit_lr_pick(X, y, t, v)
        P = clf.predict_proba(Xsc)
        m = metrics(P, y, te_i)
        diff = brier_multi(P, y)[te_i] - brier_multi(p_close, y)[te_i]
        m["C"] = C
        m["test_brier_delta_vs_close"] = paired_boot(diff)
        res[name] = m
        print(name, m)
        return P

    P_mkt = run_lr("lr_market", Xm)
    P_struct = run_lr("lr_market_struct", Xs)
    P_fund = run_lr("lr_market_fund", np.column_stack([Xm, Xf]), use_avail=True)
    P_all = run_lr("lr_market_struct_fund", np.column_stack([Xs, Xf]), use_avail=True)

    # HistGradientBoosting：在 train 上训练，val 选超参，test 评估
    Xall = np.column_stack([Xs, Xf])
    mu = np.nanmean(Xall[tr & avail], axis=0)
    sd = np.nanstd(Xall[tr & avail], axis=0) + 1e-9
    Xall_s = np.where(np.isfinite((Xall - mu) / sd), (Xall - mu) / sd, 0.0)
    best = None
    for depth in (2, 3, 4):
        for it in (100, 250):
            clf = HistGradientBoostingClassifier(max_depth=depth, max_iter=it,
                                                 learning_rate=0.05, l2_regularization=1.0,
                                                 random_state=0)
            clf.fit(Xall_s[tr & avail], y[tr & avail])
            pv = clf.predict_proba(Xall_s[va & avail])
            bv = brier_multi(pv, y[va & avail]).mean()
            if best is None or bv < best[0]:
                best = (bv, depth, it, clf)
    bv, depth, it, clf = best
    P_gb = clf.predict_proba(Xall_s)
    m = metrics(P_gb, y, te_i)
    diff = brier_multi(P_gb, y)[te_i] - brier_multi(p_close, y)[te_i]
    m["depth"], m["iter"] = depth, it
    m["test_brier_delta_vs_close"] = paired_boot(diff)
    res["histgb_all"] = m
    print("histgb", m)

    # 扩展窗口（LR：市场 vs 市场+全部特征）
    folds = []
    for s in (int(n * 0.4), int(n * 0.5), int(n * 0.6), int(n * 0.7), int(n * 0.8)):
        e = min(s + int(n * 0.1), n)
        t = np.zeros(n, bool); t[:s] = True; t &= avail
        te_m = np.zeros(n, bool); te_m[s:e] = True; te_m &= avail
        if t.sum() < 200 or te_m.sum() < 20:
            continue
        order = np.where(t)[0]
        cut = order[int(len(order) * 0.8)]
        t_fit = t.copy(); t_fit[cut:] = False
        v_fit = t.copy(); v_fit[:cut] = False
        _, c1, X1 = fit_lr_pick(Xm, y, t_fit, v_fit)
        _, c2, X2 = fit_lr_pick(Xall, y, t_fit, v_fit)
        p1 = c1.predict_proba(X1)
        p2 = c2.predict_proba(X2)
        ti = np.where(te_m)[0]
        folds.append({"start": s, "n_test": int(len(ti)),
                      "brier_market": round(float(brier_multi(p_close, y)[ti].mean()), 5),
                      "brier_lr_market": round(float(brier_multi(p1, y)[ti].mean()), 5),
                      "brier_lr_all": round(float(brier_multi(p2, y)[ti].mean()), 5)})
    res["expanding_folds"] = folds
    res["expanding_mean_delta_lr_all_minus_market"] = round(float(np.mean(
        [f["brier_lr_all"] - f["brier_market"] for f in folds])), 5)

    # 可靠性表
    res["reliability_test"] = {
        "close_market": rel_table(p_close[te_i], y[te_i], "close"),
        "lr_all": rel_table(P_all[te_i], y[te_i], "lr_all"),
    }
    save("r3_modeling.json", res)


if __name__ == "__main__":
    main()
