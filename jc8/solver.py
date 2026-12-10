"""8串1 选腿求解器。

算法基础（为什么不用枚举）：
    串关期望 EV = ∏(p̂ᵢ·SPᵢ)，取 log 后是可加的：Σ log(p̂ᵢ·SPᵢ)。
    每场只能选一个选项，因此**每场独立取最优**再从候选里取 top-n 即为全局最优，
    复杂度 O(场次 × 选项)，无需枚举 C(M,8)×6^8。
    这正是 Kelly 外积定理（arXiv 2603.26620）在单张票上的体现。

三种模式（λ 统一参数化，score = log p̂ + λ·log SP）：
    λ=1  → EV 最大：max ∏(p̂·SP)
    λ=0  → 命中率最大：max ∏p̂
    λ∈(0,1) → 命中率/赔付前沿（拉格朗日松弛，SP 下限约束的对偶）
复式：每场可在**同一玩法内**多选（规则禁止同场不同玩法串关），
    单场价值 = (Σ_{j∈S} p̂ⱼ·SPⱼ)/|S|，成本 = 2×∏kᵢ，用 DP 在注数上限内求解。
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

MAX_PAYOUT = 5_000_000.0   # 单张彩票封顶
UNIT_PRICE = 2.0           # 每注 2 元
ALLOWED_POOLS = ("had", "hhad")  # 8串1 只允许胜平负 / 让球胜平负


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
        return {"num": self.num, "match_id": self.match_id, "label": self.label,
                "pool": self.pool, "sp": self.sp, "p_hat": round(self.p_hat, 4),
                "p_official": round(self.p_official, 4), "ev": round(self.ev, 4),
                "kickoff": self.kickoff, "intel": self.intel}


@dataclass
class Ticket:
    mode: str
    legs: list[Leg]
    multi: dict = field(default_factory=dict)   # {num: [labels]} 复式
    notes: int = 1
    note: str = ""

    @property
    def _sets(self) -> list[list]:
        """每场的选项集合（复式为多个，单选为 1 个）"""
        out = []
        for l in self.legs:
            ks = (self.multi or {}).get(l.num)
            out.append(ks if ks else [l])
        return out

    @property
    def sp(self) -> float:
        """主选连乘 SP（复式时为各场首选的连乘，仅用于展示）"""
        return math.prod(l.sp for l in self.legs)

    @property
    def sp_max(self) -> float:
        return math.prod(max(o.sp for o in s) for s in self._sets)

    @property
    def p_hit(self) -> float:
        """全中概率：每场至少命中一个所选选项"""
        return math.prod(sum(o.p_hat for o in s) for s in self._sets)

    @property
    def cost(self) -> float:
        return self.notes * UNIT_PRICE

    @property
    def payout(self) -> float:
        """命中时最大奖金（用于封顶校验）"""
        return self.sp_max * UNIT_PRICE

    @property
    def expected_payout(self) -> float:
        """期望奖金 = 2 × ∏(Σ_j p̂ⱼ·SPⱼ)"""
        return UNIT_PRICE * math.prod(sum(o.p_hat * o.sp for o in s) for s in self._sets)

    @property
    def ev_return(self) -> float:
        """期望回报倍数（1.0 = 打平），复式已按注数摊薄"""
        return self.expected_payout / self.cost

    @property
    def roi(self) -> float:
        return self.ev_return - 1

    def as_dict(self) -> dict:
        return {"mode": self.mode, "legs": [l.as_dict() for l in self.legs],
                "multi": {k: [x.label for x in v] for k, v in (self.multi or {}).items()},
                "notes": self.notes, "sp": round(self.sp, 3), "sp_max": round(self.sp_max, 3),
                "p_hit": round(self.p_hit, 6), "cost": self.cost,
                "payout": round(self.payout, 2), "expected_payout": round(self.expected_payout, 2),
                "roi": round(self.roi, 4), "note": self.note}


# ------------------------- 规则校验 -------------------------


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
    # 复式：同一场必须同一玩法
    for num, opts in (ticket.multi or {}).items():
        pools = {o.pool for o in opts}
        if len(pools) > 1:
            errs.append(f"{num} 复式跨越多个玩法（规则禁止同场不同玩法串关）")
    if ticket.payout > MAX_PAYOUT:
        errs.append(f"单票奖金 {ticket.payout:.0f} 超过封顶 {MAX_PAYOUT:.0f}")
    return errs


# ------------------------- 候选构建 -------------------------


def candidates(matches, n_legs: int = 8) -> list[tuple]:
    """过滤出可用于 n串1 的场次及其选项"""
    out = []
    for m in matches:
        if not m.sellable:
            continue
        opts = [o for o in m.options if o.pool in ALLOWED_POOLS and o.sp > 1.0]
        if not opts:
            continue
        out.append((m, opts))
    return out


def _score(o, lam: float) -> float:
    return math.log(o.p_hat) + lam * math.log(o.sp)


def _best_option(opts, lam: float, p_min: float = 0.0):
    pool = [o for o in opts if o.p_hat >= p_min] or opts
    return max(pool, key=lambda o: _score(o, lam))


# ------------------------- 求解 -------------------------


def solve_single(cands, n_legs: int = 8, lam: float = 1.0, p_min: float = 0.0,
                 mode: str = "") -> Ticket | None:
    """单选模式：每场独立取最优，再取 top-n。λ=1 EV最大，λ=0 命中率最大"""
    if len(cands) < n_legs:
        return None
    scored = []
    for m, opts in cands:
        o = _best_option(opts, lam, p_min)
        scored.append((_score(o, lam), m, o))
    scored.sort(key=lambda x: -x[0])
    legs = [Leg(num=m.num, match_id=m.match_id, label=o.label, pool=o.pool, sp=o.sp,
                p_hat=o.p_hat, p_official=o.p_official, ev=o.ev, kickoff=m.kickoff,
                intel=o.intel)
            for _, m, o in scored[:n_legs]]
    return Ticket(mode=mode or f"lam={lam}", legs=legs)


def frontier(cands, n_legs: int = 8, p_min: float = 0.0, steps: int = 21) -> list[Ticket]:
    """命中率/赔付前沿：扫描 λ∈[0,1]，去重后返回"""
    seen, out = set(), []
    for i in range(steps):
        lam = i / (steps - 1)
        t = solve_single(cands, n_legs, lam, p_min, mode=f"frontier lam={lam:.2f}")
        if not t:
            continue
        key = tuple(sorted((l.num, l.label) for l in t.legs))
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def solve_multi(cands, n_legs: int = 8, max_notes: int = 64, p_min: float = 0.0,
                max_k: int = 3, objective: str = "hit") -> Ticket | None:
    """复式模式：每场同一玩法内多选，DP 在注数上限内求解。

    objective='ev' : 单场价值 = (Σ top-k p̂·SP)/k  —— 复式不改变期望，负 EV 时必退化为 k=1
    objective='hit': 单场价值 = Σ top-k p̂          —— 用钱换命中率（推荐）
    成本 = 2 × ∏kᵢ 元，命中时只中 1 注组合。
    """
    if len(cands) < n_legs:
        return None
    per_match = []
    for m, opts in cands:
        choices = {}
        by_pool: dict[str, list] = {}
        for o in opts:
            if o.p_hat >= p_min:
                by_pool.setdefault(o.pool, []).append(o)
        for pool, po in by_pool.items():
            po.sort(key=lambda o: -(o.p_hat * o.sp) if objective == "ev" else -o.p_hat)
            for k in range(1, min(max_k, len(po)) + 1):
                sub = po[:k]
                if objective == "ev":
                    val = sum(o.p_hat * o.sp for o in sub) / k
                else:
                    val = sum(o.p_hat for o in sub)
                if k not in choices or val > choices[k][0]:
                    choices[k] = (val, sub)
        if choices:
            per_match.append((m, choices))
    if len(per_match) < n_legs:
        return None

    # DP: 状态 (已选场数, 注数) -> (最优 log 价值, 选择记录)
    dp: dict[tuple[int, int], tuple[float, list]] = {(0, 1): (0.0, [])}
    for idx, (m, choices) in enumerate(per_match):
        nxt: dict[tuple[int, int], tuple[float, list]] = {}
        for (cnt, notes), (val, rec) in dp.items():
            for k, (v, sub) in choices.items():
                nn = notes * k
                if nn > max_notes or cnt + 1 > n_legs:
                    continue
                key = (cnt + 1, nn)
                nv = val + math.log(v)
                if key not in nxt or nv > nxt[key][0]:
                    nxt[key] = (nv, rec + [(m, sub)])
        # 不选这场
        for key, val in dp.items():
            if key not in nxt or val[0] > nxt[key][0]:
                nxt[key] = val
        dp = nxt

    best = None
    for (cnt, notes), (val, rec) in dp.items():
        if cnt == n_legs and (best is None or val > best[0]):
            best = (val, rec, notes)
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
    return Ticket(mode=f"multi {objective} max_notes={max_notes}", legs=legs,
                  multi=multi, notes=notes)


# ------------------------- 出票闸门 -------------------------


@dataclass
class Gate:
    passed: bool
    reasons: list[str]
    warnings: list[str]


def gate(ticket: Ticket | None, cands, n_legs: int = 8, ev_min: float = 0.10,
         p_hit_min: float = 0.008, lead_minutes: int = 60, now=None) -> Gate:
    """出票闸门：全部满足才出票，否则空仓"""
    import datetime as _dt
    reasons, warns = [], []
    if ticket is None or len(cands) < n_legs:
        return Gate(False, [f"候选场次不足 {n_legs}（当前 {len(cands)}）"], warns)
    errs = validate(ticket, n_legs)
    if errs:
        reasons += [f"规则违规: {e}" for e in errs]
    if ticket.roi < ev_min:
        reasons.append(f"整票 EV {ticket.roi:+.1%} < 门槛 {ev_min:+.1%}")
    if ticket.p_hit < p_hit_min:
        reasons.append(f"命中率 {ticket.p_hit:.3%} < 下限 {p_hit_min:.3%}")
    now = now or _dt.datetime.now()
    earliest = min(ticket.legs, key=lambda l: l.kickoff)
    try:
        kt = _dt.datetime.fromisoformat(earliest.kickoff)
        lead = (kt - now).total_seconds() / 60
        if lead < lead_minutes:
            reasons.append(f"最早场次 {earliest.num} 距开赛仅 {lead:.0f} 分钟，不足 {lead_minutes}")
    except ValueError:
        warns.append("开赛时间解析失败，跳过停售检查")
    if ticket.payout > MAX_PAYOUT * 0.9:
        warns.append(f"奖金 {ticket.payout:.0f} 接近封顶")
    return Gate(not reasons, reasons, warns)
