"""影子模型倒推实验：用 2026-12-20 / 12-21 两期赛果反推 6 个指标权重。

只做研究，不参与正式预测/票/账本。
口径：1X2 场次（12-21 周一002 仅让球盘，单独列出不参与主拟合）。
指标（每项 1-10，5.5 为中性）：
  1 市场信心  ms = 1 + 9*clip((max(p)-0.33)/(0.80-0.33),0,1)
  2 主队倾向  he = 5.5 + 4.5*clip((p_H-p_A)/0.45,-1,1)
  3 平局倾向  dl = 1 + 9*clip((p_D-0.17)/(0.30-0.17),0,1)
  4 情报总净支持  5.5 + 1.5*(for - against)
  5 伤停净支持    5.5 + 1.5*(for - against)  仅 category=injury
  6 轮换/动机/赛程净支持 5.5 + 1.5*(for - against)  其它类别
模型：logit_j = ln(p_market_j) + 方向性加权项（见 probs），softmax 三分类。
倒推方法：最小化实际赛果的负对数似然（+L2=1e-3），BFGS 优化 6 个权重。
"""
import json
import math
import pathlib

import numpy as np
from scipy.optimize import minimize

ROOT = pathlib.Path(__file__).resolve().parents[2]
KEYS = ["H", "D", "A"]
LAB = {"H": 0, "D": 1, "A": 2}


def clip(v, a=0.0, b=1.0):
    return max(a, min(b, v))


def build_rows(bd):
    sett = json.loads((ROOT / f"ledger/settlements/{bd}.json").read_text(encoding="utf-8"))
    intel = json.loads((ROOT / f"ledger/intel/{bd}.json").read_text(encoding="utf-8"))
    flags = {}
    for f in intel["flags"]:
        flags.setdefault(f["num"], []).append(f)
    out = []
    for r in sett["rows"]:
        p = np.array(r["p_market"], dtype=float)
        pf = float(p.max())
        ms = 1 + 9 * clip((pf - 0.33) / (0.80 - 0.33))
        he = 5.5 + 4.5 * clip((p[0] - p[2]) / 0.45, -1, 1)
        dl = 1 + 9 * clip((p[1] - 0.17) / (0.30 - 0.17))
        fl = flags.get(r["num"], [])
        def net(pred):
            return sum(1 if f["direction"] == "for_favorite" else -1
                       if f["direction"] == "against_favorite" else 0
                       for f in fl if pred(f))
        net_all = net(lambda f: True)
        net_inj = net(lambda f: f["category"] == "injury")
        net_oth = net(lambda f: f["category"] != "injury")
        ind = np.array([
            ms, he, dl,
            5.5 + 1.5 * clip(net_all, -3, 3),
            5.5 + 1.5 * clip(net_inj, -3, 3),
            5.5 + 1.5 * clip(net_oth, -3, 3),
        ])
        out.append({
            "bd": bd, "num": r["num"], "match": f'{r["home"]} vs {r["away"]}',
            "market_type": r["market_type"], "score": r["score"],
            "label": r["label"], "p_market": p,
            "ind_1_10": np.round(ind, 2),
            "y": LAB[r["label"]],
            "flags": len(fl), "for": net(lambda f: f["direction"] == "for_favorite"),
            "against": net(lambda f: f["direction"] == "against_favorite"),
        })
    return out


def probs(w, p, ind):
    x = (ind - 5.5) / 4.5
    s = np.log(p).copy()
    fav = int(np.argmax(p))
    s[fav] += w[0] * x[0] + w[3] * x[3] + w[4] * x[4] + w[5] * x[5]
    s[0] += w[1] * x[1]
    s[2] -= w[1] * x[1]
    s[1] += w[2] * x[2]
    s -= s.max()
    e = np.exp(s)
    return e / e.sum()


def fit(rows, lam=1e-3):
    def loss(w):
        tot = 0.0
        for r in rows:
            p = probs(w, r["p_market"], r["ind_1_10"])
            tot += -math.log(max(p[r["y"]], 1e-12))
        return tot / len(rows) + lam * float(np.sum(w * w))
    best = None
    for start in [np.zeros(6), np.ones(6), -np.ones(6)]:
        res = minimize(loss, start, method="BFGS")
        if best is None or res.fun < best.fun:
            best = res
    return best.x


