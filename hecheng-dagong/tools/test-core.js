// 核心逻辑单测：node tools/test-core.js
const assert = require('assert');
const core = require('../src/core');
const { RULES } = require('../src/config');

let passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('  ok  ' + name); }
  catch (e) { console.log('FAIL  ' + name + '\n      ' + e.message); process.exitCode = 1; }
}

function blank() {
  const s = core.createState(1);
  s.grid = Array.from({ length: 4 }, () => new Array(4).fill(null));
  s.nextId = 100;
  return s;
}
function put(s, r, c, level, kind, frozen) {
  const t = { id: s.nextId++, level, kind: kind || 'worker', frozen: !!frozen };
  s.grid[r][c] = t;
  return t;
}
function rows(s) {
  return s.grid.map((row) => row.map((t) => (t ? (t.kind === 'wild' ? 'W' : t.level) + (t.frozen ? 'f' : '') : '.')).join(' '));
}

test('开局生成两个不同格子且 id 唯一', () => {
  const s = core.createState(42);
  const tiles = core.listTiles(s);
  assert.strictEqual(tiles.length, 2);
  assert.strictEqual(new Set(tiles.map((x) => x.t.id)).size, 2);
  assert.ok(s.maxLevel >= 1 && s.maxLevel <= 2);
});

test('同种子完全可复现（每日挑战前提）', () => {
  const a = core.createState(20261210);
  const b = core.createState(20261210);
  const seq = [0, 1, 2, 3, 1, 1, 0, 2, 3, 0, 1, 2];
  for (const d of seq) {
    const ra = core.move(a, d), rb = core.move(b, d);
    assert.strictEqual(ra.moved, rb.moved);
    assert.deepStrictEqual(rows(a), rows(b));
    assert.strictEqual(a.score, b.score);
  }
});

test('向左滑动：合并 + 顺序正确', () => {
  const s = blank();
  put(s, 0, 0, 1); put(s, 0, 3, 1); put(s, 2, 1, 2); put(s, 2, 2, 2);
  const r = core.move(s, 3);
  assert.ok(r.moved);
  assert.strictEqual(s.grid[0][0].level, 2);
  assert.strictEqual(s.grid[2][0].level, 3);
  assert.strictEqual(r.merges.length, 2);
});

test('向右滑动：合并发生在右侧', () => {
  const s = blank();
  put(s, 1, 0, 1); put(s, 1, 1, 1);
  core.move(s, 1);
  assert.strictEqual(s.grid[1][3].level, 2);
  assert.strictEqual(s.grid[1][2], null);
});

test('向上/向下滑动方向正确', () => {
  const s = blank();
  put(s, 3, 2, 1); put(s, 2, 2, 1);
  core.move(s, 0);
  assert.strictEqual(s.grid[0][2].level, 2);
  const s2 = blank();
  put(s2, 0, 0, 1); put(s2, 1, 0, 1);
  core.move(s2, 2);
  assert.strictEqual(s2.grid[3][0].level, 2);
});

test('一次滑动同一格不会被二次合并', () => {
  const s = blank();
  put(s, 0, 0, 1); put(s, 0, 1, 1); put(s, 0, 2, 1); put(s, 0, 3, 1);
  core.move(s, 3);
  assert.strictEqual(s.grid[0][0].level, 2);
  assert.strictEqual(s.grid[0][1].level, 2);
});

test('加班格不移动', () => {
  const s = blank();
  put(s, 1, 2, 3, 'worker', true);
  put(s, 3, 2, 1);
  core.move(s, 0);
  assert.ok(s.grid[1][2].frozen, '加班格应保持在原位');
  assert.strictEqual(s.grid[1][2].level, 3);
});

test('同级推到加班格上可解救并升级', () => {
  const s = blank();
  put(s, 1, 1, 3, 'worker', true);
  put(s, 3, 1, 3);
  const r = core.move(s, 0);
  assert.ok(r.merges.some((m) => m.rescued));
  assert.strictEqual(s.grid[1][1].level, 4);
  assert.strictEqual(s.grid[1][1].frozen, false);
  assert.strictEqual(s.rescued, 1);
});

