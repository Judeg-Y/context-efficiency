/* 纸田 · 配置数据：作物、节气、天气、村民 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});

  ZT.CONFIG = {
    SAVE_KEY: 'zhitian.save.v1',
    COLS: 6,
    ROWS: 4,
    START_COINS: 120,
    JIEQI_MS: 6 * 3600 * 1000, // 一个节气 = 现实 6 小时
    RECLAIM_BASE: 40,
    RECLAIM_GROWTH: 1.36,
    ORDER_BONUS: 1.4,
    SEASON_BONUS: 1.3, // 当令作物售价加成
    GOLD_BONUS: 3, // 变异作物售价倍数
    GOLD_CHANCE: 0.3,
    ORDER_COUNT: 3
  };

  // time: 生长秒数；seed: 种子价；price: 基础售价
  ZT.CROPS = [
    { id: 'bokchoy', name: '小白菜', time: 120, seed: 2, price: 5, group: 'leaf' },
    { id: 'radish', name: '萝卜', time: 900, seed: 6, price: 15, group: 'root' },
    { id: 'strawberry', name: '草莓', time: 1800, seed: 30, price: 60, group: 'fruit' },
    { id: 'wheat', name: '小麦', time: 2700, seed: 15, price: 45, group: 'grain' },
    { id: 'tomato', name: '番茄', time: 3600, seed: 25, price: 70, group: 'fruit' },
    { id: 'pumpkin', name: '南瓜', time: 7200, seed: 50, price: 150, group: 'fruit' },
    { id: 'rice', name: '水稻', time: 10800, seed: 70, price: 215, group: 'grain' },
    { id: 'tea', name: '茶芽', time: 21600, seed: 140, price: 450, group: 'tea' }
  ];
  ZT.CROP = {};
  ZT.CROPS.forEach(function (c) {
    ZT.CROP[c.id] = c;
  });

  // 四季色板：每季限定几色，像套色印刷
  ZT.SEASONS = {
    spring: {
      name: '春',
      paper: '#F6EFE2', ink: '#3B3A36', sky: '#D9ECEC', far: '#BFDACA', mid: '#B5D08A',
      ground: '#DCE3B8', grass: '#A8C66C', leaf: '#A8C66C', accent: '#F2B8C6', earth: '#B98B5E', shade: '#7FB3C8'
    },
    summer: {
      name: '夏',
      paper: '#F3EAD3', ink: '#2F3A32', sky: '#C5E3DA', far: '#8FBF9A', mid: '#6FA35C',
      ground: '#BFD48F', grass: '#7FB05A', leaf: '#4F8A4B', accent: '#E88FA0', earth: '#B07D4F', shade: '#6C5BA7'
    },
    autumn: {
      name: '秋',
      paper: '#F4E7CF', ink: '#3A2E28', sky: '#F1D9B0', far: '#E0B98A', mid: '#D9943B',
      ground: '#E8CF9A', grass: '#C9B46A', leaf: '#D9943B', accent: '#C8553D', earth: '#A9743F', shade: '#5B7C99'
    },
    winter: {
      name: '冬',
      paper: '#EEF0F2', ink: '#2B2F36', sky: '#DCE4EC', far: '#C3CFD9', mid: '#A9B9C6',
      ground: '#E3E7EA', grass: '#C9D3DB', leaf: '#8FA7BF', accent: '#C94F5D', earth: '#9A8F86', shade: '#FFFFFF', snow: true
    }
  };

  // 二十四节气：crop 为当令作物（售价 +30%）
  ZT.JIEQI = [
    { name: '立春', season: 'spring', crop: 'bokchoy' },
    { name: '雨水', season: 'spring', crop: 'bokchoy' },
    { name: '惊蛰', season: 'spring', crop: 'bokchoy' },
    { name: '春分', season: 'spring', crop: 'radish' },
    { name: '清明', season: 'spring', crop: 'radish' },
    { name: '谷雨', season: 'spring', crop: 'radish' },
    { name: '立夏', season: 'summer', crop: 'strawberry' },
    { name: '小满', season: 'summer', crop: 'strawberry' },
    { name: '芒种', season: 'summer', crop: 'strawberry' },
    { name: '夏至', season: 'summer', crop: 'tomato' },
    { name: '小暑', season: 'summer', crop: 'tomato' },
    { name: '大暑', season: 'summer', crop: 'tomato' },
    { name: '立秋', season: 'autumn', crop: 'wheat' },
    { name: '处暑', season: 'autumn', crop: 'wheat' },
    { name: '白露', season: 'autumn', crop: 'wheat' },
    { name: '秋分', season: 'autumn', crop: 'pumpkin' },
    { name: '寒露', season: 'autumn', crop: 'pumpkin' },
    { name: '霜降', season: 'autumn', crop: 'pumpkin' },
    { name: '立冬', season: 'winter', crop: 'rice' },
    { name: '小雪', season: 'winter', crop: 'rice' },
    { name: '大雪', season: 'winter', crop: 'rice' },
    { name: '冬至', season: 'winter', crop: 'tea' },
    { name: '小寒', season: 'winter', crop: 'tea' },
    { name: '大寒', season: 'winter', crop: 'tea' }
  ];

  // 天气：weights 为各季节出现权重；bonus 为对特定作物组的售价加成
  ZT.WEATHER = {
    sun: { name: '晴', desc: '风调雨顺', weights: { spring: 40, summer: 40, autumn: 45, winter: 35 } },
    rain: { name: '雨', desc: '雨水自动浇灌所有田地', weights: { spring: 35, summer: 20, autumn: 15, winter: 0 } },
    thunder: { name: '雷雨', desc: '雷雨里成熟的作物有三成机会变异', weights: { spring: 10, summer: 35, autumn: 5, winter: 0 } },
    fog: { name: '雾', desc: '茶芽售价 +50%', weights: { spring: 15, summer: 5, autumn: 20, winter: 15 }, bonus: { tea: 1.5 } },
    frost: { name: '霜', desc: '叶菜与根茎售价 +30%', weights: { spring: 0, summer: 0, autumn: 15, winter: 50 }, bonus: { leaf: 1.3, root: 1.3 } }
  };

  ZT.VILLAGERS = [
    { id: 'zhou', name: '货郎·老周', likes: ['radish', 'pumpkin', 'wheat'] },
    { id: 'yun', name: '绣娘·阿芸', likes: ['strawberry', 'tea'] },
    { id: 'chuan', name: '木匠·大川', likes: ['rice', 'wheat'] },
    { id: 'qin', name: '茶婆·秦奶奶', likes: ['tea', 'bokchoy', 'tomato'] }
  ];

  ZT.HEART_TITLES = ['一面之缘', '点头之交', '熟客', '老友', '知己'];
  ZT.HEART_STEPS = [0, 3, 8, 15, 25];
})();
