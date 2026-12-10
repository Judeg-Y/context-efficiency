// 核心玩法：纯逻辑、无渲染、无平台依赖，可在 node 中直接单测。
const { SIZE, RULES } = require('./config');

function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function emptyGrid() {
  return Array.from({ length: SIZE }, () => new Array(SIZE).fill(null));
}

function makeTile(id, level, kind) {
  return { id, level, kind: kind || 'worker', frozen: false };
}

function createState(seed) {
  const s = {
    seed: seed >>> 0,
    rng: mulberry32(seed >>> 0),
    grid: emptyGrid(),
    nextId: 1,
    score: 0,
    steps: 0,
    merges: 0,
    combo: 0,
    maxCombo: 0,
    maxLevel: 1,
    fired: 0,
    rescued: 0,
    pies: 0,
    fish: 0,
    tickets: 0,
    ticketsUsed: 0,
    won: false,
    over: false,
  };
  spawn(s);
  spawn(s);
  s.maxLevel = highestLevel(s);
  return s;
}

function eachCell(fn) {
  for (let r = 0; r < SIZE; r++) for (let c = 0; c < SIZE; c++) fn(r, c);
}

function listTiles(s) {
  const out = [];
  eachCell((r, c) => { if (s.grid[r][c]) out.push({ r, c, t: s.grid[r][c] }); });
  return out;
}

function emptyCells(s) {
  const out = [];
  eachCell((r, c) => { if (!s.grid[r][c]) out.push([r, c]); });
  return out;
}

function countKind(s, pred) {
  return listTiles(s).filter((x) => pred(x.t)).length;
}

function highestLevel(s) {
  let m = 1;
  for (const x of listTiles(s)) if (x.t.kind === 'worker' && x.t.level > m) m = x.t.level;
  return m;
}

function canMerge(a, b) {
  if (a.kind === 'wild' || b.kind === 'wild') {
    if (a.kind === 'wild' && b.kind === 'wild') return true;
    const w = a.kind === 'wild' ? b : a;
    return w.level < RULES.winLevel; // 画饼只能把还没到顶的人再画一级
  }
  if (a.level !== b.level) return false;
  return a.level < RULES.winLevel;
}

function mergeLevel(a, b) {
  if (a.kind === 'wild' && b.kind === 'wild') return 2;
  const lvl = Math.max(a.level, b.level) + 1;
  return Math.min(lvl, RULES.winLevel);
}

function spawn(s) {
  const cells = emptyCells(s);
  if (!cells.length) return null;
  const [r, c] = cells[Math.floor(s.rng() * cells.length)];
  const hasWild = countKind(s, (t) => t.kind === 'wild') > 0;
  const kind = !hasWild && s.rng() < RULES.wildChance ? 'wild' : 'worker';
  const level = kind === 'wild' ? 0 : s.rng() < RULES.spawnLevel2Chance ? 2 : 1;
  const t = makeTile(s.nextId++, level, kind);
  s.grid[r][c] = t;
  return { r, c, t };
}

// 每一行/列按「从目的边缘往里」的顺序给出坐标
function buildLines(dir) {
  const lines = [];
  for (let i = 0; i < SIZE; i++) {
    const line = [];
    for (let k = 0; k < SIZE; k++) {
      if (dir === 0) line.push([k, i]);
      else if (dir === 2) line.push([SIZE - 1 - k, i]);
      else if (dir === 3) line.push([i, k]);
      else line.push([i, SIZE - 1 - k]);
    }
    lines.push(line);
  }
  return lines;
}

function processLine(s, slots, moves, merges) {
  const line = slots.map(([r, c]) => s.grid[r][c]);
  const out = new Array(SIZE).fill(null);
  let w = 0;
  let prev = null;   // 上一个落位的可移动格
  let anchor = null; // 前方最近的「加班」格（可被同级推上来解救）
  for (let k = 0; k < SIZE; k++) {
    const t = line[k];
    if (!t) continue;
    if (t.frozen) {
      out[k] = t;
      anchor = { idx: k, tile: t };
      w = Math.max(w, k + 1);
      prev = null;
      continue;
    }
    if (prev && !prev.done && canMerge(prev.tile, t)) {
      const lvl = mergeLevel(prev.tile, t);
      out[prev.idx] = makeTile(prev.tile.id, lvl, 'worker');
      merges.push({
        keepId: prev.tile.id, dropId: t.id, to: slots[prev.idx], from: slots[k], level: lvl,
        wild: prev.tile.kind === 'wild' || t.kind === 'wild',
      });
      prev.done = true;
      prev = null;
      continue;
    }
    if (anchor && w === anchor.idx + 1 && canMerge(anchor.tile, t)) {
      const lvl = mergeLevel(anchor.tile, t);
      const idx = anchor.idx;
      out[idx] = makeTile(anchor.tile.id, lvl, 'worker');
      merges.push({
        keepId: anchor.tile.id, dropId: t.id, to: slots[idx], from: slots[k], level: lvl, rescued: true,
        wild: anchor.tile.kind === 'wild' || t.kind === 'wild',
      });
      anchor = null;
      prev = null;
      continue; // w 不前进：被解救后原位置空出来了
    }
    out[w] = t;
    if (w !== k) moves.push({ id: t.id, from: slots[k], to: slots[w] });
    prev = { idx: w, tile: t, done: false };
    w++;
  }
  for (let k = 0; k < SIZE; k++) s.grid[slots[k][0]][slots[k][1]] = out[k];
}

