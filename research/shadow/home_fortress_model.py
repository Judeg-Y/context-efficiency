"""主场龙影子模型：基于 12 项指标框架中“可历史回测”的部分，构建 3 分类概率并与市场基准做时间外验证。

数据：jc_cache/hist_long.json（竞彩官方赛果，2024-08-01 ~ 2026-12-20 分段抓取）。
只做研究，不进入正式预测/票/账本。

12 项指标映射（历史可得部分）：
 1 市场基准: 竞彩官方去水 log 概率（作为锚点/offset，alpha 可调）
 2 球队实力: 滚动 Elo 差
 3 主客场: 模型 home/draw 截距（+ Elo 更新含主场优势 60）
 4 主场龙: 主队近 5 个主场 PPG + 当前主场连续不败场次
 5 客场虫: 客队近 5 个客场 PPG + 当前客场连续不胜场次
 6 历史交锋: 同球场同对手历史 PPG（平滑先验）
 7 休整/赛程: 双方距上一场的休息天数差
 8 近期状态: 双方近 5 场整体 PPG 差
 9 盘口强度: 已包含在市场基准中
 10 联赛环境/场地: 暂无历史数据 -> 未入模
 11 天气(风/雨/温): 暂无历史数据 -> 未入模（后续影子采集）
 12 伤停/首发/战意/突发新闻: 暂无历史数据 -> 未入模（后续影子采集）

模型：softmax(alpha*ln(p_market) + [bH,bD,0] + [z,-z for A] 对称主场优势项)
其中 z = beta · 标准化特征（正值表示利好主队）。
训练：2024-08-01 ~ 2025-12-31；测试：2026-01-01 ~ 2026-12-20（严格时间外）。
"""
import collections
import json
import math
import pathlib
from datetime import date

import numpy as np
from scipy.optimize import minimize

ROOT = pathlib.Path(__file__).resolve().parents[2]
CACHE = ROOT / "jc_cache/hist_long.json"
FEATURES = [
    "elo_diff/100", "home_ppg5_centered", "home_unbeaten_streak/5",
    "away_ppg5_inverted", "away_winless_streak/5", "rest_diff/5",
    "h2h_home_edge", "form_ppg_diff",
]


def load_rows():
    raw = json.loads(CACHE.read_text(encoding="utf-8"))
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
            rows.append({
                "date": r["matchDate"], "hid": r["homeTeamId"], "aid": r["awayTeamId"],
                "home": r["homeTeam"], "away": r["awayTeam"], "score": r["sectionsNo999"],
                "lab": lab, "y": {"H": 0, "D": 1, "A": 2}[lab],
                "pH": p["H"], "pD": p["D"], "pA": p["A"],
                "oH": o["H"], "oD": o["D"], "oA": o["A"],
            })
        except Exception:
            continue
    rows.sort(key=lambda x: x["date"])
    return rows


def to_date(s):
    y, m, d = map(int, s.split("-"))
    return date(y, m, d)


