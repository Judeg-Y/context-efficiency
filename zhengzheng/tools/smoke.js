'use strict';

// 冒烟测试：用假的 tt / 假的 DOM 跑构建产物 game.js，走完整局，再连跑 10 分钟。
// 用法：node --expose-gc tools/smoke.js

const assert = require('assert');
const path = require('path');

const ALLOWED_CTX = new Set([
  'save', 'restore', 'scale', 'translate', 'rotate', 'beginPath', 'closePath', 'moveTo', 'lineTo',
  'quadraticCurveTo', 'bezierCurveTo', 'arc', 'rect', 'fill', 'stroke', 'clip',
  'fillRect', 'strokeRect', 'clearRect', 'fillText', 'strokeText', 'measureText',
  'createLinearGradient', 'createRadialGradient', 'setLineDash',
]);

function makeCtx() {
  const used = new Set();
  const grad = { addColorStop: function () {} };
  const base = {
    measureText: function (s) { return { width: String(s).length * 10 }; },
    createLinearGradient: function () { return grad; },
    createRadialGradient: function () { return grad; },
  };
  const ctx = new Proxy(base, {
    get: function (t, k) {
      if (k in t) return t[k];
      if (typeof k === 'string') {
        used.add(k);
        return function () {};
      }
      return undefined;
    },
    set: function (t, k, v) { t[k] = v; return true; },
  });
  return { ctx: ctx, used: used };
}

function makeAudio() {
  const stat = { osc: 0 };
  const audio = {
    currentTime: 0,
    state: 'running',
    destination: {},
    resume: function () {},
    createOscillator: function () {
      stat.osc += 1;
      return {
        type: '',
        frequency: { setValueAtTime: function () {}, exponentialRampToValueAtTime: function () {} },
        connect: function () {},
        start: function () {},
        stop: function () {},
      };
    },
    createGain: function () {
      return {
        gain: { setValueAtTime: function () {}, exponentialRampToValueAtTime: function () {} },
        connect: function () {},
      };
    },
  };
  return { audio: audio, stat: stat };
}

let rafQueue = null;
const DT = 1 / 60;

// 随便点点：每 24 帧点一下，点在左下角，避开"关火结算"按钮
function playUntilOver(game, touch, maxFrames) {
  let frames = 0;
  while (game.scene() === 'play' && frames < maxFrames) {
    game.step(DT);
    game.draw();
    if (frames % 24 === 0) touch(60, 600);
    frames += 1;
  }
  return frames;
}

// 平台准入要求持续运行 10 分钟无问题：连跑 36000 帧，结算后自动"再来一笼"
function soak(game, touch, frames) {
  if (global.gc) global.gc();
  const before = process.memoryUsage().heapUsed;
  let rounds = 0;
  for (let i = 0; i < frames; i++) {
    game.step(DT);
    game.draw();
    if (i % 20 === 0) {
      if (game.scene() === 'play') {
        touch(60, 600);
      } else if (game.scene() === 'over') {
        const a = game.buttons().again;
        if (a) {
          touch(a.x + 5, a.y + 5);
          if (game.scene() === 'play') rounds += 1;
        }
      }
    }
  }
  if (global.gc) global.gc();
  const grew = (process.memoryUsage().heapUsed - before) / 1048576;
  if (global.gc) assert.ok(grew < 40, '10 分钟内存增长 ' + grew.toFixed(1) + 'MB');
  assert.ok(rounds >= 8, '10 分钟内至少跑了 8 局，实际 ' + rounds);
  return { rounds: rounds, grew: grew };
}

