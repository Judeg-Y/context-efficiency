/* 合成打工人 —— 由 tools/build.js 生成，请勿手改；改 src/ 后重新打包 */
(function () {
var __defs = {};
var __cache = {};
function __req(name) {
  name = name.replace(/^\.\//, "");
  if (name.slice(-3) !== ".js") name += ".js";
  if (!__defs[name]) throw new Error("模块不存在: " + name);
  if (__cache[name]) return __cache[name].exports;
  var m = { exports: {} };
  __cache[name] = m;
  __defs[name](m, m.exports, __req);
  return m.exports;
}
__defs["audio.js"] = function (module, exports, require) {
// 音效：全部运行时合成（tt.getAudioContext / 浏览器 AudioContext），零音频素材文件。
function createAudio(platform) {
  let ctx = null;
  let muted = false;
  let failed = false;

  function get() {
    if (ctx || failed) return ctx;
    try {
      if (platform.isTT) {
        ctx = tt.getAudioContext ? tt.getAudioContext() : null;
      } else if (typeof window !== 'undefined') {
        const AC = window.AudioContext || window.webkitAudioContext;
        ctx = AC ? new AC() : null;
      }
    } catch (e) {
      ctx = null;
    }
    if (!ctx) failed = true;
    return ctx;
  }

  function tone(freq, dur, opt) {
    const o = opt || {};
    const c = get();
    if (!c || muted) return;
    try {
      if (c.state === 'suspended' && c.resume) c.resume();
      const now = (c.currentTime || 0) + (o.delay || 0);
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = o.type || 'sine';
      osc.frequency.setValueAtTime(freq, now);
      if (o.to) osc.frequency.exponentialRampToValueAtTime(Math.max(20, o.to), now + dur);
      const vol = o.vol || 0.12;
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(vol, now + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      osc.connect(gain);
      gain.connect(c.destination);
      osc.start(now);
      osc.stop(now + dur + 0.02);
    } catch (e) { /* 音频失败不影响玩法 */ }
  }

  function seq(notes, step, opt) {
    notes.forEach((f, i) => tone(f, opt.dur || 0.12, Object.assign({}, opt, { delay: i * step })));
  }

  const sfx = {
    move: () => tone(210, 0.05, { type: 'triangle', vol: 0.08 }),
    tap: () => tone(620, 0.035, { type: 'triangle', vol: 0.08 }),
    merge: (level) => {
      const f = 262 * Math.pow(2, ((level || 1) * 2) / 12);
      tone(f, 0.1, { type: 'triangle', vol: 0.14 });
      tone(f * 1.5, 0.12, { type: 'sine', vol: 0.1, delay: 0.05 });
    },
    freeze: () => tone(130, 0.28, { type: 'sawtooth', vol: 0.1, to: 70 }),
    fire: () => tone(420, 0.4, { type: 'square', vol: 0.09, to: 110 }),
    wild: () => seq([660, 880, 990], 0.07, { type: 'sine', vol: 0.1 }),
    ticket: () => seq([523, 659, 784], 0.06, { type: 'triangle', vol: 0.12 }),
    rescue: () => seq([784, 1047], 0.07, { type: 'sine', vol: 0.13 }),
    win: () => seq([523, 659, 784, 1047, 1319], 0.09, { type: 'triangle', vol: 0.13, dur: 0.3 }),
    over: () => tone(220, 0.7, { type: 'sawtooth', vol: 0.1, to: 70 }),
  };

  return {
    play(name, arg) {
      const fn = sfx[name];
      if (fn) fn(arg);
    },
    unlock() { const c = get(); if (c && c.state === 'suspended' && c.resume) c.resume(); },
    setMuted(v) { muted = !!v; },
    isMuted() { return muted; },
  };
}

module.exports = { createAudio };

};
__defs["config.js"] = function (module, exports, require) {
// 职级、台词、称号等纯数据。全部为原创文案，美术由 Canvas 程序化绘制，无外部素材。

const SIZE = 4;

const LEVELS = [
  null,
  { lv: 1, tag: 'P1', name: '实习生', color: '#8EC9E8', dark: '#4E8FB0' },
  { lv: 2, tag: 'P2', name: '试用生', color: '#7FD8BE', dark: '#3E9C80' },
  { lv: 3, tag: 'P3', name: '专员', color: '#FFD166', dark: '#C9952A' },
  { lv: 4, tag: 'P4', name: '高级专员', color: '#FF9F6B', dark: '#C96A32' },
  { lv: 5, tag: 'P5', name: '主管', color: '#F78CA2', dark: '#B94A65' },
  { lv: 6, tag: 'P6', name: '经理', color: '#C39BD3', dark: '#85589A' },
  { lv: 7, tag: 'P7', name: '总监', color: '#7EA6F4', dark: '#3C62B8' },
  { lv: 8, tag: 'P8', name: '副总裁', color: '#5FD0D8', dark: '#25838C' },
  { lv: 9, tag: 'P9', name: '合伙人', color: '#F4B942', dark: '#A97308' },
  { lv: 10, tag: 'P10', name: '董事长', color: '#FF6B6B', dark: '#B32E2E' },
];

const RULES = {
  spawnLevel2Chance: 0.25,
  wildChance: 0.04,
  freezeEvery: 12,      // 每 N 步尝试新增一个「加班」格
  freezeMax: 2,         // 场上最多同时几个加班格
  fireEvery: 40,        // 每 N 步触发一次「裁员」
  fireMinLevel: 5,      // 最高职级达到该值才会被裁
  fireMaxLevel: 7,      // P8 以上不裁：高管动不了，也保证终局可通关
  fireMode: 'demote',   // demote 降一级 / reset 打回实习生 / remove 直接移除
  fishNeed: 40,         // 摸鱼值满多少换一张摸鱼券
  ticketMax: 2,
  winLevel: 10,
};

// 老板语录（原创）
const QUOTES = {
  start: ['好好干，公司不会亏待你的。', '年轻人要多锻炼。', '今天的目标很简单：把活干完。'],
  freeze: [
    '今晚通宵，辛苦一下。',
    '这个需求很简单，明天能上线吧？',
    '周末团建，自愿参加。',
    '大家自愿加班，不强制。',
    '这个会我们开一下午。',
    '下班前把周报交了。',
  ],
  fire: [
    '组织架构调整，理解一下。',
    '你被优化了。',
    '恭喜毕业。',
    '公司向社会输送人才。',
    '不是你不优秀，是公司战略收缩。',
  ],
  wild: ['明年上市，期权少不了你的。', '把这份工作当成自己的事业。', '年轻人不要太看重眼前的钱。'],
  rescue: ['准点下班！', '反卷成功。', '加班格被你干掉了。'],
  promote: ['升职了，恭喜。', '你的努力我看到了。', '继续保持。'],
  win: ['公司上市，全员发财！', '敲钟了！'],
  over: ['岗位已满，请另谋高就。', '工位不够了。'],
};

const TITLES = [
  { id: 'ceo', name: '天选打工人', desc: '一路合成到董事长', test: (s) => s.maxLevel >= 10 },
  { id: 'iron', name: '铁饭碗', desc: '一局都没被裁过', test: (s) => s.fired === 0 && s.steps >= 30 },
  { id: 'fish', name: '摸鱼宗师', desc: '用掉 3 张以上摸鱼券', test: (s) => s.ticketsUsed >= 3 },
  { id: 'anti', name: '反卷先锋', desc: '解救 3 个以上加班同事', test: (s) => s.rescued >= 3 },
  { id: 'combo', name: '连击机器', desc: '连击达到 5 次', test: (s) => s.maxCombo >= 5 },
  { id: 'long', name: '持久战大师', desc: '一局超过 200 步', test: (s) => s.steps >= 200 },
  { id: 'pie', name: '吃饼专家', desc: '吃掉 2 张以上画饼', test: (s) => s.pies >= 2 },
  { id: 'p9', name: '合伙人预备役', desc: '合成到合伙人', test: (s) => s.maxLevel >= 9 },
  { id: 'p7', name: '中层骨干', desc: '合成到总监', test: (s) => s.maxLevel >= 7 },
  { id: 'p5', name: '小主管', desc: '合成到主管', test: (s) => s.maxLevel >= 5 },
  { id: 'p3', name: '老实人', desc: '还在专员及以下', test: () => true },
];

function pickTitle(s) {
  for (const t of TITLES) if (t.test(s)) return t;
  return TITLES[TITLES.length - 1];
}

module.exports = { SIZE, LEVELS, RULES, QUOTES, TITLES, pickTitle };

};
__defs["core.js"] = function (module, exports, require) {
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

};
__defs["main.js"] = function (module, exports, require) {
// 入口：场景、输入、主循环。抖音小游戏与浏览器预览共用。
const { platform } = require('./platform');
const { createAudio } = require('./audio');
const core = require('./core');
const { LEVELS, QUOTES, pickTitle } = require('./config');
const R = require('./render');

const canvas = platform.createCanvas();
const ctx = canvas.getContext('2d');
const audio = createAudio(platform);
const view = R.createView();

const app = {
  scene: 'home',
  state: null,
  layout: null,
  quote: QUOTES.start[0],
  hint: '',
  hintT: 0,
  ticketArmed: false,
  helpOpen: false,
  mode: 'normal',
  report: null,
  revived: false,
  canRevive: false,
  best: { score: 0, level: 1 },
  dailyDone: false,
  shake: 0,
  time: 0,
};

function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }
function todaySeed() {
  const d = new Date();
  return (d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate()) >>> 0;
}
function setHint(str, sec) { app.hint = str; app.hintT = sec || 2.6; }

function resize() {
  const info = platform.systemInfo();
  let cw = canvas.width;
  let ch = canvas.height;
  if (!cw || !ch) {
    canvas.width = Math.round(info.width * info.dpr);
    canvas.height = Math.round(info.height * info.dpr);
    cw = canvas.width;
    ch = canvas.height;
  }
  ctx.setTransform(cw / info.width, 0, 0, ch / info.height, 0, 0);
  app.layout = R.computeLayout(info.width, info.height);
}

function loadRecords() {
  const best = platform.getStorage('hegong_best', null);
  if (best && typeof best.score === 'number') app.best = { score: best.score, level: best.level || 1 };
  app.dailyDone = platform.getStorage('hegong_daily', '') === String(todaySeed());
}

function saveRecords() {
  const s = app.state;
  if (s.score > app.best.score || s.maxLevel > app.best.level) {
    app.best = { score: Math.max(s.score, app.best.score), level: Math.max(s.maxLevel, app.best.level) };
    platform.setStorage('hegong_best', app.best);
  }
  if (app.mode === 'daily') {
    app.dailyDone = true;
    platform.setStorage('hegong_daily', String(todaySeed()));
  }
}

function startGame(mode) {
  app.mode = mode;
  app.state = core.createState(mode === 'daily' ? todaySeed() : (Math.random() * 0xffffffff) >>> 0);
  app.scene = 'play';
  app.ticketArmed = false;
  app.revived = false;
  app.canRevive = false;
  app.quote = pick(QUOTES.start);
  setHint('滑动屏幕，合成同级打工人', 4);
  view.reset();
  view.sync(app.layout, app.state, null);
  audio.play('tap');
}

function finish() {
  app.scene = 'over';
  app.report = { title: pickTitle(app.state) };
  app.quote = pick(QUOTES.over);
  app.canRevive = platform.adEnabled && !app.revived;
  app.ticketArmed = false;
  audio.play('over');
  saveRecords();
}

function doMove(dir) {
  const s = app.state;
  const res = core.move(s, dir);
  if (!res.moved) {
    if (s.over) finish();
    return;
  }
  audio.play('move');
  view.sync(app.layout, s, res.merges);
  for (const m of res.merges) {
    audio.play('merge', m.level);
    view.burst(app.layout, m.to[0], m.to[1], LEVELS[m.level].color, 6 + m.level);
    view.addFloat(app.layout, m.to[0], m.to[1], '+' + (1 << m.level) * 5);
    if (m.rescued) {
      audio.play('rescue');
      app.quote = pick(QUOTES.rescue);
      setHint('解救成功：加班格消失，还升了一级');
    } else if (m.level >= 4 && Math.random() < 0.25) {
      app.quote = pick(QUOTES.promote);
    }
  }
  for (const e of res.events) {
    if (e.type === 'wild') {
      audio.play('wild');
      app.quote = pick(QUOTES.wild);
      setHint('画饼万能卡出现：能和任意职级合成');
    } else if (e.type === 'freeze') {
      audio.play('freeze');
      platform.vibrate(false);
      app.quote = pick(QUOTES.freeze);
      view.burst(app.layout, e.r, e.c, '#9ED2FF', 10);
      setHint('有人被留下加班了');
    } else if (e.type === 'fire') {
      audio.play('fire');
      platform.vibrate(true);
      app.shake = 0.35;
      app.quote = pick(QUOTES.fire);
      view.burst(app.layout, e.r, e.c, '#FF6B6B', 16);
      setHint('裁员：最高职级被降了一级');
    } else if (e.type === 'ticket') {
      audio.play('ticket');
      setHint('摸鱼值攒满，获得一张摸鱼券');
    } else if (e.type === 'win') {
      audio.play('win');
      app.quote = pick(QUOTES.win);
      setHint('上市成功！可以继续冲击更高薪资', 5);
    }
  }
  if (s.over) finish();
}

function onSwipe(dir) {
  if (app.helpOpen) return;
  if (app.scene !== 'play' || app.ticketArmed) return;
  doMove(dir);
}

function hit(rect, x, y) {
  return x >= rect.x && x <= rect.x + rect.w && y >= rect.y && y <= rect.y + rect.h;
}

function doShare() {
  const s = app.state;
  const lv = LEVELS[s ? s.maxLevel : app.best.level].name;
  const score = s ? s.score : app.best.score;
  platform.share({
    title: '我在《合成打工人》升到了' + lv + '，薪资 ' + score + '，你来试试？',
    imageUrl: '',
    query: '',
  });
}

function revive() {
  platform.showRewarded((ok) => {
    if (!ok || !app.state) return;
    const s = app.state;
    const cells = core.listTiles(s);
    for (let i = cells.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = cells[i];
      cells[i] = cells[j];
      cells[j] = t;
    }
    for (let i = 0; i < Math.min(4, cells.length); i++) s.grid[cells[i].r][cells[i].c] = null;
    s.over = false;
    app.revived = true;
    app.canRevive = false;
    app.scene = 'play';
    app.quote = '再看一会儿，别声张。';
    view.sync(app.layout, s, null);
    audio.play('ticket');
  });
}

function onTap(x, y) {
  const rects = app.layout.rects;
  if (app.helpOpen) {
    if (hit(rects.helpOk, x, y)) { app.helpOpen = false; audio.play('tap'); }
    return;
  }
  if (app.scene === 'home') {
    if (hit(rects.start, x, y)) startGame('normal');
    else if (hit(rects.daily, x, y)) {
      if (app.dailyDone) setHint('今天的挑战已经打过卡了');
      else startGame('daily');
    }
    return;
  }
  if (app.scene === 'over') {
    if (hit(rects.again, x, y)) startGame('normal');
    else if (app.canRevive && hit(rects.revive, x, y)) revive();
    return;
  }
  // play
  if (hit(rects.restart, x, y)) { startGame(app.mode); return; }
  if (hit(rects.help, x, y)) { app.helpOpen = true; audio.play('tap'); return; }
  if (hit(rects.share, x, y)) { doShare(); return; }
  if (hit(rects.ticket, x, y)) {
    if (app.state.tickets > 0) {
      app.ticketArmed = !app.ticketArmed;
      setHint(app.ticketArmed ? '点一个格子把它消除（再点按钮取消）' : '');
      audio.play('tap');
    } else {
      setHint('还没有摸鱼券：连续合成可以攒');
    }
    return;
  }
  if (app.ticketArmed) {
    const c = Math.floor((x - app.layout.bx) / app.layout.cell);
    const r = Math.floor((y - app.layout.by) / app.layout.cell);
    if (r >= 0 && r < 4 && c >= 0 && c < 4 && app.state.grid[r][c]) {
      if (core.useTicket(app.state, r, c)) {
        view.sync(app.layout, app.state, null);
        audio.play('ticket');
        app.quote = pick(QUOTES.rescue);
        setHint('摸鱼成功，这一格没了');
      }
      app.ticketArmed = false;
      if (app.state.over) finish();
    }
  }
}

let touch = null;
platform.onTouch(canvas, {
  start(p) { touch = { x: p.x, y: p.y }; audio.unlock(); },
  move() {},
  end(p) {
    if (!touch) return;
    const dx = p.x - touch.x;
    const dy = p.y - touch.y;
    touch = null;
    if (Math.max(Math.abs(dx), Math.abs(dy)) >= 22) {
      onSwipe(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 1 : 3) : dy > 0 ? 2 : 0);
    } else {
      onTap(p.x, p.y);
    }
  },
  key(dir) { onSwipe(dir); },
});

function update(dt) {
  app.time += dt;
  view.update(dt);
  if (app.shake > 0) app.shake = Math.max(0, app.shake - dt);
  if (app.hintT > 0) {
    app.hintT -= dt;
    if (app.hintT <= 0) app.hint = '';
  }
}

function draw() {
  const layout = app.layout;
  ctx.save();
  if (app.shake > 0) {
    const k = app.shake * 26;
    ctx.translate((Math.random() - 0.5) * k, (Math.random() - 0.5) * k);
  }
  R.drawBackground(ctx, layout);
  if (app.scene === 'home') {
    R.drawHome(ctx, app);
  } else {
    R.drawHud(ctx, app);
    view.drawBoard(ctx, layout, app.time);
    view.drawFx(ctx);
    if (app.scene === 'over') R.drawOver(ctx, app);
  }
  if (app.helpOpen) R.drawHelp(ctx, app);
  ctx.restore();
}

const raf =
  (typeof requestAnimationFrame === 'function' && requestAnimationFrame) ||
  (typeof tt !== 'undefined' && tt.requestAnimationFrame) ||
  function (cb) { return setTimeout(function () { cb(Date.now()); }, 16); };

let last = Date.now();
function frame() {
  const now = Date.now();
  const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
  last = now;
  update(dt);
  draw();
  raf(frame);
}

resize();
loadRecords();
platform.showShareMenu();
globalThis.__HEGONG__ = { app, core, platform, view, startGame, onTap, onSwipe };
raf(frame);

};
__defs["platform.js"] = function (module, exports, require) {
// 平台适配层：抖音小游戏（tt.*）与浏览器预览共用同一套接口。
const isTT = typeof tt !== 'undefined' && typeof tt.createCanvas === 'function';

// 激励视频广告单元 ID：在抖音开放平台创建后填入，留空则不展示广告入口。
const AD_UNIT_ID = '';

function safe(fn, def) {
  try {
    const v = fn();
    return v === undefined ? def : v;
  } catch (e) {
    return def;
  }
}

const platform = {
  isTT,
  adEnabled: isTT && !!AD_UNIT_ID,

  createCanvas() {
    if (isTT) return tt.createCanvas();
    return document.getElementById('game');
  },

  systemInfo() {
    if (isTT) {
      const info = safe(() => tt.getSystemInfoSync(), {}) || {};
      return {
        width: info.windowWidth || 375,
        height: info.windowHeight || 667,
        dpr: info.pixelRatio || 2,
      };
    }
    return {
      width: window.innerWidth,
      height: window.innerHeight,
      dpr: Math.min(window.devicePixelRatio || 1, 3),
    };
  },

  onTouch(canvas, handlers) {
    if (isTT) {
      if (handlers.start) tt.onTouchStart((e) => handlers.start(pick(e)));
      if (handlers.move) tt.onTouchMove((e) => handlers.move(pick(e)));
      if (handlers.end) tt.onTouchEnd((e) => handlers.end(pick(e)));
      return;
    }
    const toLocal = (e) => {
      const rect = canvas.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    };
    canvas.addEventListener('pointerdown', (e) => handlers.start && handlers.start(toLocal(e)));
    canvas.addEventListener('pointermove', (e) => handlers.move && handlers.move(toLocal(e)));
    canvas.addEventListener('pointerup', (e) => handlers.end && handlers.end(toLocal(e)));
    canvas.addEventListener('pointercancel', (e) => handlers.end && handlers.end(toLocal(e)));
    window.addEventListener('keydown', (e) => {
      const map = { ArrowUp: 0, ArrowRight: 1, ArrowDown: 2, ArrowLeft: 3, w: 0, d: 1, s: 2, a: 3 };
      if (map[e.key] !== undefined && handlers.key) handlers.key(map[e.key]);
    });
  },

  getStorage(key, def) {
    if (isTT) {
      const v = safe(() => tt.getStorageSync(key), null);
      return v === null || v === '' || v === undefined ? def : v;
    }
    const raw = safe(() => window.localStorage.getItem(key), null);
    if (raw === null) return def;
    try { return JSON.parse(raw); } catch (e) { return def; }
  },

  setStorage(key, val) {
    if (isTT) { safe(() => tt.setStorageSync(key, val)); return; }
    safe(() => window.localStorage.setItem(key, JSON.stringify(val)));
  },

  vibrate(strong) {
    if (isTT) safe(() => tt.vibrateShort({ type: strong ? 'heavy' : 'light' }));
    else if (typeof navigator !== 'undefined' && navigator.vibrate) safe(() => navigator.vibrate(strong ? 40 : 15));
  },

  share(payload) {
    if (isTT) {
      safe(() => tt.shareAppMessage({ title: payload.title, imageUrl: payload.imageUrl || '', query: payload.query || '' }));
      return true;
    }
    if (typeof navigator !== 'undefined' && navigator.share) {
      safe(() => navigator.share({ title: payload.title, text: payload.text || payload.title }));
    }
    return false;
  },

  showShareMenu() {
    if (isTT) safe(() => tt.showShareMenu());
  },

  // 看激励视频：cb(true) 表示完整看完
  showRewarded(cb) {
    if (!platform.adEnabled) { cb(false); return; }
    let ad = null;
    try { ad = tt.createRewardedVideoAd({ adUnitId: AD_UNIT_ID }); } catch (e) { cb(false); return; }
    if (!ad) { cb(false); return; }
    let done = false;
    const finish = (ok) => { if (done) return; done = true; cb(ok); };
    const onClose = (res) => {
      if (ad.offClose) ad.offClose(onClose);
      finish(!!(res && res.isEnded));
    };
    ad.onClose(onClose);
    const show = () => ad.show().catch(() => finish(false));
    if (ad.load) ad.load().then(show).catch(() => finish(false));
    else show();
  },
};

function pick(e) {
  const t = (e && (e.changedTouches && e.changedTouches[0])) || (e && e.touches && e.touches[0]) || e || {};
  return { x: t.clientX || t.x || 0, y: t.clientY || t.y || 0 };
}

module.exports = { platform, AD_UNIT_ID };

};
__defs["render.js"] = function (module, exports, require) {
// 渲染层：纯 Canvas 2D，所有美术均为程序化绘制，零外部图片素材。
const { LEVELS, RULES, QUOTES } = require('./config');

const C = {
  bg0: '#141A2E',
  bg1: '#1E2748',
  board: '#1A2140',
  cell: '#283157',
  text: '#F5F7FF',
  sub: '#9AA6D1',
  accent: '#FFD166',
  danger: '#FF6B6B',
  good: '#5FD0A0',
};

function rr(ctx, x, y, w, h, r) {
  const rad = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function text(ctx, str, x, y, opt) {
  const o = opt || {};
  const size = o.size || 14;
  ctx.font = (o.weight || 'bold') + ' ' + size + 'px sans-serif';
  ctx.textAlign = o.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = o.color || C.text;
  if (o.maxWidth) {
    let s = size;
    while (s > 8 && ctx.measureText(str).width > o.maxWidth) {
      s -= 1;
      ctx.font = (o.weight || 'bold') + ' ' + s + 'px sans-serif';
    }
  }
  ctx.fillText(str, x, y);
}

function wrap(ctx, str, x, y, maxWidth, lineHeight, opt) {
  const o = opt || {};
  ctx.font = (o.weight || 'normal') + ' ' + (o.size || 14) + 'px sans-serif';
  ctx.textAlign = o.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = o.color || C.text;
  let line = '';
  let yy = y;
  for (const ch of str) {
    if (ctx.measureText(line + ch).width > maxWidth && line) {
      ctx.fillText(line, x, yy);
      line = ch;
      yy += lineHeight;
    } else {
      line += ch;
    }
  }
  if (line) ctx.fillText(line, x, yy);
  return yy + lineHeight;
}

function computeLayout(W, H) {
  const pad = Math.round(W * 0.045);
  const boardSize = Math.min(W - pad * 2, Math.round(H * 0.5));
  const bx = Math.round((W - boardSize) / 2);
  const by = Math.round(H * 0.245);
  const cell = boardSize / 4;
  const below = by + boardSize + Math.round(H * 0.02);
  const btnH = Math.round(H * 0.058);
  const btnY = H - btnH - Math.round(H * 0.03);
  const third = Math.round((boardSize - pad) / 3);
  const ticketW = Math.round(boardSize * 0.34);
  return {
    W, H, pad, boardSize, bx, by, cell,
    gap: Math.max(3, Math.round(cell * 0.055)),
    rects: {
      ticket: { x: bx + boardSize - ticketW, y: below, w: ticketW, h: Math.round(H * 0.05) },
      fish: { x: bx, y: below, w: boardSize - ticketW - pad, h: Math.round(H * 0.05) },
      bubble: { x: bx, y: below + Math.round(H * 0.065), w: boardSize, h: Math.round(H * 0.085) },
      restart: { x: bx, y: btnY, w: third, h: btnH },
      help: { x: bx + third + Math.round(pad / 2), y: btnY, w: third, h: btnH },
      share: { x: bx + (third + Math.round(pad / 2)) * 2, y: btnY, w: third, h: btnH },
      start: { x: bx, y: Math.round(H * 0.72), w: boardSize, h: Math.round(H * 0.075) },
      daily: { x: bx, y: Math.round(H * 0.82), w: boardSize, h: Math.round(H * 0.065) },
      again: { x: bx, y: Math.round(H * 0.78), w: boardSize, h: Math.round(H * 0.07) },
      revive: { x: bx, y: Math.round(H * 0.705), w: boardSize, h: Math.round(H * 0.06) },
      close: { x: W - pad - 44, y: Math.round(H * 0.16), w: 44, h: 44 },
      helpOk: {
        x: bx + Math.round(boardSize * 0.2),
        y: Math.round(H * 0.14) + Math.round(H * 0.68 * 0.87),
        w: Math.round(boardSize * 0.6),
        h: Math.round(H * 0.06),
      },
    },
  };
}

function cellPos(layout, r, c) {
  return { x: layout.bx + c * layout.cell, y: layout.by + r * layout.cell };
}

function drawButton(ctx, rect, label, opt) {
  const o = opt || {};
  rr(ctx, rect.x, rect.y, rect.w, rect.h, rect.h * 0.32);
  ctx.fillStyle = o.bg || '#33407A';
  ctx.fill();
  if (o.stroke) {
    ctx.lineWidth = 2;
    ctx.strokeStyle = o.stroke;
    ctx.stroke();
  }
  text(ctx, label, rect.x + rect.w / 2, rect.y + rect.h / 2, {
    size: o.size || Math.round(rect.h * 0.42),
    align: 'center',
    color: o.color || C.text,
    maxWidth: rect.w * 0.86,
  });
}

function drawWorker(ctx, x, y, s, level, frozen, alpha) {
  const L = LEVELS[level] || LEVELS[1];
  ctx.save();
  ctx.globalAlpha = alpha === undefined ? 1 : alpha;
  const g = ctx.createLinearGradient(x, y, x, y + s);
  g.addColorStop(0, L.color);
  g.addColorStop(1, L.dark);
  rr(ctx, x, y, s, s, s * 0.2);
  ctx.fillStyle = g;
  ctx.fill();

  // 头
  const cx = x + s / 2;
  const cy = y + s * 0.4;
  const hr = s * 0.2;
  ctx.beginPath();
  ctx.arc(cx, cy, hr, 0, Math.PI * 2);
  ctx.fillStyle = '#FFF3E0';
  ctx.fill();

  // 发型：职级越高越"成熟"
  ctx.beginPath();
  ctx.arc(cx, cy - hr * 0.15, hr * 1.02, Math.PI, Math.PI * 2);
  ctx.fillStyle = level >= 8 ? '#3A3A46' : level >= 4 ? '#5B4636' : '#2F2A28';
  ctx.fill();

  // 眼睛 / 墨镜
  if (level >= 10) {
    ctx.fillStyle = '#22222C';
    ctx.fillRect(cx - hr * 0.72, cy - hr * 0.22, hr * 1.44, hr * 0.42);
  } else {
    ctx.fillStyle = '#2B2B2B';
    ctx.beginPath();
    ctx.arc(cx - hr * 0.38, cy, hr * 0.13, 0, Math.PI * 2);
    ctx.arc(cx + hr * 0.38, cy, hr * 0.13, 0, Math.PI * 2);
    ctx.fill();
  }

  // 嘴：实习生紧张，主管以上微笑
  ctx.strokeStyle = '#2B2B2B';
  ctx.lineWidth = Math.max(1.5, s * 0.022);
  ctx.beginPath();
  if (level <= 2) {
    ctx.moveTo(cx - hr * 0.3, cy + hr * 0.5);
    ctx.lineTo(cx + hr * 0.3, cy + hr * 0.5);
  } else {
    ctx.arc(cx, cy + hr * 0.3, hr * 0.36, 0.15 * Math.PI, 0.85 * Math.PI);
  }
  ctx.stroke();

  // 领带：P5 以上
  if (level >= 5) {
    ctx.fillStyle = level >= 9 ? '#FFE08A' : '#D7263D';
    ctx.beginPath();
    ctx.moveTo(cx, cy + hr * 0.95);
    ctx.lineTo(cx + s * 0.045, cy + hr * 1.5);
    ctx.lineTo(cx, cy + hr * 1.9);
    ctx.lineTo(cx - s * 0.045, cy + hr * 1.5);
    ctx.closePath();
    ctx.fill();
  }

  text(ctx, L.tag, x + s * 0.09, y + s * 0.13, { size: Math.round(s * 0.13), color: 'rgba(0,0,0,0.45)' });
  text(ctx, L.name, cx, y + s * 0.84, {
    size: Math.round(s * 0.17),
    align: 'center',
    color: '#FFFFFF',
    maxWidth: s * 0.86,
  });

  if (frozen) {
    rr(ctx, x, y, s, s, s * 0.2);
    ctx.fillStyle = 'rgba(150,205,255,0.42)';
    ctx.fill();
    ctx.lineWidth = Math.max(2, s * 0.035);
    ctx.strokeStyle = 'rgba(220,240,255,0.95)';
    ctx.stroke();
    // 加班角标
    const bw = s * 0.46;
    rr(ctx, x + s - bw - s * 0.06, y + s * 0.06, bw, s * 0.24, s * 0.08);
    ctx.fillStyle = '#2B5B8C';
    ctx.fill();
    text(ctx, '加班', x + s - bw / 2 - s * 0.06, y + s * 0.18, {
      size: Math.round(s * 0.14),
      align: 'center',
      color: '#FFFFFF',
    });
  }
  ctx.restore();
}

function drawWild(ctx, x, y, s, alpha) {
  ctx.save();
  ctx.globalAlpha = alpha === undefined ? 1 : alpha;
  rr(ctx, x, y, s, s, s * 0.2);
  ctx.fillStyle = '#3B2E12';
  ctx.fill();
  const cx = x + s / 2;
  const cy = y + s * 0.46;
  const rad = s * 0.3;
  const g = ctx.createRadialGradient(cx - rad * 0.3, cy - rad * 0.3, rad * 0.1, cx, cy, rad);
  g.addColorStop(0, '#FFE9A8');
  g.addColorStop(1, '#E8A33D');
  ctx.beginPath();
  ctx.arc(cx, cy, rad, 0, Math.PI * 2);
  ctx.fillStyle = g;
  ctx.fill();
  ctx.lineWidth = Math.max(2, s * 0.03);
  ctx.strokeStyle = '#B97A1E';
  ctx.stroke();
  text(ctx, '饼', cx, cy, { size: Math.round(s * 0.28), align: 'center', color: '#7A4B0C' });
  text(ctx, '万能', cx, y + s * 0.86, { size: Math.round(s * 0.15), align: 'center', color: '#FFE9A8' });
  ctx.restore();
}

function createView() {
  const sprites = new Map();
  const floats = [];
  const parts = [];

  function sync(layout, state, merges) {
    if (merges) {
      for (const m of merges) {
        const sp = sprites.get(m.dropId);
        if (sp) {
          const p = cellPos(layout, m.to[0], m.to[1]);
          sp.tx = p.x;
          sp.ty = p.y;
        }
      }
    }
    const alive = new Set();
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        const t = state.grid[r][c];
        if (!t) continue;
        alive.add(t.id);
        const p = cellPos(layout, r, c);
        let sp = sprites.get(t.id);
        if (!sp) {
          sp = { id: t.id, x: p.x, y: p.y, tx: p.x, ty: p.y, s: 0.2, pop: 0, die: false, alpha: 1 };
          sprites.set(t.id, sp);
        }
        sp.tx = p.x;
        sp.ty = p.y;
        if (sp.level !== undefined && (sp.level !== t.level || sp.kind !== t.kind)) sp.pop = 1;
        sp.level = t.level;
        sp.kind = t.kind;
        sp.frozen = t.frozen;
        sp.r = r;
        sp.c = c;
      }
    }
    for (const sp of sprites.values()) {
      if (!alive.has(sp.id) && !sp.die) {
        sp.die = true;
        sp.dieT = 0;
      }
    }
  }

  function update(dt) {
    for (const [id, sp] of sprites) {
      const k = Math.min(1, dt * 16);
      sp.x += (sp.tx - sp.x) * k;
      sp.y += (sp.ty - sp.y) * k;
      if (sp.die) {
        sp.dieT += dt;
        if (sp.dieT > 0.12) {
          sp.alpha -= dt * 7;
          if (sp.alpha <= 0) sprites.delete(id);
        }
      } else {
        sp.s += (1 - sp.s) * Math.min(1, dt * 12);
      }
      if (sp.pop > 0) sp.pop = Math.max(0, sp.pop - dt * 5);
    }
    for (let i = floats.length - 1; i >= 0; i--) {
      const f = floats[i];
      f.y -= dt * 60;
      f.life -= dt;
      if (f.life <= 0) floats.splice(i, 1);
    }
    for (let i = parts.length - 1; i >= 0; i--) {
      const p = parts[i];
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.vy += 420 * dt;
      p.life -= dt;
      if (p.life <= 0) parts.splice(i, 1);
    }
  }

  function drawBoard(ctx, layout, time) {
    rr(ctx, layout.bx - layout.gap, layout.by - layout.gap, layout.boardSize + layout.gap * 2, layout.boardSize + layout.gap * 2, 18);
    ctx.fillStyle = C.board;
    ctx.fill();
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        const p = cellPos(layout, r, c);
        rr(ctx, p.x + layout.gap / 2, p.y + layout.gap / 2, layout.cell - layout.gap, layout.cell - layout.gap, layout.cell * 0.18);
        ctx.fillStyle = C.cell;
        ctx.fill();
      }
    }
    const list = Array.from(sprites.values()).sort((a, b) => (a.die ? 0 : 1) - (b.die ? 0 : 1));
    for (const sp of list) {
      const size = layout.cell - layout.gap;
      const scale = sp.s * (1 + sp.pop * 0.16);
      const shake = sp.frozen && !sp.die ? Math.sin(time * 30) * 1.2 : 0;
      const w = size * scale;
      const ox = sp.x + layout.gap / 2 + (size - w) / 2 + shake;
      const oy = sp.y + layout.gap / 2 + (size - w) / 2;
      if (sp.kind === 'wild') drawWild(ctx, ox, oy, w, sp.alpha);
      else drawWorker(ctx, ox, oy, w, sp.level, sp.frozen, sp.alpha);
    }
  }

  function burst(layout, r, c, color, n) {
    const p = cellPos(layout, r, c);
    const cx = p.x + layout.cell / 2;
    const cy = p.y + layout.cell / 2;
    for (let i = 0; i < (n || 10); i++) {
      const a = Math.random() * Math.PI * 2;
      const v = 80 + Math.random() * 180;
      parts.push({
        x: cx, y: cy, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 80,
        life: 0.35 + Math.random() * 0.3, color, size: 3 + Math.random() * 4,
      });
    }
  }

  function addFloat(layout, r, c, str, color) {
    const p = cellPos(layout, r, c);
    floats.push({ x: p.x + layout.cell / 2, y: p.y + layout.cell * 0.3, text: str, color: color || C.accent, life: 0.9 });
  }

  function drawFx(ctx) {
    for (const p of parts) {
      ctx.globalAlpha = Math.max(0, Math.min(1, p.life * 3));
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    for (const f of floats) {
      ctx.globalAlpha = Math.max(0, Math.min(1, f.life * 2));
      text(ctx, f.text, f.x, f.y, { size: 18, align: 'center', color: f.color });
    }
    ctx.globalAlpha = 1;
  }

  function reset() {
    sprites.clear();
    floats.length = 0;
    parts.length = 0;
  }

  return { sync, update, drawBoard, drawFx, burst, addFloat, reset, spriteCount: () => sprites.size };
}

function drawBackground(ctx, layout) {
  const g = ctx.createLinearGradient(0, 0, 0, layout.H);
  g.addColorStop(0, C.bg1);
  g.addColorStop(1, C.bg0);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, layout.W, layout.H);
}

