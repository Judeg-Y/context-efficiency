#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重建 2026-12-13 业务日 8 场的预测账本并结算（Brier / logloss / 逐腿命中）"""
import sys, json, math
sys.path.insert(0, "/workspace")
import jc

BD = "2026-12-13"
K = jc.OUTCOME_KEYS
CN = jc.OUTCOME_CN

# 从上一会话的模型输出恢复：num -> (模型概率[H,D,A], 市场概率[H,D,A], 官方赔率, LLM修正)
PRED = {
    "周日009": ([.240, .297, .463], [.248, .303, .448], [3.50, 2.90, 1.97], [0, 0, 0]),
    "周日010": ([.315, .303, .382], [.315, .303, .382], [2.90, 2.90, 2.23], [0, 0, 0]),
    "周日011": ([.379, .281, .340], [.379, .281, .340], [2.34, 3.29, 2.45], [0, 0, 0]),
    "周日015": ([.232, .256, .511], [.232, .256, .511], [3.80, 3.65, 1.66], [0, 0, 0]),
    "周日016": ([.288, .223, .489], [.279, .223, .499], [3.51, 4.15, 1.63], [.06, -.01, -.05]),
    "周日018": ([.302, .248, .451], [.302, .248, .451], [2.89, 3.50, 1.97], [0, 0, 0]),
    "周日019": ([.426, .276, .298], [.416, .277, .306], [2.15, 3.15, 2.80], [.05, 0, -.05]),
    "周日020": ([.432, .270, .299], [.439, .269, .292], [1.92, 3.30, 3.18], [-.04, 0, .04]),
}
NAME = {"周日009": "桑德兰v诺丁汉", "周日010": "洛里昂v里尔", "周日011": "美因茨v弗赖堡",
        "周日015": "考文垂v维拉", "周日016": "霍芬海姆v拜仁", "周日018": "水晶宫v曼联",
        "周日019": "那不勒斯v米兰", "周日020": "里昂v马赛"}
# 让球(+1) 概率（Poisson 换算）
HCP = {"周日015": {"H": .487, "D": .247, "A": .266}}
HCP_ODDS = {"周日015": [1.92, 3.20, 3.28]}

# 用户原票 A
TICKETS = {
    "A 你的原票": {"周日009": ("had", "A"), "周日010": ("had", "D"), "周日011": ("had", "H"),
                   "周日015": ("hhad", "A"), "周日016": ("had", "H"), "周日018": ("had", "H"),
                   "周日019": ("had", "A"), "周日020": ("had", "D")},
    "B 换019": {"周日009": ("had", "A"), "周日010": ("had", "D"), "周日011": ("had", "H"),
                "周日015": ("hhad", "A"), "周日016": ("had", "H"), "周日018": ("had", "H"),
                "周日019": ("had", "H"), "周日020": ("had", "D")},
    "C 换019+020": {"周日009": ("had", "A"), "周日010": ("had", "D"), "周日011": ("had", "H"),
                    "周日015": ("hhad", "A"), "周日016": ("had", "H"), "周日018": ("had", "H"),
                    "周日019": ("had", "H"), "周日020": ("had", "A")},
    "D 全取EV最高": {"周日009": ("had", "A"), "周日010": ("had", "H"), "周日011": ("had", "D"),
                     "周日015": ("hhad", "A"), "周日016": ("had", "H"), "周日018": ("had", "A"),
                     "周日019": ("had", "H"), "周日020": ("had", "A")},
    "E 命中率优先": {"周日009": ("had", "A"), "周日010": ("had", "A"), "周日011": ("had", "H"),
                     "周日015": ("had", "A"), "周日016": ("had", "A"), "周日018": ("had", "A"),
                     "周日019": ("had", "H"), "周日020": ("had", "H")},
}

res = {m["matchNumStr"]: m for m in jc.fetch_results(BD, "2026-12-14")}

def brier(p, idx):
    return sum((p[i] - (1 if i == idx else 0)) ** 2 for i in range(3))

def logloss(p, idx):
    return -math.log(max(p[idx], 1e-9))

