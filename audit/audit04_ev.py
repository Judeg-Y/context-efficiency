#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段1 · EV 计算修正
====================
问题：此前「边际等比例 / 所有分层单腿 EV 均为 -11.66%」的结论是恒等式误用。

    错误算法：EV = p_implied × odds - 1
             因为 odds = 1 / (p_implied × (1+抽水))，
             所以 EV ≡ 1/(1+抽水) - 1，与数据无关。

    正确算法：EV = 实际命中率 × odds - 1     （实现 EV / realized EV）

本脚本用正确算法重算，并检验「边际等比例」是否成立。
"""
import json, math, pathlib, collections

AUD = pathlib.Path(__file__).resolve().parent
KEYS = ["H", "D", "A"]
std = [json.loads(l) for l in (AUD / "std_dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
print(f"样本 {len(std)} 场\n")

rows = []
for x in std:
    pk = max(KEYS, key=lambda k: x["p_official"][k])
    rows.append({
        "p": x["p_official"][pk],
        "odds": x["odds"][pk],
        "hit": x["label_plain"] == pk,
        "num": x["num"], "bday": x["bday"],
    })

print("=" * 88)
print("一、恒等式验证：证明旧算法与数据无关")
print("=" * 88)
ov = sum(1.0 / sum(1.0 / x["odds"][k] for k in KEYS) for x in std) / len(std)
old = sum(r["p"] * r["odds"] - 1.0 for r in rows) / len(rows)
print(f"平均 1/(1+抽水)        = {ov:.4f}")
print(f"抽水率 = 1/上值 - 1     = {1/ov - 1:.4%}   ← 纯由抽水决定")
print(f"理论 EV = 上值 - 1      = {ov - 1:.4%}   ← 纯由抽水决定")
print(f"旧算法全样本均值        = {old:.4%}   ← 与上一行完全相同，即恒等式")
print("→ 旧算法无法检验任何东西。")

print("\n" + "=" * 88)
print("二、正确算法：实现 EV = 实际命中率 × 赔率 − 1")
print("=" * 88)
print(f"{'隐含区间':<12}{'腿数':>7}{'实际命中':>10}{'隐含均值':>10}{'均赔':>8}"
      f"{'实现EV':>10}{'理论EV':>10}{'差':>9}{'z':>7}")
print("-" * 88)
b = collections.defaultdict(list)
for r in rows:
    b[min(int(r["p"] * 20), 19)].append(r)

out = {}
for k in sorted(b):
    v = b[k]
    if len(v) < 30:
        continue
    n = len(v)
    act = sum(1 for r in v if r["hit"]) / n
    imp = sum(r["p"] for r in v) / n
    mo = sum(r["odds"] for r in v) / n
    ev_real = act * mo - 1.0
    ev_theo = imp * mo - 1.0
    se = math.sqrt(act * (1 - act) / n)
    z = (act - imp) / se if se else 0
    out[f"{k*5}-{(k+1)*5}%"] = {"n": n, "actual": act, "implied": imp, "mean_odds": mo,
                                "ev_realized": ev_real, "ev_theoretical": ev_theo, "z": z}
    print(f"{f'{k*5}-{(k+1)*5}%':<12}{n:>7}{act*100:>9.2f}%{imp*100:>9.2f}%{mo:>8.3f}"
          f"{ev_real*100:>9.2f}%{ev_theo*100:>9.2f}%{(ev_real-ev_theo)*100:>8.2f}%{z:>7.2f}")

print("\n" + "=" * 88)
print("三、「边际等比例」是否成立")
print("=" * 88)
evs = [v["ev_realized"] for v in out.values()]
print(f"各分层实现 EV 范围：{min(evs)*100:.2f}% ~ {max(evs)*100:.2f}%"
      f"（极差 {(max(evs)-min(evs))*100:.2f} 个百分点）")
print(f"若边际等比例成立，各分层实现 EV 应彼此接近（均 ≈ {1/ov-1:.2%}）")
spread = max(evs) - min(evs)
print(f"→ 判定：{'不成立' if spread > 0.05 else '成立'}（极差 {spread*100:.2f} 个百分点）")

print("\n" + "=" * 88)
print("四、显著性：哪些分层的实现 EV 显著优于理论值")
print("=" * 88)
sig = [(k, v) for k, v in out.items() if abs(v["z"]) >= 1.96]
if sig:
    for k, v in sorted(sig, key=lambda t: -abs(t[1]["z"])):
        print(f"  {k:<10} n={v['n']:<5} 实际 {v['actual']*100:.2f}% vs 隐含 {v['implied']*100:.2f}%  "
              f"z={v['z']:+.2f}  实现EV {v['ev_realized']*100:+.2f}%")
else:
    print("  无分层达到 |z|>=1.96")

print("\n  注意：本表对 8 个区间 × 1 个指标做了多重比较，")
print("  Bonferroni 阈值应取 |z| >= 2.73（而非 1.96）。")
bonf = [(k, v) for k, v in out.items() if abs(v["z"]) >= 2.73]
print(f"  按 Bonferroni 校正后仍显著的分层：{[k for k,_ in bonf] or '无'}")

(AUD / "ev_corrected.json").write_text(json.dumps({
    "overround": ov, "old_formula_is_tautology": True,
    "old_mean": old, "by_bucket": out,
    "spread": spread, "bonferroni_sig": [k for k, _ in bonf],
}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"\n[落盘] audit/ev_corrected.json")
