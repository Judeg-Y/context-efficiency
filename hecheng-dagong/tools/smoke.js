// 沙箱冒烟测试：用假的 tt 与假的 Canvas 驱动打包后的 game.js，跑完整流程，确认无异常、无卡死。
// 用法：node tools/smoke.js
const assert = require('assert');
const path = require('path');

const frames = [];
globalThis.requestAnimationFrame = (cb) => { frames.push(cb); return frames.length; };
function step(n) {
  for (let i = 0; i < (n || 1); i++) {
    const cb = frames.shift();
    if (cb) cb(Date.now());
  }
}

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
  onTouchMove: (f) => { touch.move = f; },
  onTouchEnd: (f) => { touch.end = f; },
  getStorageSync: (k) => (storage.has(k) ? storage.get(k) : ''),
  setStorageSync: (k, v) => storage.set(k, v),
  vibrateShort: noop,
  shareAppMessage: (o) => shares.push(o),
  showShareMenu: noop,
  getAudioContext: () => ({
    state: 'running', currentTime: 0, destination: {},
    createOscillator: () => ({
      type: 'sine',
      frequency: { setValueAtTime: noop, exponentialRampToValueAtTime: noop },
      connect: noop, start: noop, stop: noop,
    }),
    createGain: () => ({ gain: { setValueAtTime: noop, exponentialRampToValueAtTime: noop }, connect: noop }),
  }),
};

require(path.resolve(__dirname, '..', 'game.js'));
const G = globalThis.__HEGONG__;
assert.ok(G, '未暴露调试句柄');
const { app, core } = G;

function tap(x, y) {
  touch.start({ clientX: x, clientY: y });
  touch.end({ clientX: x, clientY: y });
}
function tapRect(r) { tap(r.x + r.w / 2, r.y + r.h / 2); }
function swipe(dx, dy) {
  touch.start({ clientX: 180, clientY: 400 });
  touch.end({ clientX: 180 + dx, clientY: 400 + dy });
}
const DIRS = [[0, -60], [60, 0], [0, 60], [-60, 0]];

step(3);
assert.strictEqual(app.scene, 'home', '应停在首页');
assert.ok(app.layout && app.layout.boardSize > 0, '布局未计算');

// 首页 → 开始
tapRect(app.layout.rects.start);
step(2);
assert.strictEqual(app.scene, 'play', '点击开始后应进入游戏');
assert.strictEqual(core.listTiles(app.state).length, 2, '开局应有 2 个员工');

// 玩法说明开关
tapRect(app.layout.rects.help);
step(1);
assert.strictEqual(app.helpOpen, true, '应打开玩法说明');
swipe(60, 0);
step(1);
tapRect(app.layout.rects.helpOk);
step(1);
assert.strictEqual(app.helpOpen, false, '应关闭玩法说明');

// 分享
tapRect(app.layout.rects.share);
assert.strictEqual(shares.length, 1, '应触发一次分享');
assert.ok(shares[0].title.indexOf('合成打工人') >= 0, '分享标题应带游戏名');

// 打完整局：随机滑动；卡住时用摸鱼券自救（和真实玩家一样），偶尔主动用一张
let moves = 0;
let ticketUses = 0;
function useOneTicket() {
  tapRect(app.layout.rects.ticket);
  step(1);
  assert.strictEqual(app.ticketArmed, true, '应进入选格模式');
  const cells = core.listTiles(app.state);
  const c = cells[Math.floor(Math.random() * cells.length)];
  tap(app.layout.bx + (c.c + 0.5) * app.layout.cell, app.layout.by + (c.r + 0.5) * app.layout.cell);
  step(2);
  ticketUses++;
}
while (app.scene === 'play' && moves < 8000) {
  if (app.state.tickets > 0 && moves % 53 === 0) useOneTicket();
  let moved = false;
  const start = moves % 4;
  for (let k = 0; k < 4 && !moved && app.scene === 'play'; k++) {
    const before = app.state.steps;
    swipe(DIRS[(start + k) % 4][0], DIRS[(start + k) % 4][1]);
    step(1);
    moves++;
    moved = app.state.steps !== before;
  }
  if (!moved && app.scene === 'play') {
    assert.ok(app.state.tickets > 0, '四个方向都走不动却没有摸鱼券，逻辑漏判');
    useOneTicket();
  }
}
assert.strictEqual(app.scene, 'over', '对局应在有限步内结束，实际步数 ' + moves);
assert.ok(app.report && app.report.title, '缺少结算报告');
assert.ok(app.state.score > 0, '薪资应为正');
assert.ok(storage.get('hegong_best'), '未写入最高记录');
step(3);

// 结算页 → 再来一局
tapRect(app.layout.rects.again);
step(2);
assert.strictEqual(app.scene, 'play', '再来一局应重新开局');
assert.strictEqual(app.state.steps, 0, '新局步数应为 0');
assert.strictEqual(core.listTiles(app.state).length, 2);

// 重开按钮
swipe(60, 0);
step(1);
tapRect(app.layout.rects.restart);
step(1);
assert.strictEqual(app.state.steps, 0, '重开应清零步数');

// 每日挑战
app.scene = 'home';
app.dailyDone = false;
tapRect(app.layout.rects.daily);
step(2);
assert.strictEqual(app.scene, 'play', '每日挑战应能开局');
assert.strictEqual(app.mode, 'daily');

console.log('冒烟测试通过：对局步数 ' + moves + '，摸鱼券使用 ' + ticketUses + ' 次，薪资 ' + app.state.score);
