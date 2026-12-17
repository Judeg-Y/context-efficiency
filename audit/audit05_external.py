#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段2 · 独立数据集验证
=======================
用 football-data.co.uk（欧洲主流联赛，8 家机构收盘赔率）验证阶段1 的发现：
  1. 75-80% 隐含区间的超额命中是否复现
  2. 实现 EV 的分层极差是否复现
  3. 高置信腿的「每期可得条数」约束是否复现

这是与竞彩数据完全独立的样本，可检验阶段1 结论的外部有效性。
"""
import io, csv, math, pathlib, collections, urllib.request, json

AUD = pathlib.Path(__file__).resolve().parent
CACHE = AUD / "fd_cache"
CACHE.mkdir(exist_ok=True)

SEASON = "2627"
LEAGUES = {
    "E0": "英超", "E1": "英冠", "E2": "英甲", "E3": "英乙",
    "D1": "德甲", "D2": "德乙",
    "I1": "意甲", "I2": "意乙",
    "SP1": "西甲", "SP2": "西乙",
    "F1": "法甲", "F2": "法乙",
    "N1": "荷甲", "P1": "葡超", "B1": "比甲",
    "T1": "土超", "G1": "希腊超", "SC0": "苏超",
}
BOOKS = ["B365", "BF", "BV", "WH", "Max", "Avg"]


def fetch(code):
    f = CACHE / f"{code}.csv"
    if f.exists():
        return f.read_text(encoding="utf-8", errors="ignore")
    url = f"https://www.football-data.co.uk/mmz4281/{SEASON}/{code}.csv"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
    except Exception as e:
        print(f"  {code} 抓取失败: {e}")
        return None
    f.write_text(txt, encoding="utf-8")
    return txt


def devig(o):
    q = [1.0 / x for x in o]
    s = sum(q)
    return [x / s for x in q], s


def main():
    rows = []
    print("抓取 football-data 2026-27：")
    for code, name in LEAGUES.items():
        txt = fetch(code)
        if not txt:
            continue
        rd = list(csv.DictReader(io.StringIO(txt)))
        n = 0
        for r in rd:
            try:
                ftr = (r.get("FTR") or "").strip().upper()
                if ftr not in ("H", "D", "A"):
                    continue
                # 优先用 Avg（市场平均），缺失则用 B365
                o = None
                for b in ("Avg", "B365"):
                    try:
                        cand = [float(r[f"{b}H"]), float(r[f"{b}D"]), float(r[f"{b}A"])]
                        if all(x > 1.0 for x in cand):
                            o = cand
                            src = b
                            break
                    except (KeyError, ValueError, TypeError):
                        continue
                if o is None:
                    continue
                p, s = devig(o)
                rows.append({"league": name, "date": r.get("Date"), "ftr": ftr,
                             "odds": o, "p": p, "src": src,
                             "home": r.get("HomeTeam"), "away": r.get("AwayTeam")})
                n += 1
            except Exception:
                continue
        print(f"  {code} {name}: {n} 场")

    print(f"\n合计 {len(rows)} 场（独立于竞彩）\n")
    if len(rows) < 200:
        print("样本不足，无法验证")
        return

    KEYS = ["H", "D", "A"]
    # ---------- 1. 校准
    print("=" * 88)
    print("一、football-data 校准（对照竞彩）")
    print("=" * 88)
    print(f"{'选项':<6}{'场数':>7}{'隐含均值':>10}{'实际频率':>10}{'偏差':>9}{'z':>8}")
    n_all = len(rows)
    for i, k in enumerate(KEYS):
        n = sum(1 for r in rows if r["ftr"] == k)
        imp = sum(r["p"][i] for r in rows) / n_all
        act = n / n_all
        se = math.sqrt(act * (1 - act) / n_all)
        z = (act - imp) / se if se else 0
        print(f"{k:<6}{n:>7}{imp*100:>9.2f}%{act*100:>9.2f}%{(act-imp)*100:>8.2f}%{z:>8.2f}")

    # ---------- 2. 分层实现 EV
    print("\n" + "=" * 88)
    print("二、分层实现 EV（对照竞彩阶段1 结果）")
    print("=" * 88)
    print(f"{'隐含区间':<12}{'腿数':>7}{'实际命中':>10}{'隐含均值':>10}{'均赔':>8}"
          f"{'实现EV':>10}{'z':>8}")
    print("-" * 88)
    b = collections.defaultdict(list)
    for r in rows:
        i = max(range(3), key=lambda k: r["p"][k])
        b[min(int(r["p"][i] * 20), 19)].append((r["p"][i], r["odds"][i], r["ftr"] == KEYS[i]))
    out = {}
    for k in sorted(b):
        v = b[k]
        if len(v) < 30:
            continue
        n = len(v)
        act = sum(1 for t in v if t[2]) / n
        imp = sum(t[0] for t in v) / n
        mo = sum(t[1] for t in v) / n
        ev = act * mo - 1.0
        se = math.sqrt(act * (1 - act) / n)
        z = (act - imp) / se if se else 0
        out[f"{k*5}-{(k+1)*5}%"] = {"n": n, "actual": act, "implied": imp,
                                    "mean_odds": mo, "ev": ev, "z": z}
        print(f"{f'{k*5}-{(k+1)*5}%':<12}{n:>7}{act*100:>9.2f}%{imp*100:>9.2f}%{mo:>8.3f}"
              f"{ev*100:>9.2f}%{z:>8.2f}")

    evs = [v["ev"] for v in out.values()]
    print(f"\n实现 EV 极差：{(max(evs)-min(evs))*100:.2f} 个百分点"
          f"（竞彩为 20.55）")

    # ---------- 3. 75-80% 区间验证
    print("\n" + "=" * 88)
    print("三、75-80% 区间验证（竞彩：87.00% vs 隐含 77.12%，z=+2.94）")
    print("=" * 88)
    for lo, hi in ((0.75, 0.80), (0.70, 0.80), (0.75, 1.01)):
        v = [r for r in rows if lo <= max(r["p"]) < hi]
        if not v:
            continue
        hits = 0
        for r in v:
            i = max(range(3), key=lambda k: r["p"][k])
            hits += (r["ftr"] == KEYS[i])
        act = hits / len(v)
        imp = sum(max(r["p"]) for r in v) / len(v)
        se = math.sqrt(act * (1 - act) / len(v))
        z = (act - imp) / se if se else 0
        mo = sum(r["odds"][max(range(3), key=lambda k: r["p"][k])] for r in v) / len(v)
        print(f"隐含 {lo:.0%}-{hi:.0%}：n={len(v):<5} 实际 {act*100:.2f}%  隐含 {imp*100:.2f}%  "
              f"z={z:+.2f}  实现EV {(act*mo-1)*100:+.2f}%")

    # ---------- 4. 可得性
    print("\n" + "=" * 88)
    print("四、高置信腿每日期可得条数（竞彩：75-80% 至少8条 = 0/194 期）")
    print("=" * 88)
    byday = collections.defaultdict(list)
    for r in rows:
        byday[(r["league"], r["date"])].append(r)
    for lo, hi in ((0.75, 0.80), (0.70, 0.80)):
        cnt = collections.Counter()
        for k, v in byday.items():
            cnt[min(sum(1 for r in v if lo <= max(r["p"]) < hi), 8)] += 1
        tot = len(byday)
        print(f"隐含 {lo:.0%}-{hi:.0%}：联赛日 {tot} 个；"
              f"至少1条 {sum(c for k,c in cnt.items() if k>=1)}；"
              f"至少8条 {sum(c for k,c in cnt.items() if k>=8)}")
        print(f"   分布 {dict(sorted(cnt.items()))}")

    (AUD / "external_validation.json").write_text(json.dumps({
        "source": "football-data.co.uk", "season": SEASON, "n": len(rows),
        "by_bucket": out, "ev_spread": max(evs) - min(evs),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[落盘] audit/external_validation.json")


if __name__ == "__main__":
    main()
