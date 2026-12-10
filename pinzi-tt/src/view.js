// 视图层：纯 Canvas 2D。抖音小游戏没有 DOM，所以把 Game-Anything 的浏览器视图改写为 Canvas 绘制。
const T = require('./i18n');

const C = {
  bg0: '#1B1410',
  bg1: '#2A211C',
  paper: '#F3E9D2',
  ink: '#2A211C',
  sub: '#8C7B6B',
  red: '#C8402F',
  gold: '#E8A33D',
  dim: '#4A3F37',
};

function rr(ctx, x, y, w, h, r) {
  const rad = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function text(ctx, str, x, y, o) {
  const opt = o || {};
  let size = opt.size || 14;
  ctx.font = (opt.weight || 'bold') + ' ' + size + 'px sans-serif';
  ctx.textAlign = opt.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = opt.color || C.paper;
  if (opt.maxWidth) {
    while (size > 8 && ctx.measureText(str).width > opt.maxWidth) {
      size -= 1;
      ctx.font = (opt.weight || 'bold') + ' ' + size + 'px sans-serif';
    }
  }
  ctx.fillText(str, x, y);
}

function wrap(ctx, str, x, y, maxWidth, lineHeight, o) {
  const opt = o || {};
  ctx.font = (opt.weight || 'normal') + ' ' + (opt.size || 14) + 'px sans-serif';
  ctx.textAlign = opt.align || 'left';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = opt.color || C.paper;
  let line = '';
  let yy = y;
  for (const ch of str) {
    if (ctx.measureText(line + ch).width > maxWidth && line) {
      ctx.fillText(line, x, yy);
      line = ch;
      yy += lineHeight;
    } else line += ch;
  }
  if (line) ctx.fillText(line, x, yy);
}

function fmt(str, vars) {
  return String(str || '').replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined ? vars[k] : m));
}

function button(ctx, app, rect, label, id, o) {
  const opt = o || {};
  rr(ctx, rect.x, rect.y, rect.w, rect.h, rect.h * 0.28);
  ctx.fillStyle = opt.bg || C.dim;
  ctx.fill();
  if (opt.stroke) {
    ctx.lineWidth = 2;
    ctx.strokeStyle = opt.stroke;
    ctx.stroke();
  }
  text(ctx, label, rect.x + rect.w / 2, rect.y + rect.h / 2, {
    size: opt.size || Math.round(rect.h * 0.4),
    align: 'center',
    color: opt.color || C.paper,
    maxWidth: rect.w * 0.88,
  });
  if (id) app.buttons.push({ x: rect.x, y: rect.y, w: rect.w, h: rect.h, id });
}

function drawBackground(ctx, L) {
  const g = ctx.createLinearGradient(0, 0, 0, L.H);
  g.addColorStop(0, C.bg1);
  g.addColorStop(1, C.bg0);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, L.W, L.H);
}

function drawHome(ctx, app) {
  const L = app.layout;
  const cx = L.W / 2;
  text(ctx, T.title, cx, L.H * 0.13, { size: Math.round(L.W * 0.13), align: 'center' });
  wrap(ctx, T.subtitle, L.W / 2, L.H * 0.2, L.W - L.pad * 2, L.H * 0.035, {
    size: Math.round(L.W * 0.04), align: 'center', color: C.sub,
  });
  const goal = app.goalOf(app.difficulty);
  wrap(ctx, fmt(T.goal, { goal }), L.W / 2, L.H * 0.29, L.W - L.pad * 2, L.H * 0.035, {
    size: Math.round(L.W * 0.04), align: 'center',
  });

  text(ctx, T.tierLabel, cx, L.H * 0.42, { size: Math.round(L.W * 0.04), align: 'center', color: C.sub });
  const bw = (L.W - L.pad * 2 - 12) / 4;
  for (let i = 0; i < 4; i++) {
    button(ctx, app, { x: L.pad + i * (bw + 4), y: L.H * 0.45, w: bw, h: L.H * 0.07 }, T['tiers.' + i], 'tier-' + i, {
      bg: i === app.difficulty ? C.gold : C.dim,
      color: i === app.difficulty ? C.ink : C.paper,
      size: Math.round(L.W * 0.042),
    });
  }

  const best = app.best || {};
  text(ctx, '最好成绩：' + (best.served || 0) + ' 块招牌 / ' + (best.coins || 0) + ' 文', cx, L.H * 0.57, {
    size: Math.round(L.W * 0.036), align: 'center', color: C.sub, weight: 'normal',
  });

  button(ctx, app, { x: L.pad, y: L.H * 0.66, w: L.W - L.pad * 2, h: L.H * 0.08 }, T.start, 'start', {
    bg: C.red, size: Math.round(L.W * 0.055),
  });
  button(ctx, app, { x: L.pad, y: L.H * 0.76, w: L.W - L.pad * 2, h: L.H * 0.065 }, T.daily, 'daily', {
    bg: C.dim, size: Math.round(L.W * 0.042),
  });
  wrap(ctx, '规则与数据来自开源项目 Game-Anything（MIT）', L.W / 2, L.H * 0.88, L.W - L.pad * 2, L.H * 0.03, {
    size: Math.round(L.W * 0.03), align: 'center', color: C.sub,
  });
}

