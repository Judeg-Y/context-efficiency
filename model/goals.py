#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段4 · 进球模型（Poisson / Dixon-Coles）
=========================================
独立于市场赔率，只用历史比分建模。

模型形式
--------
    λ_home = exp(μ_lg + γ_lg + att[home] - def[away])
    λ_away = exp(μ_lg        + att[away] - def[home])

  μ_lg  联赛基准进球水平
  γ_lg  联赛主场优势
  att   球队进攻强度（收缩到 0 = 联赛平均）
  def   球队防守强度（越大越差）

时间衰减：每场权重 w = exp(-ξ * 距训练集末端天数)
Dixon-Coles：低比分修正 τ(x,y; λh, λa, ρ)

切分（严格时间顺序）
--------------------
  训练集 60%  → 拟合参数
  验证集 20%  → 选择 ξ、ρ、是否启用 DC
  测试集 20%  → 最终评估，**不参与任何参数选择**

比较对象
--------
  1. 联赛平均进球基准
  2. 基础 Poisson
  3. Dixon-Coles
  4. 市场去水概率

所有模型统一输出胜平负概率后再比较。
"""
import io, csv, json, math, pathlib, datetime, collections
import numpy as np
from scipy.optimize import minimize

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "audit" / "fd_cache"
OUT = ROOT / "model" / "goals"
OUT.mkdir(parents=True, exist_ok=True)
KEYS = ["H", "D", "A"]
MAXG = 10

LEAGUES = {
    "E0": "英超", "E1": "英冠", "E2": "英甲", "E3": "英乙",
    "D1": "德甲", "D2": "德乙", "I1": "意甲", "I2": "意乙",
    "SP1": "西甲", "SP2": "西乙", "F1": "法甲", "F2": "法乙",
    "N1": "荷甲", "P1": "葡超", "B1": "比甲", "T1": "土超",
    "G1": "希腊超", "SC0": "苏超",
}


def parse_date(s):
    s = (s or "").strip()
    for f in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ 数据
def load():
    rows, dup, bad = [], 0, []
    seen = set()
    for code, name in LEAGUES.items():
        f = CACHE / f"{code}.csv"
        if not f.exists():
            continue
        for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8", errors="ignore"))):
            d = parse_date(r.get("Date"))
            if d is None:
                continue
            ht, at = (r.get("HomeTeam") or "").strip(), (r.get("AwayTeam") or "").strip()
            if not ht or not at:
                continue
            try:
                hg, ag = int(r["FTHG"]), int(r["FTAG"])
            except (KeyError, ValueError, TypeError):
                bad.append({"code": code, "date": str(d), "home": ht, "away": at,
                            "reason": "无比分"})
                continue
            if hg < 0 or ag < 0 or hg > 15 or ag > 15:
                bad.append({"code": code, "date": str(d), "home": ht, "away": at,
                            "score": f"{hg}:{ag}", "reason": "异常比分"})
                continue
            key = (code, d, ht, at)
            if key in seen:
                dup += 1
                continue
            seen.add(key)
            o = None
            for b in ("Avg", "B365"):
                try:
                    c = [float(r[f"{b}H"]), float(r[f"{b}D"]), float(r[f"{b}A"])]
                    if all(x > 1.0 for x in c):
                        o = c
                        break
                except (KeyError, ValueError, TypeError):
                    continue
            p_mkt = None
            if o:
                q = [1.0 / x for x in o]
                s = sum(q)
                p_mkt = [x / s for x in q]
            rows.append({"date": d, "lg": name, "code": code, "home": ht, "away": at,
                         "hg": hg, "ag": ag,
                         "ftr": "H" if hg > ag else "A" if hg < ag else "D",
                         "p_mkt": p_mkt})
    rows.sort(key=lambda x: (x["date"], x["lg"], x["home"], x["away"]))
    print(f"载入 {len(rows)} 场；重复剔除 {dup}；异常 {len(bad)}")
    if bad:
        for b in bad[:5]:
            print(f"  异常: {b}")
    return rows, dup, bad


# ------------------------------------------------------------------ 索引
class Idx:
    def __init__(self, rows):
        self.teams = sorted({r["home"] for r in rows} | {r["away"] for r in rows})
        self.lgs = sorted({r["lg"] for r in rows})
        self.t = {t: i for i, t in enumerate(self.teams)}
        self.l = {l: i for i, l in enumerate(self.lgs)}
        self.nt, self.nl = len(self.teams), len(self.lgs)

    def unpack(self, th):
        """参数向量 → (mu, gamma, att, def)"""
        mu = th[:self.nl]
        gamma = th[self.nl:2 * self.nl]
        att = th[2 * self.nl:2 * self.nl + self.nt]
        dfn = th[2 * self.nl + self.nt:]
        return mu, gamma, att, dfn

    def size(self):
        return 2 * self.nl + 2 * self.nt


# ------------------------------------------------------------------ Poisson 拟合
def build_arrays(rows, ix):
    hi = np.array([ix.t[r["home"]] for r in rows])
    ai = np.array([ix.t[r["away"]] for r in rows])
    li = np.array([ix.l[r["lg"]] for r in rows])
    hg = np.array([r["hg"] for r in rows], dtype=float)
    ag = np.array([r["ag"] for r in rows], dtype=float)
    return hi, ai, li, hg, ag


def fit_poisson(rows, ix, xi=0.0, reg=1.0, ref_date=None):
    """
    加权 MLE + L2 收缩（reg 越大收缩越强）。
    xi  时间衰减率（每天）；0 = 不衰减
    reg L2 惩罚系数（作用于 att/def，实现小样本收缩）
    """
    hi, ai, li, hg, ag = build_arrays(rows, ix)
    if xi > 0 and ref_date is not None:
        days = np.array([(ref_date - r["date"]).days for r in rows], dtype=float)
        w = np.exp(-xi * np.maximum(days, 0))
    else:
        w = np.ones(len(rows))
    w = w / w.mean()

    n = ix.size()

    def nll_grad(th):
        mu, gamma, att, dfn = ix.unpack(th)
        eta_h = mu[li] + gamma[li] + att[hi] - dfn[ai]
        eta_a = mu[li] + att[ai] - dfn[hi]
        eta_h = np.clip(eta_h, -8, 3)
        eta_a = np.clip(eta_a, -8, 3)
        lh, la = np.exp(eta_h), np.exp(eta_a)

        ll = w * (hg * eta_h - lh + ag * eta_a - la)
        pen = 0.5 * reg * (np.sum(att ** 2) + np.sum(dfn ** 2))
        loss = -ll.sum() + pen

        g = np.zeros(n)
        rh = w * (hg - lh)     # d/d(eta_h)
        ra = w * (ag - la)
        # mu / gamma
        np.add.at(g[:ix.nl], li, -(rh + ra))
        np.add.at(g[ix.nl:2 * ix.nl], li, -rh)
        # att
        o = 2 * ix.nl
        np.add.at(g[o:o + ix.nt], hi, -rh)
        np.add.at(g[o:o + ix.nt], ai, -ra)
        # def
        o2 = o + ix.nt
        np.add.at(g[o2:o2 + ix.nt], ai, rh)
        np.add.at(g[o2:o2 + ix.nt], hi, ra)
        # L2
        g[o:o + ix.nt] += reg * att
        g[o2:o2 + ix.nt] += reg * dfn
        return loss, g

    x0 = np.zeros(n)
    x0[:ix.nl] = 0.3
    r = minimize(nll_grad, x0, jac=True, method="L-BFGS-B",
                 options={"maxiter": 600, "ftol": 1e-10})
    return r.x


# ------------------------------------------------------------------ 概率
def pois_pmf(lam, k):
    lam = max(min(lam, 30.0), 1e-6)
    return math.exp(-lam) * lam ** k / math.factorial(k)


def tau(x, y, lh, la, rho):
    """Dixon-Coles 低比分修正"""
    if x == 0 and y == 0:
        return 1.0 - lh * la * rho
    if x == 0 and y == 1:
        return 1.0 + lh * rho
    if x == 1 and y == 0:
        return 1.0 + la * rho
    if x == 1 and y == 1:
        return 1.0 - rho
    return 1.0


def score_matrix(lh, la, rho=0.0):
    """返回 (MAXG+1)x(MAXG+1) 比分概率矩阵（归一化）"""
    m = np.zeros((MAXG + 1, MAXG + 1))
    ph = [pois_pmf(lh, k) for k in range(MAXG + 1)]
    pa = [pois_pmf(la, k) for k in range(MAXG + 1)]
    for x in range(MAXG + 1):
        for y in range(MAXG + 1):
            t = tau(x, y, lh, la, rho) if rho != 0.0 else 1.0
            m[x, y] = max(t, 1e-9) * ph[x] * pa[y]
    s = m.sum()
    return m / s if s > 0 else m


def wdl_from_matrix(m):
    h = float(np.tril(m, -1).sum())   # x > y
    d = float(np.trace(m))
    a = float(np.triu(m, 1).sum())    # x < y
    t = h + d + a
    return [h / t, d / t, a / t]


def predict(rows, ix, th, rho=0.0):
    mu, gamma, att, dfn = ix.unpack(th)
    out = []
    for r in rows:
        h, a, l = ix.t[r["home"]], ix.t[r["away"]], ix.l[r["lg"]]
        lh = math.exp(np.clip(mu[l] + gamma[l] + att[h] - dfn[a], -8, 3))
        la = math.exp(np.clip(mu[l] + att[a] - dfn[h], -8, 3))
        m = score_matrix(lh, la, rho)
        out.append({"lh": lh, "la": la, "p": wdl_from_matrix(m), "mat": m})
    return out


# ------------------------------------------------------------------ 评估
def evaluate(rows, preds, label, with_mkt=True):
    n = len(rows)
    b = l = 0.0
    hit = 0
    goal_ll = 0.0
    sq_err = 0.0
    calib = collections.defaultdict(list)
    for r, pr in zip(rows, preds):
        i = KEYS.index(r["ftr"])
        p = pr["p"]
        b += sum((p[j] - (1.0 if j == i else 0.0)) ** 2 for j in range(3))
        l += -math.log(max(p[i], 1e-12))
        hit += (int(np.argmax(p)) == i)
        x, y = min(r["hg"], MAXG), min(r["ag"], MAXG)
        goal_ll += math.log(max(pr["mat"][x, y], 1e-12))
        sq_err += (pr["lh"] - r["hg"]) ** 2 + (pr["la"] - r["ag"]) ** 2
        calib[min(int(max(p) * 10), 9)].append((max(p), int(np.argmax(p)) == i))
    res = {"n": n, "brier": b / n, "logloss": l / n, "hit": hit / n,
           "score_loglik": goal_ll / n, "goal_rmse": math.sqrt(sq_err / (2 * n))}
    print(f"{label:<22}{n:>6}{res['brier']:>10.4f}{res['logloss']:>10.4f}"
          f"{res['hit']*100:>9.2f}%{res['score_loglik']:>11.4f}{res['goal_rmse']:>10.4f}")
    return res, calib


def bootstrap_ci(rows, preds, key="brier", n_boot=400, seed=7):
    rng = np.random.default_rng(seed)
    vals = []
    for r, pr in zip(rows, preds):
        i = KEYS.index(r["ftr"])
        p = pr["p"]
        if key == "brier":
            vals.append(sum((p[j] - (1.0 if j == i else 0.0)) ** 2 for j in range(3)))
        else:
            vals.append(-math.log(max(p[i], 1e-12)))
    vals = np.array(vals)
    idx = rng.integers(0, len(vals), size=(n_boot, len(vals)))
    means = vals[idx].mean(axis=1)
    return float(vals.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def mkt_preds(rows):
    out = []
    for r in rows:
        p = r["p_mkt"]
        lh = la = 1.4
        out.append({"lh": lh, "la": la, "p": p, "mat": score_matrix(lh, la)})
    return out


def main():
    rows, dup, bad = load()
    rows = [r for r in rows if r["p_mkt"]]
    print(f"含市场赔率可用 {len(rows)} 场")
    print(f"日期 {rows[0]['date']} ~ {rows[-1]['date']}\n")

    n = len(rows)
    c1, c2 = int(n * 0.60), int(n * 0.80)
    train, val, test = rows[:c1], rows[c1:c2], rows[c2:]
    print(f"时间顺序切分：训练 {len(train)}（≤{train[-1]['date']}）"
          f" / 验证 {len(val)}（{val[0]['date']}~{val[-1]['date']}）"
          f" / 测试 {len(test)}（≥{test[0]['date']}）")
    print("测试集不参与任何参数选择\n")

    ix = Idx(train + val + test)
    print(f"球队 {ix.nt} 支，联赛 {ix.nl} 个\n")

    hdr = f"{'模型':<22}{'n':>6}{'Brier':>10}{'LogLoss':>10}{'命中率':>10}{'比分LL':>11}{'进球RMSE':>10}"
    print("=" * 82)
    print("一、验证集：选择时间衰减 ξ 与 DC 参数 ρ")
    print("=" * 82)
    print(hdr)
    print("-" * 82)

    ref = train[-1]["date"]
    best = None
    val_results = {}
    for xi in (0.0, 0.002, 0.004, 0.006, 0.010):
        th = fit_poisson(train, ix, xi=xi, reg=1.0, ref_date=ref)
        pr = predict(val, ix, th)
        res, _ = evaluate(val, pr, f"Poisson ξ={xi}")
        val_results[xi] = (res, th)
        if best is None or res["logloss"] < best[0]:
            best = (res["logloss"], xi, th)
    xi_star, th_star = best[1], best[2]
    print(f"\n→ 验证集选定 ξ = {xi_star}（LogLoss {best[0]:.4f}）")

    # DC ρ：固定 Poisson 参数，在训练集上拟合 ρ
    mu, gamma, att, dfn = ix.unpack(th_star)

    def dc_nll(rho_arr):
        rho = float(rho_arr[0])
        if abs(rho) >= 0.95:
            return 1e9
        tot = 0.0
        for r in train:
            h, a, l = ix.t[r["home"]], ix.t[r["away"]], ix.l[r["lg"]]
            lh = math.exp(np.clip(mu[l] + gamma[l] + att[h] - dfn[a], -8, 3))
            la = math.exp(np.clip(mu[l] + att[a] - dfn[h], -8, 3))
            x, y = min(r["hg"], MAXG), min(r["ag"], MAXG)
            t = max(tau(x, y, lh, la, rho), 1e-9)
            tot += -(math.log(t) + math.log(max(pois_pmf(lh, x), 1e-12))
                     + math.log(max(pois_pmf(la, y), 1e-12)))
        return tot
    rr = minimize(dc_nll, x0=[0.0], method="Nelder-Mead",
                  options={"xatol": 1e-4, "fatol": 1e-6})
    rho_star = float(rr.x[0])
    print(f"→ 训练集拟合 DC ρ = {rho_star:+.4f}")

    print("\n验证集上 DC 是否改善：")
    print(hdr)
    print("-" * 82)
    pr_p = predict(val, ix, th_star, 0.0)
    pr_d = predict(val, ix, th_star, rho_star)
    rp, _ = evaluate(val, pr_p, "Poisson")
    rd, _ = evaluate(val, pr_d, "Dixon-Coles")
    use_dc = rd["logloss"] < rp["logloss"] and rd["brier"] < rp["brier"]
    print(f"→ DC {'启用' if use_dc else '不启用'}"
          f"（Brier {rd['brier']-rp['brier']:+.5f}, LogLoss {rd['logloss']-rp['logloss']:+.5f}）")

    # 基准：联赛平均进球
    lg_avg = collections.defaultdict(lambda: [0, 0])
    for r in train:
        lg_avg[r["lg"]][0] += r["hg"]
        lg_avg[r["lg"]][1] += r["ag"]
    base = []
    for r in test:
        s = lg_avg.get(r["lg"], [100, 100])
        lh = max(s[0] / max(s[0] + s[1], 1) * 2.6, 0.2)
        la = max(s[1] / max(s[0] + s[1], 1) * 2.6, 0.2)
        base.append({"lh": lh, "la": la, "p": wdl_from_matrix(score_matrix(lh, la)),
                     "mat": score_matrix(lh, la)})

    print("\n" + "=" * 82)
    print("二、测试集（样本外，未参与任何选择）")
    print("=" * 82)
    print(hdr)
    print("-" * 82)
    r_base, _ = evaluate(test, base, "联赛平均进球基准")
    pr_test_p = predict(test, ix, th_star, 0.0)
    r_pois, cal_p = evaluate(test, pr_test_p, "Poisson")
    pr_test_d = predict(test, ix, th_star, rho_star)
    r_dc, cal_d = evaluate(test, pr_test_d, "Dixon-Coles")
    r_mkt, cal_m = evaluate(test, mkt_preds(test), "市场去水")

    print("\n置信区间（Bootstrap 400 次，测试集）：")
    for nm, pr in (("Poisson", pr_test_p), ("Dixon-Coles", pr_test_d), ("市场", mkt_preds(test))):
        m, lo, hi = bootstrap_ci(test, pr, "brier")
        print(f"  {nm:<14} Brier {m:.4f}  95%CI [{lo:.4f}, {hi:.4f}]")

    print("\n" + "=" * 82)
    print("三、校准（测试集，按最高概率分层）")
    print("=" * 82)
    print(f"{'置信区间':<12}{'Poisson':>22}{'Dixon-Coles':>22}{'市场':>22}")
    print(f"{'':<12}{'预测/实际':>22}{'预测/实际':>22}{'预测/实际':>22}")
    print("-" * 78)
    for k in range(10):
        cells = []
        for cal in (cal_p, cal_d, cal_m):
            v = cal.get(k)
            if v and len(v) >= 8:
                cells.append(f"{sum(t[0] for t in v)/len(v)*100:5.1f}/{sum(1 for t in v if t[1])/len(v)*100:5.1f}%")
            else:
                cells.append(f"{'-':>22}")
        print(f"{k*10}-{(k+1)*10}%{'':<4}{cells[0]:>22}{cells[1]:>22}{cells[2]:>22}")

    print("\n" + "=" * 82)
    print("四、结论")
    print("=" * 82)
    best_goal = min([("Poisson", r_pois), ("Dixon-Coles", r_dc)], key=lambda t: t[1]["logloss"])
    print(f"进球模型最优：{best_goal[0]}（LogLoss {best_goal[1]['logloss']:.4f}）")
    print(f"市场基准    ：LogLoss {r_mkt['logloss']:.4f}")
    gap = best_goal[1]["logloss"] - r_mkt["logloss"]
    print(f"差距 {gap:+.4f} → "
          f"{'进球模型更优' if gap < 0 else '进球模型不如市场'}")
    if gap >= 0:
        print("  如实报告：进球模型在整体上未超越市场基准。")
        print("  其价值可能在特定联赛/概率区间，需分层检验（见下）。")

    # 分层：联赛
    print("\n按联赛分层（测试集，LogLoss）：")
    print(f"{'联赛':<12}{'n':>5}{'Poisson':>10}{'DC':>10}{'市场':>10}{'最优':>10}")
    by = collections.defaultdict(list)
    for r in rows[c2:]:
        by[r["lg"]].append(r)
    idx_map = {id(r): i for i, r in enumerate(test)}
    lg_res = {}
    for lg, rs in sorted(by.items(), key=lambda t: -len(t[1])):
        if len(rs) < 12:
            continue
        ids = [idx_map[id(r)] for r in rs]
        def ll(prs):
            s = 0.0
            for r, i2 in zip(rs, ids):
                p = prs[i2]["p"]
                s += -math.log(max(p[KEYS.index(r["ftr"])], 1e-12))
            return s / len(rs)
        a, b_, c = ll(pr_test_p), ll(pr_test_d), ll(mkt_preds(test))
        nm = min([("Poisson", a), ("DC", b_), ("市场", c)], key=lambda t: t[1])[0]
        lg_res[lg] = {"n": len(rs), "poisson": a, "dc": b_, "market": c, "best": nm}
        print(f"{lg:<12}{len(rs):>5}{a:>10.4f}{b_:>10.4f}{c:>10.4f}{nm:>10}")

    # 参数存档
    mu, gamma, att, dfn = ix.unpack(th_star)
    params = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "xi": xi_star, "rho": rho_star, "reg": 1.0, "use_dc": bool(use_dc),
        "max_goals": MAXG,
        "split": {"train": len(train), "val": len(val), "test": len(test),
                  "train_end": str(train[-1]["date"]), "test_start": str(test[0]["date"])},
        "leagues": {l: {"mu": float(mu[ix.l[l]]), "gamma": float(gamma[ix.l[l]])}
                    for l in ix.lgs},
        "teams": {t: {"att": float(att[ix.t[t]]), "def": float(dfn[ix.t[t]])}
                  for t in ix.teams},
        "metrics": {"baseline": r_base, "poisson": r_pois,
                    "dixon_coles": r_dc, "market": r_mkt},
        "by_league": lg_res,
        "data_issues": {"duplicates": dup, "anomalies": bad[:50]},
    }
    (OUT / "goals_params.json").write_text(
        json.dumps(params, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[落盘] model/goals/goals_params.json")
    print(f"  联赛参数 {len(ix.lgs)} 个，球队参数 {len(ix.teams)} 支")


if __name__ == "__main__":
    main()
