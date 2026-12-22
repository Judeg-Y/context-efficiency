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
try:
    import v1 as v1mod
except Exception:
    try:
        from model import v1 as v1mod
    except Exception:
        v1mod = None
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




# ------------------------------------------------------------------ 进球模型影子
GOALS_PARAMS = ROOT / "model" / "goals" / "goals_params.json"


def load_goals():
    if not GOALS_PARAMS.exists():
        return None
    return json.loads(GOALS_PARAMS.read_text(encoding="utf-8"))


def _alias_index():
    """竞彩中文名 -> football-data 英文名 的反查表（来自 jc.ALIAS）"""
    try:
        import jc
        idx = {}
        for cn, ens in (jc.ALIAS or {}).items():
            for e in ens:
                idx[jc.norm_name(e)] = cn
        return idx
    except Exception:
        return {}


def goals_shadow(home_cn, away_cn, gp, aidx):
    """返回 (p_poisson, p_dc, note) 或 (None, None, reason)"""
    if gp is None:
        return None, None, "无进球模型参数"
    hk = jc_norm(home_cn)
    ak = jc_norm(away_cn)
    # 反查：中文 -> 英文候选
    try:
        import jc
        h_en = (jc.ALIAS or {}).get(home_cn) or []
        a_en = (jc.ALIAS or {}).get(away_cn) or []
    except Exception:
        return None, None, "别名表不可用"
    teams = gp["teams"]
    def find(cands):
        for c in cands:
            for t in teams:
                if jc_norm(t) == jc_norm(c):
                    return t
        return None
    th, ta = find(h_en), find(a_en)
    if not th or not ta:
        return None, None, "队名未映射到 football-data"
    # 联赛：取该队出现最多的联赛（goals_params 未存球队-联赛映射时退化）
    return _goals_probs(gp, th, ta)


def jc_norm(x):
    import re
    return re.sub(r"[^a-z0-9]", "", (x or "").lower())


def _goals_probs(gp, th, ta):
    """用存档参数计算 Poisson / DC 胜平负概率。联赛参数取两队所属联赛的均值（近似）。"""
    att, dfn = gp["teams"][th]["att"], gp["teams"][th]["def"]
    att_a, dfn_a = gp["teams"][ta]["att"], gp["teams"][ta]["def"]
    lgs = gp["leagues"]
    mu = sum(v["mu"] for v in lgs.values()) / len(lgs)
    gamma = sum(v["gamma"] for v in lgs.values()) / len(lgs)
    rho = gp.get("rho", 0.0)
    lh = math.exp(min(max(mu + gamma + att - dfn_a, -8), 3))
    la = math.exp(min(max(mu + att_a - dfn, -8), 3))

    def pmf(lam, k):
        return math.exp(-lam) * lam ** k / math.factorial(k)
    MG = gp.get("max_goals", 10)

    def mat(r):
        m = [[0.0] * (MG + 1) for _ in range(MG + 1)]
        tot = 0.0
        for x in range(MG + 1):
            for y in range(MG + 1):
                t = 1.0
                if r != 0.0:
                    if x == 0 and y == 0: t = 1 - lh * la * r
                    elif x == 0 and y == 1: t = 1 + lh * r
                    elif x == 1 and y == 0: t = 1 + la * r
                    elif x == 1 and y == 1: t = 1 - r
                v = max(t, 1e-9) * pmf(lh, x) * pmf(la, y)
                m[x][y] = v; tot += v
        h = sum(m[x][y] for x in range(MG + 1) for y in range(x))
        d = sum(m[i][i] for i in range(MG + 1))
        a = sum(m[x][y] for x in range(MG + 1) for y in range(x + 1, MG + 1))
        t2 = h + d + a
        return [h / t2, d / t2, a / t2]
    return mat(0.0), mat(rho), f"λh={lh:.2f} λa={la:.2f}"


