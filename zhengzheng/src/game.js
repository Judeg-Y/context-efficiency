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
