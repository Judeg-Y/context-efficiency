"""每日筛选回测：用 2026-09-22 ~ 2026-12-20 共 84 个业务日 / 1034 场（有胜平负赔率与赛果）
检验“每天只挑 4/6/8 场”是否能提高/保证命中率。

只做研究，不改变正式模型。
"""
import collections
import json
import math
import pathlib
from statistics import mean

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_rows():
    h = json.loads((ROOT / "jc_data/history.json").read_text(encoding="utf-8"))
    rows = []
    for r in h:
        try:
            hg, ag = map(int, r["sectionsNo999"].split(":"))
            lab = "H" if hg > ag else ("A" if hg < ag else "D")
            o = {"H": float(r["h"]), "D": float(r["d"]), "A": float(r["a"])}
            if min(o.values()) <= 0:
                continue
            inv = {k: 1 / v for k, v in o.items()}
            s = sum(inv.values())
            p = {k: inv[k] / s for k in "HDA"}
            fav = max(p, key=p.get)
            rows.append({
                "date": r["matchDate"], "num": r["matchNumStr"], "league": r["leagueNameAbbr"],
                "home": r["homeTeam"], "away": r["awayTeam"], "score": r["sectionsNo999"],
                "lab": lab, "fav": fav, "pf": p[fav], "pH": p["H"], "pD": p["D"], "pA": p["A"],
                "odds_fav": o[fav], "goalline": r.get("goalLine", ""),
                "hit": lab == fav,
            })
        except Exception:
            continue
    return rows


def summarize(sel_days, label):
    """sel_days: list of (date, [match rows])"""
    if not sel_days:
        return None
    legs = [m for _, ms in sel_days for m in ms]
    hits = sum(m["hit"] for m in legs)
    all_hit = sum(1 for _, ms in sel_days if ms and all(m["hit"] for m in ms))
    ret = sum(math.prod(m["odds_fav"] for m in ms) for _, ms in sel_days if ms and all(m["hit"] for m in ms))
    # distribution of legs hit per day (for fixed K use K; else use len)
    print(f"\n[{label}] days={len(sel_days)} legs={len(legs)} avg_legs/day={len(legs)/len(sel_days):.2f} "
          f"leg_hit={hits/len(legs)*100:.1f}% all_hit_days={all_hit}/{len(sel_days)} ({all_hit/len(sel_days)*100:.1f}%) "
          f"leg_EV={sum(m['odds_fav']*m['hit'] for m in legs)/len(legs)*100-100:+.1f}% parlay_ROI={ret/len(sel_days)*100-100:+.1f}%")
    return {"days": len(sel_days), "legs": len(legs), "leg_hit_pct": round(hits / len(legs) * 100, 1),
            "all_hit_days": all_hit, "all_hit_day_pct": round(all_hit / len(sel_days) * 100, 1),
            "leg_ev_pct": round(sum(m["odds_fav"] * m["hit"] for m in legs) / len(legs) * 100 - 100, 1),
            "parlay_roi_pct": round(ret / len(sel_days) * 100 - 100, 1)}


def by_day(rows):
    g = collections.defaultdict(list)
    for r in rows:
        g[r["date"]].append(r)
    return sorted(g.items())


def topk(days, K, min_legs=None):
    min_legs = K if min_legs is None else min_legs
    out = []
    for d, ms in days:
        ms = sorted(ms, key=lambda x: -x["pf"])
        if len(ms) < min_legs:
            continue
        take = ms[:min(K, len(ms))]
        if len(take) == K:
            out.append((d, take))
    return out


def threshold(days, T, K, fill=False):
    out = []
    for d, ms in days:
        cand = sorted([m for m in ms if m["pf"] >= T], key=lambda x: -x["pf"])
        if len(cand) < K and fill:
            rest = sorted([m for m in ms if m["pf"] < T], key=lambda x: -x["pf"])
            cand = cand + rest[:K - len(cand)]
        if len(cand) >= K:
            out.append((d, cand[:K]))
    return out


def rule(days, fn, K, fill=False):
    out = []
    for d, ms in days:
        cand = sorted([m for m in ms if fn(m)], key=lambda x: -x["pf"])
        if len(cand) < K and fill:
            rest = sorted([m for m in ms if not fn(m)], key=lambda x: -x["pf"])
            cand = cand + rest[:K - len(cand)]
        if len(cand) >= K:
            out.append((d, cand[:K]))
    return out


def monthly(sel_days):
    g = collections.defaultdict(list)
    for d, ms in sel_days:
        g[d[:7]].append((d, ms))
    for mon in sorted(g):
        summarize(g[mon], f"月度 {mon}")


