"""概率模型：官方隐含概率 + 国际去水概率融合 + 情报增量 + λ 收缩

    p_官方 = (1/SP)/水位
    logit(p_base) = W_OFF·logit(p_官方) + W_INTL·logit(p_国际)   （仅胜平负）
    p̂ = σ( λ·(logit p_base + δ) + (1-λ)·logit p_base )，同玩法内归一化
    EV = p̂ × SP − 1
"""
from __future__ import annotations

import math

DELTA_CAP = 0.35   # δ 上限（logit），p=0.5 附近约 ±8.5pp
LAMBDA = 0.7       # 收缩系数，<1 向官方概率回归
W_OFFICIAL = 0.6
W_INTL = 0.4

WEIGHTS = {
    "form": 0.0,     # 已被赔率定价 → 默认不参与调整（双重计入）
    "h2h": 0.0,      # 同上
    "lineup": 0.15,  # 每名关键缺阵球员（须有证据链）
    "trend": 0.10,   # 官方 SP 变动方向
}


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def compute_delta(option, intel: dict, weights: dict = WEIGHTS) -> tuple[float, dict]:
    parts, v = {}, 0.0
    lu = intel.get("lineup") or {}
    if lu.get("status") in ("ok", "empty") and intel.get("evidence"):
        out = lu.get("home_out", []) if option.key == "h" else lu.get("away_out", [])
        sign = (1.0 if option.key in ("h", "d") else -1.0) if option.pool == "had" else \
               (1.0 if option.key == "h" else (-1.0 if option.key == "a" else 0.0))
        d = -weights["lineup"] * len(out) * sign
        if d:
            parts["lineup"] = {"value": round(d, 4), "reason": f"缺阵{len(out)}人: {', '.join(out[:3])}"}
            v += d
    if option.trend and weights["trend"]:
        d = -weights["trend"] * option.trend
        parts["trend"] = {"value": round(d, 4), "reason": f"官方SP变动 trend={option.trend}"}
        v += d
    if weights["form"]:
        hf, af = intel.get("home_form", {}), intel.get("away_form", {})
        if hf.get("n") and af.get("n"):
            sign = 1.0 if option.key == "h" else (-1.0 if option.key == "a" else 0.0)
            d = weights["form"] * (hf["ppg"] - af["ppg"]) / 3.0 * sign
            parts["form"] = {"value": round(d, 4), "reason": f"ppg {hf['ppg']} vs {af['ppg']}"}
            v += d
    if weights["h2h"] and intel.get("h2h", {}).get("n"):
        h = intel["h2h"]
        sign = 1.0 if option.key == "h" else (-1.0 if option.key == "a" else 0.0)
        d = weights["h2h"] * (h["home_wins"] - h["away_wins"]) / h["n"] * sign
        parts["h2h"] = {"value": round(d, 4), "reason": f"交锋{h['home_wins']}-{h['draws']}-{h['away_wins']}"}
        v += d
    return max(-DELTA_CAP, min(DELTA_CAP, v)), parts


def fuse_pool(opts, p_intl: dict | None, w_off=W_OFFICIAL, w_intl=W_INTL) -> dict:
    fused = {}
    for o in opts:
        if p_intl and o.key in p_intl:
            fused[o.key] = sigmoid(w_off * logit(o.p_official) + w_intl * logit(p_intl[o.key]))
        else:
            fused[o.key] = o.p_official
    tot = sum(fused.values()) or 1.0
    return {k: v / tot for k, v in fused.items()}


def apply_model(match, intel: dict, p_intl: dict | None = None,
                weights: dict = WEIGHTS, lam: float = LAMBDA) -> None:
    """就地把 p_hat / ev 写进 match.options。p_intl 只作用于胜平负（让球盘无对应国际三向盘）"""
    for pool in ("had", "hhad"):
        opts = [o for o in match.options if o.pool == pool]
        if not opts:
            continue
        base = fuse_pool(opts, p_intl if pool == "had" else None)
        for o in opts:
            d, parts = compute_delta(o, intel, weights)
            b = logit(base[o.key])
            o.p_hat = sigmoid(lam * (b + d) + (1 - lam) * b)
            o.intel = {"delta": round(d, 4), "parts": parts, "p_base": round(base[o.key], 4),
                       "p_intl": round(p_intl[o.key], 4) if (p_intl and pool == "had"
                                                             and o.key in p_intl) else None}
        tot = sum(o.p_hat for o in opts) or 1.0
        for o in opts:
            o.p_hat /= tot
            o.ev = o.p_hat * o.sp - 1


def leg_type(p_hat: float, ev: float, p_min: float = 0.35) -> str:
    if p_hat < p_min:
        return "弃用"
    if ev >= 0.15:
        return "搏冷"
    if ev >= 0.05:
        return "价值"
    if p_hat >= 0.60:
        return "稳胆"
    return "中性"
