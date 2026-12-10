'use strict';

// 渲染核对：用 skia-canvas 真实画出各个场景并导出 PNG，肉眼检查。
// 用法：node tools/render-check.js [输出目录]   默认 /tmp/zz-render

const fs = require('fs');
const path = require('path');
const { Canvas } = require('skia-canvas');
const rules = require('../src/rules');
const { createView } = require('../src/view');
const { titleFor, dateKey } = require('../src/config');

const W = 375;
const H = 812;
const DPR = 2;
const outDir = process.argv[2] || '/tmp/zz-render';
fs.mkdirSync(outDir, { recursive: true });

const DAY = dateKey(new Date());

function baseModel(extra) {
  return Object.assign({
    scene: 'home', state: null, result: null, countdown: 0, toast: null,
    day: DAY, best: 0, pots: 0, w: W, h: H, dpr: DPR, safeTop: 0,
  }, extra || {});
}

function advance(view, model, frames, dt) {
  for (let i = 0; i < frames; i++) view.update(dt || 1 / 60, model);
}

// 造一个局面：前 perfects 次完美，中间夹几刀普通叠上
function buildState(perfects, lands) {
  const s = rules.createState(rules.hashSeed(DAY));
  const events = [];
  for (let i = 0; i < perfects; i++) {
    s.cur.x = rules.topOf(s).x + (i % 4 === 3 ? 0.02 : 0);
    events.push(rules.drop(s));
  }
  for (let i = 0; i < lands; i++) {
    s.cur.x = rules.topOf(s).x + (i % 2 === 0 ? 0.07 : -0.06);
    events.push(rules.drop(s));
  }
  return { state: s, events: events };
}

async function shot(name, model, prep) {
  const view = createView();
  const canvas = new Canvas(W * DPR, H * DPR);
  const ctx = canvas.getContext('2d');
  if (prep) prep(view, model);
  view.render(ctx, model);
  const file = path.join(outDir, name + '.png');
  await canvas.toFile(file);
  console.log('  ' + file);
}

async function main() {
  console.log('渲染核对 → ' + outDir);

  await shot('01-home', baseModel({ best: 23 }), function (view, m) {
    advance(view, m, 150);
  });

  const early = buildState(2, 1);
  const earlyModel = baseModel({ scene: 'play', state: early.state });
  await shot('02-play-early', earlyModel, function (view, m) {
    advance(view, m, 40);
    view.onEvent(early.events[early.events.length - 1]);
    advance(view, m, 6);
  });

  const tall = buildState(18, 4);
  const tallModel = baseModel({ scene: 'play', state: tall.state });
  await shot('03-play-tall', tallModel, function (view, m) {
    advance(view, m, 150);
    // 再补一个完美 + 加宽，让飘字和光圈出现在画面里
    tall.state.cur.x = rules.topOf(tall.state).x;
    view.onEvent(rules.drop(tall.state));
    advance(view, m, 8);
  });

  const miss = buildState(5, 2);
  const missModel = baseModel({ scene: 'play', state: miss.state, countdown: 0 });
  await shot('04-play-miss', missModel, function (view, m) {
    advance(view, m, 60);
    miss.state.cur.x = rules.topOf(miss.state).x + 1.2;
    view.onEvent(rules.drop(miss.state));
    advance(view, m, 12);
  });

  await shot('05-countdown', baseModel({ scene: 'play', state: tall.state, countdown: 2.4 }), function (view, m) {
    advance(view, m, 90);
  });

  const overState = buildState(21, 5).state;
  rules.tick(overState, 60);
  const sum = rules.summary(overState);
  await shot('06-over', baseModel({
    scene: 'over',
    state: overState,
    best: sum.layers,
    result: {
      layers: sum.layers, bestCombo: sum.bestCombo, perfects: sum.perfects, misses: sum.misses,
      title: titleFor(sum.layers), isBest: true, best: sum.layers, pots: 1, day: DAY,
    },
  }), function (view, m) {
    advance(view, m, 60);
  });

  const lowState = buildState(1, 6).state;
  rules.tick(lowState, 60);
  const low = rules.summary(lowState);
  await shot('07-over-low', baseModel({
    scene: 'over',
    state: lowState,
    best: 26,
    result: {
      layers: low.layers, bestCombo: low.bestCombo, perfects: low.perfects, misses: low.misses,
      title: titleFor(low.layers), isBest: false, best: 26, pots: 3, day: DAY,
    },
  }), function (view, m) {
    advance(view, m, 60);
  });

  // 刘海屏：HUD 整体下移
  await shot('08-notch', baseModel({ scene: 'play', state: early.state, safeTop: 44 }), function (view, m) {
    advance(view, m, 60);
  });
}

main().catch(function (e) {
  console.error(e);
  process.exit(1);
});
