#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段1 · 标准化数据集 + 回测重跑
================================
在 audit01 判定字段语义后：
  1. 从原始赛果构建标准化数据集（保留原始→标准化映射）
  2. 独立推导普通胜平负 / 让球胜平负两个标签
  3. 标记不可用样本（延期/取消/无比分/无赔率）
  4. 重跑关键回测结论，与修正前对照

产出：
  audit/std_dataset.jsonl     标准化数据集
  audit/mapping.json          原始→标准化映射
  audit/backtest_rerun.json   回测重跑结果
"""
import sys, json, math, pathlib, datetime, collections

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import jc

AUD = pathlib.Path(__file__).resolve().parent
RAW = AUD / "raw_results.json"
KEYS = ["H", "D", "A"]
CN = {"H": "主胜", "D": "平", "A": "客胜"}


def parse_score(s):
    if not s or ":" not in str(s):
        return None
    try:
        a, b = str(s).split(":")
        return int(a), int(b)
    except (ValueError, TypeError):
        return None


def parse_line(gl):
    if gl in (None, ""):
        return None
    try:
        return int(float(gl))
    except (ValueError, TypeError):
        return None


def outcome(hg, ag):
    return "H" if hg > ag else "A" if hg < ag else "D"


def devig(odds):
    """等比例去水"""
    q = [1.0 / o for o in odds]
    s = sum(q)
    return [x / s for x in q], s - 1.0


def brier(p, idx):
    return sum((p[i] - (1.0 if i == idx else 0.0)) ** 2 for i in range(3))


def logloss(p, idx):
    return -math.log(max(p[idx], 1e-12))


def bday(rec):
    """
    业务日：体彩场次编号按业务日划分，周六晚+周日凌晨同属周六。
    用 matchNumStr 前缀（周一..周日）反推：若与 matchDate 星期不符，说明是跨午夜场次，
    业务日 = matchDate - 1 天。
    """
    prefix = (rec.get("num") or "")[:2]
    dow = {"周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4, "周六": 5, "周日": 6}.get(prefix)
    try:
        d = datetime.date.fromisoformat(rec["date"])
    except (KeyError, TypeError, ValueError):
        return rec.get("date")
    if dow is None or dow == d.weekday():
        return d.isoformat()
    return (d - datetime.timedelta(days=1)).isoformat()


def main():
    rows = json.loads(RAW.read_text(encoding="utf-8"))
    print(f"原始 {len(rows)} 条\n")

    std, mapping, skipped = [], [], collections.Counter()
    for r in rows:
        mid = r.get("matchId")
        num = r.get("matchNumStr")
        sc = parse_score(r.get("sectionsNo999"))
        gl = parse_line(r.get("goalLine"))
        wf = (r.get("winFlag") or "").strip().upper()
        odds_raw = {k: r.get(k) for k in ("h", "d", "a")}

        reason = None
        if sc is None:
            reason = "无比分(延期/取消/未结算)"
        elif not wf:
            reason = "无winFlag"
        else:
            try:
                o = [float(odds_raw[k]) for k in ("h", "d", "a")]
                if any(x <= 1.0 for x in o):
                    reason = "赔率异常(<=1.0)"
            except (KeyError, TypeError, ValueError):
                reason = "无赔率"

        if reason:
            skipped[reason] += 1
            mapping.append({"matchId": mid, "num": num, "status": "excluded", "reason": reason})
            continue

        hg, ag = sc
        plain = outcome(hg, ag)
        hcap = outcome(hg + gl, ag) if gl is not None else None
        p, overround = devig(o)

        # 交叉校验：winFlag 必须等于独立推导的普通胜平负
        assert wf == plain, f"winFlag 不一致 {num}: {wf} vs {plain}"

        rec = {
            "matchId": mid,
            "num": num,
            "date": r.get("matchDate"),
            "league": r.get("leagueNameAbbr") or r.get("leagueName"),
            "home": r.get("homeTeam"),
            "away": r.get("awayTeam"),
            "score": f"{hg}:{ag}",
            "hg": hg, "ag": ag,
            "goalLine": gl,
            "label_plain": plain,
            "label_handicap": hcap,
            "bday": bday({"num": num, "date": r.get("matchDate")}),
            "odds": {"H": o[0], "D": o[1], "A": o[2]},
            "p_official": {"H": p[0], "D": p[1], "A": p[2]},
            "overround": overround,
        }
        std.append(rec)
        mapping.append({"matchId": mid, "num": num, "status": "ok",
                        "raw_odds": odds_raw, "raw_goalLine": r.get("goalLine"),
                        "raw_winFlag": wf, "derived_plain": plain, "derived_handicap": hcap})

    (AUD / "std_dataset.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in std), encoding="utf-8")
    (AUD / "mapping.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"标准化 {len(std)} 条；剔除 {sum(skipped.values())} 条")
    for k, v in skipped.most_common():
        print(f"  剔除 {k}: {v}")

    # ---------------- 回测重跑
    res = {}

    print("\n" + "=" * 84)
    print("一、官方赔率校准（标准化数据集）")
    print("=" * 84)
    print(f"{'选项':<6}{'场数':>7}{'隐含均值':>10}{'实际频率':>10}{'偏差':>9}{'偏差/SE':>9}")
    calib = {}
    n_all = len(std)
    # 注意：隐含均值必须在「全部场次」上取，不能只在「该结果发生的场次」上取。
    # 后者是对结果做了条件化，会系统性抬高隐含均值，制造出虚假的「偏差」。
    for i, k in enumerate(KEYS):
        n = sum(1 for x in std if x["label_plain"] == k)
        imp = sum(x["p_official"][k] for x in std) / n_all
        act = n / n_all
        se = math.sqrt(act * (1 - act) / n_all)
        calib[k] = {"n": n, "implied": imp, "actual": act, "z": (act - imp) / se if se else 0}
        print(f"{CN[k]:<6}{n:>7}{imp*100:>9.2f}%{act*100:>9.2f}%"
              f"{(act-imp)*100:>8.2f}%{calib[k]['z']:>9.2f}")
    res["calibration"] = calib

    print("\n" + "=" * 84)
    print("二、最高概率腿命中率（按业务日分组）")
    print("=" * 84)
    by_day = collections.defaultdict(list)
    for x in std:
        by_day[x["bday"]].append(x)
    hit = tot = 0
    top1 = []
    for d, v in sorted(by_day.items()):
        best = max(v, key=lambda x: max(x["p_official"].values()))
        pk = max(KEYS, key=lambda k: best["p_official"][k])
        ok = best["label_plain"] == pk
        hit += ok
        tot += 1
        top1.append({"bday": d, "num": best["num"], "teams": f"{best['home']} vs {best['away']}",
                     "p": best["p_official"][pk], "pick": pk, "hit": ok})
    print(f"每期隐含最高 1 条：命中 {hit}/{tot} = {hit/max(tot,1)*100:.1f}%")
    res["top1_hit"] = hit
    res["top1_total"] = tot
    res["top1_rate"] = hit / max(tot, 1)

    print("\n" + "=" * 84)
    print("三、边际等比例检验（按热门程度分层）")
    print("=" * 84)
    print(f"{'热门隐含概率':<14}{'腿数':>7}{'实际命中':>10}{'隐含期望':>10}{'单腿EV':>10}{'z':>8}")
    buckets = collections.defaultdict(list)
    for x in std:
        pk = max(KEYS, key=lambda k: x["p_official"][k])
        p = x["p_official"][pk]
        edge = (1.0 / x["odds"][pk]) * p  # 实际赔率下的回报率
        buckets[min(int(p * 10), 9)].append((p, x["label_plain"] == pk, x["odds"][pk]))
    marg = {}
    for b in sorted(buckets):
        v = buckets[b]
        if len(v) < 20:
            continue
        imp = sum(t[0] for t in v) / len(v)
        act = sum(1 for t in v if t[1]) / len(v)
        ev = sum((t[0] * t[2] - 1.0) for t in v) / len(v)
        se = math.sqrt(act * (1 - act) / len(v))
        z = (act - imp) / se if se else 0
        lo, hi = b / 10, (b + 1) / 10
        marg[f"{lo:.1f}-{hi:.1f}"] = {"n": len(v), "implied": imp, "actual": act, "ev": ev, "z": z}
        print(f"{f'{lo:.0%}-{hi:.0%}':<14}{len(v):>7}{act*100:>9.2f}%{imp*100:>9.2f}%"
              f"{ev*100:>9.2f}%{z:>8.2f}")
    res["marginal"] = marg

    print("\n" + "=" * 84)
    print("四、整体指标")
    print("=" * 84)
    bs = [brier([x["p_official"][k] for k in KEYS], KEYS.index(x["label_plain"])) for x in std]
    ll = [logloss([x["p_official"][k] for k in KEYS], KEYS.index(x["label_plain"])) for x in std]
    ov = sum(x["overround"] for x in std) / len(std)
    print(f"Brier Score : {sum(bs)/len(bs):.4f}")
    print(f"Log Loss    : {sum(ll)/len(ll):.4f}")
    print(f"平均抽水    : {ov*100:.2f}%")
    res["brier"] = sum(bs) / len(bs)
    res["logloss"] = sum(ll) / len(ll)
    res["overround"] = ov

    # ---------------- 8串1 模拟
    print("\n" + "=" * 84)
    print("五、8串1 模拟（每期押隐含最高，取赔率最低 8 场）")
    print("=" * 84)
    per = collections.defaultdict(list)
    for x in std:
        per[x["bday"]].append(x)
    sims = []
    for d, v in sorted(per.items()):
        if len(v) < 8:
            continue
        legs = sorted(v, key=lambda x: min(x["odds"].values()))[:8]
        tot_odds = 1.0
        allhit = True
        nh = 0
        for L in legs:
            pk = max(KEYS, key=lambda k: L["p_official"][k])
            tot_odds *= L["odds"][pk]
            if L["label_plain"] == pk:
                nh += 1
            else:
                allhit = False
        sims.append({"bday": d, "odds": tot_odds, "hits": nh, "all": allhit})
    if sims:
        alls = sum(1 for s in sims if s["all"])
        ods = sorted(s["odds"] for s in sims)
        avg_hits = sum(s["hits"] for s in sims) / len(sims)
        print(f"期数 {len(sims)}；全中 {alls} 期")
        print(f"合计赔率 最低 {ods[0]:.1f} / 中位 {ods[len(ods)//2]:.1f} / 最高 {ods[-1]:.1f}")
        print(f"平均命中腿数 {avg_hits:.2f}/8")
        res["sim8"] = {"periods": len(sims), "all_hit": alls,
                       "odds_min": ods[0], "odds_med": ods[len(ods)//2], "odds_max": ods[-1],
                       "avg_hits": avg_hits}

    res["generated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    res["n_std"] = len(std)
    res["n_excluded"] = sum(skipped.values())
    (AUD / "backtest_rerun.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[落盘] audit/backtest_rerun.json")


if __name__ == "__main__":
    main()
