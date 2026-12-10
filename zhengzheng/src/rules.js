'use strict';

// 规则层：纯数据 + 纯计算，不碰画布、不碰平台、不碰时间。
// 同一个种子 + 同一串操作 => 同一个结果，所以能单测、能跑分、能消融。

const RULES = Object.freeze({
  duration: 60,        // 一局 60 秒，时间到即关火结算
  baseWidth: 1.0,      // 底座宽度（世界单位）
  slideRange: 0.75,    // 待放蒸笼的滑动范围 ±0.75
  baseSpeed: 0.9,      // 起始速度（单位/秒）
  speedStep: 0.02,     // 每叠一层提速
  maxSpeed: 1.6,       // 速度上限
  perfectEps: 0.035,   // 偏差不超过它就算完美
  widenEvery: 3,       // 连续完美每满几次加宽一次
  widenBy: 0.12,       // 每次加宽多少
  maxWidth: 1.0,       // 宽度上限
  minWidth: 0.12,      // 重叠不足这个宽度就算没叠上（作废这一笼）
});

const DEFAULT_FLAGS = Object.freeze({
  perfectKeepsWidth: true, // 完美时不裁切，保留整只蒸笼
  perfectWidens: true,     // 连续完美加宽
});

function hashSeed(str) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h >>> 0;
}

// mulberry32：状态就存在 state.rng 里，保证可复现
function nextRand(state) {
  let t = (state.rng = (state.rng + 0x6d2b79f5) >>> 0);
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}

function createState(seed, flags) {
  const f = Object.assign({}, DEFAULT_FLAGS, flags || {});
  const state = {
    seed: seed >>> 0,
    rng: seed >>> 0,
    flags: f,
    timeLeft: RULES.duration,
    over: false,
    layers: 0,        // 成绩：叠上的层数
    combo: 0,         // 当前连续完美
    bestCombo: 0,
    perfects: 0,
    lands: 0,
    misses: 0,
    widenChain: 0,    // 距离上次加宽已经连续完美几次
    stack: [{ x: 0, w: RULES.baseWidth }], // stack[0] 是底座
    cur: null,
  };
  spawn(state);
  return state;
}

function topOf(state) {
  return state.stack[state.stack.length - 1];
}

function speedFor(layers) {
  return Math.min(RULES.baseSpeed + RULES.speedStep * layers, RULES.maxSpeed);
}

function spawn(state) {
  const top = topOf(state);
  const side = nextRand(state) < 0.5 ? -1 : 1;
  state.cur = {
    x: side * RULES.slideRange,
    w: top.w,
    dir: -side,
    speed: speedFor(state.layers),
  };
}

function tick(state, dt) {
  if (state.over || !(dt > 0)) return;
  state.timeLeft = Math.max(0, state.timeLeft - dt);
  if (state.timeLeft <= 0) {
    state.over = true;
    return;
  }
  const c = state.cur;
  c.x += c.dir * c.speed * dt;
  if (c.x > RULES.slideRange) {
    c.x = RULES.slideRange - (c.x - RULES.slideRange);
    c.dir = -1;
  } else if (c.x < -RULES.slideRange) {
    c.x = -RULES.slideRange - (c.x + RULES.slideRange);
    c.dir = 1;
  }
}

function drop(state) {
  if (state.over) return null;
  const top = topOf(state);
  const cur = state.cur;
  const dx = cur.x - top.x;
  const adx = Math.abs(dx);
  const y = state.stack.length; // 这一笼落在第几层（0 是底座上面那层）
  let result;

  if (adx <= RULES.perfectEps && state.flags.perfectKeepsWidth) {
    state.combo += 1;
    state.perfects += 1;
    if (state.combo > state.bestCombo) state.bestCombo = state.combo;
    let w = top.w;
    let x = top.x;
    let widened = false;
    state.widenChain += 1;
    if (state.flags.perfectWidens && state.widenChain >= RULES.widenEvery && w < RULES.maxWidth) {
      w = Math.min(RULES.maxWidth, w + RULES.widenBy);
      state.widenChain = 0;
      widened = true;
      // 加宽后往里收一点，保证整座塔不超出底座
      const room = Math.max(0, RULES.baseWidth / 2 - w / 2);
      x = Math.max(-room, Math.min(room, x));
    }
    state.stack.push({ x: x, w: w });
    state.layers += 1;
    result = { type: 'perfect', x: x, w: w, y: y, combo: state.combo, widened: widened, cut: null };
  } else {
    const kept = top.w - adx;
    if (kept >= RULES.minWidth) {
      const x = top.x + dx / 2;
      const side = dx >= 0 ? 1 : -1;
      const cut = adx > 0
        ? { x: top.x + side * (top.w / 2 + adx / 2), w: adx, side: side }
        : null;
      state.stack.push({ x: x, w: kept });
      state.layers += 1;
      state.lands += 1;
      state.combo = 0;
      state.widenChain = 0;
      result = { type: 'land', x: x, w: kept, y: y, combo: 0, widened: false, cut: cut };
    } else {
      state.misses += 1;
      state.combo = 0;
      state.widenChain = 0;
      result = { type: 'miss', x: cur.x, w: cur.w, y: y, combo: 0, widened: false, cut: null };
    }
  }
  spawn(state);
  return result;
}

// 提前关火：当作时间到，直接结算
function finish(state) {
  state.timeLeft = 0;
  state.over = true;
}

function summary(state) {
  return {
    layers: state.layers,
    bestCombo: state.bestCombo,
    perfects: state.perfects,
    lands: state.lands,
    misses: state.misses,
  };
}

module.exports = {
  RULES,
  DEFAULT_FLAGS,
  hashSeed,
  createState,
  tick,
  drop,
  finish,
  summary,
  topOf,
  speedFor,
};