function drawPlay(ctx, app) {
  const L = app.layout;
  const o = app.obs;
  const R = app.rules;
  const DATA = R.DATA;
  const S = app.state;
  const tgt = app.target;

  text(ctx, T.title, L.pad, L.H * 0.05, { size: Math.round(L.W * 0.065) });
  // 灯笼
  const lr = Math.round(L.W * 0.022);
  for (let i = 0; i < S.lanternsMax; i++) {
    const x = L.W - L.pad - lr - i * (lr * 2.5);
    ctx.beginPath();
    ctx.arc(x, L.H * 0.05, lr, 0, Math.PI * 2);
    ctx.fillStyle = i < o.lanterns ? C.red : C.dim;
    ctx.fill();
  }
  text(ctx, fmt(T['hud.count'], { served: o.served, goal: o.goal }) + '　' + T['phase.' + o.phase], L.pad, L.H * 0.1, {
    size: Math.round(L.W * 0.036), color: C.sub, weight: 'normal',
  });
  text(ctx, fmt(T['hud.coins'], { coins: S.coins }), L.W - L.pad, L.H * 0.1, {
    size: Math.round(L.W * 0.036), color: C.gold, align: 'right',
  });

  // 顾客卡片
  const cardY = L.H * 0.135;
  const cardH = L.H * 0.25;
  rr(ctx, L.pad, cardY, L.W - L.pad * 2, cardH, 16);
  ctx.fillStyle = C.paper;
  ctx.fill();
  if (tgt) {
    const who = T['who.' + tgt.who] || tgt.who;
    text(ctx, who, L.pad + 14, cardY + cardH * 0.13, { size: Math.round(L.W * 0.04), color: C.ink });
    text(ctx, T['hello.' + tgt.who] || '', L.W - L.pad - 14, cardY + cardH * 0.13, {
      size: Math.round(L.W * 0.034), color: C.sub, align: 'right', weight: 'normal', maxWidth: L.W * 0.5,
    });
    text(ctx, tgt.word, L.W / 2, cardY + cardH * 0.45, { size: Math.round(L.W * 0.17), align: 'center', color: C.ink });
    const ch = DATA.chars[tgt.c];
    text(ctx, fmt(T.orderSound, { py: ch.py }) + '　' + ch.zh, L.W / 2, cardY + cardH * 0.72, {
      size: Math.round(L.W * 0.042), align: 'center', color: C.red,
    });
    // 耐心条
    const bx = L.pad + 14;
    const bw = L.W - L.pad * 2 - 28;
    const by = cardY + cardH * 0.86;
    rr(ctx, bx, by, bw, 8, 4);
    ctx.fillStyle = '#D9CBB0';
    ctx.fill();
    const ratio = Math.max(0, Math.min(1, o.patience / Math.max(1, o.patienceMax)));
    if (ratio > 0) {
      rr(ctx, bx, by, Math.max(8, bw * ratio), 8, 4);
      ctx.fillStyle = ratio > 0.4 ? C.gold : C.red;
      ctx.fill();
    }
  }

  // 两个槽位
  const slotY = L.H * 0.41;
  const slotW = L.W * 0.26;
  const slotH = L.H * 0.1;
  const gap = L.W * 0.08;
  const sx = L.W / 2 - slotW - gap / 2;
  const slots = [
    { x: sx, id: o.slotA, label: T.rackA },
    { x: sx + slotW + gap, id: o.slotB, label: T.rackB },
  ];
  for (const s of slots) {
    rr(ctx, s.x, slotY, slotW, slotH, 12);
    ctx.fillStyle = C.dim;
    ctx.fill();
    const glyph = s.id ? DATA.tiles[s.id].glyph : '？';
    text(ctx, glyph, s.x + slotW / 2, slotY + slotH * 0.42, {
      size: Math.round(L.W * 0.11), align: 'center', color: s.id ? C.paper : C.sub,
    });
    text(ctx, s.label, s.x + slotW / 2, slotY + slotH * 0.84, {
      size: Math.round(L.W * 0.032), align: 'center', color: C.sub, weight: 'normal',
    });
  }
  text(ctx, '+', L.W / 2, slotY + slotH * 0.45, { size: Math.round(L.W * 0.08), align: 'center', color: C.sub });

  // 货架
  const rows = [
    { ids: o.rackA, label: T.rackA, prefix: 'a-', y: L.H * 0.545 },
    { ids: o.rackB, label: T.rackB, prefix: 'b-', y: L.H * 0.7 },
  ];
  const perRow = 6;
  const bh = L.H * 0.075;
  for (const row of rows) {
    text(ctx, row.label, L.pad, row.y - L.H * 0.022, { size: Math.round(L.W * 0.034), color: C.sub, weight: 'normal' });
    const n = row.ids.length;
    const lines = Math.ceil(n / perRow);
    for (let li = 0; li < lines; li++) {
      const items = row.ids.slice(li * perRow, (li + 1) * perRow);
      const bw = (L.W - L.pad * 2 - (items.length - 1) * 6) / items.length;
      items.forEach((p, i) => {
        const x = L.pad + i * (bw + 6);
        const y = row.y + li * (bh + 6);
        const tile = DATA.tiles[p.id];
        const used = (row.prefix === 'a-' && o.slotA === p.id) || (row.prefix === 'b-' && o.slotB === p.id);
        button(ctx, app, { x, y, w: bw, h: bh }, '', row.prefix + p.id, {
          bg: used ? C.gold : C.paper,
          color: C.ink,
        });
        text(ctx, tile.glyph, x + bw / 2, y + bh * 0.4, {
          size: Math.round(bh * 0.46), align: 'center', color: C.ink,
        });
        text(ctx, tile.sound, x + bw / 2, y + bh * 0.82, {
          size: Math.round(L.W * 0.028), align: 'center', color: C.sub, weight: 'normal', maxWidth: bw * 0.92,
        });
      });
    }
  }

  if (o.slotA || o.slotB) {
    button(ctx, app, { x: L.pad, y: L.H * 0.845, w: L.W - L.pad * 2, h: L.H * 0.055 }, T.clear, 'clear', {
      bg: C.dim, size: Math.round(L.W * 0.042),
    });
  }
  if (app.toast) {
    wrap(ctx, app.toast, L.W / 2, L.H * 0.925, L.W - L.pad * 2, L.H * 0.03, {
      size: Math.round(L.W * 0.038), align: 'center', color: app.toastColor || C.gold,
    });
  }
}

