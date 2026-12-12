/* 纸田 · 存档 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});
  var CFG = ZT.CONFIG;

  function newPlot(i) {
    var obstacles = ['weed', 'branch', 'stone', 'weed'];
    return {
      locked: true,
      obstacle: obstacles[i % obstacles.length],
      crop: null,
      plantedAt: 0,
      wateredAt: 0,
      ripeAt: 0,
      gold: false,
      rolled: false
    };
  }

  function newState(now) {
    var plots = [];
    for (var i = 0; i < CFG.COLS * CFG.ROWS; i++) {
      var p = newPlot(i);
      // 开局中间 4×2 已翻土
      var r = Math.floor(i / CFG.COLS);
      var c = i % CFG.COLS;
      if ((r === 1 || r === 2) && c >= 1 && c <= 4) {
        p.locked = false;
        p.obstacle = null;
      }
      plots.push(p);
    }
    return {
      v: 1,
      coins: CFG.START_COINS,
      createdAt: now,
      lastSeen: now,
      jieqiIndex: 0,
      jieqiStartAt: now,
      weather: 'sun',
      plots: plots,
      reclaimed: 0,
      inv: {},
      orders: [],
      hearts: {},
      selectedSeed: 'bokchoy',
      stats: { planted: {}, harvested: {}, earned: 0, deliveries: 0 },
      settings: { sfx: true, music: true, introSeen: false }
    };
  }

  function valid(s) {
    return (
      s &&
      s.v === 1 &&
      typeof s.coins === 'number' &&
      Array.isArray(s.plots) &&
      s.plots.length === CFG.COLS * CFG.ROWS &&
      typeof s.jieqiStartAt === 'number' &&
      typeof s.jieqiIndex === 'number' &&
      s.inv &&
      s.stats
    );
  }

  function load() {
    var now = Date.now();
    var raw = null;
    try {
      raw = localStorage.getItem(CFG.SAVE_KEY);
    } catch (e) {
      raw = null;
    }
    if (raw) {
      try {
        var s = JSON.parse(raw);
        if (valid(s)) {
          s.settings = s.settings || { sfx: true, music: true, introSeen: true };
          s.hearts = s.hearts || {};
          s.orders = s.orders || [];
          s.reclaimed = s.reclaimed || 0;
          return s;
        }
      } catch (e) {
        // 存档损坏时留一份备份，避免直接丢档
        try {
          localStorage.setItem(CFG.SAVE_KEY + '.broken', raw);
        } catch (e2) {}
      }
    }
    return newState(now);
  }

  function save(s) {
    s.lastSeen = Date.now();
    try {
      localStorage.setItem(CFG.SAVE_KEY, JSON.stringify(s));
      return true;
    } catch (e) {
      return false;
    }
  }

  function exportCode(s) {
    var json = JSON.stringify(s);
    return btoa(unescape(encodeURIComponent(json)));
  }

  function importCode(code) {
    var s = JSON.parse(decodeURIComponent(escape(atob(code.trim()))));
    if (!valid(s)) throw new Error('存档码无效');
    s.settings = s.settings || { sfx: true, music: true, introSeen: true };
    s.hearts = s.hearts || {};
    s.orders = s.orders || [];
    s.reclaimed = s.reclaimed || 0;
    return s;
  }

  ZT.state = { newState: newState, load: load, save: save, exportCode: exportCode, importCode: importCode };
})();
