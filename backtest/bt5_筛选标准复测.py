#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回测五：筛选标准复测 —— 用「赔率阈值 + 客胜优先」筛腿，能不能对得上历史最稳的腿？
含训练/测试切分，避免在同一样本上既选参数又报结果。"""
import sys, math, datetime, statistics
sys.path.insert(0, "/workspace")
import jc
from collections import defaultdict

WEEKDAY = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}


def biz_key(m):
    pre = m["matchNumStr"][:2]
    if pre not in WEEKDAY:
        return None
    d = datetime.date.fromisoformat(m["matchDate"])
    for _ in range(3):
        if d.weekday() == WEEKDAY[pre]:
            break
        d -= datetime.timedelta(days=1)
    return f"{pre}|{d.isoformat()}"


res = []
cur = datetime.date(2026, 6, 1)
end = datetime.date(2026, 12, 12)
while cur <= end:
    stop = min(cur + datetime.timedelta(days=29), end)
    res += jc.fetch_results(cur.isoformat(), stop.isoformat())
    cur = stop + datetime.timedelta(days=1)

rows = []
for m in res:
    try:
        o = [float(m["h"]), float(m["d"]), float(m["a"])]
    except Exception:
        continue
    if m["winFlag"] not in ("H", "D", "A"):
        continue
    k = biz_key(m)
    if not k:
        continue
    q = [1 / x for x in o]
    s = sum(q)
    i = max(range(3), key=lambda x: q[x])
    rows.append({"bd": k, "num": m["matchNumStr"], "teams": f'{m["homeTeam"]}v{m["awayTeam"]}',
                 "p": q[i] / s, "o": o[i], "side": "HDA"[i],
                 "hit": 1 if m["winFlag"] == "HDA"[i] else 0, "date": m["matchDate"]})

g = defaultdict(list)
for r in rows:
    g[r["bd"]].append(r)
periods = {k: sorted(v, key=lambda x: -x["p"]) for k, v in g.items() if len(v) >= 12}
keys = sorted(periods.keys())
mid = len(keys) // 2
train, test = keys[:mid], keys[mid:]
print(f"总 {len(periods)} 期 | 训练集 {len(train)} 期（{train[0]} ~ {train[-1]}）"
      f" | 测试集 {len(test)} 期（{test[0]} ~ {test[-1]}）")


def evaluate(sel_keys, pick_fn, label):
    """pick_fn(period_legs) -> 选中的腿列表"""
    legs_all, per_hits, tk2 = [], [], []
    cover = 0
    for k in sel_keys:
        v = periods[k]
        sel = pick_fn(v)
        if not sel:
            continue
        cover += 1
        legs_all += sel
        per_hits.append(sum(x["hit"] for x in sel))
        if len(sel) >= 2:
            tk2.append(all(x["hit"] for x in sel[:2]))
    if not legs_all:
        print(f"{label:<34} 无可用腿")
        return
    n = len(legs_all)
    hit = sum(x["hit"] for x in legs_all) / n
    exp = sum(x["p"] for x in legs_all) / n
    se = math.sqrt(exp * (1 - exp) / n)
    o = sum(x["o"] for x in legs_all) / n
    s2 = f"{sum(tk2)/len(tk2)*100:.0f}%({len(tk2)}期)" if tk2 else "-"
    print(f"{label:<34}{cover:>4}/{len(sel_keys):<4}{n:>5}{exp*100:>8.1f}%{hit*100:>8.1f}%"
          f"{(hit-exp)*100:>7.1f}%{(hit-exp)/se:>6.2f}{o:>6.2f}{(hit*o-1)*100:>8.1f}%{s2:>13}")


def hdr(t):
    print("\n" + "=" * 118)
    print(t)
    print("=" * 118)
    print(f"{'筛法':<34}{'覆盖期数':>9}{'腿数':>5}{'隐含':>9}{'实际':>9}{'偏差':>8}{'z':>6}"
          f"{'均赔':>6}{'EV实际':>9}{'前2腿全中':>13}")


# ---------- 训练集：扫参数 ----------
hdr("一、训练集：扫赔率阈值（不区分主客）")
for th in (1.12, 1.15, 1.18, 1.20, 1.25, 1.30, 1.40):
    evaluate(train, lambda v, th=th: [x for x in v if x["o"] <= th], f"赔率 ≤{th}")

hdr("二、训练集：阈值 × 主客")
for th in (1.15, 1.18, 1.20, 1.25, 1.30):
    evaluate(train, lambda v, th=th: [x for x in v if x["o"] <= th and x["side"] == "A"],
             f"赔率 ≤{th} 且客胜")
    evaluate(train, lambda v, th=th: [x for x in v if x["o"] <= th and x["side"] == "H"],
             f"赔率 ≤{th} 且主胜")

hdr("三、训练集：基线对照")
evaluate(train, lambda v: v[:1], "基线：每期隐含最高 1 条")
evaluate(train, lambda v: v[:2], "基线：每期隐含最高 2 条")
evaluate(train, lambda v: [x for x in v[:3] if x["side"] == "A"][:1], "基线：前3稳里的客胜")
evaluate(train, lambda v: [x for x in v if x["side"] == "A"][:1], "每期客胜隐含最高 1 条")

# ---------- 测试集：验证训练集选出的规则 ----------
hdr("四、测试集验证（规则在训练集选定，此处为样本外）")
print(">> 训练集选出的主规则：赔率 ≤1.20；客胜优先")
evaluate(test, lambda v: [x for x in v if x["o"] <= 1.20], "★ 赔率 ≤1.20（全部）")
evaluate(test, lambda v: [x for x in v if x["o"] <= 1.20 and x["side"] == "A"],
         "★ 赔率 ≤1.20 且客胜")
evaluate(test, lambda v: [x for x in v if x["o"] <= 1.20 and x["side"] == "H"],
         "  赔率 ≤1.20 且主胜")
print(">> 邻近阈值（看是否只是 1.20 附近运气好）")
for th in (1.15, 1.18, 1.25, 1.30):
    evaluate(test, lambda v, th=th: [x for x in v if x["o"] <= th], f"  赔率 ≤{th}")
print(">> 基线对照")
evaluate(test, lambda v: v[:1], "  基线：每期隐含最高 1 条")
evaluate(test, lambda v: v[:2], "  基线：每期隐含最高 2 条")

hdr("五、全样本（60 期）合并结果")
evaluate(keys, lambda v: [x for x in v if x["o"] <= 1.20], "赔率 ≤1.20（全部）")
evaluate(keys, lambda v: [x for x in v if x["o"] <= 1.20 and x["side"] == "A"],
         "赔率 ≤1.20 且客胜")
evaluate(keys, lambda v: [x for x in v if x["o"] <= 1.20 and x["side"] == "H"],
         "赔率 ≤1.20 且主胜")
evaluate(keys, lambda v: v[:1], "基线：每期隐含最高 1 条")

# 逐期明细：标准筛出的腿 vs 实际最稳的腿
print("\n" + "=" * 118)
print("六、逐期对照：标准筛出的腿是否就是当期最稳的那条")
print("=" * 118)
print(f"{'业务期':<18}{'当期隐含最高':<30}{'命中':<6}{'标准筛出(≤1.20)':<34}{'命中':<6}")
ok = bad = 0
for k in keys:
    v = periods[k]
    t1 = v[0]
    sel = [x for x in v if x["o"] <= 1.20]
    best = max(sel, key=lambda x: x["p"]) if sel else None
    same = best is not None and best["num"] == t1["num"]
    ok += same
    bad += (not same)
    print(f"{k:<18}{t1['teams'][:14]+' '+('✓' if t1['hit'] else '✗'):<30}"
          f"{'':<6}{(best['teams'][:14]+' '+('✓' if best['hit'] else '✗')) if best else '（无）':<34}"
          f"{'一致' if same else '不同':<6}")
print(f"\n标准筛出的最稳腿 == 当期隐含最高腿：{ok}/{ok+bad} 期")
