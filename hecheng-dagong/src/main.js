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
