"""数据源采集 + 多方法去水 + 多维情报（多线并行，stdlib only）"""
from __future__ import annotations

import datetime as _dt
import json
import math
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
HEADERS = {"User-Agent": UA, "Referer": "https://www.sporttery.cn/"}
POOL_LABEL = {"had": "胜平负", "hhad": "让球胜平负"}
OPT_LABEL = {"h": "胜", "d": "平", "a": "负"}
OPT_LABEL_HHAD = {"h": "让胜", "d": "让平", "a": "让负"}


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
                    label = (f"{POOL_LABEL[pool]}·{labels[k]}" if pool == "had"
                             else f"让球{p['gl']}·{labels[k]}")
                    match.options.append(Option(
                        pool=pool, key=k, label=label, sp=p[k], goal_line=p["gl"],
                        trend=p["trend"][k], updated=p["upd"], p_official=(1 / p[k]) / ov))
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
    """rec.gf/ga 是比赛视角（主/客），客队必须翻转"""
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
        f["last"].append({"date": rec["date"], "league": rec["league"], "home": rec["home"],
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
        """休息天数 / 14天内场次 / 连续客场"""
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
LEAGUE_CC = {"jpn.1": "JP", "kor.1": "KR", "aus.1": "AU", "eng.1": "GB", "eng.2": "GB",
             "eng.3": "GB", "esp.1": "ES", "esp.2": "ES", "ita.1": "IT", "ita.2": "IT",
             "ger.1": "DE", "ger.2": "DE", "fra.1": "FR", "fra.2": "FR", "ned.1": "NL",
             "por.1": "PT", "bel.1": "BE", "sco.1": "GB", "aut.1": "AT", "sui.1": "CH",
             "gre.1": "GR", "tur.1": "TR", "rus.1": "RU", "usa.1": "US", "bra.1": "BR",
             "arg.1": "AR", "mex.1": "MX"}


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
    """从队名猜城市：全名 → 去后缀 → 首词 → 末词（可限定国家，同名取人口最大）"""
    if not name:
        return None
    import re as _re
    cands = [name]
    base = _re.sub(r"\b(FC|SC|AC|CF|CD|UD|SD|SL|AJ|AS|SSC|1\.|04|05|96|United|City|Glory|"
                   r"Wanderers|Rovers|Jets|Eagles|Albion|S-Pulse)\b", " ", name, flags=_re.I)
    base = " ".join(base.split())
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


# ======================= 国际赔率 + 多方法去水 =======================

LEAGUES = {"uefa.europa": "欧罗巴", "uefa.europa.conf": "欧协联", "uefa.champions": "欧冠",
           "eng.1": "英超", "eng.2": "英冠", "eng.3": "英甲", "esp.1": "西甲", "esp.2": "西乙",
           "ita.1": "意甲", "ita.2": "意乙", "ger.1": "德甲", "ger.2": "德乙", "fra.1": "法甲",
           "fra.2": "法乙", "ned.1": "荷甲", "por.1": "葡超", "bel.1": "比甲", "sco.1": "苏超",
           "aut.1": "奥甲", "sui.1": "瑞超", "gre.1": "希超", "tur.1": "土超", "rus.1": "俄超",
           "jpn.1": "日职", "kor.1": "韩K联", "aus.1": "澳超", "usa.1": "美职",
           "bra.1": "巴甲", "arg.1": "阿甲", "mex.1": "墨超"}
ALIAS = {"马赛": "marseille", "塞尔塔": "celta", "比亚韦": "jagiellonia", "水晶宫": "crystal palace",
         "安德莱": "anderlecht", "霍芬海姆": "hoffenheim", "阿尔克马": "az alkmaar",
         "格风暴": "sturm graz", "弗赖堡": "freiburg", "帕纳辛纳": "panathinaikos",
         "AC米兰": "ac milan", "桑德兰": "sunderland", "里昂": "lyon", "圣吉联合": "union st.-gilloise",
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
         "都灵": "torino", "弗洛西诺": "frosinone", "国际米兰": "internazionale", "不来梅": "werder",
         "莫尔德": "molde", "维京": "viking", "清水鼓动": "shimizu", "神户胜利": "kobe",
         "大阪钢巴": "gamba osaka", "东京绿茵": "tokyo verdy", "磐田喜悦": "iwata",
         "新潟天鹅": "niigata", "吉维森特": "gil vicente", "里斯本": "sporting",
         "卡萨皮亚": "casa pia", "葡国民": "nacional", "帕尔马": "parma", "佛罗伦萨": "fiorentina",
         "格罗宁根": "groningen", "费耶诺德": "feyenoord"}


def _amer(a):
    try:
        v = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    return None if v == 0 else (1 + v / 100 if v > 0 else 1 + 100 / abs(v))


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


def fetch_intl(dates: list) -> list:
    """ESPN（含 DraftKings 赔率 + 球场城市）"""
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
            city = ((venue.get("address") or {}).get("city")) or ""
            res.append({"home": comp["competitors"][0]["team"]["displayName"],
                        "away": comp["competitors"][1]["team"]["displayName"],
                        "home_loc": comp["competitors"][0]["team"].get("location") or "",
                        "away_loc": comp["competitors"][1]["team"].get("location") or "",
                        "cc": LEAGUE_CC.get(lg),
                        "home_city": city, "league": LEAGUES[lg],
                        "provider": (o.get("provider") or {}).get("name", ""),
                        "dec": dec, "venue": venue.get("fullName", ""),
                        "spread": str(((o.get("pointSpread") or {}).get("home") or {})
                                      .get("close", {}).get("line") or ""),
                        "total": str(o.get("overUnder") or "")})
        return res

    jobs = [(lg, d) for lg in LEAGUES for d in dates]
    with ThreadPoolExecutor(max_workers=12) as ex:
        for r in ex.map(one, jobs):
            out += r
    return out


# ---- 去水方法 ----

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
    """边际加权：按 p*(1-p) 分配抽水，冷门少扣"""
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


def fair_probs(dec: dict) -> dict:
    """多方法综合去水"""
    pi = [1 / dec[k] for k in ("h", "d", "a")]
    methods = {name: fn(pi) for name, fn in DEVIG.items()}
    cons = [sorted(methods[n][i] for n in methods)[1:-1] or [methods["等比例"][i]]
            for i in range(3)]   # 去掉最高最低取中间两个的平均
    cons = [sum(c) / len(c) for c in cons]
    t = sum(cons)
    cons = [p / t for p in cons]
    return {"consensus": dict(zip(("h", "d", "a"), cons)),
            "methods": {n: dict(zip(("h", "d", "a"), v)) for n, v in methods.items()},
            "overround": sum(pi), "spread": [max(methods[n][i] for n in methods)
                                             - min(methods[n][i] for n in methods) for i in range(3)]}


# ======================= 并行编排 =======================

def build_all(results_rows: list, days_back: int = 10) -> dict:
    ms = fetch_pool()
    fi = FormIndex(results_rows)
    end = _dt.date.today()
    ds = set()
    for m in ms:
        try:
            d = _dt.date.fromisoformat(m.kickoff[:10])
        except ValueError:
            continue
        for off in (-1, 0, 1):
            ds.add((d + _dt.timedelta(days=off)).strftime("%Y%m%d"))
    intl = fetch_intl(sorted(ds))
    names = list({x["home"] for x in intl} | {x["away"] for x in intl})
    amap = {}
    for m in ms:
        eh, ea = _match_team(m.home, names), _match_team(m.away, names)
        if eh and ea:
            for x in intl:
                if x["home"] == eh and x["away"] == ea:
                    amap[m.num] = x
                    break

    # 地理编码（并行）
    cities = {x["home_city"] for x in amap.values() if x["home_city"]}
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(geocode, cities))

    out = []
    for m in ms:
        io = amap.get(m.num)
        date, _, hm = m.kickoff.partition(" ")
        hour = int(hm[:2]) if hm[:2].isdigit() else 20
        # 开赛时间是北京时间，Open-Meteo 用 UTC
        try:
            local = _dt.datetime.fromisoformat(f"{date}T{hour:02d}:00")
            utc = local - _dt.timedelta(hours=8)
            wdate, whour = utc.date().isoformat(), utc.hour
        except ValueError:
            wdate, whour = date, hour
        hc = io["home_city"] if io else ""
        cc = io.get("cc") if io else None
        hloc = (CITY_FIX.get(m.home) or io.get("home_loc") or io["home"]) if io else None
        aloc = (CITY_FIX.get(m.away) or io.get("away_loc") or io["away"]) if io else None
        hcity = city_of_team(hloc, cc) if hloc else None
        acity = city_of_team(aloc, cc) if aloc else None
        coords = hcity["coords"] if hcity else (geocode(hc) if hc else None)
        wx = weather(coords[0], coords[1], wdate, whour) if coords else None
        dist = haversine(hcity["coords"], acity["coords"]) if (hcity and acity) else None
        home_form, away_form = fi.form(m.home), fi.form(m.away)
        out.append({
            "num": m.num, "match_id": m.match_id, "home": m.home, "away": m.away,
            "league": m.league, "kickoff": m.kickoff, "business_date": m.business_date,
            "sellable": m.sellable,
            "options": [{"pool": o.pool, "key": o.key, "label": o.label, "sp": o.sp,
                         "goal_line": o.goal_line, "trend": o.trend,
                         "p_official": round(o.p_official, 4), "updated": o.updated}
                        for o in m.options],
            "extra": m.extra,
            "intel": {
                "home_form": home_form, "away_form": away_form,
                "home_at_home": fi.form(m.home, side="home"),
                "away_at_away": fi.form(m.away, side="away"),
                "h2h": fi.h2h(m.home, m.away),
                "home_sched": fi.schedule(m.home, date),
                "away_sched": fi.schedule(m.away, date),
                "weather": wx, "city": hc, "venue": io["venue"] if io else "",
                "home_city": hcity, "away_city": acity, "travel_km": dist,
            },
            "intl": None,
        })
        if io:
            fp = fair_probs(io["dec"])
            out[-1]["intl"] = {"provider": io["provider"], "dec": io["dec"],
                               "overround": round(fp["overround"], 3),
                               "consensus": {k: round(v, 4) for k, v in fp["consensus"].items()},
                               "methods": {n: {k: round(v, 4) for k, v in d.items()}
                                           for n, d in fp["methods"].items()},
                               "spread": [round(x, 4) for x in fp["spread"]],
                               "spread_line": io["spread"], "total_line": io["total"]}
    return {"business_date": out[0]["business_date"] if out else "",
            "generated": _dt.datetime.now().isoformat(timespec="seconds"),
            "count": len(out), "intl_matched": len(amap), "matches": out}
