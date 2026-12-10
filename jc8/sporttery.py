"""中国体育彩票竞彩足球官方接口封装 + SQLite 落库。

数据源：webapi.sporttery.cn（网页端非公开 API，无 SLA，必须带浏览器 UA + Referer）
核心端点：
  getMatchCalculatorV1  当日可售赛事 + 全部玩法固定奖金
  getUniformMatchResultV1  赛果与开奖
  getFixedBonusV1  单场固定奖金（含收盘）
  getOddsHistoryV1  赔率变动历史
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sqlite3
import ssl
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

BASE = "https://webapi.sporttery.cn/gateway/uniform/football"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Referer": "https://www.sporttery.cn/",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}

# 官方固定加成水位（实测 94 场收盘：1.138~1.140，返还率 87.78%）
OV_FALLBACK = 1.139

# 8串1 只允许这两个玩法（总进球最高6关，比分/半全场最高4关）
POOL_LABEL = {"had": "胜平负", "hhad": "让球胜平负"}
OPT_LABEL = {"h": "胜", "d": "平", "a": "负"}
OPT_LABEL_HHAD = {"h": "让胜", "d": "让平", "a": "让负"}


@dataclass
class Option:
    """单个投注选项（某场某玩法的一个结果）"""
    pool: str            # 'had' | 'hhad'
    key: str             # 'h' | 'd' | 'a'
    label: str           # 展示名，如 "让球-1·让负"
    sp: float            # 官方固定奖金（SP）
    goal_line: str = ""
    trend: int = 0       # 1=升 -1=降 0=不变（官方 hf/df/af 字段）
    updated: str = ""
    p_official: float = 0.0   # 官方隐含概率（已归一化）
    p_hat: float = 0.0        # 模型融合后的概率
    ev: float = 0.0           # p_hat * sp - 1
    intel: dict = field(default_factory=dict)


@dataclass
class Match:
    num: str             # 周四001
    match_id: int
    home: str
    away: str
    league: str
    business_date: str
    kickoff: str         # 'YYYY-MM-DD HH:MM:SS'
    sell_status: str
    betting_single: int
    is_hide: int
    options: list[Option] = field(default_factory=list)
    overround: dict = field(default_factory=dict)

    @property
    def sellable(self) -> bool:
        return str(self.sell_status) == "1" and not self.is_hide

    def pool_overround(self, pool: str) -> float:
        return self.overround.get(pool, OV_FALLBACK)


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
    raise RuntimeError(f"官方接口请求失败: {url} -> {last}")


def _f(x, default=None):
    try:
        v = float(x)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def _norm_pool(raw: dict, pool: str) -> dict | None:
    """把官方赔率字典归一化成 {h,d,a,goalLine,trend,updated}，无赔率返回 None"""
    if not raw or _f(raw.get("h")) is None:
        return None
    return {
        "h": _f(raw.get("h")),
        "d": _f(raw.get("d")),
        "a": _f(raw.get("a")),
        "goal_line": str(raw.get("goalLine") or ""),
        "trend": {k: int(_f(raw.get(k + "f"), 0) or 0) for k in ("h", "d", "a")},
        "updated": f"{raw.get('updateDate', '')} {raw.get('updateTime', '')}".strip(),
    }


def fetch_pool() -> list[Match]:
    """拉取当日全部可售赛事及固定奖金（含未开赔率的场次，sellable 判定交给上层）"""
    d = _get(f"{BASE}/getMatchCalculatorV1.qry?channel=c")
    if not d.get("success"):
        raise RuntimeError(f"接口返回失败: {d.get('errorMessage')}")
    out: list[Match] = []
    for day in d["value"].get("matchInfoList") or []:
        for m in day.get("subMatchList") or []:
            match = Match(
                num=m.get("matchNumStr", ""),
                match_id=int(m.get("matchId") or 0),
                home=m.get("homeTeamAbbName") or m.get("homeTeamAllName") or "",
                away=m.get("awayTeamAbbName") or m.get("awayTeamAllName") or "",
                league=m.get("leagueAbbName") or "",
                business_date=day.get("businessDate", ""),
                kickoff=f"{m.get('matchDate', '')} {m.get('matchTime', '')}".strip(),
                sell_status=str(m.get("sellStatus")),
                betting_single=int(m.get("bettingSingle") or 0),
                is_hide=int(m.get("isHide") or 0),
            )
            for pool, labels in (("had", OPT_LABEL), ("hhad", OPT_LABEL_HHAD)):
                p = _norm_pool(m.get(pool), pool)
                if not p:
                    continue
                ov = sum(1 / p[k] for k in ("h", "d", "a"))
                match.overround[pool] = ov
                for k in ("h", "d", "a"):
                    sp = p[k]
                    gl = p["goal_line"]
                    label = (f"{POOL_LABEL[pool]}·{labels[k]}" if pool == "had"
                             else f"让球{gl}·{labels[k]}")
                    match.options.append(Option(
                        pool=pool, key=k, label=label, sp=sp, goal_line=gl,
                        trend=p["trend"][k], updated=p["updated"],
                        p_official=(1 / sp) / ov,
                    ))
            out.append(match)
    return out


def fetch_results(begin: str, end: str, chunk_days: int = 30) -> list[dict]:
    """拉取赛果与开奖。begin/end 为开赛日 YYYY-MM-DD。

    官方接口对日期跨度有隐性上限（实测 >30 天直接返回空），因此按窗口分段拉取并去重。
    """
    b = _dt.date.fromisoformat(begin)
    e = _dt.date.fromisoformat(end)
    seen: dict[int, dict] = {}
    while b <= e:
        w_end = min(b + _dt.timedelta(days=chunk_days - 1), e)
        page = 1
        while True:
            q = urllib.parse.urlencode({
                "matchBeginDate": b.isoformat(), "matchEndDate": w_end.isoformat(),
                "leagueId": "", "pageSize": 100, "pageNo": page,
                "isFix": 0, "matchPage": 1, "pcOrWap": 1,
            })
            d = _get(f"{BASE}/getUniformMatchResultV1.qry?{q}")
            v = d.get("value") or {}
            for r in v.get("matchResult") or []:
                mid = r.get("matchId")
                if mid:
                    seen[int(mid)] = r
            if page >= int(v.get("pages") or 1):
                break
            page += 1
            time.sleep(0.3)
        b = w_end + _dt.timedelta(days=1)
    return list(seen.values())


def fetch_fixed_bonus(match_id: int) -> dict:
    """单场固定奖金（含收盘赔率与赛果）"""
    return (_get(f"{BASE}/getFixedBonusV1.qry?clientCode=3001&matchId={match_id}").get("value") or {})


def fetch_odds_history(match_id: int, pool_code: str = "had") -> dict:
    """赔率变动历史"""
    return (_get(f"{BASE}/getOddsHistoryV1.qry?poolCode={pool_code}&matchId={match_id}").get("value") or {})


# ------------------------- 落库 -------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS odds_snapshot (
    ts TEXT, business_date TEXT, num TEXT, match_id INTEGER, kickoff TEXT,
    home TEXT, away TEXT, league TEXT, sell_status TEXT,
    pool TEXT, opt_key TEXT, label TEXT, sp REAL, goal_line TEXT,
    trend INTEGER, p_official REAL, updated TEXT
);
CREATE INDEX IF NOT EXISTS idx_snap ON odds_snapshot(match_id, ts);
CREATE TABLE IF NOT EXISTS results (
    match_id INTEGER PRIMARY KEY, num TEXT, match_date TEXT, league TEXT,
    home TEXT, away TEXT, score TEXT, win_flag TEXT,
    sp_h REAL, sp_d REAL, sp_a REAL, goal_line TEXT, raw TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    ts TEXT, business_date TEXT, mode TEXT, legs TEXT, sp REAL,
    p_hit REAL, ev REAL, cost REAL, note TEXT
);
"""


