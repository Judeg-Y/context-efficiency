"""每日运行入口：票池 → 国际赔率锚 → 情报 → 概率 → 全场推演 → 8串1 求解 → 闸门

    python3 run.py                 # 全场推演 + 8串1 方案
    python3 run.py --budget 128    # 复式预算（元）
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys

import extodds
import intel as intel_mod
import model as model_mod
import solver as solver_mod
import sporttery as sp

KEYS = ("h", "d", "a")


def fmt_form(f: dict) -> str:
    if not f.get("n"):
        return "无竞彩战绩"
    return (f"{f['w']}胜{f['d']}平{f['l']}负 ppg={f['ppg']} 净胜={f['gd']:+.1f} "
            f"进{f['gf']}失{f['ga']}")


def show_match(m, it: dict, io: extodds.IntlOdds | None) -> None:
    print(f"\n{m.num} {m.home} vs {m.away}  [{m.league}]  {m.kickoff}  "
          f"{'可售' if m.sellable else '未开售'}")
    print(f"  近期: {m.home} {fmt_form(it['home_form'])}")
    print(f"        {m.away} {fmt_form(it['away_form'])}")
    for side, name in (("home_form", m.home), ("away_form", m.away)):
        for r in it[side]["last"][:3]:
            print(f"        {r['date']} {r['home']} {r['gf']}:{r['ga']} {r['away']} ({r['league']})")
    h2 = it["h2h"]
    print(f"  交锋: {h2['n']} 场" + (f" 主{h2['home_wins']}平{h2['draws']}客{h2['away_wins']}"
                                    if h2["n"] else "（无竞彩交锋记录）"))
    for pool, title in (("had", "胜平负"), ("hhad", "让球胜平负")):
        opts = [o for o in m.options if o.pool == pool]
        if not opts:
            print(f"  {title}: 未开盘")
            continue
        gl = f"({opts[0].goal_line})" if pool == "hhad" else ""
        sp_s = "/".join(f"{o.sp:.2f}" for o in opts)
        po_s = "/".join(f"{o.p_official:.3f}" for o in opts)
        ph_s = "/".join(f"{o.p_hat:.3f}" for o in opts)
        ev_s = "/".join(f"{o.ev:+.0%}" for o in opts)
        print(f"  {title}{gl}: SP {sp_s}  p官方 {po_s}  p̂ {ph_s}  EV {ev_s}")
        tr = [f"{o.label.split('·')[-1]}{'↑' if o.trend > 0 else '↓' if o.trend < 0 else ''}"
              for o in opts if o.trend]
        if tr:
            print(f"        SP变动: {' '.join(tr)}  更新 {opts[0].updated}")
    for pool, title in (("ttg", "总进球"), ("hafu", "半全场")):
        raw = m.extra.get(pool) or {}
        items = sorted(((k, float(v)) for k, v in raw.items() if str(v).replace('.', '').isdigit()),
                       key=lambda x: x[1])[:4]
        if items:
            print(f"  {title} 最热: " + "  ".join(f"{k}={v:.2f}" for k, v in items))
    if io:
        print(f"  国际盘({io.provider}): {io.dec['h']:.2f}/{io.dec['d']:.2f}/{io.dec['a']:.2f} "
              f"水位{io.overround:.3f} → p国际 {io.p['h']:.3f}/{io.p['d']:.3f}/{io.p['a']:.3f} "
              f"[{io.method} {io.note}]")
        for o in m.options:
            if o.pool == "had" and o.intel.get("p_intl"):
                print(f"        {o.label.split('·')[-1]}: p国际/p官方="
                      f"{o.intel['p_intl']/o.p_official:.3f}"
                      f"{'  ★正EV候选' if o.intel['p_intl'] >= 1.139 * o.p_official else ''}")
        if io.spread_line or io.total_line:
            print(f"        国际让球 {io.spread_line}  大小球 {io.total_line}")
    else:
        print("  国际盘: 未匹配到（无外部锚，p̂ 退化为官方概率）")
    lu = it.get("lineup") or {}
    print(f"  阵容: {lu.get('status', 'missing')}"
          + (f" 主缺{lu.get('home_out')} 客缺{lu.get('away_out')}" if lu.get("home_out") or lu.get("away_out") else "")
          + (f"  [{lu.get('note')}]" if lu.get("note") else "")
          + (f"  缺失字段: {it['missing']}" if it["missing"] else ""))


def fmt_ticket(t: solver_mod.Ticket) -> str:
    lines = [f"  模式: {t.mode}   注数 {t.notes}   成本 {t.cost:.0f} 元"]
    for l in t.legs:
        lt = model_mod.leg_type(l.p_hat, l.ev)
        pi = l.intel.get("p_intl")
        extra = f" p国际={pi:.3f}" if pi else ""
        lines.append(f"    {l.num} {l.kickoff[5:16]} {l.label:<14} SP={l.sp:<6} "
                     f"p官方={l.p_official:.3f} p̂={l.p_hat:.3f}{extra} EV={l.ev:+.1%} [{lt}]")
    if t.multi:
        lines.append("    复式: " + "; ".join(f"{k}:{[o.label for o in v]}" for k, v in t.multi.items()))
        lines.append(f"    奖金: 最高 {t.payout:.0f} 元 / 期望 {t.expected_payout:.2f} 元")
    else:
        lines.append(f"    奖金: {t.payout:.0f} 元")
    lines.append(f"    连乘SP={t.sp:.2f}  命中率={t.p_hit:.3%}  期望回报={t.ev_return:.4f}  ROI={t.roi:+.1%}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--budget", type=float, default=128.0)
    ap.add_argument("--db", default="data/jc.sqlite")
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--intel", action="store_true", help="启用 api-football（需 APIFOOTBALL_KEY）")
    ap.add_argument("--p-min", type=float, default=0.35)
    ap.add_argument("--no-show", action="store_true", help="跳过逐场推演输出")
    args = ap.parse_args(argv)

    store = sp.Store(args.db)
    matches = sp.fetch_pool()
    if not matches:
        print("无赛事")
        return 1
    bdate = matches[0].business_date
    print(f"== 票池 == 业务日 {bdate}  场次 {len(matches)}  可售 "
          f"{sum(1 for m in matches if m.sellable)}  落库选项 {store.save_pool(matches)}")

    end = _dt.date.today()
    rows = sp.fetch_results((end - _dt.timedelta(days=args.days)).isoformat(), end.isoformat())
    store.save_results(rows)
    fi = intel_mod.FormIndex(store.recent_results(args.days))
    print(f"== 赛果 == {len(rows)} 场  球队索引 {len(fi.by_team)} 支")

    # ESPN 用 UTC，竞彩用北京时间（+8），同一场比赛可能落在前一天，故前后各取一天
    dset = set()
    for m in matches:
        try:
            d = _dt.date.fromisoformat(m.kickoff[:10])
        except ValueError:
            continue
        for off in (-1, 0, 1):
            dset.add((d + _dt.timedelta(days=off)).strftime("%Y%m%d"))
    dates = sorted(dset)
    intl = extodds.fetch_intl_odds(dates)
    amap = extodds.attach(matches, intl)
    print(f"== 国际盘 == 拉到 {len(intl)} 场  匹配上 {len(amap)}/{len(matches)}")

    ext = intel_mod.ApiFootballIntel() if args.intel else None
    intels = {}
    for m in matches:
        it = intel_mod.build_intel(m, fi, ext)
        io = amap.get(m.num)
        model_mod.apply_model(m, it, io.p if io else None)
        intels[m.num] = it

    if not args.no_show:
        print("\n" + "=" * 78 + "\n== 逐场推演 ==\n" + "=" * 78)
        for m in matches:
            show_match(m, intels[m.num], amap.get(m.num))

    cands = solver_mod.candidates(matches, args.n)
    print(f"\n{'='*78}\n== {args.n}串1 求解 ==  可用场次 {len(cands)}\n{'='*78}")
    if len(cands) < args.n:
        print(f"候选不足 {args.n} 场，空仓")
        return 0
    t_ev = solver_mod.solve_single(cands, args.n, 1.0, args.p_min, "EV最大")
    t_hit = solver_mod.solve_single(cands, args.n, 0.0, args.p_min, "命中率最大")
    t_multi = solver_mod.solve_multi(cands, args.n, int(args.budget // 2), args.p_min, objective="hit")
    fr = solver_mod.frontier(cands, args.n, args.p_min)

    print("\n--- 命中率/赔付前沿 ---")
    for t in sorted(fr, key=lambda x: -x.p_hit):
        print(f"  {t.mode:<20} SP={t.sp:>8.2f}  命中率={t.p_hit:.3%}  ROI={t.roi:+.1%}")
    print("\n--- 方案明细 ---")
    for t in (t_ev, t_hit, t_multi):
        if t:
            print(fmt_ticket(t))
    print("\n--- 出票闸门 ---")
    for t in (t_ev, t_hit, t_multi):
        if not t:
            continue
        g = solver_mod.gate(t, cands, args.n)
        print(f"  [{'出票' if g.passed else '空仓'}] {t.mode}: "
              + ("; ".join(g.reasons) if g.reasons else "全部条件满足"))
        store.save_decision(bdate, t.mode, [l.as_dict() for l in t.legs], t.sp, t.p_hit,
                            t.roi, t.cost, "; ".join(g.reasons) if g.reasons else "pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
