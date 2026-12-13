#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评估用户的 8串1 票面：胜平负腿用 CLR 模型，让球腿用 Poisson 进球模型换算"""
import sys, json, math, itertools
sys.path.insert(0, "/workspace")
import jc

BD = "2026-12-13"
PICKS = {
    "周日009": ("had", "A"), "周日010": ("had", "D"), "周日011": ("had", "H"),
    "周日015": ("hhad", "A"), "周日016": ("had", "H"), "周日018": ("had", "H"),
    "周日019": ("had", "A"), "周日020": ("had", "D"),
}
CN = jc.OUTCOME_CN

matches = jc.read_json(jc.DATA / f"matches_{BD}.json", [])
intel = {x["num"]: x for x in (jc.read_json(jc.DATA / f"intel_{BD}.json", []) or [])}
weights = jc.load_weights()
by_team = jc.build_team_history(jc.read_json(jc.DATA / "history.json", []) or [])


def pois_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def score_matrix(lh, la, maxg=10):
    """返回 1x2 概率"""
    h = d = a = 0.0
    for i in range(maxg + 1):
        for j in range(maxg + 1):
            p = pois_pmf(i, lh) * pois_pmf(j, la)
            if i > j:
                h += p
            elif i == j:
                d += p
            else:
                a += p
    s = h + d + a
    return h / s, d / s, a / s


def fit_lambdas(target):
    """网格搜索 λ主/λ客，使 Poisson 隐含 1x2 贴近市场"""
    best, best_err = (1.3, 1.2), 1e9
    for lh in [x / 20 for x in range(4, 81)]:
        for la in [x / 20 for x in range(4, 81)]:
            h, d, a = score_matrix(lh, la)
            err = (h - target[0]) ** 2 + (d - target[1]) ** 2 + (a - target[2]) ** 2
            if err < best_err:
                best, best_err = (lh, la), err
    return best, best_err


def handicap_prob(lh, la, line, pick, maxg=10):
    """让球盘：主队进球 + line 后比较"""
    p = 0.0
    for i in range(maxg + 1):
        for j in range(maxg + 1):
            pr = pois_pmf(i, lh) * pois_pmf(j, la)
            hi, ai = i + line, j
            if pick == "H" and hi > ai:
                p += pr
            elif pick == "D" and hi == ai:
                p += pr
            elif pick == "A" and hi < ai:
                p += pr
    return p


print("=" * 78)
tot_odds, tot_hit = 1.0, 1.0
rows = []
for m in matches:
    num = m["num"]
    it = intel.get(num, {})
    r = jc.model_predict(m, it, weights, by_team)
    if not r:
        print(f"{num} 无市场数据，跳过")
        continue
    kind, pick = PICKS[num]
    pm = r["p_model"]

    if kind == "had":
        idx = jc.OUTCOME_KEYS.index(pick)
        p = pm[idx]
        odd = m["official"][pick]
        line = None
        detail = f"模型 {CN[pick]} {p*100:.1f}%（市场 {r['p_market'][idx]*100:.1f}%）"
    else:
        line = float(m["hhad"]["line"])
        (lh, la), err = fit_lambdas(r["p_model"])
        p = handicap_prob(lh, la, line, pick)
        odd = m["hhad"][pick]
        h1 = handicap_prob(lh, la, line, "H")
        d1 = handicap_prob(lh, la, line, "D")
        a1 = handicap_prob(lh, la, line, "A")
        detail = (f"Poisson λ主={lh:.2f} λ客={la:.2f} | 让球({line:+.0f}) "
                  f"胜{h1*100:.1f}% 平{d1*100:.1f}% 负{a1*100:.1f}%")

    ev = p * odd - 1
    tot_odds *= odd
    tot_hit *= p
    rows.append({"num": num, "match": f"{m['home']} vs {m['away']}", "kind": kind,
                 "pick": pick, "p": p, "odd": odd, "ev": ev, "detail": detail,
                 "line": line, "intel": it, "m": m, "r": r})

print(f"{'场次':<8}{'对阵':<22}{'押注':<12}{'概率':>7}{'赔率':>7}{'单腿EV':>9}")
print("-" * 78)
for x in rows:
    lab = CN[x["pick"]] if x["kind"] == "had" else f"让{x['line']:+.0f}{CN[x['pick']]}"
    print(f"{x['num']:<8}{x['match']:<22}{lab:<12}{x['p']*100:>6.1f}%{x['odd']:>7.2f}"
          f"{x['ev']*100:>8.1f}%")
print("-" * 78)
print(f"{'合计':<52}{tot_hit*100:>6.2f}%{tot_odds:>7.1f}{100*(tot_hit*tot_odds-1):>8.1f}%")
print(f"\n8串1 命中概率 {tot_hit*100:.3f}%  （约 1/{1/tot_hit:.0f}）")
print(f"合计赔率 {tot_odds:.1f} 倍，票面 EV {100*(tot_hit*tot_odds-1):+.1f}%")

print("\n" + "=" * 78)
print("逐场明细")
print("=" * 78)
for x in rows:
    it = x["intel"]
    print(f"\n■ {x['num']} {x['match']}  [{x['m']['league']}] {x['m']['date']} {x['m']['time']}")
    print(f"  {x['detail']}")
    print(f"  官方赔率 {x['m']['official']}  公司数 {len(x['m']['books'])}  "
          f"离散 {[round(v,3) for v in x['m']['market_sd']]}")
    if it.get("direction"):
        print(f"  情报方向: {it['direction']}  信心: {it.get('confidence','')}")
    if it.get("basis"):
        print(f"  依据: {it['basis']}")
    if it.get("risk"):
        print(f"  风险: {it['risk']}")
    if it.get("conflict"):
        print(f"  数据冲突: {it['conflict']}")
    if it.get("sources"):
        print(f"  来源 {len(it['sources'])} 个")

jc.write_json(jc.DATA / "ticket_eval.json",
              {"rows": [{k: v for k, v in x.items() if k not in ("m", "r", "intel")} for x in rows],
               "tot_odds": tot_odds, "tot_hit": tot_hit, "ev": tot_hit * tot_odds - 1})
