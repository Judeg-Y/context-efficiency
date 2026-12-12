"""竞彩看盘台：公允概率（多方法去水）+ 多维情报陈列 + 选注记录 + 开奖结算

    python3 app.py --port 8765
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import sources as S

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "jc.sqlite")
CACHE_FILE = os.path.join(HERE, "data", "today.json")
CACHE_TTL = 900
STATE = {"payload": None, "building": False, "ts": None, "error": None}

SCHEMA = """
CREATE TABLE IF NOT EXISTS results (match_id INTEGER PRIMARY KEY, num TEXT, match_date TEXT,
  league TEXT, home TEXT, away TEXT, score TEXT, win_flag TEXT, goal_line TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS picks (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, bdate TEXT,
  legs TEXT, sp REAL, cost REAL, note TEXT, settled INTEGER DEFAULT 0,
  hit INTEGER, payout REAL, profit REAL, settle_ts TEXT);
"""


class Store:
    def __init__(self, path: str = DB):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def save_results(self, rows: list) -> int:
        out = [(int(r["matchId"]), r.get("matchNumStr"), r.get("matchDate"), r.get("leagueNameAbbr"),
                r.get("homeTeam"), r.get("awayTeam"), r.get("sectionsNo999"), r.get("winFlag"),
                r.get("goalLine"), json.dumps(r, ensure_ascii=False))
               for r in rows if r.get("matchId")]
        self.conn.executemany("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?)", out)
        self.conn.commit()
        return len(out)

    def all_results(self) -> list:
        cur = self.conn.execute("SELECT match_id,num,match_date,league,home,away,score,win_flag,"
                                "goal_line FROM results ORDER BY match_date DESC")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def result_by_match(self, mid: int):
        cur = self.conn.execute("SELECT match_id,num,match_date,home,away,score,win_flag,goal_line "
                                "FROM results WHERE match_id=?", (mid,))
        r = cur.fetchone()
        return dict(zip([c[0] for c in cur.description], r)) if r else None

    def add_pick(self, bdate, legs, sp, cost, note=""):
        cur = self.conn.execute(
            "INSERT INTO picks (ts,bdate,legs,sp,cost,note) VALUES (?,?,?,?,?,?)",
            (_dt.datetime.now().isoformat(timespec="seconds"), bdate,
             json.dumps(legs, ensure_ascii=False), sp, cost, note))
        self.conn.commit()
        return cur.lastrowid

    def picks(self):
        cur = self.conn.execute("SELECT * FROM picks ORDER BY id DESC")
        cols = [c[0] for c in cur.description]
        out = []
        for r in cur.fetchall():
            d = dict(zip(cols, r))
            d["legs"] = json.loads(d["legs"] or "[]")
            out.append(d)
        return out

    def settle_pick(self, pid, hit, payout, profit):
        self.conn.execute("UPDATE picks SET settled=1,hit=?,payout=?,profit=?,settle_ts=? WHERE id=?",
                          (int(hit), payout, profit,
                           _dt.datetime.now().isoformat(timespec="seconds"), pid))
        self.conn.commit()


def build_today() -> dict:
    store = Store()
    end = _dt.date.today()
    cnt = store.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    days = 180 if cnt < 300 else 10
    store.save_results(S.fetch_results((end - _dt.timedelta(days=days)).isoformat(), end.isoformat()))
    return S.build_all(store.all_results())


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
        STATE["error"] = None
    except Exception as e:  # noqa: BLE001
        STATE["error"] = str(e)
    finally:
        STATE["building"] = False


def settle_one(store: Store, pick: dict) -> dict:
    detail, all_hit, pending = [], True, False
    for l in pick["legs"]:
        r = store.result_by_match(l["match_id"])
        if not r or not r.get("score"):
            pending = True
            detail.append({**l, "status": "未开奖"})
            continue
        sc = S._parse_score(r["score"])
        if l["pool"] == "had":
            key = {"H": "h", "D": "d", "A": "a"}.get((r.get("win_flag") or "").upper(), "")
        else:
            try:
                gl = float(l.get("goal_line") or 0)
            except ValueError:
                gl = 0.0
            adj = sc[0] + gl
            key = "h" if adj > sc[1] else ("d" if adj == sc[1] else "a")
        hit = key == l["key"]
        all_hit &= hit
        detail.append({**l, "status": "命中" if hit else "未中", "score": r["score"]})
    if pending:
        return {"settled": False, "detail": detail}
    payout = 2 * pick["sp"] if all_hit else 0.0
    store.settle_pick(pick["id"], all_hit, payout, payout - pick["cost"])
    return {"settled": True, "hit": all_hit, "payout": payout,
            "profit": payout - pick["cost"], "detail": detail}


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
            force = parse_qs(u.query).get("force", ["0"])[0] == "1"
            if STATE["payload"] is None:
                STATE["payload"] = _load_cache()
                if STATE["payload"]:
                    STATE["ts"] = os.path.getmtime(CACHE_FILE)
            fresh = bool(STATE["payload"]) and STATE["ts"] and (time.time() - STATE["ts"] < CACHE_TTL)
            if force or not fresh:
                if not STATE["building"]:
                    STATE["building"] = True
                    threading.Thread(target=_build_bg, daemon=True).start()
                if not STATE["payload"]:
                    return self._send({"building": True, "error": STATE["error"]})
            return self._send(STATE["payload"])
        if u.path == "/api/picks":
            return self._send({"picks": Store().picks()})
        self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        store = Store()
        if u.path == "/api/picks":
            legs = body.get("legs") or []
            if not legs:
                return self._send({"ok": False, "error": "没有选中的腿"}, 400)
            ids = [l["match_id"] for l in legs]
            if len(set(ids)) != len(ids):
                return self._send({"ok": False, "error": "同一场比赛不能串"}, 400)
            try:
                sell = {m.match_id: m.sellable for m in S.fetch_pool()}
            except Exception:  # noqa: BLE001
                sell = {}
            blocked = [l["num"] for l in legs if not sell.get(l["match_id"], True)]
            if blocked:
                return self._send({"ok": False,
                                   "error": f"这些场次还没开售：{'、'.join(blocked)}"}, 400)
            sp = math.prod(float(l["sp"]) for l in legs)
            cost = 2 * int(body.get("notes") or 1)
            pid = store.add_pick(body.get("bdate") or "", legs, sp, cost, body.get("note") or "")
            return self._send({"ok": True, "id": pid, "sp": sp, "cost": cost,
                               "payout_if_hit": sp * 2 * int(body.get("notes") or 1)})
        if u.path == "/api/settle":
            pid = body.get("id")
            out = []
            for p in store.picks():
                if p["settled"] or (pid is not None and p["id"] != pid):
                    continue
                out.append({"id": p["id"], **settle_one(store, p)})
            return self._send({"ok": True, "results": out})
        self.send_error(404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()


if __name__ == "__main__":
    main()
