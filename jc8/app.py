"""竞彩选注台：数据 + 情报 + 概率 + 本地服务（stdlib only）

    python3 app.py --port 8765
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import sqlite3
import ssl
import threading
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "jc.sqlite")
CACHE_FILE = os.path.join(HERE, "data", "today.json")
CACHE_TTL = 600
STATE = {"payload": None, "building": False, "ts": None, "error": None}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
BASE = "https://webapi.sporttery.cn/gateway/uniform/football"
HEADERS = {"User-Agent": UA, "Referer": "https://www.sporttery.cn/"}
POOL_LABEL = {"had": "胜平负", "hhad": "让球胜平负"}
OPT_LABEL = {"h": "胜", "d": "平", "a": "负"}
OPT_LABEL_HHAD = {"h": "让胜", "d": "让平", "a": "让负"}
LAMBDA, W_OFFICIAL, W_INTL, W_TREND = 0.7, 0.6, 0.4, 0.10
DEV_POS = 1.139


# ======================= 数据层 =======================

@dataclass
class Option:
    pool: str
    key: str
    label: str
    sp: float
    goal_line: str = ""
    trend: int = 0
    updated: str = ""
    p_official: float = 0.0
    p_hat: float = 0.0
    ev: float = 0.0
    p_intl: float | None = None


@dataclass
class Match:
    num: str
    match_id: int
    home: str
    away: str
    league: str
    business_date: str
    kickoff: str
    sell_status: str
    betting_single: int
    is_hide: int
    options: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    @property
    def sellable(self) -> bool:
        return str(self.sell_status) == "1" and not self.is_hide


def _get(url: str, retries: int = 3, timeout: int = 25) -> dict:
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"请求失败: {url} -> {last}")


def _f(x, default=None):
    try:
        v = float(x)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def fetch_pool() -> list:
    d = _get(f"{BASE}/getMatchCalculatorV1.qry?channel=c")
    out = []
    for day in d["value"].get("matchInfoList") or []:
        for m in day.get("subMatchList") or []:
            match = Match(
                num=m.get("matchNumStr", ""), match_id=int(m.get("matchId") or 0),
                home=m.get("homeTeamAbbName") or "", away=m.get("awayTeamAbbName") or "",
                league=m.get("leagueAbbName") or "", business_date=day.get("businessDate", ""),
                kickoff=f"{m.get('matchDate', '')} {m.get('matchTime', '')}".strip(),
                sell_status=str(m.get("sellStatus")), betting_single=int(m.get("bettingSingle") or 0),
                is_hide=int(m.get("isHide") or 0))
            for pool, labels in (("had", OPT_LABEL), ("hhad", OPT_LABEL_HHAD)):
                raw = m.get(pool) or {}
                if _f(raw.get("h")) is None:
                    continue
                p = {"h": _f(raw["h"]), "d": _f(raw["d"]), "a": _f(raw["a"]),
                     "gl": str(raw.get("goalLine") or ""),
                     "trend": {k: int(_f(raw.get(k + "f"), 0) or 0) for k in ("h", "d", "a")},
                     "upd": f"{raw.get('updateDate', '')} {raw.get('updateTime', '')}".strip()}
                ov = sum(1 / p[k] for k in ("h", "d", "a"))
                for k in ("h", "d", "a"):
                    label = (f"{POOL_LABEL[pool]}·{labels[k]}" if pool == "had"
                             else f"让球{p['gl']}·{labels[k]}")
                    match.options.append(Option(
                        pool=pool, key=k, label=label, sp=p[k], goal_line=p["gl"],
                        trend=p["trend"][k], updated=p["upd"], p_official=(1 / p[k]) / ov))
            for pool in ("ttg", "hafu", "crs"):
                raw = m.get(pool)
                if isinstance(raw, dict) and raw:
                    match.extra[pool] = {k: v for k, v in raw.items()
                                         if _f(v) is not None and not str(k).endswith("f")}
            out.append(match)
    return out


def fetch_results(begin: str, end: str, chunk_days: int = 30) -> list:
    b, e = _dt.date.fromisoformat(begin), _dt.date.fromisoformat(end)
    seen = {}
    while b <= e:
        w = min(b + _dt.timedelta(days=chunk_days - 1), e)
        page = 1
        while True:
            q = urllib.parse.urlencode({"matchBeginDate": b.isoformat(), "matchEndDate": w.isoformat(),
                                        "leagueId": "", "pageSize": 100, "pageNo": page,
                                        "isFix": 0, "matchPage": 1, "pcOrWap": 1})
            v = (_get(f"{BASE}/getUniformMatchResultV1.qry?{q}").get("value") or {})
            for r in v.get("matchResult") or []:
                if r.get("matchId"):
                    seen[int(r["matchId"])] = r
            if page >= int(v.get("pages") or 1):
                break
            page += 1
            time.sleep(0.3)
        b = w + _dt.timedelta(days=1)
    return list(seen.values())


SCHEMA = """
CREATE TABLE IF NOT EXISTS results (match_id INTEGER PRIMARY KEY, num TEXT, match_date TEXT,
  league TEXT, home TEXT, away TEXT, score TEXT, win_flag TEXT, sp_h REAL, sp_d REAL, sp_a REAL,
  goal_line TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS picks (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, bdate TEXT,
  legs TEXT, sp REAL, p_hit REAL, cost REAL, note TEXT, settled INTEGER DEFAULT 0,
  hit INTEGER, payout REAL, profit REAL, settle_ts TEXT);
"""


class Store:
    def __init__(self, path: str = DB):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def save_results(self, rows: list) -> int:
        out = [(int(r["matchId"]), r.get("matchNumStr"), r.get("matchDate"),
                r.get("leagueNameAbbr"), r.get("homeTeam"), r.get("awayTeam"),
                r.get("sectionsNo999"), r.get("winFlag"), _f(r.get("h")), _f(r.get("d")),
                _f(r.get("a")), r.get("goalLine"), json.dumps(r, ensure_ascii=False))
               for r in rows if r.get("matchId")]
        self.conn.executemany("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        self.conn.commit()
        return len(out)

    def recent_results(self, days: int = 365) -> list:
        cur = self.conn.execute("SELECT match_id,num,match_date,league,home,away,score,win_flag,"
                                "goal_line FROM results ORDER BY match_date DESC")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def result_by_match(self, match_id: int):
        cur = self.conn.execute("SELECT match_id,num,match_date,home,away,score,win_flag,goal_line "
                                "FROM results WHERE match_id=?", (match_id,))
        r = cur.fetchone()
        return dict(zip([c[0] for c in cur.description], r)) if r else None

    def add_pick(self, bdate, legs, sp, p_hit, cost, note=""):
        cur = self.conn.execute(
            "INSERT INTO picks (ts,bdate,legs,sp,p_hit,cost,note) VALUES (?,?,?,?,?,?,?)",
            (_dt.datetime.now().isoformat(timespec="seconds"), bdate,
             json.dumps(legs, ensure_ascii=False), sp, p_hit, cost, note))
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
                          (int(hit), payout, profit, _dt.datetime.now().isoformat(timespec="seconds"), pid))
        self.conn.commit()


# ======================= 情报：近期战绩 / 交锋 =======================

def _parse_score(s):
    if not s or ":" not in s:
        return None
    try:
        a, b = s.split(":")
        return int(a), int(b)
    except ValueError:
        return None


def _form(team, recs, n=5, side=None) -> dict:
    """注意：rec 里的 gf/ga 是**比赛视角**（主队进球/客队进球），
    客队必须翻转，否则胜负和进失球全反。"""
    f = {"team": team, "n": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "last": []}
    for rec in recs:
        if side and rec["side"] != side:
            continue
        if f["n"] >= n:
            break
        if rec["side"] == "home":
            gf, ga = rec["gf"], rec["ga"]
        else:
            gf, ga = rec["ga"], rec["gf"]
        f["n"] += 1
        f["gf"] += gf
        f["ga"] += ga
        f["w"] += gf > ga
        f["d"] += gf == ga
        f["l"] += gf < ga
        f["last"].append({"date": rec["date"], "league": rec["league"], "home": rec["home"],
                          "away": rec["away"], "score": rec["score"], "side": rec["side"],
                          "own": f"{gf}:{ga}", "res": "胜" if gf > ga else ("平" if gf == ga else "负")})
    f["ppg"] = round((f["w"] * 3 + f["d"]) / f["n"], 2) if f["n"] else 0.0
    f["gf_avg"] = round(f["gf"] / f["n"], 1) if f["n"] else 0.0
    f["ga_avg"] = round(f["ga"] / f["n"], 1) if f["n"] else 0.0
    return f


class FormIndex:
    def __init__(self, rows: list, lookback_days: int = 365):
        cutoff = _dt.date.today() - _dt.timedelta(days=lookback_days)
        self.by_team = defaultdict(list)
        for r in rows:
            sc = _parse_score(r.get("score") or "")
            if not sc:
                continue
            try:
                md = _dt.date.fromisoformat(r["match_date"])
            except (KeyError, ValueError):
                continue
            if md < cutoff:
                continue
            rec = {"date": r["match_date"], "league": r.get("league"), "home": r.get("home"),
                   "away": r.get("away"), "score": r.get("score"), "gf": sc[0], "ga": sc[1]}
            for name in {r.get("home"), r.get("away")}:
                if name:
                    self.by_team[name].append({**rec, "side": "home" if name == r.get("home") else "away"})
        for k in self.by_team:
            self.by_team[k].sort(key=lambda x: x["date"], reverse=True)

    def form(self, team, n=5, side=None) -> dict:
        return _form(team, self.by_team.get(team, []), n, side)

    def h2h(self, home, away, n=6) -> dict:
        out = {"n": 0, "home_wins": 0, "draws": 0, "away_wins": 0, "matches": []}
        for rec in self.by_team.get(home, []):
            if {rec["home"], rec["away"]} != {home, away}:
                continue
            if out["n"] >= n:
                break
            out["n"] += 1
            if rec["gf"] > rec["ga"]:
                out["home_wins" if rec["side"] == "home" else "away_wins"] += 1
            elif rec["gf"] == rec["ga"]:
                out["draws"] += 1
            else:
                out["away_wins" if rec["side"] == "home" else "home_wins"] += 1
            out["matches"].append({"date": rec["date"], "home": rec["home"], "away": rec["away"],
                                   "score": rec["score"]})
        return out


# ======================= 国际赔率锚 =======================

LEAGUES = {"uefa.europa": "欧罗巴", "uefa.europa.conf": "欧协联", "eng.1": "英超", "eng.3": "英甲",
           "esp.1": "西甲", "ita.1": "意甲", "ger.1": "德甲", "ger.2": "德乙", "fra.1": "法甲",
           "aus.1": "澳超"}
ALIAS = {"马赛": "marseille", "塞尔塔": "celta", "比亚韦": "jagiellonia", "水晶宫": "crystal palace",
         "安德莱": "anderlecht", "霍芬海姆": "hoffenheim", "阿尔克马": "az alkmaar",
         "格风暴": "sturm graz", "弗赖堡": "freiburg", "帕纳辛纳": "panathinaikos",
         "AC米兰": "ac milan", "桑德兰": "sunderland", "里昂": "lyon",
         "圣吉联合": "union st.-gilloise", "勒沃库森": "leverkusen", "贝西克塔": "besiktas",
         "伯恩茅斯": "bournemouth", "比尔森": "plzen", "圣图尔登": "sint-truidense",
         "阿贾克斯": "ajax", "汉堡": "hamburg", "沙尔克04": "schalke", "乌迪内斯": "udinese",
         "弗洛西诺": "frosinone", "欧塞尔": "auxerre", "图卢兹": "toulouse", "埃尔切": "elche",
         "塞维利亚": "sevilla", "阿德莱德": "adelaide", "珀斯": "perth",
         "墨尔本城": "melbourne city", "马格德堡": "magdeburg", "纽伦堡": "nurnberg",
         "博尔顿": "bolton", "雷克斯": "wrexham", "麦克阿瑟": "macarthur"}


def _amer(a):
    try:
        v = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    return None if v == 0 else (1 + v / 100 if v > 0 else 1 + 100 / abs(v))


def shin_devig(pi: list):
    s = sum(pi)
    if s <= 1.0001:
        return [p / s for p in pi], 0.0, "proportional"

    def total(z):
        return sum((math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in pi)

    lo, hi = 0.0, 0.95
    if total(lo) < 1 or total(hi) > 1:
        return [p / s for p in pi], 0.0, "proportional"
    for _ in range(60):
        mid = (lo + hi) / 2
        if total(mid) > 1:
            lo = mid
        else:
            hi = mid
    z = (lo + hi) / 2
    out = [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in pi]
    t = sum(out)
    return [p / t for p in out], z, "shin"


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum() or ch in " .-").strip()


def _match_team(cn: str, cands: list):
    key = ALIAS.get(cn)
    if key:
        for c in cands:
            if key in _norm(c):
                return c
    n = _norm(cn)
    return next((c for c in cands if n and n in _norm(c)), None)


def fetch_intl_odds(dates: list) -> list:
    out = []
    for lg in LEAGUES:
        for d in dates:
            try:
                req = urllib.request.Request(
                    f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={d}",
                    headers={"User-Agent": UA})
                with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=25) as r:
                    data = json.loads(r.read().decode("utf-8"))
            except Exception:  # noqa: BLE001
                continue
            for ev in data.get("events") or []:
                comp = (ev.get("competitions") or [{}])[0]
                ol = [x for x in (comp.get("odds") or []) if isinstance(x, dict)]
                if not ol:
                    continue
                o, ml = ol[0], (ol[0].get("moneyline") or {})

                def pick(side):
                    blk = ml.get(side) or {}
                    for k in ("close", "open"):
                        if blk.get(k, {}).get("odds") is not None:
                            return _amer(blk[k]["odds"])
                    return None

                dec = {"h": pick("home"), "a": pick("away"),
                       "d": _amer((o.get("drawOdds") or {}).get("moneyLine"))}
                if not all(dec.values()):
                    continue
                pi = [1 / dec[k] for k in ("h", "d", "a")]
                p, z, method = shin_devig(pi)
                ps = o.get("pointSpread") or {}
                hb = ps.get("home") or {}
                out.append({"home": comp["competitors"][0]["team"]["displayName"],
                            "away": comp["competitors"][1]["team"]["displayName"],
                            "provider": (o.get("provider") or {}).get("name", ""),
                            "dec": dec, "p": dict(zip(("h", "d", "a"), p)),
                            "overround": sum(pi), "method": method, "z": z,
                            "spread": str((hb.get("close") or hb.get("open") or {}).get("line") or ""),
                            "total": str(o.get("overUnder") or "")})
    return out


def attach(matches, intl: list) -> dict:
    names = list({x["home"] for x in intl} | {x["away"] for x in intl})
    out = {}
    for m in matches:
        eh, ea = _match_team(m.home, names), _match_team(m.away, names)
        if eh and ea:
            for x in intl:
                if x["home"] == eh and x["away"] == ea:
                    out[m.num] = x
                    break
    return out


# ======================= 概率模型 =======================

def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def apply_model(match, p_intl: dict | None = None) -> None:
    for pool in ("had", "hhad"):
        opts = [o for o in match.options if o.pool == pool]
        if not opts:
            continue
        fused = {}
        for o in opts:
            if p_intl and pool == "had" and o.key in p_intl:
                fused[o.key] = sigmoid(W_OFFICIAL * logit(o.p_official) + W_INTL * logit(p_intl[o.key]))
            else:
                fused[o.key] = o.p_official
        tot = sum(fused.values()) or 1.0
        base = {k: v / tot for k, v in fused.items()}
        for o in opts:
            b = logit(base[o.key]) - (W_TREND * o.trend if o.trend else 0)
            o.p_hat = sigmoid(LAMBDA * b + (1 - LAMBDA) * logit(base[o.key]))
            o.p_intl = p_intl.get(o.key) if (p_intl and pool == "had") else None
        t2 = sum(o.p_hat for o in opts) or 1.0
        for o in opts:
            o.p_hat /= t2
            o.ev = o.p_hat * o.sp - 1


# ======================= 人话情报 =======================

def _fmt(f: dict) -> str:
    if not f["n"]:
        return "无竞彩战绩"
    return f"近{f['n']}场 {f['w']}胜{f['d']}平{f['l']}负（场均{f['ppg']}分，进{f['gf']}失{f['ga']}）"


def _recent(f: dict, k=3) -> str:
    return " / ".join(f"{r['date'][5:]} {r['home']}{r['score']}{r['away']}（{r['res']}）"
                      for r in f["last"][:k]) or "-"


def narrate(m, hf, af, hh, aa, io) -> dict:
    had = [o for o in m.options if o.pool == "had"]
    story, signals = [], []

    for name, f in ((m.home, hf), (m.away, af)):
        if not f["n"]:
            story.append(f"{name}在竞彩没有历史战绩，状态无从判断")
            signals.append({"tag": "数据缺失", "text": f"{name}无竞彩记录", "lv": "warn"})
            continue
        story.append(f"{name}{_fmt(f)}；近3场：{_recent(f)}")
        if f["n"] <= 2:
            signals.append({"tag": "样本太少", "text": f"{name}只有{f['n']}场记录，结论不可靠", "lv": "warn"})
        if f["ga_avg"] >= 2.4:
            signals.append({"tag": "防线漏", "text": f"{name}场均丢{f['ga_avg']}球", "lv": "warn"})
        if f["gf_avg"] >= 2.4:
            signals.append({"tag": "进攻凶", "text": f"{name}场均进{f['gf_avg']}球", "lv": "info"})

    if hh["n"] and aa["n"]:
        story.append(f"主客场：{m.home}主场{_fmt(hh)}；{m.away}客场{_fmt(aa)}")
        gap = hh["ppg"] - aa["ppg"]
        if abs(gap) >= 1.2:
            who, where = (m.home, "主场") if gap > 0 else (m.away, "客场")
            signals.append({"tag": "主客场反差", "lv": "hot",
                            "text": f"{who}{where}明显更强（差{abs(gap):.1f}分/场）"})
    elif hh["n"] or aa["n"]:
        story.append("主客场数据不全，只有单边记录")

    if had and hf["n"]:
        ph = next((o.p_official for o in had if o.key == "h"), 0)
        if ph >= 0.60 and hf["ppg"] <= 1.2:
            signals.append({"tag": "数据打架", "lv": "hot",
                            "text": f"{m.home}场均只有{hf['ppg']}分，却被当成{ph:.0%}的大热门"})
        if ph <= 0.38 and hf["ppg"] >= 2.2:
            signals.append({"tag": "数据打架", "lv": "hot",
                            "text": f"{m.home}场均{hf['ppg']}分，官方却只给{ph:.0%}胜率"})

    if io and had:
        devs = [(o.p_intl / o.p_official) for o in had if o.p_intl]
        if devs:
            mx = max(devs)
            if mx >= DEV_POS:
                o = max((o for o in had if o.p_intl), key=lambda x: x.p_intl / x.p_official)
                signals.append({"tag": "可能错价", "lv": "star",
                                "text": f"国际盘认为「{o.label.split('·')[-1]}」被定低了"
                                        f"（偏离{mx:.2f}，SP {o.sp}）"})
            if min(devs) <= 0.93:
                o = min((o for o in had if o.p_intl), key=lambda x: x.p_intl / x.p_official)
                signals.append({"tag": "定价偏高", "lv": "bad",
                                "text": f"「{o.label.split('·')[-1]}」SP {o.sp} 相对国际盘偏低，别碰"})

    up = [o.label.split("·")[-1] for o in m.options if o.trend > 0]
    down = [o.label.split("·")[-1] for o in m.options if o.trend < 0]
    if up or down:
        parts = []
        if up:
            parts.append("上调 " + "/".join(up))
        if down:
            parts.append("下调 " + "/".join(down))
        story.append("官方SP变动：" + "；".join(parts) + "（上调=资金没堆这边）")

    if not had:
        signals.append({"tag": "胜平负未开盘", "lv": "warn", "text": "本场只有让球盘可串"})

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


def match_json(m, fi, io) -> dict:
    hf, af = fi.form(m.home), fi.form(m.away)
    hh, aa = fi.form(m.home, side="home"), fi.form(m.away, side="away")
    n = narrate(m, hf, af, hh, aa, io)
    h2 = fi.h2h(m.home, m.away)

    def opt(o):
        dev = (o.p_intl / o.p_official) if o.p_intl else None
        return {"pool": o.pool, "key": o.key, "label": o.label, "sp": o.sp,
                "p_official": round(o.p_official, 4), "p_hat": round(o.p_hat, 4),
                "ev": round(o.ev, 4), "p_intl": round(o.p_intl, 4) if o.p_intl else None,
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
            "home_form": hf, "away_form": af, "home_home": hh, "away_away": aa, "h2h": h2,
            "had": [opt(o) for o in m.options if o.pool == "had"],
            "hhad": [opt(o) for o in m.options if o.pool == "hhad"],
            "extra": extra,
            "intl": ({"provider": io["provider"], "dec": io["dec"],
                      "p": {k: round(v, 4) for k, v in io["p"].items()},
                      "overround": round(io["overround"], 3), "spread": io["spread"],
                      "total": io["total"]} if io else None)}


def build_today() -> dict:
    store = Store()
    ms = fetch_pool()
    end = _dt.date.today()
    # 赛果库为空或很小时做一次全量回填（180 天），之后只增量补最近 10 天
    cnt = store.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    days = 180 if cnt < 300 else 10
    rows = fetch_results((end - _dt.timedelta(days=days)).isoformat(), end.isoformat())
    store.save_results(rows)
    fi = FormIndex(store.recent_results())
    ds = set()
    for m in ms:
        try:
            d = _dt.date.fromisoformat(m.kickoff[:10])
        except ValueError:
            continue
        for off in (-1, 0, 1):
            ds.add((d + _dt.timedelta(days=off)).strftime("%Y%m%d"))
    intl = fetch_intl_odds(sorted(ds))
    am = attach(ms, intl)
    out = []
    for m in ms:
        io = am.get(m.num)
        apply_model(m, io["p"] if io else None)
        out.append(match_json(m, fi, io))
    stars = sum(1 for x in out for o in x["had"] if o["dev"] and o["dev"] >= DEV_POS)
    return {"business_date": out[0]["business_date"] if out else "",
            "generated": _dt.datetime.now().isoformat(timespec="seconds"),
            "count": len(out), "intl_matched": len(am), "star_count": stars, "matches": out}


# ======================= 缓存 / 构建 =======================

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


# ======================= 校对 =======================

def settle_one(store: Store, pick: dict) -> dict:
    detail, all_hit, pending = [], True, False
    for l in pick["legs"]:
        r = store.result_by_match(l["match_id"])
        if not r or not r.get("score"):
            pending = True
            detail.append({**l, "status": "未开奖"})
            continue
        sc = _parse_score(r["score"])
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


# ======================= HTTP =======================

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
                sell = {m.match_id: m.sellable for m in fetch_pool()}
            except Exception:  # noqa: BLE001
                sell = {}
            blocked = [l["num"] for l in legs if not sell.get(l["match_id"], True)]
            if blocked:
                return self._send({"ok": False,
                                   "error": f"这些场次还没开售，不能记录：{'、'.join(blocked)}"}, 400)
            sp = math.prod(float(l["sp"]) for l in legs)
            p = math.prod(float(l["p_hat"]) for l in legs)
            cost = 2 * int(body.get("notes") or 1)
            pid = store.add_pick(body.get("bdate") or "", legs, sp, p, cost, body.get("note") or "")
            return self._send({"ok": True, "id": pid, "sp": sp, "p_hit": p, "cost": cost})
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
    print(f"http://127.0.0.1:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()


if __name__ == "__main__":
    main()
