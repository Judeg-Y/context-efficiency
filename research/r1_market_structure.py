#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
方向①：市场结构信息回测
- 开盘 vs 收盘赔率：谁更准；赔率漂移是否有继续方向性
- 跨市场：亚盘(AH)、大小球(O/U) 收盘信息是否有增量
- 机构分歧(dispersion)：是否代表错价或高不确定性
数据：audit/fd_cache 18 联赛 2770 场（时间顺序 60/20/20 切分）
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from common import (load_fd, devig3_vec, devig2_vec, clr, brier_multi, logloss_multi,
                    metrics, paired_boot, z_calib, save, split_idx)

CLOSE_BOOKS = ["B365C", "BFDC", "BVC", "BWC", "PPC", "SKBC", "MaxC", "BFEC"]
OPEN_BOOKS = ["B365", "BFD", "BV", "BW", "PP", "SKB", "Max", "BFE"]


def main():
    d = load_fd()
    n = len(d)
    y = d["y"].to_numpy()
    ok = (~d["y"].isna().to_numpy()) & (d["AvgCH"].notna().to_numpy()) & (d["AvgH"].notna().to_numpy())
    print("总场次", n, "有效", int(ok.sum()), "日期", d["dt"].min().date(), "→", d["dt"].max().date())

    p_open = devig3_vec(d["AvgH"], d["AvgD"], d["AvgA"])
    p_close = devig3_vec(d["AvgCH"], d["AvgCD"], d["AvgCA"])
    idx_tr, idx_va, idx_te = split_idx(n)
    res = {"data": {"n": n, "valid": int(ok.sum()),
                    "date_range": [str(d["dt"].min().date()), str(d["dt"].max().date())]}}

    # 1) 开盘 vs 收盘
    res["open_vs_close"] = {
        "open_test": metrics(p_open, y, idx_te),
        "close_test": metrics(p_close, y, idx_te),
    }
    dte = brier_multi(p_open, y)[idx_te] - brier_multi(p_close, y)[idx_te]
    res["open_vs_close"]["brier_open_minus_close"] = paired_boot(dte)
    print("开盘 vs 收盘 (test):", res["open_vs_close"])

    # 2) 机构分歧（收盘）
    book_probs = []
    for b in CLOSE_BOOKS:
        if all(f"{b}{s}" in d.columns for s in ("H", "D", "A")):
            pass
    # 列名是 B365CH/B365CD/B365CA 这类格式
    book_probs = []
    for b in ["B365", "BFD", "BV", "BW", "PP", "SKB", "BFE"]:
        cols = [f"{b}CH", f"{b}CD", f"{b}CA"]
        if all(c in d.columns for c in cols):
            book_probs.append(devig3_vec(d[cols[0]], d[cols[1]], d[cols[2]]))
    # MaxC 是三个独立列 MaxCH/MaxCD/MaxCA（已包含在 CLOSE_BOOKS 命名冲突中，单独处理）
    if all(c in d.columns for c in ("MaxCH", "MaxCD", "MaxCA")):
        book_probs.append(devig3_vec(d["MaxCH"], d["MaxCD"], d["MaxCA"]))
    B = np.stack(book_probs, axis=0)  # (K, N, 3)
    dispersion = np.nanmean(np.nanstd(B, axis=0), axis=1)
    rng_ = np.nanmean(np.nanmax(B, axis=0) - np.nanmin(B, axis=0), axis=1)

    # 3) 跨市场特征
    p_ou_close = devig2_vec(d["AvgC>2.5"], d["AvgC<2.5"])
    p_ou_open = devig2_vec(d["Avg>2.5"], d["Avg<2.5"])
    p_ah_close = devig2_vec(d["AvgCAHH"], d["AvgCAHA"])
    p_ah_open = devig2_vec(d["AvgAHH"], d["AvgAHA"])
    eps = 1e-9
    logit_over_c = np.log(np.clip(p_ou_close[:, 0], eps, 1 - eps) /
                          np.clip(p_ou_close[:, 1], eps, 1 - eps))
    logit_over_o = np.log(np.clip(p_ou_open[:, 0], eps, 1 - eps) /
                          np.clip(p_ou_open[:, 1], eps, 1 - eps))
    logit_ah_c = np.log(np.clip(p_ah_close[:, 0], eps, 1 - eps) /
                        np.clip(p_ah_close[:, 1], eps, 1 - eps))
    logit_ah_o = np.log(np.clip(p_ah_open[:, 0], eps, 1 - eps) /
                        np.clip(p_ah_open[:, 1], eps, 1 - eps))
    ah_line = pd.to_numeric(d["AHCh"], errors="coerce").to_numpy(dtype=float)
    ah_line_open = pd.to_numeric(d["AHh"], errors="coerce").to_numpy(dtype=float)

    drift = clr(p_close) - clr(p_open)
    drift_open_close = clr(p_close) - clr(p_open)

    # 4) 漂移方向校准（test）：热门方向漂移 vs 收盘隐含
    fav = p_close.argmax(axis=1)
    p_close_fav = p_close.max(axis=1)
    p_open_fav = p_open[np.arange(n), fav]
    delta_fav = (p_close_fav - p_open_fav) * 100  # pp
    hit_fav = (fav == y).astype(float)
    buckets = [(-np.inf, -5), (-5, -2), (-2, 0), (0, 2), (2, 5), (5, np.inf)]
    drift_rows = []
    te = idx_te[ok[idx_te]]
    for lo, hi in buckets:
        m = te[(delta_fav[te] > lo) & (delta_fav[te] <= hi)]
        if len(m) == 0:
            continue
        act = hit_fav[m].mean()
        imp = p_close_fav[m].mean()
        drift_rows.append({"delta_pp": f"({lo},{hi}]", "n": int(len(m)),
                           "actual_fav_hit": round(float(act), 4),
                           "implied_close": round(float(imp), 4),
                           "gap_pp": round(float((act - imp) * 100), 2),
                           "z": z_calib(act, imp, len(m))})
    res["drift_calibration_test"] = drift_rows

    # 5) 机构分歧分组（test）
    disp_rows = []
    q1, q2 = np.nanpercentile(dispersion[te], [33.3, 66.7])
    for name, m in [("低分歧", te[dispersion[te] <= q1]),
                    ("中分歧", te[(dispersion[te] > q1) & (dispersion[te] <= q2)]),
                    ("高分歧", te[dispersion[te] > q2])]:
        if len(m) == 0:
            continue
        act = hit_fav[m].mean()
        imp = p_close_fav[m].mean()
        disp_rows.append({"bucket": name, "n": int(len(m)),
                          "mean_dispersion": round(float(np.nanmean(dispersion[m])), 4),
                          "brier_close": round(float(brier_multi(p_close, y)[m].mean()), 5),
                          "actual_fav_hit": round(float(act), 4),
                          "implied_close": round(float(imp), 4),
                          "z": z_calib(act, imp, len(m))})
    res["dispersion_buckets_test"] = disp_rows

    # 6) 模型对比：市场基础 + 结构特征
    def build_matrix(kind):
        base = np.log(np.clip(p_close, 1e-9, 1))
        if kind == "market":
            return base
        if kind == "market_drift":
            return np.column_stack([base, drift])
        if kind == "market_struct":
            return np.column_stack([base, drift, logit_over_c, logit_over_o,
                                    logit_ah_c, logit_ah_o, ah_line, dispersion, rng_])
        if kind == "market_cross":
            return np.column_stack([base, logit_over_c, logit_ah_c, dispersion, rng_])

    def fit_eval(X, C):
        mu = np.nanmean(X[idx_tr], axis=0)
        sd = np.nanstd(X[idx_tr], axis=0) + 1e-9
        Xs = (X - mu) / sd
        # 缺失行用 0（标准化后均值）
        Xs = np.where(np.isfinite(Xs), Xs, 0.0)
        clf = LogisticRegression(C=C, max_iter=3000)
        clf.fit(Xs[idx_tr], y[idx_tr])
        return clf, Xs

    def best_model(kind):
        X = np.nan_to_num(build_matrix(kind), nan=0.0)
        best = None
        for C in (0.003, 0.01, 0.03, 0.1, 0.3, 1.0):
            clf, Xs = fit_eval(X, C)
            pv = clf.predict_proba(Xs[idx_va])
            bv = brier_multi(pv, y[idx_va]).mean()
            if best is None or bv < best[0]:
                best = (bv, C, clf, Xs)
        bv, C, clf, Xs = best
        pte = clf.predict_proba(Xs)
        m = metrics(pte, y, idx_te)
        diff = brier_multi(pte, y)[idx_te] - brier_multi(p_close, y)[idx_te]
        m["C"] = C
        m["test_brier_delta_vs_close"] = paired_boot(diff)
        return m, pte

    models = {}
    for kind in ("market", "market_drift", "market_cross", "market_struct"):
        m, _ = best_model(kind)
        models[kind] = m
        print(kind, m)
    res["models_test"] = models

    # 7) 收盘单家：AvgC vs B365C vs PPC vs BFEC（对比抽水/信息）
    single = {}
    for name, cols in [("AvgC", ("AvgCH", "AvgCD", "AvgCA")),
                       ("B365C", ("B365CH", "B365CD", "B365CA")),
                       ("PPC", ("PPCH", "PPCD", "PPCA")),
                       ("BFEC", ("BFECH", "BFECD", "BFECA")),
                       ("MaxC", ("MaxCH", "MaxCD", "MaxCA"))]:
        if all(c in d.columns for c in cols):
            pp = devig3_vec(d[cols[0]], d[cols[1]], d[cols[2]])
            mm = metrics(pp, y, idx_te)
            # 抽水
            with np.errstate(invalid="ignore"):
                ov = (1 / d[cols[0]] + 1 / d[cols[1]] + 1 / d[cols[2]]) - 1
            mm["overround_test"] = round(float(np.nanmean(ov.to_numpy(dtype=float)[idx_te])), 4)
            single[name] = mm
    res["closing_single_books_test"] = single
    print("single books", single)
    save("r1_market_structure.json", res)


if __name__ == "__main__":
    main()
