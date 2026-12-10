"""逐场情报报告（供人工选注），不含复式建议。

    python3 report.py                 # 全部场次
    python3 report.py --only 周四      # 只看某前缀
"""
from __future__ import annotations

import argparse
import datetime as _dt

import jc8core as sp
import jc8core as intel_mod
import jc8core as model_mod
import jc8core as extodds


def _form_line(f: dict) -> str:
    if not f.get("n"):
        return "无竞彩战绩"
    return (f"{f['w']}胜{f['d']}平{f['l']}负 场均{f['ppg']}分  进{f['gf']}失{f['ga']} "
            f"净胜{f['gd']:+.1f}")


def _recent(f: dict, k: int = 3) -> str:
    out = []
    for r in f.get("last", [])[:k]:
        out.append(f"{r['date'][5:]} {r['home']}{r['gf']}:{r['ga']}{r['away']}({r['league']})")
    return " / ".join(out) if out else "-"


def report(matches, intels, amap) -> None:
    for m in matches:
        it = intels[m.num]
        io = amap.get(m.num)
        print(f"\n{'='*76}")
        print(f"【{m.num}】{m.home} vs {m.away}   {m.league}   {m.kickoff}   "
              f"{'可售' if m.sellable else '未开售'}  单关={'是' if m.betting_single else '否'}")
        print(f"{'-'*76}")
        hf, af = it["home_form"], it["away_form"]
        print(f"  近期  {m.home}：{_form_line(hf)}")
        print(f"        近3场：{_recent(hf)}")
        print(f"        {m.away}：{_form_line(af)}")
        print(f"        近3场：{_recent(af)}")
        hh, aa = it["home_form_home"], it["away_form_away"]
        print(f"  主客  {m.home}主场：{_form_line(hh)}")
        print(f"        {m.away}客场：{_form_line(aa)}")
        h2 = it["h2h"]
        if h2["n"]:
            print(f"  交锋  近{h2['n']}场 主胜{h2['home_wins']} 平{h2['draws']} 客胜{h2['away_wins']}")
            for r in h2["matches"][:3]:
                print(f"        {r['date']} {r['home']}{r['gf']}:{r['ga']}{r['away']} ({r['league']})")
        else:
            print("  交锋  无竞彩历史交锋记录")

        for pool, title in (("had", "胜平负"), ("hhad", "让球胜平负")):
            opts = [o for o in m.options if o.pool == pool]
            if not opts:
                print(f"  {title}  未开盘")
                continue
            gl = f"({opts[0].goal_line})" if pool == "hhad" else ""
            print(f"  {title}{gl}")
            print("        SP      " + "  ".join(f"{o.label.split('·')[-1]} {o.sp:<6.2f}" for o in opts))
            print("        p官方   " + "  ".join(f"{o.label.split('·')[-1]} {o.p_official:<6.3f}" for o in opts))
            if pool == "had" and io:
                print("        p国际   " + "  ".join(
                    f"{o.label.split('·')[-1]} {o.intel.get('p_intl') or 0:<6.3f}" for o in opts))
            print("        p̂       " + "  ".join(f"{o.label.split('·')[-1]} {o.p_hat:<6.3f}" for o in opts))
            print("        EV      " + "  ".join(f"{o.label.split('·')[-1]} {o.ev:+<6.1%}" for o in opts))
            if pool == "had" and io:
                print("        偏离    " + "  ".join(
                    f"{o.label.split('·')[-1]} {(o.intel.get('p_intl') or 0)/o.p_official:<6.3f}"
                    for o in opts) + "   (p国际/p官方，≥1.139 才有单腿正EV)")
            tr = [f"{o.label.split('·')[-1]}{'升' if o.trend > 0 else '降'}" for o in opts if o.trend]
            if tr:
                print(f"        SP变动  {' '.join(tr)}   更新 {opts[0].updated}")

        for pool, title in (("ttg", "总进球"), ("hafu", "半全场"), ("crs", "比分")):
            raw = m.extra.get(pool) or {}
            items = sorted(((k, float(v)) for k, v in raw.items()
                            if str(v).replace(".", "").isdigit()), key=lambda x: x[1])[:5]
            if items:
                print(f"  {title}  最热：" + "   ".join(f"{k}={v:.2f}" for k, v in items))

        if io:
            print(f"  国际盘  {io.provider} {io.dec['h']:.2f}/{io.dec['d']:.2f}/{io.dec['a']:.2f} "
                  f"水位{io.overround:.3f}  让球{io.spread_line or '-'}  大小球{io.total_line or '-'}  "
                  f"[{io.method} {io.note}]")
        else:
            print("  国际盘  未匹配到（该场无外部锚，p̂=官方概率）")
        lu = it.get("lineup") or {}
        print(f"  阵容    {lu.get('status', 'missing')}"
              + (f" 主缺{lu.get('home_out')} 客缺{lu.get('away_out')}"
                 if lu.get("home_out") or lu.get("away_out") else "（无可用免key数据源）")
              + (f"  缺失字段:{it['missing']}" if it["missing"] else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--db", default="data/jc.sqlite")
    ap.add_argument("--days", type=int, default=120)
    args = ap.parse_args(argv)

    matches = sp.fetch_pool()
    if args.only:
        matches = [m for m in matches if m.num.startswith(args.only)]
    if not matches:
        print("无场次")
        return 1
    store = sp.Store(args.db)
    end = _dt.date.today()
    rows = sp.fetch_results((end - _dt.timedelta(days=args.days)).isoformat(), end.isoformat())
    store.save_results(rows)
    fi = intel_mod.FormIndex(store.recent_results(args.days))

    dset = set()
    for m in matches:
        try:
            d = _dt.date.fromisoformat(m.kickoff[:10])
        except ValueError:
            continue
        for off in (-1, 0, 1):
            dset.add((d + _dt.timedelta(days=off)).strftime("%Y%m%d"))
    intl = extodds.fetch_intl_odds(sorted(dset))
    amap = extodds.attach(matches, intl)

    intels = {}
    for m in matches:
        it = intel_mod.build_intel(m, fi)
        io = amap.get(m.num)
        model_mod.apply_model(m, it, io.p if io else None)
        intels[m.num] = it

    print(f"业务日 {matches[0].business_date} 起，共 {len(matches)} 场；"
          f"国际锚匹配 {len(amap)} 场；历史赛果 {len(rows)} 场")
    print("说明：p̂=融合概率，EV=p̂×SP-1；偏离≥1.139 才可能单腿正EV；阵容数据源缺失，不做任何猜测")
    report(matches, intels, amap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
