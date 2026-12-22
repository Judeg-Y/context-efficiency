"""每日取 8 场 → 指标复核拆成“适合 4 场 / 不适合 4 场”的历史回测。

流程：
1) 在测试期 2026-01-01~2026-12-20 每个有 >=8 场的业务日，按固定规则取 8 场：
   - first8: 当日原始顺序前 8 场
   - top8mkt: 当日市场热门概率最高的 8 场
2) 用训练期(2024-08~2025-12)拟合的指标模型给这 8 场打分；
3) 置信度最高的 4 场为“适合”，最低 4 场为“不适合”；
4) 对照赛果：适合组 vs 不适合组单腿命中、4场全中天占比、4串1 ROI/EV，并与市场置信度分组的 Top4 对比。
模型 A：12 指标 + 市场锚点；模型 B：纯指标（alpha=0，不使用市场概率）。
"""
import collections
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reverse_to_forward as rtf

ROOT = pathlib.Path(__file__).resolve().parents[2]


def softmax_rows(lp):
    return rtf.softmax(lp)


def eval_group(days_sel, score_fn, label):
    """days_sel: list of lists of rows (each len>=8; already selected 8).
    score_fn(rows)->array confidence and picks array; split top4/bottom4."""
    res = {"days": 0, "suit_hits": 0, "unsuit_hits": 0, "suit_all4": 0, "unsuit_all4": 0,
           "suit_profit": 0.0, "unsuit_profit": 0.0, "mkt_top4_hits": 0, "mkt_top4_all4": 0,
           "mkt_top4_profit": 0.0, "diff_per_day": []}
    for rs in days_sel:
        n = len(rs)
        probs = score_fn(rs)
        mp = softmax_rows(rtf.logp(rs))
        conf = probs.max(axis=1)
        pick = probs.argmax(axis=1)
        mconf = mp.max(axis=1)
        mpick = mp.argmax(axis=1)
        order = np.argsort(-conf)
        top, bot = order[:4], order[4:8]
        def stats(idx, picks):
            hits = sum(1 for i in idx if picks[i] == rs[i]["y"])
            odds = [rs[i][["oH", "oD", "oA"][picks[i]]] for i in idx]
            profit = math.prod(odds) if hits == 4 else 0.0
            return hits, profit
        sh, sp = stats(top, pick); uh, up = stats(bot, pick)
        morder = np.argsort(-mconf)[:4]
        mh, mpr = stats(morder, mpick)
        res["days"] += 1
        res["suit_hits"] += sh; res["unsuit_hits"] += uh
        res["suit_all4"] += (sh == 4); res["unsuit_all4"] += (uh == 4)
        res["suit_profit"] += sp; res["unsuit_profit"] += up
        res["mkt_top4_hits"] += mh; res["mkt_top4_all4"] += (mh == 4); res["mkt_top4_profit"] += mpr
        res["diff_per_day"].append((sh - uh) / 4.0)
    d = res["days"]
    out = {"label": label, "days": d}
    if d:
        out.update({
            "suit_hit": round(res["suit_hits"] / (4 * d) * 100, 2),
            "unsuit_hit": round(res["unsuit_hits"] / (4 * d) * 100, 2),
            "suit_all4_pct": round(res["suit_all4"] / d * 100, 2),
            "unsuit_all4_pct": round(res["unsuit_all4"] / d * 100, 2),
            "suit_roi": round((res["suit_profit"] / d - 1) * 100, 1),
            "unsuit_roi": round((res["unsuit_profit"] / d - 1) * 100, 1),
            "mkt_top4_hit": round(res["mkt_top4_hits"] / (4 * d) * 100, 2),
            "mkt_top4_all4_pct": round(res["mkt_top4_all4"] / d * 100, 2),
            "mkt_top4_roi": round((res["mkt_top4_profit"] / d - 1) * 100, 1),
        })
        arr = np.array(res["diff_per_day"])
        out["suit_minus_unsuit_pp_per_day"] = round(float(arr.mean() * 100), 2)
        out["diff_se_pp"] = round(float(arr.std(ddof=1) / math.sqrt(len(arr)) * 100), 2) if len(arr) > 1 else None
    return out


def main():
    rows = rtf.build_dials(rtf.load_rows())
    tr = [r for r in rows if r["date"] < "2026-01-01"]
    te = [r for r in rows if r["date"] >= "2026-01-01"]
    Xtr = np.array([r["feats"] for r in tr]); lp_tr = rtf.logp(tr); ytr = np.array([r["y"] for r in tr])
    params = rtf.fit(Xtr, lp_tr, ytr)
    # pure-dials model: alpha forced 0
    def fit_nomkt():
        X = Xtr  # 14 dims: bH,bD,beta (no alpha)
        y = ytr

        def f(p):
            s = np.zeros((len(y), 3)); s[:, 0] = p[0]; s[:, 1] = p[1]
            z = X @ p[2:]; s[:, 0] += z; s[:, 2] -= z
            pr = rtf.softmax(s)
            return -np.mean(np.log(np.clip(pr[np.arange(len(y)), y], 1e-12, 1))) + 1e-3 * np.sum(p[2:] ** 2)
        p0 = np.zeros(2 + X.shape[1])
        from scipy.optimize import minimize
        return minimize(f, p0, method="BFGS", options={"maxiter": 500}).x
    p_nomkt = fit_nomkt()

    def score_full(rs):
        X = np.array([r["feats"] for r in rs]); return rtf.softmax(rtf.scores(params, X, rtf.logp(rs)))

    def score_nomkt(rs):
        X = np.array([r["feats"] for r in rs])
        z = X @ p_nomkt[2:]
        s = np.zeros((len(rs), 3)); s[:, 0] = p_nomkt[0] + z; s[:, 1] = p_nomkt[1]; s[:, 2] -= z
        return rtf.softmax(s)

    byday = collections.defaultdict(list)
    for r in te:
        byday[r["date"]].append(r)
    days = [rs for d, rs in sorted(byday.items()) if len(rs) >= 8]
    print("test days with >=8 valid 1X2:", len(days), "avg matches", round(np.mean([len(x) for x in days]), 1))

    first8 = [rs[:8] for rs in days]
    top8m = [sorted(rs, key=lambda r: -max(r["pH"], r["pD"], r["pA"]))[:8] for rs in days]

    out = {}
    for selname, sel in [("first8", first8), ("top8mkt", top8m)]:
        print(f"\n== 选 8 规则: {selname} ==")
        for modelname, fn in [("模型A(12指标+市场)", score_full), ("模型B(纯指标,不看市场)", score_nomkt)]:
            r = eval_group(sel, fn, f"{selname} | {modelname}")
            out[f"{selname}_{modelname}"] = r
            print(json.dumps(r, ensure_ascii=False))
    (ROOT / "research/shadow/eight_split_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nsaved research/shadow/eight_split_result.json")


if __name__ == "__main__":
    main()
