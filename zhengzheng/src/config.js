'use strict';

// 文案与称号。改字只改这里。

const TEXT = {
  name: '蒸蒸日上',
  slogan: '每天一锅 · 60 秒',
  start: '点击任意处开火',
  unitLayer: '层',
  unitSecond: '秒',
  settle: '关火结算',
  overTitle: '时间到 · 关火',
  again: '再来一笼',
  share: '分享战绩',
  best: '今日最佳',
  newBest: '新纪录',
  statCombo: '最高连击',
  statPerfect: '完美',
  statMiss: '没叠上',
  perfect: '完美',
  widen: '加宽',
  miss: '没叠上',
  resume: '准备继续',
  combo: function (n) { return '连击 ×' + n; },
  todayPots: function (n) { return '今日第 ' + n + ' 锅'; },
  shareText: function (layers, title) {
    return '我在《蒸蒸日上》蒸了 ' + layers + ' 层，称号「' + title + '」。今天这一锅，你来试试？';
  },
  shareFail: '浏览器预览不支持分享',
};

// 平台自审标准要求开局画面全文登载《健康游戏忠告》，一字不能改
const NOTICE = {
  title: '健康游戏忠告',
  body: '抵制不良游戏，拒绝盗版游戏。注意自我保护，谨防受骗上当。适度游戏益脑，沉迷游戏伤身。合理安排时间，享受健康生活。',
};

// 上架前把开发者后台给的编号填进来，首页会自动显示；留空则不显示这一行。
const LICENSE = {
  approvalNo: '',   // 批准文号
  isbn: '',         // 网络游戏出版号
  copyrightNo: '',  // 著作权登记号（软著）
};

function licenseLine() {
  const parts = [];
  if (LICENSE.approvalNo) parts.push('批准文号：' + LICENSE.approvalNo);
  if (LICENSE.isbn) parts.push('网络游戏出版号：' + LICENSE.isbn);
  if (LICENSE.copyrightNo) parts.push('著作权登记号：' + LICENSE.copyrightNo);
  return parts.join('  ');
}

// 称号按层数给：[下限, 称号]
// 档位来自 tools/ablation.mjs 的分布：乱点约 12 层，手抖 σ=0.1 约 41 层，σ=0.06 约 73 层，
// σ=0.03 约 116 层。真人的手感还没实测过，觉得太松或太紧就改这五个数。
const TITLES = [
  [0, '厨房新手'],
  [15, '早点摊主'],
  [30, '包子铺老板'],
  [50, '蒸笼大师'],
  [70, '蒸蒸日上'],
];

function titleFor(layers) {
  let name = TITLES[0][1];
  for (let i = 0; i < TITLES.length; i++) {
    if (layers >= TITLES[i][0]) name = TITLES[i][1];
  }
  return name;
}

function pad2(n) {
  return n < 10 ? '0' + n : String(n);
}

// 每日种子：同一天同一锅
function dateKey(d) {
  return String(d.getFullYear()) + pad2(d.getMonth() + 1) + pad2(d.getDate());
}

function formatDate(key) {
  return Number(key.slice(4, 6)) + '月' + Number(key.slice(6, 8)) + '日';
}

module.exports = { TEXT, NOTICE, LICENSE, licenseLine, TITLES, titleFor, dateKey, formatDate };