# ------------------------------------------------------------------ freeze
def _shadow_block(r, gp, aidx):
    """进球模型影子输出。不影响 p_final，仅记录供评估。"""
    pp, pd, note = goals_shadow(r["home"], r["away"], gp, aidx)
    return {"p_poisson": pp, "p_dixon_coles": pd, "note": note,
            "affects_production": False}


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
    use_v1 = bool(v1mod and mver == v1mod.VERSION_NAME)
    v1_state = v1mod.build_state() if use_v1 else None
    if use_v1:
        weights = {"market": 1.0, "v1_12ind": 1.0}
        print(f"启用 {mver}：市场去水 + 12项指标（历史可得10项，天气/伤停固定5分）")

    # 读取赛前结构化情报标记（无标记则为空，不影响概率）
    gp = load_goals()
    aidx = _alias_index()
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
        hh = r.get("hhad") or {}
        if all(o.get(k) not in (None, 0) for k in KEYS):
            mtype, off, line = "had", o, None
        elif all(hh.get(k) not in (None, 0) for k in KEYS):
            # 竞彩对强弱势过大的场次只开「让球胜平负」，不开普通胜平负
            mtype, off, line = "hhad", hh, hh.get("line")
        else:
            matches.append({"num": r["num"], "league": r["league"],
                            "home": r["home"], "away": r["away"],
                            "date": r["date"], "time": r["time"],
                            "status": "no_official_odds", "excluded": True})
            continue
        raw = [float(off[k]) for k in KEYS]
        q = [1.0 / x for x in raw]
        s = sum(q)
        p_mkt = [x / s for x in q]

        # 各子模型输出
        sub = {"market": p_mkt}
        v1_info = None
        base = [math.log(max(p, 1e-9)) for p in p_mkt]
        if use_v1:
            try:
                glf = float(hh.get("line")) if hh.get("line") not in (None, "") else 0.0
            except Exception:
                glf = 0.0
            v1_info = v1_state.predict(r["home"], r["away"], r.get("league") or "", bday, p_mkt, glf)
            p_final = v1_info["p_v1"]
            sub["v1_12ind"] = p_final
            adj = [math.log(max(p_final[i], 1e-9)) - base[i] for i in range(3)]
            am = sum(adj) / 3.0
            adj = [x - am for x in adj]
        else:
            # 市场模型：CLR 空间调整，adj 全 0 时严格等于市场
            adj = [0.0, 0.0, 0.0]
            z = [base[i] + adj[i] for i in range(3)]
            m = max(z)
            e = [math.exp(x - m) for x in z]
            tot = sum(e)
            p_final = [x / tot for x in e]

        mrec = {
            "num": r["num"], "league": r["league"],
            "home": r["home"], "away": r["away"],
            "date": r["date"], "time": r["time"],
            "status": "ok", "excluded": False,
            "market_type": mtype, "hhad_line": line,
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
            "shadow": _shadow_block(r, gp, aidx),
        }
        if v1_info:
            mrec["v1_dials"] = v1_info["dial_scores"]
            mrec["v1_detail"] = v1_info["detail"]
        matches.append(mrec)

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

    # 人工核对赛果覆盖（官方接口未及时开奖时使用）：ledger/results_overrides/<bday>.json
    ovp = LEDGER / "results_overrides" / f"{args.bday}.json"
    if ovp.exists():
        ov = json.loads(ovp.read_text(encoding="utf-8"))
        for num, v in ov.items():
            if isinstance(v, str):
                v = {"score": v, "winFlag": ""}
            r = res.setdefault(num, {"matchNumStr": num})
            r["sectionsNo999"] = v.get("score", r.get("sectionsNo999", ""))
            if v.get("winFlag"):
                r["winFlag"] = v["winFlag"]
        print(f"  人工核对赛果覆盖 {ovp.name}: {len(ov)} 条")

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
        if m.get("market_type") == "hhad":
            k = int(m.get("hhad_line") or 0)
            hg_adj = hg + k
            label = "H" if hg_adj > ag else "A" if hg_adj < ag else "D"
        else:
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
            "market_type": m.get("market_type", "had"), "hhad_line": m.get("hhad_line"),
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
    n_expected = pred["n_matches"] - pred["n_excluded"]
    if (anomalies or n != n_expected) and not getattr(args, "force_partial", False):
        print(f"\n!! 结算不完整：已结算 {n}/{n_expected}，异常 {len(anomalies)} 条；未落盘。")
        print(f"   请在官方开奖后重跑，或补充 ledger/results_overrides/{args.bday}.json（人工核对赛果）")
        print(f"   如确需落盘部分结果，加 --force-partial")
        return 1
    out = {
        "bday": args.bday, "settled_at": now(),
        "pred_file": fn.name, "pred_sha256": stored,
        "model_version": pred["model_version"],
        "n_predicted": n_expected,
        "n_settled": n, "anomalies": anomalies,
        "results_overrides": ovp.name if ovp.exists() else None,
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
        # 情报标记以 ledger/intel/<bday>.json 为准（冻结后再补录的也能纳入复盘；
        # 补录条目标记为 retroactive，统计时单独区分）
        ip = LEDGER / "intel" / f"{d['bday']}.json"
        by_num = {}
        if ip.exists():
            for fl in (json.loads(ip.read_text(encoding="utf-8")).get("flags") or []):
                by_num.setdefault(fl.get("num"), []).append(fl)
        for r in d["rows"]:
            r["bday"] = d["bday"]
            r["model_version"] = d["model_version"]
            if by_num.get(r["num"]):
                r["intel_flags"] = by_num[r["num"]]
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

    # ---------- 控制变量后的比较（关键：不能直接比命中率）
    print("\n" + "=" * 78)
    print("六、情报实验：控制市场概率区间后的比较")
    print("=" * 78)
    print("被标记的比赛可能本身市场概率就不同，直接比命中率会混淆。")
    print("下面在每个市场概率区间内分别比较。\n")
    print(f"{'市场概率区间':<14}{'标记n':>7}{'标记Brier':>11}{'未标n':>7}"
          f"{'未标Brier':>11}{'差':>10}{'标记命中':>10}{'未标命中':>10}")
    print("-" * 78)
    pro = [r for r in allrows if not any(f.get("retroactive") for f in r["intel_flags"])]
    if not pro:
        print("  无前瞻样本（全部为赛后补录），无法做对照实验")
        print("  下一期必须：赛前录入标记 + 保留未标记对照组")
    else:
        buckets = collections.defaultdict(lambda: {"f": [], "u": []})
        for r in pro:
            pm = max(r["p_market"])
            k = min(int(pm * 5), 4)
            buckets[k]["f" if r["intel_flags"] else "u"].append(r)
        agg = {"f_b": [], "u_b": [], "f_h": [], "u_h": []}
        for k in sorted(buckets):
            g = buckets[k]
            f, u = g["f"], g["u"]
            if not f or not u:
                continue
            fb = sum(x["brier_market"] for x in f) / len(f)
            ub = sum(x["brier_market"] for x in u) / len(u)
            fh = sum(1 for x in f if x["hit_market"]) / len(f)
            uh = sum(1 for x in u if x["hit_market"]) / len(u)
            agg["f_b"] += [x["brier_market"] for x in f]
            agg["u_b"] += [x["brier_market"] for x in u]
            agg["f_h"] += [1 if x["hit_market"] else 0 for x in f]
            agg["u_h"] += [1 if x["hit_market"] else 0 for x in u]
            print(f"{f'{k*20}-{(k+1)*20}%':<14}{len(f):>7}{fb:>11.4f}{len(u):>7}"
                  f"{ub:>11.4f}{fb-ub:>+10.4f}{fh*100:>9.1f}%{uh*100:>9.1f}%")
        if agg["f_b"] and agg["u_b"]:
            fb = sum(agg["f_b"]) / len(agg["f_b"])
            ub = sum(agg["u_b"]) / len(agg["u_b"])
            fh = sum(agg["f_h"]) / len(agg["f_h"])
            uh = sum(agg["u_h"]) / len(agg["u_h"])
            print("-" * 78)
            print(f"{'合并(已配平)':<14}{len(agg['f_b']):>7}{fb:>11.4f}{len(agg['u_b']):>7}"
                  f"{ub:>11.4f}{fb-ub:>+10.4f}{fh*100:>9.1f}%{uh*100:>9.1f}%")
            print(f"\n  配平后 Brier 差 {fb-ub:+.4f}")
            print("  负值 = 被标记场次市场定价更差（情报标记有指向性）")
            print("  正值 = 被标记场次市场定价更好（标记是反向的或无信息）")
            n_f, n_u = len(agg["f_b"]), len(agg["u_b"])
            se = math.sqrt(0.2 / max(n_f, 1) + 0.2 / max(n_u, 1))
            print(f"  粗略 SE ≈ {se:.4f}，需 |差| > {1.96*se:.4f} 才显著")

    # ---------- priced_in 单独检验
    print("\n" + "=" * 78)
    print("七、priced_in 单独检验（核心假设：已被定价的信息无增量价值）")
    print("=" * 78)
    g = collections.defaultdict(list)
    for r in allrows:
        for f in r["intel_flags"]:
            if f.get("priced_in"):
                g[f["priced_in"]].append(r)
    print(f"{'定价判断':<12}{'场数':>7}{'市场Brier':>12}{'市场命中':>11}")
    print("-" * 52)
    for k in ("likely", "unlikely", "unknown"):
        rs = list({r["num"]: r for r in g.get(k, [])}.values())
        if not rs:
            print(f"{k:<12}{0:>7}{'-':>12}{'-':>11}")
            continue
        b = sum(x["brier_market"] for x in rs) / len(rs)
        h = sum(1 for x in rs if x["hit_market"]) / len(rs)
        print(f"{k:<12}{len(rs):>7}{b:>12.4f}{h*100:>10.1f}%")
    print("\n  预期：likely 组 Brier 应与未标记组无差异（信息已被定价）")
    print("        unlikely/unknown 组 Brier 更高才说明情报有指向性")
    print("  当前样本量不足以判定，仅建立检验框架。")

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
    p.add_argument("--force-partial", action="store_true", help="即使有异常/缺赛果也强制落盘")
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
