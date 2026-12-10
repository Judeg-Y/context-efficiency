"""国际赔率锚（免 key）+ Shin 去水。

数据源：ESPN 公开 scoreboard API，赔率来自 DraftKings（含 open/close）。
    https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard?dates=YYYYMMDD
为什么需要它：
    竞彩固定奖金按恒定 87.78% 返奖率加成（实测 94 场水位 1.138~1.140），
    不做逐场风控；而国际市场水位更低（DraftKings 三向约 4~6%）。
    两者隐含概率的偏离是唯一可规模化的 edge 来源：
        EV = p̂·SP ≥ 1  ⟺  p̂ ≥ 1.139 × p_官方
去水方法：Shin（Štrumbelj 2014 证明优于比例去水；2c1 实测把长赔方向
    偏差从 3.2pp 降到 0.4pp）。
"""
from __future__ import annotations

import json
import math
import ssl
import urllib.request
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

LEAGUES = {
    "uefa.europa": "欧罗巴",
    "uefa.europa.conf": "欧协联",
    "eng.1": "英超", "eng.3": "英甲", "esp.1": "西甲", "ita.1": "意甲",
    "ger.1": "德甲", "ger.2": "德乙", "fra.1": "法甲", "aus.1": "澳超",
}

# 竞彩中文队名 → ESPN 英文名关键词（可扩展；未命中时走 token 模糊匹配）
ALIAS = {
    "马赛": "marseille", "塞尔塔": "celta", "比亚韦": "jagiellonia", "水晶宫": "crystal palace",
    "安德莱": "anderlecht", "霍芬海姆": "hoffenheim", "阿尔克马": "az alkmaar",
    "格风暴": "sturm graz", "弗赖堡": "freiburg", "帕纳辛纳": "panathinaikos",
    "AC米兰": "ac milan", "米兰": "ac milan", "桑德兰": "sunderland", "里昂": "lyon",
    "圣吉联合": "union st.-gilloise", "勒沃库森": "leverkusen", "贝西克塔": "besiktas",
    "伯恩茅斯": "bournemouth", "比尔森": "plzen", "圣图尔登": "sint-truidense",
    "阿贾克斯": "ajax", "汉堡": "hamburg", "沙尔克04": "schalke", "乌迪内斯": "udinese",
    "弗洛西诺": "frosinone", "欧塞尔": "auxerre", "图卢兹": "toulouse",
    "埃尔切": "elche", "塞维利亚": "sevilla",
}


@dataclass
class IntlOdds:
    """单场国际赔率（已去水）"""
    home: str
    away: str
    league: str
    kickoff_utc: str
    provider: str = ""
    dec: dict = field(default_factory=dict)          # {'h':2.6,'d':3.4,'a':2.7} 欧洲盘
    p: dict = field(default_factory=dict)            # 去水后概率
    overround: float = 0.0
    spread_line: str = ""
    total_line: str = ""
    method: str = "shin"
    note: str = ""


def american_to_decimal(a) -> float | None:
    try:
        v = float(str(a).replace("+", ""))
    except (TypeError, ValueError):
        return None
    if v == 0:
        return None
    return 1 + v / 100 if v > 0 else 1 + 100 / abs(v)


def _get(url: str, timeout: int = 25) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def shin_devig(pi: list[float]) -> tuple[list[float], float, str]:
    """Shin 去水。pi 为隐含概率（1/欧洲盘），返回 (真实概率, z, 方法)"""
    s = sum(pi)
    if s <= 1.0001:
        return [p / s for p in pi], 0.0, "proportional"

    def total(z: float) -> float:
        if z >= 0.999:
            return float("inf")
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


def match_team(cn_name: str, candidates: list[str]) -> str | None:
    """竞彩中文名 → ESPN 英文名。先查别名表，再做 token 模糊匹配"""
    key = ALIAS.get(cn_name)
    if key:
        for c in candidates:
            if key in _norm(c):
                return c
    cn = _norm(cn_name)
    for c in candidates:
        if cn and cn in _norm(c):
            return c
    return None


def fetch_intl_odds(dates: list[str], leagues: list[str] | None = None) -> list[IntlOdds]:
    """拉取指定日期/联赛的国际赔率"""
    leagues = leagues or list(LEAGUES)
    out: list[IntlOdds] = []
    for lg in leagues:
        for d in dates:
            try:
                data = _get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}"
                            f"/scoreboard?dates={d}")
            except Exception as e:  # noqa: BLE001
                continue
            for ev in data.get("events") or []:
                comp = (ev.get("competitions") or [{}])[0]
                odds_list = [x for x in (comp.get("odds") or []) if isinstance(x, dict)]
                if not odds_list:
                    continue
                o = odds_list[0]
                ml = o.get("moneyline") or {}
                home_t = comp["competitors"][0]
                away_t = comp["competitors"][1]

                def pick(side: str):
                    blk = ml.get(side) or {}
                    for k in ("close", "open"):
                        if blk.get(k, {}).get("odds") is not None:
                            return american_to_decimal(blk[k]["odds"])
                    return None

                dec = {"h": pick("home"), "a": pick("away")}
                dr = o.get("drawOdds") or {}
                dec["d"] = american_to_decimal(dr.get("moneyLine"))
                if not all(dec.values()):
                    continue
                pi = [1 / dec[k] for k in ("h", "d", "a")]
                p, z, method = shin_devig(pi)
                ps = o.get("pointSpread") or {}
                tot = o.get("total") or {}
                out.append(IntlOdds(
                    home=home_t["team"]["displayName"], away=away_t["team"]["displayName"],
                    league=LEAGUES.get(lg, lg), kickoff_utc=ev.get("date", ""),
                    provider=(o.get("provider") or {}).get("name", ""),
                    dec=dec, p=dict(zip(("h", "d", "a"), p)), overround=sum(pi),
                    spread_line=str((ps.get("home") or {}).get("close", {}).get("line")
                                    or (ps.get("home") or {}).get("open", {}).get("line") or ""),
                    total_line=str(o.get("overUnder") or (tot.get("over") or {}).get("close", {}).get("line") or ""),
                    method=method, note=f"shin z={z:.4f}"))
    return out


def attach(matches, intl: list[IntlOdds]) -> dict[str, IntlOdds]:
    """把国际赔率挂到竞彩场次上，返回 {场次编号: IntlOdds}"""
    names = list({x.home for x in intl} | {x.away for x in intl})
    out: dict[str, IntlOdds] = {}
    for m in matches:
        eh = match_team(m.home, names)
        ea = match_team(m.away, names)
        if not eh or not ea:
            continue
        for x in intl:
            if x.home == eh and x.away == ea:
                out[m.num] = x
                break
    return out