test('加班格后面的格子不会越过它', () => {
  const s = blank();
  put(s, 1, 1, 3, 'worker', true);
  put(s, 3, 1, 5);
  core.move(s, 0);
  assert.strictEqual(s.grid[2][1].level, 5, '应停在加班格下方');
  assert.strictEqual(s.grid[1][1].level, 3);
});

test('画饼万能卡可与任意职级合成', () => {
  const s = blank();
  put(s, 0, 0, 4); put(s, 0, 3, 0, 'wild');
  const r = core.move(s, 3);
  assert.strictEqual(r.merges.length, 1);
  assert.strictEqual(s.grid[0][0].level, 5);
  assert.strictEqual(s.grid[0][0].kind, 'worker');
  assert.strictEqual(s.pies, 1);
});

test('董事长不再继续合并', () => {
  const s = blank();
  put(s, 0, 0, 10); put(s, 0, 1, 10);
  const r = core.move(s, 3);
  assert.strictEqual(r.merges.length, 0);
  assert.strictEqual(core.canMerge({ level: 10, kind: 'worker' }, { level: 10, kind: 'worker' }), false);
});

test('摸鱼值攒满换成摸鱼券，且不超过上限', () => {
  const s = blank();
  s.tickets = 0;
  s.fish = RULES.fishNeed - 1;
  put(s, 0, 0, 2); put(s, 0, 1, 2);
  const r = core.move(s, 3);
  assert.ok(r.events.some((e) => e.type === 'ticket'));
  assert.strictEqual(s.tickets, 1);
  assert.ok(s.fish < RULES.fishNeed);

  const s2 = blank();
  s2.tickets = RULES.ticketMax;
  s2.fish = RULES.fishNeed - 1;
  put(s2, 0, 0, 2); put(s2, 0, 1, 2);
  core.move(s2, 3);
  assert.strictEqual(s2.tickets, RULES.ticketMax, '不应超过上限');
  assert.ok(s2.fish < RULES.fishNeed, '满券时摸鱼值应封顶');
});

test('摸鱼券可消除任意格（含加班格）且不耗步数', () => {
  const s = blank();
  put(s, 2, 2, 6, 'worker', true);
  s.tickets = 1;
  const steps = s.steps;
  assert.strictEqual(core.useTicket(s, 2, 2), true);
  assert.strictEqual(s.grid[2][2], null);
  assert.strictEqual(s.tickets, 0);
  assert.strictEqual(s.ticketsUsed, 1);
  assert.strictEqual(s.steps, steps);
  assert.strictEqual(core.useTicket(s, 0, 0), false, '空格不能用');
});

test('满盘且无可合成时判负；持有摸鱼券时不判负', () => {
  const s = blank();
  let lv = 1;
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) put(s, r, c, lv++);
  assert.strictEqual(core.isOver(s), true);
  s.tickets = 1;
  assert.strictEqual(core.isOver(s), false);
});

test('相邻同级但两格都被加班冻住时不能合成', () => {
  const s = blank();
  const layout = [
    [5, 5, 6, 7],
    [6, 7, 5, 6],
    [7, 5, 6, 7],
    [5, 6, 7, 5],
  ];
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) put(s, r, c, layout[r][c]);
  s.grid[0][0].frozen = true; s.grid[0][1].frozen = true;
  assert.strictEqual(core.canMove(s), false);
  assert.strictEqual(core.isOver(s), true);
});

test('只剩加班格且无空格时判负（不会卡死）', () => {
  const s = blank();
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) put(s, r, c, 5 + ((r + c) % 2));
  for (const x of core.listTiles(s)) x.t.frozen = true;
  assert.strictEqual(core.canMove(s), false);
  const r = core.move(s, 0);
  assert.strictEqual(r.moved, false);
  assert.ok(s.over, '应直接判负而不是让玩家干瞪眼');
});

