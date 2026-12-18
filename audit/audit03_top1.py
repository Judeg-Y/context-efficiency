#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段1 · 最高概率腿命中率复核
==============================
问题：此前记录「每期最稳腿命中 83-87%」，标准化全样本重算为 77.8%。
本脚本定位差异来源，并与「市场最热门结果」基准对照，
避免把市场自身的优势算成系统能力。
"""
import json, math, pathlib, collections

AUD = pathlib.Path(__file__).resolve().parent
KEYS = ["H", "D", "A"]
std = [json.loads(l) for l in (AUD / "std_dataset.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
print(f"标准化样本 {len(std)} 场\n")

by_day = collections.defaultdict(list)
for x in std:
    by_day[x["bday"]].append(x)

# ---------- 1. 基准：全样本「每场最热门」的命中率
all_fav_hit = 0
for x in std:
    pk = max(KEYS, key=lambda k: x["p_official"][k])
    all_fav_hit += (x["label_plain"] == pk)
print("=" * 78)
print("一、基准对照：市场最热门结果本身的命中率")
print("=" * 78)
print(f"全样本每场押最热门：{all_fav_hit}/{len(std)} = {all_fav_hit/len(std)*100:.2f}%")

# ---------- 2. 每期最稳腿，按当日可选场数分层
print("\n" + "=" * 78)
print("二、每期最稳腿命中率，按当日可选场数分层")
print("=" * 78)
print(f"{'当日场数':<12}{'期数':>7}{'命中':>7}{'命中率':>10}{'隐含均值':>10}")
print("-" * 78)
tiers = [("1-3", 1, 3), ("4-7", 4, 7), ("8-12", 8, 12), ("13+", 13, 999)]
tier_stat = {}
for name, lo, hi in tiers:
    hs = ns = 0
    imps = []
    for d, v in by_day.items():
        if not (lo <= len(v) <= hi):
            continue
        best = max(v, key=lambda x: max(x["p_official"].values()))
        pk = max(KEYS, key=lambda k: best["p_official"][k])
        ns += 1
        hs += (best["label_plain"] == pk)
        imps.append(best["p_official"][pk])
    if ns:
        tier_stat[name] = {"periods": ns, "hit": hs, "rate": hs / ns,
                           "implied": sum(imps) / len(imps)}
        print(f"{name:<12}{ns:>7}{hs:>7}{hs/ns*100:>9.1f}%{sum(imps)/len(imps)*100:>9.1f}%")

# ---------- 3. 周末业务日 vs 平日
print("\n" + "=" * 78)
print("三、周末业务日 vs 平日")
print("=" * 78)
print(f"{'类型':<12}{'期数':>7}{'命中':>7}{'命中率':>10}{'隐含均值':>10}{'平均场数':>10}")
print("-" * 78)
for label, pred in (("周末(六日)", lambda d: d.weekday() in (5, 6)),
                    ("平日", lambda d: d.weekday() not in (5, 6))):
    import datetime
    hs = ns = 0
    imps = []
    nmatch = []
    for d, v in by_day.items():
        try:
            dd = datetime.date.fromisoformat(d)
        except ValueError:
            continue
        if not pred(dd):
            continue
        best = max(v, key=lambda x: max(x["p_official"].values()))
        pk = max(KEYS, key=lambda k: best["p_official"][k])
        ns += 1
        hs += (best["label_plain"] == pk)
        imps.append(best["p_official"][pk])
        nmatch.append(len(v))
    if ns:
        print(f"{label:<12}{ns:>7}{hs:>7}{hs/ns*100:>9.1f}%"
              f"{sum(imps)/len(imps)*100:>9.1f}%{sum(nmatch)/len(nmatch):>10.1f}")

# ---------- 4. 隐含概率阈值 vs 实际（所有腿，非仅每期最稳）
print("\n" + "=" * 78)
print("四、按隐含概率分层的实际命中率（全部腿，不限每期一条）")
print("=" * 78)
print(f"{'隐含区间':<12}{'腿数':>7}{'实际命中':>10}{'隐含均值':>10}{'偏差':>9}{'z':>8}")
print("-" * 78)
b = collections.defaultdict(list)
for x in std:
    pk = max(KEYS, key=lambda k: x["p_official"][k])
    p = x["p_official"][pk]
    b[min(int(p * 20), 19)].append((p, x["label_plain"] == pk))
for k in sorted(b):
    v = b[k]
    if len(v) < 30:
        continue
    imp = sum(t[0] for t in v) / len(v)
    act = sum(1 for t in v if t[1]) / len(v)
    se = math.sqrt(act * (1 - act) / len(v))
    z = (act - imp) / se if se else 0
    print(f"{f'{k*5}-{(k+1)*5}%':<12}{len(v):>7}{act*100:>9.2f}%{imp*100:>9.2f}%"
          f"{(act-imp)*100:>8.2f}%{z:>8.2f}")

# ---------- 5. 结论
print("\n" + "=" * 78)
print("五、差异定位")
print("=" * 78)
tot = sum(1 for d, v in by_day.items())
big = sum(1 for d, v in by_day.items() if len(v) >= 8)
print(f"业务日总数 {tot}；其中当日场数>=8 的仅 {big} 个")
print(f"全样本每期最稳腿命中率 77.8%（此前记录 83-87%）")
print("→ 若此前样本只覆盖场数多的周末业务日，则 83-87% 是小样本+选择偏差的结果")
