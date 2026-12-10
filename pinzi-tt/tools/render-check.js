// 画面自检：用 skia-canvas 真实渲染各场景并导出 PNG，供肉眼核对布局与文字。
// 用法：node tools/render-check.js [输出目录]
const path = require('path');
const fs = require('fs');
const { Canvas } = require('skia-canvas');

const outDir = process.argv[2] || '/tmp/pinzi-shots';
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
  onTouchEnd: (f) => { touch.end = f; },
  getStorageSync: (k) => (storage.has(k) ? storage.get(k) : ''),
  setStorageSync: (k, v) => storage.set(k, v),
  vibrateShort: noop, shareAppMessage: noop, showShareMenu: noop,
  getAudioContext: () => null,
};

require(path.resolve(__dirname, '..', 'game.js'));
const { app, K, R } = globalThis.__PINZI__;

function tap(x, y) { touch.start({ clientX: x, clientY: y }); touch.end({ clientX: x, clientY: y }); }
function tapId(id) {
  step(1);
  const b = app.buttons.find((x) => x.id === id);
  if (!b) throw new Error('找不到按钮 ' + id);
  tap(b.x + b.w / 2, b.y + b.h / 2);
  step(1);
}
async function shot(name) { step(2); await canvas.toFile(path.join(outDir, name + '.png')); console.log('已导出 ' + name + '.png'); }

(async () => {
  step(3);
  await shot('01-home');

  tapId('start');
  await shot('02-play');

  // 走两步正确选择，触发「答对」反馈
  const t = R.target(K.S);
  tapId('a-' + t.a);
  const t2 = R.target(K.S);
  tapId('b-' + t2.b);
  await shot('03-right');

  // 故意答错一次
  const wrong = K.api.legalActions().find((a) => a.slot === 'a' && a.part !== R.target(K.S).a);
  if (wrong) tapId(wrong.id);
  await shot('04-wrong');

  while (app.scene === 'play') {
    const tg = R.target(K.S);
    const legal = K.api.legalActions();
    let id = !app.obs.slotA ? 'a-' + tg.a : !app.obs.slotB ? 'b-' + tg.b : 'clear';
    if (!legal.some((a) => a.id === id)) id = legal[0].id;
    tapId(id);
  }
  await shot('05-over');
  console.log('输出目录：' + outDir);
})();
