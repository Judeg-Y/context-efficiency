#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1 固定方法：市场去水锚点 + 12项指标（1-10分）。

参数来自 2024-08~2025-12 训练、冻结后用于 2026 测试的回测（research/shadow/reverse_to_forward_result.json）。
历史缺失项：11 天气、12 伤停/首发/战意/突发，固定中性 5 分（与回测口径一致）。
只用于生成 v1 概率；不修改历史冻结预测。
"""
import collections
import datetime
import json
import math
import pathlib
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
HIST_CACHE = ROOT / "jc_cache" / "hist_long.json"

VERSION_NAME = "v1-market-12ind"
ALPHA = 1.1546242210401299
B_H = -0.017053217750985786
B_D = 0.05263728354359112
BETA = [
    0.007116157460579024,    # 1 市场信心
    -0.0351897084630737,     # 2 实力 Elo
    -0.01691829751756636,    # 3 主队主场特质
    0.027344165483632384,    # 4 主场龙
    -0.048760924917857044,   # 5 客场虫
    -0.06403193539097143,    # 6 同场地 H2H
    0.001883780800055287,    # 7 休整
    -0.008932012065649036,   # 8 近期状态
    -0.10131422457869727,    # 9 让球强度
    0.02899656335882803,     # 10 联赛环境
    -0.0012904462828192734,  # 11 天气(缺)
    -0.0012903879541857715,  # 12 伤停/首发/战意/突发(缺)
]
DIALS = [
    "市场信心", "实力Elo", "主队主场特质", "主场龙", "客场虫", "同场地H2H",
    "休整", "近期状态", "让球强度", "联赛环境", "天气(缺)", "伤停/首发/战意/突发(缺)",
]
TEAM_ALIAS = {
    "国米": "国际米兰",
    "里斯本": "里斯本竞技",
    "埃斯托里": "埃斯托里尔",
    "西悉尼": "西悉尼漫步者",
    "纽喷气机": "纽卡斯尔喷气机",
    "纽卡斯尔": "纽卡斯尔联",
    "维拉": "阿斯顿维拉",
    "热刺": "托特纳姆热刺",
    "伊普斯": "伊普斯维奇",
    "布伦特": "布伦特福德",
    "曼城": "曼彻斯特城",
    "米堡": "米德尔斯堡",
    "谢菲联": "谢菲尔德联",
}


def clip(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def map01(v, lo, hi):
    return 1.0 + 9.0 * clip((v - lo) / (hi - lo))


def to_date(s):
    y, m, d = map(int, s.split("-"))
    return date(y, m, d)


def _parse_rows(raw):
    rows = []
    for r in raw:
        try:
            hg, ag = map(int, r["sectionsNo999"].split(":"))
            lab = "H" if hg > ag else ("A" if hg < ag else "D")
            o = [float(r["h"]), float(r["d"]), float(r["a"])]
            if min(o) <= 0:
                continue
            rows.append({
                "date": r["matchDate"],
                "hid": r.get("allHomeTeam") or r.get("homeTeam"),
                "aid": r.get("allAwayTeam") or r.get("awayTeam"),
                "league": r.get("leagueId") or 0,
                "league_abbr": r.get("leagueNameAbbr") or r.get("leagueName") or "",
                "lab": lab,
            })
        except Exception:
            continue
    rows.sort(key=lambda x: x["date"])
    return rows


class V1State:
    def __init__(self, raw):
        rows = _parse_rows(raw)
        self.elo = collections.defaultdict(lambda: 1500.0)
        self.hist = collections.defaultdict(list)      # [(date, pts, is_home)]
        self.pair_hist = collections.defaultdict(list)  # (home, away) -> [home pts]
        self.last_date = {}
        self.league_stats = collections.defaultdict(lambda: [0.0, 0.0])  # [home wins, n]
        self.team_names = set()
        self.league_map = {}
        for r in rows:
            self.team_names.add(r["hid"]); self.team_names.add(r["aid"])
            self.league_map[r["league_abbr"]] = r["league"]
        by_date = collections.defaultdict(list)
        for r in rows:
            by_date[r["date"]].append(r)
        for d in sorted(by_date):
            dd = to_date(d)
            for r in by_date[d]:
                h, a = r["hid"], r["aid"]
                if r["lab"] == "H":
                    sh = 1.0
                elif r["lab"] == "D":
                    sh = 0.5
                else:
                    sh = 0.0
                eh = 1 / (1 + 10 ** ((self.elo[a] - self.elo[h] - 60) / 400))
                self.elo[h] += 20 * (sh - eh)
                self.elo[a] += 20 * ((1 - sh) - (1 - eh))
                ph, pa = (3, 0) if r["lab"] == "H" else ((1, 1) if r["lab"] == "D" else (0, 3))
                self.hist[h].append((dd, ph, True))
                self.hist[a].append((dd, pa, False))
                self.pair_hist[(h, a)].append(ph)
                self.last_date[h] = dd
                self.last_date[a] = dd
                ls = self.league_stats[r["league"]]
                ls[0] += 1 if r["lab"] == "H" else 0
                ls[1] += 1

    def resolve_team(self, name):
        if name in self.team_names:
            return name
        if name in TEAM_ALIAS and TEAM_ALIAS[name] in self.team_names:
            return TEAM_ALIAS[name]
        cands = [n for n in self.team_names if n and (n.startswith(name) or name in n)]
        if len(cands) == 1:
            return cands[0]
        return name

    def league_id(self, league_abbr):
        if league_abbr in self.league_map:
            return self.league_map[league_abbr]
        for k, v in self.league_map.items():
            if k and (k in league_abbr or league_abbr in k):
                return v
        return 0

    def predict(self, home_name, away_name, league_abbr, bday, p_market, goal_line=0.0):
        h = self.resolve_team(home_name)
        a = self.resolve_team(away_name)
        hh = [x[1] for x in self.hist[h] if x[2]]
        ha = [x[1] for x in self.hist[h] if not x[2]]
        hh_ppg = sum(hh) / len(hh) if hh else 1.4
        ha_ppg = sum(ha) / len(ha) if ha else 1.1
        team_home_adv = hh_ppg - ha_ppg
        h5 = hh[-5:]
        h_ppg5 = sum(h5) / len(h5) if h5 else 1.4
        h_st = 0
        for x in reversed(self.hist[h]):
            if not x[2]:
                continue
            if x[1] >= 1:
                h_st += 1
            else:
                break
        a5 = [x[1] for x in self.hist[a] if not x[2]][-5:]
        a_ppg5 = sum(a5) / len(a5) if a5 else 1.1
        a_st = 0
        for x in reversed(self.hist[a]):
            if x[2]:
                continue
            if x[1] < 3:
                a_st += 1
            else:
                break
        ph = self.pair_hist[(h, a)]
        h2h = (sum(ph) + 1.4 * 3) / (len(ph) + 3)
        dd = to_date(bday)
        rh = (dd - self.last_date[h]).days if h in self.last_date else 7
        ra = (dd - self.last_date[a]).days if a in self.last_date else 7
        rh = min(max(rh, 2), 14); ra = min(max(ra, 2), 14)
        h_f = sum(x[1] for x in self.hist[h][-5:]) / max(1, len(self.hist[h][-5:])) if self.hist[h] else 1.3
        a_f = sum(x[1] for x in self.hist[a][-5:]) / max(1, len(self.hist[a][-5:])) if self.hist[a] else 1.3
        lid = self.league_id(league_abbr)
        hw, ln = self.league_stats[lid]
        lg_rate = (hw + 0.45 * 30) / (ln + 30)
        p_fav = max(p_market)
        ed = self.elo[h] - self.elo[a]
        scores = [
            map01(p_fav, 0.30, 0.85),
            map01(ed / 100.0, -3.0, 3.0),
            map01(team_home_adv, -0.2, 1.4),
            map01(0.55 * h_ppg5 + 0.1 * min(h_st, 10), 0.7, 2.5),
            map01(0.5 * (1.8 - a_ppg5) + 0.08 * min(a_st, 10), 0.05, 0.95),
            map01(h2h, 0.5, 2.5),
            map01(rh - ra, -7, 7),
            map01(h_f - a_f, -2.0, 2.0),
            map01(-float(goal_line or 0.0), -2.0, 2.0),
            map01(lg_rate, 0.35, 0.60),
            5.0,
            5.0,
        ]
        x = [(s - 5.5) / 4.5 for s in scores]
        z = sum(w * xi for w, xi in zip(BETA, x))
        logits = [ALPHA * math.log(max(p_market[i], 1e-9)) + [B_H, B_D, 0.0][i] for i in range(3)]
        logits[0] += z
        logits[2] -= z
        m = max(logits)
        e = [math.exp(v - m) for v in logits]
        tot = sum(e)
        p_v1 = [v / tot for v in e]
        return {
            "p_v1": p_v1,
            "z": z,
            "dial_scores": {k: round(v, 2) for k, v in zip(DIALS, scores)},
            "detail": {
                "home_key": h, "away_key": a,
                "elo_diff": round(ed, 1), "home_ppg5": round(h_ppg5, 2), "home_streak": h_st,
                "away_ppg5": round(a_ppg5, 2), "away_streak": a_st,
                "h2h_n": len(ph), "rest_diff": rh - ra, "league_id": lid,
                "missing_dials": ["天气", "伤停/首发/战意/突发"],
            },
        }


def build_state():
    if not HIST_CACHE.exists():
        return V1State([])
    raw = json.loads(HIST_CACHE.read_text(encoding="utf-8"))
    return V1State(raw)


def params_dict():
    return {
        "alpha": ALPHA, "bH": B_H, "bD": B_D,
        "beta": {k: v for k, v in zip(DIALS, BETA)},
        "missing_dials_fixed": ["天气=5", "伤停/首发/战意/突发=5"],
        "train": "2024-08-01~2025-12-31", "test": "2026-01-01~2026-12-20",
    }
