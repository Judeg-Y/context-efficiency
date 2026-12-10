// 入口：场景、输入、主循环。规则与内核来自 Game-Anything（见 rules.js / ga-kernel.js），本文件只负责把内核接到 Canvas 视图上。
require('./ga-kernel.js');
require('./rules.js');

const { platform } = require('./platform');
const { createAudio } = require('./audio');
const V = require('./view');
const T = V.T;

// 本项目补充的文案（Game-Anything 原项目没有这两个按钮）
T.start = '开张营业';
T.daily = '每日一摊（同一天同一局）';
T.shareBtn = '分享战绩';

const R = globalThis.GAME_RULES;
const K = globalThis.GAKernel(R);
const canvas = platform.createCanvas();
const ctx = canvas.getContext('2d');
const audio = createAudio(platform);

const app = {
  scene: 'home',
  layout: null,
  rules: R,
  state: null,
  obs: null,
  target: null,
  status: 'playing',
  difficulty: 1,
  mode: 'normal',
  toast: '',
  toastColor: '',
  buttons: [],
  best: { served: 0, coins: 0 },
  shake: 0,
  goalOf,
};

function goalOf(d) { return R.LADDER.goal[d]; }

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
  app.layout = { W: info.width, H: info.height, pad: Math.round(info.width * 0.05) };
}

function seedFor(mode) {
  if (mode === 'daily') {
    const d = new Date();
    return 700000 + ((d.getFullYear() * 372 + d.getMonth() * 31 + d.getDate()) % 10000);
  }
  return 700000 + Math.floor(Math.random() * 10000);
}

function sync() {
  app.state = K.S;
  app.obs = R.env.observe(K.S);
  app.target = R.target(K.S);
  app.status = K.api.status();
}

function startGame(mode) {
  app.mode = mode || 'normal';
  K.api.reset({ seed: seedFor(app.mode), split: 'showcase', difficulty: app.difficulty });
  app.scene = 'play';
  app.toast = '';
  app.shake = 0;
  sync();
  audio.play('tap');
}

function glyph(id) { return id && R.DATA.tiles[id] ? R.DATA.tiles[id].glyph : '？'; }

function showEvent(ev) {
  const ch = R.DATA.chars;
  const lesson = R.LESSONS.has(app.obs.phase);
  if (ev.kind === 'right') {
    const info = ch[ev.made] || { py: '', zh: '' };
    app.toast = V.fmt(T['res.right'], { a: glyph(ev.a), b: glyph(ev.b), c: ev.made, py: info.py });
    app.toastColor = '#E8A33D';
    audio.play('right');
  } else if (ev.kind === 'wrong') {
    app.toast = V.fmt(T['res.wrong'], { made: ev.made, mg: (ch[ev.made] || {}).zh || '' }) + (lesson ? ' ' + T['res.free'] : '');
    app.toastColor = '#C8402F';
    audio.play('wrong');
    platform.vibrate(false);
  } else if (ev.kind === 'fake') {
    app.toast = V.fmt(T['res.fake'], { a: glyph(ev.a), b: glyph(ev.b) }) + (lesson ? ' ' + T['res.free'] : '');
    app.toastColor = '#C8402F';
    audio.play('fake');
    platform.vibrate(false);
  } else if (ev.kind === 'walkout') {
    app.toast = T['res.walk'];
    app.toastColor = '#C8402F';
    app.shake = 0.3;
    audio.play('walkout');
    platform.vibrate(true);
  }
}

function act(id) {
  if (app.scene !== 'play') return;
  if (!K.api.step(id)) return;
  sync();
  const evs = app.state.events || [];
  if (evs.length) showEvent(evs[evs.length - 1]);
  else audio.play('pick');
  if (app.status !== 'playing') {
    app.scene = 'over';
    audio.play(app.status === 'won' ? 'win' : 'lose');
    if (app.state.served > app.best.served || app.state.coins > app.best.coins) {
      app.best = { served: Math.max(app.best.served, app.state.served), coins: Math.max(app.best.coins, app.state.coins) };
      platform.setStorage('pinzi_best', app.best);
    }
  }
}

function onTap(x, y) {
  for (const b of app.buttons) {
    if (x < b.x || x > b.x + b.w || y < b.y || y > b.y + b.h) continue;
    if (b.id === 'start') startGame('normal');
    else if (b.id === 'daily') startGame('daily');
    else if (b.id.indexOf('tier-') === 0) { app.difficulty = Number(b.id.slice(5)); audio.play('tap'); }
    else if (b.id === 'again') startGame(app.mode);
    else if (b.id === 'harder') { app.difficulty = Math.min(3, app.difficulty + 1); startGame('normal'); }
    else if (b.id === 'share') {
      platform.share({
        title: V.fmt(T.share, {
          served: app.state.served, orders: app.state.orders.length, coins: app.state.coins,
          signs: (app.state.signs || []).map((s) => s.c).join(''),
        }),
      });
    } else act(b.id);
    return;
  }
}

let down = null;
platform.onTouch(canvas, {
  start(p) { down = p; audio.unlock(); },
  end(p) {
    if (!down) return;
    const dx = p.x - down.x;
    const dy = p.y - down.y;
    down = null;
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 20) onTap(p.x, p.y);
  },
});

const raf =
  (typeof requestAnimationFrame === 'function' && requestAnimationFrame) ||
  (typeof tt !== 'undefined' && tt.requestAnimationFrame) ||
  function (cb) { return setTimeout(function () { cb(Date.now()); }, 16); };

let last = Date.now();
function frame() {
  const now = Date.now();
  const dt = Math.min(0.05, Math.max(0, (now - last) / 1000));
  last = now;
  if (app.shake > 0) app.shake = Math.max(0, app.shake - dt);
  V.draw(ctx, app);
  raf(frame);
}

resize();
app.best = platform.getStorage('pinzi_best', { served: 0, coins: 0 }) || { served: 0, coins: 0 };
platform.showShareMenu();
globalThis.__PINZI__ = { app, K, R, startGame, onTap, act };
raf(frame);
