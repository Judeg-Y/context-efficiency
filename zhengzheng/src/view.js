'use strict';

// 渲染层：只负责把当前局面画出来。全部程序化绘制，零图片素材。

const { RULES } = require('./rules');
const { TEXT, NOTICE, licenseLine, formatDate } = require('./config');

const LAYER_H = 0.24;   // 每只蒸笼的世界高度
const POT_H = 0.34;     // 锅的高度
const WORLD_W = 2.6;    // 屏幕宽度对应的世界宽度（滑动范围 ±0.75 + 蒸笼半宽）
const GROUND = 0.78;    // 锅底在屏幕高度的占比
const FONT = '"PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Source Han Sans SC","Microsoft YaHei",sans-serif';

const C = {
  bgTop: '#FFF8EA',
  bgBot: '#FFDFB0',
  tile: 'rgba(255,255,255,0.55)',
  basketLight: '#F8DBA4',
  basket: '#EDBE78',
  basketDark: '#D49B52',
  basketLine: '#B97C38',
  baseLight: '#E3B878',
  base: '#CF9A56',
  baseDark: '#B07C3C',
  potLight: '#8B96A5',
  pot: '#5F6B7A',
  potDark: '#414B57',
  stove: '#3B4049',
  stoveTop: '#2B2F36',
  flameOuter: '#FF8A3D',
  flameInner: '#FFD25A',
  ink: '#5A3418',
  inkSoft: '#9A6B3F',
  accent: '#E5533D',
  gold: '#F0A400',
  good: '#2E9E5B',
  white: '#FFFFFF',
  card: '#FFFDF8',
};

const BASE_STYLE = { light: C.baseLight, body: C.base, dark: C.baseDark };
const DEMO_STACK = [
  { x: 0, w: RULES.baseWidth },
  { x: 0, w: 0.86 },
  { x: 0.05, w: 0.72 },
  { x: -0.03, w: 0.6 },
];

