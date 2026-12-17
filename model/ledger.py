#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
预测留档与赛后结算闭环
======================
设计目标：让任何因子/模型都能被无偏验证。

三条硬规则：
  1. 预测一旦冻结不可修改——文件写入后计算 SHA256，文件名与内容都带哈希；
     verify 子命令会重算比对，任何改动都能检出。
  2. 结算只读取冻结文件，不重新计算预测——避免事后调整。
  3. 实验记录 append-only——保留全部尝试（含失败的），
     避免反复试参后只留表现最好的结果（多重试验选择偏差）。

子命令：
  freeze   赛前冻结预测
  settle   赛后结算
  review   汇总复盘
  verify   完整性校验
  version  模型版本注册/列表
"""
import sys, json, math, hashlib, pathlib, datetime, collections, argparse

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
LEDGER = ROOT / "ledger"
PRED = LEDGER / "predictions"
SETTLE = LEDGER / "settlements"
EXP = LEDGER / "experiments.jsonl"
VER = LEDGER / "versions.json"
KEYS = ["H", "D", "A"]
CN = {"H": "主胜", "D": "平", "A": "客胜"}

for d in (PRED, SETTLE):
    d.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------ 工具
def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def canon(obj):
    """规范化序列化，保证哈希稳定"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(obj):
    return hashlib.sha256(canon(obj).encode("utf-8")).hexdigest()


