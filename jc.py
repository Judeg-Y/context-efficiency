#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
jc.py — 竞彩足球 8串1 预测系统（单文件 / 自包含 / 可离线重跑）

三件事：
  1) 市场去水概率：api-football 多家公司赔率 -> 4 种去水法 -> 去掉最高最低取均值 -> 加权合成
  2) 因子基线 + 情报修正：市场共识为锚，结构化因子与 LLM 情报只在 CLR 空间做小幅修正
  3) 进化：每条预测落账（记录因子原始值），结算后对候选因子做消融回测，给出启用/降权建议

用法：
  python3 jc.py pool                      # 看当前票池
  python3 jc.py sync --bd 2026-12-13      # 抓票池+赛果历史+api-football（带缓存）
  python3 jc.py intel --bd 2026-12-13     # 导出情报模板（给 LLM 层填）
  python3 jc.py merge --bd 2026-12-13     # 合并 intel_part_*.json
  python3 jc.py build --bd 2026-12-13     # 模型概率 -> 候选方案 -> HTML
  python3 jc.py settle --bd 2026-12-13    # 结算 + 消融回测 + 权重建议

重要：/workspace 每次会话都会被重新 clone，未提交推送的文件必丢。
本文件已推送至 trae/agent-* 分支；丢失后用 `git fetch && git checkout trae/agent-<id> -- jc.py` 取回。
"""
import os, sys, json, time, math, hashlib, argparse, datetime, unicodedata, difflib
from pathlib import Path
from urllib.parse import urlencode

import requests

HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("JC_CACHE", HERE / "jc_cache"))
DATA = Path(os.environ.get("JC_DATA", HERE / "jc_data"))
CACHE.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- 配置
APIFB_KEY = os.environ.get("APIFB_KEY", "72d337be1be4921b43ee94a73ff8eca2")
APIFB_BASE = "https://v3.football.api-sports.io"
APIFB_DAILY_LIMIT = 95          # 免费档 100/天，留 5 次余量
APIFB_TTL_H = 12
APIFB_MIN_GAP = 6.5             # 免费档 10 次/分钟

ST_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://www.sporttery.cn/",
}
ST_POOL = "https://webapi.sporttery.cn/gateway/uniform/football/getMatchCalculatorV1.qry"
ST_RESULT = "https://webapi.sporttery.cn/gateway/uniform/football/getUniformMatchResultV1.qry"

# 公司权重（Pinnacle 最锐，Betfair 交易所次之）
BOOK_WEIGHTS = {
    "Pinnacle": 3.0, "Betfair": 2.5, "Marathonbet": 1.6, "Bet365": 1.5,
    "1xBet": 1.0, "SBO": 1.0, "William Hill": 0.8, "BetVictor": 0.8,
    "Betano": 0.8,
}
BOOK_DEFAULT = 0.6

# 竞彩联赛 -> api-football league id
LEAGUE_MAP = {
    "日职": [98], "日乙": [99], "澳超": [188], "意甲": [135], "西甲": [140],
    "荷甲": [88], "英超": [39], "英冠": [40], "法甲": [61], "法乙": [62],
    "德甲": [78], "德乙": [79], "葡超": [94], "挪超": [103], "苏超": [179],
    "比甲": [144], "土超": [203], "瑞超": [113], "奥甲": [218], "美职": [253],
    "韩职": [292], "中超": [169], "巴甲": [71], "阿甲": [128], "墨超": [262],
    "法国杯": [66], "荷乙": [89],
}

# 队名别名表：竞彩简称 -> api-football 名称片段（小写）。补全这张表是覆盖率的关键。
ALIAS = {
    "广岛三箭": ["sanfrecce hiroshima"], "鹿岛鹿角": ["kashima"],
    "磐田喜悦": ["jubilo iwata"], "新潟天鹅": ["albirex niigata"],
    "浦和红钻": ["urawa"], "川崎前锋": ["kawasaki frontale"],
    "西悉尼": ["western sydney"], "惠灵顿": ["wellington phoenix"],
    "拉齐奥": ["lazio"], "罗马": ["as roma", "roma"],
    "马竞": ["atletico madrid"], "巴伦西亚": ["valencia"],
    "格罗宁根": ["groningen"], "费耶诺德": ["feyenoord"],
    "阿森纳": ["arsenal"], "伯恩茅斯": ["bournemouth"],
    "桑德兰": ["sunderland"], "诺丁汉": ["nottingham forest"],
    "洛里昂": ["lorient"], "里尔": ["lille"],
    "美因茨": ["mainz"], "弗赖堡": ["freiburg"],
    "拉科": ["deportivo la coruna"], "毕尔巴鄂": ["athletic club"],
    "卡萨皮亚": ["casa pia"], "葡国民": ["nacional"],
    "利勒斯特": ["lillestrom"], "特罗姆瑟": ["tromso"],
    "考文垂": ["coventry"], "维拉": ["aston villa"],
    "霍芬海姆": ["hoffenheim"], "拜仁": ["bayern"],
    "帕尔马": ["parma"], "佛罗伦萨": ["fiorentina"],
    "水晶宫": ["crystal palace"], "曼联": ["manchester united"],
    "那不勒斯": ["napoli"], "AC米兰": ["ac milan"],
    "里昂": ["lyon"], "马赛": ["marseille"],
    "尤文图斯": ["juventus"], "蒙扎": ["monza"],
    "索肖": ["sochaux"], "蒙彼利埃": ["montpellier"],
    "赫尔城": ["hull city"], "热刺": ["tottenham"],
    "西班牙人": ["espanyol"], "塞尔塔": ["celta"],
    "本菲卡": ["benfica"], "布拉加": ["braga"],
    "巴黎圣曼": ["paris saint germain"], "巴黎FC": ["paris fc"],
    "科莫": ["como"], "海伦芬": ["heerenveen"], "大阪钢巴": ["gamba osaka"],
    "帕梅拉斯": ["palmeiras"], "利物浦": ["liverpool"], "法兰克福": ["eintracht frankfurt"],
    "纽卡斯尔": ["newcastle"], "多特蒙德": ["borussia dortmund"],
    "布莱顿": ["brighton"], "埃弗顿": ["everton"], "国米": ["inter"],
    "都灵": ["torino"], "莱切": ["lecce"], "萨索洛": ["sassuolo"],
    "博洛尼亚": ["bologna"], "皇社": ["real sociedad"], "赫塔费": ["getafe"],
    "皇马": ["real madrid"], "奥萨苏纳": ["osasuna"], "贝蒂斯": ["real betis"],
    "埃因霍温": ["psv"],
    "埃因FC": ["fc eindhoven", "eindhoven"], "福伦丹": ["fc volendam", "volendam"],
    "町田泽维": ["machida zelvia", "machida"], "马姆洛迪": ["mamelodi sundowns", "sundowns"],
    "维迪斯": ["vitesse"], "特尔斯达": ["telstar"], "阿尔克马尔": ["az alkmaar"],
    "奈梅亨": ["nec nijmegen"], "特温特": ["twente"], "鹿特丹斯巴达": ["sparta rotterdam"],
    "阿贾克斯": ["ajax"], "坎布尔": ["cambuur"], "兹沃勒": ["pec zwolle"],
    "前进之鹰": ["go ahead eagles"], "威廉二世": ["willem ii"], "海牙": ["ado den haag"],
    "雷恩": ["rennes"], "摩纳哥": ["monaco"], "尼斯": ["nice"], "朗斯": ["lens"],
    "昂热": ["angers"], "斯特拉斯堡": ["strasbourg"], "布雷斯特": ["stade brestois"],
    "特鲁瓦": ["estac troyes"], "勒阿弗尔": ["le havre"], "勒芒": ["le mans"],
    "波尔多": ["bordeaux"], "梅斯": ["metz"], "兰斯": ["reims"],
    "不莱梅": ["werder bremen"], "勒沃库森": ["bayer leverkusen"],
    "门兴": ["borussia monchengladbach"], "萨尔茨堡": ["red bull salzburg"],
    "格拉茨风暴": ["sturm graz"], "维也纳快速": ["rapid vienna"],
    "波尔图": ["fc porto"], "葡萄牙体育": ["sporting cp"], "吉维森特": ["gil vicente"],
    "马里迪莫": ["maritimo"], "里奥阿维": ["rio ave"], "莫雷伦斯": ["moreirense"],
    "法马利康": ["famalicao"], "维托利亚": ["vitoria sc"], "阿尔韦卡": ["alverca"],
    "埃斯特雷拉": ["estrela"], "博德闪耀": ["bodo/glimt"], "布兰": ["brann"],
    "莫尔德": ["molde"], "罗森堡": ["rosenborg"], "维京": ["viking"],
    "桑德菲杰": ["sandefjord"], "瓦勒伦加": ["valerenga"], "腓特烈斯塔": ["fredrikstad"],
    "萨尔普斯堡": ["sarpsborg"], "奥勒松": ["alesund"], "汉坎": ["ham-kam"],
    "克里斯蒂安松": ["kristiansund"], "斯达": ["start"], "KFUM": ["kfum oslo"],
    "墨尔本胜利": ["melbourne victory"], "墨尔本城": ["melbourne city"],
    "悉尼FC": ["sydney fc"], "中央海岸": ["central coast"], "阿德莱德": ["adelaide united"],
    "珀斯光荣": ["perth glory"], "纽卡斯尔喷气": ["newcastle jets"],
    "布里斯班": ["brisbane roar"], "麦克阿瑟": ["macarthur"], "奥克兰FC": ["auckland fc"],
    "町田泽维亚": ["machida zelvia"], "神户胜利船": ["vissel kobe"],
    "横滨水手": ["yokohama f. marinos"], "名古屋鲸": ["nagoya grampus"],
    "鹿岛": ["kashima"], "钢巴": ["gamba osaka"], "樱花": ["cerezo osaka"],
    "东京FC": ["fc tokyo"], "福冈黄蜂": ["avispa fukuoka"], "柏太阳神": ["kashiwa reysol"],
    "京都不死鸟": ["kyoto sanga"], "冈山绿雉": ["fagiano okayama"], "水户蜀葵": ["mito hollyhock"],
    "长崎成功丸": ["v-varen nagasaki"], "千叶市原": ["jef united chiba"],
    "山形山神": ["montedio yamagata"], "八户云罗里": ["vanraure hachinohe"],
    "湘南丽海": ["shonan bellmare"], "今治": ["imabari"], "仙台维加泰": ["vegalta sendai"],
    "甲府风林": ["ventforet kofu"], "横滨FC": ["yokohama fc"], "熊本深红": ["roasso kumamoto"],
    "大宫松鼠": ["omiya ardija"], "札幌冈萨多": ["consadole sapporo"],
    "浦项制铁": ["pohang"], "全北现代": ["jeonbuk"], "蔚山HD": ["ulsan"],
    "首尔FC": ["fc seoul"], "水原FC": ["suwon fc"], "金泉尚武": ["gimcheon sangmu"],

    "贝红星": ["crvena zvezda", "fk crvena zvezda", "red star belgrade", "red star"],
    "特拉布宗": ["trabzonspor", "trabzon"],
    "特温特": ["twente", "fc twente"],
    "阿拉木图": ["kairat almaty", "kairat", "fc kairat"],
    "中日德兰": ["midtjylland", "fc midtjylland"],
    "斯海杜克": ["hajduk split", "hnk hajduk split", "hajduk"],
    "亚特兰大": ["atalanta", "atalanta bc"],
    "米亚尔比": ["mjallby aif", "mjallby", "mjällby"],
    "北西兰": ["nordsjaelland", "fc nordsjaelland", "nordsjælland"],
    "库奥皮奥": ["kups", "kups kuopio"],
    "摩纳哥": ["monaco", "as monaco"],
    "红色小鬼": ["lincoln red imps", "lincoln red imps fc", "lincoln"],
    "根特": ["gent", "kaa gent"],
    "布兰": ["brann", "sk brann"],
    "阿贾克斯": ["ajax", "ajax amsterdam"],
    "赫塔费": ["getafe"],
    "悉尼FC": ["sydney fc", "sydney"], "珀斯": ["perth glory", "perth"],
    "图卢兹": ["toulouse"], "纽伦堡": ["nurnberg", "nürnberg"],
    "奥斯纳": ["osnabruck", "osnabrück"], "弗洛西诺": ["frosinone"],
    "格拉夫": ["de graafschap", "graafschap"], "赫拉克勒": ["heracles"],
    "不来梅": ["werder bremen"], "西布罗姆": ["west bromwich albion", "west brom"],
    "谢菲联": ["sheffield united"], "温哥华": ["vancouver whitecaps", "vancouver"],
    "新英格兰": ["new england revolution", "new england"],
}

# 因子默认权重。进化机制会改写 jc_data/weights.json（需人工确认才生效）
DEFAULT_WEIGHTS = {
    "market": 1.0,     # 市场共识锚
    "llm": 0.5,        # LLM 情报修正（λ 收缩）
    "injury": 0.0,     # 伤停人数差（api-football 伤停错误率高，默认关）
    "rest": 0.0,       # 休息天数差
    "form": 0.0,       # 近期战绩差（官方赛果，样本稀疏，默认关）
}
LLM_CAP = 0.30        # LLM 单场修正上限（防止拍脑袋）

OUTCOME_KEYS = ["H", "D", "A"]
OUTCOME_CN = {"H": "胜", "D": "平", "A": "负"}


# ---------------------------------------------------------------- 工具
def log(*a):
    print(*a, flush=True)


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def norm_name(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    for junk in ["fc", "cf", "sc", "ac", "as", "ss", "sv", "1.", "1899", "05", "29", "  "]:
        s = s.replace(junk, " ")
    return " ".join(s.replace("-", " ").replace(".", " ").split())


def read_json(p, default=None):
    p = Path(p)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def write_json(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def softmax3(l):
    m = max(l)
    e = [math.exp(x - m) for x in l]
    s = sum(e)
    return [x / s for x in e]


def brier(p, idx):
    return sum((p[i] - (1 if i == idx else 0)) ** 2 for i in range(3))


# ---------------------------------------------------------------- 体彩接口
def st_get(url, params):
    r = requests.get(url, headers=ST_UA, params=params, timeout=30)
    r.raise_for_status()
    j = r.json()
    code = str(j.get("errorCode") or "0")
    if j.get("success") is False or code not in ("0", "0000", "None"):
        raise RuntimeError(f"sporttery error: {code} {j.get('errorMessage')}")
    return j.get("value") or {}


def fetch_pool():
    """当前在售票池"""
    v = st_get(ST_POOL, {"channel": "c"})
    out = []
    for d in v.get("matchInfoList", []):
        bd = d.get("businessDate")
        for s in d.get("subMatchList", []):
            if str(s.get("isHide")) == "1":
                continue
            had = s.get("had") or {}
            hhad = s.get("hhad") or {}

            def f(x):
                try:
                    return float(x)
                except (TypeError, ValueError):
                    return None

            out.append({
                "businessDate": bd,
                "num": s.get("matchNumStr"),
                "league": s.get("leagueAbbName"),
                "home": s.get("homeTeamAbbName"),
                "away": s.get("awayTeamAbbName"),
                "date": s.get("matchDate"),
                "time": (s.get("matchTime") or "")[:5],
                "sell": s.get("sellStatus"),
                "odds": {"H": f(had.get("h")), "D": f(had.get("d")), "A": f(had.get("a"))},
                "hhad": {"H": f(hhad.get("h")), "D": f(hhad.get("d")), "A": f(hhad.get("a")),
                         "line": hhad.get("goalLine")},
            })
    return out


def fetch_results(begin, end):
    """官方赛果（分页）"""
    out, page = [], 1
    while True:
        v = st_get(ST_RESULT, {
            "matchBeginDate": begin, "matchEndDate": end, "leagueId": "",
            "pageSize": 100, "pageNo": page, "isFix": 0, "matchPage": 1, "pcOrWap": 1,
        })
        res = v.get("matchResult") or []
        out += res
        pages = v.get("pages")
        if isinstance(pages, dict):
            pages = pages.get("totalPage") or pages.get("pages") or 1
        try:
            pages = int(pages)
        except (TypeError, ValueError):
            pages = 1
        if page >= pages or not res:
            break
        page += 1
    return out


# ---------------------------------------------------------------- api-football
def _quota():
    p = DATA / "apifb_quota.json"
    q = read_json(p, {}) or {}
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if q.get("date") != today:
        q = {"date": today, "count": 0}
    return q, p


_LAST_CALL = [0.0]


def apifb(endpoint, params, ttl_h=APIFB_TTL_H, allow_stale=False, retries=6):
    key = endpoint + "?" + urlencode(sorted((k, str(v)) for k, v in params.items()))
    h = hashlib.md5(key.encode()).hexdigest()[:12]
    path = CACHE / f"apifb_{endpoint.strip('/').replace('/', '_')}_{h}.json"
    if path.exists():
        age = time.time() - path.stat().st_mtime
        if age < ttl_h * 3600 or allow_stale:
            return json.loads(path.read_text(encoding="utf-8"))
    q, qp = _quota()
    if q["count"] >= APIFB_DAILY_LIMIT:
        if path.exists():
            log(f"  [quota] 今日额度用尽，使用缓存 {path.name}")
            return json.loads(path.read_text(encoding="utf-8"))
        raise RuntimeError("api-football 今日额度用尽，且无缓存")

    last_err = None
    for attempt in range(retries):
        gap = APIFB_MIN_GAP - (time.time() - _LAST_CALL[0])
        if gap > 0:
            time.sleep(gap)
        try:
            r = requests.get(APIFB_BASE + endpoint, headers={"x-apisports-key": APIFB_KEY},
                             params=params, timeout=60)
        finally:
            _LAST_CALL[0] = time.time()
        rem = r.headers.get("x-ratelimit-requests-remaining")
        if rem is not None:
            try:
                q["count"] = max(q["count"], APIFB_DAILY_LIMIT - int(rem))
            except ValueError:
                pass
        else:
            q["count"] += 1
        write_json(qp, q)

        if r.status_code == 429 or "rateLimit" in (r.text or ""):
            wait = 20 + attempt * 15
            log(f"    [rate] 限流，等待 {wait}s 重试 ({attempt+1}/{retries})")
            time.sleep(wait)
            last_err = "rateLimit"
            continue
        if r.status_code != 200:
            raise RuntimeError(f"api-football HTTP {r.status_code}: {r.text[:200]}")
        j = r.json()
        if j.get("errors"):
            if "rateLimit" in str(j["errors"]):
                wait = 20 + attempt * 15
                log(f"    [rate] 限流，等待 {wait}s 重试 ({attempt+1}/{retries})")
                time.sleep(wait)
                last_err = "rateLimit"
                continue
            raise RuntimeError(f"api-football error: {j['errors']}")
        path.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        return j
    raise RuntimeError(f"api-football 限流重试失败: {last_err}")


# ---------------------------------------------------------------- 去水
def _norm3(p):
    s = sum(p)
    return [x / s for x in p]


def devig_basic(q):
    return _norm3(q)


def devig_power(q):
    """Power 法：解 k 使 Σ q_i^k = 1"""
    lo, hi = 0.2, 8.0
    for _ in range(80):
        k = (lo + hi) / 2
        if sum(x ** k for x in q) > 1:
            lo = k
        else:
            hi = k
    k = (lo + hi) / 2
    return _norm3([x ** k for x in q])


def devig_shin(q):
    """Shin 法：解内幕交易比例 z"""
    S = sum(q)

    def probs(z):
        return [(math.sqrt(z * z + 4 * (1 - z) * x * x / S) - z) / (2 * (1 - z)) for x in q]

    lo, hi = 0.0, 0.5
    for _ in range(80):
        z = (lo + hi) / 2
        if sum(probs(z)) > 1:
            lo = z
        else:
            hi = z
    return _norm3(probs((lo + hi) / 2))


def devig_margin_odds(q, odds):
    """边际加权：抽水按赔率大小分摊（冷门承担更多抽水）"""
    m = sum(q) - 1.0
    so = sum(odds)
    p = [max(x - m * o / so, 1e-4) for x, o in zip(q, odds)]
    return _norm3(p)


def devig_4way(odds):
    """4 法各算 -> 每项去掉最高最低取均值"""
    q = [1.0 / o for o in odds]
    methods = [devig_basic(q), devig_power(q), devig_shin(q), devig_margin_odds(q, odds)]
    out = []
    for i in range(3):
        col = sorted(m[i] for m in methods)
        out.append((col[1] + col[2]) / 2)
    return _norm3(out)


def market_consensus(book_odds):
    """book_odds: {bookmaker: {"H":o,"D":o,"A":o}} -> (共识概率, 每家明细, 加权标准差)"""
    per = {}
    for bk, od in book_odds.items():
        try:
            o = [od["H"], od["D"], od["A"]]
            if any(x is None or x <= 1.0 for x in o):
                continue
            per[bk] = devig_4way(o)
        except Exception:
            continue
    if not per:
        return None, {}, None
    wsum = sum(BOOK_WEIGHTS.get(bk, BOOK_DEFAULT) for bk in per)
    cons = _norm3([sum(per[bk][i] * BOOK_WEIGHTS.get(bk, BOOK_DEFAULT) for bk in per) / wsum
                   for i in range(3)])
    sd = [math.sqrt(sum(BOOK_WEIGHTS.get(bk, BOOK_DEFAULT) * (per[bk][i] - cons[i]) ** 2
                        for bk in per) / wsum) for i in range(3)]
    return cons, per, sd


# ---------------------------------------------------------------- 匹配
def _team_sim(cn_name, en_norm):
    aliases = ALIAS.get(cn_name, [])
    best = 0.0
    for a in aliases:
        a = norm_name(a)
        if a == en_norm:
            best = max(best, 1.0)
        elif a in en_norm or en_norm in a:
            best = max(best, 0.8)
        else:
            best = max(best, 0.6 * difflib.SequenceMatcher(None, a, en_norm).ratio())
    if not aliases:
        best = 0.3 * difflib.SequenceMatcher(None, cn_name, en_norm).ratio()
    return best


def fixture_candidates(pool_rows, fixtures):
    """把竞彩场次对到 api-football fixture"""
    matched, miss = [], []
    for row in pool_rows:
        lids = LEAGUE_MAP.get(row["league"], [])
        t0 = datetime.datetime.strptime(f"{row['date']} {row['time']}", "%Y-%m-%d %H:%M")
        cands = []
        for f in fixtures:
            _fd = datetime.datetime.fromisoformat(f["fixture"]["date"])
            if _fd.tzinfo is not None:
                _fd = _fd.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
            fdt = _fd.replace(tzinfo=None)
            if abs((fdt - t0).total_seconds()) <= 3 * 3600:
                cands.append(f)
        cands.sort(key=lambda f: (0 if f["league"]["id"] in lids else 1))

        def score(f):
            return (_team_sim(row["home"], norm_name(f["teams"]["home"]["name"])) +
                    _team_sim(row["away"], norm_name(f["teams"]["away"]["name"])))

        best, best_s = None, 0.0
        for f in cands:
            s = score(f) + (0.25 if f["league"]["id"] in lids else 0.0)
            if s > best_s:
                best, best_s = f, s
        if best and best_s >= 1.35:
            matched.append((row, best, round(best_s, 2)))
        else:
            miss.append((row, round(best_s, 2) if best else 0))
    return matched, miss


# ---------------------------------------------------------------- 同步
def cmd_sync(args):
    bd = args.bd
    log(f"[{now_str()}] 抓票池…")
    pool = fetch_pool()
    write_json(DATA / "pool.json", pool)
    rows = [r for r in pool if r["businessDate"] == bd]
    log(f"  票池 {len(pool)} 场，业务日 {bd} 共 {len(rows)} 场")

    log("抓官方赛果历史…")
    end = datetime.date.fromisoformat(bd)
    begin = end - datetime.timedelta(days=args.history_days)
    hist = None
    for attempt in range(3):
        try:
            hist = fetch_results(begin.isoformat(), (end - datetime.timedelta(days=1)).isoformat())
            break
        except Exception as e:
            log(f"  赛果抓取失败({attempt + 1}/3): {e}")
            time.sleep(2)
    if hist:
        write_json(DATA / "history.json", hist)
        log(f"  赛果 {len(hist)} 场")
    else:
        hist = read_json(DATA / "history.json", []) or []
        log(f"  赛果抓取失败，沿用已有 history.json（{len(hist)} 场）")

    fixtures = []
    for d in sorted(set(r["date"] for r in rows)):
        try:
            j = apifb("/fixtures", {"date": d, "timezone": "Asia/Shanghai"})
        except Exception as e:
            log(f"    fixtures {d} 跳过: {e}")
            continue
        fixtures += j.get("response", [])
    log(f"  api-football fixtures {len(fixtures)}")

    matched, miss = fixture_candidates(rows, fixtures)
    log(f"  匹配 {len(matched)}/{len(rows)}")
    for r, s in miss:
        log(f"    未匹配: {r['num']} {r['league']} {r['home']} vs {r['away']} (score={s})")

    # 伤停（api-football 的 date 参数按 UTC 日）
    inj = []
    inj_dates = set()
    for _, f, _ in matched:
        dt = datetime.datetime.fromisoformat(f["fixture"]["date"])
        inj_dates.add(dt.astimezone(datetime.timezone.utc).date().isoformat())
    for d in sorted(inj_dates):
        try:
            inj += apifb("/injuries", {"date": d}).get("response", [])
        except Exception as e:
            log(f"    injuries {d} 失败: {e}")
    log(f"  伤停记录 {len(inj)}")

    out = []
    for row, f, s in matched:
        fid = f["fixture"]["id"]
        try:
            oj = apifb("/odds", {"fixture": fid})
        except Exception as e:
            log(f"    odds {row['num']} 失败: {e}")
            continue
        books = {}
        for item in oj.get("response", []):
            for bk in item.get("bookmakers", []):
                for bet in bk.get("bets", []):
                    if bet.get("id") == 1 or bet.get("name") in ("Match Winner", "1x2"):
                        d = {}
                        for v in bet.get("values", []):
                            val = v.get("value")
                            if val in ("Home", "1"):
                                d["H"] = float(v["odd"])
                            elif val in ("Draw", "X"):
                                d["D"] = float(v["odd"])
                            elif val in ("Away", "2"):
                                d["A"] = float(v["odd"])
                        if len(d) == 3:
                            books[bk["name"]] = d
        cons, per, sd = market_consensus(books)
        if not cons:
            o = row.get("odds") or {}
            if all(o.get(k) for k in ("H", "D", "A")):
                imp = [1.0 / float(o[k]) for k in ("H", "D", "A")]
                s_imp = sum(imp)
                cons = [x / s_imp for x in imp]
                log(f"    odds {row['num']} 无锐利赔率，回退官方去水")
            else:
                log(f"    odds {row['num']} 无锐利赔率且无官方胜平负，跳过")
                continue
        inj_h = [x for x in inj if x["fixture"]["id"] == fid and
                 x["team"]["id"] == f["teams"]["home"]["id"]]
        inj_a = [x for x in inj if x["fixture"]["id"] == fid and
                 x["team"]["id"] == f["teams"]["away"]["id"]]
        out.append({
            "num": row["num"], "league": row["league"], "home": row["home"], "away": row["away"],
            "date": row["date"], "time": row["time"], "businessDate": row["businessDate"],
            "official": row["odds"], "hhad": row["hhad"],
            "fixture_id": fid, "api_league": f["league"]["name"],
            "api_country": f["league"].get("country"),
            "api_home": f["teams"]["home"]["name"], "api_away": f["teams"]["away"]["name"],
            "venue": (f["fixture"].get("venue") or {}).get("name"),
            "referee": (f["fixture"].get("referee") or None),
            "match_score": s,
            "books": books, "per_book": per, "market": cons, "market_sd": sd,
            "injuries_home": [{"player": x["player"]["name"], "type": x["player"]["type"],
                               "reason": x["player"]["reason"]} for x in inj_h],
            "injuries_away": [{"player": x["player"]["name"], "type": x["player"]["type"],
                               "reason": x["player"]["reason"]} for x in inj_a],
        })
        log(f"    {row['num']} {row['home']} vs {row['away']} | 公司 {len(books)} | "
            f"市场 {None if not cons else [round(x, 3) for x in cons]}")

    if not out:
        log("  api-football 不可用（无匹配/无赔率），回退官方去水构建 matches（仅含开售胜平负的场次）")
        for row in rows:
            o = row.get("odds") or {}
            if not all(o.get(k) for k in ("H", "D", "A")):
                log(f"    跳过 {row['num']} {row['home']} vs {row['away']}（未开售胜平负）")
                continue
            imp = [1.0 / float(o[k]) for k in ("H", "D", "A")]
            s_imp = sum(imp)
            out.append({
                "num": row["num"], "league": row["league"], "home": row["home"], "away": row["away"],
                "date": row["date"], "time": row["time"], "businessDate": row["businessDate"],
                "official": o, "hhad": row.get("hhad"),
                "fixture_id": None, "api_league": "", "api_country": "",
                "api_home": row["home"], "api_away": row["away"], "venue": None, "referee": None,
                "match_score": None, "books": {}, "per_book": {},
                "market": [x / s_imp for x in imp], "market_sd": None,
                "market_source": "official_devig_fallback",
                "injuries_home": [], "injuries_away": [],
            })
    if not out:
        log("  无可用场次，保留原 matches 文件不变（不覆盖）")
    else:
        write_json(DATA / f"matches_{bd}.json", out)
    q, _ = _quota()
    log(f"[{now_str()}] 完成。api-football 今日已用 {q['count']}/{APIFB_DAILY_LIMIT}")
    return out


# ---------------------------------------------------------------- 官方历史特征
def build_team_history(hist):
    """从官方赛果建每队近况（注意：只覆盖竞彩开售过的比赛）"""
    by_team = {}
    for m in hist:
        try:
            hg, ag = [int(x) for x in (m.get("sectionsNo999") or "0:0").split(":")]
        except Exception:
            continue
        d = m.get("matchDate")
        h, a = m.get("homeTeam"), m.get("awayTeam")
        by_team.setdefault(h, []).append({"d": d, "gf": hg, "ga": ag, "res": m.get("winFlag"),
                                          "opp": a, "home": True})
        by_team.setdefault(a, []).append({"d": d, "gf": ag, "ga": hg, "res": m.get("winFlag"),
                                          "opp": h, "home": False})
    for t in by_team:
        by_team[t].sort(key=lambda x: x["d"])
    return by_team


def team_form(by_team, name, n=5):
    games = by_team.get(name, [])[-n:]
    if not games:
        return None
    pts = sum(3 if (g["res"] == "H") == g["home"] else (1 if g["res"] == "D" else 0) for g in games)
    return {"n": len(games), "pts": pts, "gf": sum(g["gf"] for g in games),
            "ga": sum(g["ga"] for g in games), "last": games[-1]["d"]}


# ---------------------------------------------------------------- 模型
def load_weights():
    w = dict(DEFAULT_WEIGHTS)
    saved = read_json(DATA / "weights.json")
    if saved:
        w.update(saved.get("weights", {}))
    return w


def model_predict(m, intel, weights, by_team=None):
    """
    市场共识为锚 + 因子修正 + LLM 情报修正（λ 收缩）

    概率在 CLR（centered log-ratio）空间做调整：
        base_i = ln(p_i)，adj 满足 Σadj = 0，p_model = softmax(base + adj)
    这样 adj 全 0 时 p_model 严格等于市场概率（softmax(ln p) = p）。
    注意不能用 logit：softmax(logit(p)) 会系统性放大高概率项（实测 60.1% -> 75.0%）。
    """
    market = m.get("market")
    if not market:
        return None
    base = [math.log(max(p, 1e-9)) for p in market]
    contrib = {"market": 0.0}

    # 伤停人数差（主队缺人少 -> 主队加分）
    ih, ia = len(m.get("injuries_home") or []), len(m.get("injuries_away") or [])
    contrib["injury"] = max(-0.15, min(0.15, weights.get("injury", 0.0) * 0.03 * (ia - ih)))

    # 休息天数差 / 近期战绩差
    contrib["rest"] = 0.0
    contrib["form"] = 0.0
    raw_factors = {"injury_diff": float(ia - ih), "rest_diff": None, "form_diff": None}
    if by_team:
        fh, fa = team_form(by_team, m["home"]), team_form(by_team, m["away"])
        if fh and fa:
            raw_factors["form_diff"] = float(fh["pts"] - fa["pts"])
            contrib["form"] = weights.get("form", 0.0) * 0.02 * (fh["pts"] - fa["pts"]) / 3.0
            if fh.get("last") and fa.get("last"):
                try:
                    dh = (datetime.date.fromisoformat(m["date"]) -
                          datetime.date.fromisoformat(fh["last"])).days
                    da = (datetime.date.fromisoformat(m["date"]) -
                          datetime.date.fromisoformat(fa["last"])).days
                    rd = max(-7, min(7, da - dh))
                    raw_factors["rest_diff"] = float(rd)
                    contrib["rest"] = weights.get("rest", 0.0) * 0.02 * rd
                except Exception:
                    pass

    # LLM 情报修正（强制零和，避免整体平移）
    llm = (intel or {}).get("logit_adj") or {}
    raw = [float(llm.get(k, 0.0) or 0.0) for k in OUTCOME_KEYS]
    raw = [max(-LLM_CAP, min(LLM_CAP, x)) for x in raw]
    mean_raw = sum(raw) / 3.0
    raw = [x - mean_raw for x in raw]
    lam = weights.get("llm", 0.5)
    contrib["llm"] = lam
    adj = [x * lam for x in raw]

    # 结构性因子统一为「主 vs 客」倾向 (+x, 0, -x)，天然零和
    tilt = contrib["injury"] + contrib["rest"] + contrib["form"]
    logits = [base[i] + adj[i] + (tilt if i == 0 else -tilt if i == 2 else 0.0)
              for i in range(3)]
    p = softmax3(logits)

    off = m.get("official") or {}
    ev = {}
    for i, k in enumerate(OUTCOME_KEYS):
        o = off.get(k)
        ev[k] = (p[i] * o - 1) if o else None

    return {
        "p_market": market, "p_model": p, "market_sd": m.get("market_sd"),
        "contrib": {k: round(v, 4) for k, v in contrib.items()},
        "llm_raw": raw, "ev": ev, "raw_factors": raw_factors,
        "divergence": max(abs(p[i] - market[i]) for i in range(3)),
    }


# ---------------------------------------------------------------- 选腿求解器
def solve_tickets(items, n_legs=8, max_per_league=3,
                  alphas=(0, 0.15, 0.3, 0.45, 0.6, 0.8, 1.0),
                  min_leg_odds=1.0, max_leg_odds=99.0, min_hit=0.002):
    """
    items: [{num, league, home, away, p:{H,D,A}, o:{H,D,A}}]

    效用 u = p * o^alpha：alpha=0 纯命中率，alpha=1 纯 EV。
    每条腿只押一个结果（单式，不做复式）。

    三类结构变体，供你挑：
      base   —— 不额外限制
      nofav  —— 排除赔率 < 1.35 的重热门（热门被逼平是 8串1 的主要死法）
      nohigh —— 排除赔率 > 4.5 的重冷（降低方差）
    min_hit 用来砍掉"赔率几万倍、命中率 0.00%"的退化方案。
    """
    variants = [
        ("base", lambda o: True),
        ("nofav", lambda o: o >= 1.35),
        ("nohigh", lambda o: o <= 4.5),
    ]
    tickets = {}
    for vname, keep in variants:
        for a in alphas:
            scored = []
            for it in items:
                best, best_u = None, -1
                for k in OUTCOME_KEYS:
                    p, o = it["p"][k], it["o"][k]
                    if p is None or o is None:
                        continue
                    if not (min_leg_odds <= o <= max_leg_odds) or not keep(o):
                        continue
                    u = p * (o ** a)
                    if u > best_u:
                        best, best_u = (k, p, o), u
                if best:
                    scored.append((best_u, it, best))
            scored.sort(key=lambda x: -x[0])
            legs, lg = [], {}
            for u, it, (k, p, o) in scored:
                if len(legs) >= n_legs:
                    break
                if lg.get(it["league"], 0) >= max_per_league:
                    continue
                lg[it["league"]] = lg.get(it["league"], 0) + 1
                legs.append({"num": it["num"], "league": it["league"], "home": it["home"],
                             "away": it["away"], "pick": k, "p": p, "o": o})
            if len(legs) < n_legs:
                continue
            hit = 1.0
            odds = 1.0
            for l in legs:
                hit *= l["p"]
                odds *= l["o"]
            if hit < min_hit:
                continue
            key = tuple(sorted((l["num"], l["pick"]) for l in legs))
            if key in tickets:
                continue
            tickets[key] = {"variant": vname, "alpha": a, "legs": legs,
                            "hit": hit, "odds": odds, "ev": hit * odds - 1}

    tl = list(tickets.values())
    front = []
    for t in tl:
        dominated = any((o["hit"] >= t["hit"] and o["ev"] >= t["ev"] and
                         (o["hit"] > t["hit"] or o["ev"] > t["ev"])) for o in tl)
        if not dominated:
            front.append(t)
    front.sort(key=lambda t: -t["hit"])
    return front, tl


# ---------------------------------------------------------------- 情报
def cmd_intel(args):
    matches = read_json(DATA / f"matches_{args.bd}.json", [])
    if not matches:
        log("先跑 sync")
        return
    tpl = []
    for m in matches:
        tpl.append({
            "num": m["num"], "league": m["league"], "home": m["home"], "away": m["away"],
            "kickoff": f"{m['date']} {m['time']}",
            "official_odds": m["official"],
            "market_prob": None if not m["market"] else
                {k: round(v, 4) for k, v in zip(OUTCOME_KEYS, m["market"])},
            "injuries_home": m["injuries_home"], "injuries_away": m["injuries_away"],
            "logit_adj": {"H": 0.0, "D": 0.0, "A": 0.0},
            "direction": "", "confidence": "", "basis": "", "risk": "",
            "verify": "", "conflict": "", "sources": [],
        })
    p = DATA / f"intel_{args.bd}.json"
    write_json(p, tpl)
    log(f"情报模板已写入 {p}（{len(tpl)} 场）")


def cmd_merge(args):
    """把 intel_part_*.json 合并成 intel_{bd}.json"""
    import glob
    tpl = read_json(DATA / f"intel_{args.bd}.json", []) or []
    merged = {}
    for p in sorted(glob.glob(str(DATA / "intel_part_*.json"))):
        for x in read_json(p, []) or []:
            merged[x["num"]] = x
    out = []
    for row in tpl:
        x = merged.get(row["num"])
        if not x:
            out.append(row)
            continue
        row.update({
            "direction": x.get("direction", ""), "confidence": x.get("confidence", ""),
            "basis": x.get("basis", ""), "risk": x.get("risk", ""),
            "verify": x.get("verify", ""), "conflict": x.get("conflict", ""),
            "logit_adj": x.get("logit_adj") or {"H": 0.0, "D": 0.0, "A": 0.0},
            "sources": x.get("sources") or [],
        })
        out.append(row)
    write_json(DATA / f"intel_{args.bd}.json", out)
    nz = [x for x in out if any(abs(v) > 1e-9 for v in (x.get("logit_adj") or {}).values())]
    log(f"合并 {len(merged)} 场 -> {DATA / f'intel_{args.bd}.json'}")
    log(f"非零修正 {len(nz)} 场：{[x['num'] for x in nz]}")
    log(f"来源链接合计 {sum(len(x.get('sources') or []) for x in out)} 个")


# ---------------------------------------------------------------- 构建
def cmd_build(args):
    bd = args.bd
    matches = read_json(DATA / f"matches_{bd}.json", [])
    if not matches:
        log("先跑 sync")
        return
    intel_list = read_json(DATA / f"intel_{bd}.json", []) or []
    intel = {x["num"]: x for x in intel_list}
    weights = load_weights()
    by_team = build_team_history(read_json(DATA / "history.json", []) or [])

    items, detail = [], []
    for m in matches:
        it = intel.get(m["num"], {})
        r = model_predict(m, it, weights, by_team)
        if not r:
            continue
        items.append({"num": m["num"], "league": m["league"], "home": m["home"], "away": m["away"],
                      "p": dict(zip(OUTCOME_KEYS, r["p_model"])), "o": m["official"]})
        detail.append({**{k: m[k] for k in ("num", "league", "home", "away", "date", "time",
                                            "official", "books", "injuries_home", "injuries_away",
                                            "venue", "referee", "api_league", "api_country")},
                       "p_market": r["p_market"], "p_model": r["p_model"], "market_sd": r["market_sd"],
                       "ev": r["ev"], "contrib": r["contrib"], "llm_raw": r["llm_raw"],
                       "raw_factors": r["raw_factors"], "divergence": r["divergence"],
                       "intel": {k: it.get(k) for k in ("direction", "confidence", "basis", "risk",
                                                        "verify", "conflict", "sources")},
                       "form_home": team_form(by_team, m["home"]),
                       "form_away": team_form(by_team, m["away"])})

    front, allt = solve_tickets(items, n_legs=args.legs, max_per_league=args.max_per_league)

    ledger = read_json(DATA / "ledger.json", []) or []
    ledger = [x for x in ledger if x.get("businessDate") != bd]
    for d in detail:
        ledger.append({
            "businessDate": bd, "num": d["num"], "home": d["home"], "away": d["away"],
            "p_market": d["p_market"], "p_model": d["p_model"],
            "official": d["official"], "contrib": d["contrib"],
            "raw_factors": d["raw_factors"],
            "llm_used": any(abs(x) > 1e-9 for x in d["llm_raw"]),
            "intel": d["intel"], "created": now_str(), "settled": None,
        })
    write_json(DATA / "ledger.json", ledger)

    payload = {"businessDate": bd, "generated": now_str(), "weights": weights,
               "matches": detail, "tickets_front": front, "tickets_all": allt}
    write_json(DATA / f"build_{bd}.json", payload)
    (DATA / f"jc_{bd}.html").write_text(render_html(payload), encoding="utf-8")
    log(f"生成 {DATA / f'jc_{bd}.html'}")
    log(f"候选方案 {len(allt)} 个，Pareto 前沿 {len(front)} 个：")
    for i, t in enumerate(front, 1):
        legs = " ".join(f"{l['num']}{OUTCOME_CN[l['pick']]}" for l in t["legs"])
        log(f"  方案{i} [{t['variant']}/α{t['alpha']}] 命中率 {t['hit']*100:.2f}%  "
            f"赔率 {t['odds']:.1f}  EV {t['ev']*100:+.1f}%  | {legs}")


# ---------------------------------------------------------------- 结算
def cmd_settle(args):
    bd = args.bd
    ledger = read_json(DATA / "ledger.json", []) or []
    rows = [x for x in ledger if x.get("businessDate") == bd and not x.get("settled")]
    if not rows:
        log("没有待结算记录")
        return
    end = (datetime.date.fromisoformat(bd) + datetime.timedelta(days=2)).isoformat()
    hist = fetch_results(bd, end)
    res = {m["matchNumStr"]: m for m in hist}
    settled = 0
    for r in rows:
        m = res.get(r["num"])
        if not m or m.get("winFlag") not in ("H", "D", "A"):
            continue
        idx = OUTCOME_KEYS.index(m["winFlag"])
        r["settled"] = {"winFlag": m["winFlag"], "score": m.get("sectionsNo999"),
                        "brier_model": brier(r["p_model"], idx),
                        "brier_market": brier(r["p_market"], idx)}
        settled += 1
    write_json(DATA / "ledger.json", ledger)
    log(f"结算 {settled}/{len(rows)} 场")

    done = [x for x in ledger if x.get("settled")]

    def stats(sel):
        s = [x for x in done if sel(x)]
        if not s:
            return None
        bm = sum(x["settled"]["brier_model"] for x in s) / len(s)
        bk = sum(x["settled"]["brier_market"] for x in s) / len(s)
        return {"n": len(s), "brier_model": round(bm, 5), "brier_market": round(bk, 5),
                "delta": round(bm - bk, 5)}

    report = {"all": stats(lambda x: True), "llm_used": stats(lambda x: x.get("llm_used"))}

    # 候选因子消融：对每个因子扫一遍权重，看 Brier 相对纯市场锚的变化。
    # 候选因子不需要"已被启用"——这正是为了判断该不该启用。
    ablation = {}
    for fname, key, scale in (("injury", "injury_diff", 0.03),
                              ("rest", "rest_diff", 0.02),
                              ("form", "form_diff", 0.02)):
        pool = [x for x in done if (x.get("raw_factors") or {}).get(key) is not None]
        if len(pool) < 30:
            ablation[fname] = {"n": len(pool), "note": "样本不足 30，不评估"}
            continue
        base = sum(x["settled"]["brier_market"] for x in pool) / len(pool)
        curve = {}
        for w in (0.0, 0.25, 0.5, 1.0, 2.0):
            tot = 0.0
            for x in pool:
                v = x["raw_factors"][key] / (3.0 if fname == "form" else 1.0)
                tilt = max(-0.15, min(0.15, w * scale * v))
                pm = x["p_market"]
                lg = [math.log(max(pm[0], 1e-9)) + tilt, math.log(max(pm[1], 1e-9)),
                      math.log(max(pm[2], 1e-9)) - tilt]
                tot += brier(softmax3(lg), OUTCOME_KEYS.index(x["settled"]["winFlag"]))
            curve[str(w)] = round(tot / len(pool) - base, 5)
        best_w = min(curve, key=lambda k: curve[k])
        ablation[fname] = {"n": len(pool), "brier_delta_by_weight": curve,
                           "best_weight": float(best_w), "best_delta": curve[best_w],
                           "verdict": ("有预测力，建议启用" if curve[best_w] < -0.002
                                       else "无预测力，建议保持 0")}

    log("=== 结算与进化报告 ===")
    log(json.dumps(report, ensure_ascii=False, indent=1))
    log("--- 候选因子消融（Brier 相对纯市场锚，负数=更好）---")
    log(json.dumps(ablation, ensure_ascii=False, indent=1))

    w = load_weights()
    sugg = {}
    llm = report["llm_used"]
    if llm and llm["n"] >= 20:
        if llm["delta"] > 0.002:
            sugg["llm"] = round(max(0.0, w["llm"] - 0.1), 2)
            sugg["_llm_reason"] = f"LLM 修正反而变差 {llm['delta']:+.4f}，建议降 λ"
        elif llm["delta"] < -0.002:
            sugg["llm"] = round(min(1.0, w["llm"] + 0.1), 2)
            sugg["_llm_reason"] = f"LLM 修正有效 {llm['delta']:+.4f}，建议升 λ"
    for fname, a in ablation.items():
        if a.get("verdict", "").startswith("有预测力"):
            sugg[fname] = a["best_weight"]
    write_json(DATA / "weights_report.json", {"report": report, "ablation": ablation,
                                             "suggest": sugg, "current": w, "at": now_str()})
    if sugg:
        log("权重建议（需你确认后才生效，不会自动改）：", sugg)


# ---------------------------------------------------------------- HTML
def render_html(payload):
    return HTML_TPL.replace("__DATA__", json.dumps(payload, ensure_ascii=False))


HTML_TPL = r"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>竞彩 8串1 选腿台</title>
<style>
:root{--bg:#0f1218;--card:#171b24;--line:#262c3a;--fg:#e6e9ef;--dim:#8b93a5;--acc:#4c9aff;--ok:#3fb950;--warn:#d29922;--bad:#f85149}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
header{padding:14px 18px;border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}
h1{font-size:16px;margin:0;font-weight:600}
.meta{color:var(--dim);font-size:12px}
.wrap{display:grid;grid-template-columns:1fr 340px;gap:16px;padding:16px;align-items:start}
@media(max-width:1000px){.wrap{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin-bottom:10px}
.mhead{display:flex;justify-content:space-between;gap:10px;align-items:baseline;flex-wrap:wrap}
.mtitle{font-weight:600}
.tag{font-size:11px;padding:1px 6px;border-radius:4px;border:1px solid var(--line);color:var(--dim)}
.tag.flag{border-color:var(--warn);color:var(--warn)}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}
.opt{border:1px solid var(--line);border-radius:8px;padding:8px;cursor:pointer;background:#12151d;transition:.12s}
.opt:hover{border-color:var(--acc)}
.opt.sel{border-color:var(--acc);background:#13233a}
.opt .k{font-size:12px;color:var(--dim)}
.opt .p{font-size:18px;font-weight:600}
.opt .o{font-size:12px;color:var(--dim)}
.row{display:flex;gap:14px;flex-wrap:wrap;margin-top:8px;font-size:12px;color:var(--dim)}
.row b{color:var(--fg);font-weight:600}
.pos{color:var(--ok)}.neg{color:var(--bad)}
.intel{margin-top:8px;padding-top:8px;border-top:1px dashed var(--line);font-size:12.5px}
.intel div{margin:3px 0}
.src a{color:var(--acc);text-decoration:none;margin-right:8px}
aside{position:sticky;top:12px}
.ticket .leg{display:flex;justify-content:space-between;gap:8px;padding:5px 0;border-bottom:1px solid var(--line);font-size:13px}
.ticket .leg:last-child{border-bottom:none}
button{background:var(--acc);color:#fff;border:none;border-radius:6px;padding:7px 12px;cursor:pointer;font-size:13px}
button.ghost{background:transparent;border:1px solid var(--line);color:var(--fg)}
.presets button{display:block;width:100%;text-align:left;margin-bottom:6px;background:#12151d;border:1px solid var(--line);color:var(--fg)}
.presets button:hover{border-color:var(--acc)}
.small{font-size:12px;color:var(--dim)}
</style></head><body>
<header>
  <h1>竞彩 8串1 选腿台</h1>
  <span class="meta" id="meta"></span>
</header>
<div class="wrap">
  <main id="list"></main>
  <aside>
    <div class="card">
      <div class="mtitle">候选方案（点选载入）</div>
      <div class="presets" id="presets"></div>
      <div class="small">α=0 纯命中率，α=1 纯期望值。均为单式，每场只押一个结果。</div>
    </div>
    <div class="card ticket">
      <div class="mtitle">我的 8串1 <span class="small" id="cnt"></span></div>
      <div id="legs"></div>
      <div class="row"><span>合计赔率 <b id="to"></b></span><span>命中率 <b id="th"></b></span><span>EV <b id="te"></b></span></div>
      <div style="margin-top:10px;display:flex;gap:8px">
        <button id="copy">复制方案</button><button class="ghost" id="clear">清空</button>
      </div>
    </div>
  </aside>
</div>
<script>
const D = __DATA__;
const CN = {H:"胜",D:"平",A:"负"};
const sel = {};
const pct = x => (x*100).toFixed(1)+"%";
document.getElementById('meta').textContent =
  `业务日 ${D.businessDate} · 生成于 ${D.generated} · ${D.matches.length} 场 · 权重 ${JSON.stringify(D.weights)}`;

function card(m){
  const el = document.createElement('div'); el.className='card';
  const flag = m.divergence >= 0.05;
  const market = m.p_market ? m.p_market.map(p=>pct(p)).join(' / ') : '-';
  const sd = m.market_sd ? m.market_sd.map(x=>(x*100).toFixed(1)+'%').join(' / ') : '-';
  const books = Object.keys(m.books||{}).length;
  el.innerHTML = `
    <div class="mhead">
      <div class="mtitle">${m.num} ${m.league} · ${m.home} vs ${m.away}</div>
      <div><span class="tag">${m.date} ${m.time}</span>
        ${m.api_country?`<span class="tag">${m.api_country}·${m.api_league}</span>`:''}
        ${flag?'<span class="tag flag">模型与市场分歧大</span>':''}</div>
    </div>
    <div class="row">
      <span>市场去水 <b>${market}</b></span>
      <span>公司离散 <b>${sd}</b></span>
      <span>公司数 <b>${books}</b></span>
      ${m.referee?`<span>裁判 <b>${m.referee}</b></span>`:''}
    </div>
    <div class="grid">
      ${['H','D','A'].map((k,i)=>{
        const p=m.p_model[i], o=m.official[k], ev=m.ev[k];
        const evc = ev==null?'':(ev>=0?'pos':'neg');
        return `<div class="opt" data-num="${m.num}" data-k="${k}">
          <div class="k">${CN[k]}</div>
          <div class="p">${pct(p)}</div>
          <div class="o">官方 ${o??'-'} · EV <span class="${evc}">${ev==null?'-':(ev*100).toFixed(1)+'%'}</span></div>
        </div>`}).join('')}
    </div>
    <div class="row">
      <span>伤停 主 <b>${(m.injuries_home||[]).length}</b> / 客 <b>${(m.injuries_away||[]).length}</b></span>
      ${m.form_home?`<span>主近况 <b>${m.form_home.n}场${m.form_home.pts}分</b></span>`:''}
      ${m.form_away?`<span>客近况 <b>${m.form_away.n}场${m.form_away.pts}分</b></span>`:''}
      <span>修正 <b>LLM ${m.llm_raw.map(x=>x.toFixed(2)).join('/')}</b></span>
    </div>
    ${(m.injuries_home||[]).length||(m.injuries_away||[]).length?`<div class="row"><span>主缺: ${(m.injuries_home||[]).map(x=>x.player+'('+x.reason+')').join('、')||'无'}</span></div>
      <div class="row"><span>客缺: ${(m.injuries_away||[]).map(x=>x.player+'('+x.reason+')').join('、')||'无'}</span></div>`:''}
    ${m.intel&&(m.intel.direction||m.intel.basis)?`<div class="intel">
      ${m.intel.direction?`<div><b>方向：</b>${m.intel.direction} ${m.intel.confidence?`<span class="tag">信心 ${m.intel.confidence}</span>`:''}</div>`:''}
      ${m.intel.basis?`<div><b>依据：</b>${m.intel.basis}</div>`:''}
      ${m.intel.risk?`<div><b>风险：</b>${m.intel.risk}</div>`:''}
      ${m.intel.verify?`<div><b>临场核验：</b>${m.intel.verify}</div>`:''}
      ${m.intel.conflict?`<div style="color:var(--warn)"><b>数据冲突：</b>${m.intel.conflict}</div>`:''}
      ${(m.intel.sources||[]).length?`<div class="src">${m.intel.sources.map(s=>`<a href="${s.url||s}" target="_blank" rel="noopener">${s.title||s}</a>`).join('')}</div>`:''}
    </div>`:''}
  `;
  return el;
}

function render(){
  const list=document.getElementById('list'); list.innerHTML='';
  D.matches.forEach(m=>list.appendChild(card(m)));
  document.querySelectorAll('.opt').forEach(o=>o.onclick=()=>{
    const n=o.dataset.num,k=o.dataset.k;
    if(sel[n]===k) delete sel[n]; else sel[n]=k;
    renderTicket(); markSel();
  });
  markSel(); renderTicket();
}
function markSel(){document.querySelectorAll('.opt').forEach(o=>{
  o.classList.toggle('sel', sel[o.dataset.num]===o.dataset.k);});}

function renderTicket(){
  const legs=document.getElementById('legs'); legs.innerHTML='';
  const nums=Object.keys(sel);
  let odds=1,hit=1;
  nums.forEach(n=>{
    const m=D.matches.find(x=>x.num===n); const i=['H','D','A'].indexOf(sel[n]);
    const p=m.p_model[i], o=m.official[sel[n]];
    odds*=o; hit*=p;
    const d=document.createElement('div'); d.className='leg';
    d.innerHTML=`<span>${n} ${m.home}vs${m.away} <b>${CN[sel[n]]}</b></span><span class="small">${pct(p)} × ${o}</span>`;
    legs.appendChild(d);
  });
  document.getElementById('cnt').textContent=`(${nums.length}/8)`;
  document.getElementById('to').textContent=nums.length?odds.toFixed(2):'-';
  document.getElementById('th').textContent=nums.length?pct(hit):'-';
  const ev=hit*odds-1; const te=document.getElementById('te');
  te.textContent=nums.length?(ev*100).toFixed(1)+'%':'-'; te.className=ev>=0?'pos':'neg';
  window._ticket={nums,sel,odds,hit,ev};
}
document.getElementById('clear').onclick=()=>{for(const k in sel)delete sel[k];renderTicket();markSel();};
document.getElementById('copy').onclick=()=>{
  const t=window._ticket||{};
  const txt=(t.nums||[]).map(n=>{const m=D.matches.find(x=>x.num===n);
    return `${n} ${m.home}vs${m.away} ${CN[t.sel[n]]}`;}).join('\n')
    +`\n合计赔率 ${t.odds?.toFixed(2)} 命中率 ${pct(t.hit||0)} EV ${((t.ev||0)*100).toFixed(1)}%`;
  navigator.clipboard.writeText(txt).then(()=>alert('已复制'));
};

const pres=document.getElementById('presets');
(D.tickets_front||[]).forEach((t,i)=>{
  const b=document.createElement('button');
  b.innerHTML=`方案${i+1} · 命中率 ${pct(t.hit)} · 赔率 ${t.odds.toFixed(1)} · EV ${(t.ev*100).toFixed(1)}%<br>
    <span class="small">${t.legs.map(l=>l.num+CN[l.pick]).join(' ')}</span>`;
  b.onclick=()=>{for(const k in sel)delete sel[k];
    t.legs.forEach(l=>sel[l.num]=l.pick); renderTicket(); markSel();};
  pres.appendChild(b);
});
render();
</script></body></html>
"""


# ---------------------------------------------------------------- CLI
def cmd_pool(args):
    for r in fetch_pool():
        o = r["odds"]
        log(f"{r['businessDate']} {r['num']} {r['league']:4s} {r['home']} vs {r['away']} "
            f"{r['date']} {r['time']} | {o['H']} {o['D']} {o['A']}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pool")
    for name in ("sync", "intel", "merge", "build", "settle"):
        p = sub.add_parser(name)
        p.add_argument("--bd", required=True, help="业务日 YYYY-MM-DD")
        p.add_argument("--history-days", type=int, default=90)
        p.add_argument("--legs", type=int, default=8)
        p.add_argument("--max-per-league", type=int, default=3)
    args = ap.parse_args()
    {"pool": cmd_pool, "sync": cmd_sync, "intel": cmd_intel, "merge": cmd_merge,
     "build": cmd_build, "settle": cmd_settle}[args.cmd](args)


if __name__ == "__main__":
    main()