function drawLadder(ctx, layout, maxLevel) {
  const x0 = layout.bx;
  const w = layout.boardSize / 10;
  const y = Math.round(layout.H * 0.168);
  const h = Math.round(layout.H * 0.028);
  for (let i = 1; i <= 10; i++) {
    const L = LEVELS[i];
    const on = i <= maxLevel;
    rr(ctx, x0 + (i - 1) * w + 2, y, w - 4, h, 5);
    ctx.fillStyle = on ? L.color : '#2A3357';
    ctx.fill();
    text(ctx, String(i), x0 + (i - 0.5) * w, y + h / 2, {
      size: Math.round(h * 0.62),
      align: 'center',
      color: on ? '#1B1F33' : '#6B78A8',
    });
  }
}

function drawHud(ctx, app) {
  const { layout, state } = app;
  const W = layout.W;
  text(ctx, '合成打工人', layout.bx, layout.H * 0.058, { size: Math.round(W * 0.062) });
  text(ctx, '薪资', layout.bx, layout.H * 0.115, { size: Math.round(W * 0.034), color: C.sub, weight: 'normal' });
  text(ctx, String(state.score), layout.bx + W * 0.1, layout.H * 0.113, { size: Math.round(W * 0.055), color: C.accent });
  const top = LEVELS[state.maxLevel];
  text(ctx, '最高职级', layout.W - layout.pad, layout.H * 0.058, {
    size: Math.round(W * 0.032), color: C.sub, align: 'right', weight: 'normal',
  });
  text(ctx, top.tag + ' ' + top.name, layout.W - layout.pad, layout.H * 0.112, {
    size: Math.round(W * 0.042), align: 'right', color: top.color, maxWidth: W * 0.45,
  });
  drawLadder(ctx, layout, state.maxLevel);

  // 摸鱼值
  const f = layout.rects.fish;
  rr(ctx, f.x, f.y, f.w, f.h, f.h * 0.3);
  ctx.fillStyle = '#283157';
  ctx.fill();
  const ratio = Math.min(1, state.fish / RULES.fishNeed);
  if (ratio > 0) {
    rr(ctx, f.x, f.y, Math.max(f.h * 0.6, f.w * ratio), f.h, f.h * 0.3);
    ctx.fillStyle = C.good;
    ctx.fill();
  }
  text(ctx, '摸鱼值 ' + state.fish + '/' + RULES.fishNeed, f.x + f.w / 2, f.y + f.h / 2, {
    size: Math.round(f.h * 0.44), align: 'center', color: '#FFFFFF',
  });

  // 摸鱼券
  const t = layout.rects.ticket;
  const armed = app.ticketArmed;
  drawButton(ctx, t, armed ? '点格子消除' : '摸鱼券 x' + state.tickets, {
    bg: armed ? C.danger : state.tickets > 0 ? '#3E8E7E' : '#2A3357',
    color: state.tickets > 0 || armed ? '#FFFFFF' : '#6B78A8',
    size: Math.round(t.h * 0.42),
  });

  // 老板气泡
  const b = layout.rects.bubble;
  rr(ctx, b.x, b.y, b.w, b.h, 14);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();
  ctx.beginPath();
  ctx.arc(b.x + b.h * 0.5, b.y + b.h * 0.5, b.h * 0.34, 0, Math.PI * 2);
  ctx.fillStyle = '#2B2F45';
  ctx.fill();
  text(ctx, '老板', b.x + b.h * 0.5, b.y + b.h * 0.5, { size: Math.round(b.h * 0.2), align: 'center', color: '#FFFFFF' });
  wrap(ctx, app.quote || QUOTES.start[0], b.x + b.h * 1.05, b.y + b.h * 0.42, b.w - b.h * 1.15, b.h * 0.3, {
    size: Math.round(b.h * 0.235), color: '#22263A', weight: 'bold',
  });

  drawButton(ctx, layout.rects.restart, '重开', { bg: '#33407A' });
  drawButton(ctx, layout.rects.help, '玩法', { bg: '#33407A' });
  drawButton(ctx, layout.rects.share, '分享', { bg: '#33407A' });

  if (app.hint) {
    text(ctx, app.hint, W / 2, layout.by - layout.H * 0.022, { size: Math.round(W * 0.034), align: 'center', color: C.accent });
  }
}

