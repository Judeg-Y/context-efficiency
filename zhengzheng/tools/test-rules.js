'use strict';

// 规则层单测：node tools/test-rules.js
const assert = require('assert');
const R = require('../src/rules');
const { RULES } = R;

let passed = 0;
function test(name, fn) {
  fn();
  passed += 1;
  console.log('  ok  ' + name);
}

function runScripted(seed, script, flags) {
  const s = R.createState(seed, flags);
  for (const step of script) {
    if (step.t) R.tick(s, step.t);
    if (step.drop) R.drop(s);
  }
  return s;
}

function randScript(seed, n) {
  let x = seed >>> 0;
  const next = () => {
    x = (Math.imul(x, 1664525) + 1013904223) >>> 0;
    return x / 4294967296;
  };
  const out = [];
  for (let i = 0; i < n; i++) out.push({ t: 0.05 + next() * 0.6, drop: next() < 0.9 });
  return out;
}

function place(state, dx) {
  state.cur.x = R.topOf(state).x + dx;
}

console.log('rules');

test('同种子同操作 => 完全相同的结果', () => {
  const script = randScript(7, 120);
  const a = runScripted(20251210, script);
  const b = runScripted(20251210, script);
  assert.deepStrictEqual(R.summary(a), R.summary(b));
  assert.deepStrictEqual(a.stack, b.stack);
  assert.strictEqual(a.cur.x, b.cur.x);
});

test('不同种子 => 开局不同', () => {
  const a = R.createState(1);
  const b = R.createState(2);
  const seqA = [];
  const seqB = [];
  for (let i = 0; i < 6; i++) {
    seqA.push(a.cur.x);
    seqB.push(b.cur.x);
    R.drop(a);
    R.drop(b);
  }
  assert.notDeepStrictEqual(seqA, seqB);
});

test('60 秒到点即结算，之后不能再放', () => {
  const s = R.createState(5);
  for (let i = 0; i < 59 * 60; i++) R.tick(s, 1 / 60);
  assert.strictEqual(s.over, false);
  R.tick(s, 1.5);
  assert.strictEqual(s.over, true);
  assert.strictEqual(s.timeLeft, 0);
  const before = s.layers;
  assert.strictEqual(R.drop(s), null);
  assert.strictEqual(s.layers, before);
  const t = s.timeLeft;
  R.tick(s, 1);
  assert.strictEqual(s.timeLeft, t);
});

test('没叠上：只作废这一笼，不断局、不掉层、连击清零', () => {
  const s = R.createState(9);
  place(s, 0);
  R.drop(s);
  assert.strictEqual(s.combo, 1);
  place(s, 5); // 完全错开
  const layers = s.layers;
  const depth = s.stack.length;
  const r = R.drop(s);
  assert.strictEqual(r.type, 'miss');
  assert.strictEqual(s.layers, layers);
  assert.strictEqual(s.stack.length, depth);
  assert.strictEqual(s.combo, 0);
  assert.strictEqual(s.over, false);
  assert.strictEqual(s.misses, 1);
});

test('重叠太窄也算没叠上', () => {
  const s = R.createState(9);
  place(s, RULES.baseWidth - RULES.minWidth + 0.001);
  assert.strictEqual(R.drop(s).type, 'miss');
});

test('完美：不裁切、对齐到下面那层', () => {
  const s = R.createState(3);
  place(s, RULES.perfectEps * 0.9);
  const top = R.topOf(s);
  const r = R.drop(s);
  assert.strictEqual(r.type, 'perfect');
  assert.strictEqual(r.w, top.w);
  assert.strictEqual(r.x, top.x);
  assert.strictEqual(s.combo, 1);
  assert.strictEqual(s.perfects, 1);
});

test('连续完美 3 次加宽 0.12，封顶 1.0', () => {
  const s = R.createState(3);
  place(s, 0.2); // 先裁一刀
  R.drop(s);
  const w0 = R.topOf(s).w;
  place(s, 0);
  assert.strictEqual(R.drop(s).widened, false);
  place(s, 0);
  assert.strictEqual(R.drop(s).widened, false);
  place(s, 0);
  const r = R.drop(s);
  assert.strictEqual(r.type, 'perfect');
  assert.strictEqual(r.widened, true);
  assert.ok(Math.abs(R.topOf(s).w - (w0 + RULES.widenBy)) < 1e-9);
  for (let i = 0; i < 30; i++) {
    place(s, 0);
    R.drop(s);
  }
  assert.strictEqual(R.topOf(s).w, RULES.maxWidth);
});

test('普通叠上：裁掉错开的那一截，剩下一截居中', () => {
  const s = R.createState(3);
  place(s, 0.2);
  const r = R.drop(s);
  assert.strictEqual(r.type, 'land');
  assert.ok(Math.abs(r.w - 0.8) < 1e-9);
  assert.ok(Math.abs(r.x - 0.1) < 1e-9);
  assert.ok(Math.abs(r.cut.w - 0.2) < 1e-9);
  assert.ok(Math.abs(r.cut.x - 0.6) < 1e-9);
  assert.strictEqual(s.combo, 0);
});

test('速度随层数上升并封顶', () => {
  assert.strictEqual(R.speedFor(0), RULES.baseSpeed);
  assert.strictEqual(R.speedFor(10), RULES.baseSpeed + 10 * RULES.speedStep);
  assert.strictEqual(R.speedFor(999), RULES.maxSpeed);
});

test('待放蒸笼始终在滑动范围内', () => {
  const s = R.createState(11);
  for (let i = 0; i < 5000; i++) {
    R.tick(s, 1 / 30);
    assert.ok(Math.abs(s.cur.x) <= RULES.slideRange + 1e-9);
  }
});

test('关火结算按钮：随时可结算', () => {
  const s = R.createState(11);
  R.drop(s);
  R.finish(s);
  assert.strictEqual(s.over, true);
  assert.strictEqual(R.drop(s), null);
  assert.strictEqual(R.summary(s).layers, 1);
});

test('消融开关：关掉"完美保留"后完美也会被裁', () => {
  const s = R.createState(3, { perfectKeepsWidth: false });
  place(s, RULES.perfectEps * 0.9);
  const r = R.drop(s);
  assert.strictEqual(r.type, 'land');
  assert.ok(r.w < RULES.baseWidth);
});

test('消融开关：关掉"加宽"后连续完美不加宽', () => {
  const s = R.createState(3, { perfectWidens: false });
  place(s, 0.3);
  R.drop(s);
  const w0 = R.topOf(s).w;
  for (let i = 0; i < 9; i++) {
    place(s, 0);
    R.drop(s);
  }
  assert.strictEqual(R.topOf(s).w, w0);
  assert.strictEqual(s.bestCombo, 9);
});

test('随机乱点 300 局：层数只增不减、宽度合法、塔不歪出底座', () => {
  let total = 0;
  for (let seed = 1; seed <= 300; seed++) {
    const s = R.createState(seed);
    const script = randScript(seed * 7919, 400);
    let last = 0;
    for (const step of script) {
      R.tick(s, step.t);
      if (s.over) break;
      if (step.drop) R.drop(s);
      assert.ok(s.layers >= last);
      last = s.layers;
      for (let i = 1; i < s.stack.length; i++) {
        const b = s.stack[i];
        assert.ok(b.w >= RULES.minWidth - 1e-9 && b.w <= RULES.maxWidth + 1e-9);
        assert.ok(Math.abs(b.x) + b.w / 2 <= RULES.baseWidth / 2 + 1e-9);
      }
    }
    total += s.layers;
  }
  assert.ok(total > 0);
});

console.log('\n' + passed + ' 项通过');