class Store:
    def __init__(self, path: str = "data/jc.sqlite"):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def save_pool(self, matches: list[Match]) -> int:
        ts = _dt.datetime.now().isoformat(timespec="seconds")
        rows = [(ts, m.business_date, m.num, m.match_id, m.kickoff, m.home, m.away,
                 m.league, m.sell_status, o.pool, o.key, o.label, o.sp, o.goal_line,
                 o.trend, o.p_official, o.updated)
                for m in matches for o in m.options]
        self.conn.executemany(
            "INSERT INTO odds_snapshot VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.conn.commit()
        return len(rows)

    def save_results(self, rows: list[dict]) -> int:
        out = []
        for r in rows:
            if not r.get("matchId"):
                continue
            out.append((int(r["matchId"]), r.get("matchNumStr"), r.get("matchDate"),
                        r.get("leagueNameAbbr"), r.get("homeTeam"), r.get("awayTeam"),
                        r.get("sectionsNo999"), r.get("winFlag"),
                        _f(r.get("h")), _f(r.get("d")), _f(r.get("a")),
                        r.get("goalLine"), json.dumps(r, ensure_ascii=False)))
        self.conn.executemany(
            "INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        self.conn.commit()
        return len(out)

    def save_decision(self, business_date: str, mode: str, legs: list, sp: float,
                      p_hit: float, ev: float, cost: float, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?)",
            (_dt.datetime.now().isoformat(timespec="seconds"), business_date, mode,
             json.dumps(legs, ensure_ascii=False), sp, p_hit, ev, cost, note))
        self.conn.commit()

    def recent_results(self, days: int = 90) -> list[dict]:
        cur = self.conn.execute(
            "SELECT match_id,num,match_date,league,home,away,score,win_flag,"
            "sp_h,sp_d,sp_a,goal_line FROM results ORDER BY match_date DESC")
        return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
