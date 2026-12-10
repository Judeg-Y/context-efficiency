"""概率模型：官方隐含概率 + 情报增量调整 + λ 收缩。

核心公式：
    p_官方 = (1/SP) / 水位                      # 官方隐含概率，已归一化
    logit(p̂) = logit(p_官方) + δ_情报
    p̂ = σ( λ·(logit(p_官方) + δ) + (1-λ)·logit(p_官方) )   # λ 收缩，防过度自信
    EV = p̂ × SP − 1

为什么 form/h2h 默认权重为 0：
    近期战绩、交锋、胜平负/让球/总进球/半全场的市场信息都已被官方赔率吸收，
    再用它们调概率是双重计入。只有「赔率尚未反应的阵容伤停」和「赔率变动方向」
    才可能构成增量。参考 2c1 的实测：1917 场官方收盘数据中，所有赔率段等注 ROI
    均为负（-5% ~ -42%），说明靠公开战绩信息打不过 13.9% 的抽水。
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# δ 上限（logit 单位）。0.35 logit 在 p=0.5 附近约等于 ±8.5pp
DELTA_CAP = 0.35
# λ 收缩系数，<1 表示向官方概率回归
LAMBDA = 0.7

# 各类情报的默认权重（logit 单位）
WEIGHTS = {
    "form": 0.0,      # 已被赔率定价 → 默认不参与调整
    "h2h": 0.0,       # 同上
    "lineup": 0.15,   # 每名关键缺阵球员（必须有证据链）
    "trend": 0.10,    # 官方赔率变动方向（升/降）
}


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


@dataclass
class Delta:
    value: float = 0.0
    parts: dict = None

    def add(self, name: str, v: float, reason: str):
        self.parts = self.parts or {}
        self.parts[name] = {"value": round(v, 4), "reason": reason}
        self.value += v


def compute_delta(option, match, intel: dict, weights: dict = WEIGHTS) -> Delta:
    """计算单个选项的情报增量 δ（logit 空间）"""
    d = Delta()

    # 1) 阵容伤停：只有带完整证据链才计入
    lu = intel.get("lineup") or {}
    if lu.get("status") in ("ok", "empty") and intel.get("evidence"):
        out = lu.get("home_out", []) if option.key == "h" else lu.get("away_out", [])
        if option.pool == "had":
            sign = 1.0 if option.key in ("h", "d") else -1.0
        else:
            sign = 1.0 if option.key in ("h",) else (-1.0 if option.key == "a" else 0.0)
        v = -weights["lineup"] * len(out) * sign
        if v:
            d.add("lineup", v, f"缺阵 {len(out)} 人: {', '.join(out[:3])}")

    # 2) 赔率变动方向：降赔 = 资金/信息推动该方向
    if option.trend and weights["trend"]:
        v = -weights["trend"] * option.trend  # trend=1 升赔 → 该方向概率下调
        d.add("trend", v, f"官方SP变动 trend={option.trend}")

    # 3) form / h2h（默认 0，保留接口以便实验）
    if weights["form"]:
        hf, af = intel.get("home_form", {}), intel.get("away_form", {})
        if hf.get("n") and af.get("n"):
            edge = (hf["ppg"] - af["ppg"]) / 3.0
            sign = 1.0 if option.key == "h" else (-1.0 if option.key == "a" else 0.0)
            d.add("form", weights["form"] * edge * sign,
                  f"ppg {hf['ppg']} vs {af['ppg']}")
    if weights["h2h"]:
        h2h = intel.get("h2h", {})
        if h2h.get("n"):
            edge = (h2h["home_wins"] - h2h["away_wins"]) / h2h["n"]
            sign = 1.0 if option.key == "h" else (-1.0 if option.key == "a" else 0.0)
            d.add("h2h", weights["h2h"] * edge * sign,
                  f"交锋 {h2h['home_wins']}-{h2h['draws']}-{h2h['away_wins']}")

    d.value = max(-DELTA_CAP, min(DELTA_CAP, d.value))
    return d


def apply_model(match, intel: dict, weights: dict = WEIGHTS, lam: float = LAMBDA) -> None:
    """就地把 p_hat / ev 写进 match.options"""
    for o in match.options:
        d = compute_delta(o, match, intel, weights)
        base = logit(o.p_official)
        o.p_hat = sigmoid(lam * (base + d.value) + (1 - lam) * base)
        o.ev = o.p_hat * o.sp - 1
        o.intel = {"delta": round(d.value, 4), "parts": d.parts or {}}


def leg_type(p_hat: float, ev: float, p_min: float = 0.35) -> str:
    """腿型分类：稳胆 / 价值 / 搏冷 / 弃用"""
    if p_hat < p_min:
        return "弃用"
    if ev >= 0.15:
        return "搏冷"
    if ev >= 0.05:
        return "价值"
    if p_hat >= 0.60:
        return "稳胆"
    return "中性"
