// 蒸蒸日上 —— 由 tools/build.js 从 src/*.js 生成，改 src 后重新构建，别直接改这里。
(function () {
var __mods = {}, __cache = {};
function __req(name) {
  name = String(name).replace(/^\.\//, '').replace(/\.js$/, '');
  if (__cache[name]) return __cache[name].exports;
  var m = { exports: {} };
  __cache[name] = m;
  __mods[name](m, m.exports, __req);
  return m.exports;
}
__mods["rules"] = function (module, exports, require) {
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
};
__mods["config"] = function (module, exports, require) {
'use strict';

// 文案与称号。改字只改这里。

const TEXT = {
  name: '蒸蒸日上',
  slogan: '每天一锅 · 60 秒',
  start: '点击任意处开火',
  unitLayer: '层',
  unitSecond: '秒',
  settle: '关火结算',
  overTitle: '时间到 · 关火',
  again: '再来一笼',
  share: '分享战绩',
  best: '今日最佳',
  newBest: '新纪录',
  statCombo: '最高连击',
  statPerfect: '完美',
  statMiss: '没叠上',
  perfect: '完美',
  widen: '加宽',
  miss: '没叠上',
  resume: '准备继续',
  combo: function (n) { return '连击 ×' + n; },
  todayPots: function (n) { return '今日第 ' + n + ' 锅'; },
  shareText: function (layers, title) {
    return '我在《蒸蒸日上》蒸了 ' + layers + ' 层，称号「' + title + '」。今天这一锅，你来试试？';
  },
  shareFail: '浏览器预览不支持分享',
};

// 平台自审标准要求开局画面全文登载《健康游戏忠告》，一字不能改
const NOTICE = {
  title: '健康游戏忠告',
  body: '抵制不良游戏，拒绝盗版游戏。注意自我保护，谨防受骗上当。适度游戏益脑，沉迷游戏伤身。合理安排时间，享受健康生活。',
};

// 上架前把开发者后台给的编号填进来，首页会自动显示；留空则不显示这一行。
const LICENSE = {
  approvalNo: '',   // 批准文号
  isbn: '',         // 网络游戏出版号
  copyrightNo: '',  // 著作权登记号（软著）
};

function licenseLine() {
  const parts = [];
  if (LICENSE.approvalNo) parts.push('批准文号：' + LICENSE.approvalNo);
  if (LICENSE.isbn) parts.push('网络游戏出版号：' + LICENSE.isbn);
  if (LICENSE.copyrightNo) parts.push('著作权登记号：' + LICENSE.copyrightNo);
  return parts.join('  ');
}

// 称号按层数给：[下限, 称号]
// 档位来自 tools/ablation.mjs 的分布：乱点约 12 层，手抖 σ=0.1 约 41 层，σ=0.06 约 73 层，
// σ=0.03 约 116 层。真人的手感还没实测过，觉得太松或太紧就改这五个数。
const TITLES = [
  [0, '厨房新手'],
  [15, '早点摊主'],
  [30, '包子铺老板'],
  [50, '蒸笼大师'],
  [70, '蒸蒸日上'],
];

function titleFor(layers) {
  let name = TITLES[0][1];
  for (let i = 0; i < TITLES.length; i++) {
    if (layers >= TITLES[i][0]) name = TITLES[i][1];
  }
  return name;
}

function pad2(n) {
  return n < 10 ? '0' + n : String(n);
}

// 每日种子：同一天同一锅
function dateKey(d) {
  return String(d.getFullYear()) + pad2(d.getMonth() + 1) + pad2(d.getDate());
}

function formatDate(key) {
  return Number(key.slice(4, 6)) + '月' + Number(key.slice(6, 8)) + '日';
}

module.exports = { TEXT, NOTICE, LICENSE, licenseLine, TITLES, titleFor, dateKey, formatDate };
};
__mods["platform"] = function (module, exports, require) {
'use strict';

// 平台适配：抖音小游戏（tt.*）与浏览器预览两条路径，接口一致。

function createPlatform() {
  const isTT = typeof tt !== 'undefined' && tt && typeof tt.createCanvas === 'function';
  return isTT ? createTT() : createBrowser();
}

function createTT() {
  const info = tt.getSystemInfoSync();
  const w = info.windowWidth;
  const h = info.windowHeight;
  const dpr = info.pixelRatio || 1;
  // 刘海屏/挖孔屏：顶部安全区，HUD 要让开
  const safeTop = info.safeArea && info.safeArea.top > 0 ? info.safeArea.top : 0;
  const canvas = tt.createCanvas();
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const size = { w: w, h: h, dpr: dpr, safeTop: safeTop };

  return {
    kind: 'tt',
    canvas: canvas,
    size: function () { return size; },
    storage: {
      get: function (key) {
        try {
          const v = tt.getStorageSync(key);
          return v === '' || v === undefined || v === null ? null : v;
        } catch (e) {
          return null;
        }
      },
      set: function (key, value) {
        try { tt.setStorageSync(key, value); } catch (e) { /* 存不上不影响本局 */ }
      },
    },
    onTap: function (cb) {
      tt.onTouchStart(function (e) {
        const t = (e.touches && e.touches[0]) || (e.changedTouches && e.changedTouches[0]);
        if (t) cb(t.clientX, t.clientY);
      });
    },
    onHide: function (cb) { tt.onHide(cb); },
    onShow: function (cb) { tt.onShow(cb); },
    vibrate: function (kind) {
      try { tt.vibrateShort({ type: kind === 'medium' ? 'medium' : 'light' }); } catch (e) { /* 忽略 */ }
    },
    share: function (title) {
      try { tt.shareAppMessage({ title: title }); } catch (e) { /* 忽略 */ }
      return true;
    },
    audioContext: function () {
      return tt.getAudioContext ? tt.getAudioContext() : null;
    },
    raf: function (fn) { return requestAnimationFrame(fn); },
    now: function () { return Date.now(); },
    init: function () {
      try { if (tt.showShareMenu) tt.showShareMenu(); } catch (e) { /* 忽略 */ }
    },
  };
}

function createBrowser() {
  let canvas = document.getElementById('game');
  if (!canvas) {
    canvas = document.createElement('canvas');
    canvas.id = 'game';
    document.body.appendChild(canvas);
  }
  let size = { w: 375, h: 667, dpr: 1, safeTop: 0 };

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(240, Math.round(rect.width || 375));
    const h = Math.max(360, Math.round(rect.height || 667));
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    size = { w: w, h: h, dpr: dpr, safeTop: 0 };
  }
  window.addEventListener('resize', resize);
  resize();

  let lastTouch = 0;
  let hideCb = null;
  let showCb = null;
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) {
      if (hideCb) hideCb();
    } else if (showCb) {
      showCb();
    }
  });

  function toLocal(ev, cb) {
    const rect = canvas.getBoundingClientRect();
    cb(ev.clientX - rect.left, ev.clientY - rect.top);
  }

  return {
    kind: 'browser',
    canvas: canvas,
    size: function () { return size; },
    storage: {
      get: function (key) {
        try {
          const v = window.localStorage.getItem(key);
          return v === null ? null : JSON.parse(v);
        } catch (e) {
          return null;
        }
      },
      set: function (key, value) {
        try { window.localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* 忽略 */ }
      },
    },
    onTap: function (cb) {
      canvas.addEventListener('touchstart', function (e) {
        e.preventDefault();
        lastTouch = Date.now();
        toLocal(e.changedTouches[0], cb);
      }, { passive: false });
      canvas.addEventListener('mousedown', function (e) {
        if (Date.now() - lastTouch < 600) return; // 触屏之后紧跟的鼠标事件不算
        toLocal(e, cb);
      });
    },
    onHide: function (cb) { hideCb = cb; },
    onShow: function (cb) { showCb = cb; },
    vibrate: function (kind) {
      try {
        if (navigator.vibrate) navigator.vibrate(kind === 'medium' ? 30 : 12);
      } catch (e) { /* 忽略 */ }
    },
    share: function (title) {
      try {
        if (navigator.share) {
          navigator.share({ title: title, text: title });
          return true;
        }
      } catch (e) { /* 忽略 */ }
      return false;
    },
    audioContext: function () {
      const AC = window.AudioContext || window.webkitAudioContext;
      return AC ? new AC() : null;
    },
    raf: function (fn) { return window.requestAnimationFrame(fn); },
    now: function () { return Date.now(); },
    init: function () {},
  };
}