test('被加班格四面围死时也判负', () => {
  const s = blank();
  put(s, 1, 1, 2);
  put(s, 0, 1, 3, 'worker', true);
  put(s, 2, 1, 4, 'worker', true);
  put(s, 1, 0, 5, 'worker', true);
  put(s, 1, 2, 6, 'worker', true);
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) {
    if (r === 1 && c === 1) continue;
    if (s.grid[r][c]) continue;
    put(s, r, c, 7 + ((r * 2 + c) % 2), 'worker', true);
  }
  assert.strictEqual(core.canMove(s), false);
  assert.strictEqual(core.isOver(s), true);
});

test('裁员：到点把最高职级降一级', () => {
  const s = blank();
  s.steps = RULES.fireEvery - 1; s.maxLevel = 6;
  put(s, 0, 0, 6); put(s, 3, 3, 1);
  const r = core.move(s, 0);
  assert.ok(r.events.some((e) => e.type === 'fire'));
  assert.strictEqual(s.fired, 1);
  assert.strictEqual(core.highestLevel(s), 5, '应降一级而不是打回实习生');
});

test('裁员只发生在 P5-P7，高管不裁', () => {
  const s = blank();
  s.steps = RULES.fireEvery - 1; s.maxLevel = 9;
  put(s, 0, 0, 9); put(s, 3, 3, 1);
  const r = core.move(s, 0);
  assert.ok(!r.events.some((e) => e.type === 'fire'));
  assert.strictEqual(core.highestLevel(s), 9);

  const s2 = blank();
  s2.steps = RULES.fireEvery - 1; s2.maxLevel = 3;
  put(s2, 0, 0, 3); put(s2, 3, 3, 1);
  const r2 = core.move(s2, 0);
  assert.ok(!r2.events.some((e) => e.type === 'fire'), '职级太低不值得裁');
});

test('加班格按节奏出现且不超过上限', () => {
  const s = core.createState(7);
  for (let i = 0; i < 400 && !s.over; i++) {
    core.move(s, Math.floor(s.rng() * 4));
    assert.ok(core.countKind(s, (t) => t.frozen) <= RULES.freezeMax);
  }
});

test('20000 步随机对局：id 唯一、等级合法、分数单调、不抛异常', () => {
  for (let seed = 1; seed <= 40; seed++) {
    const s = core.createState(seed * 7919);
    let lastScore = 0;
    for (let i = 0; i < 500; i++) {
      if (s.over) break;
      const r = core.move(s, Math.floor(s.rng() * 4));
      if (!r.moved) continue;
      const tiles = core.listTiles(s);
      assert.strictEqual(new Set(tiles.map((x) => x.t.id)).size, tiles.length, 'id 重复');
      for (const x of tiles) {
        assert.ok(x.t.kind === 'wild' || (x.t.level >= 1 && x.t.level <= RULES.winLevel), '等级越界 ' + x.t.level);
      }
      assert.ok(s.score >= lastScore, '分数回退');
      lastScore = s.score;
      assert.ok(s.tickets >= 0 && s.tickets <= RULES.ticketMax);
      assert.ok(s.fish >= 0 && s.fish < RULES.fishNeed);
      if (s.tickets > 0 && s.steps % 3 === 0) {
        const cells = core.listTiles(s);
        core.useTicket(s, cells[0].r, cells[0].c);
      }
    }
  }
});

test('任意对局最终都会结束（不会死循环）', () => {
  let finished = 0;
  for (let seed = 1; seed <= 30; seed++) {
    const s = core.createState(seed * 104729);
    for (let i = 0; i < 20000 && !s.over; i++) {
      let moved = false;
      const start = Math.floor(s.rng() * 4);
      for (let k = 0; k < 4 && !moved; k++) {
        if (core.move(s, (start + k) % 4).moved) moved = true;
      }
      if (moved) continue;
      // 四个方向都走不动：要么已经判负，要么必须靠摸鱼券自救
      if (!s.over) {
        assert.ok(s.tickets > 0, '无路可走却没有摸鱼券，逻辑漏判');
        const cells = core.listTiles(s);
        assert.ok(core.useTicket(s, cells[0].r, cells[0].c), '摸鱼券应可用于任意已有格子');
      }
    }
    if (s.over) finished++;
  }
  assert.ok(finished >= 25, '结束局数过少：' + finished);
});

console.log('\n通过 ' + passed + ' 项');
