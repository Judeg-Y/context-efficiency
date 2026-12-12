/* 纸田 · 美术：场景、作物、田块都是预先画好的纸艺位图（assets/），这里只负责拼装 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});
  var rng = ZT.util.rng;
  var A = (ZT.art = {});
  var BASE = 'assets/';

  // 等距网格参数
  var TW = 78;
  var TH = 39;
  var OX = 472;
  var OY = 326;
  A.GEO = { TW: TW, TH: TH, OX: OX, OY: OY, W: 1100, H: 706 };

  A.pos = function (i) {
    var r = Math.floor(i / ZT.CONFIG.COLS);
    var c = i % ZT.CONFIG.COLS;
    return [OX + (c - r) * TW, OY + (c + r) * TH];
  };

  A.setSeason = function (season) {
    A.PAL = ZT.SEASONS[season];
  };

  // ---- 作物：每种三个阶段（0 幼苗 / 1 生长中 / 2 成熟）----
  // 每阶段是 [高度, 宽高比]；植株底边落在田块中心略偏下的位置
  var BOX = {
    bokchoy: [[26, 0.77], [46, 0.77], [70, 0.79]],
    radish: [[34, 0.95], [54, 0.95], [86, 0.61]],
    strawberry: [[30, 0.91], [46, 0.91], [62, 0.91]],
    wheat: [[26, 0.8], [58, 0.8], [88, 0.67]],
    tomato: [[34, 0.54], [64, 0.54], [102, 0.47]],
    pumpkin: [[28, 0.79], [46, 0.79], [70, 0.79]],
    rice: [[34, 0.44], [64, 0.44], [92, 0.57]],
    tea: [[24, 1.48], [38, 1.48], [58, 1.41]]
  };
  var SINK = 5;

  function sprite(name, h, ratio, sink) {
    var w = h * ratio;
    return (
      '<image class="spr" href="' + BASE + 'crops/' + name + '" x="' + (-w / 2).toFixed(1) + '" y="' + (sink - h) + '" width="' + w.toFixed(1) +
      '" height="' + h + '" preserveAspectRatio="xMidYMax meet"/>'
    );
  }

  A.cropSize = function (id, st) {
    var b = BOX[id][st];
    return { h: b[0], w: b[0] * b[1] };
  };

  A.crop = function (id, st, gold) {
    return sprite(id + '_' + st + (gold ? '_g' : '') + '.png', BOX[id][st][0], BOX[id][st][1], SINK);
  };

  // 给界面用的图标（种子袋、仓库、订单）
  A.icon = function (id, gold) {
    return '<svg class="ico" viewBox="-50 -100 100 106" aria-hidden="true">' + sprite(id + '_2' + (gold ? '_g' : '') + '.png', 94, BOX[id][2][1], -2) + '</svg>';
  };

  // ---- 地块 ----
  var TINT = {
    spring: null,
    summer: ['#2F6B3A', 0.2],
    autumn: ['#C8892B', 0.48],
    winter: ['#FFFFFF', 0.6]
  };
  var OBST = { weed: [58, 42], branch: [64, 30], stone: [56, 30] };

  A.tile = function (kind, obstacle, i) {
    var v = ((i || 0) * 7 + 3) % 4;
    var name = kind === 'locked' ? 'grass' + v : (kind === 'wet' ? 'wet' : 'soil') + v;
    var s = '<image href="' + BASE + 'tiles/' + name + '.png" x="-76" y="-40.5" width="152" height="' + (kind === 'locked' ? 87 : 90) + '"/>';
    if (kind === 'locked') {
      // 荒地跟着季节变色：夏天压深，秋天染黄，冬天积雪
      var t = TINT[A.PAL.name === '夏' ? 'summer' : A.PAL.name === '秋' ? 'autumn' : A.PAL.name === '冬' ? 'winter' : 'spring'];
      if (t) s += '<path d="M0 -36 L72 0 L0 36 L-72 0 Z" fill="' + t[0] + '" fill-opacity="' + t[1] + '"/>';
      if (obstacle) {
        var o = OBST[obstacle];
        s += '<image href="' + BASE + 'tiles/' + obstacle + '.png" x="' + (-o[0] / 2) + '" y="' + (6 - o[1]) + '" width="' + o[0] + '" height="' + o[1] + '" preserveAspectRatio="xMidYMax meet"/>';
      }
    }
    return s;
  };

  // ---- 场景 ----
  function cloud(x, y, s, fill) {
    return (
      '<circle cx="' + x + '" cy="' + y + '" r="' + 24 * s + '" fill="' + fill + '"/>' +
      '<circle cx="' + (x + 30 * s) + '" cy="' + (y - 12 * s) + '" r="' + 30 * s + '" fill="' + fill + '"/>' +
      '<circle cx="' + (x + 64 * s) + '" cy="' + (y - 2 * s) + '" r="' + 24 * s + '" fill="' + fill + '"/>' +
      '<rect x="' + (x - 4 * s) + '" y="' + y + '" width="' + 96 * s + '" height="' + 24 * s + '" rx="' + 12 * s + '" fill="' + fill + '"/>'
    );
  }
  // 用细线吊在空中的纸片：ax 为挂点横向偏移，ay 为挂点距纸片基准点的高度
  function hanging(inner, x, y, delay, ax, ay) {
    return (
      '<g class="sway" style="animation-delay:' + delay + 's">' +
      '<path d="M' + (x + ax) + ' 0 L' + (x + ax) + ' ' + (y - ay) + '" fill="none" stroke="#3A2A1A" stroke-opacity="0.35" stroke-width="1.2"/>' +
      '<g transform="translate(' + x + ' ' + y + ')" filter="url(#paperShadow)">' + inner + '</g></g>'
    );
  }

  function weatherLayer(key) {
    var s = '';
    var r = rng(77);
    if (key === 'rain' || key === 'thunder') {
      var col = key === 'thunder' ? '#7D8FA3' : '#A9BCC8';
      s +=
        '<defs><filter id="paperShadow" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="2" dy="5" stdDeviation="3" flood-color="#3A2A1A" flood-opacity="0.28"/></filter></defs>' +
        hanging(cloud(0, 0, 1.7, col), 90, 96, 0, 68, 68) + hanging(cloud(0, 0, 2, col), 440, 84, -2, 80, 80) + hanging(cloud(0, 0, 1.6, col), 840, 104, -4, 64, 64);
      for (var i = 0; i < 22; i++) {
        var x = (30 + i * 50 + r() * 30).toFixed(0);
        var y = (130 + r() * 150).toFixed(0);
        s += '<g transform="rotate(14 ' + x + ' ' + y + ')"><rect class="rain" x="' + x + '" y="' + y + '" width="4" height="22" rx="2" fill="#7FB3C8" fill-opacity="0.85" style="animation-delay:' + (-r() * 1.4).toFixed(2) + 's"/></g>';
      }
      if (key === 'thunder') {
        s += '<path class="bolt" d="M0 -34 L-18 4 L-4 4 L-13 38 L18 -8 L4 -8 L13 -34 Z" fill="#F4D35E" stroke="#3A2A1A" stroke-opacity="0.25" transform="translate(585 160)"/>';
      }
    } else if (key === 'fog') {
      for (var j = 0; j < 4; j++) {
        var y0 = 170 + j * 96;
        var d = 'M-220 ' + (y0 + 30);
        var rr = rng(50 + j);
        d += ' L-220 ' + y0;
        for (var k = 0; k <= 12; k++) {
          var px = -220 + k * 128;
          var py = y0 + Math.sin(k * 1.3 + j) * 9 + (rr() - 0.5) * 10;
          d += ' Q' + (px - 64) + ' ' + (py - 12 - rr() * 10).toFixed(1) + ' ' + px + ' ' + py.toFixed(1);
        }
        d += ' L1320 ' + (y0 + 30) + ' Z';
        s += '<path class="fog" d="' + d + '" fill="#FFFFFF" fill-opacity="0.42" style="animation-delay:' + (-j * 5) + 's"/>';
      }
    } else if (key === 'frost') {
      for (var m = 0; m < 18; m++) {
        var sx = (40 + m * 60 + r() * 30).toFixed(0);
        var sy = (90 + r() * 230).toFixed(0);
        s +=
          '<g class="snow" style="animation-delay:' + (-r() * 5).toFixed(2) + 's"><path d="M' + sx + ' ' + (sy - 9) + ' v18 M' + (sx - 8) + ' ' + (sy - 4.5) +
          ' l16 9 M' + (+sx + 8) + ' ' + (sy - 4.5) + ' l-16 9" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/></g>';
      }
    }
    return s;
  }

  A.scenery = function (season, weather) {
    A.PAL = ZT.SEASONS[season];
    return (
      '<image href="' + BASE + 'bg/' + season + '.jpg" x="0" y="0" width="1100" height="706" preserveAspectRatio="xMidYMid slice"/>' +
      weatherLayer(weather)
    );
  };

  // 换季之前把四张背景先加载好，翻页时不用等
  A.preload = function () {
    ['spring', 'summer', 'autumn', 'winter'].forEach(function (s) {
      var im = new Image();
      im.src = BASE + 'bg/' + s + '.jpg';
    });
    Object.keys(BOX).forEach(function (id) {
      for (var st = 0; st < 3; st++) {
        ['.png', '_g.png'].forEach(function (suffix) {
          var im = new Image();
          im.src = BASE + 'crops/' + id + '_' + st + suffix;
        });
      }
    });
  };
})();