def data_version():
    """输入数据版本：对关键数据文件取哈希"""
    parts = {}
    for rel in ("audit/std_dataset.jsonl", "audit/raw_results.json"):
        p = ROOT / rel
        if p.exists():
            parts[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    fd = ROOT / "audit" / "fd_cache"
    if fd.exists():
        h = hashlib.sha256()
        for f in sorted(fd.glob("*.csv")):
            h.update(f.name.encode())
            h.update(f.read_bytes())
        parts["audit/fd_cache"] = h.hexdigest()[:16]
    return parts


def load_versions():
    if VER.exists():
        return json.loads(VER.read_text(encoding="utf-8"))
    return {"active": None, "versions": []}


def cmd_snapshot(args):
    """保存当前票池快照。留档不依赖票池开放时间。"""
    import jc
    pool = jc.fetch_pool()
    if not pool:
        print("票池为空（未开售或已停售），未生成快照")
        return 1
    SNAP = LEDGER / "snapshots"
    SNAP.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    f = SNAP / f"pool_{ts}.json"
    f.write_text(json.dumps({"captured_at": now(), "n": len(pool), "rows": pool},
                            ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已保存快照 {len(pool)} 场 -> {f.relative_to(ROOT)}")
    return 0


# ------------------------------------------------------------------ freeze
def cmd_freeze(args):
    import jc
    bday = args.bday
    if args.snapshot:
        sp = pathlib.Path(args.snapshot)
        if not sp.exists():
            sp = LEDGER / "snapshots" / args.snapshot
        if not sp.exists():
            print(f"快照不存在：{args.snapshot}")
            return 1
        snap = json.loads(sp.read_text(encoding="utf-8"))
        pool = [r for r in snap["rows"]
                if r.get("businessDate") == bday or r.get("date") == bday]
        print(f"从快照 {sp.name} 读取（快照时间 {snap.get('captured_at')}）")
    else:
        pool = [r for r in jc.fetch_pool() if r.get("businessDate") == bday or
                (r.get("date") == bday)]
    if not pool:
        print(f"无 {bday} 的场次（票池未开售 / 快照中无该业务日）")
        return 1

    vers = load_versions()
    mver = vers.get("active") or "v0-market-only"
    weights = {"market": 1.0, "elo": 0.0, "llm": 0.0, "injury": 0.0, "rest": 0.0, "form": 0.0}

    # 读取赛前结构化情报标记（无标记则为空，不影响概率）
    intel_flags = []
    ip = LEDGER / "intel" / f"{bday}.json"
    if ip.exists():
        idata = json.loads(ip.read_text(encoding="utf-8"))
        intel_flags = idata.get("flags") or []
        print(f"载入情报标记 {len(intel_flags)} 条"
              f"（其中赛后补录 {sum(1 for f in intel_flags if f.get('retroactive'))} 条）")

    matches = []
    for r in sorted(pool, key=lambda x: x["num"]):
        o = r["odds"]
        if any(o.get(k) in (None, 0) for k in KEYS):
            matches.append({"num": r["num"], "league": r["league"],
                            "home": r["home"], "away": r["away"],
                            "date": r["date"], "time": r["time"],
                            "status": "no_official_odds", "excluded": True})
            continue
        raw = [float(o[k]) for k in KEYS]
        q = [1.0 / x for x in raw]
        s = sum(q)
        p_mkt = [x / s for x in q]

        # 各子模型输出（当前仅市场模型启用）
        sub = {"market": p_mkt}
        # 综合：CLR 空间调整，adj 全 0 时严格等于市场
        adj = [0.0, 0.0, 0.0]
        base = [math.log(max(p, 1e-9)) for p in p_mkt]
        z = [base[i] + adj[i] for i in range(3)]
        m = max(z)
        e = [math.exp(x - m) for x in z]
        tot = sum(e)
        p_final = [x / tot for x in e]

        matches.append({
            "num": r["num"], "league": r["league"],
            "home": r["home"], "away": r["away"],
            "date": r["date"], "time": r["time"],
            "status": "ok", "excluded": False,
            "odds_official": {"H": raw[0], "D": raw[1], "A": raw[2]},
            "overround": s - 1.0,
            "p_market": {"H": p_mkt[0], "D": p_mkt[1], "A": p_mkt[2]},
            "p_submodels": {k: {"H": v[0], "D": v[1], "A": v[2]} for k, v in sub.items()},
            "p_final": {"H": p_final[0], "D": p_final[1], "A": p_final[2]},
            "adj_clr": adj,
            "divergence": max(abs(p_final[i] - p_mkt[i]) for i in range(3)),
            "enabled_factors": [k for k, v in weights.items() if v != 0.0],
            "weights": weights,
            "evidence": args.evidence or [],
            "intel_flags": [f for f in intel_flags if f.get("num") == r["num"]],
        })

    payload = {
        "bday": bday,
        "frozen_at": now(),
        "model_version": mver,
        "data_version": data_version(),
        "weights": weights,
        "n_matches": len(matches),
        "n_excluded": sum(1 for x in matches if x["excluded"]),
        "matches": matches,
    }
    h = sha(payload)
    payload["sha256"] = h
    fn = PRED / f"{bday}_{h[:12]}.json"
    if fn.exists():
        print(f"已存在冻结文件，未覆盖：{fn.name}")
        return 0
    fn.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已冻结 {len(matches)} 场（剔除 {payload['n_excluded']}）")
    print(f"模型版本 {mver}  数据版本 {payload['data_version']}")
    print(f"SHA256 {h}")
    print(f"文件 {fn.relative_to(ROOT)}")
    return 0


# ------------------------------------------------------------------ settle
def find_pred(bday):
    fs = sorted(PRED.glob(f"{bday}_*.json"))
    return fs[-1] if fs else None


def cmd_settle(args):
    import jc
    fn = find_pred(args.bday)
    if not fn:
        print(f"无 {args.bday} 的冻结预测")
        return 1
    pred = json.loads(fn.read_text(encoding="utf-8"))

    # 完整性校验
    stored = pred.pop("sha256")
    if sha(pred) != stored:
        print(f"!! 冻结文件哈希不符，疑似被修改：{fn.name}")
        return 2
    pred["sha256"] = stored
    print(f"冻结文件完整性校验通过（{stored[:12]}）")

    dates = sorted({m["date"] for m in pred["matches"] if m.get("date")})
    res = {}
    for d in dates:
        try:
            for r in jc.fetch_results(d, d):
                res[r.get("matchNumStr")] = r
        except Exception as ex:
            print(f"  赛果抓取失败 {d}: {ex}")

    rows, anomalies = [], []
    for m in pred["matches"]:
        if m["excluded"]:
            continue
        g = res.get(m["num"])
        if not g:
            anomalies.append({"num": m["num"], "type": "无赛果"})
            continue
        sc = (g.get("sectionsNo999") or "").strip()
        wf = (g.get("winFlag") or "").strip().upper()
        if ":" not in sc:
            anomalies.append({"num": m["num"], "type": "无比分", "raw": sc})
            continue
        hg, ag = (int(x) for x in sc.split(":"))
        label = "H" if hg > ag else "A" if hg < ag else "D"
        if wf and wf != label:
            anomalies.append({"num": m["num"], "type": "winFlag与比分矛盾",
                              "winFlag": wf, "derived": label, "score": sc})
        pf = [m["p_final"][k] for k in KEYS]
        pm = [m["p_market"][k] for k in KEYS]
        i = KEYS.index(label)
        rows.append({
            "num": m["num"], "league": m["league"],
            "home": m["home"], "away": m["away"], "score": sc, "label": label,
            "p_final": pf, "p_market": pm,
            "brier_final": sum((pf[j] - (1.0 if j == i else 0.0)) ** 2 for j in range(3)),
            "brier_market": sum((pm[j] - (1.0 if j == i else 0.0)) ** 2 for j in range(3)),
            "logloss_final": -math.log(max(pf[i], 1e-12)),
            "logloss_market": -math.log(max(pm[i], 1e-12)),
            "pick_final": KEYS[max(range(3), key=lambda j: pf[j])],
            "pick_market": KEYS[max(range(3), key=lambda j: pm[j])],
            "hit_final": KEYS[max(range(3), key=lambda j: pf[j])] == label,
            "hit_market": KEYS[max(range(3), key=lambda j: pm[j])] == label,
            "divergence": m["divergence"],
            "intel_flags": m.get("intel_flags") or [],
        })

    n = len(rows)
    out = {
        "bday": args.bday, "settled_at": now(),
        "pred_file": fn.name, "pred_sha256": stored,
        "model_version": pred["model_version"],
        "n_predicted": pred["n_matches"] - pred["n_excluded"],
        "n_settled": n, "anomalies": anomalies,
        "metrics": {
            "brier_final": sum(r["brier_final"] for r in rows) / n if n else None,
            "brier_market": sum(r["brier_market"] for r in rows) / n if n else None,
            "logloss_final": sum(r["logloss_final"] for r in rows) / n if n else None,
            "logloss_market": sum(r["logloss_market"] for r in rows) / n if n else None,
            "hit_final": sum(1 for r in rows if r["hit_final"]) / n if n else None,
            "hit_market": sum(1 for r in rows if r["hit_market"]) / n if n else None,
        },
        "rows": rows,
    }
    sf = SETTLE / f"{args.bday}.json"
    sf.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n结算 {n} 场；异常 {len(anomalies)} 条")
    if n:
        mt = out["metrics"]
        print(f"{'':<12}{'Brier':>10}{'LogLoss':>10}{'命中率':>10}")
        print(f"{'模型':<12}{mt['brier_final']:>10.4f}{mt['logloss_final']:>10.4f}{mt['hit_final']*100:>9.2f}%")
        print(f"{'市场':<12}{mt['brier_market']:>10.4f}{mt['logloss_market']:>10.4f}{mt['hit_market']*100:>9.2f}%")
        db = mt["brier_final"] - mt["brier_market"]
        if abs(db) < 1e-9:
            verdict = "模型 ≡ 市场（无增量，因子层未启用）"
        elif db < 0:
            verdict = "模型更优"
        else:
            verdict = "模型未超越市场"
        print(f"\n增量 Brier {db:+.5f} → {verdict}")
    if anomalies:
        print("\n异常：")
        for a in anomalies[:10]:
            print(f"  {a}")
    print(f"\n[落盘] {sf.relative_to(ROOT)}")
    return 0


# ------------------------------------------------------------------ review
def cmd_review(args):
    files = sorted(SETTLE.glob("*.json"))
    if not files:
        print("无结算记录")
        return 0
    allrows = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in d["rows"]:
            r["bday"] = d["bday"]
            r["model_version"] = d["model_version"]
            allrows.append(r)
    n = len(allrows)
    print(f"汇总 {len(files)} 个业务日 / {n} 场\n")

    print("=" * 78)
    print("一、整体：模型 vs 市场")
    print("=" * 78)
    for nm, bk, lk, hk in (("模型", "brier_final", "logloss_final", "hit_final"),
                           ("市场", "brier_market", "logloss_market", "hit_market")):
        b = sum(r[bk] for r in allrows) / n
        l = sum(r[lk] for r in allrows) / n
        h = sum(1 for r in allrows if r[hk]) / n
        print(f"{nm:<8}Brier {b:.4f}  LogLoss {l:.4f}  命中 {h*100:.2f}%")
    db = sum(r["brier_final"] - r["brier_market"] for r in allrows) / n
    print(f"\n平均 Brier 差 {db:+.5f}")

    print("\n" + "=" * 78)
    print("二、按联赛的系统性误差")
    print("=" * 78)
    by = collections.defaultdict(list)
    for r in allrows:
        by[r["league"]].append(r)
    print(f"{'联赛':<12}{'场数':>6}{'模型Brier':>11}{'市场Brier':>11}{'差':>10}{'模型命中':>10}")
    for k, v in sorted(by.items(), key=lambda t: -len(t[1])):
        if len(v) < 5:
            continue
        bf = sum(x["brier_final"] for x in v) / len(v)
        bm = sum(x["brier_market"] for x in v) / len(v)
        hf = sum(1 for x in v if x["hit_final"]) / len(v)
        print(f"{k:<12}{len(v):>6}{bf:>11.4f}{bm:>11.4f}{bf-bm:>+10.4f}{hf*100:>9.1f}%")

    print("\n" + "=" * 78)
    print("三、过度自信检验（按模型置信度分层）")
    print("=" * 78)
    print(f"{'置信区间':<12}{'场数':>6}{'预测均值':>10}{'实际命中':>10}{'偏差':>9}")
    b = collections.defaultdict(list)
    for r in allrows:
        p = max(r["p_final"])
        b[min(int(p * 10), 9)].append((p, r["hit_final"]))
    for k in sorted(b):
        v = b[k]
        if len(v) < 10:
            continue
        imp = sum(t[0] for t in v) / len(v)
        act = sum(1 for t in v if t[1]) / len(v)
        print(f"{f'{k*10}-{(k+1)*10}%':<12}{len(v):>6}{imp*100:>9.2f}%{act*100:>9.2f}%"
              f"{(act-imp)*100:>8.2f}%")

    print("\n" + "=" * 78)
    print("四、背离度与增量（模型≠市场时是否更准）")
    print("=" * 78)
    div = [r for r in allrows if r["divergence"] > 1e-9]
    print(f"背离度>0 的场次：{len(div)}/{n}")
    if div:
        bf = sum(r["brier_final"] for r in div) / len(div)
        bm = sum(r["brier_market"] for r in div) / len(div)
        print(f"  这些场次 模型 Brier {bf:.4f} vs 市场 {bm:.4f} 差 {bf-bm:+.5f}")
        print("  → 若差值为负，说明模型在偏离市场处确实更准")
    else:
        print("  当前所有场次背离度均为 0（模型 ≡ 市场），无法评估增量")

    print("\n" + "=" * 78)
    print("五、情报标记的效果（关键验证项）")
    print("=" * 78)
    flagged = [r for r in allrows if r["intel_flags"]]
    unflagged = [r for r in allrows if not r["intel_flags"]]
    base = sum(1 for r in allrows if r["hit_market"]) / n
    print(f"全样本市场热门命中率 {base*100:.1f}%（n={n}）")
    print(f"被标记 {len(flagged)} 场 / 未标记 {len(unflagged)} 场")
    if not flagged:
        print("  尚无情报标记入库")
        return 0

    def rate(rs):
        return sum(1 for r in rs if r["hit_market"]) / len(rs) if rs else None

    for nm, rs in (("被标记", flagged), ("未标记", unflagged)):
        if rs:
            rt = rate(rs)
            se = math.sqrt(rt * (1 - rt) / len(rs))
            print(f"  {nm:<6} n={len(rs):<4} 市场热门命中 {rt*100:.1f}%  (SE {se*100:.1f}%)")

    # 按维度拆分
    for dim, key in (("方向", "direction"), ("可信度", "confidence"),
                     ("定价判断", "priced_in"), ("类别", "category")):
        g = collections.defaultdict(list)
        for r in flagged:
            for f in r["intel_flags"]:
                if f.get(key):
                    g[f[key]].append(r)
        if not g:
            continue
        print(f"\n  按{dim}：")
        for k, rs in sorted(g.items(), key=lambda t: -len(t[1])):
            # 同一场次可能有多条标记，去重
            uniq = {r["num"]: r for r in rs}.values()
            uniq = list(uniq)
            rt = rate(uniq)
            print(f"    {k:<20} n={len(uniq):<4} 市场热门命中 {rt*100:.1f}%")

    retro = [r for r in flagged if any(f.get("retroactive") for f in r["intel_flags"])]
    if retro:
        print(f"\n  ⚠ 其中 {len(retro)} 场为赛后补录标记（内容来自赛前，但录入在赛后）")
        print("    这类样本存在回忆偏差，不得混入前瞻统计，只用于验证流程")

    # 方向性检验：against_favorite 的标记是否真的更易崩
    af = [r for r in flagged if any(f.get("direction") == "against_favorite"
                                    for f in r["intel_flags"])]
    if af:
        rt = rate(af)
        se = math.sqrt(rt * (1 - rt) / len(af))
        z = (rt - base) / se if se else 0
        print(f"\n  【核心检验】against_favorite 标记：n={len(af)} 命中率 {rt*100:.1f}% "
              f"vs 基准 {base*100:.1f}%  z={z:+.2f}")
        print("    z < -1.96 才说明标记有效。当前样本远不足以判定。")
    return 0


# ------------------------------------------------------------------ verify
def cmd_verify(args):
    files = sorted(PRED.glob("*.json"))
    if not files:
        print("无冻结文件")
        return 0
    ok = bad = 0
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        stored = d.pop("sha256", None)
        if sha(d) == stored and f.name.split("_")[-1].replace(".json", "") == stored[:12]:
            ok += 1
            print(f"  OK   {f.name}")
        else:
            bad += 1
            print(f"  FAIL {f.name}  存储 {stored[:12] if stored else 'None'}")
    print(f"\n通过 {ok} / 失败 {bad}")
    return 1 if bad else 0


# ------------------------------------------------------------------ version
def cmd_version(args):
    v = load_versions()
    if args.register:
        v["versions"].append({
            "name": args.register, "created": now(),
            "desc": args.desc or "", "params": json.loads(args.params) if args.params else {},
        })
        if args.activate:
            v["active"] = args.register
        VER.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"已注册 {args.register}" + ("（已设为当前）" if args.activate else ""))
        return 0
    print(f"当前模型版本：{v.get('active')}")
    for x in v["versions"]:
        print(f"  {x['name']:<24}{x['created']}  {x.get('desc','')}")
    return 0


# ------------------------------------------------------------------ 实验记录
def cmd_exp(args):
    rec = {
        "at": now(), "name": args.name, "factor": args.factor,
        "train": json.loads(args.train) if args.train else {},
        "test": json.loads(args.test) if args.test else {},
        "verdict": args.verdict, "note": args.note or "",
    }
    with EXP.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"已追加实验记录：{args.name} → {args.verdict}")
    if EXP.exists():
        n = sum(1 for _ in EXP.open(encoding="utf-8"))
        print(f"实验记录累计 {n} 条（append-only，含失败尝试）")
    return 0


def main():
    ap = argparse.ArgumentParser(description="预测留档与结算闭环")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("snapshot")
    p.set_defaults(fn=cmd_snapshot)

    p = sub.add_parser("freeze")
    p.add_argument("--bday", required=True)
    p.add_argument("--snapshot", help="从快照文件读取票池（留档不依赖开售时间）")
    p.add_argument("--evidence", nargs="*", default=[])
    p.set_defaults(fn=cmd_freeze)

    p = sub.add_parser("settle")
    p.add_argument("--bday", required=True)
    p.set_defaults(fn=cmd_settle)

    p = sub.add_parser("review")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("verify")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("version")
    p.add_argument("--register")
    p.add_argument("--desc")
    p.add_argument("--params")
    p.add_argument("--activate", action="store_true")
    p.set_defaults(fn=cmd_version)

    p = sub.add_parser("exp")
    p.add_argument("--name", required=True)
    p.add_argument("--factor", default="")
    p.add_argument("--train")
    p.add_argument("--test")
    p.add_argument("--verdict", required=True)
    p.add_argument("--note")
    p.set_defaults(fn=cmd_exp)

    a = ap.parse_args()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
