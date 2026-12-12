/* 纸田 · 纸艺矢量美术：所有图形都是代码画出来的纸片，不依赖位图 */
(function () {
  'use strict';
  var ZT = (window.ZT = window.ZT || {});
  var rng = ZT.util.rng;
  var A = (ZT.art = {});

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

  // 调色板
  var K = {
    leaf: '#7FB05A', leafD: '#5E9146', leafL: '#A9CE7A', leafDD: '#3F6B3A', bud: '#D7E89A',
    white: '#F7F2E6', pink: '#F2A7B5', red: '#D9503F', redL: '#EE8C7C', redD: '#B83E30',
    orange: '#E8912F', orangeD: '#C9741F', gold: '#E3B23C', goldD: '#C4912A', goldL: '#F1D27A',
    brown: '#8A5E3B', brownD: '#6E4A2E', wood: '#B98B5E', stem: '#6B8F3E', yellow: '#F4D35E',
    soil: '#B0805A', soilW: '#7A5236', soilD: '#6B4630', gray: '#A9A39A', grayL: '#C9C4BB', greenFruit: '#C9D46A',
    fence: '#F1E3C6', fenceD: '#E2D0AC', wall: '#F5E9D0', glass: '#BFD9E0', skin: '#F3E3C3', smoke: '#FFFFFF'
  };
  // 变异作物把绿色系换成金色系
  var GOLD_MAP = {
    '#7FB05A': '#E8C24A', '#5E9146': '#D2A437', '#A9CE7A': '#F1D27A', '#3F6B3A': '#C4912A', '#D7E89A': '#FFF0A8',
    '#F7F2E6': '#FFF6D6', '#F2A7B5': '#FFE08A', '#D9503F': '#FFD45C', '#EE8C7C': '#FFF0A8', '#B83E30': '#E3B23C',
    '#E8912F': '#F2C14E', '#C9741F': '#D2A437', '#E3B23C': '#FFE08A', '#C4912A': '#D2A437', '#F1D27A': '#FFF0A8',
    '#8A5E3B': '#C99A3A', '#6E4A2E': '#B8892F', '#B98B5E': '#C99A3A', '#6B8F3E': '#D2A437', '#F4D35E': '#FFF0A8',
    '#6B4630': '#B8892F', '#A9A39A': '#E3C77A', '#C9C4BB': '#F1E2B0', '#C9D46A': '#F1D27A'
  };
  var GOLD = false;
  function c(hex) {
    return GOLD ? GOLD_MAP[hex] || hex : hex;
  }

  function hexToRgb(h) {
    return [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
  }
  function mix(a, b, t) {
    var x = hexToRgb(a);
    var y = hexToRgb(b);
    var o = '#';
    for (var i = 0; i < 3; i++) {
      var v = Math.round(x[i] + (y[i] - x[i]) * t);
      o += (v < 16 ? '0' : '') + v.toString(16);
    }
    return o;
  }
  A.mix = mix;

  // ---- 基础图元 ----
  function f(p) {
    return p[0].toFixed(1) + ' ' + p[1].toFixed(1);
  }
  function cls(k) {
    return k === undefined ? ' class="ly"' : k ? ' class="' + k + '"' : '';
  }
  function P(d, fill, k) {
    return '<path d="' + d + '" fill="' + c(fill) + '"' + cls(k) + '/>';
  }
  function C(cx, cy, r, fill, k) {
    return '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="' + c(fill) + '"' + cls(k) + '/>';
  }
  function E(cx, cy, rx, ry, fill, k) {
    return '<ellipse cx="' + cx + '" cy="' + cy + '" rx="' + rx + '" ry="' + ry + '" fill="' + c(fill) + '"' + cls(k) + '/>';
  }
  function R(x, y, w, h, rx, fill, k) {
    return '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="' + rx + '" fill="' + c(fill) + '"' + cls(k) + '/>';
  }
  function LN(d, stroke, w) {
    return (
      '<path d="' + d + '" fill="none" stroke="' + c(stroke) + '" stroke-width="' + w + '" stroke-linecap="round" stroke-linejoin="round"/>'
    );
  }
  function G(inner, tf, k) {
    return '<g' + (tf ? ' transform="' + tf + '"' : '') + cls(k) + '>' + inner + '</g>';
  }
  function leafD(len, wid) {
    return (
      'M0 0 C' + wid + ' ' + -len * 0.35 + ' ' + wid * 0.8 + ' ' + -len * 0.85 + ' 0 ' + -len +
      ' C' + -wid * 0.8 + ' ' + -len * 0.85 + ' ' + -wid + ' ' + -len * 0.35 + ' 0 0 Z'
    );
  }
  // 叶片：从 (x,y) 沿 ang 方向（0 为正上方，顺时针为正）伸出
  function L(x, y, len, wid, ang, fill, vein) {
    return (
      '<g transform="translate(' + x + ' ' + y + ') rotate(' + ang + ')" class="ly">' +
      P(leafD(len, wid), fill, '') +
      (vein ? '<path d="M0 -3 L0 ' + (-len * 0.78) + '" fill="none" stroke="' + c(vein) + '" stroke-width="1.6" stroke-linecap="round"/>' : '') +
      '</g>'
    );
  }
  // 草叶：细长弯向 bend
  function B(x, y, h, w, bend, fill) {
    return P(
      'M' + (x - w / 2) + ' ' + y + ' Q' + (x - w / 4 + bend * 0.3) + ' ' + (y - h * 0.6) + ' ' + (x + bend) + ' ' + (y - h) +
      ' Q' + (x + w / 4 + bend * 0.3) + ' ' + (y - h * 0.55) + ' ' + (x + w / 2) + ' ' + y + ' Z',
      fill
    );
  }
  // 闭合的圆润纸片轮廓
  function blobD(cx, cy, rx, ry, seed, jit) {
    var r = rng(seed);
    var n = 9;
    var pts = [];
    for (var i = 0; i < n; i++) {
      var a = (i / n) * Math.PI * 2;
      var k = 1 + (r() - 0.5) * 2 * (jit || 0.08);
      pts.push([cx + Math.cos(a) * rx * k, cy + Math.sin(a) * ry * k]);
    }
    var d = 'M' + f(pts[0]);
    for (var j = 0; j < n; j++) {
      var p0 = pts[(j - 1 + n) % n];
      var p1 = pts[j];
      var p2 = pts[(j + 1) % n];
      var p3 = pts[(j + 2) % n];
      d += ' C' + f([p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6]) +
        ' ' + f([p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6]) + ' ' + f(p2);
    }
    return d + ' Z';
  }
  function BL(cx, cy, rx, ry, fill, seed) {
    return P(blobD(cx, cy, rx, ry, seed), fill);
  }
  // 山脊 / 撕纸边：上沿起伏，下沿平直
  function ridgeD(x0, x1, y, amp, seed, bottom) {
    var r = rng(seed);
    var n = 12;
    var pts = [];
    for (var i = 0; i <= n; i++) {
      var t = i / n;
      pts.push([x0 + (x1 - x0) * t, y + Math.sin(t * Math.PI * 2.4 + seed) * amp + (r() - 0.5) * amp * 0.7]);
    }
    var d = 'M' + x0 + ' ' + bottom + ' L' + f(pts[0]);
    for (var j = 0; j < n; j++) {
      var p0 = pts[Math.max(j - 1, 0)];
      var p1 = pts[j];
      var p2 = pts[j + 1];
      var p3 = pts[Math.min(j + 2, n)];
      d += ' C' + f([p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6]) +
        ' ' + f([p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6]) + ' ' + f(p2);
    }
    return d + ' L' + x1 + ' ' + bottom + ' Z';
  }

  // ---- 作物：每种三个阶段（0 幼苗 / 1 生长中 / 2 成熟） ----
  function sprout(c1, c2) {
    return E(0, 3, 14, 5.5, K.soilD) + L(0, 2, 17, 7, -34, c2, K.leafD) + L(0, 2, 20, 8, 22, c1, K.leafD);
  }

  function berry() {
    return (
      P('M0 -9 C9 -9 12 0 0 13 C-12 0 -9 -9 0 -9 Z', K.red) +
      C(-3, -1, 1, K.yellow, '') + C(3, -2, 1, K.yellow, '') + C(0, 4, 1, K.yellow, '') +
      C(-4, -5, 0.9, K.yellow, '') + C(4, -5, 0.9, K.yellow, '') +
      L(0, -8, 8, 3.4, -55, K.leafD) + L(0, -8, 8, 3.4, 55, K.leafD)
    );
  }

  function flower() {
    var s = '';
    for (var i = 0; i < 5; i++) {
      s += '<circle cx="0" cy="-6" r="4.6" fill="' + c(K.white) + '" transform="rotate(' + i * 72 + ')"/>';
    }
    return s + C(0, 0, 3.2, K.yellow, '');
  }

  function tomatoFruit(r) {
    return (
      C(0, 0, r, K.red) + C(-r * 0.32, -r * 0.3, r * 0.24, K.redL, '') +
      L(0, -r + 2, r * 0.75, r * 0.32, -62, K.leafD) + L(0, -r + 2, r * 0.75, r * 0.32, 62, K.leafD)
    );
  }

  var DRAW = {
    bokchoy: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      var ripe = st === 2;
      var s = ripe ? 1 : 0.62;
      var angs = ripe ? [-60, -30, 0, 30, 60] : [-36, 0, 36];
      var order = ripe ? [0, 4, 1, 3, 2] : [0, 2, 1];
      var out = '';
      order.forEach(function (k) {
        var len = (ripe ? 30 : 26) * s * (k === 2 ? 1.18 : 1);
        var inner =
          R(-3.4 * s, -len, 6.8 * s, len, 3.2 * s, K.white) +
          L(0, -len + 5 * s, 27 * s, 15.5 * s, 0, k % 2 ? K.leaf : K.leafL, K.leafD);
        out += G(inner, 'rotate(' + angs[k] + ')');
      });
      return out;
    },

    radish: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      if (st === 1) {
        return (
          L(0, 0, 26, 8, -24, K.leaf, K.leafD) + L(0, 0, 31, 9, 0, K.leafL, K.leafD) +
          L(0, 0, 26, 8, 24, K.leaf, K.leafD) + E(0, 1, 7, 5, K.white)
        );
      }
      return (
        L(-4, -22, 44, 12, -30, K.leaf, K.leafD) + L(4, -22, 44, 12, 30, K.leaf, K.leafD) +
        L(0, -24, 52, 13, 0, K.leafL, K.leafD) +
        G(E(0, -9, 17, 19, K.white) + E(0, -21, 13.5, 9, K.pink, '') + LN('M-6 -6 q3 3 6 0 M2 0 q3 3 6 0', K.gray, 1.4), '', 'ly')
      );
    },

    strawberry: function (st) {
      if (st === 0) return sprout(K.leafD, K.leaf);
      var s = st === 2 ? 1 : 0.68;
      var out =
        L(0, -2, 30 * s, 15 * s, -72, K.leafD, K.leafDD) + L(0, -2, 30 * s, 15 * s, 72, K.leafD, K.leafDD) +
        L(0, -4, 36 * s, 17 * s, -30, K.leaf, K.leafD) + L(0, -4, 36 * s, 17 * s, 30, K.leaf, K.leafD) +
        L(0, -6, 34 * s, 16 * s, 0, K.leafL, K.leafD);
      if (st === 1) return out + G(flower(), 'translate(0 -30)', 'ly');
      [[-17, -12, -10], [3, -8, 6], [21, -14, 14]].forEach(function (b) {
        out += G(berry(), 'translate(' + b[0] + ' ' + b[1] + ') rotate(' + b[2] + ')');
      });
      return out;
    },

    wheat: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      if (st === 1) {
        return B(-11, 0, 34, 6, -8, K.leaf) + B(-3, 0, 44, 6, -3, K.leafL) + B(5, 0, 42, 6, 4, K.leaf) + B(12, 0, 32, 6, 9, K.leafL);
      }
      var out = B(-13, 0, 30, 6, -14, K.leafD) + B(13, 0, 30, 6, 14, K.leafD);
      [[-13, -13, 54], [-6, -6, 58], [0, 0, 62], [7, 7, 58], [14, 13, 54]].forEach(function (q) {
        var x = q[0];
        var a = q[1];
        var tx = x + a * 0.5;
        var ty = -q[2];
        out += G(
          LN('M' + x + ' 0 L' + tx + ' ' + ty, K.goldD, 2.6) +
          G(E(0, -11, 5.2, 14, K.gold, '') + LN('M-3 -17 L3 -13 M-3 -11 L3 -7 M-3 -5 L3 -1', K.goldD, 1.4), 'translate(' + tx + ' ' + ty + ') rotate(' + a + ')', 'ly'),
          '', 'ly'
        );
      });
      return out;
    },

    tomato: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      var s = st === 2 ? 1 : 0.6;
      var h = st === 2 ? 78 : 50;
      var out =
        R(-2.6, -h, 5.2, h, 2, K.wood) +
        G(BL(-13 * s, -22 * s, 21 * s, 16 * s, K.leafD, 3) + BL(13 * s, -24 * s, 21 * s, 17 * s, K.leaf, 5) + BL(0, -42 * s, 23 * s, 18 * s, K.leafL, 7), '', 'ly');
      if (st === 2) {
        out += G(tomatoFruit(9.5), 'translate(-15 -20)') + G(tomatoFruit(10), 'translate(13 -15)') + G(tomatoFruit(8.5), 'translate(1 -41)');
      }
      return out;
    },

    pumpkin: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      if (st === 1) {
        return (
          G(LN('M-18 -2 C-10 -14 10 -14 20 -4', K.leafD, 3) + L(-12, -8, 22, 11, -40, K.leaf, K.leafD) +
            L(12, -8, 22, 11, 40, K.leafL, K.leafD) + C(0, -13, 9, K.greenFruit), '', 'ly')
        );
      }
      return (
        L(-24, -30, 30, 15, -62, K.leafD, K.leafDD) +
        G(
          '<rect x="16" y="-58" width="30" height="24" fill="none"/>' + LN('M18 -40 C34 -56 48 -46 40 -36 C35 -30 28 -36 33 -41', K.leafD, 3),
          '', 'ly'
        ) +
        G(
          E(0, -21, 35, 24, K.orange, '') +
          LN('M-13 -43 C-22 -28 -22 -12 -13 0', K.orangeD, 2.6) + LN('M13 -43 C22 -28 22 -12 13 0', K.orangeD, 2.6) +
          LN('M0 -45 C-5 -28 -5 -12 0 3', K.orangeD, 2.6) +
          P('M-5 -43 C-7 -53 -1 -60 9 -58 L10 -52 C4 -53 2 -49 5 -43 Z', K.stem, ''),
          '', 'ly'
        )
      );
    },

    rice: function (st) {
      if (st === 0) return sprout(K.leaf, K.leafL);
      if (st === 1) {
        return B(-12, 0, 40, 6, -10, K.leaf) + B(-4, 0, 52, 6, -4, K.leafL) + B(4, 0, 50, 6, 4, K.leaf) + B(12, 0, 38, 6, 10, K.leafL);
      }
      var out = B(-9, 0, 34, 6, -16, K.leafD) + B(9, 0, 34, 6, 16, K.leafD);
      [[-14, -1, 46], [-7, -1, 60], [0, 1, 66], [7, 1, 60], [14, 1, 46]].forEach(function (q) {
        var x = q[0];
        var dir = q[1];
        var h = q[2];
        var mx = x + dir * 14;
        var my = -h;
        var ex = x + dir * 40;
        var ey = -h + 14;
        out += G(
          '<rect x="' + Math.min(x, ex) + '" y="' + (-h - 6) + '" width="' + Math.abs(ex - x) + '" height="' + (h + 6) + '" fill="none"/>' +
          LN('M' + x + ' 0 Q' + (x + dir * 4) + ' ' + (-h * 0.6) + ' ' + mx + ' ' + my, K.goldD, 2.4) +
          LN('M' + mx + ' ' + my + ' Q' + (mx + dir * 16) + ' ' + (my - 4) + ' ' + ex + ' ' + ey, K.gold, 7.5),
          '', 'ly'
        );
      });
      return out;
    },

    tea: function (st) {
      if (st === 0) return sprout(K.leafDD, K.leaf);
      if (st === 1) {
        return G(
          BL(0, -14, 27, 15, K.leafDD, 2) + L(-10, -22, 12, 5, -30, K.leafD) + L(8, -24, 12, 5, 25, K.leafD) + L(0, -26, 12, 5, 0, K.leaf),
          '', 'ly'
        );
      }
      var out = G(BL(0, -20, 39, 23, K.leafDD, 4) + BL(-17, -27, 20, 14, K.leafD, 6) + BL(15, -31, 22, 16, K.leafD, 8), '', 'ly');
      [[-16, -38, -18], [2, -44, 0], [19, -42, 16]].forEach(function (q) {
        out += G(
          L(0, 0, 15, 6, -28, K.leafL, K.leafD) + L(0, 0, 17, 7, 24, K.leafL, K.leafD) + L(0, 0, 12, 4, 0, K.bud),
          'translate(' + q[0] + ' ' + q[1] + ') rotate(' + q[2] + ')'
        );
      });
      return out;
    }
  };

  // 各阶段的高度与半宽，用于点击热区和标签位置
  var SIZE = {
    bokchoy: [26, 46, 66, 46], radish: [26, 40, 76, 32], strawberry: [26, 42, 46, 44], wheat: [26, 48, 78, 28],
    tomato: [26, 44, 84, 36], pumpkin: [26, 30, 66, 46], rice: [26, 54, 82, 46], tea: [26, 34, 68, 42]
  };
  A.cropSize = function (id, st) {
    var s = SIZE[id];
    return { h: s[st], w: s[3] };
  };

  A.crop = function (id, st, gold) {
    GOLD = !!gold;
    var s = DRAW[id](st);
    GOLD = false;
    return s;
  };

  // 给界面用的图标（种子袋、仓库、订单）
  A.icon = function (id, gold) {
    return '<svg class="ico" viewBox="-52 -96 104 112" aria-hidden="true">' + A.crop(id, 2, gold) + '</svg>';
  };

  // ---- 地块 ----
  A.tile = function (kind, obstacle) {
    var tw = TW * 0.93;
    var th = TH * 0.93;
    var d = 9;
    var topCol;
    var lineCol;
    if (kind === 'locked') {
      topCol = A.PAL.grass;
      lineCol = null;
    } else if (kind === 'wet') {
      topCol = K.soilW;
      lineCol = K.soilD;
    } else {
      topCol = K.soil;
      lineCol = mix(K.soil, K.soilD, 0.55);
    }
    var top = 'M0 ' + -th + ' L' + tw + ' 0 L0 ' + th + ' L' + -tw + ' 0 Z';
    var sideL = 'M' + -tw + ' 0 L0 ' + th + ' L0 ' + (th + d) + ' L' + -tw + ' ' + d + ' Z';
    var sideR = 'M0 ' + th + ' L' + tw + ' 0 L' + tw + ' ' + d + ' L0 ' + (th + d) + ' Z';
    var out = P(sideL, mix(topCol, '#2A1C10', 0.26), '') + P(sideR, mix(topCol, '#2A1C10', 0.14), '') + P(top, topCol, '');
    // 纸片上沿的高光
    out += '<path d="M' + -tw * 0.9 + ' 0 L0 ' + -th * 0.9 + ' L' + tw * 0.9 + ' 0" fill="none" stroke="' + mix(topCol, '#FFFFFF', 0.3) + '" stroke-width="1.6" stroke-linecap="round"/>';

    if (lineCol) {
      // 三道田垄
      [0.24, 0.5, 0.76].forEach(function (t) {
        // 从左后边到右前边，平行于田垄方向
        var x1 = -tw * t;
        var y1 = -th * (1 - t);
        var x2 = tw * (1 - t);
        var y2 = th * t;
        var k = 0.86;
        out += LN('M' + (x1 * k).toFixed(1) + ' ' + (y1 * k).toFixed(1) + ' L' + (x2 * k).toFixed(1) + ' ' + (y2 * k).toFixed(1), lineCol, 4.2);
      });
      if (kind === 'wet') {
        out += E(-22, 2, 9, 4, '#8FB8C8', '') + E(16, -6, 8, 3.4, '#8FB8C8', '') + E(8, 12, 7, 3, '#8FB8C8', '');
      }
    } else if (obstacle === 'weed') {
      out += G(B(-14, 4, 22, 7, -8, K.leafD) + B(-5, 5, 29, 7, -2, K.leaf) + B(6, 5, 24, 7, 6, K.leafL) + B(15, 3, 18, 6, 10, K.leafD), '', 'ly');
    } else if (obstacle === 'branch') {
      out += G(
        '<rect x="-24" y="-12" width="46" height="22" fill="none"/>' +
        LN('M-21 -2 L19 7', K.brown, 5.5) + LN('M-4 2 L8 -9', K.brown, 3.6) + LN('M8 -9 L17 -8', K.brown, 3) + LN('M-12 -1 L-17 -9', K.brown, 3),
        '', 'ly'
      );
    } else if (obstacle === 'stone') {
      out += G(BL(0, -7, 21, 13, K.gray, 31) + BL(-6, -11, 8, 4.5, K.grayL, 32), '', 'ly');
    }
    return out;
  };

  // ---- 场景 ----
  function cloud(x, y, s, fill) {
    return (
      C(x, y, 24 * s, fill, '') + C(x + 30 * s, y - 12 * s, 30 * s, fill, '') + C(x + 64 * s, y - 2 * s, 24 * s, fill, '') +
      R(x - 4 * s, y, 96 * s, 24 * s, 12 * s, fill, '')
    );
  }
  // 用细线吊在空中的纸片：ax 为挂点横向偏移，ay 为挂点距纸片基准点的高度
  function hanging(inner, x, y, delay, ax, ay) {
    return (
      '<g class="sway" style="animation-delay:' + delay + 's">' +
      '<path d="M' + (x + ax) + ' 0 L' + (x + ax) + ' ' + (y - ay) + '" fill="none" stroke="#3A2A1A" stroke-opacity="0.35" stroke-width="1.2"/>' +
      G(inner, 'translate(' + x + ' ' + y + ')', 'ly') + '</g>'
    );
  }

  function house(p, roof) {
    var s = '';
    s += R(34, -152, 18, 32, 2, mix(K.wall, '#2A1C10', 0.12));
    s += R(-72, -86, 144, 86, 2, K.wall);
    s += P('M-90 -84 L-72 -132 L72 -132 L90 -84 Z', roof, '');
    for (var k = 0; k < 7; k++) s += C(-78 + k * 26, -84, 13, roof, '');
    s += P('M-15 0 L-15 -40 A15 15 0 0 1 15 -40 L15 0 Z', K.brownD);
    s += C(8, -20, 2, K.gold, '');
    s += R(-60, -64, 30, 30, 3, K.glass) + LN('M-45 -64 L-45 -34 M-60 -49 L-30 -49', K.wall, 3);
    if (p.snow) s += P('M-76 -130 L-70 -138 L70 -138 L76 -130 Z', '#FFFFFF', '');
    return s;
  }

  function tree(p, season) {
    var s = R(-8, -58, 16, 58, 3, K.brownD) + LN('M0 -40 L-16 -54 M0 -34 L15 -50', K.brownD, 4);
    if (season === 'spring') {
      s += G(BL(0, -88, 44, 38, p.accent, 11) + BL(-27, -66, 28, 22, p.leaf, 12) + BL(28, -70, 30, 24, p.accent, 13), '', 'ly');
    } else if (season === 'summer') {
      s += G(BL(0, -92, 48, 42, p.leaf, 21) + BL(-29, -68, 30, 24, mix(p.leaf, '#2A1C10', 0.15), 22) + BL(30, -72, 32, 26, mix(p.leaf, '#FFFFFF', 0.18), 23), '', 'ly');
    } else if (season === 'autumn') {
      s += G(BL(0, -90, 46, 40, p.accent, 31) + BL(-29, -68, 30, 24, p.leaf, 32) + BL(30, -70, 30, 24, K.gold, 33), '', 'ly');
    } else {
      s += G(BL(0, -86, 40, 34, '#F6F8FA', 41) + BL(-26, -66, 26, 20, '#E3E8EC', 42) + BL(26, -68, 26, 20, '#F6F8FA', 43), '', 'ly');
      [[-14, -92], [12, -80], [-2, -70], [22, -62], [-24, -64]].forEach(function (q) {
        s += C(q[0], q[1], 3.4, p.accent, '');
      });
    }
    return s;
  }

  function scarecrow(p) {
    return (
      R(-3, -76, 6, 76, 2, K.brownD) + R(-32, -58, 64, 6, 3, K.brownD) +
      G(P('M-24 -58 L24 -58 L19 -26 L-19 -26 Z', p.accent, '') + R(-13, -48, 10, 10, 1, K.goldL, '') + C(0, -70, 12, K.skin, '') +
        R(-24, -79, 48, 6, 3, K.brown, '') + P('M-15 -79 L-11 -95 L11 -95 L15 -79 Z', K.brown, ''), '', 'ly')
    );
  }

  function fence() {
    var s = '';
    var top = [OX, OY - TH - 6];
    var left = [OX - 4 * TW - 12, OY + 3 * TH + 4];
    var right = [OX + 6 * TW + 12, OY + 5 * TH + 4];
    [left, right].forEach(function (end) {
      var pts = [];
      for (var k = 0; k <= 8; k++) {
        var t = 0.04 + (k / 8) * 0.92;
        pts.push([top[0] + (end[0] - top[0]) * t, top[1] + (end[1] - top[1]) * t - 14]);
      }
      var d1 = '';
      var d2 = '';
      pts.forEach(function (q, k) {
        d1 += (k ? 'L' : 'M') + q[0].toFixed(1) + ' ' + (q[1] - 22).toFixed(1) + ' ';
        d2 += (k ? 'L' : 'M') + q[0].toFixed(1) + ' ' + (q[1] - 12).toFixed(1) + ' ';
      });
      s += G(
        '<rect x="' + Math.min(top[0], end[0]) + '" y="' + (top[1] - 44) + '" width="' + Math.abs(end[0] - top[0]) + '" height="' + (end[1] - top[1] + 40) + '" fill="none"/>' +
        LN(d1, K.fenceD, 3.2) + LN(d2, K.fenceD, 3.2) +
        pts.map(function (q) { return R(q[0] - 3.6, q[1] - 30, 7.2, 30, 2, K.fence, ''); }).join(''),
        '', 'ly'
      );
    });
    return s;
  }

  function weatherLayer(key, p) {
    var s = '';
    var r = rng(77);
    if (key === 'rain' || key === 'thunder') {
      var col = key === 'thunder' ? '#7D8FA3' : '#9FB4C2';
      s += hanging(cloud(0, 0, 1.7, col), 90, 88, 0, 68, 68) + hanging(cloud(0, 0, 2, mix(col, '#2A1C10', 0.08)), 440, 76, -2, 80, 80) + hanging(cloud(0, 0, 1.6, col), 840, 98, -4, 64, 64);
      for (var i = 0; i < 20; i++) {
        var x = (40 + i * 54 + r() * 30).toFixed(0);
        var y = (120 + r() * 150).toFixed(0);
        s += '<g transform="rotate(14 ' + x + ' ' + y + ')"><rect class="rain" x="' + x + '" y="' + y + '" width="5" height="24" rx="2.5" fill="#7FB3C8" style="animation-delay:' + (-r() * 1.4).toFixed(2) + 's"/></g>';
      }
      if (key === 'thunder') {
        s += G(P('M0 -34 L-18 4 L-4 4 L-13 38 L18 -8 L4 -8 L13 -34 Z', K.yellow, ''), 'translate(585 150)', 'bolt');
      }
    } else if (key === 'fog') {
      for (var j = 0; j < 4; j++) {
        var y0 = 150 + j * 92;
        s += '<path class="fog" d="' + ridgeD(-200, 1300, y0, 10, 50 + j, y0 + 34) + '" fill="#FFFFFF" fill-opacity="0.5" style="animation-delay:' + (-j * 5) + 's"/>';
      }
    } else if (key === 'frost') {
      for (var k = 0; k < 16; k++) {
        var sx = 50 + k * 66 + r() * 30;
        var sy = 90 + r() * 220;
        s += '<g class="snow" style="animation-delay:' + (-r() * 5).toFixed(2) + 's"><path d="M' + sx.toFixed(0) + ' ' + (sy - 9).toFixed(0) + ' v18 M' + (sx - 8).toFixed(0) + ' ' + (sy - 4.5).toFixed(0) + ' l16 9 M' + (sx + 8).toFixed(0) + ' ' + (sy - 4.5).toFixed(0) + ' l-16 9" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/></g>';
      }
    }
    return s;
  }

  A.scenery = function (season, weather) {
    var p = ZT.SEASONS[season];
    A.PAL = p;
    var s = '';
    s += R(0, 0, 1100, 706, 0, p.sky, '');

    // 太阳与云
    var pale = weather === 'sun';
    s += hanging(G(C(0, 0, 46, '#F6C453', '') + C(0, 0, 33, '#F9D97E', ''), '', 'ly'), 930, 118, -1, 0, 46);
    if (pale) {
      s += hanging(cloud(0, 0, 1.2, '#FFFFFF'), 150, 92, 0, 48, 48) + hanging(cloud(0, 0, 0.9, '#FFFFFF'), 590, 64, -3, 36, 36);
    }

    // 远山、近山、地面：三层撕纸
    s += G(P(ridgeD(0, 1100, 232, 30, 3, 706), p.far, ''), '', 'ly');
    s += G(P(ridgeD(0, 1100, 286, 26, 8, 706), p.mid, ''), '', 'ly');
    s += G(P(ridgeD(0, 1100, 352, 14, 5, 706), p.ground, ''), '', 'ly');

    // 田地的纸托盘
    var cx = OX + TW;
    var cy = OY + 4 * TH;
    var corner = function (x, y) {
      return (cx + (x - cx) * 1.075).toFixed(1) + ' ' + (cy + (y - cy) * 1.075).toFixed(1);
    };
    s += G(
      P('M' + corner(OX, OY - TH) + ' L' + corner(OX + 6 * TW, OY + 5 * TH) + ' L' + corner(OX + 2 * TW, OY + 9 * TH) + ' L' + corner(OX - 4 * TW, OY + 3 * TH) + ' Z', mix(p.earth, p.paper, 0.5), ''),
      '', 'ly'
    );

    s += fence();
    s += G(house(p, season === 'autumn' ? '#7A5A48' : season === 'winter' ? '#6E7B88' : '#5E6B73'), 'translate(214 356)');
    s +=
      '<g transform="translate(0 26)">' +
      '<g class="smoke" style="animation-delay:0s"><circle cx="257" cy="170" r="7" fill="#FFFFFF" fill-opacity="0.85"/></g>' +
      '<g class="smoke" style="animation-delay:-1.6s"><circle cx="262" cy="160" r="9" fill="#FFFFFF" fill-opacity="0.8"/></g>' +
      '<g class="smoke" style="animation-delay:-3.2s"><circle cx="254" cy="150" r="11" fill="#FFFFFF" fill-opacity="0.75"/></g>' +
      '</g>';
    s += G(tree(p, season), 'translate(872 398)');
    s += G(scarecrow(p), 'translate(992 600)');

    // 前景的纸草
    var r = rng(19);
    [[70, 560], [150, 650], [330, 684], [1010, 440], [1040, 672], [850, 684], [40, 430]].forEach(function (q, k) {
      var col = k % 2 ? mix(p.grass, '#2A1C10', 0.12) : p.grass;
      s += G(B(q[0] - 9, q[1], 20, 7, -7, col) + B(q[0], q[1], 27, 7, -1, col) + B(q[0] + 9, q[1], 19, 7, 7, col), '', 'ly');
    });

    s += weatherLayer(weather, p);
    return s;
  };

  A.setSeason = function (season) {
    A.PAL = ZT.SEASONS[season];
  };
})();