function drawHome(ctx, app) {
  const { layout } = app;
  const W = layout.W;
  const cx = W / 2;
  text(ctx, '合成打工人', cx, layout.H * 0.13, { size: Math.round(W * 0.11), align: 'center' });
  text(ctx, '滑动合成，一路升到董事长', cx, layout.H * 0.2, {
    size: Math.round(W * 0.04), align: 'center', color: C.sub, weight: 'normal',
  });

  // 职级预览
  const n = 6;
  const cw = Math.min(layout.boardSize / n, W * 0.15);
  const x0 = cx - (cw * n) / 2;
  for (let i = 0; i < n; i++) {
    const lv = i === n - 1 ? 10 : i + 1;
    drawWorker(ctx, x0 + i * cw + cw * 0.08, layout.H * 0.26, cw * 0.84, lv, false, 1);
  }

  const rules = [
    '滑动合成同级打工人，升职加薪',
    '「加班」格冻住不动，把同级推上去即可解救',
    '连击攒摸鱼值，换摸鱼券消除任意一格',
    '小心裁员，也别信画饼（它其实是万能卡）',
  ];
  let y = layout.H * 0.4;
  for (const r of rules) {
    ctx.beginPath();
    ctx.arc(layout.bx + 6, y, 4, 0, Math.PI * 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    y = wrap(ctx, r, layout.bx + 20, y, layout.boardSize - 24, layout.H * 0.032, {
      size: Math.round(W * 0.036), color: C.text, weight: 'normal',
    }) + layout.H * 0.012;
  }

  const best = app.best || { score: 0, level: 1 };
  text(ctx, '最高薪资 ' + best.score + '　最高职级 ' + LEVELS[best.level].name, cx, layout.H * 0.66, {
    size: Math.round(W * 0.036), align: 'center', color: C.sub, weight: 'normal',
  });

  drawButton(ctx, layout.rects.start, '开始打工', { bg: C.accent, color: '#1B1F33' });
  drawButton(ctx, layout.rects.daily, app.dailyDone ? '今日挑战已完成' : '每日挑战（同一天同一局）', {
    bg: '#33407A', color: app.dailyDone ? '#6B78A8' : C.text,
  });
}

function drawOver(ctx, app) {
  const { layout, state } = app;
  const W = layout.W;
  const cx = W / 2;
  ctx.fillStyle = 'rgba(8,10,20,0.72)';
  ctx.fillRect(0, 0, W, layout.H);

  const cardW = layout.boardSize;
  const cardX = layout.bx;
  const cardY = Math.round(layout.H * 0.13);
  const cardH = Math.round(layout.H * 0.56);
  rr(ctx, cardX, cardY, cardW, cardH, 20);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();

  text(ctx, '打工人鉴定报告', cx, cardY + cardH * 0.09, { size: Math.round(W * 0.05), align: 'center', color: '#22263A' });
  const title = app.report.title;
  text(ctx, '「' + title.name + '」', cx, cardY + cardH * 0.21, {
    size: Math.round(W * 0.075), align: 'center', color: '#D7263D', maxWidth: cardW * 0.9,
  });
  text(ctx, title.desc, cx, cardY + cardH * 0.31, {
    size: Math.round(W * 0.034), align: 'center', color: '#6B7189', weight: 'normal',
  });

  const top = LEVELS[state.maxLevel];
  const rows = [
    ['最高职级', top.tag + ' ' + top.name],
    ['薪资', String(state.score)],
    ['步数', String(state.steps)],
    ['被裁', state.fired + ' 次'],
    ['解救同事', state.rescued + ' 人'],
    ['最高连击', state.maxCombo + ' 连'],
  ];
  let y = cardY + cardH * 0.42;
  for (let i = 0; i < rows.length; i++) {
    const col = i % 2;
    const row = Math.floor(i / 2);
    const x = cardX + cardW * (col === 0 ? 0.08 : 0.54);
    const yy = y + row * cardH * 0.115;
    text(ctx, rows[i][0], x, yy, { size: Math.round(W * 0.03), color: '#6B7189', weight: 'normal' });
    text(ctx, rows[i][1], x, yy + cardH * 0.05, { size: Math.round(W * 0.04), color: '#22263A', maxWidth: cardW * 0.38 });
  }

  wrap(ctx, '老板：' + (app.quote || QUOTES.over[0]), cardX + cardW * 0.08, cardY + cardH * 0.86, cardW * 0.84, cardH * 0.06, {
    size: Math.round(W * 0.032), color: '#6B7189', weight: 'normal',
  });

  if (app.canRevive) {
    drawButton(ctx, layout.rects.revive, '看视频：清掉 4 格继续', { bg: C.good, color: '#10231C' });
  }
  drawButton(ctx, layout.rects.again, '再来一局', { bg: C.accent, color: '#1B1F33' });
}

function drawHelp(ctx, app) {
  const { layout } = app;
  const W = layout.W;
  ctx.fillStyle = 'rgba(8,10,20,0.8)';
  ctx.fillRect(0, 0, W, layout.H);
  const x = layout.bx;
  const y = Math.round(layout.H * 0.14);
  const w = layout.boardSize;
  const h = Math.round(layout.H * 0.68);
  rr(ctx, x, y, w, h, 18);
  ctx.fillStyle = '#F5F7FF';
  ctx.fill();
  text(ctx, '玩法说明', x + w / 2, y + h * 0.08, { size: Math.round(W * 0.055), align: 'center', color: '#22263A' });
  const lines = [
    '1. 上下左右滑动，两个同级打工人合成更高一级，合成到 P10 董事长即上市。',
    '2. 「加班」格被冻住不会移动。把同级员工推到它上面，可以解救并直接升级。',
    '3. 连续合成会累积摸鱼值，攒满换一张摸鱼券，点一下可消除任意一格。',
    '4. 每隔一段时间老板会裁员，把你最高职级的员工降一级（P8 以上动不了）。',
    '5. 金色的「饼」是万能卡，能和任意职级合成（别把它当真的）。',
    '6. 工位塞满且无法合成时本局结束。',
  ];
  let yy = y + h * 0.17;
  for (const l of lines) {
    yy = wrap(ctx, l, x + w * 0.07, yy, w * 0.86, h * 0.042, {
      size: Math.round(W * 0.036), color: '#22263A', weight: 'normal',
    }) + h * 0.018;
  }
  drawButton(ctx, layout.rects.helpOk, '知道了', { bg: '#33407A' });
}

module.exports = {
  C, computeLayout, cellPos, createView, drawBackground, drawHud, drawHome, drawOver, drawHelp,
  drawWorker, drawWild, drawButton, text, rr, wrap,
};

};
__req("main.js");
})();
