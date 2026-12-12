"""数据源 + 多源多方法去水 + 多维情报（多线并行，stdlib only）"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import ssl
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
BASE = "https://webapi.sporttery.cn/gateway/uniform/football"
AF = "https://v3.football.api-sports.io"
HEADERS = {"User-Agent": UA, "Referer": "https://www.sporttery.cn/"}
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "data", "af")

OPT_LABEL = {"h": "胜", "d": "平", "a": "负"}
OPT_LABEL_HHAD = {"h": "让胜", "d": "让平", "a": "让负"}
POOL_LABEL = {"had": "胜平负", "hhad": "让球胜平负"}


def _key() -> str:
    k = os.environ.get("APIFOOTBALL_KEY")
    if k:
        return k
    try:
        for line in open(os.path.join(HERE, ".env"), encoding="utf-8"):
            if line.startswith("APIFOOTBALL_KEY="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


AF_KEY = _key()
AF_STATE = {"used": 0, "limit": 100, "cache_hits": 0}


def _get(url, headers=None, retries=2, timeout=20):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers or HEADERS)
            with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries - 1:
                time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"{url} -> {last}")


def _f(x, default=None):
    try:
        v = float(x)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


# ======================= API-Football（带磁盘缓存，省额度） =======================

def af(path: str, ttl: int = 21600, force: bool = False):
    if not AF_KEY:
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    fn = os.path.join(CACHE_DIR, re.sub(r"[^A-Za-z0-9]+", "_", path)[:150] + ".json")
    if not force and os.path.exists(fn) and time.time() - os.path.getmtime(fn) < ttl:
        AF_STATE["cache_hits"] += 1
        return json.load(open(fn, encoding="utf-8"))
    try:
        d = _get(AF + path, headers={"x-apisports-key": AF_KEY}, retries=1, timeout=30)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(d, dict) and "response" in d:
        rq = d.get("response") or {}
        if isinstance(rq, dict):
            AF_STATE["used"] = rq.get("current", AF_STATE["used"])
            AF_STATE["limit"] = rq.get("limit_day", AF_STATE["limit"])
        json.dump(d["response"], open(fn, "w", encoding="utf-8"), ensure_ascii=False)
        return d["response"]
    return None


def af_quota() -> dict:
    r = af("/status", ttl=120)
    if isinstance(r, dict) and r.get("requests"):
        AF_STATE["used"] = r["requests"].get("current", 0)
        AF_STATE["limit"] = r["requests"].get("limit_day", 100)
    return {"used": AF_STATE["used"], "limit": AF_STATE["limit"],
            "cache_hits": AF_STATE["cache_hits"], "key": bool(AF_KEY)}


# ======================= 体彩官方 =======================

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
    is_hide: int
    options: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    @property
    def sellable(self) -> bool:
        return str(self.sell_status) == "1" and not self.is_hide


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
                sell_status=str(m.get("sellStatus")), is_hide=int(m.get("isHide") or 0))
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
                    match.options.append(Option(
                        pool=pool, key=k,
                        label=(f"{POOL_LABEL[pool]}·{labels[k]}" if pool == "had"
                               else f"让球{p['gl']}·{labels[k]}"),
                        sp=p[k], goal_line=p["gl"], trend=p["trend"][k],
                        updated=p["upd"], p_official=(1 / p[k]) / ov))
            for pool in ("ttg", "hafu", "crs"):
                raw = m.get(pool)
                if isinstance(raw, dict) and raw:
                    match.extra[pool] = {k: _f(v) for k, v in raw.items()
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
            time.sleep(0.25)
        b = w + _dt.timedelta(days=1)
    return list(seen.values())


# ======================= 队名映射 =======================

ALIAS = {
    "马赛": "marseille", "塞尔塔": "celta", "比亚韦": "jagiellonia", "水晶宫": "crystal palace",
    "安德莱": "anderlecht", "霍芬海姆": "hoffenheim", "阿尔克马": "az alkmaar",
    "格风暴": "sturm graz", "弗赖堡": "freiburg", "帕纳辛纳": "panathinaikos",
    "AC米兰": "ac milan", "桑德兰": "sunderland", "里昂": "lyon", "圣吉联合": "union st",
    "勒沃库森": "leverkusen", "贝西克塔": "besiktas", "伯恩茅斯": "bournemouth",
    "比尔森": "plzen", "圣图尔登": "sint-truidense", "阿贾克斯": "ajax", "汉堡": "hamburg",
    "沙尔克04": "schalke", "乌迪内斯": "udinese", "弗洛西诺": "frosinone", "欧塞尔": "auxerre",
    "图卢兹": "toulouse", "埃尔切": "elche", "塞维利亚": "sevilla", "阿德莱德": "adelaide",
    "珀斯": "perth", "墨尔本城": "melbourne city", "马格德堡": "magdeburg",
    "纽伦堡": "nurnberg", "博尔顿": "bolton", "雷克斯": "wrexham", "麦克阿瑟": "macarthur",
    "马竞": "atletico madrid", "巴伦西亚": "valencia", "多特蒙德": "dortmund",
    "奥格斯堡": "augsburg", "曼城": "manchester city", "切尔西": "chelsea",
    "巴黎圣曼": "paris saint", "巴黎FC": "paris fc", "科莫": "como", "博洛尼亚": "bologna",
    "海伦芬": "heerenveen", "前进之鹰": "go ahead eagles", "门兴": "monchengladbach",
    "法兰克福": "frankfurt", "利物浦": "liverpool", "利兹联": "leeds", "曼联": "manchester united",
    "考文垂": "coventry", "莱红牛": "leipzig", "美因茨": "mainz", "热那亚": "genoa",
    "都灵": "torino", "国际米兰": "internazionale", "不来梅": "werder", "莫尔德": "molde",
    "维京": "viking", "清水鼓动": "shimizu", "神户胜利": "kobe", "大阪钢巴": "gamba osaka",
    "东京绿茵": "tokyo verdy", "磐田喜悦": "iwata", "新潟天鹅": "niigata",
    "吉维森特": "gil vicente", "里斯本": "sporting", "卡萨皮亚": "casa pia",
    "葡国民": "nacional", "帕尔马": "parma", "佛罗伦萨": "fiorentina", "格罗宁根": "groningen",
    "费耶诺德": "feyenoord", "斯图加特": "stuttgart", "科隆": "cologne", "狼堡": "wolfsburg",
    "伯恩利": "burnley", "谢菲联": "sheffield", "诺维奇": "norwich", "沃特福德": "watford",
    "西布罗姆": "west bromwich", "布莱克本": "blackburn", "米堡": "middlesbrough",
    "女王巡游": "queens park", "斯旺西": "swansea", "加的夫": "cardiff", "米尔沃尔": "millwall",
    "朴茨茅斯": "portsmouth", "查尔顿": "charlton", "雷丁": "reading", "维冈": "wigan",
    "牛津联": "oxford", "彼得堡": "peterborough", "林肯城": "lincoln", "唐卡斯特": "doncaster",
    "特兰米尔": "tranmere", "布拉德福": "bradford", "卡莱尔": "carlisle", "纽波特": "newport",
    "斯文登": "swindon", "克鲁": "crewe", "温布尔登": "wimbledon", "莱顿东方": "leyton",
    "哈德斯": "huddersfield", "卢顿": "luton", "德比郡": "derby", "赫尔城": "hull",
    "普利茅斯": "plymouth", "布里斯托": "bristol", "巴恩斯利": "barnsley",
    "皇家社会": "real sociedad", "毕尔巴鄂": "athletic club", "贝蒂斯": "betis",
    "比利亚雷": "villarreal", "赫罗纳": "girona", "奥萨苏纳": "osasuna", "赫塔费": "getafe",
    "莱万特": "levante", "埃瓦尔": "eibar", "希洪": "sporting gijon", "拉科": "deportivo",
    "桑坦德": "racing santander", "阿尔梅里": "almeria", "格拉纳达": "granada",
    "卡迪斯": "cadiz", "萨拉戈萨": "zaragoza", "特内里费": "tenerife", "马拉加": "malaga",
    "意甲": "", "维罗纳": "verona", "莱切": "lecce", "卡利亚里": "cagliari", "恩波利": "empoli",
    "萨索洛": "sassuolo", "乌迪内斯": "udinese", "拉齐奥": "lazio", "罗马": "roma",
    "那不勒斯": "napoli", "尤文": "juventus", "亚特兰大": "atalanta", "布雷西亚": "brescia",
    "桑普": "sampdoria", "斯佩齐亚": "spezia", "威尼斯": "venezia", "摩德纳": "modena",
    "比萨": "pisa", "克雷莫纳": "cremonese", "斯库多": "scunthorpe",
}


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum() or ch == " ").strip()


def _match_team(cn: str, cands: list):
    key = ALIAS.get(cn)
    if key:
        for c in cands:
            if key in _norm(c):
                return c
    n = _norm(cn)
    return next((c for c in cands if n and n in _norm(c)), None)


# ======================= 战绩 / 交锋 / 赛程 =======================

def _parse_score(s):
    if not s or ":" not in str(s):
        return None
    try:
        a, b = str(s).split(":")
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
        gf, ga = (rec["gf"], rec["ga"]) if rec["side"] == "home" else (rec["ga"], rec["gf"])
        f["n"] += 1
        f["gf"] += gf
        f["ga"] += ga
        f["w"] += gf > ga
        f["d"] += gf == ga
        f["l"] += gf < ga
        f["last"].append({"date": rec["date"], "league": rec.get("league"), "home": rec["home"],
                          "away": rec["away"], "score": rec["score"], "side": rec["side"],
                          "own": f"{gf}:{ga}", "res": "胜" if gf > ga else ("平" if gf == ga else "负")})
    f["ppg"] = round((f["w"] * 3 + f["d"]) / f["n"], 2) if f["n"] else 0.0
    f["gf_avg"] = round(f["gf"] / f["n"], 1) if f["n"] else 0.0
    f["ga_avg"] = round(f["ga"] / f["n"], 1) if f["n"] else 0.0
    f["btts"] = round(sum(1 for r in f["last"] if r["own"].split(":")[0] != "0"
                          and r["own"].split(":")[1] != "0") / f["n"], 2) if f["n"] else 0.0
    return f


class FormIndex:
    def __init__(self, rows: list, lookback_days: int = 365):
        cutoff = _dt.date.today() - _dt.timedelta(days=lookback_days)
        self.by_team = defaultdict(list)
        for r in rows:
            sc = _parse_score(r.get("score"))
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

    def h2h(self, home, away, n=8) -> dict:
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

    def schedule(self, team, ref_date: str) -> dict:
        try:
            ref = _dt.date.fromisoformat(ref_date)
        except (TypeError, ValueError):
            return {"rest_days": None, "n14": 0, "away_streak": 0}
        past = [r for r in self.by_team.get(team, []) if _dt.date.fromisoformat(r["date"]) < ref]
        rest = (ref - _dt.date.fromisoformat(past[0]["date"])).days if past else None
        n14 = sum(1 for r in past if (ref - _dt.date.fromisoformat(r["date"])).days <= 14)
        streak = 0
        for r in past:
            if r["side"] == "away":
                streak += 1
            else:
                break
        return {"rest_days": rest, "n14": n14, "away_streak": streak}


# ======================= 地理 / 天气 =======================

_GEO = {}


def geocode(city: str, cc: str | None = None):
    if not city:
        return None
    key = f"{city}|{cc or ''}"
    if key in _GEO:
        return _GEO[key]
    try:
        d = _get(f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}"
                 f"&count=5&language=en", headers={"User-Agent": UA}, retries=1, timeout=12)
        res = d.get("results") or []
        pool = [r for r in res if (not cc or r.get("country_code") == cc)] or (res if not cc else [])
        pick = max(pool, key=lambda r: r.get("population") or 0) if pool else None
        v = (round(pick["latitude"], 3), round(pick["longitude"], 3)) if pick else None
    except Exception:  # noqa: BLE001
        v = None
    _GEO[key] = v
    return v


CITY_FIX = {"清水鼓动": "Shizuoka", "神户胜利": "Kobe", "大阪钢巴": "Osaka",
            "东京绿茵": "Tokyo", "磐田喜悦": "Iwata", "新潟天鹅": "Niigata"}


def city_of_team(name: str, cc: str | None = None):
    if not name:
        return None
    cands = [name]
    base = " ".join(re.sub(r"\b(FC|SC|AC|CF|CD|UD|SD|SL|AJ|AS|SSC|United|City|Glory|Wanderers|"
                           r"Rovers|Jets|Eagles|Albion|S-Pulse)\b", " ", name, flags=re.I).split())
    if base and base != name:
        cands.append(base)
    toks = base.split()
    if len(toks) > 1:
        cands += [toks[0], toks[-1]]
    for c in cands:
        g = geocode(c, cc)
        if g:
            return {"city": c, "coords": g}
    return None


def haversine(a, b) -> float:
    if not a or not b:
        return 0.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def weather(lat, lon, date: str, hour: int):
    if lat is None or lon is None or not date:
        return None
    try:
        d = _get(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                 f"&hourly=temperature_2m,precipitation,wind_speed_10m&forecast_days=3&timezone=UTC",
                 headers={"User-Agent": UA}, retries=1, timeout=12)
        h = d["hourly"]
        key = f"{date}T{hour:02d}:00"
        if key in h["time"]:
            i = h["time"].index(key)
            return {"temp": h["temperature_2m"][i], "rain": h["precipitation"][i],
                    "wind": h["wind_speed_10m"][i], "time": key}
    except Exception:  # noqa: BLE001
        return None
    return None


# ======================= 去水（四方法 × 多公司加权） =======================

def devig_proportional(pi):
    s = sum(pi)
    return [p / s for p in pi]


def devig_shin(pi):
    s = sum(pi)
    if s <= 1.0001:
        return [p / s for p in pi]

    def total(z):
        return sum((math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in pi)

    lo, hi = 0.0, 0.95
    if total(lo) < 1 or total(hi) > 1:
        return [p / s for p in pi]
    for _ in range(50):
        mid = (lo + hi) / 2
        if total(mid) > 1:
            lo = mid
        else:
            hi = mid
    z = (lo + hi) / 2
    out = [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in pi]
    t = sum(out)
    return [p / t for p in out]


def devig_power(pi):
    s = sum(pi)
    if s <= 1.0001:
        return [p / s for p in pi]
    lo, hi = 0.5, 2.0
    for _ in range(50):
        k = (lo + hi) / 2
        if sum(p ** k for p in pi) > 1:
            lo = k
        else:
            hi = k
    k = (lo + hi) / 2
    out = [p ** k for p in pi]
    t = sum(out)
    return [p / t for p in out]


def devig_margin(pi):
    s = sum(pi)
    m = s - 1
    if m <= 0:
        return [p / s for p in pi]
    w = [p * (1 - p) for p in pi]
    t = sum(w) or 1
    out = [pi[i] - m * w[i] / t for i in range(3)]
    tt = sum(out)
    return [p / tt for p in out]


DEVIG = {"等比例": devig_proportional, "Shinn": devig_shin,
         "Power": devig_power, "边际加权": devig_margin}
# 权重按定价锐度（抽水越低越准）
BOOK_W = {"Pinnacle": 3.0, "Betfair": 2.5, "Marathonbet": 1.6, "Bet365": 1.5, "1xBet": 1.0,
          "SBO": 1.0, "William Hill": 0.8, "BetVictor": 0.8, "Betano": 0.8,
          "DraftKings": 1.2, "ESPN BET": 1.0}


def fair_single(dec: dict) -> dict:
    pi = [1 / dec[k] for k in ("h", "d", "a")]
    methods = {name: fn(pi) for name, fn in DEVIG.items()}
    cons = [sorted(methods[n][i] for n in methods)[1:-1] or [methods["等比例"][i]]
            for i in range(3)]
    cons = [sum(c) / len(c) for c in cons]
    t = sum(cons)
    return {"p": [p / t for p in cons],
            "methods": {n: dict(zip(("h", "d", "a"), v)) for n, v in methods.items()},
            "overround": sum(pi)}


def fair_multi(books: list) -> dict:
    """books: [{name, dec}] → 多公司 × 四方法 加权合成"""
    per, wsum = [], 0.0
    for b in books:
        w = BOOK_W.get(b["name"], 0.6)
        r = fair_single(b["dec"])
        per.append({"name": b["name"], "weight": w, "dec": b["dec"],
                    "overround": round(r["overround"], 4),
                    "p": dict(zip(("h", "d", "a"), [round(x, 4) for x in r["p"]]))})
        wsum += w
    cons = [sum(x["p"][k] * x["weight"] for x in per) / (wsum or 1) for k in ("h", "d", "a")]
    t = sum(cons)
    cons = [p / t for p in cons]
    spread = [max(x["p"][k] for x in per) - min(x["p"][k] for x in per) for k in ("h", "d", "a")]
    return {"consensus": dict(zip(("h", "d", "a"), cons)), "books": per,
            "spread": spread, "n_books": len(per),
            "best": min(per, key=lambda x: x["overround"])["name"] if per else ""}


# ======================= ESPN 兜底 =======================

LEAGUES = {"uefa.europa": "欧罗巴", "uefa.europa.conf": "欧协联", "uefa.champions": "欧冠",
           "eng.1": "英超", "eng.2": "英冠", "eng.3": "英甲", "esp.1": "西甲", "esp.2": "西乙",
           "ita.1": "意甲", "ita.2": "意乙", "ger.1": "德甲", "ger.2": "德乙", "fra.1": "法甲",
           "fra.2": "法乙", "ned.1": "荷甲", "por.1": "葡超", "bel.1": "比甲", "sco.1": "苏超",
           "aut.1": "奥甲", "sui.1": "瑞超", "gre.1": "希超", "tur.1": "土超", "rus.1": "俄超",
           "jpn.1": "日职", "kor.1": "韩K联", "aus.1": "澳超", "usa.1": "美职",
           "bra.1": "巴甲", "arg.1": "阿甲", "mex.1": "墨超"}


def _amer(a):
    try:
        v = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    return None if v == 0 else (1 + v / 100 if v > 0 else 1 + 100 / abs(v))


def fetch_espn(dates: list) -> list:
    out = []

    def one(args):
        lg, d = args
        try:
            data = _get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={d}",
                        headers={"User-Agent": UA}, retries=1, timeout=18)
        except Exception:  # noqa: BLE001
            return []
        res = []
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
            venue = comp.get("venue") or {}
            res.append({"home": comp["competitors"][0]["team"]["displayName"],
                        "away": comp["competitors"][1]["team"]["displayName"],
                        "home_loc": comp["competitors"][0]["team"].get("location") or "",
                        "away_loc": comp["competitors"][1]["team"].get("location") or "",
                        "league": LEAGUES[lg], "provider": (o.get("provider") or {}).get("name", ""),
                        "dec": dec, "venue": venue.get("fullName", ""),
                        "city": ((venue.get("address") or {}).get("city")) or ""})
        return res

    with ThreadPoolExecutor(max_workers=12) as ex:
        for r in ex.map(one, [(lg, d) for lg in LEAGUES for d in dates]):
            out += r
    return out


# ======================= 并行编排 =======================

def _af_fixtures(dates: list) -> list:
    out = []
    for d in dates:
        r = af(f"/fixtures?date={d}")
        if isinstance(r, list):
            out += r
    return out


def _af_books(fid: int) -> list:
    r = af(f"/odds?fixture={fid}")
    if not r:
        return []
    books = []
    for blk in r:
        for b in blk.get("bookmakers") or []:
            for mk in b.get("bets") or []:
                if mk.get("name") != "Match Winner":
                    continue
                dec = {}
                for v in mk.get("values") or []:
                    k = {"Home": "h", "Draw": "d", "Away": "a"}.get(v.get("value"))
                    if k and _f(v.get("odd")):
                        dec[k] = _f(v["odd"])
                if len(dec) == 3:
                    books.append({"name": b.get("name"), "dec": dec})
    return books


def build_all(results_rows: list) -> dict:
    ms = fetch_pool()
    fi = FormIndex(results_rows)
    dates = sorted({m.kickoff[:10] for m in ms if m.kickoff[:10]})
    afx = _af_fixtures(dates)
    af_names = sorted({f["teams"]["home"]["name"] for f in afx}
                      | {f["teams"]["away"]["name"] for f in afx})
    espn = fetch_espn([d.replace("-", "") for d in dates])
    espn_names = sorted({x["home"] for x in espn} | {x["away"] for x in espn})

    linked = {}
    for m in ms:
        f = next((x for x in afx
                  if x["teams"]["home"]["name"] == _match_team(m.home, af_names)
                  and x["teams"]["away"]["name"] == _match_team(m.away, af_names)), None)
        e = next((x for x in espn
                  if x["home"] == _match_team(m.home, espn_names)
                  and x["away"] == _match_team(m.away, espn_names)), None)
        linked[m.num] = (f, e)

    # api-football 并发（赔率 / 积分榜 / 伤停）
    fids = [f["fixture"]["id"] for f, _ in linked.values() if f]
    with ThreadPoolExecutor(max_workers=6) as ex:
        odds_list = list(ex.map(_af_books, fids))
    odds_map = dict(zip(fids, odds_list))
    inj = af("/injuries?date=" + dates[0]) if dates else None
    inj_by_team = defaultdict(list)
    for it in inj or []:
        inj_by_team[it["team"]["name"]].append(
            {"player": it["player"]["name"], "type": it["player"].get("type"),
             "reason": it["player"].get("reason")})
    leagues = {(f["league"]["id"], f["league"]["season"]) for f, _ in linked.values() if f}
    stand = {}
    for lid, sea in leagues:
        r = af(f"/standings?league={lid}&season={sea}")
        if not r:
            continue
        for grp in r[0].get("league", {}).get("standings", []) or []:
            for row in grp:
                stand[(lid, row["team"]["name"])] = {
                    "rank": row["rank"], "points": row["points"],
                    "played": row["all"]["played"], "gd": row["goalsDiff"],
                    "form": row.get("form") or "", "desc": row.get("description") or ""}

    out = []
    for m in ms:
        f, e = linked[m.num]
        date, _, hm = m.kickoff.partition(" ")
        hour = int(hm[:2]) if hm[:2].isdigit() else 20
        try:
            utc = _dt.datetime.fromisoformat(f"{date}T{hour:02d}:00") - _dt.timedelta(hours=8)
            wdate, whour = utc.date().isoformat(), utc.hour
        except ValueError:
            wdate, whour = date, hour
        hloc = CITY_FIX.get(m.home) or (f["teams"]["home"]["name"] if f
                                        else (e["home_loc"] if e else None))
        aloc = CITY_FIX.get(m.away) or (f["teams"]["away"]["name"] if f
                                        else (e["away_loc"] if e else None))
        hcity = city_of_team(hloc) if hloc else None
        acity = city_of_team(aloc) if aloc else None
        wx = weather(hcity["coords"][0], hcity["coords"][1], wdate, whour) if hcity else None
        lid = f["league"]["id"] if f else None
        fid = f["fixture"]["id"] if f else None
        books = odds_map.get(fid, [])
        if not books and e:
            books = [{"name": e["provider"] or "ESPN", "dec": e["dec"]}]
        rec = {
            "num": m.num, "match_id": m.match_id, "home": m.home, "away": m.away,
            "league": m.league, "kickoff": m.kickoff, "business_date": m.business_date,
            "sellable": m.sellable,
            "options": [{"pool": o.pool, "key": o.key, "label": o.label, "sp": o.sp,
                         "goal_line": o.goal_line, "trend": o.trend,
                         "p_official": round(o.p_official, 4), "updated": o.updated}
                        for o in m.options],
            "extra": m.extra,
            "intel": {
                "home_form": fi.form(m.home), "away_form": fi.form(m.away),
                "home_at_home": fi.form(m.home, side="home"),
                "away_at_away": fi.form(m.away, side="away"),
                "h2h": fi.h2h(m.home, m.away),
                "home_sched": fi.schedule(m.home, date), "away_sched": fi.schedule(m.away, date),
                "weather": wx, "venue": (f["fixture"].get("venue") or {}).get("name") if f
                else (e["venue"] if e else ""),
                "home_city": hcity, "away_city": acity,
                "travel_km": haversine(hcity["coords"], acity["coords"]) if (hcity and acity) else None,
                "referee": (f["fixture"].get("referee") if f else None) or "",
                "home_injuries": inj_by_team.get(f["teams"]["home"]["name"], []) if f else [],
                "away_injuries": inj_by_team.get(f["teams"]["away"]["name"], []) if f else [],
                "home_standing": stand.get((lid, f["teams"]["home"]["name"])) if f else None,
                "away_standing": stand.get((lid, f["teams"]["away"]["name"])) if f else None,
                "af_league": f["league"]["name"] if f else "",
                "af_fixture_id": fid,
            },
            "fair": None,
        }
        if books:
            fm = fair_multi(books)
            rec["fair"] = {"n_books": fm["n_books"], "best": fm["best"],
                           "consensus": {k: round(v, 4) for k, v in fm["consensus"].items()},
                           "spread": [round(x, 4) for x in fm["spread"]],
                           "books": fm["books"]}
        out.append(rec)
    return {"business_date": out[0]["business_date"] if out else "",
            "generated": _dt.datetime.now().isoformat(timespec="seconds"),
            "count": len(out), "af_matched": sum(1 for v in linked.values() if v[0]),
            "fair_matched": sum(1 for x in out if x["fair"]),
            "quota": af_quota(), "matches": out}


def x_h(e) -> bool:
    return bool(e.get("home_loc"))
