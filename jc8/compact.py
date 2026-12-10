"""紧凑版逐场报告（供人工选注）"""
import datetime as _dt
import jc8core as C


def f5(f):
    return "无战绩" if not f["n"] else f"{f['w']}胜{f['d']}平{f['l']}负 {f['ppg']}分 进{f['gf']}失{f['ga']}"


def rec(f, k=3):
    return " / ".join(f"{r['date'][5:]} {r['home']}{r['gf']}:{r['ga']}{r['away']}" for r in f["last"][:k]) or "-"


def main():
    ms = C.fetch_pool()
    store = C.Store("data/jc.sqlite")
    end = _dt.date.today()
    rows = C.fetch_results((end - _dt.timedelta(days=120)).isoformat(), end.isoformat())
    store.save_results(rows)
    fi = C.FormIndex(store.recent_results(120))
    ds = set()
    for m in ms:
        try:
            d = _dt.date.fromisoformat(m.kickoff[:10])
        except ValueError:
            continue
        for off in (-1, 0, 1):
            ds.add((d + _dt.timedelta(days=off)).strftime("%Y%m%d"))
    intl = C.fetch_intl_odds(sorted(ds))
    am = C.attach(ms, intl)
    print(f"共 {len(ms)} 场，国际锚匹配 {len(am)} 场，历史赛果 {len(rows)} 场\n")
    for m in ms:
        it = C.build_intel(m, fi)
        io = am.get(m.num)
        C.apply_model(m, it, io.p if io else None)
        hf, af = it["home_form"], it["away_form"]
        print(f"【{m.num}】{m.home} vs {m.away} | {m.league} | {m.kickoff[:16]} | "
              f"{'可售' if m.sellable else '未开售'} | 单关{'有' if m.betting_single else '无'}")
        print(f"  近期 {m.home}: {f5(hf)}  近3: {rec(hf)}")
        print(f"       {m.away}: {f5(af)}  近3: {rec(af)}")
        print(f"  主客 {m.home}主场 {f5(it['home_form_home'])} | {m.away}客场 {f5(it['away_form_away'])}")
        h2 = it["h2h"]
        print(f"  交锋 " + (f"近{h2['n']}场 主{h2['home_wins']}平{h2['draws']}客{h2['away_wins']}"
                          if h2["n"] else "无竞彩交锋记录"))
        for pool, t in (("had", "胜平负"), ("hhad", "让球")):
            o = [x for x in m.options if x.pool == pool]
            if not o:
                print(f"  {t} 未开盘")
                continue
            gl = f"({o[0].goal_line})" if pool == "hhad" else ""
            labs = [x.label.split("·")[-1] for x in o]
            print(f"  {t}{gl} SP " + " ".join(f"{l}{x.sp:.2f}" for l, x in zip(labs, o))
                  + " | p̂ " + " ".join(f"{l}{x.p_hat:.3f}" for l, x in zip(labs, o))
                  + " | EV " + " ".join(f"{l}{x.ev:+.0%}" for l, x in zip(labs, o)))
            if pool == "had" and io:
                print("       偏离 " + " ".join(
                    f"{l}{(x.intel.get('p_intl') or 0)/x.p_official:.3f}" for l, x in zip(labs, o))
                    + "  (≥1.139 才单腿正EV)")
            tr = [f"{l}{'升' if x.trend > 0 else '降'}" for l, x in zip(labs, o) if x.trend]
            if tr:
                print(f"       SP变动 {' '.join(tr)}  @{o[0].updated}")
        for pool, t in (("ttg", "总进球"), ("hafu", "半全场"), ("crs", "比分")):
            raw = m.extra.get(pool) or {}
            it2 = sorted(((k, float(v)) for k, v in raw.items()
                          if str(v).replace(".", "").isdigit()), key=lambda x: x[1])[:4]
            if it2:
                print(f"  {t} " + "  ".join(f"{k}={v:.2f}" for k, v in it2))
        if io:
            print(f"  国际盘 {io.provider} {io.dec['h']:.2f}/{io.dec['d']:.2f}/{io.dec['a']:.2f} "
                  f"水位{io.overround:.3f} 让球{io.spread_line or '-'} 大小{io.total_line or '-'}")
        else:
            print("  国际盘 未匹配（p̂=官方概率）")
        print("  阵容 缺失（无可用免key源）\n")


main()