print("=" * 92)
print("一、逐场对照")
print("=" * 92)
print(f"{'场次':<8}{'对阵':<18}{'比分':<8}{'实际':<5}{'模型首选':<9}{'模型给实际':>10}{'市场给实际':>10}{'LLM':>7}")
print("-" * 92)

rows = []
for num in sorted(PRED):
    pm, pk, odds, llm = PRED[num]
    m = res[num]
    idx = K.index(m["winFlag"])
    score = m["sectionsNo999"]
    fav = max(range(3), key=lambda i: pm[i])
    hit_fav = "✓" if fav == idx else "✗"
    rows.append({"num": num, "idx": idx, "pm": pm, "pk": pk, "odds": odds, "llm": llm,
                 "score": score, "fav": fav, "brier_m": brier(pm, idx), "brier_k": brier(pk, idx),
                 "ll_m": logloss(pm, idx), "ll_k": logloss(pk, idx)})
    print(f"{num:<8}{NAME[num]:<18}{score:<8}{CN[m['winFlag']]:<5}"
          f"{CN[K[fav]]+hit_fav:<9}{pm[idx]*100:>9.1f}%{pk[idx]*100:>9.1f}%{llm[idx]:>7.2f}")

print("-" * 92)
n = len(rows)
bm = sum(r["brier_m"] for r in rows) / n
bk = sum(r["brier_k"] for r in rows) / n
lm = sum(r["ll_m"] for r in rows) / n
lk = sum(r["ll_k"] for r in rows) / n
print(f"模型 Brier {bm:.4f}  市场 Brier {bk:.4f}  差 {bm-bk:+.4f}（负=模型更好）")
print(f"模型 logloss {lm:.4f}  市场 logloss {lk:.4f}  差 {lm-lk:+.4f}（负=模型更好）")
favhit = sum(1 for r in rows if r["fav"] == r["idx"])
mkfav = sum(1 for r in rows if max(range(3), key=lambda i: r["pk"][i]) == r["idx"])
print(f"模型首选命中 {favhit}/{n}   市场首选命中 {mkfav}/{n}")

print("\n" + "=" * 92)
print("二、票面对照（按昨天赔率）")
print("=" * 92)
for tname, picks in TICKETS.items():
    hits, legs, odds_all = 0, [], 1.0
    for num, (kind, k) in picks.items():
        m = res[num]
        if kind == "had":
            ok = (m["winFlag"] == k)
            o = PRED[num][2][K.index(k)]
        else:
            hg, ag = [int(x) for x in m["sectionsNo999"].split(":")]
            line = int(float(m.get("goalLine") or 0))
            diff = hg + line - ag
            actual = "H" if diff > 0 else ("D" if diff == 0 else "A")
            ok = (actual == k)
            o = HCP_ODDS[num][K.index(k)]
        hits += ok
        odds_all *= o
        legs.append(f"{num[-3:]}{'让' if kind=='hhad' else ''}{CN[k]}{'✓' if ok else '✗'}")
    print(f"\n{tname}")
    print(f"  {' '.join(legs)}")
    print(f"  命中 {hits}/8   合计赔率 {odds_all:.0f} 倍")
    print(f"  若 8 场全中：2元 → {2*odds_all:,.0f}元    100元 → {100*odds_all:,.0f}元")

print("\n" + "=" * 92)
print("三、LLM 修正的得与失（只看了 3 场有修正）")
print("=" * 92)
for r in rows:
    if any(abs(x) > 1e-9 for x in r["llm"]):
        d = r["brier_m"] - r["brier_k"]
        print(f"{r['num']} {NAME[r['num']]}: 修正 {r['llm']}  Brier差 {d:+.4f}  "
              f"{'修正帮了忙' if d < 0 else '修正帮了倒忙'}")

jc.write_json(jc.DATA / "settle_2026-12-13.json",
              {"rows": [{k: v for k, v in r.items()} for r in rows],
               "brier_model": bm, "brier_market": bk,
               "logloss_model": lm, "logloss_market": lk,
               "model_fav_hit": favhit, "market_fav_hit": mkfav})
