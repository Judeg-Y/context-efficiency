"""每日运行入口：拉票池 → 情报 → 概率 → 求解 → 闸门 → 输出/落库。

用法：
    python3 run.py                      # 今日票池 + 8串1 三模式 + 前沿
    python3 run.py --n 8 --budget 128   # 指定腿数与预算（元）
    python3 run.py --intel              # 启用 api-football 情报（需 APIFOOTBALL_KEY）
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys

import intel as intel_mod
import model as model_mod
import solver as solver_mod
import sporttery as sp


def fmt_ticket(t: solver_mod.Ticket) -> str:
    lines = [f"  模式: {t.mode}   注数: {t.notes}   成本: {t.cost:.0f} 元"]
    for l in t.legs:
        extra = f"  δ={l.intel.get('delta', 0):+.3f}" if l.intel.get("delta") else ""
        lt = model_mod.leg_type(l.p_hat, l.ev)
        lines.append(f"    {l.num} {l.kickoff[5:16]} {l.label:<14} SP={l.sp:<6} "
                     f"p官方={l.p_official:.3f} p̂={l.p_hat:.3f} EV={l.ev:+.1%} [{lt}]{extra}")
    if t.multi:
        lines.append("    复式: " + "; ".join(f"{k}: {[o.label for o in v]}"
                                            for k, v in t.multi.items()))
        lines.append(f"    命中奖金区间: 最高 {t.payout:.0f} 元  期望奖金 {t.expected_payout:.2f} 元")
    else:
        lines.append(f"    命中奖金: {t.payout:.0f} 元")
    lines.append(f"    连乘SP={t.sp:.2f}  命中率={t.p_hit:.3%}  期望回报={t.ev_return:.4f}  "
                 f"ROI={t.roi:+.1%}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8, help="串关腿数")
    ap.add_argument("--budget", type=float, default=128.0, help="复式预算（元）")
    ap.add_argument("--db", default="data/jc.sqlite")
    ap.add_argument("--days", type=int, default=120, help="回溯赛果天数（建近期战绩/交锋）")
    ap.add_argument("--intel", action="store_true", help="启用 api-football 外部情报")
    ap.add_argument("--p-min", type=float, default=0.35, help="选项概率下限（避开长赔 FLB）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)

    store = sp.Store(args.db)

    print("== 1) 拉取票池 ==")
    matches = sp.fetch_pool()
    n_opt = store.save_pool(matches)
    sellable = [m for m in matches if m.sellable]
    print(f"  业务日 {matches[0].business_date if matches else '-'}  场次 {len(matches)}  "
          f"可售 {len(sellable)}  落库选项 {n_opt}")
    if not matches:
        print("  无赛事，退出")
        return 1
    bdate = matches[0].business_date

    print("== 2) 拉取历史赛果（建近期战绩/交锋）==")
    end = _dt.date.today()
    begin = end - _dt.timedelta(days=args.days)
    rows = sp.fetch_results(begin.isoformat(), end.isoformat())
    store.save_results(rows)
    fi = intel_mod.FormIndex(store.recent_results(args.days))
    print(f"  赛果 {len(rows)} 场  球队索引 {len(fi.by_team)} 支")

    print("== 3) 情报 + 概率 ==")
    ext = intel_mod.ApiFootballIntel() if args.intel else None
    missing_all = {}
    for m in matches:
        it = intel_mod.build_intel(m, fi, ext)
        model_mod.apply_model(m, it)
        if it["missing"]:
            missing_all[m.num] = it["missing"]
    print(f"  情报缺失场次 {len(missing_all)}: {json.dumps(missing_all, ensure_ascii=False)[:300]}")

    cands = solver_mod.candidates(matches, args.n)
    print(f"  可用于 {args.n}串1 的场次: {len(cands)}")
    if len(cands) < args.n:
        print(f"  候选不足 {args.n} 场，无法出票（空仓）")
        return 0

    print(f"\n== 4) 求解（{args.n}串1）==")
    tickets = []
    t_ev = solver_mod.solve_single(cands, args.n, lam=1.0, p_min=args.p_min, mode="EV最大")
    t_hit = solver_mod.solve_single(cands, args.n, lam=0.0, p_min=args.p_min, mode="命中率最大")
    t_multi = solver_mod.solve_multi(cands, args.n, max_notes=int(args.budget // 2),
                                     p_min=args.p_min, objective="hit")
    for t in (t_ev, t_hit, t_multi):
        if t:
            tickets.append(t)
    fr = solver_mod.frontier(cands, args.n, p_min=args.p_min)
    tickets += fr

    print(f"\n--- 命中率/赔付前沿（{len(fr)} 个帕累托点）---")
    for t in sorted(fr, key=lambda x: -x.p_hit):
        print(f"  {t.mode:<22} SP={t.sp:>7.2f}  命中率={t.p_hit:.3%}  ROI={t.roi:+.1%}")

    print("\n--- 方案明细 ---")
    for t in tickets:
        print(fmt_ticket(t))

    print("\n== 5) 出票闸门 ==")
    for t in (t_ev, t_hit, t_multi):
        if not t:
            continue
        g = solver_mod.gate(t, cands, args.n)
        status = "出票" if g.passed else "空仓"
        print(f"  [{status}] {t.mode}: " + ("; ".join(g.reasons) if g.reasons else "全部条件满足"))
        for w in g.warnings:
            print(f"      警告: {w}")
        store.save_decision(bdate, t.mode, [l.as_dict() for l in t.legs], t.sp,
                            t.p_hit, t.roi, t.cost,
                            note="; ".join(g.reasons) if g.reasons else "pass")

    if args.json:
        print(json.dumps([t.as_dict() for t in tickets], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
