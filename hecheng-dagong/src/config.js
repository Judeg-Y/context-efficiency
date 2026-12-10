// 职级、台词、称号等纯数据。全部为原创文案，美术由 Canvas 程序化绘制，无外部素材。

const SIZE = 4;

const LEVELS = [
  null,
  { lv: 1, tag: 'P1', name: '实习生', color: '#8EC9E8', dark: '#4E8FB0' },
  { lv: 2, tag: 'P2', name: '试用生', color: '#7FD8BE', dark: '#3E9C80' },
  { lv: 3, tag: 'P3', name: '专员', color: '#FFD166', dark: '#C9952A' },
  { lv: 4, tag: 'P4', name: '高级专员', color: '#FF9F6B', dark: '#C96A32' },
  { lv: 5, tag: 'P5', name: '主管', color: '#F78CA2', dark: '#B94A65' },
  { lv: 6, tag: 'P6', name: '经理', color: '#C39BD3', dark: '#85589A' },
  { lv: 7, tag: 'P7', name: '总监', color: '#7EA6F4', dark: '#3C62B8' },
  { lv: 8, tag: 'P8', name: '副总裁', color: '#5FD0D8', dark: '#25838C' },
  { lv: 9, tag: 'P9', name: '合伙人', color: '#F4B942', dark: '#A97308' },
  { lv: 10, tag: 'P10', name: '董事长', color: '#FF6B6B', dark: '#B32E2E' },
];

const RULES = {
  spawnLevel2Chance: 0.25,
  wildChance: 0.04,
  freezeEvery: 12,      // 每 N 步尝试新增一个「加班」格
  freezeMax: 2,         // 场上最多同时几个加班格
  fireEvery: 40,        // 每 N 步触发一次「裁员」
  fireMinLevel: 5,      // 最高职级达到该值才会被裁
  fireMaxLevel: 7,      // P8 以上不裁：高管动不了，也保证终局可通关
  fireMode: 'demote',   // demote 降一级 / reset 打回实习生 / remove 直接移除
  fishNeed: 40,         // 摸鱼值满多少换一张摸鱼券
  ticketMax: 2,
  winLevel: 10,
};

// 老板语录（原创）
const QUOTES = {
  start: ['好好干，公司不会亏待你的。', '年轻人要多锻炼。', '今天的目标很简单：把活干完。'],
  freeze: [
    '今晚通宵，辛苦一下。',
    '这个需求很简单，明天能上线吧？',
    '周末团建，自愿参加。',
    '大家自愿加班，不强制。',
    '这个会我们开一下午。',
    '下班前把周报交了。',
  ],
  fire: [
    '组织架构调整，理解一下。',
    '你被优化了。',
    '恭喜毕业。',
    '公司向社会输送人才。',
    '不是你不优秀，是公司战略收缩。',
  ],
  wild: ['明年上市，期权少不了你的。', '把这份工作当成自己的事业。', '年轻人不要太看重眼前的钱。'],
  rescue: ['准点下班！', '反卷成功。', '加班格被你干掉了。'],
  promote: ['升职了，恭喜。', '你的努力我看到了。', '继续保持。'],
  win: ['公司上市，全员发财！', '敲钟了！'],
  over: ['岗位已满，请另谋高就。', '工位不够了。'],
};

const TITLES = [
  { id: 'ceo', name: '天选打工人', desc: '一路合成到董事长', test: (s) => s.maxLevel >= 10 },
  { id: 'iron', name: '铁饭碗', desc: '一局都没被裁过', test: (s) => s.fired === 0 && s.steps >= 30 },
  { id: 'fish', name: '摸鱼宗师', desc: '用掉 3 张以上摸鱼券', test: (s) => s.ticketsUsed >= 3 },
  { id: 'anti', name: '反卷先锋', desc: '解救 3 个以上加班同事', test: (s) => s.rescued >= 3 },
  { id: 'combo', name: '连击机器', desc: '连击达到 5 次', test: (s) => s.maxCombo >= 5 },
  { id: 'long', name: '持久战大师', desc: '一局超过 200 步', test: (s) => s.steps >= 200 },
  { id: 'pie', name: '吃饼专家', desc: '吃掉 2 张以上画饼', test: (s) => s.pies >= 2 },
  { id: 'p9', name: '合伙人预备役', desc: '合成到合伙人', test: (s) => s.maxLevel >= 9 },
  { id: 'p7', name: '中层骨干', desc: '合成到总监', test: (s) => s.maxLevel >= 7 },
  { id: 'p5', name: '小主管', desc: '合成到主管', test: (s) => s.maxLevel >= 5 },
  { id: 'p3', name: '老实人', desc: '还在专员及以下', test: () => true },
];

function pickTitle(s) {
  for (const t of TITLES) if (t.test(s)) return t;
  return TITLES[TITLES.length - 1];
}

module.exports = { SIZE, LEVELS, RULES, QUOTES, TITLES, pickTitle };