function scenarioTT(bundle) {
  const { ctx, used } = makeCtx();
  const { audio, stat } = makeAudio();
  const canvas = { width: 0, height: 0, getContext: function () { return ctx; } };
  const store = {};
  const handlers = {};
  const shares = [];
  const vibes = [];

  global.tt = {
    createCanvas: function () { return canvas; },
    getSystemInfoSync: function () {
      return {
        windowWidth: 375, windowHeight: 812, pixelRatio: 2,
        safeArea: { left: 0, top: 44, right: 375, bottom: 778, width: 375, height: 734 },
      };
    },
    onTouchStart: function (cb) { handlers.touch = cb; },
    onTouchEnd: function () {},
    onHide: function (cb) { handlers.hide = cb; },
    onShow: function (cb) { handlers.show = cb; },
    getStorageSync: function (k) { return k in store ? store[k] : ''; },
    setStorageSync: function (k, v) { store[k] = v; },
    vibrateShort: function (o) { vibes.push(o.type); },
    shareAppMessage: function (o) { shares.push(o.title); },
    showShareMenu: function () {},
    getAudioContext: function () { return audio; },
  };
  global.requestAnimationFrame = function (fn) { rafQueue = fn; return 1; };

  const game = bundle.createGame();
  game.start();
  assert.ok(rafQueue, '主循环已挂到 requestAnimationFrame');
  rafQueue(); // 走一次真实帧循环
  assert.ok(rafQueue, '帧循环会继续排下一帧');
  assert.strictEqual(canvas.width, 750);
  assert.strictEqual(canvas.height, 1624);

  const touch = function (x, y) { handlers.touch({ touches: [{ clientX: x, clientY: y }] }); };

  assert.strictEqual(game.scene(), 'home');
  game.step(DT);
  game.draw();
  assert.strictEqual(game.model().safeTop, 44, '刘海屏安全区传到了渲染层');
  touch(180, 400);
  assert.strictEqual(game.scene(), 'play');
  assert.strictEqual(game.state().timeLeft, 60);
  assert.ok(game.buttons().settle.y >= 44, '关火结算按钮让开了刘海');

  const frames = playUntilOver(game, touch, 5000);
  assert.strictEqual(game.scene(), 'over', '60 秒后自动结算');
  assert.ok(frames > 3500 && frames < 3700, '一局约 60 秒，实际帧数 ' + frames);

  const r = game.result();
  assert.ok(r.layers > 0, '乱点也能叠上几层');
  assert.strictEqual(r.title.length > 0, true);
  assert.strictEqual(r.best, r.layers);
  assert.strictEqual(r.pots, 1);
  assert.ok(store['best:' + r.day] === r.layers);
  assert.ok(store['pots:' + r.day] === 1);
  assert.ok(stat.osc > 0, '音效有被合成');
  assert.ok(vibes.length > 0);

  // 结算后半秒内点"再来一笼"无效，防止连点误触
  const btns = game.buttons();
  assert.ok(btns.again && btns.share);
  touch(btns.again.x + 10, btns.again.y + 10);
  assert.strictEqual(game.scene(), 'over');
  for (let i = 0; i < 40; i++) game.step(DT);
  touch(btns.again.x + 10, btns.again.y + 10);
  assert.strictEqual(game.scene(), 'play');
  assert.strictEqual(game.state().timeLeft, 60);
  assert.strictEqual(game.state().layers, 0);

  // 切后台：暂停；回来：倒数 3 秒再继续
  for (let i = 0; i < 60; i++) game.step(DT);
  const t1 = game.state().timeLeft;
  handlers.hide();
  for (let i = 0; i < 120; i++) game.step(DT);
  assert.strictEqual(game.state().timeLeft, t1, '后台不计时');
  handlers.show();
  assert.strictEqual(game.model().countdown, 3);
  touch(60, 600); // 倒数期间点击不放下
  assert.strictEqual(game.state().layers, 0);
  for (let i = 0; i < 200; i++) game.step(DT);
  assert.ok(game.state().timeLeft < t1, '倒数结束后继续计时');

  // 关火结算按钮
  const settle = game.buttons().settle;
  touch(settle.x + settle.w / 2, settle.y + settle.h / 2);
  assert.strictEqual(game.scene(), 'over');
  assert.strictEqual(game.result().pots, 2);
  assert.strictEqual(game.result().best, r.layers, '第二锅没超过第一锅，最佳不变');

  // 分享
  for (let i = 0; i < 40; i++) game.step(DT);
  const shareBtn = game.buttons().share;
  touch(shareBtn.x + shareBtn.w / 2, shareBtn.y + shareBtn.h / 2);
  assert.strictEqual(shares.length, 1);
  assert.ok(shares[0].indexOf(String(game.result().layers)) >= 0);

  for (const name of used) {
    assert.ok(ALLOWED_CTX.has(name), '用到了未列入白名单的画布方法：' + name);
  }
  console.log('  ok  抖音路径：开局 → 60 秒结算 → 再来一笼 → 切后台暂停 → 关火结算 → 分享');
  console.log('      画布方法：' + Array.from(used).sort().join(', '));

  const s = soak(game, touch, 36000);
  console.log('  ok  连跑 10 分钟（36000 帧）：' + s.rounds + ' 局，无异常，内存增长 ' + s.grew.toFixed(1) + 'MB');

  delete global.tt;
  delete global.requestAnimationFrame;
  return { layers: r.layers };
}

