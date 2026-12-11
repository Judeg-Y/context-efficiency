"""竞彩足球核心库：官方数据 + 国际赔率锚 + 情报 + 概率模型（stdlib only）"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import sqlite3
import ssl
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
BASE = "https://webapi.sporttery.cn/gateway/uniform/football"
HEADERS = {"User-Agent": UA, "Referer": "https://www.sporttery.cn/"}
POOL_LABEL = {"had": "胜平负", "hhad": "让球胜平负"}
OPT_LABEL = {"h": "胜", "d": "平", "a": "负"}
OPT_LABEL_HHAD = {"h": "让胜", "d": "让平", "a": "让负"}
DELTA_CAP, LAMBDA, W_OFFICIAL, W_INTL = 0.35, 0.7, 0.6, 0.4
WEIGHTS = {"form": 0.0, "h2h": 0.0, "lineup": 0.15, "trend": 0.10}
DEV_POS = 1.139   # 偏离 ≥ 此值才可能单腿正EV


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
    intel: dict = field(default_factory=dict)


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
    overround: dict = field(default_factory=dict)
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
                match.overround[pool] = ov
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
CREATE TABLE IF NOT EXISTS odds_snapshot (ts TEXT, business_date TEXT, num TEXT, match_id INTEGER,
  kickoff TEXT, home TEXT, away TEXT, league TEXT, sell_status TEXT, pool TEXT, opt_key TEXT,
  label TEXT, sp REAL, goal_line TEXT, trend INTEGER, p_official REAL, updated TEXT);
CREATE TABLE IF NOT EXISTS results (match_id INTEGER PRIMARY KEY, num TEXT, match_date TEXT,
  league TEXT, home TEXT, away TEXT, score TEXT, win_flag TEXT, sp_h REAL, sp_d REAL, sp_a REAL,
  goal_line TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS picks (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, bdate TEXT,
  legs TEXT, sp REAL, p_hit REAL, cost REAL, note TEXT, settled INTEGER DEFAULT 0,
  hit INTEGER, payout REAL, profit REAL, settle_ts TEXT);
"""


class Store:
    def __init__(self, path: str = "data/jc.sqlite"):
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

    def recent_results(self, days: int = 120) -> list:
        cur = self.conn.execute("SELECT match_id,num,match_date,league,home,away,score,win_flag,"
                                "sp_h,sp_d,sp_a,goal_line FROM results ORDER BY match_date DESC")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def result_by_match(self, match_id: int):
        cur = self.conn.execute("SELECT match_id,num,match_date,home,away,score,win_flag,goal_line "
                                "FROM results WHERE match_id=?", (match_id,))
        r = cur.fetchone()
        return dict(zip([c[0] for c in cur.description], r)) if r else None

    # ---- picks ----
    def add_pick(self, bdate, legs, sp, p_hit, cost, note=""):
        cur = self.conn.execute(
            "INSERT INTO picks (ts,bdate,legs,sp,p_hit,cost,note) VALUES (?,?,?,?,?,?,?)",
            (_dt.datetime.now().isoformat(timespec="seconds"), bdate,
             json.dumps(legs, ensure_ascii=False), sp, p_hit, cost, note))
        self.conn.commit()
        return cur.lastrowid

    def picks(self, settled=None):
        sql = "SELECT * FROM picks"
        args = ()
        if settled is not None:
            sql += " WHERE settled=?"
            args = (int(settled),)
        sql += " ORDER BY id DESC"
        cur = self.conn.execute(sql, args)
        cols = [c[0] for c in cur.description]
        out = []
        for r in cur.fetchall():
            d = dict(zip(cols, r))
            d["legs"] = json.loads(d["legs"] or "[]")
            out.append(d)
        return out

    def settle_pick(self, pid, hit, payout, profit):
        self.conn.execute("UPDATE picks SET settled=1, hit=?, payout=?, profit=?, settle_ts=? WHERE id=?",
                          (int(hit), payout, profit, _dt.datetime.now().isoformat(timespec="seconds"), pid))
        self.conn.commit()


# ---------------- 情报 ----------------

def _parse_score(s):
    if not s or ":" not in s:
        return None
    try:
        a, b = s.split(":")
        return int(a), int(b)
    except ValueError:
        return None


