// 规则消融实验：同一套规则、同样的关卡种子，比较「懂知识点」和「不懂知识点」两种策略的通关率。
// 思路来自 Game-Anything 的 ga verify（移除关键规则后结果是否变化），这里用策略对照来验证知识点确实决定结果。
// 用法：node tools/ablation.mjs [每档局数]
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
require('../src/ga-kernel.js');
require('../src/rules.js');

const R = globalThis.GAME_RULES;
const K = globalThis.GAKernel(R);
const informed = await import('../src/informed-agent.mjs');

const N = Number(process.argv[2] || 100);
const MAX_STEPS = 600;

// 对照组：完全不懂形旁/声旁/会意规则的随机策略
function naiveAct({ legal }) {
  const real = legal.filter((a) => a.id !== 'wait');
  const a = real[Math.floor(Math.random() * real.length)];
  return a ? a.id : 'wait';
}

function play(agent, seed, difficulty) {
  K.api.reset({ seed, split: 'heldout', difficulty });
  if (agent.reset) agent.reset();
  let steps = 0;
  while (K.api.status() === 'playing' && steps < MAX_STEPS) {
    const obs = R.env.observe(K.S);
    const legal = K.api.legalActions();
    let id = agent.act({ observation: obs, legal });
    if (!K.api.step(id)) K.api.step('wait');
    steps++;
  }
  const v = R.env.verify(K.S) || { success: false, metrics: { served: 0, lanterns: 0, walkouts: 0 } };
  return { success: v.success, served: v.metrics.served, steps };
}

const rows = [];
for (let d = 0; d <= 3; d++) {
  for (const [name, agent] of [['懂规则', informed], ['随机（消融）', { act: naiveAct }]]) {
    let win = 0, served = 0, steps = 0;
    for (let i = 0; i < N; i++) {
      const r = play(agent, 400000 + i, d);
      if (r.success) win++;
      served += r.served;
      steps += r.steps;
    }
    rows.push({ 难度: d, 策略: name, 通关率: (win / N * 100).toFixed(0) + '%', 平均招牌: (served / N).toFixed(1), 平均步数: (steps / N).toFixed(0) });
  }
}
console.table(rows);