def add_features(rows):
    elo = collections.defaultdict(lambda: 1500.0)
    # team histories: list of (date, ppg_or_points, gd, is_home)
    hist = collections.defaultdict(list)
    pair_hist = collections.defaultdict(list)  # (hid,aid)->list pts for home team
    last_date = {}
    by_date = collections.defaultdict(list)
    for r in rows:
        by_date[r["date"]].append(r)
    out = []
    for d in sorted(by_date):
        dd = to_date(d)
        for r in by_date[d]:
            h, a = r["hid"], r["aid"]
            # Elo
            ed = elo[h] - elo[a]
            # home team home form
            hh = [x for x in hist[h] if x[3]]
            ah = [x for x in hist[a] if not x[3]]
            h_ppg = np.mean([x[1] for x in hh[-5:]]) if hh else 1.4
            a_ppg = np.mean([x[1] for x in ah[-5:]]) if ah else 1.1
            # streaks from hist order
            h_st = 0
            for x in reversed(hist[h]):
                if not x[3]:
                    continue
                if x[1] >= 1:  # point >=1 => H/D at home? point>=1 also away draw; only home matches filtered; win=3/draw=1
                    h_st += 1
                else:
                    break
            a_st = 0
            for x in reversed(hist[a]):
                if x[3]:
                    continue
                if x[1] < 3:  # away not winning (0 or 1)
                    a_st += 1
                else:
                    break
            # rest
            rh = (dd - last_date[h]).days if h in last_date else 7
            ra = (dd - last_date[a]).days if a in last_date else 7
            rh = min(max(rh, 2), 14); ra = min(max(ra, 2), 14)
            # h2h same venue
            ph = pair_hist[(h, a)]
            h2h_edge = ((sum(ph) + 1.4 * 3) / (len(ph) + 3)) - 1.4
            # overall form ppg last 5
            hf = np.mean([x[1] for x in hist[h][-5:]]) if hist[h] else 1.3
            af = np.mean([x[1] for x in hist[a][-5:]]) if hist[a] else 1.3
            feats = [
                ed / 100.0, h_ppg - 1.4, min(h_st, 10) / 5.0,
                (1.1 - a_ppg), min(a_st, 10) / 5.0, (rh - ra) / 5.0,
                h2h_edge, hf - af,
            ]
            x = dict(r)
            x.update({"elo_diff": ed, "h_ppg5": h_ppg, "h_streak": h_st, "a_ppg5": a_ppg,
                      "a_streak": a_st, "rest_diff": rh - ra, "h2h_n": len(ph),
                      "h2h_edge": h2h_edge, "form_diff": hf - af, "feats": feats})
            out.append(x)
        # update after date (no leakage)
        for r in by_date[d]:
            h, a = r["hid"], r["aid"]
            hg, ag = map(int, r["score"].split(":"))
            if r["lab"] == "H":
                sh, sa = 1.0, 0.0
            elif r["lab"] == "D":
                sh, sa = 0.5, 0.5
            else:
                sh, sa = 0.0, 1.0
            eh = 1 / (1 + 10 ** ((elo[a] - elo[h] - 60) / 400))
            K = 20.0
            elo[h] += K * (sh - eh)
            elo[a] += K * (sa - (1 - eh))
            ph, pa = (3, 0) if r["lab"] == "H" else ((1, 1) if r["lab"] == "D" else (0, 3))
            gd = hg - ag
            hist[h].append((to_date(r["date"]), ph, gd, True))
            hist[a].append((to_date(r["date"]), pa, -gd, False))
            pair_hist[(h, a)].append(ph)
            last_date[h] = to_date(r["date"]); last_date[a] = to_date(r["date"])
            # also update aggregate hist order for streak logic: hist list is chronological per team
    return out


def softmax(s):
    s = s - np.max(s)
    e = np.exp(s)
    return e / e.sum()


def predict(params, X, logp):
    alpha = params[0]
    b = np.array([params[1], params[2], 0.0])
    beta = params[3:]
    z = X @ beta
    s = alpha * logp + b
    s[:, 0] += z
    s[:, 2] -= z
    return s


def fit_model(Xtr, logptr, ytr, lam=1e-3):
    n = len(ytr)
    onehot = np.eye(3)[ytr]

    def loss(params):
        s = predict(params, Xtr, logptr)
        s = s - s.max(axis=1, keepdims=True)
        p = np.exp(s)
        p /= p.sum(axis=1, keepdims=True)
        ll = -np.mean(np.log(np.clip(p[np.arange(n), ytr], 1e-12, 1)))
        return ll + lam * np.sum(params[3:] ** 2) + 0.1 * lam * np.sum(params[1:3] ** 2)

    p0 = np.zeros(3 + Xtr.shape[1]); p0[0] = 1.0
    res = minimize(loss, p0, method="BFGS", options={"maxiter": 500})
    return res.x


def probs_from_scores(scores):
    s = scores - scores.max(axis=1, keepdims=True)
    p = np.exp(s)
    return p / p.sum(axis=1, keepdims=True)


def metrics(probs, y, odds3):
    n = len(y)
    onehot = np.eye(3)[y]
    ll = float(-np.mean(np.log(np.clip(probs[np.arange(n), y], 1e-12, 1))))
    brier = float(np.mean(np.sum((probs - onehot) ** 2, axis=1)))
    return ll, brier


