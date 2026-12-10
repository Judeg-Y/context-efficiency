"""8串1 选腿求解器

算法基础：EV = ∏(p̂ᵢ·SPᵢ) 取 log 后可加 → 每场独立取最优，再取 top-n 即全局最优。
复杂度 O(场次×选项)，无需枚举 C(M,8)×6^8（Kelly 外积定理在单张票上的体现）。
模式（score = log p̂ + λ·log SP）：
    λ=1 → EV 最大      λ=0 → 命中率最大      λ∈(0,1) → 前沿（SP 下限约束的拉格朗日对偶）
复式：每场同一玩法内多选（规则禁止同场不同玩法串关），成本 2×∏kᵢ，DP 求解。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

MAX_PAYOUT = 5_000_000.0
UNIT_PRICE = 2.0
ALLOWED_POOLS = ("had", "hhad")


@dataclass
class Leg:
    num: str
    match_id: int
    label: str
    pool: str
    sp: float
    p_hat: float
    p_official: float
    ev: float
    kickoff: str
    intel: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"num": self.num, "match_id": self.match_id, "label": self.label, "pool": self.pool,
                "sp": self.sp, "p_hat": round(self.p_hat, 4), "p_official": round(self.p_official, 4),
                "ev": round(self.ev, 4), "kickoff": self.kickoff, "intel": self.intel}


@dataclass
class Ticket:
    mode: str
    legs: list[Leg]
    multi: dict = field(default_factory=dict)
    notes: int = 1
    note: str = ""

    @property
    def _sets(self) -> list[list]:
        return [(self.multi or {}).get(l.num) or [l] for l in self.legs]

    @property
    def sp(self) -> float:
        return math.prod(l.sp for l in self.legs)

    @property
    def sp_max(self) -> float:
        return math.prod(max(o.sp for o in s) for s in self._sets)

    @property
    def p_hit(self) -> float:
        return math.prod(sum(o.p_hat for o in s) for s in self._sets)

    @property
    def cost(self) -> float:
        return self.notes * UNIT_PRICE

    @property
    def payout(self) -> float:
        return self.sp_max * UNIT_PRICE

    @property
    def expected_payout(self) -> float:
        return UNIT_PRICE * math.prod(sum(o.p_hat * o.sp for o in s) for s in self._sets)

    @property
    def ev_return(self) -> float:
        return self.expected_payout / self.cost

    @property
    def roi(self) -> float:
        return self.ev_return - 1

    def as_dict(self) -> dict:
        return {"mode": self.mode, "legs": [l.as_dict() for l in self.legs],
                "multi": {k: [x.label for x in v] for k, v in (self.multi or {}).items()},
                "notes": self.notes, "sp": round(self.sp, 3), "sp_max": round(self.sp_max, 3),
                "p_hit": round(self.p_hit, 6), "cost": self.cost, "payout": round(self.payout, 2),
                "expected_payout": round(self.expected_payout, 2), "roi": round(self.roi, 4),
                "note": self.note}


def validate(ticket: Ticket, n_legs: int = 8) -> list[str]:
    """竞彩规则校验，返回违规列表（空 = 合规）"""
    errs = []
    if len(ticket.legs) != n_legs:
        errs.append(f"腿数 {len(ticket.legs)} ≠ {n_legs}")
    ids = [l.match_id for l in ticket.legs]
    if len(set(ids)) != len(ids):
        errs.append("同一场比赛出现多次（规则禁止同场串关）")
    for l in ticket.legs:
        if l.pool not in ALLOWED_POOLS:
            errs.append(f"{l.num} 玩法 {l.pool} 不允许用于 {n_legs}串1")
    for num, opts in (ticket.multi or {}).items():
        if len({o.pool for o in opts}) > 1:
            errs.append(f"{num} 复式跨越多个玩法（规则禁止）")
    if ticket.payout > MAX_PAYOUT:
        errs.append(f"单票奖金 {ticket.payout:.0f} 超过封顶 {MAX_PAYOUT:.0f}")
    return errs


def candidates(matches, n_legs: int = 8) -> list[tuple]:
    return [(m, [o for o in m.options if o.pool in ALLOWED_POOLS and o.sp > 1.0])
            for m in matches if m.sellable and any(o.pool in ALLOWED_POOLS for o in m.options)]


def _score(o, lam: float) -> float:
    return math.log(o.p_hat) + lam * math.log(o.sp)


def _best(opts, lam: float, p_min: float):
    pool = [o for o in opts if o.p_hat >= p_min] or opts
    return max(pool, key=lambda o: _score(o, lam))


def solve_single(cands, n_legs=8, lam=1.0, p_min=0.0, mode="") -> Ticket | None:
    if len(cands) < n_legs:
        return None
    scored = sorted(((_score(_best(opts, lam, p_min), lam), m, _best(opts, lam, p_min))
                     for m, opts in cands), key=lambda x: -x[0])
    legs = [Leg(num=m.num, match_id=m.match_id, label=o.label, pool=o.pool, sp=o.sp,
                p_hat=o.p_hat, p_official=o.p_official, ev=o.ev, kickoff=m.kickoff, intel=o.intel)
            for _, m, o in scored[:n_legs]]
    return Ticket(mode=mode or f"lam={lam}", legs=legs)


def frontier(cands, n_legs=8, p_min=0.0, steps=21) -> list[Ticket]:
    seen, out = set(), []
    for i in range(steps):
        lam = i / (steps - 1)
        t = solve_single(cands, n_legs, lam, p_min, mode=f"frontier lam={lam:.2f}")
        if not t:
            continue
        key = tuple(sorted((l.num, l.label) for l in t.legs))
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def solve_multi(cands, n_legs=8, max_notes=64, p_min=0.0, max_k=3, objective="hit") -> Ticket | None:
    """复式 DP。objective='ev' 时负 EV 必退化为单选；'hit' 用钱换命中率（推荐）"""
    if len(cands) < n_legs:
        return None
    per_match = []
    for m, opts in cands:
        choices, by_pool = {}, {}
        for o in opts:
            if o.p_hat >= p_min:
                by_pool.setdefault(o.pool, []).append(o)
        for pool, po in by_pool.items():
            po.sort(key=lambda o: -(o.p_hat * o.sp) if objective == "ev" else -o.p_hat)
            for k in range(1, min(max_k, len(po)) + 1):
                sub = po[:k]
                val = (sum(o.p_hat * o.sp for o in sub) / k) if objective == "ev" \
                    else sum(o.p_hat for o in sub)
                if k not in choices or val > choices[k][0]:
                    choices[k] = (val, sub)
        if choices:
            per_match.append((m, choices))
    if len(per_match) < n_legs:
        return None
    dp: dict[tuple[int, int], tuple[float, list]] = {(0, 1): (0.0, [])}
    for m, choices in per_match:
        nxt = dict(dp)
        for (cnt, notes), (val, rec) in dp.items():
            for k, (v, sub) in choices.items():
                nn = notes * k
                if nn > max_notes or cnt + 1 > n_legs:
                    continue
                key = (cnt + 1, nn)
                nv = val + math.log(v)
                if key not in nxt or nv > nxt[key][0]:
                    nxt[key] = (nv, rec + [(m, sub)])
        dp = nxt
    best = max(((v, rec, notes) for (cnt, notes), (v, rec) in dp.items() if cnt == n_legs),
               key=lambda x: x[0], default=None)
    if not best:
        return None
    _, rec, notes = best
    legs, multi = [], {}
    for m, sub in rec:
        legs.append(Leg(num=m.num, match_id=m.match_id, label=sub[0].label, pool=sub[0].pool,
                        sp=sub[0].sp, p_hat=sub[0].p_hat, p_official=sub[0].p_official,
                        ev=sub[0].ev, kickoff=m.kickoff, intel=sub[0].intel))
        if len(sub) > 1:
            multi[m.num] = sub
    return Ticket(mode=f"multi {objective} max_notes={max_notes}", legs=legs, multi=multi, notes=notes)


@dataclass
class Gate:
    passed: bool
    reasons: list[str]
    warnings: list[str]


def gate(ticket: Ticket | None, cands, n_legs=8, ev_min=0.10, p_hit_min=0.008,
         lead_minutes=60, now=None) -> Gate:
    import datetime as _dt
    reasons, warns = [], []
    if ticket is None or len(cands) < n_legs:
        return Gate(False, [f"候选场次不足 {n_legs}（当前 {len(cands)}）"], warns)
    reasons += [f"规则违规: {e}" for e in validate(ticket, n_legs)]
    if ticket.roi < ev_min:
        reasons.append(f"整票 EV {ticket.roi:+.1%} < 门槛 {ev_min:+.1%}")
    if ticket.p_hit < p_hit_min:
        reasons.append(f"命中率 {ticket.p_hit:.3%} < 下限 {p_hit_min:.3%}")
    now = now or _dt.datetime.now()
    try:
        earliest = min(ticket.legs, key=lambda l: l.kickoff)
        lead = (_dt.datetime.fromisoformat(earliest.kickoff) - now).total_seconds() / 60
        if lead < lead_minutes:
            reasons.append(f"最早场次 {earliest.num} 距开赛仅 {lead:.0f} 分钟")
    except ValueError:
        warns.append("开赛时间解析失败，跳过停售检查")
    if ticket.payout > MAX_PAYOUT * 0.9:
        warns.append(f"奖金 {ticket.payout:.0f} 接近封顶")
    return Gate(not reasons, reasons, warns)