def _form(team, recs, n=5, side=None) -> dict:
    f = {"team": team, "n": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "last": []}
    for rec in recs:
        if side and rec["side"] != side:
            continue
        if f["n"] >= n:
            break
        f["n"] += 1
        f["gf"] += rec["gf"]
        f["ga"] += rec["ga"]
        f["w"] += rec["gf"] > rec["ga"]
        f["d"] += rec["gf"] == rec["ga"]
        f["l"] += rec["gf"] < rec["ga"]
        f["last"].append({k: rec[k] for k in ("date", "num", "league", "home", "away", "gf", "ga", "side")})
    f["ppg"] = round((f["w"] * 3 + f["d"]) / f["n"], 2) if f["n"] else 0.0
    f["gd"] = round((f["gf"] - f["ga"]) / f["n"], 2) if f["n"] else 0.0
    return f


class FormIndex:
    def __init__(self, rows: list, lookback_days: int = 120):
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
            rec = {"date": r["match_date"], "num": r.get("num"), "league": r.get("league"),
                   "home": r.get("home"), "away": r.get("away"), "gf": sc[0], "ga": sc[1]}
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
            out["matches"].append({k: rec[k] for k in ("date", "num", "league", "home", "away", "gf", "ga")})
        return out


def build_intel(match, fi: FormIndex, n_form: int = 5) -> dict:
    hf, af = fi.form(match.home, n_form), fi.form(match.away, n_form)
    intel = {"home_form": hf, "away_form": af,
             "home_form_home": fi.form(match.home, n_form, "home"),
             "away_form_away": fi.form(match.away, n_form, "away"),
             "h2h": fi.h2h(match.home, match.away), "missing": [],
             "lineup": {"status": "missing", "home_out": [], "away_out": [], "evidence": []}}
    for k, v in (("home_form", hf), ("away_form", af)):
        if not v["n"]:
            intel["missing"].append(k)
    if not intel["h2h"]["n"]:
        intel["missing"].append("h2h")
    intel["missing"].append("lineup")
    intel["evidence"] = []
    return intel


# ---------------- 国际赔率锚 ----------------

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
         "弗洛西诺": "frosinone", "欧塞尔": "auxerre", "图卢兹": "toulouse",
         "埃尔切": "elche", "塞维利亚": "sevilla", "阿德莱德": "adelaide", "珀斯": "perth",
         "墨尔本城": "melbourne city", "马格德堡": "magdeburg", "纽伦堡": "nurnberg",
         "博尔顿": "bolton", "雷克斯": "wrexham"}


@dataclass
class IntlOdds:
    home: str
    away: str
    league: str
    provider: str = ""
    dec: dict = field(default_factory=dict)
    p: dict = field(default_factory=dict)
    overround: float = 0.0
    spread_line: str = ""
    total_line: str = ""
    method: str = "shin"
    note: str = ""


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


def match_team(cn: str, cands: list):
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
                out.append(IntlOdds(
                    home=comp["competitors"][0]["team"]["displayName"],
                    away=comp["competitors"][1]["team"]["displayName"],
                    league=LEAGUES[lg], provider=(o.get("provider") or {}).get("name", ""),
                    dec=dec, p=dict(zip(("h", "d", "a"), p)), overround=sum(pi),
                    spread_line=str((hb.get("close") or hb.get("open") or {}).get("line") or ""),
                    total_line=str(o.get("overUnder") or ""), method=method, note=f"z={z:.4f}"))
    return out


def attach(matches, intl: list) -> dict:
    names = list({x.home for x in intl} | {x.away for x in intl})
    out = {}
    for m in matches:
        eh, ea = match_team(m.home, names), match_team(m.away, names)
        if eh and ea:
            for x in intl:
                if x.home == eh and x.away == ea:
                    out[m.num] = x
                    break
    return out


# ---------------- 概率模型 ----------------

def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def apply_model(match, intel: dict, p_intl: dict | None = None) -> None:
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
            d = 0.0
            if o.trend and WEIGHTS["trend"]:
                d -= WEIGHTS["trend"] * o.trend
            b = logit(base[o.key])
            o.p_hat = sigmoid(LAMBDA * (b + d) + (1 - LAMBDA) * b)
            o.intel = {"delta": round(d, 4), "p_base": round(base[o.key], 4),
                       "p_intl": round(p_intl[o.key], 4) if (p_intl and pool == "had"
                                                             and o.key in p_intl) else None}
        t2 = sum(o.p_hat for o in opts) or 1.0
        for o in opts:
            o.p_hat /= t2
            o.ev = o.p_hat * o.sp - 1
