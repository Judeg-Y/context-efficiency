"""竞彩选注本地服务：每日赛事 + 人话情报 + 点选记录 + 次日校对（stdlib only）

    python3 app.py --port 8765
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import jc8core as C

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "jc.sqlite")
CACHE_FILE = os.path.join(HERE, "data", "today.json")
CACHE_TTL = 600
STATE = {"payload": None, "building": False, "ts": None}


def _load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def _save_cache(p):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False)


def _build_bg():
    try:
        p = build_today()
        _save_cache(p)
        STATE["payload"] = p
        STATE["ts"] = time.time()
    except Exception as e:  # noqa: BLE001
        STATE["error"] = str(e)
    finally:
        STATE["building"] = False


# ---------------- 人话情报生成 ----------------

def _fmt_form(f: dict) -> str:
    if not f["n"]:
        return "无竞彩战绩"
    return f"{f['w']}胜{f['d']}平{f['l']}负（场均{f['ppg']}分，进{f['gf']}失{f['ga']}）"


def _avg(n, total):
    return round(total / n, 1) if n else 0.0


def narrate(m, it: dict, io) -> dict:
    hf, af = it["home_form"], it["away_form"]
    hh, aa = it["home_form_home"], it["away_form_away"]
    had = [o for o in m.options if o.pool == "had"]
    hhad = [o for o in m.options if o.pool == "hhad"]
    story, signals = [], []

    # 1) 状态
    if hf["n"]:
        story.append(f"{m.home}近5场{_fmt_form(hf)}")
        if _avg(hf["n"], hf["ga"]) >= 2.4:
            signals.append({"tag": "防线漏", "text": f"{m.home}场均丢{_avg(hf['n'], hf['ga'])}球", "lv": "warn"})
        if _avg(hf["n"], hf["gf"]) >= 2.4:
            signals.append({"tag": "进攻凶", "text": f"{m.home}场均进{_avg(hf['n'], hf['gf'])}球", "lv": "info"})
    else:
        story.append(f"{m.home}在竞彩没有历史战绩，状态无从判断")
        signals.append({"tag": "数据缺失", "text": f"{m.home}无竞彩记录", "lv": "warn"})
    if af["n"]:
        story.append(f"{m.away}近5场{_fmt_form(af)}")
        if _avg(af["n"], af["ga"]) >= 2.4:
            signals.append({"tag": "防线漏", "text": f"{m.away}场均丢{_avg(af['n'], af['ga'])}球", "lv": "warn"})
        if _avg(af["n"], af["gf"]) >= 2.4:
            signals.append({"tag": "进攻凶", "text": f"{m.away}场均进{_avg(af['n'], af['gf'])}球", "lv": "info"})
    else:
        story.append(f"{m.away}在竞彩没有历史战绩，状态无从判断")
        signals.append({"tag": "数据缺失", "text": f"{m.away}无竞彩记录", "lv": "warn"})

    # 2) 主客场反差
    if hh["n"] and aa["n"]:
        story.append(f"主客场：{m.home}主场{_fmt_form(hh)}；{m.away}客场{_fmt_form(aa)}")
        gap = hh["ppg"] - aa["ppg"]
        if abs(gap) >= 1.2:
            who = m.home if gap > 0 else m.away
            signals.append({"tag": "主客场反差",
                            "text": f"{who}在{'主场' if gap > 0 else '客场'}明显更强（差{abs(gap):.1f}分/场）",
                            "lv": "hot"})
    elif hh["n"] or aa["n"]:
        story.append("主客场数据不全，只有单边记录")

    # 3) 赔率 vs 战绩 背离
    if had:
        ph = next((o.p_official for o in had if o.key == "h"), 0)
        if hf["n"] and ph >= 0.60 and hf["ppg"] <= 1.2:
            signals.append({"tag": "数据打架", "lv": "hot",
                            "text": f"{m.home}近5场场均只有{hf['ppg']}分，却被当成{ph:.0%}的大热门"})
        if hf["n"] and ph <= 0.38 and hf["ppg"] >= 2.2:
            signals.append({"tag": "数据打架", "lv": "hot",
                            "text": f"{m.home}近5场场均{hf['ppg']}分，官方却只给{ph:.0%}胜率"})

    # 4) 国际盘偏离
    if io and had:
        devs = [(o.intel.get("p_intl") or 0) / o.p_official for o in had if o.intel.get("p_intl")]
        if devs:
            mx, mn = max(devs), min(devs)
            if mx >= C.DEV_POS:
                o = max((o for o in had if o.intel.get("p_intl")),
                        key=lambda x: (x.intel["p_intl"] / x.p_official))
                signals.append({"tag": "可能错价", "lv": "star",
                                "text": f"国际盘认为「{o.label.split('·')[-1]}」被定低了"
                                        f"（偏离{(o.intel['p_intl']/o.p_official):.2f}，SP {o.sp}）"})
            if mn <= 0.93:
                o = min((o for o in had if o.intel.get("p_intl")),
                        key=lambda x: (x.intel["p_intl"] / x.p_official))
                signals.append({"tag": "定价偏高", "lv": "bad",
                                "text": f"「{o.label.split('·')[-1]}」SP {o.sp} 相对国际盘偏低，别碰"})

    # 5) SP 变动
    up = [o.label.split("·")[-1] for o in m.options if o.trend > 0]
    down = [o.label.split("·")[-1] for o in m.options if o.trend < 0]
    if up or down:
        parts = []
        if up:
            parts.append("上调 " + "/".join(up))
        if down:
            parts.append("下调 " + "/".join(down))
        story.append("官方SP变动：" + "；".join(parts) + "（上调=资金没堆这边）")

    # 6) 开盘情况
    if not had:
        signals.append({"tag": "胜平负未开盘", "lv": "warn", "text": "本场只有让球盘可串"})

    # headline
    order = {"star": 0, "hot": 1, "bad": 2, "warn": 3, "info": 4}
    signals.sort(key=lambda s: order.get(s["lv"], 9))
    if signals:
        headline = signals[0]["text"]
    elif had:
        best = max(had, key=lambda o: o.p_hat)
        headline = f"常规盘面，{best.label.split('·')[-1]}概率最高（{best.p_hat:.0%}）"
    else:
        headline = "本场只有让球盘"

    return {"headline": headline, "story": story, "signals": signals}


def match_json(m, it: dict, io) -> dict:
    n = narrate(m, it, io)

    def opt(o):
        dev = (o.intel.get("p_intl") / o.p_official) if o.intel.get("p_intl") else None
        return {"pool": o.pool, "key": o.key, "label": o.label, "sp": o.sp,
                "p_official": round(o.p_official, 4), "p_hat": round(o.p_hat, 4),
                "ev": round(o.ev, 4), "p_intl": o.intel.get("p_intl"),
                "dev": round(dev, 3) if dev else None, "trend": o.trend,
                "goal_line": o.goal_line, "updated": o.updated}

    extra = {}
    for pool, title in (("ttg", "总进球"), ("hafu", "半全场"), ("crs", "比分")):
        raw = m.extra.get(pool) or {}
        items = sorted(((k, float(v)) for k, v in raw.items()
                        if str(v).replace(".", "").isdigit()), key=lambda x: x[1])[:5]
        if items:
            extra[title] = [{"k": k, "v": v} for k, v in items]

    return {"num": m.num, "match_id": m.match_id, "home": m.home, "away": m.away,
            "league": m.league, "kickoff": m.kickoff, "business_date": m.business_date,
            "sellable": m.sellable, "single": bool(m.betting_single),
            "headline": n["headline"], "story": n["story"], "signals": n["signals"],
            "had": [opt(o) for o in m.options if o.pool == "had"],
            "hhad": [opt(o) for o in m.options if o.pool == "hhad"],
            "extra": extra,
            "intl": ({"provider": io.provider, "dec": io.dec, "p": {k: round(v, 4) for k, v in io.p.items()},
                      "overround": round(io.overround, 3), "spread": io.spread_line,
                      "total": io.total_line} if io else None),
            "missing": it["missing"]}


def build_today() -> dict:
    store = C.Store(DB)
    ms = C.fetch_pool()
    end = _dt.date.today()
    # 赛果增量拉取：库里有 120 天历史，只补最近 10 天，避免每次全量重拉
    rows = C.fetch_results((end - _dt.timedelta(days=10)).isoformat(), end.isoformat())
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
    out = []
    for m in ms:
        it = C.build_intel(m, fi)
        io = am.get(m.num)
        C.apply_model(m, it, io.p if io else None)
        out.append(match_json(m, it, io))
    stars = sum(1 for x in out for o in x["had"] if o["dev"] and o["dev"] >= C.DEV_POS)
    return {"business_date": out[0]["business_date"] if out else "",
            "generated": _dt.datetime.now().isoformat(timespec="seconds"),
            "count": len(out), "intl_matched": len(am), "star_count": stars,
            "matches": out}


# ---------------- 校对 ----------------

def settle_one(store: C.Store, pick: dict) -> dict:
    legs = pick["legs"]
    detail, all_hit, pending = [], True, False
    for l in legs:
        r = store.result_by_match(l["match_id"])
        if not r or not r.get("score"):
            pending = True
            detail.append({**l, "status": "未开奖"})
            continue
        sc = C._parse_score(r["score"])
        if l["pool"] == "had":
            key = {"H": "h", "D": "d", "A": "a"}.get((r.get("win_flag") or "").upper(), "")
            hit = key == l["key"]
        else:
            try:
                gl = float(l.get("goal_line") or 0)
            except ValueError:
                gl = 0.0
            adj = sc[0] + gl
            key = "h" if adj > sc[1] else ("d" if adj == sc[1] else "a")
            hit = key == l["key"]
        all_hit &= hit
        detail.append({**l, "status": "命中" if hit else "未中", "score": r["score"],
                       "actual": key})
    if pending:
        return {"settled": False, "detail": detail}
    payout = 2 * pick["sp"] if all_hit else 0.0
    store.settle_pick(pick["id"], all_hit, payout, payout - pick["cost"])
    return {"settled": True, "hit": all_hit, "payout": payout,
            "profit": payout - pick["cost"], "detail": detail}


# ---------------- HTTP ----------------

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, rel):
        p = os.path.join(HERE, rel)
        if not os.path.exists(p):
            self.send_error(404)
            return
        data = open(p, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._file("static/index.html")
        if u.path == "/api/today":
            q = parse_qs(u.query)
            force = q.get("force", ["0"])[0] == "1"
            if STATE["payload"] is None:
                STATE["payload"] = _load_cache()
                if STATE["payload"]:
                    STATE["ts"] = os.path.getmtime(CACHE_FILE)
            fresh = bool(STATE["payload"]) and STATE["ts"] and (time.time() - STATE["ts"] < CACHE_TTL)
            if force or not fresh:
                if not STATE["building"]:
                    STATE["building"] = True
                    STATE.pop("error", None)
                    threading.Thread(target=_build_bg, daemon=True).start()
                if not STATE["payload"]:
                    return self._send({"building": True, "error": STATE.get("error")})
            return self._send(STATE["payload"])
        if u.path == "/api/picks":
            store = C.Store(DB)
            return self._send({"picks": store.picks()})
        self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        store = C.Store(DB)
        if u.path == "/api/picks":
            legs = body.get("legs") or []
            if not legs:
                return self._send({"ok": False, "error": "没有选中的腿"}, 400)
            ids = [l["match_id"] for l in legs]
            if len(set(ids)) != len(ids):
                return self._send({"ok": False, "error": "同一场比赛不能串"}, 400)
            try:
                sell = {m.match_id: m.sellable for m in C.fetch_pool()}
            except Exception:  # noqa: BLE001
                sell = {}
            blocked = [l["num"] for l in legs if not sell.get(l["match_id"], True)]
            if blocked:
                return self._send({"ok": False,
                                   "error": f"这些场次还没开售，不能记录：{'、'.join(blocked)}"}, 400)
            sp = math.prod(float(l["sp"]) for l in legs)
            p = math.prod(float(l["p_hat"]) for l in legs)
            notes = int(body.get("notes") or 1)
            cost = 2 * notes
            pid = store.add_pick(body.get("bdate") or "", legs, sp, p, cost, body.get("note") or "")
            return self._send({"ok": True, "id": pid, "sp": sp, "p_hit": p, "cost": cost})
        if u.path == "/api/settle":
            pid = body.get("id")
            picks = [p for p in store.picks() if (pid is None or p["id"] == pid)]
            out = []
            for p in picks:
                if p["settled"]:
                    continue
                r = settle_one(store, p)
                out.append({"id": p["id"], **r})
            return self._send({"ok": True, "results": out})
        self.send_error(404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()


if __name__ == "__main__":
    main()