function scenarioBrowser(bundle) {
  const { ctx, used } = makeCtx();
  const { audio } = makeAudio();
  const store = {};
  const canvasListeners = {};
  const docListeners = {};
  const canvas = {
    width: 0, height: 0,
    getContext: function () { return ctx; },
    getBoundingClientRect: function () { return { left: 0, top: 0, width: 390, height: 844 }; },
    addEventListener: function (name, cb) { canvasListeners[name] = cb; },
  };
  global.document = {
    hidden: false,
    getElementById: function () { return canvas; },
    createElement: function () { return canvas; },
    body: { appendChild: function () {} },
    addEventListener: function (name, cb) { docListeners[name] = cb; },
  };
  global.window = {
    devicePixelRatio: 3,
    addEventListener: function () {},
    localStorage: {
      getItem: function (k) { return k in store ? store[k] : null; },
      setItem: function (k, v) { store[k] = v; },
    },
    requestAnimationFrame: function (fn) { rafQueue = fn; return 1; },
    AudioContext: function () { return audio; },
  };

  const game = bundle.createGame();
  game.start();
  assert.strictEqual(game.platform.kind, 'browser');
  assert.strictEqual(canvas.width, 1170);

  canvasListeners.touchstart({ preventDefault: function () {}, changedTouches: [{ clientX: 100, clientY: 300 }] });
  assert.strictEqual(game.scene(), 'play');
  // 触屏之后紧跟的鼠标事件不应重复触发
  canvasListeners.mousedown({ clientX: 100, clientY: 300 });
  assert.strictEqual(game.state().layers, 0);

  const frames = playUntilOver(game, function (x, y) {
    canvasListeners.touchstart({ preventDefault: function () {}, changedTouches: [{ clientX: x, clientY: y }] });
  }, 5000);
  assert.strictEqual(game.scene(), 'over');
  const r = game.result();
  assert.ok(r.layers > 0);
  assert.strictEqual(JSON.parse(store['best:' + r.day]), r.layers);

  // 浏览器没有分享接口时给出提示而不是报错
  for (let i = 0; i < 40; i++) game.step(DT);
  const shareBtn = game.buttons().share;
  canvasListeners.touchstart({
    preventDefault: function () {},
    changedTouches: [{ clientX: shareBtn.x + 5, clientY: shareBtn.y + 5 }],
  });
  game.draw();
  assert.ok(game.model().toast, '不支持分享时给出提示');

  // 页面切走再回来：暂停 → 倒数 3 秒
  const again = game.buttons().again;
  canvasListeners.touchstart({
    preventDefault: function () {},
    changedTouches: [{ clientX: again.x + 5, clientY: again.y + 5 }],
  });
  assert.strictEqual(game.scene(), 'play');
  for (let i = 0; i < 30; i++) game.step(DT);
  const t1 = game.state().timeLeft;
  global.document.hidden = true;
  docListeners.visibilitychange();
  for (let i = 0; i < 60; i++) game.step(DT);
  assert.strictEqual(game.state().timeLeft, t1, '页面切走不计时');
  global.document.hidden = false;
  docListeners.visibilitychange();
  assert.strictEqual(game.model().countdown, 3);

  for (const name of used) {
    assert.ok(ALLOWED_CTX.has(name), '用到了未列入白名单的画布方法：' + name);
  }
  console.log('  ok  浏览器路径：触摸开局 → 结算 → 本地存储 → 分享降级提示（' + frames + ' 帧）');
  delete global.document;
  delete global.window;
}

console.log('smoke');
const bundle = require(path.join(__dirname, '..', 'game.js'));
const a = scenarioTT(bundle);
scenarioBrowser(bundle);
console.log('\n冒烟通过（乱点一局叠了 ' + a.layers + ' 层）');
