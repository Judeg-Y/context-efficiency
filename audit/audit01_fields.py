#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段1 · 数据口径审计
====================
目标：判定官方赛果接口 h/d/a 字段的真实语义（普通胜平负 vs 让球胜平负），
      不依赖字段名称推测，用最终比分独立推导两种结果做交叉验证。

产出：
  audit/raw_results.json      原始赛果（不覆盖、不修改）
  audit/field_audit.json      字段语义判定与分组统计
"""
import sys, json, math, pathlib, datetime, collections

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import jc

AUD = pathlib.Path(__file__).resolve().parent
RAW = AUD / "raw_results.json"
RAW.parent.mkdir(exist_ok=True)


# ------------------------------------------------------------------ 抓取
def fetch_all(start="2026-06-01", end="2026-12-17"):
    if RAW.exists():
        rows = json.loads(RAW.read_text(encoding="utf-8"))
        print(f"[缓存] 载入 {len(rows)} 条原始赛果")
        return rows
    rows, seen = [], set()
    d0 = datetime.date.fromisoformat(start)
    d1 = datetime.date.fromisoformat(end)
    cur = d0
    while cur <= d1:
        nxt = min(cur + datetime.timedelta(days=29), d1)
        got = jc.fetch_results(cur.isoformat(), nxt.isoformat())
        for r in got:
            mid = r.get("matchId")
            if mid in seen:
                continue
            seen.add(mid)
            rows.append(r)
        print(f"  {cur} ~ {nxt}: 累计 {len(rows)}")
        cur = nxt + datetime.timedelta(days=1)
    RAW.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"[落盘] {len(rows)} 条 -> {RAW.name}")
    return rows


# ------------------------------------------------------------------ 独立推导
def parse_score(s):
    """从 sectionsNo999 解析比分，返回 (hg, ag) 或 None"""
    if not s or ":" not in str(s):
        return None
    try:
        a, b = str(s).split(":")
        return int(a), int(b)
    except (ValueError, TypeError):
        return None


def parse_line(gl):
    """解析让球盘口，返回 int 或 None"""
    if gl in (None, ""):
        return None
    try:
        return int(float(gl))
    except (ValueError, TypeError):
        return None


def outcome(hg, ag):
    """普通胜平负"""
    return "H" if hg > ag else "A" if hg < ag else "D"


def handicap_outcome(hg, ag, line):
    """
    让球胜平负。line 为主队让球数（负数=主队让球，正数=主队受让）。
    竞彩口径：让球数加在主队进球上。
    """
    return outcome(hg + line, ag)


def implied(odds):
    """赔率 -> 隐含概率（未去水）"""
    try:
        o = [float(odds[k]) for k in ("h", "d", "a")]
    except (KeyError, TypeError, ValueError):
        return None
    if any(x <= 1.0 for x in o):
        return None
    q = [1.0 / x for x in o]
    s = sum(q)
    return [x / s for x in q]


# ------------------------------------------------------------------ 主流程
def main():
    rows = fetch_all()
    print(f"\n原始赛果 {len(rows)} 条\n")

    stat = collections.defaultdict(lambda: collections.Counter())
    wf_vs_plain = collections.Counter()      # winFlag vs 普通胜平负
    wf_vs_hcap = collections.Counter()       # winFlag vs 让球胜平负
    calib = collections.defaultdict(lambda: {"n": 0, "sum_p": 0.0, "hit_plain": 0, "hit_hcap": 0})
    anomalies = []
    usable = 0

    for r in rows:
        sc = parse_score(r.get("sectionsNo999"))
        gl = parse_line(r.get("goalLine"))
        wf = (r.get("winFlag") or "").strip().upper()
        odds = {k: r.get(k) for k in ("h", "d", "a")}
        key = f"goalLine={gl}" if gl is not None else "goalLine=缺失"
        stat[key]["total"] += 1

        # 异常：无比分 / 无比率 / winFlag 缺失
        if sc is None:
            stat[key]["无比分"] += 1
            anomalies.append({"matchId": r.get("matchId"), "num": r.get("matchNumStr"),
                              "type": "无比分", "sectionsNo999": r.get("sectionsNo999"),
                              "winFlag": wf, "goalLine": gl})
            continue
        p = implied(odds)
        if p is None:
            stat[key]["无赔率"] += 1
            anomalies.append({"matchId": r.get("matchId"), "num": r.get("matchNumStr"),
                              "type": "无赔率", "h/d/a": odds, "goalLine": gl})
            continue
        if not wf:
            stat[key]["无winFlag"] += 1
            anomalies.append({"matchId": r.get("matchId"), "num": r.get("matchNumStr"),
                              "type": "无winFlag", "score": r.get("sectionsNo999"),
                              "goalLine": gl})
            continue

        hg, ag = sc
        plain = outcome(hg, ag)
        hcap = handicap_outcome(hg, ag, gl) if gl is not None else None

        # winFlag 语义判定
        wf_vs_plain[wf == plain] += 1
        if hcap is not None:
            wf_vs_hcap[wf == hcap] += 1

        # 校准检验：h/d/a 的隐含概率更贴合哪种结果
        i = max(range(3), key=lambda k: p[k])
        pick = ["H", "D", "A"][i]
        grp = key if gl in (None, 0) else ("goalLine≠0")
        calib[grp]["n"] += 1
        calib[grp]["sum_p"] += p[i]
        calib[grp]["hit_plain"] += (pick == plain)
        if hcap is not None:
            calib[grp]["hit_hcap"] += (pick == hcap)
        usable += 1
        stat[key]["可用"] += 1

    # ---------------- 输出
    print("=" * 84)
    print("一、winFlag 语义判定（用最终比分独立推导，不依赖字段名）")
    print("=" * 84)
    tot_p = sum(wf_vs_plain.values())
    print(f"winFlag == 普通胜平负 : {wf_vs_plain[True]}/{tot_p} = {wf_vs_plain[True]/max(tot_p,1)*100:.2f}%")
    tot_h = sum(wf_vs_hcap.values())
    print(f"winFlag == 让球胜平负 : {wf_vs_hcap[True]}/{tot_h} = {wf_vs_hcap[True]/max(tot_h,1)*100:.2f}%")
    verdict_wf = "普通胜平负" if wf_vs_plain[True] / max(tot_p, 1) > 0.99 else "存疑"
    print(f"→ 判定：winFlag = {verdict_wf}")

    print("\n" + "=" * 84)
    print("二、h/d/a 语义判定（校准检验：隐含概率最高项更贴合哪种结果）")
    print("=" * 84)
    print(f"{'分组':<14}{'样本':>7}{'隐含均值':>10}{'命中普通':>10}{'命中让球':>10}{'判定':>10}")
    print("-" * 84)
    verdict_hda = {}
    for grp in sorted(calib):
        c = calib[grp]
        n = c["n"]
        if n == 0:
            continue
        imp = c["sum_p"] / n
        hp = c["hit_plain"] / n
        hh = c["hit_hcap"] / n if c["hit_hcap"] else float("nan")
        # 判定：命中率与隐含均值更接近的一方
        d_plain = abs(hp - imp)
        d_hcap = abs(hh - imp) if hh == hh else float("inf")
        v = "普通胜平负" if d_plain < d_hcap else "让球胜平负"
        verdict_hda[grp] = v
        print(f"{grp:<14}{n:>7}{imp*100:>9.2f}%{hp*100:>9.2f}%{hh*100:>9.2f}%{v:>12}")

    print("\n" + "=" * 84)
    print("三、按 goalLine 分组的样本分布与缺失")
    print("=" * 84)
    print(f"{'goalLine':<14}{'总数':>7}{'可用':>7}{'无比分':>8}{'无赔率':>8}{'无winFlag':>10}")
    print("-" * 84)
    for k in sorted(stat, key=lambda x: (x == "goalLine=缺失", x)):
        c = stat[k]
        print(f"{k:<14}{c['total']:>7}{c['可用']:>7}{c['无比分']:>8}{c['无赔率']:>8}{c['无winFlag']:>10}")

    print(f"\n可用样本合计 {usable} 条；异常样本 {len(anomalies)} 条")

    out = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "raw_count": len(rows),
        "usable": usable,
        "winflag_is_plain": wf_vs_plain[True] / max(tot_p, 1),
        "winflag_is_handicap": wf_vs_hcap[True] / max(tot_h, 1) if tot_h else None,
        "winflag_verdict": verdict_wf,
        "hda_verdict_by_group": verdict_hda,
        "by_goalline": {k: dict(v) for k, v in stat.items()},
        "calibration": {k: dict(v) for k, v in calib.items()},
        "anomalies": anomalies[:500],
        "anomaly_total": len(anomalies),
    }
    (AUD / "field_audit.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[落盘] audit/field_audit.json")


if __name__ == "__main__":
    main()
