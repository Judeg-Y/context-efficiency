// 冒烟测试：用假的 tt 与假 Canvas 驱动打包后的 game.js，走完整流程，确认无异常、无卡死。
// 用法：node tools/smoke.js
const assert = require('assert');
const path = require('path');

const frames = [];
globalThis.requestAnimationFrame = (cb) => { frames.push(cb); return frames.length; };
function step(n) { for (let i = 0; i < (n || 1); i++) { const cb = frames.shift(); if (cb) cb(Date.now()); } }

const storage = new Map();
const shares = [];
const touch = {};
const noop = () => {};
const gradient = { addColorStop: noop };
const ctx = new Proxy({}, {
  get(_, k) {
    if (k === 'measureText') return (s) => ({ width: String(s).length * 10 });
    if (k === 'createLinearGradient' || k === 'createRadialGradient') return () => gradient;
    return noop;
  },
  set() { return true; },
});
const canvas = {
  width: 750, height: 1624, getContext: () => ctx,
  addEventListener: noop, getBoundingClientRect: () => ({ left: 0, top: 0 }),
};

globalThis.tt = {
  createCanvas: () => canvas,
  getSystemInfoSync: () => ({ windowWidth: 375, windowHeight: 812, pixelRatio: 2 }),
  onTouchStart: (f) => { touch.start = f; },
  onTouchEnd: (f) => { touch.end = f; },
  getStorageSync: (k) => (storage.has(k) ? storage.get(k) : ''),
  setStorageSync: (k, v) => storage.set(k, v),
  vibrateShort: noop,
  shareAppMessage: (o) => shares.push(o),
  showShareMenu: noop,
  getAudioContext: () => null,
};

require(path.resolve(__dirname, '..', 'game.js'));
const G = globalThis.__PINZI__;
assert.ok(G, '未暴露调试句柄');
const { app, K, R } = G;

function tap(x, y) { touch.start({ clientX: x, clientY: y }); touch.end({ clientX: x, clientY: y }); }
function tapId(id) {
  step(1); // 重新绘制以刷新按钮表
  const b = app.buttons.find((x) => x.id === id);
  assert.ok(b, '找不到按钮 ' + id);
  tap(b.x + b.w / 2, b.y + b.h / 2);
  step(1);
}

step(3);
assert.strictEqual(app.scene, 'home', '应停在首页');
assert.ok(app.buttons.some((b) => b.id === 'start'), '首页应有开始按钮');

tapId('tier-1');
assert.strictEqual(app.difficulty, 1);
tapId('start');
assert.strictEqual(app.scene, 'play', '点击开张后应进入游戏');
assert.ok(app.obs && app.obs.rackA.length > 0 && app.obs.rackB.length > 0, '货架应有部件');

// 用「知道答案」的策略打完一局：按目标字的义符/声旁选
let steps = 0;
while (app.scene === 'play' && steps < 2000) {
  const tgt = R.target(K.S);
  const legal = K.api.legalActions();
  let id = null;
  if (!app.obs.slotA) id = 'a-' + tgt.a;
  else if (!app.obs.slotB) id = 'b-' + tgt.b;
  else id = 'clear';
  if (!legal.some((a) => a.id === id)) id = legal[0].id;
  tapId(id);
  steps++;
}
assert.strictEqual(app.scene, 'over', '对局应在有限步内结束，实际 ' + steps + ' 步');
assert.strictEqual(app.status, 'won', '按正确答案应能通关');
assert.ok(app.state.served >= app.state.goal, '通关时服务数应达标');
assert.ok(storage.get('pinzi_best'), '未写入最好成绩');

// 结算页：分享 + 再来一局
step(1);
const share = app.buttons.find((b) => b.id === 'share');
if (share) { tap(share.x + share.w / 2, share.y + share.h / 2); assert.strictEqual(shares.length, 1, '应触发分享'); }
tapId('again');
assert.strictEqual(app.scene, 'play', '再来一局应重新开局');
assert.strictEqual(app.state.at, 0, '新局应从第一位顾客开始');

// 故意乱选，确认会输且不会卡死
let bad = 0;
while (app.scene === 'play' && bad < 3000) {
  const legal = K.api.legalActions().filter((a) => a.id !== 'wait');
  const pick = legal[bad % legal.length];
  tapId(pick.id);
  bad++;
}
assert.strictEqual(app.scene, 'over', '乱选也应在有限步内结束');
console.log('冒烟测试通过：正解通关 ' + steps + ' 步，乱选 ' + bad + ' 步后结束（' + app.status + '）');