def main():
    rows = load_rows()
    days = by_day(rows)
    print(f"数据：{len(rows)} 场 / {len(days)} 个业务日 / {days[0][0]} ~ {days[-1][0]}；日均 {len(rows)/len(days):.1f} 场")
    out = {"rows": len(rows), "days": len(days), "from": days[0][0], "to": days[-1][0]}

    # 1) 分桶
    print("\n=== 市场热门概率分桶（市场p_fav vs 实际命中，EV=命中率*赔率-1）===")
    edges = [0, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 1.0]
    for a, b in zip(edges[:-1], edges[1:]):
        g = [x for x in rows if a <= x["pf"] < b]
        if not g:
            continue
        hit = sum(x["hit"] for x in g)
        ev = sum(x["odds_fav"] * x["hit"] for x in g) / len(g) - 1
        print(f"  {a:.2f}-{b:.2f}: n={len(g):3d} 命中={hit/len(g)*100:5.1f}% "
              f"市场平均={sum(x['pf'] for x in g)/len(g)*100:5.1f}% EV={ev*100:+6.1f}% 均赔={sum(x['odds_fav'] for x in g)/len(g):.2f}")

    # 2) 每天取 p_fav 最高的 K 场
    print("\n=== 每天按 p_fav 取前 K 场（只统计够 K 场的天）===")
    res_top = {}
    for K in (4, 6, 8):
        sel = topk(days, K)
        res_top[K] = summarize(sel, f"Top{K}")
    out["topk"] = res_top
    print("\nTop4 月度稳定性：")
    monthly(topk(days, 4))

    # 3) 阈值规则（每天取满足阈值的前 K 场，只统计当天够 K 场）
    print("\n=== 阈值/范围规则：当天满足条件的前 K 场 ===")
    rules = {
        "pf>=0.55": lambda m: m["pf"] >= 0.55,
        "pf>=0.60": lambda m: m["pf"] >= 0.60,
        "pf>=0.65": lambda m: m["pf"] >= 0.65,
        "pf 0.60-0.80": lambda m: 0.60 <= m["pf"] < 0.80,
        "pf>=0.60且主队热门": lambda m: m["pf"] >= 0.60 and m["fav"] == "H",
        "pf>=0.55且平赔概率<0.22": lambda m: m["pf"] >= 0.55 and m["pD"] < 0.22,
        "pf>=0.60主队+平概率<0.24": lambda m: m["pf"] >= 0.60 and m["fav"] == "H" and m["pD"] < 0.24,
    }
    out["rules"] = {}
    for name, fn in rules.items():
        g = [m for m in rows if fn(m)]
        if not g:
            continue
        hit = sum(m["hit"] for m in g) / len(g)
        ev = sum(m["odds_fav"] * m["hit"] for m in g) / len(g) - 1
        dcount = collections.Counter(m["date"] for m in g)
        print(f"\n规则 {name}: n={len(g)} 命中={hit*100:.1f}% 均pf={sum(m['pf'] for m in g)/len(g)*100:.1f}% "
              f"EV={ev*100:+.1f}% 有场天={len(dcount)} ≥4场天={sum(1 for v in dcount.values() if v>=4)} "
              f"≥6场天={sum(1 for v in dcount.values() if v>=6)} ≥8场天={sum(1 for v in dcount.values() if v>=8)}")
        for K in (4, 6):
            sel = rule(days, fn, K)
            r = summarize(sel, f"  {name} → 取{K}（须≥{K}场）")
        out["rules"][name] = {"n": len(g), "hit_pct": round(hit * 100, 1), "ev_pct": round(ev * 100, 1),
                              "days_ge4": sum(1 for v in dcount.values() if v >= 4),
                              "days_ge6": sum(1 for v in dcount.values() if v >= 6),
                              "days_ge8": sum(1 for v in dcount.values() if v >= 8)}

    # 4) 时间切分稳定性：前 2/3 天 vs 后 1/3 天
    print("\n=== 时间切分稳定性 ===")
    mid = days[int(len(days) * 2 / 3)][0]
    early = [(d, ms) for d, ms in days if d < mid]
    late = [(d, ms) for d, ms in days if d >= mid]
    print(f"切分日 {mid}: 前段 {len(early)} 天，后段 {len(late)} 天")
    for tag, dset in [("前段", early), ("后段", late)]:
        summarize(topk(dset, 4), f"{tag} Top4")
        r60 = [(d, [m for m in sorted(ms, key=lambda x: -x['pf']) if m['pf'] >= 0.60][:4])
               for d, ms in dset if len([m for m in ms if m['pf'] >= 0.60]) >= 4]
        summarize(r60, f"{tag} pf>=0.60→Top4")

    (ROOT / "research/shadow/daily_filter_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nsaved research/shadow/daily_filter_result.json")


if __name__ == "__main__":
    main()