function hasAnyMerge(s) {
  for (let r = 0; r < SIZE; r++) {
    for (let c = 0; c < SIZE; c++) {
      const a = s.grid[r][c];
      if (!a) return true;
      if (c + 1 < SIZE) {
        const b = s.grid[r][c + 1];
        if (b && !(a.frozen && b.frozen) && canMerge(a, b)) return true;
      }
      if (r + 1 < SIZE) {
        const b = s.grid[r + 1][c];
        if (b && !(a.frozen && b.frozen) && canMerge(a, b)) return true;
      }
    }
  }
  return false;
}

// 精确判断：四个方向里是否还有任意一步能产生位移或合成
function canMove(s) {
  for (let d = 0; d < 4; d++) {
    const fake = { grid: s.grid.map((row) => row.slice()) };
    const moves = [];
    const merges = [];
    for (const slots of buildLines(d)) processLine(fake, slots, moves, merges);
    if (moves.length || merges.length) return true;
  }
  return false;
}

function isOver(s) {
  if (s.tickets > 0) return false; // 还有摸鱼券就能腾格子
  return !canMove(s);
}

// dir: 0 上 / 1 右 / 2 下 / 3 左
function move(s, dir) {
  const res = { moved: false, moves: [], merges: [], events: [] };
  if (s.over) return res;
  if (isOver(s)) {
    s.over = true;
    res.events.push({ type: 'over' });
    return res;
  }

  const moves = [];
  const merges = [];
  for (const slots of buildLines(dir)) processLine(s, slots, moves, merges);
  if (!moves.length && !merges.length) return res;

  res.moved = true;
  res.moves = moves;
  res.merges = merges;

  s.steps++;
  for (const m of merges) {
    s.score += (1 << m.level) * 5;
    if (m.rescued) s.rescued++;
  }
  s.merges += merges.length;
  if (merges.length) {
    s.combo++;
    if (s.combo > s.maxCombo) s.maxCombo = s.combo;
    for (const m of merges) if (m.level > s.maxLevel) s.maxLevel = m.level;
  } else {
    s.combo = 0;
  }

  // 画饼：统计本回合被吃掉的万能卡
  for (const m of merges) if (m.wild) s.pies++;

  // 摸鱼值 → 摸鱼券
  if (merges.length) {
    s.fish += merges.length + Math.max(0, s.combo - 1);
    while (s.fish >= RULES.fishNeed && s.tickets < RULES.ticketMax) {
      s.fish -= RULES.fishNeed;
      s.tickets++;
      res.events.push({ type: 'ticket' });
    }
    if (s.tickets >= RULES.ticketMax) s.fish = Math.min(s.fish, RULES.fishNeed - 1);
  }

  // 新同事入职
  const born = spawn(s);
  if (born) {
    res.events.push({ type: 'spawn', r: born.r, c: born.c, level: born.t.level, kind: born.t.kind });
  }
  if (born && born.t.kind === 'wild') res.events.push({ type: 'wild' });

  // 加班格
  if (s.steps % RULES.freezeEvery === 0) {
    const frozenNow = countKind(s, (t) => t.frozen);
    if (frozenNow < RULES.freezeMax) {
      const cands = listTiles(s).filter((x) => x.t.kind === 'worker' && !x.t.frozen && x.t.level >= 2);
      if (cands.length) {
        const pick = cands[Math.floor(s.rng() * cands.length)];
        pick.t.frozen = true;
        res.events.push({ type: 'freeze', r: pick.r, c: pick.c });
      }
    }
  }

  // 裁员
  if (s.steps % RULES.fireEvery === 0 && s.maxLevel >= RULES.fireMinLevel && s.maxLevel <= (RULES.fireMaxLevel || 99)) {
    const top = listTiles(s).filter((x) => x.t.kind === 'worker' && x.t.level === s.maxLevel);
    if (top.length) {
      const pick = top[Math.floor(s.rng() * top.length)];
      if (RULES.fireMode === 'remove') s.grid[pick.r][pick.c] = null;
      else if (RULES.fireMode === 'demote') pick.t.level = Math.max(1, pick.t.level - 1);
      else pick.t.level = 1;
      if (s.grid[pick.r][pick.c]) s.grid[pick.r][pick.c].frozen = false;
      s.fired++;
      res.events.push({ type: 'fire', r: pick.r, c: pick.c });
    }
  }

  s.maxLevel = Math.max(s.maxLevel, highestLevel(s));
  if (!s.won && s.maxLevel >= RULES.winLevel) {
    s.won = true;
    res.events.push({ type: 'win' });
  }
  if (isOver(s)) {
    s.over = true;
    res.events.push({ type: 'over' });
  }
  return res;
}

// 使用摸鱼券：消除任意一格（含加班格），不消耗步数
function useTicket(s, r, c) {
  if (s.over || s.tickets <= 0) return false;
  if (r < 0 || c < 0 || r >= SIZE || c >= SIZE) return false;
  if (!s.grid[r][c]) return false;
  s.grid[r][c] = null;
  s.tickets--;
  s.ticketsUsed++;
  s.maxLevel = highestLevel(s);
  if (isOver(s)) s.over = true;
  return true;
}

module.exports = {
  SIZE, createState, move, useTicket, isOver, canMove, canMerge, mergeLevel,
  listTiles, emptyCells, countKind, highestLevel, mulberry32,
};