function rr(ctx, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

function setFont(ctx, size, weight) {
  ctx.font = (weight || 'bold') + ' ' + size + 'px ' + FONT;
  ctx.textBaseline = 'middle';
}

function text(ctx, str, x, y, size, color, align, weight) {
  setFont(ctx, size, weight);
  ctx.textAlign = align || 'center';
  ctx.fillStyle = color;
  ctx.fillText(str, x, y);
}

function textWidth(ctx, str, size, weight) {
  setFont(ctx, size, weight);
  return ctx.measureText(str).width;
}

const PUNCT = '，。、；：！？）》」';

function wrapText(ctx, str, maxWidth, size, weight) {
  setFont(ctx, size, weight);
  const lines = [];
  let line = '';
  for (let i = 0; i < str.length; i++) {
    const ch = str[i];
    const next = line + ch;
    // 标点不另起一行，宁可这一行略微超宽
    if (line && ctx.measureText(next).width > maxWidth && PUNCT.indexOf(ch) < 0) {
      lines.push(line);
      line = ch;
    } else {
      line = next;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function uiScale(w, h) {
  return Math.min(1, w / 375, h / 700);
}

function drawBackground(ctx, W, H) {
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, C.bgTop);
  g.addColorStop(1, C.bgBot);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  // 墙砖
  const s = Math.max(36, Math.round(W / 7));
  ctx.fillStyle = C.tile;
  for (let y = -s; y < H; y += s) {
    const offset = (Math.round(y / s) % 2) * (s / 2);
    for (let x = -s + offset; x < W; x += s) {
      rr(ctx, x + 3, y + 3, s - 6, s - 6, 6);
      ctx.fill();
    }
  }
}

function drawBasket(ctx, cx, bottomY, w, h, o) {
  o = o || {};
  const x = cx - w / 2;
  const y = bottomY - h;
  const r = Math.min(h * 0.24, w * 0.25);
  ctx.save();
  if (o.alpha != null) ctx.globalAlpha = o.alpha;
  if (o.rot) {
    ctx.translate(cx, bottomY - h / 2);
    ctx.rotate(o.rot);
    ctx.translate(-cx, -(bottomY - h / 2));
  }
  const g = ctx.createLinearGradient(0, y, 0, bottomY);
  g.addColorStop(0, o.light || C.basketLight);
  g.addColorStop(0.4, o.body || C.basket);
  g.addColorStop(1, o.dark || C.basketDark);
  rr(ctx, x, y, w, h, r);
  ctx.fillStyle = g;
  ctx.fill();

  ctx.save();
  rr(ctx, x, y, w, h, r);
  ctx.clip();
  // 竹篾纹
  ctx.strokeStyle = 'rgba(140,85,30,0.22)';
  ctx.lineWidth = 1;
  const step = Math.max(5, h * 0.34);
  ctx.beginPath();
  for (let lx = x + step / 2; lx < x + w; lx += step) {
    ctx.moveTo(lx, y + h * 0.22);
    ctx.lineTo(lx, bottomY - h * 0.18);
  }
  ctx.stroke();
  // 上下两道箍
  ctx.fillStyle = 'rgba(150,92,36,0.42)';
  ctx.fillRect(x, y, w, h * 0.2);
  ctx.fillRect(x, bottomY - h * 0.17, w, h * 0.17);
  // 高光
  ctx.fillStyle = 'rgba(255,255,255,0.3)';
  ctx.fillRect(x + w * 0.07, y, Math.max(2, w * 0.05), h);
  ctx.restore();

  rr(ctx, x, y, w, h, r);
  ctx.strokeStyle = C.basketLine;
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.restore();
}

function drawPot(ctx, cx, bottomY, w, h) {
  const x = cx - w / 2;
  const y = bottomY - h;
  ctx.fillStyle = C.potDark;
  rr(ctx, x - w * 0.1, y + h * 0.3, w * 0.16, h * 0.2, h * 0.1);
  ctx.fill();
  rr(ctx, x + w * 0.94, y + h * 0.3, w * 0.16, h * 0.2, h * 0.1);
  ctx.fill();
  const g = ctx.createLinearGradient(x, 0, x + w, 0);
  g.addColorStop(0, C.potDark);
  g.addColorStop(0.28, C.potLight);
  g.addColorStop(0.62, C.pot);
  g.addColorStop(1, C.potDark);
  rr(ctx, x, y, w, h, h * 0.22);
  ctx.fillStyle = g;
  ctx.fill();
  rr(ctx, x - w * 0.03, y, w * 1.06, h * 0.2, h * 0.1);
  ctx.fillStyle = C.potLight;
  ctx.fill();
}

function drawFlame(ctx, x, y, w, h) {
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.bezierCurveTo(x - w, y - h * 0.35, x - w * 0.45, y - h * 0.8, x, y - h);
  ctx.bezierCurveTo(x + w * 0.45, y - h * 0.8, x + w, y - h * 0.35, x, y);
  ctx.closePath();
  ctx.fill();
}

function drawStove(ctx, cx, topY, gap, w, W, H, clock, lit) {
  if (topY < H) {
    ctx.fillStyle = C.stove;
    ctx.fillRect(0, topY, W, H - topY + 2);
  }
  ctx.fillStyle = C.stoveTop;
  ctx.fillRect(cx - w / 2, topY, w, 6);
  // 灶头：垫在锅底下面，没开火时锅也不会悬空
  ctx.fillRect(cx - w * 0.3, topY - gap, w * 0.6, gap);
  if (!lit) return;
  const n = 7;
  for (let i = 0; i < n; i++) {
    const fx = cx - w * 0.38 + (w * 0.76 * i) / (n - 1);
    const fl = 0.75 + 0.25 * Math.sin(clock * 11 + i * 1.7);
    const fh = w * 0.16 * fl;
    ctx.fillStyle = C.flameOuter;
    drawFlame(ctx, fx, topY + 1, w * 0.07, fh);
    ctx.fillStyle = C.flameInner;
    drawFlame(ctx, fx, topY + 1, w * 0.035, fh * 0.6);
  }
}

function createView() {
  let camY = 0;
  let clock = 0;
  let shake = 0;
  let steamAcc = 0;
  let particles = [];
  let floaters = [];
  let ghosts = [];
  let pulses = [];
  let noticeCache = null;

  function reset() {
    camY = 0;
    shake = 0;
    particles = [];
    floaters = [];
    ghosts = [];
    pulses = [];
  }

  function towerOf(m) {
    if (m.state && m.scene !== 'home') return m.state.stack;
    return DEMO_STACK;
  }

  function camTarget(m, layers) {
    const scale = m.w / WORLD_W;
    const visible = (m.h * GROUND - m.h * 0.46) / scale;
    return Math.max(0, POT_H + (layers + 2) * LAYER_H - visible);
  }

  function update(dt, m) {
    clock += dt;
    const stack = towerOf(m);
    const layers = stack.length - 1;
    const top = stack[stack.length - 1];
    const topY = POT_H + layers * LAYER_H;

    steamAcc += dt * 14;
    while (steamAcc >= 1) {
      steamAcc -= 1;
      particles.push({
        x: top.x + (Math.random() - 0.5) * top.w * 0.7,
        y: topY + 0.02,
        vx: (Math.random() - 0.5) * 0.12,
        vy: 0.28 + Math.random() * 0.22,
        r: 0.05 + Math.random() * 0.05,
        life: 0,
        max: 1.6 + Math.random() * 1.2,
      });
    }
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i];
      p.life += dt;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.r += dt * 0.05;
      if (p.life >= p.max) particles.splice(i, 1);
    }
    for (let i = floaters.length - 1; i >= 0; i--) {
      const f = floaters[i];
      f.life += dt;
      f.y += dt * 0.4;
      if (f.life >= f.max) floaters.splice(i, 1);
    }
    for (let i = ghosts.length - 1; i >= 0; i--) {
      const g = ghosts[i];
      g.life += dt;
      g.vy -= 4.5 * dt;
      g.x += g.vx * dt;
      g.y += g.vy * dt;
      g.rot += g.vr * dt;
      if (g.life >= g.max) ghosts.splice(i, 1);
    }
    for (let i = pulses.length - 1; i >= 0; i--) {
      pulses[i].life += dt;
      if (pulses[i].life >= pulses[i].max) pulses.splice(i, 1);
    }

    const target = m.scene === 'home' ? 0 : camTarget(m, layers);
    camY += (target - camY) * Math.min(1, dt * 6);
    shake = Math.max(0, shake - dt * 28);
  }

  function onEvent(r) {
    const y = POT_H + r.y * LAYER_H;
    if (r.type === 'perfect') {
      pulses.push({ x: r.x, y: y, w: r.w, life: 0, max: 0.45 });
      floaters.push({
        x: r.x,
        y: y + LAYER_H + 0.12,
        text: TEXT.perfect + (r.combo >= 2 ? ' ×' + r.combo : ''),
        color: C.gold,
        size: 22,
        life: 0,
        max: 0.8,
      });
      if (r.widened) {
        floaters.push({ x: r.x, y: y + LAYER_H + 0.32, text: '+' + TEXT.widen, color: C.good, size: 20, life: 0, max: 1.1 });
      }
    } else if (r.type === 'land') {
      if (r.cut) {
        ghosts.push({
          x: r.cut.x, y: y, w: r.cut.w, vx: r.cut.side * 0.45, vy: 0.15,
          rot: 0, vr: r.cut.side * 3.2, life: 0, max: 0.75,
        });
      }
    } else {
      ghosts.push({
        x: r.x, y: y, w: r.w, vx: 0, vy: 0,
        rot: 0, vr: (r.x >= 0 ? 1 : -1) * 2.4, life: 0, max: 0.85,
      });
      floaters.push({ x: 0, y: y + LAYER_H + 0.12, text: TEXT.miss, color: C.accent, size: 20, life: 0, max: 0.9 });
      shake = 7;
    }
  }

  // 按钮位置：渲染和点击判定共用同一份
  function buttons(m) {
    const k = uiScale(m.w, m.h);
    const top = m.safeTop || 0;
    const out = {};
    if (m.scene === 'play') {
      const bw = 104 * k;
      const bh = 32 * k;
      out.settle = { x: m.w / 2 - bw / 2, y: 60 * k + top, w: bw, h: bh };
    } else if (m.scene === 'over') {
      const cw = Math.min(m.w - 40 * k, 330 * k);
      const ch = 444 * k;
      const x0 = (m.w - cw) / 2;
      const y0 = Math.max(12 * k, (m.h - ch) / 2);
      const by = y0 + ch - 24 * k - 40 * k - 12 * k - 48 * k;
      out.card = { x: x0, y: y0, w: cw, h: ch };
      out.again = { x: x0 + 24 * k, y: by, w: cw - 48 * k, h: 48 * k };
      out.share = { x: x0 + 24 * k, y: by + 60 * k, w: cw - 48 * k, h: 40 * k };
    }
    return out;
  }

  function drawHud(ctx, m, k) {
    const st = m.state;
    const W = m.w;
    const top = m.safeTop || 0;
    const frac = st.timeLeft / RULES.duration;
    const urgent = st.timeLeft <= 10;

    rr(ctx, 20 * k, 18 * k + top, W - 40 * k, 8 * k, 4 * k);
    ctx.fillStyle = 'rgba(90,52,24,0.14)';
    ctx.fill();
    rr(ctx, 20 * k, 18 * k + top, Math.max(8 * k, (W - 40 * k) * frac), 8 * k, 4 * k);
    ctx.fillStyle = urgent ? C.accent : C.inkSoft;
    ctx.fill();

    const size = 52 * k;
    const layersText = String(st.layers);
    text(ctx, layersText, 24 * k, 76 * k + top, size, C.ink, 'left');
    text(ctx, TEXT.unitLayer, 24 * k + textWidth(ctx, layersText, size) + 6 * k, 88 * k + top, 16 * k, C.inkSoft, 'left');

    const t = String(Math.ceil(st.timeLeft));
    const pulse = urgent ? 1 + 0.07 * Math.sin(clock * 12) : 1;
    text(ctx, TEXT.unitSecond, W - 24 * k, 88 * k + top, 16 * k, C.inkSoft, 'right');
    text(ctx, t, W - 24 * k - textWidth(ctx, TEXT.unitSecond, 16 * k) - 6 * k, 76 * k + top, size * pulse, urgent ? C.accent : C.ink, 'right');

    if (st.combo >= 2) text(ctx, TEXT.combo(st.combo), 24 * k, 118 * k + top, 18 * k, C.good, 'left');

    const b = buttons(m).settle;
    rr(ctx, b.x, b.y, b.w, b.h, b.h / 2);
    ctx.fillStyle = 'rgba(90,52,24,0.10)';
    ctx.fill();
    text(ctx, TEXT.settle, b.x + b.w / 2, b.y + b.h / 2 + 1, 14 * k, C.inkSoft, 'center', 'normal');
  }

  function drawHome(ctx, m, k) {
    const W = m.w;
    const H = m.h;
    const cx = W / 2;
    const titleY = H * 0.15 + (m.safeTop || 0) * 0.6;
    text(ctx, TEXT.name, cx, titleY, 60 * k, C.ink, 'center');
    text(ctx, TEXT.slogan, cx, titleY + 50 * k, 18 * k, C.inkSoft, 'center', 'normal');

    const label = formatDate(m.day) + (m.best > 0 ? '  ·  ' + TEXT.best + ' ' + m.best + ' ' + TEXT.unitLayer : '');
    const lw = textWidth(ctx, label, 15 * k, 'normal') + 28 * k;
    rr(ctx, cx - lw / 2, titleY + 78 * k, lw, 30 * k, 15 * k);
    ctx.fillStyle = 'rgba(90,52,24,0.08)';
    ctx.fill();
    text(ctx, label, cx, titleY + 94 * k, 15 * k, C.inkSoft, 'center', 'normal');

    // 平台自审要求：开局画面显著位置全文登载《健康游戏忠告》，并标明各类编号。
    // 先算这块文字的高度，再把开始按钮垫在它上面，矮屏也不会被挤出屏幕。
    const key = W + 'x' + k;
    if (!noticeCache || noticeCache.key !== key) {
      noticeCache = { key: key, lines: wrapText(ctx, NOTICE.body, W - 44 * k, 12 * k, 'normal') };
    }
    const lic = licenseLine();
    const lh = 15 * k;
    const blockH = 15 * k + noticeCache.lines.length * lh + (lic ? 14 * k : 0);
    const blockTop = H - 8 * k - blockH;

    const bw = 220 * k;
    const bh = 54 * k;
    const by = blockTop - 12 * k - bh;
    const glow = 0.5 + 0.5 * Math.sin(clock * 3.2);
    rr(ctx, cx - bw / 2 - 4 * k * glow, by - 4 * k * glow, bw + 8 * k * glow, bh + 8 * k * glow, (bh + 8 * k) / 2);
    ctx.fillStyle = 'rgba(255,210,90,' + (0.35 - 0.25 * glow).toFixed(3) + ')';
    ctx.fill();
    rr(ctx, cx - bw / 2, by, bw, bh, bh / 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    text(ctx, TEXT.start, cx, by + bh / 2 + 1, 20 * k, C.white, 'center');

    let y = blockTop + 7 * k;
    text(ctx, NOTICE.title, cx, y, 13 * k, 'rgba(255,255,255,0.95)', 'center');
    y += 15 * k;
    for (let i = 0; i < noticeCache.lines.length; i++) {
      text(ctx, noticeCache.lines[i], cx, y, 12 * k, 'rgba(255,255,255,0.82)', 'center', 'normal');
      y += lh;
    }
    if (lic) text(ctx, lic, cx, y - 1 * k, 10 * k, 'rgba(255,255,255,0.65)', 'center', 'normal');
  }

  function drawOver(ctx, m, k) {
    const W = m.w;
    const H = m.h;
    const r = m.result;
    ctx.fillStyle = 'rgba(60,30,10,0.5)';
    ctx.fillRect(0, 0, W, H);

    const L = buttons(m);
    const c = L.card;
    const mid = c.x + c.w / 2;
    rr(ctx, c.x, c.y + 6 * k, c.w, c.h, 24 * k);
    ctx.fillStyle = 'rgba(0,0,0,0.2)';
    ctx.fill();
    rr(ctx, c.x, c.y, c.w, c.h, 24 * k);
    ctx.fillStyle = C.card;
    ctx.fill();

    let y = c.y + 36 * k;
    text(ctx, TEXT.overTitle, mid, y, 18 * k, C.inkSoft, 'center');

    y += 68 * k;
    const big = String(r.layers);
    const bigSize = 88 * k;
    text(ctx, big, mid - 14 * k, y, bigSize, C.accent, 'center');
    text(ctx, TEXT.unitLayer, mid - 14 * k + textWidth(ctx, big, bigSize) / 2 + 6 * k, y + 20 * k, 22 * k, C.ink, 'left');

    y += 72 * k;
    const tw = 168 * k;
    const th = 40 * k;
    rr(ctx, mid - tw / 2, y - th / 2, tw, th, th / 2);
    ctx.fillStyle = C.ink;
    ctx.fill();
    text(ctx, r.title, mid, y + 1, 20 * k, '#FFE9C4', 'center');

    y += 54 * k;
    const stats = [
      [TEXT.statCombo, r.bestCombo],
      [TEXT.statPerfect, r.perfects],
      [TEXT.statMiss, r.misses],
    ];
    const colW = c.w / 3;
    for (let i = 0; i < 3; i++) {
      const x = c.x + colW * (i + 0.5);
      text(ctx, String(stats[i][1]), x, y, 26 * k, C.ink, 'center');
      text(ctx, stats[i][0], x, y + 26 * k, 13 * k, C.inkSoft, 'center', 'normal');
    }

    y += 62 * k;
    const bestLine = (r.isBest ? TEXT.newBest + ' · ' : '') + TEXT.best + ' ' + r.best + ' ' + TEXT.unitLayer;
    text(ctx, bestLine, mid, y, 15 * k, r.isBest ? C.good : C.inkSoft, 'center');

    const a = L.again;
    rr(ctx, a.x, a.y, a.w, a.h, a.h / 2);
    ctx.fillStyle = C.accent;
    ctx.fill();
    text(ctx, TEXT.again, a.x + a.w / 2, a.y + a.h / 2 + 1, 20 * k, C.white, 'center');

    const s = L.share;
    rr(ctx, s.x, s.y, s.w, s.h, s.h / 2);
    ctx.strokeStyle = 'rgba(154,107,63,0.6)';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    text(ctx, TEXT.share, s.x + s.w / 2, s.y + s.h / 2 + 1, 16 * k, C.ink, 'center');
  }

  function render(ctx, m) {
    const W = m.w;
    const H = m.h;
    const k = uiScale(W, H);
    const scale = W / WORLD_W;
    const groundY = H * GROUND;
    const cx = W / 2;
    const shakeX = shake > 0 ? Math.sin(clock * 70) * shake * k : 0;
    const sx = function (x) { return cx + x * scale + shakeX; };
    const sy = function (y) { return groundY - (y - camY) * scale; };

    ctx.save();
    ctx.scale(m.dpr || 1, m.dpr || 1);
    drawBackground(ctx, W, H);

    const lit = m.scene === 'play';
    const gap = 22 * k;
    drawStove(ctx, cx, sy(0) + gap, gap, scale * 1.5, W, H, clock, lit);
    drawPot(ctx, cx, sy(0), scale * 1.04, POT_H * scale);

    const stack = towerOf(m);
    const bh = LAYER_H * scale - 2;
    for (let i = 0; i < stack.length; i++) {
      const b = stack[i];
      const y = sy(POT_H + i * LAYER_H);
      if (y < -80 || y > H + 80) continue;
      drawBasket(ctx, sx(b.x), y, b.w * scale, bh, i === 0 ? BASE_STYLE : null);
    }

    if (m.scene === 'play' && m.state) {
      const cur = m.state.cur;
      drawBasket(ctx, sx(cur.x), sy(POT_H + stack.length * LAYER_H), cur.w * scale, bh, null);
    }

    for (let i = 0; i < ghosts.length; i++) {
      const g = ghosts[i];
      const a = 1 - g.life / g.max;
      drawBasket(ctx, sx(g.x), sy(g.y), Math.max(2, g.w * scale), bh, { alpha: a, rot: g.rot });
    }

    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const t = p.life / p.max;
      ctx.globalAlpha = 0.5 * (1 - t) * Math.min(1, t * 6);
      ctx.fillStyle = C.white;
      ctx.beginPath();
      ctx.arc(sx(p.x), sy(p.y), p.r * scale, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    for (let i = 0; i < pulses.length; i++) {
      const p = pulses[i];
      const t = p.life / p.max;
      const e = 4 + 18 * t * k;
      const y = sy(p.y);
      ctx.globalAlpha = 1 - t;
      ctx.strokeStyle = C.gold;
      ctx.lineWidth = 3 * k;
      rr(ctx, sx(p.x) - (p.w * scale) / 2 - e, y - bh - e, p.w * scale + e * 2, bh + e * 2, 10 * k);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    for (let i = 0; i < floaters.length; i++) {
      const f = floaters[i];
      const t = f.life / f.max;
      ctx.globalAlpha = t < 0.15 ? t / 0.15 : 1 - (t - 0.15) / 0.85;
      text(ctx, f.text, sx(f.x), sy(f.y), f.size * k, f.color, 'center');
    }
    ctx.globalAlpha = 1;

    if (m.scene === 'home') {
      drawHome(ctx, m, k);
    } else if (m.scene === 'play' && m.state) {
      drawHud(ctx, m, k);
      if (m.countdown > 0) {
        ctx.fillStyle = 'rgba(60,30,10,0.4)';
        ctx.fillRect(0, 0, W, H);
        text(ctx, TEXT.resume, cx, H * 0.4, 20 * k, C.white, 'center');
        text(ctx, String(Math.ceil(m.countdown)), cx, H * 0.5, 96 * k, C.white, 'center');
      }
    } else if (m.scene === 'over' && m.result) {
      drawOver(ctx, m, k);
    }

    if (m.toast) {
      const tw = textWidth(ctx, m.toast.text, 15 * k, 'normal') + 32 * k;
      const ty = H * 0.06 + (m.safeTop || 0);
      rr(ctx, cx - tw / 2, ty, tw, 36 * k, 18 * k);
      ctx.fillStyle = 'rgba(60,30,10,0.85)';
      ctx.fill();
      text(ctx, m.toast.text, cx, ty + 18 * k, 15 * k, C.white, 'center', 'normal');
    }

    ctx.restore();
  }

  return {
    update: update,
    render: render,
    onEvent: onEvent,
    reset: reset,
    buttons: buttons,
  };
}

module.exports = { createView, LAYER_H, POT_H };
