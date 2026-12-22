"""按 12 项指标（每项 1-10 分）从赛果倒推权重，再冻结应用到其他时段赛果。

严格执行：特征只用赛前可得信息；权重只在训练集拟合；测试集不参与任何调参。
历史缺失项：11 天气、12 伤停/首发/战意/突发 在历史 2.4 年数据中没有对齐记录，固定中性 5 分（不提供信息），
因此历史回测实际有效拨杆是 1-10 项；这两项留待前瞻影子采集。

12 项 1-10 分（越高越利好主队）：
 1 市场信心（p_fav）
 2 实力（Elo 差）
 3 主队主场特质（该队主场 PPG - 客场 PPG）
 4 主场龙（近 5 主场 PPG + 主场连续不败）
 5 客场虫（近 5 客场 PPG 弱 + 客场连续不胜）
 6 同场地历史交锋（同球场同对手平滑 PPG）
 7 休整（休息天数差）
 8 近期状态（近 5 场整体 PPG 差）
 9 盘口强度（主队让球数，-goalLine）
10 联赛环境（该联赛历史主胜率）
11 天气（历史缺失 -> 5）
12 伤停/首发/战意/突发（历史缺失 -> 5）

模型：s = alpha*ln(p_market) + [bH,bD,0] + [z,-z,0]，z = sum_k w_k*((score_k-5.5)/4.5)。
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
DIALS = [
    "1市场信心", "2实力Elo", "3主队主场特质", "4主场龙", "5客场虫", "6同场地H2H",
    "7休整", "8近期状态", "9让球强度", "10联赛环境", "11天气(缺)", "12伤停/首发/战意/突发(缺)",
]


def map01(v, lo, hi):
    return 1.0 + 9.0 * min(max((v - lo) / (hi - lo), 0.0), 1.0)


def to_date(s):
    y, m, d = map(int, s.split("-"))
    return date(y, m, d)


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
            gl = 0.0
            try:
                gl = float(r.get("goalLine", 0) or 0)
            except Exception:
                gl = 0.0
            rows.append({
                "date": r["matchDate"], "hid": r["homeTeamId"], "aid": r["awayTeamId"],
                "home": r.get("allHomeTeam") or r["homeTeam"], "away": r.get("allAwayTeam") or r["awayTeam"],
                "league": r.get("leagueId") or 0, "score": r["sectionsNo999"], "lab": lab,
                "y": {"H": 0, "D": 1, "A": 2}[lab],
                "pH": p["H"], "pD": p["D"], "pA": p["A"],
                "oH": o["H"], "oD": o["D"], "oA": o["A"],
                "goalLine": gl,
            })
        except Exception:
            continue
    rows.sort(key=lambda x: x["date"])
    return rows


def build_dials(rows):
    elo = collections.defaultdict(lambda: 1500.0)
    hist = collections.defaultdict(list)  # (pts, is_home, date)
    pair_hist = collections.defaultdict(list)
    last_date = {}
    league_stats = collections.defaultdict(lambda: [0.0, 0.0])  # home wins, n
    by_date = collections.defaultdict(list)
    for r in rows:
        by_date[r["date"]].append(r)
    out = []
    for d in sorted(by_date):
        dd = to_date(d)
        for r in by_date[d]:
            h, a = r["hid"], r["aid"]
            ed = elo[h] - elo[a]
            # team home advantage
            hh_pts = [x[0] for x in hist[h] if x[1]]
            ha_pts = [x[0] for x in hist[h] if not x[1]]
            hh_ppg = np.mean(hh_pts) if hh_pts else 1.4
            ha_ppg = np.mean(ha_pts) if ha_pts else 1.1
            team_home_adv = hh_ppg - ha_ppg
            # home fortress
            h5 = [x[0] for x in hist[h] if x[1]][-5:]
            h_ppg5 = np.mean(h5) if h5 else 1.4
            h_st = 0
            for x in reversed(hist[h]):
                if not x[1]:
                    continue
                if x[0] >= 1:
                    h_st += 1
                else:
                    break
            # away frail
            a5 = [x[0] for x in hist[a] if not x[1]][-5:]
            a_ppg5 = np.mean(a5) if a5 else 1.1
            a_st = 0
            for x in reversed(hist[a]):
                if x[1]:
                    continue
                if x[0] < 3:
                    a_st += 1
                else:
                    break
            # h2h
            ph = pair_hist[(h, a)]
            h2h = (sum(ph) + 1.4 * 3) / (len(ph) + 3)
            # rest
            rh = (dd - last_date[h]).days if h in last_date else 7
            ra = (dd - last_date[a]).days if a in last_date else 7
            rh = min(max(rh, 2), 14); ra = min(max(ra, 2), 14)
            # form
            h_f = np.mean([x[0] for x in hist[h][-5:]]) if hist[h] else 1.3
            a_f = np.mean([x[0] for x in hist[a][-5:]]) if hist[a] else 1.3
            # league env
            hw, ln = league_stats[r["league"]]
            lg_rate = (hw + 0.45 * 30) / (ln + 30)
            p_fav = max(r["pH"], r["pD"], r["pA"])
            scores = [
                map01(p_fav, 0.30, 0.85),                                   # 1
                map01(ed / 100.0, -3.0, 3.0),                              # 2
                map01(team_home_adv, -0.2, 1.4),                           # 3
                map01(0.55 * h_ppg5 + 0.1 * min(h_st, 10), 0.7, 2.5),      # 4
                map01(0.5 * (1.8 - a_ppg5) + 0.08 * min(a_st, 10), 0.05, 0.95),  # 5
                map01(h2h, 0.5, 2.5),                                      # 6
                map01(rh - ra, -7, 7),                                     # 7
                map01(h_f - a_f, -2.0, 2.0),                               # 8
                map01(-r["goalLine"], -2.0, 2.0),                          # 9
                map01(lg_rate, 0.35, 0.60),                                # 10
                5.0,                                                       # 11 missing
                5.0,                                                       # 12 missing
            ]
            x = dict(r)
            x.update({"scores": scores, "feats": [(s - 5.5) / 4.5 for s in scores],
                      "h_ppg5": h_ppg5, "a_ppg5": a_ppg5, "h_streak": h_st, "a_streak": a_st,
                      "h2h_n": len(ph), "elo_diff": ed, "rest_diff": rh - ra})
            out.append(x)
        # update after day
        for r in by_date[d]:
            h, a = r["hid"], r["aid"]
            hg, ag = map(int, r["score"].split(":"))
            sh = 1.0 if r["lab"] == "H" else (0.5 if r["lab"] == "D" else 0.0)
            sa = 1.0 - sh
            eh = 1 / (1 + 10 ** ((elo[a] - elo[h] - 60) / 400))
            elo[h] += 20 * (sh - eh); elo[a] += 20 * (sa - (1 - eh))
            ph, pa = (3, 0) if r["lab"] == "H" else ((1, 1) if r["lab"] == "D" else (0, 3))
            hist[h].append((ph, True)); hist[a].append((pa, False))
            pair_hist[(h, a)].append(ph)
            last_date[h] = to_date(r["date"]); last_date[a] = to_date(r["date"])
            ls = league_stats[r["league"]]; ls[0] += 1 if r["lab"] == "H" else 0; ls[1] += 1
    return out


def softmax(s):
    s = s - s.max(axis=1, keepdims=True)
    e = np.exp(s)
    return e / e.sum(axis=1, keepdims=True)


def scores(params, X, lp):
    alpha = params[0]
    b = np.array([params[1], params[2], 0.0])
    z = X @ params[3:]
    s = alpha * lp + b
    s[:, 0] += z
    s[:, 2] -= z
    return s


def fit(X, lp, y, lam=1e-3):
    n = len(y)

    def loss(p):
        pr = softmax(scores(p, X, lp))
        ll = -np.mean(np.log(np.clip(pr[np.arange(n), y], 1e-12, 1)))
        return ll + lam * np.sum(p[3:] ** 2) + 0.1 * lam * np.sum(p[1:3] ** 2)

    p0 = np.zeros(3 + X.shape[1]); p0[0] = 1.0
    res = minimize(loss, p0, method="BFGS", options={"maxiter": 600})
    return res.x


def logp(rs):
    return np.log(np.clip(np.array([[r["pH"], r["pD"], r["pA"]] for r in rs]), 1e-9, 1))


def metrics(probs, y):
    n = len(y)
    oh = np.eye(3)[y]
    ll = float(-np.mean(np.log(np.clip(probs[np.arange(n), y], 1e-12, 1))))
    br = float(np.mean(np.sum((probs - oh) ** 2, axis=1)))
    acc = float(np.mean(np.argmax(probs, axis=1) == y))
    return ll, br, acc


def daily_topk(rs, probs, K):
    byd = collections.defaultdict(list)
    for i, r in enumerate(rs):
        pick = int(np.argmax(probs[i])); conf = float(probs[i][pick])
        odds = [r["oH"], r["oD"], r["oA"]][pick]
        byd[r["date"]].append((pick, conf, odds, r["y"]))
    legs = []
    for d, arr in byd.items():
        if len(arr) < K:
            continue
        arr.sort(key=lambda t: -t[1])
        legs.append((d, arr[:K]))
    if not legs:
        return {"days": 0}
    alllegs = [x for _, a in legs for x in a]
    hits = sum(1 for p, c, o, y in alllegs if p == y)
    allhit = sum(1 for _, a in legs if all(p == y for p, c, o, y in a))
    roi = sum(math.prod(x[2] for x in a) for _, a in legs if all(p == y for p, c, o, y in a)) / len(legs) - 1
    ev = sum(o * (p == y) for p, c, o, y in alllegs) / len(alllegs) - 1
    return {"days": len(legs), "legs": len(alllegs), "hit": round(hits / len(alllegs) * 100, 2),
            "all_hit_days": allhit, "all_hit_pct": round(allhit / len(legs) * 100, 2),
            "leg_ev": round(ev * 100, 1), "roi": round(roi * 100, 1)}


def run_split(rows, train_fn, test_fn, label, save_weights=True):
    tr = [r for r in rows if train_fn(r)]
    te = [r for r in rows if test_fn(r)]
    if len(tr) < 20 or len(te) < 10:
        print(f"\n[{label}] too small train={len(tr)} test={len(te)}")
        return None
    Xtr = np.array([r["feats"] for r in tr]); Xte = np.array([r["feats"] for r in te])
    lp_tr, lp_te = logp(tr), logp(te)
    ytr = np.array([r["y"] for r in tr]); yte = np.array([r["y"] for r in te])
    p = fit(Xtr, lp_tr, ytr)
    pr_tr = softmax(scores(p, Xtr, lp_tr)); pr_te = softmax(scores(p, Xte, lp_te))
    pm_tr = softmax(lp_tr); pm_te = softmax(lp_te)
    m_tr = metrics(pr_tr, ytr); m_te = metrics(pr_te, yte)
    k_tr = metrics(pm_tr, ytr); k_te = metrics(pm_te, yte)
    dll = (-np.log(np.clip(pr_te[np.arange(len(yte)), yte], 1e-12, 1))
           + np.log(np.clip(pm_te[np.arange(len(yte)), yte], 1e-12, 1)))
    print(f"\n[{label}] train={len(tr)} test={len(te)}")
    w = p[3:]; inf = np.abs(w) / (np.abs(w).sum() + 1e-12) * 100
    print("alpha=%.3f bH=%+.3f bD=%+.3f" % (p[0], p[1], p[2]))
    print("权重与影响度:")
    for name, wi, ii in sorted(zip(DIALS, w, inf), key=lambda t: -abs(t[1])):
        print(f"  {name}: w={wi:+.4f} 影响={ii:.1f}%")
    print(f"训练: 市场LL {k_tr[0]:.4f} 模型LL {m_tr[0]:.4f} | 市场命中 {k_tr[2]*100:.2f}% 模型命中 {m_tr[2]*100:.2f}%")
    print(f"测试: 市场LL {k_te[0]:.4f} 模型LL {m_te[0]:.4f} | 市场Brier {k_te[1]:.4f} 模型Brier {m_te[1]:.4f}")
    print(f"测试: 市场命中 {k_te[2]*100:.2f}% 模型命中 {m_te[2]*100:.2f}% | ΔLL(模型-市场) {dll.mean():+.4f} (SE {dll.std(ddof=1)/math.sqrt(len(dll)):.4f})")
    res = {"label": label, "n_train": len(tr), "n_test": len(te), "alpha": float(p[0]),
           "bH": float(p[1]), "bD": float(p[2]),
           "weights": {k: float(v) for k, v in zip(DIALS, w)},
           "influence_pct": {k: float(v) for k, v in zip(DIALS, inf)},
           "train": {"market_ll": k_tr[0], "model_ll": m_tr[0], "market_acc": k_tr[2], "model_acc": m_tr[2]},
           "test": {"market_ll": k_te[0], "model_ll": m_te[0], "market_brier": k_te[1], "model_brier": m_te[1],
                    "market_acc": k_te[2], "model_acc": m_te[2], "dLL": float(dll.mean()),
                    "dLL_se": float(dll.std(ddof=1) / math.sqrt(len(dll)))}}
    if len(te) >= 200:
        res["topk_market"] = {K: daily_topk(te, pm_te, K) for K in (4, 6)}
        res["topk_model"] = {K: daily_topk(te, pr_te, K) for K in (4, 6)}
        print("测试期TopK(市场):", res["topk_market"])
        print("测试期TopK(模型):", res["topk_model"])
    return res


def main():
    rows = build_dials(load_rows())
    print("rows", len(rows), rows[0]["date"], "->", rows[-1]["date"])
    out = {}
    out["full"] = run_split(rows, lambda r: r["date"] < "2026-01-01", lambda r: r["date"] >= "2026-01-01", "2024-08~2025-12 训练 -> 2026 测试")
    out["recent_to_past"] = run_split(rows, lambda r: r["date"] >= "2026-12-16", lambda r: r["date"] < "2026-12-16", "2026-12-16~20 倒推 -> 2026 之前测试")
    out["past_to_recent"] = run_split(rows, lambda r: "2025-01-01" <= r["date"] < "2026-12-16", lambda r: r["date"] >= "2026-12-16", "2025-01~2026-12-15 训练 -> 12-16~20 测试")
    out["2026_to_recent"] = run_split(rows, lambda r: "2026-01-01" <= r["date"] < "2026-12-16", lambda r: r["date"] >= "2026-12-16", "2026-01~12-15 训练 -> 12-16~20 测试")
    out["day_1220_from_1216_1219"] = run_split(rows, lambda r: "2026-12-16" <= r["date"] <= "2026-12-19", lambda r: r["date"] == "2026-12-20", "12-16~19 训练 -> 12-20 测试")
    out["day_1219_from_1220"] = run_split(rows, lambda r: r["date"] == "2026-12-20", lambda r: r["date"] == "2026-12-19", "12-20 训练 -> 12-19 测试")
    out["day_1220_from_1219"] = run_split(rows, lambda r: r["date"] == "2026-12-19", lambda r: r["date"] == "2026-12-20", "12-19 训练 -> 12-20 测试")

    # recent days counts
    cnt = collections.Counter(r["date"] for r in rows if r["date"] >= "2026-12-16")
    print("\nrecent counts:", dict(sorted(cnt.items())))
    (ROOT / "research/shadow/reverse_to_forward_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nsaved research/shadow/reverse_to_forward_result.json")


if __name__ == "__main__":
    main()
