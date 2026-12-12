/* 纸田 · 界面与交互 */
(function () {
  'use strict';
  var ZT = window.ZT;
  var U = ZT.util;
  var A = ZT.art;
  var G = ZT.game;
  var UI = (ZT.ui = {});
  var NS = 'http://www.w3.org/2000/svg';
  var $ = function (id) {
    return document.getElementById(id);
  };
  var el = {};
  var lastStage = [];
  var lastCoins = null;
  var paint = null; // 拖拽连片时锁定的动作
  var shovel = false;
  var toastTimer = null;
  var resetArmed = false;

  function S() {
    return G.get();
  }
  function villager(id) {
    for (var i = 0; i < ZT.VILLAGERS.length; i++) if (ZT.VILLAGERS[i].id === id) return ZT.VILLAGERS[i];
    return ZT.VILLAGERS[0];
  }
  function sfx(name) {
    ZT.audio.sfx(name);
  }

  // ---------- 纸张颗粒：运行时画一张小纹理铺满全屏 ----------
  function makeGrain() {
    var size = 220;
    var cv = document.createElement('canvas');
    cv.width = size;
    cv.height = size;
    var g = cv.getContext('2d');
    var r = U.rng(2024);
    var i;
    for (i = 0; i < 2600; i++) {
      g.fillStyle = 'rgba(70,50,30,' + (0.02 + r() * 0.05).toFixed(3) + ')';
      g.fillRect(r() * size, r() * size, 1 + r() * 1.4, 1 + r() * 1.4);
    }
    for (i = 0; i < 90; i++) {
      var x = r() * size;
      var y = r() * size;
      var a = r() * Math.PI;
      var len = 4 + r() * 10;
      g.strokeStyle = 'rgba(70,50,30,' + (0.03 + r() * 0.05).toFixed(3) + ')';
      g.lineWidth = 0.7;
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len);
      g.stroke();
    }
    el.grain.style.backgroundImage = 'url(' + cv.toDataURL('image/png') + ')';
  }

  // ---------- 场景 ----------
  function applySeason() {
    var jq = G.jieqi();
    var p = ZT.SEASONS[jq.season];
    var root = document.documentElement.style;
    ['paper', 'ink', 'leaf', 'accent', 'earth', 'shade', 'sky'].forEach(function (k) {
      root.setProperty('--' + k, p[k]);
    });
    el.svgBg.innerHTML = A.scenery(jq.season, S().weather);
  }

  function tileGroup(i, p, kind, obstacle) {
    return (
      '<g class="tile ' + kind + '" data-i="' + i + '" transform="translate(' + p[0] + ' ' + p[1] + ')">' +
      '<g class="ly">' + A.tile(kind, obstacle, i) + '</g></g>'
    );
  }

  function cropGroup(i, p, st, stage, popped) {
    var size = A.cropSize(st.crop.id, stage);
    var cls = 'crop ' + st.kind + (st.gold ? ' gold' : '') + (popped ? ' pop' : '');
    var tag = '';
    if (st.kind === 'growing') {
      tag =
        '<g class="tag" transform="translate(0 ' + (-size.h - 15) + ')"><rect x="-23" y="-10" width="46" height="20" rx="10"/>' +
        '<text y="4.5" data-tag="' + i + '">' + U.fmtClock(st.remain) + '</text></g>';
    } else if (st.kind === 'dry') {
      tag = '<g class="tag dry" transform="translate(0 -46)"><rect x="-23" y="-10" width="46" height="20" rx="10"/><text y="4.5">缺水</text></g>';
    }
    return (
      '<g class="' + cls + '" data-i="' + i + '" transform="translate(' + p[0] + ' ' + p[1] + ')">' +
      '<g class="bob"><g class="art">' + A.crop(st.crop.id, stage, st.gold) + '</g></g>' + tag + '</g>'
    );
  }

  function renderField() {
    var now = Date.now();
    var s = S();
    var tiles = '';
    var crops = [];
    for (var i = 0; i < s.plots.length; i++) {
      var st = G.status(i, now);
      var p = A.pos(i);
      var plot = s.plots[i];
      var kind = st.kind === 'locked' ? 'locked' : plot.crop && plot.wateredAt ? 'wet' : 'dry';
      tiles += tileGroup(i, p, kind, plot.obstacle);
      if (st.crop) {
        var stage = G.stageOf(st);
        var popped = lastStage[i] !== undefined && lastStage[i] !== stage;
        lastStage[i] = stage;
        var r = Math.floor(i / ZT.CONFIG.COLS);
        var c = i % ZT.CONFIG.COLS;
        crops.push({ depth: r + c, r: r, html: cropGroup(i, p, st, stage, popped) });
      } else {
        lastStage[i] = undefined;
      }
    }
    crops.sort(function (a, b) {
      return a.depth - b.depth || a.r - b.r;
    });
    el.svgField.innerHTML =
      '<g id="tiles">' + tiles + '</g><g id="crops">' + crops.map(function (x) { return x.html; }).join('') + '</g>';
  }

  function stageChanged() {
    var now = Date.now();
    for (var i = 0; i < S().plots.length; i++) {
      var st = G.status(i, now);
      var stage = st.crop ? G.stageOf(st) : undefined;
      if (stage !== lastStage[i]) return true;
    }
    return false;
  }

  function updateTags() {
    var now = Date.now();
    var nodes = el.svgField.querySelectorAll('[data-tag]');
    for (var k = 0; k < nodes.length; k++) {
      var st = G.status(+nodes[k].getAttribute('data-tag'), now);
      if (st.kind === 'growing') nodes[k].textContent = U.fmtClock(st.remain);
    }
  }

  // ---------- 顶部信息 ----------
  function renderHud() {
    var s = S();
    var now = Date.now();
    var jq = G.jieqi();
    var next = ZT.JIEQI[(s.jieqiIndex + 1) % ZT.JIEQI.length];
    el.coinNum.textContent = U.fmtNum(s.coins);
    if (lastCoins !== null && s.coins > lastCoins) {
      el.coins.classList.remove('bump');
      void el.coins.offsetWidth;
      el.coins.classList.add('bump');
    }
    lastCoins = s.coins;
    el.jqName.textContent = jq.name;
    el.jqSub.textContent = ZT.SEASONS[jq.season].name + ' · 当令 ' + ZT.CROP[jq.crop].name;
    el.jqNext.textContent = '距' + next.name + ' ' + U.fmtTime(G.nextJieqiIn(now));
    el.jqBar.style.width = (G.jieqiProgress(now) * 100).toFixed(1) + '%';
    var w = ZT.WEATHER[s.weather];
    el.weather.textContent = w.name;
    el.weather.title = w.name + '：' + w.desc;
    el.weather.className = 'weather w-' + s.weather;
    var c = G.counts(now);
    el.btnWater.disabled = !c.dry;
    el.btnWater.textContent = c.dry ? '浇水 ' + c.dry : '浇水';
    el.btnHarvest.disabled = !c.ripe;
    el.btnHarvest.textContent = c.ripe ? '收获 ' + c.ripe : '收获';
    el.btnShovel.classList.toggle('on', shovel);
  }

  // ---------- 种子栏 ----------
  function renderSeeds() {
    var s = S();
    var jq = G.jieqi();
    var html = '';
    ZT.CROPS.forEach(function (c, k) {
      var on = c.id === s.selectedSeed;
      var poor = s.coins < c.seed;
      html +=
        '<button class="seed' + (on ? ' on' : '') + (poor ? ' poor' : '') + '" data-seed="' + c.id + '" role="option" aria-selected="' + on + '" title="数字键 ' + (k + 1) + '">' +
        (jq.crop === c.id ? '<i class="ribbon">当令</i>' : '') +
        A.icon(c.id) +
        '<b>' + c.name + '</b>' +
        '<span class="meta">' + c.seed + ' 金 · ' + U.fmtTime(c.time) + '</span>' +
        '</button>';
    });
    el.seedbar.innerHTML = html;
  }

  // ---------- 订单板 ----------
  function renderOrders() {
    var s = S();
    var allDone = s.orders.length > 0 && s.orders.every(function (o) {
      return o.done;
    });
    var html = '';
    s.orders.forEach(function (o, k) {
      var v = villager(o.villager);
      var needs = o.items.map(function (it) {
        var crop = ZT.CROP[it.crop];
        var have = (s.inv[it.crop] || 0) + (s.inv[it.crop + ':gold'] || 0);
        return (
          '<span class="need' + (have >= it.qty ? ' ok' : '') + '">' + A.icon(it.crop) +
          crop.name + ' ' + Math.min(have, 999) + '/' + it.qty + '</span>'
        );
      }).join('');
      var ready = !o.done && G.canDeliver(o);
      html +=
        '<article class="order' + (o.done ? ' done' : '') + '">' +
        '<header><img class="face" src="assets/villagers/' + v.id + '.jpg" alt=""><div class="who"><b>' + v.name + '</b><small>' +
        ZT.HEART_TITLES[G.heartLevel(v.id)] + ' ♥ ' + (s.hearts[v.id] || 0) + '</small></div></header>' +
        '<div class="needs">' + needs + '</div>' +
        '<footer><span class="reward">' + U.fmtNum(o.reward) + ' 金</span>' +
        '<button class="btn small" data-deliver="' + k + '"' + (ready ? '' : ' disabled') + '>' + (o.done ? '已交付' : '交付') + '</button></footer>' +
        '</article>';
    });
    if (allDone) html += '<button class="btn wide" data-refresh="1">再接一批订单</button>';
    el.orders.innerHTML = html;
  }

  // ---------- 仓库 ----------
  function renderInv() {
    var s = S();
    var keys = Object.keys(s.inv).filter(function (k) {
      return s.inv[k] > 0;
    });
    if (!keys.length) {
      el.inv.innerHTML = '<p class="empty">仓库还空着</p>';
      return;
    }
    var total = 0;
    var html = keys.map(function (k) {
      var parts = k.split(':');
      var crop = ZT.CROP[parts[0]];
      var gold = parts[1] === 'gold';
      var price = G.priceOf(k);
      var n = s.inv[k];
      total += price * n;
      return (
        '<div class="item">' + A.icon(crop.id, gold) +
        '<div class="nm"><b>' + (gold ? '金' : '') + crop.name + '</b><small>单价 ' + price + ' 金</small></div>' +
        '<span class="qty">×' + n + '</span>' +
        '<button class="btn small" data-sell="' + k + '">卖出</button></div>'
      );
    }).join('');
    html += '<button class="btn wide" data-sellall="1">全部卖出 +' + U.fmtNum(total) + ' 金</button>';
    el.inv.innerHTML = html;
  }

  function renderNote() {
    var hint = G.hint(Date.now());
    el.note.textContent = hint || '';
    el.note.classList.toggle('hide', !hint);
  }

  function renderAll() {
    renderField();
    renderHud();
    renderSeeds();
    renderOrders();
    renderInv();
    renderNote();
  }

  // ---------- 特效 ----------
  function pushFx(html, ms) {
    var g = document.createElementNS(NS, 'g');
    g.innerHTML = html;
    el.svgFx.appendChild(g);
    setTimeout(function () {
      if (g.parentNode) g.parentNode.removeChild(g);
    }, ms);
  }

  function fxWater(i) {
    var p = A.pos(i);
    var s = '';
    for (var k = 0; k < 6; k++) {
      s +=
        '<g transform="translate(' + (p[0] + (k - 2.5) * 13) + ' ' + (p[1] - 66 - (k % 2) * 16) + ')">' +
        '<rect class="drop" x="-3.5" y="-7" width="7" height="14" rx="3" fill="#7FB3C8" style="animation-delay:' + (k * 0.045).toFixed(2) + 's"/></g>';
    }
    pushFx(s, 900);
  }

  function fxBits(i, colors, n, spread) {
    var p = A.pos(i);
    var s = '';
    for (var k = 0; k < n; k++) {
      var ang = (k / n) * Math.PI * 2;
      s +=
        '<g transform="translate(' + p[0] + ' ' + (p[1] - 6) + ')"><rect class="bit" x="-5" y="-5" width="10" height="10" rx="2" fill="' + colors[k % colors.length] +
        '" style="--tx:' + (Math.cos(ang) * spread).toFixed(0) + 'px;--ty:' + (Math.sin(ang) * spread * 0.55 - 26).toFixed(0) + 'px;--rot:' + (k * 67 % 180 - 90) + 'deg"/></g>';
    }
    pushFx(s, 800);
  }

  function fxFloat(i, text, cls) {
    var p = A.pos(i);
    pushFx(
      '<g transform="translate(' + p[0] + ' ' + (p[1] - 30) + ')"><text class="float' + (cls ? ' ' + cls : '') + '">' + text + '</text></g>',
      1300
    );
  }

  // 收获或铲除时：把作物折起来收走
  function fxFold(i, st) {
    var p = A.pos(i);
    pushFx(
      '<g transform="translate(' + p[0] + ' ' + p[1] + ')"><g class="fold"><g class="art">' + A.crop(st.crop.id, 2, st.gold) + '</g></g></g>',
      450
    );
  }

  // ---------- 操作 ----------
  function kindFor(st) {
    if (shovel) return st.kind === 'locked' || st.kind === 'empty' ? null : 'clear';
    return { locked: 'reclaim', empty: 'plant', dry: 'water', ripe: 'harvest', growing: 'wait' }[st.kind];
  }

  function actOn(i, kind, silent) {
    var now = Date.now();
    var s = S();
    if (kind === 'plant') {
      var crop = ZT.CROP[s.selectedSeed];
      if (G.plant(i, crop.id, now)) {
        fxBits(i, ['#8A5E3B', '#B98B5E', '#6B4630'], 5, 30);
        sfx('plant');
      } else if (!silent) {
        toast('金币不够买' + crop.name + '种子');
        sfx('error');
      }
    } else if (kind === 'water') {
      if (G.water(i, now)) {
        fxWater(i);
        sfx('water');
      }
    } else if (kind === 'harvest') {
      var st = G.status(i, now);
      var got = G.harvest(i);
      if (got) {
        fxFold(i, st);
        fxFloat(i, '+1 ' + (got.gold ? '金' : '') + got.crop.name, got.gold ? 'gold' : '');
        sfx(got.gold ? 'gold' : 'harvest');
      }
    } else if (kind === 'reclaim') {
      var cost = G.reclaimCost();
      if (G.reclaim(i)) {
        fxBits(i, ['#A9CE7A', '#B98B5E', '#C9C4BB', '#8A5E3B'], 8, 56);
        sfx('harvest');
      } else if (!silent) {
        toast('开垦这块地需要 ' + cost + ' 金币');
        sfx('error');
      }
    } else if (kind === 'clear') {
      var before = G.status(i, now);
      if (G.clear(i)) {
        fxFold(i, before);
        sfx('click');
      }
    } else if (kind === 'wait' && !silent) {
      var w = G.status(i, now);
      toast(w.crop.name + '还要长 ' + U.fmtTime(w.remain));
    }
  }

  // 点击判定：先按从近到远的顺序检查作物纸片的轮廓，再落到等距田块上。
  // 这样近处的作物不会用一块大矩形把后面的田和作物盖住。
  function plotAtPoint(x, y) {
    var s = S();
    var now = Date.now();
    var cols = ZT.CONFIG.COLS;
    var order = [];
    for (var i = 0; i < s.plots.length; i++) {
      var r = Math.floor(i / cols);
      order.push({ i: i, depth: r + (i % cols), r: r });
    }
    order.sort(function (a, b) {
      return b.depth - a.depth || b.r - a.r;
    });
    for (var k = 0; k < order.length; k++) {
      var st = G.status(order[k].i, now);
      if (!st.crop) continue;
      var p = A.pos(order[k].i);
      var size = A.cropSize(st.crop.id, G.stageOf(st));
      var dx = (x - p[0]) / (size.w * 0.78);
      var dy = (y - (p[1] - size.h * 0.48)) / (size.h * 0.55);
      if (dx * dx + dy * dy <= 1) return order[k].i;
      // 作物头顶的标签也算它自己的
      var ty = st.kind === 'dry' ? 46 : size.h + 15;
      if (Math.abs(x - p[0]) <= 24 && y >= p[1] - ty - 11 && y <= p[1] - ty + 11) return order[k].i;
    }
    var gx = (x - A.GEO.OX) / A.GEO.TW;
    var gy = (y - A.GEO.OY) / A.GEO.TH;
    var c = Math.round((gx + gy) / 2);
    var row = Math.round((gy - gx) / 2);
    if (row < 0 || row >= ZT.CONFIG.ROWS || c < 0 || c >= cols) return null;
    return row * cols + c;
  }

  // 当前画布范围：窄屏会裁掉左右两侧的空地
  var VB = { x: 0, y: 0, w: A.GEO.W, h: A.GEO.H };

  function toScene(e) {
    var box = el.svgField.getBoundingClientRect();
    var k = Math.min(box.width / VB.w, box.height / VB.h);
    return {
      x: (e.clientX - box.left - (box.width - VB.w * k) / 2) / k + VB.x,
      y: (e.clientY - box.top - (box.height - VB.h * k) / 2) / k + VB.y
    };
  }

  function plotFromEvent(e) {
    var p = toScene(e);
    return plotAtPoint(p.x, p.y);
  }

  // 某块田中心的屏幕坐标
  UI.screenPos = function (i) {
    var box = el.svgField.getBoundingClientRect();
    var k = Math.min(box.width / VB.w, box.height / VB.h);
    var p = A.pos(i);
    return {
      x: box.left + (box.width - VB.w * k) / 2 + (p[0] - VB.x) * k,
      y: box.top + (box.height - VB.h * k) / 2 + (p[1] - VB.y) * k
    };
  };

  function applyViewBox() {
    var narrow = window.matchMedia('(max-width: 600px)').matches;
    VB = narrow ? { x: 80, y: 0, w: 940, h: A.GEO.H } : { x: 0, y: 0, w: A.GEO.W, h: A.GEO.H };
    [el.svgBg, el.svgField, el.svgFx].forEach(function (svg) {
      svg.setAttribute('viewBox', VB.x + ' ' + VB.y + ' ' + VB.w + ' ' + VB.h);
    });
    el.scene.parentNode.classList.toggle('narrow', narrow);
  }

  function markPlot(i) {
    if (!el.mark) return;
    if (i == null) {
      el.mark.setAttribute('opacity', '0');
      return;
    }
    var p = A.pos(i);
    el.mark.setAttribute('transform', 'translate(' + p[0] + ' ' + p[1] + ')');
    el.mark.setAttribute('opacity', '0.9');
  }

  function tipText(st) {
    if (shovel) return st.crop ? '铲除 ' + (st.gold ? '金' : '') + st.crop.name : null;
    if (st.kind === 'locked') return '荒地 · 开垦需 ' + st.cost + ' 金';
    if (st.kind === 'empty') {
      var c = ZT.CROP[S().selectedSeed];
      return '空田 · 点一下播种' + c.name + '（' + c.seed + ' 金）';
    }
    var name = (st.gold ? '金' : '') + st.crop.name;
    if (st.kind === 'dry') return name + ' · 缺水，点一下浇水';
    if (st.kind === 'growing') return name + ' · 还需 ' + U.fmtTime(st.remain);
    return name + ' · 可收获';
  }

  function hover(e) {
    var i = plotFromEvent(e);
    markPlot(i);
    if (i == null) {
      el.tip.classList.remove('show');
      return;
    }
    var text = tipText(G.status(i, Date.now()));
    if (!text) {
      el.tip.classList.remove('show');
      return;
    }
    var box = el.scene.getBoundingClientRect();
    el.tip.textContent = text;
    el.tip.classList.add('show');
    var x = e.clientX - box.left + 14;
    var y = e.clientY - box.top - 38;
    el.tip.style.left = U.clamp(x, 6, Math.max(6, box.width - el.tip.offsetWidth - 6)) + 'px';
    el.tip.style.top = Math.max(6, y) + 'px';
  }

  function waterAll() {
    var now = Date.now();
    var n = 0;
    G.batch(function () {
      S().plots.forEach(function (p, i) {
        if (G.water(i, now)) {
          fxWater(i);
          n++;
        }
      });
    });
    if (n) sfx('water');
  }

  function harvestAll() {
    var now = Date.now();
    var n = 0;
    var gold = false;
    var last = -1;
    G.batch(function () {
      S().plots.forEach(function (p, i) {
        var st = G.status(i, now);
        if (st.kind !== 'ripe') return;
        var got = G.harvest(i);
        if (got) {
          fxFold(i, st);
          n++;
          last = i;
          if (got.gold) gold = true;
        }
      });
    });
    if (n) {
      fxFloat(last, '收获 ' + n + ' 份', gold ? 'gold' : '');
      sfx(gold ? 'gold' : 'harvest');
    }
  }

  function selectSeed(id) {
    S().selectedSeed = id;
    sfx('click');
    renderSeeds();
    hideTip();
  }

  function toast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.toast.classList.remove('show');
    }, 1900);
  }

  function hideTip() {
    el.tip.classList.remove('show');
    markPlot(null);
  }

  // ---------- 节气翻页 ----------
  function pageTurn() {
    el.turn.style.background = ZT.SEASONS[G.jieqi().season].paper;
    el.turn.classList.remove('reveal');
    el.turn.classList.add('cover');
    sfx('page');
    setTimeout(function () {
      applySeason();
      renderAll();
      el.turn.classList.remove('cover');
      el.turn.classList.add('reveal');
      setTimeout(function () {
        el.turn.classList.remove('reveal');
      }, 480);
    }, 390);
  }

  // 每秒调用一次
  UI.frame = function () {
    if (G.tick() > 0) {
      pageTurn();
      return;
    }
    if (stageChanged()) {
      // 有作物换了生长阶段或成熟：整页重绘，按钮数量和引导便签跟着更新
      renderAll();
      sfx('grow');
    }
    updateTags();
    var now = Date.now();
    var s = S();
    var next = ZT.JIEQI[(s.jieqiIndex + 1) % ZT.JIEQI.length];
    el.jqNext.textContent = '距' + next.name + ' ' + U.fmtTime(G.nextJieqiIn(now));
    el.jqBar.style.width = (G.jieqiProgress(now) * 100).toFixed(1) + '%';
  };

  // ---------- 设置与存档 ----------
  function syncSettings() {
    var st = S().settings;
    el.swSfx.setAttribute('aria-pressed', st.sfx);
    el.swMusic.setAttribute('aria-pressed', st.music);
    ZT.audio.set(st.sfx, st.music);
  }

  function openSettings() {
    resetArmed = false;
    el.btnReset.textContent = '重新开始';
    el.saveCode.value = '';
    syncSettings();
    el.settings.classList.add('show');
  }

  function bind() {
    // 游戏状态一变，界面整体重绘
    ZT.bus.on('change', renderAll);

    // 场景：点按与拖拽连片
    el.svgField.addEventListener('pointerdown', function (e) {
      if (e.button > 0) return;
      var i = plotFromEvent(e);
      if (i == null) return;
      e.preventDefault();
      var kind = kindFor(G.status(i, Date.now()));
      if (!kind) return;
      paint = kind;
      actOn(i, kind, false);
    });
    window.addEventListener('pointermove', function (e) {
      if (paint) {
        var i = plotFromEvent(e);
        if (i != null && kindFor(G.status(i, Date.now())) === paint) actOn(i, paint, true);
      } else if (e.pointerType === 'mouse') {
        hover(e);
      }
    });
    window.addEventListener('pointerup', function () {
      paint = null;
    });
    el.svgField.addEventListener('pointerleave', hideTip);

    el.seedbar.addEventListener('click', function (e) {
      var b = e.target.closest('[data-seed]');
      if (b) selectSeed(b.getAttribute('data-seed'));
    });

    el.orders.addEventListener('click', function (e) {
      var d = e.target.closest('[data-deliver]');
      if (d) {
        if (G.deliver(+d.getAttribute('data-deliver'))) sfx('coin');
        return;
      }
      if (e.target.closest('[data-refresh]')) {
        G.refreshOrders();
        sfx('click');
      }
    });

    el.inv.addEventListener('click', function (e) {
      var b = e.target.closest('[data-sell]');
      var gain = 0;
      if (b) gain = G.sell(b.getAttribute('data-sell'));
      else if (e.target.closest('[data-sellall]')) gain = G.sellAll();
      if (gain) {
        sfx('coin');
        toast('卖出 +' + U.fmtNum(gain) + ' 金');
      }
    });

    el.btnWater.addEventListener('click', waterAll);
    el.btnHarvest.addEventListener('click', harvestAll);
    el.btnShovel.addEventListener('click', function () {
      shovel = !shovel;
      sfx('click');
      renderHud();
    });
    el.btnSettings.addEventListener('click', openSettings);

    $('btnStart').addEventListener('click', function () {
      S().settings.introSeen = true;
      G.save();
      $('intro').classList.remove('show');
      ZT.audio.unlock();
      sfx('page');
    });
    $('btnClose').addEventListener('click', function () {
      el.settings.classList.remove('show');
    });
    el.settings.addEventListener('click', function (e) {
      if (e.target === el.settings) el.settings.classList.remove('show');
    });
    el.swSfx.addEventListener('click', function () {
      S().settings.sfx = !S().settings.sfx;
      syncSettings();
      sfx('click');
    });
    el.swMusic.addEventListener('click', function () {
      S().settings.music = !S().settings.music;
      syncSettings();
    });
    $('btnExport').addEventListener('click', function () {
      el.saveCode.value = ZT.state.exportCode(S());
      el.saveCode.select();
      toast('存档码已生成，复制保存即可');
    });
    $('btnImport').addEventListener('click', function () {
      var code = el.saveCode.value.trim();
      if (!code) return toast('请先粘贴存档码');
      try {
        var s = ZT.state.importCode(code);
        G.replace(s);
        G.save();
        applySeason();
        el.settings.classList.remove('show');
        toast('存档已导入');
      } catch (err) {
        toast('存档码无效');
      }
    });
    el.btnReset.addEventListener('click', function () {
      if (!resetArmed) {
        resetArmed = true;
        el.btnReset.textContent = '再点一次确认清空';
        return;
      }
      var fresh = ZT.state.newState(Date.now());
      fresh.settings = S().settings;
      G.replace(fresh);
      G.save();
      applySeason();
      el.settings.classList.remove('show');
      toast('已重新开始');
    });

    window.addEventListener('keydown', function (e) {
      if (e.target.tagName === 'TEXTAREA' || e.metaKey || e.ctrlKey || e.altKey) return;
      var k = e.key.toLowerCase();
      if (k >= '1' && k <= '8') {
        var c = ZT.CROPS[+k - 1];
        if (c) selectSeed(c.id);
      } else if (k === 'w') waterAll();
      else if (k === 'h') harvestAll();
      else if (k === 's') el.btnShovel.click();
      else if (k === 'escape') el.settings.classList.remove('show');
    });

    // 第一次点击或触摸时解锁声音
    window.addEventListener('pointerdown', function once() {
      ZT.audio.unlock();
      window.removeEventListener('pointerdown', once);
    });

    document.addEventListener('visibilitychange', function () {
      if (document.hidden) G.save();
    });
    window.addEventListener('beforeunload', function () {
      G.save();
    });
  }

  // 美术检查用的布景：把八种作物的三个阶段摆出来（网址加 ?demo）
  function demo() {
    var s = S();
    var now = Date.now();
    s.coins = 9999;
    s.plots.forEach(function (p, i) {
      p.locked = i >= 22;
      p.obstacle = i >= 22 ? p.obstacle : null;
      p.crop = null;
      p.wateredAt = 0;
      p.ripeAt = 0;
      p.gold = false;
      p.rolled = true;
      if (i < 22) {
        var c = ZT.CROPS[i % 8];
        p.crop = c.id;
        p.wateredAt = now - c.time * 1000;
        p.gold = i === 6;
        if (i < 8) p.ripeAt = now - 1000;
        else if (i < 16) p.ripeAt = now + c.time * 1000 * 0.4;
        else p.ripeAt = now + c.time * 1000 * 0.8;
      }
    });
    s.inv = { bokchoy: 6, radish: 3, 'tea:gold': 1 };
    renderAll();
  }

  UI.init = function () {
    ['scene', 'svgBg', 'svgField', 'svgFx', 'note', 'tip', 'coinNum', 'coins', 'jqName', 'jqSub', 'jqBar', 'jqNext', 'weather',
      'seedbar', 'orders', 'inv', 'turn', 'toast', 'settings', 'btnWater', 'btnHarvest', 'btnShovel', 'btnSettings', 'grain', 'saveCode',
      'swSfx', 'swMusic', 'btnReset'].forEach(function (id) {
      el[id] = $(id);
    });
    makeGrain();
    A.preload();
    ZT.audio.sfxOn = S().settings.sfx;
    ZT.audio.musicOn = S().settings.music;
    // 鼠标悬停时标出当前指向的田块
    el.mark = document.createElementNS(NS, 'polygon');
    el.mark.setAttribute('points', '0,-35 70,0 0,35 -70,0');
    el.mark.setAttribute('fill', 'none');
    el.mark.setAttribute('stroke', '#FFFFFF');
    el.mark.setAttribute('stroke-width', '3');
    el.mark.setAttribute('stroke-dasharray', '9 7');
    el.mark.setAttribute('stroke-linecap', 'round');
    el.mark.setAttribute('opacity', '0');
    el.svgFx.appendChild(el.mark);
    bind();
    applyViewBox();
    window.addEventListener('resize', applyViewBox);
    applySeason();
    renderAll();
    if (!S().settings.introSeen) $('intro').classList.add('show');
    if (location.search.indexOf('demo') >= 0) {
      $('intro').classList.remove('show');
      demo();
    }
  };

  UI.toast = toast;
})();
