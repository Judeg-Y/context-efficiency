"""赛前情报：近期战绩 / 交锋（官方赛果自建）+ 外部阵容伤停（可插拔，强制证据链）

设计原则：
1. 近期战绩、交锋、胜平负/让球/总进球/半全场都已被官方赔率定价，
   拿它们调概率是双重计入 → 默认权重 0，只作上下文与诊断。
2. 真正可能产生增量的只有「赔率未反应的阵容伤停」与「赔率变动方向」。
3. 情报缺失一律标 missing，绝不凭记忆补数据。
证据链格式：{"source","date","url","claim"}，缺任一字段视为无效。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import ssl
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field


def _parse_score(s: str):
    if not s or ":" not in s:
        return None
    try:
        a, b = s.split(":")
        return int(a), int(b)
    except ValueError:
        return None


@dataclass
class TeamForm:
    team: str
    n: int = 0
    w: int = 0
    d: int = 0
    l: int = 0
    gf: int = 0
    ga: int = 0
    last: list = field(default_factory=list)

    @property
    def ppg(self) -> float:
        return (self.w * 3 + self.d) / self.n if self.n else 0.0

    @property
    def gd(self) -> float:
        return (self.gf - self.ga) / self.n if self.n else 0.0

    def as_dict(self) -> dict:
        return {"team": self.team, "n": self.n, "w": self.w, "d": self.d, "l": self.l,
                "gf": self.gf, "ga": self.ga, "ppg": round(self.ppg, 2),
                "gd": round(self.gd, 2), "last": self.last}


class FormIndex:
    def __init__(self, rows: list[dict], lookback_days: int = 120):
        self.cutoff = _dt.date.today() - _dt.timedelta(days=lookback_days)
        self.by_team: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            sc = _parse_score(r.get("score") or "")
            if not sc:
                continue
            try:
                md = _dt.date.fromisoformat(r["match_date"])
            except (KeyError, ValueError):
                continue
            if md < self.cutoff:
                continue
            rec = {"date": r["match_date"], "num": r.get("num"), "league": r.get("league"),
                   "home": r.get("home"), "away": r.get("away"), "gf": sc[0], "ga": sc[1]}
            for name in {r.get("home"), r.get("away")}:
                if name:
                    self.by_team[name].append({**rec, "side": "home" if name == r.get("home") else "away"})
        for k in self.by_team:
            self.by_team[k].sort(key=lambda x: x["date"], reverse=True)

    def form(self, team: str, n: int = 5, side: str | None = None) -> TeamForm:
        tf = TeamForm(team=team)
        for rec in self.by_team.get(team, []):
            if side and rec["side"] != side:
                continue
            if tf.n >= n:
                break
            tf.n += 1
            tf.gf += rec["gf"]
            tf.ga += rec["ga"]
            tf.w += rec["gf"] > rec["ga"]
            tf.d += rec["gf"] == rec["ga"]
            tf.l += rec["gf"] < rec["ga"]
            tf.last.append({k: rec[k] for k in ("date", "num", "league", "home", "away", "gf", "ga", "side")})
        return tf

    def h2h(self, home: str, away: str, n: int = 6) -> dict:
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


class ExternalIntel:
    name = "base"

    def fetch(self, match) -> dict:
        raise NotImplementedError

    @staticmethod
    def valid_evidence(e: dict) -> bool:
        return all(e.get(k) for k in ("source", "date", "url", "claim"))


class ApiFootballIntel(ExternalIntel):
    """api-football 免费档（100 次/天，含 Line Ups / Injuries）。需 APIFOOTBALL_KEY"""
    name = "api-football"
    BASE = "https://v3.football.api-sports.io"

    def __init__(self, key: str | None = None):
        self.key = key or os.environ.get("APIFOOTBALL_KEY")

    def _get(self, path: str, **params):
        if not self.key:
            return None
        url = f"{self.BASE}/{path}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"x-apisports-key": self.key})
        try:
            with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def fetch(self, match) -> dict:
        out = {"status": "missing", "home_out": [], "away_out": [], "evidence": [],
               "note": "未配置 APIFOOTBALL_KEY 或接口不可用"}
        if not self.key:
            return out
        fx = self._get("fixtures", date=match.kickoff[:10])
        if not fx:
            return out
        fid = next((f["fixture"]["id"] for f in fx.get("response", [])
                    if match.home in {f["teams"]["home"]["name"], f["teams"]["away"]["name"]}), None)
        if not fid:
            out["note"] = "未匹配到 api-football fixture"
            return out
        inj = self._get("injuries", fixture=fid) or {}
        for it in inj.get("response", []):
            side = "home_out" if it["team"]["name"] == match.home else "away_out"
            out[side].append(it["player"]["name"])
        out["status"] = "ok" if inj.get("response") else "empty"
        out["evidence"].append({"type": "injury", "source": "api-football",
                                "date": _dt.date.today().isoformat(),
                                "url": "https://www.api-football.com/",
                                "claim": f"fixture {fid} 伤停名单"})
        return out


def build_intel(match, form_index: FormIndex, external: ExternalIntel | None = None,
                n_form: int = 5) -> dict:
    hf, af = form_index.form(match.home, n_form), form_index.form(match.away, n_form)
    intel = {
        "home_form": hf.as_dict(), "away_form": af.as_dict(),
        "home_form_home": form_index.form(match.home, n_form, side="home").as_dict(),
        "away_form_away": form_index.form(match.away, n_form, side="away").as_dict(),
        "h2h": form_index.h2h(match.home, match.away),
        "market": {p: {"sp": {o.key: o.sp for o in match.options if o.pool == p},
                       "overround": match.overround.get(p),
                       "trend": {o.key: o.trend for o in match.options if o.pool == p}}
                   for p in ("had", "hhad")},
        "missing": [],
    }
    if hf.n == 0:
        intel["missing"].append("home_form")
    if af.n == 0:
        intel["missing"].append("away_form")
    if intel["h2h"]["n"] == 0:
        intel["missing"].append("h2h")
    ext = external.fetch(match) if external else {"status": "missing", "home_out": [],
                                                 "away_out": [], "evidence": []}
    intel["lineup"] = ext
    if ext.get("status") == "missing":
        intel["missing"].append("lineup")
    intel["evidence"] = [e for e in ext.get("evidence", []) if ExternalIntel.valid_evidence(e)]
    return intel