def evaluate(w, rows):
    ll = 0.0
    brier = 0.0
    hits = 0
    picks = []
    for r in rows:
        p = probs(w, r["p_market"], r["ind_1_10"])
        y = r["y"]
        ll += -math.log(max(p[y], 1e-12))
        brier += float(np.sum((p - np.eye(3)[y]) ** 2))
        pick = int(np.argmax(p))
        hits += int(pick == y)
        picks.append((r["num"], KEYS[pick], r["label"], [round(float(v), 3) for v in p]))
    n = len(rows)
    return {"n": n, "hits": hits, "hit_rate": hits / n, "logloss": ll / n, "brier": brier / n, "picks": picks}


def influence(w):
    base = np.abs(w)
    share = base / base.sum() if base.sum() > 0 else base
    return share


def main():
    rows20 = [r for r in build_rows("2026-12-20") if r["market_type"] == "had"]
    rows21 = [r for r in build_rows("2026-12-21") if r["market_type"] == "had"]
    rows21_all = build_rows("2026-12-21")
    names = ["市场信心", "主队倾向", "平局倾向", "情报总净", "伤停净", "轮换/动机/赛程净"]
    out = {"names": names, "fits": {}}

    def show(tag, w, rows):
        ev = evaluate(w, rows)
        inf = influence(w)
        print(f"\n== {tag} (n={ev['n']})")
        print("weights:", np.round(w, 3), " 影响度%:", np.round(inf * 100, 1))
        print(f"in-sample hits {ev['hits']}/{ev['n']}  logloss {ev['logloss']:.4f}  brier {ev['brier']:.4f}")
        out["fits"][tag] = {"weights": np.round(w, 4).tolist(), "influence_pct": np.round(inf * 100, 1).tolist(),
                            "n": ev["n"], "hits": ev["hits"], "logloss": round(ev["logloss"], 4),
                            "brier": round(ev["brier"], 4)}
        return ev

    # 基准：v0 就是市场概率本身
    for tag, rows in [("v0_市场_12-20", rows20), ("v0_市场_12-21", rows21)]:
        ev = evaluate(np.zeros(6), rows)
        print(f"\n== {tag} (n={ev['n']}): hits {ev['hits']}/{ev['n']} logloss {ev['logloss']:.4f} brier {ev['brier']:.4f}")

    w20 = fit(rows20)
    ev20 = show("fit_12-20", w20, rows20)
    w21 = fit(rows21)
    ev21 = show("fit_12-21", w21, rows21)
    # 跨期验证
    print("\n== 12-20拟合 → 12-21检验:", evaluate(w20, rows21)["hits"], "/", len(rows21),
          "logloss", round(evaluate(w20, rows21)["logloss"], 4))
    print("== 12-21拟合 → 12-20检验:", evaluate(w21, rows20)["hits"], "/", len(rows20),
          "logloss", round(evaluate(w21, rows20)["logloss"], 4))
    out["cross"] = {
        "fit20_test21": {k: v for k, v in evaluate(w20, rows21).items() if k != "picks"},
        "fit21_test20": {k: v for k, v in evaluate(w21, rows20).items() if k != "picks"},
    }
    # 联合拟合 19 场
    joint = rows20 + rows21
    wj = fit(joint)
    evj = show("fit_合并19场", wj, joint)
    print("\n合并拟合 picks:")
    for num, pick, lab, pr in evj["picks"]:
        if pick != lab:
            print("  错", num, "pred", pick, "actual", lab, "p", pr)

    # 每场"把单一指标调到多少 1-10 分"才够翻转
    print("\n== 单指标所需调整量 δ=ln(p_top/p_actual)")
    out["deltas"] = {}
    for tag, rows in [("12-20", rows20), ("12-21(had)", rows21), ("12-21(含hhad002)", rows21_all)]:
        ds = []
        for r in rows:
            p = r["p_market"]; top = p.max(); pa = p[r["y"]]
            if KEYS[int(np.argmax(p))] == r["label"]:
                d = 0.0
            else:
                d = math.log(top / pa)
            if d > 0:
                ds.append((r["num"], r["match"], r["score"], r["label"],
                           [round(float(v), 3) for v in p], round(d, 3),
                           round(5.5 + 4.5 * d, 1)))
        out["deltas"][tag] = ds
        print(f"\n{tag}: 需翻转 {len(ds)} 场；δ 列表:")
        for num, match, sc, lab, p, d, s in ds:
            print(f"  {num} {match} {sc} actual={lab} p={p} δ={d} → w=1时需指标分={s}")
        if ds:
            arr = np.array([x[5] for x in ds])
            print(f"  δ: 中位 {np.median(arr):.3f} 最大 {arr.max():.3f}; 1-10 分制 w=1 上限 δ=1.0")

    (ROOT / "research/shadow/reverse_fit_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nsaved research/shadow/reverse_fit_result.json")


if __name__ == "__main__":
    main()