module.exports = { createPlatform };
};
__mods["audio"] = function (module, exports, require) {
'use strict';

// 音效：全部运行时合成，零素材。完美时音高随连击升高。

const PENTATONIC = [0, 2, 4, 7, 9];

function createAudio(platform) {
  let ctx = null;
  let failed = false;

  function ensure() {
    if (ctx || failed) return ctx;
    try {
      ctx = platform.audioContext();
      if (!ctx) failed = true;
    } catch (e) {
      ctx = null;
      failed = true;
    }
    return ctx;
  }

  function tone(o) {
    const c = ensure();
    if (!c) return;
    try {
      if (c.state === 'suspended' && c.resume) c.resume();
      const t0 = c.currentTime + (o.delay || 0);
      const osc = c.createOscillator();
      const gain = c.createGain();
      osc.type = o.type || 'sine';
      osc.frequency.setValueAtTime(o.f0, t0);
      if (o.f1) osc.frequency.exponentialRampToValueAtTime(o.f1, t0 + o.dur);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(o.vol, t0 + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + o.dur);
      osc.connect(gain);
      gain.connect(c.destination);
      osc.start(t0);
      osc.stop(t0 + o.dur + 0.03);
    } catch (e) {
      // 音频出问题不影响玩
    }
  }

  function play(name, o) {
    o = o || {};
    if (name === 'start') {
      tone({ type: 'triangle', f0: 392, dur: 0.12, vol: 0.16 });
      tone({ type: 'triangle', f0: 587, dur: 0.2, vol: 0.16, delay: 0.1 });
    } else if (name === 'land') {
      tone({ type: 'sine', f0: 190, f1: 70, dur: 0.16, vol: 0.28 });
    } else if (name === 'perfect') {
      const n = Math.min(Math.max(o.combo || 1, 1), 15) - 1;
      const step = PENTATONIC[n % 5] + 12 * Math.floor(n / 5);
      const f = 523.25 * Math.pow(2, step / 12);
      tone({ type: 'sine', f0: 170, f1: 80, dur: 0.12, vol: 0.2 });
      tone({ type: 'triangle', f0: f, dur: 0.24, vol: 0.18 });
      tone({ type: 'sine', f0: f * 2, dur: 0.12, vol: 0.07, delay: 0.02 });
    } else if (name === 'miss') {
      tone({ type: 'sine', f0: 240, f1: 110, dur: 0.26, vol: 0.18 });
    } else if (name === 'tick') {
      tone({ type: 'square', f0: 880, dur: 0.05, vol: 0.05 });
    } else if (name === 'over') {
      tone({ type: 'sine', f0: 660, f1: 990, dur: 0.32, vol: 0.16 });
      tone({ type: 'triangle', f0: 523.25, dur: 0.45, vol: 0.14, delay: 0.28 });
    } else if (name === 'tap') {
      tone({ type: 'sine', f0: 520, dur: 0.06, vol: 0.1 });
    }
  }

  return { play: play };
}

module.exports = { createAudio };
};
__mods["view"] = function (module, exports, require) {
'use strict';

// 渲染层：只负责把当前局面画出来。全部程序化绘制，零图片素材。

const { RULES } = require('./rules');
const { TEXT, NOTICE, licenseLine, formatDate } = require('./config');

const LAYER_H = 0.24;   // 每只蒸笼的世界高度
const POT_H = 0.34;     // 锅的高度
const WORLD_W = 2.6;    // 屏幕宽度对应的世界宽度（滑动范围 ±0.75 + 蒸笼半宽）
const GROUND = 0.78;    // 锅底在屏幕高度的占比
const FONT = '"PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Source Han Sans SC","Microsoft YaHei",sans-serif';

const C = {
  bgTop: '#FFF8EA',
  bgBot: '#FFDFB0',
  tile: 'rgba(255,255,255,0.55)',
  basketLight: '#F8DBA4',
  basket: '#EDBE78',
  basketDark: '#D49B52',
  basketLine: '#B97C38',
  baseLight: '#E3B878',
  base: '#CF9A56',
  baseDark: '#B07C3C',
  potLight: '#8B96A5',
  pot: '#5F6B7A',
  potDark: '#414B57',
  stove: '#3B4049',
  stoveTop: '#2B2F36',
  flameOuter: '#FF8A3D',
  flameInner: '#FFD25A',
  ink: '#5A3418',
  inkSoft: '#9A6B3F',
  accent: '#E5533D',
  gold: '#F0A400',
  good: '#2E9E5B',
  white: '#FFFFFF',
  card: '#FFFDF8',
};

const BASE_STYLE = { light: C.baseLight, body: C.base, dark: C.baseDark };
const DEMO_STACK = [
  { x: 0, w: RULES.baseWidth },
  { x: 0, w: 0.86 },
  { x: 0.05, w: 0.72 },
  { x: -0.03, w: 0.6 },
];

function rr(ctx, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

function setFont(ctx, size, weight) {
  ctx.font = (weight || 'bold') + ' ' + size + 'px ' + FONT;
  ctx.textBaseline = 'middle';
}

function text(ctx, str, x, y, size, color, align, weight) {
  setFont(ctx, size, weight);
  ctx.textAlign = align || 'center';
  ctx.fillStyle = color;
  ctx.fillText(str, x, y);
}

function textWidth(ctx, str, size, weight) {
  setFont(ctx, size, weight);
  return ctx.measureText(str).width;
}

const PUNCT = '，。、；：！？）》」';

function wrapText(ctx, str, maxWidth, size, weight) {
  setFont(ctx, size, weight);
  const lines = [];
  let line = '';
  for (let i = 0; i < str.length; i++) {
    const ch = str[i];
    const next = line + ch;
    // 标点不另起一行，宁可这一行略微超宽
    if (line && ctx.measureText(next).width > maxWidth && PUNCT.indexOf(ch) < 0) {
      lines.push(line);
      line = ch;
    } else {
      line = next;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function uiScale(w, h) {
  return Math.min(1, w / 375, h / 700);
}

function drawBackground(ctx, W, H) {
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, C.bgTop);
  g.addColorStop(1, C.bgBot);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  // 墙砖
  const s = Math.max(36, Math.round(W / 7));
  ctx.fillStyle = C.tile;
  for (let y = -s; y < H; y += s) {
    const offset = (Math.round(y / s) % 2) * (s / 2);
    for (let x = -s + offset; x < W; x += s) {
      rr(ctx, x + 3, y + 3, s - 6, s - 6, 6);
      ctx.fill();
    }
  }
}

function drawBasket(ctx, cx, bottomY, w, h, o) {
  o = o || {};
  const x = cx - w / 2;
  const y = bottomY - h;
  const r = Math.min(h * 0.24, w * 0.25);
  ctx.save();
  if (o.alpha != null) ctx.globalAlpha = o.alpha;
  if (o.rot) {
    ctx.translate(cx, bottomY - h / 2);
    ctx.rotate(o.rot);
    ctx.translate(-cx, -(bottomY - h / 2));
  }
  const g = ctx.createLinearGradient(0, y, 0, bottomY);
  g.addColorStop(0, o.light || C.basketLight);
  g.addColorStop(0.4, o.body || C.basket);
  g.addColorStop(1, o.dark || C.basketDark);
  rr(ctx, x, y, w, h, r);
  ctx.fillStyle = g;
  ctx.fill();

  ctx.save();
  rr(ctx, x, y, w, h, r);
  ctx.clip();
  // 竹篾纹
  ctx.strokeStyle = 'rgba(140,85,30,0.22)';
  ctx.lineWidth = 1;
  const step = Math.max(5, h * 0.34);
  ctx.beginPath();
  for (let lx = x + step / 2; lx < x + w; lx += step) {
    ctx.moveTo(lx, y + h * 0.22);
    ctx.lineTo(lx, bottomY - h * 0.18);
  }
  ctx.stroke();
  // 上下两道箍
  ctx.fillStyle = 'rgba(150,92,36,0.42)';
  ctx.fillRect(x, y, w, h * 0.2);
  ctx.fillRect(x, bottomY - h * 0.17, w, h * 0.17);
  // 高光
  ctx.fillStyle = 'rgba(255,255,255,0.3)';
  ctx.fillRect(x + w * 0.07, y, Math.max(2, w * 0.05), h);
  ctx.restore();

  rr(ctx, x, y, w, h, r);
  ctx.strokeStyle = C.basketLine;
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.restore();
}

function drawPot(ctx, cx, bottomY, w, h) {
  const x = cx - w / 2;
  const y = bottomY - h;
  ctx.fillStyle = C.potDark;
  rr(ctx, x - w * 0.1, y + h * 0.3, w * 0.16, h * 0.2, h * 0.1);
  ctx.fill();
  rr(ctx, x + w * 0.94, y + h * 0.3, w * 0.16, h * 0.2, h * 0.1);
  ctx.fill();
  const g = ctx.createLinearGradient(x, 0, x + w, 0);
  g.addColorStop(0, C.potDark);
  g.addColorStop(0.28, C.potLight);
  g.addColorStop(0.62, C.pot);
  g.addColorStop(1, C.potDark);
  rr(ctx, x, y, w, h, h * 0.22);
  ctx.fillStyle = g;
  ctx.fill();
  rr(ctx, x - w * 0.03, y, w * 1.06, h * 0.2, h * 0.1);
  ctx.fillStyle = C.potLight;
  ctx.fill();
}

function drawFlame(ctx, x, y, w, h) {
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.bezierCurveTo(x - w, y - h * 0.35, x - w * 0.45, y - h * 0.8, x, y - h);
  ctx.bezierCurveTo(x + w * 0.45, y - h * 0.8, x + w, y - h * 0.35, x, y);
  ctx.closePath();
  ctx.fill();
}

function drawStove(ctx, cx, topY, gap, w, W, H, clock, lit) {
  if (topY < H) {
    ctx.fillStyle = C.stove;
    ctx.fillRect(0, topY, W, H - topY + 2);
  }
  ctx.fillStyle = C.stoveTop;
  ctx.fillRect(cx - w / 2, topY, w, 6);
  // 灶头：垫在锅底下面，没开火时锅也不会悬空
  ctx.fillRect(cx - w * 0.3, topY - gap, w * 0.6, gap);
  if (!lit) return;
  const n = 7;
  for (let i = 0; i < n; i++) {
    const fx = cx - w * 0.38 + (w * 0.76 * i) / (n - 1);
    const fl = 0.75 + 0.25 * Math.sin(clock * 11 + i * 1.7);
    const fh = w * 0.16 * fl;
    ctx.fillStyle = C.flameOuter;
    drawFlame(ctx, fx, topY + 1, w * 0.07, fh);
    ctx.fillStyle = C.flameInner;
    drawFlame(ctx, fx, topY + 1, w * 0.035, fh * 0.6);
  }
}

function createView() {
  let camY = 0;
  let clock = 0;
  let shake = 0;
  let steamAcc = 0;
  let particles = [];
  let floaters = [];
  let ghosts = [];
  let pulses = [];
  let noticeCache = null;

  function reset() {
    camY = 0;
    shake = 0;
    particles = [];
    floaters = [];
    ghosts = [];
    pulses = [];
  }

  function towerOf(m) {
    if (m.state && m.scene !== 'home') return m.state.stack;
    return DEMO_STACK;
  }

  function camTarget(m, layers) {
    const scale = m.w / WORLD_W;
    const visible = (m.h * GROUND - m.h * 0.46) / scale;
    return Math.max(0, POT_H + (layers + 2) * LAYER_H - visible);
  }

  function update(dt, m) {
    clock += dt;
    const stack = towerOf(m);
    const layers = stack.length - 1;
    const top = stack[stack.length - 1];
    const topY = POT_H + layers * LAYER_H;

    steamAcc += dt * 14;
    while (steamAcc >= 1) {
      steamAcc -= 1;
      particles.push({
        x: top.x + (Math.random() - 0.5) * top.w * 0.7,
        y: topY + 0.02,
        vx: (Math.random() - 0.5) * 0.12,
        vy: 0.28 + Math.random() * 0.22,
        r: 0.05 + Math.random() * 0.05,
        life: 0,
        max: 1.6 + Math.random() * 1.2,
      });
    }
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i];
      p.life += dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.r += dt * 0.05;
      if (p.life >= p.max) particles.splice(i, 1);
    }
    for (let i = floaters.length - 1; i >= 0; i--) {
      const f = floaters[i];
      f.life += dt;
      f.y += dt * 0.4;
      if (f.life >= f.max) floaters.splice(i, 1);
    }
    for (let i = ghosts.length - 1; i >= 0; i--) {
      const g = ghosts[i];
      g.life += dt;
      g.vy -= 4.5 * dt;
      g.x += g.vx * dt;
      g.y += g.vy * dt;
      g.rot += g.vr * dt;
      if (g.life >= g.max) ghosts.splice(i, 1);
    }
    for (let i = pulses.length - 1; i >= 0; i--) {
      pulses[i].life += dt;
      if (pulses[i].life >= pulses[i].max) pulses.splice(i, 1);
    }

    const target = m.scene === 'home' ? 0 : camTarget(m, layers);
    camY += (target - camY) * Math.min(1, dt * 6);
    shake = Math.max(0, shake - dt * 28);
  }

  function onEvent(r) {
    const y = POT_H + r.y * LAYER_H;
    if (r.type === 'perfect') {
      pulses.push({ x: r.x, y: y, w: r.w, life: 0, max: 0.45 });
      floaters.push({
        x: r.x,
        y: y + LAYER_H + 0.12,
        text: TEXT.perfect + (r.combo >= 2 ? ' ×' + r.combo : ''),
        color: C.gold,
        size: 22,
        life: 0,
        max: 0.8,
      });
      if (r.widened) {
        floaters.push({ x: r.x, y: y + LAYER_H + 0.32, text: '+' + TEXT.widen, color: C.good, size: 20, life: 0, max: 1.1 });
      }
    } else if (r.type === 'land') {
      if (r.cut) {
        ghosts.push({
          x: r.cut.x, y: y, w: r.cut.w, vx: r.cut.side * 0.45, vy: 0.15,
          rot: 0, vr: r.cut.side * 3.2, life: 0, max: 0.75,
        });
      }
    } else {
      ghosts.push({
        x: r.x, y: y, w: r.w, vx: 0, vy: 0,
        rot: 0, vr: (r.x >= 0 ? 1 : -1) * 2.4, life: 0, max: 0.85,
      });
      floaters.push({ x: 0, y: y + LAYER_H + 0.12, text: TEXT.miss, color: C.accent, size: 20, life: 0, max: 0.9 });
      shake = 7;
    }
  }

  // 按钮位置：渲染和点击判定共用同一份
  function buttons(m) {
    const k = uiScale(m.w, m.h);
    const top = m.safeTop || 0;
    const out = {};
    if (m.scene === 'play') {
      const bw = 104 * k;
      const bh = 32 * k;
      out.settle = { x: m.w / 2 - bw / 2, y: 60 * k + top, w: bw, h: bh };
    } else if (m.scene === 'over') {
      const cw = Math.min(m.w - 40 * k, 330 * k);
      const ch = 444 * k;
      const x0 = (m.w - cw) / 2;
      const y0 = Math.max(12 * k, (m.h - ch) / 2);
      const by = y0 + ch - 24 * k - 40 * k - 12 * k - 48 * k;
      out.card = { x: x0, y: y0, w: cw, h: ch };
      out.again = { x: x0 + 24 * k, y: by, w: cw - 48 * k, h: 48 * k };
      out.share = { x: x0 + 24 * k, y: by + 60 * k, w: cw - 48 * k, h: 40 * k };
    }
    return out;
  }

  function drawHud(ctx, m, k) {
    const st = m.state;
    const W = m.w;
    const top = m.safeTop || 0;
    const frac = st.timeLeft / RULES.duration;
    const urgent = st.timeLeft <= 10;

    rr(ctx, 20 * k, 18 * k + top, W - 40 * k, 8 * k, 4 * k);
    ctx.fillStyle = 'rgba(90,52,24,0.14)';
    ctx.fill();
    rr(ctx, 20 * k, 18 * k + top, Math.max(8 * k, (W - 40 * k) * frac), 8 * k, 4 * k);
    ctx.fillStyle = urgent ? C.accent : C.inkSoft;
    ctx.fill();

    const size = 52 * k;
    const layersText = String(st.layers);
    text(ctx, layersText, 24 * k, 76 * k + top, size, C.ink, 'left');
    text(ctx, TEXT.unitLayer, 24 * k + textWidth(ctx, layersText, size) + 6 * k, 88 * k + top, 16 * k, C.inkSoft, 'left');

    const t = String(Math.ceil(st.timeLeft));
    const pulse = urgent ? 1 + 0.07 * Math.sin(clock * 12) : 1;
    text(ctx, TEXT.unitSecond, W - 24 * k, 88 * k + top, 16 * k, C.inkSoft, 'right');
    text(ctx, t, W - 24 * k - textWidth(ctx, TEXT.unitSecond, 16 * k) - 6 * k, 76 * k + top, size * pulse, urgent ? C.accent : C.ink, 'right');

    if (st.combo >= 2) text(ctx, TEXT.combo(st.combo), 24 * k, 118 * k + top, 18 * k, C.good, 'left');

    const b = buttons(m).settle;
    rr(ctx, b.x, b.y, b.w, b.h, b.h / 2);
    ctx.fillStyle = 'rgba(90,52,24,0.10)';
    ctx.fill();
    text(ctx, TEXT.settle, b.x + b.w / 2, b.y + b.h / 2 + 1, 14 * k, C.inkSoft, 'center', 'normal');
  }

  function drawHome(ctx, m, k) {
    const W = m.w;
    const H = m.h;
    const cx = W / 2;
    const titleY = H * 0.15 + (m.safeTop || 0) * 0.6;
    text(ctx, TEXT.name, cx, titleY, 60 * k, C.ink, 'center');
    text(ctx, TEXT.slogan, cx, titleY + 50 * k, 18 * k, C.inkSoft, 'center', 'normal');

    const label = formatDate(m.day) + (m.best > 0 ? '  ·  ' + TEXT.best + ' ' + m.best + ' ' + TEXT.unitLayer : '');
    const lw = textWidth(ctx, label, 15 * k, 'normal') + 28 * k;
    rr(ctx, cx - lw / 2, titleY + 78 * k, lw, 30 * k, 15 * k);
    ctx.fillStyle = 'rgba(90,52,24,0.08)';
    ctx.fill();
    text(ctx, label, cx, titleY + 94 * k, 15 * k, C.inkSoft, 'center', 'normal');

    // 平台自审要求：开局画面显著位置全文登载《健康游戏忠告》，并标明各类编号。
    // 先算这块文字的高度，再把开始按钮垫在它上面，矮屏也不会被挤出屏幕。
    const key = W + 'x' + k;
    if (!noticeCache || noticeCache.key !== key) {
      noticeCache = { key: key, lines: wrapText(ctx, NOTICE.body, W - 44 * k, 12 * k, 'normal') };
    }
    const lic = licenseLine();
    const lh = 15 * k;
    const blockH = 15 * k + noticeCache.lines.length * lh + (lic ? 14 * k : 0);
    const blockTop = H - 8 * k - blockH;

    const bw = 220 * k;
    const bh = 54 * k;
    const by = blockTop - 12 * k - bh;
    const glow = 0.5 + 0.5 * Math.sin(clock * 3.2);
    rr(ctx, cx - bw / 2 - 4 * k * glow, by - 4 * k * glow, bw + 8 * k * glow, bh + 8 * k * glow, (bh + 8 * k) / 2);
    ctx.fillStyle = 'rgba(255,210,90,' + (0.35 - 0.25 * glow).toFixed(3) + ')';
    ctx.fill();
    rr(ctx, cx - bw / 2, by, bw, bh, bh / 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    text(ctx, TEXT.start, cx, by + bh / 2 + 1, 20 * k, C.white, 'center');

    let y = blockTop + 7 * k;
    text(ctx, NOTICE.title, cx, y, 13 * k, 'rgba(255,255,255,0.95)', 'center');
    y += 15 * k;
    for (let i = 0; i < noticeCache.lines.length; i++) {
      text(ctx, noticeCache.lines[i], cx, y, 12 * k, 'rgba(255,255,255,0.82)', 'center', 'normal');
      y += lh;
    }
    if (lic) text(ctx, lic, cx, y - 1 * k, 10 * k, 'rgba(255,255,255,0.65)', 'center', 'normal');
  }

  function drawOver(ctx, m, k) {
    const W = m.w;
    const H = m.h;
    const r = m.result;
    ctx.fillStyle = 'rgba(60,30,10,0.5)';
    ctx.fillRect(0, 0, W, H);

    const L = buttons(m);
    const c = L.card;
    const mid = c.x + c.w / 2;
    rr(ctx, c.x, c.y + 6 * k, c.w, c.h, 24 * k);
    ctx.fillStyle = 'rgba(0,0,0,0.2)';
    ctx.fill();
    rr(ctx, c.x, c.y, c.w, c.h, 24 * k);
    ctx.fillStyle = C.card;
    ctx.fill();

    let y = c.y + 36 * k;
    text(ctx, TEXT.overTitle, mid, y, 18 * k, C.inkSoft, 'center');

    y += 68 * k;
    const big = String(r.layers);
    const bigSize = 88 * k;
    text(ctx, big, mid - 14 * k, y, bigSize, C.accent, 'center');
    text(ctx, TEXT.unitLayer, mid - 14 * k + textWidth(ctx, big, bigSize) / 2 + 6 * k, y + 20 * k, 22 * k, C.ink, 'left');

    y += 72 * k;
    const tw = 168 * k;
    const th = 40 * k;
    rr(ctx, mid - tw / 2, y - th / 2, tw, th, th / 2);
    ctx.fillStyle = C.ink;
    ctx.fill();
    text(ctx, r.title, mid, y + 1, 20 * k, '#FFE9C4', 'center');

    y += 54 * k;
    const stats = [
      [TEXT.statCombo, r.bestCombo],
      [TEXT.statPerfect, r.perfects],
      [TEXT.statMiss, r.misses],
    ];
    const colW = c.w / 3;
    for (let i = 0; i < 3; i++) {
      const x = c.x + colW * (i + 0.5);
      text(ctx, String(stats[i][1]), x, y, 26 * k, C.ink, 'center');
      text(ctx, stats[i][0], x, y + 26 * k, 13 * k, C.inkSoft, 'center', 'normal');
    }

    y += 62 * k;
    const bestLine = (r.isBest ? TEXT.newBest + ' · ' : '') + TEXT.best + ' ' + r.best + ' ' + TEXT.unitLayer;
    text(ctx, bestLine, mid, y, 15 * k, r.isBest ? C.good : C.inkSoft, 'center');

    const a = L.again;
    rr(ctx, a.x, a.y, a.w, a.h, a.h / 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    text(ctx, TEXT.again, a.x + a.w / 2, a.y + a.h / 2 + 1, 20 * k, C.white, 'center');

    const s = L.share;
    rr(ctx, s.x, s.y, s.w, s.h, s.h / 2);
    ctx.strokeStyle = 'rgba(154,107,63,0.6)';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    text(ctx, TEXT.share, s.x + s.w / 2, s.y + s.h / 2 + 1, 16 * k, C.ink, 'center');
  }

  function render(ctx, m) {
    const W = m.w;
    const H = m.h;
    const k = uiScale(W, H);
    const scale = W / WORLD_W;
    const groundY = H * GROUND;
    const cx = W / 2;
    const shakeX = shake > 0 ? Math.sin(clock * 70) * shake * k : 0;
    const sx = function (x) { return cx + x * scale + shakeX; };
    const sy = function (y) { return groundY - (y - camY) * scale; };

    ctx.save();
    ctx.scale(m.dpr || 1, m.dpr || 1);
    drawBackground(ctx, W, H);

    const lit = m.scene === 'play';
    const gap = 22 * k;
    drawStove(ctx, cx, sy(0) + gap, gap, scale * 1.5, W, H, clock, lit);
    drawPot(ctx, cx, sy(0), scale * 1.04, POT_H * scale);

    const stack = towerOf(m);
    const bh = LAYER_H * scale - 2;
    for (let i = 0; i < stack.length; i++) {
      const b = stack[i];
      const y = sy(POT_H + i * LAYER_H);
      if (y < -80 || y > H + 80) continue;
      drawBasket(ctx, sx(b.x), y, b.w * scale, bh, i === 0 ? BASE_STYLE : null);
    }

    if (m.scene === 'play' && m.state) {
      const cur = m.state.cur;
      drawBasket(ctx, sx(cur.x), sy(POT_H + stack.length * LAYER_H), cur.w * scale, bh, null);
    }

    for (let i = 0; i < ghosts.length; i++) {
      const g = ghosts[i];
      const a = 1 - g.life / g.max;
      drawBasket(ctx, sx(g.x), sy(g.y), Math.max(2, g.w * scale), bh, { alpha: a, rot: g.rot });
    }

    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const t = p.life / p.max;
      ctx.globalAlpha = 0.5 * (1 - t) * Math.min(1, t * 6);
      ctx.fillStyle = C.white;
      ctx.beginPath();
      ctx.arc(sx(p.x), sy(p.y), p.r * scale, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    for (let i = 0; i < pulses.length; i++) {
      const p = pulses[i];
      const t = p.life / p.max;
      const e = 4 + 18 * t * k;
      const y = sy(p.y);
      ctx.globalAlpha = 1 - t;
      ctx.strokeStyle = C.gold;
      ctx.lineWidth = 3 * k;
      rr(ctx, sx(p.x) - (p.w * scale) / 2 - e, y - bh - e, p.w * scale + e * 2, bh + e * 2, 10 * k);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    for (let i = 0; i < floaters.length; i++) {
      const f = floaters[i];
      const t = f.life / f.max;
      ctx.globalAlpha = t < 0.15 ? t / 0.15 : 1 - (t - 0.15) / 0.85;
      text(ctx, f.text, sx(f.x), sy(f.y), f.size * k, f.color, 'center');
    }
    ctx.globalAlpha = 1;

    if (m.scene === 'home') {
      drawHome(ctx, m, k);
    } else if (m.scene === 'play' && m.state) {
      drawHud(ctx, m, k);
      if (m.countdown > 0) {
        ctx.fillStyle = 'rgba(60,30,10,0.4)';
        ctx.fillRect(0, 0, W, H);
        text(ctx, TEXT.resume, cx, H * 0.4, 20 * k, C.white, 'center');
        text(ctx, String(Math.ceil(m.countdown)), cx, H * 0.5, 96 * k, C.white, 'center');
      }
    } else if (m.scene === 'over' && m.result) {
      drawOver(ctx, m, k);
    }

    if (m.toast) {
      const tw = textWidth(ctx, m.toast.text, 15 * k, 'normal') + 32 * k;
      const ty = H * 0.06 + (m.safeTop || 0);
      rr(ctx, cx - tw / 2, ty, tw, 36 * k, 18 * k);
      ctx.fillStyle = 'rgba(60,30,10,0.85)';
      ctx.fill();
      text(ctx, m.toast.text, cx, ty + 18 * k, 15 * k, C.white, 'center', 'normal');
    }

    ctx.restore();
  }

  return {
    update: update,
    render: render,
    onEvent: onEvent,
    reset: reset,
    buttons: buttons,
  };
}

module.exports = { createView, LAYER_H, POT_H };
};
__mods["game"] = function (module, exports, require) {
'use strict';

// 流程层：场景、输入、暂停、存储、主循环。不含任何规则计算和绘制细节。

const rules = require('./rules');
const { RULES } = rules;
const { TEXT, titleFor, dateKey } = require('./config');
const { createView } = require('./view');
const { createAudio } = require('./audio');
const { createPlatform } = require('./platform');

const RESUME_COUNTDOWN = 3; // 切后台回来倒数 3 秒再继续
const OVER_GUARD = 0.5;     // 结算后半秒内不响应点击，防止连点误触

function hit(b, x, y) {
  return !!b && x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h;
}

function createGame(deps) {
  deps = deps || {};
  const platform = deps.platform || createPlatform();
  const view = deps.view || createView();
  const audio = deps.audio || createAudio(platform);
  const ctx = platform.canvas.getContext('2d');

  let scene = 'home';   // home | play | over
  let state = null;
  let result = null;
  let paused = false;   // 在后台
  let countdown = 0;
  let overTime = 0;
  let lastSecond = RULES.duration;
  let toast = null;
  let day = dateKey(new Date());
  let best = 0;
  let pots = 0;
  let running = false;

  function loadDay() {
    const d = dateKey(new Date());
    if (d === day && (best !== 0 || pots !== 0)) return;
    day = d;
    best = Number(platform.storage.get('best:' + day)) || 0;
    pots = Number(platform.storage.get('pots:' + day)) || 0;
  }

  function model() {
    const s = platform.size();
    return {
      scene: scene,
      state: state,
      result: result,
      countdown: countdown,
      toast: toast,
      day: day,
      best: best,
      pots: pots,
      w: s.w,
      h: s.h,
      dpr: s.dpr,
      safeTop: s.safeTop || 0,
    };
  }

  function startRound() {
    loadDay();
    state = rules.createState(rules.hashSeed(day));
    scene = 'play';
    result = null;
    paused = false;
    countdown = 0;
    lastSecond = RULES.duration;
    view.reset();
    audio.play('start');
  }

  function settle() {
    const s = rules.summary(state);
    const isBest = s.layers > best;
    if (isBest) {
      best = s.layers;
      platform.storage.set('best:' + day, best);
    }
    pots += 1;
    platform.storage.set('pots:' + day, pots);
    result = {
      layers: s.layers,
      bestCombo: s.bestCombo,
      perfects: s.perfects,
      misses: s.misses,
      title: titleFor(s.layers),
      isBest: isBest,
      best: best,
      pots: pots,
      day: day,
    };
    scene = 'over';
    overTime = 0;
    audio.play('over');
    platform.vibrate('medium');
  }

  function share() {
    const ok = platform.share(TEXT.shareText(result.layers, result.title));
    if (!ok) toast = { text: TEXT.shareFail, life: 1.6 };
  }

  function tap(x, y) {
    if (scene === 'home') {
      startRound();
      return;
    }
    const b = view.buttons(model());
    if (scene === 'play') {
      if (paused || countdown > 0 || !state || state.over) return;
      if (hit(b.settle, x, y)) {
        audio.play('tap');
        rules.finish(state);
        settle();
        return;
      }
      const r = rules.drop(state);
      if (!r) return;
      view.onEvent(r, state);
      if (r.type === 'perfect') {
        audio.play('perfect', { combo: r.combo });
        platform.vibrate('light');
      } else if (r.type === 'land') {
        audio.play('land');
      } else {
        audio.play('miss');
        platform.vibrate('medium');
      }
    } else if (scene === 'over') {
      if (overTime < OVER_GUARD) return;
      if (hit(b.again, x, y)) {
        audio.play('tap');
        startRound();
      } else if (hit(b.share, x, y)) {
        audio.play('tap');
        share();
      }
    }
  }

  function step(dt) {
    if (scene === 'play') {
      if (countdown > 0) {
        countdown -= dt;
        if (countdown <= 0) countdown = 0;
      } else if (!paused) {
        rules.tick(state, dt);
        const sec = Math.ceil(state.timeLeft);
        if (sec !== lastSecond) {
          lastSecond = sec;
          if (sec > 0 && sec <= 5) audio.play('tick');
        }
        if (state.over) settle();
      }
    } else if (scene === 'over') {
      overTime += dt;
    }
    if (toast) {
      toast.life -= dt;
      if (toast.life <= 0) toast = null;
    }
    view.update(dt, model());
  }

  function draw() {
    view.render(ctx, model());
  }

  let last = 0;
  function frame() {
    const now = platform.now();
    const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;
    step(dt);
    draw();
    platform.raf(frame);
  }

  function start() {
    if (running) return;
    running = true;
    loadDay();
    platform.init();
    platform.onTap(tap);
    platform.onHide(function () {
      if (scene === 'play') paused = true;
    });
    platform.onShow(function () {
      if (scene === 'play' && paused) {
        paused = false;
        countdown = RESUME_COUNTDOWN;
      }
    });
    last = platform.now();
    platform.raf(frame);
  }

  return {
    start: start,
    step: step,
    draw: draw,
    tap: tap,
    scene: function () { return scene; },
    state: function () { return state; },
    result: function () { return result; },
    model: model,
    buttons: function () { return view.buttons(model()); },
    platform: platform,
  };
}

module.exports = { createGame };
};
__mods["main"] = function (module, exports, require) {
'use strict';

// 入口：抖音小游戏从 game.js 进这里。

const { createGame } = require('./game');

const game = createGame();
game.start();

module.exports = game;
};
if (typeof module !== 'undefined' && module.exports) { module.exports = __req('game'); } else { __req('main'); }
})();