def main():
    rows = add_features(load_rows())
    print("rows", len(rows), rows[0]["date"], rows[-1]["date"])
    test_start = "2026-01-01"
    tr = [r for r in rows if r["date"] < test_start]
    te = [r for r in rows if r["date"] >= test_start]
    print("train", len(tr), "test", len(te))
    Xtr_raw = np.array([r["feats"] for r in tr], dtype=float)
    mu, sd = Xtr_raw.mean(0), Xtr_raw.std(0) + 1e-9
    Xtr = (Xtr_raw - mu) / sd
    Xte = (np.array([r["feats"] for r in te], dtype=float) - mu) / sd

    def logp(rs):
        return np.log(np.clip(np.array([[r["pH"], r["pD"], r["pA"]] for r in rs], dtype=float), 1e-9, 1))

    ytr = np.array([r["y"] for r in tr]); yte = np.array([r["y"] for r in te])
    lp_tr, lp_te = logp(tr), logp(te)
    params = fit_model(Xtr, lp_tr, ytr)
    print("params alpha,bH,bD:", np.round(params[:3], 3))
    print("beta:", dict(zip(FEATURES, np.round(params[3:], 4))))

    # market baseline probs & model probs
    p_mkt_tr = probs_from_scores(lp_tr); p_mkt_te = probs_from_scores(lp_te)
    p_mod_tr = probs_from_scores(predict(params, Xtr, lp_tr))
    p_mod_te = probs_from_scores(predict(params, Xte, lp_te))
    ll_m_tr, br_m_tr = metrics(p_mkt_tr, ytr, None)
    ll_x_tr, br_x_tr = metrics(p_mod_tr, ytr, None)
    ll_m_te, br_m_te = metrics(p_mkt_te, yte, None)
    ll_x_te, br_x_te = metrics(p_mod_te, yte, None)
    print(f"\nTRAIN market LL {ll_m_tr:.4f} Brier {br_m_tr:.4f} | model LL {ll_x_tr:.4f} Brier {br_x_tr:.4f}")
    print(f"TEST  market LL {ll_m_te:.4f} Brier {br_m_te:.4f} | model LL {ll_x_te:.4f} Brier {br_x_te:.4f}")
    # paired differences test
    ll_i_m = -np.log(np.clip(p_mkt_te[np.arange(len(yte)), yte], 1e-12, 1))
    ll_i_x = -np.log(np.clip(p_mod_te[np.arange(len(yte)), yte], 1e-12, 1))
    diff = ll_i_x - ll_i_m
    print(f"ΔLL(model-market) mean {diff.mean():+.4f} SE {diff.std(ddof=1)/math.sqrt(len(diff)):.4f}")
    acc_m = np.mean(np.argmax(p_mkt_te, axis=1) == yte)
    acc_x = np.mean(np.argmax(p_mod_te, axis=1) == yte)
    print(f"argmax acc test: market {acc_m*100:.2f}% model {acc_x*100:.2f}%")

    # home uplift analysis
    print("\n== 主场 uplift: P_model(H) - p_market(H) 分组（测试期 2026）==")
    edges = np.array([r["pH"] for r in te])
    up = p_mod_te[:, 0] - edges
    oddsH = np.array([r["oH"] for r in te])
    hitH = np.array([r["lab"] == "H" for r in te])
    for q in [0.8, 0.9, 0.95]:
        thr = np.quantile(up, q)
        sel = up >= thr
        print(f"top {int((1-q)*100)}% uplift (thr {thr:+.4f}): n={sel.sum()} 主胜={hitH[sel].mean()*100:.1f}% "
              f"市场隐含={edges[sel].mean()*100:.1f}% EV主胜={np.mean(oddsH[sel]*hitH[sel])*100-100:+.1f}%")
    sel = up > 0
    print(f"uplift>0: n={sel.sum()} 主胜={hitH[sel].mean()*100:.1f}% 市场隐含={edges[sel].mean()*100:.1f}% EV={np.mean(oddsH[sel]*hitH[sel])*100-100:+.1f}%")
    print(f"全部 test: n={len(te)} 主胜={hitH.mean()*100:.1f}% 市场隐含={edges.mean()*100:.1f}% EV={np.mean(oddsH*hitH)*100-100:+.1f}%")

    # rule-based home dragon in test period
    print("\n== 规则型主场龙（测试期）==")
    for name, fn in [
        ("主场连续不败>=8", lambda r: r["h_streak"] >= 8),
        ("主场不败>=8 且 客场连续不胜>=3", lambda r: r["h_streak"] >= 8 and r["a_streak"] >= 3),
        ("主队近5主场PPG>=2.4", lambda r: r["h_ppg5"] >= 2.4),
        ("主队近5主场PPG>=2.4 且 客队近5客场PPG<=1.0", lambda r: r["h_ppg5"] >= 2.4 and r["a_ppg5"] <= 1.0),
    ]:
        sel = [i for i, r in enumerate(te) if fn(r)]
        if not sel:
            print(name, "n=0"); continue
        sel = np.array(sel)
        print(f"{name}: n={len(sel)} 主胜={hitH[sel].mean()*100:.1f}% 市场={edges[sel].mean()*100:.1f}% "
              f"差={(hitH[sel].mean()-edges[sel].mean())*100:+.1f}pp EV={np.mean(oddsH[sel]*hitH[sel])*100-100:+.1f}%")
        # market-implied home unbeaten
        hub = np.array([r["lab"] in ("H", "D") for r in te])[sel].mean()
        p_hub = np.array([r["pH"] + r["pD"] for r in te])[sel].mean()
        print(f"   主队不败={hub*100:.1f}% 市场={p_hub*100:.1f}% 差={(hub-p_hub)*100:+.1f}pp")

    # daily topK selection on test period
    print("\n== 测试期每日选前 K 场 ==")

    def topk_daily(rows_te, probs, K, mode="market"):
        byd = collections.defaultdict(list)
        for i, r in enumerate(rows_te):
            if mode == "market":
                pick = int(np.argmax([r["pH"], r["pD"], r["pA"]]))
                conf = max(r["pH"], r["pD"], r["pA"])
            else:
                pick = int(np.argmax(probs[i]))
                conf = float(probs[i][pick])
            odds = [r["oH"], r["oD"], r["oA"]][pick]
            byd[r["date"]].append((i, pick, conf, odds, r["y"]))
        sel = []
        for d, arr in byd.items():
            if len(arr) < K:
                continue
            arr.sort(key=lambda t: -t[2])
            sel.append((d, arr[:K]))
        legs = [x for _, arr in sel for x in arr]
        if not legs:
            return None
        hits = sum(1 for i, pick, conf, odds, y in legs if pick == y)
        allh = sum(1 for _, arr in sel if all(pick == y for i, pick, conf, odds, y in arr))
        ret = sum(math.prod(x[3] for x in arr) for _, arr in sel if all(pick == y for i, pick, conf, odds, y in arr))
        return (len(sel), len(legs), hits / len(legs) * 100, allh, allh / len(sel) * 100,
                (sum(x[3] * (x[1] == x[4]) for x in legs) / len(legs) - 1) * 100, (ret / len(sel) - 1) * 100)

    for K in (4, 6):
        print(f"K={K} 市场TopK (days,legs,hit%,all_hit_days,all_hit%,legEV%,ROI%):",
              tuple(round(v, 2) for v in topk_daily(te, p_mod_te, K, "market")) if topk_daily(te, p_mod_te, K, "market") else None)
        print(f"K={K} 模型TopK (days,legs,hit%,all_hit_days,all_hit%,legEV%,ROI%):",
              tuple(round(v, 2) for v in topk_daily(te, p_mod_te, K, "model")) if topk_daily(te, p_mod_te, K, "model") else None)

    # save
    res = {
        "data": {"n": len(rows), "from": rows[0]["date"], "to": rows[-1]["date"], "train": len(tr), "test": len(te)},
        "features": FEATURES,
        "params": {"alpha": float(params[0]), "bH": float(params[1]), "bD": float(params[2]),
                   "beta": {k: float(v) for k, v in zip(FEATURES, params[3:])}},
        "train": {"market_ll": ll_m_tr, "market_brier": br_m_tr, "model_ll": ll_x_tr, "model_brier": br_x_tr},
        "test": {"market_ll": ll_m_te, "market_brier": br_m_te, "model_ll": ll_x_te, "model_brier": br_x_te,
                 "dLL_mean": float(diff.mean()), "dLL_se": float(diff.std(ddof=1) / math.sqrt(len(diff))),
                 "market_acc": float(acc_m), "model_acc": float(acc_x)},
    }
    (ROOT / "research/shadow/home_fortress_result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nsaved research/shadow/home_fortress_result.json")


if __name__ == "__main__":
    main()
