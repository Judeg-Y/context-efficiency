// 画面自检：用 skia-canvas 真实渲染各场景并导出 PNG，人工/肉眼核对布局与文字。
// 用法：node tools/render-check.js [输出目录]
const path = require('path');
const fs = require('fs');
const { Canvas } = require('skia-canvas');

const outDir = process.argv[2] || '/tmp/hegong-shots';
fs.mkdirSync(outDir, { recursive: true });

const frames = [];
globalThis.requestAnimationFrame = (cb) => { frames.push(cb); return frames.length; };
function step(n) { for (let i = 0; i < (n || 1); i++) { const cb = frames.shift(); if (cb) cb(Date.now()); } }

const W = 375, H = 812, DPR = 2;
const canvas = new Canvas(W * DPR, H * DPR);
const storage = new Map();
const touch = {};
const noop = () => {};
globalThis.tt = {
  createCanvas: () => canvas,
  getSystemInfoSync: () => ({ windowWidth: W, windowHeight: H, pixelRatio: DPR }),
  onTouchStart: (f) => { touch.start = f; },
  onTouchMove: (f) => { touch.move = f; },
  onTouchEnd: (f) => { touch.end = f; },
  getStorageSync: (k) => (storage.has(k) ? storage.get(k) : ''),
  setStorageSync: (k, v) => storage.set(k, v),
  vibrateShort: noop,
  shareAppMessage: noop,
  showShareMenu: noop,
  getAudioContext: () => null,
};

require(path.resolve(__dirname, '..', 'game.js'));
const G = globalThis.__HEGONG__;
const { app, core } = G;

function tap(x, y) { touch.start({ clientX: x, clientY: y }); touch.end({ clientX: x, clientY: y }); }
function tapRect(r) { tap(r.x + r.w / 2, r.y + r.h / 2); }
function swipe(dx, dy) { touch.start({ clientX: 180, clientY: 420 }); touch.end({ clientX: 180 + dx, clientY: 420 + dy }); }
async function shot(name) {
  step(2);
  await canvas.toFile(path.join(outDir, name + '.png'));
  console.log('已导出 ' + name + '.png');
}

(async () => {
  step(3);
  await shot('01-home');

  tapRect(app.layout.rects.start);
  step(2);
  // 构造一个有代表性的局面：多个职级 + 加班格 + 画饼
  const s = app.state;
  s.grid = Array.from({ length: 4 }, () => new Array(4).fill(null));
  const put = (r, c, lv, kind, frozen) => {
    s.grid[r][c] = { id: s.nextId++, level: lv, kind: kind || 'worker', frozen: !!frozen };
  };
  put(0, 0, 1); put(0, 1, 2); put(0, 2, 3); put(0, 3, 4);
  put(1, 0, 5); put(1, 1, 6, 'worker', true); put(1, 2, 0, 'wild'); put(1, 3, 2);
  put(2, 0, 3); put(2, 1, 1); put(2, 2, 7); put(2, 3, 8);
  put(3, 0, 1); put(3, 1, 2); put(3, 2, 1); put(3, 3, 10);
  s.maxLevel = 10; s.score = 12860; s.tickets = 1; s.fish = 26;
  app.quote = '这个需求很简单，明天能上线吧？';
  app.hint = '滑动屏幕，合成同级打工人';
  app.hintT = 99;
  G.view.reset();
  G.view.sync(app.layout, s, null);
  step(20);
  await shot('02-play');

  tapRect(app.layout.rects.ticket);
  step(1);
  await shot('03-ticket-armed');

  tapRect(app.layout.rects.help);
  step(1);
  await shot('04-help');
  tapRect(app.layout.rects.helpOk);
  step(1);

  // 打几步再触发结算
  for (let i = 0; i < 6; i++) { swipe(60, 0); step(2); swipe(0, 60); step(2); }
  s.over = true;
  app.scene = 'over';
  app.report = { title: require('../src/config').pickTitle(s) };
  app.canRevive = false;
  step(3);
  await shot('05-over');
  console.log('输出目录：' + outDir);
})();
