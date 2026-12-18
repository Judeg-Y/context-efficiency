#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""研究方法回测 · 公共工具（数据加载、去水、指标、时间切分、bootstrap）"""
import json, pathlib, math
import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
AUD = ROOT / "audit"
FD_DIR = AUD / "fd_cache"
OUT = pathlib.Path(__file__).resolve().parent / "out"
OUT.mkdir(parents=True, exist_ok=True)

# 固定时间切分（与既有 goals.py 审计一致）：2770 = 1662 / 554 / 554
N_TRAIN, N_VAL = 1662, 554


def load_fd():
    frames = []
    for f in sorted(FD_DIR.glob("*.csv")):
        df = pd.read_csv(f, encoding="utf-8-sig", low_memory=False)
        df["file"] = f.stem
        frames.append(df)
    d = pd.concat(frames, ignore_index=True)
    d["dt"] = pd.to_datetime(d["Date"], format="%d/%m/%Y", errors="coerce")
    d = d.sort_values(["dt", "Div", "Time", "HomeTeam"]).reset_index(drop=True)
    d["y"] = d["FTR"].map({"H": 0, "D": 1, "A": 2})
    return d


def devig3_vec(h, d, a):
    """向量化 3 路去水，返回 N×3，缺失行 NaN"""
    q = np.column_stack([
        np.where(np.asarray(h) > 0, 1.0 / np.asarray(h, dtype=float), np.nan),
        np.where(np.asarray(d) > 0, 1.0 / np.asarray(d, dtype=float), np.nan),
        np.where(np.asarray(a) > 0, 1.0 / np.asarray(a, dtype=float), np.nan),
    ])
    s = np.nansum(q, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return q / s


def devig2_vec(a, b):
    q = np.column_stack([
        np.where(np.asarray(a, dtype=float) > 0, 1.0 / np.asarray(a, dtype=float), np.nan),
        np.where(np.asarray(b, dtype=float) > 0, 1.0 / np.asarray(b, dtype=float), np.nan),
    ])
    s = np.nansum(q, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return q / s


def clr(P):
    P = np.clip(np.asarray(P, dtype=float), 1e-9, None)
    L = np.log(P)
    return L - L.mean(axis=1, keepdims=True)


def brier_multi(P, y):
    Y = np.eye(3)[y]
    return ((np.asarray(P) - Y) ** 2).sum(axis=1)


def logloss_multi(P, y):
    P = np.clip(np.asarray(P, dtype=float), 1e-12, None)
    return -np.log(P[np.arange(len(y)), y])


def metrics(P, y, mask=None):
    if mask is None:
        mask = np.ones(len(y), dtype=bool)
    P, y = np.asarray(P)[mask], np.asarray(y)[mask]
    b = brier_multi(P, y)
    l = logloss_multi(P, y)
    top = P.argmax(axis=1)
    return {
        "n": int(len(y)),
        "brier": round(float(b.mean()), 5),
        "logloss": round(float(l.mean()), 5),
        "hit": round(float((top == y).mean()), 4),
    }


def paired_boot(diff, n_boot=2000, seed=42):
    diff = np.asarray(diff, dtype=float)
    mean = float(diff.mean())
    if len(diff) < 5:
        return {"mean": round(mean, 5), "lo": None, "hi": None, "p_two": None}
    rng = np.random.default_rng(seed)
    bs = np.array([diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(n_boot)])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    # 双侧 bootstrap p：均值为 0 的重采样里落在另一侧的比例
    p = float((bs <= 0).mean() * 2) if mean > 0 else float((bs >= 0).mean() * 2)
    return {"mean": round(mean, 5), "lo": round(float(lo), 5), "hi": round(float(hi), 5),
            "p_two": round(min(p, 1.0), 4)}


def z_calib(actual_rate, implied_rate, n):
    if n <= 0 or implied_rate in (0, 1):
        return None
    se = math.sqrt(implied_rate * (1 - implied_rate) / n)
    return round((actual_rate - implied_rate) / se, 3)


def save(name, obj):
    p = OUT / name
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  -> {p.relative_to(ROOT)}")
    return p


def split_idx(n=N_TRAIN + N_VAL + 554, n_train=N_TRAIN, n_val=N_VAL):
    return (np.arange(0, n_train), np.arange(n_train, n_train + n_val),
            np.arange(n_train + n_val, n))