function drawOver(ctx, app) {
  const L = app.layout;
  const S = app.state;
  ctx.fillStyle = 'rgba(15,10,8,0.78)';
  ctx.fillRect(0, 0, L.W, L.H);
  const x = L.pad;
  const y = L.H * 0.2;
  const w = L.W - L.pad * 2;
  const h = L.H * 0.46;
  rr(ctx, x, y, w, h, 18);
  ctx.fillStyle = C.paper;
  ctx.fill();
  const perfect = app.status === 'won' && S.served >= S.orders.length;
  const title = app.status === 'won' ? (perfect ? T['end.perfect'] : T['end.won']) : T['end.lost'];
  text(ctx, title, L.W / 2, y + h * 0.14, { size: Math.round(L.W * 0.085), align: 'center', color: C.red, maxWidth: w * 0.9 });
  const lines = [
    fmt(T['end.served'], { served: S.served, orders: S.orders.length }),
    fmt(T['end.coins'], { coins: S.coins }),
    fmt(T['end.lanterns'], { lanterns: Math.max(0, S.lanterns) }),
  ];
  lines.forEach((l, i) => {
    text(ctx, l, L.W / 2, y + h * (0.34 + i * 0.13), { size: Math.round(L.W * 0.045), align: 'center', color: C.ink });
  });
  button(ctx, app, { x, y: L.H * 0.7, w, h: L.H * 0.075 }, T['end.again'], 'again', { bg: C.red, size: Math.round(L.W * 0.05) });
  button(ctx, app, { x, y: L.H * 0.79, w, h: L.H * 0.06 }, T['end.harder'], 'harder', { bg: C.dim, size: Math.round(L.W * 0.042) });
  button(ctx, app, { x, y: L.H * 0.865, w, h: L.H * 0.055 }, T.shareBtn, 'share', { bg: C.dim, size: Math.round(L.W * 0.042) });
}

function draw(ctx, app) {
  app.buttons = [];
  const L = app.layout;
  ctx.save();
  if (app.shake > 0) {
    const k = app.shake * 22;
    ctx.translate((Math.random() - 0.5) * k, (Math.random() - 0.5) * k);
  }
  drawBackground(ctx, L);
  if (app.scene === 'home') drawHome(ctx, app);
  else {
    drawPlay(ctx, app);
    if (app.scene === 'over') drawOver(ctx, app);
  }
  ctx.restore();
}

module.exports = { draw, fmt, T };
