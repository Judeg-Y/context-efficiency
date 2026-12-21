#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
[已作废·仅存档] 按 12-18 情报复盘逻辑重标 2026-12-20 情报，并输出 12 场预测/选腿建议。
12-20 结果证伪：该小样本规则导致错剔 007/011（两场热门均赢）；12-20 情报重标已回滚，
情报仅陈列、不参与概率/选腿硬筛。请勿再用本脚本规则选腿。


12-18 复盘结论（n=18，前瞻首批）：
  - for_favorite（支持热门）5/7 一致；against_favorite（看衰热门）0/11 一致
  - injury 4/9 最好；tactics 1/7；rotation 0/2
  - 因此 against_favorite 需更严格：核心球员确认缺阵 + 替补明显降级 + 赔率未反映，
    且不能被对手同等缺阵对冲；不满足则降级为 neutral。
本脚本：
  1. 重标 ledger/intel/2026-12-20.json（保留 direction_original，写入 retag_note）
  2. 输出 12 场预测表（概率不变，仍为官方去水/市场锚）
  3. 给出两个 8 串 1 候选：A 纯市场求解器；B 情报逻辑过滤（剔除仍为 against 的 007/011）
"""
import json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
BD = "2026-12-20"
KEYMAP = {"H": "H", "D": "D", "A": "A"}

# 保留 against 的两条：核心缺阵且对手无同等缺阵（其余 against 降级 neutral）
KEEP_AGAINST = [
    ("周日007", "伍德"),      # 核心前锋伍德 + 主力中卫穆里略缺/停
    ("周日011", "马竞5将缺阵"),  # 阿尔瓦雷斯、瑟洛特、卢克曼、巴埃纳、希乌尔曼
]
NEUTRAL_REASONS = {
    "周日005": "杯赛对低级别南锡（热门71.4%），轮换/伤缺已被赔率定价，且对手也有伤",
    "周日006": "双方均有核心伤缺（水晶宫 Ahanor/Timber/Doucouré 等），对冲",
    "周日009": "卡利亚里同样多人缺阵+门迪停赛，对冲",
    "周日010": "Muslija/Scherhant 非核心主力",
    "周日014": "Schallenberg/Vozar 仅为存疑(reported)且非核心",
    "周日015": "那不勒斯 8 人伤缺（含德布劳内等）明显对冲且更重",
}


def main():
    ip = ROOT / "ledger" / "intel" / f"{BD}.json"
    data = json.loads(ip.read_text(encoding="utf-8"))
    flags = data["flags"]

    changed = 0
    for f in flags:
        if f.get("direction") != "against_favorite":
            continue
        keep = any(f["num"] == n and key in f["claim"] for n, key in KEEP_AGAINST)
        if keep:
            f["retag_note"] = "保留 against：核心确认缺阵且对手无同等缺阵（12-18 逻辑）"
            continue
        f["direction_original"] = "against_favorite"
        f["direction"] = "neutral"
        f["retag_note"] = "按 12-18 复盘逻辑降级 neutral：" + NEUTRAL_REASONS.get(f["num"], "证据不足/对冲")
        changed += 1
    ip.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"重标完成：neutral 化 {changed} 条，保留 against {sum(1 for f in flags if f['direction']=='against_favorite')} 条")

    pred = json.loads((ROOT / "ledger" / "predictions" / f"{BD}_25c5a9cd6941.json").read_text(encoding="utf-8"))
    matches = [m for m in pred["matches"] if m["num"] >= "周日004"]
    by_num = {}
    for f in flags:
        by_num.setdefault(f["num"], []).append(f)

    rows = []
    for m in matches:
        p = m["p_final"]; o = m["odds_official"]
        fav = max(("H", "D", "A"), key=lambda k: p[k])
        fl = by_num.get(m["num"], [])
        n_for = sum(1 for x in fl if x["direction"] == "for_favorite")
        n_against = sum(1 for x in fl if x["direction"] == "against_favorite")
        n_neu = sum(1 for x in fl if x["direction"] == "neutral")
        grade = "谨慎（看衰热门）" if n_against > 0 else ("支持" if n_for > 0 else "中性")
        rows.append({"num": m["num"], "league": m["league"], "home": m["home"], "away": m["away"],
                     "time": m["time"], "official": o,
                     "p": {k: round(p[k], 4) for k in ("H", "D", "A")},
                     "fav": fav, "fav_cn": {"H": "主胜", "D": "平", "A": "客胜"}[fav],
                     "fav_p": round(p[fav], 4), "fav_odd": o[fav],
                     "intel_for": n_for, "intel_against": n_against, "intel_neutral": n_neu,
                     "grade": grade,
                     "flags": [{"direction": x["direction"], "claim": x["claim"],
                                "original": x.get("direction_original")} for x in fl]})

    def ticket(nums):
        odds = 1.0; hit = 1.0
        legs = []
        for r in rows:
            if r["num"] not in nums:
                continue
            o = r["official"][r["fav"]]; p = r["fav_p"]
            odds *= o; hit *= p
            legs.append({"num": r["num"], "pick": r["fav"], "pick_cn": r["fav_cn"],
                         "odd": o, "p": p, "ev_factor": round(o * p, 4)})
        return {"nums": nums, "legs": legs, "odds": round(odds, 2),
                "hit_prob": round(hit, 6), "hit_pct": round(hit * 100, 3),
                "ev": round(hit * odds - 1, 4), "ev_pct": round((hit * odds - 1) * 100, 1)}

    A = ticket(["周日005", "周日012", "周日004", "周日013", "周日010", "周日011", "周日009", "周日007"])
    B = ticket(["周日005", "周日012", "周日004", "周日013", "周日010", "周日009", "周日014", "周日008"])
    out = {"bday": BD, "rows": rows, "ticket_A_market": A, "ticket_B_intel_filtered": B}
    outp = ROOT / "research" / "out" / "pred_2026-12-20_intel_logic.json"
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n场次 对阵 | 官方赔率 | 概率(主/平/客) | 热门 | 情报(for/neu/against) | 评级")
    for r in rows:
        print(f"{r['num']} {r['league']} {r['home']} vs {r['away']} | "
              f"{r['official']['H']}/{r['official']['D']}/{r['official']['A']} | "
              f"{r['p']['H']:.3f}/{r['p']['D']:.3f}/{r['p']['A']:.3f} | "
              f"{r['fav_cn']} {r['fav_p']*100:.1f}%@{r['fav_odd']} | "
              f"{r['intel_for']}/{r['intel_neutral']}/{r['intel_against']} | {r['grade']}")
    for name, t in [("A 纯市场", A), ("B 情报过滤", B)]:
        print(f"\n{name}: 命中 {t['hit_pct']}% 赔率 {t['odds']} EV {t['ev_pct']}%")
        print("  " + " ".join(f"{l['num']}{l['pick_cn']}({l['odd']})" for l in t["legs"]))


if __name__ == "__main__":
    main()
