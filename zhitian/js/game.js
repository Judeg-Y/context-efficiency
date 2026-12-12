/* 纸田 · 游戏逻辑：生长、节气、天气、订单、仓库 */
(function () {
  'use strict';
  var ZT = window.ZT;
  var CFG = ZT.CONFIG;
  var U = ZT.util;
  var S = null;
  var G = (ZT.game = {});

  function sum(obj) {
    var t = 0;
    Object.keys(obj).forEach(function (k) {
      t += obj[k];
    });
    return t;
  }
  var quiet = false;
  function changed() {
    if (!quiet) ZT.bus.emit('change');
  }
  // 批量操作时只在最后通知一次界面
  G.batch = function (fn) {
    quiet = true;
    try {
      fn();
    } finally {
      quiet = false;
    }
    changed();
  };

  G.init = function () {
    S = ZT.state.load();
    var skipped = G.settle();
    if (!S.orders.length) newOrders();
    return skipped;
  };
  G.get = function () {
    return S;
  };
  G.replace = function (s) {
    S = s;
    G.settle();
    if (!S.orders.length) newOrders();
    changed();
  };

  // ---------- 节气与天气 ----------
  G.jieqi = function () {
    return ZT.JIEQI[S.jieqiIndex % ZT.JIEQI.length];
  };
  G.jieqiProgress = function (now) {
    return U.clamp((now - S.jieqiStartAt) / CFG.JIEQI_MS, 0, 1);
  };
  G.nextJieqiIn = function (now) {
    return (S.jieqiStartAt + CFG.JIEQI_MS - now) / 1000;
  };

  function rollWeather() {
    if (S.jieqiIndex === 0) return 'sun';
    var season = G.jieqi().season;
    var table = {};
    Object.keys(ZT.WEATHER).forEach(function (k) {
      table[k] = ZT.WEATHER[k].weights[season];
    });
    return U.weighted(table);
  }

  function applyWeather() {
    if (S.weather !== 'rain') return;
    S.plots.forEach(function (p) {
      if (!p.locked && p.crop && !p.wateredAt) {
        p.wateredAt = S.jieqiStartAt;
        p.ripeAt = p.wateredAt + ZT.CROP[p.crop].time * 1000;
      }
    });
  }

  // 结算在 [from, to) 内成熟的作物：雷雨天气里有概率变异
  function settleGold(from, to) {
    S.plots.forEach(function (p) {
      if (!p.crop || p.rolled || !p.ripeAt || p.ripeAt < from || p.ripeAt >= to) return;
      p.rolled = true;
      if (S.weather === 'thunder' && Math.random() < CFG.GOLD_CHANCE) p.gold = true;
    });
  }

  function advance(now) {
    var n = Math.floor((now - S.jieqiStartAt) / CFG.JIEQI_MS);
    if (n <= 0) return 0;
    if (n > 240) {
      // 离开太久：直接跳到当前节气，不再逐个模拟
      S.jieqiStartAt += n * CFG.JIEQI_MS;
      S.jieqiIndex = (S.jieqiIndex + n) % ZT.JIEQI.length;
      S.weather = rollWeather();
      applyWeather();
      newOrders();
      return n;
    }
    for (var i = 0; i < n; i++) {
      settleGold(S.jieqiStartAt, S.jieqiStartAt + CFG.JIEQI_MS);
      S.jieqiStartAt += CFG.JIEQI_MS;
      S.jieqiIndex = (S.jieqiIndex + 1) % ZT.JIEQI.length;
      S.weather = rollWeather();
      applyWeather();
      newOrders();
    }
    return n;
  }

  // 读档后或定时调用：推进节气并结算成熟作物，返回推进了几个节气
  G.settle = function () {
    var now = Date.now();
    var n = advance(now);
    settleGold(S.jieqiStartAt, now);
    return n;
  };

  G.tick = function () {
    var now = Date.now();
    var n = advance(now);
    settleGold(S.jieqiStartAt, now);
    return n;
  };

  // ---------- 订单 ----------
  G.heartLevel = function (id) {
    var n = S.hearts[id] || 0;
    var lv = 0;
    ZT.HEART_STEPS.forEach(function (s, i) {
      if (n >= s) lv = i;
    });
    return lv;
  };

  function eligibleCrops() {
    var planted = Object.keys(S.stats.planted).filter(function (k) {
      return S.stats.planted[k] > 0;
    });
    return planted.length ? planted : ['bokchoy', 'radish'];
  }

  function makeOrder(v) {
    var pool = eligibleCrops();
    var likes = v.likes.filter(function (id) {
      return pool.indexOf(id) >= 0;
    });
    var target = U.clamp(S.coins * 0.3, 60, 1500);
    var items = [];
    var n = Math.random() < 0.4 ? 2 : 1;
    for (var i = 0; i < n; i++) {
      var id = likes.length && Math.random() < 0.65 ? U.pick(likes) : U.pick(pool);
      if (items.some(function (it) { return it.crop === id; })) continue;
      var crop = ZT.CROP[id];
      var qty = U.clamp(Math.round((target / crop.price) * (0.6 + Math.random() * 0.8)), 1, 8);
      items.push({ crop: id, qty: qty });
    }
    var base = items.reduce(function (a, it) {
      return a + ZT.CROP[it.crop].price * it.qty;
    }, 0);
    var reward = Math.round(base * CFG.ORDER_BONUS * (1 + 0.03 * G.heartLevel(v.id)));
    return {
      id: now() + '-' + Math.random().toString(36).slice(2, 7),
      villager: v.id,
      items: items,
      reward: reward,
      done: false
    };
  }

  function now() {
    return Date.now();
  }

  function newOrders() {
    var vs = ZT.VILLAGERS.slice()
      .sort(function () {
        return Math.random() - 0.5;
      })
      .slice(0, CFG.ORDER_COUNT);
    S.orders = vs.map(makeOrder);
  }

  G.refreshOrders = function () {
    newOrders();
    changed();
  };

  G.canDeliver = function (o) {
    return o.items.every(function (it) {
      return (S.inv[it.crop] || 0) + (S.inv[it.crop + ':gold'] || 0) >= it.qty;
    });
  };

  G.deliver = function (k) {
    var o = S.orders[k];
    if (!o || o.done || !G.canDeliver(o)) return false;
    o.items.forEach(function (it) {
      var need = it.qty;
      var a = Math.min(need, S.inv[it.crop] || 0);
      S.inv[it.crop] = (S.inv[it.crop] || 0) - a;
      need -= a;
      var gk = it.crop + ':gold';
      var b = Math.min(need, S.inv[gk] || 0);
      S.inv[gk] = (S.inv[gk] || 0) - b;
      if (!S.inv[it.crop]) delete S.inv[it.crop];
      if (!S.inv[gk]) delete S.inv[gk];
    });
    S.coins += o.reward;
    S.stats.earned += o.reward;
    S.stats.deliveries++;
    S.hearts[o.villager] = (S.hearts[o.villager] || 0) + 1;
    o.done = true;
    changed();
    return true;
  };

  // ---------- 价格与仓库 ----------
  G.priceOf = function (key) {
    var parts = key.split(':');
    var crop = ZT.CROP[parts[0]];
    var k = 1;
    if (G.jieqi().crop === crop.id) k *= CFG.SEASON_BONUS;
    var bonus = ZT.WEATHER[S.weather].bonus;
    if (bonus && bonus[crop.group]) k *= bonus[crop.group];
    if (parts[1] === 'gold') k *= CFG.GOLD_BONUS;
    return Math.round(crop.price * k);
  };

  G.sell = function (key) {
    var n = S.inv[key] || 0;
    if (!n) return 0;
    var gain = n * G.priceOf(key);
    delete S.inv[key];
    S.coins += gain;
    S.stats.earned += gain;
    changed();
    return gain;
  };

  G.sellAll = function () {
    var gain = 0;
    Object.keys(S.inv).forEach(function (k) {
      gain += S.inv[k] * G.priceOf(k);
      delete S.inv[k];
    });
    S.coins += gain;
    S.stats.earned += gain;
    if (gain) changed();
    return gain;
  };

  // ---------- 田地 ----------
  G.reclaimCost = function () {
    var raw = CFG.RECLAIM_BASE * Math.pow(CFG.RECLAIM_GROWTH, S.reclaimed);
    return Math.round(raw / 5) * 5;
  };

  // 某块田当前的状态
  G.status = function (i, t) {
    var p = S.plots[i];
    if (p.locked) return { kind: 'locked', cost: G.reclaimCost() };
    if (!p.crop) return { kind: 'empty' };
    var crop = ZT.CROP[p.crop];
    if (!p.wateredAt) return { kind: 'dry', crop: crop };
    if (t >= p.ripeAt) return { kind: 'ripe', crop: crop, gold: p.gold };
    var remain = (p.ripeAt - t) / 1000;
    var progress = 1 - (p.ripeAt - t) / (crop.time * 1000);
    return { kind: 'growing', crop: crop, remain: remain, progress: progress, gold: p.gold };
  };

  G.stageOf = function (st) {
    if (st.kind === 'ripe') return 2;
    if (st.kind === 'growing') return st.progress < 0.34 ? 0 : 1;
    return 0;
  };

  G.plant = function (i, cropId, t) {
    var p = S.plots[i];
    var crop = ZT.CROP[cropId];
    if (p.locked || p.crop || !crop) return false;
    if (S.coins < crop.seed) return false;
    S.coins -= crop.seed;
    p.crop = cropId;
    p.plantedAt = t;
    p.wateredAt = 0;
    p.ripeAt = 0;
    p.gold = false;
    p.rolled = false;
    S.stats.planted[cropId] = (S.stats.planted[cropId] || 0) + 1;
    changed();
    return true;
  };

  G.water = function (i, t) {
    var p = S.plots[i];
    if (p.locked || !p.crop || p.wateredAt) return false;
    p.wateredAt = t;
    p.ripeAt = t + ZT.CROP[p.crop].time * 1000;
    changed();
    return true;
  };

  G.harvest = function (i) {
    var p = S.plots[i];
    if (p.locked || !p.crop || !p.wateredAt || Date.now() < p.ripeAt) return null;
    var key = p.crop + (p.gold ? ':gold' : '');
    S.inv[key] = (S.inv[key] || 0) + 1;
    S.stats.harvested[p.crop] = (S.stats.harvested[p.crop] || 0) + 1;
    var crop = ZT.CROP[p.crop];
    p.crop = null;
    p.wateredAt = 0;
    p.ripeAt = 0;
    p.gold = false;
    p.rolled = false;
    changed();
    return { crop: crop, gold: key.indexOf(':gold') > 0 };
  };

  G.clear = function (i) {
    var p = S.plots[i];
    if (p.locked || !p.crop) return false;
    p.crop = null;
    p.wateredAt = 0;
    p.ripeAt = 0;
    p.gold = false;
    p.rolled = false;
    changed();
    return true;
  };

  G.reclaim = function (i) {
    var p = S.plots[i];
    var cost = G.reclaimCost();
    if (!p.locked || S.coins < cost) return false;
    S.coins -= cost;
    S.reclaimed++;
    p.locked = false;
    p.obstacle = null;
    changed();
    return true;
  };

  G.counts = function (t) {
    var c = { dry: 0, ripe: 0 };
    S.plots.forEach(function (p, i) {
      var k = G.status(i, t).kind;
      if (k === 'dry') c.dry++;
      if (k === 'ripe') c.ripe++;
    });
    return c;
  };

  // ---------- 新手引导 ----------
  G.hint = function (t) {
    var st = S.stats;
    if (!sum(st.planted)) return '在下方选一包种子，然后点一块空田播种';
    if (!sum(st.harvested)) {
      if (G.counts(t).dry) return '点一下刚种下的田，给它浇水';
      return '作物长成后会立起来轻轻晃动，点它收获';
    }
    if (!st.deliveries) return '订单板上有村民下单，凑齐后点「交付」，比直接卖更值钱';
    if (!S.reclaimed) return '攒够金币后点带杂草或石头的荒地，把它开垦出来';
    return null;
  };

  G.save = function () {
    return ZT.state.save(S);
  };
})();
