#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方向②：独立基本面数据回测
- 用历史比赛构造赛前特征（严格只用该场之前的信息）：
  EWMA xG/被xG、射门/射正、积分、休息天数差、Elo
- 回测：基本面单独预测 vs 市场；市场+基本面 是否优于 市场
数据：fd_cache 2770 场（含 HxG/AxG/射门/休息日程）
"""
import sys, pathlib, math
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from common import (load_fd, devig3_vec, metrics, paired_boot, brier_multi,
                    save, split_idx, N_TRAIN, N_VAL, OUT)

FEATS = ["xg_for_diff", "xg_against_diff", "shots_for_diff", "sot_for_diff",
         "pts_diff", "rest_diff", "elo_diff", "xg_net_diff"]


def build_features(d):
    teams = {}
    elo = {}
    rows = []

    def get(t, k, default=0.0):
        return teams.get(t, {}).get(k, default)

    for _, g in d.groupby("dt", sort=True):
        # 先为当日所有比赛算特征（只用此前历史）
        day_feats = {}
        for i, r in g.iterrows():
            h, a = r["HomeTeam"], r["AwayTeam"]
            # EWMA 更新只存已有
            feats = {}
            for side, team in (("h", h), ("a", a)):
                st = teams.get(team, {})
                for k in ("xg_for", "xg_against", "shots_for", "shots_against",
                          "sot_for", "sot_against", "pts"):
                    feats[f"{side}_{k}"] = st.get(k, np.nan)
                last = st.get("last_dt")
                feats[f"{side}_rest"] = np.nan if last is None else (r["dt"] - last).days
                feats[f"{side}_elo"] = elo.get(team, 1500.0)
                feats[f"{side}_n"] = st.get("n", 0)
            day_feats[i] = feats

        # 再统一更新当日比赛到历史（避免同日互相泄漏）
        for i, r in g.iterrows():
            f = day_feats[i]
            h, a = r["HomeTeam"], r["AwayTeam"]
            hg, ag = float(r["FTHG"]), float(r["FTAG"])
            hxg, axg = float(r["HxG"]), float(r["AxG"])
            hs, as_ = float(r["HS"]), float(r["AS"])
            hst, ast = float(r["HST"]), float(r["AST"])
            hpts = 3 if hg > ag else (1 if hg == ag else 0)
            apts = 3 if ag > hg else (1 if hg == ag else 0)
            for team, side in ((h, "h"), (a, "a")):
                st = teams.setdefault(team, {"n": 0})
                decay = 0.80
                def upd(k, v):
                    old = st.get(k, np.nan)
                    st[k] = v if (old is None or np.isnan(old)) else decay * old + (1 - decay) * v
                upd("xg_for", hxg if side == "h" else axg)
                upd("xg_against", axg if side == "h" else hxg)
                upd("shots_for", hs if side == "h" else as_)
                upd("shots_against", as_ if side == "h" else hs)
                upd("sot_for", hst if side == "h" else ast)
                upd("sot_against", ast if side == "h" else hst)
                upd("pts", hpts if side == "h" else apts)
                st["n"] = st.get("n", 0) + 1
                st["last_dt"] = r["dt"]
            # Elo 更新
            eh, ea = elo.get(h, 1500.0), elo.get(a, 1500.0)
            exp_h = 1.0 / (1.0 + 10 ** (-((eh + 60) - ea) / 400.0))
            sh = 1.0 if hg > ag else (0.5 if hg == ag else 0.0)
            K = 20.0
            elo[h] = eh + K * (sh - exp_h)
            elo[a] = ea + K * ((1 - sh) - (1 - exp_h))

        # 生成特征行
        for i, r in g.iterrows():
            f = day_feats[i]
            out = {"idx": i, "dt": r["dt"], "Div": r["Div"],
                   "home": r["HomeTeam"], "away": r["AwayTeam"], "y": r["y"],
                   "n_hist_min": min(f["h_n"], f["a_n"])}
            out["xg_for_diff"] = f["h_xg_for"] - f["a_xg_for"]
            out["xg_against_diff"] = f["h_xg_against"] - f["a_xg_against"]
            out["xg_net_diff"] = (f["h_xg_for"] - f["h_xg_against"]) - (f["a_xg_for"] - f["a_xg_against"])
            out["shots_for_diff"] = f["h_shots_for"] - f["a_shots_for"]
            out["sot_for_diff"] = f["h_sot_for"] - f["a_sot_for"]
            out["pts_diff"] = f["h_pts"] - f["a_pts"]
            out["rest_diff"] = f["h_rest"] - f["a_rest"]
            out["elo_diff"] = f["h_elo"] - f["a_elo"]
            rows.append(out)
    df = pd.DataFrame(rows).sort_values("idx").reset_index(drop=True)
    return df


def fit_lr(X, y, tr_mask, va_mask, Cs=(0.003, 0.01, 0.03, 0.1, 0.3, 1.0)):
    mu = np.nanmean(X[tr_mask], axis=0)
    sd = np.nanstd(X[tr_mask], axis=0) + 1e-9
    Xs = (X - mu) / sd
    Xs = np.where(np.isfinite(Xs), Xs, 0.0)
    best = None
    for C in Cs:
        clf = LogisticRegression(C=C, max_iter=3000)
        clf.fit(Xs[tr_mask], y[tr_mask])
        pv = clf.predict_proba(Xs[va_mask])
        bv = brier_multi(pv, y[va_mask]).mean()
        if best is None or bv < best[0]:
            best = (bv, C, clf, Xs)
    return best[1], best[2], best[3]


def main():
    d = load_fd()
    y_all = d["y"].to_numpy()
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    feat = build_features(d)
    n = len(d)
    # 只保留有至少 3 场历史的（减少噪声），其余用 0 缺失
    df = feat.set_index("idx").reindex(range(n)).reset_index()
    avail = (df["n_hist_min"].to_numpy() >= 3) & np.isfinite(df["xg_for_diff"].to_numpy())
    print("特征可用场次:", int(avail.sum()), "/", n)

    idx_tr, idx_va, idx_te = split_idx(n)
    res = {"data": {"n": n, "n_feature_avail": int(avail.sum())}}

    # 同一子集上比较，避免样本不同
    tr = np.zeros(n, dtype=bool); tr[idx_tr] = True
    va = np.zeros(n, dtype=bool); va[idx_va] = True
    te = np.zeros(n, dtype=bool); te[idx_te] = True
    tr &= avail; va &= avail; te &= avail

    res["subset_test_market"] = metrics(p_close, y_all, np.where(te)[0])
    print("市场基准(同子集 test):", res["subset_test_market"])

    Xf = df[FEATS].to_numpy(dtype=float)
    # 1) 基本面单独
    C1, clf1, Xsf = fit_lr(Xf, y_all, tr, va)
    p1 = clf1.predict_proba(Xsf)
    res["fundamentals_only_test"] = metrics(p1, y_all, np.where(te)[0])
    res["fundamentals_only_test"]["C"] = C1
    print("基本面单独:", res["fundamentals_only_test"])

    # 2) 市场单独（LR）
    Xm = np.log(np.clip(p_close, 1e-9, 1))
    C2, clf2, Xsm = fit_lr(Xm, y_all, tr, va)
    p2 = clf2.predict_proba(Xsm)
    res["market_lr_test"] = metrics(p2, y_all, np.where(te)[0])
    res["market_lr_test"]["C"] = C2

    # 3) 市场 + 基本面
    Xmf = np.column_stack([Xm, Xf])
    C3, clf3, Xsmf = fit_lr(Xmf, y_all, tr, va)
    p3 = clf3.predict_proba(Xsmf)
    res["market_plus_fund_test"] = metrics(p3, y_all, np.where(te)[0])
    res["market_plus_fund_test"]["C"] = C3
    idx_te_avail = np.where(te)[0]
    diff = brier_multi(p3, y_all)[idx_te_avail] - brier_multi(p_close, y_all)[idx_te_avail]
    res["market_plus_fund_test"]["brier_delta_vs_market"] = paired_boot(diff)
    diff2 = brier_multi(p3, y_all)[idx_te_avail] - brier_multi(p2, y_all)[idx_te_avail]
    res["market_plus_fund_test"]["brier_delta_vs_market_lr"] = paired_boot(diff2)
    print("市场+基本面:", res["market_plus_fund_test"])

    # 系数（标准化，看方向/量级）
    coef = clf3.coef_
    res["coef_market_plus_fund"] = {
        "features": ["logpH", "logpD", "logpA"] + FEATS,
        "coef_mean_abs": [round(float(np.abs(coef[:, j]).mean()), 4) for j in range(coef.shape[1])],
    }

    # 4) 扩展窗口稳健性：从 40% 开始，每次用之前全部数据预测下一块 10%
    folds = []
    starts = [int(n * 0.4), int(n * 0.5), int(n * 0.6), int(n * 0.7), int(n * 0.8)]
    for s in starts:
        e = min(s + int(n * 0.1), n)
        tr_m = np.zeros(n, dtype=bool); tr_m[:s] = True
        tr_m &= avail
        te_m = np.zeros(n, dtype=bool); te_m[s:e] = True
        te_m &= avail
        if tr_m.sum() < 200 or te_m.sum() < 20:
            continue
        va_m = tr_m.copy()
        # 用 train 的最后 20% 当 val
        order = np.where(tr_m)[0]
        cut = order[int(len(order) * 0.8)]
        tr_fit = tr_m.copy(); tr_fit[cut:] = False
        va_fit = tr_m.copy(); va_fit[:cut] = False
        _, c_m, Xsm_ = fit_lr(Xm, y_all, tr_fit, va_fit)
        _, c_mf, Xsmf_ = fit_lr(Xmf, y_all, tr_fit, va_fit)
        pm = c_m.predict_proba(Xsm_)
        pmf = c_mf.predict_proba(Xsmf_)
        te_i = np.where(te_m)[0]
        b_m = brier_multi(pm, y_all)[te_i].mean()
        b_mf = brier_multi(pmf, y_all)[te_i].mean()
        b_raw = brier_multi(p_close, y_all)[te_i].mean()
        folds.append({"fold_start": s, "n_test": int(len(te_i)),
                      "brier_market": round(float(b_raw), 5),
                      "brier_market_lr": round(float(b_m), 5),
                      "brier_market_fund": round(float(b_mf), 5),
                      "delta_fund_minus_market": round(float(b_mf - b_raw), 5)})
    res["expanding_folds"] = folds
    if folds:
        res["expanding_mean_delta_fund_minus_market"] = round(
            float(np.mean([f["delta_fund_minus_market"] for f in folds])), 5)

    # 5) 单因子检验：休息天数 / xG（在全量 test 上分桶）
    te_i = np.where(te)[0]
    rest = df["rest_diff"].to_numpy(dtype=float)
    buckets = [(-np.inf, -3), (-3, -1), (-1, 1), (1, 3), (3, np.inf)]
    rest_rows = []
    for lo, hi in buckets:
        m = te_i[(rest[te_i] > lo) & (rest[te_i] <= hi)]
        if len(m) == 0:
            continue
        rest_rows.append({"rest_diff": f"({lo},{hi}]", "n": int(len(m)),
                          "brier_market": round(float(brier_multi(p_close, y_all)[m].mean()), 5),
                          "fav_hit": round(float((p_close[m].argmax(1) == y_all[m]).mean()), 4),
                          "implied": round(float(p_close[m].max(1).mean()), 4)})
    res["rest_buckets_test"] = rest_rows

    # 保存特征表供 r3 使用
    out_df = pd.DataFrame({"idx": range(n), "dt": d["dt"].values, "Div": d["Div"].values,
                           "y": y_all, "pH": p_close[:, 0], "pD": p_close[:, 1], "pA": p_close[:, 2],
                           "avail": avail})
    for c in FEATS + ["n_hist_min"]:
        out_df[c] = df[c].to_numpy()
    out_df.to_csv(OUT / "fund_df.csv", index=False)
    save("r2_fundamentals.json", res)


if __name__ == "__main__":
    main()
