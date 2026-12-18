#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
情报标记结构化存储
==================
目的：让情报层能被**无偏验证**。

此前情报只是陈列，从未结构化入库，因此永远无法回答
「被情报标记的场次，市场热门是否真的更容易崩」。

每条标记必须包含：
  num          场次编号
  category     rotation 轮换 / injury 伤停 / motivation 战意 / fatigue 体能
               tactics 战术 / coach 教练 / schedule 赛程
  claim        事实陈述（不含判断）
  affects      该信息动摇哪个结果 H/D/A
  direction    against_favorite / for_favorite / neutral
  position     受影响的功能位置（边锋/中卫/后腰/中锋…）
  source       来源链接
  source_date  来源发布时间
  confidence   confirmed 已确认 / reported 已报道 / speculated 传闻
  priced_in    likely 已被定价 / unlikely 未被定价 / unknown
  retroactive  true = 赛后补录（内容来自赛前，但录入在赛后）——
               这类样本在统计时必须单独标注，不能混入前瞻样本

存储：ledger/intel/<bday>.json
"""
import json, pathlib, datetime, argparse, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
INTEL = ROOT / "ledger" / "intel"
INTEL.mkdir(parents=True, exist_ok=True)

CATEGORIES = {"rotation", "injury", "motivation", "fatigue", "tactics", "coach", "schedule"}
CONFIDENCE = {"confirmed", "reported", "speculated"}
PRICED = {"likely", "unlikely", "unknown"}
DIRECTION = {"against_favorite", "for_favorite", "neutral"}


def path(bday):
    return INTEL / f"{bday}.json"


def load(bday):
    p = path(bday)
    if not p.exists():
        return {"bday": bday, "flags": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save(bday, data):
    path(bday).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def validate(f):
    errs = []
    for k in ("num", "category", "claim", "direction", "confidence"):
        if not f.get(k):
            errs.append(f"缺少必填字段 {k}")
    if f.get("category") and f["category"] not in CATEGORIES:
        errs.append(f"category 非法：{f['category']}")
    if f.get("confidence") and f["confidence"] not in CONFIDENCE:
        errs.append(f"confidence 非法：{f['confidence']}")
    if f.get("direction") and f["direction"] not in DIRECTION:
        errs.append(f"direction 非法：{f['direction']}")
    if f.get("priced_in") and f["priced_in"] not in PRICED:
        errs.append(f"priced_in 非法：{f['priced_in']}")
    if not f.get("source"):
        errs.append("缺少来源 source——无来源的情报不得入库")
    return errs


def cmd_add(a):
    d = load(a.bday)
    f = {
        "num": a.num, "category": a.category, "claim": a.claim,
        "affects": a.affects, "direction": a.direction, "position": a.position or "",
        "source": a.source, "source_date": a.source_date or "",
        "confidence": a.confidence, "priced_in": a.priced_in or "unknown",
        "retroactive": bool(a.retroactive),
        "added_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "note": a.note or "",
    }
    errs = validate(f)
    if errs:
        for e in errs:
            print(f"  校验失败：{e}")
        return 1
    d["flags"].append(f)
    save(a.bday, d)
    print(f"已录入 {a.bday} {a.num} [{a.category}] {a.claim[:40]}")
    print(f"  方向 {a.direction}  可信度 {a.confidence}  定价 {f['priced_in']}"
          f"{'  ⚠赛后补录' if f['retroactive'] else ''}")
    print(f"  该业务日累计 {len(d['flags'])} 条")
    return 0


def cmd_list(a):
    d = load(a.bday)
    if not d["flags"]:
        print(f"{a.bday} 无情报标记")
        return 0
    print(f"{a.bday} 共 {len(d['flags'])} 条\n")
    print(f"{'场次':<9}{'类别':<11}{'方向':<18}{'可信度':<11}{'定价':<9}{'位置':<10}事实")
    print("-" * 118)
    for f in d["flags"]:
        print(f"{f['num']:<9}{f['category']:<11}{f['direction']:<18}"
              f"{f['confidence']:<11}{f['priced_in']:<9}{(f.get('position') or '-')[:9]:<10}"
              f"{f['claim'][:44]}{'  ⚠补录' if f.get('retroactive') else ''}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="情报标记结构化存储")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("--bday", required=True)
    p.add_argument("--num", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--claim", required=True)
    p.add_argument("--affects", default="")
    p.add_argument("--direction", required=True)
    p.add_argument("--position", default="")
    p.add_argument("--source", required=True)
    p.add_argument("--source-date", dest="source_date", default="")
    p.add_argument("--confidence", required=True)
    p.add_argument("--priced-in", dest="priced_in", default="unknown")
    p.add_argument("--retroactive", action="store_true")
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("list")
    p.add_argument("--bday", required=True)
    p.set_defaults(fn=cmd_list)

    a = ap.parse_args()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
