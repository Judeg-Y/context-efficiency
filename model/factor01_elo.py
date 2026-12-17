#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段3 · 独立因子 v1：Elo 评分
==============================
目标：在**完全不使用赔率**的前提下产生独立预测，并检验它是否提供增量价值。

严格约束：
  1. Elo 只用「该场之前」的比赛计算，预测在更新之前完成（无未来信息泄漏）
  2. 训练/测试按时间顺序切分，不随机打乱
  3. 概率转换参数、组合系数 alpha 只在训练集上拟合
  4. 评估在测试集上，与市场共识在同一批样本上对比

产出：
  model/elo_result.json
"""
import io, csv, math, json, pathlib, collections, datetime
import numpy as np
from scipy.optimize import minimize

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "audit" / "fd_cache"
KEYS = ["H", "D", "A"]

LEAGUES = {
    "E0": "英超", "E1": "英冠", "E2": "英甲", "E3": "英乙",
    "D1": "德甲", "D2": "德乙", "I1": "意甲", "I2": "意乙",
    "SP1": "西甲", "SP2": "西乙", "F1": "法甲", "F2": "法乙",
    "N1": "荷甲", "P1": "葡超", "B1": "比甲", "T1": "土超",
    "G1": "希腊超", "SC0": "苏超",
}

# Elo 参数（标准 World Football Elo 口径）
K = 20.0
HOME_ADV = 65.0
INIT = 1500.0
TRAIN_FRAC = 0.60


def parse_date(s):
    s = (s or "").strip()
    for f in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def load():
    rows = []
    for code, name in LEAGUES.items():
        f = CACHE / f"{code}.csv"
        if not f.exists():
            continue
        for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8", errors="ignore"))):
            d = parse_date(r.get("Date"))
            if d is None:
                continue
            try:
                hg, ag = int(r["FTHG"]), int(r["FTAG"])
            except (KeyError, ValueError, TypeError):
                continue
            ftr = (r.get("FTR") or "").strip().upper()
            if ftr not in ("H", "D", "A"):
                ftr = "H" if hg > ag else "A" if hg < ag else "D"
            o = None
            for b in ("Avg", "B365"):
                try:
                    c = [float(r[f"{b}H"]), float(r[f"{b}D"]), float(r[f"{b}A"])]
                    if all(x > 1.0 for x in c):
                        o = c
                        break
                except (KeyError, ValueError, TypeError):
                    continue
            if o is None:
                continue
            q = [1.0 / x for x in o]
            s = sum(q)
            rows.append({
                "date": d, "league": name, "code": code,
                "home": r.get("HomeTeam"), "away": r.get("AwayTeam"),
                "hg": hg, "ag": ag, "ftr": ftr,
                "odds": o, "p_mkt": [x / s for x in q],
            })
    rows.sort(key=lambda x: (x["date"], x["home"], x["away"]))
    return rows


# ---------------------------------------------------------------- Elo
def margin_mult(gd):
    gd = abs(gd)
    if gd <= 1:
        return 1.0
    if gd == 2:
        return 1.5
    return (11.0 + gd) / 8.0


def elo_expected(d):
    return 1.0 / (1.0 + 10.0 ** (-d / 400.0))


def run_elo(rows):
    """按时间顺序推进；每场先用当前评分预测，再更新。"""
    elo = collections.defaultdict(lambda: INIT)
    n_played = collections.defaultdict(int)
    out = []
    for r in rows:
        eh, ea = elo[r["home"]], elo[r["away"]]
        d = eh - ea + HOME_ADV
        exp = elo_expected(d)
        act = 1.0 if r["ftr"] == "H" else 0.0 if r["ftr"] == "A" else 0.5
        out.append({
            **r,
            "elo_h": eh, "elo_a": ea, "elo_d": d,
            "n_h": n_played[r["home"]], "n_a": n_played[r["away"]],
        })
        m = margin_mult(r["hg"] - r["ag"])
        delta = K * m * (act - exp)
        elo[r["home"]] = eh + delta
        elo[r["away"]] = ea - delta
        n_played[r["home"]] += 1
        n_played[r["away"]] += 1
    return out


# ---------------------------------------------------------------- 概率转换
def elo_probs(d, beta, gamma):
    """多项 logit：logit_H = beta*d, logit_D = gamma, logit_A = -beta*d"""
    z = np.array([beta * d, gamma, -beta * d])
    z -= z.max()
    e = np.exp(z)
    return e / e.sum()


def fit_elo_params(samples):
    """在训练集上用 MLE 拟合 (beta, gamma)"""
    ds = np.array([s["elo_d"] for s in samples])
    y = np.array([KEYS.index(s["ftr"]) for s in samples])

    def nll(th):
        beta, gamma = th
        z = np.stack([beta * ds, np.full_like(ds, gamma), -beta * ds], axis=1)
        z -= z.max(axis=1, keepdims=True)
        logp = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
        return -logp[np.arange(len(y)), y].mean()

    r = minimize(nll, x0=[0.004, 0.0], method="Nelder-Mead",
                 options={"xatol": 1e-6, "fatol": 1e-8, "maxiter": 5000})
    return float(r.x[0]), float(r.x[1])


def fit_alpha(samples, beta, gamma):
    """在训练集上拟合组合系数 alpha：p = softmax(ln p_mkt + alpha * adj_elo)"""
    adj = []
    pm = []
    y = []
    for s in samples:
        pe = elo_probs(s["elo_d"], beta, gamma)
        a = np.log(np.clip(pe, 1e-9, None))
        a -= a.mean()
        adj.append(a)
        pm.append(np.log(np.clip(s["p_mkt"], 1e-9, None)))
        y.append(KEYS.index(s["ftr"]))
    adj = np.array(adj)
    pm = np.array(pm)
    y = np.array(y)

    def nll(alpha):
        z = pm + alpha[0] * adj
        z -= z.max(axis=1, keepdims=True)
        logp = z - np.log(np.exp(z).sum(axis=1, keepdims=True))
        return -logp[np.arange(len(y)), y].mean()

    r = minimize(nll, x0=[0.0], method="Nelder-Mead",
                 options={"xatol": 1e-6, "fatol": 1e-8})
    return float(r.x[0])


# ---------------------------------------------------------------- 评估
def evaluate(samples, beta, gamma, alpha, label):
    b_mkt = b_elo = b_comb = 0.0
    l_mkt = l_elo = l_comb = 0.0
    hit_mkt = hit_elo = hit_comb = 0
    for s in samples:
        i = KEYS.index(s["ftr"])
        pm = np.array(s["p_mkt"])
        pe = elo_probs(s["elo_d"], beta, gamma)
        a = np.log(np.clip(pe, 1e-9, None))
        a -= a.mean()
        z = np.log(np.clip(pm, 1e-9, None)) + alpha * a
        z -= z.max()
        pc = np.exp(z) / np.exp(z).sum()

        for p, acc in ((pm, "m"), (pe, "e"), (pc, "c")):
            bs = sum((p[j] - (1.0 if j == i else 0.0)) ** 2 for j in range(3))
            ll = -math.log(max(p[i], 1e-12))
            if acc == "m":
                b_mkt += bs; l_mkt += ll; hit_mkt += (int(p.argmax()) == i)
            elif acc == "e":
                b_elo += bs; l_elo += ll; hit_elo += (int(p.argmax()) == i)
            else:
                b_comb += bs; l_comb += ll; hit_comb += (int(p.argmax()) == i)
    n = len(samples)
    print(f"\n{label}（n={n}）")
    print(f"{'模型':<16}{'Brier':>10}{'LogLoss':>10}{'命中率':>10}")
    print("-" * 46)
    print(f"{'市场共识':<16}{b_mkt/n:>10.4f}{l_mkt/n:>10.4f}{hit_mkt/n*100:>9.2f}%")
    print(f"{'Elo 独立':<16}{b_elo/n:>10.4f}{l_elo/n:>10.4f}{hit_elo/n*100:>9.2f}%")
    print(f"{'市场+Elo':<16}{b_comb/n:>10.4f}{l_comb/n:>10.4f}{hit_comb/n*100:>9.2f}%")
    return {
        "n": n,
        "market": {"brier": b_mkt/n, "logloss": l_mkt/n, "hit": hit_mkt/n},
        "elo": {"brier": b_elo/n, "logloss": l_elo/n, "hit": hit_elo/n},
        "combined": {"brier": b_comb/n, "logloss": l_comb/n, "hit": hit_comb/n},
    }


def main():
    rows = load()
    print(f"载入 {len(rows)} 场（football-data，18 联赛）")
    print(f"日期范围 {rows[0]['date']} ~ {rows[-1]['date']}\n")

    data = run_elo(rows)
    # 只用双方都已踢过至少 3 场的样本（Elo 冷启动期不可靠）
    usable = [s for s in data if s["n_h"] >= 3 and s["n_a"] >= 3]
    print(f"Elo 冷启动过滤后可用 {len(usable)} 场（双方各≥3场）")

    cut = int(len(usable) * TRAIN_FRAC)
    train, test = usable[:cut], usable[cut:]
    print(f"时间顺序切分：训练 {len(train)} 场（≤{train[-1]['date']}），"
          f"测试 {len(test)} 场（≥{test[0]['date']}）")

    beta, gamma = fit_elo_params(train)
    print(f"\n训练集拟合 Elo→概率参数：beta={beta:.6f}  gamma={gamma:.4f}")
    alpha = fit_alpha(train, beta, gamma)
    print(f"训练集拟合组合系数 alpha={alpha:.4f}")

    r_train = evaluate(train, beta, gamma, alpha, "【训练集】")
    r_test = evaluate(test, beta, gamma, alpha, "【测试集 · 样本外】")

    # 增量检验
    print("\n" + "=" * 60)
    print("增量检验：市场+Elo 相对 纯市场")
    print("=" * 60)
    for nm, r in (("训练集", r_train), ("测试集", r_test)):
        db = r["combined"]["brier"] - r["market"]["brier"]
        dl = r["combined"]["logloss"] - r["market"]["logloss"]
        print(f"{nm}: Brier {db:+.5f}  LogLoss {dl:+.5f}  "
              f"{'改善' if db < 0 and dl < 0 else '未改善'}")
    print("\n判定标准：只有测试集同时改善 Brier 和 LogLoss，")
    print("且 alpha 在训练集上非零，才认为 Elo 提供增量价值。")

    out = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "n_total": len(rows), "n_usable": len(usable),
        "train_n": len(train), "test_n": len(test),
        "train_end": str(train[-1]["date"]), "test_start": str(test[0]["date"]),
        "elo_params": {"K": K, "home_adv": HOME_ADV, "init": INIT},
        "beta": beta, "gamma": gamma, "alpha": alpha,
        "train": r_train, "test": r_test,
    }
    (ROOT / "model").mkdir(exist_ok=True)
    (ROOT / "model" / "elo_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[落盘] model/elo_result.json")


if __name__ == "__main__":
    main()
