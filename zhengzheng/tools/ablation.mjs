// 机制消融：同一批种子、同一批"玩家"，只改规则开关，看 60 秒平均层数。
// 指标是层数，不是通关率——这游戏没有通关，只有"今天蒸了多高"。
// 用法：node tools/ablation.mjs [局数=400]

import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const R = require('../src/rules.js');

const DT = 1 / 60;
const N = Number(process.argv[2]) || 400;

function mulberry(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gaussian(rng) {
  let u = 0;
  let v = 0;
  while (u === 0) u = rng();
  v = rng();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

// 每只 bot 都是"看到画面 → 这一帧点不点"
function perfectBot() {
  return {
    name: '完美 bot（每次都卡在完美区间）',
    init: () => ({}),
    decide(s) {
      return Math.abs(s.cur.x - R.topOf(s).x) <= R.RULES.perfectEps;
    },
  };
}

function shakyBot(sigma) {
  return {
    name: `手抖 bot（误差 σ=${sigma}）`,
    init: (seed) => ({ rng: mulberry(seed ^ 0x51ed), target: null }),
    decide(s, c) {
      const top = R.topOf(s);
      if (c.target === null) {
        const off = Math.max(-0.4, Math.min(0.4, gaussian(c.rng) * sigma));
        c.target = Math.max(-0.72, Math.min(0.72, top.x + off));
      }
      const step = s.cur.speed * DT;
      if (Math.abs(s.cur.x - c.target) <= step / 2) {
        c.target = null;
        return true;
      }
      return false;
    },
  };
}

function randomBot() {
  return {
    name: '随机 bot（不看画面乱点）',
    init: (seed) => ({ rng: mulberry(seed ^ 0x9e37), t: 0, wait: 0 }),
    decide(s, c) {
      c.t += DT;
      if (c.wait <= 0) c.wait = 0.15 + c.rng() * 0.85;
      if (c.t >= c.wait) {
        c.t = 0;
        c.wait = 0.15 + c.rng() * 0.85;
        return true;
      }
      return false;
    },
  };
}

function simulate(seed, bot, flags) {
  const s = R.createState(seed, flags);
  const c = bot.init(seed);
  while (!s.over) {
    R.tick(s, DT);
    if (s.over) break;
    if (bot.decide(s, c)) R.drop(s);
  }
  return s;
}

function stats(bot, flags) {
  const layers = [];
  let perfects = 0;
  let misses = 0;
  let bestCombo = 0;
  for (let i = 1; i <= N; i++) {
    const s = simulate(i, bot, flags);
    layers.push(s.layers);
    perfects += s.perfects;
    misses += s.misses;
    bestCombo = Math.max(bestCombo, s.bestCombo);
  }
  layers.sort((a, b) => a - b);
  const mean = layers.reduce((a, b) => a + b, 0) / N;
  return {
    mean,
    p10: layers[Math.floor(N * 0.1)],
    median: layers[Math.floor(N * 0.5)],
    p90: layers[Math.floor(N * 0.9)],
    perfects: perfects / N,
    misses: misses / N,
    bestCombo,
  };
}

const CONFIGS = [
  ['完整规则', {}],
  ['去掉"完美"（照样裁切）', { perfectKeepsWidth: false }],
  ['去掉"连续完美加宽"', { perfectWidens: false }],
  ['两者都去掉', { perfectKeepsWidth: false, perfectWidens: false }],
];

const BOTS = [perfectBot(), shakyBot(0.03), shakyBot(0.06), shakyBot(0.1), randomBot()];

function pad(v, n) {
  return String(v).padStart(n);
}

console.log(`每格 ${N} 局，帧长 1/60 秒，一局 60 秒\n`);
console.log('玩家'.padEnd(22) + '规则'.padEnd(18) + '平均层数  P10  中位  P90  完美/局  没叠上/局  最高连击');
for (const bot of BOTS) {
  for (const [label, flags] of CONFIGS) {
    const r = stats(bot, flags);
    console.log(
      bot.name.padEnd(22) +
      label.padEnd(18) +
      pad(r.mean.toFixed(1), 8) +
      pad(r.p10, 6) +
      pad(r.median, 6) +
      pad(r.p90, 6) +
      pad(r.perfects.toFixed(1), 9) +
      pad(r.misses.toFixed(1), 11) +
      pad(r.bestCombo, 9)
    );
  }
  console.log('');
}
