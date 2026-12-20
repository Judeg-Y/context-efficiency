#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""某业务日情报标记 vs 赛果的方向一致性评估（仅描述性统计，样本小）"""
import json, sys, pathlib, argparse, collections

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bday", required=True)
    args = ap.parse_args()
    bd = args.bday
    sett = json.loads((ROOT / "ledger" / "settlements" / f"{bd}.json").read_text(encoding="utf-8"))
    smap = {r["num"]: r for r in sett["rows"]}
    fl = json.loads((ROOT / "ledger" / "intel" / f"{bd}.json").read_text(encoding="utf-8"))["flags"]
    rows = []
    for f in fl:
        r = smap.get(f["num"])
        if not r:
            continue
        p = r["p_market"]
        fav = ("H", "D", "A")[p.index(max(p))]
        fav_hit = (r["label"] == fav)
        d = f["direction"]
        aligned = (d == "for_favorite" and fav_hit) or (d == "against_favorite" and not fav_hit)
        rows.append({**f, "fav": fav, "fav_hit": fav_hit, "label": r["label"],
                     "score": r["score"], "aligned": aligned})

    def stat(sub):
        n = len(sub)
        a = sum(1 for x in sub if x["aligned"])
        return {"n": n, "aligned": a, "rate": round(a / n, 3) if n else None}

    out = {"bday": bd, "n_flags": len(rows), "overall": stat(rows),
           "by_direction": {}, "by_category": {}, "by_confidence": {},
           "by_priced_in": {}, "by_affects": {}, "flags": rows}
    for k, dest in [("direction", "by_direction"), ("category", "by_category"),
                    ("confidence", "by_confidence"), ("priced_in", "by_priced_in"),
                    ("affects", "by_affects")]:
        vals = sorted(set(x.get(k) for x in rows))
        out[dest] = {v: stat([x for x in rows if x.get(k) == v]) for v in vals}
    p = ROOT / "research" / "out" / f"intel_eval_{bd}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"{bd}: flags={len(rows)} overall={out['overall']}")
    for dest in ("by_direction", "by_category", "by_confidence", "by_priced_in", "by_affects"):
        print(dest, out[dest])
    for x in rows:
        print(("OK  " if x["aligned"] else "NO  ") + f"{x['num']} {x['category']} "
              f"aff={x.get('affects')} {x['direction']} fav={x['fav']} "
              f"favhit={x['fav_hit']} score={x['score']} label={x['label']} | {x['claim'][:60]}")
    print("->", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
